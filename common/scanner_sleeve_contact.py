"""Corroborated contact from a visible cuff to the adjacent mouth corner."""

import re
from typing import Literal

from .scanner_forearm_links import reflect
from .scanner_gesture_trace import GestureTrace, gesture_clue
from .scanner_scene_map import SceneModel, VisualText


SLEEVE_CONTACT = '''Trace the clearest hand-to-face interaction from the wrist to its end in this exact still frame. Use frame sides as seen by the viewer. Return exactly one JSON object. Use null for anything outside the crop or visibly uncertain. Find the nearest physical boundary. A fingertip touching a held object is a contact with that object. If a separate object extends beyond the hand, trace it to its own tip and judge its contact separately from the fingers. A position beside a feature does not imply contact.
Keys and values:
- actor: index_finger, multiple_fingers, held_tool, forearm, or null.
- wrist_side: left, center, right, or null, relative to center of the face at mouth level.
- wrist_cover: black_sleeve, other_sleeve, bare, or null. Use sleeve only if a fabric cuff can be followed across that same wrist.
- point: left_mouth_corner, right_mouth_corner, upper_lip, lower_lip, immediately_below_lower_lip, cheek, chin, separate_object, or null. For a held tool report the location of its tip. For a finger report where its skin or nail meets the nearest landmark, and distinguish the mouth corner from the central lower lip.
- relation: touches, near, covers, or null. Use touches only when the boundary actually meets the feature and covers for an overlapping foreground surface hiding it.
- second_finger: bends_under_chin, curls_with_others, raised, or null. Use bends_under_chin when the next finger has a visible segment angled sideways below the chin. If the actor is a tool or forearm, leave this null.
- face: brief literal signs of the visible pose such as lid opening, gaze direction and mouth opening; no invented emotion, movement or dialogue. Mark gaze unreadable if pupils are obscured or out of frame.
- cue: describe the visible wrist-to-hand border and the exact boundary near the tip in one or two short sentences. Do not write camera settings or artistic style.'''
SLEEVE_CONTACT_QUERY = 'Follow the visible wrist, then the active fingertip or tool. Describe the contact and the visible face at that instant.'


Side = Literal["left", "right"]
Sleeve = Literal["black_sleeve", "other_sleeve"]
_CUFF = re.compile(r"\b(?:sleeve|cuff)\b", re.I)
_CORNER = re.compile(r"\bcorner\b", re.I)
_REPEATED_TOUCH = re.compile(
    r",\s*and (?:a|the|her) (?:index )?finger(?: with a (?P<nail>[a-z]+-painted nail))? "
    r"(?:is touching|touches|rests against) the (?:lower )?(?P<side>left|right) lip(?=[.!?]|$)", re.I,
)
_LOWER_HAND = re.compile(
    r"\b(?:while|and) the (?P<part>rest of the hand and fingers|(?:other|remaining) fingers) "
    r"(?:rests?|sits?|stays?|remains?) (?:below|under|beneath) the chin(?=[.!?]|$)", re.I,
)


class SleeveContactView(SceneModel):
    actor: Literal["index_finger", "multiple_fingers", "held_tool", "forearm"] | None = None
    wrist_side: Literal["left", "center", "right"] | None = None
    wrist_cover: Literal["black_sleeve", "other_sleeve", "bare"] | None = None
    point: Literal[
        "left_mouth_corner", "right_mouth_corner", "upper_lip", "lower_lip", "immediately_below_lower_lip",
        "cheek", "chin", "separate_object",
    ] | None = None
    relation: Literal["touches", "near", "covers"] | None = None
    second_finger: Literal["bends_under_chin", "curls_with_others", "raised"] | None = None
    face: VisualText | None = None
    cue: VisualText | None = None

    def shows_cuff_and_contact(self, side):
        return (self.actor == "index_finger" and self.relation == "touches" and self.wrist_side == side
                and self.wrist_cover in {"black_sleeve", "other_sleeve"} and self.point == f"{side}_mouth_corner"
                and bool(_CUFF.search(self.cue or "") and _CORNER.search(self.cue or "")))


class SleeveContact(SceneModel):
    side: Side
    cover: Sleeve
    second_finger: Literal["bends_under_chin", "curls_with_others"] | None = None

    def describe(self, mouth, overlap: str | None = None):
        repeated = _REPEATED_TOUCH.search(mouth or "")
        nail = None
        if repeated and repeated["side"].lower() == self.side:
            nail = repeated["nail"]
            mouth = mouth[:repeated.start()] + mouth[repeated.end():]
        sleeve = "a black sleeve" if self.cover == "black_sleeve" else "a fabric sleeve"
        detail = f" with a {nail.lower()}" if nail else ""
        text = (f"At frame-{self.side} the raised wrist emerges from {sleeve}. "
                f"Above the cuff, the raised index fingertip{detail} touches the corner of the lips on that same side.")
        if self.second_finger == "bends_under_chin":
            text += " The middle finger bends inward below the chin."
        elif self.second_finger == "curls_with_others":
            text += " The other fingers curl below it."
        else:
            for sentence in re.split(r"(?<=[.!?])\s+", overlap or ""):
                # Only carry over a clause from a contact sentence the compiler removes.
                if gesture_clue(sentence) and (below := _LOWER_HAND.search(sentence)):
                    text += f" The {below['part'].lower()} remain below the chin."
                    break
        return text, mouth


def can_refine_sleeve_contact(trace: GestureTrace | None):
    return bool(trace and trace.part in {"fingertip", "index_fingertip"} and trace.relation == "touch"
                and trace.hand_side in {"left", "right"}
                and trace.landmark in {"mouth", "lower_lip", f"{trace.hand_side}_mouth_corner"})


def agree_sleeve_contact(trace: GestureTrace, direct: SleeveContactView, mirror: SleeveContactView):
    if not can_refine_sleeve_contact(trace):
        return None
    side = trace.hand_side
    if not (direct.shows_cuff_and_contact(side) and mirror.shows_cuff_and_contact(reflect(side))
            and direct.wrist_cover == mirror.wrist_cover):
        return None
    fingers = direct.second_finger if direct.second_finger == mirror.second_finger != "raised" else None
    return SleeveContact(side=side, cover=direct.wrist_cover, second_finger=fingers)
