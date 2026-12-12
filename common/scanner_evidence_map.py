"""Experimental object-level evidence map for the isolated Scanner host."""
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .data import get_focus_template
from .scanner_roles import REFERENCE_POSE_GUIDANCE
from .scanner_viewpoint import FaceViewpoint, viewpoint_sentence

Phrase = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=1800)]
Identifier = Annotated[str, StringConstraints(strict=True, pattern=r"^[a-z][a-z0-9_]{0,47}$")]
# Readers can return a more specific category. Preserve it in the map. Unranked
# categories retain their original relative order and all their observations.
Kind = Annotated[str, StringConstraints(strict=True, strip_whitespace=True,
                                       pattern=r"^[a-z][a-z_ -]{0,39}$")]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Material(Record):
    name: Phrase
    cue: Phrase


class Element(Record):
    id: Identifier
    kind: Kind
    appearance: Phrase
    material: Material | None
    additional_materials: list[Material] = Field(default_factory=list, max_length=16, exclude_if=lambda values: not values)


_SUBJECT_END = re.compile(
    r"\b(?:with|without|in|on|at|of|under|over|behind|beside|near|beneath|"
    r"is|are|has|have|sits?|stands?|appears?|rests?|extends?|covers?)\b|[.!?;]",
    re.I,
)
_PERSON_NAMES = {"person", "woman", "man", "girl", "boy", "child", "figure", "pedestrian"}


def _subject_name(text: str) -> str:
    phrase = _SUBJECT_END.split(text.lower(), maxsplit=1)[0]
    # A possessive identifies the owner of the named thing, not the thing itself.
    phrase = re.split(r"['’]s\b", phrase)[-1]
    words = re.findall(r"[a-z]+", phrase)
    if not words:
        return ""
    name = words[-1]
    return {"people": "person", "women": "woman", "men": "man", "children": "child"}.get(name, name.rstrip("s"))


def names_element(element: Element, description: str) -> bool:
    """Require the proposed description to start from the element itself."""
    name = _subject_name(description)
    if not name:
        return False
    expected = {_subject_name(element.id.replace("_", " ")), _subject_name(element.appearance)}
    return name in expected or (element.kind == "person" and name in _PERSON_NAMES)


class CrossingParts(Record):
    front: Phrase
    behind: Phrase


class Overlap(Record):
    front: Identifier
    behind: Identifier
    boundary: Phrase | None
    parts: CrossingParts | None = Field(default=None, exclude_if=lambda value: value is None)

    def description(self):
        if self.parts is None:
            return self.boundary
        statement = f"The {self.parts.front} partly covers the {self.parts.behind}."
        return f"{statement} {self.boundary}" if self.boundary else statement


class SkinHardware(Record):
    edge: Phrase | None = None
    overlay: Phrase | None = None
    recess: Phrase | None = None
    attachments: Phrase | None = None


class SkinHardwareRead(SkinHardware):
    relation: Literal["skin_recess", "surface_mount", "garment_opening", "unclear"]
    cue: Phrase | None

    def observation(self) -> SkinHardware | None:
        if self.relation == "unclear" or not self.cue:
            return None
        edge = self.cue
        if self.edge:
            outline = self.edge.rstrip(".!?")
            cue = self.cue.rstrip(".!?").casefold()
            if cue in outline.casefold():
                edge = self.edge
            elif outline.casefold() not in cue and len(outline) + len(self.cue) + 2 <= 1800:
                edge = f"{outline}. {self.cue}"
        return SkinHardware(
            edge=edge,
            overlay=self.overlay,
            recess=self.recess if self.relation == "skin_recess" else None,
            attachments=self.attachments,
        )


_INSET_BENEATH_SKIN = re.compile(
    r"\b(?:below|beneath|within|under) (?:the |her |his |bare )?skin\b", re.I,
)
_UNCERTAIN_DEPTH = re.compile(r"\b(?:not visible|inferred|implied|possibly|may|might)\b", re.I)
_FABRIC_RIM = re.compile(
    r"\b(?:fabric|cloth|textile) (?:edge|lip|rim)\b|\b(?:edge|lip|rim) of (?:the )?(?:fabric|cloth|textile)\b",
    re.I,
)
_RIGID_BODY_PART = re.compile(
    r"\b(?:implants?|prosthe(?:sis|ses|tic\w*)|face plates?|"
    r"(?:robotic|mechanical|cybernetic|bionic) (?:arms?|legs?|jaw|limbs?|collar|face|neck)|"
    r"(?:armou?red?|metal(?:lic)?|rigid) (?:plates?|plating|mask|headgear|headdress|gauntlet))\b",
    re.I,
)


def reconcile_skin_read(trace: SkinHardware | None, audit: SkinHardwareRead | None):
    """Keep a visibly inset part when the material labels and the contour trace disagree."""
    if audit is None:
        return trace, None, "trace_only"
    if trace and trace.recess and any(
        _INSET_BENEATH_SKIN.search(sentence) and not _UNCERTAIN_DEPTH.search(sentence)
        for sentence in (trace.recess, trace.overlay or "")
    ) and audit.relation != "skin_recess":
        return SkinHardware(edge=trace.edge, recess=trace.recess), "skin_recess", "kept_inset_trace"
    if audit.relation == "surface_mount" and _FABRIC_RIM.search(audit.edge or ""):
        audit = audit.model_copy(update={"relation": "garment_opening"})
    return audit.observation(), audit.relation, "audited"


class Eye(Record):
    state: Literal["open", "narrow", "closed", "covered", "hidden"]
    iris: Phrase | None = None
    covering: Phrase | None = None

    @property
    def pupil_visible(self):
        return self.state in ("open", "narrow")

    def description(self, side):
        if self.state == "covered":
            covering = f" by {self.covering}" if self.covering else ""
            return f"The eye at frame-{side} is covered{covering}"
        if self.state == "hidden":
            return f"The eye at frame-{side} is out of sight"
        if self.state == "closed":
            return f"The eyelid at frame-{side} is closed"
        opening = "open" if self.state == "open" else "slightly open"
        if self.iris:
            article = "an" if self.iris[0].lower() in "aeiou" else "a"
            return f"The eye at frame-{side} is {opening}, showing {article} {self.iris} iris"
        return f"The eye at frame-{side} is {opening}"


class PortraitRead(Record):
    head: Phrase | None = None
    gaze: Phrase | None = None
    left_eye: Eye | None = None
    right_eye: Eye | None = None
    expression: Phrase | None = Field(default=None, exclude_if=lambda value: value is None)


def normalize_eye_states(portrait):
    """Translate a vision reader's exact state shorthand at the input boundary."""
    if isinstance(portrait, dict):
        for key in ("left_eye", "right_eye"):
            state = portrait.get(key)
            if isinstance(state, str) and state in ("open", "narrow", "closed", "covered", "hidden"):
                portrait[key] = {"state": state}
    return portrait


class Observation(Record):
    subject: Phrase
    crop: Phrase | None
    composition: Phrase
    source_medium: Phrase | None
    medium_evidence: Phrase | None
    pose: Phrase | None
    elements: list[Element] = Field(min_length=1, max_length=32)
    overlaps: list[Overlap] = Field(max_length=24)
    lighting: Phrase | None
    skin_hardware: SkinHardware | None = Field(default=None, exclude_if=lambda value: value is None)
    portrait: PortraitRead | None = Field(default=None, exclude_if=lambda value: value is None)

    @model_validator(mode="after")
    def validate_links(self):
        identifiers = {e.id for e in self.elements}
        if len(identifiers) != len(self.elements):
            raise ValueError("duplicate element id")
        for edge in self.overlaps:
            invalid_parts = edge.parts and edge.parts.front.casefold() == edge.parts.behind.casefold()
            invalid_whole = edge.parts is None and (edge.front == edge.behind or not edge.boundary)
            if invalid_parts or invalid_whole or edge.front not in identifiers or edge.behind not in identifiers:
                raise ValueError(f"unresolved overlap {edge.front} -> {edge.behind}")
        return self


class EvidenceMap(Observation):
    schema_version: Literal[3]
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    background_color: Phrase | None = Field(default=None, exclude_if=lambda value: value is None)
    viewpoint: FaceViewpoint | None = Field(default=None, exclude_if=lambda value: value is None)


class RawRealismObservation(Observation):
    skin_hardware: SkinHardwareRead | SkinHardware | None = None


def has_rigid_body_part(scene: Observation) -> bool:
    """Use independently inventoried parts to decide whether to inspect a junction."""
    return any(
        item.kind == "hardware"
        or (
            item.kind != "graphic"
            and _RIGID_BODY_PART.search(item.id.replace("_", " ") + " " + item.appearance)
        )
        for item in scene.elements
    )


def observation_schema(agent: str) -> type[Observation]:
    return RawRealismObservation if agent == "Raw Realism" else Observation


def evidence_map(observed: Observation, width: int, height: int) -> EvidenceMap:
    data = observed.model_dump()
    data["subject"] = re.sub(r"^(?:A|An|The)\b", lambda match: match[0].lower(), observed.subject)
    if isinstance(observed.skin_hardware, SkinHardwareRead):
        junction = observed.skin_hardware.observation()
        data["skin_hardware"] = junction.model_dump() if junction else None
    return EvidenceMap(**data, schema_version=3, width=width, height=height)


ROLE_KINDS = {
    "None": (), "Raw Realism": (), "Portrait": ("person", "gesture"),
    "Fashion": ("garment",), "Animals": ("animal",), "Transport": ("vehicle",),
    "Architecture": ("architecture",), "City": ("street", "architecture"),
    "Interior": ("interior", "furniture"), "Nature & Landscape": ("terrain", "sky"),
    "Food": ("food",), "Products": ("product",), "Games": ("interface", "graphic"),
    "Art & Illustration": ("graphic",), "Hardcore 18+": ("gesture", "person", "garment"),
}


_FACIAL_POSE = re.compile(r"\b(?:face|head|nose|eyes?|eyelids?|pupils?|irises|iris|gaze|look(?:s|ing)?)\b", re.I)
_BODY_POSE = re.compile(
    r"\b(?:bod(?:y|ies)|hand|hands|finger|fingers|arms?|elbows?|wrists?|shoulders?|torso|waist|knees?|"
    r"legs?|feet|foot|standing|sitting|kneeling|walking|running|crouching|leaning|reaching)\b",
    re.I,
)
_CLOSED_EYES_IN_LIST = re.compile(r",\s*(?:with\s+)?(?:both\s+)?closed eyes(?=\s*(?:[,.;]|$))", re.I)
_SEVERAL_HANDS = re.compile(r"\b(?:hands|(?:other|second) hand)\b", re.I)
_FOLDED_NAMED_FINGERS = re.compile(
    r"\b(?:index|middle|ring|little|pinky)(?:(?: fingers?)? and (?:index|middle|ring|little|pinky))? fingers?"
    r"\s+(?:(?:are|is)\s+)?(?:curl(?:s|ed)?|fold(?:s|ed)?|tuck(?:s|ed)?|bends?|bent)\b",
    re.I,
)
_UNQUALIFIED_EXTENSION = re.compile(
    r"(^|(?<=[.!?])\s+)the fingers (?:are extended|extend)"
    r"(?:[.!?](?:\s+|$)|,? and ((?:the |its )?thumb)\b)",
    re.I,
)


def _body_pose(pose):
    """Drop standalone facial pose sentences once they have dedicated fields."""
    if not pose:
        return pose
    sentences = re.split(r"(?<=[.!?])\s+", pose)
    return " ".join(
        line for line in sentences if not _FACIAL_POSE.search(line) or _BODY_POSE.search(line)
    )


def assemble(scene: EvidenceMap, role: str):
    priorities = ROLE_KINDS[role]
    orientation = "square" if scene.width == scene.height else "horizontal" if scene.width > scene.height else "vertical"

    def add(block, field, value):
        if value:
            value = " ".join(value.split())
            value = value[0].upper() + value[1:]
            if value[-1] not in ".!?":
                value += "."
            block.append({"field": field, "text": value})

    opening, details, light = [], [], []
    medium = "photograph" if role == "Raw Realism" else "view"
    add(opening, "frame+subject", f"A {orientation} {medium} of {scene.subject}")
    if role != "Raw Realism":
        add(opening, "source_medium", scene.source_medium)
        add(opening, "medium_evidence", scene.medium_evidence)
    add(opening, "crop", scene.crop)
    add(opening, "portrait.viewpoint", viewpoint_sentence(scene.viewpoint, scene.crop))
    add(opening, "composition", scene.composition)
    add(opening, "background_color", scene.background_color)
    reading = scene.portrait
    has_face_facts = reading and any((reading.head, reading.gaze, reading.left_eye, reading.right_eye))
    eye_fields = set()
    pose = _body_pose(scene.pose) if has_face_facts else scene.pose
    add(opening, "pose", pose)
    keep_named_fingers = (
        bool(pose) and bool(_FOLDED_NAMED_FINGERS.search(pose)) and not _SEVERAL_HANDS.search(pose)
        and sum(item.kind == "gesture" for item in scene.elements) == 1
    )
    if reading:
        add(opening, "portrait.head", reading.head)
        add(opening, "portrait.expression", reading.expression)
        if any(eye and eye.pupil_visible for eye in (reading.left_eye, reading.right_eye)):
            add(opening, "portrait.gaze", reading.gaze)
        for side, eye in (("left", reading.left_eye), ("right", reading.right_eye)):
            if eye:
                add(opening, f"portrait.{side}_eye", eye.description(side))
                eye_fields.update((f"{side}_eye", f"eye_{side}"))
    if junction := scene.skin_hardware:
        for field in ("edge", "overlay", "recess", "attachments"):
            add(opening, f"skin_hardware.{field}", getattr(junction, field))
    for edge in scene.overlaps:
        add(opening, f"overlap.{edge.front}.{edge.behind}", edge.description())
    def rank(element):
        return priorities.index(element.kind) if element.kind in priorities else len(priorities)
    for item in sorted(scene.elements, key=rank):
        if item.id in eye_fields:
            continue
        target = opening if item.kind in priorities else details
        appearance = item.appearance
        if item.kind == "gesture" and keep_named_fingers and not _SEVERAL_HANDS.search(appearance):
            appearance = _UNQUALIFIED_EXTENSION.sub(
                lambda match: match[1] + (match[2] or "").capitalize(), appearance,
            ).strip()
        if item.id in ("face", "head") and reading and any(
            eye and eye.state != "closed" for eye in (reading.left_eye, reading.right_eye)
        ):
            appearance = _CLOSED_EYES_IN_LIST.sub("", appearance)
        add(target, f"elements.{item.id}.appearance", appearance)
        if item.material:
            add(target, f"elements.{item.id}.material.name", item.material.name)
            add(target, f"elements.{item.id}.material.cue", item.material.cue)
        for index, material in enumerate(item.additional_materials):
            add(target, f"elements.{item.id}.additional_materials.{index}.name",material.name)
            add(target, f"elements.{item.id}.additional_materials.{index}.cue",material.cue)
    add(light, "lighting", scene.lighting)
    parts = [block for block in (opening, details, light) if block]
    return "\n\n".join(" ".join(f["text"] for f in block) for block in parts), parts


READ_EVIDENCE = """Read the image as visible evidence for a reusable scene inventory. The computer records the canvas dimensions.
Describe the subject crop (what is cut off, how much is visible), its scale, the empty space, positions, light and cast shadows. No camera settings. Locate objects relative to the frame rather than guessing anatomical left or right. For vehicles record the location of the front relative to the long side. Count visible repeated objects individually. For articulated poses trace the visible fingertips to landmarks. Keep the shape of the gesture in pose, with separate named fingers or visible groups. In the gesture element describe the visible hand, its placement, and any additional appearance without generalizing one group's position to all fingers. If an object spans another surface, identify the interrupted contour. Only include an overlap when it matters to the composition and the image shows its boundary. Refer to existing element IDs. An absent or cropped body part does not prove an overlap.
Use observable appearance even when material is uncertain. Record a material only if a visible physical cue supports identifying it. Repeated dark markings on continuous skin do not establish separate mechanical parts. If a mark could equally be paint, shadow or an attachment, retain its shape and orientation and set material to null. An illustration's flat fills, outlines and shading belong in medium_evidence; do not assign the painting medium as a material of depicted objects. Identify glow only from visible emitted light. Describe small components separately from the connectors between them.
Return one JSON object with exactly these keys. Start with {, end with }. Use null for uncertain fields and [] when there is no clear overlap. Use short English sentences except for subject (a noun phrase including its article). Use semantic types for retrieval; an element has one best kind chosen from person, gesture, garment, animal, vehicle, architecture, terrain, interior, street, food, product, graphic, interface, other.
{"subject":"...","crop":null,"composition":"...","source_medium":null,"medium_evidence":null,"pose":null,"elements":[{"id":"visible_item","kind":"other","appearance":"...","material":null}],"overlaps":[],"lighting":null}
For a supported material use {"name":"...","cue":"..."}; name the item and material together, so each field reads in context. An overlap is {"front":"front_item_id","behind":"behind_item_id","boundary":"a sentence locating the visible interrupted edge"}. Write complete sentences in appearance and boundary. Never copy placeholder IDs or values."""


_SKIN_READ_SCHEMA = (
    '{"cue":null,"edge":null,"overlay":null,"recess":null,"attachments":null,"relation":"unclear"}'
)

_SKIN_READ_RULES = (
    "Follow the outer surface of the visible skin up to the nearest visible hard component. In cue describe a "
    "specific body or garment landmark and what you see touching the metal there. Trace the rim outward: "
    "does it continue into bare skin or into cloth? Name visible skin between the rim and nearby clothes. "
    "A sleeve, collar or strap can end beside the opening. Check whether a lip hides part of the metal, or "
    "whether the metal interrupts the view of intact skin and casts a shadow onto it. Distinguish two borders "
    "if a clothing window exposes a separate skin edge. Use a short sentence with a detail specific to this image. "
    "Do not copy the question or the category descriptions. "
    "In edge describe the shape and size relative to a visible landmark. Do not give measurements. "
    "In overlay describe what covers what. In recess list only "
    "parts visible below a skin lip. In attachments name visible connectors, lights or tabs and their endpoints. "
    "A nearby wire or object is independent unless you can trace the connection. "
    "Use full sentences or null. A dark line, gloss or nearby clothing alone cannot establish geometry. "
    "Leave hidden fastening or depth unspecified. "
    "Choose relation last, from your own evidence: skin_recess (metal below a skin lip), surface_mount (metal "
    "above continuous skin), garment_opening (cloth rim directly around the part), or unclear. "
    "Use unclear with a null cue when you cannot see a specific junction or its depth."
)

PORTRAIT_FIELDS = (
    'Add "portrait": {"head":null,"gaze":null,"left_eye":null,"right_eye":null} for a visible face. '
    "Use head for the nose direction and head tilt. Use gaze for the direction of visible pupils, independent "
    "of head direction. Write a short visual sentence or null. Each eye is keyed by its side in the image. "
    'For a readable eye state use {"state":"open","iris":null,"covering":null}. State is open, narrow, closed, '
    "covered or hidden. Use closed only when the lid is visible and shut. Use covered for an object across the "
    "eye, and hidden if the face angle or crop makes it invisible. If the upper face falls outside the frame, "
    "mark both eyes hidden and leave gaze null. Write the iris color only if distinguishable "
    "and use covering for the visible blocker as a noun with an article. Keep these facts in portrait; use "
    "pose for the body and hands. Leave gaze null when no pupil direction is readable."
)


_EXPERT_FIELDS = {
    "Raw Realism": (
        f'Add "skin_hardware": {_SKIN_READ_SCHEMA} when considering a visible junction. '
        + _SKIN_READ_RULES
        + " Keep these contact facts in skin_hardware. Elsewhere locate the visible objects and describe their "
        "shapes and colors without deciding which material makes the rim again."
    ),
}


def inventory_instructions(agent, focus="None", *, hand_hint=""):
    extra = _EXPERT_FIELDS.get(agent)
    instructions = READ_EVIDENCE.replace("exactly these keys", "the keys below plus the requested observation fields")
    instructions += "\n" + PORTRAIT_FIELDS
    if extra is not None:
        instructions += "\n" + extra
    instructions += (
        "\n" + REFERENCE_POSE_GUIDANCE
        + "\nPut the action, decisive contact, hand articulation and visible expression in pose as short "
        "connected sentences. Use portrait for head, eye state and gaze. "
        "Use composition for placement and elements for object appearance. Avoid retelling the pose in those fields. "
        "Record structured overlaps only between existing element IDs."
    )
    if focus == "Emotion & Motion":
        instructions += "\n" + get_focus_template(focus)
    if hand_hint:
        instructions += (
            "\nHand landmarks agree in both image orientations: " + hand_hint
            + " Keep these measured finger states and frame-relative directions in pose. "
            "Use the reference to locate that hand and what it covers."
        )
    return instructions


SKIN_HARDWARE_TRACE = (
    "Follow the outer surface of the visible skin up to the nearest visible hard component. "
    "Identify the nearer skin edge and the level of the metal behind it. If two bare skin edges frame "
    "an open space, look inside that space and name the metal parts that are visibly below those edges. "
    "If the part instead crosses intact skin, trace where it lies over the skin and where the skin stays bare. "
    "Locate these facts relative to the person's facial or body landmarks. "
    'Return exactly one JSON object with the keys {"edge":null,"overlay":null,"recess":null,"attachments":null}. '
    "Write one complete visual sentence or null per key. Use edge for the visible skin boundary, overlay "
    "for which surface partly covers the other, recess for the lower surface and its contents, and "
    "attachments for parts and their visible support. If a relation cannot be seen, or if skin or hardware "
    "is absent, use null. Keep hidden mechanisms and uncertain depth unspecified."
)


SKIN_HARDWARE_READ = (
    "Inspect the principal visible junction of skin, clothing and rigid hardware. "
    + _SKIN_READ_RULES
    + f" Return only JSON. Fill these keys in order: {_SKIN_READ_SCHEMA}."
)


PORTRAIT_READ = (
    "Locate only the eyes actually visible inside this crop. Check the sides of the viewed image and count "
    "distinct eye openings or closed lids. If the second eye is out of sight, mark it hidden. If an object "
    "covers an eye, mark it covered and name the visible object. Write an iris color only for a readable iris. "
    "Separate the orientation of the face from the direction of its visible pupils. If this is an extreme close-up, "
    "describe only the directions supported by visible landmarks. "
    'Return exactly one JSON object with the keys {"head":null,"gaze":null,"left_eye":null,"right_eye":null}. '
    "Use a short visual sentence or null for head and gaze. For each eye use an object with state "
    "(open, narrow, closed, covered or hidden), iris (color or null), and covering (a visible object or null)."
)
