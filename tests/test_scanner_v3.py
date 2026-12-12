import json
from unittest.mock import Mock

import pytest

from FiL_Design_ImageMind.common.data import MODEL_TYPE_OPTIONS
from FiL_Design_ImageMind.common.logic import PromptGenerator
from FiL_Design_ImageMind.common.scanner_v3 import build_v3_system_prompt, resolve_v3_intent
from FiL_Design_ImageMind.nodes.node_scanner import FiLOpticScanner
from executor_harness import as_the_executor_calls_it


@pytest.mark.parametrize(("model_type", "focus", "medium"), [
    ("Auto", "None", "a real photograph"),
    ("Prose (DiT)", "Perfect Imperfections", "a real photograph"),
    ("FLUX", "Cinematic", "a live-action film still"),
    ("MiniMax H3 Image", "None", "a real photograph"),
])
def test_raw_realism_photographs_art_references_for_still_images(model_type, focus, medium):
    system = build_v3_system_prompt(
        agent="Raw Realism", focus=focus, intent="preserve", detail="normal",
        width=768, height=1024, model_type=model_type,
    )
    assert f"Default to {medium} unless the user specifies another medium" in system
    assert "when the reference is art or anime" in system
    assert "Preserve identity, count, signature details, head angle, gaze, expression, hand contact" in system
    assert system.index("trace its outline against facial landmarks") < system.index("Agent (Raw Realism)")
    assert "the nearer hand and one of the farther hand" in system
    assert "Give its direction in the frame and the nearby face or object landmark" in system
    assert "exposed skin between pieces where visible" in system
    assert "nose bridge and tip, iris color and pattern" not in system
    assert "their own prose paragraph before describing hardware and costume" not in system
    assert "Describe the main pieces first, then any visible links between them" in system
    assert "Use contact and occlusion as the pose description" in system
    assert "Start with the most prominent visible fingertip" in system
    assert "Call a link continuous only if it can be followed between the pieces" in system
    assert "Separate flat markings that follow an existing surface or crease" in system
    assert "only a change in color is visible, describe the pattern on the continuous surface" in system
    assert "leave occluded details unspecified" in system
    assert "the dominant palette, light direction, shadow depth" in system
    assert "standalone description of the finished photograph" in system
    assert "visible hairline or fringe" in system
    assert "then materials, light, and visible focus falloff" in system
    assert system.index("Before returning the description, verify the most distinctive pieces") > system.index(
        "then materials, light, and visible focus falloff"
    )
    assert "Describe that geometry directly when contact is hidden" in system
    assert "Keep the source scene and medium" not in system


def test_h3_raw_realism_cinematic_keeps_scene_and_stages_it_as_live_action():
    options = dict(
        agent="Raw Realism", focus="Cinematic", intent="preserve",
        detail="ultra", width=2100, height=900, model_type="MiniMax H3 Image",
    )
    system = build_v3_system_prompt(**options)
    assert "live-action film still unless the user specifies another medium" in system
    assert "Keep the source scene and apply the agent's photographic treatment" in system
    assert "head angle, gaze, expression, hand contact" in system
    assert "skin texture and natural tonal variation" in system
    assert "Preserve the reference's iris color" in system
    assert "Keep implanted parts integrated into the body" in system
    assert "where it disappears beneath the surrounding surface" in system
    assert "The output canvas is 2100x900" in system
    assert "sweeping panoramic composition" not in system
    assert "Avoid sharpening pores or exaggerating shine" in system
    assert "natural paragraphs without section labels" in system
    assert "nose bridge and tip, iris color and pattern" in system
    assert "the position of the mouth corners" in system
    assert "pores, freckles, fine lines or makeup where the source supports them" in system
    assert "their own prose paragraph before describing hardware and costume" in system
    assert "Add any missing visible features, especially the nose shape, brows and skin texture." in system
    assert "omit the hidden lip contour and mouth-corner position" in system
    assert "Use up to 1200 words. Stop once the finished image is fully specified." in system
    assert "edges and joins, contact and overlap" in system
    assert "Aim for at least 500 words when the scene supports" in system
    assert "whether its rim sits flush or projects" in system
    assert "Follow each visible fingertip back to its own hand" in system
    assert "keep implants separate from the ink" in system
    assert "500–1200" not in system
    source = build_v3_system_prompt(**options, source_only=True)
    assert "Keep the source scene and medium" in source
    assert "live-action film still" not in source
    assert "the nearer hand and one of the farther hand" in source
    assert "The generator will receive only your prompt" not in source


@pytest.mark.parametrize(("agent", "instruction", "unrelated_example"), [
    ("Portrait", "foremost visible finger", "weight on back foot"),
    ("City", "distinguish the actual letters", "Art Deco mid-rises"),
    ("Interior", "orientation, spacing and overlap", "2700K track lighting"),
    ("Products", "arrangement of visible fittings", "MagSafe"),
    ("Fashion", "garment they belong to", "horn buttons"),
    ("Art & Illustration", "how the marks build each shape", "impasto"),
])
def test_reference_roles_keep_their_subject_without_supplying_a_sample_scene(agent, instruction, unrelated_example):
    system = build_v3_system_prompt(
        agent=agent, focus="None", intent="preserve", detail="normal", width=768,
        height=1024, model_type="MiniMax H3 Image",
    )
    assert instruction in system
    assert unrelated_example not in system


def test_raw_realism_portrait_canvas_keeps_reference_crop():
    options = dict(agent="Raw Realism", focus="Cinematic", detail="normal", width=1536,
                   height=2720, model_type="MiniMax H3 Image")
    for source_only in (True, False):
        system = build_v3_system_prompt(**options, intent="preserve", source_only=source_only)
        assert "where the frame cuts the subject" in system
        assert "full-length subject framing" not in system
    creation = build_v3_system_prompt(**options, intent="create")
    assert "full-length subject framing" in creation


def test_raw_realism_two_stage_separates_observations_from_photographic_treatment():
    stages = PromptGenerator().build_system_prompt_two_stage_bundle(
        agent_key="Raw Realism", model_type="MiniMax H3 Image", detail_level="ultra",
        focus_key="Cinematic", has_image=True,
    )

    observation = stages["stage1"]["prompt"]
    assert "This pass records observations only." in observation
    assert "Read the source geometry before choosing photographic materials" in observation
    assert "Treat a drawn highlight as a bright area on its specific surface." in observation
    assert "FOCUS OVERLAY" not in observation
    assert "small, uneven local reflections" not in observation

    final = stages["stage2"]["prompt"]
    assert "are the only scene evidence in this pass" in final
    assert "Read the source geometry before choosing photographic materials" not in final
    assert "repeat the established direction and overlap in the same words" in final
    assert "leave its hidden shape or expression unspecified" in final
    assert "small, uneven local reflections" in final
    assert "narrow reflections" in final
    assert "where its texture continues over the buried contour" in final
    assert "only if a raised edge and the surface immediately beneath it are visible" in final
    assert "buried contour" not in observation
    assert "against the image" not in final
    assert "FOCUS OVERLAY" in final


@pytest.mark.parametrize(("agent", "intent"), [("None", "preserve"), ("Raw Realism", "create")])
def test_raw_realism_reading_guidance_requires_the_agent_and_a_reference(agent, intent):
    system = build_v3_system_prompt(
        agent=agent, focus="None", intent=intent, detail="normal",
        width=768, height=1024, model_type="MiniMax H3 Image",
    )
    assert "Read the source geometry before choosing photographic materials" not in system


@pytest.mark.parametrize(("provider", "model", "detail", "configured_limit", "token_limit", "word_limit"), [
    ("google", "gemini-3.5-flash-lite", "normal", 0, 1024, 250),
    ("google", "gemini-3.5-flash-lite", "detailed", 65536, 1250, 500),
    ("google", "gemini-3.5-flash-lite", "ultra", 0, 3000, 1200),
    ("google", "gemini-3.5-flash-lite", "ultra", 768, 3000, 1200),
    ("groq", "qwen/qwen3.8-27b", "ultra", 0, 3000, 1200),
])
def test_h3_scanner_detail_guides_provider_without_cutting_the_answer(
    stub_scanner_generate, monkeypatch, provider, model, detail, configured_limit, token_limit, word_limit,
):
    import numpy as np

    from FiL_Design_ImageMind.common import model_capabilities

    # Simulate the capability advertised by the provider's model catalogue.
    monkeypatch.setattr(model_capabilities, "known_declaration", lambda *_: True)
    sentence = "Her clasped hands catch a narrow strip of blue light."
    raw = " ".join([sentence] * 54)
    generate = Mock(return_value=raw)
    stub_scanner_generate(generate)
    execute = as_the_executor_calls_it(FiLOpticScanner)
    result = execute(
        config={"provider": provider, "model": model, "max_tokens": configured_limit},
        image=np.zeros((1, 18, 42, 3), dtype=np.float32),
        prompt="Cybernetic portrait in 21:9", agent="Raw Realism", agent_focus="Cinematic",
        detail_level=detail, model_type="MiniMax H3 Image", language="en",
    )

    request = generate.call_args.kwargs
    assert request["images"]
    assert request["max_tokens"] == token_limit
    assert json.loads(result.args[1])["generation_token_budget"] == token_limit
    system = request["system_prompt"]
    assert f"Use up to {word_limit} words." in system
    assert ("Examine small, visible features" in system) == (detail == "ultra")
    assert result.args[0] == raw


@pytest.mark.parametrize(("mode", "calls"), [("Hybrid", 1), ("Two-Stage", 2)])
def test_h3_scanner_preserves_provider_paragraphs(stub_scanner_generate, mode, calls):
    import numpy as np

    raw = (
        "A live-action portrait with a blunt blue fringe.\r\n"
        "She looks straight into the lens.\r\n \r\n"
        "Cold light falls across the exposed skin and the inset plates."
    )
    generate = Mock(return_value=raw)
    stub_scanner_generate(generate)
    execute = as_the_executor_calls_it(FiLOpticScanner)
    result = execute(
        config={"provider": "google", "model": "gemini-3.5-flash-lite"},
        image=np.zeros((1, 18, 42, 3), dtype=np.float32),
        agent="Raw Realism", agent_focus="Cinematic", detail_level="ultra",
        model_type="MiniMax H3 Image", language="en",
        prompt_mode=mode, custom_style="Cold soft light.",
    )

    assert generate.call_count == calls
    assert all(call.kwargs["google_interactions"] for call in generate.call_args_list)
    assert generate.call_args_list[0].kwargs["images"]
    if mode == "Two-Stage":
        assert generate.call_args_list[1].kwargs["images"] == []
    assert result.args[0] == (
        "A live-action portrait with a blunt blue fringe. She looks straight into the lens.\n\n"
        "Cold light falls across the exposed skin and the inset plates."
    )


@pytest.mark.parametrize("agent", ["Products", "Transport"])
def test_v3_product_reference_places_setting_and_cargo_before_focus(agent):
    system = build_v3_system_prompt(
        agent=agent, focus="Ultra Detail", intent="preserve", detail="short", width=768, height=576,
    )
    assert system.index("Include the visible setting in the opening sentence") < system.index("FOCUS OVERLAY")
    assert "Keep visible cargo, covers and attached items" in system


@pytest.mark.parametrize(("intent", "has_image", "result"), [
    ("auto", False, "create"), ("auto", True, "preserve"),
    ("edit", True, "edit"), ("stylize", True, "stylize"),
])
def test_v3_resolves_image_tasks(intent, has_image, result):
    assert resolve_v3_intent(intent, has_image, True) == result


def test_v3_edit_requires_a_request():
    with pytest.raises(ValueError, match="specifying the change"):
        resolve_v3_intent("edit", True, False)


def test_scanner_uses_image_prose_policy_and_traces_on_request():
    execute = as_the_executor_calls_it(FiLOpticScanner)
    clip = Mock()
    clip.decode.return_value = "An older woman stands still beside a window."
    settings = dict(clip=clip, prompt="An older woman stands still.", model_type="Prose (DiT)")
    result = execute(**settings)
    default_meta = json.loads(result.args[1])
    assert default_meta["intent"] == "create"
    assert "prompt_trace" not in default_meta
    v3 = execute(**settings, trace_prompt=True)
    meta = json.loads(v3.args[1])
    assert meta["intent"] == "create"
    assert meta["prompt_trace"][0]["final"] == v3.args[0]


def test_image_prose_uses_hybrid_and_tags_keep_their_own_format():
    execute = as_the_executor_calls_it(FiLOpticScanner)
    clip = Mock()
    clip.decode.return_value = "A woman stands beside a window."
    settings = dict(clip=clip, prompt="a woman beside a window", model_type="Prose (DiT)",
                    prompt_mode="Two-Stage", custom_style="soft side light")
    v3 = json.loads(execute(**settings).args[1])
    assert v3["intent"] == "create"
    assert v3["decision_trace"]["pipeline_selected"] == "Hybrid"
    tags = json.loads(execute(**settings, response_format="tags").args[1])
    assert tags["response_format"] == "tags"
    assert tags["intent"] == "create"


def test_scanner_schema_has_no_version_switch():
    assert all(field.id != "contract_version" for field in FiLOpticScanner.GET_SCHEMA().inputs)


@pytest.mark.parametrize("model_type", MODEL_TYPE_OPTIONS)
@pytest.mark.parametrize("response_format", ["text", "tags", "json"])
def test_hybrid_and_two_stage_share_v3_for_every_profile_and_format(model_type, response_format):
    generator = PromptGenerator()
    options = dict(
        agent_key="Portrait", model_type=model_type, response_format=response_format,
        has_image=True, video_duration=6, video_aspect="9:16",
    )
    hybrid, _, _, _ = generator.build_system_prompt_bundle(**options)
    stages = generator.build_system_prompt_two_stage_bundle(**options)
    assert stages["stage2"]["prompt"] == hybrid
    assert "Record the source scene in plain prose" in stages["stage1"]["prompt"]
    assert "Agent (Portrait)" in hybrid and "Keep the source scene and medium" in hybrid
    assert ("OUTPUT MODE OVERRIDE" in hybrid) == (response_format == "tags")
    if model_type == "Timeline (H3)":
        assert ("[0-3s]" in hybrid) == (response_format != "tags")
