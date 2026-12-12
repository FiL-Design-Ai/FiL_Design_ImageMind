import base64
import io
import logging
import threading
from contextlib import contextmanager
from typing import Any, Iterator, List, Tuple

import numpy as np
from PIL import Image

try:
    import torch
    TORCH_AVAILABLE = True
except ImportError:
    TORCH_AVAILABLE = False

from .config import get_config

from .brand import BRAND

logger = logging.getLogger(f"{BRAND}.Processing")


def comfy_image_to_rgb_uint8(image: Any, max_side: int = 0) -> np.ndarray:
    if hasattr(image, "detach"):
        frame = image[0].detach()
    elif hasattr(image, "cpu"):
        frame = image[0]
    else:
        frame = image[0]

    # Pre-downscale huge frames before moving to numpy when max_side is set
    if max_side > 0 and hasattr(frame, "shape") and len(frame.shape) >= 2:
        h = int(frame.shape[-3]) if len(frame.shape) >= 3 else int(frame.shape[0])
        w = int(frame.shape[-2]) if len(frame.shape) >= 3 else int(frame.shape[1])
        longest = max(h, w)
        if longest > max_side:
            step = max(1, int(np.ceil(longest / max_side)))
            if step > 1:
                frame = frame[::step, ::step]

    if hasattr(frame, "cpu"):
        frame = frame.cpu().numpy()
    else:
        frame = np.asarray(frame)

    if frame.ndim == 2:
        frame = frame[..., np.newaxis]
    if frame.ndim != 3:
        raise ValueError(f"Expected IMAGE frame (H, W, C), got {frame.shape}")
    channels = int(frame.shape[-1])
    if channels == 1:
        frame = np.repeat(frame, 3, axis=-1)
    elif channels > 3:
        frame = frame[..., :3]
    if np.issubdtype(frame.dtype, np.floating):
        frame = (np.clip(frame, 0.0, 1.0) * 255.0).astype(np.uint8)
    return frame


def comfy_image_to_pil(image: Any, max_side: int = 0) -> Image.Image:
    return Image.fromarray(comfy_image_to_rgb_uint8(image, max_side=max_side)).convert("RGB")


class ImageProcessor:
    def __init__(self, max_side: int = 1024, quality: int = 80):
        cfg = get_config()
        img_cfg = cfg.get_image_config()
        self.max_side = max_side or img_cfg.get("max_side", 1024)
        self.quality = quality or img_cfg.get("quality", 80)
        self._lock = threading.Lock()

    @contextmanager
    def with_max_side(self, max_side: int) -> Iterator["ImageProcessor"]:
        """Apply a per-call `max_side` for the duration of one use, atomically.

        The nodes used to assign `self.max_side` and then process, but ComfyUI
        runs nodes on a thread pool — two concurrent executions of the same node
        could overwrite each other's size mid-flight. Holding the lock across the
        whole set-and-use keeps the two steps atomic without leaking the change.
        """
        requested = int(max_side or 0)
        if requested <= 0:
            yield self
            return
        with self._lock:
            previous = self.max_side
            self.max_side = requested
            try:
                yield self
            finally:
                self.max_side = previous

    def tensor_to_pil(self, tensor) -> Image.Image:
        if tensor.ndim == 4:
            tensor = tensor[0]
        if hasattr(tensor, "cpu"):
            curr = (tensor * 255).clamp(0, 255).to(torch.uint8).cpu().numpy()
        else:
            curr = (np.clip(np.asarray(tensor), 0.0, 1.0) * 255).astype(np.uint8)
        return Image.fromarray(curr, mode="RGB")

    def resize(self, img: Image.Image) -> Image.Image:
        if self.max_side <= 0 or max(img.size) <= self.max_side:
            return img
        w, h = img.size
        ratio = self.max_side / max(w, h)
        return img.resize((int(w * ratio), int(h * ratio)), Image.Resampling.LANCZOS)

    def to_base64(self, img: Image.Image) -> str:
        resized = self.resize(img)
        buf = io.BytesIO()
        resized.save(buf, format="JPEG", quality=self.quality)
        return base64.b64encode(buf.getvalue()).decode("utf-8")

    def process_batch(self, image_tensor: Any, *, preserve_detail: bool = False) -> Tuple[List[str], int, int]:
        b, h, w, c = image_tensor.shape
        # Leave moderate downscaling to the Lanczos resize instead of discarding
        # alternating pixels as soon as the source exceeds the requested limit.
        pre_limit = 2 * self.max_side if preserve_detail else self.max_side
        results = []
        for i in range(b):
            single = image_tensor[i : i + 1]
            pil = comfy_image_to_pil(single, max_side=pre_limit)
            b64 = self.to_base64(pil)
            results.append(b64)
        return results, w, h

    def process_single(self, image_tensor: Any, *, preserve_detail: bool = False) -> Tuple[str, int, int]:
        batch, w, h = self.process_batch(image_tensor, preserve_detail=preserve_detail)
        return (batch[0], w, h) if batch else ("", 0, 0)

    def tensor_to_base64(self, image_tensor: Any) -> str:
        b64, _, _ = self.process_single(image_tensor)
        return b64


def normalize_model_name(model: str) -> str:
    if not model:
        return ""
    clean = str(model).strip()
    badges = ["✅ ", "💰 ", "👁️ "]
    for badge in badges:
        if clean.startswith(badge):
            clean = clean[len(badge) :].strip()
            break
    return clean


INVALID_MODEL_PLACEHOLDERS = {
    "", "(loading...)", "(no models)", "(error loading models)", "(no vision models)", "(no models available)"
}


def is_valid_model_name(model: Any) -> bool:
    if not model or not isinstance(model, str):
        return False
    clean = normalize_model_name(model)
    if not clean:
        return False
    if clean in INVALID_MODEL_PLACEHOLDERS:
        return False
    if clean.startswith("(") and clean.endswith(")"):
        return False
    return True

