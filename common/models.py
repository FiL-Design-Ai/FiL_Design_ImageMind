import hashlib
import json
import logging
import time
from abc import ABC, abstractmethod
from typing import Any, Callable, Dict, List, Optional

from .base import ContentBlockedError, FiLError, InferenceError
from .brand import BRAND
from .clean_output import strip_thinking
from .config import COMFY_LOCAL_PROVIDER, PROVIDERS, get_config
from .network import HTTPClient, RateLimiter, gemini_quota_payload_exhausted, retry_after_seconds
from .processing import normalize_model_name
from .provider_accounts import get_api_key, get_provider_base_url
from .provider_resilience import (
    classify_cloudflare_error,
    get_openrouter_candidates,
    get_retry_policy,
    normalize_cloud_error,
    sanitize_sensitive_data,
)
from .storage import get_prompt_cache

logger = logging.getLogger(f"{BRAND}.Models")


class ModelAnswer(str):
    """String result with the producing model and provider completion status."""

    model: str
    truncated: bool

    def __new__(cls, text: str, model: str, *, truncated: bool = False):
        answer = super().__new__(cls, text)
        answer.model = model
        answer.truncated = truncated
        return answer


class TransientGeminiStreamError(InferenceError):
    """The same model can be retried after a transient failure in its stream."""


class TruncatedAnswerError(InferenceError):
    """The provider answered, but the token budget ran out before it finished.

    Its own class rather than a message match: the caller retries on exactly
    this case, and a retry triggered by a string in an error text would fire on
    the wrong failures the moment a provider reworded its message.

    `spent` is what the provider reported burning on that attempt — the size of
    the next budget follows from it instead of from a guess.

    `partial` is whatever text did arrive before the cut. It used to be that
    only a *completely* empty answer raised this, and a half-finished one was
    returned as if it were whole: on 2026-07-29 `gemini-3.6-flash` answered
    "Red circle, green" at max_tokens=200 and the pack passed those three words
    downstream as the finished prompt. A reasoning model made it worse — cut
    inside its own `<think>` block, it handed the scanner its internal
    monologue with the unclosed tag stripped off. Both are truncation and both
    belong on the retry ladder.
    """

    def __init__(self, message: str, spent: int = 0, partial: str = ""):
        super().__init__(message)
        self.spent = int(spent or 0)
        self.partial = partial or ""


# What a retry gets when the first budget was spent before a single visible
# character. Measured, not guessed: on 2026-07-29 `@cf/openai/gpt-oss-20b`
# produced nothing at 300 tokens and a full answer at 1200, and
# `@cf/google/gemma-4-26b-a4b-it` needed 4000. The pack's own Max tokens widget
# defaults to 0, which lets the provider pick — usually lower than that.
RETRY_BUDGET_FLOOR = 2000
RETRY_BUDGET_CEILING = 6000
# Room for the visible answer on top of what the thinking already cost.
ANSWER_HEADROOM = 512


def _retry_budget(requested: int) -> int:
    base = requested if requested and requested > 0 else 512
    return min(max(base * 4, RETRY_BUDGET_FLOOR), RETRY_BUDGET_CEILING)


def _budget_ladder(requested: int) -> List[int]:
    """Budgets to try, in order, stopping as soon as one produces text.

    Two steps, not one: `@cf/moonshotai/kimi-k2.6` still had nothing to show
    after 2000 tokens. Only a model that produced no text at all climbs the
    ladder, so a working model never pays for the extra rungs.
    """
    ladder = [requested]
    for rung in (_retry_budget(requested), RETRY_BUDGET_CEILING):
        if rung > (ladder[-1] or 0):
            ladder.append(rung)
    return ladder


def _next_budget(planned: int, spent: int) -> int:
    """The next rung, widened to what the provider said it just burned.

    The fixed ladder topped out at 6000 for everyone, which is a guess about
    every model at once. When the provider reports the tokens it spent, that
    number is the better basis: a model that thought for 5800 tokens needs
    room beyond 6000, not another attempt at it.
    """
    if spent <= 0:
        return planned
    return max(planned, spent * 2 + ANSWER_HEADROOM)


def _strip_data_uri(b64: str) -> str:
    """Providers take raw base64; the processor may hand over a data URI."""
    return b64.split(",", 1)[1] if "," in b64 else b64


class ModelStrategy(ABC):
    def __init__(self, http_client: HTTPClient, rate_limiter: RateLimiter):
        self.http_client = http_client
        self.rate_limiter = rate_limiter

    @abstractmethod
    def get_chat_url(self, config: Dict[str, Any]) -> str:
        ...

    @abstractmethod
    def build_payload(self, config: Dict[str, Any], system: str, user: str, images: Optional[List[str]] = None, **kwargs) -> Dict[str, Any]:
        ...

    @abstractmethod
    def parse_response(self, data: Any) -> str:
        ...

    @abstractmethod
    def get_headers(self, config: Dict[str, Any]) -> Dict[str, str]:
        ...


class OllamaStrategy(ModelStrategy):
    def get_chat_url(self, config):
        return f"{config.get('url', 'http://127.0.0.1:11434').rstrip('/')}/api/chat"

    def get_headers(self, config):
        return {}

    def build_payload(self, config, system, user, images=None, **kwargs):
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        if images:
            messages[-1]["images"] = [_strip_data_uri(img) for img in images]
        payload = {
            "model": config["model"],
            "messages": messages,
            "stream": kwargs.get("stream", False),
            "options": {
                "temperature": kwargs.get("temperature", 0.7),
            },
        }
        seed = kwargs.get("seed", -1)
        if seed is not None and seed >= 0:
            payload["options"]["seed"] = int(seed)
        max_tokens = kwargs.get("max_tokens", 0)
        if max_tokens:
            payload["options"]["num_predict"] = int(max_tokens)
        if kwargs.get("response_format") == "json":
            payload["format"] = "json"
        return payload

    def parse_response(self, data):
        return data.get("message", {}).get("content", "").strip()


class OpenAIStrategy(ModelStrategy):
    def get_chat_url(self, config):
        provider = config.get("provider", "openrouter")
        base_url = config.get("url") or config.get("base_url") or ""
        if not base_url:
            fallbacks = {
                "openrouter": "https://openrouter.ai/api/v1",
                "openai": "https://api.openai.com/v1",
                "cloudflare": "",
            }
            base_url = fallbacks.get(provider, "https://api.openrouter.ai/api/v1")
        prov_def = PROVIDERS.get(provider)
        endpoint = str(config.get("chat_endpoint") or (prov_def.chat_endpoint if prov_def else "") or "").strip()
        if not endpoint:
            endpoint = "/v1/chat/completions" if provider == "lmstudio" else "/chat/completions"
        if not endpoint.startswith("/"):
            endpoint = f"/{endpoint}"

        base_clean = base_url.rstrip("/")
        # Avoid duplicate /v1 if user specifies base_url ending in /v1 and endpoint starts with /v1
        if base_clean.endswith("/v1") and endpoint.startswith("/v1/"):
            endpoint = endpoint[3:]
        # Ensure lmstudio always targets /v1/chat/completions even if an unsuffixed endpoint was given
        elif provider == "lmstudio" and not base_clean.endswith("/v1") and not endpoint.startswith("/v1/"):
            endpoint = f"/v1{endpoint}"

        return base_clean + endpoint

    def get_headers(self, config):
        provider = config.get("provider", "openrouter")
        api_key = config.get("api_key") or get_api_key(provider) or ""
        prov = PROVIDERS.get(provider)
        if prov:
            key_part = f"{prov.header_prefix}{api_key}".strip()
            return {prov.header_name: key_part} if prov.header_name else {}
        return {"Authorization": f"Bearer {api_key}"} if api_key else {}

    def build_payload(self, config, system, user, images=None, **kwargs):
        model_name = normalize_model_name(config["model"])

        if system and user:
            merged = f"[SYSTEM]\n{system}\n\n[USER]\n{user}"
        else:
            merged = user or system

        if images:
            content: List[Dict[str, Any]] = [{"type": "text", "text": merged}]
            for img in images:
                content.append(
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{_strip_data_uri(img)}"}}
                )
            messages = [{"role": "user", "content": content}]
        else:
            messages = [{"role": "user", "content": merged}]

        payload = {
            "model": model_name,
            "messages": messages,
            "stream": kwargs.get("stream", False),
            "temperature": kwargs.get("temperature", 0.7),
        }
        seed = kwargs.get("seed", -1)
        if seed is not None and seed >= 0:
            payload["seed"] = int(seed)
        max_tokens = kwargs.get("max_tokens", 0)
        if max_tokens:
            payload["max_tokens"] = int(max_tokens)
        if kwargs.get("response_format") == "json":
            payload["response_format"] = {"type": "json_object"}
        # OpenRouter only, and only because it was asked on 2026-07-29: it
        # accepts `reasoning` from every model in the catalogue, reasoning or
        # not, and it cut `gpt-oss-20b` from 143 thinking tokens to 8 — the
        # difference between an empty answer and a written prompt at a small
        # budget. Groq rejects the same idea outright (`reasoning_effort is not
        # supported with this model`, 400) on its non-reasoning models, and
        # even its reasoning ones take only `none`/`default`, so nothing goes
        # there; the budget retry covers Groq instead. `reasoning.exclude` was
        # tried and is not a substitute — it hides the thinking, still pays for
        # it, and still truncates.
        if config.get("provider") == "openrouter":
            payload["reasoning"] = {"effort": "low"}
        return payload

    def parse_response(self, data):
        if not isinstance(data, dict):
            raise InferenceError(f"Unexpected provider response type: {type(data).__name__}")
        error = data.get("error")
        if error:
            raise InferenceError(f"Provider returned an error: {error}")
        choices = data.get("choices") or []
        if choices:
            choice = choices[0]
            finish_reason = choice.get("finish_reason")
            if finish_reason == "content_filter":
                raise ContentBlockedError(
                    "The model response was blocked by the provider's content safety filter (finish_reason: content_filter). "
                    "Please adjust your prompt (remove sensitive/NSFW terms) or switch to a less restrictive model/provider.",
                    reason="content_filter",
                    details=choice,
                )
            content = (choice.get("message", {}).get("content", "") or "").strip()
            # `length` is checked before the text is handed back, not after it
            # turns out to be empty. Reasoning models hit the empty case first,
            # spending the whole budget before the visible reply starts —
            # `gpt-oss-20b` at max_tokens=16 returns 13 reasoning tokens and
            # `content: None`. But the same flag on a *non-empty* answer means
            # the model was cut off mid-sentence, and returning that as the
            # finished text is worse than the empty case: nothing downstream can
            # tell a clipped prompt from a short one.
            if finish_reason == "length":
                usage = data.get("usage") or {}
                reasoning = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0
                detail = f" ({reasoning} of them on reasoning)" if reasoning else ""
                where = "mid-answer" if content else "before it produced any text"
                raise TruncatedAnswerError(
                    f"The model hit the max_tokens limit{detail} and stopped {where} — raise max_tokens.",
                    spent=usage.get("completion_tokens") or reasoning,
                    partial=content,
                )
            if content:
                return content
        # A few OpenAI-compatible providers reply with a bare `content`/`response`
        # field instead of the `choices` shape — accept those, but never fall
        # back to dumping the raw payload as if it were the model's answer.
        for key in ("content", "response"):
            value = data.get(key)
            if value:
                return str(value).strip()
        raise InferenceError(f"Could not find a response in provider payload: {data!r}")


class GoogleStrategy(ModelStrategy):
    def get_chat_url(self, config):
        base_url = config.get("url", "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
        model_name = normalize_model_name(config.get("model", "gemini-2.0-flash"))
        if model_name.startswith("models/"):
            model_name = model_name.removeprefix("models/")
        return f"{base_url}/models/{model_name}:generateContent"

    def get_headers(self, config):
        api_key = config.get("api_key") or get_api_key("google") or ""
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["x-goog-api-key"] = api_key
        return headers

    def build_payload(self, config, system, user, images=None, **kwargs):
        text_part = {"text": f"{system}\n\n{user}" if system else user}
        image_parts = (
            [{"inline_data": {"mime_type": "image/jpeg", "data": _strip_data_uri(img)}} for img in images]
            if images
            else []
        )
        parts = image_parts + [text_part]
        generation_config: Dict[str, Any] = {"temperature": kwargs.get("temperature", 0.7)}
        seed = kwargs.get("seed", -1)
        if seed is not None and seed >= 0:
            generation_config["seed"] = int(seed) % 2147483647
        max_tokens = kwargs.get("max_tokens", 0)
        if max_tokens and max_tokens > 0:
            generation_config["maxOutputTokens"] = int(max_tokens)
        if kwargs.get("response_format") == "json":
            generation_config["responseMimeType"] = "application/json"

        # Unrestricted safety settings: disable moderation filters for creative art,
        # adult NSFW, sensuality, and anatomical image generation.
        safety_settings = [
            {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_CIVIC_INTEGRITY", "threshold": "BLOCK_NONE"},
        ]
        return {
            "contents": [{"parts": parts}],
            "generationConfig": generation_config,
            "safetySettings": safety_settings,
        }

    def build_interactions_payload(self, model, payload):
        inputs = []
        for part in payload["contents"][0]["parts"]:
            if "text" in part:
                inputs.append({"type": "text", "text": part["text"]})
            else:
                image = part["inline_data"]
                inputs.append({"type": "image", "mime_type": image["mime_type"], "data": image["data"]})
        generation = payload["generationConfig"]
        config = {"temperature": generation["temperature"], "thinking_level": "minimal"}
        if "seed" in generation:
            config["seed"] = generation["seed"]
        if "maxOutputTokens" in generation:
            config["max_output_tokens"] = generation["maxOutputTokens"]
        return {"model": model, "input": inputs, "generation_config": config, "stream": True, "store": False}

    def parse_interactions_stream(self, lines):
        text = []
        for line in lines:
            if isinstance(line, bytes):
                line = line.decode("utf-8")
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            event = json.loads(data)
            kind = event.get("event_type")
            if kind == "step.delta":
                delta = event.get("delta", {})
                if delta.get("type") == "text":
                    text.append(delta["text"])
            elif kind in ("interaction.completed", "interaction.failed", "interaction.incomplete", "error"):
                interaction = event.get("interaction", {})
                error = event.get("error") or interaction.get("error") or {}
                code = str(error.get("code") or "").rsplit("/", 1)[-1].lower()
                status = interaction.get("status")
                result = "".join(text).strip()
                if kind == "interaction.completed" and status == "completed" and result:
                    return result
                if status == "incomplete" or kind == "interaction.incomplete":
                    raise TruncatedAnswerError(
                        "Gemini Interactions завершил генерацию с неполным ответом.", partial=result,
                    )
                if code in {"service_unavailable", "unavailable", "internal", "internal_error", "deadline_exceeded"}:
                    raise TransientGeminiStreamError(f"Gemini Interactions: {code}.")
                raise InferenceError(f"Gemini Interactions: ответ не получен ({code or status or kind}).")
        raise TransientGeminiStreamError("Gemini Interactions: соединение закрылось до завершения ответа.")

    def parse_response(self, data):
        if not isinstance(data, dict):
            raise InferenceError(f"Unexpected provider response type: {type(data).__name__}")
        error = data.get("error")
        if error:
            raise InferenceError(f"Provider returned an error: {error}")

        prompt_feedback = data.get("promptFeedback") or {}
        block_reason = prompt_feedback.get("blockReason")
        if block_reason:
            ratings = prompt_feedback.get("safetyRatings") or []
            flagged = [
                f"{r.get('category')}: {r.get('probability')}"
                for r in ratings
                if r.get("blocked") or str(r.get("probability")).upper() in ("HIGH", "MEDIUM")
            ]
            detail = f" ({', '.join(flagged)})" if flagged else ""
            raise ContentBlockedError(
                f"Google Gemini blocked the prompt due to content safety policy [{block_reason}]{detail}. "
                "Please adjust your prompt (remove sensitive, NSFW, or prohibited terms) or switch to a less restrictive model/provider.",
                reason=block_reason,
                details=prompt_feedback,
            )

        candidates = data.get("candidates") or []
        if candidates:
            candidate = candidates[0]
            finish_reason = candidate.get("finishReason")
            parts = candidate.get("content", {}).get("parts", [])
            text = "".join(p.get("text", "") for p in parts)

            # Gemini spells the same truncation `MAX_TOKENS`, its thinking
            # models spend the budget the same way, and — same as the
            # OpenAI-shaped providers — the flag is read before the text is
            # handed back, so a half-finished answer climbs the ladder instead
            # of passing for a whole one.
            if finish_reason == "MAX_TOKENS":
                usage = data.get("usageMetadata") or {}
                thoughts = usage.get("thoughtsTokenCount") or 0
                detail = f" ({thoughts} of them on thinking)" if thoughts else ""
                where = "mid-answer" if text else "before it produced any text"
                raise TruncatedAnswerError(
                    f"The model hit the max_tokens limit{detail} and stopped {where} — raise max_tokens.",
                    spent=usage.get("candidatesTokenCount") or thoughts,
                    partial=text,
                )

            if finish_reason in ("SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII"):
                ratings = candidate.get("safetyRatings") or []
                flagged = [
                    f"{r.get('category')}: {r.get('probability')}"
                    for r in ratings
                    if r.get("blocked") or str(r.get("probability")).upper() in ("HIGH", "MEDIUM")
                ]
                detail = f" ({', '.join(flagged)})" if flagged else ""
                raise ContentBlockedError(
                    f"Google Gemini stopped generation due to safety policy [{finish_reason}]{detail}. "
                    "Please adjust your prompt (remove sensitive, NSFW, or prohibited terms) or switch to a less restrictive model/provider.",
                    reason=finish_reason,
                    details=candidate,
                )

            if text:
                return text
        raise InferenceError(f"Could not find a response in provider payload: {data!r}")


class ModelClient:
    def __init__(self):
        self.config = get_config()
        self.http_client = HTTPClient()
        self.rate_limiter = RateLimiter()
        self._cache = get_prompt_cache()
        self._strategies = {
            "ollama": OllamaStrategy(self.http_client, self.rate_limiter),
            "lmstudio": OpenAIStrategy(self.http_client, self.rate_limiter),
            "openai": OpenAIStrategy(self.http_client, self.rate_limiter),
            "groq": OpenAIStrategy(self.http_client, self.rate_limiter),
            "openrouter": OpenAIStrategy(self.http_client, self.rate_limiter),
            "cloudflare": OpenAIStrategy(self.http_client, self.rate_limiter),
            "huggingface": OpenAIStrategy(self.http_client, self.rate_limiter),
            "deepinfra": OpenAIStrategy(self.http_client, self.rate_limiter),
            "google": GoogleStrategy(self.http_client, self.rate_limiter),
        }

    def _image_hash(self, images: Optional[List[str]]) -> str:
        if not images:
            return ""
        return hashlib.md5("".join(images).encode(), usedforsecurity=False).hexdigest()[:16]

    def _request_google_interactions(self, strategy, url, request):
        proxy = self.config.get("network.proxy.google_interactions_http2")
        connect, read = request["timeout"]
        deadline = time.monotonic() + read
        for attempt in range(5):
            remaining = max(0.01, deadline - time.monotonic())
            attempt_request = {**request, "timeout": (min(connect, remaining), remaining)}
            try:
                if proxy:
                    return self._request_google_interactions_http2(strategy, url, attempt_request, proxy)
                with self.http_client.post(url, stream=True, **attempt_request) as response:
                    self._note_rate_limit("google", response)
                    response.raise_for_status()
                    return strategy.parse_interactions_stream(response.iter_lines(chunk_size=128))
            except TransientGeminiStreamError as exc:
                delay = attempt + 1
                if attempt == 4 or time.monotonic() + delay >= deadline:
                    raise
                logger.warning("Gemini Interactions: повтор запроса к той же модели после сбоя (%s).", exc)
                time.sleep(delay)

    def _request_google_interactions_http2(self, strategy, url, request, proxy):
        import httpcore
        import httpx

        from .http2_keepalive import GeminiHTTP2Backend, iter_sse_lines

        connect, read = request["timeout"]
        tunnel = httpx.Proxy(proxy)
        headers = {**request["headers"], "Accept-Encoding": "identity"}
        timeouts = {"connect": connect, "read": read, "write": connect, "pool": connect}
        try:
            with httpcore.HTTPProxy(str(tunnel.url), proxy_auth=tunnel.raw_auth,
                                    proxy_headers=tunnel.headers.raw, http2=True,
                                    network_backend=GeminiHTTP2Backend(read)) as client:
                with client.stream("POST", url, headers=headers, content=json.dumps(request["json"]).encode(),
                                   extensions={"timeout": timeouts}) as response:
                    status = response.status
                    if status in (500, 502, 503, 504):
                        raise TransientGeminiStreamError(f"Gemini Interactions: HTTP {status}.")
                    if status == 429:
                        try:
                            quota = json.loads(response.read())
                        except ValueError:
                            quota = {}
                        if gemini_quota_payload_exhausted(quota):
                            raise InferenceError("Gemini Interactions: дневная квота проекта исчерпана (429).")
                    if status >= 400:
                        raise InferenceError(f"Gemini Interactions: HTTP {status}.")
                    return strategy.parse_interactions_stream(iter_sse_lines(response.iter_stream()))
        except (httpcore.NetworkError, httpcore.TimeoutException, httpcore.ProtocolError) as exc:
            raise TransientGeminiStreamError(f"Gemini Interactions: {type(exc).__name__}.") from exc

    def generate(
        self,
        provider: str,
        model: str,
        system_prompt: str = "",
        user_prompt: str = "",
        images: Optional[List[str]] = None,
        temperature: float = 0.7,
        seed: Optional[int] = None,
        max_tokens: int = 0,
        response_format: str = "text",
        stream: bool = False,
        stream_callback: Optional[Callable[[str], None]] = None,
        timeout: Optional[int] = None,
        rate_limit_ms: Optional[int] = None,
        single_attempt: bool = False,
        *,
        google_interactions: bool = False,
        allow_partial_text: bool = False,
        retry_rate_limits: bool = True,
        transport_retries: int = 0,
    ) -> str:
        provider = provider.strip().lower()
        if provider == COMFY_LOCAL_PROVIDER:
            from .local_llm import generate

            model_name = normalize_model_name(model)
            answer, truncated = generate(
                model_name, system_prompt, user_prompt, images, temperature, seed, max_tokens, response_format,
            )
            if stream_callback is not None:
                stream_callback(answer)
            return ModelAnswer(answer, model_name, truncated=truncated)
        strategy = self._strategies.get(provider)
        if not strategy:
            raise FiLError(f"Unknown provider: {provider}", code="UNKNOWN_PROVIDER")

        model_name = normalize_model_name(model)
        if not model_name:
            raise FiLError("Model name is required", code="MISSING_MODEL")

        base_url = get_provider_base_url(provider)
        use_interactions = (
            not single_attempt and google_interactions and isinstance(strategy, GoogleStrategy)
            and base_url.rstrip("/") == PROVIDERS["google"].base_url
            and response_format == "text" and not stream and stream_callback is None
        )
        cache_provider = "google-interactions" if use_interactions else provider
        use_cache = not single_attempt and not stream and seed is not None and seed >= 0
        img_hash = self._image_hash(images) if use_cache else ""
        if use_cache:
            cached = self._cache.get(
                cache_provider, model_name, system_prompt, user_prompt, img_hash, seed, temperature,
                max_tokens=max_tokens, response_format=response_format,
            )
            if cached is not None:
                logger.debug("[CACHE] Hit %s/%s seed=%s", provider, model_name, seed)
                return cached

        resolved_timeout = timeout or self.config.get_timeout(provider)
        retry_policy = get_retry_policy(provider)

        def _build_and_send(current_model: str):
            if single_attempt:
                return _send_once(current_model, max_tokens)
            ladder = _budget_ladder(max_tokens)
            partial = None
            for position, budget in enumerate(ladder):
                try:
                    return _send_once(current_model, budget)
                except TruncatedAnswerError as exc:
                    # The model answered — it just ran out of budget, either
                    # before the first visible character or in the middle of a
                    # sentence. A bigger budget is the only lever that works on
                    # every provider: Groq refuses the reasoning knob on most of
                    # its models, and Cloudflare accepts it without effect.
                    if allow_partial_text and response_format == "text" and strip_thinking(exc.partial or "").strip():
                        partial = exc.partial
                    if position == len(ladder) - 1:
                        if partial:
                            return ModelAnswer(partial, current_model, truncated=True)
                        raise
                    ladder[position + 1] = _next_budget(ladder[position + 1], exc.spent)
                    logger.warning(
                        "[%s] '%s' was cut off at %s tokens (spent %s, %s produced); retrying at %s.",
                        provider.upper(), current_model, budget or "provider default",
                        exc.spent or "unreported",
                        f"{len(exc.partial)} chars" if exc.partial else "no text",
                        ladder[position + 1],
                    )

        def _send_once(current_model: str, budget: int):
            cfg = {
                "provider": provider,
                "model": current_model,
                "url": base_url,
                "api_key": get_api_key(provider),
            }
            api_prov_config = PROVIDERS.get(provider)
            if api_prov_config:
                cfg["models_endpoint"] = api_prov_config.models_endpoint
                cfg["chat_endpoint"] = api_prov_config.chat_endpoint
            pl = strategy.build_payload(
                cfg, system_prompt, user_prompt, images=images or None,
                temperature=temperature, seed=seed, max_tokens=budget,
                response_format=response_format, stream=stream or stream_callback is not None,
            )
            chat_url = strategy.get_chat_url(cfg)
            hdrs = strategy.get_headers(cfg)
            if use_interactions:
                chat_url = f"{base_url.rstrip('/')}/interactions"
                pl = strategy.build_interactions_payload(current_model, pl)
                hdrs["Api-Revision"] = "2026-05-20"
            req_kwargs = {"json": pl, "timeout": resolved_timeout, "headers": hdrs}
            if use_interactions:
                req_kwargs["timeout"] = (min(12, resolved_timeout), resolved_timeout)
            if single_attempt:
                # Keep the fresh request's payload and cache policy, even when its transport is retried.
                if transport_retries and retry_policy:
                    req_kwargs.update(retry_policy.as_kwargs())
                    req_kwargs["max_retries"] = transport_retries
                else:
                    req_kwargs["max_retries"] = 0
                req_kwargs["allow_redirects"] = False
            elif retry_policy:
                req_kwargs.update(retry_policy.as_kwargs())
            if not retry_rate_limits and "retry_statuses" in req_kwargs:
                req_kwargs["retry_statuses"].discard(429)
            self.rate_limiter.wait_if_needed(rate_limit_ms, provider)
            if stream and stream_callback:
                resp = self.http_client.post(chat_url, stream=True, **req_kwargs)
                self._note_rate_limit(provider, resp)
                resp.raise_for_status()
                return self._handle_stream_response(resp, provider, stream_callback)
            if use_interactions:
                answer = self._request_google_interactions(strategy, chat_url, req_kwargs)
            else:
                resp = self.http_client.post(chat_url, **req_kwargs)
                self._note_rate_limit(provider, resp)
                resp.raise_for_status()
                answer = strategy.parse_response(resp.json())
            result = ModelAnswer(answer, current_model)
            if use_cache and current_model == model_name and result.strip():
                self._cache.set(
                    cache_provider, model_name, system_prompt, user_prompt, result, img_hash, seed, temperature,
                    max_tokens=max_tokens, response_format=response_format,
                )
            return result

        # OpenRouter free-model fallback: when a free model is selected and fails with 429,
        # try up to 6 free candidates (requiring vision if images are present).
        is_free_openrouter = (
            provider == "openrouter"
            and (":free" in model_name or model_name == "openrouter/free" or bool(images))
        )
        if (
            not single_attempt and is_free_openrouter
            and not self.config.get_bool("providers.openrouter.disable_vision_fallback", False)
        ):
            require_vision = bool(images)
            candidates = get_openrouter_candidates(
                {"provider": provider, "model": model_name}, model_name, require_vision=require_vision
            )[:6]
            if not candidates:
                if require_vision:
                    raise FiLError(
                        "No free OpenRouter vision candidates available from /models.",
                        code="OPENROUTER_NO_VISION_CANDIDATES",
                    )
                candidates = [model_name]
            last_error: Optional[BaseException] = None
            last_rate_limit_error: Optional[BaseException] = None
            for i, candidate in enumerate(candidates, 1):
                logger.info("[OPENROUTER] Attempt %s/%s using '%s'", i, len(candidates), candidate)
                try:
                    return _build_and_send(candidate)
                except FiLError:
                    raise
                except Exception as exc:
                    err_str = str(exc)
                    is_429 = "429" in err_str or "rate" in err_str.lower()
                    if is_429:
                        last_rate_limit_error = exc
                        last_error = exc
                        logger.warning("[OPENROUTER] '%s' rate-limited, trying next candidate.", candidate)
                        continue
                    # Non-429 error: raise immediately (matches backup behavior).
                    self._log_cloud_failure(provider, candidate, exc)
                    raise InferenceError(sanitize_sensitive_data(f"API call to {provider}/{candidate} failed: {exc}")) from exc
            if last_rate_limit_error is not None:
                raise FiLError(
                    "Все бесплатные модели OpenRouter сейчас перегружены (429 Rate Limit). Попробуйте через 30-60 сек или переключитесь на Hugging Face / Ollama.",
                    code="OPENROUTER_ALL_RATE_LIMITED",
                )
            raise InferenceError(sanitize_sensitive_data(f"API call to {provider}/{model_name} failed: {last_error}")) from last_error

        # Non-OpenRouter path (and OpenRouter without images).
        try:
            return _build_and_send(model_name)
        except FiLError:
            raise
        except Exception as exc:
            # Groq 404 -> append "-preview" and retry once.
            if (
                not single_attempt and provider == "groq"
                and ("404" in str(exc) or "not found" in str(exc).lower())
                and not model_name.endswith("-preview")
            ):
                fallback_model = f"{model_name}-preview"
                logger.warning("[GROQ] Model '%s' not found. Falling back to '%s'.", model_name, fallback_model)
                try:
                    return _build_and_send(fallback_model)
                except Exception as fallback_exc:
                    logger.error("[GROQ] Fallback to '%s' also failed: %s", fallback_model, fallback_exc)
                    self._log_cloud_failure(provider, model_name, exc)
                    raise InferenceError(sanitize_sensitive_data(f"API call to {provider}/{model_name} failed: {exc}")) from exc
            self._log_cloud_failure(provider, model_name, exc)
            # Provide a clear, actionable message for Google 429 rate-limit.
            exc_str = str(exc)
            if provider == "google" and "429" in exc_str:
                raise InferenceError(
                    "Google API 429 — Rate limit исчерпан. Бесплатный tier: 15 запросов/мин и 1500/день. "
                    "Подождите ~1 минуту или увеличьте значение 'Rate limit' в Provider Loader."
                ) from exc
            raise InferenceError(sanitize_sensitive_data(f"API call to {provider}/{model_name} failed: {exc}")) from exc

    def _note_rate_limit(self, provider: str, response: Any) -> None:
        """Let the limiter hear the provider say "too fast".

        Read from the response rather than from a table of tier limits: which
        quota this key has is not knowable here, and a guess either throttles a
        paid account for nothing or leaves a free one unprotected.
        """
        if getattr(response, "status_code", 0) != 429:
            return
        spacing = self.rate_limiter.penalize(provider, retry_after_seconds(response))
        logger.warning(
            "[%s] rate limit hit — spacing requests %sms apart for the next couple of minutes.",
            provider.upper(), spacing,
        )

    def _log_cloud_failure(self, provider: str, model: str, exc: BaseException) -> None:
        """Classify and log a cloud provider failure without changing control flow."""
        try:
            if provider == "cloudflare":
                # Best-effort error_details extraction.
                status = None
                code = None
                body = str(exc)
                resp = getattr(exc, "response", None)
                if resp is not None:
                    status = resp.status_code
                    try:
                        parsed = resp.json()
                        code = parsed.get("error", {}).get("code") if isinstance(parsed, dict) else None
                        body = parsed.get("error", {}).get("message", body) if isinstance(parsed, dict) else body
                    except Exception:
                        pass
                category, message = classify_cloudflare_error(
                    {"status": status, "provider_code": code, "provider_message": body, "body": body}
                )
                logger.warning("[CLOUDFLARE FAILURE] model=%s category=%s message=%s", model, category, message)
            else:
                normalized = normalize_cloud_error(exc, provider, model)
                logger.warning(
                    "[CLOUD FAILURE] provider=%s model=%s status=%s category=%s retryable=%s",
                    provider, model, normalized["http_status"], normalized["error_category"], normalized["retryable"],
                )
        except Exception:
            pass

    def _handle_stream_response(self, response, provider: str, callback: Callable[[str], None]) -> str:
        full_text = []
        for line in response.iter_lines():
            if not line:
                continue
            line_str = line.decode("utf-8")
            chunk = ""
            if provider == "ollama":
                try:
                    chunk = json.loads(line_str).get("message", {}).get("content", "")
                except (json.JSONDecodeError, KeyError):
                    pass
            else:
                if line_str.startswith("data: ") and line_str != "data: [DONE]":
                    try:
                        chunk = json.loads(line_str[6:]).get("choices", [{}])[0].get("delta", {}).get("content", "")
                    except (json.JSONDecodeError, KeyError):
                        pass
            if chunk:
                full_text.append(chunk)
                callback(chunk)
        return "".join(full_text)

    def check_vision(self, provider: str, model: str) -> bool:
        # Same resolver the Provider Loader badges use, so the client and the
        # UI cannot disagree about whether a model takes an image.
        from .config import is_model_vision_capable

        return is_model_vision_capable(provider, model)

    def list_models(self, provider: str) -> List[str]:
        from .provider_runtime import fetch_models_from_provider
        return fetch_models_from_provider(provider)
