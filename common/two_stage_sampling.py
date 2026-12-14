"""Sigma-locked image sampling, adapted from Auryg's Krea two-stage sampler.

Upstream: https://github.com/Auryg/Krea-2-Two-Stage-Sampler
Copyright (c) 2026 Auryg. MIT notice: docs/licenses/Krea-Two-Stage-MIT.txt.
Comfy imports stay lazy, as in the other ImageMind sampling helpers.
"""
from __future__ import annotations

import json
import math

from .sampling import _reject_unknown_choices


AUTO_STEP_BUDGETS = {"fast": 12, "balanced": 16, "maximum_detail": 20}
AUTO_STAGE2_SCHEDULES = {"fast": 8, "balanced": 8, "maximum_detail": 12}
AUTO_RESOLUTION_SCALES = {"fast": 1.0, "balanced": 1.5, "maximum_detail": 2.0}


def validate_schedule(sigmas):
    import torch

    if sigmas.ndim != 1 or len(sigmas) < 2:
        raise ValueError("Two-Stage Sampler: schedule needs at least two sigma values.")
    if not torch.isfinite(sigmas).all() or (sigmas < 0).any():
        raise ValueError("Two-Stage Sampler: sigmas must be finite and non-negative.")
    if (sigmas[1:] >= sigmas[:-1]).any() or float(sigmas[-1]) != 0:
        raise ValueError("Two-Stage Sampler: schedule must decrease strictly to zero.")


def sigma_schedule(model, steps, sampler_name, scheduler):
    import comfy.samplers

    schedule = comfy.samplers.KSampler(
        model, steps=steps, device=model.load_device, sampler=sampler_name,
        scheduler=scheduler, denoise=1.0, model_options=model.model_options,
    ).sigmas.detach().cpu()
    validate_schedule(schedule)
    return schedule


def split_schedules(first, second, handoff_percent):
    """Match the boundary exactly, retaining a strictly decreasing stage 2."""
    validate_schedule(first)
    validate_schedule(second)
    if len(first) < 3 or not 0 < handoff_percent < 100:
        raise ValueError("Two-Stage Sampler: split needs two steps and a handoff between 0 and 100.")
    end = max(1, min(len(first) - 2, round((len(first) - 1) * handoff_percent / 100)))
    boundary = first[end].clone()
    if float(boundary) >= float(second[0]):
        raise ValueError("Two-Stage Sampler: handoff sigma exceeds stage 2 range; move the handoff later.")
    candidates = [i for i in range(1, len(second) - 1)
                  if float(second[i - 1]) > float(boundary) > float(second[i + 1])]
    if not candidates:
        raise ValueError("Two-Stage Sampler: stage 2 has no valid handoff; increase its steps or change the schedule.")
    start = min(candidates, key=lambda i: abs(float(second[i]) - float(boundary)))
    head, tail = first[:end + 1].clone(), second[start:].clone()
    tail[0] = boundary
    validate_schedule(tail)
    return head, tail


def split_schedules_for_budget(first, second, target_steps, preferred_first_fraction=0.625):
    """Choose the closest valid sigma handoff to an executed-step budget.

    Full schedules remain unchanged. The selected boundary is copied from the
    first schedule into stage 2, exactly as in the manual split path.
    """
    validate_schedule(first)
    validate_schedule(second)
    if len(first) < 3 or len(second) < 3:
        raise ValueError("Two-Stage Sampler: automatic handoff needs at least two steps per stage.")
    if not isinstance(target_steps, int) or target_steps < 2:
        raise ValueError("Two-Stage Sampler: automatic step budget must be an integer >= 2.")

    candidates = []
    first_full_steps = len(first) - 1
    second_full_steps = len(second) - 1
    for end in range(1, len(first) - 1):
        boundary_value = float(first[end])
        if boundary_value >= float(second[0]):
            continue
        for start in range(1, len(second) - 1):
            if not float(second[start - 1]) > boundary_value > float(second[start + 1]):
                continue
            first_steps = end
            second_steps = second_full_steps - start
            total_steps = first_steps + second_steps
            # Prefer the tested base/refine split for equal-size runs; keep
            # maximum-detail resizing balanced across its two spatial scales.
            raw_balance = abs(first_steps - round(target_steps * preferred_first_fraction))
            sigma_gap = abs(boundary_value - float(second[start]))
            candidates.append(((abs(total_steps - target_steps), raw_balance, sigma_gap, end, start),
                               end, start, total_steps))
    if not candidates:
        raise ValueError("Two-Stage Sampler: no valid automatic handoff exists for these sigma schedules.")

    _, end, start, actual_steps = min(candidates, key=lambda item: item[0])
    boundary = first[end].clone()
    head, tail = first[:end + 1].clone(), second[start:].clone()
    tail[0] = boundary
    validate_schedule(tail)
    handoff_percent = end / first_full_steps * 100.0
    return head, tail, end, start, actual_steps, handoff_percent


def _latent_length(pixels, latent_scale):
    # ComfyUI image latents conventionally land on an 8-pixel grid.
    grid = math.lcm(latent_scale, 8)
    return max(1, round(pixels / grid)) * grid // latent_scale


def target_size(latent, model, final_width, final_height, auto_scale=None):
    """Final-stage (width, height) in latent units.

    Exact pixel sizes win. One zero keeps the aspect ratio. With both zero the
    input size is kept, unless Auto passes a profile ``auto_scale``.
    """
    samples = latent["samples"]
    if samples.ndim != 4 and not (samples.ndim == 5 and samples.shape[2] == 1):
        raise ValueError("Two-Stage Sampler supports image latents (B,C,H,W) or (B,C,1,H,W); video is not supported.")
    height, width = samples.shape[-2:]
    latent_scale = max(1, int(model.get_model_object("latent_format").spacial_downscale_ratio))
    if auto_scale is not None:
        final_width, final_height = width * latent_scale * auto_scale, height * latent_scale * auto_scale
    if not final_width and not final_height:
        return width, height
    if final_width and final_height:
        return _latent_length(final_width, latent_scale), _latent_length(final_height, latent_scale)
    if final_width:
        target_width = _latent_length(final_width, latent_scale)
        return target_width, max(1, round(height * target_width / width))
    target_height = _latent_length(final_height, latent_scale)
    return max(1, round(width * target_height / height)), target_height


def resize_latent(latent, size, method):
    import comfy.utils

    if tuple(latent["samples"].shape[-2:]) == (size[1], size[0]):
        return latent
    result = latent.copy()
    result["samples"] = comfy.utils.common_upscale(latent["samples"], *size, method, "disabled")
    # noise_mask is retained: ComfyUI resizes it to the target latent at sampling.
    return result


def prepare_stage_callback(model, steps, preview_method):
    import latent_preview
    from comfy.cli_args import args

    previous = args.preview_method
    try:
        latent_preview.set_preview_method(preview_method)
        return latent_preview.prepare_callback(model, steps)
    finally:
        args.preview_method = previous


def check_latent_compatibility(first, second):
    """Check structure and representative public latent conversions, not class names."""
    import torch

    properties = ("latent_channels", "latent_dimensions", "spacial_downscale_ratio")
    for name in properties:
        if getattr(first, name) != getattr(second, name):
            raise ValueError(f"Two-Stage Sampler: incompatible latent format property {name}.")
    channels = first.latent_channels
    probe_shape = (1, channels, *([1] * (first.latent_dimensions - 2)), 2, 2)
    probe = torch.linspace(-1, 1, channels * 4).reshape(probe_shape)
    for operation in ("process_in", "process_out"):
        a, b = getattr(first, operation)(probe.clone()), getattr(second, operation)(probe.clone())
        if a.shape != b.shape or not torch.allclose(a, b, rtol=1e-5, atol=1e-6):
            raise ValueError(f"Two-Stage Sampler: incompatible latent format {operation} conversion.")
    return "latent_probe_match_unverified_model_pair"


def sample_stage(model, latent, sigmas, *, seed, cfg, sampler_name, scheduler,
                 positive, negative, add_noise, preview_method="auto"):
    import torch
    import comfy.sample
    import comfy.utils

    samples = comfy.sample.fix_empty_latent_channels(
        model, latent["samples"], latent.get("downscale_ratio_spacial"),
        latent.get("downscale_ratio_temporal"),
    )
    noise = (comfy.sample.prepare_noise(samples, seed, latent.get("batch_index"))
             if add_noise else torch.zeros_like(samples, device="cpu"))
    steps = len(sigmas) - 1
    result = latent.copy()
    result["samples"] = comfy.sample.sample(
        model, noise, steps, cfg, sampler_name, scheduler, positive, negative,
        samples, denoise=1.0, disable_noise=not add_noise, force_full_denoise=False,
        noise_mask=latent.get("noise_mask"), sigmas=sigmas.to(model.load_device),
        callback=prepare_stage_callback(model, steps, preview_method),
        disable_pbar=not comfy.utils.PROGRESS_BAR_ENABLED, seed=seed,
    )
    result.pop("downscale_ratio_spacial", None)
    result.pop("downscale_ratio_temporal", None)
    return result


def run_two_stage(stage1_model, stage2_model, positive, negative, latent, seed,
                  handoff_percent, stage1_steps, stage1_cfg, stage1_sampler_name,
                  stage1_scheduler, stage2_steps, stage2_cfg, stage2_sampler_name,
                  stage2_scheduler, final_width=0, final_height=0,
                  upscale_method="bislerp", stage2_positive=None, stage2_negative=None,
                  zero_negative_stage2=False, preview_method="auto", settings_mode="manual",
                  auto_profile="maximum_detail"):
    if not isinstance(latent, dict) or "samples" not in latent:
        raise ValueError("Two-Stage Sampler: a LATENT with samples is required.")
    if not math.isfinite(handoff_percent) or not 0 <= handoff_percent <= 100:
        raise ValueError("Two-Stage Sampler: handoff_percent must be between 0 and 100.")
    if settings_mode not in ("manual", "auto"):
        raise ValueError("Two-Stage Sampler: settings_mode must be manual or auto.")
    if auto_profile not in AUTO_STEP_BUDGETS:
        raise ValueError("Two-Stage Sampler: unknown automatic profile.")
    active = ([1] if handoff_percent == 100 else [2] if handoff_percent == 0 else [1, 2]) if settings_mode == "manual" else [1, 2]
    stage2_pos = stage2_positive if stage2_positive is not None else positive
    stage2_neg = stage2_negative if stage2_negative is not None else negative
    if zero_negative_stage2 and 2 in active:
        import nodes

        stage2_neg = nodes.ConditioningZeroOut().zero_out(stage2_neg)[0]
    settings = {
        1: (stage1_model, stage1_steps, stage1_cfg, stage1_sampler_name, stage1_scheduler, positive, negative),
        2: (stage2_model, stage2_steps, stage2_cfg, stage2_sampler_name, stage2_scheduler, stage2_pos, stage2_neg),
    }
    if settings_mode == "auto":
        # Krea 2's established base/refine defaults; schedules stay bounded by
        # the user's stage 1 ceiling and the selected profile budget.
        settings[1] = (stage1_model, stage1_steps, 3.5, "euler", "simple", positive, negative)
        settings[2] = (stage2_model, AUTO_STAGE2_SCHEDULES[auto_profile], 1.0, "euler", "simple", stage2_pos, stage2_neg)
    for index in active:
        model, steps, cfg, name, scheduler, pos, neg = settings[index]
        if steps < 2 or not math.isfinite(cfg) or cfg < 0:
            raise ValueError("Two-Stage Sampler: steps must be >= 2 and CFG finite and non-negative.")
        _reject_unknown_choices(name, scheduler)
    compatibility = "single_stage"
    if len(active) == 2:
        first_format = stage1_model.get_model_object("latent_format")
        second_format = stage2_model.get_model_object("latent_format")
        compatibility = check_latent_compatibility(first_format, second_format)
    final_model = settings[active[-1]][0]
    final_scale = final_model.get_model_object("latent_format").spacial_downscale_ratio
    auto_scale = (AUTO_RESOLUTION_SCALES[auto_profile]
                  if settings_mode == "auto" and not (final_width or final_height) else None)
    size = (target_size(latent, final_model, final_width, final_height, auto_scale) if 2 in active
            else (latent["samples"].shape[-1], latent["samples"].shape[-2]))
    resized = tuple(latent["samples"].shape[-2:]) != (size[1], size[0]) and active != [1]
    schedules = {i: sigma_schedule(*settings[i][:2], *settings[i][3:5]) for i in active}
    full_schedule_lengths = {i: len(schedule) - 1 for i, schedule in schedules.items()}
    handoff_index, stage2_start_index = None, None
    boundary = None
    target_actual_steps = None
    selected_handoff_percent = handoff_percent
    if len(active) == 2:
        if settings_mode == "auto":
            target_actual_steps = AUTO_STEP_BUDGETS[auto_profile]
            first_fraction = 0.5 if auto_profile == "maximum_detail" and resized else 0.625
            schedules[1], schedules[2], handoff_index, stage2_start_index, _, selected_handoff_percent = \
                split_schedules_for_budget(schedules[1], schedules[2], target_actual_steps, first_fraction)
        else:
            schedules[1], schedules[2] = split_schedules(schedules[1], schedules[2], handoff_percent)
            handoff_index = len(schedules[1]) - 1
            stage2_start_index = full_schedule_lengths[2] - (len(schedules[2]) - 1)
        boundary = float(schedules[1][-1])
        if resized:
            # A clean low-res estimate is resized and re-noised at the boundary.
            schedules[1][-1] = 0
    intermediate = latent
    result = latent
    for index in active:
        model, steps, cfg, name, scheduler, pos, neg = settings[index]
        if index == 2:
            result = resize_latent(result, size, upscale_method)
        result = sample_stage(model, result, schedules[index], seed=seed, cfg=cfg,
                              sampler_name=name, scheduler=scheduler, positive=pos, negative=neg,
                              add_noise=index == active[0] or resized, preview_method=preview_method)
        if index == 1:
            intermediate = result
    stage_steps = {i: len(schedules[i]) - 1 if i in schedules else 0 for i in (1, 2)}
    stage1_state = "input" if active == [2] else "clean" if active == [1] or resized else "residual_noise"
    report = json.dumps({
        "settings_mode": settings_mode,
        "auto_profile": auto_profile if settings_mode == "auto" else None,
        "target_actual_steps": target_actual_steps,
        "selected_handoff_percent": selected_handoff_percent if len(active) == 2 else None,
        "resolved_stage_settings": {
            str(i): {"schedule_steps": settings[i][1], "cfg": settings[i][2],
                     "sampler": settings[i][3], "scheduler": settings[i][4]}
            for i in active
        },
        "active_stages": active, "stage1_actual_steps": len(schedules[1]) - 1 if 1 in schedules else 0,
        "stage2_actual_steps": len(schedules[2]) - 1 if 2 in schedules else 0,
        "boundary_sigma": boundary, "resized": resized,
        "noise_mode": "fresh_high_res" if resized else "carry_leftover" if len(active) == 2 else "initial",
        "stage1_latent_is_clean": stage1_state == "clean",
        "stage1_latent_state": stage1_state,
        "compatibility_status": compatibility,
        "total_actual_steps": sum(stage_steps.values()),
        "stage1_schedule_steps": full_schedule_lengths.get(1, 0),
        "stage2_schedule_steps": full_schedule_lengths.get(2, 0),
        "stage1_handoff_index": handoff_index,
        "stage2_start_index": stage2_start_index,
        "stage_sigma_ranges": {str(i): {"start": float(s[0]), "end": float(s[-1])} for i, s in schedules.items()},
        "resize_ignored": active == [1] and bool(final_width or final_height),
        "resolved_target_pixel_size": {"width": size[0] * final_scale, "height": size[1] * final_scale},
        "auto_resolution_scale": auto_scale,
        "resolved_upscale_by": (size[0] / latent["samples"].shape[-1] if active != [1] else None),
        "input_latent_size": {"width": latent["samples"].shape[-1], "height": latent["samples"].shape[-2]},
        "stage1_latent_size": {"width": intermediate["samples"].shape[-1], "height": intermediate["samples"].shape[-2]},
        "final_latent_size": {"width": result["samples"].shape[-1], "height": result["samples"].shape[-2]},
        "final_pixel_size": {"width": result["samples"].shape[-1] * final_scale,
                             "height": result["samples"].shape[-2] * final_scale},
        "output_latent_size": list(result["samples"].shape[-2:]),
    }, indent=2)
    return result, intermediate, report
