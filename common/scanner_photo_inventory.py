"""Field-level photographic interpretation captured while the image is available."""

import re
from pydantic import StrictBool

from .scanner_evidence_map import assemble, names_element
from .scanner_scene_map import SceneModel, VisualText
from .scanner_physical_reconstruction import observation_sha
from .scanner_scene_map_profiles import PhotographicTreatment, describes_lighting, is_synthetic_medium, valid_light_response
from .scanner_positions import effective_box


SINGLE_PHYSICAL = """Read the attached image for one field in a scene inventory. Return only a flat JSON object with these three fields: {"visible":"a concrete cue in this specific image","depicted":"a short complete sentence about the requested subject","response":null}. For an object, name the subject in depicted, include its color, shape and location, and give one sentence in response about a plausible photographic surface or light interaction grounded in the visible cue. Where material is unclear describe only appearance. Observe the image itself. For a scene-wide question give the answer in depicted and set response to null. Write in English. An illustration depicts a physical scene: describe what a person standing there would see. Do not add people, furnishings, camera gear or lettering. Never output a complete prompt."""

GEMINI_PHOTOGRAPHIC = """
For a photograph of a person, ground the subject in the visible individual before naming their role or outfit. Name the woman or man when clear, and give the visible hair length, shape and color in subject. In portrait.expression report whether the lips separate, whether teeth show, and how the cheeks and eyes respond. When a face is readable, use it as one of the two surfaces in light_response. Locate changes in tone or sheen across the features, hairline or expression creases at the actual image scale. Never identify the individual by name.

For the principal readable human or humanoid face, also give a top-level face_box as [left, top, right, bottom] in whole-frame integer coordinates from 0 to 1000. Place it tightly around the visible face including both eye regions, nose, lips or mouth covering, and chin. Use null when there is no principal face or the boundary is unclear. This box is an inspection window within the original composition.
For portrait.iris use only a color. Treat the white of an eye, the pupil, and a narrow highlight reflected in a colored iris as parts of a visible eye. An eye emits light only when it visibly changes the color of a neighboring surface along a path from the eye. Do not repeat eyes in elements when portrait records them. An actual lamp, sensor or ornament that independently sits in front of an eye belongs in elements.

If the main subject has a clearly visible fringe that reaches or crosses the brows, add a top-level hair_framing object: {"id":"existing hair element ID","fringe":"at_brows|over_brows|across_upper_eye","appearance":"one or two sentences describing where the hair visibly ends and where its fringe lies over the face"}. Trace the silhouette to the actual ends before naming a length. If the ends are hidden or outside the frame, leave their length unspecified. Describe the fringe's overlap separately from eyeliner, eyelids and gaze. Use null if no such fringe is visible.

For a dark, plain background visible on both sides of the subject, add a top-level plain_backdrop object: {"is_dark":true,"even":true,"cue":"where the unobstructed background is visible in the frame"}. Read the backdrop separately from the lighting on the figure. A soft gradient can be even. Use null if there are distinct shapes, bright objects, strong changes in tone, or too little visible background to tell.

Read the depicted scene itself. In subject, crop, composition, pose, elements and lighting, use the words you would use to identify the person, costume, object or place in a photograph. The subject field completes "a photograph of ...": give a noun phrase with an article for the depicted entity, such as a person or a ship. Put portrait, close-up or any other shot size in crop. Record the reference's illustration, animation or rendering medium only in source_medium and medium_evidence. An artwork that is a visible object inside the scene still belongs in elements.

For the main gesture, say on which side of the image the hand and its point of contact appear. Use frame-left or frame-right rather than the subject's left or right. Use the same convention for the nose direction, for a hair contour that obscures a cheek, or for deliberately asymmetric props and markings. Describe head rotation separately from a downward or sideways tilt. If a gesture's movement is uncertain, locate the contacting fingers and the held edge, then describe what diagonal the creases follow. Record the visible state instead of guessing a direction of motion from a single frame.

Describe the topmost visible surface in each important area. A colored or luminous area with no underlying anatomy visible is an opaque colored surface whose substrate is uncertain. Preserve how fine or coarse its pattern is and which edge partly covers it. An opaque eye covering has a shape and a sheen, with no iris or readable gaze. For facial appliances identify separately whether nose, mouth and chin are visible as flesh, hidden, or shaped by the hard surface itself. A bare cheek beside an appliance does not make the entire lower face bare. A marking or emitted light without a visible mechanical edge is a surface feature. Leave skin_hardware unset if no physical skin-to-part boundary can be traced.

Add a top-level "photographic" object for a physically credible photograph of this exact scene. Keep your evidence inventory literal. This extra object specifies only what the photograph needs to make that inventory feel tangible:
{"light_response":{"cue":"highlight and shadow landmarks","rendering":"two sentences about local light and texture"},"capture":{"cue":"specific visual evidence","rendering":"one short sentence"},"surfaces":[{"id":"existing_element_id","cue":"specific visual evidence","rendering":"one short sentence"}],"lighting":null}
Use the same cue/rendering pair for lighting if the reference gives a useful light interaction. Write null for capture or lighting if unsupported and omit weak entries. Choose up to six visually important surfaces, each with a unique element ID. Each rendering names the existing surface and shows one physical effect through concrete photographic language. For artwork or CG, use capture to name the real subject or the practical prop, makeup or costume that represents the prominent fictional feature on set. Describe how it is visibly assembled beside existing materials. Use one present-tense sentence about the scene itself. Preserve each visible design, including fictional features. For a real photo, retain its existing capture character. Exclude generic camera talk, promises of crisp detail, technical settings, and materials that change the subject.
Inside photographic also include "light_response":{"cue":"the visible highlight and shadow landmarks","rendering":"two compact English sentences"}. Read the brightest and darkest parts of the subject together. Describe how the same light registers differently on two specific visible surfaces in the focal plane. Locate the transition into shade, its softness and color, and the small texture or reflection that survives there. Preserve low exposure, flat diffuse light or clipped highlights when present. For a drawn person translate tonal patches into the subtle uneven color and relief of living skin at this distance, and painted glints into reflections on real objects. Distinguish opaque makeup from exposed skin. Do not describe the artwork's brushwork, add blemishes, change facial features or invent light sources. Keep these local details out of the other photographic fields. Use null when unsupported.

Prioritize the important differences in this image: fingertip pressure and cloth tension where they actually touch, distinct responses of bare skin and painted skin, fine distinctive hair and fabric, and credible machined edges, reflections, occlusion shadows or local light spill. Distinguish cracked, flaked or worn areas from intact areas when they can be located. Describe what actually registers in the photograph, such as a highlight thinning at a seam or fine makeup catching in a crease. Use physical photo language rather than shader terms such as subsurface scattering, roughness maps or rendering. Keep contrast, color, framing, pose, gaze, eye visibility, and overlaps exactly as observed. Do not replace closed or opaque eyes with a readable gaze. Keep painted or structured regions on the surfaces that carry them. Avoid generic pores, damage, grime, beauty processing, lens settings, extra objects, and extra light sources. Never repeat the pose or re-describe the scene in these sentences. Use concise affirmative prose, not style tags, instructions, or negative prompts."""

FACE_LIGHT = """Inspect the photographic face crop. Return one JSON object with keys cue, rendering, smiling_with_teeth. Cue names a visible facial highlight and its adjacent shadow. Rendering is two short sentences describing the hair shape and color if visible, and where the light reveals actual skin tone changes or fine lines around the eyes, nose and cheeks. Respect the image scale and preserve smooth areas. Do not describe the crop or add features. Set smiling_with_teeth to true only if both lifted mouth corners and a visible band of teeth between the lips are clear, false if clearly absent, otherwise null."""


class FaceLight(SceneModel):
    cue: VisualText
    rendering: VisualText
    smiling_with_teeth: StrictBool | None = None


def apply_face_light(scene, record, detail):
    main = light_response(scene, record)
    face = light_response(scene, {"light_response": detail.model_dump()})
    if not face:
        return record
    portrait = scene.portrait
    if (portrait and detail.smiling_with_teeth
            and re.search(r"\bsmil(?:e|ing)\b", f"{portrait.expression} {scene.pose}", re.I)):
        portrait.expression = "The corners of the mouth lift, the cheeks rise and the teeth show between the smiling lips."
        if scene.pose:
            scene.pose = re.sub(r"\b(?:slight|closed[- ]mouth|closed[- ]lip) smile\b", "smile", scene.pose, flags=re.I)
    pair = {"cue": face.basis, "rendering": face.rendering}
    if main and main.rendering != face.rendering:
        combined = {"cue": f"{face.basis} {main.basis}", "rendering": f"{face.rendering} {main.rendering}"}
        if max(map(len, combined.values())) <= 650:
            pair = combined
    return {**(record if isinstance(record, dict) else {}), "light_response": pair}


def light_response(scene, record):
    pair = record.get("light_response") if isinstance(record, dict) else None
    if isinstance(pair, dict):
        cue, response = (sentence(pair.get(k)) for k in ("cue", "rendering"))
        response = re.sub(r"\bis rendered with\b", "shows", response, flags=re.I)
        response = response[:1].upper() + response[1:]
        if cue and valid_light_response(response):
            return PhotographicTreatment(observation=observation_sha(scene), rendering=response, basis=cue)
    return None


def gemini_photographic_fields(scene, record):
    """Keep optional photographic cues tied to fields present in the evidence map."""
    if not isinstance(record, dict):
        return {}
    _, blocks = assemble(scene, "Raw Realism")
    anchors = {entry["field"]: entry["text"] for paragraph in blocks for entry in paragraph}
    entries = {"frame+subject": record.get("capture"), "lighting": record.get("lighting")}
    surfaces = record.get("surfaces")
    if isinstance(surfaces, list):
        for entry in surfaces[:6]:
            if isinstance(entry, dict) and isinstance(element_id := entry.get("id"), str):
                field = f"elements.{element_id}.appearance"
                if field in anchors and field not in entries:
                    entries[field] = entry
    treatments = {}
    for field, entry in entries.items():
        if field not in anchors or len(anchors[field]) > 1800 or not isinstance(entry, dict):
            continue
        cue, rendering = (sentence(entry.get(key)) for key in ("cue", "rendering"))
        if cue and rendering:
            treatments[field] = PhotographicTreatment(
                observation=anchors[field], rendering=rendering, basis=cue, additive=True,
            )
    return treatments


def question_for(key, label):
    if key == "lighting":
        return (
            "Observe the whole scene. Describe the brightness, color, shadow direction and falloff on visible "
            "surfaces. A bright reflection on a lamp housing does not establish that the lamp lights the scene. "
            "Identify the lighting source only where its emitting surface and direction are both visible."
        )
    if key == "crop":
        return "Inspect all four borders. Describe the shot size and the open space around the main subject. Only say that it is cut off where its contour visibly crosses the image border."
    if key == "composition":
        return "What stands in front of what, on which side and at what relative scale? Preserve background color and clear space. Describe this scene's actual composition."
    if key == "pose":
        return (
            "Inspect the body posture and the main visible action. Trace the visible fingers to the object or "
            "body part they meet. If the hand holds a tool, distinguish the fingers gripping the shaft from "
            "the tip of the tool and name the exact landmark the tip touches or points toward. "
            "Describe the second hand or any overlap only where its contour is visible."
        )
    return f"Inspect the {label} in this image. Where is it, what does it look like, and how would light meet this visible surface in a photograph? Describe only this object."


def mentions_object(label, description):
    ignore = {
        "left", "right", "center", "central", "middle", "red", "dark", "light",
        "blue", "black", "white", "green", "the", "with", "visible", "person",
    }
    nouns = {w.rstrip("s") for w in re.findall(r"[a-z]+", label.lower()) if w not in ignore}
    words = {w.rstrip("s") for w in re.findall(r"[a-z]+", description.lower())}
    if not nouns:
        return "person" in label and bool(words & {"person", "man", "woman", "figure", "child", "pedestrian"})
    return bool(nouns & words)


def leading_color(label, phrase):
    nouns = {w.rstrip("s") for w in label.split("_")} - {"left", "right", "center", "person"}
    colors = {"grey", "gray", "red", "green", "blue", "yellow", "orange", "white", "black", "purple", "brown"}
    words = re.findall(r"[a-z]+", phrase.lower())
    for i, word in enumerate(words[:12]):
        if word.rstrip("s") in nouns:
            nearby = [w.replace("gray", "grey") for w in words[max(0, i - 4) : i] if w in colors]
            return set(nearby)
    return set()


def enforce_visible_bounds(scene, positions, treatments):
    crop = treatments.get("crop")
    if crop is None or not re.search(r"\b(cut off|cropped|clipped|truncated)\b", crop.rendering, re.I):
        return
    for item in scene.elements:
        if item.id not in positions:
            continue
        label = item.id.replace("_", " ")
        if not mentions_object(label, scene.subject) or not mentions_object(label, crop.rendering):
            continue
        bounds = effective_box(positions[item.id])
        if bounds is None:
            continue
        x, y, r, b = bounds
        if min(x, y, 1000 - r, 1000 - b) >= 45:
            crop.rendering = f"The {label} sits inside the frame with visible space on all four sides."
            crop.basis = "Both measured outlines lie inside all four image borders."
            crop.inside_frame_owner = item.id
            return


def requests_for(scene):
    fields = {
        "crop": "framing of the photograph",
        "lighting": "light across the scene",
    }
    if is_synthetic_medium(scene.source_medium):
        fields["composition"] = "spatial arrangement"
        if scene.pose:
            fields["pose"] = "posture and contact between body parts"
    for item in scene.elements:
        fields["object_" + item.id] = item.id.replace("_", " ")
    return fields


def sentence(value):
    if not isinstance(value, str):
        return ""
    value = " ".join(value.split())
    if not value or len(value) > 650:
        return ""
    return value if value[-1] in ".!?" else value + "."


def photographic_fields(scene, records, positions=None):
    _, blocks = assemble(scene, "Raw Realism")
    anchors = {f["field"]: f["text"] for p in blocks for f in p}
    treatments = {}
    if not isinstance(records, dict):
        return treatments
    keep_observation = not is_synthetic_medium(scene.source_medium)
    elements = {"object_" + item.id: item for item in scene.elements}
    for key in requests_for(scene):
        entry = records.get(key)
        if not isinstance(entry, dict):
            continue
        cue, depicted = (sentence(entry.get(k)) for k in ("visible", "depicted"))
        if not cue or not depicted:
            continue
        if key == "lighting" and not describes_lighting(depicted):
            continue
        element = elements.get(key)
        if element is not None and not names_element(element, depicted):
            continue
        field = f"elements.{element.id}.appearance" if element is not None else key
        rendering = depicted
        additive = False
        if element is not None:
            response = sentence(entry.get("response"))
            if keep_observation:
                # Keep the primary object description when physical conversion is unconfirmed.
                if not response:
                    continue
                rendering, additive = response, True
            elif response:
                rendering += " " + response
        if (field in anchors or field == "lighting") and len(treatments) < 32:
            if element is not None:
                before, after = leading_color(element.id, anchors[field]), leading_color(element.id, depicted)
                if before and after and before.isdisjoint(after):
                    continue
            treatments[field] = PhotographicTreatment(
                observation=anchors.get(field), rendering=rendering, basis=cue, additive=additive,
            )
    enforce_visible_bounds(scene, positions or {}, treatments)
    return treatments
