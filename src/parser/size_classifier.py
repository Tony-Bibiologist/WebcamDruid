"""Semantic object size classification via TinyLlama on CPU."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CACHE_DIR = PROJECT_ROOT / "cache" / "models"

CLASSIFICATION_PROMPT = (
    "Classify the real-world size of '{object_name}'. "
    "Answer exactly one word: tiny, small, medium, large, or huge."
)

DEFAULT_SIZE_MAP: dict[str, int] = {
    "tiny": 96,
    "small": 160,
    "medium": 256,
    "large": 384,
    "huge": 512,
}

DEFAULT_FALLBACK_SIZE = 256

# GGUF quantizations for TinyLlama 1.1B Chat
GGUF_REPO = "TheBloke/TinyLlama-1.1B-Chat-v1.0-GGUF"
GGUF_FILENAME = "tinyllama-1.1b-chat-v1.0.Q4_K_M.gguf"

VALID_LABELS = frozenset(DEFAULT_SIZE_MAP.keys())


@dataclass
class SizeClassifierConfig:
    llm_model: str = "TinyLlama/TinyLlama-1.1B-Chat-v1.0"
    size_map: dict[str, int] | None = None
    cache_dir: Path | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SizeClassifierConfig:
        size_map = data.get("size_map")
        return cls(
            llm_model=data.get("llm_model", "TinyLlama/TinyLlama-1.1B-Chat-v1.0"),
            size_map=dict(size_map) if size_map else None,
            cache_dir=Path(data["cache_dir"]) if data.get("cache_dir") else None,
        )


class SizeClassifier:
    """Classify summonable objects into pixel sizes using TinyLlama on CPU."""

    def __init__(
        self,
        config: SizeClassifierConfig | dict[str, Any] | None = None,
        llm: Any | None = None,
    ) -> None:
        if isinstance(config, dict):
            self.config = SizeClassifierConfig.from_dict(config)
        else:
            self.config = config or SizeClassifierConfig()

        self.size_map = dict(self.config.size_map or DEFAULT_SIZE_MAP)
        self._cache_dir = self.config.cache_dir or DEFAULT_CACHE_DIR
        self._llm = llm
        self._llm_loaded = llm is not None

    def classify(self, object_name: str) -> int:
        label = self._classify_label(object_name)
        return self.size_map.get(label, DEFAULT_FALLBACK_SIZE)

    def _classify_label(self, object_name: str) -> str:
        try:
            llm = self._ensure_llm()
            prompt = CLASSIFICATION_PROMPT.format(object_name=object_name)
            response = llm(
                prompt,
                max_tokens=8,
                temperature=0.0,
                stop=["\n"],
            )
            text = response["choices"][0]["text"] if isinstance(response, dict) else str(response)
            label = self._parse_label(text)
            if label:
                return label
        except Exception:
            logger.exception("Size classification failed for '%s'", object_name)

        logger.warning("Falling back to medium size for '%s'", object_name)
        return "medium"

    def _ensure_llm(self):
        if self._llm is not None:
            return self._llm

        from llama_cpp import Llama

        model_path = self._download_model()
        logger.info("Loading TinyLlama for size classification (CPU only)")
        self._llm = Llama(
            model_path=str(model_path),
            n_gpu_layers=0,
            verbose=False,
        )
        self._llm_loaded = True
        return self._llm

    def _download_model(self) -> Path:
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        destination = self._cache_dir / GGUF_FILENAME
        if destination.exists():
            return destination

        logger.info("Downloading TinyLlama GGUF model from HuggingFace")
        from huggingface_hub import hf_hub_download

        downloaded = hf_hub_download(
            repo_id=GGUF_REPO,
            filename=GGUF_FILENAME,
            local_dir=str(self._cache_dir),
        )
        return Path(downloaded)

    @staticmethod
    def _parse_label(text: str) -> str | None:
        normalized = text.strip().lower()
        if normalized in VALID_LABELS:
            return normalized

        match = re.search(r"\b(tiny|small|medium|large|huge)\b", normalized)
        if match:
            return match.group(1)
        return None

    @staticmethod
    def label_to_pixels(label: str, size_map: dict[str, int] | None = None) -> int:
        mapping = size_map or DEFAULT_SIZE_MAP
        return mapping.get(label.strip().lower(), DEFAULT_FALLBACK_SIZE)
