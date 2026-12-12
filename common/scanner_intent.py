"""Conservative RU/EN request hints. Quoted lettering is data, never a command."""
import json
import re

_QUOTES = re.compile(r'''«[^»\n]+»|“[^”\n]+”|„[^“\n]+“|"[^"\n]+"|(?<!\w)'[^'\n]+'(?!\w)''')
_LETTER = re.compile(
    r"\b(?:надпис\w*|вывеск\w*|табличк\w*|напиш\w*|написано|текст\w*|слово|буквами|"
    r"label|inscription|lettering|sign|text|write|reads?|says?|spells?|word|title|caption)\b", re.I)
_REMOVE = re.compile(r"\b(?:убери|удали|исключи|без|remove|delete|without|omit|no)\b", re.I)
_REPLACE = re.compile(r"\b(?:замени\w*|поменя\w*|replace|change|swap)\b", re.I)
_JOIN = re.compile(r"\s*(?:на|to|with|for|→|->)\s*", re.I)
_NEGATED = re.compile(r"\b(?:не|без|never|no|not|don't|don’t|without)\s+(?:ever\s+)?$", re.I)


def required_lettering(request):
    """Require explicit visible text, excluding old wording in a replacement."""
    matches = list(_QUOTES.finditer(request))
    required = []
    replacement = False
    for i, match in enumerate(matches):
        start = matches[i - 1].end() if i else 0
        prefix = re.split(r"[.!?;\n]", request[start:match.start()])[-1][-96:]
        suffix = request[match.end():matches[i + 1].start() if i + 1 < len(matches) else None]
        remove = _REMOVE.search(prefix)
        if not replacement and (not _LETTER.search(prefix)
                                or (remove and not _NEGATED.search(prefix[:remove.start()]))
                                or re.search(r"\b(?:don't|do not|не)\s+(?:write|пиши)\b", prefix, re.I)):
            continue
        replace = _REPLACE.search(prefix)
        replacement = bool(replace and not _NEGATED.search(prefix[:replace.start()])
                           and _JOIN.fullmatch(suffix) and i + 1 < len(matches))
        if not replacement:
            required.append(match.group()[1:-1])
    return tuple(dict.fromkeys(required))


def lettering_hint(request):
    words = required_lettering(request)
    if not words:
        return ""
    return "\nVisible lettering, exact case and original alphabet: " + json.dumps(words, ensure_ascii=False)


_STYLE = re.compile(
    r"\b(?:стилизу\w*|в стиле|как (?:фото\w*|акварел\w*|рисунок)|"
    r"преврати\s+[^.!?\n]{0,32}в (?:фото\w*|акварел\w*|рисунок)|"
    r"stylize|stylise|in the style of|render as|restyle)\b", re.I)
_EDIT = re.compile(
    r"\b(?:замени(?:ть|те)?|измени(?:ть|те)?|сдела(?:й|йте|ть)|поменя(?:й|йте|ть)|"
    r"перекрась(?:те)?|удали(?:ть|те)?|убери(?:те)?|добав(?:ь|ьте|ить)|"
    r"напиши(?:те)?|разверни(?:те)?|перемести(?:ть|те)?|"
    r"replace|recolor|recolour|change|make(?! sure\b)|swap|remove|delete|add|move|turn|write)\b", re.I)


def image_intent(request):
    plain = _QUOTES.sub(" ", request)
    for pattern, intent in ((_STYLE, "stylize"), (_EDIT, "edit")):
        for match in pattern.finditer(plain):
            if not _NEGATED.search(plain[:match.start()]):
                return intent
    return "edit" if requested_background(request) else "preserve"


# A standalone T2I prompt cannot refer back to the source. Drop only a
# trailing generic assurance, never a clause that actually describes a part.
_ASSURANCE = re.compile(
    r"(?<=[.!?])\s+(?:(?:everything else|all other (?:elements|details|features)) "
    r"(?:(?:remain|remains|are|is) unchanged|retain their original "
    r"(?:(?:positions?|materials?|orientations?|colou?rs?|shapes?|appearance|and)[ ,]*)+)"
    r"|вс[её] остальное (?:оста[её]тся )?без изменений)[.!]?$", re.I)


def trim_edit_assurance(text):
    return _ASSURANCE.sub("", text)


_ART_MEDIUM = (
    r"(?:digital (?:painting|artwork|illustration|render(?:ing)?)|"
    r"(?:3[- ]?d|CGI|computer[- ]generated) (?:render(?:ing)?|image|artwork|illustration)|"
    r"CGI|game screenshot|illustration|anime)"
)
_MEDIUM_DIAGNOSIS = re.compile(
    rf"^(?:(?:the|this) (?:(?:source|original|reference|input) )?"
    rf"(?:image|reference|picture|artwork|scene) (?:is|appears to be|looks like|was made as)\s+"
    rf"(?:an? )?(?:{_ART_MEDIUM}|rendered (?:in 3[- ]?d|digitally|with high fidelity))\b"
    rf"|(?:source|original|reference) medium\s*[:–—-]\s*(?:an? )?{_ART_MEDIUM}\b"
    rf"|(?:no|not|without) (?:an? )?{_ART_MEDIUM}\b)", re.I,
)
_ART_OPENING = re.compile(rf"^(?:an? )?{_ART_MEDIUM} (?:of|depicting|showing)\s+", re.I)
_ART_PROCESS = re.compile(
    rf"^(?:an? )?(?:(?:high[- ]resolution|detailed|stylized) )?{_ART_MEDIUM}\s+"
    r"(?:rendered|presented|reimagined|recreated|translated) as\b", re.I,
)
_MEDIA_ASIDE = re.compile(
    rf"(?:,\s*|\s+[—–]\s+)(?:rather than|not) (?:an? )?{_ART_MEDIUM}(?=[.!?]?$)", re.I,
)


def omit_reference_medium(text: str) -> str:
    """Keep the photographic description and remove source-medium commentary."""
    paragraphs = []
    for paragraph in re.split(r"\n\s*\n", text):
        sentences = []
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", paragraph.strip()):
            if not sentence or _MEDIUM_DIAGNOSIS.match(sentence) or _ART_PROCESS.match(sentence):
                continue
            sentence = _ART_OPENING.sub("A live-action photograph of ", sentence)
            sentences.append(_MEDIA_ASIDE.sub("", sentence))
        if sentences:
            paragraphs.append(" ".join(sentences))
    return "\n\n".join(paragraphs)


_COLORS = {
    "black": "черн", "white": "бел", "red": "красн", "blue": "син", "green": "зелен",
    "yellow": "желт", "gray": "сер", "pink": "розов", "purple": "фиолетов",
    "orange": "оранжев", "brown": "коричнев", "beige": "бежев",
}
EN_COLOR_PATTERN = _EN = "|".join(_COLORS) + "|grey"
RU_COLOR_PATTERN = _RU = "(?:" + "|".join(_COLORS.values()).replace("е", "[её]") + ")(?:ый|ий|ым|им|ого|его)"


def canonical_color(word):
    word = word.lower().replace("ё", "е").replace("grey", "gray")
    if word in _COLORS:
        return word
    if re.fullmatch(_RU, word):
        return next(name for name, root in _COLORS.items() if word.startswith(root))
    return None


_BACKGROUND = re.compile(
    rf"(?:(?:please\s+)?(?:change|replace|make|set|turn|switch)\s+(?:only\s+)?(?:the\s+)?"
    rf"(?:(?:{_EN})\s+)?(?:background|backdrop)(?: color)?\s+"
    rf"(?:from (?:{_EN})\s+)?(?:(?:to|with|into)\s+)?(?:a\s+)?(?P<en>{_EN})(?: (?:background|backdrop))?"
    rf"|(?:(?:замени|сделай|измени|поменяй|перекрась)\s+)?(?:только\s+)?"
    rf"(?:цвет\s+)?(?:{_RU}\s+)?фон(?:а)?\s+(?:(?:на|в)\s+)?(?P<ru>{_RU}))"
    r"(?:[.,;]\s*(?:остальное (?:оставь|сохрани|не меняй)|keep everything else(?: unchanged)?))?[.!]?"
)


def requested_background(request: str) -> str | None:
    """Only consume a standalone color change. Never discard a second instruction."""
    match = _BACKGROUND.fullmatch(request.strip().lower().replace("ё", "е"))
    if not match:
        return None
    return canonical_color(match["en"] or match["ru"])


_BG_COLOR = re.compile(
    rf"\b(?:(?:dark|light|pale|muted|off)[ -])?(?:{_EN})(?:-(?:{_EN}))?"
    rf"(?=\s+(?:(?:studio|seamless|plain|solid)\s+)?(?:background|backdrop)\b)|"
    rf"\b(?P<subject>(?:background|backdrop)(?: color)? (?:is |appears )?)"
    rf"(?:(?:dark|light|pale|muted|off)[ -])?(?:{_EN})(?:-(?:{_EN}))?\b", re.I)


def apply_background(fragments, color):
    """Work only on freshly compiled observations. Never mutate stored evidence."""
    found = False
    for paragraph in fragments:
        for entry in paragraph:
            if entry["field"] == "background_color":
                entry["text"] = f"The background is {color}."
                found = True
            else:
                # A sign may literally read "White background".
                parts = re.split(f"({_QUOTES.pattern})", entry["text"])
                for i in range(0, len(parts), 2):
                    parts[i], count = _BG_COLOR.subn(lambda m: (m["subject"] or "") + color, parts[i])
                    if count:
                        found = True
                entry["text"] = "".join(parts)
    if not found:
        fragments[0].append({"field": "prompt", "text": f"The background is {color}."})
