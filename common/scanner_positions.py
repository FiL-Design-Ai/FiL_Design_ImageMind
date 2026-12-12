"""Observed object bounds for the isolated scene-map prototype."""

from collections import Counter
import re
from typing import Annotated, Literal

from pydantic import Field, model_validator

from .scanner_evidence_map import Observation, Phrase, Record, ROLE_KINDS


Coord = Annotated[int, Field(ge=0, le=1000, strict=True)]


class Bounds(Record):
    box: list[Coord] = Field(min_length=4, max_length=4)
    mirrored_box: list[Coord] = Field(min_length=4, max_length=4)
    user_box: list[Coord] | None = Field(default=None, min_length=4, max_length=4, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def require_ordered_boxes(self):
        for x, y, r, b in [self.box, self.mirrored_box] + ([self.user_box] if self.user_box is not None else []):
            if x >= r or y >= b:
                raise ValueError("Box edges must be ordered")
        return self


class Extent(Bounds):
    observation: Phrase
    parts: dict[Literal["handle", "windshield"], Bounds] = Field(default_factory=dict, exclude_if=lambda p: not p)


def part_queries(labels, positions):
    owners = {}
    for part, match in (("handle", r"\b(cup|mug)\b"), ("windshield", r"\b(bus|tram|truck|car)\b")):
        possible = [key for key in positions if re.search(match, labels[key], re.I)]
        if len(possible) == 1:
            owners[part] = possible[0]
    return owners


def part_text(parent, part, bounds):
    outer, inner = effective_box(parent), effective_box(bounds)
    if outer is None or inner is None:
        return None
    return part_at(outer, part, inner)


def part_at(outer, part, inner):
    x, y, r, b = outer
    l, t, u, v = inner
    # The driver's window or handle has to lie within the owner up to rounding noise.
    area = (u - l) * (v - t)
    overlap = max(0, min(r, u) - max(x, l)) * max(0, min(b, v) - max(y, t))
    if overlap / area < 0.80 or (u - l) / (r - x) > 0.60:
        return None
    across = ((l + u) / 2 - x) / (r - x)
    if 0.35 < across < 0.65:
        return None
    side = "left" if across <= 0.35 else "right"
    if part == "windshield":
        return f"The front windshield is at the {side} end of the vehicle as seen in the frame."
    down = ((t + v) / 2 - y) / (b - y)
    corner = f"lower {side}" if down > 0.66 else f"upper {side}" if down < 0.34 else side
    return f"The handle is visible on the {corner} side of the cup in the picture."


def agreed_side(parent, part, original, mirrored):
    def reflected(box):
        return [1000 - box[2], box[1], 1000 - box[0], box[3]]

    for box in (original, mirrored):
        if not isinstance(box, list) or len(box) != 4 or any(type(c) is not int or not 0 <= c <= 1000 for c in box):
            return None
        if box[0] >= box[2] or box[1] >= box[3]:
            return None
    direct = part_at(parent.box, part, original)
    reverse = part_at(reflected(parent.mirrored_box), part, reflected(mirrored))
    return direct if direct and direct == reverse else None


def select_elements(scene: Observation):
    choices = {}
    labels = {}
    for item in scene.elements:
        label = item.id.replace("_", " ")
        if re.fullmatch(r"(?:visible )?(?:item|element|object) \d+", label):
            label = re.split(
                r"\b(?:on|across|beneath|near|covering|extending|with|at|under)\b|[.;]", item.appearance, 1, flags=re.I
            )[0].strip(" ,")
        labels[item.id] = label
    # A label that depends on frame side would change its identity after reflection.
    counts = Counter(name.casefold() for name in labels.values())
    for item in scene.elements:
        name = labels[item.id]
        if (
            name
            and counts[name.casefold()] == 1
            and not re.search(r"\b(left|right|first|second|\d+)\b", name, re.I)
            and item.kind not in ("sky", "terrain", "street", "interior")
        ):
            choices[item.id] = name
        if len(choices) == 4:
            break
    return choices


def accepted_pair(a, m):
    if not all(
        isinstance(v, list) and len(v) == 4 and all(type(n) is int and 0 <= n <= 1000 for n in v) for v in (a, m)
    ):
        return False
    b = [1000 - m[2], m[1], 1000 - m[0], m[3]]
    if any(c[2] <= c[0] or c[3] <= c[1] for c in (a, b)):
        return False
    inter = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    union = sum((c[2] - c[0]) * (c[3] - c[1]) for c in (a, b)) - inter
    return inter / union >= 0.70 and max(abs(x - y) for x, y in zip(a, b)) <= 80


def effective_box(extent):
    if extent.user_box is not None:
        return extent.user_box
    a = extent.box
    m = extent.mirrored_box
    if not accepted_pair(a, m):
        return None
    return [(u + v) / 2 for u, v in zip(a, (1000 - m[2], m[1], 1000 - m[0], m[3]))]


def position_text(extent):
    bounds = effective_box(extent)
    if bounds is None:
        return None
    x, y, r, b = bounds
    horizontal = ("left", "middle", "right")[min(2, int((x + r) / 2 / 334))]
    vertical = ("upper", "middle", "lower")[min(2, int((y + b) / 2 / 334))]
    width = max(5, 5 * round((r - x) / 50))
    height = max(5, 5 * round((b - y) / 50))
    location = (
        "center"
        if vertical == horizontal == "middle"
        else horizontal + " side"
        if vertical == "middle"
        else vertical + " part"
        if horizontal == "middle"
        else vertical + " " + horizontal
    )
    return f"Its visible outline is centered in the {location} of the frame and covers about {width}% of the frame width and {height}% of its height."


def apply_positions(saved, agent, focus, blocks):
    by_field = {f"elements.{e.id}.appearance": e for e in saved.scene.elements}
    for block in blocks:
        expanded = []
        for f in block:
            expanded.append(f)
            element = by_field.get(f["field"])
            if element is None:
                continue
            extent = saved.positions.get(element.id)
            if extent is None or extent.observation != element.appearance:
                continue
            if focus != "Composition" and agent != "Raw Realism" and element.kind not in ROLE_KINDS.get(agent, ()):
                continue
            sentence = position_text(extent)
            if sentence:
                expanded.append({"field": f"positions.{element.id}", "text": sentence})
                for part, bounds in sorted(extent.parts.items()):
                    detail = part_text(extent, part, bounds)
                    if detail:
                        expanded.append({"field": f"positions.{element.id}.parts.{part}", "text": detail})
        block[:] = expanded
