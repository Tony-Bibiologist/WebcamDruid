"""LRU disk cache for generated transparent object PNGs."""

from __future__ import annotations

import hashlib
import logging
import re
import threading
from collections import OrderedDict
from pathlib import Path

import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CACHE_DIR = PROJECT_ROOT / "cache"


def _cache_key(object_name: str, style: str) -> str:
    normalized = f"{object_name.strip().lower()}|{style.strip().lower()}"
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]
    safe_name = re.sub(r"[^\w\-]+", "_", object_name.strip().lower())[:48]
    safe_style = re.sub(r"[^\w\-]+", "_", style.strip().lower())[:24]
    return f"{safe_name}_{safe_style}_{digest}"


class ObjectCache:
    """LRU cache storing post-processed RGBA PNGs keyed by (object_name, style)."""

    def __init__(
        self,
        cache_dir: Path | str | None = None,
        max_items: int = 100,
        enabled: bool = True,
    ) -> None:
        self.cache_dir = Path(cache_dir) if cache_dir else DEFAULT_CACHE_DIR
        self.max_items = max(1, max_items)
        self.enabled = enabled
        self._lock = threading.Lock()
        self._order: OrderedDict[str, None] = OrderedDict()
        self._load_index()

    def _load_index(self) -> None:
        if not self.cache_dir.is_dir():
            return
        entries = sorted(
            self.cache_dir.glob("*.png"),
            key=lambda path: path.stat().st_mtime,
        )
        for path in entries:
            self._order[path.stem] = None
        while len(self._order) > self.max_items:
            oldest = next(iter(self._order))
            self._delete_file(oldest)
            del self._order[oldest]

    def _path_for_key(self, key: str) -> Path:
        return self.cache_dir / f"{key}.png"

    def _delete_file(self, key: str) -> None:
        path = self._path_for_key(key)
        if path.exists():
            path.unlink(missing_ok=True)

    def has(self, object_name: str, style: str) -> bool:
        if not self.enabled:
            return False
        key = _cache_key(object_name, style)
        with self._lock:
            return key in self._order and self._path_for_key(key).exists()

    def get(self, object_name: str, style: str) -> np.ndarray | None:
        """Return cached RGBA numpy array or None on miss."""
        if not self.enabled:
            return None

        key = _cache_key(object_name, style)
        path = self._path_for_key(key)

        with self._lock:
            if not path.exists():
                if key in self._order:
                    del self._order[key]
                return None

            try:
                image = Image.open(path).convert("RGBA")
                rgba = np.asarray(image, dtype=np.uint8)
            except Exception:
                logger.exception("Failed to read cache entry %s", path)
                self._delete_file(key)
                self._order.pop(key, None)
                return None

            if key in self._order:
                self._order.move_to_end(key)
            else:
                self._order[key] = None

        logger.info("Cache hit for '%s' (style=%s)", object_name, style)
        return rgba

    def put(self, object_name: str, style: str, rgba: np.ndarray) -> None:
        """Store an RGBA numpy array as a transparent PNG."""
        if not self.enabled:
            return

        if rgba.ndim != 3 or rgba.shape[2] != 4:
            raise ValueError("Cache expects RGBA image arrays")

        key = _cache_key(object_name, style)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        path = self._path_for_key(key)

        with self._lock:
            try:
                Image.fromarray(rgba, mode="RGBA").save(path, format="PNG")
            except Exception:
                logger.exception("Failed to write cache entry %s", path)
                return

            self._order[key] = None
            self._order.move_to_end(key)

            while len(self._order) > self.max_items:
                oldest = next(iter(self._order))
                if oldest != key:
                    self._delete_file(oldest)
                    del self._order[oldest]
                else:
                    break

        logger.info("Cached '%s' (style=%s)", object_name, style)

    def clear(self) -> None:
        with self._lock:
            for key in list(self._order):
                self._delete_file(key)
            self._order.clear()

    @property
    def size(self) -> int:
        with self._lock:
            return len(self._order)
