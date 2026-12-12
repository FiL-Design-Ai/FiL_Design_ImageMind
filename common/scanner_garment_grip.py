"""Verify a garment grip near the collarbone without guessing its exact coordinates."""

import re
from typing import Literal

from pydantic import Field

from .scanner_gesture_trace import Point
from .scanner_scene_map import SceneModel, VisualText


GRIP_CROP = (.25, .70)
GRIP = """Look at the pictured person's grip on the cloth edge. Locate one visible contact where the fingers meet the gathered cloth. Locate the nearby visible collarbone on the same side. Use integer coordinates from 0 to 1000 of the supplied crop with the origin at top left. If you cannot distinguish one of the points, set it to null. No prose outside JSON."""
GRIP_QUERY = """Return the keys grip, collarbone, and finger_evidence. The first two values are coordinate pairs or null. finger_evidence is a short description of which finger shapes are visible at the point, or null."""
GRIP_POSITION = """Image 1 is the original frame and image 2 enlarges its middle for inspection. Trace the visible
fingers to the exact point where the thumb and fingers close on the fabric. Locate the nearby visible collarbone on
that side of the chest. Return both positions as [x,y] in the original frame on a 0 to 1000 scale, origin at top left.
Use the wearer's visible side and the frame boundaries as landmarks. Choose the pinched edge beside the hand, not the
middle of the neckline or center of the glowing region. Use null for an uncertain point. Return only JSON."""
GRIP_CONTOUR = """Inspect the full frame. Start at the hand touching a garment edge. Decide whether the hand outline is fully inside the picture even if the sleeve or forearm continues beyond it. Follow the visible forearm from its lower end up to this hand, and separately trace how the taut fabric edge leaves the pinch. Use frame directions from the viewer's perspective. Describe the drawn or photographed shapes actually present. Use null when the grip, an edge or a direction is uncertain. Return JSON only."""
GRIP_CONTOUR_QUERY = """Return the keys hand_in_frame, forearm, cloth_from_grip, evidence. hand_in_frame is true, false or null. For forearm give the direction the arm comes from using lower_left, lower_right, below or null. For cloth_from_grip use down_left, down_right, up_left, up_right, horizontal or null. Evidence is one short visible edge description, or null."""


class GripView(SceneModel):
    grip: Point | None
    collarbone: Point | None
    finger_evidence: VisualText | None = None

    def position_description(self) -> str | None:
        if self.grip is None or self.collarbone is None:
            return None
        x, y = self.grip
        cx, cy = self.collarbone
        if abs(x - cx) > 220 or abs(y - cy) > 160:
            return None
        if x < 450:
            side = "on the left side of the image"
        elif x > 550:
            side = "on the right side of the image"
        else:
            side = "near the center of the image"
        return f"The hand pinches the garment beside the collarbone {side}"


class GripContourView(SceneModel):
    hand_in_frame: bool | None = None
    forearm: Literal["lower_left", "lower_right", "below"] | None = None
    cloth_from_grip: Literal["down_left", "down_right", "up_left", "up_right", "horizontal"] | None = None
    evidence: VisualText | None = None


_HAND_AT_EDGE = re.compile(r"\b(?:pinch\w*|grip\w*|grasp\w*|hold\w*)\b[^.!?]*\b(?:collar|neckline|cloth edge)\b", re.I)
_CURL_AT_EDGE = re.compile(r"\b(?:fingers? curl\w*|curled fingers?)\b[^.!?]*\b(?:cloth|fabric|edge)\b", re.I)
_THUMB = re.compile(r"\bthumb\b", re.I)
_OBSERVED_SIDE = re.compile(r"\bhand (?:at|on) frame-(left|right)\b", re.I)
_NECKLINE_PULL = re.compile(
    r"^(?:(?:she|he|they) (?:is|are) )?pull(?:ing|s) (?:down|up|open|aside) the neckline of "
    r"(?P<garment>[^.!?]+?) with (?P<possessive>her|his|their) (?P<hand>left|right) hand"
    r"(?: to (?:reveal|expose|show) (?P<layer>[^.!?]+))?[.!?]?$",
    re.I,
)
_GENERIC_HAND_SIDE = re.compile(r"^The gesturing hand is at frame-(?:left|right)\.$", re.I)
_GRIP_CUE = re.compile(r"\b(?:grip\w*|pinch\w*|hand|fingers?)\b", re.I)
_FOLD_CUE = re.compile(r"\b(?:fold\w*|crease\w*)\b", re.I)
_TENSION_CUE = re.compile(r"\b(?:tension|taut|pull\w*)\b", re.I)
_PULLING_HAND = re.compile(r"\b(?:pinch\w*|grip\w*|grasp\w*|pull\w*|tug\w*)\b", re.I)
_LOCAL_EMISSION = re.compile(r"\b(?:glow\w*|luminous|emit\w*|light-emitting)\b", re.I)
_REFLECT_DIRECTIONS = {
    "lower_left": "lower_right", "lower_right": "lower_left", "below": "below",
    "down_left": "down_right", "down_right": "down_left",
    "up_left": "up_right", "up_right": "up_left", "horizontal": "horizontal",
}


class GarmentGrip(SceneModel):
    frame_side: Literal["left", "right"]
    curled_fingers: bool
    thumb_visible: bool
    hand_in_frame: bool = False
    forearm: Literal["lower_left", "lower_right", "below"] | None = None
    cloth_from_grip: Literal["down_left", "down_right", "up_left", "up_right", "horizontal"] | None = None
    fabric_taut: bool = Field(default=False, exclude_if=lambda value: not value)

    def with_confirmed_tension(self, action, elements, surfaces):
        match = next((match for sentence in re.split(r"(?<=[.!?])\s+", action or "")
                      if (match := _NECKLINE_PULL.fullmatch(sentence))), None)
        if match is None:
            return self
        part = match["garment"].casefold()
        surfaces_by_id = {surface.id: surface for surface in surfaces}
        candidates = [element for element in elements if element.kind == "garment" and element.material
                      and element.id in surfaces_by_id and f" {element.id.replace('_', ' ')} " in f" {part} "]
        if len(candidates) != 1:
            return self
        element = candidates[0]
        cues = (element.material.cue, surfaces_by_id[element.id].cue)
        if all(_GRIP_CUE.search(cue) and _FOLD_CUE.search(cue) and _TENSION_CUE.search(cue) for cue in cues):
            return self.model_copy(update={"fabric_taut": True})
        return self

    def action(self, original: str | None) -> str | None:
        sentences = re.split(r"(?<=[.!?])\s+", original or "")
        index, match = next(((i, match) for i, sentence in enumerate(sentences)
                             if (match := _NECKLINE_PULL.fullmatch(sentence))), (None, None))
        if match is None:
            return original
        possessive, hand = match["possessive"].capitalize(), match["hand"]
        parts = []
        combined = self.fabric_taut and self.hand_in_frame and self.forearm == "below"
        if combined:
            parts.append(f"{possessive} {hand} forearm rises from below, with the whole hand visible at frame-{self.frame_side}.")
        elif self.hand_in_frame:
            parts.append(f"{possessive} whole {hand} hand is inside the frame.")
        if not combined:
            if self.forearm == "below":
                parts.append(f"{possessive} forearm rises from below.")
            elif self.forearm:
                parts.append(f"{possessive} forearm rises from the lower frame-{self.forearm.split('_')[-1]}.")
        if self.curled_fingers and self.thumb_visible:
            contact = f"{possessive} {hand} thumb and curled fingers pinch"
        else:
            contact = f"{possessive} {hand} hand grips"
        if combined and self.curled_fingers and self.thumb_visible:
            garment = re.sub(r"^(?:his|her|their)\s+", "the ", match["garment"], flags=re.I)
            parts.append(f"{possessive} thumb and curled fingers pinch the edge of {garment} close to the collarbone.")
        else:
            parts.append(f"{contact} the neckline of {match['garment']} close to the collarbone at frame-{self.frame_side}.")
        if self.fabric_taut:
            parts.append("The fabric pulls taut from the grip.")
        if self.cloth_from_grip == "horizontal":
            parts.append("The gathered edge runs horizontally away from the grip.")
        elif self.cloth_from_grip:
            direction, side = self.cloth_from_grip.split("_")
            parts.append(f"The gathered edge slopes {direction} toward frame-{side}.")
        if match["layer"]:
            parts.append(f"The grip exposes {match['layer']}.")
        sentences[index] = " ".join(parts)
        return " ".join(sentence for sentence in sentences if not _GENERIC_HAND_SIDE.fullmatch(sentence))


def has_garment_grip(pose: str | None, action: str | None) -> bool:
    return bool(_HAND_AT_EDGE.search(pose or "") and any(
        _NECKLINE_PULL.fullmatch(sentence) for sentence in re.split(r"(?<=[.!?])\s+", action or "")
    ))


def has_illuminated_garment_contact(scene) -> bool:
    pose = scene.pose or ""
    return bool(_GRIP_CUE.search(pose) and _PULLING_HAND.search(pose)
                and any(element.kind == "garment" for element in scene.elements)
                and (_LOCAL_EMISSION.search(scene.lighting or "")
                     or any(_LOCAL_EMISSION.search(element.appearance) for element in scene.elements)))


def agree_garment_grip(direct: GripView, reflected: GripView, pose: str) -> GarmentGrip | None:
    if not (direct.grip and direct.collarbone and reflected.grip and reflected.collarbone):
        return None
    (x, y), (mx, my) = direct.grip, reflected.grip
    mx = 1000 - mx
    if abs(y - my) > 85 or abs(x - mx) > 210:
        return None
    if max(x, mx) <= 480:
        side = "left"
    elif min(x, mx) >= 520:
        side = "right"
    else:
        return None
    observed_sides = {name.casefold() for name in _OBSERVED_SIDE.findall(pose)}
    if observed_sides and observed_sides != {side}:
        return None
    for read in (direct, reflected):
        if abs(read.grip[0] - read.collarbone[0]) > 220 or abs(read.grip[1] - read.collarbone[1]) > 180:
            return None
    return GarmentGrip(
        frame_side=side, curled_fingers=bool(_CURL_AT_EDGE.search(pose)),
        thumb_visible=all(_THUMB.search(read.finger_evidence or "") for read in (direct, reflected)),
    )


def agree_grip_contour(grip: GarmentGrip, direct: GripContourView, reflected: GripContourView) -> GarmentGrip:
    return grip.model_copy(update={
        "hand_in_frame": direct.hand_in_frame is True and reflected.hand_in_frame is True,
        "forearm": direct.forearm if direct.forearm == _REFLECT_DIRECTIONS.get(reflected.forearm) else None,
        "cloth_from_grip": direct.cloth_from_grip
        if direct.cloth_from_grip == _REFLECT_DIRECTIONS.get(reflected.cloth_from_grip) else None,
    })
