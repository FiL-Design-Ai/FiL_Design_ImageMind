from __future__ import annotations

from types import SimpleNamespace

import pytest

from FiL_Design_ImageMind.common import sampling
from FiL_Design_ImageMind.nodes.node_ksampler import FiLKSampler


def _ideogram_model(ref_channels=512):
    config = SimpleNamespace(
        unet_config={"image_model": "ideogram4", "ref_in_channels": ref_channels},
        latent_format=SimpleNamespace(spacial_downscale_ratio=16),
    )
    return SimpleNamespace(model=SimpleNamespace(model_config=config), load_device="cpu")


def test_ideogram46_auto_schedule_and_override(monkeypatch):
    import torch
    from comfy_extras.nodes_ideogram4 import ideogram4_sigmas

    calls = []

    def capture(model, **kwargs):
        calls.append(kwargs["sigmas"])
        return kwargs["latent"]

    monkeypatch.setattr(sampling, "sample_unified", capture)
    options = dict(model=_ideogram_model(), steps=12, scheduler="simple",
                   latent={"samples": torch.zeros(1, 128, 186, 88)})
    _run_advanced(**options)
    assert torch.equal(calls[-1], ideogram4_sigmas(12, 1408, 2976, 1.25, 2.25, 0.25))
    _run_advanced(**options, denoise=0.5, start_at_step=2)
    assert torch.equal(calls[-1], ideogram4_sigmas(24, 1408, 2976, 1.25, 2.25, 0.25)[14:])
    manual = torch.tensor([1.0, 0.2, 0.0])
    _run_advanced(**options, sigmas=manual)
    assert torch.equal(calls[-1], manual)
    options["model"] = _ideogram_model(None)
    _run_advanced(**options)
    assert calls[-1] is None


def test_auto_hires_uses_guider_model_and_never_resamples_ideogram46(monkeypatch):
    import torch

    calls = []
    model = _ideogram_model()
    guider = SimpleNamespace(model_patcher=model, sample=lambda: None)
    script = {"hiresfix": {"upscale_type": "auto", "pixel_upscaler": "skin.pth",
                           "upscale_by": 1.25, "iterations": 2}}

    def capture(m, **kwargs):
        calls.append(m)
        return kwargs["latent"]

    monkeypatch.setattr(sampling, "sample_unified", capture)
    monkeypatch.setattr(sampling, "_decode", lambda vae, latent, tiled: latent["samples"])
    monkeypatch.setattr(sampling, "_encode", lambda vae, image, tiled: {"samples": image})
    monkeypatch.setattr(sampling, "_pixel_upscale", lambda image, name, scale: calls.append((name, scale)) or image)
    options = dict(guider=guider, positive=None, negative=None, script=script,
                   latent={"samples": torch.zeros(1, 128, 8, 8)})
    with pytest.raises(ValueError, match="connect a VAE"):
        _run_advanced(**options)
    _run_advanced(**options, vae=object())
    assert calls == [model, ("skin.pth", 1.25)]
    assert script["hiresfix"]["upscale_type"] == "auto"
    assert sampling.hiresfix_mode(script["hiresfix"], _ideogram_model(None)) == "latent"
    assert sampling.hiresfix_mode(script["hiresfix"], object()) == "latent"
    for mode in ("latent", "pixel", "both"):
        assert sampling.hiresfix_mode({"upscale_type": mode}, model) == mode


def test_ideogram46_hires_recalculates_schedule_after_each_upscale(monkeypatch):
    import torch
    from comfy_extras.nodes_ideogram4 import ideogram4_sigmas

    calls = []

    def capture(model, **kwargs):
        calls.append(kwargs["sigmas"])
        return kwargs["latent"]

    monkeypatch.setattr(sampling, "sample_unified", capture)
    sampling.apply_hiresfix(
        {"iterations": 2, "upscale_by": 2.0, "hires_steps": 6, "denoise": 0.5},
        model=_ideogram_model(), positive=[], negative=[], vae=None,
        latent={"samples": torch.zeros(1, 128, 16, 8)}, base_seed=35,
        cfg=1.0, sampler_name="euler", scheduler="simple",
    )
    assert len(calls) == 2
    for schedule, width in zip(calls, (256, 512), strict=True):
        assert torch.equal(schedule, ideogram4_sigmas(12, width, width * 2, 1.25, 2.25, 0.25)[-7:])


def _inputs_by_id(schema):
    return {getattr(i, "id", None): i for i in schema.inputs}


def test_denoised_output_is_appended_to_the_original_six_outputs():
    schema = FiLKSampler.GET_SCHEMA()
    assert [o.display_name for o in schema.outputs] == [
        "model", "positive", "negative", "latent", "vae", "image", "denoised_output",
    ]


def test_exposes_full_sampler_and_scheduler_lists():
    schema = FiLKSampler.GET_SCHEMA()
    inputs = _inputs_by_id(schema)
    # Should mirror comfy's full built-in lists, not a hardcoded subset.
    import comfy.samplers

    options = inputs["sampler_name"].options
    assert options.count("linear/euler") == 1
    assert [s for s in options if s != "linear/euler"] == list(comfy.samplers.KSampler.SAMPLERS)
    assert inputs["scheduler"].options == list(comfy.samplers.KSampler.SCHEDULERS)
    assert len(inputs["sampler_name"].options) > 5
    assert len(inputs["scheduler"].options) > 3


def test_is_output_node_for_preview():
    schema = FiLKSampler.GET_SCHEMA()
    assert schema.is_output_node is True


def test_vae_and_script_are_optional():
    inputs = _inputs_by_id(FiLKSampler.GET_SCHEMA())
    assert inputs["vae"].optional is True
    assert inputs["script"].optional is True


def test_external_inputs_are_optional_and_match_sampler_custom_advanced():
    from comfy_extras.nodes_custom_sampler import SamplerCustomAdvanced

    inputs = _inputs_by_id(FiLKSampler.GET_SCHEMA())
    native = _inputs_by_id(SamplerCustomAdvanced.GET_SCHEMA())
    for name in ("sampler", "sigmas", "noise", "guider", "latent_image"):
        field = inputs["latent" if name == "latent_image" else name]
        assert field.optional is True
        assert type(field) is type(native[name])


def test_full_external_chain_matches_native_sampler_outputs(monkeypatch):
    import torch
    from comfy.samplers import sampler_object
    from comfy_extras.nodes_custom_sampler import Noise_RandomNoise, SamplerCustomAdvanced

    model = SimpleNamespace(model=SimpleNamespace(process_latent_out=lambda x0: x0 * 2))
    sigmas = torch.tensor([2.0, 0.8, 0.3])
    sampler = sampler_object("euler")
    noise = Noise_RandomNoise(123)
    mask = torch.ones(1, 4, 4)
    latent = {"samples": torch.ones(1, 4, 4, 4), "noise_mask": mask, "batch_index": [2]}

    def sample(noise_tensor, latent_image, sampler_input, sigmas_input, *, denoise_mask, callback, seed, **kwargs):
        assert sampler_input is sampler
        assert torch.equal(sigmas_input, sigmas)
        assert denoise_mask is mask
        assert seed == 123

        def capture(payload):
            callback(payload["i"], payload["denoised"], payload["x"], len(sigmas_input) - 1)

        return sampler_input.sampler_function(
            lambda x, sigma, **extra: x * 0.25, noise_tensor + latent_image,
            sigmas_input, callback=capture, disable=True,
        )

    guider = SimpleNamespace(model_patcher=model, sample=sample)
    monkeypatch.setattr("comfy.sample.fix_empty_latent_channels", lambda model, latent, *args: latent)

    def preview_callback(preview_model, steps, x0_output):
        assert preview_model is model
        assert steps == 2

        def capture(step, x0, x, total_steps):
            x0_output["x0"] = x0

        return capture

    monkeypatch.setattr("latent_preview.prepare_callback", preview_callback)
    expected = SamplerCustomAdvanced.execute(noise, guider, sampler, sigmas, latent)
    actual = FiLKSampler.execute(
        seed=456, steps=20, cfg=9.0, latent=latent,
        noise=noise, guider=guider, sampler=sampler, sigmas=sigmas, vae_decode="false",
    )
    assert actual[0] is model
    assert torch.equal(actual[3]["samples"], expected[0]["samples"])
    assert torch.equal(actual[6]["samples"], expected[1]["samples"])
    assert not torch.equal(actual[3]["samples"], actual[6]["samples"])
    assert actual[3]["noise_mask"] is actual[6]["noise_mask"] is mask


def test_external_sigmas_use_the_local_sampler_and_are_protected_from_mutation(monkeypatch):
    import torch
    import comfy.samplers

    model = SimpleNamespace(load_device="cpu", model_options={})
    latent = {"samples": torch.zeros(1, 4, 4, 4)}
    sigmas = torch.tensor([1.0, 0.4])
    stock_sampler = comfy.samplers.sampler_object("euler")

    def sample(model_arg, noise, positive, negative, cfg, device, sampler, schedule, **kwargs):
        assert (model_arg, positive, negative, cfg, device) == (model, "P", "N", 2.0, "cpu")
        assert sampler.sampler_function is stock_sampler.sampler_function
        assert schedule is not sigmas
        assert torch.equal(schedule, sigmas)
        assert kwargs["seed"] == 42
        schedule[-1] = 0.001
        return noise

    monkeypatch.setattr("comfy.sample.fix_empty_latent_channels", lambda model, latent, *args: latent)
    monkeypatch.setattr("comfy.samplers.sample", sample)
    monkeypatch.setattr("latent_preview.prepare_callback", lambda *args: None)
    actual = FiLKSampler.execute(model, 42, 20, 2.0, "euler", "normal", "P", "N", latent, sigmas=sigmas)
    expected_noise = comfy.sample.prepare_noise(latent["samples"], 42)
    assert torch.equal(actual[3]["samples"], expected_noise)
    assert actual[6] is actual[3]
    assert torch.equal(sigmas, torch.tensor([1.0, 0.4]))


def test_external_sigmas_with_leftover_noise_cannot_feed_hiresfix():
    import torch

    with pytest.raises(ValueError, match="HighRes Fix needs a base schedule that ends at zero"):
        FiLKSampler.execute(
            model="MODEL", positive="P", negative="N", latent={"samples": "L"},
            sigmas=torch.tensor([1.0, 0.4]), script={"hiresfix": {}},
        )


@pytest.mark.parametrize("final_sigma,expected", [(0.4, 1.0), (0.0, 2.0)])
def test_partial_schedule_decodes_clean_prediction_without_changing_latent(monkeypatch, final_sigma, expected):
    import torch

    def sample(*args, x0_output, **kwargs):
        x0_output["x0"] = torch.tensor(1.0)
        return {"samples": torch.tensor(2.0)}

    monkeypatch.setattr(sampling, "sample_unified", sample)
    monkeypatch.setattr(sampling, "_decode", lambda vae, latent, tiled: latent["samples"])
    monkeypatch.setattr("FiL_Design_ImageMind.nodes.node_ksampler._preview_saver", None)
    model = SimpleNamespace(model=SimpleNamespace(process_latent_out=lambda x: x))
    out = FiLKSampler.execute(model=model, positive="P", negative="N", vae="V", latent={"samples": "input"},
                             sigmas=torch.tensor([1.0, final_sigma]))
    assert out[3]["samples"] == 2.0
    assert out[5] == expected


def test_external_guider_can_run_pixel_only_hires_without_conditioning(monkeypatch):
    monkeypatch.setattr(sampling, "sample_unified", lambda *args, **kw: {"samples": "base"})
    monkeypatch.setattr(sampling, "apply_hiresfix", lambda *args, **kw: ({"samples": "upscaled"}, []))
    out = FiLKSampler.execute(guider=SimpleNamespace(sample=lambda: None, model_patcher=object()),
                             latent={"samples": "source"}, script={"hiresfix": {"upscale_type": "pixel"}})
    assert out[3]["samples"] == "upscaled"


def test_advanced_widgets_are_appended_with_legacy_defaults():
    fields = FiLKSampler.GET_SCHEMA().inputs[-4:]
    assert all(field.optional for field in fields)
    assert [(field.id, field.default) for field in fields] == [
        ("add_noise", True), ("start_at_step", 0), ("end_at_step", -1), ("keep_leftover_noise", True),
    ]


def _run_advanced(**overrides):
    import torch

    return FiLKSampler.execute(**{
        "model": SimpleNamespace(load_device="cpu", model_options={}),
        "seed": 7, "steps": 20, "cfg": 1.0, "sampler_name": "euler",
        "scheduler": "normal", "positive": [], "negative": [],
        "latent": {"samples": torch.zeros(1, 4, 2, 2)}, "vae_decode": "false",
        **overrides,
    })


@pytest.mark.parametrize("external_noise", [False, True])
def test_continue_without_noise_keeps_seed_mask_and_guider(monkeypatch, external_noise):
    import torch
    from comfy.cli_args import args
    from comfy.samplers import sampler_object

    def unexpected(*args, **kwargs):
        pytest.fail("No initial noise, variation or partial decode expected")

    previous = args.preview_method
    sampler = sampler_object("euler")
    mask = torch.ones(1, 2, 2)
    latent = {"samples": torch.ones(1, 4, 2, 2), "noise_mask": mask, "batch_index": [2]}
    noise = SimpleNamespace(seed=42, generate_noise=unexpected) if external_noise else None
    counts = []

    def sample(initial, samples, solver, sigmas, *, seed, denoise_mask, **kwargs):
        assert args.preview_method == previous
        assert seed == (42 if external_noise else 7)
        assert solver is sampler and denoise_mask is mask
        assert torch.count_nonzero(initial) == 0
        torch.testing.assert_close(sigmas, torch.tensor([0.75, 0.5]))
        return samples

    monkeypatch.setattr("comfy.sample.fix_empty_latent_channels", lambda model, x, *args: x)
    monkeypatch.setattr("latent_preview.prepare_callback", lambda model, steps, out: counts.append(steps))
    monkeypatch.setattr(sampling, "_prepare_noise", unexpected)
    monkeypatch.setattr(sampling, "_decode", unexpected)
    guider = SimpleNamespace(model_patcher=object(), sample=sample)
    result = _run_advanced(
        latent=latent, model=None, guider=guider, noise=noise, sampler=sampler,
        sigmas=torch.tensor([1.0, 0.75, 0.5, 0.0]), add_noise=False, start_at_step=1, end_at_step=2,
        preview_method="none", vae="V", vae_decode="true",
        script={"noise_control": {"add_seed_noise": True, "weight": 0.5}},
    )
    assert counts == [1]
    assert result[3]["batch_index"] == [2]
    assert result[5].shape == (1, 1, 1, 3)
    assert result[6] is result[3]


@pytest.mark.parametrize("keep, expected", [(True, [0.8, 0.4, 0.2]), (False, [0.8, 0.4, 0.0])])
def test_external_sigmas_range_overrides_scheduler_and_preserves_input(monkeypatch, keep, expected):
    import torch

    sigmas = torch.tensor([1.0, 0.8, 0.4, 0.2, 0.1])
    original = sigmas.clone()
    captured: dict = {}

    def sample(model, **kwargs):
        captured.update(kwargs)
        return kwargs["latent"]

    monkeypatch.setattr(sampling, "sample_unified", sample)
    _run_advanced(sigmas=sigmas, start_at_step=1, end_at_step=3,
                  keep_leftover_noise=keep, scheduler="unused", denoise=0.0, steps=1)

    torch.testing.assert_close(captured["sigmas"], torch.tensor(expected))
    torch.testing.assert_close(sigmas, original)
    assert captured["sigmas"].data_ptr() != sigmas[1:].data_ptr()


@pytest.mark.parametrize(
    "key, value, message",
    [
        ("sigmas", [[1.0, 0.0]], "sigmas"),
        ("sigmas", [1.0], "sigmas"),
        ("sigmas", [1.0, float("nan")], "sigmas"),
        ("sigmas", [float("inf"), 0.0], "sigmas"),
        ("sigmas", [1.0, -0.1], "sigmas"),
        ("sigmas", [0.4, 0.4, 0.0], "sigmas"),
        ("sigmas", [0.1, 0.5, 0.0], "sigmas"),
        ("start_at_step", 3, "start_at_step"),
        ("end_at_step", 3, "end_at_step"),
        ("sampler_name", "dpm_adaptive", "chooses its own sigma points"),
        ("sampler_name", "dpm_fast", "chooses its own sigma points"),
    ],
)
def test_invalid_advanced_ranges_fail_before_sampling(key, value, message):
    import torch

    params = {"sigmas": torch.tensor([1.0, 0.4, 0.0]),
              key: torch.tensor(value) if key == "sigmas" else value}
    with pytest.raises(ValueError, match=message):
        _run_advanced(**params)


@pytest.mark.parametrize("mode", ["zero_span", "zero_denoise", "empty_sigmas"])
def test_empty_advanced_pass_returns_original_latent_without_sampling(monkeypatch, mode):
    import torch

    def unexpected(*args, **kwargs):
        pytest.fail("An empty pass must skip diffusion and HighRes Fix")

    latent = {"samples": torch.zeros(1, 4, 2, 2), "noise_mask": torch.ones(1, 2, 2)}
    monkeypatch.setattr(sampling, "sample_unified", unexpected)
    monkeypatch.setattr(sampling, "apply_hiresfix", unexpected)
    options = {
        "zero_span": {"sigmas": torch.tensor([1.0, 0.4, 0.0]), "start_at_step": 1, "end_at_step": 1},
        "zero_denoise": {"denoise": 0.0, "add_noise": False},
        "empty_sigmas": {"sigmas": torch.empty(0)},
    }
    result = _run_advanced(latent=latent, script={"hiresfix": {}}, **options[mode])
    assert result[3] is latent


@pytest.mark.parametrize("scaling", ["EPS", "CONST"])
@pytest.mark.parametrize("external_schedule", [False, True])
def test_euler_twenty_steps_match_eight_plus_twelve_with_stock_sigma_scaling(monkeypatch, scaling, external_schedule):
    import comfy.model_sampling
    import comfy.sample
    import comfy.samplers
    import latent_preview
    import torch

    model_sampling = getattr(comfy.model_sampling, scaling)()
    model_sampling.sigmas = torch.linspace(0.01, 1.0, 1000)
    model_sampling.sigma_max = 1.0
    model = SimpleNamespace(load_device="cpu", model_options={},
                            get_model_object=lambda name: model_sampling)

    class Guider:
        inner_model = SimpleNamespace(model_sampling=model_sampling)
        model_patcher = SimpleNamespace(model=inner_model)
        cfg = 1.0

        def __call__(self, latent, sigma, **kwargs):
            return latent * 0.6 + sigma.reshape(-1, 1, 1, 1) * 0.1

    def sample(model, noise, positive, negative, cfg, device, sampler, sigmas,
               *, latent_image, callback, denoise_mask, seed, **kwargs):
        return sampler.sample(Guider(), sigmas, {"seed": seed}, callback, noise,
                              latent_image=latent_image, denoise_mask=denoise_mask, disable_pbar=True)

    monkeypatch.setattr(comfy.sample, "fix_empty_latent_channels", lambda model, latent, *a: latent)
    monkeypatch.setattr(comfy.samplers, "sample", sample)
    monkeypatch.setattr(latent_preview, "prepare_callback", lambda *a: lambda *_: None)
    options = {"sigmas": torch.linspace(1.0, 0.0, 21)} if external_schedule else {"scheduler": "simple"}
    full = _run_advanced(model=model, **options)[3]
    first = _run_advanced(model=model, end_at_step=8, **options)[3]
    second = _run_advanced(model=model, latent=first, add_noise=False, start_at_step=8, **options)[3]
    torch.testing.assert_close(second["samples"], full["samples"], rtol=1e-5, atol=1e-6)


def test_ksampler_passes_tiled_to_hiresfix(monkeypatch):
    captured: dict = {}

    monkeypatch.setattr(sampling, "sample_unified", lambda *a, **kw: {"samples": "BASE"})
    monkeypatch.setattr(sampling, "_decode", lambda vae, latent, tiled=False: "IMAGE")

    def _fake_hiresfix(hf, **kw):
        captured.update(kw)
        return kw["latent"], []

    monkeypatch.setattr(sampling, "apply_hiresfix", _fake_hiresfix)

    FiLKSampler.execute(
        model="MODEL", seed=1, steps=1, cfg=7.0, sampler_name="euler", scheduler="normal",
        positive="P", negative="N", latent={"samples": "L"},
        vae_decode="true (tiled)", vae="VAE",
        script={"hiresfix": {"iterations": 1}},
    )
    assert captured.get("tiled") is True


def test_vae_decode_false_returns_placeholder_image(monkeypatch):
    monkeypatch.setattr(sampling, "sample_unified", lambda *a, **kw: {"samples": "BASE"})

    def _boom(*a, **kw):
        raise AssertionError("_decode must not run when vae_decode is off")

    monkeypatch.setattr(sampling, "_decode", _boom)

    result = FiLKSampler.execute(
        model="MODEL", seed=1, steps=1, cfg=7.0, sampler_name="euler", scheduler="normal",
        positive="P", negative="N", latent={"samples": "L"},
        vae_decode="false", vae=None,
    )
    assert tuple(result[5].shape) == (1, 1, 1, 3)


def test_missing_vae_forces_decode_off_even_if_widget_says_true(monkeypatch):
    monkeypatch.setattr(sampling, "sample_unified", lambda *a, **kw: {"samples": "BASE"})

    def _boom(*a, **kw):
        raise AssertionError("_decode must not run without a connected VAE")

    monkeypatch.setattr(sampling, "_decode", _boom)

    result = FiLKSampler.execute(
        model="MODEL", seed=1, steps=1, cfg=7.0, sampler_name="euler", scheduler="normal",
        positive="P", negative="N", latent={"samples": "L"},
        vae_decode="true", vae=None,
    )
    assert tuple(result[5].shape) == (1, 1, 1, 3)


def test_script_without_hiresfix_key_is_a_noop(monkeypatch):
    monkeypatch.setattr(sampling, "sample_unified", lambda *a, **kw: {"samples": "BASE"})

    def _boom(*a, **kw):
        raise AssertionError("apply_hiresfix must not run without a 'hiresfix' key")

    monkeypatch.setattr(sampling, "apply_hiresfix", _boom)

    result = FiLKSampler.execute(
        model="MODEL", seed=1, steps=1, cfg=7.0, sampler_name="euler", scheduler="normal",
        positive="P", negative="N", latent={"samples": "L"},
        vae_decode="false", script={"other": 1},
    )
    assert result[3] == {"samples": "BASE"}


def test_preview_is_saved_with_the_workflow_attached(monkeypatch):
    """The saved preview must carry `prompt`/`extra_pnginfo` from `cls.hidden`.

    Every other test in this file calls `FiLKSampler.execute()` on the bare
    class, where `cls.hidden` is None. That reaches the preview branch, raises
    `AttributeError` inside it, and the bare `except Exception: pass` in
    node_ksampler.py swallows it — so the whole feature could break in ComfyUI
    and this file would stay green. Measured on 2026-07-29:

        FiLKSampler.hidden        -> None
        FiLKSampler.hidden.prompt -> AttributeError

    Its sibling 🧩 Tile Assembly has had this assertion since the same bug was
    fixed there (tests/test_tile_assembly.py); KSampler never got one. Goes
    through the harness so the executor populates `cls.hidden` for real.
    """
    from FiL_Design_ImageMind.nodes import node_ksampler
    from executor_harness import as_the_executor_calls_it

    seen: dict = {}

    class _FakePreviewSaver:
        def save_images(self, image, prefix, prompt, extra_pnginfo):
            seen["prompt"] = prompt
            seen["extra_pnginfo"] = extra_pnginfo
            return {"ui": {"images": [{"filename": "fake.png"}]}}

    monkeypatch.setattr(sampling, "sample_unified", lambda *a, **kw: {"samples": "BASE"})
    monkeypatch.setattr(sampling, "_decode", lambda vae, latent, tiled=False: "IMAGE")
    monkeypatch.setattr(node_ksampler, "_preview_saver", _FakePreviewSaver())

    execute = as_the_executor_calls_it(FiLKSampler)
    result = execute(
        model="MODEL", seed=1, steps=1, cfg=7.0, sampler_name="euler", scheduler="normal",
        positive="P", negative="N", latent={"samples": "L"},
        vae_decode="true", vae="VAE",
    )

    assert result.ui["images"] == [{"filename": "fake.png"}]
    assert "prompt" in seen, "the preview branch never ran — it was swallowed again"
    assert seen["prompt"] is not None, "preview saved with no workflow attached"


def test_linked_sampler_name_that_is_not_installed_fails_with_a_readable_error(monkeypatch):
    """A wire can hand `sampler_name` any string at all.

    Both combos now expose an input socket (KSAMPLER_SOCKET_INPUTS in
    frontend/src/nodes2/nodes/ksampler.ts). ComfyUI validates a combo's *widget*
    value against the schema, but a linked input is only type-checked, so an
    unknown name reaches comfy.samplers and dies there as a bare KeyError with
    no hint about which field was at fault. Goes through the harness so the
    check is exercised on the same call path the executor uses.
    """
    import pytest

    from executor_harness import as_the_executor_calls_it

    monkeypatch.setattr(sampling, "sample_unified", lambda *a, **kw: {"samples": "BASE"})

    execute = as_the_executor_calls_it(FiLKSampler)
    with pytest.raises(ValueError) as err:
        execute(
            model="MODEL", seed=1, steps=1, cfg=7.0,
            sampler_name="euler_ancestral_typo", scheduler="normal",
            positive="P", negative="N", latent={"samples": "L"}, vae_decode="false",
        )
    message = str(err.value)
    assert "sampler_name" in message
    assert "euler_ancestral_typo" in message
    assert "euler" in message, "the error should list what is actually installed"


def test_linked_scheduler_that_is_not_installed_is_rejected_too(monkeypatch):
    import pytest

    from executor_harness import as_the_executor_calls_it

    monkeypatch.setattr(sampling, "sample_unified", lambda *a, **kw: {"samples": "BASE"})

    execute = as_the_executor_calls_it(FiLKSampler)
    with pytest.raises(ValueError, match="scheduler"):
        execute(
            model="MODEL", seed=1, steps=1, cfg=7.0,
            sampler_name="euler", scheduler="not_a_schedule",
            positive="P", negative="N", latent={"samples": "L"}, vae_decode="false",
        )


def test_installed_sampler_and_scheduler_still_pass_straight_through(monkeypatch):
    """The guard must not become a second, stricter copy of the schema."""
    import comfy.samplers

    from executor_harness import as_the_executor_calls_it

    seen: dict = {}

    def _capture(*_a, **kw):
        seen.update(kw)
        return {"samples": "BASE"}

    monkeypatch.setattr(sampling, "sample_unified", _capture)

    execute = as_the_executor_calls_it(FiLKSampler)
    execute(
        model="MODEL", seed=1, steps=1, cfg=7.0,
        sampler_name=comfy.samplers.KSampler.SAMPLERS[-1],
        scheduler=comfy.samplers.KSampler.SCHEDULERS[-1],
        positive="P", negative="N", latent={"samples": "L"}, vae_decode="false",
    )
    assert seen["sampler_name"] == comfy.samplers.KSampler.SAMPLERS[-1]
    assert seen["scheduler"] == comfy.samplers.KSampler.SCHEDULERS[-1]


def test_missing_latent_raises_clear_error():
    import pytest

    with pytest.raises(ValueError, match="missing required 'latent' input"):
        FiLKSampler.execute(
            model="MODEL", seed=1, steps=1, cfg=7.0,
            sampler_name="euler", scheduler="normal",
            positive="P", negative="N", latent=None, vae_decode="false",
        )


def test_preview_handles_5d_video_tensors(monkeypatch):
    import torch
    from FiL_Design_ImageMind.nodes import node_ksampler
    from executor_harness import as_the_executor_calls_it

    saved_shapes: list[tuple[int, ...]] = []

    class _FakePreviewSaver:
        def save_images(self, image, prefix, prompt, extra_pnginfo):
            saved_shapes.append(tuple(image.shape))
            return {"ui": {"images": [{"filename": "video_frame.png"}]}}

    # 5D Video Tensor: [Batch=1, Frames=4, Height=16, Width=16, Channels=3]
    video_tensor = torch.zeros((1, 4, 16, 16, 3), dtype=torch.float32)

    monkeypatch.setattr(sampling, "sample_unified", lambda *a, **kw: {"samples": "BASE"})
    monkeypatch.setattr(sampling, "_decode", lambda vae, latent, tiled=False: video_tensor)
    monkeypatch.setattr(node_ksampler, "_preview_saver", _FakePreviewSaver())

    execute = as_the_executor_calls_it(FiLKSampler)
    result = execute(
        model="MODEL", seed=1, steps=1, cfg=7.0, sampler_name="euler", scheduler="normal",
        positive="P", negative="N", latent={"samples": "L"},
        vae_decode="true", vae="VAE",
    )

    assert result.ui["images"] == [{"filename": "video_frame.png"}]
    # 5D [1, 4, 16, 16, 3] was folded into 4D [4, 16, 16, 3]
    assert saved_shapes == [(4, 16, 16, 3)]

