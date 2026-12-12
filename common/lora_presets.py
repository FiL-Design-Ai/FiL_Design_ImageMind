"""Serialized, crash-safe updates for the LoRA Cycler preset collection."""

import json
import os
import tempfile
import threading
from pathlib import Path

PRESET_FILE = Path(__file__).parent / "data" / "lora_cycler_presets.json"
_lock = threading.Lock()


def _replace(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def presets(name: str | None = None, loras: list | None = None) -> list:
    """Without a name read only. With a name, None deletes and a list upserts."""
    with _lock:
        try:
            original = PRESET_FILE.read_bytes()
        except FileNotFoundError:
            original = None
        document = json.loads(original) if original is not None else {"presets": []}
        items = document.get("presets") if isinstance(document, dict) else None
        if not isinstance(items, list) or not all(
            isinstance(item, dict) and isinstance(item.get("name"), str)
            and item["name"].strip() and isinstance(item.get("loras"), list)
            for item in items
        ):
            raise ValueError("Invalid LoRA preset collection")
        if name is None:
            return items
        updated = [item for item in items if item["name"] != name]
        if loras is not None:
            updated.append({"name": name, "loras": loras})
        if updated == items:
            return items
        document["presets"] = updated
        data = json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
        if original is not None:
            _replace(PRESET_FILE.with_suffix(".json.bak"), original)
        _replace(PRESET_FILE, data)
        return updated
