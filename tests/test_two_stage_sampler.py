from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
import torch

from FiL_Design_ImageMind.common import two_stage_sampling as sampling
from FiL_Design_ImageMind.nodes.node_two_stage_sampler_v2 import FiLTwoStageSamplerV2


def test_exact_boundary_and_monotonic_tail():
    head, tail = sampling.split_schedules(torch.tensor([10., 7., 4., 1., 0.]),
                                          torch.tensor([10., 8., 6., 3., 0.]), 50)
    assert float(head[-1]) == float(tail[0]) == 4
    assert (tail[1:] < tail[:-1]).all()
    assert float(tail[-1]) == 0


def test_auto_budget_picks_nearest_valid_schedule_split():
    first = torch.tensor([10., 9., 8., 7., 6., 5., 4., 3., 2., 1., 0.])
    second = torch.tensor([10., 9., 8., 7., 6., 5., 4., 3., 2., 1., 0.])
    head, tail, end, start, actual, percent = sampling.split_schedules_for_budget(first, second, 12)
    assert actual == (len(head) - 1) + (len(tail) - 1)
    assert actual <= 12
    assert float(head[-1]) == float(tail[0])
    assert (tail[1:] < tail[:-1]).all()
    assert percent == pytest.approx(end / 10 * 100)
    assert start >= 1


@pytest.mark.parametrize("values", [[1., 2., 0.], [1., float('nan'), 0.], [1., -1., 0.], [1., .5]])
def test_bad_schedule_rejected(values):
    with pytest.raises(ValueError):
        sampling.validate_schedule(torch.tensor(values))


def test_incompatible_sigma_range_rejected():
    with pytest.raises(ValueError, match="range"):
        sampling.split_schedules(torch.tensor([10., 8., 4., 0.]), torch.tensor([3., 2., 0.]), 30)


class Format:
    spacial_downscale_ratio = 8
    latent_channels = 4
    latent_dimensions = 2

    def process_in(self, x):
        return x

    def process_out(self, x):
        return x


def model(fmt=None):
    return SimpleNamespace(load_device="cpu", get_model_object=lambda _: fmt or Format())


def params():
    return dict(stage1_model=model(), stage2_model=model(), positive="P", negative="N",
                latent={"samples": torch.zeros(1, 4, 8, 12), "batch_index": [0],
                        "noise_mask": torch.ones(1, 64, 96)}, seed=42, handoff_percent=50,
                stage1_steps=4, stage1_cfg=4., stage1_sampler_name="euler", stage1_scheduler="normal",
                stage2_steps=4, stage2_cfg=1., stage2_sampler_name="euler", stage2_scheduler="normal")


@pytest.mark.parametrize("resize", [False, True])
def test_handoff_noise_and_conditioning(monkeypatch, resize):
    calls = []
    monkeypatch.setattr(sampling, "sigma_schedule", lambda *args: torch.tensor([10., 7., 4., 1., 0.]))

    def capture(m, latent, sigmas, **kwargs):
        calls.append((latent, sigmas.clone(), kwargs))
        out = latent.copy()
        out["samples"] = latent["samples"] + 1
        return out

    monkeypatch.setattr(sampling, "sample_stage", capture)
    inputs = params()
    inputs.update(stage2_positive="P2", stage2_negative="N2")
    if resize:
        inputs.update(final_width=192, final_height=128)
    result, middle, report = sampling.run_two_stage(**inputs)
    assert len(calls) == 2
    assert calls[0][2]["add_noise"] is True
    assert calls[1][2]["add_noise"] is resize
    assert calls[1][2]["positive"] == "P2"
    assert calls[1][2]["negative"] == "N2"  # CFG=1 does not erase it.
    assert float(calls[0][1][-1]) == (0 if resize else 4)
    assert float(calls[1][1][0]) == 4
    assert tuple(middle["samples"].shape[-2:]) == (8, 12)
    assert tuple(result["samples"].shape[-2:]) == ((16, 24) if resize else (8, 12))
    assert result["batch_index"] == [0]
    assert result["noise_mask"] is inputs["latent"]["noise_mask"]
    assert torch.count_nonzero(inputs["latent"]["samples"]) == 0
    assert json.loads(report)["stage2_actual_steps"] == 2


@pytest.mark.parametrize("percent,stage", [(0, 2), (100, 1)])
def test_endpoint_uses_only_active_model(monkeypatch, percent, stage):
    calls = []
    monkeypatch.setattr(sampling, "sigma_schedule", lambda *args: torch.tensor([2., 1., 0.]))
    monkeypatch.setattr(sampling, "sample_stage", lambda m, latent, sigmas, **kw: calls.append(m) or latent)
    inputs = params()
    inputs["handoff_percent"] = percent
    inputs[f"stage{3-stage}_model"] = None
    result, middle, report = sampling.run_two_stage(**inputs)
    assert calls == [inputs[f"stage{stage}_model"]]
    assert json.loads(report)["active_stages"] == [stage]
    if stage == 2:
        assert middle is inputs["latent"]


def test_incompatible_latent_formats_rejected_before_sampling():
    inputs = params()
    class DifferentFormat(Format):
        latent_channels = 16
    inputs["stage2_model"] = model(DifferentFormat())
    with pytest.raises(ValueError, match="latent format"):
        sampling.run_two_stage(**inputs)


@pytest.mark.parametrize("handoff_percent, expected_negative", [(0, "ZERO"), (100, "N")])
def test_zero_negative_applies_only_when_stage2_is_active(monkeypatch, handoff_percent, expected_negative):
    import nodes

    captured = []
    zero_calls = []

    def zero_out(self, negative):
        zero_calls.append(negative)
        return ("ZERO",)

    monkeypatch.setattr(sampling, "sigma_schedule", lambda *args: torch.tensor([2., 1., 0.]))
    monkeypatch.setattr(nodes.ConditioningZeroOut, "zero_out", zero_out)
    monkeypatch.setattr(sampling, "sample_stage", lambda m, latent, sigmas, **kw: captured.append(kw["negative"]) or latent)
    inputs = params()
    inputs.update(handoff_percent=handoff_percent, zero_negative_stage2=True, stage2_negative="N2")
    sampling.run_two_stage(**inputs)
    assert captured == [expected_negative]
    assert zero_calls == (["N2"] if handoff_percent == 0 else [])


def test_sample_api_retains_partial_sigma_and_mask(monkeypatch):
    import comfy.sample
    import latent_preview
    captured = {}
    noise_args = []
    inputs = params()
    monkeypatch.setattr(comfy.sample, "fix_empty_latent_channels", lambda m, x, *args: x)
    monkeypatch.setattr(comfy.sample, "prepare_noise", lambda x, seed, batch: noise_args.append((seed, batch)) or torch.ones_like(x))
    monkeypatch.setattr(latent_preview, "prepare_callback", lambda *args: None)

    def capture(*args, **kwargs):
        captured.update(kwargs)
        return args[8]

    monkeypatch.setattr(comfy.sample, "sample", capture)
    sigmas = torch.tensor([10., 4.])
    sampling.sample_stage(inputs["stage1_model"], inputs["latent"], sigmas, seed=42, cfg=4.,
                          sampler_name="euler", scheduler="normal", positive="P", negative="N", add_noise=True)
    assert noise_args == [(42, [0])]
    assert captured["force_full_denoise"] is False
    assert torch.equal(captured["sigmas"], sigmas)
    assert captured["noise_mask"] is inputs["latent"]["noise_mask"]


def test_schema_and_execute(monkeypatch):
    schema = FiLTwoStageSamplerV2.define_schema()
    assert schema.node_id == "FiLTwoStageSamplerV2"
    input_ids = [item.id for item in schema.inputs]
    assert input_ids[-2:] == ["settings_mode", "auto_profile"]
    assert next(item for item in schema.inputs if item.id == "settings_mode").default == "manual"
    assert next(item for item in schema.inputs if item.id == "auto_profile").default == "maximum_detail"
    monkeypatch.setattr(sampling, "run_two_stage", lambda **kwargs: ("FINAL", "MIDDLE", "{}"))
    result = FiLTwoStageSamplerV2.execute()
    assert result[0] == "FINAL"
    assert result[1] == "MIDDLE"
    from comfy_execution.graph_utils import ExecutionBlocker
    assert json.loads(result[2])["image_status"] == "unavailable_no_vae"
    assert isinstance(result[3], ExecutionBlocker)


def test_image_decodes_final_latent_with_matching_vae(monkeypatch):
    from FiL_Design_ImageMind.common import sampling as shared_sampling

    final_latent = {"samples": torch.ones(1, 4, 8, 8)}
    intermediate = {"samples": torch.zeros(1, 4, 8, 8)}
    image = torch.ones(1, 64, 64, 3)
    vae = object()
    monkeypatch.setattr(sampling, "run_two_stage", lambda **kwargs: (final_latent, intermediate, "{}"))
    calls = []

    def decode(actual_vae, latent):
        calls.append((actual_vae, latent))
        return image

    monkeypatch.setattr(shared_sampling, "_decode", decode)
    result = FiLTwoStageSamplerV2.execute(vae=vae)
    assert calls == [(vae, final_latent)]
    assert result[0] is final_latent
    assert result[1] is intermediate
    assert result[3] is image
    assert json.loads(result[2])["image_status"] == "decoded"
    schema = FiLTwoStageSamplerV2.define_schema()
    assert [output.display_name for output in schema.outputs] == ["latent", "stage1_latent", "report", "image"]
    assert next(item for item in schema.inputs if item.id == "vae").optional


def test_without_vae_skips_decode(monkeypatch):
    from FiL_Design_ImageMind.common import sampling as shared_sampling

    monkeypatch.setattr(sampling, "run_two_stage", lambda **kwargs: ("FINAL", "MIDDLE", "{}"))

    def fail(*args, **kwargs):
        raise AssertionError("Decoding must not run without VAE")

    monkeypatch.setattr(shared_sampling, "_decode", fail)
    from comfy_execution.graph_utils import ExecutionBlocker
    assert isinstance(FiLTwoStageSamplerV2.execute()[3], ExecutionBlocker)


@pytest.mark.parametrize("method", ["auto", "latent2rgb", "taesd", "none"])
def test_live_preview_override_and_restore(monkeypatch, method):
    from comfy.cli_args import args, LatentPreviewMethod

    monkeypatch.setattr(args, "preview_method", LatentPreviewMethod.NoPreviews)
    observed = []

    def prepare(*call_args, **kwargs):
        observed.append(args.preview_method)
        return "CALLBACK"

    import latent_preview
    monkeypatch.setattr(latent_preview, "prepare_callback", prepare)
    assert sampling.prepare_stage_callback(model(), 4, method) == "CALLBACK"
    assert observed == [LatentPreviewMethod.from_string(method)]
    assert args.preview_method is LatentPreviewMethod.NoPreviews


def test_preview_restored_after_sampling_error(monkeypatch):
    from comfy.cli_args import args, LatentPreviewMethod

    monkeypatch.setattr(args, "preview_method", LatentPreviewMethod.Latent2RGB)

    def fail(*a, **kwargs):
        assert args.preview_method is LatentPreviewMethod.Auto
        raise RuntimeError("sampling failed")

    import latent_preview
    monkeypatch.setattr(latent_preview, "prepare_callback", fail)
    with pytest.raises(RuntimeError, match="sampling failed"):
        sampling.prepare_stage_callback(model(), 4, "auto")
    assert args.preview_method is LatentPreviewMethod.Latent2RGB


def test_format_subclass_with_same_conversion_is_allowed():
    class DerivedFormat(Format):
        pass
    assert sampling.check_latent_compatibility(Format(), DerivedFormat()) == "latent_probe_match_unverified_model_pair"


def test_same_class_different_conversion_rejected():
    from comfy.latent_formats import SD15
    with pytest.raises(ValueError, match="conversion"):
        sampling.check_latent_compatibility(SD15(0.1), SD15(0.2))


def test_krea_wan21_native_single_frame_image_supported():
    from comfy.latent_formats import Wan21
    assert sampling.check_latent_compatibility(Wan21(), Wan21()) == "latent_probe_match_unverified_model_pair"
    latent = {"samples": torch.zeros(1, 16, 1, 8, 12)}
    assert sampling.target_size(latent, model(Wan21()), 192, 0) == (24, 16)
    resized = sampling.resize_latent(latent, (24, 16), "bilinear")
    assert resized["samples"].shape == (1, 16, 1, 16, 24)
    with pytest.raises(ValueError, match="video"):
        sampling.target_size({"samples": torch.zeros(1, 16, 2, 8, 12)}, model(Wan21()), 0, 0)


@pytest.mark.parametrize("percent,resize,state", [(0, False, "input"), (0, True, "input"),
                                                   (100, True, "clean"), (50, False, "residual_noise"),
                                                   (50, True, "clean")])
def test_report_explains_state_steps_and_dimensions(monkeypatch, percent, resize, state):
    monkeypatch.setattr(sampling, "sigma_schedule", lambda *args: torch.tensor([10., 7., 4., 1., 0.]))
    monkeypatch.setattr(sampling, "sample_stage", lambda m, latent, sigmas, **kw: latent)
    inputs = params()
    inputs["handoff_percent"] = percent
    if resize:
        inputs.update(final_width=192, final_height=0)
    result, middle, report = sampling.run_two_stage(**inputs)
    data = json.loads(report)
    assert data["stage1_latent_state"] == state
    assert data["stage1_latent_is_clean"] is (state == "clean")
    if state == "input":
        assert middle is inputs["latent"]
    assert data["total_actual_steps"] == data["stage1_actual_steps"] + data["stage2_actual_steps"]
    assert data["resize_ignored"] is (percent == 100 and resize)
    assert data["final_pixel_size"]["width"] == result["samples"].shape[-1] * 8
    assert data["final_pixel_size"]["height"] == result["samples"].shape[-2] * 8


def test_auto_profile_uses_schedule_budget_and_ignores_manual_endpoint(monkeypatch):
    calls = []
    monkeypatch.setattr(sampling, "sigma_schedule", lambda *args: torch.tensor([10., 7., 4., 1., 0.]))
    monkeypatch.setattr(sampling, "sample_stage", lambda m, latent, sigmas, **kw: calls.append((sigmas.clone(), kw)) or latent)
    inputs = params()
    inputs.update(settings_mode="auto", auto_profile="maximum_detail", handoff_percent=100,
                  stage1_cfg=90., stage1_sampler_name="ddim", stage1_scheduler="normal",
                  stage2_cfg=70., stage2_sampler_name="ddim", stage2_scheduler="normal")
    _, _, report = sampling.run_two_stage(**inputs)
    data = json.loads(report)
    assert len(calls) == 2
    assert data["active_stages"] == [1, 2]
    assert data["settings_mode"] == "auto"
    assert data["auto_profile"] == "maximum_detail"
    assert data["target_actual_steps"] == sampling.AUTO_STEP_BUDGETS["maximum_detail"]
    assert data["total_actual_steps"] == data["stage1_actual_steps"] + data["stage2_actual_steps"]
    assert data["selected_handoff_percent"] is not None
    assert [call[1]["cfg"] for call in calls] == [3.5, 1.0]
    assert [call[1]["sampler_name"] for call in calls] == ["euler", "euler"]
    assert [call[1]["scheduler"] for call in calls] == ["simple", "simple"]
    assert data["resolved_stage_settings"]["1"] == {
        "schedule_steps": 4, "cfg": 3.5, "sampler": "euler", "scheduler": "simple"
    }


def test_auto_maximum_detail_scales_resolution_and_matches_tested_step_split(monkeypatch):
    schedules = []
    stages = []

    def make_schedule(_model, steps, *_args):
        schedules.append(steps)
        return torch.linspace(1., 0., steps + 1)

    def capture(_model, latent, sigmas, **kwargs):
        stages.append((len(sigmas) - 1, kwargs["cfg"], kwargs["sampler_name"]))
        return latent

    monkeypatch.setattr(sampling, "sigma_schedule", make_schedule)
    monkeypatch.setattr(sampling, "sample_stage", capture)
    inputs = params()
    inputs.update(settings_mode="auto", auto_profile="maximum_detail", stage1_steps=52,
                  stage2_steps=8, final_width=0, final_height=0)
    result, _, report = sampling.run_two_stage(**inputs)
    data = json.loads(report)
    assert schedules == [52, 12]
    assert [(steps, cfg, name) for steps, cfg, name in stages] == [(10, 3.5, "euler"), (10, 1.0, "euler")]
    assert data["total_actual_steps"] == 20
    assert data["stage1_actual_steps"] == 10
    assert data["stage2_actual_steps"] == 10
    assert data["resolved_stage_settings"]["2"]["schedule_steps"] == 12
    assert data["auto_resolution_scale"] == 2.0
    assert data["resolved_target_pixel_size"] == {"width": 192, "height": 128}
    assert tuple(result["samples"].shape[-2:]) == (16, 24)


@pytest.mark.parametrize("profile,scale", [("fast", 1.0), ("balanced", 1.5), ("maximum_detail", 2.0)])
def test_auto_resolution_profiles_keep_input_aspect_ratio(monkeypatch, profile, scale):
    monkeypatch.setattr(sampling, "sigma_schedule", lambda _model, steps, *_args: torch.linspace(1., 0., steps + 1))
    monkeypatch.setattr(sampling, "sample_stage", lambda _model, latent, _sigmas, **_kwargs: latent)
    inputs = params()
    inputs.update(settings_mode="auto", auto_profile=profile, final_width=0, final_height=0)
    result, _, report = sampling.run_two_stage(**inputs)
    data = json.loads(report)
    assert data["auto_resolution_scale"] == scale
    assert data["resolved_target_pixel_size"]["width"] == result["samples"].shape[-1] * 8
    assert data["resolved_target_pixel_size"]["height"] == result["samples"].shape[-2] * 8
    assert result["samples"].shape[-1] / result["samples"].shape[-2] == pytest.approx(12 / 8)


def test_manual_profile_defaults_preserve_legacy_endpoint(monkeypatch):
    calls = []
    monkeypatch.setattr(sampling, "sigma_schedule", lambda *args: torch.tensor([2., 1., 0.]))
    monkeypatch.setattr(sampling, "sample_stage", lambda m, latent, sigmas, **kw: calls.append(m) or latent)
    inputs = params()
    inputs["handoff_percent"] = 100
    sampling.run_two_stage(**inputs)
    assert calls == [inputs["stage1_model"]]


def test_executor_blocks_image_consumer_but_keeps_latent(monkeypatch):
    import asyncio
    import execution
    import nodes
    from comfy_execution.graph_utils import ExecutionBlocker

    latent = {"samples": torch.zeros(1, 4, 8, 8)}
    monkeypatch.setattr(sampling, "run_two_stage", lambda **kw: (latent, latent, "{}"))
    output_data, _, _, _ = asyncio.run(execution.get_output_data(
        "test", "sampler", FiLTwoStageSamplerV2, {}))
    result = [items[0] for items in output_data]
    observed = []
    monkeypatch.setattr(nodes.SaveImage, "save_images", lambda *a, **kw: observed.append("save"))
    outputs = asyncio.run(execution._async_map_node_over_list(
        "test", "save", nodes.SaveImage(), {"images": [result[3]]}, "save_images"))
    assert isinstance(outputs[0], ExecutionBlocker)
    assert observed == []
    assert result[0] is latent

    from FiL_Design_ImageMind.common import sampling as shared
    image = torch.zeros(1, 64, 64, 3)
    monkeypatch.setattr(shared, "_decode", lambda *a, **kw: image)
    decoded, _, _, _ = asyncio.run(execution.get_output_data(
        "test", "sampler", FiLTwoStageSamplerV2, {"vae": [object()]}))
    asyncio.run(execution._async_map_node_over_list(
        "test", "save", nodes.SaveImage(), {"images": decoded[3]}, "save_images"))
    assert observed == ["save"]


def test_decode_failure_is_not_hidden(monkeypatch):
    from FiL_Design_ImageMind.common import sampling as shared
    monkeypatch.setattr(sampling, "run_two_stage", lambda **kw: ({}, {}, "{}"))
    def fail(*a, **kw):
        raise RuntimeError("VAE decode failed")
    monkeypatch.setattr(shared, "_decode", fail)
    with pytest.raises(RuntimeError, match="VAE decode failed"):
        FiLTwoStageSamplerV2.execute(vae=object())


@pytest.mark.parametrize("method,expect_frames", [("auto", True), ("none", False)])
def test_real_wan_preview_callbacks_on_both_stages(monkeypatch, method, expect_frames):
    import comfy.sample
    import comfy.utils
    from comfy.cli_args import args, LatentPreviewMethod
    from comfy.latent_formats import Wan21

    fmt = Wan21()
    m = SimpleNamespace(load_device=torch.device("cpu"), model=SimpleNamespace(latent_format=fmt),
                        get_model_object=lambda _: fmt)
    frames, stages = [], []
    monkeypatch.setattr(args, "preview_method", LatentPreviewMethod.NoPreviews)
    monkeypatch.setattr(comfy.utils, "PROGRESS_BAR_HOOK", lambda current, total, preview, **kw: frames.append(preview))
    monkeypatch.setattr(sampling, "sigma_schedule", lambda *a: torch.tensor([10., 7., 4., 1., 0.]))

    def sample(*call_args, **kw):
        assert args.preview_method is LatentPreviewMethod.NoPreviews
        x = call_args[8]
        for step in range(call_args[2]):
            kw["callback"](step, x, x, call_args[2])
        stages.append(call_args[2])
        return x

    monkeypatch.setattr(comfy.sample, "sample", sample)
    inputs = params()
    inputs.update(stage1_model=m, stage2_model=m, preview_method=method)
    sampling.run_two_stage(**inputs)
    assert stages == [2, 2]
    assert len(frames) == 4
    assert all((frame is not None) is expect_frames for frame in frames)
    if expect_frames:
        assert frames[0][0] == "JPEG"
        assert frames[0][1].size == (12, 8)


def test_preview_setting_restored_before_sampling_interrupt(monkeypatch):
    import comfy.sample
    import latent_preview
    from comfy.cli_args import args, LatentPreviewMethod
    from comfy.model_management import InterruptProcessingException

    monkeypatch.setattr(args, "preview_method", LatentPreviewMethod.NoPreviews)
    monkeypatch.setattr(latent_preview, "prepare_callback", lambda *a: None)
    monkeypatch.setattr(comfy.sample, "fix_empty_latent_channels", lambda m, x, *a: x)
    def interrupt(*a, **kw):
        assert args.preview_method is LatentPreviewMethod.NoPreviews
        raise InterruptProcessingException()
    monkeypatch.setattr(comfy.sample, "sample", interrupt)
    with pytest.raises(InterruptProcessingException):
        sampling.sample_stage(model(), params()["latent"], torch.tensor([2., 1.]),
                              seed=1, cfg=1, sampler_name="euler", scheduler="normal",
                              positive="P", negative="N", add_noise=True)
    assert args.preview_method is LatentPreviewMethod.NoPreviews


def test_taesd_missing_decoder_uses_real_latent_rgb_fallback(monkeypatch, caplog):
    import folder_paths
    import comfy.utils
    from comfy.latent_formats import Wan21
    from comfy.cli_args import args, LatentPreviewMethod

    fmt = Wan21()
    m = SimpleNamespace(load_device=torch.device("cpu"), model=SimpleNamespace(latent_format=fmt))
    frames = []
    monkeypatch.setattr(args, "preview_method", LatentPreviewMethod.NoPreviews)
    monkeypatch.setattr(folder_paths, "get_filename_list", lambda name: [])
    monkeypatch.setattr(comfy.utils, "PROGRESS_BAR_HOOK", lambda value, total, preview, **kw: frames.append(preview))
    callback = sampling.prepare_stage_callback(m, 1, "taesd")
    assert args.preview_method is LatentPreviewMethod.NoPreviews
    x = torch.zeros(1, 16, 1, 8, 12)
    callback(0, x, x, 1)
    assert frames[0][1].size == (12, 8)
    assert "could not find" in caplog.text
