"""Whisper speech-to-text wrapper."""

from __future__ import annotations

import logging
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)

VALID_MODEL_SIZES = frozenset({"tiny", "base", "small", "medium"})

COMMAND_PROMPT_HINT = (
    "summon a dragon top-left. put a castle center. "
    "place a cat bottom-right. create a tree top. "
    "spawn a knight left. remove dragon. clear all. "
    "summon a big horse center and keep it."
)


class Transcriber:
    """GPU-accelerated transcription via faster-whisper."""

    def __init__(
        self,
        model_size: str = "base",
        language: str = "en",
        device: str = "cuda",
        compute_type: str = "float16",
    ) -> None:
        if model_size not in VALID_MODEL_SIZES:
            raise ValueError(
                f"Invalid whisper model size {model_size!r}; "
                f"expected one of {sorted(VALID_MODEL_SIZES)}"
            )
        self.model_size = model_size
        self.language = language
        self.device = device
        self.compute_type = compute_type
        self._model: Any | None = None

    def _load_model(self) -> Any:
        if self._model is None:
            from faster_whisper import WhisperModel

            logger.info(
                "Loading faster-whisper model %s on %s",
                self.model_size,
                self.device,
            )
            self._model = WhisperModel(
                self.model_size,
                device=self.device,
                compute_type=self.compute_type,
            )
        return self._model

    def warmup(self) -> None:
        """Pre-load the model so first transcription is fast."""
        self._load_model()
        logger.info("Whisper model pre-loaded and ready")

    def transcribe(self, audio_array: np.ndarray, sample_rate: int) -> str:
        """Transcribe mono audio and return raw text."""
        model = self._load_model()
        audio = self._prepare_audio(audio_array, sample_rate)
        segments, _info = model.transcribe(
            audio,
            language=self.language,
            initial_prompt=COMMAND_PROMPT_HINT,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 300},
        )
        text = " ".join(segment.text.strip() for segment in segments).strip()
        return text

    @staticmethod
    def _prepare_audio(audio_array: np.ndarray, sample_rate: int) -> np.ndarray:
        audio = np.asarray(audio_array, dtype=np.float32)
        if audio.ndim > 1:
            audio = audio.mean(axis=1)

        if audio.dtype != np.float32:
            audio = audio.astype(np.float32)

        if audio.size == 0:
            return audio

        peak = np.max(np.abs(audio))
        if peak > 1.0:
            audio = audio / peak
        elif audio.dtype == np.int16 or peak > 128:
            audio = audio / 32768.0

        if sample_rate != 16000:
            try:
                import scipy.signal

                samples = int(len(audio) * 16000 / sample_rate)
                audio = scipy.signal.resample(audio, samples).astype(np.float32)
            except ImportError:
                logger.warning(
                    "scipy not available; faster-whisper expects 16 kHz audio"
                )

        return audio
