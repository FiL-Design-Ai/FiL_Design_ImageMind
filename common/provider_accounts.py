import json
import logging
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from .config import COMFY_LOCAL_PROVIDER, LOCAL_PROVIDERS, PROVIDERS, get_config

from .brand import BRAND

logger = logging.getLogger(f"{BRAND}.ProviderAccounts")

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
AUTH_JSON_PATH = DATA_DIR / "auth.json"


def _load_auth_json() -> Dict[str, Any]:
    if not AUTH_JSON_PATH.exists():
        return {}
    try:
        with open(AUTH_JSON_PATH, "r", encoding="utf-8") as f:
            return json.load(f) or {}
    except Exception as e:
        logger.warning("Failed to load auth.json: %s", e)
        return {}


def _save_auth_json(data: Dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(AUTH_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


ENV_VAR_BY_PROVIDER = {
    "openai": "OPENAI_API_KEY", "google": "GOOGLE_API_KEY", "groq": "GROQ_API_KEY",
    "openrouter": "OPENROUTER_API_KEY", "cloudflare": "CLOUDFLARE_API_TOKEN",
    "huggingface": "HF_TOKEN", "deepinfra": "DEEPINFRA_API_KEY",
}


def get_api_key(provider: str) -> Optional[str]:
    key, _ = get_api_key_with_source(provider)
    return key


def get_api_key_with_source(provider: str) -> tuple[Optional[str], str]:
    """The key plus where it came from: ``file``, ``env``, ``config`` or ``none``.

    A key can arrive from three places, and the settings panel used to say only
    "configured" — leaving no way to tell a key saved here from one the shell
    happens to export, which is exactly the confusion when the wrong account
    answers.
    """
    config_inst = get_config()
    auth = _load_auth_json()
    provider_data = auth.get(provider, {})
    api_section = provider_data.get("api", {})
    key = api_section.get("key") or provider_data.get("key")
    if key:
        return key, "file"

    env_key = ENV_VAR_BY_PROVIDER.get(provider)
    if env_key:
        import os
        from_env = os.environ.get(env_key)
        if from_env:
            return from_env, "env"
        from_config = config_inst.get(env_key)
        if from_config:
            return from_config, "config"

    return None, "none"


def mask_api_key(key: Optional[str]) -> str:
    """A key rendered for display: enough to recognise, not enough to reuse.

    Keeps the provider prefix (``sk-``, ``gsk_``, …) and the last four
    characters, the convention every key-issuing dashboard uses. Anything too
    short to mask safely is shown as dots only.
    """
    if not key:
        return ""
    # Below this, 3 + 4 visible characters would be most of the key. Real
    # provider keys run 30-100+; anything this short is a placeholder anyway.
    if len(key) < 20:
        return "•" * 8
    return f"{key[:3]}…{key[-4:]}"


def set_api_key(provider: str, key: str) -> None:
    auth = _load_auth_json()
    if provider not in auth:
        auth[provider] = {}
    if "api" not in auth[provider]:
        auth[provider]["api"] = {}
    auth[provider]["api"]["key"] = key
    _save_auth_json(auth)


def delete_api_key(provider: str) -> None:
    auth = _load_auth_json()
    if provider in auth:
        if "api" in auth[provider]:
            auth[provider]["api"].pop("key", None)
        auth[provider].pop("key", None)
        _save_auth_json(auth)


def validate_base_url(provider: str, raw_url: str) -> str:
    """Return a normalised ``base_url`` or raise ``ValueError``.

    The stored ``base_url`` is where the provider's API key is later sent, so an
    unvalidated value turns this setting into a key-exfiltration and SSRF sink.
    Local providers legitimately point at loopback/LAN and carry no key, so only
    remote (key-bearing) providers are held to https + non-private hosts.
    """
    import ipaddress
    from urllib.parse import urlparse

    clean = raw_url.strip().rstrip("/")
    if not clean:
        return ""

    parsed = urlparse(clean)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("base_url must start with http:// or https://")
    if not parsed.hostname:
        raise ValueError("base_url has no host")

    if provider in LOCAL_PROVIDERS:
        return clean

    if parsed.scheme != "https":
        raise ValueError("base_url must use https for a remote provider")

    host = parsed.hostname.lower()
    if host == "localhost" or host.endswith(".localhost"):
        raise ValueError("base_url must not point at localhost for a remote provider")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return clean  # a hostname, not a literal IP
    if address.is_private or address.is_loopback or address.is_link_local or address.is_reserved:
        raise ValueError("base_url must not point at a private address for a remote provider")
    return clean


def save_provider_credentials(
    provider: str,
    *,
    key: Optional[str] = None,
    account_id: Optional[str] = None,
    base_url: Optional[str] = None,
) -> None:
    if provider not in PROVIDERS:
        raise ValueError("unknown provider")
    auth = _load_auth_json()
    record = auth.setdefault(provider, {})
    api = record.setdefault("api", {})
    if key is not None and key.strip():
        api["key"] = key.strip()
    if account_id is not None:
        clean_account = account_id.strip()
        if clean_account:
            api["account_id"] = clean_account
        else:
            api.pop("account_id", None)
    if base_url is not None:
        clean_url = validate_base_url(provider, base_url)
        if clean_url:
            api["base_url"] = clean_url
        else:
            api.pop("base_url", None)
    _save_auth_json(auth)


def delete_provider_credentials(provider: str) -> None:
    if provider not in PROVIDERS:
        raise ValueError("unknown provider")
    auth = _load_auth_json()
    if provider in auth:
        auth[provider].pop("api", None)
        if not auth[provider]:
            auth.pop(provider, None)
        _save_auth_json(auth)


def get_provider_base_url(provider: str) -> str:
    record = _load_auth_json().get(provider, {}).get("api", {})
    custom_url = str(record.get("base_url", "")).strip().rstrip("/")
    if custom_url:
        return custom_url
    if provider == "cloudflare":
        account_id = str(record.get("account_id", "")).strip()
        if not account_id:
            account_id = str(get_config().get("CLOUDFLARE_ACCOUNT_ID", "")).strip()
        if account_id:
            return f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1"
        return ""
    return get_config().get_server_url(provider)


def get_safe_provider_accounts() -> Dict[str, Dict[str, Any]]:
    stored = _load_auth_json()
    result: Dict[str, Dict[str, Any]] = {}
    for provider, definition in PROVIDERS.items():
        if provider == COMFY_LOCAL_PROVIDER:
            continue
        api = stored.get(provider, {}).get("api", {})
        local = provider in LOCAL_PROVIDERS
        key, source = get_api_key_with_source(provider)
        result[provider] = {
            "display_name": definition.display_name,
            "local": local,
            "configured": local or bool(key),
            # The masked key and its origin, so the panel can show *which* key is
            # in play rather than just that one exists.
            "key_hint": mask_api_key(key),
            "key_source": source,
            "env_var": ENV_VAR_BY_PROVIDER.get(provider, ""),
            "account_id": str(api.get("account_id", "")) if provider == "cloudflare" else "",
            "base_url": get_provider_base_url(provider) if local else str(api.get("base_url", "")),
            # `base_url` above is the *effective* endpoint, which for a local
            # provider is never empty — it falls back to the default localhost
            # URL. Only this one says whether the user actually saved anything,
            # which is what "is there something to delete" has to go by.
            "stored_base_url": str(api.get("base_url", "")),
        }
    return result


def read_auth() -> Dict[str, Any]:
    """Return the local provider account document."""
    return _load_auth_json()


def write_auth(data: Dict[str, Any]) -> None:
    """Persist a validated provider account document."""
    if not isinstance(data, dict):
        raise TypeError("provider account data must be a dictionary")
    _save_auth_json(data)


def get_provider_account_info(provider: str) -> Dict[str, Any]:
    auth = _load_auth_json()
    return auth.get(provider, {})


def check_provider_configured(provider: str) -> Tuple[bool, str]:
    if provider in LOCAL_PROVIDERS:
        return True, "configured"
    key = get_api_key(provider)
    if not key:
        return False, "missing_api_key"
    return True, "configured"
