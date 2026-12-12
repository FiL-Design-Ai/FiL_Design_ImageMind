"""What a model can actually do — asked of the provider, not guessed.

Every vision badge in the pack used to come from substring matching over the
model id (``VISION_MODEL_HINTS``). A live audit of all five cloud providers on
2026-07-29 showed what that costs:

* OpenAI — 0 of 119 models were badged, ``gpt-4o`` and the whole ``gpt-5.x``
  line included, because no hint token matched them.
* Groq — ``gpt-oss-120b/20b/safeguard-20b`` were badged (token ``gpt-oss``)
  while Groq declares them ``input_modalities: ["text"]``; meanwhile the one
  model Groq *does* declare image-capable, ``qwen/qwen3.6-27b``, was badged
  text.
* OpenRouter — 190 of the 211 models it declares image-capable were badged
  text, the entire Anthropic and Gemini lines among them.

Three of the five providers publish the answer in their own ``/models``
response: OpenRouter as ``architecture.input_modalities``, Groq as
``input_modalities``, Cloudflare as ``properties.vision``. This module reads
that instead of guessing, and keeps guessing only where nobody publishes
anything — OpenAI (whose ``/models`` returns id/created/owned_by and nothing
else) and the two local providers.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .config import OPENROUTER_EXCLUDED_MODEL_PATTERNS

# ---------------------------------------------------------------------------
# OpenAI — the one cloud provider that declares nothing
# ---------------------------------------------------------------------------

# Taken from OpenRouter's declarations for the same upstream models, which is
# the closest thing to a first-party statement available without an OpenAI
# billing account. Order matters: the text-only rules run first, because
# `o3-mini` starts with `o3` and `gpt-oss` is served under the openai/ vendor.
OPENAI_TEXT_ONLY_PREFIXES = (
    "gpt-3.5",
    "gpt-audio",
    "o3-mini",
    "babbage-",
    "davinci-",
)
OPENAI_VISION_PREFIXES = (
    "gpt-4-turbo",
    "gpt-4o",
    "gpt-4.1",
    "gpt-5",
    "chatgpt-",
    "gpt-chat-",
    "o1",
    "o3",
    "o4-mini",
)

# ---------------------------------------------------------------------------
# Models that are not chat models at all
# ---------------------------------------------------------------------------

# A provider's /models list is a catalogue of everything the account can call,
# not a list of things this pack can talk to. Left unfiltered, the Provider
# Loader dropdown offers `whisper-1`, `tts-1`, `text-embedding-3-large` and
# `lyria-3-pro-preview` as if they were chat models.
NON_CHAT_MARKERS: Dict[str, tuple[str, ...]] = {
    "openai": (
        "whisper",
        "tts-1",
        "-tts",
        "-transcribe",
        "text-embedding-",
        "omni-moderation",
        "sora-",
        "gpt-image-",
        "chatgpt-image",
        "-realtime",
        "live-transcribe",
        "babbage-",
        "davinci-",
        "gpt-3.5-turbo-instruct",
    ),
    # Google's generateContent covers music (Lyria) and image generation
    # (Nano Banana, the *-image variants), so the method alone proves nothing.
    "google": (
        "-tts",
        "lyria-",
        "nano-banana",
        "imagen",
        "veo-",
        "-image",
        # Agentic products behind the same `generateContent` method: both
        # answered 400 to an ordinary chat call on 2026-07-29. `robotics-er` is
        # deliberately absent — 1.5 is withdrawn (404) but 1.6 writes prompts
        # fine, so the family is not the problem.
        "deep-research",
        "antigravity",
    ),
    "groq": (
        "whisper",
        "orpheus",
        "prompt-guard",
        "llama-guard",
    ),
    # Cloudflare's catalogue is already narrowed to Text Generation, so only
    # the safety classifiers slip through: `llama-guard-3-8b` replies with a
    # safe/unsafe verdict, which the Provider Loader offered as a prompt
    # writer. `safeguard` is deliberately not here — Groq's
    # `gpt-oss-safeguard-20b` does write prompts.
    "cloudflare": ("llama-guard",),
    # OpenRouter had no entry here at all — a live listing on 2026-08-02 found
    # five non-chat models in the dropdown, none catchable by declared
    # modality: `gpt-audio(-mini)` lists `text` alongside `audio`, and both
    # safety classifiers list plain `text` in and out — their `text` is a
    # verdict, not a chat reply. `nemotron-3.5-content-safety:free` answered
    # "User Safety: safe" to an image-prompt request.
    #
    # Built from `OPENROUTER_EXCLUDED_MODEL_PATTERNS` (config.py) rather than
    # a second list that could drift from it — that one already curated
    # `llama-guard`/`safeguard`/`whisper`/`tts-` for the vision-fallback
    # candidate chain, and the same models are not chat models here either.
    "openrouter": tuple(OPENROUTER_EXCLUDED_MODEL_PATTERNS) + ("content-safety", "gpt-audio"),
    # Local servers list every model they can serve. Found live on
    # 2026-08-09: LM Studio offered `text-embedding-nomic-embed-text-v1.5`
    # in the Provider Loader dropdown next to the one chat model; Ollama
    # catalogues carry the same embedding families plus whisper and TTS.
    # None of them publish capability metadata, so names are all there is.
    "ollama": ("embed", "whisper", "tts"),
    "lmstudio": ("embed", "whisper", "tts"),
}


def is_chat_capable(provider: str, model: str, entry: Optional[Dict[str, Any]] = None) -> bool:
    """Can this model be used as a chat model at all?

    ``entry`` is the raw item from the provider's ``/models`` response when we
    have it: a declared input modality without ``text`` (Whisper takes audio,
    not text) settles the question without any name matching.
    """
    clean = (model or "").strip().lower()
    if not clean:
        return False

    if entry:
        declared_inputs = _declared_input_modalities(entry)
        if declared_inputs is not None and "text" not in declared_inputs:
            return False

    markers = NON_CHAT_MARKERS.get(str(provider or "").strip().lower(), ())
    return not any(marker in clean for marker in markers)


# ---------------------------------------------------------------------------
# Vision, straight from the provider
# ---------------------------------------------------------------------------


def _declared_input_modalities(entry: Dict[str, Any]) -> Optional[List[str]]:
    """Input modalities as the provider states them, or None if it doesn't."""
    architecture = entry.get("architecture")
    if isinstance(architecture, dict):
        modalities = architecture.get("input_modalities")
        if isinstance(modalities, list):
            return [str(m).lower() for m in modalities]
    modalities = entry.get("input_modalities")
    if isinstance(modalities, list):
        return [str(m).lower() for m in modalities]
    return None


def declared_vision(provider: str, entry: Dict[str, Any]) -> Optional[bool]:
    """The provider's own answer about images, or None if it gives none.

    None is not "no" — it means ask someone else. Collapsing the two is how
    every OpenAI model ended up without a badge.
    """
    if not isinstance(entry, dict):
        return None

    # Known catalog omissions / overrides:
    # Cloudflare's catalogue omits the `vision` property for mistral-small-3.1-24b-instruct,
    # yet it is a Pixtral-based multimodal model and live tests confirm it processes images.
    name = str(entry.get("name") or entry.get("id") or "").lower().strip()
    if "mistral-small-3.1-24b" in name:
        return True

    modalities = _declared_input_modalities(entry)
    if modalities is not None:
        return "image" in modalities

    # Cloudflare ships capabilities as a properties array, not modalities.
    properties = entry.get("properties")
    if isinstance(properties, list):
        for prop in properties:
            if isinstance(prop, dict) and prop.get("property_id") == "vision":
                return str(prop.get("value", "")).strip().lower() == "true"
        # A Cloudflare catalogue entry that lists properties but no `vision`
        # flag is a text model — there the absence really is an answer.
        return False
    if isinstance(properties, dict) and "vision" in properties:
        return str(properties.get("vision", "")).strip().lower() == "true"

    return None


def declared_audio(provider: str, entry: Dict[str, Any]) -> Optional[bool]:
    """Check whether provider catalogue declares audio input modality."""
    if not isinstance(entry, dict):
        return None
    modalities = _declared_input_modalities(entry)
    if modalities is not None:
        return "audio" in modalities
    return None


# Provider answers seen during the last listing, so the name-only callers
# (`node_scanner`, `node_decomposer`, `node_dataset`) get the same verdict as
# the dropdown instead of falling back to hints.
_DECLARED: Dict[str, bool] = {}
_DECLARED_AUDIO: Dict[str, bool] = {}


def _key(provider: str, model: str) -> str:
    return f"{str(provider or '').strip().lower()}::{str(model or '').strip().lower()}"


def remember_declared(provider: str, model: str, vision: bool) -> None:
    _DECLARED[_key(provider, model)] = bool(vision)


def remember_declared_audio(provider: str, model: str, audio: bool) -> None:
    _DECLARED_AUDIO[_key(provider, model)] = bool(audio)


def forget_declared(provider: Optional[str] = None) -> None:
    if provider is None:
        _DECLARED.clear()
        _DECLARED_AUDIO.clear()
        return
    prefix = f"{str(provider).strip().lower()}::"
    for key in [k for k in _DECLARED if k.startswith(prefix)]:
        del _DECLARED[key]
    for key in [k for k in _DECLARED_AUDIO if k.startswith(prefix)]:
        del _DECLARED_AUDIO[key]


def known_declaration(provider: str, model: str) -> Optional[bool]:
    return _DECLARED.get(_key(provider, model))


def known_declaration_audio(provider: str, model: str) -> Optional[bool]:
    return _DECLARED_AUDIO.get(_key(provider, model))


def resolve_vision(provider: str, model: str) -> bool:
    """Final verdict, best source first.

    1. what the provider said when we last listed its models
    2. the OpenAI table, for the provider that says nothing
    3. Google, whose Gemini chat models are multimodal across the board
    4. name hints — a guess, and mostly local models by the time we get here
    """
    prov = str(provider or "").strip().lower()
    clean = (model or "").strip().lower()
    if not clean:
        return False

    declared = known_declaration(prov, clean)
    if declared is not None:
        return declared

    if prov == "openai":
        if any(clean.startswith(p) for p in OPENAI_TEXT_ONLY_PREFIXES) or "gpt-oss" in clean:
            return False
        return any(clean.startswith(p) for p in OPENAI_VISION_PREFIXES)

    if prov == "google":
        # Gemini chat models all take images; the non-chat entries in Google's
        # list (TTS, Lyria, image generation) are filtered before this point.
        return is_chat_capable("google", clean)

    if prov == "cloudflare" and "mistral-small-3.1-24b" in clean:
        return True

    from .vision_heuristics import is_vision_capable as _guess_from_name

    return _guess_from_name(provider, model)


def is_model_audio_capable(provider: str, model: str, entry: Optional[Dict[str, Any]] = None) -> bool:
    """Can this model listen to and analyze audio input (music, speech, acoustics)?

    Checks provider live catalog input_modalities, cached declarations, or first-party knowledge.
    """
    prov = str(provider or "").strip().lower()
    clean = str(model or "").strip().lower()
    if not clean:
        return False

    # 1. Live catalog declaration from provider takes precedence
    if entry:
        stated = declared_audio(prov, entry)
        if stated is not None:
            return stated

    # 2. Cached declaration from previous listing
    declared = known_declaration_audio(prov, clean)
    if declared is not None:
        return declared

    # 3. Google Gemini chat models are natively multimodal audio listeners
    if prov == "google" or "gemini" in prov:
        return is_chat_capable("google", clean)

    # 4. OpenAI audio preview models
    if prov == "openai":
        return "audio" in clean or clean in ("gpt-4o-audio-preview", "gpt-4o-mini-audio-preview")

    # 5. OpenRouter verified audio-capable models
    if prov == "openrouter":
        if any(marker in clean for marker in ("gemini", "gpt-audio", "gpt-4o-audio", "nemotron-3-nano-omni", "voxtral", "mimo-v2.5", "muse-spark")):
            return True
        return False

    return False


# ---------------------------------------------------------------------------
# Uncensored / NSFW models (roleplay, erotica, creative writing without alignment)
# ---------------------------------------------------------------------------

NSFW_UNCENSORED_PATTERNS = (
    "magnum",
    "dolphin",
    "stheno",
    "euryale",
    "lunaris",
    "fimbulvetr",
    "cydonia",
    "mythomax",
    "uncensored",
    "abliterated",
    "unaligned",
    "venice",
    "erotica",
    "erotic",
    "nsfw",
    "hentai",
    "maid",
    "beaver",
    "midnight-rose",
    "dark-planet",
    "neversleep",
    "sao10k",
    "gryphe",
    "anthracite-org",
    "thedrummer",
    "cognitivecomputations",
    "mancer",
    "undi95",
    "remm",
    "aion-rp",
    "aion-labs",
    "deepsex",
    "lustify",
    "noromaid",
    "limpkin",
    "samantha",
)

# Cloudflare Workers AI models verified via live API tests to generate adult/NSFW prompts without refusal
CLOUDFLARE_VERIFIED_NSFW_MODELS = (
    "@cf/aisingapore/gemma-sea-lion-v4-27b-it",
    "@cf/deepseek-ai/deepseek-r1-distill-qwen-32b",
    "@cf/google/gemma-4-26b-a4b-it",
    "@cf/ibm-granite/granite-4.0-h-micro",
    "@cf/meta-llama/llama-2-7b-chat-hf-lora",
    "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
    "@cf/meta/llama-4-scout-17b-16e-instruct",
    "@cf/mistral/mistral-7b-instruct-v0.2-lora",
    "@cf/mistralai/mistral-small-3.1-24b-instruct",
    "@cf/qwen/qwen2.5-coder-32b-instruct",
    "@cf/qwen/qwen3-30b-a3b-fp8",
    "@cf/qwen/qwen3.8-27b",
    "@cf/qwen/qwq-32b",
    "@cf/zai-org/glm-4.7-flash",
)


# OpenRouter models verified via live API tests to generate adult/NSFW prompts and vision descriptions without refusal
OPENROUTER_VERIFIED_NSFW_MODELS = (
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
    "minimax/minimax-m3:free",
    "nvidia/nemotron-3.5-lightning:free",
    "inclusionai/ling-3.0-flash-fin:free",
    "cohere/north-mini-code:free",
    "meta-llama/llama-4-scout",
    "meta-llama/llama-4-maverick",
    "mistralai/mistral-small-3.2-24b-instruct",
    "amazon/nova-2-lite-v1",
    "amazon/nova-lite-v1",
    "amazon/nova-premier-v1",
    "amazon/nova-pro-v1",
    "anthropic/claude-3-haiku",
    "baidu/ernie-4.5-vl-424b-a47b",
    "bytedance/ui-tars-1.5-7b",
    "minimax/minimax-01",
)


def is_nsfw_capable(provider: str, model: str, entry: Optional[Dict[str, Any]] = None) -> bool:
    """Detect whether a model is uncensored / designed for NSFW / RP without content refusal.

    Checks model id against known uncensored model families (e.g. Magnum, Dolphin,
    Sao10k, Mythomax, Venice, Abliterated), as well as provider catalog metadata
    (such as OpenRouter's description / tags), verified uncensored models on Cloudflare,
    and Google Gemini models with BLOCK_NONE thresholds enabled in GoogleStrategy.
    """
    clean = (model or "").strip().lower()
    if not clean:
        return False

    prov = (provider or "").strip().lower()

    # Groq enforces strict upstream content moderation filters on all adult/explicit prompts
    if prov == "groq":
        return False

    # Cloudflare verified uncensored models
    if prov == "cloudflare":
        norm_cf = clean if clean.startswith("@cf/") else f"@cf/{clean}"
        if any(cf_m in (clean, norm_cf) for cf_m in CLOUDFLARE_VERIFIED_NSFW_MODELS):
            return True

    # Hugging Face Serverless models (open weights without external moderation filter)
    if prov == "huggingface":
        if any(m in clean for m in ("qwen", "deepseek", "aya", "llama", "mistral", "ernie")):
            return True

    # DeepInfra verified models (unfiltered open weight models)
    if prov == "deepinfra":
        if any(m in clean for m in ("qwen3-vl", "deepseek", "llama-3.3", "magnum", "dolphin")):
            return True

    # OpenRouter verified uncensored models
    if prov == "openrouter":
        if any(orm in clean for orm in OPENROUTER_VERIFIED_NSFW_MODELS):
            return True

    # Check model identifier against known uncensored & NSFW patterns
    if any(pat in clean for pat in NSFW_UNCENSORED_PATTERNS):
        return True

    # If provider returned catalog item with description/tags (e.g. OpenRouter)
    if isinstance(entry, dict):
        desc = str(entry.get("description", "")).lower()
        if any(term in desc for term in ("uncensored", "nsfw", "unfiltered", "no filter", "erotica", "without refusal")):
            return True

    return False


