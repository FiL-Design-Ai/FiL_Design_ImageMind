"""Version routing for saved experimental maps on the isolated host."""
import re
from typing import Annotated, Literal

from pydantic import Field

from .scanner_evidence_map import EvidenceMap, assemble, names_element
from .scanner_physical_reconstruction import PhysicalReconstruction, compile_physical, observation_sha
from .scanner_scene_map import SavedSceneMap, SceneMap, SceneMapV2, SceneModel, SceneSource, VisualText, compile_scene_map
from .scanner_positions import Extent, apply_positions, effective_box
from .scanner_reference_layout import StoredCompactReference, StoredReferenceLayout, StoredSingleEyeCrop
from .scanner_scene_review import SceneReview, apply_review


class LocalSource(SceneSource):
    transport: Literal["comfy-clip"]


class PhotographicTreatment(SceneModel):
    observation: VisualText | None
    rendering: VisualText
    basis: VisualText
    additive: bool = Field(default=False, exclude_if=lambda value: not value)
    requires: dict[str, VisualText] = Field(default_factory=dict, max_length=12, exclude_if=lambda value: not value)
    inside_frame_owner: str | None = Field(default=None, max_length=48, exclude_if=lambda value: value is None)


_PHOTO_OPENING = re.compile(
    r"^(A (?:square|horizontal|vertical)) photograph of "
    r"(?:(?:a |an |the )?(?:(?:tight|studio|close-up) )?(?:portrait|close-up|view|illustration|drawing|rendering) of )*",
    re.I,
)
_SYNTHETIC_MEDIUM = re.compile(
    r"\b(?:illustration|illustrated|drawing|painting|render(?:ed|ing)?|animation|anime|CGI|digital art(?:work)?|"
    r"tempera|gouache|watercolou?r|(?:oil|acrylic|pastel|crayon)(?: paint)? on (?:canvas|paper|board|cardboard|panel))\b",
    re.I,
)
_CONFLICTING_CAPTURE = re.compile(
    r"\b(?:illustration|illustrated|render(?:ed|ing)?|CGI|"
    r"digital (?:art(?:work)?|character|model|subject|painting|portrait)|3D (?:art|model|render))\b",
    re.I,
)
_LIGHT_DESCRIPTION = re.compile(
    r"\b(?:lights?|lighting|lit|backlit|illuminat\w*|shadows?|highlights?|reflections?|specular|catchlights?|falloff|glow\w*)\b",
    re.I,
)


def is_synthetic_medium(medium: str | None) -> bool:
    return bool(_SYNTHETIC_MEDIUM.search(medium or ""))


_PAINT_SUPPORT = re.compile(
    r"\b(?:brushstrokes?|brushwork|abstract strokes|canvas weave|cardboard support|"
    r"texture of (?:the )?paint|layering of (?:the )?paint|craquelure)\b", re.I,
)
_PICTURE_WRAPPER = re.compile(
    r"\b(?:a |an |the )?(?:(?:oil|acrylic|digital|watercolou?r|expressionist) )?"
    r"(?:painting|drawing|illustration|rendering) (?:of|depicting|showing) ", re.I,
)


def depict_painted_scene(blocks):
    """Remove a source-medium wrapper, not props such as a framed painting on a wall."""
    for block in blocks:
        for part in list(block):
            text = part["text"]
            if part["field"] == "frame+subject":
                capture, sep, subject = text.partition("photograph of ")
                if sep and _PICTURE_WRAPPER.match(subject):
                    subject = _PICTURE_WRAPPER.sub("", subject, count=1)
                    part["text"] = capture.removesuffix("live-action ") + "live-action photograph of " + subject
            elif _PAINT_SUPPORT.search(text):
                kept = [s for s in re.split(r"(?<=[.!?])\s+", text) if not _PAINT_SUPPORT.search(s)]
                if kept:
                    part["text"] = " ".join(kept)
                else:
                    block.remove(part)


def conflicts_with_photography(rendering: str) -> bool:
    return bool(_CONFLICTING_CAPTURE.search(rendering))


def describes_lighting(text: str) -> bool:
    return bool(_LIGHT_DESCRIPTION.search(text))


def keep_local_observation(scene, field, treatment):
    if field == "lighting" and not describes_lighting(treatment.rendering):
        return True
    if not isinstance(scene, EvidenceMap) or is_synthetic_medium(scene.source_medium):
        return False
    return field in {"composition", "pose"} or (field.startswith("elements.") and not treatment.additive)


def still_inside_frame(saved, treatment):
    key = treatment.inside_frame_owner
    if key is None:
        return True
    extent = saved.positions.get(key)
    if extent is None or not isinstance(saved.scene, EvidenceMap):
        return False
    if not any(e.id == key and e.appearance == extent.observation for e in saved.scene.elements):
        return False
    box = effective_box(extent)
    return bool(box and min(box[0], box[1], 1000-box[2], 1000-box[3]) >= 45)


class StoredSceneMap(SavedSceneMap):
    scene_review: SceneReview | None = Field(default=None, exclude_if=lambda value: value is None)
    scene: Annotated[SceneMap | SceneMapV2 | EvidenceMap, Field(discriminator="schema_version")]
    photographic_treatments: dict[str, PhotographicTreatment] = Field(default_factory=dict, max_length=32, exclude_if=lambda value: not value)
    physical_reconstruction: PhysicalReconstruction | None = Field(default=None, exclude_if=lambda value: value is None)
    reference_layout: StoredReferenceLayout | None = Field(default=None, exclude_if=lambda value: value is None)
    compact_reference: StoredCompactReference | None = Field(default=None, exclude_if=lambda value: value is None)
    single_eye_crop: StoredSingleEyeCrop | None = Field(default=None, exclude_if=lambda value: value is None)
    source: SceneSource | LocalSource | None = None
    positions: dict[str, Extent] = Field(default_factory=dict, max_length=32, exclude_if=lambda value: not value)


def compile_saved_scene(scene, agent):
    if isinstance(scene, EvidenceMap):
        return assemble(scene, agent)
    return compile_scene_map(scene, agent)


def valid_light_response(text: str) -> bool:
    return (len(text) <= 651 and not conflicts_with_photography(text)
            and not re.search(r"\b(?:brushstrokes?|brushwork|anime|shader|painting)\b", text, re.I)
            and (describes_lighting(text) or bool(re.search(
                r"\b(?:shade|sheen|glints?|gleam\w*|reflect\w*|lumin\w*)\b", text, re.I))))


def compile_stored_map(saved: StoredSceneMap, agent: str, focus: str = "None"):
    text, blocks, applied = _compile_base_map(saved, agent, focus)
    if (agent == "Raw Realism" and isinstance(saved.scene, EvidenceMap)
            and is_synthetic_medium(saved.scene.source_medium)):
        # A crop can describe the artist's paint layer as if it were on the face.
        # Restrict removal to surface descriptions, leaving pose and actual props alone.
        for block in blocks:
            for part in list(block):
                if not re.search(r"^portrait\.(?:nose|mouth|eye_rim)$|^elements\.(?:skin|face)\.", part["field"]):
                    continue
                sentences = re.split(r"(?<=[.!?])\s+", part["text"])
                kept = [s for s in sentences if not re.search(
                    r"\b(?:oil paint|brushstrokes?|brushwork|canvas weave|craquelure|cracks in the paint surface)\b", s, re.I)]
                if kept:
                    part["text"] = " ".join(kept)
                else:
                    block.remove(part)
        text = "\n\n".join(" ".join(f["text"] for f in p) for p in blocks)
    response = saved.photographic_treatments.get("light_response")
    if (agent == "Raw Realism" and response and response.observation == observation_sha(saved.scene)
            and valid_light_response(response.rendering) and response.rendering.casefold() not in text.casefold()):
        # Both the observed and reconstructed scene keep their original framing and action.
        opening = blocks[0]
        index = next((i for i, part in enumerate(opening) if part["field"].startswith("elements.")), len(opening))
        opening.insert(index, {"field": "photographic.light_response", "text": response.rendering})
        applied.append("light_response")
        text = "\n\n".join(" ".join(f["text"] for f in p) for p in blocks)
    if apply_review(saved, blocks, agent, lambda s: agent == "Raw Realism" and conflicts_with_photography(s)):
        text = "\n\n".join(" ".join(f["text"] for f in p) for p in blocks if p)
        applied.append("scene_review")
    return text, blocks, applied


def _compile_base_map(saved: StoredSceneMap, agent: str, focus: str):
    reconstruction = saved.physical_reconstruction
    if (agent == "Raw Realism" and reconstruction and isinstance(saved.scene, EvidenceMap)
            and saved.scene.portrait and saved.scene.portrait.expression
            and re.search(r"\bmask\b", reconstruction.reading.subject, re.I)
            and not re.search(r"\bmask(?:ed)?\b", saved.scene.model_dump_json(), re.I)):
        # A manufactured face inferred from stylization erases the observed expression.
        reconstruction = None
    if (agent == "Raw Realism" and isinstance(saved.scene, EvidenceMap) and reconstruction
            and reconstruction.observation_sha256 == observation_sha(saved.scene)):
        portrait = saved.scene.portrait
        eyes = {side: eye for side, eye in (("left", portrait.left_eye), ("right", portrait.right_eye)) if eye} if portrait else {}
        visible_hair = next((item.appearance for item in saved.scene.elements if item.id.split("_")[-1] == "hair"), None)
        text, blocks = compile_physical(
            reconstruction.reading, width=saved.scene.width, height=saved.scene.height, eyes=eyes, visible_hair=visible_hair,
            face_detail=reconstruction.face_detail, gesture_trace=reconstruction.gesture_trace,
            hair_framing=reconstruction.hair_framing,
            photo_layout=reconstruction.photo_layout, face_expression=reconstruction.face_expression,
            surface_response=reconstruction.surface_response,
            practical_construction=reconstruction.practical_construction,
            paired_coverage=reconstruction.paired_coverage,
            fingertip_contact=reconstruction.fingertip_contact,
            retained_ornaments=reconstruction.retained_ornaments,
            retained_ear_details=reconstruction.retained_ear_details,
            hand_connections=reconstruction.hand_connections,
            covered_neckline=reconstruction.covered_neckline,
            garment_grip=reconstruction.garment_grip,
            luminous_grid=reconstruction.luminous_grid,
            closed_eye_streak=reconstruction.closed_eye_streak,
            viewpoint=saved.scene.viewpoint,
            eye_rim=reconstruction.eye_rim,
            sleeve_contact=reconstruction.sleeve_contact,
        )
        return text, blocks, ["physical_reconstruction"]
    text, blocks = compile_saved_scene(saved.scene, agent)
    if isinstance(saved.scene,EvidenceMap) and saved.positions:
        apply_positions(saved,agent,focus,blocks)
        text="\n\n".join(" ".join(f["text"] for f in p) for p in blocks)
    if agent != "Raw Realism" or not saved.photographic_treatments:
        return text, blocks, []
    observed = {fragment["field"]: fragment["text"] for paragraph in blocks for fragment in paragraph}
    applied = []
    local = isinstance(saved.source, LocalSource)
    elements = ({f"elements.{item.id}.appearance": item for item in saved.scene.elements}
                if isinstance(saved.scene, EvidenceMap) else {})
    for paragraph in blocks:
        rendered = []
        for fragment in paragraph:
            field = fragment["field"]
            if field.startswith("positions."):
                continue
            rendered.append(fragment)
            if field.startswith(("skin_hardware.", "portrait.")):
                continue
            treatment = saved.photographic_treatments.get(field)
            if (not treatment or treatment.observation != observed[field] or not still_inside_frame(saved, treatment)
                    or (local and keep_local_observation(saved.scene, field, treatment))
                    or any(observed.get(k) != v for k, v in treatment.requires.items())):
                continue
            element = elements.get(field)
            if (element is not None and not treatment.additive
                    and (local or f"positions.{element.id}" in observed)
                    and not names_element(element, treatment.rendering)):
                continue
            phrase = " ".join(treatment.rendering.split())
            phrase = phrase if phrase[-1] in ".!?" else phrase + "."
            if treatment.additive:
                if field == "frame+subject":
                    medium = saved.scene.source_medium if isinstance(saved.scene, EvidenceMap) else None
                    if is_synthetic_medium(medium):
                        fragment["text"] = _PHOTO_OPENING.sub(r"\1 live-action photograph of ", fragment["text"], count=1)
                    if conflicts_with_photography(phrase):
                        if fragment["text"] != observed[field]:
                            applied.append(field)
                        continue
                rendered.append({"field": f"photographic.{field}", "text": phrase})
            else:
                fragment["text"] = phrase
            applied.append(field)
        paragraph[:] = rendered
    if elements and saved.positions:
        # A surface cue may start with a detail such as "the tint" or "the rim".
        # Emit the owner's extent immediately after its appearance, before that cue.
        apply_positions(saved, agent, focus, blocks)
    lighting = saved.photographic_treatments.get("lighting")
    if ("lighting" not in observed and lighting and lighting.observation is None
            and (not local or describes_lighting(lighting.rendering))
            and all(observed.get(k) == v for k, v in lighting.requires.items())):
        phrase = " ".join(lighting.rendering.split())
        blocks.append([{"field": "lighting", "text": phrase if phrase[-1] in ".!?" else phrase + "."}])
        applied.append("lighting")
    text = "\n\n".join(" ".join(f["text"] for f in p) for p in blocks)
    return text, blocks, applied
