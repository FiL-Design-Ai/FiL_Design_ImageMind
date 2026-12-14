"""FiL Tile Diffusion Engine — pixel-space tiled diffusion and seam repair.

Implements high-fidelity, seam-free diffusion upscaling in PIXEL SPACE:
1. Slices image tiles in pixel space (avoiding latent blending blur and contrast loss).
2. Traversal orders: Linear and Chess (alternating pattern reduces boundary correlation).
3. Batched or sequential VAE encode -> KSampler -> VAE decode.
4. Seamless tile recombination with Cosine feathering and Overlap Color Matching.
5. Optional Seam Fix passes: Band Pass (horizontal/vertical seam blending) and Half Tile.
"""

from __future__ import annotations

import logging
import math
from typing import Any, List, Tuple

import torch

import comfy.model_management
import comfy.samplers
import comfy.utils
from .sampling import sample_unified
from .tile_calc import assemble_tiles, TileLayout
from .upscale_mask import blend_refinement, latent_refine_mask, prepare_refine_mask, validate_refine_strength

logger = logging.getLogger(__name__)


def get_tile_traversal_indices(cols: int, rows: int, mode: str = "Linear") -> List[int]:
    """Returns indices of tiles in the requested traversal order."""
    total = cols * rows
    if mode.lower() != "chess" or cols <= 1 and rows <= 1:
        return list(range(total))

    # Chess order: White tiles ((r + c) % 2 == 0) first, then Black tiles ((r + c) % 2 == 1)
    white_indices: List[int] = []
    black_indices: List[int] = []
    for r in range(rows):
        for c in range(cols):
            idx = r * cols + c
            if (r + c) % 2 == 0:
                white_indices.append(idx)
            else:
                black_indices.append(idx)

    return white_indices + black_indices


def _sample_and_decode_tile_batch(
    tiles_tensor: torch.Tensor,
    model: Any,
    vae: Any,
    positive: Any,
    negative: Any,
    seed: int,
    steps: int,
    cfg: float,
    sampler_name: str,
    scheduler: str,
    denoise: float,
    refine_mask: torch.Tensor | None = None,
) -> torch.Tensor:
    """Encodes, samples, and decodes a batch of pixel tiles."""
    if refine_mask is not None and not torch.any(refine_mask > 0):
        return tiles_tensor
    comfy.model_management.throw_exception_if_processing_interrupted()
    # 1. VAE encode pixel tiles to latent
    # tiles_tensor is [B, H, W, 3] in 0..1 range
    # Ensure float32 for VAE encode
    tiles_f32 = tiles_tensor.float()
    rgb = tiles_f32[..., :3]
    if len(rgb) > 1 and getattr(vae, "latent_dim", None) == 3 and not getattr(vae, "not_video", False):
        # Comfy's video VAE treats BHWC as one clip. Encode independent
        # single frames, then batch their latents for sampling and decoding.
        frames = []
        for tile in rgb.split(1):
            comfy.model_management.throw_exception_if_processing_interrupted()
            frames.append(vae.encode(tile))
        latent_samples = torch.cat(frames, dim=0)
    else:
        latent_samples = vae.encode(rgb)
    if len(latent_samples) != len(rgb):
        raise ValueError("Ultimate Upscale: VAE encode changed the tile count.")

    latent_dict = {"samples": latent_samples}
    if refine_mask is not None:
        latent_dict["noise_mask"] = latent_refine_mask(refine_mask, latent_samples)

    # 2. Sample unified
    sampled = sample_unified(
        model=model,
        seed=seed % (1 << 64),
        steps=steps,
        cfg=cfg,
        sampler_name=sampler_name,
        scheduler=scheduler,
        positive=positive,
        negative=negative,
        latent=latent_dict,
        denoise=denoise,
    )

    # 3. VAE decode back to pixels
    decoded = vae.decode(sampled["samples"])
    comfy.model_management.soft_empty_cache()

    # Normalize image and single-frame video VAE outputs to ComfyUI IMAGE
    # layout [B, H, W, C]. Some image VAEs use a 5D video-style tensor with
    # a singleton temporal axis, which must be removed before tile assembly.
    if decoded.ndim == 5:
        if decoded.shape[1] == 3 and decoded.shape[2] == 1:  # [B, C, T, H, W]
            decoded = decoded[:, :, 0].movedim(1, -1)
        elif decoded.shape[-1] == 3 and decoded.shape[1] == 1:  # [B, T, H, W, C]
            decoded = decoded[:, 0]
        else:
            raise ValueError(
                "Ultimate Upscale expects an image VAE output or a single-frame "
                f"video VAE output; got decoded shape {tuple(decoded.shape)}."
            )
    elif decoded.ndim == 4:
        if decoded.shape[1] == 3:  # [B, C, H, W]
            decoded = decoded.movedim(1, -1)
        elif decoded.shape[-1] != 3:  # neither channel-first nor channel-last RGB
            raise ValueError(
                f"Ultimate Upscale expects RGB VAE output; got decoded shape {tuple(decoded.shape)}."
            )
    else:
        raise ValueError(
            f"Ultimate Upscale expects a 4D image or 5D single-frame VAE output; got {tuple(decoded.shape)}."
        )

    if len(decoded) != len(rgb):
        raise ValueError("Ultimate Upscale: VAE decode changed the tile count.")
    return torch.clamp(decoded[:, :, :, :3], 0.0, 1.0).to(device=tiles_tensor.device, dtype=tiles_tensor.dtype)


def apply_band_pass_seam_fix(
    canvas: torch.Tensor,
    layout: TileLayout,
    model: Any,
    vae: Any,
    positive: Any,
    negative: Any,
    seed: int,
    steps: int,
    cfg: float,
    sampler_name: str,
    scheduler: str,
    seam_fix_denoise: float = 0.15,
    seam_fix_width: int = 64,
    refine_mask: torch.Tensor | None = None,
) -> torch.Tensor:
    """Band Pass seam fix: Inpaints narrow vertical and horizontal strips along tile seams."""
    if refine_mask is not None and not torch.any(refine_mask > 0):
        return canvas
    aw = canvas.shape[2]
    ah = canvas.shape[1]
    cols = layout.tile_cols
    rows = layout.tile_rows

    if cols <= 1 and rows <= 1:
        return canvas

    out_canvas = canvas.clone()
    band_w = max(16, (seam_fix_width // 8) * 8)
    half_band = band_w // 2

    # 1. Vertical seams between adjacent columns
    if cols > 1:
        for c in range(cols - 1):
            # Compute seam X position from tile boundary
            # Find right edge of col c and left edge of col c+1
            left_rect = layout.tile_rects[c]
            right_rect = layout.tile_rects[c + 1]
            seam_x = (left_rect[2] + right_rect[0]) // 2

            sx = max(0, seam_x - half_band)
            ex = min(aw, sx + band_w)
            sx = max(0, ex - band_w)  # ensure band_w width if near edge
            actual_w = ex - sx
            if actual_w < 16:
                continue

            # Crop vertical band
            band_crop = out_canvas[:, :, sx:ex, :]
            # Sample band
            processed_band = _sample_and_decode_tile_batch(
                band_crop, model, vae, positive, negative,
                seed=seed + 101 + c, steps=max(5, int(steps * 0.7)),
                cfg=cfg, sampler_name=sampler_name, scheduler=scheduler,
                denoise=seam_fix_denoise,
                refine_mask=None if refine_mask is None else refine_mask[:, :, sx:ex],
            )

            # Resize if VAE dimension aligned slightly differently
            if processed_band.shape[1:3] != band_crop.shape[1:3]:
                processed_band = comfy.utils.common_upscale(
                    processed_band.movedim(-1, 1), actual_w, ah, "lanczos", "disabled"
                ).movedim(1, -1)

            # Feather mask across X: Cosine ramp 0 -> 1 -> 0
            t_x = torch.linspace(0.0, math.pi, actual_w, device=out_canvas.device, dtype=out_canvas.dtype)
            mask_1d = torch.sin(t_x).clamp(0.0, 1.0)
            mask = mask_1d.view(1, 1, -1, 1)

            out_canvas[:, :, sx:ex, :] = out_canvas[:, :, sx:ex, :] * (1.0 - mask) + processed_band * mask

    # 2. Horizontal seams between adjacent rows
    if rows > 1:
        for r in range(rows - 1):
            top_rect = layout.tile_rects[r * cols]
            bottom_rect = layout.tile_rects[(r + 1) * cols]
            seam_y = (top_rect[3] + bottom_rect[1]) // 2

            sy = max(0, seam_y - half_band)
            ey = min(ah, sy + band_w)
            sy = max(0, ey - band_w)
            actual_h = ey - sy
            if actual_h < 16:
                continue

            # Crop horizontal band
            band_crop = out_canvas[:, sy:ey, :, :]
            processed_band = _sample_and_decode_tile_batch(
                band_crop, model, vae, positive, negative,
                seed=seed + 201 + r, steps=max(5, int(steps * 0.7)),
                cfg=cfg, sampler_name=sampler_name, scheduler=scheduler,
                denoise=seam_fix_denoise,
                refine_mask=None if refine_mask is None else refine_mask[:, sy:ey, :],
            )

            if processed_band.shape[1:3] != band_crop.shape[1:3]:
                processed_band = comfy.utils.common_upscale(
                    processed_band.movedim(-1, 1), aw, actual_h, "lanczos", "disabled"
                ).movedim(1, -1)

            # Feather mask across Y: Cosine ramp 0 -> 1 -> 0
            t_y = torch.linspace(0.0, math.pi, actual_h, device=out_canvas.device, dtype=out_canvas.dtype)
            mask_1d = torch.sin(t_y).clamp(0.0, 1.0)
            mask = mask_1d.view(1, -1, 1, 1)

            out_canvas[:, sy:ey, :, :] = out_canvas[:, sy:ey, :, :] * (1.0 - mask) + processed_band * mask

    return out_canvas


def apply_half_tile_seam_fix(
    canvas: torch.Tensor,
    layout: TileLayout,
    tw: int,
    th: int,
    model: Any,
    vae: Any,
    positive: Any,
    negative: Any,
    seed: int,
    steps: int,
    cfg: float,
    sampler_name: str,
    scheduler: str,
    seam_fix_denoise: float = 0.15,
    refine_mask: torch.Tensor | None = None,
) -> torch.Tensor:
    """Half Tile seam fix: Inpaints tiles shifted by 50% across tile boundaries."""
    if refine_mask is not None and not torch.any(refine_mask > 0):
        return canvas
    aw = canvas.shape[2]
    ah = canvas.shape[1]
    cols = layout.tile_cols
    rows = layout.tile_rows

    if cols <= 1 and rows <= 1:
        return canvas

    out_canvas = canvas.clone()
    half_tw = tw // 2
    half_th = th // 2

    # A shifted grid over a one-row/one-column layout has no interior
    # intersections, but it still has seams along its only axis. The general
    # 2D loop below is intentionally centered on intersections, so handle these
    # one-dimensional grids as shifted strips instead of returning unchanged.
    if rows == 1:
        for c in range(cols - 1):
            left_rect = layout.tile_rects[c]
            right_rect = layout.tile_rects[c + 1]
            center_x = (left_rect[2] + right_rect[0]) // 2
            sx = max(0, center_x - half_tw)
            ex = min(aw, sx + tw)
            sx = max(0, ex - tw)
            crop = out_canvas[:, :, sx:ex, :]
            if crop.shape[1] < 32 or crop.shape[2] < 32:
                continue

            processed = _sample_and_decode_tile_batch(
                crop, model, vae, positive, negative,
                seed=seed + 301 + c,
                steps=max(5, int(steps * 0.7)),
                cfg=cfg, sampler_name=sampler_name, scheduler=scheduler,
                denoise=seam_fix_denoise,
                refine_mask=None if refine_mask is None else refine_mask[:, :, sx:ex],
            )
            if processed.shape[1:3] != crop.shape[1:3]:
                processed = comfy.utils.common_upscale(
                    processed.movedim(-1, 1), crop.shape[2], crop.shape[1], "lanczos", "disabled"
                ).movedim(1, -1)

            ramp = torch.linspace(0.0, math.pi, crop.shape[2], device=out_canvas.device, dtype=out_canvas.dtype)
            mask = torch.sin(ramp).clamp(0.0, 1.0).view(1, 1, -1, 1)
            out_canvas[:, :, sx:ex, :] = out_canvas[:, :, sx:ex, :] * (1.0 - mask) + processed * mask
        return out_canvas

    if cols == 1:
        for r in range(rows - 1):
            top_rect = layout.tile_rects[r * cols]
            bottom_rect = layout.tile_rects[(r + 1) * cols]
            center_y = (top_rect[3] + bottom_rect[1]) // 2
            sy = max(0, center_y - half_th)
            ey = min(ah, sy + th)
            sy = max(0, ey - th)
            crop = out_canvas[:, sy:ey, :, :]
            if crop.shape[1] < 32 or crop.shape[2] < 32:
                continue

            processed = _sample_and_decode_tile_batch(
                crop, model, vae, positive, negative,
                seed=seed + 301 + r,
                steps=max(5, int(steps * 0.7)),
                cfg=cfg, sampler_name=sampler_name, scheduler=scheduler,
                denoise=seam_fix_denoise,
                refine_mask=None if refine_mask is None else refine_mask[:, sy:ey, :],
            )
            if processed.shape[1:3] != crop.shape[1:3]:
                processed = comfy.utils.common_upscale(
                    processed.movedim(-1, 1), crop.shape[2], crop.shape[1], "lanczos", "disabled"
                ).movedim(1, -1)

            ramp = torch.linspace(0.0, math.pi, crop.shape[1], device=out_canvas.device, dtype=out_canvas.dtype)
            mask = torch.sin(ramp).clamp(0.0, 1.0).view(1, -1, 1, 1)
            out_canvas[:, sy:ey, :, :] = out_canvas[:, sy:ey, :, :] * (1.0 - mask) + processed * mask
        return out_canvas

    # Process grid intersections shifted by (half_tw, half_th)
    for r in range(rows - 1):
        for c in range(cols - 1):
            top_left = layout.tile_rects[r * cols + c]
            center_x = top_left[2]
            center_y = top_left[3]

            sx = max(0, center_x - half_tw)
            ex = min(aw, sx + tw)
            sx = max(0, ex - tw)

            sy = max(0, center_y - half_th)
            ey = min(ah, sy + th)
            sy = max(0, ey - th)

            crop = out_canvas[:, sy:ey, sx:ex, :]
            if crop.shape[1] < 32 or crop.shape[2] < 32:
                continue

            processed_tile = _sample_and_decode_tile_batch(
                crop, model, vae, positive, negative,
                seed=seed + 301 + (r * cols + c),
                steps=max(5, int(steps * 0.7)),
                cfg=cfg, sampler_name=sampler_name, scheduler=scheduler,
                denoise=seam_fix_denoise,
                refine_mask=None if refine_mask is None else refine_mask[:, sy:ey, sx:ex],
            )

            if processed_tile.shape[1:3] != crop.shape[1:3]:
                processed_tile = comfy.utils.common_upscale(
                    processed_tile.movedim(-1, 1), crop.shape[2], crop.shape[1], "lanczos", "disabled"
                ).movedim(1, -1)

            # 2D Hann window for smooth center blending
            t_x = torch.linspace(0.0, math.pi, crop.shape[2], device=out_canvas.device, dtype=out_canvas.dtype)
            t_y = torch.linspace(0.0, math.pi, crop.shape[1], device=out_canvas.device, dtype=out_canvas.dtype)
            mask_x = torch.sin(t_x).clamp(0.0, 1.0)
            mask_y = torch.sin(t_y).clamp(0.0, 1.0)
            mask = (mask_y.view(-1, 1) * mask_x.view(1, -1)).unsqueeze(0).unsqueeze(-1)  # [1, H, W, 1]

            out_canvas[:, sy:ey, sx:ex, :] = out_canvas[:, sy:ey, sx:ex, :] * (1.0 - mask) + processed_tile * mask

    return out_canvas


def run_tile_diffusion_pipeline(
    image: torch.Tensor,
    layout: TileLayout,
    tw: int,
    th: int,
    model: Any,
    vae: Any,
    positive: Any,
    negative: Any,
    seed: int = 0,
    steps: int = 20,
    cfg: float = 7.0,
    sampler_name: str = "euler",
    scheduler: str = "normal",
    denoise: float = 0.25,
    traversal_mode: str = "Linear",
    seam_fix_mode: str = "None",
    seam_fix_denoise: float = 0.15,
    seam_fix_width: int = 64,
    batch_size: int = 1,
    refine_mask: torch.Tensor | None = None,
    refine_strength: float = 1.0,
) -> Tuple[torch.Tensor, torch.Tensor]:
    """Executes the full pixel-space tile diffusion pipeline.

    Returns:
        (assembled_image, processed_tiles_batch)
    """
    refine_strength = validate_refine_strength(refine_strength)
    if not isinstance(image, torch.Tensor):
        image = torch.from_numpy(image)
    refine_mask = prepare_refine_mask(refine_mask, image, image.shape[2], image.shape[1])
    if refine_strength == 0.0 or (refine_mask is not None and not torch.any(refine_mask > 0)):
        tiles = torch.cat([image[b:b + 1, sy:ey, sx:ex, :]
                           for b in range(image.shape[0]) for sx, sy, ex, ey in layout.tile_rects], dim=0)
        return image, tiles
    if positive is None or len(positive) == 0:
        raise ValueError("Ultimate Upscale: positive conditioning is required for tile diffusion.")
    if negative is None or len(negative) == 0:
        if cfg != 1.0:
            raise ValueError(
                "Ultimate Upscale: negative conditioning is required when CFG differs from 1.0."
            )
        negative = positive

    # Process each batch item independently if B > 1
    if image.shape[0] > 1:
        out_canvases: list[torch.Tensor] = []
        out_tiles: list[torch.Tensor] = []
        for b in range(image.shape[0]):
            c_img, c_tiles = run_tile_diffusion_pipeline(
                image=image[b : b + 1],
                layout=layout,
                tw=tw,
                th=th,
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
                refine_mask=None if refine_mask is None else refine_mask[b:b + 1],
                refine_strength=refine_strength,
            )
            out_canvases.append(c_img)
            out_tiles.append(c_tiles)
        return (torch.cat(out_canvases, dim=0), torch.cat(out_tiles, dim=0))

    total_tiles = layout.tile_count
    tile_indices = get_tile_traversal_indices(layout.tile_cols, layout.tile_rows, traversal_mode)

    # Pre-allocate list for processed tiles (in canonical 0..total_tiles-1 order)
    processed_tiles_dict: dict[int, torch.Tensor] = {}

    # Extract all crops from pre-upscaled image
    crops_by_idx: dict[int, torch.Tensor] = {}
    for idx, (sx, sy, ex, ey) in enumerate(layout.tile_rects):
        crops_by_idx[idx] = image[:, sy:ey, sx:ex, :].clone()
    masks_by_idx = None if refine_mask is None else {
        idx: refine_mask[:, sy:ey, sx:ex] for idx, (sx, sy, ex, ey) in enumerate(layout.tile_rects)
    }

    # Process in batches following traversal order
    batch_size = max(1, min(batch_size, total_tiles))
    for b_start in range(0, total_tiles, batch_size):
        b_indices = tile_indices[b_start : b_start + batch_size]
        if masks_by_idx is not None:
            for idx in b_indices:
                if not torch.any(masks_by_idx[idx] > 0):
                    processed_tiles_dict[idx] = crops_by_idx[idx]
            b_indices = [idx for idx in b_indices if idx not in processed_tiles_dict]
            if not b_indices:
                continue
        b_crops = torch.cat([crops_by_idx[i] for i in b_indices], dim=0)
        mask_args = {} if masks_by_idx is None else {
            "refine_mask": torch.cat([masks_by_idx[i] for i in b_indices], dim=0),
        }

        # Unique reproducible seed offset per tile index
        tile_seed = seed + b_indices[0]

        logger.info("FiLUpscale: sampling tile batch (%d/%d) indices=%s", b_start + 1, total_tiles, b_indices)
        b_sampled = _sample_and_decode_tile_batch(
            b_crops, model, vae, positive, negative,
            seed=tile_seed, steps=steps, cfg=cfg,
            sampler_name=sampler_name, scheduler=scheduler,
            denoise=denoise,
            **mask_args,
        )

        for i_in_batch, original_idx in enumerate(b_indices):
            processed_tiles_dict[original_idx] = b_sampled[i_in_batch : i_in_batch + 1]

    # Reassemble canonical batch [total_tiles, th, tw, 3]
    processed_tiles_list = [processed_tiles_dict[i] for i in range(total_tiles)]
    processed_tiles_batch = torch.cat(processed_tiles_list, dim=0)

    # Recombine via assemble_tiles (Cosine Feathering + Match Overlap Means)
    layout_dict = {
        "rects": layout.tile_rects,
        "cols": layout.tile_cols,
        "rows": layout.tile_rows,
        "canvas_w": image.shape[2],
        "canvas_h": image.shape[1],
    }
    assembled_canvas = assemble_tiles(
        processed_tiles_batch,
        layout_dict,
        blend_mode="Cosine (Smooth)",
        feather_strength=1.0,
        color_match="Match Overlap Means",
    )
    if refine_mask is not None:
        # Protect sampler context for subsequent seam windows from color matching.
        assembled_canvas = torch.where(refine_mask.unsqueeze(-1) == 0, image, assembled_canvas)

    # Optional Seam Fix
    sf_mode = (seam_fix_mode or "None").strip()
    if sf_mode == "Band Pass":
        logger.info("FiLUpscale: applying Band Pass seam fix (denoise=%.2f, width=%d)", seam_fix_denoise, seam_fix_width)
        assembled_canvas = apply_band_pass_seam_fix(
            assembled_canvas, layout, model, vae, positive, negative,
            seed=seed + 500, steps=steps, cfg=cfg,
            sampler_name=sampler_name, scheduler=scheduler,
            seam_fix_denoise=seam_fix_denoise, seam_fix_width=seam_fix_width,
            refine_mask=refine_mask,
        )
    elif sf_mode == "Half Tile":
        logger.info("FiLUpscale: applying Half Tile seam fix (denoise=%.2f)", seam_fix_denoise)
        assembled_canvas = apply_half_tile_seam_fix(
            assembled_canvas, layout, tw, th, model, vae, positive, negative,
            seed=seed + 700, steps=steps, cfg=cfg,
            sampler_name=sampler_name, scheduler=scheduler,
            seam_fix_denoise=seam_fix_denoise,
            refine_mask=refine_mask,
        )

    if refine_mask is not None or refine_strength != 1.0:
        base_tiles = torch.cat([crops_by_idx[i] for i in range(total_tiles)], dim=0)
        tile_masks = None if masks_by_idx is None else torch.cat(
            [masks_by_idx[i] for i in range(total_tiles)], dim=0,
        )
        processed_tiles_batch = blend_refinement(base_tiles, processed_tiles_batch, tile_masks, refine_strength)
        assembled_canvas = blend_refinement(image, assembled_canvas, refine_mask, refine_strength)
    return assembled_canvas, processed_tiles_batch
