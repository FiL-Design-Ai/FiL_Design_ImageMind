"""Local evidence for pigment touching opaque eye openings."""

import re
from typing import Literal

from .scanner_scene_map import DetailID, SceneModel, VisualText


EYE_RIM = (
    "Inspect the pigment where it touches the upper middle arc of each black eye opening. "
    "Compare the pigment thickness across the arc with the height of the opening at its center. "
    "An outer wing can be long and broad near the corner. Ignore its area when classifying the middle arc. "
    "Disregard the black drips below the openings. Return one JSON object with the keys "
    '"color", "width", "position", "finish", and "cue". Use color dark_burgundy when the pigment '
    "in this middle strip is deep wine red with low brightness, vivid_red when it is bright scarlet, "
    "other for another color, or null. Use width thin when the strip takes roughly a third of the opening "
    "height or less, broad when it is thicker, or null. Mark position hugging when it touches and follows "
    "the edge, detached when it sits apart, or null. Mark finish tapered if it narrows to a point at the "
    "outer corner, blunt if it ends abruptly, or null. In cue name the visible surfaces at the strip edge. "
    "Use null when there is no distinct pigment at that edge."
)
EYE_RIM_QUERY = "Read the upper middle arc, then trace the line to its outer end."

_PIGMENT = re.compile(
    r"\b((?:(?:dark|deep|muted|bright|vivid) )?(?:burgundy|wine[- ]red|crimson|scarlet|red)) "
    r"(?:eyeliner|eye makeup|makeup around the eyes)\b", re.I,
)
_REDUNDANT_RIM = re.compile(
    r"(?:,\s*(?:and\s+)?|\s+and\s+)(?:bordered|framed|outlined) by "
    rf"(?:[a-z-]+\s+){{0,3}}{_PIGMENT.pattern}(?=[.!?]|$)", re.I,
)
_BOUNDARY = re.compile(r"\b(?:eyelids?|eye openings?|rims?|arcs?)\b", re.I)


class EyeRimView(SceneModel):
    color: Literal["dark_burgundy", "vivid_red", "other"] | None = None
    width: Literal["thin", "broad"] | None = None
    position: Literal["hugging", "detached"] | None = None
    finish: Literal["tapered", "blunt"] | None = None
    cue: VisualText | None = None


class EyeRim(SceneModel):
    surface_id: DetailID
    color: VisualText
    tapered: bool

    def description(self):
        edge = "It follows the edge in a single stroke and ends at the tapered outer corners." if self.tapered else ""
        return f"A thin {self.color} outline hugs the rim of each black eye opening. {edge}".strip()

    def deduplicate(self, appearance):
        return _REDUNDANT_RIM.sub("", appearance)


def eye_rim_candidate(eyes, elements, surfaces):
    if len(eyes) != 2 or not all(
        eye.state == "covered" and re.search(r"\bblack\b", eye.covering or "", re.I) for eye in eyes.values()
    ):
        return None
    surface_ids = {surface.id for surface in surfaces}
    matches = [(element.id, match[1].lower()) for element in elements if element.id in surface_ids
               and (match := _PIGMENT.search(element.appearance))]
    return matches[0] if len(matches) == 1 else None


def eye_band_crop(detail):
    band = detail[:, detail.shape[1] // 4:detail.shape[1] * 2 // 3, :, :]
    return band if band.shape[1] >= 64 else None


def agree_eye_rim(candidate, direct, reflected):
    if direct.color != reflected.color or direct.color not in {"dark_burgundy", "vivid_red"} or not all(
        view.width == "thin" and view.position == "hugging" and _BOUNDARY.search(view.cue or "")
        for view in (direct, reflected)
    ):
        return None
    surface_id, observed_color = candidate
    # Keep the inventory tone when the close reads only establish the basic color family.
    color = "dark burgundy" if direct.color == "dark_burgundy" else observed_color
    return EyeRim(surface_id=surface_id, color=color, tapered=direct.finish == reflected.finish == "tapered")
