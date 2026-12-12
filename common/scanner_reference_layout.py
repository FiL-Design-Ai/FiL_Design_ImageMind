"""Read spatial landmarks before compiling a photographic prompt."""

import re
from typing import Literal

import numpy as np
from pydantic import Field, ValidationError, ValidationInfo, field_validator, model_validator

from .scanner_garment_grip import GripView
from .scanner_face_expression import SingleEyeExpression, SingleEyeFaceLight
from .scanner_positions import Coord
from .scanner_portrait_review import SpatialRead, roll_sentence
from .scanner_scene_map import DetailID, SHA256, SceneModel, VisualText
from .scanner_scene_review import MaterialLightReview, material_alternative


REFERENCE_LAYOUT_READ = """Inspect the attached image to prepare a single live-action photograph of the scene depicted.
Work from the image only. First trace the visible arrangement, then record physical appearance and light.
Use normalized image coordinates from 0 to 1000, with (0,0) at top-left. For x and y use integers.
Return only this JSON structure:
{"framing":"complete sentence about camera height, angle, visible crop and depth",
 "subjects":[{"id":"unique_name", "name":"the main subject", "box":[0,0,1000,1000],
  "geometry":"complete sentences tracing orientation, visible parts, occlusion or action",
  "axis":{"first":{"name":"the first visible feature","x":400,"y":440},
           "second":{"name":"the second visible feature","x":650,"y":400}},
  "appearance":"complete sentences describing visible features, material and surface response"}],
 "setting":"complete sentences about the immediate setting, foreground and background",
 "ambient":"complete sentences about the shared light, contrast and color",
 "sources":[{"name":"an identifiable light source", "effect":"a full sentence about where its light reaches"}],
 "edges":[{"first":{"name":"the visible landmark at the left end", "x":350,"y":500},
            "second":{"name":"the visible landmark at the right end", "x":610,"y":400},
            "lit_side":"above", "edge":"hard"}]}

Describe an actual camera capture of the people, objects and surroundings at their depicted scale.
Leave artwork style, medium, flat shading and stylization out of every field. Do not call a subject a
miniature or prop unless the image contains independent evidence of a scale model, costume or prop.
Do not repeat the same fact in multiple fields. Keep the number and facing direction of main figures
and objects. Include the important secondary object even when small. If someone is holding an object,
state the visible contact and gesture. If their hand is obscured, keep it obscured. When a face is
visible name the readable expression, gaze, profile features and exposed details such as an ear or iris.
When nearby objects touch or overlap, name both and say how. Carry visible rails, wires, supports,
grips, horizons or ground contact when they define the composition, without inventing hidden portions.

For the first three focal subjects or separate key objects, trace their outer visible bounds, not the
frame itself. For a subject with a clear direction, use axis for two recognizable landmarks that
establish that direction: for example the front face of a vehicle and the farther visible end,
or a nose tip and a visible ear. Use null for axis when there is no reliable pair of visible landmarks.
Use axis names that can stand alone as nouns. Keep both landmarks inside that subject's box.
Put other visible details in geometry. Use a short box
only for a focused subject or important object. Describe sprawling scenery and the background in setting.

Describe real materials where the depicted object and visible finish establish them. Capture small
variations that a camera would see, such as distinct glass reflections, ground contact shadows or
the change in highlights across a curved surface. Describe shape, position, color and sheen alone
for an uncertain mark, seam or coating. Avoid guesses about construction and never list alternative
materials. Preserve conspicuous fantastic details at their visible scale and position. Treat repeated
windows as separate openings with depth. Keep lens effects, props, stains, wetness and dirt grounded
in visible evidence. Describe how the ground and backdrop respond to the same light as the subject.

Use edges only for unmistakable light-to-shadow boundaries. Follow the actual edge on the receiving
surface from one visible landmark to another. Name those landmarks precisely. State which side is lit
(above, below, left, right or null) and whether the edge is hard or soft. Do not reuse a cast shadow
edge as a physical seam. Name actual visible sources in sources only when emission is clear; a colored
band or iris stays surface color without visible evidence of emission. Write the receiving surface and
falloff in effect. When the origin of light is unknown, describe only the visible tonal change in ambient
or edges. Use empty lists if no source or boundary can be identified."""

COMPACT_REFERENCE_READ = """Write compact_reference as the first top-level key in the JSON inventory.
Inspect the physical scene shown. These are visual observations; the program assembles the photograph text.
Keep the medium of the reference in source_medium only.
Use this shape for compact_reference:
{"eye_centers":null,
 "higher_eye":null,
 "observations":{
   "subject":"short noun phrase with an article, naming the actual person or object without naming the type of image",
   "viewpoint":"phrase starting with from or at, or null if unclear",
   "framing":"one sentence describing the actual crop and the subject's placement in the image",
   "vehicle_faces":null,
   "orientation":"one sentence locating visible faces or sides and giving their direction in the frame, or null",
   "moment":"one sentence about visible action, gaze or the positions of facial features, or null",
   "edge_details":[],
   "light_accents":[{"appearance":"noun phrase giving the color and extent of a local highlight, reflection or lit area",
                     "placement":"phrase locating this light effect on a specific receiving surface"}],
   "optical_overlays":[{"appearance":"the color, shape and direction of the visible graphic band",
                        "placement":"phrase locating it where it crosses or obscures a contour"}],
   "features":[{"appearance":"noun phrase naming a distinctive visible thing and what it looks like",
                "placement":"phrase locating that thing on a particular surface or in the frame"}],
   "markings":[],
   "setting":"one sentence about the immediate surroundings, or null if none are visible",
   "ambient_light":"one sentence about the main light and its visible reach or shadows"},
 "contact_and_overlap":null,
 "edges":[]}
Read spatial facts before appearance. Use the viewer's left and right consistently. Record the camera
viewpoint separately from the direction the subject turns or moves. Name visible sides when they define
the viewpoint. Keep head pitch and nose direction separate from gaze.
Before describing a face, locate
the center of each visible eyelid opening or closed eyelid against the edges of the full image. Put the
viewer-left and viewer-right centers in eye_centers in the order [left_y,left_x,right_y,right_x]. Use
coordinates from 0 to 1000 from top left. Use null when either center is hidden. Report higher_eye as
"frame-left", "frame-right", "level" or null if unclear. An eye higher in the frame and a gaze at the
camera can coexist. Reserve orientation for other cues such as the visible side, turn or chin angle.
When a prominent vehicle has a visible front and flank, fill vehicle_faces as an object with subject
(a noun phrase for that vehicle), front and flank. Each point has name, x and y. Find the front using
visible evidence such as headlights or the front windshield. Take front at the center of that face,
and flank at the center of the adjoining side face. Record their full-frame positions from left to right
using the same coordinate system as the eyes. Do not equate front position with travel direction.
Leave vehicle_faces null when the front or flank cannot be identified. With vehicle_faces, leave the
vehicle's left/right direction out of orientation and moment. These fields can still locate other subjects.
Write contact_and_overlap as one or two prose sentences for the visible contact or layering that defines
the image, or null if absent.
Locate the contact within the frame, name what touches what, and follow the edge the fingers hold or
press. For an overlap state which surface interrupts which contour and what remains visible on either
side. A luminous pattern can be visible in an opening or behind an edge, or continue visibly across a
surface. Distinguish those cases by tracing its boundary. Record reflected light on nearby surfaces
separately in light_accents. Do not infer motion, projection, transparency or construction from brightness
alone. Keep the same contact or overlap out of other fields. Preserve each distinctive feature as a
separate entry with its own placement. Scan all four margins. Record identifying objects that continue
to the crop edge, including partly visible clothing, attachments and objects below the main subject,
in edge_details. In a portrait, examine the area below the jaw and beside the neck for visible garments,
accessories or hardware. Identify where they sit and how far their visible features extend. A luminous
part can belong to a real object in the scene even if the image is dark or the object is partly cropped.
Inspect markings on each side of the main subject separately. Give each visible group
of markings or lettering a separate entry in markings, with the surface, size and direction of the rows.
Use the same appearance and placement keys for features, markings and edge_details. For a face,
check the fringe contour, brow posture, eye pattern, lip corners, mouth opening and what is clearly
visible inside it. Describe the muscles or landmarks that show an expression. An open mouth or visible
fangs alone do not identify a snarl. Keep distinct rows of teeth, any visible tongue, and the contour
where skin meets hardware as separate details when they define the portrait.
Put graphic bands that visibly interrupt facial or object contours in optical_overlays, with their
shape, direction and placement. Keep an emitting area on an object separate from colored spots or
reflections falling on a receiving surface. Use only appearance and placement in each list entry.
Keep up to eight features and four entries in each of optical_overlays, light_accents, edge_details and
markings. Choose the most identifying details first. Copy words only
if clearly legible. Put rails, ground contacts or other lines that establish perspective in features.
Use light_accents for smaller areas of different color or brightness. Look for an accent with a different
hue from the ambient field, even when it is faint and only touches a small part of a surface. Record how
much of the named surface the light covers. State light emission or direction only when the image shows it. Keep the color
and position of a highlight separate from the material it falls on. Avoid repeating ambient light in accents.
Only trace sharply visible light-to-shadow boundaries on the same continuous surface in edges using
integer image coordinates from 0 to 1000, starting at top left. A printed marking, text line or garment
contour alone does not establish a shadow boundary. Name both landmarks and give the lit side (above,
below, left, right or null). Each boundary is an object with first and second points (name, x, y),
lit_side and edge set to "hard".
Leave the traced boundaries out of ambient_light. Use [] for empty lists. Keep each field brief.
Describe any uncertain surface by its visible shape, color, location and sheen. Keep one statement per fact.
Omit filler, invented details, camera settings and names of illustration or rendering styles."""

COMPACT_FACE_DETAIL_READ = """Check the face in the full reference and the two enlarged crops of that same image.
Return JSON with hairline, eyes, mouth and expression. Use a short English sentence or null per key.
Hairline records strands across the forehead, especially the line of a visible fringe. Eyes records the visible
shape, size, color and layers of a pattern in the eyes. Keep graphics crossing the face out of that field.
Mouth records the lip opening, which teeth and visible internal surfaces can be seen, and where any long teeth
project. Inspect the bottom of the opening for the visible tongue separately from the lower teeth. Expression
records only the posture of the brows, visible lids and the corners of the lips. Teeth or a large mouth opening
alone do not establish tension. Keep light, surrounding props and guesses about what is hidden out of these fields."""

SINGLE_EYE_CROP_READ = """Check the main face against the literal picture borders.
Image 1 is the complete picture. Image 2 is a strip from the LEFT border of image 1. Image 3 is a
strip from the RIGHT border of image 1. Use the outer edge of each strip to check if the border
passes through facial skin and interrupts facial features. A border crossing only background,
hair or clothes does not cut the face. Never use the inner edge of either strip as a picture
border. Use image 1 to assess the top and bottom borders and to count visible eyelids. A fragment
of skin, eyebrow, eyeliner or lashes is not a second visible eye.

Look closely at the visible eye in image 1 or the optional fourth image, a detail from the upper
part of the frame. Classify the aperture by how much of the eyeball can
be seen between the lids. A slit with just a thin band of visible eye, or a lid that hides most of
the iris, is narrowed even if it is partly open. Use open for a broadly exposed eyeball; closed
for lids that meet. Ignore the size of the lashes, eyeliner or surrounding makeup.

Only when the border cuts the face and leaves one readable eye, return a JSON object with key
crop. Its keys are edge (left, right, top or bottom in image 1), landmarks (a list naming the facial
parts touching the original border, chosen from forehead, temple, eyebrow, eyelid, nose, cheek,
mouth, and chin), and eyelid (open, narrowed, closed or null if unclear). Otherwise return
{"crop":null}. Output JSON only."""

SINGLE_EYE_COMPOSITION_READ = """Measure the framing of the partially visible main face in this full image.
Use viewer directions and normalized picture coordinates: x runs from 0 at the left edge to 1000
at the right, and y from 0 at the top to 1000 at the bottom. Place the points by comparing their
positions with the full width and height. Do not zoom the image or complete anything offscreen.
Return only this JSON object:
{"face_box":[left,top,right,bottom],"eye":{"x":integer,"y":integer},"nose":null,"mouth":null,
 "view":null,"headroom":null,"setting":null,"hair":null,"shoulder":null}

face_box bounds only the visible facial area from forehead to chin. Exclude hair, ears, neck and
shoulders. Use the actual frame edge as a bound if it cuts that area. eye is the center of the
one visible eyelid opening or closed lid; ignore lashes and eyeliner. Use the same point object
for the nose tip and the center of the visible mouth. Leave either null if uncertain.
Read view from the planes of the nose, cheek and chin that are still inside the crop. State whether
the camera shows mostly the front of the face or clearly sees it from the side. Use the visible
nostril shapes and nose projection to distinguish a nearly frontal portrait from a profile. Describe
any tilt only when its visual cue is clear. Use null if unreliable; a border hiding one side of the
face is insufficient evidence of a three-quarter view, profile, or camera height.
Headroom is one short sentence about the brow, forehead and hair actually visible above the eye
and what meets the top border. Setting is one short sentence locating any visible background beside
the head and shoulder, including where it reaches the frame edge. Use null when nothing is visible.
Give hair and shoulder one short sentence each, stating where they fill the frame and roughly
how much space they occupy. Trace the visible shoulder contour from the neck outward, specifying
the viewer side and where it meets the frame. Distinguish bare skin from a garment; do not use
a collar as the shoulder. State any clear overlap with hair or an ear.
Report the layout of the whole original image, not just details near the face. Use numbers, not
strings, for coordinates and include no keys outside the JSON object above."""

SINGLE_EYE_SHOULDER_READ = """Image 1 is the whole portrait; image 2 enlarges its lower part.
Read only the shoulder contour in the second image. Find where the silhouette broadens from the
neck into the upper arm. Check the left and right sides separately against the background.
Hair, a collar, clothing at the neck or a patch of color do not on their own establish a shoulder.
Return only {"shoulder":null} if no shoulder contour is clear. Otherwise return {"shoulder":"one
short sentence placing the visible shoulder on the viewer's left or right in the full frame and
giving the visible coverage and overlap with hair or clothing"}. Use viewer directions, not the
person's anatomical left or right."""

SINGLE_EYE_ANGLE_READ = """Image 1 is the full picture. Image 2, if present, enlarges the same face.
Read the visible geometry of the face from the nose, cheek and jaw. The image edge cuts the face:
a hidden far eye or ear does not establish a head turn. Check whether the nose visibly projects
across the cheek into background, or whether the nostrils and front plane of the nose are visible
inside the image. Never treat a frame edge as the silhouette of the nose. Only report an apparent
view when a visible contour supports it. Return only this JSON:
{"turn":null,"pitch":null,"cue":null}
turn is front, slight_left, slight_right, three_quarter_left, three_quarter_right, profile_left,
profile_right, or null. Use viewer directions. pitch is above, below, level, or null. For pitch use
visible underside or upper surfaces of the nose and chin, not the height of the eye in the frame.
cue is a short sentence naming the actual contours that support the values, or null."""

_DRAFT_STYLE = re.compile(r"\b(?:stylized|cgi|anime(?:-style)?|low[- ]poly|computer[- ]generated|digital portrait|"
                          r"illustrated|illustration|3d render(?:ing)?)\b", re.I)
_GRIP_SIDE_PREFIX = re.compile(r"^(?:at frame-(?:left|right)|on the (?:left|right) side of (?:the )?(?:image|frame))\b[\s,]+", re.I)

LOCAL_LIGHT_READ = """Image 1 is the full scene. Image 2 is a crop from that same image.
Check whether the indicated patch contains a local reflection or light accent on a visible surface.
Compare it with nearby areas of that same surface. A colored object, pigment, lettering or color
noise by itself is insufficient. Report the visible color, small extent and exact location on the
receiving surface, with sides in the full image. Do not guess its source or material. Return only
JSON with one key accent, null when uncertain, otherwise an object with appearance (noun phrase)
and placement (phrase locating it on the surface)."""

GRIPPED_LAYER_READ = """Inspect the contact between the hand and the garment and the light immediately beside it.
Image 1 is the full reference. Image 2 enlarges the middle of the same frame and image 3 enlarges the
lower part. Use image 1 for the framing, pose and left or right. Use the close views for the edges of
the fabric, what they cover, and the light on the hand. Apply the compact description schema above;
return only its inner object, without the compact_reference key or any additional inventory fields.
Also include gripped_layer with the keys hand_contact, layer_boundary, and hand_light, each a short
complete sentence. Use null for gripped_layer if the contact, layer boundary, or the hand's lighting is
not clearly visible. Inspect these in order before filling the remaining fields:
1. Follow the visible forearm to the hand. Locate the point where finger shapes close on the garment
   edge. Name visible fingers, thumb, folds and the direction the cloth is drawn only when supported.
2. Trace the garment edge from the grasp. Distinguish the exposed surface on one side from the cloth
   covering the other. When a luminous design stops at an opaque edge, locate its lines exclusively
   on the exposed surface and describe the covering fabric as an intact dark surface. Describe any
   visible surface between the lines. Guess neither hidden construction nor a projection.
3. Compare the back of the hand and knuckles with the fingertips nearest the emitter. Separate the
   bright source from its weaker reflected color on the skin or cloth. Preserve visible skin tone,
   shaded fingers and small highlights. If the hand is dim, write the limited reflected light and the
   remaining darker skin planes so the diffuse blue cast stays much dimmer than the luminous lines.
Keep hand and cloth interaction, layer placement and hand lighting only in gripped_layer. Describe
any other visible light in ambient_light and light_accents. Leave contact_and_overlap null for this
grip. Never return the garment's own edge or the boundary of the luminous design as a shadow in edges.
Preserve the visible expression, other features and background and leave their uncertain materials unspecified."""


def contrasting_accent_region(rgb: np.ndarray) -> tuple[str, tuple[int, int, int, int]] | None:
    """Nominate a small opposite-hue patch for inspection, without classifying it as light."""
    height, width = rgb.shape[:2]
    if height < 12 or width < 12:
        return None
    red, blue = rgb[..., 0].astype(np.int16), rgb[..., 2].astype(np.int16)
    gap = red - blue
    warm = (gap > 30) & (red >= 70)
    cool = (gap < -30) & (blue >= 70)
    if cool.mean() >= .45 and .003 <= warm.mean() <= .15:
        hue, strength = "warm", np.where(warm, gap, 0)
    elif warm.mean() >= .45 and .003 <= cool.mean() <= .15:
        hue, strength = "cool", np.where(cool, -gap, 0)
    else:
        return None

    patch_width, patch_height = round(width * .32), round(height * .28)
    candidates = ((x, y) for y in np.linspace(0, height - patch_height, 7, dtype=int)
                  for x in np.linspace(0, width - patch_width, 7, dtype=int))
    x, y = max(candidates, key=lambda point: strength[point[1]:point[1] + patch_height,
                                                      point[0]:point[0] + patch_width].sum())
    region = (round(1000 * x / width), round(1000 * y / height),
              round(1000 * (x + patch_width) / width), round(1000 * (y + patch_height) / height))
    return hue, region


class ReferencePoint(SceneModel):
    name: VisualText
    x: Coord
    y: Coord


class ReferenceAxis(SceneModel):
    first: ReferencePoint
    second: ReferencePoint

    @model_validator(mode="after")
    def separated_landmarks(self):
        if self.first.name.casefold() == self.second.name.casefold() or self.first.x == self.second.x:
            raise ValueError("The axis needs distinct horizontally separated landmarks.")
        return self


class ReferenceSubject(SceneModel):
    id: DetailID
    name: VisualText
    box: list[Coord] = Field(min_length=4, max_length=4)
    geometry: VisualText
    axis: ReferenceAxis | None = None
    appearance: VisualText

    @field_validator("box")
    @classmethod
    def ordered_bounds(cls, box):
        left, right = sorted((box[0], box[2]))
        top, bottom = sorted((box[1], box[3]))
        if left >= right or top >= bottom:
            raise ValueError("The subject bounds must be ordered.")
        return [left, top, right, bottom]

    @field_validator("axis", mode="before")
    @classmethod
    def reliable_axis(cls, value, info: ValidationInfo):
        box = info.data.get("box")
        if value is None or box is None:
            return None
        try:
            axis = ReferenceAxis.model_validate(value)
        except ValueError:
            return None
        left, top, right, bottom = box
        return axis if all(left - 40 <= p.x <= right + 40 and top - 40 <= p.y <= bottom + 40
                           for p in (axis.first, axis.second)) else None


class LightEdge(SceneModel):
    first: ReferencePoint
    second: ReferencePoint
    lit_side: Literal["above", "below", "left", "right"] | None = None
    edge: Literal["hard", "soft"]
    measured: bool = Field(default=False, exclude_if=lambda value: not value)

    @model_validator(mode="after")
    def separated_landmarks(self):
        if (self.first.name.casefold() == self.second.name.casefold()
                or max(abs(self.first.x - self.second.x), abs(self.first.y - self.second.y)) < 25):
            raise ValueError("The light edge needs distinct landmarks.")
        return self


class LightSource(SceneModel):
    name: VisualText
    effect: VisualText


class PositionedObservation(SceneModel):
    appearance: VisualText
    placement: VisualText

    def description(self) -> str:
        return f"{self.appearance.rstrip('.!?')} {self.placement.rstrip('.!?')}"


class LocalLightRead(SceneModel):
    accent: PositionedObservation | None

    @model_validator(mode="after")
    def grounded_appearance(self):
        if self.accent and (_DRAFT_STYLE.search(self.accent.description())
                            or material_alternative(self.accent.description())):
            raise ValueError("The accent must describe one visible light effect.")
        return self


class VehicleFaces(SceneModel):
    subject: VisualText
    front: ReferencePoint
    flank: ReferencePoint

    def orientation(self) -> str | None:
        horizontal_gap = self.front.x - self.flank.x
        if abs(horizontal_gap) < 35 or self.front.name.casefold() == self.flank.name.casefold():
            return None
        front, flank = ("right", "left") if horizontal_gap > 0 else ("left", "right")
        subject = self.subject.rstrip(".!?")
        return f"The front of {subject} faces the camera on frame-{front}, with its visible flank extending to frame-{flank}"


class PortraitFramePoint(SceneModel):
    x: Coord
    y: Coord


_FRAME_FRACTIONS = (
    (50, "one-twentieth"), (120, "one-eighth"), (155, "one-sixth"),
    (250, "one-quarter"), (333, "one-third"), (500, "half"),
    (667, "two-thirds"), (750, "three-quarters"),
    (833, "five-sixths"), (875, "seven-eighths"), (950, "nineteen-twentieths"),
)


def _frame_fraction(value: int) -> str:
    return min(_FRAME_FRACTIONS, key=lambda fraction: abs(value - fraction[0]))[1]


def _frame_distance(value: int) -> str:
    fraction = _frame_fraction(value)
    return "halfway" if fraction == "half" else f"{fraction} of the way"


class SingleEyeAngle(SceneModel):
    turn: Literal["front", "slight_left", "slight_right", "three_quarter_left", "three_quarter_right",
                  "profile_left", "profile_right"] | None = None
    pitch: Literal["above", "below", "level"] | None = None
    cue: VisualText | None = None

    def description(self) -> str | None:
        if not re.search(r"\b(?:nose|nostrils?|cheeks?|chin|jaw(?:line)?)\b", self.cue or "", re.I):
            return None
        view = {
            "front": "a nearly frontal view",
            "slight_left": "a nearly frontal view with the face turned slightly toward frame-left",
            "slight_right": "a nearly frontal view with the face turned slightly toward frame-right",
            "three_quarter_left": "a three-quarter view toward frame-left",
            "three_quarter_right": "a three-quarter view toward frame-right",
            "profile_left": "a profile view toward frame-left",
            "profile_right": "a profile view toward frame-right",
        }.get(self.turn)
        height = {"above": "The face is seen slightly from above", "below": "The face is seen slightly from below",
                  "level": "The face is seen approximately at eye level"}.get(self.pitch)
        return " ".join(_sentence(text) for text in (f"The camera sees {view}" if view else None, height) if text) or None


class SingleEyeComposition(SceneModel):
    face_box: list[Coord] = Field(min_length=4, max_length=4)
    eye: PortraitFramePoint
    nose: PortraitFramePoint | None = None
    mouth: PortraitFramePoint | None = None
    view: VisualText | None = None
    headroom: VisualText | None = Field(default=None, exclude_if=lambda value: value is None)
    setting: VisualText | None = Field(default=None, exclude_if=lambda value: value is None)
    angle: SingleEyeAngle | None = Field(default=None, exclude_if=lambda value: value is None)
    hair: VisualText | None = None
    shoulder: VisualText | None = None

    @model_validator(mode="before")
    @classmethod
    def omit_provider_layout_summary(cls, value):
        if isinstance(value, dict) and "layout" in value:
            return {key: item for key, item in value.items() if key != "layout"}
        return value

    @model_validator(mode="after")
    def eye_inside_visible_face(self):
        left, top, right, bottom = self.face_box
        if not (left <= self.eye.x <= right and top <= self.eye.y <= bottom and left < right and top < bottom):
            raise ValueError("The visible eye must be within the face bounds.")
        return self

    def layout(self) -> str:
        left, top, right, bottom = self.face_box
        if self.headroom and 100 <= self.eye.y <= 300:
            eye_height = f"The space above the eye takes up about {_frame_fraction(self.eye.y)} of the frame"
        else:
            eye_height = f"The eye sits about {_frame_distance(self.eye.y)} down the frame"
        eye = f"The eye sits about {_frame_distance(self.eye.x)} across from the left edge"
        side = None
        if 370 <= left <= 570 and right >= 965:
            side = "right"
        elif left <= 35 and 430 <= right <= 630:
            side = "left"
        near_mid_height = 430 <= bottom <= 570
        horizontal = f"The visible face fills roughly the upper {side} quarter of the picture" if (
            side and top <= 130 and near_mid_height
        ) else None
        if self.shoulder and near_mid_height:
            extent = "From the chin near mid-height, the picture continues down the neck to the visible shoulder"
        else:
            extent = f"The chin ends about {_frame_distance(bottom)} down the frame"
        mouth = f"The smile sits about {_frame_distance(self.mouth.y)} down the frame" if self.mouth else None
        cues = (horizontal, extent, self.headroom, eye_height, eye, mouth, self.hair, self.shoulder, self.setting)
        return " ".join(_sentence(text) for text in cues if text)


class SingleEyeCrop(SceneModel):
    edge: Literal["left", "right", "top", "bottom"]
    landmarks: list[Literal["forehead", "temple", "eyebrow", "eyelid", "nose", "cheek", "mouth", "chin"]] = Field(
        default_factory=list, max_length=8,
    )
    eyelid: Literal["open", "narrowed", "closed"] | None = None
    composition: SingleEyeComposition | None = Field(default=None, exclude_if=lambda value: value is None)
    expression: SingleEyeExpression | None = Field(default=None, exclude_if=lambda value: value is None)
    face_light: SingleEyeFaceLight | None = Field(default=None, exclude_if=lambda value: value is None)

    def description(self) -> str:
        crop = f"The face is cropped by the {self.edge} edge of the frame"
        parts = list(dict.fromkeys(self.landmarks))
        if self.composition:
            parts = [part for part in parts if part in ("nose", "mouth")]
        if parts:
            names = parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"
            crop += f", which cuts through the {names}"
        state = {"open": "open", "narrowed": "narrowed in a squint", "closed": "closed"}.get(self.eyelid)
        if self.expression and self.eyelid != "closed":
            if self.expression.lid in ("half_lidded", "narrowed"):
                state = "half-lidded" if self.expression.lid == "half_lidded" else "narrowed at the lids"
        return f"{crop}. Only one eye is visible" + (f", and it is {state}" if state else "")


class SingleEyeCropRead(SceneModel):
    crop: SingleEyeCrop | None


class SingleEyeShoulderRead(SceneModel):
    shoulder: VisualText | None


class StoredSingleEyeCrop(SceneModel):
    observation_sha256: SHA256
    crop: SingleEyeCrop


class ReferenceObservations(SceneModel):
    subject: VisualText
    viewpoint: VisualText | None = None
    framing: VisualText
    vehicle_faces: VehicleFaces | None = Field(default=None, exclude_if=lambda value: value is None)
    orientation: VisualText | None = None
    moment: VisualText | None = None
    features: list[PositionedObservation] = Field(max_length=8)
    markings: list[PositionedObservation] = Field(default_factory=list, max_length=4)
    edge_details: list[PositionedObservation] = Field(default_factory=list, max_length=4)
    setting: VisualText | None = None
    ambient_light: VisualText
    light_accents: list[PositionedObservation] = Field(default_factory=list, max_length=4)
    optical_overlays: list[PositionedObservation] = Field(default_factory=list, max_length=4, exclude_if=lambda value: not value)


class GrippedLayer(SceneModel):
    hand_contact: VisualText
    layer_boundary: VisualText
    hand_light: VisualText
    grip_position: GripView | None = Field(default=None, exclude_if=lambda value: value is None)
    grid_pitch_per_mille: int | None = Field(default=None, ge=15, le=45, exclude_if=lambda value: value is None)


class CompactFaceDetail(SceneModel):
    hairline: VisualText | None = None
    eyes: VisualText | None = None
    mouth: VisualText | None = None
    expression: VisualText | None = None


class CompactReference(SceneModel):
    observations: ReferenceObservations | None = Field(default=None, exclude_if=lambda value: value is None)
    photograph: VisualText | None = Field(default=None, exclude_if=lambda value: value is None)
    details: VisualText | None = Field(default=None, exclude_if=lambda value: value is None)
    lighting: VisualText | None = Field(default=None, exclude_if=lambda value: value is None)
    edges: list[LightEdge] = Field(default_factory=list, max_length=3)
    higher_eye: Literal["frame-left", "frame-right", "level"] | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )
    eye_centers: list[Coord] | None = Field(default=None, exclude_if=lambda value: value is None)
    contact_and_overlap: VisualText | None = Field(default=None, exclude_if=lambda value: value is None)
    gripped_layer: GrippedLayer | None = Field(default=None, exclude_if=lambda value: value is None)
    face_detail: CompactFaceDetail | None = Field(default=None, exclude_if=lambda value: value is None)

    @field_validator("eye_centers", mode="before")
    @classmethod
    def reliable_eye_centers(cls, value):
        return SpatialRead(eye_centers=value).eye_centers

    @field_validator("higher_eye", "contact_and_overlap", mode="wrap")
    @classmethod
    def optional_geometry(cls, value, validate, info):
        if info.field_name == "contact_and_overlap" and isinstance(value, dict):
            value = value.get("boundary")
        try:
            return validate(value)
        except ValidationError:
            return None

    @model_validator(mode="after")
    def coherent_capture(self):
        if self.observations is None and not all((self.photograph, self.details, self.lighting)):
            raise ValueError("The compact reference needs observations or the saved prose fields.")
        text = self.model_dump_json()
        if _DRAFT_STYLE.search(text) or material_alternative(text):
            raise ValueError("The compact reference must describe a physical scene coherently.")
        return self


class StoredCompactReference(SceneModel):
    observation_sha256: SHA256
    reading: CompactReference
    material_light: MaterialLightReview | None = Field(default=None, exclude_if=lambda value: value is None)


class ReferenceLayout(SceneModel):
    framing: VisualText
    subjects: list[ReferenceSubject] = Field(min_length=1, max_length=7)
    setting: VisualText
    ambient: VisualText
    sources: list[LightSource] = Field(default_factory=list, max_length=6)
    edges: list[LightEdge] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def coherent_capture(self):
        if len({item.id for item in self.subjects}) != len(self.subjects):
            raise ValueError("Repeated subjects in the reference layout.")
        text = self.model_dump_json()
        if _DRAFT_STYLE.search(text) or material_alternative(text):
            raise ValueError("The reference layout must describe a physical scene coherently.")
        return self


class StoredReferenceLayout(SceneModel):
    observation_sha256: SHA256
    layout: ReferenceLayout


def measure_light_edges(layout: ReferenceLayout | CompactReference, rgb: np.ndarray) -> None:
    """Snap a nominated hard boundary to a continuous local luminance change."""
    if not layout.edges:
        return
    luminance = rgb @ np.array([.2126, .7152, .0722], dtype=np.float32)
    height, width = luminance.shape
    offset = max(2, round(height * .009))
    for edge in layout.edges:
        left, right = sorted((edge.first, edge.second), key=lambda p: p.x)
        if edge.edge != "hard" or right.x - left.x < 130:
            continue
        # Ignore the two endpoint regions, where a silhouette or other feature can cross the shadow.
        along = np.linspace(.10, .90, 25)
        xs = np.rint((left.x + along * (right.x - left.x)) * (width - 1) / 1000).astype(int)
        dy = np.arange(-150, 151, 5)
        starts, ends = np.broadcast_arrays((left.y + dy)[:, None], (right.y + dy)[None, :])
        ys = np.rint((starts[..., None] * (1 - along) + ends[..., None] * along) * (height - 1) / 1000).astype(int)
        above = luminance[np.clip(ys - offset, 0, height - 1), xs]
        below = luminance[np.clip(ys + offset, 0, height - 1), xs]
        difference = above - below
        contrast = np.median(difference, axis=-1)
        continuity = np.mean((difference * np.sign(contrast)[..., None]) >= 12, axis=-1)
        permitted = (continuity >= .70) & (starts >= 0) & (ends >= 0) & (starts <= 1000) & (ends <= 1000)
        distance = np.abs(starts - left.y) + np.abs(ends - right.y)
        score = np.where(permitted, np.abs(contrast) * continuity - .03 * distance, -np.inf)
        i, j = np.unravel_index(np.argmax(score), score.shape)
        if score[i, j] < 20:
            continue
        # A corrected slope belongs to the visible boundary; the named landmarks came from the earlier estimate.
        edge.measured = True
        left.y, right.y = int(starts[i, j]), int(ends[i, j])
        edge.lit_side = "above" if contrast[i, j] > 0 else "below"


def _sentence(text: str) -> str:
    return text[0].upper() + text[1:].rstrip(".?!") + "."


def _position(subject: ReferenceSubject) -> str:
    left, top, right, bottom = subject.box
    center_x = (left + right) / 2
    horizontal = ("at frame-left" if center_x < 375 else "at frame-right" if center_x > 625
                  else "slightly left of center" if center_x < 465 else "slightly right of center" if center_x > 535
                  else "near the center of the frame")
    details = []
    if top > 80 and bottom < 920 and right - left < 300 and bottom - top < 360:
        details.append("small in the frame")
    elif right - left > 620 or bottom - top > 750:
        details.append("filling most of the frame")
    if top <= 35:
        details.append("reaching the top edge")
    if bottom >= 965:
        details.append("continuing to the bottom edge")
    return _sentence(f"{subject.name} is {horizontal}" + (", " + " and ".join(details) if details else ""))


def _axis_text(axis: ReferenceAxis) -> str:
    left, right = sorted((axis.first, axis.second), key=lambda p: p.x)
    return _sentence(f"{left.name} sits to the left of {right.name} as seen in the frame")


def _edge_text(edge: LightEdge, width: int, height: int) -> str | None:
    left, right = sorted((edge.first, edge.second), key=lambda p: p.x)
    dx, dy = (right.x - left.x) * width, (right.y - left.y) * height
    unchecked = edge.edge == "hard" and not edge.measured
    if abs(dx) < abs(dy) * .25:
        if unchecked and edge.lit_side in ("above", "below"):
            return None
        start, end = sorted((edge.first, edge.second), key=lambda p: p.y)
        path = f"runs nearly vertically from {start.name} down to {end.name}"
    elif abs(dy) < abs(dx) * .13:
        if unchecked and edge.lit_side in ("left", "right"):
            return None
        path = f"runs nearly horizontally from {left.name} to {right.name}"
    else:
        slope = "rises" if dy < 0 else "falls"
        if edge.measured:
            path = f"{slope} diagonally from left to right across the subject"
        else:
            path = f"{slope} diagonally from {left.name} on the left toward {right.name} on the right"
    side = {"above": "above it", "below": "below it", "left": "to its left", "right": "to its right"}.get(edge.lit_side)
    return _sentence(f"A {edge.edge} edge of light {path}" + (f", with the brighter area {side}" if side else ""))


def _credible_edges(layout: ReferenceLayout | CompactReference) -> list[LightEdge]:
    measured = [edge for edge in layout.edges if edge.measured]
    if not measured:
        return layout.edges
    # A model-suggested hard edge in the same part of the frame can be a mistaken trace of the measured edge.
    def covers_same_span(edge: LightEdge, checked: LightEdge) -> bool:
        left, right = sorted((edge.first.x, edge.second.x))
        a, b = sorted((checked.first.x, checked.second.x))
        midpoint = (edge.first.y + edge.second.y) / 2
        checked_midpoint = (checked.first.y + checked.second.y) / 2
        overlap = min(right, b) - max(left, a)
        return overlap >= min(100, (right - left) / 2) and abs(midpoint - checked_midpoint) <= 235

    return [edge for edge in layout.edges if edge.measured or edge.edge == "soft"
            or not any(covers_same_span(edge, checked) for checked in measured)]


def _edge_fragments(layout: ReferenceLayout | CompactReference, width: int, height: int, *,
                    measured_only: bool = False) -> list[dict[str, str]]:
    return [
        {"field": f"reference.light_edge_{i}", "text": text}
        for i, edge in enumerate(_credible_edges(layout), start=1)
        if (not measured_only or edge.measured) and (text := _edge_text(edge, width, height))
    ]


def _positioned_sentence(introduction: str, observations: list[PositionedObservation]) -> str | None:
    phrases = list(dict.fromkeys(item.description() for item in observations))
    if not phrases:
        return None
    if len(phrases) == 1:
        return f"{introduction} {phrases[0]}"
    return f"{introduction} {', '.join(phrases[:-1])} and {phrases[-1]}"


def compact_reference_fragments(reference: CompactReference, width: int, height: int, *,
                                keep_viewpoint: bool = True,
                                expression: SingleEyeExpression | None = None,
                                skin_interface: bool = False) -> list[list[dict[str, str]]]:
    roll = roll_sentence(reference.eye_centers, width, height)
    if not roll and reference.higher_eye in ("frame-left", "frame-right"):
        roll = f"The line between the eyes rises diagonally toward {reference.higher_eye}"
    contact = ("reference.contact_and_overlap", reference.contact_and_overlap)
    if reading := reference.observations:
        subject = reading.subject.rstrip('.!?')
        if skin_interface:
            subject = re.sub(r"\bfemale cyborg\b", "woman", subject, count=1, flags=re.I)
            subject = re.sub(r"\bmale cyborg\b", "man", subject, count=1, flags=re.I)
            subject = re.sub(r"\bcyborg (?=(?:woman|man|person)\b)", "", subject, count=1, flags=re.I)
        opening = f"A live-action photograph of {subject}"
        if reading.viewpoint and keep_viewpoint:
            opening += f" {reading.viewpoint.rstrip('.!?')}"
        features = reading.features
        moment = reading.moment
        ambient = reading.ambient_light
        overlays = reading.optical_overlays
        accents = reading.light_accents
        surface = None
        face_detail = reference.face_detail
        if skin_interface:
            if moment:
                moment = re.sub(r"\b(?:an?|the) (?:wide,? )?(?:aggressive|snarling) expression with\s+", "", moment, flags=re.I)
            # Older maps may have stored an occluding graphic under lighting.
            graphic = re.compile(r"\b(?:glitch|scanlines?|graphic overlay|chromatic aberration)\b", re.I)
            if not overlays:
                overlays = [accent for accent in accents if graphic.search(accent.appearance)]
            accents = [accent for accent in accents if not graphic.search(accent.appearance)]
            if ambient:
                ambient = re.sub(r"\bintense,? (?=(?:multi[- ]?colou?red )?neon)", "", ambient, count=1, flags=re.I)
                ambient = re.sub(r"\bhigh.contrast (?=reflections?\b)", "", ambient, flags=re.I)
            surface = ("Fine skin texture remains visible beside the hard edges of the hardware. "
                       "Light rolls into shadow across the skin, with narrow highlights along the reflective edges")
            if moment and re.search(r"\bmouth (?:is )?(?:wide )?open\b", moment, re.I):
                surface += ". The interior of the open mouth falls into shadow"
        if expression:
            replaced = [
                pattern for observed, pattern in (
                    (expression.eye_makeup, r"eyeliner|eye[- ]?shadow|eye makeup"),
                    (expression.lip_finish, r"lipstick|lip gloss|lip colou?r"),
                ) if observed
            ]
            features = [feature for feature in features if not any(
                re.search(rf"\b(?:{pattern})\b", feature.appearance, re.I) for pattern in replaced
            )]
        vehicle_orientation = reading.vehicle_faces.orientation() if reading.vehicle_faces else None
        if layer := reference.gripped_layer:
            position = layer.grip_position.position_description() if layer.grip_position else None
            grip = _GRIP_SIDE_PREFIX.sub("", layer.hand_contact, count=1) if position else layer.hand_contact
            grid = ("A closely spaced cyan lattice of small, individually visible squares follows the uncovered surface. "
                    "Thin luminous lines outline the darker centers" if layer.grid_pitch_per_mille else None)
            contact_fields = [("reference.grip_position", position), ("reference.grip", grip),
                              ("reference.layer_boundary", layer.layer_boundary), ("reference.grid_spacing", grid)]
        else:
            contact_fields = [contact]
        fields = [
            ("frame+subject", opening), ("reference.framing", reading.framing), ("portrait.roll", roll),
            ("reference.orientation", vehicle_orientation or reading.orientation), ("reference.moment", moment),
            ("portrait.expression", face_detail.expression if face_detail else None),
            ("portrait.hairline", face_detail.hairline if face_detail else None),
            ("portrait.eyes", face_detail.eyes if face_detail else None),
            ("portrait.mouth", face_detail.mouth if face_detail else None),
            *contact_fields,
            ("reference.edge_details", _positioned_sentence("The crop also shows", reading.edge_details)),
            ("reference.features", _positioned_sentence("Visible details include", features)),
            ("reference.markings", _positioned_sentence("The visible markings are", reading.markings)),
            ("reference.setting", reading.setting), ("photographic.surface_response", surface), ("lighting", ambient),
            ("lighting.grip", layer.hand_light if layer else None),
            ("lighting.accents", _positioned_sentence("Local light includes", accents)),
            ("reference.optics", _positioned_sentence("Visible optical effects include", overlays)),
        ]
    else:
        fields = [("frame+subject", reference.photograph), ("portrait.roll", roll), contact,
                  ("reference.details", reference.details), ("lighting", reference.lighting)]
    return [[{"field": field, "text": _sentence(" ".join(text.split()))} for field, text in fields if text]
            + _edge_fragments(reference, width, height, measured_only=reference.observations is not None)]


_GENERIC_MOUTH_EXPRESSION = re.compile(
    r"(?:^|(?<=[.!?])\s+)The (?:subject|person|woman|man) (?:is )?"
    r"(?P<smile>smil\w*|grin\w*|laugh\w*)(?: (?P<extent>broadly|slightly|widely|faintly|softly))?"
    r"(?:, (?:revealing|showing|exposing) [\w -]+)?[.!?]",
    flags=re.I,
)
_LIFTED_MOUTH_CORNER = re.compile(
    r"\b(?P<corner>visible (?:mouth corner|corner of the mouth)) (?:is lifted|lifts|curls) (?:upwards?|up)\b",
    flags=re.I,
)


def apply_single_eye_crop(blocks: list[list[dict[str, str]]], crop: SingleEyeCrop) -> None:
    replaced = {"reference.framing", "composition", "portrait.roll", "portrait.left_eye", "portrait.right_eye"}
    composition = crop.composition
    expression = crop.expression
    if composition:
        replaced.update({"reference.orientation", "portrait.head", "portrait.viewpoint"})
    has_mouth_detail = expression and (expression.lip_line or expression.mouth)
    if has_mouth_detail:
        replaced.add("portrait.expression")
    if expression and expression.gaze:
        replaced.add("portrait.gaze")
    broad_smile = False
    for block in blocks:
        block[:] = [part for part in block if part["field"] not in replaced]
        for part in block:
            part["text"] = re.sub(r"\baround (?:the subject's|her|his|their|the|both) eyes\b",
                                  "around the visible eye", part["text"], flags=re.I)
            if has_mouth_detail and part["field"] == "reference.moment":
                broad_smile |= any(
                    match["smile"].lower().startswith(("smil", "grin")) and (match["extent"] or "").lower() in {"broadly", "widely"}
                    for match in _GENERIC_MOUTH_EXPRESSION.finditer(part["text"])
                )
                part["text"] = _GENERIC_MOUTH_EXPRESSION.sub("", part["text"]).strip()
        block[:] = [part for part in block if part["text"]]
    viewpoint = None
    if composition:
        viewpoint = composition.angle.description() if composition.angle else composition.view
        if composition.shoulder and composition.face_box[3] <= 650:
            blocks[0][0]["text"] = blocks[0][0]["text"].replace(
                "A live-action photograph", "A live-action head-and-shoulders portrait", 1,
            )
    framing = [viewpoint, crop.description()]
    if composition:
        framing.append(composition.layout())
    blocks[0].insert(1, {"field": "reference.framing", "text": " ".join(_sentence(text) for text in framing if text)})
    if expression:
        iris = f"The visible iris is {expression.iris}" if expression.iris and crop.eyelid != "closed" else None
        gaze = expression.gaze if crop.eyelid != "closed" else None
        lip_line = expression.lip_line
        if broad_smile and lip_line:
            lip_line = _LIFTED_MOUTH_CORNER.sub(r"\g<corner> hooks sharply up into the cheek", lip_line, count=1)
        details = (iris, gaze, expression.eye_makeup, lip_line, expression.mouth, expression.lip_finish)
        if text := " ".join(_sentence(detail) for detail in details if detail):
            blocks[0].insert(2, {"field": "portrait.visible_expression", "text": text})
    light = crop.face_light or (expression.face_light if expression else None)
    if light:
        text = " ".join(_sentence(detail) for detail in (light.lit_area, light.shadow_area, light.transition) if detail)
        if not text:
            return
        for field in ("lighting.accents", "lighting"):
            for block in blocks:
                for i, part in enumerate(block):
                    if part["field"] == field:
                        block.insert(i + 1, {"field": "lighting.face", "text": text})
                        return
        blocks[-1].append({"field": "lighting.face", "text": text})


def reference_fragments(layout: ReferenceLayout, width: int, height: int) -> list[list[dict[str, str]]]:
    """Carry the validated anchors directly into photographic text."""
    framing = [{"field": "frame+subject", "text": "A live-action photograph."},
               {"field": "reference.framing", "text": _sentence(layout.framing)}]
    surfaces = []
    for subject in layout.subjects:
        field = f"elements.{subject.id}"
        geometry = _position(subject)
        if subject.axis:
            geometry += " " + _axis_text(subject.axis)
        framing.append({"field": f"{field}.placement", "text": geometry + " " + _sentence(subject.geometry)})
        surfaces.append({"field": f"{field}.appearance", "text": _sentence(subject.appearance)})
    surfaces.append({"field": "reference.setting", "text": _sentence(layout.setting)})
    lighting = [{"field": "lighting", "text": _sentence(layout.ambient)}]
    for i, source in enumerate(layout.sources, start=1):
        effect = source.effect
        if re.match(r"^its light\b", effect, re.I):
            effect = re.sub(r"^its light\b", f"Light from {source.name}", effect, count=1, flags=re.I)
        elif re.match(r"^(casts?|emits?|illuminates?|reaches?|reflects?|spills?)\b", effect, re.I):
            effect = f"{source.name} {effect[0].lower() + effect[1:]}"
        lighting.append({"field": f"reference.light_source_{i}", "text": _sentence(effect)})
    return [framing, surfaces, lighting + _edge_fragments(layout, width, height)]
