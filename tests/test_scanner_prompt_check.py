import json

import pytest

from FiL_Design_ImageMind.common.scanner_prompt_check import check_prompt, frame_position_hint


def codes(text, **kwargs):
    return [issue["code"] for issue in check_prompt(text, **kwargs)]


def test_position_hint_distinguishes_the_front_from_a_visible_corner():
    assert "on the right" in frame_position_hint("Сохрани переднюю часть справа в кадре")
    assert "on the left" in frame_position_hint("The front end is on the left side of the frame")
    for request in ("front left corner", "front right side", "front faces left",
                    "The sign reads ‘LEFT’.", "Передок справа. Передок слева."):
        assert frame_position_hint(request) == ""


def test_case_alphabet_and_word_boundaries_of_lettering():
    for text in ("LUNA", "Луна", "ЛУНАР", "A sign reads “ЛУНА СТУДИЯ”."):
        assert check_prompt(text, required_text=("ЛУНА",), frame=2) == [
            {"code": "lettering", "detail": "ЛУНА", "frame": 2},
        ]
    assert not check_prompt('A sign reads “ЛУНА”.', required_text=("ЛУНА",))


def test_json_escapes_and_exclusions():
    data = {"elements": [{"text": "ЛУНА"}], "background": "black", "negative_prompt": "white background"}
    assert not check_prompt(json.dumps(data), request="Сделай фон чёрным", required_text=("ЛУНА",))
    assert codes('{"ЛУНА":"LUNA", "negative":"ЛУНА"}', required_text=("ЛУНА",)) == ["lettering"]
    assert codes("LUNA\nNegative prompt: ЛУНА", required_text=("ЛУНА",)) == ["lettering"]


@pytest.mark.parametrize(("text", "request_text", "expected"), [
    ("A white background. A black backdrop.", "", ["background"]),
    ("A red bottle against a white background.", "Замени фон на красный.", ["background"]),
    ("A red bottle against a black background.", "Замени фон на чёрный, сохрани бутылку.", []),
    ("Change only the background to black.", "", ["command"]),
    ("Сделай фон чёрным.", "", ["command"]),
    ("Remove the table.", "", ["command"]),
    ('A white sign reads “Change the background”. Black backdrop.', "", []),
    ("Three books, two bottles", "Две книги и три бутылки", ["count", "count"]),
    ("One lamp, two red books", "Две красные книги", []),
    ("Two identical table lamps rest on the table.", "Две настольные лампы.", []),
    ("Three desk lamps.", "Две настольные лампы.", ["count"]),
    ("Two round headlights. Front angled slightly toward the left.",
     "Сохрани две круглые фары, переднюю часть справа в кадре.", ["direction"]),
    ("A pair of round headlamps. Front end on the right.",
     "Сохрани две круглые фары, переднюю часть справа в кадре.", []),
    ("The right index finger points left. She looks right.", "Палец направлен вправо.", ["direction"]),
    ("The right index finger points frame-left.", "Палец направлен влево.", []),
    ("The front right corner is visible.", "Сохрани переднюю часть справа в кадре.", ["direction"]),
    ("His left hand covers his eye.", "Взгляд направлен влево.", ["direction"]),
    ('A sign reads "Two hands".', "Both hands are visible.", ["count"]),
    ("A book.", "Do not show two hands.", []),
    ("Her left hand is bare. Her right hand is gloved.", "", []),
    ("Her left hand is bare. Her left hand is gloved.", "", ["conflict"]),
])
def test_scoped_claims(text, request_text, expected):
    assert codes(text, request=request_text) == expected


def test_map_loss_after_conversion_and_request_priority():
    fragments = [[
        {"field": "pose", "text": "The finger points toward frame-left."},
        {"field": "elements.lights.appearance", "text": "Two headlights."},
        {"field": "negative_prompt", "text": "Three wheels."},
    ]]
    assert codes("Three headlights.", fragments=fragments, request="Три фары.") == ["direction"]
    assert not codes("Three headlights. Finger points left.", fragments=fragments, request="Три фары.")


def test_evidence_is_bounded_and_truncation_visible():
    issues = check_prompt("x", required_text=tuple(str(i) * 240 for i in range(20)), truncated=True)
    assert issues[0]["code"] == "truncated"
    assert len(issues) <= 8 and all(len(x["detail"]) <= 160 for x in issues)
