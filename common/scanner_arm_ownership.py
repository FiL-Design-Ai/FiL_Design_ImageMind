"""Use localized wrist and knuckle observations for a face-crossing forearm."""

import math
import re
from typing import Literal

from .scanner_gesture_trace import GestureTrace, Point
from .scanner_scene_map import SceneModel, VisualText


JOINT_CROP = .34
FINGER_CROP = .55

ARM_JOINT = """Locate the prominent circular metallic hinge directly at the end of the broad forearm that crosses the face. Keep the separate group of downward digits out of this trace. Use integer coordinates 0 to 1000 in the supplied crop, with [0,0] at the top left. Return JSON only."""
ARM_JOINT_QUERY = 'Return {"wrist":[x,y],"cue":"how the visible hinge meets the forearm"}. Use null for an uncertain point.'
ARM_FINGERS = """Find the long fingers reaching closest to the bottom of the image, in the same row of knuckles. Find the center of that row and a tip of one of these fingers nearest the bottom. Ignore other fingers that end higher or curve away toward an edge. Describe visible shapes only. Use integer coordinates 0 to 1000 in the supplied crop, with [0,0] at the top left. Return JSON only."""
ARM_FINGERS_QUERY = 'Return {"knuckles":[x,y],"tip":[x,y],"cue":"why these fingers form one group"}. Use null for uncertain points.'


class ArmJointView(SceneModel):
    wrist: Point | None
    cue: VisualText | None = None


class LowerFingersView(SceneModel):
    knuckles: Point | None
    tip: Point | None
    cue: VisualText | None = None


class HandConnections(SceneModel):
    entry_side: Literal["left", "right"]
    wrist: Point
    lower_knuckles: Point
    blue_background: bool

    def description(self, material: str) -> str:
        exit_side = "right" if self.entry_side == "left" else "left"
        background = " in front of the blue field" if self.blue_background else ""
        return (
            f"A broad {material} forearm rises diagonally from the lower frame-{self.entry_side} edge "
            "to just beneath the nose, completely hiding the lips and chin. "
            f"The forearm ends at a round joint just to frame-{exit_side} of the center. Below the crossing, "
            f"a distinct row of knuckles near the center leads into long articulated metal fingers that hang downward{background}. "
            "The nose remains visible above the upper edge of the crossing arm."
        )


_PLATED_FOREARMS = re.compile(r"\b(?:chrome|metal(?:lic)?)\b.*\b(?:arms|forearms)\b", re.I)
_TWO_HANDS = re.compile(r"\bhands (?:overlap\w*|cross\w*)\b", re.I)
_ARM_COVERAGE = re.compile(r"\b(?:arms|forearms)\b[^.!?]*\bfingers\b", re.I)


def has_facial_crossing(gesture: GestureTrace | None) -> bool:
    return bool(gesture and gesture.part == "forearm" and gesture.nose_visible
                and gesture.landmark == "mouth_and_chin" and gesture.other_fingers == "hanging_down")


def has_crossed_plated_hands(gesture: GestureTrace | None, pose: str | None, action: str | None) -> bool:
    return bool(has_facial_crossing(gesture) and _TWO_HANDS.search(pose or "")
                and _PLATED_FOREARMS.search(action or ""))


def is_arm_coverage(text: str) -> bool:
    return bool(_ARM_COVERAGE.search(text) and _PLATED_FOREARMS.search(text))


def _full_point(point: list[int], crop: float, mirrored=False) -> list[int]:
    x, y = point
    return [1000 - x if mirrored else x, round(crop * 1000 + (1 - crop) * y)]


def agree_hand_connections(
    crossing: GestureTrace, joint: ArmJointView, mirrored_joint: ArmJointView,
    lower: LowerFingersView, mirrored_lower: LowerFingersView, *, blue_background: bool,
) -> HandConnections | None:
    if not (has_facial_crossing(crossing) and joint.wrist and mirrored_joint.wrist and lower.knuckles and lower.tip
            and mirrored_lower.knuckles and mirrored_lower.tip):
        return None
    left, right = crossing.segment
    left_entry, right_entry = left[0] <= 90, right[0] >= 910
    if left_entry == right_entry:
        return None
    entry, exit_ = (left, right) if left_entry else (right, left)
    if entry[1] - exit_[1] < 90:
        return None
    wrists = [_full_point(joint.wrist, JOINT_CROP), _full_point(mirrored_joint.wrist, JOINT_CROP, True)]
    if math.dist(*wrists) > 100 or any(math.dist(wrist, exit_) > 170 for wrist in wrists):
        return None
    wrist = [round((a + b) / 2) for a, b in zip(*wrists)]
    if (left_entry and not 540 <= wrist[0] <= 800) or (right_entry and not 200 <= wrist[0] <= 460):
        return None
    knuckles = [_full_point(lower.knuckles, FINGER_CROP), _full_point(mirrored_lower.knuckles, FINGER_CROP, True)]
    tips = [_full_point(lower.tip, FINGER_CROP), _full_point(mirrored_lower.tip, FINGER_CROP, True)]
    if math.dist(*knuckles) > 185 or any(
        tip[1] - knuckle[1] < 140 or abs(tip[0] - knuckle[0]) > 220
        for knuckle, tip in zip(knuckles, tips)
    ):
        return None
    center = [round((a + b) / 2) for a, b in zip(*knuckles)]
    if not (300 <= center[0] <= 700 and center[1] > wrist[1] + 100):
        return None
    return HandConnections(entry_side="left" if left_entry else "right", wrist=wrist,
                           lower_knuckles=center, blue_background=blue_background)
