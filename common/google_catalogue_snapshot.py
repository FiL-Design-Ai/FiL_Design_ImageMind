"""The last complete Google model catalogue, scoped to the endpoint and account."""

import hashlib
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from .brand import BRAND

logger = logging.getLogger(f"{BRAND}.GoogleCatalogue")
_FIELDS = ("models", "vision_models", "nsfw_models", "verified_models", "audio_models")


def _path() -> Path:
    import folder_paths

    return Path(folder_paths.get_user_directory()) / "__fil_design_imagemind" / "google-models.json"


def _account(base_url: str, api_key: str) -> str:
    return hashlib.sha256(f"{base_url.rstrip('/')}\0{api_key}".encode()).hexdigest()


def save(base_url: str, api_key: str, result: dict) -> None:
    snapshot = {
        "account": _account(base_url, api_key),
        "updated": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "catalogue": {field: result[field] for field in _FIELDS},
    }
    temporary = None
    try:
        path = _path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(snapshot, handle)
        os.replace(temporary, path)
        temporary = None
    except (ImportError, OSError):
        logger.warning("Could not save the Google model catalogue")
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                logger.debug("Could not remove temporary Google catalogue file")


def load(base_url: str, api_key: str) -> tuple[dict, str] | None:
    try:
        snapshot = json.loads(_path().read_text(encoding="utf-8"))
        if not isinstance(snapshot, dict) or snapshot.get("account") != _account(base_url, api_key):
            return None
        catalogue = snapshot["catalogue"]
        updated = datetime.fromisoformat(snapshot["updated"])
        if not isinstance(catalogue, dict) or updated.tzinfo is None:
            return None
        for field in _FIELDS:
            values = catalogue.get(field)
            if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
                return None
        return {field: catalogue[field] for field in _FIELDS}, updated.strftime("%Y-%m-%d %H:%M UTC")
    except (ImportError, KeyError, OSError, TypeError, ValueError):
        return None
