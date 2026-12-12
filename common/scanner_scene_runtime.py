"""Read scene inventory with Gemini or local CLIP and compile saved maps."""

import base64
import hashlib
import json
import logging
import re

import numpy as np
from comfy_api.latest import io
from pydantic import ValidationError

from .base import InferenceError
from .config import COMFY_LOCAL_PROVIDER
from .data import AGENT_FOCUSES, get_effective_response_format, is_video_model_type
from .logic import StyleManager, compute_aspect_ratio_info, negative_to_positive_clause
from .model_prompt_adapters import post_convert_prompt
from .processing import comfy_image_to_rgb_uint8, normalize_model_name
from .provider_resilience import http_cause
from .scanner_backdrop import blue_field_reaches_lower_edge, dark_blue_green_margins
from .scanner_arm_ownership import (
    ARM_FINGERS, ARM_FINGERS_QUERY, ARM_JOINT, ARM_JOINT_QUERY, FINGER_CROP, JOINT_CROP,
    ArmJointView, LowerFingersView, agree_hand_connections, has_crossed_plated_hands,
)
from .scanner_evidence_map import ROLE_KINDS, evidence_map, inventory_instructions, normalize_eye_states, observation_schema
from .scanner_eye_rim import EYE_RIM, EYE_RIM_QUERY, EyeRimView, agree_eye_rim, eye_band_crop, eye_rim_candidate
from .scanner_face_expression import (
    EYE_STREAK, EYE_STREAK_QUERY, FACE_EXPRESSION, SINGLE_EYE_EXPRESSION_READ, SINGLE_EYE_FACE_LIGHT_READ, VISIBLE_LIDS,
    EyeStreakView, FaceExpression, SingleEyeExpression, SingleEyeFaceLight, agree_eye_streak, has_closed_eye_streak_cue,
)
from .scanner_garment_grip import (
    GRIP, GRIP_CONTOUR, GRIP_CONTOUR_QUERY, GRIP_CROP, GRIP_POSITION, GRIP_QUERY, GripContourView, GripView,
    agree_garment_grip, agree_grip_contour, has_garment_grip, has_illuminated_garment_contact,
)
from .scanner_grasp import GRASP_READ, GraspView, agree_grasp, apply_grasp, grasp_box, grasp_candidate
from .scanner_gesture_trace import (
    FINGERTIP_CONTACT, GESTURE_TRACE, FingertipContactRead, GestureTrace,
    agree_fingertip_contact, agree_gesture, gesture_clue,
)
from .scanner_ornaments import retain_ear_details, retain_headgear_ornament
from .scanner_hand_pose import single_hand_hint
from .scanner_luminous_grid import measure_described_grid, read_luminous_grid
from .scanner_photo_inventory import (
    FACE_LIGHT, GEMINI_PHOTOGRAPHIC, FaceLight, apply_face_light, gemini_photographic_fields, light_response,
)
from .scanner_pose_expression import FRAME_STANCE_QUERY, FRAME_STANCE_READ, FrameStance, agreed_frame_stance, stance_candidate
from .scanner_photo_layout import (
    PHOTO_LAYOUT, PHOTO_LAYOUT_WITH_RECESS, PLAIN_BACKDROP, PLAIN_BACKDROP_QUERY, PhotoCue, PhotoLayout, PlainBackdropView,
    confirmed_eye_focus, layout_clues, layout_surfaces, preserve_split_light, preserve_subject_focus, reconcile_layout,
)
from .scanner_physical_reconstruction import (
    FACE_SKIN, FACE_SURFACE_DETAIL, PHYSICAL_RECONSTRUCTION, PHYSICAL_RECONSTRUCTION_WITH_RECESS,
    FaceSkinRead, FaceSurfaceDetail, HairFramingRead,
    PhysicalReading, PhysicalReconstruction,
    confirmed_hair_framing, face_detail_crop, observation_sha, preserve_covered_neckline, preserve_frame_cues,
    preserve_surface_finish, preserved_expression, reconcile_face_detail, reconcile_worn_face_paint, visible_clues,
)
from .scanner_practical_construction import (
    PAIRED_COVERAGE, PRACTICAL_CONSTRUCTION, PRACTICAL_CONSTRUCTION_WITH_RECESS, PairedCoverageRead, PracticalConstruction, construction_surfaces,
    has_index_covering, paired_anchors, paired_coverage_anchor, paired_coverage_clues, practical_clues,
)
from .scanner_reference_layout import (
    COMPACT_FACE_DETAIL_READ, COMPACT_REFERENCE_READ, GRIPPED_LAYER_READ, LOCAL_LIGHT_READ, REFERENCE_LAYOUT_READ,
    SINGLE_EYE_ANGLE_READ, SINGLE_EYE_COMPOSITION_READ, SINGLE_EYE_CROP_READ, SINGLE_EYE_SHOULDER_READ,
    CompactFaceDetail, CompactReference, LocalLightRead,
    ReferenceLayout, SingleEyeAngle, SingleEyeComposition, SingleEyeCropRead, SingleEyeShoulderRead,
    StoredCompactReference, StoredReferenceLayout,
    StoredSingleEyeCrop, apply_single_eye_crop, compact_reference_fragments, contrasting_accent_region, measure_light_edges,
    reference_fragments,
)
from .scanner_scene_map import READ_PREFIX, SCENE_MAP_COMPILER_VERSION, SCENE_MAP_MODE, SceneSource, parse_scene_json, unpack_model_json
from .scanner_scene_map_profiles import StoredSceneMap, compile_stored_map, conflicts_with_photography, depict_painted_scene, is_synthetic_medium
from .scanner_portrait_review import DEPTH_QUERY, DepthRead, emphasize_observed_moment, localize_contact, portrait_coverage, roll_sentence
from .scanner_portrait_moment import (
    GRIP_ANGLE_QUERY, MOMENT_QUERY, GripAngle, apply_portrait_moment, measured_cobalt_underlayer, reconcile_red_mark_side,
)
from .scanner_scene_review import (
    MATERIAL_LIGHT_REVIEW, PORTRAIT_REVIEW, REVIEW, Finding, Landmarks, MaterialLightEdit, MaterialLightRead, MaterialLightReview,
    ReviewRead, SceneReview, apply_material_light, basis, claims, material_alternative, material_light_targets, measured_claims,
    portrait_findings, reconcile_review_emission, resolve_material_alternatives, unclassified_marks, validate_findings,
    validate_material_light,
)
from .scanner_intent import apply_background, image_intent, requested_background, required_lettering
from .scanner_prompt_check import check_prompt
from .scanner_creativity import map_presentation, resolve_freedom
from .scanner_roles import role_task
from .scanner_sleeve_contact import (
    SLEEVE_CONTACT, SLEEVE_CONTACT_QUERY, SleeveContactView, agree_sleeve_contact, can_refine_sleeve_contact,
)
from .scanner_surface_response import (
    SURFACE_RESPONSE, SurfaceResponse, finish_candidates, finish_clues, reconcile_finish,
    reconcile_coverage_finish, repeats_surface, resolve_portrait_skin,
)
from .scanner_textures import prioritize_textures
from .scanner_viewpoint import VIEWPOINT_QUERY, VIEWPOINT_READ, check_viewpoint

_styles = StyleManager()
_logger = logging.getLogger(__name__)
_PHOTO_PROSE_MODELS = ("Auto/None", "Auto", "", "MiniMax H3 Image", "Prose (DiT)")

# A focus orders existing evidence and does not add facts to the saved card.
_FOCUS_FIELDS = {
    "Composition": ("framing", "crop", "composition", "positions."),
    "Lighting & Color": ("lighting", "background_color", "background"),
    "Ultra Detail": (".material.", ".additional_materials.", ".surface", ".skin_boundary", ".appearance", ".observed"),
    "Cinematic": ("crop", "composition", "lighting", "background_color"),
    "Emotion & Motion": ("pose", "portrait.", "overlap.", "occlusions"),
}


def _pixel_blocks(image, limit=8 * 1024 * 1024):
    """Yield C-order bytes without materializing a whole strided or GPU batch."""
    if isinstance(image, np.ndarray):
        if image.flags.c_contiguous:
            yield memoryview(image).cast("B")
            return
        size = image.nbytes
    else:
        image = image.detach()
        if image.device.type == "cpu" and image.is_contiguous():
            yield memoryview(image.numpy()).cast("B")
            return
        size = image.numel() * image.element_size()
    if size > limit and image.ndim:
        count = max(1, limit // (size // len(image)))
        for start in range(0, len(image), count):
            block = image[start:start + count]
            yield from _pixel_blocks(block[0] if count == 1 else block, limit)
        return
    pixels = np.ascontiguousarray(image) if isinstance(image, np.ndarray) else image.contiguous().cpu().numpy()
    yield memoryview(pixels).cast("B")


def image_identity(image):
    if image is None:
        return None
    digest = hashlib.sha256()
    for block in _pixel_blocks(image):
        digest.update(block)
    identity = (tuple(image.shape), str(image.dtype), digest.hexdigest())
    return hashlib.sha256(json.dumps(identity).encode("ascii")).hexdigest()


def scene_fingerprint(scene_map, image, agent, focus, seed, *settings):
    reading = not scene_map or scene_map.startswith(READ_PREFIX)
    if reading and seed < 0:
        return float("nan")
    return (scene_map, image_identity(image), agent, focus, seed if reading else None, settings)


def _normalize_gemini_inventory(inventory):
    if isinstance(inventory, dict):
        normalize_eye_states(inventory.get("portrait"))
    # Gemini can add a display label alongside the canonical element ID.
    if isinstance(inventory, dict) and isinstance(elements := inventory.get("elements"), list):
        for element in elements:
            if isinstance(element, dict):
                element.pop("name", None)
                # A bare material label lacks a visual cue. Retain appearance,
                # but do not promote an unsupported guess to a material fact.
                if "material" not in element or isinstance(element["material"], str):
                    element["material"] = None
        if isinstance(overlaps := inventory.get("overlaps"), list):
            ids = {item["id"] for item in elements if isinstance(item, dict) and isinstance(item.get("id"), str)}
            # A generated overlap without two resolvable endpoints cannot be
            # used, and the independent pose text still describes the moment.
            inventory["overlaps"] = [
                edge for edge in overlaps
                if not isinstance(edge, dict)
                or not all(isinstance(edge.get(k), str) for k in ("front", "behind"))
                or (edge["front"] in ids and edge["behind"] in ids)
            ]


def _read_grip_angle(image, face_box, grip, *, processor, max_side, refine, request_options):
    left, top, right, bottom = face_box
    center = (left + right) // 2
    y = max(0, bottom - (bottom - top) // 5)
    box = [0, y, min(1000, center + 130), 1000] if grip.frame_side == "left" else [max(0, center - 130), y, 1000, 1000]
    crop = face_detail_crop(image, box)
    if crop is None:
        return grip
    try:
        with processor.with_max_side(max_side) as sized:
            detail, _, _ = sized.process_single(crop, preserve_detail=True)
        options = request_options | {"images": [detail, request_options["images"][0]], "temperature": 0.0}
        reading = refine(system_prompt=GRIP_ANGLE_QUERY, user_prompt="Read the forearm, hand and cloth contact.", **options)
        return parse_scene_json(unpack_model_json(reading), GripAngle, allow_singleton_array=True).corroborate(grip)
    except (InferenceError, ValueError):
        _logger.debug("Optic Scanner kept its previous garment grip after an inconclusive forearm read.")
        return grip


def _read_garment_grip(image, scene, *, processor, max_side, generate, request_options):
    with processor.with_max_side(max_side) as sized:
        top, bottom = (round(image.shape[1] * fraction) for fraction in GRIP_CROP)
        crop = image[:, top:bottom, :, :]
        cropped = [sized.process_single(view, preserve_detail=True)[0] for view in (crop, crop.flip((2,)))]
    try:
        points = [parse_scene_json(generate(
            system_prompt=GRIP, user_prompt=GRIP_QUERY, **(request_options | {"images": [item]}),
        ), GripView) for item in cropped]
    except InferenceError:
        _logger.warning("Optic Scanner could not obtain the garment grip from Gemini.")
        return None
    except ValueError as exc:
        _logger.debug("Optic Scanner skipped uncertain garment grip: %s", exc)
        return None
    grip = agree_garment_grip(*points, scene.pose or "")
    if grip is None:
        return None
    with processor.with_max_side(max_side) as sized:
        reflected, _, _ = sized.process_single(image.flip((2,)), preserve_detail=True)
    try:
        contours = [parse_scene_json(generate(
            system_prompt=GRIP_CONTOUR, user_prompt=GRIP_CONTOUR_QUERY, **(request_options | {"images": [item]}),
        ), GripContourView) for item in (request_options["images"][0], reflected)]
    except InferenceError:
        _logger.warning("Optic Scanner could not obtain the garment grip contour from Gemini.")
        return grip
    except ValueError as exc:
        _logger.debug("Optic Scanner skipped uncertain garment grip contour: %s", exc)
        return grip
    return agree_grip_contour(grip, *contours)


def _read_split_backdrop(image, subject, primary, *, processor, max_side, refine, request_options):
    pixels = image[0, :, :, :3].detach().cpu().clamp(0, 1).mul(255).round().byte().numpy()
    margins = dark_blue_green_margins(pixels)
    if not margins:
        return None
    cue = primary.cue if primary and primary.is_dark is True and primary.even is True else None
    if not cue:
        if refine is None:
            return None
        with processor.with_max_side(max_side) as sized:
            reflected, _, _ = sized.process_single(image.flip((2,)), preserve_detail=True)
        try:
            views = [parse_scene_json(refine(
                system_prompt=PLAIN_BACKDROP, user_prompt=PLAIN_BACKDROP_QUERY,
                **(request_options | {"images": [item]}),
            ), PlainBackdropView) for item in (request_options["images"][0], reflected)]
        except InferenceError:
            _logger.warning("Optic Scanner could not obtain the split-light backdrop from Gemini.")
            return None
        except ValueError as exc:
            _logger.debug("Optic Scanner skipped uncertain split-light backdrop: %s", exc)
            return None
        if not all(view.is_dark is True and view.even is True and view.cue for view in views):
            return None
        cue = "Both views show a plain dark background"
    subject_name = "her" if re.search(r"\bwoman\b", subject, re.I) else "the subject"
    return PhotoCue(
        cue=f"{cue.rstrip('. ')}; the upper margins read RGB {margins[0]} and {margins[1]}.",
        appearance=f"A dark blue-green backdrop has a soft, even tone behind {subject_name}.",
    )


def _higher_eye_from_centers(points, width, height):
    roll = roll_sentence(points, width, height)
    if roll is None:
        return None
    if not roll:
        return "level"
    return "frame-left" if points[0] < points[2] else "frame-right"


def _confirm_higher_eye(observed, image, processor, max_side, generate, request_options):
    eye_query = (
        "Read both eyelids on the main face, including clearly visible closed lids. "
        "Use the actual center of each lid in the supplied image. Record spatial.eye_centers "
        "with coordinates in the required order [left_y,left_x,right_y,right_x]. Pay special attention to different heights "
        "of the two eyes against the top border."
    )
    height, width = image.shape[1:3]

    def read_side(encoded):
        try:
            answer = generate(
                **(request_options | {"images": [encoded], "temperature": 0.0, "max_tokens": 4096}),
                system_prompt=PORTRAIT_REVIEW, user_prompt=eye_query, transport_retries=2,
                retry_rate_limits=False,
            )
            reading = parse_scene_json(unpack_model_json(answer), Landmarks, allow_singleton_array=True)
            points = reading.spatial.eye_centers if reading.spatial else None
            return _higher_eye_from_centers(points, width, height)
        except (InferenceError, ValueError):
            _logger.debug("Optic Scanner could not confirm the eye line in this view.")
        return None

    direct = read_side(request_options["images"][0])
    if direct is not None and direct == observed:
        return direct
    with processor.with_max_side(max_side) as sized:
        reflected, _, _ = sized.process_single(image.flip((2,)), preserve_detail=True)
    mirrored = read_side(reflected)
    original_side = {"frame-left": "frame-right", "frame-right": "frame-left", "level": "level"}.get(mirrored)
    return original_side if original_side == (direct or observed) else None


def _read_local_light_accent(image, processor, max_side, generate, request_options):
    candidate = contrasting_accent_region(comfy_image_to_rgb_uint8(image, max_side=360))
    if not candidate:
        return None
    hue, box = candidate
    height, width = image.shape[1:3]
    x0, y0, x1, y1 = [round(coord * side / 1000) for coord, side in zip(box, (width, height, width, height))]
    with processor.with_max_side(max_side) as sized:
        detail, _, _ = sized.process_single(image[:, y0:y1, x0:x1, :], preserve_detail=True)
    try:
        raw = generate(
            **(request_options | {"images": [request_options["images"][0], detail], "temperature": 0.0}),
            system_prompt=LOCAL_LIGHT_READ,
            user_prompt=f"Inspect the {hue} patch in the crop. Its bounds in the full frame are {box} on a 0 to 1000 scale.",
            transport_retries=2, retry_rate_limits=False,
        )
        return parse_scene_json(unpack_model_json(raw), LocalLightRead, allow_singleton_array=True).accent
    except (InferenceError, ValueError):
        _logger.info("Optic Scanner kept its reference lighting after an inconclusive local light check.")
        return None


def _read_single_eye_crop(image, detail_views, processor, max_side, generate, request_options):
    strip = max(1, round(image.shape[2] * .18))
    with processor.with_max_side(max_side) as sized:
        margins = [sized.process_single(view, preserve_detail=True)[0]
                   for view in (image[:, :, :strip], image[:, :, -strip:])]
    images = [*request_options["images"], *margins]
    if detail_views:
        images.append(detail_views[0])
    try:
        raw = generate(
            **(request_options | {"images": images, "temperature": 0.0}),
            system_prompt=SINGLE_EYE_CROP_READ,
            user_prompt="Check the original image border and count only the eyes with a visible eyelid.",
            transport_retries=2, retry_rate_limits=False,
        )
        crop = parse_scene_json(unpack_model_json(raw), SingleEyeCropRead, allow_singleton_array=True).crop
    except (InferenceError, ValueError):
        _logger.info("Optic Scanner kept its previous framing after an inconclusive face crop check.")
        return None
    if crop is None:
        return None
    try:
        raw = generate(
            **(request_options | {"temperature": 0.0}),
            system_prompt=SINGLE_EYE_COMPOSITION_READ,
            user_prompt="Measure the visible portrait layout on the full frame. Follow the actual shoulder contour.",
            transport_retries=2, retry_rate_limits=False,
        )
        crop.composition = parse_scene_json(unpack_model_json(raw), SingleEyeComposition, allow_singleton_array=True)
    except (InferenceError, ValueError) as exc:
        _logger.info("Optic Scanner kept the verified face crop without a measured portrait layout: %s", exc)
    if crop.composition and len(detail_views) > 1:
        try:
            raw = generate(
                **(request_options | {"images": [request_options["images"][0], detail_views[-1]], "temperature": 0.0}),
                system_prompt=SINGLE_EYE_SHOULDER_READ,
                user_prompt="Check which visible shoulder meets the image edge and where the hair overlaps it.",
                transport_retries=2, retry_rate_limits=False,
            )
            crop.composition.shoulder = parse_scene_json(
                unpack_model_json(raw), SingleEyeShoulderRead, allow_singleton_array=True,
            ).shoulder
        except (InferenceError, ValueError):
            _logger.info("Optic Scanner kept the full-frame portrait after an inconclusive shoulder check.")
    expression_views = request_options["images"][:1]
    detail = face_detail_crop(image, crop.composition.face_box) if crop.composition else None
    if detail is not None:
        with processor.with_max_side(max_side) as sized:
            expression_views.append(sized.process_single(detail, preserve_detail=True)[0])
    elif detail_views:
        expression_views.append(detail_views[0])
    if crop.composition:
        crop.composition.angle = SingleEyeAngle()
        try:
            raw = generate(
                **(request_options | {"images": expression_views, "temperature": 0.0}),
                system_prompt=SINGLE_EYE_ANGLE_READ,
                user_prompt="Check the apparent head rotation and viewpoint against the visible facial contours.",
                transport_retries=2, retry_rate_limits=False,
            )
            crop.composition.angle = parse_scene_json(
                unpack_model_json(raw), SingleEyeAngle, allow_singleton_array=True,
            )
        except (InferenceError, ValueError):
            _logger.info("Optic Scanner kept the visible crop after an inconclusive camera angle check.")
    try:
        raw = generate(
            **(request_options | {"images": expression_views, "temperature": 0.0}),
            system_prompt=SINGLE_EYE_EXPRESSION_READ,
            user_prompt="Read the eyelid, visible iris and makeup, then compare the mouth opening with the visible teeth.",
            transport_retries=2, retry_rate_limits=False,
        )
        crop.expression = parse_scene_json(unpack_model_json(raw), SingleEyeExpression, allow_singleton_array=True)
    except (InferenceError, ValueError) as exc:
        _logger.info("Optic Scanner kept the earlier expression after an inconclusive face detail check: %s", exc)
    try:
        raw = generate(
            **(request_options | {"images": expression_views, "temperature": 0.0}),
            system_prompt=SINGLE_EYE_FACE_LIGHT_READ,
            user_prompt="Trace the light and shadow on the face without changing the expression or framing.",
            transport_retries=2, retry_rate_limits=False,
        )
        crop.face_light = parse_scene_json(unpack_model_json(raw), SingleEyeFaceLight, allow_singleton_array=True)
    except (InferenceError, ValueError) as exc:
        _logger.info("Optic Scanner kept the scene lighting after an inconclusive face light check: %s", exc)
    return crop


def _read_gripped_layer(image, detail_views, processor, max_side, generate, request_options):
    if not detail_views:
        return None
    y0, y1 = (round(image.shape[1] * fraction) for fraction in GRIP_CROP)
    if y0 == y1:
        return None
    with processor.with_max_side(max_side) as sized:
        middle, _, _ = sized.process_single(image[:, y0:y1], preserve_detail=True)
    try:
        reply = generate(
            **(request_options | {"images": [request_options["images"][0], middle, detail_views[-1]], "temperature": 0.0}),
            system_prompt=f"{COMPACT_REFERENCE_READ}\n\n{GRIPPED_LAYER_READ}",
            user_prompt="Verify the visible grip, where the covering cloth stops the luminous pattern, and light on the hand.",
            transport_retries=2, retry_rate_limits=False,
        )
        reference = parse_scene_json(unpack_model_json(reply), CompactReference, allow_singleton_array=True)
    except (InferenceError, ValueError):
        _logger.info("Optic Scanner kept its previous reading after an inconclusive garment layer check.")
        return None
    if not reference.observations or not (layer := reference.gripped_layer):
        return None
    layer.grid_pitch_per_mille = measure_described_grid(comfy_image_to_rgb_uint8(image, 1536), layer.layer_boundary)
    try:
        grip_reply = generate(
            **(request_options | {"images": [request_options["images"][0], middle], "temperature": 0.0}),
            system_prompt=GRIP_POSITION, user_prompt=GRIP_QUERY, transport_retries=2, retry_rate_limits=False,
        )
        position = parse_scene_json(unpack_model_json(grip_reply), GripView, allow_singleton_array=True)
        if position.position_description():
            layer.grip_position = position
    except (InferenceError, ValueError):
        _logger.info("Optic Scanner kept the visible grip without a confirmed collarbone position.")
    return reference


def _parse_inventory(raw, agent, read_compact):
    """Keep optional photo evidence independent of the validated scene."""
    photo_record = None
    face_box = None
    plain_backdrop = None
    hair_framing = None
    compact = None

    def normalize(inventory):
        nonlocal photo_record, face_box, plain_backdrop, hair_framing, compact
        _normalize_gemini_inventory(inventory)
        if agent == "Raw Realism" and isinstance(inventory, dict):
            if read_compact and (value := inventory.pop("compact_reference", None)) is not None:
                try:
                    compact = CompactReference.model_validate(value)
                except ValidationError as exc:
                    errors = [(error["loc"], error["type"]) for error in exc.errors(include_input=False)]
                    _logger.info("Optic Scanner kept its full inventory after an invalid compact reading: %s", errors)
            photo_record = inventory.pop("photographic", None)
            face_box = inventory.pop("face_box", None)
            if (value := inventory.pop("hair_framing", None)) is not None:
                try:
                    reading = HairFramingRead.model_validate(value)
                    if not conflicts_with_photography(reading.appearance):
                        hair_framing = reading
                except ValueError:
                    _logger.debug("Optic Scanner ignored an invalid optional hair contour in the Gemini inventory.")
            if (value := inventory.pop("plain_backdrop", None)) is not None:
                try:
                    plain_backdrop = PlainBackdropView.model_validate(value, strict=True)
                except ValueError:
                    _logger.debug("Optic Scanner ignored an invalid optional backdrop in the Gemini inventory.")

    observed = parse_scene_json(raw, observation_schema(agent), normalize=normalize)
    return observed, photo_record, face_box, plain_backdrop, hair_framing, compact


def read_gemini_inventory(config, image, image_sha, seed, *, processor, generate, agent="None", focus="None",
                         cloud_only=False, review_material_light=False, read_compact=False):
    model = normalize_model_name(config.get("model", "")) if config and config.get("provider") == "google" else ""
    if not model.lower().removeprefix("models/").startswith("gemini-"):
        if cloud_only:
            raise ValueError("Scene Map: this workflow requests cloud reading. Select Google Gemini in Provider Loader.")
        raise ValueError("Scene Map: select Google Gemini or a ComfyUI Local vision model in Provider Loader, or connect a local vision CLIP.")
    detail_views = []
    with processor.with_max_side(config.get("max_image_side", 1024)) as sized:
        encoded, width, height = sized.process_single(image, preserve_detail=agent == "Raw Realism")
        if read_compact and height >= 2:
            upper = image[:, :round(height * .64), :, :]
            lower = image[:, round(height * .44):, :, :]
            detail_views = [sized.process_single(view, preserve_detail=True)[0] for view in (upper, lower)]
    hand_hint = None if cloud_only else single_hand_hint(image)
    instructions = inventory_instructions(agent, focus, hand_hint=hand_hint)
    if agent == "Raw Realism":
        instructions += "\n\n" + GEMINI_PHOTOGRAPHIC
    if read_compact:
        instructions = COMPACT_REFERENCE_READ + "\n\n" + instructions
    if detail_views:
        instructions += ("\n\nImage 1 is the full reference. Images 2 and 3 are overlapping upper and lower "
                         "crops of the same view. Inspect the crops for small or partly cut-off evidence. "
                         "Use image 1 for composition, lighting balance, and all coordinates. "
                         "Describe a feature common to two views only once.")
    request_options = dict(
        provider="google", model=model, images=[encoded], response_format="json",
        seed=seed, temperature=config.get("temperature", 0.7), max_tokens=config.get("max_tokens", 0),
        timeout=config.get("timeout"), rate_limit_ms=config.get("rate_limit_ms", 100), single_attempt=True,
    )
    raw = generate(
        system_prompt="\n\n".join(filter(None, (role_task(agent, has_image=True), instructions))),
        user_prompt=("Read the full frame for a live-action photograph. Fill compact_reference.observations first, "
                     "then the rest of the inventory. Give each identifying feature and local light effect its own placement."
                     if read_compact else
                     "Record only what is visible. Include gaze and physical signs of motion in pose, "
                     "and visible palette and highlight or shadow characteristics in lighting."),
        transport_retries=2, retry_rate_limits=False,
        **(request_options | {"images": [encoded, *detail_views]}),
    )
    observed, photo_record, face_box, plain_backdrop, hair_framing, compact = _parse_inventory(
        raw, agent, read_compact,
    )
    scene = evidence_map(observed, width=width, height=height)
    recess = bool(review_material_light and scene.skin_hardware and scene.skin_hardware.recess)
    source = SceneSource(image_sha256=image_sha, vision_image_sha256=hashlib.sha256(base64.b64decode(encoded)).hexdigest(),
                         model=model, transport="google-generate-content")
    portrait_crop = None
    if read_compact and has_illuminated_garment_contact(scene):
        focused = _read_gripped_layer(
            image, detail_views, processor, config.get("max_image_side", 1024), generate, request_options,
        )
        if focused:
            portrait = scene.portrait
            if portrait and all(eye and eye.state == "closed" for eye in (portrait.left_eye, portrait.right_eye)):
                # The close view confirms the garment junction. Keep the full-frame eyelid state.
                focused.observations.orientation = portrait.head
                focused.observations.moment = "Both eyes are closed"
            compact = focused
    if read_compact and scene.portrait and (compact is None or (compact.observations and not compact.gripped_layer)):
        portrait_crop = _read_single_eye_crop(
            image, detail_views, processor, config.get("max_image_side", 1024),
            generate, request_options,
        )
    if compact:
        if compact.observations is not None and compact.gripped_layer is None:
            accent = _read_local_light_accent(image, processor, config.get("max_image_side", 1024), generate, request_options)
            if accent and accent not in compact.observations.light_accents:
                compact.observations.light_accents = [accent, *compact.observations.light_accents[:3]]
        elif compact.observations is None and not portrait_crop:
            portrait = scene.portrait
            visible_eyes = portrait and all(
                eye and eye.state in ("open", "narrow", "closed") for eye in (portrait.left_eye, portrait.right_eye)
            )
            coordinate_side = _higher_eye_from_centers(compact.eye_centers, width, height)
            suggested_side = compact.higher_eye or coordinate_side
            if visible_eyes or suggested_side in ("frame-left", "frame-right"):
                compact.higher_eye = _confirm_higher_eye(
                    suggested_side, image, processor, config.get("max_image_side", 1024), generate, request_options,
                )
                if coordinate_side != compact.higher_eye:
                    compact.eye_centers = None
        if portrait_crop:
            compact.eye_centers = None
            compact.higher_eye = None
        if compact.edges:
            measure_light_edges(compact, comfy_image_to_rgb_uint8(image))
        saved = StoredSceneMap(
            scene=scene, source=source, photographic_treatments=gemini_photographic_fields(scene, photo_record),
            compact_reference=StoredCompactReference(observation_sha256=observation_sha(scene), reading=compact),
        )
        if portrait_crop:
            saved.single_eye_crop = StoredSingleEyeCrop(observation_sha256=observation_sha(scene), crop=portrait_crop)
        if _compact_skin_interface(saved):
            if not portrait_crop:
                try:
                    detail = parse_scene_json(generate(
                        system_prompt=COMPACT_FACE_DETAIL_READ, user_prompt="Verify the visible face details only.",
                        transport_retries=1, retry_rate_limits=False,
                        **(request_options | {"images": [encoded, *detail_views], "temperature": 0.0}),
                    ), CompactFaceDetail)
                    checked = {field: text for field, text in detail.model_dump().items()
                               if text and not conflicts_with_photography(text)}
                    if checked:
                        compact.face_detail = CompactFaceDetail(**checked)
                except (InferenceError, ValueError):
                    _logger.info("Optic Scanner kept the compact observations after an inconclusive face detail read.")
            blocks = _compact_photo_draft(saved, saved.single_eye_crop)
            read_material_light(saved, agent, focus, generate, request_options | {"transport_retries": 1}, compact_blocks=blocks)
        return saved, raw
    rate_limited = False

    def refine(**options):
        nonlocal rate_limited
        try:
            return generate(**(options | {"single_attempt": False, "retry_rate_limits": False}))
        except InferenceError as exc:
            http = http_cause(exc)
            if http is not None and http.response.status_code == 429:
                rate_limited = True
                _logger.warning("Optic Scanner stopped optional Gemini reads after HTTP 429; using the evidence already collected.")
            raise

    if agent == "Raw Realism" and not is_synthetic_medium(scene.source_medium) and stance_candidate(scene):
        try:
            with processor.with_max_side(config.get("max_image_side", 1024)) as sized:
                reflected, _, _ = sized.process_single(image.flip((2,)), preserve_detail=True)
            body_reads = []
            for view in (encoded, reflected):
                reply = refine(
                    system_prompt=FRAME_STANCE_READ, user_prompt=FRAME_STANCE_QUERY,
                    **(request_options | {"images": [view], "temperature": 0.0}),
                )
                body_reads.append(parse_scene_json(unpack_model_json(reply), FrameStance))
            if grounded_pose := agreed_frame_stance(*body_reads):
                scene.pose = grounded_pose
        except InferenceError:
            _logger.warning("Optic Scanner could not check frame-relative stance with Gemini.")
        except ValueError as exc:
            _logger.debug("Optic Scanner skipped uncertain frame-relative stance: %s", exc)
    if (not rate_limited and agent == "Raw Realism" and scene.portrait
            and not is_synthetic_medium(scene.source_medium)
            and (face := face_detail_crop(image, face_box)) is not None
            and face.shape[1] * face.shape[2] < image.shape[1] * image.shape[2] // 3):
        try:
            with processor.with_max_side(config.get("max_image_side", 1024)) as sized:
                closeup, _, _ = sized.process_single(face, preserve_detail=True)
            detail_read = parse_scene_json(refine(
                system_prompt=FACE_LIGHT, user_prompt="Read the facial light, texture and lip opening.",
                **(request_options | {"images": [closeup], "temperature": 0}),
            ), FaceLight)
            photo_record = apply_face_light(scene, photo_record, detail_read)
        except (InferenceError, ValueError):
            _logger.warning("Optic Scanner kept the whole-frame reading without facial light detail.")
    treatments = gemini_photographic_fields(scene, photo_record)

    reconstruction = None
    detail = None
    detail_jpeg = None
    eye_focus = None
    if agent == "Raw Realism" and is_synthetic_medium(scene.source_medium):
        try:
            review = refine(
                system_prompt=PHYSICAL_RECONSTRUCTION_WITH_RECESS if recess else PHYSICAL_RECONSTRUCTION,
                user_prompt=visible_clues(scene),
                **request_options,
            )
            reading = parse_scene_json(review, PhysicalReading)
            if any(conflicts_with_photography(value) for value in (reading.subject, reading.framing, reading.lighting)):
                raise ValueError("Physical reconstruction contains source-medium language.")
            reading = preserve_surface_finish(reading, scene.elements)
            reading = preserve_frame_cues(reading, scene)
            reconstruction = PhysicalReconstruction(observation_sha256=observation_sha(scene), reading=reading)
        except InferenceError:
            _logger.warning("Optic Scanner could not obtain a live-action reconstruction from Gemini.")
        except ValueError as exc:
            _logger.warning("Optic Scanner rejected an invalid live-action reconstruction: %s", exc)
    if not rate_limited and reconstruction and (detail := face_detail_crop(image, face_box)) is not None:
        try:
            with processor.with_max_side(config.get("max_image_side", 1024)) as sized:
                detail_jpeg, _, _ = sized.process_single(detail, preserve_detail=True)
            focal_read = refine(
                system_prompt=FACE_SURFACE_DETAIL,
                user_prompt="Read the visible eye rims, nose, and mouth from this crop.",
                **(request_options | {"images": [detail_jpeg]}),
            )
            face_detail = reconcile_face_detail(parse_scene_json(focal_read, FaceSurfaceDetail), reconstruction.reading, scene)
            reconstruction.hair_framing = confirmed_hair_framing(hair_framing, face_detail, scene)
            face_detail = face_detail.model_copy(update={"fringe": None})
            if face_detail.model_dump():
                reconstruction.face_detail = face_detail
            if reconstruction.face_detail or reconstruction.hair_framing:
                reconstruction.detail_view_sha256 = hashlib.sha256(base64.b64decode(detail_jpeg)).hexdigest()
        except InferenceError:
            _logger.warning("Optic Scanner could not obtain a face detail from Gemini.")
        except ValueError as exc:
            _logger.warning("Optic Scanner rejected invalid face detail: %s", exc)
    if review_material_light and not rate_limited and reconstruction and detail_jpeg:
        try:
            local = parse_scene_json(unpack_model_json(refine(
                system_prompt=FACE_SKIN, user_prompt=MOMENT_QUERY,
                **(request_options | {"images": [detail_jpeg, encoded], "temperature": 0.0}),
            )), FaceSkinRead, allow_singleton_array=True)
            skin = local.visible_skin
            if skin and conflicts_with_photography(skin.appearance):
                skin = None
            moment = local.moment
            if moment and moment.mark and moment.mark.color == "red":
                moment = reconcile_red_mark_side(moment, comfy_image_to_rgb_uint8(detail))
            if moment:
                grip = moment.grip
                if grip and grip.thumb_and_curled_fingers and grip.taut_edge and not grip.forearm_rises_inward:
                    grip = _read_grip_angle(image, face_box, grip, processor=processor,
                                            max_side=config.get("max_image_side", 1024), refine=refine,
                                            request_options=request_options)
                surface = (measured_cobalt_underlayer(reconstruction.reading, comfy_image_to_rgb_uint8(image, 1536))
                           if grip else None)
                moment = moment.model_copy(update={"grip": grip, "cobalt_underlayer": surface})
            if skin or moment:
                detail_record = reconstruction.face_detail or FaceSurfaceDetail()
                reconstruction.face_detail = detail_record.model_copy(update={"visible_skin": skin, "moment": moment})
                reconstruction.detail_view_sha256 = hashlib.sha256(base64.b64decode(detail_jpeg)).hexdigest()
        except (InferenceError, ValueError):
            _logger.debug("Optic Scanner kept its previous facial surface detail.")
    if not rate_limited and reconstruction and any(gesture_clue(text) for text in (
        scene.pose, reconstruction.reading.action, reconstruction.reading.overlap,
    )):
        try:
            direct = parse_scene_json(refine(
                system_prompt=GESTURE_TRACE, user_prompt="Trace the visible gesture in this frame.", **request_options,
            ), GestureTrace)
            with processor.with_max_side(config.get("max_image_side", 1024)) as sized:
                reflected, _, _ = sized.process_single(image.flip((2,)), preserve_detail=True)
            mirrored = parse_scene_json(refine(
                system_prompt=GESTURE_TRACE, user_prompt="Trace the visible gesture in this frame.",
                **(request_options | {"images": [reflected]}),
            ), GestureTrace)
            reconstruction.gesture_trace = agree_gesture(direct, mirrored, frame_size=(width, height))
        except InferenceError:
            _logger.warning("Optic Scanner could not obtain the hand-to-face trace from Gemini.")
        except ValueError as exc:
            _logger.debug("Optic Scanner skipped an uncertain hand-to-face trace: %s", exc)
    if not rate_limited and reconstruction:
        try:
            layout = parse_scene_json(refine(
                system_prompt=PHOTO_LAYOUT_WITH_RECESS if recess else PHOTO_LAYOUT,
                user_prompt=layout_clues(scene, reconstruction.reading),
                **request_options,
            ), PhotoLayout)
            eye_focus = layout.eye_focus
            surface_ids = {surface.id for surface in layout_surfaces(reconstruction.reading)}
            layout.placements = [item for item in layout.placements if item.id in surface_ids
                                 and not conflicts_with_photography(item.appearance)]
            for key in ("lighting", "background"):
                cue = getattr(layout, key)
                if cue and conflicts_with_photography(cue.appearance):
                    setattr(layout, key, None)
            layout = reconcile_layout(layout, scene.elements)
            layout.subject_focus = preserve_subject_focus(layout, reconstruction.reading.lighting)
            if layout.lighting or layout.background or layout.placements or layout.subject_focus:
                reconstruction.photo_layout = layout
        except InferenceError:
            _logger.warning("Optic Scanner could not obtain the photographic layout from Gemini.")
        except ValueError as exc:
            _logger.debug("Optic Scanner skipped an uncertain photographic layout: %s", exc)
    portrait = scene.portrait
    eyes = {side: eye for side, eye in (("left", portrait.left_eye), ("right", portrait.right_eye)) if eye} if portrait else {}
    if (not rate_limited and reconstruction and detail is not None and detail_jpeg
            and not (reconstruction.face_detail and reconstruction.face_detail.moment
                     and reconstruction.face_detail.moment.mark)
            and has_closed_eye_streak_cue(eyes, reconstruction.reading.surfaces)):
        try:
            with processor.with_max_side(config.get("max_image_side", 1024)) as sized:
                reflected_face, _, _ = sized.process_single(detail.flip((2,)), preserve_detail=True)
            streaks = [parse_scene_json(refine(
                system_prompt=EYE_STREAK, user_prompt=EYE_STREAK_QUERY,
                **(request_options | {"images": [item]}),
            ), EyeStreakView) for item in (detail_jpeg, reflected_face)]
            reconstruction.closed_eye_streak = agree_eye_streak(*streaks)
        except InferenceError:
            _logger.warning("Optic Scanner could not obtain the closed-eyelid streak from Gemini.")
        except ValueError as exc:
            _logger.debug("Optic Scanner skipped uncertain closed-eyelid streak: %s", exc)
    if not rate_limited and reconstruction and detail_jpeg and any(eye.pupil_visible for eye in eyes.values()):
        try:
            face_views = [detail_jpeg]
            if (eye_view := eye_band_crop(detail)) is not None:
                with processor.with_max_side(config.get("max_image_side", 1024)) as sized:
                    eye_jpeg, _, _ = sized.process_single(eye_view, preserve_detail=True)
                face_views.append(eye_jpeg)
            expression = parse_scene_json(refine(
                system_prompt=FACE_EXPRESSION, user_prompt="Read the actual eyelids, pupils, brows, and whether the lips close or part.",
                **(request_options | {"images": face_views}),
            ), FaceExpression)
            sharper_eye = expression.sharper_eye
            expression = preserved_expression(reconstruction, expression, eyes, portrait.gaze)
            if (eye_focus and sharper_eye and len(eyes) == 2 and all(eye.pupil_visible for eye in eyes.values())
                    and expression.left_lid in VISIBLE_LIDS and expression.right_lid in VISIBLE_LIDS):
                layout = reconstruction.photo_layout or PhotoLayout()
                layout.subject_focus = confirmed_eye_focus(eye_focus, sharper_eye, layout.subject_focus)
                if layout.subject_focus:
                    reconstruction.photo_layout = layout
            if any(expression.model_dump().values()):
                reconstruction.face_expression = expression
        except InferenceError:
            _logger.warning("Optic Scanner could not obtain the facial posture from Gemini.")
        except ValueError as exc:
            _logger.debug("Optic Scanner skipped an uncertain facial posture: %s", exc)
    if not rate_limited and reconstruction and (candidates := finish_candidates(reconstruction.reading.surfaces)):
        try:
            response = parse_scene_json(refine(
                system_prompt=SURFACE_RESPONSE, user_prompt=finish_clues(candidates),
                **request_options,
            ), SurfaceResponse)
            observed_elements = {item.id: item for item in scene.elements}
            surfaces = {}
            finishes = []
            for item in response.surfaces:
                candidate = candidates.get(item.id)
                if not candidate or conflicts_with_photography(item.appearance):
                    continue
                observation = observed_elements.get(item.id)
                if observation and conflicts_with_photography(observation.appearance):
                    observation = None
                surface, finish = reconcile_finish(candidate, item, observation)
                surfaces[surface.id] = surface
                if not repeats_surface(finish, surface.appearance):
                    finishes.append(finish)
            if finishes:
                reading = reconstruction.reading.model_copy(update={
                    "surfaces": [surfaces.get(item.id, item) for item in reconstruction.reading.surfaces],
                })
                selected = response.model_copy(update={"surfaces": finishes})
                reading, selected = reconcile_worn_face_paint(reading, selected, scene.elements)
                reconstruction.reading = reading
                reconstruction.surface_response = selected if selected.surfaces else None
        except InferenceError:
            _logger.warning("Optic Scanner could not obtain the photographic surface finish from Gemini.")
        except ValueError as exc:
            _logger.debug("Optic Scanner skipped uncertain photographic surface finish: %s", exc)
    lower_frame = hand_view = None
    covered_index = reconstruction and has_index_covering(reconstruction.reading.action, reconstruction.reading.overlap)
    if not rate_limited and reconstruction and (scene.skin_hardware or covered_index):
        try:
            candidates = construction_surfaces(reconstruction.reading.surfaces)
            placements = reconstruction.photo_layout.placements if reconstruction.photo_layout else ()
            construction_images = [encoded]
            if covered_index:
                lower_frame = image[:, image.shape[1] // 2:, :, :]
                with processor.with_max_side(config.get("max_image_side", 1024)) as sized:
                    hand_view, _, _ = sized.process_single(lower_frame, preserve_detail=True)
                construction_images.append(hand_view)
            construction = parse_scene_json(refine(
                system_prompt=PRACTICAL_CONSTRUCTION_WITH_RECESS if recess else PRACTICAL_CONSTRUCTION,
                user_prompt=practical_clues(reconstruction.reading, candidates, placements, scene.skin_hardware if recess else None),
                **(request_options | {"images": construction_images}),
            ), PracticalConstruction)
            boundaries = [item for item in construction.boundaries if item.id in candidates
                          and not conflicts_with_photography(item.appearance)]
            subject = construction.subject
            if subject and conflicts_with_photography(subject.appearance):
                subject = None
            if subject or boundaries:
                reconstruction.practical_construction = construction.model_copy(update={
                    "subject": subject, "boundaries": boundaries,
                })
        except InferenceError:
            _logger.warning("Optic Scanner could not obtain the practical costume coverage from Gemini.")
        except ValueError as exc:
            _logger.debug("Optic Scanner skipped uncertain practical costume coverage: %s", exc)
    if not rate_limited and reconstruction and reconstruction.practical_construction and reconstruction.photo_layout:
        anchors = paired_anchors(reconstruction.practical_construction.boundaries, reconstruction.photo_layout.placements)
        if anchors:
            try:
                candidates = construction_surfaces(reconstruction.reading.surfaces)
                response = parse_scene_json(refine(
                    system_prompt=PAIRED_COVERAGE, user_prompt=paired_coverage_clues(candidates, anchors),
                    **request_options,
                ), PairedCoverageRead)
                pair = response.pair
                if pair and paired_coverage_anchor(pair, candidates, anchors) and not any(
                    conflicts_with_photography(item.appearance) for item in (pair.frame_left, pair.frame_right)
                ):
                    reconstruction.paired_coverage = reconcile_coverage_finish(pair, reconstruction.surface_response)
            except InferenceError:
                _logger.warning("Optic Scanner could not obtain the paired costume coverage from Gemini.")
            except ValueError as exc:
                _logger.debug("Optic Scanner skipped uncertain paired costume coverage: %s", exc)
    if (not rate_limited and reconstruction and not reconstruction.gesture_trace and lower_frame is not None and hand_view
            and reconstruction.practical_construction
            and any(item.raised_index == "exposed" for item in reconstruction.practical_construction.boundaries)):
        try:
            contact_task = "Locate the actual points and horizontal positions in this crop, as seen by the viewer."
            contact = parse_scene_json(refine(
                system_prompt=FINGERTIP_CONTACT, user_prompt=contact_task,
                **(request_options | {"images": [hand_view]}),
            ), FingertipContactRead).contact
            if contact:
                with processor.with_max_side(config.get("max_image_side", 1024)) as sized:
                    reflected_hand, _, _ = sized.process_single(lower_frame.flip((2,)), preserve_detail=True)
                other = parse_scene_json(refine(
                    system_prompt=FINGERTIP_CONTACT, user_prompt=contact_task,
                    **(request_options | {"images": [reflected_hand]}),
                ), FingertipContactRead).contact
                reconstruction.fingertip_contact = agree_fingertip_contact(contact, other)
        except InferenceError:
            _logger.warning("Optic Scanner could not obtain the local fingertip contact from Gemini.")
        except ValueError as exc:
            _logger.debug("Optic Scanner skipped uncertain fingertip contact: %s", exc)
    if reconstruction:
        layout = reconstruction.photo_layout or PhotoLayout()
        reconstructed_light = layout.lighting.appearance if layout.lighting else reconstruction.reading.lighting
        split_light = preserve_split_light(scene.lighting, reconstructed_light)
        if split_light:
            layout.lighting = split_light
        if (plain_backdrop or split_light) and not (layout.background or scene.background_color):
            layout.background = _read_split_backdrop(
                image, reconstruction.reading.subject, plain_backdrop,
                processor=processor, max_side=config.get("max_image_side", 1024),
                refine=refine if split_light and not rate_limited else None, request_options=request_options,
            )
        if split_light or layout.background:
            reconstruction.photo_layout = layout
        reconstruction.covered_neckline = preserve_covered_neckline(
            reconstruction.reading, scene.elements, reconstruction.practical_construction, reconstruction.photo_layout,
        )
        ornament = retain_headgear_ornament(
            scene, reconstruction.reading, reconstruction.practical_construction, reconstruction.photo_layout,
        )
        if ornament:
            reconstruction.retained_ornaments = [ornament]
        reconstruction.retained_ear_details = retain_ear_details(scene, reconstruction.reading)
    elif plain_backdrop and not scene.background_color:
        if backdrop := _read_split_backdrop(
            image, scene.subject, plain_backdrop, processor=processor, max_side=config.get("max_image_side", 1024),
            refine=None, request_options=request_options,
        ):
            scene.background_color = backdrop.appearance
    if (reconstruction and not (reconstruction.gesture_trace or reconstruction.fingertip_contact)
            and has_garment_grip(scene.pose, reconstruction.reading.action)):
        if not rate_limited:
            reconstruction.garment_grip = _read_garment_grip(
                image, scene, processor=processor, max_side=config.get("max_image_side", 1024),
                generate=refine, request_options=request_options,
            )
        if reconstruction.garment_grip:
            reconstruction.garment_grip = reconstruction.garment_grip.with_confirmed_tension(
                reconstruction.reading.action, scene.elements, reconstruction.reading.surfaces,
            )
        reconstruction.luminous_grid = read_luminous_grid(
            image, scene.elements, reconstruction.reading, reconstruction.practical_construction,
            reconstruction.garment_grip,
        )
    if (not rate_limited and reconstruction
            and has_crossed_plated_hands(reconstruction.gesture_trace, scene.pose, reconstruction.reading.action)):
        try:
            views = []
            with processor.with_max_side(config.get("max_image_side", 1024)) as sized:
                for fraction in (JOINT_CROP, FINGER_CROP):
                    crop = image[:, round(image.shape[1] * fraction):, :, :]
                    views.append([sized.process_single(view, preserve_detail=True)[0] for view in (crop, crop.flip((2,)))])
            reads = []
            for encoded_views, instructions, query, schema in (
                (views[0], ARM_JOINT, ARM_JOINT_QUERY, ArmJointView),
                (views[1], ARM_FINGERS, ARM_FINGERS_QUERY, LowerFingersView),
            ):
                for encoded_view in encoded_views:
                    reads.append(parse_scene_json(refine(
                        system_prompt=instructions, user_prompt=query,
                        **(request_options | {"images": [encoded_view]}),
                    ), schema))
            background = reconstruction.photo_layout.background if reconstruction.photo_layout else None
            reconstruction.hand_connections = agree_hand_connections(
                reconstruction.gesture_trace, *reads,
                blue_background=bool(background and re.search(r"\bblue\b", background.appearance, re.I)),
            )
            if (reconstruction.hand_connections and reconstruction.hand_connections.blue_background
                    and blue_field_reaches_lower_edge(comfy_image_to_rgb_uint8(image))):
                reconstruction.photo_layout.background = PhotoCue(
                    cue="The same flat blue fills the upper margins and extends beneath the articulated fingers to the lower edge.",
                    appearance="A flat, uninterrupted blue field surrounds the head and fills the foreground beneath the crossed arms to the bottom edge. "
                    "The hanging fingertips stand against this plain blue field.",
                )
        except InferenceError:
            _logger.warning("Optic Scanner could not obtain the forearm and knuckle detail from Gemini.")
        except ValueError as exc:
            _logger.debug("Optic Scanner skipped uncertain forearm and knuckle detail: %s", exc)
    if not rate_limited and agent in ("Portrait", "Raw Realism") and any(eye.pupil_visible for eye in eyes.values()):
        def read_viewpoint(reflected):
            view = encoded
            if reflected:
                with processor.with_max_side(config.get("max_image_side", 1024)) as sized:
                    view, _, _ = sized.process_single(image.flip((2,)), preserve_detail=agent == "Raw Realism")
            return refine(
                system_prompt=VIEWPOINT_READ, user_prompt=VIEWPOINT_QUERY,
                **(request_options | {"images": [view]}),
            )

        try:
            if viewpoint := check_viewpoint(read_viewpoint):
                scene.viewpoint = viewpoint
                if reconstruction:
                    reconstruction.observation_sha256 = observation_sha(scene)
        except InferenceError:
            _logger.warning("Optic Scanner could not obtain the portrait viewpoint from Gemini.")
        except ValueError as exc:
            _logger.debug("Optic Scanner skipped an uncertain portrait viewpoint: %s", exc)
    if (not rate_limited and reconstruction and detail is not None
            and (rim_candidate := eye_rim_candidate(eyes, scene.elements, reconstruction.reading.surfaces))
            and (band := eye_band_crop(detail)) is not None):
        try:
            with processor.with_max_side(config.get("max_image_side", 1024)) as sized:
                views = [sized.process_single(view, preserve_detail=True)[0] for view in (band, band.flip((2,)))]
            rims = []
            for view in views:
                reply = refine(system_prompt=EYE_RIM, user_prompt=EYE_RIM_QUERY, **(request_options | {"images": [view]}))
                rims.append(parse_scene_json(unpack_model_json(reply), EyeRimView))
            reconstruction.eye_rim = agree_eye_rim(rim_candidate, *rims)
        except InferenceError:
            _logger.warning("Optic Scanner could not obtain the eye rim detail from Gemini.")
        except ValueError as exc:
            _logger.debug("Optic Scanner skipped an uncertain eye rim: %s", exc)
    if not rate_limited and reconstruction and can_refine_sleeve_contact(reconstruction.gesture_trace):
        def read_sleeve(view):
            reply = refine(
                system_prompt=SLEEVE_CONTACT, user_prompt=SLEEVE_CONTACT_QUERY,
                **(request_options | {"images": [view]}),
            )
            return parse_scene_json(unpack_model_json(reply), SleeveContactView)

        try:
            trace = reconstruction.gesture_trace
            direct = read_sleeve(encoded)
            if direct.shows_cuff_and_contact(trace.hand_side):
                with processor.with_max_side(config.get("max_image_side", 1024)) as sized:
                    reflected, _, _ = sized.process_single(image.flip((2,)), preserve_detail=True)
                reconstruction.sleeve_contact = agree_sleeve_contact(
                    trace, direct, read_sleeve(reflected),
                )
        except InferenceError:
            _logger.warning("Optic Scanner could not obtain the contact between the fingertip and mouth corner from Gemini.")
        except ValueError as exc:
            _logger.debug("Optic Scanner skipped uncertain cuff and fingertip contact: %s", exc)
    if response := light_response(scene, photo_record):
        treatments["light_response"] = response
    saved = StoredSceneMap(
        scene=scene, source=source, photographic_treatments=treatments, physical_reconstruction=reconstruction,
    )
    saved = review_inventory(saved, agent, focus, refine, request_options, rate_limited=rate_limited)
    spatial = saved.scene_review.spatial
    if (review_material_light and not rate_limited and reconstruction and spatial and spatial.hand_path
            and not (reconstruction.gesture_trace or reconstruction.fingertip_contact)
            and grasp_candidate(scene.pose, reconstruction.reading.action, recess=recess)):
        _, _, y, x = spatial.hand_path
        crop = face_detail_crop(image, grasp_box([x, y]))
        if crop is not None:
            try:
                options = request_options | {"temperature": 0.0}
                with processor.with_max_side(config.get("max_image_side", 1024)) as sized:
                    views = [sized.process_single(view, preserve_detail=True)[0] for view in (crop, crop.flip((2,)))]
                direct, reflected = [parse_scene_json(unpack_model_json(refine(
                    system_prompt=GRASP_READ, user_prompt="Trace the actual contact between the fingertips and what they hold.",
                    **(options | {"images": [view]}),
                )), GraspView, allow_singleton_array=True) for view in views]
                grasp = agree_grasp(direct, reflected, anchor=[x, y])
                if grasp and not any(conflicts_with_photography(value) for value in (grasp.cue, grasp.revealed or "")):
                    saved.scene_review.confirmed_grasp = grasp
            except (InferenceError, ValueError):
                _logger.debug("Optic Scanner kept its previous gesture after an inconclusive grasp check.")
    if review_material_light and not rate_limited:
        read_material_light(saved, agent, focus, refine, request_options)
    if review_material_light and not rate_limited and is_synthetic_medium(scene.source_medium):
        try:
            reference_layout = parse_scene_json(unpack_model_json(refine(
                **(request_options | {"temperature": 0.0}), system_prompt=REFERENCE_LAYOUT_READ,
                user_prompt="Trace the subjects, camera viewpoint and visible light boundaries in this frame.",
            )), ReferenceLayout, allow_singleton_array=True)
            measure_light_edges(reference_layout, comfy_image_to_rgb_uint8(image))
            saved.reference_layout = StoredReferenceLayout(observation_sha256=observation_sha(scene), layout=reference_layout)
        except ValueError as exc:
            _logger.info("Optic Scanner kept the original inventory after an invalid reference layout: %s", exc)
        except InferenceError:
            _logger.info("Optic Scanner kept the original inventory after the reference layout request failed.")
    if portrait_crop:
        saved.single_eye_crop = StoredSingleEyeCrop(observation_sha256=observation_sha(saved.scene), crop=portrait_crop)
    return saved, raw


def read_material_light(saved, agent, focus, generate, request_options, *, compact_blocks=None):
    blocks = compact_blocks
    if blocks is None:
        _, blocks, _ = compile_stored_map(saved, agent, focus)
    measured = measured_claims(saved)
    parts = claims(blocks)
    editable = {parts[i]["field"]: i for i in sorted(material_light_targets(blocks))
                if parts[i]["text"].rstrip(".!?") not in measured}
    if not editable:
        return
    reconstruction = saved.physical_reconstruction
    cues = {item.id: item.cue for item in reconstruction.reading.surfaces} if reconstruction else {}
    existing = {part["field"]: part["text"] for part in parts}
    marks = unclassified_marks(saved)
    editable_claims = {}
    for field in editable:
        group = field.rsplit(".", 1)[0]
        if field in marks:
            editable_claims[field] = {"surface_cue": marks[field], "visual_only": True}
        else:
            editable_claims[field] = {"draft": existing[field]}
            if field.startswith("elements."):
                editable_claims[field].update(
                    surface_cue=cues.get(field.split(".")[1]), draft_finish=existing.get(group + ".surface"),
                )
    inventory = {
        "editable_claims": editable_claims,
        "fixed_context": [part["text"] for part in parts if part["text"].rstrip(".!?") in measured or part["field"] in {
            "frame+subject", "crop", "composition", "pose", "occlusions", "background",
        } or (part["field"].startswith(("reference.", "portrait.")) and part["field"] not in editable)
            or part["field"].endswith((".placement", ".coverage"))],
        "observed_surfaces": [element.model_dump() for element in saved.scene.elements],
    }
    try:
        review_tasks = MATERIAL_LIGHT_REVIEW
        if compact_blocks is not None:
            review_tasks += ("\n\nFixed optical overlays and eye graphics are independent of receiving-surface light. "
                             "Keep graphic bands out of lighting edits. Preserve the skin's tonal variation between "
                             "colored highlights. Localize the sheen, shadow transitions and color to their surfaces.")
        reply = generate(
            system_prompt=review_tasks, user_prompt=json.dumps(inventory, ensure_ascii=False),
            **(request_options | {"temperature": 0.0}),
        )
        read = parse_scene_json(unpack_model_json(reply), MaterialLightRead)
        findings = []
        for field, proposal in read.edits.items():
            if field not in editable:
                continue
            try:
                edit = MaterialLightEdit.model_validate(proposal)
                if (compact_blocks is not None and field in {"lighting", "lighting.accents"}
                        and re.search(r"\b(?:glitch|scanlines?|graphic overlay|chromatic aberration|pixel bands?)\b", edit.text, re.I)):
                    continue
                finding = Finding(kind="contradiction", target=editable[field], cue=edit.cue, text=edit.text)
                validate_material_light([finding], blocks, conflicts_with_photography, measured=measured)
            except ValueError:
                continue
            findings.append(finding)
        review = MaterialLightReview(basis=basis(saved, blocks), findings=findings)
        if compact_blocks is not None:
            saved.compact_reference.material_light = review
        else:
            saved.scene_review.material_light = review
    except InferenceError:
        _logger.warning("Optic Scanner could not verify the material and lighting together.")
    except ValueError as exc:
        _logger.warning("Optic Scanner rejected the material and lighting review: %s", exc)


def review_inventory(saved, agent, focus, generate, request_options, *, rate_limited=False):
    """One final image comparison. Never re-read a saved map during compilation."""
    saved = saved.model_copy(update={"scene_review": None})
    _, blocks, _ = compile_stored_map(saved, agent, focus)
    review = SceneReview(basis=basis(saved, blocks), agent=agent, status="rate_limited", findings=[])
    if not rate_limited:
        inventory = {i: part for i, part in enumerate(claims(blocks))}
        try:
            options = request_options | {"temperature": 0.0}
            if getattr(saved.scene, "portrait", None):
                query = "Read the visible landmarks. Include mark_x with mark."
                if agent == "Raw Realism" and any(
                    re.search(r"\b(?:grid|lattice|mesh)\b", p["text"], re.I)
                    and re.search(r"\b(?:glow\w*|luminous|light[- ]emitting|projection)\b", p["text"], re.I)
                    for p in inventory.values()
                ):
                    query += (' For a luminous grid on the torso, describe the color between the lines in "pattern". '
                              'Return "face_spill" as "strong", "faint", "absent", or "uncertain" based on whether '
                              'the grid color visibly lights the skin of the cheeks and nose. Ignore colored hair, '
                              'makeup and markings when judging the light on the face.')
                if agent == "Raw Realism" and any(
                    p["field"] == "portrait.head_tilt" and p["text"].lower().strip(".") == "neutral"
                    for p in inventory.values()
                ):
                    query += (' Check head pitch independently from eye direction. Inspect the base plane of the nose, '
                              'both nostril openings and underside of chin. State the anatomical evidence in "pitch_cue" '
                              'before deciding "chin". A frontal head can be tipped back with its chin held high even '
                              'while the eyes look down at the lens.')
                if any("forearm" in p["text"].lower() and "mouth" in p["text"].lower() for p in inventory.values()):
                    query += " Inspect the forearm crossing the mouth. Include arm coordinates."
                    if agent == "Raw Realism":
                        query += (' Also return "shoulders" with a short sentence describing the visible material '
                                  'covering the two shoulders, or null if uncertain.')
                raw = generate(system_prompt=PORTRAIT_REVIEW, user_prompt=query, **options)
                landmarks = parse_scene_json(unpack_model_json(raw), Landmarks, allow_singleton_array=True)
                review.spatial = localize_contact(landmarks.spatial, landmarks.lips)
                if not any(landmarks.model_dump().values()):
                    raise ValueError("No visible landmarks")
                images = options.get("images")
                encoded = images[0] if images and agent == "Raw Realism" else None
                read = ReviewRead(findings=portrait_findings(
                    landmarks, blocks, saved.scene.width, saved.scene.height, encoded=encoded,
                ))
                spatial = review.spatial
                pairs = [p["field"] for p in inventory.values() if p["field"].startswith("overlap.")]
                if spatial and (spatial.immersion not in (None, "absent") or len(pairs) > 1):
                    try:
                        depth = generate(system_prompt=DEPTH_QUERY, user_prompt="Pairs: " + json.dumps(pairs), **options)
                        spatial.depth = parse_scene_json(depth, DepthRead)
                    except (InferenceError, ValueError):
                        # Partial coverage reports missing contact evidence without losing prior reads.
                        spatial.depth = None
            else:
                inventory.pop(0, None)
                raw = generate(system_prompt=REVIEW, user_prompt=json.dumps(inventory, ensure_ascii=False), **options)
                read = parse_scene_json(raw, ReviewRead)
            validate_findings(read.findings, blocks, lambda s: agent == "Raw Realism" and conflicts_with_photography(s))
            review.findings = read.findings
            review.status = "checked"
        except InferenceError as exc:
            http = http_cause(exc)
            review.status = "rate_limited" if http is not None and http.response.status_code == 429 else "unavailable"
        except ValueError as exc:
            _logger.debug("Optic Scanner rejected an optional landmark review: %s", exc)
            review.status = "invalid"
    return saved.model_copy(update={"scene_review": review})


def _focus_evidence(fragments, focus):
    if focus == "Perfect Imperfections":
        return prioritize_textures(fragments)
    patterns = _FOCUS_FIELDS.get(focus)
    if not patterns:
        return fragments, []
    prioritized, retained = [], []
    for paragraph in fragments:
        rest = []
        for entry in paragraph:
            field = entry["field"]
            if any(field == pattern or ("." in pattern and pattern in field) for pattern in patterns):
                prioritized.append(entry)
            else:
                rest.append(entry)
        if rest:
            retained.append(rest)
    ordered = [retained[0][:1], prioritized, retained[0][1:], *retained[1:]] if prioritized else fragments
    return ordered, []


def prioritize_focus(fragments, focus):
    return _focus_evidence(fragments, focus)[0]


def _apply_target_frame(fragments, width, height):
    """Adapt output framing without modifying the observations in the saved map."""
    aspect = compute_aspect_ratio_info(width, height)
    if not aspect["active"]:
        return
    ratio = width / height
    orientation = "square" if width == height else "horizontal" if width > height else "vertical"
    layout = "ultrawide horizontal" if ratio >= 2 else orientation
    lateral = (" The surroundings extend to either side of the subject."
               if ratio >= 2 else "")
    opening = fragments[0]
    for part in opening:
        if part["field"] in ("frame+subject", "framing+subject", "photographic.frame+subject"):
            part["text"] = re.sub(
                r"^(A (?:(?:tight|wide|full-length|close-up) )?)(?:vertical|horizontal|square|portrait|landscape)(?=[ ,])",
                rf"\g<1>{orientation}", part["text"], count=1, flags=re.I,
            )
        elif part["field"] in ("crop", "composition"):
            part["text"] = re.sub(
                r"\b(?:vertical|horizontal|square) (?=(?:frame|canvas|composition|format)\b)",
                f"{orientation} ", part["text"], flags=re.I,
            )
    article = "An" if ratio >= 2 else "A"
    opening.insert(1, {"field": "target.frame", "text": f"{article} {layout} {aspect['ratio_str']} frame.{lateral}"})


def _compact_skin_interface(saved):
    return bool(getattr(saved.scene, "skin_hardware", None) and getattr(saved.scene, "portrait", None)
                and saved.compact_reference and saved.compact_reference.reading.observations
                and not saved.compact_reference.reading.gripped_layer)


def _compact_photo_draft(saved, verified_crop):
    blocks = compact_reference_fragments(
        saved.compact_reference.reading, saved.scene.width, saved.scene.height,
        keep_viewpoint=not (verified_crop and verified_crop.crop.composition),
        expression=verified_crop.crop.expression if verified_crop else None,
        skin_interface=_compact_skin_interface(saved),
    )
    if verified_crop:
        apply_single_eye_crop(blocks, verified_crop.crop)
    return blocks


def _assemble(saved, agent, focus, direction, model_type, effective_format, detail_level, background, lettering,
              freedom=None, width=0, height=0):
    _, fragments, treatments = compile_stored_map(saved, agent, focus)
    if agent == "Raw Realism" and freedom == "Exact" and effective_format == "text":
        if apply_material_light(saved, fragments, conflicts_with_photography):
            treatments.append("material_light")
        if "physical_reconstruction" in treatments:
            resolve_material_alternatives(saved, fragments)
            reconcile_review_emission(fragments)
            if ("scene_review" in treatments and (grasp := saved.scene_review.confirmed_grasp)
                    and apply_grasp(fragments, grasp)):
                treatments.append("confirmed_grasp")
    if agent == "Raw Realism" and freedom == "Exact" and "scene_review" in treatments:
        emphasize_observed_moment(fragments)
    if (agent == "Raw Realism" and freedom == "Exact" and effective_format == "text"
            and "physical_reconstruction" in treatments and (detail := saved.physical_reconstruction.face_detail)
            and apply_portrait_moment(fragments, detail.moment, detail.visible_skin,
                                      stylized=is_synthetic_medium(getattr(saved.scene, "source_medium", None)),
                                      incompatible=conflicts_with_photography, composition=getattr(saved.scene, "composition", None))):
        treatments.append("portrait_moment")
    if agent == "Raw Realism" and is_synthetic_medium(getattr(saved.scene, "source_medium", None)):
        depict_painted_scene(fragments)
    if (agent == "Raw Realism" and "physical_reconstruction" in treatments
            and not saved.scene.skin_hardware and resolve_portrait_skin(fragments)):
        treatments.append("portrait_skin")
    if (agent == "Raw Realism" and freedom == "Exact" and effective_format == "text"
            and model_type in _PHOTO_PROSE_MODELS and not background and not lettering):
        verified_crop = saved.single_eye_crop
        if verified_crop and verified_crop.observation_sha256 != observation_sha(saved.scene):
            verified_crop = None
        if (focus == "None" and (compact := saved.compact_reference)
                and compact.observation_sha256 == observation_sha(saved.scene)):
            fragments = _compact_photo_draft(saved, verified_crop)
            treatments = ["compact_reference"]
            if verified_crop:
                treatments.append("single_eye_crop")
            if compact.material_light and apply_material_light(
                    saved, fragments, conflicts_with_photography, review=compact.material_light):
                treatments.append("material_light")
            verified_crop = None
        elif (layout := saved.reference_layout) and layout.observation_sha256 == observation_sha(saved.scene):
            fragments = reference_fragments(layout.layout, saved.scene.width, saved.scene.height)
            treatments = ["reference_layout"]
        if verified_crop:
            apply_single_eye_crop(fragments, verified_crop.crop)
            treatments.append("single_eye_crop")
    if background:
        apply_background(fragments, background)
    if width and height:
        _apply_target_frame(fragments, width, height)
    fragments, textures = _focus_evidence(fragments, focus)
    if direction:
        fragments.insert(1, direction)
    fragments = [paragraph for paragraph in fragments if paragraph]
    result = "\n\n".join(" ".join(entry["text"] for entry in block) for block in fragments)
    conversion = None
    if effective_format == "tags":
        result = ", ".join(fragment["text"].rstrip(".!?") for paragraph in fragments for fragment in paragraph)
    elif effective_format != "text" or model_type not in _PHOTO_PROSE_MODELS:
        result, conversion = post_convert_prompt(result, model_type, effective_format, detail_level=detail_level,
                                                 lettering=lettering)
    return result, fragments, treatments, textures, conversion


def _difference(result: str, baseline: str) -> str:
    if result == baseline:
        return "same"
    return "format" if result.split() == baseline.split() else "changed"


def _compile_with_effects(saved, agent, focus, *, model_type, response_format, detail_level,
                          seed, style_selections, custom_style, prompt, negative_prompt, creative_freedom="Auto",
                          width=0, height=0):
    effective_format = get_effective_response_format(model_type, response_format)
    freedom = resolve_freedom(creative_freedom, has_image=True, video=is_video_model_type(model_type))
    # Resolve random styles only once. Compare the final emitted strings with
    # the other selector, all direction fields and the model adapter held fixed.
    styles = _styles.get_active_styles(seed=max(0, seed), **(style_selections or {}))
    background = requested_background(prompt)
    lettering = required_lettering(prompt)
    direction = [{"field": f"style.{key}", "text": entry[1]} for key, entry in styles.items()]
    direction += [{"field": field, "text": value.strip()} for field, value in (
        ("style.creative", map_presentation(freedom, saved.scene)),
        ("style.custom", custom_style), ("prompt", "" if background else prompt),
        ("negative_prompt", negative_to_positive_clause(negative_prompt, model_type)),
    ) if value and value.strip()]

    def assemble(role, emphasis):
        return _assemble(saved, role, emphasis, direction, model_type, effective_format, detail_level,
                         background, lettering, freedom, width, height)

    result, fragments, treatments, textures, conversion = assemble(agent, focus)
    review_status = None
    if saved.scene_review and "reference_layout" not in treatments:
        review_status = saved.scene_review.status
        if review_status == "checked" and "scene_review" not in treatments:
            review_status = "stale"
        treatments = [t for t in treatments if t != "scene_review"]
    effects = {
        "agent": "off" if agent == "None" else _difference(result, assemble("None", focus)[0]),
        "focus": "off" if focus == "None" else _difference(result, assemble(agent, "None")[0]),
        "textures": textures,
    }
    meta = {
        "creative_freedom": creative_freedom if freedom else None,
        "effective_creative_freedom": freedom,
        "response_format": effective_format,
        "scene_fragments": fragments,
        "styles": {key: entry[0] for key, entry in styles.items()},
        "scene_effects": effects,
    }
    if width and height:
        meta["target_size"] = {"width": width, "height": height}
    if review_status:
        meta["scene_review_status"] = review_status
        if review_status == "checked" and getattr(saved.scene, "portrait", None):
            coverage = portrait_coverage(saved, fragments, result)
            meta["portrait_coverage"] = coverage
            if {"uncertain", "omitted"} & set(coverage.values()):
                meta["scene_review_status"] = "partial"
    if conversion is not None:
        meta["model_conversion"] = conversion
    if saved.photographic_treatments or saved.physical_reconstruction or saved.reference_layout or saved.compact_reference:
        meta["applied_photographic_treatments"] = treatments
    return result, meta


def scene_effects(saved: StoredSceneMap, agent: str, focus: str, *, model_type="Auto/None",
                  response_format="text", detail_level="normal", seed=0, style_selections=None,
                  custom_style="", prompt="", negative_prompt="", creative_freedom="Auto") -> dict:
    """Compare a saved map locally, without a new vision read."""
    if agent not in ROLE_KINDS or focus not in AGENT_FOCUSES:
        raise ValueError("Scene Map: unknown Agent or Focus.")
    _, meta = _compile_with_effects(
        saved, agent, focus, model_type=model_type, response_format=response_format, detail_level=detail_level,
        seed=seed, style_selections=style_selections, custom_style=custom_style, prompt=prompt,
        negative_prompt=negative_prompt, creative_freedom=creative_freedom,
    )
    return meta["scene_effects"]


def execute_scene_map(scene_map, image, seed, agent, focus, clip, *, model_type, response_format, detail_level,
                      config, processor, generate, style_selections, custom_style, prompt, negative_prompt,
                      creative_freedom="Auto", width=0, height=0):
    if agent not in ROLE_KINDS or focus not in AGENT_FOCUSES:
        raise ValueError("Scene Map: unknown Agent or Focus.")
    if image is not None and image.shape[0] != 1:
        raise ValueError("Scene Map: connect one image.")
    image_sha = image_identity(image)
    reading = not scene_map or scene_map.startswith(READ_PREFIX)
    observations = None
    if reading:
        if image_sha is None:
            raise ValueError("Scene Map: connect one image to read, or supply a saved map.")
        # An external constant request keeps the image-driven workflow in read
        # mode even when the UI stores the last scene. Never run local vision here.
        cloud_only = scene_map == "read:v3:cloud"
        if clip is not None and not cloud_only:
            from .scanner_local_inventory import read_local_inventory

            saved, raw, observations = read_local_inventory(clip, image, image_sha, seed, agent=agent, focus=focus)
        elif not cloud_only and config and config.get("provider") == COMFY_LOCAL_PROVIDER:
            from .local_llm import vision_clip
            from .scanner_local_inventory import read_local_inventory

            model = normalize_model_name(config.get("model", ""))
            with vision_clip(model, unload_after=bool(config.get("unload_llm"))) as local_clip:
                saved, raw, observations = read_local_inventory(
                    local_clip, image, image_sha, seed, agent=agent, focus=focus,
                    model_name=model, max_side=config.get("max_image_side", 1024),
                )
        else:
            review_material_light = (
                agent == "Raw Realism"
                and get_effective_response_format(model_type, response_format) == "text"
                and resolve_freedom(creative_freedom, has_image=True, video=is_video_model_type(model_type)) == "Exact"
            )
            read_compact = (review_material_light and focus == "None" and model_type in _PHOTO_PROSE_MODELS
                            and not requested_background(prompt) and not required_lettering(prompt))
            saved, raw = read_gemini_inventory(config, image, image_sha, seed, processor=processor, generate=generate,
                                               agent=agent, focus=focus, cloud_only=cloud_only,
                                               review_material_light=review_material_light, read_compact=read_compact)
    else:
        saved = parse_scene_json(scene_map, StoredSceneMap)
        if image_sha is not None and (saved.source is None or saved.source.image_sha256 != image_sha):
            raise ValueError("Scene Map: this map belongs to another image. Read again or disconnect IMAGE.")

    result, compiled = _compile_with_effects(
        saved, agent, focus, model_type=model_type, response_format=response_format, detail_level=detail_level,
        seed=seed, style_selections=style_selections, custom_style=custom_style, prompt=prompt,
        negative_prompt=negative_prompt, creative_freedom=creative_freedom,
        width=width, height=height,
    )
    lettering = required_lettering(prompt)
    intent = image_intent(prompt)
    warnings = check_prompt(result, request=prompt, required_text=lettering,
                            fragments=compiled["scene_fragments"])
    if agent == "Raw Realism" and compiled["response_format"] == "text" and compiled["effective_creative_freedom"] == "Exact":
        for part in claims(compiled["scene_fragments"]):
            if part["field"].startswith(("elements.", "details.")) and material_alternative(part["text"]):
                warnings.append({"code": "conflict", "detail": part["text"][:160], "frame": 1})
    status = compiled.get("scene_review_status")
    if status == "partial":
        for state in ("uncertain", "omitted"):
            names = [k.replace("_", " ") for k, v in compiled["portrait_coverage"].items() if v == state]
            if names:
                reason = "Unconfirmed" if state == "uncertain" else "Missing from final prompt"
                warnings.append({"code": "scene_review", "detail": f"{reason} — {', '.join(names)}.", "frame": 1})
    elif status and status != "checked":
        warnings.append({"code": "scene_review", "detail": f"Scene review skipped ({status}).", "frame": 1})
    if intent in ("edit", "stylize") and not requested_background(prompt):
        warnings = [w for w in warnings if w["code"] != "command"]
        warnings.append({"code": "unresolved_edit", "detail": prompt[:120], "frame": 1})
    metadata = {
        **compiled,
        "intent": intent,
        "prompt_warnings": warnings,
        "prompt_mode": SCENE_MAP_MODE,
        "model_type": model_type,
        "scene_map": saved.model_dump(),
        "compiler_version": 3 if saved.scene.schema_version == 3 else SCENE_MAP_COMPILER_VERSION,
        "agent": agent,
        "vision_read": reading,
        "text_sha256": hashlib.sha256(result.encode("utf-8")).hexdigest(),
    }
    if reading:
        metadata["vision_raw"] = str(raw)
    if observations is not None:
        metadata["position_reads"] = observations
    if focus != "None":
        metadata["agent_focus"] = focus
    return io.NodeOutput(
        result, json.dumps(metadata, ensure_ascii=False), metadata,
        ui={"fil_scanner": [{
            "creative_freedom": creative_freedom,
            "prompt_warnings": warnings,
            "scene_request": scene_map, "scene_map": saved.model_dump_json(),
            "scene_fragments": compiled["scene_fragments"], "scene_effects": compiled["scene_effects"],
            "scene_agent": agent, "scene_focus": focus, "seed": seed,
        }]},
    )
