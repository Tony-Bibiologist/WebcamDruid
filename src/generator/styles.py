"""Style preset loading and prompt construction."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)

PROMPT_TEMPLATE = (
    "{style_prefix}, {object_name}, {style_suffix}, "
    "transparent background, isolated object, no background"
)

DEFAULT_STYLE = "sticker"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PRESETS_DIR = PROJECT_ROOT / "presets"


@dataclass(frozen=True)
class StylePreset:
    name: str
    prompt_prefix: str
    prompt_suffix: str
    negative_prompt: str


class StyleManager:
    """Load YAML style presets and build SD prompts."""

    def __init__(self, presets_dir: Path | str | None = None) -> None:
        self._presets_dir = Path(presets_dir) if presets_dir else DEFAULT_PRESETS_DIR
        self._presets: dict[str, StylePreset] = {}
        self._load_presets()

    def _load_presets(self) -> None:
        self._presets.clear()
        if not self._presets_dir.is_dir():
            logger.warning("Presets directory not found: %s", self._presets_dir)
            return

        for path in sorted(self._presets_dir.glob("*.yaml")):
            with path.open(encoding="utf-8") as handle:
                data = yaml.safe_load(handle) or {}

            name = data.get("name") or path.stem
            preset = StylePreset(
                name=name,
                prompt_prefix=data.get("prompt_prefix", ""),
                prompt_suffix=data.get("prompt_suffix", ""),
                negative_prompt=data.get("negative_prompt", ""),
            )
            self._presets[name] = preset
            logger.debug("Loaded style preset: %s", name)

    @property
    def preset_names(self) -> list[str]:
        return sorted(self._presets.keys())

    def get_preset(self, style_name: str) -> StylePreset:
        if style_name in self._presets:
            return self._presets[style_name]
        logger.warning("Style '%s' not found, falling back to '%s'", style_name, DEFAULT_STYLE)
        if DEFAULT_STYLE in self._presets:
            return self._presets[DEFAULT_STYLE]
        raise KeyError(f"No presets loaded and fallback '{DEFAULT_STYLE}' is missing")

    def get_prompt(self, object_name: str, style_name: str) -> tuple[str, str]:
        preset = self.get_preset(style_name)
        positive = PROMPT_TEMPLATE.format(
            style_prefix=preset.prompt_prefix,
            object_name=object_name,
            style_suffix=preset.prompt_suffix,
        )
        return positive, preset.negative_prompt
