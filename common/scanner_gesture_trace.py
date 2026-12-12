"""Read and retain visible hand-to-face geometry independently of surface styling."""

import math
import re
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator

from .scanner_forearm_links import reflect
from .scanner_scene_map import SceneModel, VisualText


GESTURE_TRACE = """Trace only the clearest hand-to-face gesture in this full image. Use the viewer's frame-left and frame-right. Inspect actual contact or an edge interrupting a facial outline. Return one JSON object or null, with no prose. Keep posture separate from facial expression, material and color.
Keys: part (index_fingertip, fingertip, forearm), relation (touch, near, cover), landmark (lower_lip, left_mouth_corner, right_mouth_corner, mouth, mouth_and_chin, chin), segment ([[x1,y1],[x2,y2]]), hand_side (left, right, center or null), other_fingers (curled_below, hanging_down or null), nose_visible (true, false or null).
For a fingertip, mark its visible base then its tip. Report the exact lip corner or chin landmark only when it is visible. Use near if there is a gap and touch if the skin or nail meets the landmark. Report whether the other fingers are visibly curled below the tip. If there are multiple raised tips, use null rather than describing one as the only extended finger. For a forearm, trace the uninterrupted edge which actually hides the mouth, from its leftmost visible endpoint to its rightmost visible endpoint. Use cover and specify mouth_and_chin only when both are behind that arm. Nose_visible asks whether the nose is above the edge. Say hanging_down only when the distal fingers can be seen below the crossing. Use integer coordinates from 0 to 1000 of the full frame. x=0 is the left edge and y=0 is the top edge. A fingertip above its base has a smaller y. Do not assign anatomical sides or guess an endpoint, contact, or hidden anatomy."""

FINGERTIP_CONTACT = """Inspect the one raised, uncovered index finger beside the lips in this close crop. Record positions in the supplied crop on a 0 to 1000 scale: x=0 on the image's left edge, x=1000 on its right edge, y=0 at the top, y=1000 at the bottom. Each point is [x,y]. Locate the highest tip of the nail and the center of the nose between the nostrils separately. At the height of the mouth's seam, locate the center of the lip seam and the middle of the finger shaft. The shaft can sit beside a corner while the tip is nearer the nose. Give coordinates for the supplied crop only.

Return {"contact":null} if a single uncovered raised index finger by the mouth is uncertain, if another finger is raised alongside it, or if the finger covers most of the mouth. Otherwise return one JSON object with the key "contact". Its object has these keys:
- cue: a short literal observation of the finger and its nearest facial landmark.
- tip: [x,y] of the upper tip of the nail or fingertip.
- nose: [x,y] at the bottom center of the nose or null if hidden.
- mouth_x: x of the center of the lip seam.
- finger_at_lips_x: x of the center of the raised finger shaft at the height of the lip seam.
- relation: touch, near, or null. Use touch only when the finger's edge visibly meets the lips.
- alignment: upright, leans_left, leans_right, or null, from the finger base toward the tip in the supplied picture.
- exposed_paint: white, pale, black, red, blue, or null. Compare the pigment on the uncovered length with the face coating and the area below the ring or seam. Use null for natural skin or uncertain pigment; never transfer the color of the glove onto the exposed finger.
- nail: dark_pointed, light_pointed, pointed, or null.
- others_curled: true only when the other fingers visibly curl below the raised one, false if clearly otherwise, or null.
- mouth_visible: true only if most of the lips and chin remain visible next to the finger, false if clearly otherwise, or null.
Leave out head angle, gaze, makeup on other areas, and any unseen details."""

Coordinate = Annotated[int, Field(ge=0, le=1000)]
Point = Annotated[list[Coordinate], Field(min_length=2, max_length=2)]
Segment = Annotated[list[Point], Field(min_length=2, max_length=2)]
_MIN_FOREARM_SPAN = 180


class GestureTrace(SceneModel):
    part: Literal["index_fingertip", "fingertip", "forearm"]
    relation: Literal["touch", "near", "cover"]
    landmark: Literal["lower_lip", "left_mouth_corner", "right_mouth_corner", "mouth", "mouth_and_chin", "chin"]
    segment: Segment
    hand_side: Literal["left", "right", "center"] | None = None
    other_fingers: Literal["curled_below", "hanging_down"] | None = None
    nose_visible: bool | None = None
    nearly_vertical: Literal[True] | None = Field(default=None, exclude_if=lambda value: value is None)

    @model_validator(mode="before")
    @classmethod
    def unpack_single_trace(cls, data):
        return data[0] if isinstance(data, list) and len(data) == 1 else data

    @model_validator(mode="after")
    def valid_trace(self):
        first, last = self.segment
        if self.part == "forearm":
            if (self.relation != "cover" or self.landmark not in {"mouth", "mouth_and_chin"}
                    or last[0] - first[0] < _MIN_FOREARM_SPAN):
                raise ValueError("A facial forearm occlusion needs an ordered visible edge crossing the mouth.")
        elif self.relation == "cover" or self.landmark == "mouth_and_chin" or math.dist(first, last) < 35:
            raise ValueError("A fingertip gesture needs distinct visible endpoints and a local landmark.")
        return self


class FingertipTraits(SceneModel):
    cue: VisualText
    relation: Literal["touch", "near"] | None = None
    alignment: Literal["upright", "leans_left", "leans_right"] | None = None
    exposed_paint: Literal["white", "pale", "black", "red", "blue"] | None = None
    nail: Literal["dark_pointed", "light_pointed", "pointed"] | None = None
    others_curled: bool | None = None
    mouth_visible: bool | None = None


class FingertipContact(FingertipTraits):
    landmark: Literal["left_mouth_corner", "right_mouth_corner", "lower_lip"]
    nose_side: Literal["left", "right"] | None = None


class FingertipView(FingertipTraits):
    tip: Point
    nose: Point | None = None
    mouth_x: Coordinate
    finger_at_lips_x: Coordinate

    @field_validator("tip", "nose", mode="before")
    @classmethod
    def unpack_single_point(cls, value):
        return value[0] if isinstance(value, list) and len(value) == 1 and isinstance(value[0], list) else value


class FingertipContactRead(SceneModel):
    contact: FingertipView | None


_HAND = re.compile(r"\b(?:arms?|forearms?|hands?|fingers?|fingertips?|nails?)\b", re.I)
_FACE = re.compile(r"\b(?:face|lips?|mouth|chin|cheek)\b", re.I)
_NEAR = re.compile(r"\b(?:cover\w*|occlu\w*|hid\w*|overlap\w*|touch\w*|cross\w*|press\w*|rest\w*|near|against|across)\b", re.I)
_INDEX_TRACE = re.compile(r"\b(?:index finger|index fingertip|fingertip)\b", re.I)
_SENTENCES = re.compile(r"(?<=[.!?])\s+")


def gesture_clue(text: str | None) -> bool:
    return bool(text and _HAND.search(text) and _FACE.search(text) and _NEAR.search(text))


def remove_index_contact(text):
    return " ".join(sentence for sentence in _SENTENCES.split(text or "")
                    if not (gesture_clue(sentence) and _INDEX_TRACE.search(sentence))) or None


def _side(delta):
    return "left" if delta < -35 else "right" if delta > 35 else None


def _side_by_nose(view):
    if not view.nose:
        return None
    dx, dy = (a - b for a, b in zip(view.tip, view.nose))
    return _side(dx) if abs(dx) <= 260 and abs(dy) <= 130 else None


def agree_fingertip_contact(direct: FingertipView | None, mirrored: FingertipView | None):
    """Keep local observations that agree after undoing the horizontal reflection."""
    if not direct or not mirrored:
        return None
    side = _side(direct.finger_at_lips_x - direct.mouth_x)
    opposite_side = _side(mirrored.finger_at_lips_x - mirrored.mouth_x)
    if side != reflect(opposite_side):
        return None
    near_nose = _side_by_nose(direct)
    fields = {
        "landmark": f"{side}_mouth_corner" if side else "lower_lip",
        "nose_side": near_nose if near_nose == reflect(_side_by_nose(mirrored)) else None,
    }
    for key in ("relation", "alignment", "exposed_paint", "nail", "others_curled", "mouth_visible"):
        first = getattr(direct, key)
        other = getattr(mirrored, key)
        if key == "alignment" and other in {"leans_left", "leans_right"}:
            other = reflect(other)
        fields[key] = first if first == other else None
    return FingertipContact(cue=direct.cue, **fields)


def common_forearm_edge(direct: Segment, reflected: Segment) -> Segment | None:
    start = max(direct[0][0], reflected[0][0])
    end = min(direct[1][0], reflected[1][0])
    if end - start < _MIN_FOREARM_SPAN:
        return None
    trends = []
    for (x0, y0), (x1, y1) in (direct, reflected):
        slope = (y1 - y0) / (x1 - x0)
        direction = -1 if slope < -0.07 else 1 if slope > 0.07 else 0
        trends.append((direction, y0 + slope * (start - x0), y0 + slope * (end - x0)))
    first, second = trends
    center_difference = abs((first[1] + first[2]) - (second[1] + second[2])) / 2
    if first[0] != second[0] or center_difference > 110:
        return None
    return [[start, round((first[1] + second[1]) / 2)], [end, round((first[2] + second[2]) / 2)]]


def _nearly_vertical(segment: Segment, width: int, height: int) -> bool:
    (x0, y0), (x1, y1) = segment
    return abs(x1 - x0) * width < 0.4 * abs(y1 - y0) * height


def agree_gesture(direct: GestureTrace, mirrored: GestureTrace, *, frame_size: tuple[int, int] | None = None) -> GestureTrace | None:
    """Undo the horizontal reflection and retain just the agreed geometry."""
    if direct.part != mirrored.part and {direct.part, mirrored.part} != {"fingertip", "index_fingertip"}:
        return None
    if direct.relation != mirrored.relation:
        return None
    landmark = reflect(mirrored.landmark)
    if landmark != direct.landmark:
        mouth = {"mouth", "mouth_and_chin"} if direct.part == "forearm" else {
            "lower_lip", "mouth", "left_mouth_corner", "right_mouth_corner",
        }
        if not {direct.landmark, landmark} <= mouth:
            return None
        if {direct.landmark, landmark} == {"left_mouth_corner", "right_mouth_corner"}:
            return None
        landmark = "mouth" if direct.part == "forearm" else "lower_lip"
    original = [[1000 - x, y] for x, y in mirrored.segment]
    segment = direct.segment
    nearly_vertical = None
    if direct.part == "forearm":
        original.reverse()
        segment = common_forearm_edge(direct.segment, original)
        if segment is None:
            return None
    elif any(math.dist(a, b) > 125 for a, b in zip(direct.segment, original)):
        return None
    elif frame_size and all(_nearly_vertical(view, *frame_size) for view in (segment, original)):
        # A steep line remains steep even when the reader reverses base and tip.
        nearly_vertical = True
    return direct.model_copy(update={
        "part": direct.part if direct.part == mirrored.part else "fingertip",
        "landmark": landmark,
        "segment": segment,
        "hand_side": direct.hand_side if direct.hand_side == reflect(mirrored.hand_side) else None,
        "other_fingers": direct.other_fingers if direct.other_fingers == mirrored.other_fingers else None,
        "nose_visible": direct.nose_visible if direct.nose_visible == mirrored.nose_visible else None,
        "nearly_vertical": nearly_vertical,
    })


_LANDMARKS = {
    "lower_lip": "the lower lip", "left_mouth_corner": "the frame-left corner of the mouth",
    "right_mouth_corner": "the frame-right corner of the mouth", "mouth": "the mouth",
    "mouth_and_chin": "the mouth and chin", "chin": "the chin",
}


def describe_fingertip_contact(contact):
    painted = f" {contact.exposed_paint}-painted" if contact.exposed_paint else ""
    directions = {
        "upright": " almost vertically",
        "leans_left": " diagonally up toward frame-left",
        "leans_right": " diagonally up toward frame-right",
    }
    direction = directions.get(contact.alignment, "")
    landmark = _LANDMARKS[contact.landmark]
    relation = "touches" if contact.relation == "touch" else "rests beside"
    sentences = [f"An uncovered{painted} index finger rises{direction} from the lower foreground "
                 f"and {relation} {landmark}."]
    nail = contact.nail.replace("_", " ") if contact.nail else ""
    if contact.nose_side:
        tip = f"The tip and its {nail} nail sit" if nail else "The tip sits"
        sentences.append(f"{tip} just to frame-{contact.nose_side} of the nose.")
    elif nail:
        sentences.append(f"A {nail} nail caps the fingertip.")
    side, _, _ = contact.landmark.partition("_")
    if contact.mouth_visible and side in {"left", "right"}:
        sentences.append(f"The rest of the lips and chin show at frame-{reflect(side)} of the finger.")
    if contact.others_curled:
        sentences.append("The other fingers curl below it.")
    return " ".join(sentences)


def describe_gesture(gesture: GestureTrace, width: int, height: int, *, material: str = "",
                     finger_appearance: str = "visible fingers") -> str:
    landmark = _LANDMARKS[gesture.landmark]
    (x0, y0), (x1, y1) = gesture.segment
    if gesture.part == "forearm":
        slope = (y1 - y0) * height / ((x1 - x0) * width)
        direction = "angles up" if slope < -0.15 else "angles down" if slope > 0.15 else "runs almost horizontally"
        forearm = f"{material} forearm" if material else "forearm"
        def band(y):
            return "upper " if y < 350 else "lower " if y >= 600 else "mid "

        sentence = f"One foreground {forearm} {direction} from {band(y0)}frame-left to {band(y1)}frame-right. "
        edge = "Its upper edge crosses just below the visible nose and" if gesture.nose_visible else "Its upper edge"
        sentence += f"{edge} completely hides {landmark}"
    else:
        hand = f"{material} hand" if material else "hand"
        origin = f" at frame-{gesture.hand_side}" if gesture.hand_side in ("left", "right") else ""
        finger = "one index finger" if gesture.part == "index_fingertip" else "one finger"
        vertical = (y0 - y1) * height
        horizontal = (x1 - x0) * width
        if vertical > 0 and abs(horizontal) < vertical * 0.24:
            direction = " straight up"
        elif vertical > 0 and abs(horizontal) < vertical * 1.8:
            side = "left" if horizontal < 0 else "right"
            direction = f" diagonally up toward frame-{side}"
        else:
            direction = ""
        verb = "touches" if gesture.relation == "touch" else "rests just beside"
        posture = f"holds {finger} nearly vertical" if gesture.nearly_vertical else f"raises {finger}{direction}"
        sentence = f"The {hand}{origin} {posture}. The fingertip {verb} {landmark}"
    sentence += "."
    if gesture.other_fingers == "curled_below":
        sentence += " The other fingers curl loosely below the contact point."
    elif gesture.other_fingers == "hanging_down":
        sentence = f"The {finger_appearance} hang downward in the lower foreground. " + sentence
    if gesture.part == "forearm" and gesture.landmark == "mouth_and_chin":
        sentence = "The face sits low behind the raised forearm. " + sentence
    return sentence
