"""Virtual camera output via pyvirtualcam, with window-display fallback."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

import cv2
import numpy as np

logger = logging.getLogger(__name__)

WINDOW_TITLE = "WebcamDruid Output"


class VirtualCamera:
    """Wraps pyvirtualcam with a test-mode buffer and window-display fallback."""

    def __init__(
        self,
        width: int = 1280,
        height: int = 720,
        fps: float = 30.0,
        test_mode: bool = False,
        backend: str | None = None,
        fallback_window: bool = True,
    ) -> None:
        self.width = width
        self.height = height
        self.fps = fps
        self.test_mode = test_mode
        self.backend = backend
        self.fallback_window = fallback_window

        self._cam: Any = None
        self._use_window = False
        self._active = False
        self._lock = threading.Lock()
        self._frame_buffer: list[np.ndarray] = []
        self._last_frame: np.ndarray | None = None
        self._frames_sent = 0
        self._start_time: float | None = None

    @property
    def is_active(self) -> bool:
        return self._active

    @property
    def frames_sent(self) -> int:
        return self._frames_sent

    @property
    def last_frame(self) -> np.ndarray | None:
        return self._last_frame

    def get_frames(self) -> list[np.ndarray]:
        with self._lock:
            return list(self._frame_buffer)

    def clear_buffer(self) -> None:
        with self._lock:
            self._frame_buffer.clear()

    def _open(self) -> None:
        if self._active:
            return
        if self.test_mode:
            self._active = True
            self._start_time = time.monotonic()
            logger.debug("VirtualCamera running in test mode (buffer only)")
            return

        # Try pyvirtualcam first
        try:
            import pyvirtualcam

            kwargs: dict[str, Any] = {
                "width": self.width,
                "height": self.height,
                "fps": self.fps,
            }
            if self.backend:
                kwargs["backend"] = self.backend

            self._cam = pyvirtualcam.Camera(**kwargs)
            self._active = True
            self._start_time = time.monotonic()
            logger.info(
                "Virtual camera started: %sx%s @ %sfps (device: %s)",
                self.width, self.height, self.fps, self._cam.device,
            )
            return
        except (ImportError, RuntimeError) as exc:
            if not self.fallback_window:
                raise
            logger.warning(
                "pyvirtualcam failed (%s). Falling back to window display. "
                "Use OBS 'Window Capture' on the '%s' window.",
                exc, WINDOW_TITLE,
            )

        # Fallback: OpenCV window display (capture with OBS Window Capture)
        self._use_window = True
        self._active = True
        self._start_time = time.monotonic()
        cv2.namedWindow(WINDOW_TITLE, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(WINDOW_TITLE, self.width, self.height)
        logger.info(
            "Window display started: %sx%s @ %sfps. "
            "In OBS: add 'Window Capture' -> select '%s'",
            self.width, self.height, self.fps, WINDOW_TITLE,
        )

    def _close(self) -> None:
        if not self._active:
            return
        if self._cam is not None:
            self._cam.close()
            self._cam = None
        if self._use_window:
            cv2.destroyWindow(WINDOW_TITLE)
            self._use_window = False
        self._active = False

    def send_frame(self, frame: np.ndarray) -> None:
        """Send a BGR frame to the virtual camera, window, or test buffer."""
        if frame.shape[0] != self.height or frame.shape[1] != self.width:
            frame = cv2.resize(frame, (self.width, self.height))

        if frame.shape[2] == 4:
            frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)

        bgr = frame.astype(np.uint8, copy=False)

        with self._lock:
            self._last_frame = bgr.copy()
            self._frame_buffer.append(bgr.copy())
            self._frames_sent += 1

        if self.test_mode:
            return

        if self._use_window:
            cv2.imshow(WINDOW_TITLE, bgr)
            cv2.waitKey(1)
            return

        if self._cam is not None:
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            self._cam.send(rgb)
            self._cam.sleep_until_next_frame()

    def __enter__(self) -> VirtualCamera:
        self._open()
        return self

    def __exit__(self, *args: Any) -> None:
        self._close()

    def close(self) -> None:
        self._close()

    def open(self) -> None:
        self._open()
