"""Position grid system for overlay placement."""

from __future__ import annotations

POSITIONS = (
    "top-left",
    "top",
    "top-right",
    "left",
    "center",
    "right",
    "bot-left",
    "bottom",
    "bot-right",
)

POSITION_ALIASES: dict[str, str] = {
    "upper": "top",
    "upper-left": "top-left",
    "upper-right": "top-right",
    "lower": "bottom",
    "lower-left": "bot-left",
    "lower-right": "bot-right",
    "middle": "center",
    "centre": "center",
    "bottom-left": "bot-left",
    "bottom-right": "bot-right",
}


def resolve_position(name: str) -> str:
    """Normalize a position name or alias to a canonical zone name."""
    normalized = name.strip().lower().replace("_", "-")
    if normalized in POSITION_ALIASES:
        return POSITION_ALIASES[normalized]
    if normalized in POSITIONS:
        return normalized
    raise ValueError(f"Unknown position: {name!r}")


def position_to_coords(
    position: str,
    obj_width: int,
    obj_height: int,
    frame_width: int,
    frame_height: int,
) -> tuple[int, int]:
    """Convert a named position + object size to top-left (x, y) pixel coordinates."""
    zone = resolve_position(position)
    col = {"top-left": 0, "top": 1, "top-right": 2, "left": 0, "center": 1, "right": 2,
           "bot-left": 0, "bottom": 1, "bot-right": 2}[zone]
    row = {"top-left": 0, "top": 0, "top-right": 0, "left": 1, "center": 1, "right": 1,
           "bot-left": 2, "bottom": 2, "bot-right": 2}[zone]

    zone_w = frame_width // 3
    zone_h = frame_height // 3
    zone_x = col * zone_w
    zone_y = row * zone_h

    x = zone_x + (zone_w - obj_width) // 2
    y = zone_y + (zone_h - obj_height) // 2

    x = max(0, min(x, frame_width - obj_width))
    y = max(0, min(y, frame_height - obj_height))
    return x, y
