import pytest

from FiL_Design_ImageMind.common.scanner_signage import suppress_unsolicited_transcriptions


@pytest.mark.parametrize("text, expected", [
    ('A black sign reads "PARIS KIMBS" above the glass.', "A black sign bears indistinct lettering above the glass."),
    ('A black sign with white lettering reads "PARIS KIMBS" above the glass.', "A black sign with white lettering is visible above the glass."),
    ('There is a sign reading “PARIS KIMBOS” over the entrance.', "There is a sign with indistinct lettering over the entrance."),
    ('The panel bears embossed markings: "EVE" and "442".', "The panel bears embossed markings with indistinct characters."),
    ("A sign reads PARIS KIMBS above the glass.", "A sign bears indistinct lettering above the glass."),
    ('A black sign above reads “PARIS KIMBOS” in white letters.', "A black sign above bears indistinct white lettering."),
    ('Two rectangular markings appear: one near the front reads "EVE" in white lettering, and another is visible.',
     "Two rectangular markings appear: one near the front bears indistinct white lettering, and another is visible."),
    ("Синяя вывеска с надписью «МАГАЗИН» над входом.", "Синяя вывеска с неразборчивыми символами над входом."),
    ('A child says "hello" near a green sign.', 'A child says "hello" near a green sign.'),
])
def test_unsolicited_source_transcription(text, expected):
    assert suppress_unsolicited_transcriptions(text, "Paint the scene in gouache.") == expected


@pytest.mark.parametrize("user_prompt", [
    'Keep the sign reading "MISO BREAD".',
    "The sign should say MISO BREAD.",
    "Read the text on the sign.",
    "Прочитай надпись на вывеске.",
])
def test_explicit_transcription_or_supplied_wording_is_retained(user_prompt):
    text = 'A sign reads “MISO BREAD” above the door.'
    assert suppress_unsolicited_transcriptions(text, user_prompt) == text


def test_an_instruction_to_omit_a_transcription_keeps_the_guard_active():
    assert suppress_unsolicited_transcriptions(
        'A sign reads "PARIS KIMBS".', "Do not copy the text from the sign.",
    ) == "A sign bears indistinct lettering."
