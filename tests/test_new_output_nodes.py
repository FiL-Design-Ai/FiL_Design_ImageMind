"""Verify the promoted nodes through ComfyUI's executor-facing interfaces."""

import json
from collections import OrderedDict

import torch
from comfy_api.latest import io
from PIL import Image

from executor_harness import as_the_executor_calls_it
from FiL_Design_ImageMind.nodes import node_save_image
from FiL_Design_ImageMind.nodes.node_two_stage_sampler_v2 import FiLTwoStageSamplerV2


def test_save_image_preview_and_batch_write(tmp_path, monkeypatch):
    preview_dir = tmp_path / "previews"
    output_dir = tmp_path / "saved"
    monkeypatch.setattr(node_save_image.folder_paths, "get_temp_directory", lambda: str(preview_dir))
    monkeypatch.setattr(node_save_image.folder_paths, "get_output_directory", lambda: str(output_dir))
    monkeypatch.setattr(node_save_image, "FRAMES", OrderedDict())
    frames = torch.zeros((2, 8, 16, 3), dtype=torch.float32)
    execute = as_the_executor_calls_it(node_save_image.FiLSaveImage, hidden={
        io.Hidden.prompt: {},
        io.Hidden.extra_pnginfo: {"workflow": {"nodes": []}},
        io.Hidden.unique_id: "42",
    })

    preview = execute(images=frames, settings=json.dumps({"auto": False}))
    assert preview[0] is frames
    assert preview[1] == ""
    assert not output_dir.exists()
    previews = preview.ui["fil_results"]
    assert [row["status"] for row in previews] == ["preview", "preview"]
    assert len({row["token"] for row in previews}) == 2
    for row in previews:
        image_path = preview_dir / row["subfolder"] / row["filename"]
        with Image.open(image_path) as image:
            assert image.size == (16, 8)

    config = json.dumps({"pattern": "batch_{counter}", "txt": True})
    saved = execute(images=frames, settings=config, caption="test caption")
    outputs = [row["path"] for row in saved.ui["fil_results"]]
    assert len(set(outputs)) == 2
    assert saved[1] == outputs[0]
    for filename in outputs:
        written = output_dir / filename
        assert written.is_file()
        assert written.with_suffix(".txt").read_text(encoding="utf-8") == "test caption"


def test_two_stage_v2_preserves_sampler_ports():
    schema = FiLTwoStageSamplerV2.define_schema()
    assert schema.node_id == "FiLTwoStageSamplerV2"
    assert [field.id for field in schema.inputs] == [
        "stage1_model",
        "stage2_model",
        "positive",
        "negative",
        "latent",
        "stage2_positive",
        "stage2_negative",
        "vae",
        "seed",
        "handoff_percent",
        "stage1_steps",
        "stage1_cfg",
        "stage1_sampler_name",
        "stage1_scheduler",
        "stage2_steps",
        "stage2_cfg",
        "stage2_sampler_name",
        "stage2_scheduler",
        "final_width",
        "final_height",
        "upscale_method",
        "zero_negative_stage2",
        "preview_method",
        "settings_mode",
        "auto_profile",
    ]
    assert [field.id for field in schema.outputs] == ["latent", "stage1_latent", "report", "image"]
