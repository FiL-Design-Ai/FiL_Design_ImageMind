"""FiL LoRA Loader — dynamic LoRA stack loader with per-item weight sliders & toggles.

Allows adding, reordering, enabling/disabling, and applying dynamic stacks of LoRA
adapters onto input MODEL and CLIP signals with individual strength controls,
sidecar trigger-word aggregation, and formatted watermark text labels.
"""

from __future__ import annotations

import fnmatch
import json
import logging
import math
import os
import re
from dataclasses import dataclass
from typing import Any

from comfy_api.latest import io
from safetensors import SafetensorError

from ..common.brand import BRAND, CATEGORY_MODELS
from ..common.localization import t
from ..common.model_folders import ensure_extra_model_paths

logger = logging.getLogger(f"{BRAND}.LoraLoader")
_WEIGHT_LITERAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def _get_lora_names() -> list[str]:
    """Return list of installed LoRA filenames."""
    try:
        import folder_paths

        ensure_extra_model_paths()
        # The host's cache is not stale by default: it re-scans a folder whose
        # mtime moved. Emptying it here forced a full recursive walk of every
        # LoRA directory each time the panel opened, and bought nothing.
        names = folder_paths.get_filename_list("loras")
        return list(names) if names else []
    except (ImportError, AttributeError, KeyError):
        return []


def _clean_lora_name(name: str) -> str:
    """Return filename without leading directory path or model extension."""
    if not name:
        return ""
    base = name.replace("\\", "/").split("/")[-1]
    for ext in (".safetensors", ".ckpt", ".bin", ".pt", ".pth", ".onnx", ".gguf"):
        if base.lower().endswith(ext):
            return base[: -len(ext)]
    return base


def _filter_loras(loras: list[str], pattern: str) -> list[str]:
    """Wildcard-filter *loras* by *pattern*; substring match when no glob chars."""
    if not pattern or not pattern.strip():
        return loras
    pat = pattern.strip().lower()
    if not any(c in pat for c in ("*", "?", "[")):
        pat = f"*{pat}*"
    return [m for m in loras if fnmatch.fnmatch(m.lower(), pat)]


@dataclass
class _LoraItemSpec:
    filename: str
    enabled: bool
    strength_model: float
    strength_clip: float


def _parse_weight(value: str | float, field: str, filename: str) -> float:
    literal = str(value).strip()
    if _WEIGHT_LITERAL.fullmatch(literal):
        weight = float(literal)
        if math.isfinite(weight):
            return weight
    raise ValueError(f"{filename}: invalid {field} weight {value!r} (expected a finite number)")


def _parse_lora_line(
    line: str,
    default_sm: float,
    default_sc: float,
    filter_pattern: str = "",
) -> _LoraItemSpec | None:
    """Parse one line from lora_list.

    Formats supported:
    - 'my_lora.safetensors'
    - 'my_lora.safetensors:0.8:0.5'
    - '# my_lora.safetensors:0.8:0.5' (disabled)
    - '<lora:my_lora.safetensors:0.8:0.5>'
    """
    raw = line.strip()
    if not raw:
        return None

    enabled = True
    if raw.startswith("#"):
        enabled = False
        raw = raw[1:].strip()

    if not raw:
        return None

    if raw.startswith("<lora:") and raw.endswith(">"):
        raw = raw[6:-1].strip()

    filename, *weights = (part.strip() for part in raw.split(":"))
    if not filename or not _filter_loras([filename], filter_pattern):
        return None

    if len(weights) > 2:
        raise ValueError(f"{filename}: expected at most two weights (MODEL and CLIP)")
    sm = _parse_weight(weights[0] if weights else default_sm, "MODEL", filename)
    if len(weights) == 1:
        sc = sm
    else:
        sc = _parse_weight(weights[1] if weights else default_sc, "CLIP", filename)

    return _LoraItemSpec(
        filename=filename,
        enabled=enabled,
        strength_model=sm,
        strength_clip=sc,
    )


def _extract_safetensors_triggers(full_path: str) -> list[str]:
    """Extract trigger words from safetensors header metadata.

    Supports:
    - modelspec.trigger_phrase
    - explicit trained_words / trigger_words / ss_trained_words
    - Kohya ss_tag_frequency (100% presence concept tags)
    - Kohya ss_dataset_dirs (folder concept names e.g. 100_concept)
    """
    if not full_path or not full_path.lower().endswith(".safetensors") or not os.path.isfile(full_path):
        return []
    import struct
    try:
        with open(full_path, "rb") as f:
            header_len_bytes = f.read(8)
            if len(header_len_bytes) != 8:
                return []
            header_len = struct.unpack("<Q", header_len_bytes)[0]
            if not (0 < header_len < 100 * 1024 * 1024):
                return []
            header_bytes = f.read(header_len)
            header = json.loads(header_bytes.decode("utf-8", errors="ignore"))
    except Exception:
        return []

    if not isinstance(header, dict):
        return []

    meta = header.get("__metadata__")
    if not isinstance(meta, dict):
        return []

    triggers: list[str] = []

    # 1. modelspec.trigger_phrase (ModelSpec standard)
    spec_trigger = meta.get("modelspec.trigger_phrase")
    if spec_trigger and isinstance(spec_trigger, str):
        for part in spec_trigger.split(","):
            p = part.strip()
            if p and p not in triggers:
                triggers.append(p)

    # 2. explicit trained_words / trigger_words / ss_trained_words
    for key in ("trained_words", "trigger_words", "ss_trained_words"):
        val = meta.get(key)
        if not val:
            continue
        if isinstance(val, str):
            try:
                parsed = json.loads(val)
                if isinstance(parsed, list):
                    for item in parsed:
                        s = str(item).strip()
                        if s and s not in triggers:
                            triggers.append(s)
                    continue
            except Exception:
                pass
            for part in val.split(","):
                s = part.strip()
                if s and s not in triggers:
                    triggers.append(s)
        elif isinstance(val, list):
            for item in val:
                s = str(item).strip()
                if s and s not in triggers:
                    triggers.append(s)

    # 3. Kohya ss_tag_frequency
    tag_freq = meta.get("ss_tag_frequency")
    if tag_freq:
        freq_dict = None
        if isinstance(tag_freq, dict):
            freq_dict = tag_freq
        elif isinstance(tag_freq, str):
            try:
                parsed = json.loads(tag_freq)
                if isinstance(parsed, dict):
                    freq_dict = parsed
            except Exception:
                pass
        if freq_dict and isinstance(freq_dict, dict):
            for bucket, tags in freq_dict.items():
                bucket_str = str(bucket).strip()
                if "_" in bucket_str:
                    prefix, _, concept = bucket_str.partition("_")
                    if prefix.isdigit() and concept.strip():
                        c = concept.strip()
                        if c and c not in triggers:
                            triggers.append(c)
                if isinstance(tags, dict) and tags:
                    max_count = max(tags.values()) if tags.values() else 0
                    if max_count > 0:
                        for tag, count in tags.items():
                            if count == max_count and tag.strip():
                                t_clean = tag.strip()
                                if t_clean not in triggers and len(triggers) < 10:
                                    triggers.append(t_clean)

    # 4. Kohya ss_dataset_dirs
    ds_dirs = meta.get("ss_dataset_dirs")
    if ds_dirs and not triggers:
        ds_dict = None
        if isinstance(ds_dirs, dict):
            ds_dict = ds_dirs
        elif isinstance(ds_dirs, str):
            try:
                parsed = json.loads(ds_dirs)
                if isinstance(parsed, dict):
                    ds_dict = parsed
            except Exception:
                pass
        if ds_dict and isinstance(ds_dict, dict):
            for folder in ds_dict.keys():
                folder_str = str(folder).strip()
                if "_" in folder_str:
                    prefix, _, concept = folder_str.partition("_")
                    if prefix.isdigit() and concept.strip():
                        c = concept.strip()
                        if c and c not in triggers:
                            triggers.append(c)

    return triggers


def trigger_words_from_path(full_path: str) -> str:
    """Read trigger words from sidecars (.txt, .civitai.info, .json) or safetensors header."""
    if not full_path or not os.path.isfile(full_path):
        return ""

    base = os.path.splitext(full_path)[0]

    # 1. Plain text sidecar
    txt_path = base + ".txt"
    if os.path.isfile(txt_path):
        try:
            with open(txt_path, encoding="utf-8", errors="ignore") as f:
                content = f.read().strip()
            if content:
                return content
        except OSError:
            pass

    # 2. Civitai / JSON metadata sidecars
    for info_ext in (".civitai.info", ".json", ".metadata.json"):
        info_path = base + info_ext
        if not os.path.isfile(info_path):
            continue
        try:
            with open(info_path, encoding="utf-8", errors="ignore") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                continue
            civitai = data.get("civitai") if isinstance(data.get("civitai"), dict) else data
            trained = civitai.get("trainedWords")
            if not trained and isinstance(civitai.get("modelVersions"), list) and civitai["modelVersions"]:
                first_ver = civitai["modelVersions"][0]
                if isinstance(first_ver, dict):
                    trained = first_ver.get("trainedWords")
            if not trained and isinstance(civitai.get("files"), list) and civitai["files"]:
                for f_item in civitai["files"]:
                    if isinstance(f_item, dict) and f_item.get("trainedWords"):
                        trained = f_item.get("trainedWords")
                        break
            if isinstance(trained, list) and trained:
                words = [str(w).strip() for w in trained if str(w).strip()]
                if words:
                    return ", ".join(words)
            tags = civitai.get("tags")
            if isinstance(tags, list) and tags:
                tag_words = [str(t).strip() for t in tags if str(t).strip()]
                if tag_words:
                    return ", ".join(tag_words)
        except (OSError, json.JSONDecodeError):
            pass

    # 3. Direct Safetensors Header Inspection
    safetensors_triggers = _extract_safetensors_triggers(full_path)
    if safetensors_triggers:
        return ", ".join(safetensors_triggers)

    return ""


def _extract_trigger_words(lora_filename: str) -> str:
    """Read trigger words from a sidecar .txt, .civitai.info, or .json file."""
    if not lora_filename:
        return ""

    try:
        import folder_paths

        full_path = folder_paths.get_full_path("loras", lora_filename)
        return trigger_words_from_path(full_path or "")
    except Exception as err:
        logger.debug("Trigger-word extraction failed for %s: %s", lora_filename, err)

    return ""


def _has_new_patches(original: Any, patched: Any) -> bool:
    # Native clones keep the weight UUID until a weight patch is added.
    # Config patches go into object_patches and can replace an existing entry.
    return original.patches_uuid != patched.patches_uuid or any(
        original.object_patches.get(name) is not value
        for name, value in patched.object_patches.items()
    )


def _apply_single_lora(
    model: Any,
    clip: Any,
    lora_name: str,
    strength_model: float,
    strength_clip: float,
) -> tuple[Any, Any, float, float]:
    """Return each patched input and the weight actually applied to it."""
    model_input = model if strength_model != 0 else None
    clip_input = clip if strength_clip != 0 else None
    if model_input is None and clip_input is None:
        return model, clip, 0.0, 0.0

    import nodes

    loader = nodes.LoraLoader()
    new_model, new_clip = loader.load_lora(
        model_input, clip_input, lora_name, strength_model, strength_clip
    )
    model_applied = model_input is not None and _has_new_patches(model_input, new_model)
    clip_applied = clip_input is not None and _has_new_patches(clip_input.patcher, new_clip.patcher)
    return (
        new_model if model_applied else model,
        new_clip if clip_applied else clip,
        strength_model if model_applied else 0.0,
        strength_clip if clip_applied else 0.0,
    )


class FiLLoraLoader(io.ComfyNode):
    """🧬 LoRA Loader — dynamic LoRA stack loader."""

    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="FiLLoraLoader",
            display_name="🧬 LoRA Loader",
            category=CATEGORY_MODELS,
            description=(
                "🧬 FiL LoRA Loader — dynamic stack loader. Combine multiple LoRA adapters "
                "with per-item weight sliders, toggles, sidecar trigger-word aggregation, "
                "and formatted watermark text labels."
            ),
            inputs=[
                io.Model.Input(
                    "model",
                    optional=True,
                    tooltip=t("tt_lora_loader_model", "Input diffusion MODEL signal."),
                ),
                io.Clip.Input(
                    "clip",
                    optional=True,
                    tooltip=t("tt_lora_loader_clip", "Input CLIP encoder signal."),
                ),
                io.String.Input(
                    "lora_list",
                    default="",
                    multiline=True,
                    tooltip=t(
                        "tt_lora_loader_lora_list",
                        "Dynamic stack list of LoRAs (one per line). Format: 'name.safetensors:0.8:0.5'.",
                    ),
                ),
                io.String.Input(
                    "filter_pattern",
                    default="",
                    tooltip=t(
                        "tt_lora_loader_filter_pattern",
                        "Wildcard (e.g. '*cyberpunk*'). Left empty the whole stack runs; "
                        "set, only stack entries matching it are applied.",
                    ),
                ),
                io.Float.Input(
                    "strength_model",
                    default=1.0,
                    min=-10.0,
                    max=10.0,
                    step=0.05,
                    tooltip=t("tt_lora_loader_strength_model", "Default MODEL strength weight."),
                ),
                io.Float.Input(
                    "strength_clip",
                    default=1.0,
                    min=-10.0,
                    max=10.0,
                    step=0.05,
                    tooltip=t("tt_lora_loader_strength_clip", "Default CLIP strength weight."),
                ),
                io.Boolean.Input(
                    "skip_on_error",
                    default=True,
                    label_on="Skip Bad",
                    label_off="Crash",
                    tooltip=t("tt_lora_loader_skip_on_error", "Log warning and skip bad files."),
                ),
            ],
            outputs=[
                io.Model.Output(
                    display_name="model",
                    tooltip="MODEL signal with all active stacked LoRAs applied.",
                ),
                io.Clip.Output(
                    display_name="clip",
                    tooltip="CLIP signal with all active stacked LoRAs applied.",
                ),
                io.String.Output(
                    display_name="triggers",
                    tooltip="Aggregated trigger words from all active LoRA adapters.",
                ),
                io.String.Output(
                    display_name="label",
                    tooltip="Formatted watermark label summarizing applied LoRA stack.",
                ),
            ],
            search_aliases=[
                "lora loader",
                "lora stack",
                "multi lora",
                "combine loras",
                "lora manager",
            ],
        )

    @classmethod
    def execute(
        cls,
        model: Any = None,
        clip: Any = None,
        lora_list: str = "",
        filter_pattern: str = "",
        strength_model: float = 1.0,
        strength_clip: float = 1.0,
        skip_on_error: bool = True,
        **_kwargs: Any,
    ) -> io.NodeOutput:
        # Both sockets are optional so the node can be wired model-only, which
        # is ordinary for Flux. Neither of them wired is not a use, though: the
        # node would hand `None` down the MODEL wire and the run died much
        # later, inside KSampler, with an error that named nothing. Blocking
        # says which node and why. The positional values have to be there for
        # `block_execution` to reach the outputs at all — see `_blocked` on the
        # cycler for what the host does with a result-less NodeOutput.
        if model is None and clip is None:
            return io.NodeOutput(
                None,
                None,
                "",
                "",
                block_execution=t(
                    "err_lora_no_input",
                    "🧬 LoRA Loader: nothing is wired in — connect MODEL (and CLIP if the LoRA touches it).",
                ),
            )

        current_model = model
        current_clip = clip
        applied_summary: list[str] = []
        all_trigger_words: list[str] = []

        for line_number, line in enumerate((lora_list or "").splitlines(), start=1):
            if line.lstrip().startswith("#"):
                continue

            try:
                spec = _parse_lora_line(line, strength_model, strength_clip, filter_pattern)
                if spec is None:
                    continue
                clean_name = _clean_lora_name(spec.filename)
                if not clean_name:
                    continue
                current_model, current_clip, applied_sm, applied_sc = _apply_single_lora(
                    current_model, current_clip, spec.filename, spec.strength_model, spec.strength_clip
                )
                if applied_sm == 0 and applied_sc == 0:
                    continue

                applied_summary.append(f"{clean_name} (M:{applied_sm:.2f}, C:{applied_sc:.2f})")

                triggers = _extract_trigger_words(spec.filename)
                if triggers:
                    all_trigger_words.append(triggers)

            except (RuntimeError, ValueError, OSError, AttributeError, SafetensorError) as err:
                logger.warning("LoRA Loader failed on line %d: %s", line_number, err)
                if not skip_on_error:
                    raise

        combined_triggers = ", ".join(all_trigger_words) if all_trigger_words else ""

        if applied_summary:
            label = f"LoRA Stack [{len(applied_summary)}]: " + ", ".join(applied_summary)
        else:
            label = "LoRA Stack: Bypass (None)"

        return io.NodeOutput(
            current_model,
            current_clip,
            combined_triggers,
            label,
        )
