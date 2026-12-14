import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

from comfy_api.latest import io

from ..common.base import FiLError, VisionNotAvailableError
from ..common.brand import CATEGORY_ANALYSIS
from ..common.clean_output import strip_thinking
from ..common.config import get_config, is_model_vision_capable
from ..common.data import (
    AGENTS,
    DETAIL_LEVELS,
    LANGUAGES,
    MODEL_TYPE_OPTIONS,
    NSFW_STYLE_OVERLAY,
    PROMPT_MODE_OPTIONS,
    VIDEO_ASPECT_OPTIONS,
    VIDEO_CAMERA_OPTIONS,
    VIDEO_DURATION_MAX,
    VIDEO_SOUND_OPTIONS,
    clamp_video_duration,
    default_detail_level,
    first_or_default,
    get_agent_output_mode,
    get_default_agent_key,
    get_default_focus_key,
    get_detail_info,
    get_focus_template,
    get_model_prompt_max_words,
    get_style_dropdown_options,
    get_visible_agent_keys,
    get_visible_focus_keys,
    is_video_model_type,
    migrate_legacy_agent,
    model_needs_prompt_post_conversion,
    resolve_agent_key,
    resolve_focus_key,
)
from ..common.io_types import FilDict, FilProviderConfig
from ..common.localization import t
from ..common.logic import PromptGenerator, StyleManager, compute_aspect_ratio_info
from ..common.data import get_effective_response_format
from ..common.decensor import decensor_adult_slang
from ..common.model_prompt_adapters import append_response_format_instruction, post_convert_prompt
from ..common.models import ModelAnswer, ModelClient
from ..common.processing import ImageProcessor, is_valid_model_name, normalize_model_name
from ..common.progress import FilProgress
from ..common.provider_resilience import is_timeout_error, sanitize_sensitive_data
from ..common.provider_runtime import safe_provider_error, unload_local_model
from ..common.scanner_clip import can_generate_text, has_image_tokens, reset_clip_generation_runtime, resize_clip_frame
from ..common.scanner_direct_photo import (
    DIRECT_PHOTO_EXPOSURE, PHYSICAL_CAPTION,
    DirectPhotoExposure, DirectPhotoLayout,
    compile_direct_photo, measure_described_mesh, photo_caption_context, photo_framing, photo_regions, read_direct_photo,
)
from ..common.scanner_scene_runtime import execute_scene_map, image_identity, scene_fingerprint
from ..common.scanner_v3 import resolve_v3_intent
from ..common.scanner_creativity import CREATIVE_LEVELS, resolve_freedom, writing_brief
from ..common.scanner_roles import DIRECT_PHOTO_FRAMING, reference_check, reference_notes, reference_reading
from ..common.scanner_intent import lettering_hint, omit_reference_medium, required_lettering, trim_edit_assurance
from ..common.scanner_prompt_check import check_prompt, frame_position_hint
from ..common.style_enforcer import StyleEnforcer
from ..common.validation import validate_provider_inputs

_processor = ImageProcessor()
_style_manager = StyleManager()
_prompt_gen = PromptGenerator()
_model_client = ModelClient()
_style_enforcer = StyleEnforcer()
_AGENT_KEYS = get_visible_agent_keys()
_FOCUS_KEYS = get_visible_focus_keys()


def _google_interactions_options(
    provider: str, model: str, agent: str, response_format: str, has_reference: bool,
) -> dict[str, bool]:
    if (
        provider == "google" and model == "gemini-3.5-flash-lite"
        and agent == "Raw Realism" and response_format == "text" and has_reference
    ):
        return {"google_interactions": True}
    return {}


_AGENT_LABEL = re.compile(
    r"^(?:" + "|".join(re.escape(name) for name in AGENTS) + r") Agent\s*[:—–-]\s*",
    re.IGNORECASE,
)


def _clean_frame_prompt(text: str, model_type: str, response_format: str) -> str:
    # Only remove response wrappers. The general prose cleaner rewrites
    # observations and literal lettering, including #, accents and CJK.
    text = strip_thinking(text.replace("\r\n", "\n")).strip()
    text = re.sub(r"(?m)^\s*```[\w-]*[ \t]*$", "", text).strip()
    text = re.sub(
        r"(?i)^(?:(?:#{1,6}\s+|\*\*)?(?:here(?: is|'s) (?:the |your )?)?"
        r"(?:(?:final |image |positive |generated )?prompt|description|assistant|response|"
        r"output|result|(?:финальный )?промпт|описание(?: изображения)?)"
        r"(?:\*\*)?\s*:(?:\*\*)?\s*)+",
        "", text,
    )
    text = _AGENT_LABEL.sub("", text, count=1)
    if model_type == "MiniMax H3 Image" and response_format == "text":
        paragraphs = re.split(r"\n[ \t]*\n", text)
        return "\n\n".join(" ".join(p.strip().splitlines()) for p in paragraphs if p.strip())
    return text.strip()


def _finalize_frames(per_image_results, *, request, model_type, effective_format, intent, style_block,
                     custom_style, style_key, detail_level, prompt, user_message, agent_key, direct_photo):
    provider_truncated = any(getattr(item, "truncated", False) for item in per_image_results)
    prompts = []
    convert_meta = {}
    warnings = []
    lettering = required_lettering(request)
    for frame, frame_prompt in enumerate(per_image_results, start=1):
        truncated = bool(getattr(frame_prompt, "truncated", False))
        frame_prompt = _clean_frame_prompt(frame_prompt, model_type, effective_format)
        if intent in ("edit", "stylize") and effective_format == "text":
            frame_prompt = trim_edit_assurance(frame_prompt)
        # Generic Prose is already ordered. Bucketing its clauses by topic
        # breaks relationships and splits sentences around quoted lettering.
        if model_needs_prompt_post_conversion(model_type, effective_format) and not (
            model_type in ("MiniMax H3 Image", "Prose (DiT)") and effective_format == "text"
        ):
            frame_prompt, convert_meta = post_convert_prompt(
                frame_prompt, model_type, effective_format,
                style_text=style_block + custom_style,
                style_key=style_key,
                detail_level=detail_level,
                source_text=prompt if effective_format == "json" else user_message,
                lettering=lettering,
                style_enforcer=_style_enforcer,
                agent_output_mode=get_agent_output_mode(effective_format, agent_key),
            )
            frame_prompt = _clean_frame_prompt(frame_prompt, model_type, effective_format)
        if direct_photo:
            frame_prompt = omit_reference_medium(frame_prompt)
        prompts.append(frame_prompt)
        warnings.extend(check_prompt(frame_prompt, request=request, required_text=lettering,
                                     truncated=truncated, frame=frame))
    result = "\n\n---\n\n".join(prompts)
    return result, provider_truncated, convert_meta, warnings


def _style_outcome(contract, result):
    response_outcome = None
    if contract and contract.get("style_applied"):
        cues = contract.get("required_cues", [])
        drift_terms = contract.get("forbidden_drift", [])
        result_lower = result.lower() if result else ""
        cue_hits = _style_enforcer.count_required_cue_hits(result, cues) if cues else 0
        drift_hits = [term for term in drift_terms if term.lower() in result_lower]
        response_outcome = {
            "response_empty": not bool(result.strip()),
            "response_truncated": result.rstrip().endswith(("...", "[truncated]")) if result else False,
            "required_cue_hits": cue_hits,
            "required_cue_total": len(cues),
            "survived_required_cues": cue_hits > 0,
            "forbidden_drift_hits": drift_hits,
            "style_drift_detected": bool(drift_hits) or cue_hits == 0,
        }

    return response_outcome


def _coerce_dimension(value: Any) -> int:
    """Sanitize a linked width/height into a plain, non-negative int.

    `width`/`height` are socket-only inputs, so their value is whatever the
    upstream node produced: `None` when that node passed nothing through, or a
    float from anything doing resolution math. `compute_aspect_ratio_info()`
    compares against 0 and would raise on `None`.
    """
    try:
        number = int(value)
    except (TypeError, ValueError):
        return 0
    return number if number > 0 else 0


class FiLOpticScanner(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="FiLOpticScanner",
            display_name="🕵️ Optic Scanner",
            category=CATEGORY_ANALYSIS,
            description=(
                "🕵️ Optic Scanner — analyzes images with LLM vision models and generates "
                "optimized prompts for Z-Image, FLUX, SDXL, QWEN, Krea 2, and Ideogram 4."
            ),
            inputs=[
                FilProviderConfig.Input("config", optional=True, tooltip=t("tt_config", "Config from Provider Loader node.")),
                io.Combo.Input("agent", options=_AGENT_KEYS, default=get_default_agent_key(),
                               tooltip=t("tt_agent", "Subject domain — what is in the frame.")),
                io.Combo.Input("agent_focus", options=_FOCUS_KEYS, default=get_default_focus_key(), advanced=True,
                               tooltip=t("tt_agent_focus", "Craft layer to weigh heavier on top of the agent: composition, light, fine detail, or cinematic read.")),
                io.Image.Input("image", optional=True, tooltip=t("tt_image", "Image(s) to analyze. If connected, sent to vision LLM. Otherwise the prompt text below is sent as standalone text input.")),
                # `force_input`: sockets only, no widget behind them, so the target
                # resolution comes from whatever already knows it in the graph
                # (Empty Latent Image's width/height, a resolution picker, …)
                # instead of being retyped in the panel. Declared here so they sit
                # with `config`/`image` at the top of the node.
                io.Int.Input("width", default=0, min=0, max=16384, step=8, optional=True, force_input=True,
                             tooltip=t("tt_width", "Target image width in pixels. Helps tailor prompt composition to aspect ratio if > 0.")),
                io.Int.Input("height", default=0, min=0, max=16384, step=8, optional=True, force_input=True,
                             tooltip=t("tt_height", "Target image height in pixels. Helps tailor prompt composition to aspect ratio if > 0.")),
                io.String.Input("prompt", default="", multiline=True, optional=True, tooltip=t("tt_prompt", "Without an image — the idea itself, expanded into a finished prompt. With an image — what to focus on and what the text is for; subject, pose and object count come from the image and cannot be changed here. Details: docs/scanner-prompts.md")),
                io.String.Input("negative_prompt", default="", multiline=True, optional=True, tooltip=t("tt_neg_prompt", "Shapes the generated text, not the image. For FLUX / Z-Image Turbo / Krea 2 / Ideogram 4 / Video / MiniMax H3, the list is sent as constraints for the LLM to phrase positively; it is not translated item by item. Details: docs/scanner-prompts.md"), advanced=True),
                io.Combo.Input("detail_level", options=list(DETAIL_LEVELS), default=default_detail_level(DETAIL_LEVELS), advanced=True,
                               tooltip=t("tt_detail", "How much detail to include in the generated description.")),
                io.Combo.Input("language", options=LANGUAGES, default=first_or_default(LANGUAGES, "en"), advanced=True,
                               tooltip=t("tt_lang", "Language of the generated prompt/description.")),
                io.Combo.Input("model_type", options=list(MODEL_TYPE_OPTIONS), default="Auto/None", advanced=True,
                               tooltip=t("tt_model_type", "Target generation model — adjusts prompt syntax, length, and format. Video is a universal profile for video models.")),
                # Video shot parameters — the panel shows these four only when
                # model_type is a video profile. All default to Auto, which
                # injects nothing, so non-video runs are byte-identical.
                io.Int.Input("video_duration", default=0, min=0, max=VIDEO_DURATION_MAX, step=1, advanced=True,
                             tooltip=t("tt_video_duration", "Requested clip length in seconds. 0 = Auto (the LLM decides). Range narrows to the model's API limits — MiniMax H3 accepts 4-15 whole seconds.")),
                io.Combo.Input("video_aspect", options=list(VIDEO_ASPECT_OPTIONS), default="Auto", advanced=True,
                               tooltip=t("tt_video_aspect", "Aspect ratio written into the shot framing (for MiniMax H3 — into the timeline header line). Auto leaves it to the LLM.")),
                io.Combo.Input("video_sound", options=list(VIDEO_SOUND_OPTIONS), default="Auto", advanced=True,
                               tooltip=t("tt_video_sound", "Sound design mode. Off = silent clip (no sound clause); Layered = mandatory ambience + foley + music clause for audio-capable models.")),
                io.Combo.Input("video_camera", options=list(VIDEO_CAMERA_OPTIONS), default="Auto", advanced=True,
                               tooltip=t("tt_video_camera", "Preferred camera move. The LLM builds the shot around it and may adapt per story stage — it is a preference, not a hard lock.")),
                io.Combo.Input("prompt_mode", options=[*PROMPT_MODE_OPTIONS, "Scene Map"], default="Auto", advanced=True,
                               tooltip=t("tt_prompt_mode", "Auto picks Hybrid or Two-Stage depending on whether a style is selected.")),
                io.Combo.Input("photo_style", options=get_style_dropdown_options("photo_style"), default="None", advanced=True,
                               tooltip=t("tt_photo_style", "Photographic style overlay applied on top of the base description.")),
                io.Combo.Input("nsfw_photo_style", options=get_style_dropdown_options("nsfw_photo_style"), default="None", advanced=True,
                               tooltip=t("tt_nsfw_photo_style", "Adult-only photographic style overlay (alternative to Photo style).")),
                io.Combo.Input("art_style", options=get_style_dropdown_options("art_style"), default="None", advanced=True,
                               tooltip=t("tt_art_style", "Art style overlay applied on top of the base description.")),
                io.Combo.Input("nsfw_art_style", options=get_style_dropdown_options("nsfw_art_style"), default="None", advanced=True,
                               tooltip=t("tt_nsfw_art_style", "Adult-only art style overlay (alternative to Art style).")),
                io.String.Input("custom_style", default="", multiline=True, optional=True, advanced=True,
                                tooltip=t("tt_custom_style", "Free-form style text appended after the preset style overlay, if any.")),
                io.Int.Input("seed", default=-1, min=-1, max=999999999999, advanced=True,
                             tooltip=t("tt_provider_seed", "Provider-side generation seed, if supported. -1 lets the provider pick one.")),
                io.Combo.Input("response_format", options=["text", "tags", "json"], default="text", advanced=True,
                               tooltip=t("tt_response_format", "Shape of the string returned on the prompt output: prose, comma-separated tags, or JSON text. JSON is not a target image/video API payload: Ideogram 4 and FLUX use dedicated schemas; other profiles preserve valid JSON or wrap prose as {\"prompt\": ...}.")),
                io.Clip.Input("clip", optional=True, tooltip=t("tt_scanner_clip", "Local text-generating CLIP. With IMAGE, connect a vision model.")),
                io.String.Input("scene_map", default="", multiline=True, optional=True, advanced=True,
                                tooltip=t("tt_scene_map", "Saved Scene Map JSON. Empty reads the connected image.")),
                io.Boolean.Input("scene_map_enabled", default=False, optional=True, display_name="Scene Map",
                                 label_on="ON", label_off="OFF"),
                io.Combo.Input("creative_freedom", options=list(CREATIVE_LEVELS), default="Auto", optional=True,
                               tooltip=t("tt_creative_freedom", "How much the prompt may invent. Auto follows the reference or develops a text idea.")),
            ],
            outputs=[
                io.String.Output(display_name="prompt", tooltip="Generated prompt text."),
                io.String.Output(display_name="metadata_json", tooltip="JSON metadata string."),
                FilDict.Output(display_name="metadata_dict", tooltip="Parsed metadata dict."),
            ],
            search_aliases=["scanner", "vision", "image analysis", "prompt generator", "describe"],
            # A batch is scanned one image at a time and reports progress per
            # image, which needs the node's own id.
            hidden=[io.Hidden.unique_id],
        )

    @classmethod
    def validate_inputs(cls, config=None, **kwargs):
        return validate_provider_inputs(cls, config, kwargs)

    @classmethod
    def fingerprint_inputs(cls, config=None, agent="None", agent_focus="None", image=None, prompt="", negative_prompt="",
                           detail_level="normal", language="ru", model_type="Auto/None",
                           prompt_mode="Auto", photo_style="None", nsfw_photo_style="None",
                           art_style="None", nsfw_art_style="None", custom_style="", seed=-1,
                           response_format="text", width=0, height=0,
                           video_duration=0, video_aspect="Auto", video_sound="Auto", video_camera="Auto",
                           clip=None, scene_map="", scene_map_enabled=None, creative_freedom="Auto", **kwargs) -> Any:
        freedom_key = None if is_video_model_type(model_type) else creative_freedom
        if scene_map_enabled or (scene_map_enabled is None and prompt_mode == "Scene Map"):
            return scene_fingerprint(scene_map, image, agent, agent_focus, seed, model_type, response_format, language, detail_level,
                                     prompt, negative_prompt, custom_style, photo_style, nsfw_photo_style, art_style, nsfw_art_style,
                                     config if clip is None else None, max(0, seed), freedom_key,
                                     _coerce_dimension(width), _coerce_dimension(height))
        try:
            image_key = image_identity(image)
        except (AttributeError, TypeError, ValueError, RuntimeError):
            image_key = id(image)
        return hash((
            # `temperature`/`max_tokens`/`rate_limit_ms` are sourced from `config`
            # at execute() time (see below) rather than being real widget inputs —
            # `str(config)` already covers their contribution to the fingerprint.
            str(config), agent, agent_focus, prompt, negative_prompt, detail_level, language,
            model_type, prompt_mode, photo_style, nsfw_photo_style, art_style, nsfw_art_style, custom_style,
            seed, response_format, width, height,
            video_duration, video_aspect, video_sound, video_camera,
            image_key, id(clip) if clip is not None else None, kwargs.get("v3_intent", "auto"),
            bool(kwargs.get("trace_prompt")), freedom_key,
        ))

    @classmethod
    def _run_one_pass(cls, provider, model, system_prompt, style_block, custom_style,
                      nsfw_active, style_kwargs, style_key, user_message, images_b64,
                      temperature, seed, max_tokens, response_format,
                      model_type, prompt, effective_mode, hybrid_timeout,
                      two_stage_timeout, agent_key="None", detail_level="normal",
                      language="ru", rate_limit_ms=100, contract=None, enforcement="",
                      width=0, height=0, focus_key="None", has_image=True,
                      neg_clause="", video_duration=0, video_aspect="Auto",
                      video_sound="Auto", video_camera="Auto", local_generate=None, intent=None,
                      creative_freedom="Auto"):
        if local_generate is not None:
            return local_generate(system_prompt, user_message), None, contract, {
                "system": system_prompt, "user": user_message,
            }
        transport = _google_interactions_options(
            provider, model, agent_key, response_format, bool(images_b64),
        )
        final_options = {
            **transport,
            "allow_partial_text": agent_key == "Raw Realism" and response_format == "text"
            and not is_video_model_type(model_type),
        }
        fb = None
        if effective_mode == "Two-Stage" and (style_block.strip() or custom_style.strip()):
            bundle = _prompt_gen.build_system_prompt_two_stage_bundle(
                agent_key=agent_key,
                detail_level=detail_level,
                language=language,
                model_type=model_type,
                width=width,
                height=height,
                focus_key=focus_key,
                has_image=has_image,
                response_format=response_format,
                video_duration=video_duration,
                video_aspect=video_aspect,
                video_sound=video_sound,
                video_camera=video_camera,
                intent=intent,
                creative_freedom=creative_freedom,
                **style_kwargs,
            )
            stage1_sys = bundle["stage1"]["prompt"]
            stage2_sys = bundle["stage2"]["prompt"]
            # The bundle returns the language rule separately: stage 1 gets it
            # right away (no overlays land on stage 1), stage 2 receives it
            # only after its overlays below.
            language_hint = bundle["language_hint"]
            stage1_sys = f"{stage1_sys}\n\n{language_hint}"
            if nsfw_active and style_block.strip():
                stage2_sys = f"{stage2_sys}\n\n{NSFW_STYLE_OVERLAY}"
            if custom_style and custom_style.strip():
                stage2_sys = f"{stage2_sys}\n\nCustom style override:\n{custom_style.strip()}"

            try:
                description = _model_client.generate(
                    provider=provider, model=model,
                    system_prompt=stage1_sys,
                    user_prompt=user_message,
                    images=images_b64,
                    temperature=temperature, seed=seed,
                    max_tokens=max_tokens,
                    response_format=response_format,
                    timeout=two_stage_timeout,
                    rate_limit_ms=rate_limit_ms,
                    **transport,
                )
                description = _clean_frame_prompt(description, model_type, response_format)
            except Exception as stage1_exc:
                if is_timeout_error(stage1_exc):
                    fb = "two_stage_stage1_timeout"
                    return cls._hybrid_call(provider, model, system_prompt, user_message, images_b64,
                                            temperature, seed, max_tokens, response_format,
                                            hybrid_timeout, rate_limit_ms, **final_options), fb, contract, {
                        "system": system_prompt, "user": user_message,
                    }
                raise

            # Now that stage 1's raw (unstyled) description exists, resolve the
            # REAL preset-support contract against it — the earlier `contract`
            # (computed in execute() before any generation ran) always analyzed
            # an empty support_text and was architecturally inert. This is the
            # only point in the pipeline where a "does the source actually
            # support this style?" check is possible.
            resolved_contract = contract
            if style_block.strip():
                resolved_contract = _style_enforcer.resolve_style_contract(
                    style_block, style_key=style_key, support_text=description,
                )
                if enforcement:
                    stage2_sys = f"{stage2_sys}\n\n{enforcement}"
                support_block = _style_enforcer.build_preset_support_block(
                    style_block, style_key=style_key, support_text=description,
                    support_mode=resolved_contract.get("support_mode") or "",
                )
                if support_block:
                    stage2_sys = f"{stage2_sys}\n\n{support_block}"
            # Language rule closes stage 2 as well — after every overlay — or
            # the English style text stacked above it pulls the rewrite into
            # English (stage 2 is what writes the answer the user keeps).
            stage2_sys = f"{stage2_sys}\n\n{language_hint}"

            # `seed >= 0`, not `seed > 0`: 0 is a valid fixed seed — the widget
            # allows it (min=-1), stage 1 passes it through and ModelClient caches
            # on `seed >= 0`. Using `> 0` sent stage 2 a random seed when the user
            # fixed seed=0, silently breaking two-stage reproducibility.
            second_seed = seed + 1 if seed >= 0 else -1
            stage2_user = _prompt_gen.build_stage2_user_prompt(
                description, prompt, detail_level=detail_level,
                model_type=model_type,
            )
            if not is_video_model_type(model_type):
                stage2_user += lettering_hint(prompt) + frame_position_hint(prompt)
                brief = writing_brief(resolve_freedom(creative_freedom, has_image=has_image), has_image, seed,
                                      style_locked=True)
                if brief:
                    stage2_user += "\n" + brief
            stage2_user = append_response_format_instruction(stage2_user, model_type, response_format)
            # Stage 2 is where the text the user actually receives gets written,
            # so the negative clause has to be repeated here: carrying it only in
            # stage 1 let the rewrite reintroduce whatever was banned.
            if neg_clause:
                stage2_user = f"{stage2_user}\n\n{neg_clause}"
            try:
                stage2_result = _model_client.generate(
                    provider=provider, model=model,
                    system_prompt=stage2_sys,
                    user_prompt=stage2_user,
                    images=[],
                    temperature=temperature, seed=second_seed,
                    max_tokens=max_tokens,
                    response_format=response_format,
                    timeout=two_stage_timeout,
                    rate_limit_ms=rate_limit_ms,
                    **final_options,
                )
            except Exception as stage2_exc:
                if is_timeout_error(stage2_exc):
                    fb = "two_stage_stage2_timeout"
                    return cls._hybrid_call(provider, model, system_prompt, user_message, images_b64,
                                            temperature, seed, max_tokens, response_format,
                                            hybrid_timeout, rate_limit_ms, **final_options), fb, resolved_contract, {
                        "system": system_prompt, "user": user_message,
                    }
                raise
            if len(_clean_frame_prompt(stage2_result, model_type, response_format)) < 10:
                fb = "stage2_empty_using_stage1"
                return description, fb, resolved_contract, {"system": stage1_sys, "user": user_message}
            return stage2_result, fb, resolved_contract, {"system": stage2_sys, "user": stage2_user}
        return cls._hybrid_call(provider, model, system_prompt, user_message, images_b64,
                                temperature, seed, max_tokens, response_format,
                                hybrid_timeout, rate_limit_ms, **final_options), None, contract, {
            "system": system_prompt, "user": user_message,
        }

    @classmethod
    def _hybrid_call(cls, provider, model, system_prompt, user_message, images_b64,
                     temperature, seed, max_tokens, response_format, timeout, rate_limit_ms=100, **transport):
        return _model_client.generate(
            provider=provider, model=model,
            system_prompt=system_prompt,
            user_prompt=user_message,
            images=images_b64,
            temperature=temperature, seed=seed,
            max_tokens=max_tokens,
            response_format=response_format,
            timeout=timeout,
            rate_limit_ms=rate_limit_ms,
            **transport,
        )

    @classmethod
    def execute(cls, config=None, agent="None", agent_focus="None", image=None, prompt="", negative_prompt="",
                detail_level="normal", language="ru", model_type="Auto/None",
                prompt_mode="Auto", photo_style="None", nsfw_photo_style="None",
                art_style="None", nsfw_art_style="None", custom_style="", seed=-1,
                response_format="text", width=0, height=0,
                video_duration=0, video_aspect="Auto", video_sound="Auto", video_camera="Auto",
                clip=None, scene_map="", scene_map_enabled=None, creative_freedom="Auto", **kwargs) -> io.NodeOutput:
        if scene_map_enabled or (scene_map_enabled is None and prompt_mode == "Scene Map"):
            if language != "en":
                raise ValueError("Scene Map: select English. The map compiler does not translate its observations.")
            return execute_scene_map(scene_map or "", image, seed, resolve_agent_key(agent), resolve_focus_key(agent_focus), clip,
                                     model_type=model_type, response_format=response_format, detail_level=detail_level,
                                     config=config, processor=_processor, generate=_model_client.generate,
                                     style_selections=dict(photo_style=photo_style, nsfw_photo_style=nsfw_photo_style,
                                                           art_style=art_style, nsfw_art_style=nsfw_art_style),
                                     custom_style=custom_style, prompt=prompt, negative_prompt=negative_prompt,
                                     width=_coerce_dimension(width), height=_coerce_dimension(height),
                                     creative_freedom=creative_freedom)
        if prompt_mode == "Scene Map":
            prompt_mode = "Auto"
        if config is None and clip is None:
            return io.NodeOutput("Ошибка: подключи Provider Loader.", "{}", {})
        config = config or {}
        if clip is not None and not can_generate_text(clip):
            raise RuntimeError(t("scn_clip_no_generation", "The model on clip cannot generate text. Connect a compatible LLM."))
        t0 = datetime.now(timezone.utc)
        width, height = _coerce_dimension(width), _coerce_dimension(height)
        # Hidden video values persist in the workflow after a model switch, so
        # gate them on the CURRENT model_type: switching back to an image model
        # must produce exactly the pre-widget prompt. Duration is clamped into
        # the active profile's range (H3: 4-15, the API hard limit).
        if is_video_model_type(model_type):
            eff_video_duration = clamp_video_duration(model_type, video_duration)
            eff_video_aspect = str(video_aspect or "Auto")
            eff_video_sound = str(video_sound or "Auto")
            eff_video_camera = str(video_camera or "Auto")
        else:
            eff_video_duration, eff_video_aspect, eff_video_sound, eff_video_camera = 0, "Auto", "Auto", "Auto"
        try:
            raw_video_duration = int(video_duration)
        except (TypeError, ValueError):
            raw_video_duration = 0
        video_duration_clamped = (
            is_video_model_type(model_type)
            and raw_video_duration > 0
            and raw_video_duration != eff_video_duration
        )
        provider = "comfy_clip" if clip is not None else config.get("provider", "ollama")
        model = "local_clip" if clip is not None else normalize_model_name(config.get("model", ""))
        # Provider Loader owns temperature/max_tokens/rate_limit_ms — Scanner has
        # no widgets of its own for them, so they must come from `config`, not
        # from a hardcoded default (previously always 0.7/1024, config ignored).
        temperature = config.get("temperature", 0.2 if clip is not None else 0.7)
        raw_max_tokens = config.get("max_tokens")
        if raw_max_tokens is None:
            max_tokens = 1024
        elif raw_max_tokens == 0:
            max_tokens = None
        else:
            max_tokens = raw_max_tokens
        if clip is not None or model_type == "MiniMax H3 Image":
            words = get_detail_info(detail_level)["words"][1]
            words = min(words, get_model_prompt_max_words(model_type) or words)
            max_tokens = max(512 if clip is not None else 1024, words * 5 // 2)
        rate_limit_ms = config.get("rate_limit_ms", 100)

        if not model:
            return io.NodeOutput("Ошибка: модель не выбрана в Provider Loader.", "{}", {})
        if not is_valid_model_name(model):
            return io.NodeOutput("Ошибка: в Provider Loader не выбрана действующая модель.", "{}", {})

        has_image = image is not None
        has_text = bool(prompt.strip())

        if not has_image and not has_text:
            return io.NodeOutput("Ошибка: подключи изображение или введи текст.", "{}", {})

        # Not from kwargs: a hidden value reaches a V3 node through `cls.hidden`
        # and nowhere else, so this was always None and the per-image progress
        # below never ran — which is also why the broken call inside it went
        # unnoticed.
        unique_id = cls.hidden.unique_id

        if has_image and clip is None and not is_model_vision_capable(provider, model):
            err = VisionNotAvailableError(model)
            message = f"модель '{model}' не поддерживает анализ изображений."
            err_meta = {"error_code": err.code, "message": message, "model": model}
            return io.NodeOutput(f"Ошибка: {message}", json.dumps(err_meta, ensure_ascii=False), err_meta)

        # A workflow saved before the agent list was split into
        # agent + focus + response_format can still carry a retired agent name.
        # Map it onto the new axes instead of letting it fall back to the
        # neutral agent, which would quietly change what that workflow produces.
        legacy_agent, legacy_focus, legacy_format = migrate_legacy_agent(agent)
        if legacy_agent is not None:
            agent = legacy_agent
        if legacy_focus is not None and resolve_focus_key(agent_focus) == "None":
            agent_focus = legacy_focus
        if legacy_format is not None and response_format == "text":
            response_format = legacy_format

        agent_key = resolve_agent_key(agent)
        focus_key = resolve_focus_key(agent_focus)

        # Resolve random or explicit styles with seed reproducibility
        active_styles_resolved = _style_manager.get_active_styles(
            seed=seed,
            photo_style=photo_style,
            nsfw_photo_style=nsfw_photo_style,
            art_style=art_style,
            nsfw_art_style=nsfw_art_style,
        )
        resolved_style_kwargs = {
            k: active_styles_resolved[k][0] if k in active_styles_resolved else "None"
            for k in ("photo_style", "nsfw_photo_style", "art_style", "nsfw_art_style")
        }
        resolved_active_keys = [v[0] for v in active_styles_resolved.values() if v[0]]
        style_key = " | ".join(resolved_active_keys) if resolved_active_keys else ""
        nsfw_active = bool(
            ("nsfw_photo_style" in active_styles_resolved)
            or ("nsfw_art_style" in active_styles_resolved)
        )
        style_kwargs = resolved_style_kwargs

        # Target dimensions: take explicit width/height if wired, otherwise derive from image tensor [B, H, W, C]
        eff_width = int(width) if width and width > 0 else 0
        eff_height = int(height) if height and height > 0 else 0
        if (eff_width <= 0 or eff_height <= 0) and image is not None:
            try:
                eff_height = int(image.shape[1])
                eff_width = int(image.shape[2])
            except Exception:
                pass

        request = prompt if not is_video_model_type(model_type) else ""
        intent = resolve_v3_intent(kwargs.get("v3_intent", "auto"), has_image, has_text, request)
        freedom = resolve_freedom(creative_freedom, has_image=has_image, video=is_video_model_type(model_type))
        system_prompt, _, style_block, language_hint = _prompt_gen.build_system_prompt_bundle(
            agent_key=agent_key,
            detail_level=detail_level,
            language=language,
            model_type=model_type,
            width=eff_width,
            height=eff_height,
            focus_key=focus_key,
            has_image=has_image,
            response_format=response_format,
            video_duration=eff_video_duration,
            video_aspect=eff_video_aspect,
            video_sound=eff_video_sound,
            video_camera=eff_video_camera,
            intent=intent,
            creative_freedom=creative_freedom,
            **style_kwargs,
        )

        contract = None
        enforcement = ""
        if style_block.strip():
            contract = _style_enforcer.resolve_style_contract(style_block, style_key=style_key)
            enforcement = _style_enforcer.build_enforcement_block(style_block, style_key=style_key)
            if enforcement:
                system_prompt = f"{system_prompt}\n\n{enforcement}"

        if nsfw_active and style_block.strip():
            system_prompt = f"{system_prompt}\n\n{NSFW_STYLE_OVERLAY}"

        if custom_style and custom_style.strip():
            system_prompt = f"{system_prompt}\n\nCustom style override:\n{custom_style.strip()}"

        # The language rule closes the system prompt — after every style
        # overlay — because it is the instruction models drop first; the
        # bundle returns it separately for exactly this.
        system_prompt = f"{system_prompt}\n\n{language_hint}"

        clean_prompt = decensor_adult_slang(prompt)
        user_message = _prompt_gen.build_stage1_user_prompt(clean_prompt, has_image, intent=intent)
        user_message += lettering_hint(request) + frame_position_hint(request)
        effective_format = get_effective_response_format(model_type, response_format)

        neg_clause = None
        try:
            from ..common.logic import negative_to_positive_clause
            neg_clause = negative_to_positive_clause(negative_prompt, model_type)
        except Exception:
            neg_clause = None

        images_b64 = []
        image_hash = None
        if has_image:
            try:
                if clip is None:
                    with _processor.with_max_side(config.get("max_image_side", 1024)) as processor:
                        images_b64, _, _ = processor.process_batch(image)
            except Exception as exc:
                err_meta = {"status": "error", "message": str(exc), "error_code": "IMAGE_PROCESSING_ERROR"}
                return io.NodeOutput(f"Ошибка: {exc}", json.dumps(err_meta, ensure_ascii=False), err_meta)
            try:
                image_hash = image_identity(image)
            except (AttributeError, TypeError, ValueError, RuntimeError):
                if images_b64:
                    image_hash = hashlib.sha256("\n".join(images_b64).encode("ascii")).hexdigest()

        requested_prompt_mode = prompt_mode
        style_selected_for_pipeline = bool(style_block.strip() or custom_style.strip())
        direct_photo = (
            agent_key == "Raw Realism" and intent == "preserve" and freedom == "Exact"
            and has_image and not has_text and not style_selected_for_pipeline and language == "en"
            and effective_format == "text" and not is_video_model_type(model_type)
        )
        fallback_reason = None
        if requested_prompt_mode == "Auto":
            effective_mode = "Two-Stage" if style_selected_for_pipeline else "Hybrid"
        elif requested_prompt_mode == "Two-Stage" and not style_selected_for_pipeline:
            # A second pass only has work to do when it can apply a style.
            # Fall back to one pass, but report the actual mode and why.
            effective_mode = "Hybrid"
            fallback_reason = "two_stage_requires_style"
        else:
            effective_mode = requested_prompt_mode
        if (clip is not None or (model_type == "Prose (DiT)" and effective_format == "text")) and effective_mode == "Two-Stage":
            effective_mode = "Hybrid"
            fallback_reason = "local_clip_uses_hybrid" if clip is not None else "prose_profile_uses_hybrid"
        if freedom and has_image and (check := reference_check(agent_key)):
            user_message += "\n" + check
        if effective_mode == "Hybrid":
            brief = writing_brief(freedom, has_image, seed, style_locked=(
                style_selected_for_pipeline or agent_key == "Raw Realism" or intent == "stylize"
            ))
            if brief:
                user_message += "\n" + brief
        user_message = append_response_format_instruction(user_message, model_type, effective_format)
        if direct_photo:
            user_message += "\n\n" + DIRECT_PHOTO_FRAMING
        if neg_clause:
            user_message = f"{user_message}\n\n{neg_clause}"
        cfg = get_config()
        configured_timeout = config.get("timeout") if isinstance(config, dict) else None
        if configured_timeout is not None:
            hybrid_timeout = max(1, int(configured_timeout))
            two_stage_timeout = max(1, int(configured_timeout))
        else:
            hybrid_timeout = min(10, cfg.get_timeout(provider, "hybrid"))
            two_stage_timeout = min(10, cfg.get_timeout(provider, "two_stage"))

        image_runs = []
        per_image_results = []
        frame_index = 0
        total = image.shape[0] if clip is not None and has_image else len(images_b64)
        clip_image_size = None
        read_instruction = (
            reference_reading(agent_key)
            if clip is not None and has_image and effective_format == "text"
            and freedom == "Exact" and intent == "preserve" else ""
        )
        used_reference_notes = {}
        photo_reads = {}
        direct_photo_sent = {}
        target_shape = compute_aspect_ratio_info(eff_width, eff_height)

        def read_local_reference(view):
            tokens = clip.tokenize(
                "Inspect the image and return the requested JSON.",
                image=view, images=[view], min_length=1, thinking=False,
                system_prompt=read_instruction,
            )
            if not has_image_tokens(tokens):
                return ""
            reset_clip_generation_runtime()
            ids = clip.generate(
                tokens, max_length=220, do_sample=False, temperature=0.01,
                seed=None if seed < 0 else seed, mtp=False,
            )
            return clip.decode(ids) if isinstance(ids, (list, tuple)) and len(ids) < 220 else ""

        def generate_local(system: str, user: str, *, read_reference: bool = True, detail_view=None, text_only=False) -> str:
            nonlocal clip_image_size
            frame = None
            if has_image and not text_only:
                limit = int(config.get("max_image_side", cfg.get_image_config()["max_side"]))
                source_view = image[frame_index:frame_index + 1] if detail_view is None else detail_view
                frame = resize_clip_frame(source_view, limit)
                if detail_view is None:
                    clip_image_size = {"width": frame.shape[2], "height": frame.shape[1]}
            if read_instruction and read_reference:
                direct = read_local_reference(frame)
                notes = reference_notes(agent_key, direct)
                if notes:
                    used_reference_notes[frame_index + 1] = notes
                    user = (
                        "Focused observations from this same image:\n" + notes
                        + "\nCheck these observations against the image. Carry verified positions, visible "
                        "boundaries and differences in eye visibility into the prompt. Describe pupils and "
                        "irises only in eyes that are visibly open. "
                        "Write continuous prose without observation labels.\n\n"
                        + user
                    )
                reset_clip_generation_runtime()
            tokens = clip.tokenize(
                user, image=frame, images=[frame] if frame is not None else [],
                min_length=1, thinking=False, system_prompt=system,
            )
            if frame is not None and not has_image_tokens(tokens):
                raise RuntimeError(t("scn_clip_no_vision", "The model on clip did not accept the image. Connect a vision LLM."))
            if not read_reference or (frame_index and not read_instruction):
                reset_clip_generation_runtime()
            ids = clip.generate(
                tokens, max_length=max_tokens, do_sample=temperature > 0,
                temperature=max(0.01, temperature), seed=None if seed < 0 else seed, mtp=False,
            )
            # Comfy's local reader returns generated IDs without a finish
            # reason. Flag an exhausted budget just like a provider cutoff.
            exhausted = isinstance(ids, (list, tuple)) and len(ids) >= max_tokens
            return ModelAnswer(clip.decode(ids), model, truncated=exhausted)

        def generate_direct_photo(fallback_system: str, fallback_user: str) -> str:
            frame = images_b64[frame_index:frame_index + 1]

            def observe(system, user, *, structured=True, detail_view=None, read_reference=False, text_only=False):
                direct_photo_sent.update(system=system, user=user)
                if clip is not None:
                    return generate_local(system, user, read_reference=read_reference, detail_view=detail_view,
                                          text_only=text_only)
                views = [] if text_only else frame
                if detail_view is not None:
                    with _processor.with_max_side(config.get("max_image_side", 1024)) as processor:
                        views, _, _ = processor.process_batch(detail_view, preserve_detail=True)
                read_format = "json" if structured and provider == "comfy_local" else effective_format
                transport = _google_interactions_options(provider, model, agent_key, effective_format, bool(views))
                return cls._hybrid_call(
                    provider, model, system, user, views, temperature, seed, max_tokens,
                    read_format, hybrid_timeout, rate_limit_ms, allow_partial_text=True, **transport,
                )

            word_limit = get_detail_info(detail_level)["words"][1]
            user = "Inspect the attached whole frame and return the requested fields."
            if neg_clause:
                user += f"\n\n{neg_clause}"
            stage = "layout"
            try:
                layout_prompt, region_prompt, framing = photo_framing(image[frame_index:frame_index + 1])
                if framing:
                    user += f"\nMeasured framing: {framing}"
                layout = read_direct_photo(observe(layout_prompt, user), DirectPhotoLayout)
                observations = {"layout": layout.model_dump(exclude_none=True), "regions": {}}
                if framing:
                    observations["measured_framing"] = framing
                for position, region in photo_regions(image[frame_index:frame_index + 1]):
                    reading = observe(
                        region_prompt, f"Describe the {position} section of the original photograph or artwork.",
                        structured=False, detail_view=region,
                    )
                    description = strip_thinking(reading).strip()
                    if description and not getattr(reading, "truncated", False):
                        observations["regions"][position] = {"description": description}
                        measurement = measure_described_mesh(region, description, image.shape[2])
                        if measurement:
                            observations["regions"][position]["measurement"] = measurement
                    else:
                        observations["regions"][position] = {"status": "incomplete"}
                stage = "exposure"
                # The final read uses complete regional observations only.
                notes = {"layout": observations["layout"], "regions": {
                    side: region["description"] for side, region in observations["regions"].items()
                    if "description" in region
                }}
                photo_focus = get_focus_template(focus_key, has_image=True)
                observed = observe(
                    f"{DIRECT_PHOTO_EXPOSURE}\nAim for {min(word_limit, 210)} words total.\n{photo_focus}",
                    f"{user}\nObservations to verify against this full frame:\n{json.dumps(notes, ensure_ascii=False)}",
                )
                photo = read_direct_photo(observed, DirectPhotoExposure)
            except ValueError as exc:
                # Keep prose-capable providers usable when their structured read fails.
                photo_reads[frame_index + 1] = {"status": "fallback", "stage": stage, "reason": str(exc)}
                return observe(fallback_system, fallback_user, structured=False, read_reference=True)
            observations["whole_frame"] = photo.model_dump()
            caption_system, context = photo_caption_context(observations)
            caption_user = json.dumps(context, ensure_ascii=False)
            if framing:
                caption_user += f"\nUse this measured framing over conflicting crop descriptions: {framing}"
            if caption_system == PHYSICAL_CAPTION:
                observations["physical_reconstruction"] = True
            if neg_clause:
                caption_user += f"\n{neg_clause}"
            caption = observe(f"{caption_system}\nAim for {min(word_limit, 250)} words.\n{photo_focus}",
                              caption_user, text_only=True)
            try:
                photo = read_direct_photo(caption, DirectPhotoExposure)
            except ValueError as exc:
                observations["caption_fallback"] = str(exc)
            photo_reads[frame_index + 1] = {**observations, "exposure": photo.model_dump()}
            return ModelAnswer(
                compile_direct_photo(photo, target_shape["orientation"], target_shape["ratio_str"], observations["regions"]),
                getattr(observed, "model", model),
            )

        local_generate = generate_local if clip is not None else None
        if direct_photo:
            local_generate = generate_direct_photo
        try:
            if total > 1:
                # The V3 backend (common.progress) sends the frame currently
                # being analysed to the UI alongside the bar; on hosts old
                # enough to only have the legacy ProgressBar the preview is
                # dropped.
                progress = FilProgress(total, unique_id)
                for i in range(total):
                    frame_index = i
                    progress.update(i, preview=image[i])
                    t_image_start = datetime.now(timezone.utc)
                    single_result, single_fb, contract, sent_prompt = cls._run_one_pass(
                        provider=provider, model=model,
                        system_prompt=system_prompt,
                        style_block=style_block, custom_style=custom_style,
                        nsfw_active=nsfw_active, style_kwargs=style_kwargs,
                        style_key=style_key, user_message=user_message,
                        images_b64=images_b64[i:i + 1], temperature=temperature, seed=seed,
                        max_tokens=max_tokens, response_format=effective_format,
                        model_type=model_type, prompt=prompt,
                        effective_mode=effective_mode,
                        hybrid_timeout=hybrid_timeout,
                        two_stage_timeout=two_stage_timeout,
                        agent_key=agent_key, detail_level=detail_level,
                        language=language, rate_limit_ms=rate_limit_ms,
                        contract=contract, enforcement=enforcement,
                        width=eff_width, height=eff_height,
                        focus_key=focus_key, has_image=has_image,
                        neg_clause=neg_clause or "",
                        video_duration=eff_video_duration,
                        video_aspect=eff_video_aspect,
                        video_sound=eff_video_sound,
                        video_camera=eff_video_camera, local_generate=local_generate, intent=intent,
                        creative_freedom=creative_freedom,
                    )
                    per_image_results.append(single_result)
                    image_runs.append({
                        "index": i,
                        "elapsed_seconds": (datetime.now(timezone.utc) - t_image_start).total_seconds(),
                        "fallback_reason": single_fb,
                    })
            else:
                result, run_fallback_reason, contract, sent_prompt = cls._run_one_pass(
                    provider=provider, model=model,
                    system_prompt=system_prompt,
                    style_block=style_block, custom_style=custom_style,
                    nsfw_active=nsfw_active, style_kwargs=style_kwargs,
                    style_key=style_key, user_message=user_message,
                    images_b64=images_b64, temperature=temperature, seed=seed,
                    max_tokens=max_tokens, response_format=effective_format,
                    model_type=model_type, prompt=prompt,
                    effective_mode=effective_mode,
                    hybrid_timeout=hybrid_timeout,
                    two_stage_timeout=two_stage_timeout,
                    agent_key=agent_key, detail_level=detail_level,
                    language=language, rate_limit_ms=rate_limit_ms,
                    contract=contract, enforcement=enforcement,
                    width=eff_width, height=eff_height,
                    focus_key=focus_key, has_image=has_image,
                    neg_clause=neg_clause or "",
                    video_duration=eff_video_duration,
                    video_aspect=eff_video_aspect,
                    video_sound=eff_video_sound,
                    video_camera=eff_video_camera, local_generate=local_generate, intent=intent,
                    creative_freedom=creative_freedom,
                )
                fallback_reason = run_fallback_reason or fallback_reason
                per_image_results.append(result)
        except FiLError as exc:
            clean_msg = sanitize_sensitive_data(exc.message)
            err_meta = {"status": "error", "message": clean_msg, "error_code": exc.code,
                        "provider": provider, "model": model, "details": exc.details}
            return io.NodeOutput(f"Ошибка: {clean_msg}", json.dumps(err_meta, ensure_ascii=False), err_meta)
        except Exception as exc:
            if clip is not None:
                raise
            message = safe_provider_error(exc)
            error_meta = {"status": "error", "message": message, "error_code": "UNKNOWN_ERROR",
                          "provider": provider, "model": model}
            return io.NodeOutput(f"Ошибка: {message}", json.dumps(error_meta, ensure_ascii=False), error_meta)
        finally:
            if bool(config.get("unload_llm", False)):
                unload_local_model(provider, model)

        result, provider_truncated, convert_meta, warnings = _finalize_frames(
            per_image_results, request=request, model_type=model_type, effective_format=effective_format,
            intent=intent, style_block=style_block, custom_style=custom_style, style_key=style_key,
            detail_level=detail_level, prompt=prompt, user_message=user_message, agent_key=agent_key,
            direct_photo=direct_photo,
        )
        style_applied = bool(style_block.strip()) or bool(custom_style.strip())

        response_outcome = _style_outcome(contract, result)
        decision_trace = {
            "pipeline_selected": effective_mode,
            "requested_prompt_mode": prompt_mode,
            "input_mode": "image" if has_image else "text",
            "style_selected": style_applied,
            "style_key": style_key if style_applied else "",
            "style_category": contract.get("category") if contract else "general",
            "camera_override_allowed": bool(contract.get("camera_override_allowed")) if contract else False,
            "camera_override_profile": contract.get("camera_override_profile") if contract else None,
            "post_convert_mode": convert_meta.get("mode") if convert_meta else None,
        }

        t1 = datetime.now(timezone.utc)
        aspect_info = target_shape
        sent_prompt = direct_photo_sent or sent_prompt

        meta_dict = {
            "provider": provider,
            "model": model,
            "agent": agent_key,
            "agent_focus": focus_key,
            "detail": detail_level,
            "intent": intent,
            "creative_freedom": creative_freedom if freedom else None,
            "effective_creative_freedom": freedom,
            "prompt_warnings": warnings,
            **({"reference_notes": used_reference_notes} if used_reference_notes else {}),
            **({"direct_photo_reads": photo_reads} if photo_reads else {}),
            "generation_token_budget": max_tokens,
            "provider_truncated": provider_truncated,
            "model_type": model_type,
            # User-fixed shot facts for video profiles (None = Auto/unset).
            # Absent for image targets — hidden values never leak into a run
            # the moment the model switches away from Video/MiniMax H3.
            "video_params": {
                "duration": eff_video_duration or None,
                "duration_clamped": video_duration_clamped,
                "aspect": None if eff_video_aspect == "Auto" else eff_video_aspect,
                "sound": None if eff_video_sound == "Auto" else eff_video_sound,
                "camera": None if eff_video_camera == "Auto" else eff_video_camera,
            } if is_video_model_type(model_type) else None,
            "prompt_mode": effective_mode,
            "response_format": effective_format,
            "style_applied": style_applied,
            "image_hash": image_hash,
            "target_dimensions": {
                "width": eff_width,
                "height": eff_height,
                "aspect_ratio": aspect_info["ratio_str"],
                "orientation": aspect_info["orientation"],
            } if aspect_info["active"] else None,
            "elapsed_seconds": (t1 - t0).total_seconds(),
            "timestamp": t0.isoformat(),
            "style_category": contract.get("category") if contract else "general",
            "style_required_cues": contract.get("required_cues") if contract else [],
            "forbidden_drift": contract.get("forbidden_drift") if contract else [],
            "camera_override": contract.get("camera_override_profile") if contract else None,
            "preset_support_mode": contract.get("support_mode") if contract else None,
            "preset_support_summary": contract.get("support_summary") if contract else "",
            "response_outcome": response_outcome,
            "decision_trace": decision_trace,
            # Exact system/user prompt of the last real LLM call that produced
            # `result` — debug/audit visibility into what was actually sent.
            # Multi-image batches only keep the last image's pair (same
            # convention as `fallback_reason`/`contract` above).
            "sent_prompt": sent_prompt,
        }
        if clip_image_size is not None:
            meta_dict["clip_image_size"] = clip_image_size
        if kwargs.get("trace_prompt"):
            meta_dict["prompt_trace"] = [{**sent_prompt, "final": result}]
        if fallback_reason:
            meta_dict["fallback_reason"] = fallback_reason
        if image_runs:
            meta_dict["image_runs"] = image_runs
        meta_json = json.dumps(meta_dict, ensure_ascii=False)

        # A provider can answer 200 OK with nothing usable in it. That used to
        # leave the node reporting success with an empty prompt, the only trace
        # being `response_outcome.response_empty` — which itself is only filled
        # in when a style contract was applied.
        if not result.strip():
            err_meta = dict(meta_dict)
            err_meta.update({
                "status": "error",
                "message": "Модель вернула пустой ответ.",
                "error_code": "EMPTY_RESPONSE",
            })
            err_msg = "⚠️ Ошибка: модель вернула пустой ответ. Попробуйте другую модель или измените промпт."
            return io.NodeOutput(err_msg, json.dumps(err_meta, ensure_ascii=False), err_meta)

        return io.NodeOutput(result.strip(), meta_json, meta_dict,
                             ui={"fil_scanner": [{"seed": seed, "prompt_warnings": warnings}]})
