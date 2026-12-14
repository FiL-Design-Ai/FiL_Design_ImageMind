"""FiL KSampler — a lean V3 port of efficiency-nodes' KSampler (Efficient).

Samples a latent with the full set of ComfyUI samplers and schedulers, echoes
the model/conditioning/vae through, optionally VAE-decodes a preview, and can
run a HighRes-fix pass when a ``FiLHighResFix`` script is connected.
"""

import logging

from comfy_api.latest import io

from ..common.brand import BRAND, CATEGORY_SAMPLING
from ..common.io_types import FilHiresScript
from ..common.localization import t
from ..common.sampling import LINEAR_EULER, _reject_unknown_choices, _sampler_list

logger = logging.getLogger(f"{BRAND}.KSampler")

# Sampler/scheduler lists are read lazily in define_schema() (not at import
# time) so that custom nodes which extend KSampler.SAMPLERS/SCHEDULERS after
# this module loads — e.g. RES4LYF, Efficiency Nodes — are included.
_PREVIEW_METHODS = ["auto", "latent2rgb", "taesd", "vae_decoded_only", "none"]
_VAE_DECODE = ["true", "true (tiled)", "false"]

try:
    from nodes import PreviewImage as _PreviewImageV1

    _preview_saver = _PreviewImageV1()
except Exception:  # pragma: no cover
    _preview_saver = None


class FiLKSampler(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        samplers, schedulers = _sampler_list()
        samplers.insert(samplers.index("euler") + 1 if "euler" in samplers else len(samplers), LINEAR_EULER)
        return io.Schema(
            node_id="FiLKSampler",
            display_name="⚡ KSampler",
            category=CATEGORY_SAMPLING,
            description="⚡ FiL KSampler — full-featured sampler with every ComfyUI sampler and scheduler, passthrough outputs, built-in preview, and optional HighRes-fix script.",
            inputs=[
                io.Model.Input("model", optional=True, tooltip=t("ks_model", "Diffusion model to sample with.")),
                io.Int.Input("seed", default=0, min=0, max=0xFFFFFFFFFFFFFFFF, control_after_generate=True,
                             tooltip=t("ks_seed", "Noise seed.")),
                io.Int.Input("steps", default=20, min=1, max=10000,
                             tooltip=t("ks_steps", "Number of denoising steps.")),
                io.Float.Input("cfg", default=7.0, min=0.0, max=100.0, step=0.1,
                               tooltip=t("ks_cfg", "Classifier-free guidance scale.")),
                io.Combo.Input("sampler_name", options=samplers, default=samplers[0],
                               tooltip=t("ks_sampler", "Sampling algorithm.")),
                io.Combo.Input("scheduler", options=schedulers, default=schedulers[0],
                               tooltip=t("ks_scheduler", "Noise schedule.")),
                io.Conditioning.Input("positive", optional=True, tooltip=t("ks_positive", "Positive conditioning.")),
                io.Conditioning.Input("negative", optional=True, tooltip=t("ks_negative", "Negative conditioning.")),
                io.Latent.Input("latent", optional=True, tooltip=t("ks_latent", "Latent to denoise.")),
                io.Float.Input("denoise", default=1.0, min=0.0, max=1.0, step=0.01,
                               tooltip=t("ks_denoise", "Denoise strength (1.0 = full).")),
                io.Float.Input("eta", default=1.0, min=0.0, max=100.0, step=0.01,
                               tooltip=t("ks_eta", "Noise multiplier for ancestral/SDE samplers (1.0 = standard, 0.0 = deterministic).")),
                io.Boolean.Input("bongmath", default=True, label_on="ON", label_off="OFF", advanced=True,
                                 tooltip=t("ks_bongmath", "Enable the correction on samplers that implement Bongmath.")),
                io.Combo.Input("preview_method", options=_PREVIEW_METHODS, default="auto",
                               tooltip=t("ks_preview", "How the live sampling preview is rendered.")),
                io.Combo.Input("vae_decode", options=_VAE_DECODE, default="true",
                               tooltip=t("ks_vae_decode", "Decode the result to an IMAGE preview/output. Needs a VAE.")),
                io.Vae.Input("vae", optional=True,
                             tooltip=t("ks_vae", "VAE for decoding the preview/output image.")),
                FilHiresScript.Input("script", optional=True,
                                     tooltip=t("ks_script", "Optional FiL HighRes-fix script to run after sampling.")),
                io.Sigmas.Input("sigmas", optional=True,
                                tooltip=t("ks_sigmas", "External base schedule. DPM fast and DPM adaptive require an internal schedule.")),
                io.Sampler.Input("sampler", optional=True,
                                 tooltip=t("ks_external_sampler", "External sampler and its options for the base pass.")),
                io.Noise.Input("noise", optional=True,
                               tooltip=t("ks_external_noise", "Initial noise and seed supplied by a NOISE node.")),
                io.Guider.Input("guider", optional=True,
                                tooltip=t("ks_external_guider", "External model and guidance for the base pass.")),
                io.Boolean.Input("add_noise", optional=True, default=True, advanced=True,
                                 tooltip=t("ks_add_noise", "Add initial noise before the selected step range.")),
                io.Int.Input("start_at_step", optional=True, default=0, min=0, max=10000, advanced=True,
                             tooltip=t("ks_start_at_step", "First transition in the active sigma schedule, starting at zero.")),
                io.Int.Input("end_at_step", optional=True, default=-1, min=-1, max=10000, advanced=True,
                             tooltip=t("ks_end_at_step", "Stop before this transition. -1 runs to the end.")),
                io.Boolean.Input("keep_leftover_noise", optional=True, default=True, advanced=True,
                                 tooltip=t("ks_keep_leftover_noise", "Keep the final sigma for another sampler. Turn off to end the pass at zero.")),
            ],
            outputs=[
                io.Model.Output("model", display_name="model", tooltip="Passthrough model."),
                io.Conditioning.Output("positive", display_name="positive", tooltip="Passthrough positive conditioning."),
                io.Conditioning.Output("negative", display_name="negative", tooltip="Passthrough negative conditioning."),
                io.Latent.Output("latent", display_name="latent", tooltip="Sampled latent."),
                io.Vae.Output("vae", display_name="vae", tooltip="Passthrough VAE."),
                io.Image.Output("image", display_name="image", tooltip="Decoded image (empty if VAE decode is off)."),
                io.Latent.Output("denoised_output", display_name="denoised_output",
                                 tooltip=t("ks_denoised_output", "Last denoised prediction from the base pass, before HighRes Fix.")),
            ],
            search_aliases=["ksampler", "sampler", "efficient", "sample", "generate", "denoise"],
            hidden=[io.Hidden.prompt, io.Hidden.extra_pnginfo, io.Hidden.unique_id],
            # The node doubles as a preview node; keep it alive even when the
            # IMAGE output is left unconnected so execute() still runs.
            is_output_node=True,
        )

    @staticmethod
    def _empty_image():
        import torch

        return torch.zeros((1, 1, 1, 3), dtype=torch.float32)

    @classmethod
    def execute(cls, model=None, seed=0, steps=20, cfg=7.0, sampler_name="euler", scheduler="normal",
                positive=None, negative=None,
                latent=None, denoise=1.0, eta=1.0, bongmath=True, preview_method="auto", vae_decode="true",
                vae=None, script=None, sigmas=None, sampler=None, noise=None, guider=None,
                add_noise=True, start_at_step=0, end_at_step=-1, keep_leftover_noise=True, **kwargs) -> io.NodeOutput:
        from ..common.sampling import (
            denoised_latent, hiresfix_mode, ideogram46_schedule, resolve_sampling_schedule, sample_unified,
        )

        # `latent_image`/`optional_vae` were renamed to match the outputs they
        # pair with. Workflows saved against the old names address inputs by
        # name in the API format, so keep accepting them.
        if latent is None:
            latent = kwargs.get("latent_image")
        if vae is None:
            vae = kwargs.get("optional_vae")

        if latent is None or not isinstance(latent, dict) or "samples" not in latent:
            raise ValueError("⚡ KSampler: missing required 'latent' input (or latent dictionary has no 'samples').")

        has_hiresfix = isinstance(script, dict) and "hiresfix" in script
        if guider is not None:
            if not callable(getattr(guider, "sample", None)) or getattr(guider, "model_patcher", None) is None:
                raise ValueError("KSampler: guider must be a ComfyUI GUIDER object.")
            model = guider.model_patcher
        elif model is None or positive is None or negative is None:
            raise ValueError("KSampler: connect model, positive and negative, or connect a GUIDER.")
        hires_mode = hiresfix_mode(script["hiresfix"], model) if has_hiresfix else None
        if (hires_mode == "pixel" and script["hiresfix"].get("upscale_type") == "auto"
                and script["hiresfix"].get("iterations", 1) > 0 and vae is None):
            raise ValueError("HighRes Fix: connect a VAE to KSampler for Ideogram 4.6 auto upscale.")
        hires_resamples = hires_mode in ("latent", "both")
        if hires_resamples and (positive is None or negative is None):
            raise ValueError("KSampler: HighRes Fix also needs the positive and negative inputs.")
        if sampler is not None and not callable(getattr(sampler, "sample", None)):
            raise ValueError("KSampler: sampler must be a ComfyUI SAMPLER object.")
        if noise is not None:
            if not callable(getattr(noise, "generate_noise", None)) or not hasattr(noise, "seed"):
                raise ValueError("KSampler: noise must be a ComfyUI NOISE object.")
            seed = noise.seed
        _reject_unknown_choices(
            sampler_name, scheduler, check_sampler=(sampler is None or hires_resamples) and sampler_name != LINEAR_EULER,
            check_scheduler=sigmas is None or hires_resamples,
        )

        method = "euler" if sampler is not None or sampler_name == LINEAR_EULER else sampler_name
        if sigmas is None:
            sigmas = ideogram46_schedule(model, latent, steps, denoise, method)
            if sigmas is not None:
                logger.info("KSampler: Ideogram 4.6 auto SIGMAS (%s steps, denoise=%s)", steps, denoise)
        if (sigmas is not None or denoise == 0 or start_at_step != 0 or end_at_step != -1
                or not keep_leftover_noise or not add_noise):
            sigmas = resolve_sampling_schedule(
                model, steps=steps, sampler_name=method, scheduler=scheduler, denoise=denoise,
                sigmas=sigmas, start_at_step=start_at_step, end_at_step=end_at_step,
                keep_leftover_noise=keep_leftover_noise,
            )
        skip = sigmas is not None and len(sigmas) == 0
        partial = sigmas is not None and not skip and bool(sigmas[-1] > 0)
        if partial and has_hiresfix:
            raise ValueError("KSampler: HighRes Fix needs a base schedule that ends at zero sigma.")

        if vae is None:
            vae_decode = "false"
        # Tiled VAE is an OOM guard for big upscales; it applies to the hires
        # pass's internal decodes/encodes too, not just the final preview.
        # With vae_decode == "false" the hires pass still decodes when it
        # must — just non-tiled (the flag comes only from "true (tiled)").
        tiled = vae_decode == "true (tiled)"

        noise_control = script.get("noise_control") if isinstance(script, dict) else None
        hires_warnings: list[str] = []
        x0_output: dict = {}
        denoised = latent
        if not skip:
            # 1) Base sampling.
            source_latent = latent
            latent = sample_unified(
                model, seed=seed, steps=steps, cfg=cfg,
                sampler_name=sampler_name, scheduler=scheduler,
                positive=positive, negative=negative, latent=latent,
                denoise=denoise, noise_control=noise_control, eta=eta,
                bongmath=bongmath, noise_source=noise, guider=guider, sampler=sampler,
                sigmas=sigmas, x0_output=x0_output, add_noise=add_noise,
                preview_method="none" if preview_method == "vae_decoded_only" else preview_method,
            )
            denoised = denoised_latent(model, source_latent, latent, x0_output.get("x0"))

            # 2) Optional HighRes-fix pass.
            if has_hiresfix:
                from ..common.sampling import apply_hiresfix

                latent, hires_warnings = apply_hiresfix(
                    script["hiresfix"],
                    model=model, positive=positive, negative=negative, vae=vae,
                    latent=latent, base_seed=seed, cfg=cfg,
                    sampler_name=sampler_name, scheduler=scheduler, tiled=tiled,
                    noise_control=noise_control, eta=eta,
                    bongmath=bongmath,
                )
        for msg in hires_warnings:
            # Through the logger, not print: these obey the pack's log level
            # (common/base.py, the /log_level route), which a bare print did not.
            logger.warning("%s", msg)

        # 3) Optional VAE decode + preview.
        ui_data: dict = {"images": []}
        if vae_decode != "false" and not (partial and x0_output.get("x0") is None):
            from ..common.sampling import _decode

            image = _decode(vae, denoised if partial else latent, tiled=tiled)
            if _preview_saver is not None:
                try:
                    # Through `cls.hidden`, not parameters: the V3 executor
                    # never passes a hidden value as an argument, so `prompt`
                    # and `extra_pnginfo` were always None here and the saved
                    # preview carried no workflow.
                    preview_img = image
                    if hasattr(preview_img, "ndim") and preview_img.ndim == 5:
                        b, f, h, w, c = preview_img.shape
                        preview_img = preview_img.reshape(b * f, h, w, c)

                    saved = _preview_saver.save_images(
                        preview_img, "fil.ksampler", cls.hidden.prompt, cls.hidden.extra_pnginfo,
                    )
                    ui_data["images"] = saved["ui"]["images"]
                except Exception as exc:
                    # Still best-effort — a preview is not worth failing a
                    # finished sample over — but no longer silent. This branch
                    # swallowed an AttributeError for as long as `cls.hidden`
                    # was read wrongly, and the only visible symptom was a
                    # preview that stopped appearing.
                    logger.warning("Preview could not be saved (%s); the sample itself is fine.", exc)
        else:
            image = cls._empty_image()

        return io.NodeOutput(model, positive, negative, latent, vae, image, denoised, ui=ui_data)
