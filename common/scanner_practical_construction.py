"""Foreground props and costume boundaries for a live-action reconstruction."""

import re
from typing import Literal

from pydantic import Field, field_validator

from .scanner_scene_map import DetailID, SceneModel, VisualText


PRACTICAL_CONSTRUCTION = """Inspect the first image as a full-frame photograph of a practical subject. If there is a second view, it enlarges the lower part of the same frame and helps read small edges near the hand. The surface index gives the only allowed IDs, with earlier descriptions that can be mistaken.

Check three things in the pixels. First, if the subject is described as a fictional being with visible human skin and a hard appliance, name the person wearing that appliance. Keep visibly constructed figures constructed. Otherwise keep the original subject. Second, read what the costume covers. Trace the boundary from an anatomical landmark to another and say what remains visible beside it or through its gaps. For a neck built up with hardware, describe how much of the throat the hardware covers, where it begins, and where it extends onto the chest. Keep the visible density. For a luminous pattern beneath clothing, report what fills the space between lines to distinguish bare skin from an opaque colored surface. Do not infer the material behind the parts. Third, when a hand covering meets a raised index finger, inspect the upper finger separately from the other digits. Report whether the covering stops below a visible bare or painted finger or continues onto it.

Return one JSON object with exactly two keys: "subject" and "boundaries". Subject is null to keep the original. Otherwise it has "cue" (literal evidence) and "appearance" (an English noun phrase beginning with a, an, or the). Boundaries is an array of at most three objects. For each, include "id" (an exact listed ID), "cue" (a literal visible contour), "appearance" (one sentence naming the part, what it covers, and what shows around it), and "raised_index" (exposed, covered, or null). Use [] when nothing relevant is visible. Describe only costume coverage you can see. Keep gaze, expression, pose and lighting out."""

_RECESS_COVERAGE = """When hard parts are visible inside an opening, inspect both sides of the rim and the surfaces below it. Say whether a rim overhangs or casts a shadow into a recess and which parts can be seen between the rims. Preserve the observed width and full path of the opening relative to body landmarks or garment edges. For a part mounted over a continuous surface, describe that relationship instead. Treat any prior contour clues as observations to verify in the pixels."""
PRACTICAL_CONSTRUCTION_WITH_RECESS = PRACTICAL_CONSTRUCTION.replace(
    "Return one JSON object", f"{_RECESS_COVERAGE}\n\nReturn one JSON object",
).replace(
    "one sentence naming the part, what it covers, and what shows around it",
    "a short description naming the part, its depth relative to the rim, extent and what shows around it",
).replace(
    "Describe only costume coverage you can see. Keep gaze, expression, pose and lighting out.",
    "Describe only physical coverage you can see. Keep gaze, expression and pose out.",
)

PAIRED_COVERAGE = """Inspect both halves of the same body region in the image. Verify the previously located costume edge and find what occupies the other half of that region. A part can overlap another along an edge without covering both halves. Use frame-left and frame-right as seen by the viewer.

Return {"pair":null} if the sides carry the same surface, are unrelated, or cannot both be read. Otherwise return {"pair":{"cue":"a visible edge separating two different parts of the same body region","frame_left":{"id":"one exact ID","appearance":"one sentence about the shape and extent here"},"frame_right":{"id":"a different exact ID","appearance":"one sentence about the shape and extent here"}}}. Both parts must be visible. Use only supplied IDs, and keep the prior side of a located part if supported by the pixels. Name the shared body region in each sentence. If a single plate stops above or to one side of exposed hardware, locate both regions and their visible contour rather than extending the plate across the body. Preserve irregular outlines and the direction in which parts visibly fan out. State only what can be seen. Use complete English sentences without side labels in appearance, as the compiler supplies them. Leave pose, expression, eyes, illumination and material guesses out."""


class PracticalSubject(SceneModel):
    cue: VisualText
    appearance: VisualText


class PracticalBoundary(SceneModel):
    id: DetailID
    cue: VisualText
    appearance: VisualText
    raised_index: Literal["exposed", "covered"] | None = None


class PracticalConstruction(SceneModel):
    subject: PracticalSubject | None = None
    boundaries: list[PracticalBoundary] = Field(max_length=3)

    @field_validator("boundaries")
    @classmethod
    def unique_boundaries(cls, boundaries):
        if len({item.id for item in boundaries}) != len(boundaries):
            raise ValueError("Repeated practical construction surface ID.")
        return boundaries


class CoverageSide(SceneModel):
    id: DetailID
    appearance: VisualText


class PairedCoverage(SceneModel):
    cue: VisualText
    frame_left: CoverageSide
    frame_right: CoverageSide


class PairedCoverageRead(SceneModel):
    pair: PairedCoverage | None


_ARTICLE = re.compile(r"^(?:a|an|the)\s+\S", re.I)
_GENRE_PERFORMER = re.compile(r"\b(?:android|cyborg|robotic) +(?=(?:performer|actor|cosplayer)\b)", re.I)
_FACE_SURFACE_ID = re.compile(r"(?:^|_)(?:facial|face|nose|mouth|lips?|eyes?|irises?|makeup)(?:_|$)", re.I)
_INDEX_COVERING = re.compile(
    r"\b(?:gloved index finger|index finger of (?:her|his|their|the) gloved hand)\b", re.I,
)
_FRAME_SIDE = re.compile(r"\bframe-(left|right)\b", re.I)
_BODY_SIDE = re.compile(r"\b(left|right) (?:side|half|edge|chest|shoulder)\b", re.I)


def construction_surfaces(surfaces):
    return {item.id: item for item in surfaces if not _FACE_SURFACE_ID.search(item.id)}


def practical_clues(reading, candidates, placements, skin_hardware=None):
    placement_by_id = {item.id: item.appearance for item in placements}
    lines = []
    for surface in candidates.values():
        position = placement_by_id.get(surface.id)
        lines.append(f"{surface.id}: {surface.appearance}" + (f" Position: {position}" if position else ""))
    surfaces = "\n".join(lines)
    if skin_hardware:
        trace = " ".join(value for value in skin_hardware.model_dump().values() if value)
        surfaces += f"\nObserved junction to verify: {trace}"
    return (
        f"Current subject: {reading.subject}\n"
        f"Current action: {reading.action or 'none'}\n"
        f"Current description of any crossing: {reading.overlap or 'none'}\n"
        f"Surface index:\n{surfaces}\n\n"
        f"Use only these IDs: {', '.join(candidates)}. "
        'Each boundary needs both "cue" and "appearance".'
    )


def practical_opening(original, subject):
    replacement = subject.appearance if subject else ""
    if _ARTICLE.match(replacement):
        return replacement[0].lower() + replacement[1:]
    simplified = _GENRE_PERFORMER.sub("", original)
    if simplified != original:
        return re.sub(r"^an (?=(?:performer|cosplayer)\b)", "a ", simplified, flags=re.I)
    return original


def expose_index_finger(text):
    if text:
        return _INDEX_COVERING.sub("uncovered index finger", text)
    return text


def has_index_covering(action, overlap):
    return any(_INDEX_COVERING.search(text) for text in (action, overlap) if text)


def paired_anchors(boundaries, placements):
    """Find previously localized parts that have a broad coverage description to refine."""
    boundary_ids = {item.id for item in boundaries}
    anchors = {}
    for item in placements:
        sides = {side.casefold() for side in _FRAME_SIDE.findall(item.appearance)}
        if item.id in boundary_ids and len(sides) == 1:
            [side] = sides
            anchors[item.id] = side
    return anchors


def paired_coverage_clues(candidates, anchors):
    surfaces = "\n".join(f"{surface.id}: {surface.appearance}" for surface in candidates.values())
    located = "\n".join(f"{detail_id}: frame-{side}" for detail_id, side in anchors.items())
    return f"Known surfaces:\n{surfaces}\n\nPreviously located edges:\n{located}"


def paired_coverage_anchor(pair, candidates, anchors):
    if not pair or pair.frame_left.id == pair.frame_right.id:
        return None
    anchor = None
    for side, part in (("left", pair.frame_left), ("right", pair.frame_right)):
        if part.id not in candidates or _FRAME_SIDE.search(part.appearance):
            return None
        if any(value.casefold() != side for value in _BODY_SIDE.findall(part.appearance)):
            return None
        if known_side := anchors.get(part.id):
            if known_side != side:
                return None
            anchor = anchor or part.id
    return anchor


def paired_coverage_fragments(pair, anchor):
    sides = (("left", pair.frame_left), ("right", pair.frame_right))
    for side, part in sorted(sides, key=lambda entry: entry[1].id != anchor):
        phrase = part.appearance[0].lower() + part.appearance[1:]
        yield f"elements.{part.id}.coverage.{side}", f"At frame-{side}, {phrase}"
