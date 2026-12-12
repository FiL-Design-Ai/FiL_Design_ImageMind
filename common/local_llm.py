"""Discover and run local Qwen checkpoints using ComfyUI's text generation."""

import base64
import io
import logging
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path, PurePosixPath
from secrets import randbits
from textwrap import shorten
from threading import RLock

from .base import InferenceError
from .brand import BRAND
from .clean_output import strip_thinking
from .localization import t
from .provider_resilience import sanitize_sensitive_data

logger = logging.getLogger(f"{BRAND}.LocalLLM")

_FOLDER = "text_encoders"
_QWEN3VL_LAYERS = {2048: 28, 2560: 36, 4096: 36}
_QWEN35_LAYERS = {1024: 24, 2048: 24, 2560: 32, 4096: 32, 5120: 64}
_lock = RLock()
_loaded = None


class LocalModelError(InferenceError):
    """Local model error with a message suitable for the workflow UI."""


def _failure(model: str, message: str, exc: Exception) -> LocalModelError:
    from comfy import model_management

    logger.exception("Local model '%s': %s", model, message)
    if isinstance(exc, MemoryError) or model_management.is_oom(exc):
        message = t("local_llm_out_of_memory", "Not enough memory for the local model.")
    reason = shorten(sanitize_sensitive_data(str(exc)), width=360, placeholder="…") or type(exc).__name__
    return LocalModelError(f"{message} {reason}")


@dataclass(frozen=True)
class Checkpoint:
    path: Path
    mtime_ns: int
    size_bytes: int
    vision: bool
    restore_vision_prefix: bool = False


@lru_cache(maxsize=256)
def _inspect(path: Path, mtime_ns: int, size_bytes: int) -> Checkpoint | None:
    from safetensors import SafetensorError, safe_open

    try:
        with safe_open(str(path), framework="pt") as weights:
            keys = set(weights.keys())
            text = "model.language_model." if "model.language_model.embed_tokens.weight" in keys else "model."
            visual = "model.visual." if "model.visual.patch_embed.proj.weight" in keys else "visual."
            if not {text + "embed_tokens.weight", text + "norm.weight"} <= keys:
                return None

            width = weights.get_slice(text + "norm.weight").get_shape()[0]
            head = bool({"lm_head.weight", "model.lm_head.weight"} & keys)
            vision = visual + "patch_embed.proj.weight" in keys
            if text == "model.language_model." and text + "layers.0.linear_attn.A_log" in keys:
                layers = _QWEN35_LAYERS.get(width)
                if width in (4096, 5120) and not head:
                    return None
                restore_prefix = False
            elif vision and visual + "deepstack_merger_list.0.norm.weight" in keys:
                layers = _QWEN3VL_LAYERS.get(width)
                if width == 4096 and not head:
                    return None
                restore_prefix = visual == "visual."
            else:
                return None
            if layers is None or f"{text}layers.{layers - 1}.input_layernorm.weight" not in keys:
                return None
            return Checkpoint(path, mtime_ns, size_bytes, vision, restore_prefix)
    except (OSError, SafetensorError, IndexError):
        return None


def _checkpoint(model: str) -> Checkpoint | None:
    import folder_paths

    name = model.replace("\\", "/")
    if ":" in name or name.startswith("/") or ".." in name.split("/"):
        return None
    if PurePosixPath(name).suffix.lower() != ".safetensors":
        return None
    match = folder_paths.get_full_path(_FOLDER, name)
    if match is None:
        return None
    path = Path(match)
    try:
        stat = path.stat()
    except OSError:
        return None
    return _inspect(path, stat.st_mtime_ns, stat.st_size)


def list_models() -> dict[str, Checkpoint]:
    import folder_paths

    models = {}
    for filename in folder_paths.get_filename_list(_FOLDER):
        name = filename.replace("\\", "/")
        checkpoint = _checkpoint(name)
        if checkpoint is not None:
            models[name] = checkpoint
    return models


def supports_vision(model: str) -> bool:
    checkpoint = _checkpoint(model)
    return checkpoint is not None and checkpoint.vision


def _load(checkpoint: Checkpoint):
    import folder_paths
    from comfy import sd, utils

    path = str(checkpoint.path)
    embeddings = folder_paths.get_folder_paths("embeddings")
    if not checkpoint.restore_vision_prefix:
        return sd.load_clip(ckpt_paths=[path], embedding_directory=embeddings)

    # ComfyUI's CLIP Save writes the vision tower as visual.*. Restore the
    # detection prefix so the native loader selects Qwen3-VL, not text-only Qwen3.
    state, metadata = utils.load_torch_file(path, safe_load=True, return_metadata=True)
    state, _ = utils.convert_old_quants(state, model_prefix="", metadata=metadata)
    state = utils.state_dict_prefix_replace(state, {"visual.": "model.visual."})
    return sd.load_text_encoder_state_dicts([state], embedding_directory=embeddings)


def _unload() -> None:
    from comfy import model_management

    global _loaded
    if _loaded is not None:
        _, _, clip = _loaded
        model_management.unload_model_and_clones(clip.patcher, all_devices=True)
        _loaded = None


def unload(model: str) -> None:
    with _lock:
        if _loaded is not None and _loaded[0] == model:
            _unload()


def _get_clip(model: str, checkpoint: Checkpoint):
    from comfy import model_management

    global _loaded
    if _loaded is None or _loaded[:2] != (model, checkpoint):
        try:
            _unload()
            clip = _load(checkpoint)
        except model_management.InterruptProcessingException:
            raise
        except Exception as exc:
            message = t("local_llm_load_error", "ComfyUI could not load the local model.")
            raise _failure(model, message, exc) from exc
        _loaded = (model, checkpoint, clip)
    return _loaded[2]


def _generation_checkpoint(model: str, *, needs_vision: bool) -> Checkpoint:
    checkpoint = _checkpoint(model)
    if checkpoint is None:
        raise LocalModelError(t("local_llm_missing", "Select a compatible Qwen model from models/text_encoders."))
    if needs_vision and not checkpoint.vision:
        raise LocalModelError(t("local_llm_no_vision", "The selected local model does not accept images."))
    return checkpoint


@contextmanager
def vision_clip(model: str, *, unload_after: bool):
    """Keep the provider's vision model loaded for a multi-step image read."""
    from comfy import model_management
    from comfy.text_encoders.token_stream import stream_generated_tokens

    checkpoint = _generation_checkpoint(model, needs_vision=True)
    with _lock:
        model_management.throw_exception_if_processing_interrupted()
        clip = _get_clip(model, checkpoint)
        try:
            with stream_generated_tokens(lambda _: model_management.throw_exception_if_processing_interrupted()):
                yield clip
        finally:
            if unload_after:
                _unload()


def _decode_image(encoded: str):
    import numpy as np
    import torch
    from PIL import Image

    data = encoded.partition(",")[2] if encoded.startswith("data:") else encoded
    with Image.open(io.BytesIO(base64.b64decode(data, validate=True))) as image:
        return torch.from_numpy(np.array(image.convert("RGB"), dtype=np.float32) / 255.0).unsqueeze(0)


def generate(
    model: str, system: str, prompt: str, images: list[str] | None,
    temperature: float, seed: int | None, max_tokens: int | None, response_format: str,
) -> tuple[str, bool]:
    import torch
    from comfy import model_management
    from comfy.text_encoders.token_stream import stream_generated_tokens

    from .scanner_clip import can_generate_text, has_image_tokens, reset_clip_generation_runtime

    checkpoint = _generation_checkpoint(model, needs_vision=bool(images))

    if response_format == "json":
        system = (system + "\n\nReturn a single valid JSON value.").strip()
    budget = max_tokens if max_tokens is not None and max_tokens > 0 else 2048
    try:
        frames = [_decode_image(encoded) for encoded in images or []]
    except Exception as exc:
        message = t("local_llm_image_error", "Could not read the image for the local model.")
        raise _failure(model, message, exc) from exc

    with _lock, torch.inference_mode():
        model_management.throw_exception_if_processing_interrupted()
        clip = _get_clip(model, checkpoint)

        if not can_generate_text(clip):
            raise LocalModelError(t("local_llm_cannot_generate", "ComfyUI loaded the file, but this model cannot generate text."))

        def check_interruption(_ids):
            model_management.throw_exception_if_processing_interrupted()

        try:
            reset_clip_generation_runtime()
            tokens = clip.tokenize(prompt, images=frames, min_length=1, thinking=False, system_prompt=system)
            if frames and not has_image_tokens(tokens):
                raise LocalModelError(t("local_llm_no_vision", "The selected local model does not accept images."))

            with stream_generated_tokens(check_interruption):
                ids = clip.generate(
                    tokens, max_length=budget, do_sample=temperature > 0,
                    temperature=max(0.01, temperature), seed=seed if seed is not None and seed >= 0 else randbits(63),
                    mtp=False,
                )
            return strip_thinking(clip.decode(ids)).strip(), len(ids) >= budget
        except (LocalModelError, model_management.InterruptProcessingException):
            raise
        except Exception as exc:
            message = t("local_llm_generate_error", "The local model failed to generate text.")
            raise _failure(model, message, exc) from exc
