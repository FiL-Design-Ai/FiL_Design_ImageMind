import json

import pytest

from executor_harness import as_the_executor_calls_it
from FiL_Design_ImageMind.common.scanner_intent import requested_background, required_lettering, trim_edit_assurance
from FiL_Design_ImageMind.common.scanner_v3 import resolve_v3_intent
from FiL_Design_ImageMind.nodes import node_scanner

execute = as_the_executor_calls_it(node_scanner.FiLOpticScanner)
CONFIG = {"provider": "ollama", "model": "qwen3"}


def test_only_generic_trailing_assurance_is_removed():
    assert trim_edit_assurance("A house. All other details remain unchanged.") == "A house."
    text = 'A house. A sign reads “Everything else remains unchanged.”'
    assert trim_edit_assurance(text) == text


@pytest.mark.parametrize("request_text,expected", [
    ("Замени красный на синий", "edit"),
    ("Сделай в стиле акварели", "stylize"),
    ("Render as a watercolor", "stylize"),
    ("Don't change the color. Keep the sign “MOVE”.", "preserve"),
    ("Сохрани надпись «Добавь»", "preserve"),
    ("Describe the lighting", "preserve"),
])
def test_auto_and_explicit_intents(request_text, expected):
    assert resolve_v3_intent("auto", True, True, request_text) == expected
    assert resolve_v3_intent("auto", False, True, request_text) == "create"
    assert resolve_v3_intent("preserve", True, True, request_text) == "preserve"


@pytest.mark.parametrize("words,expected", [
    ('Сделай вывеску красной, надпись „ЛУНА“ оставь', ("ЛУНА",)),
    ('Замени надпись «СТАРОЕ» на «НОВОЕ»', ("НОВОЕ",)),
    ('The sign reads "#42 Café  東京". Style "noir".', ("#42 Café  東京",)),
    ('Remove the sign "SALE".', ()),
    ('Do not replace the sign "SALE" with "NEW".', ("SALE",)),
    ('Use a "cinematic" look.', ()),
])
def test_visible_text_only(words, expected):
    assert required_lettering(words) == expected


@pytest.mark.parametrize("words,expected", [
    ("Change only the background to black.", "black"),
    ("Замени белый фон на чёрный.", "black"),
    ("сделай фон синим", "blue"),
    ("Don't change the background to black.", None),
    ("Сделай фон чёрным и добавь силуэт", None),
])
def test_atomic_background(words, expected):
    assert requested_background(words) == expected


def test_background_replacement_preserves_source_and_other_colors():
    scene = dict(schema_version=3, width=900, height=1200, subject="a white bottle",
                 crop=None, composition="The white bottle stands against a white background.",
                 source_medium=None, medium_evidence=None, pose=None, background_color="White.",
                 elements=[dict(id="label", kind="graphic", material=None,
                                appearance='The white label reads "White background".')],
                 overlaps=[], lighting=None)
    settings = dict(scene_map=json.dumps({"scene": scene}), scene_map_enabled=True, language="en",
                    agent="None", model_type="Prose (DiT)")
    output, _, meta = execute(**settings, prompt="Замени белый фон на чёрный.")
    assert 'stands against a black background' in output
    assert 'white label reads "White background"' in output
    assert "Замени" not in output and "white bottle" in output
    assert meta["scene_map"]["scene"]["composition"] == scene["composition"]
    assert meta["intent"] == "edit" and not meta["vision_read"]
    _, _, meta = execute(**settings, prompt="Remove the bottle.")
    assert "unresolved_edit" in {w["code"] for w in meta["prompt_warnings"]}


def test_long_prose_keeps_sentence_order_and_exact_typography(monkeypatch):
    prose = 'A small café. The sign reads “ЛУНА”. Inside, two lamps glow.\n\n' + 'Rain falls. ' * 8
    monkeypatch.setattr(node_scanner._model_client, "generate", lambda **kw: prose)
    output, _, meta = execute(config=CONFIG, prompt="На вывеске напиши «ЛУНА».", model_type="Prose (DiT)")
    assert output == prose.strip()
    assert "ЛУНА" in meta["sent_prompt"]["user"]
    assert "supplied wording verbatim" not in meta["sent_prompt"]["system"]


def test_warnings_check_actual_adapter_output(monkeypatch):
    monkeypatch.setattr(node_scanner._model_client, "generate", lambda **kw: 'A sign reads "ЛУНА".')
    monkeypatch.setattr(node_scanner, "post_convert_prompt", lambda *args, **kw: ("A sign.", {}))
    output, raw, meta = execute(config=CONFIG, prompt="Надпись «ЛУНА»", model_type="QWEN")
    assert output == "A sign."
    assert json.loads(raw)["prompt_warnings"] == meta["prompt_warnings"]
    assert any("ЛУНА" in w["detail"] for w in meta["prompt_warnings"])


def test_caption_adapter_only_injects_explicit_lettering(monkeypatch):
    monkeypatch.setattr(node_scanner._model_client, "generate",
                        lambda **kw: '{"high_level_description":"A red sign"}')
    output, _, _ = execute(config=CONFIG, prompt='Style "vintage". The sign reads «ЛУНА».',
                           model_type="Ideogram 4", response_format="json")
    elements = json.loads(output)["compositional_deconstruction"]["elements"]
    assert [e["text"] for e in elements if e.get("type") == "text"] == ["ЛУНА"]


def test_batch_warnings_are_per_frame_and_separate_from_output(monkeypatch):
    import torch

    replies = iter(['The sign reads "ЛУНА".', 'The sign reads "LUNA".'])
    monkeypatch.setattr(node_scanner._model_client, "generate", lambda **kw: next(replies))
    monkeypatch.setattr(node_scanner._processor, "process_batch", lambda img: (["a", "b"], 32, 32))
    output, _, meta = execute(
        config={"provider": "ollama", "model": "qwen3-vl"}, image=torch.zeros(2, 32, 32, 3),
        prompt="Замени надпись «СОЛНЦЕ» на «ЛУНА».", model_type="Prose (DiT)",
    )
    assert meta["intent"] == "edit"
    assert meta["prompt_warnings"] == [{"code": "lettering", "detail": "ЛУНА", "frame": 2}]
    assert output == 'The sign reads "ЛУНА".\n\n---\n\nThe sign reads "LUNA".'
