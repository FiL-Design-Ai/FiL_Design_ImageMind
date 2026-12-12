"""FiL Cinema Rig node for ImageMind (V3 API).

Assembles a cinematic shot prompt from five camera-department axes — body,
lens, focal length, aperture, color grade — wrapped in film or digital medium
language, with an optional LLM polish pass.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from comfy_api.latest import io

from ..common.brand import BRAND, CATEGORY_STYLING
from ..common.cinema_rig import (
    MODE_ORIGINAL,
    POLISH_DETERMINISTIC,
    POLISH_LLM,
    POLISH_MODES,
    RIG_DEFAULTS,
    RIG_MODES,
    aperture_options,
    assemble_rig,
    camera_angle_options,
    camera_movement_options,
    camera_options,
    director_preset_options,
    focal_length_options,
    grading_options,
    lens_options,
    lighting_setup_options,
    optics_filter_options,
    setup_mode_options,
    shot_framing_options,
)
from ..common.clean_output import OutputCleanConfig, clean_output
from ..common.io_types import FilProviderConfig
from ..common.models import ModelClient
from ..common.processing import is_valid_model_name, normalize_model_name
from ..common.provider_runtime import safe_provider_error, unload_local_model

logger = logging.getLogger(f"{BRAND}.CinemaRig")
_model_client = ModelClient()

_POLISH_SYSTEM_PROMPT = (
    "Copyedit the supplied visual treatment into one short sentence, up to 35 words. "
    "Keep every visual cue in the input and keep the same level of specificity. "
    "Leave unspecified light sources, colors, subjects and capture settings unspecified. "
    "Return only the edited treatment."
)



class FiLCinemaRig(io.ComfyNode):
    """Assembles a cinematic shot prompt from camera, lens, focal length, aperture, angle, framing, movement, lighting, filter, director style and color grade axes."""

    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="FiLCinemaRig",
            display_name="🎬 Cinema Rig",
            category=CATEGORY_STYLING,
            description=(
                "Assembles a cinematic shot prompt from 11 camera-rig axes: body, lens, focal length, aperture, "
                "angle, framing, movement, lighting, optics filter, director style and color grade, wrapped in film or digital medium language, with an optional LLM polish."
            ),
            inputs=[
                FilProviderConfig.Input(
                    "config",
                    optional=True,
                    tooltip="Provider config from Provider Loader. Only needed for LLM Polish.",
                ),
                io.String.Input(
                    "scene_prompt",
                    default="",
                    multiline=True,
                    tooltip=(
                        "Describe the scene for a new shot. Reshoot ignores this input and writes "
                        "instructions for a downstream image editor."
                    ),
                ),
                io.Combo.Input(
                    "mode",
                    options=RIG_MODES,
                    default=MODE_ORIGINAL,
                    tooltip=(
                        "Original Shot builds a prompt around the scene. For Reshoot, send the reference "
                        "image and rigged_prompt to your image-editing node."
                    ),
                ),
                io.Combo.Input(
                    "setup_mode",
                    options=setup_mode_options(),
                    default=RIG_DEFAULTS["setup_mode"],
                    tooltip=(
                        "With a named style, Director Preset omits default camera, lens, focal length, "
                        "aperture, movement and grade details. Custom Hardware includes them. "
                        "Changed values apply in both modes."
                    ),
                ),
                io.Combo.Input(
                    "camera",
                    options=camera_options(),
                    default=RIG_DEFAULTS["camera"],
                    tooltip="Camera body. Film bodies wrap the prompt in analog stock language, digital in sensor language.",
                ),
                io.Combo.Input(
                    "lens",
                    options=lens_options(),
                    default=RIG_DEFAULTS["lens"],
                    tooltip="Lens glass: spherical or anamorphic optical character.",
                ),
                io.Combo.Input(
                    "focal_length",
                    options=focal_length_options(),
                    default=RIG_DEFAULTS["focal_length"],
                    tooltip="Focal length: from ultra-wide environmental pressure to telephoto compression.",
                ),
                io.Combo.Input(
                    "aperture",
                    options=aperture_options(),
                    default=RIG_DEFAULTS["aperture"],
                    tooltip="Aperture stop: how much of the frame holds focus.",
                ),
                io.Combo.Input(
                    "camera_angle",
                    options=camera_angle_options(),
                    default=RIG_DEFAULTS["camera_angle"],
                    tooltip="Camera angle and elevation relative to the subject.",
                ),
                io.Combo.Input(
                    "shot_framing",
                    options=shot_framing_options(),
                    default=RIG_DEFAULTS["shot_framing"],
                    tooltip="Shot distance and framing scale.",
                ),
                io.Combo.Input(
                    "camera_movement",
                    options=camera_movement_options(),
                    default=RIG_DEFAULTS["camera_movement"],
                    tooltip="Camera movement and rig dynamics.",
                ),
                io.Combo.Input(
                    "lighting_setup",
                    options=lighting_setup_options(),
                    default=RIG_DEFAULTS["lighting_setup"],
                    tooltip="Lighting architecture and atmospheric condition.",
                ),
                io.Combo.Input(
                    "optics_filter",
                    options=optics_filter_options(),
                    default=RIG_DEFAULTS["optics_filter"],
                    tooltip="Lens filter, flares, or film grain texture.",
                ),
                io.Combo.Input(
                    "director_preset",
                    options=director_preset_options(),
                    default=RIG_DEFAULTS["director_preset"],
                    tooltip="Signature director / cinematographer visual style.",
                ),
                io.Combo.Input(
                    "color_grading",
                    options=grading_options(),
                    default=RIG_DEFAULTS["color_grading"],
                    tooltip="Color grade / finish applied over the frame. Disable with the Grade toggle.",
                ),
                io.Boolean.Input(
                    "enable_grading",
                    default=True,
                    tooltip="Apply a separate color grade. The director style and medium can still describe color.",
                ),
                io.Combo.Input(
                    "polish_mode",
                    options=POLISH_MODES,
                    default=POLISH_DETERMINISTIC,
                    tooltip=(
                        "Deterministic assembles the prompt locally. LLM Polish rewrites the style, light, "
                        "and color. Scene text and reference instructions are inserted directly."
                    ),
                ),
            ],
            outputs=[
                io.String.Output(id="rigged_prompt", display_name="rigged_prompt"),
                io.String.Output(id="rig_overlay", display_name="rig_overlay"),
            ],
            search_aliases=[
                "cinema", "cinematic", "film", "camera rig", "director", "shot builder",
                "lens", "aperture", "focal length", "color grading", "hollywood", "anamorphic",
                "angle", "framing", "movement", "lighting", "filter", "krea", "krea 2",
            ],
        )

    @classmethod
    def _polish(cls, config: Optional[dict[str, Any]], look: str) -> str:
        """Return the rewritten look, or an empty string on failure."""
        if not look:
            return ""
        config_is_dict = isinstance(config, dict) and bool(config.get("provider"))
        model = normalize_model_name(str(config.get("model", ""))) if config_is_dict else ""
        if not config_is_dict or not is_valid_model_name(model):
            logger.warning("[CinemaRig] LLM Polish requested without a valid provider config — using the deterministic rig")
            return ""
        provider = str(config.get("provider"))
        try:
            polished = _model_client.generate(
                provider=provider,
                model=model,
                system_prompt=_POLISH_SYSTEM_PROMPT,
                user_prompt=look,
                temperature=float(config.get("temperature", 0.7)),
                rate_limit_ms=int(config.get("rate_limit_ms", 100)),
                max_tokens=int(config.get("max_tokens") or 0),
                timeout=int(config.get("timeout") or 0) or None,
            )
            if getattr(polished, "truncated", False):
                logger.warning("[CinemaRig] LLM Polish was cut off — using the deterministic rig")
                return ""
        except Exception as exc:
            logger.error("[CinemaRig] LLM Polish failed (%s) — using the deterministic rig", safe_provider_error(exc))
            return ""
        finally:
            if bool(config.get("unload_llm", False)):
                unload_local_model(provider, model)
        return clean_output(polished, OutputCleanConfig(strip_non_latin=False))

    @classmethod
    def execute(
        cls,
        scene_prompt: str = "",
        mode: str = MODE_ORIGINAL,
        setup_mode: str = RIG_DEFAULTS["setup_mode"],
        camera: str = RIG_DEFAULTS["camera"],
        lens: str = RIG_DEFAULTS["lens"],
        focal_length: str = RIG_DEFAULTS["focal_length"],
        aperture: str = RIG_DEFAULTS["aperture"],
        camera_angle: str = RIG_DEFAULTS["camera_angle"],
        shot_framing: str = RIG_DEFAULTS["shot_framing"],
        camera_movement: str = RIG_DEFAULTS["camera_movement"],
        lighting_setup: str = RIG_DEFAULTS["lighting_setup"],
        optics_filter: str = RIG_DEFAULTS["optics_filter"],
        director_preset: str = RIG_DEFAULTS["director_preset"],
        color_grading: str = RIG_DEFAULTS["color_grading"],
        enable_grading: bool = True,
        polish_mode: str = POLISH_DETERMINISTIC,
        config: Optional[dict[str, Any]] = None,
        **_kwargs,
    ) -> io.NodeOutput:
        polish = (lambda look: cls._polish(config, look)) if polish_mode == POLISH_LLM else None
        rigged_prompt, rig_overlay = assemble_rig(
            scene_prompt=scene_prompt,
            camera=camera,
            lens=lens,
            focal_length=focal_length,
            aperture=aperture,
            camera_angle=camera_angle,
            shot_framing=shot_framing,
            camera_movement=camera_movement,
            lighting_setup=lighting_setup,
            optics_filter=optics_filter,
            director_preset=director_preset,
            color_grading=color_grading,
            enable_grading=bool(enable_grading),
            mode=mode,
            setup_mode=setup_mode,
            polish=polish,
        )

        return io.NodeOutput(rigged_prompt, rig_overlay)

