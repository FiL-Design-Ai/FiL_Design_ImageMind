from __future__ import annotations

import json
import time
from http.client import RemoteDisconnected

import pytest
import requests

from FiL_Design_ImageMind.common.base import InferenceError
from FiL_Design_ImageMind.common.models import GoogleStrategy, ModelClient, OllamaStrategy, OpenAIStrategy


def _strategy(cls):
    return cls(http_client=None, rate_limiter=None)


# ---------------------------------------------------------------------------
# max_tokens wiring — previously accepted by ModelClient.generate() but
# silently dropped by every strategy's build_payload.
# ---------------------------------------------------------------------------


def test_ollama_build_payload_sets_num_predict_when_max_tokens_given():
    strategy = _strategy(OllamaStrategy)
    payload = strategy.build_payload({"model": "llama3"}, "sys", "user", max_tokens=256)
    assert payload["options"]["num_predict"] == 256


def test_ollama_build_payload_omits_num_predict_when_max_tokens_zero():
    strategy = _strategy(OllamaStrategy)
    payload = strategy.build_payload({"model": "llama3"}, "sys", "user", max_tokens=0)
    assert "num_predict" not in payload["options"]


def test_openai_build_payload_sets_max_tokens():
    strategy = _strategy(OpenAIStrategy)
    payload = strategy.build_payload({"model": "gpt-4o", "provider": "openai"}, "sys", "user", max_tokens=512)
    assert payload["max_tokens"] == 512


def test_openai_build_payload_omits_max_tokens_when_zero():
    strategy = _strategy(OpenAIStrategy)
    payload = strategy.build_payload({"model": "gpt-4o", "provider": "openai"}, "sys", "user", max_tokens=0)
    assert "max_tokens" not in payload


def test_google_build_payload_sets_max_output_tokens_seed_and_json_mime():
    strategy = _strategy(GoogleStrategy)
    payload = strategy.build_payload(
        {"model": "gemini-2.0-flash"}, "sys", "user",
        max_tokens=128, seed=42, response_format="json",
    )
    cfg = payload["generationConfig"]
    assert cfg["maxOutputTokens"] == 128
    assert cfg["seed"] == 42
    assert cfg["responseMimeType"] == "application/json"


def test_google_build_payload_omits_optional_fields_by_default():
    strategy = _strategy(GoogleStrategy)
    payload = strategy.build_payload({"model": "gemini-2.0-flash"}, "sys", "user")
    cfg = payload["generationConfig"]
    assert "maxOutputTokens" not in cfg
    assert "seed" not in cfg
    assert "responseMimeType" not in cfg


def test_google_build_payload_includes_block_none_safety_settings():
    strategy = _strategy(GoogleStrategy)
    payload = strategy.build_payload({"model": "gemini-2.5-flash"}, "sys", "user")
    safety = payload.get("safetySettings", [])
    assert len(safety) == 5
    for s in safety:
        assert s["threshold"] == "BLOCK_NONE"
    categories = {s["category"] for s in safety}
    assert "HARM_CATEGORY_SEXUALLY_EXPLICIT" in categories
    assert "HARM_CATEGORY_HARASSMENT" in categories


# ---------------------------------------------------------------------------
# parse_response must no longer mask a failed/error payload by dumping it
# as if it were the model's actual text answer.
# ---------------------------------------------------------------------------


def test_openai_parse_response_extracts_content():
    strategy = _strategy(OpenAIStrategy)
    text = strategy.parse_response({"choices": [{"message": {"content": " hello "}}]})
    assert text == "hello"


def test_openai_parse_response_accepts_bare_content_field():
    strategy = _strategy(OpenAIStrategy)
    text = strategy.parse_response({"content": " hi "})
    assert text == "hi"


def test_openai_parse_response_raises_on_provider_error():
    strategy = _strategy(OpenAIStrategy)
    with pytest.raises(InferenceError):
        strategy.parse_response({"error": {"message": "invalid api key"}})


def test_openai_parse_response_raises_when_nothing_usable():
    strategy = _strategy(OpenAIStrategy)
    with pytest.raises(InferenceError):
        strategy.parse_response({"choices": []})


def test_google_parse_response_extracts_text():
    strategy = _strategy(GoogleStrategy)
    text = strategy.parse_response(
        {"candidates": [{"content": {"parts": [{"text": "hello"}, {"text": " world"}]}}]}
    )
    assert text == "hello world"


def test_google_parse_response_raises_on_provider_error():
    strategy = _strategy(GoogleStrategy)
    with pytest.raises(InferenceError):
        strategy.parse_response({"error": {"message": "blocked"}})


def test_google_parse_response_raises_when_no_candidates():
    strategy = _strategy(GoogleStrategy)
    with pytest.raises(InferenceError):
        strategy.parse_response({"candidates": []})


# ---------------------------------------------------------------------------
# ModelClient.generate() must actually rate-limit — RateLimiter was
# constructed and injected into every strategy but never called anywhere.
# ---------------------------------------------------------------------------


class _FakeResponse:
    def raise_for_status(self):
        pass

    def json(self):
        return {"message": {"content": "ok"}}


def test_generate_waits_on_the_rate_limiter_before_each_request(monkeypatch):
    client = ModelClient()
    calls = []
    monkeypatch.setattr(client.rate_limiter, "wait_if_needed", lambda ms=None, provider="": calls.append(ms))
    monkeypatch.setattr(client.http_client, "post", lambda *a, **kw: _FakeResponse())

    client.generate(provider="ollama", model="llama3", system_prompt="s", user_prompt="u", rate_limit_ms=250)

    assert calls == [250]


def test_generate_passes_none_through_when_rate_limit_unset(monkeypatch):
    # RateLimiter itself falls back to its own default (100ms) when given
    # None — see test_rate_limiter_defaults_to_100ms_when_ms_is_none below.
    client = ModelClient()
    calls = []
    monkeypatch.setattr(client.rate_limiter, "wait_if_needed", lambda ms=None, provider="": calls.append(ms))
    monkeypatch.setattr(client.http_client, "post", lambda *a, **kw: _FakeResponse())

    client.generate(provider="ollama", model="llama3", system_prompt="s", user_prompt="u")

    assert calls == [None]


def test_rate_limiter_defaults_to_100ms_when_ms_is_none(monkeypatch):
    from FiL_Design_ImageMind.common.network import RateLimiter

    limiter = RateLimiter(default_ms=100)
    slept = []
    monkeypatch.setattr(time, "sleep", lambda s: slept.append(s))
    limiter._last["ollama"] = time.time()  # force "elapsed < interval"

    limiter.wait_if_needed(None, "ollama")

    assert slept and slept[0] <= 0.1


def test_a_429_widens_the_spacing_for_that_provider_only(monkeypatch):
    """The 429 is the provider's own answer about pace — the limiter must hear it.

    Google's free tier allows 15 requests a minute while the Provider Loader
    ships with 100ms, so a Dataset Forge run over a folder walked into the wall
    and then kept knocking at exactly the same rate.
    """
    from FiL_Design_ImageMind.common.network import RATE_LIMIT_PENALTY_MS, RateLimiter

    limiter = RateLimiter(default_ms=100)
    assert limiter.penalize("google") == RATE_LIMIT_PENALTY_MS
    # A limit hit twice means the widened pace was still too fast.
    assert limiter.penalize("google") == RATE_LIMIT_PENALTY_MS * 2

    slept = []
    monkeypatch.setattr(time, "sleep", lambda s: slept.append(s))
    limiter._last["google"] = time.time()
    limiter.wait_if_needed(100, "google")
    assert slept and slept[0] > 1.0, "the penalty has to outrank the widget value"

    # Groq was never refused and keeps its own pace: the spacing used to be one
    # clock shared by every provider.
    slept.clear()
    limiter._last["groq"] = time.time()
    limiter.wait_if_needed(100, "groq")
    assert slept and slept[0] <= 0.1


def test_the_provider_named_delay_wins_over_the_default_penalty():
    from FiL_Design_ImageMind.common.network import RateLimiter, retry_after_seconds

    class Response:
        headers = {"Retry-After": "12"}

    assert retry_after_seconds(Response()) == 12.0
    assert RateLimiter().penalize("openrouter", 12.0) == 12000
    # A header the provider never sent must not read as "no wait at all".
    class Bare:
        headers = {}

    assert retry_after_seconds(Bare()) is None


def test_the_penalty_expires_so_one_bad_minute_does_not_slow_the_session(monkeypatch):
    from FiL_Design_ImageMind.common import network

    limiter = network.RateLimiter(default_ms=100)
    limiter.penalize("google")
    assert limiter._penalty_ms("google") > 0

    later = time.time() + network.RATE_LIMIT_PENALTY_TTL_S + 1
    monkeypatch.setattr(network.time, "time", lambda: later)
    assert limiter._penalty_ms("google") == 0


# ---------------------------------------------------------------------------
# Multi-image payloads — every strategy used to send only images[0], silently
# discarding the other reference images (Style Mixer Smart Fusion wired up to
# four and three of them never reached the model).
# ---------------------------------------------------------------------------


def test_ollama_build_payload_sends_every_image():
    strategy = _strategy(OllamaStrategy)
    payload = strategy.build_payload(
        {"model": "llava"}, "sys", "user",
        images=["aaa", "data:image/jpeg;base64,bbb"],
    )
    assert payload["messages"][-1]["images"] == ["aaa", "bbb"]


def test_openai_build_payload_sends_every_image_as_content_parts():
    strategy = _strategy(OpenAIStrategy)
    payload = strategy.build_payload(
        {"model": "gpt-4o", "provider": "openai"}, "sys", "user",
        images=["aaa", "data:image/jpeg;base64,bbb"],
    )
    content = payload["messages"][0]["content"]
    image_parts = [p for p in content if p["type"] == "image_url"]
    assert [p["image_url"]["url"] for p in image_parts] == [
        "data:image/jpeg;base64,aaa",
        "data:image/jpeg;base64,bbb",
    ]
    assert any(p["type"] == "text" for p in content)


def test_google_build_payload_sends_every_image_before_the_text():
    strategy = _strategy(GoogleStrategy)
    payload = strategy.build_payload(
        {"model": "gemini-2.0-flash"}, "sys", "user",
        images=["aaa", "data:image/jpeg;base64,bbb"],
    )
    parts = payload["contents"][0]["parts"]
    assert parts[0] == {"inline_data": {"mime_type": "image/jpeg", "data": "aaa"}}
    assert parts[1] == {"inline_data": {"mime_type": "image/jpeg", "data": "bbb"}}
    assert "text" in parts[-1]


def test_generate_passes_every_image_to_the_strategy(monkeypatch):
    client = ModelClient()
    seen = {}

    def fake_build_payload(cfg, system, user, images=None, **kwargs):
        seen["images"] = images
        return {"model": cfg["model"]}

    monkeypatch.setattr(client.http_client, "post", lambda *a, **kw: _FakeResponse())
    monkeypatch.setattr(client._strategies["ollama"], "build_payload", fake_build_payload)

    client.generate(provider="ollama", model="llava", system_prompt="s", user_prompt="u", images=["a", "b", "c"])
    assert seen["images"] == ["a", "b", "c"]


# ---------------------------------------------------------------------------
# RateLimiter must not hold its global lock while sleeping — doing so
# serialized every provider (and penalize) for the whole duration of a wait.
# ---------------------------------------------------------------------------


def test_rate_limiter_releases_the_lock_while_it_waits(monkeypatch):
    from FiL_Design_ImageMind.common.network import RateLimiter

    limiter = RateLimiter(default_ms=100)
    limiter._last["ollama"] = time.time()  # force a wait
    lock_free = []

    def fake_sleep(_s):
        got = limiter._lock.acquire(blocking=False)
        lock_free.append(got)
        if got:
            limiter._lock.release()

    monkeypatch.setattr(time, "sleep", fake_sleep)
    limiter.wait_if_needed(100, "ollama")
    assert lock_free == [True], "other providers must not block while one waits"


def test_rate_limiter_reserves_slots_so_concurrent_waiters_line_up(monkeypatch):
    from FiL_Design_ImageMind.common.network import RateLimiter

    limiter = RateLimiter(default_ms=100)
    monkeypatch.setattr(time, "time", lambda: 1000.0)
    waits = []
    monkeypatch.setattr(time, "sleep", lambda s: waits.append(round(s, 6)))
    limiter.wait_if_needed(100, "p")  # first caller — nothing scheduled yet
    limiter.wait_if_needed(100, "p")  # lines up one interval behind
    limiter.wait_if_needed(100, "p")  # lines up two intervals behind
    assert waits == [0.1, 0.2]


# ---------------------------------------------------------------------------
# The chat URL follows the provider definition's `chat_endpoint` shape —
# LM Studio's server root serves `/v1/chat/completions`, not
# `/chat/completions`. The hardcoded suffix sent LM Studio a path it answers
# 404 to, so every local generation failed while the model list (which does
# assemble its URL from `models_endpoint`) loaded fine.
# ---------------------------------------------------------------------------


def test_openai_chat_url_keeps_v1_in_the_base_url():
    strategy = _strategy(OpenAIStrategy)
    url = strategy.get_chat_url(
        {"provider": "openai", "url": "https://api.openai.com/v1", "chat_endpoint": "/chat/completions"}
    )
    assert url == "https://api.openai.com/v1/chat/completions"


def test_lmstudio_chat_url_takes_v1_from_the_chat_endpoint():
    strategy = _strategy(OpenAIStrategy)
    url = strategy.get_chat_url(
        {"provider": "lmstudio", "url": "http://127.0.0.1:1234", "chat_endpoint": "/v1/chat/completions"}
    )
    assert url == "http://127.0.0.1:1234/v1/chat/completions"


def test_lmstudio_chat_url_normalizes_base_url_with_v1():
    strategy = _strategy(OpenAIStrategy)
    url = strategy.get_chat_url(
        {"provider": "lmstudio", "url": "http://127.0.0.1:1234/v1", "chat_endpoint": "/v1/chat/completions"}
    )
    assert url == "http://127.0.0.1:1234/v1/chat/completions"


def test_lmstudio_chat_url_defaults_to_v1_without_chat_endpoint():
    strategy = _strategy(OpenAIStrategy)
    url = strategy.get_chat_url({"provider": "lmstudio", "url": "http://127.0.0.1:1234"})
    assert url == "http://127.0.0.1:1234/v1/chat/completions"


def test_lmstudio_chat_url_fixes_unsuffixed_endpoint():
    strategy = _strategy(OpenAIStrategy)
    url = strategy.get_chat_url(
        {"provider": "lmstudio", "url": "http://127.0.0.1:1234", "chat_endpoint": "/chat/completions"}
    )
    assert url == "http://127.0.0.1:1234/v1/chat/completions"


def test_chat_url_defaults_to_the_openai_shape_without_an_endpoint():
    strategy = _strategy(OpenAIStrategy)
    url = strategy.get_chat_url({"provider": "openrouter", "url": "https://openrouter.ai/api/v1"})
    assert url == "https://openrouter.ai/api/v1/chat/completions"


def test_lmstudio_generate_posts_to_the_v1_chat_endpoint(monkeypatch):
    from FiL_Design_ImageMind.common import models as models_module

    client = ModelClient()
    seen = {}

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"finish_reason": "stop", "message": {"content": "OK"}}]}

    def fake_post(url, **kwargs):
        seen["url"] = url
        return Response()

    monkeypatch.setattr(client.http_client, "post", fake_post)
    monkeypatch.setattr(client.rate_limiter, "wait_if_needed", lambda *a, **k: None)
    # Hermetic: the real resolver reads data/auth.json and config.yaml, which
    # differ between a developer machine and a clean CI checkout.
    monkeypatch.setattr(models_module, "get_provider_base_url", lambda provider: "http://127.0.0.1:1234")

    answer = client.generate(provider="lmstudio", model="gemma-4-e4b", system_prompt="s", user_prompt="u")

    assert answer == "OK"
    assert seen["url"] == "http://127.0.0.1:1234/v1/chat/completions"


def test_gemini_single_attempt_does_not_retry_a_truncated_answer(monkeypatch):
    from FiL_Design_ImageMind.common import models as models_module

    client = ModelClient()
    calls = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "{"}]}}]}

    def fake_post(_url, **kwargs):
        calls.append(kwargs)
        return Response()

    monkeypatch.setattr(client.http_client, "post", fake_post)
    monkeypatch.setattr(models_module, "get_api_key", lambda _provider: "fixture")
    monkeypatch.setattr(client.rate_limiter, "wait_if_needed", lambda *args: None)

    with pytest.raises(models_module.TruncatedAnswerError):
        client.generate(provider="google", model="gemini-3.5-flash-lite", max_tokens=100, single_attempt=True)

    assert len(calls) == 1
    assert calls[0]["max_retries"] == 0
    assert calls[0]["allow_redirects"] is False


def test_gemini_fresh_read_retries_a_disconnect_with_the_same_payload(monkeypatch):
    from FiL_Design_ImageMind.common import models as models_module

    client = ModelClient()
    payloads = []

    def fake_send(_method, _url, **kwargs):
        payloads.append(kwargs["json"])
        assert kwargs["allow_redirects"] is False
        if len(payloads) == 1:
            raise requests.exceptions.ConnectionError(RemoteDisconnected())
        response = requests.Response()
        response.status_code = 200
        response._content = b'{"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":"{}"}]}}]}'
        return response

    monkeypatch.setattr(client.http_client._session, "request", fake_send)
    monkeypatch.setattr(models_module, "get_api_key", lambda _provider: "fixture")
    monkeypatch.setattr(client.rate_limiter, "wait_if_needed", lambda *args: None)
    monkeypatch.setattr(time, "sleep", lambda seconds: None)
    monkeypatch.setattr(client._cache, "get", lambda *args, **kwargs: pytest.fail("Fresh read used cached text"))

    result = client.generate(provider="google", model="gemini-3.1-flash-lite", response_format="json", seed=3,
                             single_attempt=True, transport_retries=2, retry_rate_limits=False)
    assert result == "{}"
    assert len(payloads) == 2 and payloads[0] == payloads[1]


@pytest.mark.parametrize("single_attempt", [False, True])
def test_gemini_can_skip_429_retries_while_retaining_other_retries(monkeypatch, single_attempt):
    from FiL_Design_ImageMind.common import models as models_module

    client = ModelClient()
    attempts = []

    def fake_send(*_args, **_kwargs):
        from requests import Response

        response = Response()
        response.status_code = (503, 429)[len(attempts)]
        attempts.append(response.status_code)
        return response

    monkeypatch.setattr(client.http_client._session, "request", fake_send)
    monkeypatch.setattr(models_module, "get_api_key", lambda _provider: "fixture")
    monkeypatch.setattr(client.rate_limiter, "wait_if_needed", lambda *args: None)
    monkeypatch.setattr(time, "sleep", lambda seconds: None)

    with pytest.raises(InferenceError):
        client.generate(provider="google", model="gemini-3.5-flash-lite", retry_rate_limits=False,
                        single_attempt=single_attempt, transport_retries=2 if single_attempt else 0)

    assert attempts == [503, 429]


def test_huggingface_generate_posts_to_v1_chat_endpoint(monkeypatch):
    from FiL_Design_ImageMind.common import models as models_module

    client = ModelClient()
    seen = {}

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"finish_reason": "stop", "message": {"content": "HF OK"}}]}

    def fake_post(url, **kwargs):
        seen["url"] = url
        seen["headers"] = kwargs.get("headers", {})
        return Response()

    monkeypatch.setattr(client.http_client, "post", fake_post)
    monkeypatch.setattr(client.rate_limiter, "wait_if_needed", lambda *a, **k: None)
    monkeypatch.setattr(models_module, "get_api_key", lambda provider: "hf_test_token")

    answer = client.generate(
        provider="huggingface",
        model="Qwen/Qwen2.5-VL-72B-Instruct",
        system_prompt="sys",
        user_prompt="usr",
    )

    assert answer == "HF OK"
    assert seen["url"] == "https://router.huggingface.co/v1/chat/completions"
    assert seen["headers"].get("Authorization") == "Bearer hf_test_token"


def test_google_interactions_keeps_the_selected_model_and_joins_text_chunks(monkeypatch):
    client = ModelClient()
    original_get = client.config.get
    monkeypatch.setattr(client.config, "get", lambda key, default=None:
                        None if key == "network.proxy.google_interactions_http2" else original_get(key, default))
    monkeypatch.setattr("FiL_Design_ImageMind.common.models.get_provider_base_url",
                        lambda provider: "https://generativelanguage.googleapis.com/v1beta")
    monkeypatch.setattr("FiL_Design_ImageMind.common.models.get_api_key", lambda provider: "test-key")
    sent = []

    class Response:
        status_code = 200
        headers = {}

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def raise_for_status(self):
            pass

        def iter_lines(self, **kwargs):
            for event in (
                {"event_type": "step.delta", "delta": {"type": "thought_summary", "text": "skip"}},
                {"event_type": "step.delta", "delta": {"type": "text", "text": "Red "}},
                {"event_type": "step.delta", "delta": {"type": "text", "text": "cup."}},
                {"event_type": "interaction.completed", "interaction": {"status": "completed"}},
            ):
                yield b"data: " + json.dumps(event).encode()

    def post(url, **kwargs):
        sent.append((url, kwargs))
        return Response()

    monkeypatch.setattr(client.http_client, "post", post)
    result = client.generate("google", "gemini-3.5-flash-lite", user_prompt="Describe this.",
                             images=["image-data"], seed=21, max_tokens=1024,
                             google_interactions=True)

    assert result == "Red cup."
    assert result.model == "gemini-3.5-flash-lite"
    assert len(sent) == 1
    url, kwargs = sent[0]
    assert url == "https://generativelanguage.googleapis.com/v1beta/interactions"
    assert kwargs["stream"]
    assert kwargs["json"]["store"] is False
    assert kwargs["json"]["generation_config"]["seed"] == 21
    assert kwargs["json"]["input"][0]["data"] == "image-data"


def test_google_interactions_rejects_a_stream_without_completion():
    class Response:
        def iter_lines(self, **kwargs):
            yield b'data: {"event_type":"step.delta","delta":{"type":"text","text":"partial"}}'

    with pytest.raises(InferenceError, match="до завершения"):
        _strategy(GoogleStrategy).parse_interactions_stream(Response().iter_lines())


def test_google_interactions_accepts_text_lines_from_http2():
    lines = [
        'data: {"event_type":"step.delta","delta":{"type":"text","text":"A red cup."}}',
        'data: {"event_type":"interaction.completed","interaction":{"status":"completed"}}',
    ]
    assert _strategy(GoogleStrategy).parse_interactions_stream(lines) == "A red cup."


def test_google_interactions_retries_transient_stream_error_with_same_request(monkeypatch):
    from FiL_Design_ImageMind.common.models import TransientGeminiStreamError

    client = ModelClient()
    monkeypatch.setattr(client.config, "get", lambda *args: "http://127.0.0.1:10809")
    monkeypatch.setattr("FiL_Design_ImageMind.common.models.time.sleep", lambda _: None)
    calls = []

    def request(_strategy, url, payload, proxy):
        calls.append((url, payload["json"], proxy))
        if len(calls) == 1:
            raise TransientGeminiStreamError("service_unavailable")
        return "A red cup."

    monkeypatch.setattr(client, "_request_google_interactions_http2", request)
    payload = {"json": {"model": "gemini-3.5-flash-lite"}, "timeout": (12, 60)}
    assert client._request_google_interactions(_strategy(GoogleStrategy), "url", payload) == "A red cup."
    assert calls == [("url", payload["json"], "http://127.0.0.1:10809")] * 2
