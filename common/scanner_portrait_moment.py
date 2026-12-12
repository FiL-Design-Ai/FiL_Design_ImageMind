"""Preserve the visible relationships that make a portrait read as one exposure."""

import re
from typing import Literal

import numpy as np
from pydantic import Field, field_validator

from .scanner_luminous_grid import dense_cyan_pitch
from .scanner_scene_map import DetailID, SceneModel, VisualText


MOMENT_QUERY = """
The first image is a crop of the face. The second image is the original frame. Report these optional fields inside
"moment", in addition to visible_skin. Use the original frame for all side names and for all claims beyond the face.
{"mark":null,"grip":null,"light":null,"body_upright":null}
body_upright is true only when the visible torso reads upright in the original frame, even if the head is bowed.
It is false for a diagonal or reclining body and null if the torso's orientation is unclear.
mark is {"side":"left or right","color":"red, brown, black, purple, blue, green or white","tone":"deep, bright or null",
"ends_at":"cheek, jaw, neck or shoulder","sheen":"matte, slight or null"}. Fill it only when a distinct narrow line
starts at a visible eyelid, then keeps going across the cheek. Trace it through the jaw and neck on the full frame
if it keeps going. Ordinary eyeliner, hair shadows and isolated neck markings do not count. Do not guess its material.
grip is {"frame_side":"left or right","thumb_and_curled_fingers":true,"taut_edge":true,"deep_folds":true,
"near_collarbone":false,"thumb_pressing_into_fold":false,"folds_descend_across_chest":false,
"forearm_rises_inward":false,"back_of_hand_visible":false}. Fill it
only if one hand pulls a garment away from the torso. Trace the grip and the folds that begin there. Use false for
the individual signs that are not visible. Pulling on cloth leaves different folds than a hand resting on cloth.
Check whether the gathered contact stays beside the collarbone or is pulled well away from it. Follow the edge from
the contact to see if it slopes down across the chest. A visibly bent thumb pressing into the cloth is distinct from
a raised thumb beside the fingers.
Trace the forearm independently from the fingers. forearm_rises_inward is true only if it rises diagonally from the
lower outside of the frame toward the grip by the chest. back_of_hand_visible is true if the camera sees the knuckles
and back of the hand. Use false when the forearm is out of frame or only fingertips can be seen.
light is {"accent":"one sentence identifying the visible emitter and the adjacent surfaces its light actually reaches",
"dim_face":true,"deep_folds":true,"face_shadow":[],"face_highlight":[],"faint_cool_hand_bounce":false}.
Use it only when a bright local emitter lights a surface close to it, and the face
is significantly dimmer and softly shaded. Describe the lit surface and extent of the spill, independent of hair color.
If the emitter lights the face strongly or the face is evenly bright, leave light null. Use deep_folds only when there
are visibly very dark recesses in the folds of a garment near the bright area. In face_shadow list only distinct
soft shadow boundaries at upper_face, side_of_nose or under_chin. Inspect the first image closely and preserve
the tonal transition between the shaded eye area and any small bright planes. In face_highlight list only localized
highlights at nose_bridge or lips. Use an empty list when no such difference is visible. Set faint_cool_hand_bounce
only if cool reflected light touches the underside or fingertips at the fabric edge and the rest of the hand stays darker.
Return only JSON.
"""

GRIP_ANGLE_QUERY = """The first image enlarges the clothing grip and the visible forearm. The second image is the
original frame. Trace the visible forearm upward toward the gathered cloth. Use viewer directions from the original.
Return a JSON object with frame_side (left or right), forearm_rises_inward, back_of_hand_visible and near_collarbone.
Each of the last three fields is boolean. Does the forearm enter lower on the outside and run diagonally inward toward
the chest? Is the camera seeing the knuckles and the back of the hand? Is the cloth contact close to the collarbone?
Use false for hidden or uncertain details. Return the visual evidence only through those fields."""


class EyelidMark(SceneModel):
    side: Literal["left", "right"]
    color: Literal["red", "brown", "black", "purple", "blue", "green", "white"]
    tone: Literal["deep", "bright"] | None = None
    ends_at: Literal["cheek", "jaw", "neck", "shoulder"]
    sheen: Literal["matte", "slight"] | None = None

    def description(self):
        color = " ".join(filter(None, (self.tone, self.color)))
        route = {
            "cheek": "down the cheek", "jaw": "down the cheek to the jaw",
            "neck": "down the cheek and across the neck", "shoulder": "down the cheek and across the neck to the shoulder",
        }[self.ends_at]
        return f"A narrow {color} mark starts at the frame-{self.side} eyelid and continues {route}."


class PullingGrip(SceneModel):
    frame_side: Literal["left", "right"]
    thumb_and_curled_fingers: bool = False
    taut_edge: bool = False
    deep_folds: bool = False
    near_collarbone: bool = Field(default=False, exclude_if=lambda value: not value)
    thumb_pressing_into_fold: bool = Field(default=False, exclude_if=lambda value: not value)
    folds_descend_across_chest: bool = Field(default=False, exclude_if=lambda value: not value)
    forearm_rises_inward: bool = Field(default=False, exclude_if=lambda value: not value)
    back_of_hand_visible: bool = Field(default=False, exclude_if=lambda value: not value)


class GripAngle(SceneModel):
    frame_side: Literal["left", "right"]
    forearm_rises_inward: bool = False
    back_of_hand_visible: bool = False
    near_collarbone: bool = False

    def corroborate(self, grip):
        if self.frame_side != grip.frame_side:
            return grip
        return grip.model_copy(update={
            key: True for key in ("forearm_rises_inward", "back_of_hand_visible", "near_collarbone")
            if getattr(self, key)
        })


class LocalizedLight(SceneModel):
    accent: VisualText
    dim_face: Literal[True]
    deep_folds: bool = False
    face_shadow: list[Literal["upper_face", "side_of_nose", "under_chin"]] = Field(default_factory=list, exclude_if=lambda value: not value)
    face_highlight: list[Literal["nose_bridge", "lips"]] = Field(default_factory=list, exclude_if=lambda value: not value)
    faint_cool_hand_bounce: bool = Field(default=False, exclude_if=lambda value: not value)

    @field_validator("face_shadow", "face_highlight", mode="wrap")
    @classmethod
    def keep_valid_landmarks(cls, value, validate):
        try:
            return list(dict.fromkeys(validate(value)))
        except ValueError:
            return []


class PortraitMoment(SceneModel):
    mark: EyelidMark | None = None
    grip: PullingGrip | None = None
    light: LocalizedLight | None = None
    body_upright: bool | None = None
    cobalt_underlayer: DetailID | None = None

    @field_validator("mark", "grip", "light", "body_upright", mode="wrap")
    @classmethod
    def keep_valid_observations(cls, value, validate):
        try:
            return validate(value)
        except ValueError:
            return None


_PULL = re.compile(r"\b(?:pull\w*|lift\w*|tug\w*)\b[^.!?]*\b(?:neckline|cloth|fabric|shirt|top|garment|collar)\b", re.I)
_GRIPPING_CLOTH = re.compile(r"\b(?:grip\w*|pinch\w*|hold\w*)\b[^.!?]*\b(?:neckline|cloth|fabric|shirt|garment|collar)\b", re.I)
_HAND = re.compile(r"\b(?:hands?|fingers?|thumbs?|fingertips?|wrists?)\b", re.I)
_MARK = re.compile(r"\b(?:mark\w*|streak\w*|lines?|branches|vein\w*)\b", re.I)
_FACE_MARK = re.compile(r"\b(?:eyelids?|eyes?|lash(?:es)?|cheeks?)\b", re.I)
_ACCENT = re.compile(r"\b(?:illuminat\w*|light\w*|glow\w*|spill\w*|reflect\w*)\b", re.I)
_EMITTER = re.compile(r"\b(?:luminous|glow\w*|emit\w*|lamps?|lit tubes?|lights?|leds?|light source)\b", re.I)
_FOLDS = re.compile(r"\b(?:folds?|crease\w*|bunch\w*|gather\w*)\b", re.I)
_SMOOTH = re.compile(r"\bsmooth,?\s+(?=(?:even|matte|satin|skin)\b)", re.I)
_SKIN_DETAIL = re.compile(r"\b(?:pores?|peach fuzz|fine lines?|freckles?|wrinkles?|mottling)\b", re.I)
_PATTERN = re.compile(r"\b(?:grid|mesh|lattice|pattern)\b", re.I)
_COVERED_TOP = re.compile(r"\b(?:obscur\w*|cover\w*|hid\w*)\b[^.!?]*\bupper (?:edge|portion|part)\b", re.I)
_NEAR_COLLARBONE = re.compile(r"\b(?:at|by|beside|near|close to) (?:the |her |his |their )?collarbone\b", re.I)
_COLOR_WORDS = {
    "red": r"red|crimson|scarlet|burgundy|maroon|vermilion",
    "blue": r"blue|cyan|cobalt|azure",
    "purple": r"purple|violet|plum",
}


def measured_cobalt_underlayer(reading, rgb):
    candidates = [surface.id for surface in reading.surfaces
                  if _PATTERN.search(surface.appearance) and _EMITTER.search(surface.appearance)
                  and re.search(r"\b(?:cyan|blue)\b", surface.appearance, re.I)
                  and re.search(r"\b(?:torso|chest)\b", f"{surface.cue} {surface.appearance}", re.I)]
    if len(candidates) != 1 or not dense_cyan_pitch(rgb):
        return None
    height, width = rgb.shape[:2]
    # Compare the same visible band that carries the measured repeated cyan lines.
    band = rgb[int(.72 * height):int(.86 * height), int(.30 * width):int(.70 * width)].astype(np.int16)
    return candidates[0] if np.mean(band[:, :, 2] - band[:, :, 0] > 70) > .75 else None


def reconcile_red_mark_side(moment, crop):
    """Use a strong vertical color trace to resolve ambiguous anatomical direction."""
    if not moment.mark or moment.mark.color != "red":
        return moment
    height, width = crop.shape[:2]
    region = crop[round(.35 * height):round(.8 * height)].astype(np.int16)
    red, green, blue = region.transpose(2, 0, 1)
    saturated = (red - green > 44) & (red - blue > 34) & (2 * green < red + 30)
    windows = (slice(round(.13 * width), round(.45 * width)), slice(round(.55 * width), round(.87 * width)))
    sides = [saturated[:, window] for window in windows]
    rows = [np.count_nonzero(np.any(side, axis=1)) for side in sides]
    areas = [np.count_nonzero(side) for side in sides]
    side = int(rows[1] > rows[0])
    if rows[side] < .16 * height or rows[side] < 3 * rows[1 - side] or areas[side] < 3 * areas[1 - side]:
        return moment
    window = windows[side]
    nearby_skin = ((red > green + 15) & (green > blue + 10) & (green >= 100) & ~saturated)[:, window]
    luma = (.213 * red + .715 * green + .072 * blue)[:, window]
    mark = {"side": ("left", "right")[side]}
    if nearby_skin.sum() >= areas[side] and np.median(luma[sides[side]]) < .75 * np.median(luma[nearby_skin]):
        mark["tone"] = "deep"
    return moment.model_copy(update={"mark": moment.mark.model_copy(update=mark)})


def _without_hand_sentences(line):
    return " ".join(sentence for sentence in re.split(r"(?<=[.!?])\s+", line) if not _HAND.search(sentence))


def _grip_description(grip, edge, contact):
    near_collarbone = grip.near_collarbone or _NEAR_COLLARBONE.search(contact)
    if near_collarbone and grip.forearm_rises_inward:
        action = (f"A bent forearm rises diagonally inward from the lower {grip.frame_side} of the frame "
                  "to a tight grasp near the collarbone.")
        if grip.back_of_hand_visible:
            action += " The back of the hand faces the camera."
        action += f" The curled fingers pull a small fold of the {edge} away from the chest."
        if grip.deep_folds:
            action += " Deep shadows show where the taut fabric folds and bunches at the hand."
        return action
    if near_collarbone:
        action = f"At frame-{grip.frame_side}, the curled fingers gather a small fold of the {edge} close to the collarbone."
        if grip.thumb_pressing_into_fold:
            action += " The bent thumb presses into the same fold."
    else:
        action = f"At frame-{grip.frame_side}, the thumb and curled fingers pinch the {edge}."
    action += (" The cloth pulls taut diagonally down across the upper chest." if grip.folds_descend_across_chest
               else " The fabric pulls taut from the grip.")
    if grip.deep_folds:
        action += " Deep shadows sit between the folds bunched at the hand."
    return action


def _joined_landmarks(landmarks, names):
    items = [label for key, label in names.items() if key in landmarks]
    return " and ".join(filter(None, (", ".join(items[:-1]), items[-1])))


def _ambient_falloff(light, held_edge):
    falloff = "The rest of the subject is lit by dim ambient light, with the face and hair in soft, natural shadow."
    if light.face_shadow:
        falloff = "The rest of the subject is lit by dim ambient light that leaves the face and hair in soft, natural shadows."
        shaded = _joined_landmarks(light.face_shadow, {
            "upper_face": "across the eyelids", "side_of_nose": "along one side of the nose", "under_chin": "beneath the chin",
        })
        falloff += f" Deep, soft shadow falls {shaded}."
        if light.face_highlight:
            lit = _joined_landmarks(light.face_highlight, {"nose_bridge": "the nose bridge", "lips": "the lips"})
            falloff += f" Faint highlights touch {lit}."
    if held_edge and light.faint_cool_hand_bounce:
        falloff += " A faint cool reflection touches the underside of the gripping fingers and fades into the shadow on the hand."
    return falloff


def apply_portrait_moment(blocks, moment, skin, *, stylized, incompatible, composition=None):
    fields = {part["field"]: part for block in blocks for part in block}
    if moment is None and not (stylized and skin):
        return False
    changed = False
    opening = blocks[0]
    if stylized and skin and {"nose", "cheeks"} <= set(skin.areas) and not _SKIN_DETAIL.search(skin.appearance):
        item = fields.get("photographic.skin")
        surface = ("Unretouched skin in the photograph. Fine irregular pores are distinct beside the nose and grow finer "
                   "across the matte cheeks. Subtle uneven skin tone and fine peach fuzz show where soft light skims the skin.")
        if item and item in opening:
            opening.remove(item)
            opening.append({"field": "photographic.skin", "text": surface})
            changed = True
        for key in ("portrait.nose", "elements.skin.appearance", "elements.skin.surface"):
            if key in fields:
                original = fields[key]["text"]
                line = re.sub(r"\bis rendered with\b", "has", original, flags=re.I)
                fields[key]["text"] = _SMOOTH.sub("", line)
    if not moment:
        return changed

    if moment.cobalt_underlayer and (patterned := fields.get(f"elements.{moment.cobalt_underlayer}.appearance")):
        if not re.search(r"\bopaque\b", patterned["text"], re.I):
            patterned["text"] = ("A dense electric-blue grid wraps the opaque cobalt surface beneath the shirt. "
                                  "A narrow halo follows each fine white-blue line.")
            changed = True

    if mark := moment.mark:
        color_words = re.compile(rf"\b(?:{_COLOR_WORDS.get(mark.color, mark.color)})\b", re.I)
        matching = [part for key, part in fields.items() if key.endswith(".appearance") and _MARK.search(part["text"])
                    and color_words.search(part["text"])]
        # A local read can restore where a known mark starts. Preserve unrelated marks.
        if len(matching) == 1:
            line = matching[0]["text"]
            if mark.color == "red" and re.search(r"\b(?:burgundy|maroon|(?:deep|dark) (?:red|crimson))\b", line, re.I):
                mark = mark.model_copy(update={"tone": "deep"})
            if mark.ends_at in {"neck", "shoulder"} and re.search(r"\b(?:neck|shoulders?)\b", line, re.I):
                color = " ".join(filter(None, (mark.tone, mark.color)))
                location = "the neck and shoulder" if re.search(r"\bshoulders?\b", line, re.I) else "the neck"
                shape = "branching " if re.search(r"\b(?:branch\w*|jagged|irregular)\b", line, re.I) else ""
                matching[0]["text"] = f"Thin {color} {shape}lines cross {location}."
                if mark.sheen == "slight":
                    matching[0]["text"] += " The lines catch a slight sheen along their edges."
            if eyelids := fields.get("portrait.eye_visibility"):
                eyelids["text"] = " ".join(sentence for sentence in re.split(r"(?<=[.!?])\s+", eyelids["text"])
                                           if not (_MARK.search(sentence) and _FACE_MARK.search(sentence)))
            for block in blocks:
                block[:] = [part for part in block if not (part["field"].startswith("review.detail_")
                            and _FACE_MARK.search(part["text"]) and _MARK.search(part["text"])
                            and color_words.search(part["text"]))]
            anchor = next((i for i, part in enumerate(opening) if part["field"] == "photographic.skin"), len(opening))
            opening.insert(anchor, {"field": "portrait.mark_path", "text": mark.description()})
            changed = True

    pose, grip = fields.get("pose") or fields.get("pose.body_posture"), moment.grip
    held_edge = False
    bounded_pattern = None
    if (pose and grip and grip.thumb_and_curled_fingers and grip.taut_edge
            and (_PULL.search(pose["text"]) or _GRIPPING_CLOTH.search(pose["text"]))
            and not re.search(r"\b(?:both hands|other hand|second hand)\b", pose["text"], re.I)):
        # A body-posture field can carry the pull when there is no separate action field.
        edge = "neckline" if re.search(r"\bneckline\b", pose["text"], re.I) else "edge of the garment"
        action = _grip_description(grip, edge, fields.get("portrait.contact", {}).get("text", ""))
        if pose["field"] == "pose":
            pose["text"] += " " + action
        else:
            pose["text"] = re.sub(r"\s+as the hand pulls[^.!?]+", "", pose["text"], flags=re.I)
            anchor = opening.index(fields["occlusions"]) if "occlusions" in fields else opening.index(pose) + 1
            opening.insert(anchor, {"field": "pose", "text": action})
        hand_fields = {"portrait.gesture", "portrait.contact", "portrait.hand_path", "portrait.overlap"}
        for block in blocks:
            for part in block:
                if part["field"] in hand_fields:
                    part["text"] = _without_hand_sentences(part["text"])
            block[:] = [part for part in block if part["text"]]
        held_edge = True
        changed = True

    if moment.body_upright and (body := fields.get("pose.body_posture")):
        crop = fields.get("crop")
        if crop and re.search(r"\bsubject is centered\b", composition or "", re.I):
            crop["text"] = re.sub(r"^A close-up portrait(?: shot)?\b", "A centered close-up portrait", crop["text"], flags=re.I)
            crop["text"] = re.sub(r", captured from\b", " and seen from", crop["text"], flags=re.I)
        # Separate the upright torso from head pitch. Preserve the observed shoulder and turn.
        match = re.match(r"The torso is angled (?P<direction>[^.!?]+)", body["text"], re.I)
        subject = fields.get("frame+subject", {}).get("text", "")
        possessive = "Her" if re.search(r"\bwoman\b", subject, re.I) else "His" if re.search(r"\bman\b", subject, re.I) else "The subject's"
        if match:
            body["text"] = f"{possessive} torso stays upright and angles " + body["text"][match.start("direction"):]
        else:
            body["text"] = f"{possessive} torso stays upright in the frame. " + body["text"]
        turn, tilt = fields.get("portrait.head_turn"), fields.get("portrait.head_tilt")
        if (turn and tilt and turn["text"].rstrip(". ").lower() in {"straight", "forward"}
                and tilt["text"].rstrip(". ").lower() == "downward"):
            body["text"] = body["text"].rstrip(". ") + f" and {possessive.lower()} head bowed forward."
            opening.remove(turn)
            opening.remove(tilt)
        changed = True

    if (lighting := fields.get("lighting")) and (light := moment.light) and not incompatible(light.accent):
        # The local accent must agree with the already described emitter and receiving surface.
        token = r"\b(?:grid|mesh|lattice|pattern|panel|strips?|tubes?|lamps?|lanterns?|flames?|screen|window|neon|leds?)\b"
        existing = " ".join(part["text"] for part in fields.values())
        known = {word.rstrip("s") for word in re.findall(token, existing.lower())}
        named = {word.rstrip("s") for word in re.findall(token, light.accent.lower())}
        if known & named and _ACCENT.search(light.accent) and _EMITTER.search(existing):
            accent = light.accent.rstrip(".!?")
            if moment.cobalt_underlayer or re.search(r"\bopaque\b", existing, re.I):
                accent = re.sub(r"\s+and (?:the )?(?:surrounding |nearby )?skin(?: of the [\w-]+(?: and [\w-]+)?)?$", "", accent, flags=re.I)
            overlap = fields.get("occlusions")
            if (held_edge and overlap and _COVERED_TOP.search(overlap["text"]) and _PATTERN.search(overlap["text"])
                    and re.search(r"\btorso\b", accent, re.I) and re.search(r"\b(?:underside|inner folds?)\b", accent, re.I)
                    and (pattern := _PATTERN.search(accent)) and any(
                        key.endswith(".appearance") and _PATTERN.search(part["text"])
                        and re.search(r"\bopaque\b[^.!?]*\bbeneath\b", part["text"], re.I)
                        for key, part in fields.items())):
                garment = "shirt" if re.search(r"\b(?:shirt|tank top)\b", overlap["text"], re.I) else "garment"
                overlap["text"] += f" The patterned surface is visible only below the lifted edge of the {garment}."
                accent = f"The torso {pattern[0].lower()} illuminates the underside and inner folds of the lifted fabric"
                bounded_pattern = pattern[0].lower()
            if bounded_pattern and light.faint_cool_hand_bounce:
                lighting["text"] = (f"The light is high-contrast and localized, emanating from the torso {bounded_pattern} "
                                    "and reflecting softly onto the inner fabric and the nearest edge of the gripping hand. "
                                    f"{_ambient_falloff(light, False)}")
            else:
                lighting["text"] = f"The light is high-contrast and localized. {accent}. {_ambient_falloff(light, held_edge)}"
            if light.deep_folds and not (grip and grip.deep_folds) and _FOLDS.search(existing):
                lighting["text"] += " The recessed fabric folds remain dark."
            for block in blocks:
                block[:] = [part for part in block if part["field"] != "photographic.light_response"]
            changed = True
    return changed
