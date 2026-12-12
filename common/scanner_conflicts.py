"""Advisory checks for explicit, conflicting English descriptions in Scene Map."""

import re

from .scanner_scene_map_profiles import StoredSceneMap, compile_stored_map


_EDITABLE = re.compile(
    r"frame\+subject|crop|composition|pose|lighting|elements\.\w+\.appearance"
    r"|details\.\w+\.(?:observed|surface|skin_boundary)"
    r"|skin_hardware\.(?:edge|overlay|recess|attachments)"
)
_MULTIPLE = re.compile(
    r"\b(?:people|women|men|girls|boys|couple|crowd|portraits|"
    r"(?:two|several|multiple) (?:figures|faces|subjects|characters)|"
    r"(?:another|second) (?:person|woman|man|girl|boy|figure))\b", re.I,
)
_NEGATED = re.compile(
    r"\b(?:no|not|never|neither|without|except|instead of|rather than|avoid|possibly|perhaps)\b|n['’]t\b",
    re.I,
)
_SIDE = r"left|right|nearer|farther|other"
_HAND = rf"(?:(?:{_SIDE}) )?hands?"
_HAND_OR_FINGERS = rf"(?:{_HAND}|fingers)"
_BE = r"(?:(?:is|are|remains?|stays?) )?"
_GLOVE = r"(?:(?:a|an|the|pair of|black|blue|white|gr[ae]y|dark|leather|metallic|mechanical|cybernetic|segmented|armou?red)[ ,]+){0,5}gloves?"
_FINGER = r"(?:(?:index|middle|ring|little) )?finger"
_SITE = r"cheekbone|cheek|face|facial|temple|nose|jaw|hand|palm|finger|wrist|arm|neck"
_POSITION = r"outer|inner|upper|lower|top|bottom|front|back|near|far|proximal|distal|medial|lateral"
_EDGE_SIDE = rf"{_POSITION}|left|right"
_ITEM = rf"(?:(?:left|right) )?(?:(?:{_SITE}) )?(?:implants?|slivers?|plates?|insets?)"
_EDGE = rf"(?:(?:{_EDGE_SIDE}) )?(?:edges?|rims?|ends?)"
_BOUNDARY = rf"(?:{_EDGE} of (?:the |her |his )?{_ITEM}|(?:(?:{_EDGE_SIDE}) )?{_ITEM}(?:['’]s?)? {_EDGE})"
_SKIN = r"(?:(?:the|her|his|intact|surrounding|cheek|bare) ){0,3}skin"
_SITS = r"(?:lies?|sits?|rests?|remains?|is|are)"
_RECEDES = r"(?:disappears?|slips?|tucks?|go(?:es)?|recedes?|sinks?|dips?|pass(?:es)?)"


def _terms(*phrases: str) -> re.Pattern:
    return re.compile(r"\b(?:" + "|".join(phrases) + r")\b", re.I)


_OPENING = r"(?:openings?|cut[- ]?outs?|slits?|slots?|recess(?:es)?|channels?|gaps?)"
_CLOTH = r"(?:fabric|cloth|clothing|garment|outfit|suit|dress|shirt|top|jacket|vest|bodysuit|sleeve|strap)"
_PART = r"(?:devices?|mechanisms?|implants?|cylinders?|actuators?|modules?|hardware|(?:metal(?:lic)?|mechanical) (?:parts?|components?|plates?))"
_HARDWARE = _terms(_PART)
_SKIN_OPENING = _terms(
    rf"{_OPENING}(?: (?:sits?|lies?|runs?|opens?|is (?:cut|formed)))? (?:in|into|through) {_SKIN}",
    rf"skin (?:edges?|rims?) {_BE}(?:bound|form|define|surround)s? (?:the |an? )?{_OPENING}",
)
_INSIDE_SKIN = _terms(
    rf"{_OPENING} (?:contains?|holds?|houses?)",
    rf"inside (?:the |an? )?{_OPENING}",
    r"below (?:the )?skin(?: surface)?",
)
_GARMENT_OPENING = (
    rf"{_OPENING} (?:in|of|on|through) [^,.;]{{0,80}}?\b{_CLOTH}"
    rf"|{_CLOTH}(?:['’]s|[^,.;]{{0,45}}?\b(?:with|has|features?)) [^,.;]{{0,42}}?\b{_OPENING}"
)
_GARMENT_HARDWARE = _terms(
    rf"(?:{_GARMENT_OPENING})[^.;]{{0,63}}?\b(?P<relation>reveals?|revealing|exposes?|exposing|shows?|showing|houses?|holds?|contains?)\b[^.;]{{0,60}}?\b{_PART}",
    rf"{_PART}[^.;]{{0,65}}?\b(?P<placement>inside|in|within|from|through|via) (?:the |an? )?(?:open )?(?:{_GARMENT_OPENING})",
)
_DISTINCT = _terms(r"another|second|additional|unrelated|independent|different|separate")
_UNCERTAIN = _terms(r"may|might|could|seems?|appears? to|possibly|probably")
_ALIGNED_OPENINGS = _terms(
    r"align(?:s|ed|ing|ment)?|lines? up|overlaps?|overlying",
    rf"(?:aligned |underlying )?skin {_OPENING}",
    rf"{_OPENING} (?:in|through) {_SKIN}",
    r"(?:underlying|skin[- ]mounted|skin[- ]embedded|subdermal) (?:\w+ )?(?:implant|device|mechanism)",
)
_ALIGNED_OVERLAY = _terms(
    rf"(?:{_CLOTH}|{_OPENING})[^.;]{{0,64}}?\b(?:aligns? with|aligned with|lines? up with) [^.;]{{0,50}}?\b{_OPENING}",
)
_BODY_LOCATION = re.compile(
    r"\b(?:(?P<side>left|right) (?:side of (?:the |her |his |their )?)?)?"
    r"(?:(?P<height>upper|lower)[ -])?"
    r"(?P<site>back|shoulder|chest|neck|cheek|forearm|arm|torso|abdomen|wrist|thigh)"
    r"\b(?![- ](?:straps?|panels?|lights?|drops?|ground|less)\b)", re.I,
)


_RULES = {
    "hands": (
        _terms(rf"(?:bare|naked|ungloved) {_HAND_OR_FINGERS}", rf"{_HAND_OR_FINGERS} {_BE}(?:bare|naked|ungloved)"),
        _terms(
            rf"(?:gloved|mechanical|robotic) {_HAND_OR_FINGERS}",
            rf"{_HAND_OR_FINGERS} {_BE}(?:gloved|mechanical|robotic)",
            rf"(?:wears?|wearing|hands?,? {_BE}(?:clad in|covered (?:in|by)|in)) {_GLOVE}",
            r"hands? (?:are |is )?covered (?:in|with) "
            r"(?:(?:black|gr[ae]y|dark|silver|and) ){0,4}mechanical (?:components|plates|segments)",
        ),
    ),
    "gesture": (
        _terms(rf"(?:extended|outstretched) {_FINGER}", rf"{_FINGER} {_BE}(?:extended|outstretched|extends)"),
        _terms(
            rf"all (?:the |her |his |ten )?fingers {_BE}(?:tightly )?(?:curled|folded|clenched)",
            rf"{_HAND} {_BE}(?:clenched|closed|balled) into (?:a )?fists?",
        ),
    ),
    "view": (
        _terms(r"(?:frontal|front-facing|straight-on) (?:portrait|face)",
               rf"face {_BE}(?:frontal|front-facing)", r"face seen head-on"),
        _terms(rf"(?:face|head) {_BE}(?:seen |shown )?in (?:full |side |strict )?profile",
               r"(?:side[- ]profile|full profile) portrait"),
    ),
    "implant": (
        _terms(
            rf"{_BOUNDARY} (?:{_SITS} |{_RECEDES} )?"
            rf"(?:(?:buried|hidden|tucked|embedded) )?(?:under|underneath|beneath|below) "
            rf"(?:a (?:fine |thin )?fold of )?{_SKIN}",
            rf"{_BOUNDARY} {_BE}covered by {_SKIN}",
            rf"{_SKIN} covers (?:the )?{_BOUNDARY}",
        ),
        _terms(
            rf"{_BOUNDARY} (?:{_SITS} )?(?:on top of|atop|above|on the surface of) {_SKIN}",
            rf"{_BOUNDARY} {_SITS} on {_SKIN}(?:(?:['’]s)? surface)?",
        ),
    ),
}


def _scope(field: str, clause: str, quote: str) -> str:
    # Resolve only explicit hand labels. Frame-left describes direction, not ownership.
    label = field.split(".")[1].replace("_", " ") if "." in field else ""
    sides = re.findall(
        rf"\b({_SIDE}) (?:(?:bare|gloved|mechanical|robotic|extended) )?(?:hands?|{_FINGER}s?)\b",
        f"{label} {clause}".lower(),
    )
    if sides:
        return sides[0] if len(set(sides)) == 1 else "ambiguous"
    if re.search(r"\b(?:hands|fingers|gloves|all)\b", quote, re.I):
        return "both"
    return "unknown"


def _implant_scope(field: str, clause: str, quote: str, text: str) -> str:
    # Keep different sites, sides and ends distinct. A sliver needs an
    # anatomical antecedent in the same fragment to identify the implant.
    label = field.split(".")[1].replace("_", " ") if "." in field else ""
    context = f"{label} {clause}".lower()
    if "sliver" in quote.lower():
        context += " " + " ".join(s for s in re.split(r"[.!?;]", text.lower()) if "sliver" in s)
    context = re.sub(r"\b(?:beneath|under|below) (?:each|either|the) eye\b", "cheek", context)
    context = context.replace("cheekbone", "cheek").replace("facial", "face")
    sites = set(re.findall(rf"\b({_SITE})s?\b", context))
    if sites & {"cheek", "jaw", "nose", "temple"}:
        sites.discard("face")
    sides = set(re.findall(r"\b(left|right)\b", context))
    if re.search(r"\b(?:another|other|second|different|opposite)\b", context):
        return "ambiguous"
    if re.search(r"\b(?:highlight|glint|reflection|shadow)\b", clause.partition(quote)[0], re.I):
        return "ambiguous"
    if len(sites) > 1 or len(sides) > 1 or ("implant" not in quote.lower() and not sites):
        return "ambiguous"
    location = re.search(rf"\b({_POSITION}) (?={_ITEM}|edges?|rims?|ends?)", quote.lower())
    part = "end" if re.search(r"\bends?\b", quote, re.I) else "edge"
    return ":".join((next(iter(sites), ""), next(iter(sides), ""), location[1] if location else "", part))


def _separate_implants(first: str, second: str, scope: str) -> bool:
    if "." not in first or "." not in second:
        return False
    ids = {first.split(".")[1], second.split(".")[1]}
    if len(ids) == 1:
        return False
    # A body field and a hardware field may describe the same named
    # boundary. Two separate pieces of hardware cannot be assumed identical.
    site = scope.split(":")[0]
    body = {"skin", site}
    if site in {"face", "cheek", "temple", "nose", "jaw"}:
        body.update({"face", "person_face", "cheekbone" if site == "cheek" else site})
    return not site or len(ids & body) != 1


def _opening_location(clause: str):
    locations = {match.groups() for match in _BODY_LOCATION.finditer(clause.lower())}
    return next(iter(locations)) if len(locations) == 1 else None


def _same_opening_site(first, second) -> bool:
    if not first or not second or first[2] != second[2]:
        return False
    return all(not a or not b or a == b for a, b in zip(first[:2], second[:2], strict=True))


def _skin_garment_pair(fragments: list[dict], applied):
    skin_openings, recessed_parts, garment_parts, aligned_sites = [], [], [], []
    for fragment in fragments:
        field = fragment["field"]
        typed = field.startswith("skin_hardware.")
        if not typed and not (field == "composition" or field.startswith("elements.")):
            continue
        for clause in re.split(r"[.!?;]", fragment["text"]):
            if _NEGATED.search(clause) or _DISTINCT.search(clause) or _UNCERTAIN.search(clause):
                continue
            location = _opening_location(clause)
            source = {"field": field, "quote": clause.strip(), "photo": field in applied}
            has_hardware = bool(_HARDWARE.search(clause))
            if typed and _SKIN_OPENING.search(clause):
                skin_openings.append((location, source, has_hardware))
            if field == "skin_hardware.recess" and has_hardware and _INSIDE_SKIN.search(clause):
                recessed_parts.append(location)
            if field == "skin_hardware.overlay" and _ALIGNED_OVERLAY.search(clause):
                aligned_sites.append(location)
            if location and (match := _GARMENT_HARDWARE.search(clause)) and not _ALIGNED_OPENINGS.search(clause):
                reveals = (match["relation"] or "").lower().startswith(("reveal", "expos", "show"))
                garment_parts.append((location, source, reveals or (match["placement"] or "").lower() == "through"))

    for skin_site, skin, has_hardware in skin_openings:
        if not has_hardware and not any(
            not site or _same_opening_site(skin_site, site) for site in recessed_parts
        ):
            continue
        # A garment window can reveal the same recess without housing the device.
        aligned = any(not site or _same_opening_site(skin_site, site) for site in aligned_sites)
        for garment_site, garment, visible_through in garment_parts:
            if aligned and visible_through:
                continue
            if skin != garment and _same_opening_site(skin_site, garment_site):
                return [skin, garment]
    return None


def scene_conflicts(saved: StoredSceneMap, agent: str, focus: str = "None") -> list[dict]:
    """Return one actionable pair per rule. Never compare inactive renderings."""
    text, blocks, applied = compile_stored_map(saved, agent, focus)
    fragments = [f for block in blocks for f in block if _EDITABLE.fullmatch(f["field"])]
    return description_conflicts(text, fragments, applied)


def description_conflicts(text: str, fragments: list[dict], applied=()) -> list[dict]:
    """Check already rendered fragments without recompiling the source map."""
    if _MULTIPLE.search(text) or (
        re.search(r"\b(?:woman|girl|her)\b", text, re.I)
        and re.search(r"\b(?:man|boy|his)\b", text, re.I)
    ):
        return []
    fingerless = re.search(r"\b(?:fingerless|open[- ]finger(?:ed)?)\b", text, re.I)
    issues = []
    if any(fragment["field"].startswith("skin_hardware.") for fragment in fragments):
        if pair := _skin_garment_pair(fragments, applied):
            issues.append({"kind": "skin_garment", "fields": pair})
        fragments = [f for f in fragments if not f["field"].startswith("skin_hardware.")]
    for kind, patterns in _RULES.items():
        claims: tuple[dict, dict] = ({}, {})
        for fragment in fragments:
            field = fragment["field"]
            for clause in re.split(r"[.!?;]", fragment["text"]):
                if _NEGATED.search(clause):
                    continue
                for pattern, matches in zip(patterns, claims):
                    hit = pattern.search(clause)
                    if not hit:
                        continue
                    quote = hit.group()
                    if kind == "hands" and fingerless and "fingers" in quote.lower():
                        continue
                    if kind == "implant":
                        scope = _implant_scope(field, clause, quote, fragment["text"])
                    else:
                        scope = "both" if kind == "view" else _scope(field, clause, quote)
                    if scope != "ambiguous":
                        matches.setdefault((field, scope), {"field": field, "quote": quote, "photo": field in applied})
        pair = next((
            [a, b] for (fa, sa), a in claims[0].items() for (fb, sb), b in claims[1].items()
            if fa != fb and ("both" in (sa, sb) or sa == sb != "unknown")
            and not (kind == "implant" and _separate_implants(fa, fb, sa))
        ), None)
        if pair:
            issues.append({"kind": kind, "fields": pair})
    return issues
