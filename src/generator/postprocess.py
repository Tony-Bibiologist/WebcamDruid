"""Background removal and resize for generated objects."""

from __future__ import annotations

import logging

import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)


class PostProcessor:
    """Remove backgrounds with rembg and resize to semantic target size."""

    def __init__(self) -> None:
        self._session = None
        self._rembg_available = True

    def warmup(self) -> None:
        """Pre-download and load the rembg model so first use is fast."""
        try:
            self._get_session()
            logger.info("rembg model pre-loaded and ready")
        except Exception as exc:
            logger.warning("rembg warmup failed (will skip bg removal): %s", exc)
            self._rembg_available = False

    def _get_session(self):
        if self._session is None:
            from rembg import new_session
            import onnxruntime as ort

            providers = ["CPUExecutionProvider"]
            logger.info("Loading rembg U2-Net session (CPU)")
            self._session = new_session("u2net", providers=providers)
        return self._session

    def remove_background(self, image: Image.Image) -> np.ndarray:
        """Return RGBA numpy array with background removed at source resolution."""
        if not self._rembg_available:
            rgba = image.convert("RGBA")
            return np.asarray(rgba, dtype=np.uint8)

        try:
            from rembg import remove

            session = self._get_session()
            rgba = remove(image.convert("RGB"), session=session)
            if not isinstance(rgba, Image.Image):
                rgba = Image.fromarray(rgba)
            return np.asarray(rgba.convert("RGBA"), dtype=np.uint8)
        except Exception as exc:
            logger.warning("Background removal failed, using raw image: %s", exc)
            rgba = image.convert("RGBA")
            return np.asarray(rgba, dtype=np.uint8)

    def process(self, image: Image.Image, target_size: int) -> np.ndarray:
        """Return RGBA numpy array with longest side equal to target_size."""
        rgba = self.remove_background(image)
        return self.resize_rgba(rgba, target_size)

    @staticmethod
    def resize_rgba(rgba: np.ndarray, target_size: int) -> np.ndarray:
        """Resize an RGBA numpy array so its longest side equals target_size."""
        if rgba.ndim != 3 or rgba.shape[2] != 4:
            raise ValueError("Expected RGBA image array")
        image = Image.fromarray(rgba, mode="RGBA")
        resized = PostProcessor._resize_to_target(image, target_size)
        return np.asarray(resized, dtype=np.uint8)

    @staticmethod
    def _resize_to_target(image: Image.Image, target_size: int) -> Image.Image:
        width, height = image.size
        if width == 0 or height == 0:
            raise ValueError("Image has zero width or height")

        scale = target_size / max(width, height)
        new_width = max(1, int(round(width * scale)))
        new_height = max(1, int(round(height * scale)))
        return image.resize((new_width, new_height), Image.Resampling.LANCZOS)
