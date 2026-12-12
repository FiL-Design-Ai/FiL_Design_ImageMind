import folder_paths
import pytest
import torch
from comfy_api.latest import io
from comfy_execution.graph_utils import ExecutionBlocker
from executor_harness import as_the_executor_calls_it

from FiL_Design_ImageMind.common.localization import t
from FiL_Design_ImageMind.common.pause_gate import prepare_pause_prompt
from FiL_Design_ImageMind.nodes import node_pause


def _node(class_type, **inputs):
    return {"class_type": class_type, "inputs": inputs}


def test_pause_prompt_handles_chained_gates_and_independent_outputs():
    prompt = {
        "1": _node("EmptyImage"),
        "2": _node("FiLPause", image=["1", 0], latent=["8", 0], mode="pause"),
        "3": _node("ImageScale", image=["2", 0]),
        "4": _node("FiLPause", image=["3", 0], mode="pause"),
        "5": _node("PreviewImage", images=["4", 0]),
        "6": _node("PreviewImage", images=["1", 0]),
        "7": _node("SaveLatent", samples=["2", 1]),
        "8": _node("EmptyLatentImage"),
    }

    def targets(**kwargs):
        request = prepare_pause_prompt({"prompt": prompt, **kwargs})
        return set(request["partial_execution_targets"])

    assert targets() == {"1", "2", "6", "8"}
    assert targets(partial_execution_targets=["5"]) == {"2"}
    assert targets(partial_execution_targets=["6"]) == {"6"}

    prompt["2"]["inputs"]["action"] = "resume-token"
    assert targets() == {"2", "3", "4", "7"}
    assert prompt["2"]["inputs"] == {"mode": "pause", "action": "resume-token"}
    assert prompt["5"]["inputs"]["images"] == ["4", 0]


def test_pause_replays_original_image_batch_and_latent_metadata(monkeypatch, tmp_path):
    monkeypatch.setattr(node_pause, "_CAPTURES", node_pause.OrderedDict())
    monkeypatch.setattr(folder_paths, "temp_directory", str(tmp_path))
    execute = as_the_executor_calls_it(node_pause.FiLPause, hidden={io.Hidden.unique_id: "5"})
    image = torch.rand((2, 64, 64, 3))
    latent = {
        "samples": torch.rand((2, 4, 8, 8), dtype=torch.float16),
        "noise_mask": torch.rand((2, 8, 8)),
        "batch_index": [9, 3],
        "custom_metadata": {"nested": (True, 123)},
    }

    paused = execute(image=image, latent=latent)
    assert all(isinstance(value, ExecutionBlocker) for value in paused.result)
    preview = paused.ui["fil_pause"][0]
    assert len(preview["images"]) == 2
    assert preview["latent_shape"] == [2, 4, 8, 8]

    continued = execute(action=preview["token"])
    assert continued[0] is image
    assert continued[1] is latent
    assert continued.ui["fil_pause"][0]["status"] == "continued"

    latent_only = execute(latent=latent, mode="pass")
    assert isinstance(latent_only[0], ExecutionBlocker)
    assert latent_only[1] is latent
    with pytest.raises(ValueError) as exc:
        execute(action="missing")
    assert str(exc.value) == t("pause_expired")


def test_linked_controls_from_an_old_prompt_do_not_override_pause():
    gate = _node("FiLPause", mode=["1", 0], action=["1", 0], image=["2", 0], latent=["3", 0])
    prompt = {
        "1": _node("Reroute"),
        "2": _node("EmptyImage"),
        "3": _node("EmptyLatentImage"),
        "4": gate,
        "5": _node("PreviewImage", images=["4", 0]),
    }

    request = prepare_pause_prompt({"prompt": prompt})

    assert gate["inputs"] == {"mode": "pause", "image": ["2", 0], "latent": ["3", 0]}
    assert "5" not in request["partial_execution_targets"]
