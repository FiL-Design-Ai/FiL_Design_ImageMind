"""End-to-end behaviour of 📚 LoRA Dataset Forge at the node level."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import torch

from executor_harness import as_the_executor_calls_it

from FiL_Design_ImageMind.common.dataset import writer
from FiL_Design_ImageMind.common import localization
from FiL_Design_ImageMind.nodes import node_dataset
from FiL_Design_ImageMind.nodes.node_dataset import FiLDatasetForge

# The node reads `cls.hidden.unique_id` to report captioning progress, which
# only exists on the clone the executor prepares. Calling `FiLDatasetForge
# .execute()` directly would not have it — see the harness docstring.
_execute = as_the_executor_calls_it(FiLDatasetForge)

CONFIG = {"provider": "ollama", "model": "qwen3-vl", "max_image_side": 512, "rate_limit_ms": 0}


class _StubClient:
    """Stands in for the module-level `_model_client` singleton.

    Patching the module name (not the instance's `.generate`) for the same
    reason `conftest.stub_scanner_generate` does — see its docstring.
    """

    def __init__(self, answers=None):
        self.calls = []
        self._answers = list(answers or [])

    def generate(self, **kwargs):
        self.calls.append(kwargs)
        return self._answers.pop(0) if self._answers else "a subject in a room"


@pytest.fixture
def stub_client(monkeypatch):
    def install(answers=None):
        client = _StubClient(answers)
        monkeypatch.setattr(node_dataset, "_model_client", client)
        return client

    return install


@pytest.fixture
def local_root(monkeypatch, tmp_path):
    """Redirect the dataset root away from ComfyUI/output for the whole test."""
    monkeypatch.setattr(writer, "default_output_root", lambda: tmp_path)
    return tmp_path


def _stack(sizes):
    """IMAGE batch is (B, H, W, C) — one frame per (width, height) pair.

    All sizes within one tensor must match. A folder loader returns a list
    of these tensors, which may have different shapes.
    """
    return torch.cat(
        [torch.rand((1, height, width, 3), dtype=torch.float32) for width, height in sizes],
        dim=0,
    )


def test_writes_bucketed_pairs_toml_and_manifest(local_root, stub_client):
    stub_client(["red car at night", "blue car in fog", "green car in snow"])
    image = _stack([(1024, 1024)] * 3)

    preview, report, dataset_path, manifest = _execute(
        image=image, config=CONFIG, dataset_name="test_ds",
        trigger_word="ohwx", class_token="car", base_resolution="512", repeats=10,
    )

    image_dir = local_root / "test_ds" / "img" / "10_ohwx car"
    assert sorted(p.name for p in image_dir.glob("*.png")) == ["00001.png", "00002.png", "00003.png"]
    assert (image_dir / "00001.txt").read_text(encoding="utf-8") == "ohwx car, red car at night"
    assert (local_root / "test_ds" / "dataset.toml").is_file()

    written = json.loads((local_root / "test_ds" / "manifest.json").read_text(encoding="utf-8"))
    assert written["image_count"] == 3
    assert written["bucket_histogram"] == {"512x512": 3}
    assert manifest["caption_source"] == "llm:ollama"
    assert dataset_path.endswith("test_ds")
    assert preview.shape == (3, 512, 512, 3)
    assert "test_ds" in report


def test_folder_images_are_written_once_with_their_own_caption_and_size(local_root):
    images = [_stack([size]) for size in [(640, 640), (960, 540), (540, 960)]]
    _, _, _, manifest = _execute(
        image=images, captions=["square", "wide", "tall"], dataset_name=["mixed"],
        base_resolution=["512"], layout=["flat"], write_mode=["overwrite"],
    )
    written_sizes = [tuple(item["bucket"]) for item in manifest["items"]]

    assert manifest["image_count"] == 3
    assert written_sizes[0][0] == written_sizes[0][1]
    assert written_sizes[1][0] > written_sizes[1][1]
    assert written_sizes[2] == (written_sizes[1][1], written_sizes[1][0])
    assert [(local_root / "mixed" / f"{index:05}.txt").read_text() for index in range(1, 4)] == [
        "square", "wide", "tall",
    ]


@pytest.mark.parametrize("config", [None, CONFIG, {"model": "(no models)"}])
def test_dry_run_reports_the_plan_without_writing_or_using_the_provider(local_root, stub_client, config):
    client = stub_client()
    _, report, _, manifest = _execute(
        image=_stack([(768, 768)] * 2), config=config, dataset_name="planned",
        base_resolution="512", dry_run=True,
    )

    assert not (local_root / "planned").exists()
    assert manifest["dry_run"] is True
    assert manifest["image_count"] == 2
    assert manifest["caption_source"] == "auto_pending"
    assert client.calls == []
    assert localization.t("ds_report_check") in report


@pytest.mark.parametrize("layout", ["flat", "kohya"])
@pytest.mark.parametrize("phase", ["staging", "publication", "cancel"])
def test_failed_overwrite_preserves_the_previous_dataset(local_root, monkeypatch, layout, phase):
    options = dict(dataset_name="keep", base_resolution="512", layout=layout, write_mode="overwrite")
    _execute(image=_stack([(128, 128)] * 2), captions="original", **options)
    target = local_root / "keep"
    (target / "notes.txt").write_text("keep this")
    before = {p.relative_to(target): p.read_bytes() for p in target.rglob("*") if p.is_file()}

    if phase == "staging":
        def fail_sidecars(*args, **kwargs):
            raise OSError("failed to prepare sidecars")

        monkeypatch.setattr(writer, "write_sidecars", fail_sidecars)
    elif phase == "publication":
        replace = Path.replace

        def fail_install(source, destination):
            if "new" in source.relative_to(local_root).parts and source.name == "manifest.json":
                raise OSError("failed to publish manifest")
            return replace(source, destination)

        monkeypatch.setattr(Path, "replace", fail_install)
    else:
        write_sidecars = writer.write_sidecars

        def cancel_after_staging(*args, **kwargs):
            write_sidecars(*args, **kwargs)
            raise KeyboardInterrupt("cancelled")

        monkeypatch.setattr(writer, "write_sidecars", cancel_after_staging)

    with pytest.raises(KeyboardInterrupt if phase == "cancel" else OSError):
        _execute(image=_stack([(128, 128)]), captions="replacement", **options)
    assert {p.relative_to(target): p.read_bytes() for p in target.rglob("*") if p.is_file()} == before
    assert not list(local_root.glob(".fil-dataset-*"))


def test_manual_captions_skip_the_llm_entirely(local_root, stub_client):
    client = stub_client()
    _, _, _, manifest = _execute(
        image=_stack([(512, 512)] * 2), config=CONFIG, dataset_name="manual_ds",
        captions="first shot\n\n---\n\nsecond shot", trigger_word="ohwx",
        base_resolution="512", layout="flat",
    )

    assert client.calls == []
    assert manifest["caption_source"] == "manual"
    assert (local_root / "manual_ds" / "00002.txt").read_text(encoding="utf-8") == "ohwx, second shot"


def test_check_does_not_evaluate_lazy_caption_inputs(local_root):
    unavailable = (None,)
    assert FiLDatasetForge.check_lazy_status(
        config=unavailable, captions=unavailable, dry_run=[True], caption_source=["manual"],
    ) == []
    assert FiLDatasetForge.check_lazy_status(
        config=unavailable, captions=unavailable, caption_source=["manual"],
    ) == ["captions"]
    assert FiLDatasetForge.check_lazy_status(
        config=unavailable, captions=unavailable, caption_source=["auto"],
    ) == ["config"]
    _, report, _, manifest = _execute(
        image=_stack([(128, 128)]), captions=unavailable, caption_source=["manual"], dry_run=[True],
    )
    assert manifest["captions_deferred"] is True
    assert localization.t("dsf_missing_captions").format(count=1) not in report
    assert not list(local_root.iterdir())


def test_caption_mode_none_needs_no_provider_at_all(local_root):
    _, _, _, manifest = _execute(
        image=_stack([(512, 512)]), dataset_name="trigger_only", caption_mode="none",
        trigger_word="ohwx", class_token="woman", base_resolution="512", layout="flat",
    )

    assert manifest["caption_source"] == "trigger_only"
    assert (local_root / "trigger_only" / "00001.txt").read_text(encoding="utf-8") == "ohwx woman"


def test_append_continues_numbering_across_runs(local_root, stub_client):
    stub_client()
    for _ in range(2):
        _execute(
            image=_stack([(512, 512)]), config=CONFIG, dataset_name="grow",
            base_resolution="512", layout="flat", write_mode="append",
        )
    assert sorted(p.name for p in (local_root / "grow").glob("*.png")) == ["00001.png", "00002.png"]


def test_append_manifest_describes_the_whole_dataset_not_just_the_last_batch(local_root, stub_client):
    stub_client()
    kwargs = dict(config=CONFIG, dataset_name="cumulative", base_resolution="512", layout="flat")
    _execute(image=_stack([(512, 512)] * 2), **kwargs)

    _, report, _, manifest = _execute(image=_stack([(512, 512)]), **kwargs)

    assert manifest["image_count"] == 3
    assert [item["file"] for item in manifest["items"]] == ["00001.png", "00002.png", "00003.png"]
    assert localization.t("ds_report_total").format(added=1, total=3) in report

    written = json.loads((local_root / "cumulative" / "manifest.json").read_text(encoding="utf-8"))
    assert written["image_count"] == 3


def test_overwrite_manifest_forgets_the_deleted_run(local_root, stub_client):
    stub_client()
    kwargs = dict(config=CONFIG, dataset_name="fresh", base_resolution="512", layout="flat")
    _execute(image=_stack([(512, 512)] * 3), **kwargs)

    _, _, _, manifest = _execute(
        image=_stack([(512, 512)]), write_mode="overwrite", **kwargs
    )
    assert manifest["image_count"] == 1


def test_overwrite_restarts_numbering_and_clears_old_pairs(local_root, stub_client):
    stub_client()
    kwargs = dict(config=CONFIG, dataset_name="reset", base_resolution="512", layout="flat")
    _execute(image=_stack([(512, 512)] * 3), **kwargs)

    _, report, _, manifest = _execute(
        image=_stack([(512, 512)]), write_mode="overwrite", **kwargs
    )

    assert sorted(p.name for p in (local_root / "reset").glob("*.png")) == ["00001.png"]
    assert len(manifest["removed_files"]) == 6
    assert localization.t("ds_report_replaced").format(count=6) in report


def test_upscaled_frames_are_flagged_not_silently_accepted(local_root, stub_client):
    stub_client()
    _, report, _, manifest = _execute(
        image=_stack([(256, 256)]), config=CONFIG, dataset_name="tiny",
        base_resolution="1024", layout="flat",
    )

    assert manifest["upscaled_count"] == 1
    assert "⚠️" in report


def test_cancel_stops_the_batch_instead_of_running_it_to_the_end(local_root, stub_client, monkeypatch):
    """ComfyUI only checks for interrupts between nodes.

    Without an in-loop check, hitting Cancel on a 40-image run keeps paying
    for provider calls until the batch finishes.
    """
    client = stub_client()
    calls = {"n": 0}

    def fake_interrupt():
        calls["n"] += 1
        if calls["n"] > 2:
            raise KeyboardInterrupt("cancelled")

    monkeypatch.setattr(node_dataset, "_raise_if_interrupted", fake_interrupt)

    with pytest.raises(KeyboardInterrupt):
        _execute(
            image=_stack([(512, 512)] * 6), config=CONFIG, dataset_name="cancelled",
            base_resolution="512", layout="flat",
        )

    # Stopped early, and nothing half-written was left behind.
    assert len(client.calls) < 6
    assert not (local_root / "cancelled").exists()


def test_preview_is_capped_well_below_the_training_resolution(local_root, stub_client):
    """The preview exists to eyeball crops, not to hand ComfyUI a float32 flood.

    Uncapped, a 40-image 1024² set would be ~500 MB on this output alone.
    """
    stub_client()
    preview, _, _, manifest = _execute(
        image=_stack([(1024, 1024)] * 2), config=CONFIG, dataset_name="big",
        base_resolution="1536", layout="flat",
    )

    assert preview.shape == (2, 512, 512, 3)
    # The files on disk keep their real, uncapped bucket size.
    assert manifest["items"][0]["bucket"] == [1536, 1536]


def test_missing_image_is_a_clean_error(local_root):
    preview, report, dataset_path, manifest = _execute(image=None)

    assert manifest["error_code"] == "NO_IMAGE"
    assert report.startswith("❌")
    assert dataset_path == ""
    assert preview.shape == (1, 64, 64, 3)


def test_captioning_without_a_provider_explains_the_three_ways_out(local_root):
    _, report, _, manifest = _execute(
        image=_stack([(512, 512)]), dataset_name="no_cfg", base_resolution="512",
    )

    assert manifest["error_code"] == "NO_CONFIG"
    assert localization.t("ds_error_no_provider") in report
    assert not (local_root / "no_cfg").exists()


def test_non_vision_model_is_rejected_before_any_file_is_written(local_root):
    _, report, _, manifest = _execute(
        image=_stack([(512, 512)]), config={"provider": "ollama", "model": "plain-text-model"},
        dataset_name="no_vision", base_resolution="512",
    )

    assert manifest["error_code"] == "VISION_NOT_AVAILABLE"
    assert localization.t("ds_error_no_vision").format(model="plain-text-model") in report
    assert not (local_root / "no_vision").exists()


def test_placeholder_model_is_rejected_by_validate_inputs():
    assert FiLDatasetForge.validate_inputs(config={"model": "(no models)"}) is not True
    assert FiLDatasetForge.validate_inputs(config={"model": "qwen3-vl"}) is True
    assert FiLDatasetForge.validate_inputs(config=None) is True


@pytest.mark.parametrize(
    ("panel_language", "tooltip", "check_text", "error_text"),
    [
        ("Русский", "Имя папки датасета", "Пробный запуск", "Для автоподписей подключи Provider Loader"),
        ("English", "Dataset folder name", "DRY RUN", "Connect Provider Loader for automatic captions"),
    ],
)
def test_forge_uses_saved_panel_language_for_tooltip_report_and_error(
    local_root, monkeypatch, panel_language, tooltip, check_text, error_text,
):
    settings = local_root / "settings.json"
    settings.write_text(json.dumps({localization._SETTING_KEY: panel_language}), encoding="utf-8")
    manager = localization.get_localization_manager()
    monkeypatch.setattr(localization, "_settings_file_path", lambda: settings)
    monkeypatch.setattr(manager, "_settings_cache", {})
    monkeypatch.setattr(manager, "current_lang", "en")

    name = next(spec for spec in FiLDatasetForge.define_schema().inputs if spec.id == "dataset_name")
    assert tooltip in name.tooltip
    image = _stack([(64, 64)])
    _, checked, _, manifest = _execute(image=image, dry_run=True)
    _, failed, _, error = _execute(image=image, caption_source="auto")
    assert check_text in checked
    assert manifest["caption_source"] == "auto_pending"
    assert error_text in failed
    assert error["error_code"] == "NO_CONFIG"


@pytest.mark.parametrize("dry_run", [True, False])
def test_forge_always_rechecks_destination_and_executes_writes(dry_run):
    fingerprint = FiLDatasetForge.fingerprint_inputs(dry_run=[dry_run])
    assert fingerprint != fingerprint  # NaN tells ComfyUI to run the node even on identical inputs.


@pytest.mark.parametrize(("change", "code"), [
    ({"layout": "flat"}, "DATASET_FOLDER_CONFLICT"),
    ({"repeats": 7}, "DATASET_FOLDER_CONFLICT"),
    ({"caption_extension": ".caption"}, "CAPTION_EXTENSION_CONFLICT"),
])
def test_check_refuses_to_orphan_existing_images_or_captions(local_root, change, code):
    options = dict(dataset_name="keep", image=_stack([(64, 64)]), captions="original", base_resolution="512")
    _, _, _, original = _execute(**options)
    assert original["image_count"] == 1
    before = {path: path.read_bytes() for path in local_root.rglob("*") if path.is_file()}

    for dry_run in [True, False]:
        _, _, destination, error = _execute(**(options | change), dry_run=dry_run)
        assert not destination
        assert error["error_code"] == code
        assert {path: path.read_bytes() for path in local_root.rglob("*") if path.is_file()} == before


def test_manual_empty_description_keeps_its_position_and_is_reported_with_a_trigger(local_root):
    _, report, _, manifest = _execute(
        image=_stack([(64, 64)] * 3), captions="first\n---\n\n---\nlast",
        trigger_word="test", layout="flat", caption_source="manual", base_resolution="512",
    )
    assert [entry["caption"] for entry in manifest["items"]] == ["test, first", "test", "test, last"]
    assert localization.t("dsf_missing_captions").format(count=1) in report


def test_hostile_dataset_name_cannot_escape_the_datasets_root(local_root, stub_client):
    stub_client()
    _, _, dataset_path, _ = _execute(
        image=_stack([(512, 512)]), config=CONFIG, dataset_name="../../pwned",
        base_resolution="512", layout="flat",
    )

    assert dataset_path == (local_root / "pwned").as_posix()
    assert (local_root / "pwned").is_dir()
