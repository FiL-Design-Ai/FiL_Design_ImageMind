import base64
import io
import json
import os
from types import SimpleNamespace

import folder_paths
import pytest
import torch
from PIL import Image
from safetensors.torch import save_file

from FiL_Design_ImageMind.common import local_llm, provider_runtime
from FiL_Design_ImageMind.common.config import COMFY_LOCAL_PROVIDER, is_model_vision_capable
from FiL_Design_ImageMind.common.models import ModelClient
from FiL_Design_ImageMind.nodes.node_prompt_director import FiLPromptDirector
from FiL_Design_ImageMind.nodes.node_provider import FiLProviderLoader
from FiL_Design_ImageMind.nodes.node_scanner import FiLOpticScanner


@pytest.fixture
def text_encoders(monkeypatch, tmp_path):
    _, extensions = folder_paths.folder_names_and_paths["text_encoders"]
    monkeypatch.setitem(folder_paths.folder_names_and_paths, "text_encoders", ([str(tmp_path)], extensions))
    monkeypatch.setattr(folder_paths, "filename_list_cache", {})
    monkeypatch.setattr(local_llm, "_loaded", None)
    return tmp_path


def _write_qwen3vl(path, *, full=True, visual_prefix="model.visual."):
    keys = {
        "model.embed_tokens.weight": torch.ones(1),
        "model.norm.weight": torch.ones(2560),
        f"{visual_prefix}deepstack_merger_list.0.norm.weight": torch.ones(1),
        f"{visual_prefix}patch_embed.proj.weight": torch.ones(1),
    }
    if full:
        keys["model.layers.35.input_layernorm.weight"] = torch.ones(1)
    save_file(keys, str(path))


def test_catalogue_reads_nested_models_and_excludes_incomplete_encoders(text_encoders, monkeypatch):
    model = "qwen/model.safetensors"
    (text_encoders / "qwen").mkdir()
    _write_qwen3vl(text_encoders / model, visual_prefix="visual.")
    _write_qwen3vl(text_encoders / "conditioning-only.safetensors", full=False)
    (text_encoders / "broken.safetensors").write_text("missing weights")

    def unexpected_http(*args, **kwargs):
        pytest.fail("The local catalogue must not look up a URL or credentials")

    monkeypatch.setattr(provider_runtime, "get_api_key", unexpected_http)
    monkeypatch.setattr(provider_runtime, "get_provider_base_url", unexpected_http)
    result = provider_runtime.fetch_models_with_status(COMFY_LOCAL_PROVIDER)
    assert result["status"] == "available"
    assert result["models"] == result["vision_models"] == [model]
    assert result["windows_paths"] == (os.name == "nt")
    assert result["model_sizes_bytes"] == {model: (text_encoders / model).stat().st_size}
    assert is_model_vision_capable(COMFY_LOCAL_PROVIDER, model)
    assert local_llm._checkpoint(model).restore_vision_prefix
    assert local_llm._checkpoint(f"../{model}") is None

    (text_encoders / model).unlink()
    assert provider_runtime.fetch_models_with_status(COMFY_LOCAL_PROVIDER, force=True)["models"] == []


def test_provider_config_generates_with_native_clip_and_unloads(text_encoders, monkeypatch):
    from comfy import model_management

    model = "qwen.safetensors"
    _write_qwen3vl(text_encoders / model)
    calls = []

    def tokenize(prompt, **options):
        calls.append(("tokenize", prompt, options))
        return {"qwen": [[({"type": "image"}, 1.0)]]}

    def generate(tokens, **options):
        calls.append(("generate", options))
        return [1, 2]

    patcher = object()
    clip = SimpleNamespace(tokenize=tokenize, generate=generate, decode=lambda ids: "OK", patcher=patcher)
    monkeypatch.setattr(local_llm, "_load", lambda checkpoint: calls.append(("load", checkpoint.path.name)) or clip)
    monkeypatch.setattr(
        model_management, "unload_model_and_clones",
        lambda value, **kw: calls.append(("unload", value)),
        raising=False,
    )
    config, model_name = FiLProviderLoader.execute(provider=COMFY_LOCAL_PROVIDER, model=model, unload_llm=True)
    img = io.BytesIO()
    Image.new("RGB", (4, 8)).save(img, format="PNG")

    client = ModelClient()
    for limit in (2, None):
        answer = client.generate(
            config["provider"], model_name, "System", "Question",
            images=[base64.b64encode(img.getvalue()).decode()], max_tokens=limit,
            seed=27, temperature=0, response_format="json",
        )
        assert answer == "OK"
        assert answer.truncated is (limit == 2)

    assert [call[0] for call in calls] == ["load", "tokenize", "generate", "tokenize", "generate"]
    assert calls[1][2]["images"][0].shape == (1, 8, 4, 3)
    assert calls[1][2]["system_prompt"].startswith("System\n\n")
    assert calls[2][1]["max_length"] == 2
    assert calls[2][1]["seed"] == 27
    assert calls[2][1]["do_sample"] is False
    assert calls[4][1]["max_length"] == 2048
    provider_runtime.unload_local_model(config["provider"], config["model"])
    assert calls[-1] == ("unload", patcher)
    assert local_llm._loaded is None


@pytest.mark.parametrize("unload", [True, False])
def test_scanner_scene_map_reads_and_replays_with_provider_config(text_encoders, monkeypatch, unload):
    from comfy import model_management

    model = "qwen-vl.safetensors"
    _write_qwen3vl(text_encoders / model)
    frames = []
    loads = []
    releases = []
    answers = [{
        "subject": "a vase", "crop": None, "composition": "Centered.",
        "source_medium": "photograph", "medium_evidence": None, "pose": None,
        "elements": [{"id": "vase", "kind": "other", "appearance": "Blue glaze.", "material": None}],
        "overlaps": [], "lighting": None,
    }]

    def tokenize(prompt, *, images, **options):
        frames.append(images[0])
        return {"qwen": [[({"type": "image"}, 1.0)]]}

    def decode(ids):
        return json.dumps(answers.pop(0) if answers else {})

    patcher = object()
    clip = SimpleNamespace(tokenize=tokenize, generate=lambda *args, **options: [1], decode=decode, patcher=patcher)
    monkeypatch.setattr(local_llm, "_load", lambda checkpoint: loads.append(checkpoint.path.name) or clip)
    monkeypatch.setattr(model_management, "unload_model_and_clones", lambda value, **kw: releases.append(value), raising=False)
    config, _ = FiLProviderLoader.execute(provider=COMFY_LOCAL_PROVIDER, model=model, unload_llm=unload, max_image_side=128)
    image = torch.zeros(1, 150, 300, 3)
    settings = {"image": image, "scene_map_enabled": True, "language": "en", "seed": 31}

    with pytest.raises(ValueError, match="requests cloud reading"):
        FiLOpticScanner.execute(config=config, scene_map="read:v3:cloud", **settings)
    assert loads == []

    prompt, _, metadata = FiLOpticScanner.execute(config=config, scene_map="read:v3:test", **settings).result
    stored = metadata["scene_map"]
    assert metadata["vision_read"] is True
    assert stored["source"]["model"] == model
    assert stored["source"]["transport"] == "comfy-clip"
    assert "vase" in prompt.lower()
    assert frames[0].shape == (1, 64, 128, 3)
    assert loads == [model]
    assert releases == ([patcher] if unload else [])
    assert (local_llm._loaded is None) is unload

    frame_count = len(frames)
    replay, _, replay_metadata = FiLOpticScanner.execute(scene_map=json.dumps(stored), **settings).result
    assert replay == prompt
    assert replay_metadata["vision_read"] is False
    assert len(frames) == frame_count


@pytest.mark.parametrize("unload", [True, False])
@pytest.mark.parametrize("exception", [OverflowError, torch.cuda.OutOfMemoryError])
def test_prompt_director_reports_local_failure_and_respects_unload(text_encoders, monkeypatch, unload, exception):
    from comfy import model_management

    model = "qwen.safetensors"
    _write_qwen3vl(text_encoders / model)
    patcher = object()

    def fail(*args, **kwargs):
        raise exception("Test failure during generation")

    clip = SimpleNamespace(tokenize=lambda *args, **kwargs: {}, generate=fail, decode=str, patcher=patcher)
    monkeypatch.setattr(local_llm, "_load", lambda checkpoint: clip)
    released = []
    monkeypatch.setattr(
        model_management, "unload_model_and_clones",
        lambda value, **kw: released.append(value),
        raising=False,
    )
    config, _ = FiLProviderLoader.execute(provider=COMFY_LOCAL_PROVIDER, model=model, unload_llm=unload)

    with pytest.raises(RuntimeError, match="Test failure during generation") as error:
        FiLPromptDirector.execute(config=config, source_prompt="A lighthouse.", instruction="Make it concise.")
    if exception is torch.cuda.OutOfMemoryError:
        message = local_llm.t("local_llm_out_of_memory", "Not enough memory for the local model.")
        assert message in str(error.value)
    assert released == ([patcher] if unload else [])
    assert (local_llm._loaded is None) is unload


def test_native_load_failure_exposes_reason_without_credentials(text_encoders, monkeypatch):
    model = "qwen.safetensors"
    _write_qwen3vl(text_encoders / model)

    def fail(checkpoint):
        raise ValueError("Invalid quantization metadata (Bearer test-secret)")

    monkeypatch.setattr(local_llm, "_load", fail)
    with pytest.raises(local_llm.LocalModelError, match="Invalid quantization metadata") as error:
        ModelClient().generate(COMFY_LOCAL_PROVIDER, model, user_prompt="Hello")

    assert "test-secret" not in str(error.value)
    assert local_llm._loaded is None
