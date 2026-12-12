"""Conservative handling of source inscriptions in Scanner prose."""

import re


_TRANSCRIPTION_REQUEST = re.compile(
    r"\b(?:(?:read|transcribe|copy|quote|spell out|extract)\b[^.!?\n]{0,36}"
    r"\b(?:text|letters|lettering|inscription|sign|label|markings?|words)\b"
    r"|(?:прочитай|прочитать|перепиши|расшифруй|транскрибируй|скопируй)\b[^.!?\n]{0,36}"
    r"\b(?:надпис\w*|вывеск\w*|текст\w*|букв\w*|маркировк\w*))",
    re.IGNORECASE,
)
_NEGATED = re.compile(r"\b(?:do not|don't|never|не)\s+$", re.IGNORECASE)
_WORDING = r'''"[^"\n]+"|“[^”\n]+”|«[^»\n]+»|(?<!\w)'[^'\n]+'(?!\w)'''
_UPPERCASE_WORDING = r"(?-i:[A-ZА-ЯЁ0-9][A-ZА-ЯЁ0-9-]+(?:[ \t]+[A-ZА-ЯЁ0-9][A-ZА-ЯЁ0-9-]+){0,5})(?![\w-])"
_INSCRIPTION = re.compile(
    r"(?P<mark>\b(?:sign(?:board)?|label|logo|inscription|lettering|text|markings?)\b"
    r"[^.!?;:\n\"“”«»]{0,52}?(?::\s*(?:one|another|the first|the second)\b"
    r"[^.!?;:\n\"“”«»]{0,28}?)?)\s+(?P<verb>reads?|reading|says?|saying|spells?|spelling|"
    r"displays?|displaying|bears?|bearing)\s+"
    rf"(?P<wording>(?:{_WORDING})(?:\s*(?:,|and|or)\s*(?:{_WORDING}))*|{_UPPERCASE_WORDING})"
    r"(?:\s+in\s+(?P<color>white|black|red|yellow|blue|green|gold|silver)\s+(?:letters|lettering|characters)\b)?",
    re.IGNORECASE,
)
_MARKING_LIST = re.compile(
    rf"(?P<mark>\b(?:text|inscription|lettering|markings?)\s*):\s*"
    rf"(?P<wording>(?:{_WORDING})(?:\s*(?:,|and|or)\s*(?:{_WORDING}))*)",
    re.IGNORECASE,
)
_RUSSIAN_INSCRIPTION = re.compile(
    r"(?P<mark>\b(?:вывеск\w*|табличк\w*|наклейк\w*|надпис\w*|маркировк\w*)\b"
    r"[^.!?;:\n\"“”«»]{0,52}?)\s*(?:гласит\s+|читаетс[яь]\s+|с\s+(?:текстом|надписью)\s*:?\s*|:\s*)"
    rf"(?P<wording>{_WORDING}|{_UPPERCASE_WORDING})",
    re.IGNORECASE,
)


def suppress_unsolicited_transcriptions(text: str, user_request: str) -> str:
    """Remove unsolicited quoted readings while retaining the sign in the scene."""
    if any(not _NEGATED.search(user_request[:match.start()]) for match in _TRANSCRIPTION_REQUEST.finditer(user_request)):
        return text

    supplied = {match[0][1:-1].strip() for match in re.finditer(_WORDING, user_request)}

    def replace(match: re.Match[str]) -> str:
        quoted = [literal[0][1:-1].strip() for literal in re.finditer(_WORDING, match["wording"])]
        wording = quoted or [match["wording"]]
        if all(value in supplied or re.search(rf"(?<!\w){re.escape(value)}(?!\w)", user_request)
               for value in wording):
            return match[0]
        mark = match["mark"].rstrip()
        verb = match.groupdict().get("verb")
        if verb is None:
            return f"{mark} with indistinct characters"
        color = match["color"]
        lettering = f"indistinct {color.lower()} lettering" if color else "indistinct lettering"
        if verb.lower().endswith("ing"):
            return f"{mark} with {lettering}"
        if ":" in mark:
            return f"{mark} bears {lettering}"
        if re.search(r"\b(?:lettering|text|markings?)\b", mark, re.IGNORECASE):
            return f"{mark} is visible"
        return f"{mark} bears {lettering}"

    def replace_russian(match: re.Match[str]) -> str:
        result = replace(match)
        return result if result == match[0] else f"{match['mark'].rstrip()} с неразборчивыми символами"

    return _RUSSIAN_INSCRIPTION.sub(replace_russian, _MARKING_LIST.sub(replace, _INSCRIPTION.sub(replace, text)))
