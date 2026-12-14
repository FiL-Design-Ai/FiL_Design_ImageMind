"""FiL Ultimate Upscale — V3 ComfyNode.

All-in-one seamless tile diffusion upscaler:
1. High-fidelity pixel super-resolution (AI Upscale Model e.g. DAT-2/ESRGAN or Lanczos).
2. Pixel-space tile synthesis (avoiding latent blending blur and contrast drift).
3. Configurable traversal (Linear / Chess pattern).
4. Boundary Seam Fix passes (Band Pass & Half Tile) for invisible tile edges.
"""
from __future__ import annotations

import logging
from typing import Any

import torch

import comfy.samplers
import comfy.utils
from comfy_api.latest import io

from ..common.brand import CATEGORY_IMAGE
from ..common.localization import t as _t
from ..common import tile_calc
from ..common.upscale_diffusion import run_tile_diffusion_pipeline
from ..common.upscale_mask import prepare_refine_mask, validate_refine_strength

logger = logging.getLogger(__name__)


class FiLUltimateUpscale(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="FiLUltimateUpscale",
            display_name="👑 Ultimate Upscale",
            category=CATEGORY_IMAGE,
            description="Pixel upscale with optional masked tile refinement and seam repair. Diffusion can change details; black mask regions retain the pixel-upscale base.",
            inputs=[
                io.Image.Input(
                    "image",
                    tooltip=_t("uup_image", "Source image to upscale."),
                ),
                io.UpscaleModel.Input(
                    "upscale_model",
                    optional=True,
                    tooltip=_t("uup_upscale_model", "Optional AI upscale model (e.g. 4x-UltraSharp, DAT-2). If omitted, high-order Lanczos resizing is used."),
                ),
                io.Model.Input(
                    "model",
                    optional=True,
                    tooltip=_t("uup_model", "ComfyUI diffusion model for tile detail synthesis. Connect its matching VAE and conditioning; settings and compatibility vary by model family."),
                ),
                io.Conditioning.Input(
                    "positive",
                    optional=True,
                    tooltip=_t("uup_positive", "Positive conditioning for detail enhancement."),
                ),
                io.Conditioning.Input(
                    "negative",
                    optional=True,
                    tooltip=_t("uup_negative", "Negative conditioning."),
                ),
                io.Vae.Input(
                    "vae",
                    optional=True,
                    tooltip=_t("uup_vae", "VAE for tile encoding and decoding."),
                ),
                io.Float.Input(
                    "scale_by",
                    default=2.0,
                    min=1.0,
                    max=8.0,
                    step=0.05,
                    display_mode=io.NumberDisplay.slider,
                    tooltip=_t("uup_scale_by", "Upscale factor multiplier (e.g. 2.0x)."),
                ),
                io.Int.Input(
                    "tile_size",
                    default=1024,
                    min=256,
                    max=4096,
                    step=64,
                    tooltip=_t("uup_tile_size", "Tile width and height in pixels. Choose a size supported by the model and available VRAM."),
                ),
                io.Int.Input(
                    "overlap",
                    default=64,
                    min=16,
                    max=512,
                    step=8,
                    tooltip=_t("uup_overlap", "Overlap between adjacent tiles in pixels. 64-128px provides smooth seamless blending."),
                ),
                io.Float.Input(
                    "denoise",
                    default=0.35,
                    min=0.0,
                    max=1.0,
                    step=0.01,
                    display_mode=io.NumberDisplay.slider,
                    tooltip=_t("uup_denoise", "Sampling denoise. Higher values can redraw skin, lettering and geometry."),
                ),
                io.Int.Input(
                    "steps",
                    default=20,
                    min=1,
                    max=100,
                    tooltip=_t("uup_steps", "Sampling steps for each tile."),
                ),
                io.Float.Input(
                    "cfg",
                    default=6.0,
                    min=0.0,
                    max=30.0,
                    step=0.1,
                    tooltip=_t("uup_cfg", "Classifier-Free Guidance scale."),
                ),
                io.Combo.Input(
                    "sampler_name",
                    options=comfy.samplers.SAMPLER_NAMES,
                    default="euler",
                    tooltip=_t("uup_sampler_name", "Sampling algorithm."),
                ),
                io.Combo.Input(
                    "scheduler",
                    options=comfy.samplers.SCHEDULER_NAMES,
                    default="normal",
                    tooltip=_t("uup_scheduler", "Noise scheduler."),
                ),
                io.Int.Input(
                    "seed",
                    default=0,
                    min=0,
                    max=0xFFFFFFFFFFFFFFFF,
                    control_after_generate=True,
                    tooltip=_t("uup_seed", "Random seed for tile generation."),
                ),
                io.Combo.Input(
                    "traversal_mode",
                    options=["Linear", "Chess"],
                    default="Linear",
                    tooltip=_t("uup_traversal_mode", "Tile traversal order. Chess changes processing order; it does not pass earlier tiles into later ones."),
                ),
                io.Combo.Input(
                    "seam_fix_mode",
                    options=["None", "Band Pass", "Half Tile"],
                    default="None",
                    tooltip=_t("uup_seam_fix_mode", "Optional secondary sampling pass across tile boundaries; results depend on the model and settings."),
                ),
                io.Float.Input(
                    "seam_fix_denoise",
                    default=0.20,
                    min=0.0,
                    max=1.0,
                    step=0.01,
                    display_mode=io.NumberDisplay.slider,
                    tooltip=_t("uup_seam_fix_denoise", "Denoise strength for the seam fix pass."),
                ),
                io.Int.Input(
                    "seam_fix_width",
                    default=64,
                    min=16,
                    max=256,
                    step=8,
                    tooltip=_t("uup_seam_fix_width", "Width in pixels of the seam fix strip."),
                ),
                io.Int.Input(
                    "batch_size",
                    default=1,
                    min=1,
                    max=8,
                    tooltip=_t("uup_batch_size", "Number of tiles to sample concurrently in VRAM."),
                ),
                io.Mask.Input("refine_mask", optional=True,
                              tooltip=_t("uup_refine_mask", "Source-size mask: white allows refinement; black preserves the pixel-upscale base. One mask or one per image.")),
                io.Float.Input("refine_strength", optional=True, default=1.0, min=0.0, max=1.0, step=0.01,
                               display_mode=io.NumberDisplay.slider,
                               tooltip=_t("uup_refine_strength", "Mix refined detail into the pixel-upscale base. Zero skips diffusion; denoise controls sampling separately.")),
            ],
            outputs=[
                io.Image.Output(
                    display_name="image",
                    tooltip="Final upscaled image, including any enabled seam-fix pass.",
                ),
                io.Image.Output(
                    display_name="tiles",
                    tooltip="Batch of tiles after the primary diffusion pass. The final seam-fix pass is applied to `image`, not these tiles.",
                ),
            ],
            search_aliases=["ultimate upscale", "tile upscale", "diffusion upscaler", "tiled upscale", "super resolution"],
        )

    @classmethod
    def execute(
        cls,
        image: torch.Tensor,
        upscale_model: Any = None,
        model: Any = None,
        positive: Any = None,
        negative: Any = None,
        vae: Any = None,
        scale_by: float = 2.0,
        tile_size: int = 1024,
        overlap: int = 64,
        denoise: float = 0.35,
        steps: int = 20,
        cfg: float = 6.0,
        sampler_name: str = "euler",
        scheduler: str = "normal",
        seed: int = 0,
        traversal_mode: str = "Linear",
        seam_fix_mode: str = "None",
        seam_fix_denoise: float = 0.20,
        seam_fix_width: int = 64,
        batch_size: int = 1,
        refine_mask: torch.Tensor | None = None,
        refine_strength: float = 1.0,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        if image is None:
            blank = tile_calc.blank_preview(64, 64)
            return (blank, blank)

        refine_strength = validate_refine_strength(refine_strength)
        if not isinstance(image, torch.Tensor):
            image = torch.from_numpy(image)
        if image.ndim != 4 or any(size == 0 for size in image.shape[:3]) or image.shape[-1] != 3:
            raise ValueError("Ultimate Upscale: image must be a nonempty RGB batch [B, H, W, 3].")
        _, oh, ow, _ = image.shape
        ow, oh = int(ow), int(oh)
        aw = tile_calc.align(ow * scale_by, 64, "ceil")
        ah = tile_calc.align(oh * scale_by, 64, "ceil")
        target_mask = prepare_refine_mask(refine_mask, image, aw, ah)
        use_diffusion = (model is not None and steps > 0 and denoise > 0.0
                         and refine_strength > 0.0
                         and (target_mask is None or bool(torch.any(target_mask > 0))))
        if use_diffusion:
            if vae is None:
                raise ValueError(
                    "Ultimate Upscale: diffusion is enabled because `model` is connected, "
                    "but `vae` is not. Connect the model's matching VAE or disconnect `model`."
                )
            if positive is None or len(positive) == 0:
                raise ValueError(
                    "Ultimate Upscale: connect positive conditioning to run tile diffusion."
                )
            if negative is None or len(negative) == 0:
                if cfg != 1.0:
                    raise ValueError(
                        "Ultimate Upscale: connect negative conditioning, or set CFG to 1.0 "
                        "for models that do not use classifier-free guidance."
                    )
                # CFG=1 does not use a negative branch. Reusing the positive
                # conditioning avoids fabricating a model-specific embedding.
                negative = positive

        # 1. Pixel super-resolution pass
        if upscale_model is not None:
            pre_upscaled = tile_calc.apply_upscale_model(image, upscale_model, aw, ah)
        else:
            samples = image.movedim(-1, 1)
            resized = comfy.utils.common_upscale(samples, aw, ah, "lanczos", "disabled")
            pre_upscaled = resized.movedim(1, -1)

        # Cap overlap to half tile size
        eff_overlap = min(int(overlap), tile_size // 2)
        layout = tile_calc.compute_layout(aw, ah, tile_size, tile_size, eff_overlap, eff_overlap)

        # 2. Diffusion tile refinement
        if use_diffusion:
            logger.info(
                "FiLUltimateUpscale: running tile diffusion pipeline (%s, %d steps, denoise %.2f, seam_fix=%s)",
                traversal_mode, steps, denoise, seam_fix_mode,
            )
            try:
                final_image, tiles_batch = run_tile_diffusion_pipeline(
                    image=pre_upscaled,
                    layout=layout,
                    tw=tile_size,
                    th=tile_size,
                    model=model,
                    vae=vae,
                    positive=positive,
                    negative=negative,
                    seed=seed,
                    steps=steps,
                    cfg=cfg,
                    sampler_name=sampler_name,
                    scheduler=scheduler,
                    denoise=denoise,
                    traversal_mode=traversal_mode,
                    seam_fix_mode=seam_fix_mode,
                    seam_fix_denoise=seam_fix_denoise,
                    seam_fix_width=seam_fix_width,
                    batch_size=batch_size,
                    refine_mask=target_mask,
                    refine_strength=refine_strength,
                )
                return (final_image, tiles_batch)
            except Exception as e:
                logger.exception("FiLUltimateUpscale diffusion failed")
                raise RuntimeError(
                    "Ultimate Upscale tile diffusion failed. Check the ComfyUI log for the underlying error."
                ) from e

        tiles_batch = tile_calc.crop_tiles(pre_upscaled, aw, ah, layout, tile_size, tile_size)
        return (pre_upscaled, tiles_batch)
