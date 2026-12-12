import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from FiL_Design_ImageMind.common import lora_presets, release_gate
from FiL_Design_ImageMind.common.storage import CacheManager


def test_cache_total_lru_replacement_and_clear():
    cache = CacheManager(max_size_mb=10 / 1024**2)
    for k in "ab":
        assert cache.set(k, k, 5)
    assert cache.get("a") == "a"
    assert cache.set("c", "c", 2)
    assert cache.get("b") is None
    assert cache.set("a", "new", 8)
    assert not cache.set("a", "large", 11)
    assert cache.stats() == {"items": 2, "size_bytes": 10}
    assert cache.get("a") == "new"
    cache.clear()
    assert cache.stats()["size_bytes"] == 0
    cache.set("expired", "value", 8, ttl=-1)
    assert cache.get("expired") is None
    assert cache.stats()["size_bytes"] == 0


def test_schema_error_is_visible(monkeypatch, caplog):
    class BrokenNode:
        @staticmethod
        def define_schema():
            raise ValueError("invalid input")

    monkeypatch.delenv("FIL_RELEASE_ALL", raising=False)
    monkeypatch.delenv("FIL_STRICT_SCHEMAS", raising=False)
    assert release_gate.filter_release_nodes([BrokenNode]) == []
    assert "BrokenNode" in caplog.text
    monkeypatch.setenv("FIL_STRICT_SCHEMAS", "1")
    with pytest.raises(ValueError, match="invalid input"):
        release_gate.filter_release_nodes([BrokenNode])


@pytest.fixture
def preset_file(tmp_path, monkeypatch):
    file = tmp_path / "presets.json"
    monkeypatch.setattr(lora_presets, "PRESET_FILE", file)
    return file


@pytest.mark.parametrize("bad", [b"{", b"[]", b"{}", b'{"presets":[null]}'])
def test_bad_presets_survive_save_and_delete(preset_file, bad):
    preset_file.write_bytes(bad)
    for value in ([], None):
        with pytest.raises(ValueError):
            lora_presets.presets("test", value)
        assert preset_file.read_bytes() == bad


def test_simultaneous_updates_and_backup(preset_file):
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda i: lora_presets.presets(str(i), []), range(8)))
    before = lora_presets.presets()
    assert len(before) == 8
    assert len(lora_presets.presets("3")) == 7
    assert json.loads(preset_file.with_suffix(".json.bak").read_bytes())["presets"] == before


def test_replace_failure_preserves_original(preset_file, monkeypatch):
    lora_presets.presets("A", [])
    old = preset_file.read_bytes()
    replace = lora_presets.os.replace

    def fail(src, dest):
        if dest == preset_file:
            raise OSError("no space")
        replace(src, dest)

    monkeypatch.setattr(lora_presets.os, "replace", fail)
    with pytest.raises(OSError):
        lora_presets.presets("B", [])
    assert preset_file.read_bytes() == old
    assert len(list(preset_file.parent.iterdir())) == 2



def test_fallback_does_not_shadow_primary(monkeypatch):
    from unittest.mock import Mock
    from FiL_Design_ImageMind.common import models
    from FiL_Design_ImageMind.common.storage import PromptCache

    client = models.ModelClient()
    client._cache = PromptCache()
    monkeypatch.setattr(models, "get_api_key", lambda provider: "stub")
    monkeypatch.setattr(models, "get_provider_base_url", lambda provider: "https://example.invalid")
    calls = []

    def post(url, **kwargs):
        name = kwargs["json"]["model"]
        calls.append(name)
        if len(calls) == 1:
            raise RuntimeError("404 not found")
        response = Mock(status_code=200)
        response.json.return_value = {"choices": [{"message": {"content": name}}]}
        return response

    monkeypatch.setattr(client.http_client, "post", post)
    kwargs = dict(provider="groq", model="primary", seed=1, rate_limit_ms=0)
    assert client.generate(**kwargs) == "primary-preview"
    assert client.generate(**kwargs) == "primary"
    assert client.generate(**kwargs) == "primary"
    assert calls == ["primary", "primary-preview", "primary"]


def test_strided_image_digest_compatible_with_stored_scene():
    import hashlib
    import numpy as np
    import torch
    from FiL_Design_ImageMind.common.scanner_scene_runtime import _pixel_blocks, image_identity

    pixels = np.arange(2 * 17 * 19 * 3, dtype=np.float32).reshape(2, 17, 19, 3)[:, :, ::2]
    for image in (pixels, torch.from_numpy(pixels)):
        blocks = list(_pixel_blocks(image, limit=128))
        assert max(map(len, blocks)) <= 128
        assert b"".join(blocks) == pixels.tobytes()
        identity = (tuple(image.shape), str(image.dtype), hashlib.sha256(pixels.tobytes()).hexdigest())
        assert image_identity(image) == hashlib.sha256(json.dumps(identity).encode("ascii")).hexdigest()
