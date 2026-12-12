"""📚 LoRA Dataset Forge — batch → bucketed images + captions on disk.

Thin schema wrapper. All the real work lives in `common/dataset/`:
bucketing math, caption prompts/calls, and the on-disk layout.
"""

from pathlib import Path
from typing import Any

import numpy as np
import torch
from comfy_api.latest import io

from ..common.base import FiLError
from ..common.brand import CATEGORY_DATASET
from ..common.config import is_model_vision_capable
from ..common.data import LANGUAGES
from ..common.dataset import bucketing, captioning, writer
from ..common.io_types import FilDict, FilProviderConfig
from ..common.localization import t as _t
from ..common.processing import ImageProcessor, comfy_image_to_pil, is_valid_model_name, normalize_model_name
from ..common.progress import FilProgress
from ..common.provider_resilience import sanitize_sensitive_data
from ..common.provider_runtime import safe_provider_error, unload_local_model
from ..common.validation import numeric_range_error

_processor = ImageProcessor()
_model_client = None


def _client():
    """Lazily built `ModelClient` — importing it costs nothing until captioning runs."""
    global _model_client
    if _model_client is None:
        from ..common.models import ModelClient

        _model_client = ModelClient()
    return _model_client


def _empty_image() -> torch.Tensor:
    return torch.zeros((1, 64, 64, 3), dtype=torch.float32)


# Preview frames are capped well below the training resolution: this output
# exists to eyeball the crops, and a 40-image set at 1024² would hand ComfyUI
# ~500 MB of float32 for that glance. 512 stays useful for spotting a bad crop.
_PREVIEW_MAX_SIDE = 512
MAX_PREVIEW_FRAMES = 16


def _preview_tensor(images: list, size: int) -> torch.Tensor:
    """Letterbox bucketed frames onto square canvases for UI visual validation.

    Capped at MAX_PREVIEW_FRAMES to keep WebSocket payload and UI memory under 50 MB
    even when thousands of dataset images are processed.
    """
    if not images:
        return _empty_image()
    preview_slice = images[:MAX_PREVIEW_FRAMES]
    side = max(64, min(int(size), _PREVIEW_MAX_SIDE))
    frames = [
        np.asarray(bucketing.pad_to_canvas(image, side), dtype=np.float32) / 255.0
        for image in preview_slice
    ]
    return torch.from_numpy(np.stack(frames, axis=0))


def _raise_if_interrupted() -> None:
    """Make Cancel actually stop a long caption batch.

    ComfyUI only tests for interrupts *between* nodes, so without this a
    40-image run keeps firing (billable) provider calls long after the user
    hit Cancel — this is the batch-heaviest node in the pack, so that wait is
    minutes, not seconds. The raised `InterruptProcessingException` derives
    from BaseException, so it travels past `execute()`'s broad `except
    Exception` on its own and stays a cancel rather than a provider error.
    Import stays lazy/defensive, matching `node_cleaner._get_model_management`,
    so the module still imports outside a ComfyUI process (tests, tooling).
    """
    try:
        import comfy.model_management as mm
    except Exception:
        return
    mm.throw_exception_if_processing_interrupted()


def _error(message: str, code: str = "DATASET_ERROR") -> io.NodeOutput:
    error = {"status": "error", "message": message, "error_code": code}
    return io.NodeOutput(_empty_image(), f"❌ {message}", "", error, ui={"fil_dataset": [error]})


def _check_destination(
    dataset_dir: Path, image_dir: Path, caption_extension: str, *, overwrite: bool,
) -> io.NodeOutput | None:
    conflict = writer.destination_conflict(dataset_dir, image_dir, caption_extension, overwrite=overwrite)
    if conflict == "DATASET_FOLDER_CONFLICT":
        return _error(_t("ds_error_folder_conflict", "This dataset name already points to another image folder. Use a new name or restore the existing format and concept settings."), conflict)
    if conflict == "CAPTION_EXTENSION_CONFLICT":
        return _error(_t("ds_error_extension_conflict", "Use the existing caption extension for Append. To change it, use Overwrite or create a dataset with a new name."), conflict)
    return None


def _scalar_settings(values: dict) -> dict:
    settings = {}
    for name, value in values.items():
        if isinstance(value, (list, tuple)):
            if not value:
                continue
            if any(item != value[0] for item in value[1:]):
                raise ValueError(_t(
                    "ds_error_multiple_settings", "{name}: use a single value for the entire dataset."
                ).format(name=name))
            value = value[0]
        settings[name] = value
    return settings


def _caption_source(source, mode, captions) -> str:
    if source != "legacy":
        return source
    if _lazy_link(captions) or any(captioning.manual_caption_parts(captions)):
        return "manual"
    return "trigger" if mode == "none" else "auto"


def _lazy_link(value) -> bool:
    return isinstance(value, (list, tuple)) and len(value) == 1 and value[0] is None


class FiLDatasetForge(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="FiLDatasetForge",
            display_name="📚 LoRA Dataset Forge",
            category=CATEGORY_DATASET,
            description=(
                "📚 FiL LoRA Dataset Forge — turns an image batch or list into a training-ready dataset: "
                "aspect-ratio buckets at the chosen resolution, one LLM caption per image, and a "
                "kohya_ss/sd-scripts (or flat) folder written to disk with a manifest."
            ),
            is_output_node=True,
            is_input_list=True,
            not_idempotent=True,
            inputs=[
                io.Image.Input("image", tooltip=_t("ds_image", "Images to turn into a dataset. The whole batch is processed, one file per frame.")),
                FilProviderConfig.Input("config", optional=True, lazy=True,
                                        tooltip=_t("ds_config", "Provider Loader config. Required for LLM captioning — leave unconnected when captions come from the captions input or caption_mode is 'none'.")),
                io.String.Input("captions", default="", multiline=True, optional=True, lazy=True,
                                tooltip=_t("ds_captions", "Manual captions, one per image, separated by a line containing only '---'. Accepts Optic Scanner output as-is. When filled, no LLM call is made.")),
                io.String.Input("dataset_name", default="my_lora", tooltip=_t("ds_name", "Dataset folder name under ComfyUI/output/datasets. Sanitized to a safe path segment.")),
                io.String.Input("trigger_word", default="", tooltip=_t("ds_trigger", "Unique token that activates the LoRA, prepended to every caption (e.g. 'ohwx'). Leave empty for a style LoRA.")),
                io.String.Input("class_token", default="", tooltip=_t("ds_class", "Class the subject belongs to (e.g. 'woman', 'car'). Follows the trigger word in captions and in the kohya folder name.")),
                io.Combo.Input("base_resolution", options=[str(r) for r in bucketing.BASE_RESOLUTIONS], default="1024",
                               tooltip=_t("ds_resolution", "Training resolution. Buckets are built around this area — 1024 for SDXL/Flux, 512-768 for SD 1.5.")),
                io.Combo.Input("layout", options=list(writer.LAYOUTS), default="kohya",
                               tooltip=_t("ds_layout", "kohya: <name>/img/<repeats>_<trigger> <class>/ plus dataset.toml. flat: images and captions directly in <name>/.")),
                io.Int.Input("repeats", default=10, min=1, max=1000, step=1,
                             tooltip=_t("ds_repeats", "Repeats per image per epoch — encoded in the kohya folder name and dataset.toml. Fewer images means more repeats.")),
                io.Combo.Input("caption_mode", options=list(captioning.CAPTION_MODES), default="natural",
                               tooltip=_t("ds_caption_mode", "natural: prose for Flux/SDXL. tags: comma tags for SD 1.5/Pony. hybrid: short comma phrases. none: trigger word only, no LLM call.")),
                io.Combo.Input("crop_mode", options=list(bucketing.CROP_MODES), default="center",
                               tooltip=_t("ds_crop_mode", "How the frame is cropped into its bucket. entropy keeps the most detailed region instead of the middle.")),
                io.Boolean.Input("dry_run", default=False, label_on="Dry run", label_off="Write",
                                 tooltip=_t("ds_dry_run", "Plan crops and file names without calling the caption provider or writing files.")),
                io.Combo.Input("write_mode", options=list(writer.WRITE_MODES), default="append", advanced=True,
                               tooltip=_t("ds_write_mode", "Append continues numbering. Overwrite replaces the previous export after the new files are ready.")),
                io.Int.Input("caption_max_words", default=60, min=4, max=400, step=1, advanced=True,
                             tooltip=_t("ds_caption_words", "Hard word limit per caption. Captions longer than this are truncated.")),
                io.Combo.Input("caption_language", options=LANGUAGES, default="en", advanced=True,
                               tooltip=_t("ds_caption_lang", "Caption language. Trainers expect English unless the base model was trained otherwise.")),
                io.String.Input("dont_caption", default="", multiline=True, optional=True, advanced=True,
                                tooltip=_t("ds_dont_caption", "Invariants the captions must never mention (e.g. 'her face, red hair'). These belong to the trigger word — describing them stops the LoRA from learning them.")),
                io.String.Input("caption_instruction", default="", multiline=True, optional=True, advanced=True,
                                tooltip=_t("ds_caption_instruction", "Extra instruction appended to every caption request.")),
                io.Int.Input("bucket_step", default=64, min=8, max=256, step=8, advanced=True,
                             tooltip=_t("ds_bucket_step", "Bucket side divisor. 64 is the kohya default and fits SD/SDXL/Flux latents.")),
                io.Combo.Input("caption_extension", options=list(writer.CAPTION_EXTENSIONS), default=".txt", advanced=True,
                               tooltip=_t("ds_caption_ext", "Extension of the caption sidecar files. kohya defaults to .txt.")),
                io.Combo.Input("image_format", options=list(writer.IMAGE_FORMATS), default="png", advanced=True,
                               tooltip=_t("ds_image_format", "png keeps the crop lossless; jpg saves disk space on large sets.")),
                io.Int.Input("jpg_quality", default=95, min=50, max=100, step=1, advanced=True,
                             tooltip=_t("ds_jpg_quality", "JPEG quality when image_format is jpg. Below ~90 the artifacts start training too.")),
                io.Int.Input("seed", default=-1, min=-1, max=999999999999, advanced=True,
                             tooltip=_t("ds_seed", "Provider-side caption seed. -1 lets the provider pick one; a fixed value makes captions reproducible.")),
                io.Combo.Input("caption_source", options=list(captioning.CAPTION_SOURCES), default="legacy",
                               optional=True, advanced=True, socketless=True,
                               tooltip=_t("ds_caption_source", "Use automatic captions, manual captions, or just the trigger and class.")),
            ],
            outputs=[
                io.Image.Output(display_name="preview", tooltip="Bucketed frames letterboxed onto a square canvas so the batch can be previewed. The files on disk keep their real bucket size."),
                io.String.Output(display_name="report", tooltip="Human-readable summary: buckets, captions, warnings, target path."),
                io.String.Output(display_name="dataset_path", tooltip="Absolute path of the dataset folder that was written."),
                FilDict.Output(display_name="manifest", tooltip="Full manifest dict — per-image bucket, crop, caption and hash."),
            ],
            search_aliases=["lora", "dataset", "training", "caption", "bucket", "kohya"],
            # Captioning reports progress per image, which needs the node's own
            # id. It has to be declared to be there at all.
            hidden=[io.Hidden.unique_id],
        )

    @classmethod
    def validate_inputs(cls, image=None, config=None, captions="", **kwargs):
        # First, and regardless of `config`: taking `**kwargs` here switches off
        # ComfyUI's own min/max check for every input on this node, so the range
        # the schema declares is only enforced if we do it (common/validation.py).
        settings = _scalar_settings({"config": config, **kwargs})
        out_of_range = numeric_range_error(cls, settings)
        if out_of_range:
            return out_of_range
        config = settings.get("config")
        if (settings.get("dry_run") or config is None or
                _caption_source(settings.get("caption_source", "legacy"),
                                settings.get("caption_mode", "natural"), captions) != "auto"):
            return True
        if not isinstance(config, dict):
            return _t("ds_error_config_type", "Connect a valid config from Provider Loader.")
        if not is_valid_model_name(config.get("model", "")):
            return _t("ds_error_invalid_model", "Select a valid model in Provider Loader.")
        return True

    @classmethod
    def fingerprint_inputs(cls, **kwargs) -> Any:
        # Check reads the current destination. Each Save is a new write, even
        # when ComfyUI can reuse all of the upstream inputs.
        return float("nan")

    @classmethod
    def check_lazy_status(cls, config=None, captions="", dry_run=False, caption_source="legacy",
                          caption_mode="natural", **kwargs) -> list[str]:
        settings = _scalar_settings({
            "dry_run": dry_run, "caption_source": caption_source, "caption_mode": caption_mode,
        })
        if settings["dry_run"]:
            return []
        source = _caption_source(settings["caption_source"], settings["caption_mode"], captions)
        if source == "manual" and _lazy_link(captions):
            return ["captions"]
        if source == "auto" and _lazy_link(config):
            return ["config"]
        return []

    @classmethod
    def execute(cls, image=None, captions="", **inputs) -> io.NodeOutput:
        try:
            settings = _scalar_settings(inputs)
        except ValueError as exc:
            return _error(str(exc), "MULTIPLE_SETTINGS")
        out_of_range = numeric_range_error(cls, settings)
        if out_of_range:
            return _error(out_of_range, "INVALID_SETTINGS")
        return cls._execute_dataset(image=image, captions=captions, **settings)

    @classmethod
    def _execute_dataset(cls, image=None, config=None, captions="", dataset_name="my_lora",
                trigger_word="", class_token="", base_resolution="1024", layout="kohya",
                repeats=10, caption_mode="natural", crop_mode="center", dry_run=False,
                write_mode="append", caption_max_words=60, caption_language="en",
                dont_caption="", caption_instruction="", bucket_step=64,
                caption_extension=".txt", image_format="png", jpg_quality=95, seed=-1,
                caption_source="legacy", **kwargs) -> io.NodeOutput:
        batches = image if isinstance(image, (list, tuple)) else (image,)
        frame_count = sum(batch.shape[0] for batch in batches if isinstance(batch, torch.Tensor))
        if not frame_count:
            return _error(_t("ds_error_no_image", "Connect images to build a dataset."), "NO_IMAGE")

        try:
            base = int(base_resolution)
        except (TypeError, ValueError):
            base = 1024

        dataset_dir, image_dir = writer.resolve_dirs(
            dataset_name, layout=layout, repeats=int(repeats),
            trigger_word=trigger_word, class_token=class_token,
        )
        overwrite = write_mode == "overwrite"
        error = _check_destination(dataset_dir, image_dir, caption_extension, overwrite=overwrite)
        if error is not None:
            return error

        source = _caption_source(caption_source, caption_mode, captions)
        manual_deferred = source == "manual" and dry_run and _lazy_link(captions)
        manual_parts = captioning.manual_caption_parts(captions) if source == "manual" else []
        if source == "manual" and not any(manual_parts) and not dry_run:
            return _error(_t("ds_error_no_captions", "Enter or connect manual captions."), "NO_CAPTIONS")
        if source == "auto" and not dry_run:
            error = cls._caption_preflight(config)
            if error is not None:
                return error

        buckets = bucketing.generate_buckets(base, step=int(bucket_step))
        cropped, crop_meta = [], []
        for batch in batches:
            if not isinstance(batch, torch.Tensor):
                continue
            for index in range(batch.shape[0]):
                _raise_if_interrupted()
                frame = comfy_image_to_pil(batch[index:index + 1])
                bucket = bucketing.pick_bucket(frame.width, frame.height, buckets)
                fitted, meta = bucketing.fit_to_bucket(frame, bucket, crop_mode)
                cropped.append(fitted)
                crop_meta.append(meta)

        if source == "manual":
            caption_source = "manual"
            raw_captions = captioning.split_manual_captions(captions, frame_count)
        elif source == "trigger" or dry_run:
            caption_source = "trigger_only" if source == "trigger" else "auto_pending"
            raw_captions = [""] * frame_count
        else:
            try:
                raw_captions = cls._caption_all(
                    cropped, config,
                    mode="natural" if caption_mode == "none" else caption_mode, language=caption_language,
                    max_words=int(caption_max_words), class_token=class_token,
                    dont_caption=dont_caption, extra_instruction=caption_instruction,
                    # Hidden inputs never arrive as execute() arguments on V3
                    # nodes — the executor fills `cls.hidden` on the class
                    # clone it runs, so that is where the node id lives.
                    seed=int(seed), unique_id=cls.hidden.unique_id,
                )
            except FiLError as exc:
                return _error(sanitize_sensitive_data(exc.message), exc.code)
            except Exception as exc:
                return _error(safe_provider_error(exc), "UNKNOWN_ERROR")
            caption_source = f"llm:{config.get('provider', '')}"

        preview = _preview_tensor(cropped, base)

        def items():
            for img, caption, meta in zip(cropped, raw_captions, crop_meta, strict=True):
                _raise_if_interrupted()
                text = captioning.apply_trigger(caption, trigger_word, class_token)
                yield writer.DatasetItem(image=img, caption=text, bucket=img.size, meta=meta)

        with writer.dataset_write(dataset_dir, image_dir, dry_run=dry_run) as staged:
            error = _check_destination(dataset_dir, image_dir, caption_extension, overwrite=overwrite)
            if error is not None:
                return error
            old_files = writer.existing_dataset_files(image_dir, caption_extension) if overwrite else []
            removed = [path.name for path in old_files]
            start_index = 1 if overwrite else writer.next_index(image_dir)
            records = writer.write_dataset(
                items(), staged / image_dir.relative_to(dataset_dir),
                caption_extension=caption_extension, image_format=image_format,
                jpg_quality=int(jpg_quality), start_index=start_index, dry_run=dry_run,
            )
            previous = [] if overwrite else writer.load_previous_records(
                dataset_dir, image_dir, {record["file"] for record in records}
            )
            provider_used = config if caption_source.startswith("llm:") else {}
            manifest = writer.build_manifest(
                previous + records, dataset_dir=dataset_dir, image_dir=image_dir, layout=layout,
                base_resolution=base, buckets=buckets, repeats=int(repeats),
                trigger_word=trigger_word, class_token=class_token,
                caption_source=caption_source,
                provider=provider_used.get("provider", ""), model=provider_used.get("model", ""),
            )
            manifest["dry_run"] = bool(dry_run)
            if dry_run and (caption_source == "auto_pending" or manual_deferred):
                manifest["captions_deferred"] = True
            if removed:
                manifest["removed_files"] = removed

            if not dry_run:
                toml_text = ""
                if layout == "kohya":
                    tokens = (writer.sanitize_token(trigger_word), writer.sanitize_token(class_token))
                    toml_text = writer.build_dataset_toml(
                        image_dir, resolution=base, repeats=int(repeats),
                        caption_extension=caption_extension, class_tokens=" ".join(filter(None, tokens)),
                    )
                sidecars = writer.write_sidecars(staged, manifest, toml_text)
                manifest["sidecars"] = {
                    key: (dataset_dir / Path(path).name).as_posix() for key, path in sidecars.items()
                }
                _raise_if_interrupted()
                writer.publish_dataset(staged, dataset_dir, old_files)

        missing = 0 if caption_source in {"auto_pending", "trigger_only"} or manual_deferred else sum(
            not caption.strip() for caption in raw_captions
        )
        report = cls._build_report(manifest, records, dry_run=dry_run, removed=removed, added=len(records), missing=missing)
        sizes = sorted({f"{record['bucket'][0]}×{record['bucket'][1]}" for record in records})
        summary = {
            "status": "checked" if dry_run else "saved",
            "frames": len(records), "total": manifest["image_count"], "sizes": sizes,
            "path": manifest["image_dir"], "source": source, "write_mode": write_mode,
            "upscaled": sum(bool(record.get("upscaled")) for record in records),
            "missing_captions": missing,
            "manual_count": len(manual_parts), "manual_deferred": manual_deferred, "removed": len(removed),
        }
        return io.NodeOutput(preview, report, dataset_dir.as_posix(), manifest, ui={"fil_dataset": [summary]})

    # ── internals ──────────────────────────────────────────────────────────

    @classmethod
    def _caption_preflight(cls, config) -> io.NodeOutput | None:
        if not isinstance(config, dict) or not config.get("provider"):
            return _error(_t(
                "ds_error_no_provider",
                "Connect Provider Loader for automatic captions, enter manual captions, or choose Trigger only.",
            ), "NO_CONFIG")
        model = normalize_model_name(config.get("model", ""))
        if not is_valid_model_name(model):
            return _error(_t("ds_error_invalid_model", "Select a valid model in Provider Loader."), "INVALID_MODEL")
        if not is_model_vision_capable(config.get("provider", ""), model):
            return _error(_t(
                "ds_error_no_vision", "Model '{model}' does not support image analysis."
            ).format(model=model), "VISION_NOT_AVAILABLE")
        return None

    @classmethod
    def _caption_all(cls, images, config, *, mode, language, max_words, class_token,
                     dont_caption, extra_instruction, seed, unique_id) -> list[str]:
        class _LazyBase64Sequence:
            def __init__(self, imgs, proc):
                self._imgs = imgs
                self._proc = proc

            def __len__(self) -> int:
                return len(self._imgs)

            def __getitem__(self, idx: int) -> str:
                return self._proc.to_base64(self._imgs[idx])

        with _processor.with_max_side(config.get("max_image_side", 1024)) as processor:
            lazy_images = _LazyBase64Sequence(images, processor)

            raw_max_tokens = config.get("max_tokens")
            max_tokens = None if raw_max_tokens in (0, None) else raw_max_tokens

            # The V3 backend (common.progress) carries the frame the caption LLM
            # is looking at right now to the UI alongside the bar; on hosts old
            # enough to only have the legacy ProgressBar the preview is dropped.
            progress = FilProgress(len(lazy_images), unique_id)

            def on_progress(index: int, total: int) -> None:
                _raise_if_interrupted()
                progress.update(index, preview=images[index])
                try:
                    import comfy.model_management as mm
                    mm.soft_empty_cache()
                except Exception:
                    pass

            provider = config.get("provider", "ollama")
            model = normalize_model_name(config.get("model", ""))
            try:
                return captioning.caption_batch(
                    _client(), lazy_images,  # type: ignore[arg-type]
                    provider=provider,
                    model=model,
                    on_progress=on_progress,
                    mode=mode, language=language, max_words=max_words,
                    class_token=class_token, dont_caption=dont_caption,
                    extra_instruction=extra_instruction,
                    temperature=config.get("temperature", 0.4),
                    seed=seed, max_tokens=max_tokens,
                    timeout=config.get("timeout"),
                    rate_limit_ms=config.get("rate_limit_ms", 100),
                )
            finally:
                if bool(config.get("unload_llm", False)):
                    unload_local_model(provider, model)
                try:
                    import comfy.model_management as mm
                    mm.soft_empty_cache()
                except Exception:
                    pass

    @classmethod
    def _build_report(cls, manifest: dict, records: list[dict], *, dry_run: bool,
                      removed: list[str], added: int, missing: int) -> str:
        histogram = manifest["bucket_histogram"]
        total = manifest["image_count"]
        written = str(added) if added == total else _t(
            "ds_report_total", "{added} ({total} in the dataset)"
        ).format(added=added, total=total)
        caption_source = manifest["caption_source"]
        if caption_source == "manual":
            caption_label = _t("dsf_manual", "Manual")
        elif caption_source == "trigger_only":
            caption_label = _t("dsf_trigger", "Trigger only")
        else:
            caption_label = _t("dsf_auto", "Auto")
        if manifest.get("model"):
            caption_label += f" ({manifest['model']})"
        lines = [
            ("🧪 " + _t("ds_report_check", "DRY RUN — no files written") if dry_run
             else "✅ " + _t("dsf_saved", "Dataset saved")),
            f"📁 {manifest['image_dir']}",
            "🖼 " + _t(
                "ds_report_frames", "Images: {written} · resolution {resolution} · layout {layout}"
            ).format(written=written, resolution=manifest["base_resolution"], layout=manifest["layout"]),
            "📐 " + _t("ds_report_buckets", "Buckets: {buckets}").format(
                buckets=", ".join(f"{size}×{count}" for size, count in sorted(histogram.items()))
            ),
            "✍️ " + _t("ds_report_captions", "Captions: {source}").format(source=caption_label),
        ]
        if added > MAX_PREVIEW_FRAMES:
            lines.append("👁️ " + _t("ds_report_preview", "Preview: first {limit} of {added} images in this run").format(
                limit=MAX_PREVIEW_FRAMES, added=added
            ))
        if manifest["layout"] == "kohya":
            repeats = manifest["repeats"]
            lines.append("🔁 " + _t("ds_report_repeats", "Repeats: {repeats} · samples per epoch: {samples}").format(
                repeats=repeats, samples=repeats * total
            ))
        if removed:
            replacement = (
                _t("dsf_replacing", "Existing image and caption files to replace: {count}") if dry_run
                else _t("ds_report_replaced", "Previous image and caption files replaced: {count}")
            )
            lines.append("🧹 " + replacement.format(count=len(removed)))

        upscaled = manifest["upscaled_count"]
        if upscaled:
            lines.append("⚠️ " + _t("dsf_upscaled", "Images enlarged to fit their bucket: {count}").format(count=upscaled))
        if caption_source == "auto_pending":
            lines.append(_t("dsf_auto_pending", "Automatic captions will be generated on Save."))
        elif manifest.get("captions_deferred"):
            lines.append(_t("dsf_manual_pending", "Captions from the connected input will be read on Save."))
        elif missing:
            lines.append("⚠️ " + _t("dsf_missing_captions", "Images without a description: {count}").format(count=missing))
        if total < 10:
            lines.append("⚠️ " + _t("ds_report_small_dataset", "Fewer than 10 images. A LoRA often benefits from 15–30."))

        if records and not manifest.get("captions_deferred"):
            lines.append("")
            lines.append(_t("ds_report_example", "— example —"))
            first = records[0]
            caption = first["caption"] or _t("ds_report_empty", "(empty)")
            lines.append(f"{first['file']}: {caption}")
        return "\n".join(lines)
