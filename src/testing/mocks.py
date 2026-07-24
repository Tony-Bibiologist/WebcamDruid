"""Mock implementations for E2E tests (no GPU / heavy models)."""

from __future__ import annotations

import logging
import queue
import threading
from concurrent.futures import Future
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)


class MockTranscriber:
    """Returns a fixed transcript regardless of audio input."""

    def __init__(self, text: str = "summon a cat center") -> None:
        self.text = text

    def transcribe(self, audio_array: np.ndarray, sample_rate: int) -> str:
        del audio_array, sample_rate
        return self.text


class MockSizeClassifier:
    """Returns a fixed pixel size for every object."""

    def __init__(self, size: int = 256) -> None:
        self.size = size

    def classify(self, object_name: str) -> int:
        del object_name
        return self.size


class MockImageGenerator:
    """Loads a fixture PNG instead of running Stable Diffusion."""

    def __init__(self, image_path: str | Path) -> None:
        self.image_path = Path(image_path)
        self._queue: queue.Queue[tuple[str, str, int, Future] | None] = queue.Queue()
        self._worker = threading.Thread(
            target=self._worker_loop, name="MockImageGenerator", daemon=True
        )
        self._worker.start()

    def submit(self, object_name: str, style: str, size: int) -> Future[Image.Image]:
        future: Future[Image.Image] = Future()
        self._queue.put((object_name, style, size, future))
        return future

    def shutdown(self) -> None:
        self._queue.put(None)
        self._worker.join(timeout=5.0)

    def _worker_loop(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                break
            _object_name, _style, _size, future = item
            try:
                if not self.image_path.exists():
                    raise FileNotFoundError(f"Mock image not found: {self.image_path}")
                image = Image.open(self.image_path).convert("RGBA")
                future.set_result(image)
            except Exception as exc:
                logger.exception("Mock generation failed")
                future.set_exception(exc)
            finally:
                self._queue.task_done()


class MockPostProcessor:
    """Resize fixture images without rembg."""

    def remove_background(self, image: Image.Image) -> np.ndarray:
        rgba = image.convert("RGBA")
        return np.asarray(rgba, dtype=np.uint8)

    def process(self, image: Image.Image, target_size: int) -> np.ndarray:
        rgba = self.remove_background(image)
        return self.resize_rgba(rgba, target_size)

    @staticmethod
    def resize_rgba(rgba: np.ndarray, target_size: int) -> np.ndarray:
        """Resize an RGBA numpy array to target_size."""
        h, w = rgba.shape[:2]
        scale = target_size / max(h, w)
        new_w = max(1, int(round(w * scale)))
        new_h = max(1, int(round(h * scale)))
        return cv2.resize(rgba, (new_w, new_h), interpolation=cv2.INTER_AREA)

    @staticmethod
    def process_numpy(image: np.ndarray, target_size: int) -> np.ndarray:
        """Resize an RGBA numpy array to target_size."""
        return MockPostProcessor.resize_rgba(image, target_size)
