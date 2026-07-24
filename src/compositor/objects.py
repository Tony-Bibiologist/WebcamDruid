"""Overlay object state and lifecycle helpers."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum

import numpy as np


class FadeState(str, Enum):
    FADE_IN = "fade_in"
    HOLD = "hold"
    FADE_OUT = "fade_out"
    REMOVED = "removed"


@dataclass
class OverlayObject:
    name: str
    image: np.ndarray  # RGBA, shape (H, W, 4)
    position: str
    size: int
    opacity: float = 1.0
    created_at: float = field(default_factory=time.monotonic)
    fade_state: FadeState = FadeState.FADE_IN
    duration: float = 5.0
    persistent: bool = False

    @property
    def width(self) -> int:
        return int(self.image.shape[1])

    @property
    def height(self) -> int:
        return int(self.image.shape[0])


def compute_fade_opacity(
    obj: OverlayObject,
    now: float,
    fade_in_time: float,
    fade_out_time: float,
) -> tuple[float, FadeState]:
    """Return current opacity (0-1) and lifecycle state for an object."""
    elapsed = now - obj.created_at

    if elapsed < fade_in_time:
        opacity = elapsed / fade_in_time if fade_in_time > 0 else 1.0
        return min(max(opacity, 0.0), 1.0), FadeState.FADE_IN

    hold_end = fade_in_time + obj.duration
    if obj.persistent or elapsed < hold_end:
        return 1.0, FadeState.HOLD

    fade_out_end = hold_end + fade_out_time
    if elapsed < fade_out_end:
        fade_progress = (elapsed - hold_end) / fade_out_time if fade_out_time > 0 else 1.0
        opacity = 1.0 - min(max(fade_progress, 0.0), 1.0)
        return opacity, FadeState.FADE_OUT

    return 0.0, FadeState.REMOVED
