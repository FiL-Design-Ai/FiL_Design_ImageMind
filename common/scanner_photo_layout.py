"""Full-frame photographic cues that leave pose and surface identity intact."""

import json
import re
from typing import Literal

from pydantic import Field, field_validator, model_validator

from .scanner_scene_map import DetailID, SceneModel, VisualText


PHOTO_LAYOUT = """Inspect the full image and describe the given scene as it could look in a real photograph. Keep the existing crop, face, eyes, pose, costume design, and materials. Read only the lighting, background, subject focus, and asymmetric positions of already named objects. The supplied IDs and clues are an index, not permission to change what you see.
Return exactly one JSON object with these keys and no prose:
{"lighting":{"cue":"visible light or shadow evidence","appearance":"photographic description of how the light falls"},"background":{"cue":"recognizable shapes or palette","appearance":"description of the actual background"},"subject_focus":null,"eye_focus":null,"placements":[{"id":"existing_id","cue":"visible contour or boundary","appearance":"sentence describing the actual position"}]}
Use null for lighting or background if uncertain. Inspect where the main light falls and where it stops. Then check for a different reflected color or intensity in shadows and on nearby surfaces. Name the visible receiving surface and color, and infer a light source only from clear evidence. Keep the contrast and local softness of the reference. Describe light on existing textures without changing the texture. Leave camera settings and equipment out. Describe the background separately. Preserve the recognizable shapes, scale and color of what is behind the subject. Look at whether distant lights read as tiny points, rectangles, or continuous lines. Keep them distant and in the same part of the frame.
Use subject_focus only when detail on the subject demonstrably falls out of focus within the frame. Use an object with cue and appearance. In cue compare the definition of two visible subject edges. In appearance name both the sharply resolved part and the visibly softened part. Keep recognizable details in focus where the reference does. When only the backdrop is blurred, or the difference could come from shadows or the material itself, use null. Do not name a lens, aperture, or focus distance.
When both eyes are visible and one has clearly sharper iris or lash detail than the other, give eye_focus as {"sharper_eye":"left|right","cue":"which eye edges resolve more clearly and how the other softens"}. Use frame sides and compare like-for-like contours. Eye opening, liner and brightness do not establish optical sharpness. Use null when the side cannot be determined. Report the rest of the subject focus separately.
In placements, locate at most four distinct garment layers, accessories, or rigid parts whose distribution affects recognition. Describe where the part begins, ends, fans out, or overlaps another visible part. Name what visibly occupies adjacent areas beside a costume edge. For asymmetry say frame-left and frame-right explicitly, as seen by the viewer. Use only a supplied ID and a visible edge as evidence. Use [] when nothing distinctive belongs on this part of the map. Do not add scenery, stylization, equipment, or imaginary construction."""

PHOTO_LAYOUT_WITH_RECESS = PHOTO_LAYOUT.replace(
    "Then check for a different reflected color or intensity in shadows and on nearby surfaces.",
    "Compare the actual shading on the far face or body with the light on local rims and surfaces beside the brightest object. "
    "Distinguish a narrow reflection, a beam crossing the frame, and a broad cast on the subject. "
    "If a face is softly lit while a nearby practical throws a very confined colored spill, "
    "describe both contributions and the point where each fades.",
).replace(
    "Keep them distant and in the same part of the frame.",
    "Keep their brightness relative to the subject and their visible extent within the frame.",
)

PLAIN_BACKDROP = """Inspect the visible space behind the person, apart from the figure and the light falling on the clothes. Check whether the background is dark and nearly even, or whether clear shapes, points of light or a noticeable change of tone are visible. A mild soft gradient can still be nearly even. If the background is too covered to judge, use null. Do not copy the subject's stage lights as the background color. Return JSON only."""
PLAIN_BACKDROP_QUERY = """Return the keys is_dark, even, and cue. The first two values are booleans or null. cue briefly states which visible background regions support the answer, or null."""


class PhotoCue(SceneModel):
    cue: VisualText | None = None
    appearance: VisualText

    @model_validator(mode="before")
    @classmethod
    def unpack_text(cls, value):
        return {"appearance": value} if isinstance(value, str) else value


class SurfacePlacement(PhotoCue):
    id: DetailID


class PlainBackdropView(SceneModel):
    is_dark: bool | None
    even: bool | None
    cue: VisualText | None = None


class EyeFocusCue(SceneModel):
    sharper_eye: Literal["left", "right"]
    cue: VisualText


class PhotoLayout(SceneModel):
    lighting: PhotoCue | None = None
    background: PhotoCue | None = None
    placements: list[SurfacePlacement] = Field(default_factory=list, max_length=4)
    subject_focus: PhotoCue | None = Field(default=None, exclude_if=lambda value: value is None)
    eye_focus: EyeFocusCue | None = Field(default=None, exclude=True)

    @field_validator("eye_focus", mode="before")
    @classmethod
    def valid_eye_focus(cls, value):
        try:
            return EyeFocusCue.model_validate(value) if value is not None else None
        except ValueError:
            return None

    @field_validator("placements")
    @classmethod
    def unique_parts(cls, placements):
        if len({item.id for item in placements}) != len(placements):
            raise ValueError("Repeated photographic placement ID.")
        return placements


_LOCAL_SURFACE = re.compile(
    r"\b(?:face|facial|makeup|skin|cheeks?|forehead|eyes?|nose|mouth|lips?|hair|temples?|hands?|fingers?|gloves?)\b", re.I,
)
_FRAME_SIDE = re.compile(r"\bframe-(left|right)\b", re.I)
_NIGHT = re.compile(r"\bnight(?:time)?\b", re.I)
_UNCONFIRMED_SUNLIGHT = re.compile(r"\bsunlight\b", re.I)
_SUN_EVIDENCE = re.compile(r"\b(?:sun|sunlight|sunlit|daylight)\b", re.I)
_EMISSIVE_SURFACE = re.compile(r"\b(?:light[- ]emitting|emissive|luminous surface)\b", re.I)
_BELOW_CLOTHING = re.compile(
    r"\b(?:below|beneath|under|underneath)\s+(?:(?:the|a|an|her|his|their)\s+)?"
    r"(?:clothing|garment|fabric|shirt|top|tank top|jacket|costume)\b", re.I,
)
_FOCUS_SUBJECT = re.compile(
    r"\b(?:eyes?|lids?|cheeks?|face|nose|lips?|mouth|hair|headwear|headdress|crown|"
    r"collar|neck|shoulders?|hands?|fingers?|gloves?|sleeves?|torso|chest|armor)\b",
    re.I,
)
_FOCUS_CHANGE = re.compile(r"\b(?:focus|blur\w*|softens?|soften(?:ed|ing)|sharp(?:ly|ness)?|crisp)\b", re.I)
_FOCUS_FALLOFF = re.compile(r"\b(?:out[ -]of[ -]focus|blur\w*|soften\w*|less sharp|loses? sharpness)\b", re.I)
_FOCUS_CLAUSES = re.compile(r"[,.;]|\b(?:and|but|while)\b", re.I)
_FOCUS_UNCERTAIN = re.compile(r"\b(?:maybe|possibly|probably|likely|uncertain|could|seems?)\b", re.I)
_EYE_EDGE = re.compile(r"\b(?:iris(?:es)?|lashes|eyelashes|pupils?)\b", re.I)
_SOFTER_EDGE = re.compile(r"\b(?:soft\w*|blur\w*|less (?:defined|sharp|visible|distinct))\b", re.I)
_EYE_FOCUS_TEXT = re.compile(r"\b(?:eyes?|iris(?:es)?|lashes|eyelashes|pupils?)\b[^.!?]*\b(?:focus|sharp\w*|soft\w*|blur\w*)\b", re.I)
_FOCUS_CAPTURE_SETTINGS = re.compile(r"\b(?:aperture|focal length|lens|\d+\s*mm|f/\d)\b", re.I)
_DISTANT_FOCUS = re.compile(r"\b(?:out[ -]of[ -]focus|blur\w*)\b", re.I)
_FALLOFF_CLAUSE = re.compile(
    r"\bshallow depth of field causing (?P<areas>[^.!?]+?) to (?:fall|go) out of focus\b", re.I,
)
_BACKGROUND_FIRST = re.compile(r"^(?:the )?(?:background|backdrop)\s+and\s+", re.I)
_OBSERVED_RED = re.compile(
    r"\b(?:reddish-orange|red-orange|red) light\b[^.!?]*?\bframe-(left|right)\b", re.I,
)
_OBSERVED_CYAN = re.compile(
    r"\bcyan light\b[^.!?]*?\bframe-(left|right)\b", re.I,
)
_SHIFTED_RED = re.compile(r"\b(?:magenta|fuchsia) light\b", re.I)
_SHIFTED_BLUE = re.compile(r"\b(?:deep|royal|electric) blue light\b", re.I)


def preserve_split_light(observed: str | None, reconstructed: str) -> PhotoCue | None:
    """Keep the original opposing cast hues where the reconstruction shifts both."""
    red = _OBSERVED_RED.search(observed or "")
    cyan = _OBSERVED_CYAN.search(observed or "")
    if (red and cyan and red[1].casefold() != cyan[1].casefold()
            and _SHIFTED_RED.search(reconstructed) and _SHIFTED_BLUE.search(reconstructed)):
        return PhotoCue(cue=f"Red light at frame-{red[1]} and cyan light at frame-{cyan[1]}.", appearance=observed)
    return None


def preserve_subject_focus(layout: PhotoLayout, previous_lighting: str) -> PhotoCue | None:
    """Keep distinct subject focus when a later layout replaces the first lighting read."""
    focus = layout.subject_focus
    if focus and focus.cue and all(
        _FOCUS_SUBJECT.search(value) and _FOCUS_CHANGE.search(value)
        and not (_FOCUS_UNCERTAIN.search(value) or _FOCUS_CAPTURE_SETTINGS.search(value))
        for value in (focus.cue, focus.appearance)
    ) and any(_FOCUS_SUBJECT.search(clause) and _FOCUS_FALLOFF.search(clause)
              for clause in _FOCUS_CLAUSES.split(focus.appearance)):
        return focus

    match = _FALLOFF_CLAUSE.search(previous_lighting)
    if not layout.lighting or not match or _FOCUS_UNCERTAIN.search(previous_lighting):
        return None
    areas = match["areas"]
    if not _FOCUS_SUBJECT.search(areas):
        return None
    if layout.background and _DISTANT_FOCUS.search(layout.background.appearance):
        trimmed = _BACKGROUND_FIRST.sub("", areas)
        if trimmed != areas and not trimmed.casefold().startswith(("the ", "a ", "an ")):
            trimmed = f"the {trimmed}"
        areas = trimmed
    if any(areas.casefold() in sentence.casefold() and _DISTANT_FOCUS.search(sentence)
           for sentence in re.split(r"[.!?]", layout.lighting.appearance)):
        return None
    return PhotoCue(cue=match[0], appearance=f"The shallow depth of field softens {areas}.")


def confirmed_eye_focus(whole: EyeFocusCue | None, crop_side: str | None, prior: PhotoCue | None) -> PhotoCue | None:
    if (not whole or whole.sharper_eye != crop_side or _FOCUS_UNCERTAIN.search(whole.cue)
            or not (_EYE_EDGE.search(whole.cue) and _SOFTER_EDGE.search(whole.cue))
            or (prior and _EYE_FOCUS_TEXT.search(prior.appearance))):
        return prior
    sharp = whole.sharper_eye
    soft = "right" if sharp == "left" else "left"
    sentence = f"The iris and lashes at frame-{sharp} are sharply resolved while the eye at frame-{soft} is slightly out of focus."
    if not prior:
        return PhotoCue(cue=whole.cue, appearance=sentence)
    appearance = f"{prior.appearance.rstrip('. ')}. {sentence}"
    cue = f"{(prior.cue or prior.appearance).rstrip('. ')}. {whole.cue}"
    if len(appearance) > 1800:
        return prior
    return PhotoCue(cue=cue if len(cue) <= 1800 else whole.cue, appearance=appearance)


def reconcile_layout(layout: PhotoLayout, observed_elements=()) -> PhotoLayout:
    """Keep the light and placement descriptions consistent with their visual cues."""
    underlayers = {
        element.id for element in observed_elements
        if element.material and _EMISSIVE_SURFACE.search(element.material.name)
        and _BELOW_CLOTHING.search(element.appearance)
    }
    # The physical pass already places the emitting layer and its spill beneath clothing.
    lighting = layout.lighting if not underlayers else None
    if (lighting and layout.background and _NIGHT.search(layout.background.appearance)
            and not _SUN_EVIDENCE.search(lighting.cue or "")):
        lighting = lighting.model_copy(update={
            "appearance": _UNCONFIRMED_SUNLIGHT.sub("light", lighting.appearance),
        })

    placements = []
    for item in layout.placements:
        if item.id in underlayers:
            continue
        sides = {side.casefold() for side in _FRAME_SIDE.findall(item.cue or "")}
        appearance = item.appearance
        if len(sides) == 1 and not _FRAME_SIDE.search(appearance):
            [side] = sides
            appearance = re.sub(rf"\b{side} (shoulder|chest|side)\b", rf"\1 at frame-{side}", appearance, flags=re.I)
        if appearance != item.appearance and len(appearance) <= 1800:
            item = item.model_copy(update={"appearance": appearance})
        placements.append(item)
    return layout.model_copy(update={"lighting": lighting, "placements": placements})


def layout_surfaces(reading):
    return [surface for surface in reading.surfaces
            if not _LOCAL_SURFACE.search(f"{surface.id.replace('_', ' ')} {surface.cue}")]


def layout_clues(scene, reading) -> str:
    return json.dumps({
        "observed_composition": scene.composition,
        "observed_outlines": [element.appearance for element in scene.elements],
        "surfaces": [{"id": surface.id, "cue": surface.cue} for surface in layout_surfaces(reading)],
    }, ensure_ascii=False)
