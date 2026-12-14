"""Read the whole frame and overlapping detail views for a single photographic exposure."""

import re

import numpy as np
from pydantic import ConfigDict

from .clean_output import strip_thinking
from .processing import comfy_image_to_rgb_uint8
from .scanner_intent import omit_reference_medium
from .scanner_scene_map import SceneModel, VisualText, parse_scene_json, unpack_model_json


_LAYOUT = """Inspect the full image for the blocking of a single photograph. Return a JSON object with
framing, subject, interaction, expression. Describe only what is visible. Framing locates the lens relative to the
subject, the near side and the far side{framing} Estimate a small subject's share of the frame. Subject gives recognizable silhouette,
clothing and equipment from head to toe including small contrasting shapes. For an object, distinguish the front,
side and top planes one can see. Interaction traces the visible hands, feet and contacts to the shapes they touch.
Read gestures from fingertips, knuckles and wrists and keep the relative heights. Expression gives the brows,
visible eyelids, gaze and mouth. Use null when expression or interaction is inapplicable. Use brief English clauses.
Describe the scene depicted by artwork. Leave out guesses about how it was made."""


_REGION = """Inspect this section of the original. It is an overlapping detail view, not a new
composition. {inspection}paragraph of concrete observations in English. Describe the most distinctive
visible shapes, colors, small carried objects, facial marks or hand contacts and their position in this section.
For a repeated design, trace one row across its carrier: estimate the number of repeats, their width relative
to a familiar adjacent feature, whether the marks or the gaps are brightest, and what is visible between them.
Describe visible depth from overlap, thickness, recess, grain, folds and the way light changes
across a boundary. Compare a bright area with other surfaces under the same ambient light. Report actual
colors, distances in the picture and visible shadow or reflection. Avoid guesses about concealed mechanisms,
light sources, substances, absolute dimensions and body parts outside the crop. Ordinary diffuse highlights
stay the color of the lit surface. A simple drawing may only establish shape. Use 3–5 short sentences."""

DIRECT_PHOTO_LAYOUT = _LAYOUT.format(framing=""", the direction the nose points on the viewer's page, and exactly what the
four borders cut off.""")
DIRECT_PHOTO_REGION = _REGION.format(inspection="Write only a short ")
_PLAIN_LAYOUT = _LAYOUT.format(framing=""" and the direction the nose points on the viewer's page. Trace the outer
silhouette. Report clear space around it. Claim a crop only where a specific part visibly continues through
the actual edge of the full image.""")
_PLAIN_REGION = _REGION.format(inspection="""Inspect the entire patch including its inner edge. Skip blank margins. Write only a short
""")


DIRECT_PHOTO_EXPOSURE = """You are writing the positive caption for one unretouched photograph of the physical
event depicted in this image. You see the entire original frame again. The supplied notes are fallible observations
from it. Check them against the image. Resolve disagreements visually; omit guesses. Produce JSON with exactly
three English text fields: shot, physical_scene, exposure. Together they are one self-contained caption.

shot: Open on the physical subject in its surroundings and the decisive instant. Locate the camera using the surfaces
visible to it, area occupied, borders and free space. For people preserve the viewer's left/right direction of the
nose, head pitch, gaze and expression separately, hand contacts and pose. Name the visible gear and clothing that
establish the silhouette. Use the actual subject scale, including miniatures, adults, creatures and buildings.
Keep a fantastical scene literal. A drawing depicts a subject that can be photographed at that scale.

physical_scene: Describe how the distinctive feature actually appears in a photograph in this shot. Connect each
material to its owner. Keep its base color, separate layers, thickness, fine spacing and the neighboring edge
that hides or touches it. For bright repeating detail, preserve relative scale and the order of solid dark and
bright parts. Keep the color and brightness even when the substance is unknown. A bright painted or wooden
surface in normal illumination keeps its material finish. Separate solid structure from the bright space behind it.
Translate outlines in an image with no material information into the shapes of tangible subjects. Preserve their
scale against one another. Where color is unspecified keep a restrained, physically plausible material palette.
For a living subject record natural transitions of skin, hair and cloth that the camera can resolve from this distance.
Include the foreground and far surfaces and how either occludes the subject. Preserve an unadorned background.

exposure: Describe the existing light across both subject and setting in one exposure. Ground the subject through
the shared direction and softness of highlights and shadows, contact, movement and reflected ambient color.
At a local light, identify visible falloff and which surface receives it. Give an ordinary surface directional
shading if that explains its brightness. For line art with no indicated light, use plausible diffuse directional
light for the entire physical subject. Keep an airborne subject airborne. Preserve neutral or dark surfaces
outside a small colored light. Write affirmative photographic prose with specific nouns. No art criticism,
camera brands, quality tags, instructions, frame borders added as graphic elements or commentary. Describe a pattern
in terms of its visible lines, spacing, backing and how it conforms to the surface, even if a note calls it a
wireframe or digital overlay. State each
observation once, giving the defining feature more space than generic scenery."""


class PhotoObservations(SceneModel):
    model_config = ConfigDict(strict=True, extra="ignore")


class DirectPhotoLayout(PhotoObservations):
    framing: VisualText
    subject: VisualText
    interaction: VisualText | None = None
    expression: VisualText | None = None


class DirectPhotoExposure(PhotoObservations):
    shot: VisualText
    physical_scene: VisualText
    exposure: VisualText


PHOTO_CAPTION = """Write the actual positive prompt for one live-action photograph in English. You have observations
of a reference, including its shot, regional details and tentative description. Your job is to realize the depicted
subject in the physical world. Descriptions of how the source was drawn or rendered are evidence for silhouette and
design only. Give a drawing a subject with physical volume, real materials and real shadows. Keep a plain background
plain. If its surface colors are unspecified, choose plausible natural colors. Keep unusual creatures, devices and
effects intact, in the same position, at the same scale. Name the tangible structure supporting a pattern, its spacing
and what fills its gaps. Use any measured repeat interval and colors to describe density, width and backing in everyday
words. Preserve which parts of an unusual detail are dark solid edges and which are bright recesses. Keep ordinary
reflected light and any actual self-lit features distinct. Retain the actual small gear, gesture, direction of the
face, gaze, expression, crop and placement within the frame. Use a single shared exposure with local material response
at the camera distance. Be specific about the physical features that give skin, hair, cloth, ground and water their
appearance where present. Return JSON with shot, physical_scene and exposure as three concise paragraphs of the
finished caption. Only describe what a spectator would see in the final photograph; omit analysis and production
instructions, invented accessories, camera settings, and source-medium terminology."""


_MESH = re.compile(r"\b(?:grid|mesh|lattice|crosshatch|plaid)\b", re.I)

_GRAPHIC = re.compile(
    r"\b(?:line[- ]art|line drawing|cartoon(?:ish)?|vector (?:art|illustration|graphic)|coloring book|"
    r"unshaded|flat (?:fills|colou?rs))\b", re.I,
)
_STROKES = re.compile(r"\b(?:black|ink|bold|thick) (?:outlines?|lines?|strokes?)\b", re.I)
_FLAT_LIGHT = re.compile(r"\b(?:no|without|lacks?) (?:visible |directional |discernible )?(?:shading|shadows?)\b", re.I)

PHYSICAL_CAPTION = """Write the positive prompt for a color photograph taken on a live-action film set.
Return only JSON with three English strings: shot, physical_scene, exposure.
shot: Begin with the living subject or physical object, its action, camera angle and place in the frame.
Preserve distinctive proportions, visible clothing, expression, gaze, orientation and contacts. Keep creatures
alive at scene scale. Retain the plain setting and its color when present.
physical_scene: Give the subject real anatomy and plausible natural color wherever unspecified. Describe
two or three observable details of living tissue, individual hairs, fabric fibers or surface wear as
appropriate. Show where a soft material bends against a neighboring form. Keep physical surface markings.
exposure: Follow one light from a lit plane through a half-tone to a shadow on an adjacent surface.
Include fine contact shadows and reflected light appropriate to this scene.
The source technique is absent from the photograph. Omit all discussion of graphic strokes, missing
shading, blank paper, rendering, production or instructions. Use concrete, affirmative sentences."""


def photo_framing(frame) -> tuple[str, str, str]:
    """Use margin-aware reads for plain surrounds. Only report measurements for fully clear borders."""
    standard = DIRECT_PHOTO_LAYOUT, DIRECT_PHOTO_REGION, ""
    plain = _PLAIN_LAYOUT, _PLAIN_REGION, ""
    rgb = comfy_image_to_rgb_uint8(frame, max_side=640).astype(np.int16)
    h, w = rgb.shape[:2]
    if min(h, w) < 96:
        return standard
    border = np.concatenate((rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]))
    background = np.median(border, axis=0).astype(np.int16)
    deviation = np.max(np.abs(border - background), axis=1)
    if np.mean(deviation <= 20) < .9:
        return standard
    if deviation.max() > 16:
        return plain
    y, x = np.where(np.max(np.abs(rgb - background), axis=2) > 20)
    if len(x) < h * w * .01:
        return plain
    margins = (x.min() / w, (w - 1 - x.max()) / w, y.min() / h, (h - 1 - y.max()) / h)
    if min(margins) < .025:
        return plain
    sides = ("left", "right", "top", "bottom")
    values = ", ".join(f"{side} {value:.0%}" for side, value in zip(sides, margins, strict=True))
    return _PLAIN_LAYOUT, _PLAIN_REGION, f"Plain background surrounds the entire visible silhouette. Approximate clear margins: {values}."


def photo_caption_context(observations):
    """Translate graphic references without reintroducing paint and lighting notes from the crops."""
    layout = observations["layout"]
    whole = observations["whole_frame"]
    evidence = " ".join((*layout.values(), *whole.values()))
    if not (_GRAPHIC.search(evidence) or (_STROKES.search(evidence) and _FLAT_LIGHT.search(evidence))):
        return PHOTO_CAPTION, observations

    def geometry(text):
        # Preserve the subject even when its only mention shares a clause with a stroke description.
        text = _STROKES.sub("edges", text)
        return " ".join(_GRAPHIC.sub("", text).split())

    return PHYSICAL_CAPTION, {
        "blocking": {key: geometry(value) for key, value in layout.items()},
        "subject_and_setting": geometry(whole["shot"]),
        "forms_and_colors": geometry(whole["physical_scene"]),
    }


def _mesh_frequency(patch):
    """Look for two independent periodic directions in a local contrast spectrum."""
    size = len(patch)
    window = np.hanning(size)
    weighted = (patch - patch.mean()) * window[:, None] * window[None, :]
    power = np.abs(np.fft.rfft2(weighted)) ** 2
    fy = np.fft.fftfreq(size)[:, None] * size
    fx = np.fft.rfftfreq(size)[None, :] * size
    radius = np.hypot(fx, fy)
    valid = (radius >= 4) & (radius <= size / 3)
    total_energy = power.sum()
    power[~valid] = 0
    energy = power.sum()
    if not energy or energy < .09 * total_energy:
        return None
    # Narrow bands produce strong harmonics. Prefer the longest comparable period.
    y, x = np.unravel_index(np.where(power >= .8 * power.max(), radius, np.inf).argmin(), power.shape)
    ax, ay = fx[0, x], fy[y, 0]
    # The second family must be transverse; harmonics of stripes do not make a mesh.
    cross = np.abs(fx * ax + fy * ay) < .42 * radius * radius[y, x]
    other = np.where(cross, power, 0)
    if not other.max():
        return None
    v, u = np.unravel_index(np.where(other >= .8 * other.max(), radius, np.inf).argmin(), other.shape)
    score = other[v, u] / energy
    if score < .019 or other[v, u] < .07 * power[y, x]:
        return None
    horizontal_frequency = max(ax, fx[0, u]) / size
    return score, horizontal_frequency


def measure_described_mesh(region, description: str, full_width: int) -> dict | None:
    if not _MESH.search(description):
        return None
    rgb = comfy_image_to_rgb_uint8(region, max_side=768)
    gray = rgb.mean(axis=2)
    height, width = gray.shape
    best = None
    # Compare overlapping windows at two scales so curvature can vary across a surface.
    for divisor in (2, 3):
        span = min(height, width) // divisor
        if span < 32:
            continue
        for y in np.linspace(0, height - span, 5, dtype=int):
            for x in np.linspace(0, width - span, 5, dtype=int):
                patch = gray[y:y + span, x:x + span]
                # Require repeated contrasting marks, not the spectrum of a smooth gradient or isolated edge.
                if np.percentile(patch, 95) - np.median(patch) < 24:
                    continue
                peak = _mesh_frequency(patch)
                if peak and (best is None or peak[0] > best[0]):
                    best = (*peak, y, x, span)
    if best is None:
        return None
    _, frequency, y, x, span = best
    colors = rgb[y:y + span, x:x + span].reshape(-1, 3)
    brightness = colors.mean(axis=1)
    return {
        "intervals_per_half_frame": round(.5 * full_width * width / region.shape[2] * frequency),
        "typical_rgb": np.median(colors, axis=0).astype(int).tolist(),
        "lightest_decile_rgb": np.median(colors[brightness >= np.percentile(brightness, 90)], axis=0).astype(int).tolist(),
    }


def photo_regions(frame):
    """Cover both ends and the centre, without asking the reader to predict a box."""
    _, height, width, _ = frame.shape
    if min(height, width) < 96:
        return
    if height > width:
        span = (3 * height + 4) // 5
        yield "upper", frame[:, :span]
        yield "lower", frame[:, -span:]
    else:
        span = (3 * width + 4) // 5
        yield "left", frame[:, :, :span]
        yield "right", frame[:, :, -span:]


def compile_direct_photo(photo: DirectPhotoExposure, orientation: str, ratio: str, regions=None) -> str:
    directions = {"portrait": "Vertical", "ultra-tall": "Vertical", "landscape": "Horizontal",
                  "ultra-wide": "Horizontal", "square": "Square"}
    frame = " ".join(filter(None, (directions.get(orientation.lower()), ratio)))
    opening = "A live-action photograph." + (f" {frame} frame." if frame else "")
    materials = omit_reference_medium(photo.physical_scene)
    matches = [(side, data["measurement"]["intervals_per_half_frame"])
               for side, data in (regions or {}).items() if "measurement" in data]
    pattern = _MESH.search(materials)
    if len(matches) == 1 and pattern:
        side, intervals = matches[0]
        materials += (f" In the {side} part of the frame the {pattern.group().lower()} is closely spaced: "
                      f"about {intervals} intervals would fit across half the width of the photograph.")
    return "\n\n".join((f"{opening} {omit_reference_medium(photo.shot)}", materials, omit_reference_medium(photo.exposure)))


def read_direct_photo(answer: str, schema: type[SceneModel]):
    if getattr(answer, "truncated", False):
        raise ValueError("Incomplete photographic observations")
    return parse_scene_json(unpack_model_json(strip_thinking(answer)), schema, allow_singleton_array=True)
