from __future__ import annotations



import pytest

from FiL_Design_ImageMind.nodes.node_provider import FiLProviderLoader
from FiL_Design_ImageMind.nodes.node_scanner import FiLOpticScanner

from executor_harness import as_the_executor_calls_it

# The scanner reports per-image progress through `cls.hidden.unique_id`,
# which only the clone the executor prepares carries — calling
# `FiLOpticScanner.execute()` straight from a test does not have it.
# See tests/executor_harness.py.
_execute = as_the_executor_calls_it(FiLOpticScanner)

global_payloads = []

def mock_generate(*args, **kwargs):
    global_payloads.append(kwargs)
    return "MOCK_RESPONSE"

def setup_mock(stub_scanner_generate):
    global global_payloads
    global_payloads = []
    stub_scanner_generate(mock_generate)

@pytest.fixture
def base_config():
    result = FiLProviderLoader.execute(
        provider="ollama", model="llama3", temperature=0.5,
        max_tokens=2048, rate_limit_ms=50, max_image_side=512
    )
    return result[0] # Returns config dict

def test_widget_agent(stub_scanner_generate, base_config):
    setup_mock(stub_scanner_generate)
    _execute(config=base_config, prompt="test", agent="🍽 Food")
    payload = global_payloads[-1]
    assert "Food Agent" in payload["system_prompt"]


def test_widget_agent_focus_composes_with_the_agent(stub_scanner_generate, base_config):
    """The focus is an overlay on top of the agent, not a replacement for it."""
    setup_mock(stub_scanner_generate)
    _execute(config=base_config, prompt="test", agent="🍽 Food", agent_focus="💡 Lighting & Color")
    payload = global_payloads[-1]
    assert "Food Agent" in payload["system_prompt"]
    assert "FOCUS OVERLAY — Lighting & Color" in payload["system_prompt"]

def test_widget_prompt_and_negative_prompt(stub_scanner_generate, base_config):
    setup_mock(stub_scanner_generate)
    _execute(config=base_config, prompt="red car", negative_prompt="blue car")
    payload = global_payloads[-1]
    assert "red car" in payload["user_prompt"]
    assert "blue car" in payload["system_prompt"] or "blue car" in payload["user_prompt"]

def test_widget_detail_level(stub_scanner_generate, base_config):
    setup_mock(stub_scanner_generate)
    _execute(config=base_config, prompt="cat", detail_level="tiny")
    payload_low = global_payloads[-1]

    _execute(config=base_config, prompt="cat", detail_level="ultra")
    payload_extreme = global_payloads[-1]

    # Just verify they are different or handled correctly
    assert payload_low["system_prompt"] != payload_extreme["system_prompt"] or payload_low["user_prompt"] != payload_extreme["user_prompt"]

def test_widget_language(stub_scanner_generate, base_config):
    setup_mock(stub_scanner_generate)
    _execute(config=base_config, prompt="test", language="en")
    payload_en = global_payloads[-1]

    _execute(config=base_config, prompt="test", language="ru")
    payload_ru = global_payloads[-1]

    sys_en = payload_en["system_prompt"].lower()
    sys_ru = payload_ru["system_prompt"].lower()
    assert "english" in sys_en or "en" in sys_en
    assert "russian" in sys_ru or "ru" in sys_ru or "русск" in sys_ru

def test_widget_model_type(stub_scanner_generate, base_config):
    setup_mock(stub_scanner_generate)
    _execute(config=base_config, prompt="test", model_type="SDXL")
    payload = global_payloads[-1]
    assert "SDXL" in payload["user_prompt"] or "SDXL" in payload["system_prompt"]

def test_widget_photo_style_and_mode(stub_scanner_generate, base_config):
    setup_mock(stub_scanner_generate)
    _execute(
        config=base_config, prompt="test", prompt_mode="Two-Stage", photo_style="analog_film"
    )
    assert len(global_payloads) > 0

def test_widget_custom_style(stub_scanner_generate, base_config):
    setup_mock(stub_scanner_generate)
    _execute(
        config=base_config, prompt="test", custom_style="make it neon"
    )
    payload = global_payloads[-1]
    assert "make it neon" in payload["system_prompt"] or "make it neon" in payload["user_prompt"]

def test_widget_seed_and_response_format(stub_scanner_generate, base_config):
    setup_mock(stub_scanner_generate)
    _execute(
        config=base_config, prompt="test", seed=777, response_format="json"
    )
    payload = global_payloads[-1]
    assert payload["seed"] == 777
    assert payload["response_format"] == "json"

def test_widget_image_pass(stub_scanner_generate, base_config):
    setup_mock(stub_scanner_generate)
    import torch
    fake_image = torch.zeros((1, 512, 512, 3))
    base_config_vision = dict(base_config)
    base_config_vision["model"] = "llava"
    _execute(
        config=base_config_vision, prompt="describe this", image=fake_image
    )
    payload = global_payloads[-1]
    assert len(payload["images"]) == 1

def test_provider_loader_widgets():
    result = FiLProviderLoader.execute(
        provider="groq", model="llama-3.1-70b-versatile",
        temperature=0.9, max_tokens=1000, rate_limit_ms=200, max_image_side=2048
    )
    config = result[0]
    assert config["provider"] == "groq"
    assert config["model"] == "llama-3.1-70b-versatile"
    assert config["temperature"] == 0.9
    assert config["max_tokens"] == 1000
    assert config["rate_limit_ms"] == 200
    assert config["max_image_side"] == 2048
