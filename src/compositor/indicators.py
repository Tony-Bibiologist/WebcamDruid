"""Status indicator overlay for voice/generation feedback."""

from __future__ import annotations

from enum import Enum

import cv2
import numpy as np


class IndicatorState(str, Enum):
    IDLE = "idle"
    LISTENING = "listening"
    PROCESSING = "processing"
    ERROR = "error"


_STATE_COLORS: dict[IndicatorState, tuple[int, int, int, int]] = {
    IndicatorState.IDLE: (128, 128, 128, 80),
    IndicatorState.LISTENING: (100, 200, 100, 120),
    IndicatorState.PROCESSING: (100, 150, 255, 150),
    IndicatorState.ERROR: (50, 50, 255, 200),
}


class StatusIndicator:
    """Small semi-transparent icon rendered in the bottom-right corner."""

    def __init__(
        self,
        size: int = 32,
        margin: int = 12,
        error_clear_seconds: float = 2.0,
    ) -> None:
        self.size = size
        self.margin = margin
        self.error_clear_seconds = error_clear_seconds
        self._state = IndicatorState.IDLE
        self._error_since: float | None = None
        self._pulse_phase = 0.0

    @property
    def state(self) -> IndicatorState:
        return self._state

    def set_state(self, state: IndicatorState, now: float | None = None) -> None:
        import time

        self._state = state
        if state == IndicatorState.ERROR:
            self._error_since = now if now is not None else time.monotonic()
        else:
            self._error_since = None

    def update(self, now: float, dt: float) -> None:
        """Auto-clear error state after configured duration."""
        if self._state == IndicatorState.ERROR and self._error_since is not None:
            if now - self._error_since >= self.error_clear_seconds:
                self._state = IndicatorState.IDLE
                self._error_since = None
        if self._state == IndicatorState.PROCESSING:
            self._pulse_phase = (self._pulse_phase + dt * 4.0) % (2 * np.pi)

    def render(self, frame_width: int, frame_height: int) -> np.ndarray:
        """Return an RGBA indicator image sized to fit in the bottom-right corner."""
        icon = np.zeros((self.size, self.size, 4), dtype=np.uint8)
        color = _STATE_COLORS[self._state]
        center = (self.size // 2, self.size // 2)
        radius = self.size // 2 - 2

        if self._state == IndicatorState.PROCESSING:
            pulse = 0.7 + 0.3 * np.sin(self._pulse_phase)
            alpha = int(color[3] * pulse)
            cv2.circle(icon, center, radius, (*color[:3], alpha), -1)
        else:
            cv2.circle(icon, center, radius, color, -1)

        if self._state == IndicatorState.LISTENING:
            cv2.circle(icon, center, radius // 3, (255, 255, 255, 180), -1)
        elif self._state == IndicatorState.ERROR:
            cv2.line(
                icon,
                (self.size // 4, self.size // 4),
                (3 * self.size // 4, 3 * self.size // 4),
                (255, 255, 255, 220),
                2,
            )
            cv2.line(
                icon,
                (3 * self.size // 4, self.size // 4),
                (self.size // 4, 3 * self.size // 4),
                (255, 255, 255, 220),
                2,
            )

        return icon

    def position_on_frame(self, frame_width: int, frame_height: int) -> tuple[int, int]:
        x = frame_width - self.size - self.margin
        y = frame_height - self.size - self.margin
        return x, y
