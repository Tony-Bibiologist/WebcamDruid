"""Compositor package."""

from src.compositor.engine import CompositorEngine, FrameSource, alpha_composite, create_engine_from_config
from src.compositor.indicators import IndicatorState, StatusIndicator
from src.compositor.objects import FadeState, OverlayObject, compute_fade_opacity
from src.compositor.positions import POSITIONS, resolve_position, position_to_coords

__all__ = [
    "CompositorEngine",
    "FrameSource",
    "FadeState",
    "IndicatorState",
    "OverlayObject",
    "POSITIONS",
    "StatusIndicator",
    "alpha_composite",
    "compute_fade_opacity",
    "create_engine_from_config",
    "position_to_coords",
    "resolve_position",
]
