"""Corroborated visibility and eye posture in a partially covered portrait."""

import re
from typing import Literal

from .scanner_evidence_map import Element
from .scanner_scene_map import SceneModel, VisualText


UNDER_HAND = '''Inspect the face and the visible hand in the supplied photograph. Follow the lower contour of the hand. Decide what visible surface continues just under and beside that contour, separately from the top of the hood. A hand that masks the lips does not prove a separate face covering. Report a face covering only if cloth can be seen over the lower face immediately beside or below the hand, with an edge distinguishable from the hand or hood. Also read the eyelids and pupil placement from their visible outlines. Do not infer gaze from a tilted head. Use frame directions as seen in the supplied image. Return a JSON object with the keys lower_cover, coverage, lower_cue, lids, gaze, and eye_cue. Use lower_cover black_cloth, other_cloth, skin, hard_part, or null. Use coverage mouth_and_chin, mouth_only, chin_only, or null for the visible fabric boundary. Give lower_cue as a short description of the material extending from beside or below the hand. Use lids narrow, open, closed, opaque, or null, choosing narrow only where both eye openings appear narrow but still show pupils. Use gaze lens, frame_left, frame_right, up, down, or null. Give eye_cue as the pupil's relation to the visible eye opening, or null if unreadable.'''
UNDER_HAND_QUERY = 'What surface remains visible immediately below the hand, and how much of each eye can you read?'


_HAND_OVER_FACE = re.compile(r"\bhand\b[^.!?]*\b(?:covers?|covering|hides?|hiding|obscur\w*)\b[^.!?]*\b(?:mouth|nose|lower face)\b", re.I)
_COVERING = re.compile(r"\b(?:face cover\w*|face mask|balaclava|mouth cover\w*)\b", re.I)
_FABRIC = re.compile(r"\b(?:cloth|fabric|textile)\b", re.I)
_CENTERED = re.compile(r"\b(?:cent(?:er|re)\w*|straight ahead|straight at)\b", re.I)


class UnderHandView(SceneModel):
    lower_cover: Literal["black_cloth", "other_cloth", "skin", "hard_part"] | None = None
    coverage: Literal["mouth_and_chin", "mouth_only", "chin_only"] | None = None
    lower_cue: VisualText | None = None
    lids: Literal["narrow", "open", "closed", "opaque"] | None = None
    gaze: Literal["lens", "frame_left", "frame_right", "up", "down"] | None = None
    eye_cue: VisualText | None = None

    def sees_black_cloth(self):
        return (self.lower_cover == "black_cloth" and self.coverage is not None
                and bool(_FABRIC.search(self.lower_cue or "")))

    def sees_lens(self):
        return self.lids == "narrow" and self.gaze == "lens" and bool(_CENTERED.search(self.eye_cue or ""))


def face_crossed_by_hand(scene):
    return bool(_HAND_OVER_FACE.search(scene.pose or "") and any(item.kind == "gesture" for item in scene.elements))


def preserve_under_hand(scene, direct: UnderHandView, mirror: UnderHandView):
    if not face_crossed_by_hand(scene):
        return []
    changes = []
    if (direct.sees_black_cloth() and mirror.sees_black_cloth() and direct.coverage == mirror.coverage
            and not any(item.id == "face_cloth_under_hand" or _COVERING.search(item.appearance) for item in scene.elements)):
        area = {"mouth_and_chin": "the mouth and chin", "mouth_only": "the mouth", "chin_only": "the chin"}[direct.coverage]
        scene.elements.append(Element(
            id="face_cloth_under_hand", kind="garment", appearance=f"Black fabric covers {area} beneath the raised hand.",
            material=None,
        ))
        changes.append("face_cloth_under_hand")
    portrait = scene.portrait
    if (portrait and all(eye and eye.pupil_visible for eye in (portrait.left_eye, portrait.right_eye))
            and direct.lids == mirror.lids == "narrow"):
        portrait.left_eye.state = portrait.right_eye.state = "narrow"
        changes.append("narrow_lids")
        if direct.sees_lens() and mirror.sees_lens():
            portrait.gaze = "The eyes look toward the camera."
            changes.append("lens_gaze")
    return changes
