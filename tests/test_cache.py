"""Tests for object image cache."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from src.generator.cache import ObjectCache, _cache_key


def _make_rgba(color: tuple[int, int, int, int] = (255, 0, 0, 128)) -> np.ndarray:
    img = np.zeros((64, 64, 4), dtype=np.uint8)
    img[:, :] = color
    return img


class TestObjectCache:
    def test_cache_miss_returns_none(self, tmp_path: Path) -> None:
        cache = ObjectCache(cache_dir=tmp_path, max_items=10)
        assert cache.get("dragon", "sticker") is None
        assert not cache.has("dragon", "sticker")

    def test_cache_hit_returns_stored_image(self, tmp_path: Path) -> None:
        cache = ObjectCache(cache_dir=tmp_path, max_items=10)
        rgba = _make_rgba((10, 20, 30, 200))
        cache.put("cat", "sticker", rgba)

        assert cache.has("cat", "sticker")
        loaded = cache.get("cat", "sticker")
        assert loaded is not None
        assert loaded.shape == rgba.shape
        assert np.array_equal(loaded, rgba)

    def test_cache_persists_png_on_disk(self, tmp_path: Path) -> None:
        cache = ObjectCache(cache_dir=tmp_path, max_items=10)
        cache.put("butterfly", "cartoon", _make_rgba())

        key = _cache_key("butterfly", "cartoon")
        png_path = tmp_path / f"{key}.png"
        assert png_path.exists()
        assert png_path.stat().st_size > 0

        reloaded = ObjectCache(cache_dir=tmp_path, max_items=10)
        assert reloaded.has("butterfly", "cartoon")
        assert reloaded.get("butterfly", "cartoon") is not None

    def test_lru_eviction_removes_oldest(self, tmp_path: Path) -> None:
        cache = ObjectCache(cache_dir=tmp_path, max_items=2)
        cache.put("first", "sticker", _make_rgba((1, 0, 0, 255)))
        cache.put("second", "sticker", _make_rgba((2, 0, 0, 255)))
        cache.put("third", "sticker", _make_rgba((3, 0, 0, 255)))

        assert not cache.has("first", "sticker")
        assert cache.has("second", "sticker")
        assert cache.has("third", "sticker")
        assert cache.size == 2

    def test_lru_access_refreshes_entry(self, tmp_path: Path) -> None:
        cache = ObjectCache(cache_dir=tmp_path, max_items=2)
        cache.put("keep", "sticker", _make_rgba((1, 0, 0, 255)))
        cache.put("evict", "sticker", _make_rgba((2, 0, 0, 255)))

        assert cache.get("keep", "sticker") is not None

        cache.put("new", "sticker", _make_rgba((3, 0, 0, 255)))

        assert cache.has("keep", "sticker")
        assert not cache.has("evict", "sticker")
        assert cache.has("new", "sticker")

    def test_disabled_cache_is_noop(self, tmp_path: Path) -> None:
        cache = ObjectCache(cache_dir=tmp_path, enabled=False)
        cache.put("cat", "sticker", _make_rgba())
        assert cache.get("cat", "sticker") is None
        assert list(tmp_path.glob("*.png")) == []

    def test_clear_removes_all_entries(self, tmp_path: Path) -> None:
        cache = ObjectCache(cache_dir=tmp_path, max_items=10)
        cache.put("a", "sticker", _make_rgba())
        cache.put("b", "realistic", _make_rgba())
        cache.clear()
        assert cache.size == 0
        assert list(tmp_path.glob("*.png")) == []

    def test_different_styles_are_separate_keys(self, tmp_path: Path) -> None:
        cache = ObjectCache(cache_dir=tmp_path, max_items=10)
        cache.put("cat", "sticker", _make_rgba((1, 0, 0, 255)))
        cache.put("cat", "realistic", _make_rgba((2, 0, 0, 255)))

        sticker = cache.get("cat", "sticker")
        realistic = cache.get("cat", "realistic")
        assert sticker is not None and realistic is not None
        assert not np.array_equal(sticker, realistic)
