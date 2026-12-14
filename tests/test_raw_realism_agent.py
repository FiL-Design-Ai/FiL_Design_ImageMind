from __future__ import annotations

import json

import pytest

from FiL_Design_ImageMind.common.data import (
    AGENTS,
    AGENT_EMOJIS,
    AGENT_FOCUSES,
    FOCUS_EMOJIS,
    resolve_agent_key,
    resolve_focus_key,
)
from FiL_Design_ImageMind.common.logic import PromptGenerator
from FiL_Design_ImageMind.nodes.node_scanner import FiLOpticScanner
from executor_harness import as_the_executor_calls_it

_execute = as_the_executor_calls_it(FiLOpticScanner)


def test_raw_realism_agent_registered():
    assert "Raw Realism" in AGENTS
    assert AGENT_EMOJIS.get("Raw Realism") == "📸"
    assert resolve_agent_key("📸 Raw Realism") == "Raw Realism"
    assert resolve_agent_key("Raw Realism") == "Raw Realism"


def test_perfect_imperfections_focus_registered():
    assert "Perfect Imperfections" in AGENT_FOCUSES
    assert FOCUS_EMOJIS.get("Perfect Imperfections") == "🔍"
    assert resolve_focus_key("🔍 Perfect Imperfections") == "Perfect Imperfections"
    assert resolve_focus_key("Perfect Imperfections") == "Perfect Imperfections"


def test_raw_realism_prompt_builder():
    pg = PromptGenerator()
    sys_prompt, _, _, _ = pg.build_system_prompt_bundle(
        agent_key="Raw Realism",
        focus_key="Perfect Imperfections",
        model_type="FLUX",
        language="ru",
    )
    assert "Agent (Raw Realism)" in sys_prompt
    realism_block, focus_block = sys_prompt.split("FOCUS OVERLAY — Perfect Imperfections: ", 1)
    assert "physically plausible features" in realism_block
    assert "natural matte lips without gloss" not in realism_block
    assert "micro-scratches" not in realism_block
    assert "signs of wear, use, and natural variation" in focus_block
    assert "Preserve the scene and the established lighting" in focus_block
    assert "Skip cues you cannot verify" in focus_block


def test_raw_realism_applies_photographic_medium_unless_overridden(stub_scanner_generate):
    import numpy as np

    captured = {}

    def generate(**kwargs):
        captured.update(kwargs)
        return "Live-action photograph of a performer in magenta armor."

    stub_scanner_generate(generate)
    _execute(
        config={"provider": "ollama", "model": "qwen3-vl"},
        agent="Raw Realism",
        image=np.zeros((1, 8, 8, 3), dtype=np.float32),
        prompt_mode="Hybrid",
        language="en",
    )

    instruction = captured["system_prompt"]
    assert "Keep the source scene and apply the agent's photographic treatment" in instruction
    assert "Default to a real photograph unless the user specifies another medium" in instruction
    assert "Preserve deliberate makeup, stylized colors and distinctive materials" in instruction
    assert "A bright area in an illustration alone does not establish wetness or gloss" in instruction


def test_direct_raw_realism_keeps_framing_and_removes_source_medium(stub_scanner_generate):
    import numpy as np

    captured = {}
    visible = (
        "A live-action photograph of a left-facing profile with one visible eye looking down. "
        "The upper quarter of the frame is open above her head. "
        'She wears a 3D-printed prosthesis, with an illustration behind her and a sign reading "CGI".'
    )
    diagnostic = "The image is a digital painting or 3D render, not a photograph."

    def generate(**kwargs):
        captured.update(kwargs)
        return f"{visible}\n\n{diagnostic}"

    stub_scanner_generate(generate)
    options = dict(
        config={"provider": "ollama", "model": "qwen3-vl"},
        agent="Raw Realism", language="en", model_type="Auto/None",
        image=np.zeros((1, 8, 8, 3), dtype=np.float32), scene_map_enabled=False,
        creative_freedom="Exact",
    )
    result = _execute(**options)
    assert "relative to the upper edge" in captured["user_prompt"]
    assert "visible pupil's gaze separately from the head angle" in captured["user_prompt"]
    assert result[0] == visible
    assert result[2]["direct_photo_reads"][1]["status"] == "fallback"
    assert result[2]["direct_photo_reads"][1]["stage"] == "layout"

    result = _execute(**options, prompt="Render as a digital painting.")
    assert diagnostic in result[0]


@pytest.fixture
def stub_local_vision(monkeypatch, stub_scanner_generate):
    """The mocked local provider has a vision checkpoint even on a bare CI runner."""
    from FiL_Design_ImageMind.common import local_llm

    monkeypatch.setattr(local_llm, "supports_vision", lambda model: model == "qwen3.5_9b_w4a8_gptq.safetensors")
    return stub_scanner_generate


def test_direct_photo_rechecks_overlapping_regions_against_the_entire_frame(stub_local_vision):
    import base64
    import io

    import numpy as np
    from PIL import Image

    calls = []
    sizes = []
    ends = []
    replies = iter([
        {"framing": "Camera above the diver.", "subject": "A diver crosses the frame."},
        "A diffuse ivory collar. The grooves disappear behind a dark rim.",
        "Fine stripes wrap the shoulder. A second strap crosses the stripes.",
        {"shot": "A diver.", "physical_scene": "A painted outline.", "exposure": "Flat white."},
        {"shot": "Small in the open water, a diver presents her back to the camera.",
         "physical_scene": "A strap crosses fine stripes beside a ceramic collar.",
         "exposure": "Filtered daylight catches the raised ivory rim."},
    ])

    def generate(**kwargs):
        calls.append(kwargs)
        if kwargs["images"]:
            with Image.open(io.BytesIO(base64.b64decode(kwargs["images"][0]))) as im:
                sizes.append(im.size)
                ends.append((im.getpixel((0, 0))[0], im.getpixel((im.width - 1, 0))[0]))
        reply = next(replies)
        return reply if isinstance(reply, str) else json.dumps(reply)

    stub_local_vision(generate)
    frame = np.ones((1, 400, 600, 3), dtype=np.float32) * np.linspace(0, 1, 600, dtype=np.float32)[None, None, :, None]
    result = _execute(
        config={"provider": "comfy_local", "model": "qwen3.5_9b_w4a8_gptq.safetensors"},
        agent="Raw Realism", language="en", model_type="Auto/None", image=frame,
        scene_map_enabled=False, creative_freedom="Exact",
    )
    assert sizes == [(600, 400), (360, 400), (360, 400), (600, 400)]
    assert ends[1][0] == ends[0][0] and ends[1][1] > ends[2][0] and ends[2][1] == ends[0][1]
    assert calls[0]["images"] == calls[-2]["images"] and not calls[-1]["images"]
    assert [call["response_format"] for call in calls] == ["json", "text", "text", "json", "json"]
    assert "ivory collar" in calls[-1]["user_prompt"] and "second strap" in calls[-1]["user_prompt"]
    reads = result[2]["direct_photo_reads"][1]
    assert set(reads["regions"]) == {"left", "right"}
    assert result[0].endswith("\n\n".join(reads["exposure"].values()))
    assert "grooves disappear" not in result[0].lower()
    assert "painted outline" not in result[0]


def test_direct_photo_preserves_context_if_one_region_is_unreadable(stub_local_vision):
    import numpy as np

    calls = []
    replies = iter([
        '{"framing":"Full length.","subject":"A figure in a coat."}',
        '',
        'Two boots in dark leather with matte toes.',
        '{"shot":"A full length photograph.","physical_scene":"Two leather boots.","exposure":"Soft daylight."}',
        'invalid caption response',
    ])

    def generate(**kwargs):
        calls.append(kwargs)
        return next(replies)

    stub_local_vision(generate)
    result = _execute(
        config={"provider": "comfy_local", "model": "qwen3.5_9b_w4a8_gptq.safetensors"},
        agent="Raw Realism", language="en", model_type="Auto/None",
        image=np.zeros((1, 500, 300, 3), dtype=np.float32), scene_map_enabled=False, creative_freedom="Exact",
    )
    assert result[2]["direct_photo_reads"][1]["regions"]["upper"]["status"] == "incomplete"
    assert "lower" in calls[-2]["user_prompt"] and "incomplete" not in calls[-2]["user_prompt"]
    assert result[2]["direct_photo_reads"][1]["caption_fallback"]
    assert "Two leather boots." in result[0]


def test_direct_photo_reconstructs_flat_art_without_reusing_source_lighting(stub_local_vision):
    import numpy as np

    calls = []
    replies = iter([
        {"framing": "Front view.", "subject": "A seated cartoon animal with upright ears."},
        "Left patch ends at a blank margin.",
        "Right patch has no depth cues.",
        {"shot": "A seated animal.", "physical_scene": "White coat with a rust patch and black outlines.",
         "exposure": "Black outlines. No directional shading."},
        {"shot": "A seated animal faces the camera.", "physical_scene": "Rust and white fur.",
         "exposure": "Light falls across the ears and casts a shadow under the chin."},
    ])

    def generate(**kwargs):
        calls.append(kwargs)
        reply = next(replies)
        return reply if isinstance(reply, str) else json.dumps(reply)

    stub_local_vision(generate)
    frame = np.ones((1, 200, 300, 3), dtype=np.float32)
    frame[:, 20:160, 60:210] = 0
    result = _execute(
        config={"provider": "comfy_local", "model": "qwen3.5_9b_w4a8_gptq.safetensors"},
        agent="Raw Realism", language="en", model_type="Auto/None", image=frame,
        scene_map_enabled=False, creative_freedom="Exact",
    )
    reads = result[2]["direct_photo_reads"][1]
    assert reads["physical_reconstruction"]
    assert "Black outlines" in reads["whole_frame"]["exposure"]
    assert "left 20%, right 30%, top 10%, bottom 20%" in reads["measured_framing"]
    assert len(calls) == 5 and not calls[-1]["images"]
    for call in (calls[0], calls[-2], calls[-1]):
        assert reads["measured_framing"] in call["user_prompt"]
    assert "rust patch" in calls[-1]["user_prompt"]
    assert "black outlines" not in calls[-1]["user_prompt"].lower()
    assert "cartoon" not in calls[-1]["user_prompt"]
    assert "upright ears" in calls[-1]["user_prompt"]
    assert "depth cues" not in calls[-1]["user_prompt"]
    assert "shadow under the chin" in result[0]


def test_direct_photo_preserves_real_surface_markings():
    from FiL_Design_ImageMind.common.scanner_direct_photo import PHOTO_CAPTION, photo_caption_context

    observations = {
        "layout": {"subject": "A ceramic bowl with black lines on the rim."},
        "whole_frame": {"shot": "A close view.", "physical_scene": "Black outlines around blue flowers.",
                        "exposure": "Sunlight grazes the glaze."},
    }
    assert photo_caption_context(observations) == (PHOTO_CAPTION, observations)
    observations["whole_frame"]["exposure"] = "Black outlines. No directional shading."
    assert photo_caption_context(observations)[0] != PHOTO_CAPTION


def test_isolated_framing_abstains_on_empty_cropped_and_nonuniform_frames():
    import numpy as np

    from FiL_Design_ImageMind.common.scanner_direct_photo import DIRECT_PHOTO_LAYOUT, DIRECT_PHOTO_REGION, photo_framing

    frame = np.zeros((1, 200, 300, 3), dtype=np.float32)
    assert not photo_framing(frame)[2]
    frame[:, 1:150, 100:200] = 1
    assert not photo_framing(frame)[2]
    frame[:, :30] = 0
    frame[:, 0, :15] = .5
    layout, region, margins = photo_framing(frame)
    assert "clear space" in layout and "Skip blank margins" in region and not margins
    frame[:, :, -1] = .5
    assert photo_framing(frame) == (DIRECT_PHOTO_LAYOUT, DIRECT_PHOTO_REGION, "")


def test_mesh_scale_uses_colocated_repetition_along_both_axes():
    import numpy as np
    from FiL_Design_ImageMind.common.scanner_direct_photo import (
        DirectPhotoExposure, compile_direct_photo, measure_described_mesh,
    )

    frame = np.zeros((1, 256, 256, 3), dtype=np.float32)
    frame[:, :, ::8] = 1
    assert measure_described_mesh(frame, "narrow lattice", 256) is None
    frame[:, ::8, :] = 1
    measurement = measure_described_mesh(frame, "narrow lattice", 256)
    assert measurement["intervals_per_half_frame"] == 16
    assert measure_described_mesh(frame, "plain door", 256) is None
    caption = DirectPhotoExposure(shot="A courtyard.", physical_scene="A fine metal lattice.", exposure="Side light.")
    assert "16 intervals" in compile_direct_photo(caption, "square", "1:1", {"left": {"measurement": measurement}})


def test_optic_scanner_execute_with_raw_realism(monkeypatch):
    from FiL_Design_ImageMind.nodes import node_scanner

    captured_prompt = {}

    def _fake_generate(**kw):
        captured_prompt.update(kw)
        return "Candid authentic portrait of a young brunette woman sitting in an ordinary kitchen..."

    monkeypatch.setattr(node_scanner._model_client, "generate", _fake_generate)

    res = _execute(
        config={"provider": "ollama", "model": "qwen3-vl"},
        agent="📸 Raw Realism",
        agent_focus="🔍 Perfect Imperfections",
        prompt="candid morning photo of a girl",
        model_type="FLUX",
    )

    assert "Candid authentic portrait" in res[0]
    meta = res[2]
    assert meta["agent"] == "Raw Realism"
    assert meta["agent_focus"] == "Perfect Imperfections"
    assert "Agent (Raw Realism)" in captured_prompt.get("system_prompt", "")
    assert "FOCUS OVERLAY — Perfect Imperfections" in captured_prompt.get("system_prompt", "")
