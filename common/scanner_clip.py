"""ComfyUI text generation helpers for Optic Scanner's CLIP input."""

from typing import Any

from comfy import memory_management, model_management, sd1_clip
from torch import Tensor
from torch.nn.functional import interpolate


def can_generate_text(clip: Any) -> bool:
    if not all(callable(getattr(clip, method, None)) for method in ("tokenize", "generate", "decode")):
        return False
    model = getattr(clip, "cond_stage_model", clip)
    # ComfyUI's CLIP exposes generate even for encoders whose inner model
    # cannot generate. Follow the two stock delegation layers.
    if getattr(type(model), "generate", None) is sd1_clip.SD1ClipModel.generate:
        model = getattr(model, model.clip)
    if getattr(type(model), "generate", None) is sd1_clip.SDClipModel.generate:
        model = model.transformer
    return callable(getattr(model, "generate", None))


def has_image_tokens(tokens: Any) -> bool:
    if isinstance(tokens, dict):
        return tokens.get("type") == "image" or any(
            has_image_tokens(value) for key, value in tokens.items() if key != "data"
        )
    if isinstance(tokens, (list, tuple)):
        return any(has_image_tokens(token) for token in tokens)
    return False


def resize_clip_frame(frame: Tensor, max_side: int) -> Tensor:
    height, width = frame.shape[1:3]
    longest = max(height, width)
    if max_side <= 0 or longest <= max_side:
        return frame
    size = (max(1, round(height * max_side / longest)), max(1, round(width * max_side / longest)))
    return interpolate(
        frame.movedim(-1, 1), size=size, mode="bilinear", align_corners=False, antialias=True,
    ).movedim(1, -1)


def reset_clip_generation_runtime() -> None:
    if not memory_management.aimdo_enabled:
        return
    from comfy import model_prefetch
    from comfy_aimdo import model_vbar

    # The executor does the same cleanup after a node returns. A Scanner batch
    # runs generate again before that boundary.
    model_prefetch.cleanup_prefetch_queues()
    model_management.reset_cast_buffers()
    model_vbar.vbars_reset_watermark_limits()
