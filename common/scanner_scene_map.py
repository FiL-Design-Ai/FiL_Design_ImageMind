"""Versioned observations and deterministic Raw Realism / H3 Text assembly."""

import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, model_validator

SCENE_MAP_MODE = "Scene Map"
SCENE_MAP_COMPILER_VERSION = 2
READ_PREFIX = "read:"
READ_SYSTEM = """Read the attached image and return one complete JSON object in English.
Describe visible evidence. Use frame-left and frame-right, and separate gaze, pose and overlaps.
Use subject as a noun phrase with its article, framing as a lowercase modifier without an article,
and complete visual sentences for the other text fields. Keep directions and quantities explicit.
In details, observed describes outline, color and placement. Surface names a material or finish
only when the visible evidence supports it. A color band alone does not establish a separate object.
For eyes, record visible iris color, pupil and reflections separately when they are distinguishable.
Bright iris color or a highlight alone does not show emission. Describe an eye as a light source
only if it visibly casts light on nearby surfaces or has a distinctly luminous element.
For small face fittings, locate and count the visible faces of the pieces against the nose and each
cheek. Describe the shape and placement of each, then describe any thin lines or links between them
separately. An apparent connection by a thin line does not establish a continuous panel.
In skin_boundary, describe where the visible edge meets skin and which surface covers which edge
only when that overlap is visible. Record relief from a visible rim or contact shadow and keep
hidden construction unspecified. Use null for uncertain or inapplicable optional fields. Omit guesses
about optics, wetness, background text and hidden parts. Give each detail a unique lowercase identifier.
If visible hands form a gesture, inspect them individually before describing the frame.
In a close-up with hands near the face, first scan the space between nose and chin from top
to bottom. Prioritize tips that break the silhouette of the hand cluster and extend over the face.
Follow each silhouette all the way to its visible tip. Compare the higher tips with each other
before considering the lower curled fingers. In pose, trace the two clearest extended fingertips
separately if two are visible. For each,
compare the tip with its own visible base or knuckle and name its direction toward frame-left or
frame-right and upward or downward. Locate each tip against the nearest visible landmark.
If one fingertip is farther sideways and another closer to the face center, describe both in separate
sentences. Distinguish proximity from contact. For crossed hands, identify the nearer and farther
hand using the visible back, palm or wrist instead of naming them by which side the fingers reach.
Assign a fingertip to a hand only if you can trace it back to that hand. Leave hidden paths and
anatomical laterality unspecified. Use geometry in place of a gesture label such as clasped.
In occlusions, say which hand is in front, what part of the second hand stays visible and which
part of the face the hands obscure, if any. Fill pose and occlusions with visible relations where
they apply, even if some ownership or contact is uncertain.
Record bands or stripes in a separate detail. Say whether they cross the finger or run along its
length, and record any narrow lines of a different color separately. Trace whether the finger
contour and skin creases continue through or between them. When the evidence is color alone,
describe the marks and set surface to null. Identify separate fittings only by their own visible
edge, thickness, or contact shadow. Do not infer a prosthesis, joint, glove or metal fingers
from color, shading, repeated stripes, nails, or nearby hardware. Apply that rule to subject,
composition, pose and details as well. Keep hand geometry in pose and cover relations in occlusions.
Separate the way the source is depicted from the content it depicts. In source_medium use a
short noun phrase including its article, such as a photograph, an anime illustration or an ink drawing if recognizable,
otherwise null. In medium_evidence describe visible marks, shading or photographic texture
that establish this appearance. Keep these source-specific marks out of the description
of physical objects. A drawn outline does not establish a separate raised edge.
Use this exact structure. Include both nullable medium fields even if unknown.
{"schema_version":2,"source_medium":null,"medium_evidence":null,"framing":"...",
 "subject":"...","composition":null,"pose":null,"occlusions":null,
 "details":[{"id":"detail_name","observed":"...","surface":null,"skin_boundary":null}],
 "lighting":null}"""
READ_USER = "Fill the scene map for this image. Return JSON only, without fences or commentary."

VisualText = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=1800)]
DetailID = Annotated[str, StringConstraints(strict=True, pattern=r"^[a-z][a-z0-9_]{0,47}$")]
SHA256 = Annotated[str, StringConstraints(strict=True, pattern=r"^[0-9a-f]{64}$")]


class SceneModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class SceneDetail(SceneModel):
    id: DetailID
    observed: VisualText
    surface: VisualText | None = None
    skin_boundary: VisualText | None = None


class SceneMap(SceneModel):
    schema_version: Literal[1]
    framing: VisualText
    subject: VisualText
    composition: VisualText | None = None
    pose: VisualText | None = None
    occlusions: VisualText | None = None
    details: list[SceneDetail] = Field(max_length=32)
    lighting: VisualText | None = None

    @model_validator(mode="after")
    def distinct_details(self) -> "SceneMap":
        if len({detail.id for detail in self.details}) != len(self.details):
            raise ValueError("duplicate detail id")
        return self


class SceneSource(SceneModel):
    image_sha256: SHA256
    vision_image_sha256: SHA256
    model: VisualText
    transport: Literal["google-interactions", "google-generate-content"]


class SceneMapV2(SceneMap):
    schema_version: Literal[2]
    source_medium: VisualText | None
    medium_evidence: VisualText | None


class SavedSceneMap(SceneModel):
    scene: Annotated[SceneMap | SceneMapV2, Field(discriminator="schema_version")]
    source: SceneSource | None = None


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key: {key}")
        result[key] = value
    return result


def unpack_model_json(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```") and text.endswith("```"):
        return "\n".join(text.splitlines()[1:-1])
    return text


def parse_scene_json(raw: str, schema: type[BaseModel], *, normalize=None, allow_singleton_array=False):
    try:
        value = json.loads(raw, object_pairs_hook=_unique_keys)
        # Some Gemini image reads wrap the requested object in a one-item array.
        if (normalize is not None or allow_singleton_array) and isinstance(value, list):
            if len(value) == 1 and isinstance(value[0], dict):
                value = value[0]
        if normalize is not None:
            normalize(value)
        return schema.model_validate(value)
    except ValidationError as exc:
        problems = ", ".join(".".join(map(str, e["loc"])) or e["msg"] for e in exc.errors(include_input=False))
        raise ValueError(f"Scene Map: {problems}") from None
    except (ValueError, RecursionError):
        raise ValueError("Scene Map: expected one complete JSON object with unique keys.") from None


def compile_scene_map(scene: SceneMap | SceneMapV2, agent: str = "Raw Realism") -> tuple[str, list[list[dict[str, str]]]]:
    """Return generator text and the contributing fields, in output order."""
    paragraphs: list[list[dict[str, str]]] = [[], [], []]

    def append(paragraph: int, field: str, value: str | None):
        if value:
            text = " ".join(value.split())
            if text[-1] not in ".!?":
                text += "."
            paragraphs[paragraph].append({"field": field, "text": text})

    if agent == "Raw Realism":
        append(0, "framing+subject", f"A {scene.framing} photograph of {scene.subject}")
    else:
        append(0, "framing+subject", f"A {scene.framing} view of {scene.subject}")
        if isinstance(scene, SceneMapV2):
            if scene.source_medium:
                append(0, "source_medium", f"The image is {scene.source_medium}")
            append(0, "medium_evidence", scene.medium_evidence)
    append(0, "composition", scene.composition)
    append(0, "pose", scene.pose)
    append(0, "occlusions", scene.occlusions)
    for detail in scene.details:
        append(1, f"details.{detail.id}.observed", detail.observed)
        append(1, f"details.{detail.id}.surface", detail.surface)
        append(1, f"details.{detail.id}.skin_boundary", detail.skin_boundary)
    append(2, "lighting", scene.lighting)
    paragraphs = [paragraph for paragraph in paragraphs if paragraph]
    text = "\n\n".join(" ".join(fragment["text"] for fragment in paragraph) for paragraph in paragraphs)
    return text, paragraphs

