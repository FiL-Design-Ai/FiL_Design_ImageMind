from __future__ import annotations

import hashlib
import json
import sys
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class CacheEntry:
    key: str
    value: Any
    size_bytes: int
    created_at: float = field(default_factory=time.time)
    expires_at: float = 0.0
    access_count: int = 0
    last_accessed: float = field(default_factory=time.time)

    def is_expired(self) -> bool:
        return time.time() > self.expires_at if self.expires_at > 0 else False

    def touch(self) -> None:
        self.last_accessed = time.time()
        self.access_count += 1


class CacheManager:
    def __init__(self, name: str = "default", max_size_mb: float = 50.0, max_items: int = 500, default_ttl: int = 3600) -> None:
        self.name = name
        self.max_size_bytes = int(max_size_mb * 1024 * 1024)
        self.max_items = max_items
        self.default_ttl = default_ttl
        self._cache: OrderedDict[str, CacheEntry] = OrderedDict()
        self._lock = threading.RLock()
        self._size_bytes = 0

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            if key not in self._cache:
                return default
            entry = self._cache[key]
            if entry.is_expired():
                self._size_bytes -= self._cache.pop(key).size_bytes
                return default
            entry.touch()
            self._cache.move_to_end(key)
            return entry.value

    def set(self, key: str, value: Any, size_bytes: Optional[int] = None, ttl: Optional[int] = None) -> bool:
        with self._lock:
            size = sys.getsizeof(value) if size_bytes is None else size_bytes
            if not 0 <= size <= self.max_size_bytes or self.max_items <= 0:
                return False
            if key in self._cache:
                self._size_bytes -= self._cache.pop(key).size_bytes
            while len(self._cache) >= self.max_items or self._size_bytes + size > self.max_size_bytes:
                _, evicted = self._cache.popitem(last=False)
                self._size_bytes -= evicted.size_bytes
            now = time.time()
            self._cache[key] = CacheEntry(key, value, size, now, now + (ttl or self.default_ttl))
            self._size_bytes += size
            return True

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()
            self._size_bytes = 0

    def stats(self) -> dict:
        with self._lock:
            return {"items": len(self._cache), "size_bytes": self._size_bytes}


class PromptCache:
    def __init__(self) -> None:
        self._manager = CacheManager("prompt_cache", max_size_mb=50.0, max_items=500, default_ttl=3600)

    def _make_key(self, provider: str, model: str, system: str, user: str, image_hash: str = "", seed: int = -1, temperature: float = 0.0, *, max_tokens: int | None = 0, response_format: str = "text") -> str:
        data = {
            "p": provider, "m": model, "s": system, "u": user, "i": image_hash, "seed": seed,
            "t": temperature, "max_tokens": max_tokens or 0, "response_format": response_format,
        }
        return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()

    def get(self, provider: str, model: str, system: str, user: str, image_hash: str = "", seed: int = -1, temperature: float = 0.0, *, max_tokens: int | None = 0, response_format: str = "text") -> Optional[str]:
        key = self._make_key(provider, model, system, user, image_hash, seed, temperature,
                             max_tokens=max_tokens, response_format=response_format)
        return self._manager.get(key)

    def set(self, provider: str, model: str, system: str, user: str, response: str, image_hash: str = "", seed: int = -1, temperature: float = 0.0, *, max_tokens: int | None = 0, response_format: str = "text") -> None:
        if response:
            key = self._make_key(provider, model, system, user, image_hash, seed, temperature,
                                 max_tokens=max_tokens, response_format=response_format)
            self._manager.set(key, response, len(response.encode()))

    def clear(self) -> None:
        self._manager.clear()


_global_prompt_cache: Optional[PromptCache] = None


def get_prompt_cache() -> PromptCache:
    global _global_prompt_cache
    if _global_prompt_cache is None:
        _global_prompt_cache = PromptCache()
    return _global_prompt_cache
