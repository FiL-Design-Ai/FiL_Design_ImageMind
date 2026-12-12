"""Creative freedom changes scene interpretation, never the detail budget."""
import json
from unittest.mock import Mock

import pytest

from executor_harness import as_the_executor_calls_it
from FiL_Design_ImageMind.common.logic import PromptGenerator
from FiL_Design_ImageMind.common.scanner_creativity import CREATIVE_LEVELS, resolve_freedom, writing_brief
from FiL_Design_ImageMind.common.scanner_roles import role_task
from FiL_Design_ImageMind.nodes import node_scanner

scanner = node_scanner.FiLOpticScanner
execute = as_the_executor_calls_it(scanner)


def test_defaults_and_validation():
    assert resolve_freedom("Auto", has_image=False) == "Develop"
    assert resolve_freedom("Auto", has_image=True) == "Exact"
    assert resolve_freedom("Reimagine", has_image=True, video=True) is None
    with pytest.raises(ValueError, match="creative freedom"):
        resolve_freedom("ultra", has_image=False)


def test_creative_suggestions_respect_seed_and_selected_medium():
    assert writing_brief("Reimagine", True, 42) == writing_brief("Reimagine", True, 42)
    assert writing_brief("Reimagine", True, 42) != writing_brief("Reimagine", True, 43)
    assert "cut paper" not in writing_brief("Reimagine", True, 0, style_locked=True)
    assert writing_brief(None, True) == ""


def test_reference_ratio_does_not_imply_full_length_or_a_brand():
    pg = PromptGenerator()
    for agent in ("Fashion", "Portrait", "Transport"):
        system = pg.build_system_prompt_bundle(
            agent_key=agent, width=768, height=1024, has_image=True, creative_freedom="Exact",
        )[0]
        assert "Portrait vertical" in system
        assert "full-length subject framing" not in system and "Porsche" not in system


def test_cut_off_local_response_is_reported_without_rewriting_it():
    clip = Mock()
    clip.generate.side_effect = lambda tokens, **kw: [1] * kw["max_length"]
    clip.decode.return_value = "A hood with gold embroidery and"
    text, _, meta = execute(clip=clip, prompt="A hood", creative_freedom="Reimagine",
                            model_type="MiniMax H3 Image")
    assert text.endswith("and") and meta["provider_truncated"]
    assert "truncated" in {warning["code"] for warning in meta["prompt_warnings"]}


@pytest.mark.parametrize("detail", ["short", "normal", "ultra"])
def test_changing_freedom_does_not_change_limits_or_temperature(monkeypatch, detail):
    calls = []
    def generate(**kw):
        calls.append(kw)
        return "A studio photograph of a man in a linen coat."
    monkeypatch.setattr(node_scanner._model_client, "generate", generate)
    for level in CREATIVE_LEVELS:
        _, _, meta = execute(config={"model": "qwen3", "provider": "ollama"},
                             prompt="Man in a linen coat", model_type="MiniMax H3 Image",
                             detail_level=detail, creative_freedom=level, agent="Fashion", seed=0)
        assert meta["creative_freedom"] == level
        assert meta["effective_creative_freedom"] == ("Develop" if level == "Auto" else level)
        assert role_task("Fashion", has_image=False) in meta["sent_prompt"]["system"]
        assert meta["detail"] == detail
    assert len({c["system_prompt"] for c in calls}) == 3
    assert len({(c["seed"], c["max_tokens"], c["temperature"]) for c in calls}) == 1


def test_two_stage_observations_stay_fixed_when_interpretation_changes():
    pg = PromptGenerator()
    stages = [pg.build_system_prompt_two_stage_bundle(
        agent_key="Portrait", creative_freedom=level, has_image=True, model_type="FLUX",
    ) for level in CREATIVE_LEVELS]
    assert len({s["stage1"]["prompt"] for s in stages}) == 1
    assert role_task("Portrait", has_image=True) in stages[0]["stage1"]["prompt"]
    assert len({s["stage2"]["prompt"] for s in stages}) == 3
    assert stages[0] == stages[1]


def test_saved_map_keeps_original_evidence_on_all_levels():
    saved = {"scene": dict(schema_version=1, framing="wide", subject="a dog",
                           details=[dict(id="fur", observed="Three spots on the visible flank.")])}
    results = []
    for level in CREATIVE_LEVELS:
        text, _, meta = execute(scene_map_enabled=True, scene_map=json.dumps(saved),
                                creative_freedom=level, model_type="MiniMax H3 Image", language="en")
        assert not meta["vision_read"]
        assert "Three spots on the visible flank." in text
        creative = [f for block in meta["scene_fragments"] for f in block if f["field"] == "style.creative"]
        assert bool(creative) == (level in ("Develop", "Reimagine"))
        results.append((text, meta["scene_map"]))
    assert len({text for text, _ in results}) == 3
    assert all(m == results[0][1] for _, m in results)


@pytest.mark.parametrize("saved", [False, True])
def test_fingerprints_include_level_except_video(saved):
    params = dict(scene_map_enabled=saved, scene_map="cached" if saved else "", seed=1)
    def keys(model):
        return {scanner.fingerprint_inputs(model_type=model, creative_freedom=level, **params)
                for level in CREATIVE_LEVELS}
    assert len(keys("Prose (DiT)")) == 4
    assert len(keys("Video")) == 1


def test_video_prompt_is_identical_on_all_levels():
    pg = PromptGenerator()
    prompts = [pg.build_system_prompt_bundle(creative_freedom=level, model_type="MiniMax H3")
               for level in CREATIVE_LEVELS]
    assert all(p == prompts[0] for p in prompts)
