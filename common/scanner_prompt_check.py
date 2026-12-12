"""Advisory checks on the actual generator prompt, after all profile conversions."""

import json
import re

from .scanner_conflicts import description_conflicts
from .scanner_intent import EN_COLOR_PATTERN, RU_COLOR_PATTERN, _QUOTES, canonical_color, requested_background


def _positive_text(text):
    """Read JSON values (including escaped lettering), never keys or exclusions."""
    if text.lstrip().startswith(("{", "[")):
        try:
            pending = [json.loads(text)]
        except (ValueError, RecursionError):
            pass
        else:
            lines = []
            while pending:
                value = pending.pop()
                if isinstance(value, str):
                    lines.append(value)
                elif isinstance(value, dict):
                    for k, v in reversed(value.items()):
                        if k.lower().startswith(("negative", "exclude", "metadata")):
                            continue
                        if k.lower() in ("background", "background_color") and isinstance(v, str):
                            v = "Background " + v
                        pending.append(v)
                elif isinstance(value, list):
                    pending.extend(reversed(value))
            return "\n".join(lines)
    return re.split(r"(?im)^\s*negative(?: prompt)?\s*:", text, maxsplit=1)[0]


_NEGATED = re.compile(
    r"\b(?:not|no|without|remove|instead of|rather than|avoid|не|нет|без|убери|удали|вместо)\b", re.I,
)
_COMMAND = re.compile(
    r"^(?:please\s+)?(?:(?:change|replace|remove|preserve|keep|make)\s+"
    r"(?:(?:only|just)\s+)?(?:the|this|original|everything|it)\b"
    r"|(?:замени|измени|сделай|оставь|сохрани|убери|перекрась)\b)", re.I,
)

# Explicit count + known object only. Do not infer counts from singular nouns
# or match numbers belonging to neighbouring objects.
_COUNTS = (
    "one single один одна одно одну", "two both два две оба обе", "three три", "four четыре",
    "five пять", "six шесть", "seven семь", "eight восемь", "nine девять", "ten десять",
)
_NUMBER = {word: i for i, terms in enumerate(_COUNTS, 1) for word in [str(i), *terms.split()]}
_NUMBER["pair of"] = 2
_OBJECTS = (
    r"hands?|рук[аиу]?|кист[ьи]|кистей", r"fingers?|палец|пальц(?:а|ев)",
    r"stripes?|bands?|полос(?:а|ы|ок|ки)?", r"plates?|пластин[аыу]?",
    r"headlights?|headlamps?|фар[аыу]?", r"wheels?|кол[её]с[ао]?",
    r"bottles?|бутыл(?:к[аиу]|ок)", r"books?|книг[аиу]?", r"cups?|чаш(?:к[аиу]|ек)",
    r"cars?|автомобил(?:ь|я|ей)|машин[аыу]?", r"cats?|кот(?:а|ов)?|кош(?:к[аиу]|ек)",
    r"dogs?|собак[аиу]?", r"people|persons?|человек(?:а)?|людей",
    r"woman|women|женщин[аыу]?", r"man|men|мужчин[аыу]?",
    r"(?:table |desk )?lamps?|ламп[аыу]?",
)
_OBJECT = "|".join(f"(?P<item{i}>{pattern})" for i, pattern in enumerate(_OBJECTS))
_COLOR = rf"(?:{EN_COLOR_PATTERN}|{RU_COLOR_PATTERN})"
_ADJECTIVE = (
    rf"{_COLOR}|identical|visible|round|circular|small|large|bare|gloved|glass|metal|parallel|dark|light"
    r"|[а-яё]{2,24}(?:ые|ие|ая|яя|ую|юю|ых|их|ый|ий|ое|ее)"
)
_COUNT = re.compile(
    rf"\b({'|'.join(_NUMBER)})\s+(?:(?:{_ADJECTIVE})\s+){{0,3}}(?:{_OBJECT})\b", re.I,
)
_TOPICS = {
    "gaze": r"gaze|eyes|looks?|looking|взгляд|глаза|смотрит",
    "finger": r"fingertips?|fingers?|палец|пальц\w{1,3}",
    "head": r"face|head|лицо|голова",
    "front": r"front(?: end)?(?: of the (?:tram|car|bus|vehicle))?|передн\w{2,3} част[ьи]|передок",
}
_SIDE = (
    r"(?:frame[- ]|screen[- ])?(?:left|right)(?!\s+(?:hand|eye|finger|corner|wheel|door|headlight))"
    r"|влево|вправо|налево|направо|справа|слева"
)
_MOVEMENT = (
    r"is|are|the|points?|pointing|angled|tilted|turned|turns?|facing|faces|directed|extends?|"
    r"slightly|diagonally|towards?|to|at|on|up|down|and|"
    r"направлен\w?|пов[её]рнут\w?|указывает|расположен\w?|слегка|по диагонали|вверх|вниз|и"
)
_DIRECTION = re.compile(
    rf"\b({'|'.join(_TOPICS.values())})\s+(?:(?:{_MOVEMENT})\s+){{0,6}}({_SIDE})\b", re.I,
)
_BACKGROUND = re.compile(
    rf"\b(?:({_COLOR})\s+(?:(?:studio|seamless|solid|plain)\s+)?(?:background|backdrop|фон\w*)"
    rf"|(?:background|backdrop|фон)[: ]+(?:(?:color|is|appears|remains|solid|pure|deep|matte)\s+){{0,3}}({_COLOR}))\b", re.I,
)


def _clauses(text, *, skip_negated=True):
    for part in re.split(r"[.!?;\n]", _QUOTES.sub("…", text)):
        if part.strip() and (not skip_negated or not _NEGATED.search(part)):
            yield part.strip()


def _facts(clauses):
    facts = {}
    for part in clauses:
        for m in _COUNT.finditer(part):
            n = _NUMBER.get(m[1].lower())
            if n:
                facts.setdefault(("count", m.lastgroup), {})[n] = m[0]
        for m in _DIRECTION.finditer(part):
            if re.match(r"front (?:left|right) side\b", part[m.start():], re.I):
                continue
            topic = next(k for k, pattern in _TOPICS.items() if re.fullmatch(pattern, m[1], re.I))
            side = "left" if re.search(r"left|лев", m[2], re.I) else "right"
            facts.setdefault(("direction", topic), {})[side] = m[0]
    return facts


def frame_position_hint(request):
    """Disambiguate a named end's position in the frame from its visible side."""
    front = _facts(_clauses(request)).get(("direction", "front"), {})
    if len(front) == 1:
        side, phrase = next(iter(front.items()))
        if re.search(r"\b(?:слева|справа|on the|frame[- ])", phrase, re.I):
            return f"\nRequired composition: the front end is on the {side} of the frame."
    return ""


def check_prompt(text, *, request="", required_text=(), fragments=None, truncated=False, frame=1) -> list[dict]:
    """Return bounded evidence of possible loss, never a quality score or a rewrite."""
    issues = []

    def report(code, detail):
        issue = {"code": code, "detail": detail[:160], "frame": frame}
        if len(issues) < 8 and issue not in issues:
            issues.append(issue)

    if truncated:
        report("truncated", "")
    positive = _positive_text(text)
    if required_text:
        quoted = {m[0][1:-1] for m in _QUOTES.finditer(positive)}
        unquoted = _QUOTES.sub("…", positive)
        for literal in required_text:
            if literal and literal not in quoted and not re.search(r"(?<!\w)" + re.escape(literal) + r"(?!\w)", unquoted):
                report("lettering", literal)

    clauses = []
    for part in _clauses(positive, skip_negated=False):
        if part in required_text:
            continue
        if _COMMAND.match(part):
            report("command", part)
        if not _NEGATED.search(part):
            clauses.append(part)
    source = (
        part for block in fragments or () for f in block
        if f["field"] not in ("prompt", "negative_prompt") and not f["field"].startswith("style.")
        for part in _clauses(f["text"])
    )
    expected = _facts(source)
    expected.update(_facts(_clauses(request)))
    actual = _facts(clauses)
    for key, wanted in expected.items():
        found = actual.get(key, {})
        if len(wanted) == 1 and not wanted.keys() & found.keys():
            report(key[0], " → ".join([*wanted.values(), *found.values()]))

    colors = {}
    for clause in clauses:
        for m in _BACKGROUND.finditer(clause):
            color = canonical_color(m[1] or m[2])
            if color:
                colors[color] = m[0]
    targets = {requested_background(part) for part in re.split(r"[,.;\n]", _QUOTES.sub("…", request))} - {None}
    target = next(iter(targets)) if len(targets) == 1 else None
    if target and target not in colors:
        report("background", " → ".join([target, *colors.values()]))
    elif len(colors) > 1:
        report("background", " / ".join(colors.values()))

    # Distinct final clauses stand in for map fields, preserving explicit
    # anatomical scopes while avoiding comparisons against discarded fragments.
    if len(clauses) <= 256:
        rendered = [{"field": str(i), "text": part} for i, part in enumerate(clauses)]
        for conflict in description_conflicts(positive, rendered):
            report("conflict", " / ".join(f["quote"] for f in conflict["fields"]))
    return issues
