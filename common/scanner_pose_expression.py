"""Corroborate visible body orientation and expression before compiling a photograph."""

import math
import re
from typing import Literal

from pydantic import model_validator

from .scanner_gesture_trace import Point
from .scanner_positions import effective_box
from .scanner_scene_map import SceneModel


BODY_READ = """Read the whole visible person using the image edges, not anatomical left or right. Trace each ankle to its foot and compare both feet against the floor. Identify the leg bearing the body's weight and locate the endpoint of the other leg relative to the hips. Read the orientation of the chest and back from seams, shoulder blades, or chest contours. Read the hands relative to the shoulders. Use null when a feature is obscured or ambiguous. Return one JSON object with the keys torso (back, front, profile, or null), support (one_foot, two_feet, airborne, or null), raised_leg (frame_left, frame_right, or null), leg_height (horizontal, below_hip, above_hip, or null), high_arm (frame_left, frame_right, both, or null), other_arm (frame_left, frame_right, or null). For raised_leg and arm sides, choose where the foot or hand ends relative to the center of the torso. Horizontal means its heel is roughly level with the hips. Only choose an other_arm side if it reaches visibly outward. Never infer gaze or a dance position name."""
FRAME_STANCE_READ = """Trace the one standing person in the attached image. Return only JSON. All image points are [x,y] in integers from 0 to 1000, with (0,0) at the upper-left corner and (1000,1000) at the bottom-right. Find the center of the shoulders and the hip center; locate the tip of the foot carrying weight on the floor, the toe of the lifted leg, the tip of the higher hand and the tip of the other reaching hand. Compare their actual pixel positions using the image edges. A cropped or unreadable point is null. Use body cues from chest, spine, and visible garment to decide torso = back, front, profile, or null. Use one_foot, two_feet, airborne, or null for support. The required keys are torso, support, shoulders, hips, supporting_toe, lifted_toe, higher_hand, other_hand. Do not assign anatomical sides or infer the direction of gaze."""
FRAME_STANCE_QUERY = "Mark only the joint and tip positions you can trace."
EXPRESSION_READ = """Read actual visible eyelids, cheeks and lips. Separate pupil direction from the angle of the face. Read the cheeks against their lower eyelid margins. A smile can push the cheeks up and narrow the visible eye openings even when pupils are visible. Do not equate visible pupils with wide or open lids. An opaque opening in a mask has no visible eyes. A false mouth on a rigid mask does not show facial muscle tension. Return one JSON object with keys cheeks (raised, relaxed, or null), lids (narrow, open, closed, opaque, or null), mouth (open_smile, closed_smile, parted, neutral, or null), gaze (lens, frame_left, frame_right, up, down, or null). For open_smile require both visibly lifted corners and a dark gap into the mouth. Use null when uncertain, too small or covered."""
OBSERVATION_QUERY = "Return only the visible joint or facial observations."

Side = Literal["frame_left", "frame_right"]
_OPPOSITE = {"frame_left": "frame_right", "frame_right": "frame_left", "both": "both"}
_STANCE = re.compile(r"\b(?:feet|foot|legs?|en pointe)\b", re.I)
_LIFT = re.compile(r"\b(?:one|raised|lifted|extended)\b", re.I)
_SMILE = re.compile(r"\b(?:laugh\w*|smil\w*|grin\w*)\b", re.I)


class BodyView(SceneModel):
    torso: Literal["back", "front", "profile"] | None = None
    support: Literal["one_foot", "two_feet", "airborne"] | None = None
    raised_leg: Side | None = None
    leg_height: Literal["horizontal", "below_hip", "above_hip"] | None = None
    high_arm: Side | Literal["both"] | None = None
    other_arm: Side | None = None


class FrameStance(SceneModel):
    torso: Literal["back", "front", "profile"] | None = None
    support: Literal["one_foot", "two_feet", "airborne"] | None = None
    shoulders: Point | None = None
    hips: Point | None = None
    supporting_toe: Point | None = None
    lifted_toe: Point | None = None
    higher_hand: Point | None = None
    other_hand: Point | None = None

    @model_validator(mode="before")
    @classmethod
    def unpack_single_person(cls, value):
        return value[0] if isinstance(value, list) and len(value) == 1 else value

    def frame_sides(self, *, reflected=False):
        def find_side(point, center):
            if point is None or center is None:
                return None
            dx = (point[0] - center[0]) * (-1 if reflected else 1)
            if abs(dx) < 30:
                return None
            return "frame-left" if dx < 0 else "frame-right"

        return (find_side(self.lifted_toe, self.hips), find_side(self.higher_hand, self.shoulders),
                find_side(self.other_hand, self.shoulders))


def agreed_frame_stance(direct: FrameStance, mirror: FrameStance) -> str | None:
    required = ("shoulders", "hips", "supporting_toe", "lifted_toe", "higher_hand")
    for view in (direct, mirror):
        if view.support != "one_foot" or any(getattr(view, key) is None for key in required):
            return None
        if (view.supporting_toe[1] - view.lifted_toe[1] < 60
                or view.hips[1] - view.shoulders[1] < 35
                or view.shoulders[1] - view.higher_hand[1] < 45):
            return None
    opposite = mirror.frame_sides(reflected=True)
    leg, high_arm, other_arm = direct.frame_sides()
    if not leg or not high_arm or (leg, high_arm) != opposite[:2]:
        return None
    for key in required:
        x, y = getattr(mirror, key)
        if math.dist(getattr(direct, key), (1000 - x, y)) > 110:
            return None
    torso = {"back": "with their back toward the camera", "front": "facing the camera"}
    orientation = torso.get(direct.torso) if direct.torso == mirror.torso else None
    stance = f"The subject balances on one foot, {orientation}." if orientation else "The subject balances on one foot."
    text = (f"{stance} The lifted leg extends toward {leg}. "
            f"One arm reaches diagonally upward toward {high_arm}.")
    if other_arm and other_arm == opposite[2]:
        mx, my = mirror.other_hand
        if math.dist(direct.other_hand, (1000 - mx, my)) <= 110:
            text += f" The other arm reaches outward toward {other_arm}."
    return text


class ExpressionView(SceneModel):
    cheeks: Literal["raised", "relaxed"] | None = None
    lids: Literal["narrow", "open", "closed", "opaque"] | None = None
    mouth: Literal["open_smile", "closed_smile", "parted", "neutral"] | None = None
    gaze: Literal["lens", "frame_left", "frame_right", "up", "down"] | None = None


def stance_candidate(scene) -> bool:
    return bool(_STANCE.search(scene.pose or "") and _LIFT.search(scene.pose or "")
                and sum(item.kind == "person" for item in scene.elements) == 1)


def stance_crop(scene, frame, positions):
    if not stance_candidate(scene):
        return None
    person = next(item.id for item in scene.elements if item.kind == "person")
    if person not in positions:
        return None
    box = effective_box(positions[person])
    if box is None:
        return None
    height, width = frame.shape[1:3]
    x, y, right, bottom = box
    x = round(max(0, x - 55) * width / 1000)
    right = round(min(1000, right + 55) * width / 1000)
    y = round(max(0, y - 55) * height / 1000)
    bottom = round(min(1000, bottom + 55) * height / 1000)
    return frame[:, y:bottom, x:right, :] if right - x >= 96 and bottom - y >= 96 else None


def agreed_stance(direct: BodyView, mirror: BodyView) -> str | None:
    if (direct.support != "one_foot" or mirror.support != direct.support or direct.torso is None
            or direct.torso != mirror.torso or direct.raised_leg is None
            or _OPPOSITE[direct.raised_leg] != mirror.raised_leg
            or direct.high_arm is None or _OPPOSITE[direct.high_arm] != mirror.high_arm):
        return None
    orientation = {"back": "with their back toward the camera", "front": "facing the camera", "profile": "seen from the side"}
    leg_side = direct.raised_leg.replace("_", "-")
    leg_axis = " nearly horizontally" if direct.leg_height == mirror.leg_height == "horizontal" else ""
    high_side = direct.high_arm.replace("_", "-")
    arms = "Both arms reach up." if direct.high_arm == "both" else f"One arm extends up toward {high_side}."
    if direct.other_arm and _OPPOSITE[direct.other_arm] == mirror.other_arm and direct.high_arm != "both":
        other_side = direct.other_arm.replace("_", "-")
        arms += f" The other arm reaches out toward {other_side}."
    return (f"The subject balances on one foot, {orientation[direct.torso]}. "
            f"The lifted leg extends{leg_axis} toward {leg_side}. {arms}")


def expression_candidate(scene):
    reading = scene.portrait
    return bool(reading and reading.left_eye and reading.right_eye and reading.left_eye.pupil_visible
                and reading.right_eye.pupil_visible and _SMILE.search(scene.pose or ""))


def preserve_expression(scene, direct: ExpressionView, mirror: ExpressionView) -> bool:
    if not expression_candidate(scene) or not all(
        view.cheeks == "raised" and view.lids == "narrow" and view.mouth == "open_smile" for view in (direct, mirror)
    ):
        return False
    reading = scene.portrait
    reading.left_eye.state = reading.right_eye.state = "narrow"
    reading.expression = "The cheeks lift into the lower eyelids as the mouth opens in a broad smile."
    if direct.gaze == mirror.gaze == "lens":
        reading.gaze = "The eyes look toward the camera."
    return True
