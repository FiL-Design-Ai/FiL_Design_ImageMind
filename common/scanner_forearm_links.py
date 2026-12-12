"""Read which visible hand continues from each forearm and locate raised fingertips."""

import json
import math
import re


SYSTEM = """Read the visible hand and forearm connections in this image. Trace each forearm from where it enters the image through its cuff or wrist into the same hand. Follow the edge through the crossing and use image-left and image-right as seen by the viewer. Decide which hand visibly covers the other only when an outline shows it. Separately trace the two most prominent extended fingertips nearest the face. For each tip describe the terminal direction along the finger and where it ends, using the nearest visible landmark of the face. Use null wherever the image does not support a value. Do not guess finger names, materials, hidden joints or the person's anatomical left and right. A picture without a visible pair of hands must return null. Output only one JSON object or null."""
QUERY = """Keys and values:
hands: array with at most two objects. Each has forearm (left or right: the image side its forearm approaches from), wrist ([x,y] of the join from 0 to 1000 across and down the full image, or null), visible_side (back, palm, edge, or null), finger_direction (one direction from the list below or null).
front_forearm: left, right, or null. This is the incoming side of the forearm that continues into the hand in front at the actual overlap.
tips: array with at most two objects. Each has point ([x,y] of the exact tip from 0 to 1000 across and down the full image, or null), direction (up, up_left, up_right, left, right, down, down_left, down_right, or null), landmark (nose_tip, nose_bridge, mouth, left_cheek, right_cheek, left_eye, right_eye, chin, or null). Return only clearly visible tips. Coordinates start in the top-left corner. Mark each tip where the nail or finger ends."""

SIDES = ("left", "right")
DIRECTIONS = {
    "up": "almost straight up",
    "up_left": "diagonally up toward frame-left",
    "up_right": "diagonally up toward frame-right",
    "left": "toward frame-left",
    "right": "toward frame-right",
    "down": "downward",
    "down_left": "diagonally down toward frame-left",
    "down_right": "diagonally down toward frame-right",
}
LANDMARKS = {
    "nose_tip": "the tip of the nose", "nose_bridge": "the bridge of the nose",
    "mouth": "the mouth", "left_cheek": "the frame-left cheek", "right_cheek": "the frame-right cheek",
    "left_eye": "the frame-left eye", "right_eye": "the frame-right eye", "chin": "the chin",
}


def reflect(label):
    if isinstance(label, str):
        return re.sub(r"left|right", lambda match: "right" if match[0] == "left" else "left", label)
    return None


def point(value, mirrored):
    if not isinstance(value, list) or len(value) != 2 or not all(type(v) is int and 0 <= v <= 1000 for v in value):
        return None
    return [1000 - value[0], value[1]] if mirrored else value


def parse(raw, mirrored=False):
    raw = raw.strip()
    if raw.startswith("```") and raw.endswith("```"):
        raw = "\n".join(raw.splitlines()[1:-1])
    try:
        value = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(value, dict) or not isinstance(value.get("hands"), list) or not isinstance(value.get("tips"), list):
        return None
    orient = reflect if mirrored else lambda word: word
    hands = {}
    for hand in value["hands"][:2]:
        if not isinstance(hand, dict) or hand.get("forearm") not in SIDES:
            continue
        side = orient(hand["forearm"])
        if side in hands:
            return None
        wrist = point(hand.get("wrist"), mirrored)
        if wrist is None:
            continue
        hands[side] = {
            "wrist": wrist,
            "visible_side": hand["visible_side"] if hand.get("visible_side") in ("back", "palm", "edge") else None,
            "finger_direction": orient(hand.get("finger_direction")),
        }
    tips = []
    for item in value["tips"][:2]:
        if not isinstance(item, dict):
            continue
        location = point(item.get("point"), mirrored)
        direction = orient(item.get("direction"))
        landmark = orient(item.get("landmark"))
        if location and isinstance(direction, str) and direction in DIRECTIONS:
            tips.append({"point": location, "direction": direction,
                         "landmark": landmark if isinstance(landmark, str) and landmark in LANDMARKS else None})
    front = orient(value.get("front_forearm")) if value.get("front_forearm") in SIDES and len(hands) == 2 else None
    return {"hands": hands, "tips": sorted(tips, key=lambda item: item["point"][0]), "front": front}


def agree(direct, reflected):
    if not direct or not reflected:
        return None
    hands = {}
    for side in SIDES:
        first, second = (view["hands"].get(side) for view in (direct, reflected))
        if not first or not second or not first["wrist"] or not second["wrist"] or math.dist(first["wrist"], second["wrist"]) > 100:
            continue
        hands[side] = {"wrist": first["wrist"],
                       **{key: first[key] if first[key] == second[key] else None for key in ("visible_side", "finger_direction")}}
    tips = []
    if len(direct["tips"]) == len(reflected["tips"]):
        for first, second in zip(direct["tips"], reflected["tips"]):
            if math.dist(first["point"], second["point"]) <= 100 and first["direction"] == second["direction"]:
                tips.append({**first, "landmark": first["landmark"] if first["landmark"] == second["landmark"] else None})
    front = direct["front"] if direct["front"] == reflected["front"] and len(hands) == 2 else None
    return {"hands": hands, "tips": tips, "front": front}


def describe(data):
    if not data:
        return None
    words = []
    for side, hand in data["hands"].items():
        words.append(f"The forearm coming from frame-{side} continues into one hand at its visible wrist.")
        surface = {"back": "The back of this hand faces the camera.",
                   "palm": "The palm of this hand faces the camera.",
                   "edge": "This hand is turned edge-on toward the camera."}.get(hand["visible_side"])
        if surface:
            words.append(surface)
        direction = hand.get("finger_direction")
        if isinstance(direction, str) and direction in DIRECTIONS:
            words.append(f"Its fingers extend {DIRECTIONS[direction]}.")
    if data["front"]:
        words.append(f"The hand on the forearm entering from frame-{data['front']} passes in front of the other hand and obscures part of it.")
    for i, item in enumerate(data["tips"]):
        prefix = "One visible fingertip" if i == 0 else "A separate fingertip"
        near = " beside " + LANDMARKS[item["landmark"]] if item.get("landmark") else ""
        endpoint = " and ends" + near if near else ""
        words.append(f"{prefix} points {DIRECTIONS[item['direction']]}{endpoint}.")
    return " ".join(words) or None


def read_forearm_links(frame, ask):
    direct = ask(frame, SYSTEM, QUERY, 550)
    reflected = ask(frame.flip((2,)), SYSTEM, QUERY, 550)
    views = (parse(direct), parse(reflected, True))
    evidence = {"direct": direct, "reflected": reflected, "unreflected": views}
    consensus = agree(*views)
    if consensus and consensus["front"]:
        blank = ask(frame.new_full(frame.shape, 137 / 255), SYSTEM, QUERY, 180)
        evidence["blank"] = blank
        if blank.strip().casefold() != "null":
            consensus["front"] = None
    evidence["consensus"] = consensus
    evidence["direct_pose"] = describe(views[0])
    evidence["consensus_pose"] = describe(consensus)
    return evidence
