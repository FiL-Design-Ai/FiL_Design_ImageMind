"""Retain agreed finger observations when the local reader gives conflicting structures."""

import re

HAND_QUESTION = """Inspect only the visible pattern on the fingers. Trace along and across a single finger before answering. Use this JSON schema {"pattern":"crosswise|lengthwise|irregular|none|unclear","dark_color":"short color name or null","light_color":"short color name or null","nails":"pointed|rounded|hidden|unclear","joint":"exposed hinge|open gap|continuous contour|unclear","cue":"one visible edge or contour that supports the joint answer"}. Choose one listed value per category. A narrow color transition alone does not establish hardware. Describe directly observable shape. Never guess the material. Answer one JSON object."""
HAND_REQUEST = "Report the visible finger pattern and joint evidence for this image. If no hand is present use none for pattern, hidden for nails, null colors and unclear for joint."
STRUCTURE = re.compile(r"\b(mechanical|prosthetic|cybernetic|metallic|segmented|robotic)\b", re.I)
HAND = re.compile(r"\b(hand|finger|knuckle|digit)s?\b", re.I)


def uncertain_hand(scene, records):
    choices = []
    for item in scene.elements:
        if item.kind != "gesture" or item.material or item.additional_materials:
            continue
        entry = records.get("object_" + item.id, {})
        phrase = item.appearance + " " + str(entry.get("depicted", ""))
        if HAND.search(phrase) and STRUCTURE.search(phrase):
            choices.append(item)
    return choices[0] if len(choices) == 1 else None


def reconcile_hand(item, answers, records, positions):
    if len(answers) != 2 or not all(isinstance(a, dict) for a in answers):
        return None
    p, q = answers
    marked = {"crosswise", "lengthwise", "irregular"}
    joint = {"continuous contour", "open gap", "exposed hinge", "unclear"}
    if any(
        not isinstance(a.get("pattern"), str)
        or not isinstance(a.get("joint"), str)
        or a["pattern"] not in marked
        or a["joint"] not in joint
        for a in answers
    ):
        return None
    if p["joint"] == q["joint"] and p["joint"] in {"exposed hinge", "open gap"}:
        return None
    # Two presentations establish visible marks. Disagreement about joints cannot
    # establish a mechanism, while agreement about the axis is still useful.
    orientation = p["pattern"] if p["pattern"] == q["pattern"] else None
    description = {
        "crosswise": "Dark bands run crosswise over the visible fingers with lighter intervals.",
        "lengthwise": "Dark marks follow the length of the visible fingers with lighter intervals.",
    }.get(orientation, "Dark markings and lighter areas alternate on the visible fingers.")
    if p.get("nails") == q.get("nails") and p.get("nails") in ("pointed", "rounded"):
        description += f" The visible nails are {p['nails']}."
    old = item.appearance
    other = [s for s in re.split(r"(?<=[.!?])\s+", old.strip()) if not STRUCTURE.search(s)]
    revised = " ".join([*other, description]).strip()
    if len(revised) > 1800:
        return None
    item.appearance = revised
    if item.id in positions:
        positions[item.id].observation = item.appearance
    for key in ("object_" + item.id, "composition", "pose", "lighting"):
        entry = records.get(key, {})
        if key == "object_" + item.id or (HAND.search(str(entry.get("depicted", ""))) and STRUCTURE.search(str(entry))):
            records.pop(key, None)
    return {
        "previous": old,
        "retained": description,
        "orientation": orientation,
        "joint": p["joint"] if p["joint"] == q["joint"] else "unclear",
    }
