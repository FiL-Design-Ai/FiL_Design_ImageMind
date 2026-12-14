import json
import re
from hashlib import sha256
from types import SimpleNamespace

import pytest
import torch

from FiL_Design_ImageMind.common.base import InferenceError
from FiL_Design_ImageMind.common.localization import t
from FiL_Design_ImageMind.nodes import node_photo_reconstruction as node


_GEMINI = {"provider": "google", "model": "gemini-3.5-flash-lite", "temperature": 0.2}
_LANDMARKS = {
    "frame": "The door fills the left half.",
    "figure": "The handle crosses the lower-left panel.",
    "set": "A painted wall stands behind the door.",
    "light": "Window light falls on the handle from frame-right.",
    "preserve": {
        "view": "the door fills the left half, seen square-on",
        "surface": "a hairline groove turns down beside the handle",
        "light": "a warm stripe rises from the latch to the top hinge",
    },
}
_FINAL = (
    "A live-action photograph of a blue theater door. The paper label reads «№ 5». "
    "The door fills the left half, seen square-on. A hairline groove turns down beside the handle. "
    "A warm stripe rises from the latch to the top hinge."
)


def test_review_has_the_original_and_only_its_prompt_goes_to_the_generator(monkeypatch):
    requests = []
    draft = "A live-action photograph of a blue theater door."
    final = _FINAL

    def generate(**options):
        requests.append(options)
        if len(requests) == 1:
            return json.dumps({"prompt": draft})
        if len(requests) == 2:
            return json.dumps(_LANDMARKS)
        return json.dumps({"prompt": final, "corrections": ["Restored the door label."]})

    monkeypatch.setattr(node, "_model_client", SimpleNamespace(generate=generate))
    prompt, raw_review = node.FiLPhotoReconstruction.execute(torch.zeros((1, 10, 20, 3)), _GEMINI).result
    review = json.loads(raw_review)

    first, second, third = requests
    assert first["images"] == second["images"] == third["images"] and len(third["images"]) == 1
    assert draft not in second["user_prompt"]
    assert draft in third["user_prompt"] and _LANDMARKS["frame"] in third["user_prompt"]
    assert [call["temperature"] for call in requests] == [0.2, 0.0, 0.0]
    assert all(call["model"] == _GEMINI["model"] for call in requests)
    assert prompt == final
    assert review["draft"] == draft
    assert review["landmarks"] == _LANDMARKS
    assert review["reference_size"] == [20, 10]
    assert review["prompt_sha256"] == sha256(final.encode()).hexdigest()
    assert review["landmark_repair"] is False


@pytest.mark.parametrize("repair_succeeds", [True, False])
def test_review_must_preserve_landmark_text_before_releasing_prompt(monkeypatch, repair_succeeds):
    requests = []
    incomplete = _FINAL.replace("A warm stripe rises from the latch to the top hinge.", "The door is warmly lit.")

    def generate(**options):
        requests.append(options)
        if len(requests) == 1:
            return '{"prompt": "A live-action photograph of a blue theater door."}'
        if len(requests) == 2:
            return json.dumps(_LANDMARKS)
        if len(requests) == 3 or not repair_succeeds:
            return json.dumps({"prompt": incomplete, "corrections": []})
        return json.dumps({"prompt": _FINAL, "corrections": ["Restored the shape of the light."]})

    monkeypatch.setattr(node, "_model_client", SimpleNamespace(generate=generate))
    image = torch.zeros((1, 10, 20, 3))
    prompt, raw_review = node.FiLPhotoReconstruction.execute(image, _GEMINI).result
    review = json.loads(raw_review)
    assert review["landmark_repair"] is True
    if repair_succeeds:
        assert prompt == _FINAL
        assert not review.get("restored_details")
    else:
        assert review["restored_details"] == ["light"]
        assert prompt.endswith("A warm stripe rises from the latch to the top hinge.")

    assert len(requests) == 4
    assert "Fix these required details: light" in requests[-1]["user_prompt"]
    assert requests[1]["images"] == requests[-1]["images"]


@pytest.mark.parametrize("band", [None, "", "[[LIGHT_BAND_DIRECTION]]. [[LIGHT_BAND_DIRECTION]]"])
def test_missing_view_and_light_after_retry_are_restored_from_the_same_reference(monkeypatch, band):
    landmarks = _LANDMARKS.copy()
    light = _LANDMARKS["preserve"]["light"]
    if band is not None:
        landmarks["hard_light_band"] = dict(left_point="the latch", right_point="the hinge", left_y=55, right_y=30)
        light = "The light band rises from the latch on the left to the hinge on the right."
    draft = "A live-action photograph of a blue door."
    incomplete = draft + " A hairline groove turns down beside the handle. " + (band or "")
    response = {"prompt": incomplete, "corrections": ["Kept the blue finish."]}
    answers = iter([{"prompt": draft}, landmarks, response, response])
    monkeypatch.setattr(node, "_model_client", SimpleNamespace(generate=lambda **kw: json.dumps(next(answers))))
    prompt, raw = node.FiLPhotoReconstruction.execute(torch.zeros((1, 10, 20, 3)), _GEMINI).result
    review = json.loads(raw)
    assert prompt.startswith(draft)
    for phrase in (_LANDMARKS["preserve"]["view"], _LANDMARKS["preserve"]["surface"], light):
        assert prompt.casefold().count(phrase.casefold()) == 1
    assert "[[" not in prompt and ".." not in prompt
    assert review["restored_details"] == ["view", "light"]
    assert review["corrections"] == response["corrections"]
    assert review["prompt_sha256"] == sha256(prompt.encode()).hexdigest()


@pytest.mark.parametrize(("left_y", "right_y", "direction"), [(55, 30, "rises"), (30, 55, "falls")])
def test_hard_light_band_uses_image_heights_to_lock_the_slope(monkeypatch, left_y, right_y, direction):
    landmarks = _LANDMARKS | {
        "hard_light_band": {
            "left_point": "the latch",
            "right_point": "the hinge",
            "left_y": left_y,
            "right_y": right_y,
        },
    }
    phrase = f"The light band {direction} from the latch on the left to the hinge on the right."

    def generate(**options):
        message = options["user_prompt"]
        if "Return a JSON object with one field" in message:
            return '{"prompt": "A live-action photograph of a blue theater door."}'
        if "Review data" not in message:
            return json.dumps(landmarks)
        assert phrase in message
        final = _FINAL.replace("A warm stripe rises from the latch to the top hinge.", "[[LIGHT_BAND_DIRECTION]]")
        return json.dumps({"prompt": final, "corrections": []})

    monkeypatch.setattr(node, "_model_client", SimpleNamespace(generate=generate))
    prompt, raw_review = node.FiLPhotoReconstruction.execute(torch.zeros((1, 10, 20, 3)), _GEMINI).result
    assert phrase in prompt
    assert json.loads(raw_review)["landmarks"]["preserve"]["light"] == phrase


@pytest.mark.parametrize("outcome", [
    "invalid JSON",
    '{"prompt": "An illustration of a blue theater door.", "corrections": ["Matched source medium."]}',
    InferenceError("provider could not answer"),
])
def test_invalid_or_failed_review_cannot_release_an_unchecked_prompt(monkeypatch, outcome):
    def generate(**options):
        if "Return a JSON object with one field" in options["user_prompt"]:
            return '{"prompt": "A live-action photograph of a blue theater door."}'
        if "Review data" not in options["user_prompt"]:
            return json.dumps(_LANDMARKS)
        if isinstance(outcome, InferenceError):
            raise outcome
        return outcome

    monkeypatch.setattr(node, "_model_client", SimpleNamespace(generate=generate))
    with pytest.raises(RuntimeError, match="reference review"):
        node.FiLPhotoReconstruction.execute(torch.zeros((1, 10, 20, 3)), _GEMINI)


def test_node_requires_a_single_reference_and_gemini():
    image_message = t("photo_reconstruction_image", "Connect one reference image.")
    with pytest.raises(ValueError, match=re.escape(image_message)):
        node.FiLPhotoReconstruction.execute(torch.zeros((2, 10, 20, 3)), _GEMINI)
    with pytest.raises(ValueError, match="Gemini"):
        node.FiLPhotoReconstruction.execute(torch.zeros((1, 10, 20, 3)), {"provider": "ollama"})
