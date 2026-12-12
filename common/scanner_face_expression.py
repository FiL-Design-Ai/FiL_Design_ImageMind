"""Read visible facial posture independently from makeup and hardware."""

import re
from typing import Literal

from pydantic import Field, field_validator, model_validator

from .scanner_scene_map import SceneModel, VisualText


FACE_EXPRESSION = """Inspect the visible head in the first image. If a second image is supplied, it is the eye band from the same head and enlarges the actual eyelid margins. Use it to judge the visible aperture independently from hair and makeup. Record where the pupils point, brow posture and the lip seam at this instant. Use frame-left and frame-right as seen by the viewer. Head angle and pupil direction are independent: a raised chin does not mean the eyes look upward. Compare the pupil to the available sclera on both sides. Do not infer a gaze behind opaque lenses, shut lids or hair that hides an eye. Heavy eyeliner is not the lid margin. Return exactly one JSON object with these keys and no prose:
{"left_lid":"half_lidded","right_lid":"narrowed","iris_color":"visible color and ring pattern only","gaze":"lens","brows":"lowered","lips":"slightly_parted","sharper_eye":null}
Use null for uncertain fields. Each lid is open, wide, half_lidded, narrowed, closed, opaque or hidden. A visible pupil does not automatically mean open. Use half_lidded when the upper lid cuts through a substantial part of the iris, narrowed when even less of the iris is visible between the lids, and open when most of the iris is visible. Use wide only for a distinctly stretched opening. iris_color is the pigment, including a distinct small fleck or ring if present. A white catchlight is a reflection, not an iris color or an emitter. gaze is lens, above_lens, below_lens, frame_left, or frame_right. brows is raised, lowered, drawn_together, or relaxed; use null if fringe or makeup obscures the brow. lips is slightly_parted, relaxed_closed, or pressed_closed; use null when covered. Use slightly_parted only when a clear gap exposes the inside of the mouth. A thin dark seam alone means the lips meet. For sharper_eye choose left or right only if iris detail or individual lashes are visibly sharper on that side. Use null when definition is similar or one eye is closed, obscured or unavailable. Opening, liner and brightness alone do not establish optical sharpness. Skip inferred feelings, hair, lighting, composition, jewelry, and expression hidden by objects."""

Opening = Literal["open", "wide", "half_lidded", "narrowed", "closed", "opaque", "hidden"]
SINGLE_EYE_EXPRESSION_READ = """Image 1 is the full reference. Image 2, if present, enlarges the
same face. Describe the actual facial posture and visible makeup in the depicted instant.
The border crops the face. Read only the visible side, without completing the hidden side.
Return a JSON object with lid, iris, gaze, eye_makeup, lip_line, mouth and lip_finish. Use null for any
unclear field. Lid is open, half_lidded, narrowed, or closed. Follow the true upper and lower lid
edges. A low upper lid over the iris can be half-lidded without the cheeks or brows tightening.
Keep the direction of the lashes and eyeliner out of the lid classification. Iris is a short
phrase giving visible color. Gaze is a short sentence giving the actual pupil direction only
when clear, independently of the face's direction.
Eye_makeup is a short sentence giving visible color, shape and placement, especially the length
and angle of a wing if one exists. Lip_line is a short sentence describing how the visible mouth
corner lifts, lowers or stays level and how the lip curves above any visible teeth. A lifted
corner and curved lip can form a smile even when the jaw is only slightly open. Report the lip
line separately from the opening, including in an asymmetric or partly cropped smile.
Mouth describes how far the jaw is open, which rows of teeth show and whether a distinctive
tooth projects beyond the adjacent row. Compare upper and lower teeth before choosing the
opening. Avoid generic labels about mood or attractiveness and do not infer laughter from
teeth alone. Lip_finish is a short sentence about visible color and gloss."""

SINGLE_EYE_FACE_LIGHT_READ = """Image 1 is the full reference. Image 2, if present, enlarges the same face.
Return a JSON object with lit_area, shadow_area and transition, each a short sentence or null.
Compare the forehead, nose, cheeks and underside of the jaw. Describe which planes actually
carry the strongest light and its color, and where the surrounding shadow begins, including its
visible hue. Note whether the division fades gradually or has a defined edge. Limit each cue to a
visible receiving surface. Colored lighting on skin is not skin pigment. Do not invent a light
source, color, reflection, or shadow where the reference is inconclusive."""


class SingleEyeFaceLight(SceneModel):
    lit_area: VisualText | None = None
    shadow_area: VisualText | None = None
    transition: VisualText | None = None


class SingleEyeExpression(SceneModel):
    lid: Literal["open", "half_lidded", "narrowed", "closed"] | None = None
    iris: VisualText | None = None
    gaze: VisualText | None = None
    eye_makeup: VisualText | None = None
    lip_line: VisualText | None = None
    mouth: VisualText | None = None
    lip_finish: VisualText | None = None
    # Accept Scene Maps saved by the earlier combined expression and lighting reader.
    moment: VisualText | None = Field(default=None, exclude_if=lambda value: value is None)
    face_light: SingleEyeFaceLight | None = Field(default=None, exclude_if=lambda value: value is None)


EYE_STREAK = """Look at the cropped face. Check whether a narrow red streak clearly starts at a closed eyelid and continues onto the cheek. Distinguish such a continuous streak from colored light, eye makeup, and a red line elsewhere on the face. Use the viewer's frame-left and frame-right. Record null if the starting point or side cannot be determined. Do not infer the origin or composition of the red material. Return JSON only."""
EYE_STREAK_QUERY = """Return the keys side and cue. side is left, right, both, or null. cue briefly describes the visible connection between the closed eyelid and the streak, or null."""
_STREAK_CUE = re.compile(r"\b(?:eyelids?|lash(?:es)?|lash line)\b[^.!?]*\bcheek\b", re.I)
_RED_TRAILS = re.compile(r"\bred\b[^.!?]*\b(?:streaks?|tracks?|tear\w*|lines?|markings?)\b", re.I)


class EyeStreakView(SceneModel):
    side: Literal["left", "right", "both"] | None
    cue: VisualText | None = None


def has_closed_eye_streak_cue(eyes, surfaces) -> bool:
    return bool(len(eyes) == 2 and all(eye.state == "closed" for eye in eyes.values())
                and any(_RED_TRAILS.search(surface.appearance) for surface in surfaces))


def agree_eye_streak(direct: EyeStreakView, reflected: EyeStreakView) -> Literal["left", "right"] | None:
    if direct.side not in ("left", "right"):
        return None
    opposite = "right" if direct.side == "left" else "left"
    if reflected.side == opposite and all(_STREAK_CUE.search(read.cue or "") for read in (direct, reflected)):
        return direct.side
    return None


class FaceExpression(SceneModel):
    left_lid: Opening | None = None
    right_lid: Opening | None = None
    iris_color: VisualText | None = None
    gaze: Literal["lens", "above_lens", "below_lens", "frame_left", "frame_right"] | None = None
    brows: Literal["raised", "lowered", "drawn_together", "relaxed"] | None = None
    lips: Literal["slightly_parted", "relaxed_closed", "pressed_closed"] | None = None
    sharper_eye: Literal["left", "right"] | None = Field(default=None, exclude=True)

    @field_validator("sharper_eye", mode="before")
    @classmethod
    def visible_sharper_side(cls, value):
        return value if value in ("left", "right") else None

    @model_validator(mode="before")
    @classmethod
    def unpack_single_reading(cls, value):
        return value[0] if isinstance(value, list) and len(value) == 1 else value


VISIBLE_LIDS = frozenset({"open", "wide", "half_lidded", "narrowed"})
_LID_DESCRIPTIONS = {
    "open": "open", "wide": "wide open", "half_lidded": "half-lidded", "narrowed": "narrowed",
    "closed": "closed", "opaque": "behind an opaque covering", "hidden": "out of sight",
}
_GAZE_DESCRIPTIONS = {
    "lens": "The eyes look toward the camera.",
    "above_lens": "The eyes look above the camera.",
    "below_lens": "The eyes look below the camera.",
    "frame_left": "The eyes look toward frame-left.",
    "frame_right": "The eyes look toward frame-right.",
}
_BROW_DESCRIPTIONS = {
    "raised": "The eyebrows lift.", "lowered": "The eyebrows sit low over the eyes.",
    "drawn_together": "The inner brows draw toward one another.", "relaxed": "The brows rest in a relaxed line.",
}
_LIP_DESCRIPTIONS = {
    "slightly_parted": "The lips are slightly parted.", "relaxed_closed": "The lips rest lightly together.",
    "pressed_closed": "The lips are pressed closed.",
}


def visible_expression(expression: FaceExpression, eyes, *, mouth_covered=False):
    """Keep the crop from opening a previously observed closed or opaque eye."""
    fields = expression.model_dump()
    for side, eye in eyes.items():
        state = {"closed": "closed", "covered": "opaque", "hidden": "hidden"}.get(eye.state)
        if state:
            fields[f"{side}_lid"] = state
    if not any(fields[f"{side}_lid"] in VISIBLE_LIDS for side in ("left", "right")):
        fields.update(gaze=None, iris_color=None)
    if mouth_covered:
        fields["lips"] = None
    return FaceExpression.model_validate(fields)


def observed_gaze(text: str | None):
    value = (text or "").casefold()
    for direction, pattern in (
        ("above_lens", r"\b(?:upward|upwards|above the (?:camera|lens))\b"),
        ("below_lens", r"\b(?:downward|downwards|below the (?:camera|lens))\b"),
        ("frame_left", r"\bframe-left\b"), ("frame_right", r"\bframe-right\b"),
        ("lens", r"\b(?:forward|straight ahead|camera|lens|viewer)\b"),
    ):
        if re.search(pattern, value):
            return direction
    return None


def expression_fields(expression: FaceExpression, prior_colors: dict[str, str]):
    lids = {side: getattr(expression, f"{side}_lid") for side in ("left", "right")}
    visible = [side for side, value in lids.items() if value in VISIBLE_LIDS]
    if lids["left"] and lids["left"] == lids["right"]:
        opening = f"Both eyes are {_LID_DESCRIPTIONS[lids['left']]}"
    else:
        opening = ". ".join(f"The frame-{side} eye is {_LID_DESCRIPTIONS[state]}" for side, state in lids.items() if state)
    colors = {side: prior_colors[side].rstrip(".!?") for side in visible if side in prior_colors}
    if visible and len(set(colors.values())) <= 1:
        color = expression.iris_color or next(iter(colors.values()), None)
        if color:
            shared = "The visible irises are" if len(visible) > 1 else f"The frame-{visible[0]} iris is"
            opening = f"{opening}. {shared} {color.rstrip('.!?')}"
    elif colors:
        opening += ". " + ". ".join(f"The frame-{side} iris is {color}" for side, color in colors.items())
    return {
        "eye_visibility": opening or None,
        "gaze": _GAZE_DESCRIPTIONS.get(expression.gaze) if visible else None,
        "brows": _BROW_DESCRIPTIONS.get(expression.brows),
        "lip_posture": _LIP_DESCRIPTIONS.get(expression.lips),
    }


def head_clauses(turn: str | None, tilt: str | None) -> tuple[str | None, str | None]:
    direction = (turn or "").casefold().rstrip(".!?")
    if direction in {"forward", "facing forward", "front-facing", "front facing"}:
        turn = "The head faces forward."
    elif re.fullmatch(r"(?:slightly )?(?:turned )?(?:to|toward) frame-(?:left|right)", direction):
        turn = "The head is " + (direction if "turned" in direction else "turned " + direction) + "."
    angle = (tilt or "").casefold().rstrip(".!?")
    if re.fullmatch(r"(?:slight )?upward(?: tilt)?|tilted(?: slightly)? upward", angle):
        tilt = "The chin is lifted slightly." if "slight" in angle else "The chin is lifted."
    elif re.fullmatch(r"(?:slight )?downward(?: tilt)?|tilted(?: slightly)? downward", angle):
        tilt = "The chin is lowered slightly." if "slight" in angle else "The chin is lowered."
    return turn, tilt
