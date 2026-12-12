import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import torch
from comfy.sd1_clip import SD1ClipModel, SDClipModel

from executor_harness import as_the_executor_calls_it
from FiL_Design_ImageMind.nodes import node_scanner

execute = as_the_executor_calls_it(node_scanner.FiLOpticScanner)


def test_scanner_rejects_encoder_whose_clip_wrapper_exposes_generate():
    model = SDClipModel.__new__(SDClipModel)
    torch.nn.Module.__init__(model)
    model.transformer = object()
    encoder = SD1ClipModel.__new__(SD1ClipModel)
    torch.nn.Module.__init__(encoder)
    encoder.clip = "clip_l"
    encoder.clip_l = model
    clip = SimpleNamespace(
        cond_stage_model=encoder, tokenize=Mock(), generate=Mock(), decode=Mock(),
    )

    with pytest.raises(RuntimeError, match="не умеет генерировать текст|cannot generate text"):
        execute(clip=clip, prompt="a teapot")
    clip.generate.assert_not_called()


def test_scanner_rejects_text_only_tokenizer_when_image_is_connected():
    clip = Mock()
    clip.tokenize.return_value = {"text": [[(123, 1.0)]]}

    with pytest.raises(RuntimeError, match="не приняла изображение|did not accept the image"):
        execute(clip=clip, image=torch.zeros(1, 16, 32, 3))
    clip.generate.assert_not_called()


def test_scanner_clip_scales_each_frame_and_cleans_up_between_generations(monkeypatch):
    calls = []
    clip = Mock()

    def tokenize(_prompt, *, image, images, **_kwargs):
        assert images[0] is image
        calls.append(("frame", tuple(image.shape), float(image[0, 0, 0, 0])))
        return {"vision": [[({"type": "image", "data": image}, 1.0)]]}

    clip.tokenize.side_effect = tokenize
    clip.generate.side_effect = lambda *_args, **kwargs: calls.append(
        ("generate", kwargs["temperature"], kwargs["max_length"])
    )
    clip.decode.side_effect = ["A dark rectangle on a flat background.", "A bright rectangle on a flat background."]
    monkeypatch.setattr(node_scanner, "reset_clip_generation_runtime", lambda: calls.append(("reset",)))
    image = torch.stack([torch.zeros(80, 160, 3), torch.ones(80, 160, 3)])

    result = execute(
        clip=clip, image=image, prompt_mode="Two-Stage",
        config={"provider": "google", "model": "gemini", "max_image_side": 128, "temperature": 0.35, "max_tokens": 128},
    )

    assert calls == [
        ("frame", (1, 64, 128, 3), 0.0), ("generate", 0.35, 625),
        ("frame", (1, 64, 128, 3), pytest.approx(1.0)), ("reset",), ("generate", 0.35, 625),
    ]
    assert result.args[0].split("\n\n---\n\n") == [
        "A dark rectangle on a flat background.", "A bright rectangle on a flat background.",
    ]
    metadata = json.loads(result.args[1])
    assert metadata["provider"] == "comfy_clip"
    assert metadata["clip_image_size"] == {"width": 128, "height": 64}
    assert metadata["decision_trace"]["pipeline_selected"] == "Hybrid"
    assert len(metadata["image_runs"]) == 2


@pytest.mark.parametrize("role", ["Portrait", "Raw Realism"])
def test_scanner_passes_local_reference_notes_to_the_writer_for_each_image(monkeypatch, role):
    clip = Mock()
    clip.tokenize.return_value = {"vision": [[({"type": "image"}, 1.0)]]}
    clip.generate.return_value = [0]
    if role == "Portrait":
        clip.decode.side_effect = [
            '{"left_eye":{"state":"covered","covering":"a plate"},"right_eye":{"state":"closed","color":"red"},"gaze":"down"}',
            "A dark plate covers the eye.",
            '{"left_eye":{"state":"narrow","color":"green"},"gaze":"right"}',
            "An eye with a green iris.",
        ]
        first = "The eye at frame-left is covered by a plate."
        second = "The eye at frame-left is slightly open, with a green iris."
    else:
        clip.decode.side_effect = [
            '{"boundary":"Metal visible in a gap below the cheek."}',
            "A dark plate covers the eye.",
            '{"boundary":"A slim bar lies over the skin."}',
            "A slim metal edge beneath the cheek.",
        ]
        first = "Metal visible in a gap below the cheek."
        second = "A slim bar lies over the skin."
    monkeypatch.setattr(node_scanner, "reset_clip_generation_runtime", lambda: None)
    image = torch.stack([torch.zeros(16, 16, 3), torch.ones(16, 16, 3)])

    result = execute(clip=clip, image=image, agent=role, creative_freedom="Exact")

    prompts = [call.args[0] for call in clip.tokenize.call_args_list if "Focused observations" in call.args[0]]
    assert len(prompts) == 2
    assert first in prompts[0]
    assert second in prompts[1]
    assert first not in prompts[1]
    notes = json.loads(result.args[1])["reference_notes"]
    assert first in notes["1"] and second in notes["2"]
    if role == "Portrait":
        assert "red iris" not in notes["1"] and "downward" not in notes["1"]
