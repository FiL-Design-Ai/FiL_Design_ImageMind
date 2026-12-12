"""Verify candidate covering order from two presentations before adding a part relation."""
import json
import re

from .scanner_evidence_map import CrossingParts, Overlap


PROPOSE = """Find a visible crossing that determines the pose or silhouette. For touching limbs trace each side to the originating joint; for a carried or stacked object trace its edge against its support. Select up to two different crossings, most compositionally important first. A crossing requires a contour disappearing behind another contour. A tool tip touching a surface does not mean the hand holding it hides that surface. Name pigment on skin as painted skin; a separate mask requires a visible physical edge. Choose two discernible participating surfaces or body parts and identify their existing owner IDs. Two parts may have the same owner. Give short English noun phrases that still identify each part in a mirror. Use differentiators such as garment, markings, angle or nearest joint. Omit front/back order, inferred anatomy, and left/right labels. Return a JSON array of pairs, each {"a":{"owner":"id","part":"noun phrase"},"b":{"owner":"id","part":"noun phrase"}}. Use [] when no crossing is visible. Do not copy the example."""
ORDER = "Inspect the image. Return exactly ONE allowed code. If either named item is missing, there is no visible crossing, or the covering order is uncertain, return none. Decide only from a visible edge interrupted by another object."


def endpoint(raw, elements):
    if not isinstance(raw, dict) or not isinstance(raw.get("part"), str):
        return None
    label = re.sub(r"^(?:an?|the)\s+", "", raw["part"].strip().lower())
    if not re.fullmatch(r"[a-z][a-z '-]{0,88}[a-z]|[a-z]", label) or re.search(r"\b(left|right|front|behind|nearer|farther)\b", label):
        return None
    # Prefer an explicitly named element to a reader grouping a carried object with its wearer.
    key = label.replace(" ", "_")
    matches = [e.id for e in elements if e.id in (key, key + "s") or e.id.endswith(("_" + key, "_" + key + "s"))]
    if len(matches) == 1:
        return matches[0], label
    owner = raw.get("owner")
    if owner in {e.id for e in elements}:
        return owner, label
    by_kind = [e.id for e in elements if e.kind == owner]
    return (by_kind[0], label) if len(by_kind) == 1 else None


def read_crossings(scene, frame, ask):
    labels = {item.id:item.kind for item in scene.elements}
    proposal = ask(frame, PROPOSE, json.dumps(labels), 380)
    evidence = {"proposal": proposal, "checks": []}
    try:
        raw = json.loads(proposal.strip().removeprefix("```json").removesuffix("```").strip())
    except ValueError:
        return evidence
    if not isinstance(raw, list):
        return evidence
    used = {frozenset((e.front, e.behind)) for e in scene.overlaps}
    for pair in raw[:2]:
        if not isinstance(pair, dict) or len(scene.overlaps) >= 24:
            continue
        ends = [endpoint(pair.get(key), scene.elements) for key in ("a","b")]
        if not all(ends) or ends[0][1] == ends[1][1]:
            continue
        owner_pair = frozenset(p[0] for p in ends)
        if owner_pair in used:
            continue
        results = []
        for tag in ("direct","mirror","blank"):
            flip = tag == "mirror"
            view = frame.flip((2,)) if flip else frame.new_full(frame.shape, 137/255) if tag == "blank" else frame
            a,b = reversed(ends) if flip else ends
            query = f"At the crossing, which of these two items continues visibly IN FRONT, hiding a portion of the other? A = {a[1]}. B = {b[1]}. Allowed codes: A, B, none."
            answer = ask(view, ORDER, query, 10).strip().rstrip(".").casefold()
            results.append({"a":1 if flip else 0,"b":0 if flip else 1,"none":None}.get(answer, "invalid"))
        evidence["checks"].append({"parts":ends, "answers":results})
        if type(results[0]) is not int or results[1] != results[0] or results[2] is not None:
            continue
        front,behind = ends if results[0]==0 else reversed(ends)
        scene.overlaps.append(Overlap(front=front[0],behind=behind[0],boundary=None,
                                      parts=CrossingParts(front=front[1],behind=behind[1])))
        used.add(owner_pair)
    return evidence
