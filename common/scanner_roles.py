"""Subject-specific relationships to look for or develop in a single image."""

import json

from .data import resolve_agent_key


REFERENCE_POSE_GUIDANCE = (
    "Read the visible pose as one instant. Describe the main action or stillness through body angle, weight "
    "and points of contact. For a distinctive gesture, follow the wrist into the hand. Count the extended "
    "fingers, give their frame-relative direction, and describe the visible thumb and curled fingers separately. "
    "Locate the hand against a nearby landmark. Name what is in front, what it covers and which parts remain visible. "
    "Distinguish head direction, eyelid opening and gaze. State gaze only when the direction of the visible pupils "
    "can be read. Leave hidden anatomy and unsupported motion unspecified."
)


DIRECT_PHOTO_FRAMING = (
    "Describe the finished live-action photograph only. Open with the actual crop and the subject's placement "
    "within the full frame. Follow the top of the main silhouette, including hair or headwear, relative to the "
    "upper edge. If there is a gap, describe its approximate share of the whole frame and preserve it. Check "
    "the side borders and what the lower edge cuts. State the actual face turn from the nose silhouette and "
    "the number of visible eyes. A side profile with the far eye hidden stays a side profile. Describe the "
    "visible pupil's gaze separately from the head angle, including whether it looks slightly down or up when "
    "readable. Keep these facts in the opening and keep the rest of the prompt consistent with them. "
    "Finish on scene lighting or another visible detail. Omit any diagnosis of how the reference was made."
)


# Ask for a relationship within the depicted subject. Avoid sample scenes,
# brands or invented measurements that a model could copy into unrelated images.
_QUESTIONS = {
    "Raw Realism": (
        "At the most distinctive join, which surface continues and which edge disappears? "
        "Locate any contact shadow or break in the highlight on the surface that carries it."
    ),
    "Portrait": (
        "Which visible brow, eyelid or mouth shape carries the expression? "
        "Relate that shape to the gaze and head angle. Leave covered features unspecified."
    ),
    "Products": (
        "Which outline and arrangement of parts distinguish this object? "
        "Locate the parts on the visible faces and trace how reflections change across their joins."
    ),
    "Nature & Landscape": (
        "Which landforms overlap from foreground to horizon? "
        "Describe where edges, color or contrast change with distance."
    ),
    "Art & Illustration": (
        "Where does the subject's contour merge with or stand apart from the surrounding shapes? "
        "Connect that edge to a specific change in marks, line weight or color."
    ),
    "Fashion": (
        "Where does the garment pull tight and where does it fall free? "
        "Trace a fold from a seam, fastening or bend in the pose to its effect on the silhouette."
    ),
    "Animals": (
        "How is the animal positioned on its supports or in motion? "
        "Relate the head and visible limbs to the body and locate distinctive markings on it."
    ),
    "Architecture": (
        "Which recesses, projections or openings define the building's depth? "
        "Locate them on the visible planes using their spacing and shadow edges."
    ),
    "Interior": (
        "What gap or overlap establishes the layout of the room? "
        "Place the furniture relative to an opening or wall and locate where the light reaches."
    ),
    "City": (
        "Which street edges converge behind the main subject? "
        "Place it relative to the curb, crossing or facade that sets the scale."
    ),
    "Transport": (
        "Where is the vehicle's front in the frame, and which way does its long side recede? "
        "Distinguish these directions using the visible front fittings, their count and spacing."
    ),
    "Food": (
        "Where does a cut, overlap or pooling liquid reveal the dish's structure? "
        "Describe that boundary and the neighboring textures in relation to the serving vessel."
    ),
    "Games": (
        "How is the character or asset turned and cropped? "
        "Keep its silhouette separate from any screen overlay. Include UI only when present or requested."
    ),
    "Hardcore 18+": (
        "Which visible limbs belong to each adult? "
        "Distinguish contact from overlap and preserve the depicted clothing and degree of coverage."
    ),
}


_REFERENCE_QUESTIONS = {
    "Portrait": (
        "Which way is the face turned and tilted, judging by the nose and cheeks? "
        "Check each eye on the left and right of the image for occlusion and lid position. "
        "Locate visible pupils relative to the whites and corners of their own eyes. "
        "Give a direction only from this evidence. Draw no conclusions about a hidden eye."
    ),
    "Raw Realism": (
        "At a junction of different materials, where is the boundary and which surface overlaps the other? "
        "Trace the actual edge and describe which surface stays exposed and which disappears behind it. "
        "Keep markings or lights on the component that carries them. If depth is unclear, record the visible outline."
    ),
}


def role_task(agent: str, *, has_image: bool) -> str:
    """Keep the neutral control unchanged. Never insert these cues in a saved map."""
    key = resolve_agent_key(agent)
    question = _REFERENCE_QUESTIONS.get(key) if has_image else None
    question = question or _QUESTIONS.get(key)
    if not question:
        return ""
    rule = (
        "For source details, use only visible evidence. Leave uncertain features unspecified."
        if has_image else
        "Use only relationships that fit the user's brief and permitted creative freedom."
    )
    return f"{question} {rule} Describe the result directly in the requested format."


def reference_check(agent):
    """A final visual check for close crops and occlusions that readers often fill in."""
    return {
        "Portrait": (
            "Describe the face turn and gaze separately. Locate each visible pupil within the eye opening. "
            "Describe the resulting direction using frame directions. For a closed eyelid or a covered eye, "
            "write only the visible lid or covering on that side. Use 'frame-left' and 'frame-right' if the "
            "eye views differ. An eye outside the view has no described lid, iris or gaze. "
            "Omit gaze when pupils are invisible. Use a broad, muted "
            "color description only when the iris is readable. Describe the mouth and cheeks through their visible shapes. "
            "If the hair has different colors on the two sides, locate each by frame-left "
            "or frame-right. Include a gesture only when the actual limb is in the crop."
        ),
        "Fashion": (
            "Begin with the dominant shape and the angle of the subject. Show how the fabric "
            "frames the subject on each side. Trace its visible borders, pattern and folds. "
            "Describe covered areas strictly by their outer surface, including where marks "
            "or openings interrupt it. Omit any part of the outfit below the frame."
        ),
        "Raw Realism": (
            "Open with framing and the outline of the subject. Where skin meets hardware, start the next "
            "sentence with the visible skin and follow its edge. Name the landmark, where that edge runs, "
            "which side of it is bare skin, and what covers or emerges from the other side. Look for actual "
            "visible depth inside gaps in the skin and preserve the edges that partly hide a mechanism. "
            "Trace narrow links across exposed skin separately from large plates. Place seams, cracks, "
            "buttons and lights on their own material. Omit claims about mounting or depth if you cannot see them. "
            "Describe this geometry once, before any highlights or texture."
        ),
    }.get(agent, "")


def reference_reading(agent):
    """A short visual read before a local model writes the final prompt."""
    return {
        "Portrait": (
            "Inspect the frame-left and frame-right eyes separately. Is an eye covered by something? "
            "If its eyelid is visible, how open is it? Can you see an iris? Frame sides are the sides of the viewed image. "
            "Return JSON with keys left_eye and right_eye. Each entry is an object with keys state, "
            "color and covering. State is open, narrow, closed, covered, hidden or null. "
            "Use hidden when the other eye is out of sight in a profile. Omit color when the iris is unclear. "
            "Put the visible object in covering only when something covers the eye. Use null for unknowns."
        ),
        "Raw Realism": (
            "Look at the boundary between the skin and the nearest visible hard component. "
            "Locate it on the subject and trace where unbroken skin meets, covers or borders the other surface. "
            "Describe any visible recess or open gap with its edges and interior. Follow narrow parts that cross "
            "exposed skin to their endpoints. Keep hardware markings on the parts that carry them. "
            'Return a JSON object with a "boundary" string of two visual sentences. Set "boundary" to null '
            "if skin and a hard component are not visibly adjacent. Leave hidden geometry unspecified."
        ),
    }.get(agent, "")


def _read_object(text):
    text = text.strip()
    if text.startswith("```") and text.endswith("```"):
        text = "\n".join(text.splitlines()[1:-1])
    try:
        value = json.loads(text)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def reference_notes(agent, observed):
    """Keep usable boundary notes or concrete differences in eye visibility."""
    if agent == "Raw Realism":
        boundary = _read_object(observed).get("boundary")
        return boundary.strip() if isinstance(boundary, str) and boundary.strip().upper() != "NONE" else ""
    if agent != "Portrait":
        return ""
    data = _read_object(observed)
    if not any(isinstance(data.get(key), dict) and data[key].get("state") in ("hidden", "covered", "narrow")
               for key in ("left_eye", "right_eye")):
        return ""
    notes = []
    for side in ("left", "right"):
        eye = data.get(f"{side}_eye")
        if not isinstance(eye, dict):
            continue
        state = eye.get("state")
        if state not in ("open", "narrow", "closed", "covered", "hidden"):
            continue
        label = "not in view" if state == "hidden" else "slightly open" if state == "narrow" else state
        note = f"The eye at frame-{side} is {label}"
        if state in ("open", "narrow"):
            color = eye.get("color")
            if isinstance(color, str) and color.strip():
                note += f", with a {color.strip()} iris"
        elif state == "covered":
            covering = eye.get("covering")
            if isinstance(covering, str) and covering.strip():
                note += f" by {covering.strip()}"
        notes.append(note + ".")
    return " ".join(notes)
