"""Verify the face's apparent viewpoint independently from head tilt."""

import re
from typing import Literal

from pydantic import AliasChoices, ConfigDict, Field

from .scanner_scene_map import SceneModel, VisualText, parse_scene_json, unpack_model_json


VIEWPOINT_READ = (
    "Read the attached pixels as photographic geometry. Keep visible evidence separate from interpretation. "
    "Use the viewer's frame-relative sides. Answer JSON only with a category value and the visible cue. "
    "Add coordinates only for the eye midpoint question. Use null when the feature cannot be traced."
)
VIEWPOINT_QUERY = (
    "Is the face seen from below, approximately at eye level, from above, or unclear? "
    "Look at the visible surfaces of the nose, jaw and lips. Independently say whether there is an "
    "upward chin tilt. Give a literal cue for both decisions when discernible."
)
FaceViewpoint = Literal["from below", "from above"]


class FaceViewRead(SceneModel):
    model_config = ConfigDict(extra="ignore", strict=True)

    face_angle: Literal["from below", "approximately at eye level", "from above"] | None = None
    cue: VisualText | None = Field(default=None, validation_alias=AliasChoices("cue", "cue_face_angle", "visible_cue"))


_FACE_CUE = re.compile(r"\b(?:nose|nostrils?|cheeks?|jaw(?:line)?|chin|forehead|lips?)\b", re.I)
_VIEW_SENTENCES = {
    "from below": "The face is seen from a slightly low viewpoint.",
    "from above": "The face is seen from a slightly high viewpoint.",
}
_NAMED_VIEWPOINT = re.compile(
    r"\b(?:low|high)[ -](?:angle|viewpoint)\b|"
    r"\b(?:seen|viewed|photographed|looking) from (?:slightly )?(?:above|below)\b|\bat eye level\b", re.I,
)


def supported_viewpoint(reading: FaceViewRead) -> FaceViewpoint | None:
    if reading.face_angle in ("from below", "from above") and _FACE_CUE.search(reading.cue or ""):
        return reading.face_angle
    return None


def agreed_viewpoint(direct: FaceViewRead, reflected: FaceViewRead) -> FaceViewpoint | None:
    viewpoint = supported_viewpoint(direct)
    return viewpoint if viewpoint == supported_viewpoint(reflected) else None


def check_viewpoint(ask) -> FaceViewpoint | None:
    direct = parse_scene_json(unpack_model_json(ask(False)), FaceViewRead)
    if not supported_viewpoint(direct):
        return None
    reflected = parse_scene_json(unpack_model_json(ask(True)), FaceViewRead)
    return agreed_viewpoint(direct, reflected)


def viewpoint_sentence(viewpoint: FaceViewpoint | None, framing: str | None) -> str | None:
    if framing and _NAMED_VIEWPOINT.search(framing):
        return None
    return _VIEW_SENTENCES.get(viewpoint)
