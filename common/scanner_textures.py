"""Promote concrete surface cues without separating a detail from its owner."""

import re


_CUE = re.compile(
    r"\b(?:pores?|freckles?|wrinkles?|creases?|fine (?:lines|hairs)|scars?|stubble|"
    r"skin texture|peach fuzz|capillaries|mottled|uneven (?:tone|colour|color|pigment|finish)|"
    r"(?:tone|colour|color|surface) variations?|"
    r"scratch(?:es|ed)?|scuff(?:s|ed|ing)?|dents?|dented|pitted|"
    r"(?:signs of|visible|surface|edge) wear|worn (?:edges?|paint|patches)|"
    r"weathered|patina|chipped|rust spots?|flaking|cracks?|cracked|crackled|"
    r"fib(?:er|re)s?|frayed|pilling|(?:coarse|fine|uneven|loose) weave|"
    r"(?:wood|leather|stone) grain|veining|crumbs?|speckles?|flecks?)\b", re.I,
)
_ABSENT = re.compile(r"\b(?:no|without|not|lacks?|lacking|absent|free of)\b|[- ]free\b", re.I)


def _quote(text: str) -> str:
    fallback = ""
    for clause in re.split(r"[.!?;]", text):
        match = _CUE.search(clause)
        if match and not _ABSENT.search(clause):
            if len(clause.strip()) <= 68:
                return clause.strip()
            part = clause[:match.start()].rsplit(",", 1)[-1] + clause[match.start():].split(",", 1)[0]
            if len(part.strip()) <= 68:
                return part.strip()
            if fallback:
                continue
            # Compiler fragments use single spaces. Keep a short literal excerpt.
            start = clause.rfind(" ", 0, match.start())
            end = clause.find(" ", match.end())
            for _ in range(3):
                if start > 0:
                    start = clause.rfind(" ", 0, start)
                if end >= 0:
                    end = clause.find(" ", end + 1)
            quote = clause[start + 1:end if end >= 0 else None].strip(" ,")
            fallback = quote if len(quote) <= 90 else match.group()
    return fallback


def _owner(field: str) -> str:
    parts = field.split(".")
    if parts[0] in ("elements", "details", "positions"):
        return parts[1]
    return ""


def prioritize_textures(fragments):
    cues = {}
    for block in fragments:
        for entry in block:
            field = entry["field"]
            owner = _owner(field)
            if not owner or owner in cues or field.startswith("positions.") or len(cues) == 3:
                continue
            quote = _quote(entry["text"])
            if quote:
                cues[owner] = {"field": field, "quote": quote}
    if not cues:
        return fragments, []

    # Keep the opening (including pose and overlaps) and lighting intact.
    # A position's "Its visible outline..." must still follow its element.
    opening, promoted, rest = [], [], []
    for i, block in enumerate(fragments):
        remaining = []
        for entry in block:
            owner = _owner(entry["field"])
            if owner in cues:
                promoted.append(entry)
            elif i == 0 and not owner:
                opening.append(entry)
            else:
                remaining.append(entry)
        if remaining:
            rest.append(remaining)
    return [opening, promoted, *rest], list(cues.values())
