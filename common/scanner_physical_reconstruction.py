"""Structured, photographable reconstruction of a synthetic reference."""

import hashlib
import json
import re
from typing import Literal

from pydantic import AliasChoices, ConfigDict, Field, field_validator

from .scanner_arm_ownership import HandConnections, has_facial_crossing, is_arm_coverage
from .scanner_evidence_map import Element, EvidenceMap, Eye
from .scanner_eye_rim import EyeRim
from .scanner_face_expression import FaceExpression, expression_fields, head_clauses, observed_gaze, visible_expression
from .scanner_garment_grip import GarmentGrip
from .scanner_gesture_trace import (
    FingertipContact, GestureTrace, describe_fingertip_contact, describe_gesture, gesture_clue, remove_index_contact,
)
from .scanner_luminous_grid import LuminousGrid, repeats_grid_description
from .scanner_ornaments import RetainedEarDetails, RetainedOrnament
from .scanner_photo_layout import PhotoLayout
from .scanner_portrait_moment import PortraitMoment
from .scanner_practical_construction import (
    PairedCoverage, PracticalConstruction, construction_surfaces, expose_index_finger, paired_anchors,
    paired_coverage_anchor, paired_coverage_fragments, practical_opening,
)
from .scanner_scene_map import DetailID, SHA256, SceneModel, VisualText
from .scanner_sleeve_contact import SleeveContact, can_refine_sleeve_contact
from .scanner_surface_response import SurfaceResponse, finish_appearance, finish_candidates
from .scanner_viewpoint import FaceViewpoint, viewpoint_sentence


PHYSICAL_RECONSTRUCTION = """Inspect the image itself. Build a live-action reconstruction that could have been physically photographed at the same instant, in the same framing. The supplied contour clues can point to small details. Check each against the image. Treat the image as the authority for surface material, brightness, and what is covered. The machine assembles the prompt from the following fields. Return one JSON object with exactly these fields and no other text:
{"subject":"noun phrase with its article","framing":"shot framing and placement","face":{"turn":null,"tilt":null,"gaze":null,"eye_visibility":null},"body_posture":null,"action":null,"overlap":null,"surfaces":[{"id":"lowercase_name","cue":"visible source evidence","appearance":"one or two sentences"}],"lighting":"photographic light and depth"}

Subject names the physically realizable thing in the shot. For a stylized humanoid, use a real person in a fitted costume or a constructed practical prop according to the visible anatomy. For the hardware on a performer, locate the actual parts and their physical finish rather than using a generic robot or CGI label. Framing states the crop and the viewpoint once. Check where the subject meets the frame and distinguish a low viewpoint from a chin lifted at eye level. Face states turn and tilt independently of gaze. In eye_visibility preserve any visible iris tint, pupils and surrounding whites. A closed eyelid or a black opaque lens stays closed or opaque, with gaze unset when neither pupil is readable. Body_posture describes the visible angle or weight of the torso and any support that can actually be seen. Action describes the distinct hand positions and exact point of contact. Use null for fields that do not apply.

Keep the scale of the depicted world and its relationships. Ordinary people, vehicles and buildings keep their normal scale. A miniature, toy or figurine needs separate scale evidence, such as a model base, a display enclosure or a real-size object beside it. Flat fills, geometric silhouettes and simplified anatomy alone give no evidence of miniature scale. Apply this across the subject, action, surfaces and lighting.

In overlap, prioritize the contour that changes which parts of the face or gesture actually appear. Trace the near edge from one end to the other. If a hand or arm crosses the face, state exactly which facial landmarks vanish behind it and which landmarks remain above or below it. Locate the ends of the crossing edge in the frame and distinguish a diagonal from a horizontal edge. For a facial appliance, preserve each visible region of the nose, lips and chin as actual skin, hidden behind a part, or formed by the appliance. When a contour clue describes a boundary you can see, carry its specific coverage into the new reading, including the hidden part. Do not trade these relations for a generic mention of crossed limbs, metal around a face, or hair framing the cheek.

Inspect the visible surface at each design-critical boundary. For any painted, luminous or patterned region, first locate its outer edge and compare the color and texture between its lines to a known patch of bare skin. If the surface between lines stays solid-colored and skin cannot be seen, describe the pattern on the opaque colored surface, including its scale relative to a nearby hand or seam. Use words like bare or exposed only for areas with visible skin. A bright colored iris does not become an emitter. Preserve painted eyeliner, actual lip color, graphic markings, fabric grain and local wear only where they appear. Locate colors, fingers and major contours using frame-left and frame-right. Describe the fine unevenness of manufactured materials, makeup or skin only at the given surface. Give each surface a distinct ID and a concrete visual cue such as an interrupted contour, a blush edge, a cast shadow or a hard specular break. Use no more than nine surfaces.

Lighting states which visible planes are lit, how the light falls off, which colors reflect onto nearby surfaces, and what falls out of focus. Reproduce the reference palette and contrast. Every emitted sentence must describe a physically photographed scene. Use concrete material and light descriptions in English. Exclude source-medium labels, render jargon, prompt instructions, equipment and invented scenery. Do not copy the schema or the wording of this request into the values."""

_RECESS_CONTACT = """Trace a hand to the surface actually caught between its fingertips. When it lifts strands, cloth or a loose layer, name that layer and describe the tension and what the lifted edge exposes. A hand can be near one surface while gripping another. For an exposed mechanism or inset, follow the visible rims from origin to end. Say what lies at the depth of the recess, which edges sit above it, where it widens or leaves the frame, and how much of the body region it occupies. Distinguish a deep opening with inward-facing sides from a raised part attached over a continuous surface. A material name alone does not establish depth, contact or coverage."""
_RECESS_LIGHT = (
    "Compare the furthest plane struck by the colored spill with the light on the face and the visible body. "
    "A bright local emitter may light a nearby rim and leave the face under a different, softer light."
)
PHYSICAL_RECONSTRUCTION_WITH_RECESS = PHYSICAL_RECONSTRUCTION.replace(
    "Inspect the visible surface at each design-critical boundary.",
    f"{_RECESS_CONTACT}\n\nInspect the visible surface at each design-critical boundary.",
).replace("Reproduce the reference palette and contrast.", f"{_RECESS_LIGHT} Reproduce the reference palette and contrast.")


FACE_SURFACE_DETAIL = """Inspect this close crop of the face from a reference. Return one JSON object with only
{"eye_rim":null,"nose":null,"mouth":null,"fringe":null}. In eye_rim record the visible pigment color, line thickness relative to the eye opening, and shape of its edge. Distinguish the rim from the iris or opaque lens. In nose record the actual material on the visible bridge and tip, or describe the edge of the object that hides them. In mouth record visible lipstick or the material that forms, covers or hides the lips; include any clearly visible streaks below the lip. In fringe record the lowest visible fringe edge as at_brows, over_brows, across_upper_eye or null. Count only strands that lie in front of the brows or upper eye, with a readable visible edge. Use null when there is no distinct feature or it is uncertain. Use a short English sentence for each of the three material fields. Keep the paint within the visible boundaries. Preserve black opaque eye surfaces and the finish of a hard facial part. Do not write about other regions, pose or light."""

FACE_SKIN = """Inspect the visible skin on the first image independently of eye makeup and face shape. Return one JSON object with visible_skin and the optional fields requested by the user. Set visible_skin to null if no bare facial region can be distinguished.
Otherwise its value is {"areas":["nose","cheeks"],"cue":"visible boundaries between exposed skin and any coating or covering","appearance":"one sentence about the local tone, surface texture and highlight falloff in those same areas"}.
Allowed areas are forehead, nose, cheeks, chin, jaw and temples. List only directly visible exposed skin. Eyeliner or a small mark does not make the entire adjoining cheek a coating. A hard appliance elsewhere in the image does not cover the face.
Preserve photographically visible texture without adding spots, damage or makeup. For a stylized source, give the skin the fine tonal and surface variation appropriate to an unretouched photograph of the same visible face. Leave the color, contour and lighting scale intact."""


FringePosition = Literal["at_brows", "over_brows", "across_upper_eye"]
FaceSkinArea = Literal["forehead", "nose", "cheeks", "chin", "jaw", "temples"]


class VisibleFaceSkin(SceneModel):
    areas: list[FaceSkinArea] = Field(min_length=1, max_length=6)
    cue: VisualText
    appearance: VisualText


class FaceSkinRead(SceneModel):
    visible_skin: VisibleFaceSkin | None = None
    moment: PortraitMoment | None = None

    @field_validator("visible_skin", "moment", mode="wrap")
    @classmethod
    def keep_valid_detail(cls, value, validate):
        try:
            return validate(value)
        except ValueError:
            return None


class HairFramingRead(SceneModel):
    id: DetailID
    fringe: FringePosition
    appearance: VisualText


class PhysicalSurface(SceneModel):
    id: DetailID
    cue: VisualText
    appearance: VisualText


class FaceSurfaceDetail(SceneModel):
    model_config = ConfigDict(extra="ignore", strict=True)

    eye_rim: VisualText | None = Field(
        default=None, validation_alias=AliasChoices("eye_rim", "eye_rims"), exclude_if=lambda value: value is None,
    )
    nose: VisualText | None = Field(default=None, exclude_if=lambda value: value is None)
    mouth: VisualText | None = Field(default=None, exclude_if=lambda value: value is None)
    fringe: FringePosition | None = Field(default=None, exclude_if=lambda value: value is None)
    visible_skin: VisibleFaceSkin | None = Field(default=None, exclude_if=lambda value: value is None)
    moment: PortraitMoment | None = Field(default=None, exclude_if=lambda value: value is None)

    @field_validator("visible_skin", mode="before")
    @classmethod
    def valid_visible_skin(cls, value):
        try:
            return VisibleFaceSkin.model_validate(value) if value is not None else None
        except ValueError:
            return None

    @field_validator("fringe", mode="before")
    @classmethod
    def known_fringe_position(cls, value):
        return value if value in ("at_brows", "over_brows", "across_upper_eye") else None


class PhysicalFace(FaceSurfaceDetail):
    turn: VisualText | None = None
    tilt: VisualText | None = None
    gaze: VisualText | None = None
    eye_visibility: VisualText | None = None


class PhysicalReading(SceneModel):
    subject: VisualText
    framing: VisualText
    face: PhysicalFace | VisualText | None = None
    body_posture: VisualText | None = Field(default=None, exclude_if=lambda value: value is None)
    action: VisualText | None = None
    overlap: VisualText | None = None
    surfaces: list[PhysicalSurface] = Field(min_length=1, max_length=9)
    lighting: VisualText

    @field_validator("surfaces")
    @classmethod
    def unique_surfaces(cls, surfaces):
        if len({surface.id for surface in surfaces}) != len(surfaces):
            raise ValueError("Repeated physical surface ID.")
        return surfaces


_FACE_PAINT = re.compile(r"\b(?:face paint|facial paint|face makeup|facial makeup)\b", re.I)
_WHITE_FACE_BASE = re.compile(
    r"\b(?:(?:cracked|crackled) white (?:skin|makeup|paint|base)|"
    r"(?:fine )?cracks (?:in|of|across) (?:the )?white (?:skin|makeup|paint|base))\b", re.I,
)
_CRACKS = re.compile(r"\bcrack(?:s|ed|led|ling)?\b", re.I)
_UNCERTAIN_CUE = re.compile(r"\b(?:no|not|without|possibly|may|might|unconfirmed)\b", re.I)
_PAINT_COLOR = re.compile(r"\b(blue|teal|green|red|black|purple|orange|yellow) face paint\b", re.I)
_CHALKY_BASE = re.compile(r"\bchalky white (?:base|paint)\b", re.I)
_FACIAL_SKIN = re.compile(r"\bfacial skin\b[^.!?]*\b(?:cheeks?|cheekbones?)\b", re.I)
_PAINT_CRACK_LOCATIONS = {"cheeks": "across the cheeks", "nose": "around the nose", "forehead": "on the forehead", "chin": "along the chin"}
_FLAWLESS_SKIN = re.compile(r"\b(?:flawless|poreless|airbrushed) skin(?P<with> with\b)?", re.I)
_HUMAN_PERFORMER = re.compile(r"\b(?:person|woman|man|performer|cosplayer|actor)\b", re.I)
_BARE_SKIN = re.compile(r"\bskin\b", re.I)
_COATING = re.compile(r"\b(?:paint(?:ed)?|makeup|porcelain|resin|silicone|mask)\b", re.I)
_HAND_AT_SIDE = re.compile(r"\b(?:hand|wrist) (?:at|on) (?:the )?(frame-(?:left|right))\b", re.I)
_FORWARD_TORSO = re.compile(
    r"\b(?:(?:torso|upper body) (?:leans?|tilts?|bends?)|"
    r"(?:leans?|rests?|tilts?) (?:(?:her|his|their|the) )?(?:torso|upper body)) forward\b",
    re.I,
)
_CROSSED_ARMS = re.compile(
    r"\b(?:crossed (?:(?:chrome|metallic|metal|armou?red) )?(?:arms|forearms)|(?:arms|forearms) crossed)\b",
    re.I,
)
_HAND_ACTION = re.compile(r"\b(?:hand|wrist|finger|fingertip|thumb)\b", re.I)
_PLURAL_HANDS = re.compile(r"\b(?:hands|wrists)\b", re.I)
_FRAME_SIDE = re.compile(r"\bframe-(?:left|right)\b", re.I)
_BACKDROP = re.compile(r"\b(?:background|backdrop)\b", re.I)
_BACKGROUND_LINE = re.compile(
    r"^The background is (?:very |mostly )?(?:dark|dim|light|black|white|gr[ae]y|neutral|"
    r"blue|red|green|brown|tan|purple|pink)(?: and (?:out of focus|blurred|soft))?\.$", re.I,
)
_COVERED_NECKLINE = re.compile(
    r"\b(?:high[- ]neck(?:ed|line)?|high collar|turtleneck|neck (?:is )?(?:fully )?(?:covered|concealed)"
    r"|collar (?:covers? the neck|(?:reaches|rises) (?:to )?(?:just )?(?:under|below) the (?:jaw|chin)))\b",
    re.I,
)
_OPEN_NECKLINE = re.compile(r"\b(?:bare neck|exposed neck|open neckline|low neckline|plunging neckline|v-neck)\b", re.I)


def preserve_surface_finish(reading: PhysicalReading, elements: list[Element]) -> PhysicalReading:
    """Keep confirmed wear on its surface and describe exposed performer skin photographically."""
    paint_surfaces = [surface for surface in reading.surfaces if _FACE_PAINT.search(surface.appearance)]
    already_cracked = any(_CRACKS.search(surface.appearance) for surface in paint_surfaces)
    cracked_base = any(
        element.material
        and _FACE_PAINT.search(f"{element.id.replace('_', ' ')} {element.appearance}")
        and _WHITE_FACE_BASE.search(element.material.cue)
        and not _UNCERTAIN_CUE.search(element.material.cue)
        for element in elements
    )
    carry_to = paint_surfaces[0].id if cracked_base and len(paint_surfaces) == 1 and not already_cracked else None
    performer = bool(_HUMAN_PERFORMER.search(reading.subject))

    def skin_finish(match):
        suffix = ", with" if match.group("with") else ""
        return "skin with fine pores and slight natural variation in tone" + suffix

    surfaces = []
    for surface in reading.surfaces:
        appearance = surface.appearance
        if performer and _BARE_SKIN.search(surface.cue) and not _COATING.search(surface.cue):
            appearance = _FLAWLESS_SKIN.sub(skin_finish, appearance, count=1)
        if surface.id == carry_to and re.search(r"\bwhite skin\b", appearance, re.I):
            appearance = appearance.rstrip(".!?") + ". Fine, irregular cracks remain visible in the chalky white base beneath the painted streaks."
        if appearance != surface.appearance and len(appearance) <= 1800:
            surface = PhysicalSurface(id=surface.id, cue=surface.cue, appearance=appearance)
        surfaces.append(surface)
    return reading.model_copy(update={"surfaces": surfaces})


def reconcile_worn_face_paint(reading: PhysicalReading, response: SurfaceResponse, elements: list[Element]):
    """Describe cracks on a confirmed makeup layer and avoid a competing bare-skin finish."""
    evidence = any(item.kind == "graphic" and item.material and _WHITE_FACE_BASE.search(item.material.cue)
                   and not _UNCERTAIN_CUE.search(item.material.cue) for item in elements)
    if not evidence or not re.search(r"\bmakeup\b", reading.subject, re.I):
        return reading, response

    observed = [item for item in response.surfaces if item.paint_cracks and "cheeks" in item.paint_cracks]
    skin = [item for item in reading.surfaces if _FACIAL_SKIN.search(item.cue)
            and all(value in item.appearance.casefold() for value in ("matte", "faint freckles", "smudges"))]
    if len(observed) != 1 or len(skin) != 1:
        return reading, response
    [finish] = observed
    [base] = skin
    paint = next((item for item in reading.surfaces if item.id == finish.id), None)
    if not paint or paint.id == base.id or not _CHALKY_BASE.search(paint.appearance):
        return reading, response
    pigment = _PAINT_COLOR.search(paint.appearance)
    if not pigment:
        return reading, response

    locations = [_PAINT_CRACK_LOCATIONS[area] for area in finish.paint_cracks]
    where = f"{', '.join(locations[:-1])} and {locations[-1]}" if len(locations) > 1 else locations[0]
    localized = {
        base.id: "Faint freckles and isolated smudges remain visible in the matte white face paint.",
        paint.id: (f"The chalky white paint has clusters of fine, irregular cracks {where}. "
                   f"The {pigment[1].lower()} streaks lie directly over the cracked white paint. "
                   "Small breaks and dry grains follow the contour of the cheek."),
    }
    surfaces = [item.model_copy(update={"appearance": localized[item.id]}) if item.id in localized else item
                for item in reading.surfaces]
    finishes = [item for item in response.surfaces if item.id not in localized]
    return reading.model_copy(update={"surfaces": surfaces}), response.model_copy(update={"surfaces": finishes})


def preserve_frame_cues(reading: PhysicalReading, scene: EvidenceMap) -> PhysicalReading:
    """Restore literal frame-relative cues if the physical reading leaves them out."""
    update = {}
    action = reading.action or ""
    pose = scene.pose or ""
    sides = {side.casefold() for side in _HAND_AT_SIDE.findall(pose)}
    if (len(sides) == 1 and _HAND_ACTION.search(action) and not _FRAME_SIDE.search(action)
            and not _PLURAL_HANDS.search(pose) and not _PLURAL_HANDS.search(action)):
        [side] = sides
        update["action"] = f"The gesturing hand is at {side}. {action[0].upper() + action[1:]}"

    if reading.body_posture is None and _CROSSED_ARMS.search(action) and gesture_clue(action):
        for sentence in re.split(r"(?<=[.!?])\s+", pose):
            if _FORWARD_TORSO.search(sentence) and _CROSSED_ARMS.search(sentence) and not _UNCERTAIN_CUE.search(sentence):
                update["body_posture"] = "The upper body leans forward behind the crossed forearms."
                break

    if not any(_BACKDROP.search(text) for text in (
        reading.framing, reading.lighting, *(surface.appearance for surface in reading.surfaces),
    )):
        backdrop = next((sentence for sentence in re.split(r"(?<=[.!?])\s+", scene.composition)
                         if _BACKGROUND_LINE.fullmatch(sentence)), None)
        if backdrop:
            update["lighting"] = f"{reading.lighting.rstrip('.!?')}. {backdrop}"

    return reading.model_copy(update={field: value for field, value in update.items() if len(value) <= 1800})


def preserve_covered_neckline(
    reading: PhysicalReading, elements: list[Element],
    construction: PracticalConstruction | None, layout: PhotoLayout | None,
) -> str | None:
    """Keep a visible high neckline that the physical reconstruction omitted."""
    descriptions = [
        reading.subject, reading.framing, reading.action or "", reading.overlap or "",
        *(surface.appearance for surface in reading.surfaces),
    ]
    if construction:
        descriptions.extend(boundary.appearance for boundary in construction.boundaries)
    if layout:
        descriptions.extend(item.appearance for item in layout.placements)
    if any(_COVERED_NECKLINE.search(text) or _OPEN_NECKLINE.search(text) for text in descriptions):
        return None
    candidates = [
        item.appearance for item in elements
        if item.kind == "garment" and _COVERED_NECKLINE.search(item.appearance)
        and not (_OPEN_NECKLINE.search(item.appearance) or _UNCERTAIN_CUE.search(item.appearance))
    ]
    return candidates[0] if len(candidates) == 1 else None


def observation_sha(scene: SceneModel) -> str:
    serialized = json.dumps(scene.model_dump(mode="json"), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def visible_clues(scene: SceneModel) -> str:
    data = scene.model_dump(mode="json", include={"portrait", "overlaps", "skin_hardware", "crop", "pose"}, exclude_none=True)
    if "skin_hardware" in data and re.search(
        r"\b(?:without|no)\b[^.!?]{0,80}\bphysical (?:rim|edge)\b",
        data["skin_hardware"].get("edge", ""),
        re.I,
    ):
        data.pop("skin_hardware")
    data["visible_outlines"] = [element.appearance for element in scene.elements]
    return json.dumps(data, ensure_ascii=False)


def face_detail_crop(image, box):
    """Crop a padded window from the original pixels using 0–1000 frame coordinates."""
    if not isinstance(box, list) or len(box) != 4 or any(type(c) is not int or not 0 <= c <= 1000 for c in box):
        return None
    left, top, right, bottom = box
    span_x, span_y = right - left, bottom - top
    if min(span_x, span_y) <= 0:
        return None
    _, height, width, _ = image.shape
    x0 = max(0, (left - span_x // 10) * width // 1000)
    y0 = max(0, (top - span_y // 10) * height // 1000)
    x1 = min(width, ((right + span_x // 10) * width + 999) // 1000)
    y1 = min(height, ((bottom + span_y // 10) * height + 999) // 1000)
    if min(x1 - x0, y1 - y0) < 96 or (x1 - x0) * (y1 - y0) >= 0.9 * width * height:
        return None
    return image[:, y0:y1, x0:x1, :]


class PhysicalReconstruction(SceneModel):
    observation_sha256: SHA256
    reading: PhysicalReading
    detail_view_sha256: SHA256 | None = Field(default=None, exclude_if=lambda value: value is None)
    face_detail: FaceSurfaceDetail | None = Field(default=None, exclude_if=lambda value: value is None)
    hair_framing: HairFramingRead | None = Field(default=None, exclude_if=lambda value: value is None)
    gesture_trace: GestureTrace | None = Field(default=None, exclude_if=lambda value: value is None)
    photo_layout: PhotoLayout | None = Field(default=None, exclude_if=lambda value: value is None)
    face_expression: FaceExpression | None = Field(default=None, exclude_if=lambda value: value is None)
    surface_response: SurfaceResponse | None = Field(default=None, exclude_if=lambda value: value is None)
    practical_construction: PracticalConstruction | None = Field(default=None, exclude_if=lambda value: value is None)
    paired_coverage: PairedCoverage | None = Field(default=None, exclude_if=lambda value: value is None)
    fingertip_contact: FingertipContact | None = Field(default=None, exclude_if=lambda value: value is None)
    retained_ornaments: list[RetainedOrnament] = Field(default_factory=list, exclude_if=lambda value: not value)
    retained_ear_details: RetainedEarDetails | None = Field(default=None, exclude_if=lambda value: value is None)
    hand_connections: HandConnections | None = Field(default=None, exclude_if=lambda value: value is None)
    covered_neckline: VisualText | None = Field(default=None, exclude_if=lambda value: value is None)
    garment_grip: GarmentGrip | None = Field(default=None, exclude_if=lambda value: value is None)
    luminous_grid: LuminousGrid | None = Field(default=None, exclude_if=lambda value: value is None)
    closed_eye_streak: Literal["left", "right"] | None = Field(default=None, exclude_if=lambda value: value is None)
    eye_rim: EyeRim | None = Field(default=None, exclude_if=lambda value: value is None)
    sleeve_contact: SleeveContact | None = Field(default=None, exclude_if=lambda value: value is None)


_OBSCURED_EYES = re.compile(r"\b(?:closed|shut|opaque|hidden|concealed|obscured|unreadable|covered)\b", re.I)
_IRIS_COLORS = re.compile(
    r"\b(?:amber|blue|brown|green|gr[ae]y|hazel|violet|purple|red|pink|gold|golden|white|black|teal)\b", re.I,
)
_EYE_EMISSION = re.compile(r"\b(?:glow\w*|luminous|emit\w*|led|illumina\w*)\b", re.I)
_HAIR_DETAIL = re.compile(r"\b(?:hair|bangs|fringe|locks|tresses|ponytail|braid|bob)\b", re.I)
_HAIR_SURFACE = re.compile(r"(?:^|_)hair(?:$|_(?:strands|tresses)$)")
_FRINGE = re.compile(r"\b(?:bangs|fringe)\b", re.I)
_BROW_EDGE = re.compile(r"\b(?:brows?|eyebrows?|upper eyes?|upper eyelids?)\b", re.I)
_UPPER_EYE_COVER = re.compile(r"\b(?:cover\w*|overlap\w*|obscur\w*|hid\w*)\b[^.!?]*\b(?:eyes?|eyelids?)\b", re.I)
_NOSE_MASK_ALTERNATIVE = re.compile(r"\b(?:porcelain or (?:a )?(?:hard )?mask|hard mask or porcelain)\b", re.I)
_MATTE_WHITE = re.compile(r"\b(?:matte white|white matte)\b", re.I)
_NOSE_MARK = re.compile(r"\b(?:nose|nostrils?)\b", re.I)
_CONTINUOUS_NOSE_COATING = re.compile(r"\bcontinuous\b[^.!?]*\b(?:coating|paint)\b[^.!?]*\bnose\b", re.I)
_FULL_MOUTH_COVER = re.compile(
    r"\b(?:fully|completely|entirely) (?:cover\w*|hid\w*|obscur\w*) (?:the )?(?:mouth|lips)\b", re.I,
)
_HIDDEN_MOUTH = re.compile(
    r"^(?:the )?(?:mouth|lips) (?:is|are) (?:(?:fully|completely|entirely) )?"
    r"(?:hidden|covered|obscured) (?:by|behind)\b[^;.!?]*[.!?]?$", re.I,
)
_VISIBLE_MOUTH = re.compile(r"\b(?:visible|except|leav\w*|reveal\w*|peek\w*)\b", re.I)
_HARD_LIP_SURFACE = re.compile(r"\b(?:metal(?:lic)?|prosthetic|mechanical|porcelain|resin)\b", re.I)
_PARTLY_HIDDEN_LIP = re.compile(r"\b(?:obscur\w*|cover\w*|hid\w*) (?:part|some) of the lower lip\b", re.I)
_FINGER_FINISH = re.compile(
    r"\b(?:(?:long|articulated|metal(?:lic)?|chrome|segmented|gloved)[, ]+){1,5}fingers\b", re.I,
)
_NOSE_ORNAMENT = re.compile(
    r"\b(?:nose|nostril|septum|bridge)[ -](?:piercing|ring|stud|hoop|barbell|jewel(?:ry|lery)?)\b"
    r"|\b(?:ring|stud|hoop|piercing|barbell|jewel(?:ry|lery)?)(?: piercing)? "
    r"(?:(?:is )?(?:set |fitted |placed )?(?:on|in|into|through|at|under|below)|(?:sits on|hangs from)) "
    r"(?:the |her |his |their )?(?:nose|nostril|septum|bridge of (?:the )?nose)\b"
    r"|\b(?:nose|nostril|septum) (?:is )?pierced\b", re.I,
)
_ORNAMENT_CONNECTOR = re.compile(r"(?:,\s*(?:and |with )?|\s+(?:and|with)\s+|;\s*)", re.I)


def mouth_is_hidden(reading: PhysicalReading) -> bool:
    return any(
        _FULL_MOUTH_COVER.search(clause) and not _UNCERTAIN_CUE.search(clause)
        for clause in re.split(r"[.!?]", reading.overlap or "")
    )


def _nose_ornament_observed(reading: PhysicalReading, scene: EvidenceMap) -> bool:
    descriptions = [scene.subject]
    if isinstance(reading.face, PhysicalFace) and reading.face.nose:
        descriptions.append(reading.face.nose)
    if scene.skin_hardware:
        descriptions.extend(value for value in scene.skin_hardware.model_dump().values() if value)
    descriptions.extend(element.appearance for element in scene.elements)
    return any(
        _NOSE_ORNAMENT.search(sentence) and not _UNCERTAIN_CUE.search(sentence)
        for description in descriptions for sentence in re.split(r"(?<=[.!?])\s+", description)
    )


def _without_unconfirmed_nose_ornament(text: str) -> str | None:
    sentences = []
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if not _NOSE_ORNAMENT.search(sentence):
            sentences.append(sentence)
            continue
        # A separable accessory clause can be omitted while retaining the adjacent surface description.
        for separator in reversed(list(_ORNAMENT_CONNECTOR.finditer(sentence))):
            prefix = sentence[:separator.start()].rstrip()
            suffix = sentence[separator.end():]
            if prefix and _NOSE_ORNAMENT.search(suffix) and not _NOSE_ORNAMENT.search(prefix):
                sentences.append(prefix + ".")
                break
    return " ".join(sentences) or None


def _continuous_white_face_paint(scene: EvidenceMap, reading: PhysicalReading) -> bool:
    if scene.skin_hardware and _NOSE_MARK.search(scene.skin_hardware.edge or ""):
        return False
    continuous = {surface.id for surface in reading.surfaces if _CONTINUOUS_NOSE_COATING.search(surface.cue)}
    return any(item.id in continuous and item.material and "paint on skin" in item.material.name.lower()
               and _MATTE_WHITE.search(item.material.cue) and "skin texture" in item.material.cue.lower()
               for item in scene.elements)


def reconcile_face_detail(
    detail: FaceSurfaceDetail, reading: PhysicalReading, scene: EvidenceMap | None = None,
) -> FaceSurfaceDetail:
    """Keep local surface cues consistent with the earlier whole-frame observations."""
    updates = {}
    mouth = detail.mouth or ""
    if mouth_is_hidden(reading) and _HIDDEN_MOUTH.fullmatch(mouth) and not _VISIBLE_MOUTH.search(mouth):
        updates["mouth"] = None
    if (scene is not None and detail.nose and _NOSE_ORNAMENT.search(detail.nose)
            and not _nose_ornament_observed(reading, scene)):
        updates["nose"] = _without_unconfirmed_nose_ornament(detail.nose)
    nose = updates.get("nose", detail.nose)
    if (scene is not None and nose and _NOSE_MASK_ALTERNATIVE.search(nose) and _MATTE_WHITE.search(nose)
            and re.search(r"\bnostrils?\b", nose, re.I)
            and _continuous_white_face_paint(scene, reading)):
        updates["nose"] = ("The same opaque matte white face paint continues across the nose bridge and tip and around "
                           "the natural nostril rims, with faint skin texture visible through the paint.")
    return detail.model_copy(update=updates) if updates else detail


def confirmed_hair_framing(full: HairFramingRead | None, crop: FaceSurfaceDetail, scene: EvidenceMap):
    if not full or full.fringe != crop.fringe or not (_FRINGE.search(full.appearance) and _BROW_EDGE.search(full.appearance)):
        return None
    if full.fringe != "across_upper_eye" and _UPPER_EYE_COVER.search(full.appearance):
        return None
    return full if any(item.id == full.id and _FRINGE.search(item.appearance) for item in scene.elements) else None


def preserved_expression(reconstruction: PhysicalReconstruction, expression: FaceExpression, eyes, source_gaze=None):
    mouth = reconstruction.face_detail.mouth if reconstruction.face_detail else None
    hide_lips = bool(
        (reconstruction.gesture_trace and reconstruction.gesture_trace.part == "forearm")
        or mouth_is_hidden(reconstruction.reading) or _HARD_LIP_SURFACE.search(mouth or "")
        or _PARTLY_HIDDEN_LIP.search(reconstruction.reading.overlap or "")
    )
    if _EYE_EMISSION.search(expression.iris_color or ""):
        expression = expression.model_copy(update={"iris_color": None})
    expression = visible_expression(expression, eyes, mouth_covered=hide_lips)
    face = reconstruction.reading.face
    if isinstance(face, PhysicalFace):
        update = {}
        gaze = observed_gaze(source_gaze)
        if expression.gaze and gaze and gaze == observed_gaze(face.gaze) and gaze != expression.gaze:
            update["gaze"] = gaze
        colors = {eye.iris.casefold() for eye in eyes.values() if eye.pupil_visible and eye.iris}
        if len(colors) == 1:
            [color] = colors
            same_color = re.fullmatch(r"[a-z]+", color) and re.search(rf"\b{color}\b", face.eye_visibility or "", re.I)
            if same_color and re.fullmatch(r"[A-Za-z]+", expression.iris_color or ""):
                update["iris_color"] = color
        expression = expression.model_copy(update=update)
    return expression


def compile_physical(
    reading: PhysicalReading, *, width: int, height: int, eyes: dict[str, Eye] | None = None,
    visible_hair: str | None = None, face_detail: FaceSurfaceDetail | None = None, gesture_trace: GestureTrace | None = None,
    hair_framing: HairFramingRead | None = None,
    photo_layout: PhotoLayout | None = None, face_expression: FaceExpression | None = None,
    surface_response: SurfaceResponse | None = None,
    practical_construction: PracticalConstruction | None = None,
    paired_coverage: PairedCoverage | None = None,
    fingertip_contact: FingertipContact | None = None,
    retained_ornaments: list[RetainedOrnament] | None = None,
    retained_ear_details: RetainedEarDetails | None = None,
    hand_connections: HandConnections | None = None,
    covered_neckline: str | None = None,
    garment_grip: GarmentGrip | None = None,
    luminous_grid: LuminousGrid | None = None,
    closed_eye_streak: Literal["left", "right"] | None = None,
    viewpoint: FaceViewpoint | None = None,
    eye_rim: EyeRim | None = None,
    sleeve_contact: SleeveContact | None = None,
):
    orientation = "square" if width == height else "vertical" if height > width else "horizontal"
    face = reading.face
    eyes = eyes or {}
    prior_eyes = {
        f"portrait.{side}_eye": eye.description(side)
        for side, eye in eyes.items()
        if not (eye.iris and _EYE_EMISSION.search(eye.iris))
    }
    if isinstance(face, PhysicalFace):
        visibility = face.eye_visibility or ""
        obscured = _OBSCURED_EYES.search(visibility)
        readable = not obscured and (bool(visibility) or any(eye.pupil_visible for eye in eyes.values()))
        if not visibility:
            retained_eyes = prior_eyes
        elif readable and not _IRIS_COLORS.search(visibility):
            retained_eyes = {
                f"portrait.{side}_eye": prior_eyes[f"portrait.{side}_eye"]
                for side, eye in eyes.items()
                if eye.pupil_visible and eye.iris and f"portrait.{side}_eye" in prior_eyes
            }
        else:
            retained_eyes = {}
        turn, tilt, gaze = face.turn, face.tilt, face.gaze if readable or not (visibility or eyes) else None
        expression_fragments: tuple[tuple[str, str | None], ...] = ()
        if face_expression:
            turn, tilt = head_clauses(turn, tilt)
            colors = {side: eye.iris for side, eye in eyes.items()
                      if eye.pupil_visible and eye.iris and f"portrait.{side}_eye" in prior_eyes}
            added = expression_fields(face_expression, colors)
            if added["eye_visibility"]:
                visibility = added["eye_visibility"]
                retained_eyes = {}
                if face_expression.left_lid in {"closed", "opaque", "hidden"} and face_expression.right_lid in {"closed", "opaque", "hidden"}:
                    gaze = None
            gaze = added["gaze"] or gaze
            expression_fragments = (("portrait.brows", added["brows"]), ("portrait.lip_posture", added["lip_posture"]))
        if closed_eye_streak and visibility and re.search(r"\bclosed\b", visibility, re.I):
            visibility = f"{visibility.rstrip('.!?')}. A thin red streak trails from the frame-{closed_eye_streak} eyelid down the cheek."
        face_fields = (
            ("portrait.head_turn", turn),
            ("portrait.head_tilt", tilt),
            ("portrait.gaze", gaze),
            ("portrait.eye_visibility", visibility),
            *retained_eyes.items(),
            *expression_fragments,
        )
    else:
        face_fields = (("portrait.face", face),) if face else prior_eyes.items()
    face_surfaces = face.model_dump(include={"eye_rim", "nose", "mouth"}) if isinstance(face, PhysicalFace) else {}
    if face_detail:
        inspected = face_detail.model_dump(include={"eye_rim", "nose", "mouth"}, exclude_none=True)
        if _EYE_EMISSION.search(inspected.get("eye_rim", "")):
            inspected.pop("eye_rim")
        face_surfaces.update(inspected)
    sleeve_gesture = None
    if sleeve_contact and can_refine_sleeve_contact(gesture_trace) and gesture_trace.hand_side == sleeve_contact.side:
        # The detailed trace replaces the original overlap sentence below.
        sleeve_gesture, face_surfaces["mouth"] = sleeve_contact.describe(face_surfaces.get("mouth"), reading.overlap)
    local_fields = (
        ("portrait.eye_rim", eye_rim.description() if eye_rim else face_surfaces.get("eye_rim")),
        ("portrait.nose", face_surfaces.get("nose")),
        ("photographic.skin", face_detail.visible_skin.appearance if face_detail and face_detail.visible_skin else None),
        ("portrait.ear_details", retained_ear_details.description() if retained_ear_details else None),
        ("portrait.mouth", face_surfaces.get("mouth")),
    )
    framing, action, overlap = reading.framing, reading.action, reading.overlap
    if garment_grip and not (gesture_trace or fingertip_contact):
        action = garment_grip.action(action)
    if luminous_grid and action:
        action, overlap = luminous_grid.reveal_with_overlap(action, overlap)
    connections = hand_connections if has_facial_crossing(gesture_trace) else None
    placements = {item.id: item.appearance for item in photo_layout.placements} if photo_layout else {}
    subject = reading.subject
    coverage_fields = []
    exposed_finger = False
    if practical_construction:
        subject = practical_opening(subject, practical_construction.subject)
        candidates = construction_surfaces(reading.surfaces)
        boundaries = {item.id: item for item in practical_construction.boundaries if item.id in candidates}
        anchors = paired_anchors(boundaries.values(), photo_layout.placements if photo_layout else ())
        pair_anchor = paired_coverage_anchor(paired_coverage, candidates, anchors)
        for item in boundaries.values():
            field = f"elements.{item.id}"
            if paired_coverage and item.id == pair_anchor:
                coverage_fields.extend(paired_coverage_fragments(paired_coverage, pair_anchor))
            elif luminous_grid and item.id == luminous_grid.surface_id:
                coverage_fields.append((f"{field}.coverage", luminous_grid.description()))
            elif not (connections and is_arm_coverage(item.appearance)):
                coverage_fields.append((f"{field}.coverage", item.appearance))
            for ornament in retained_ornaments or ():
                if ornament.surface_id == item.id:
                    coverage_fields.append((f"{field}.ornament", ornament.description()))
            if position := placements.pop(item.id, None):
                coverage_fields.append((f"{field}.placement", position))
        exposed_finger = any(item.raised_index == "exposed" for item in boundaries.values())
        if exposed_finger:
            action, overlap = expose_index_finger(action), expose_index_finger(overlap)
    lead = ()
    tail = ()
    if fingertip_contact and exposed_finger and not gesture_trace:
        tail = (("pose.fingertip_contact", describe_fingertip_contact(fingertip_contact)),)
        action, overlap = remove_index_contact(action), remove_index_contact(overlap)
    if gesture_trace:
        gesture_context = f"{action or ''} {overlap or ''}"
        classifier = r"\b(chrome|metallic)\b" if gesture_trace.part == "forearm" else r"\b(gloved)\b"
        material = re.search(classifier, gesture_context, re.I)
        if exposed_finger and gesture_trace.part != "forearm":
            material = None
        if gesture_trace.part == "forearm" and gesture_trace.other_fingers is None and re.search(
            r"\bfingers (?:extending|pointing|hanging) downward\b", action or "", re.I,
        ):
            gesture_trace = gesture_trace.model_copy(update={"other_fingers": "hanging_down"})
        if gesture_trace.part == "fingertip" and re.search(r"\bindex finger\b", action or "", re.I):
            gesture_trace = gesture_trace.model_copy(update={"part": "index_fingertip"})
        finger_finish = _FINGER_FINISH.search(gesture_context)
        trace = sleeve_gesture or describe_gesture(
            gesture_trace, width, height, material=material[0].lower() if material else "",
            finger_appearance=finger_finish[0].lower() if finger_finish else "visible fingers",
        )
        if connections:
            trace = connections.description(material[0].lower() if material else "metal")
        trace_field = (("pose.gesture_trace", trace),)
        if gesture_trace.part == "forearm":
            tail = trace_field
        else:
            lead = trace_field

        def remaining_sentences(text):
            return " ".join(sentence for sentence in re.split(r"(?<=[.!?])\s+", text or "")
                            if not gesture_clue(sentence)
                            and sentence != f"The gesturing hand is at frame-{gesture_trace.hand_side}.") or None

        action, overlap = remaining_sentences(action), remaining_sentences(overlap)
        if gesture_trace.part == "forearm":
            noun = f"{material[0].lower()} forearm" if material else "forearm"
            framing = re.sub(r"\s+with (?:the )?(?:arms?|forearms?|hands?) (?:resting|held|crossed)\b[^.!?]*",
                             f" with the {noun} across the lower frame", framing, flags=re.I)
    fields = (
        ("frame+subject", f"A {orientation} live-action photograph of {subject}"),
        ("garment.neckline", covered_neckline),
        ("crop", framing),
        ("portrait.viewpoint", viewpoint_sentence(viewpoint, framing)),
        ("pose.body_posture", reading.body_posture),
        ("subject_focus", photo_layout.subject_focus.appearance if photo_layout and photo_layout.subject_focus else None),
        *lead,
        *face_fields,
        *local_fields,
        ("pose", action),
        *tail,
        ("occlusions", overlap),
        *coverage_fields,
    )
    finishes = {}
    if surface_response:
        candidates = finish_candidates(reading.surfaces)
        finishes = {item.id: item for item in surface_response.surfaces if item.id in candidates}
    detail_fields = []
    hair_surface_id = None
    if hair_framing:
        ids = {surface.id for surface in reading.surfaces}
        hair_ids = [value for value in ids if _HAIR_SURFACE.search(value)]
        if hair_framing.id in ids:
            hair_surface_id = hair_framing.id
        elif len(hair_ids) == 1:
            [hair_surface_id] = hair_ids
        elif hair_ids:
            hair_framing = None
    for surface in reading.surfaces:
        finish = finishes.get(surface.id)
        field = f"elements.{surface.id}"
        confirmation = luminous_grid and surface.id == luminous_grid.surface_id
        appearance = None if confirmation and repeats_grid_description(surface.appearance) else surface.appearance
        if appearance and eye_rim and surface.id == eye_rim.surface_id:
            appearance = eye_rim.deduplicate(appearance)
        if hair_framing and surface.id == hair_surface_id:
            appearance = hair_framing.appearance
            hair_framing = None
        detail_fields.extend((
            (f"{field}.appearance", finish_appearance(appearance, finish) if appearance else None),
            (f"{field}.surface", finish.appearance if finish else None),
            (f"{field}.placement", placements.get(surface.id)),
        ))
    local_names = {field for field, _ in local_fields}
    emitted = (value for field, value in (*fields, *detail_fields) if value and field not in local_names)
    if hair_framing:
        detail_fields.append((f"elements.{hair_framing.id}.appearance", hair_framing.appearance))
    elif visible_hair and not any(_HAIR_DETAIL.search(value) for value in emitted):
        detail_fields.append(("elements.hair.appearance", visible_hair))

    def fragments(entries):
        result = []
        for field, value in entries:
            if not value:
                continue
            text = " ".join(value.split())
            text = text[0].upper() + text[1:]
            result.append({"field": field, "text": text if text[-1] in ".!?" else text + "."})
        return result

    lighting = photo_layout.lighting.appearance if photo_layout and photo_layout.lighting else reading.lighting
    background = photo_layout.background.appearance if photo_layout and photo_layout.background else None
    blocks = [
        fragments(fields),
        fragments(detail_fields),
        fragments((("lighting", lighting), ("background", background))),
    ]
    return "\n\n".join(" ".join(fragment["text"] for fragment in block) for block in blocks), blocks
