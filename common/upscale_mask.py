"""Mask preparation and exact pixel protection for Ultimate Upscale."""
from __future__ import annotations

import math

import torch
import torch.nn.functional as F


def validate_refine_strength(value: float) -> float:
    value = float(value)
    if not math.isfinite(value) or not 0.0 <= value <= 1.0:
        raise ValueError("Ultimate Upscale: refine_strength must be a finite number from 0 to 1.")
    return value


def prepare_refine_mask(
    mask: torch.Tensor | None, image: torch.Tensor, width: int, height: int,
) -> torch.Tensor | None:
    if mask is None:
        return None
    if not isinstance(mask, torch.Tensor) or mask.ndim != 3:
        raise ValueError("Ultimate Upscale: refine_mask must be a ComfyUI MASK [B, H, W].")
    if mask.shape[1:] != image.shape[1:3]:
        raise ValueError("Ultimate Upscale: refine_mask must match the source image height and width.")
    if mask.shape[0] not in (1, image.shape[0]):
        raise ValueError("Ultimate Upscale: use one mask or one mask for each source image.")
    if not torch.isfinite(mask).all() or torch.any((mask < 0) | (mask > 1)):
        raise ValueError("Ultimate Upscale: refine_mask values must be finite and between 0 and 1.")
    mask = mask.to(device=image.device, dtype=torch.float32).unsqueeze(1)
    if mask.shape[-2:] != (height, width):
        # Smooth soft values without spreading refinement into nearest-projected
        # black source pixels. No automatic blur or mask expansion.
        support = F.interpolate((mask > 0).float(), size=(height, width), mode="nearest-exact")
        mask = F.interpolate(mask, size=(height, width), mode="bilinear", align_corners=False) * support
    return mask[:, 0].expand(image.shape[0], -1, -1)


def blend_refinement(
    base: torch.Tensor, refined: torch.Tensor, mask: torch.Tensor | None, strength: float,
) -> torch.Tensor:
    if strength == 0.0:
        return base
    if mask is None and strength == 1.0:
        return refined  # Preserve the legacy path without arithmetic changes.
    alpha = strength if mask is None else mask.to(device=base.device, dtype=base.dtype).unsqueeze(-1) * strength
    result = base + alpha * (refined - base)
    if mask is not None:
        result = torch.where(alpha == 0, base, torch.where(alpha == 1, refined, result))
    return result


def latent_refine_mask(mask: torch.Tensor, samples: torch.Tensor) -> torch.Tensor:
    """Build an explicit batch/channel/time layout for stock ComfyUI masking."""
    if samples.ndim not in (4, 5):
        raise ValueError("Ultimate Upscale: masked refinement requires 4D or 5D latents.")
    resized = F.interpolate(mask.to(device=samples.device, dtype=samples.dtype).unsqueeze(1),
                            size=samples.shape[-2:], mode="bilinear", align_corners=False)
    if samples.ndim == 5:
        resized = resized.unsqueeze(2).expand(-1, 1, samples.shape[2], -1, -1)
    return resized
