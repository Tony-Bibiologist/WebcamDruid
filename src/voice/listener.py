"""Microphone capture, wake word detection, and push-to-talk."""

from __future__ import annotations

import logging
import queue
import threading
import time
import wave
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from src.voice.transcriber import Transcriber

logger = logging.getLogger(__name__)

DEFAULT_SAMPLE_RATE = 16000
DEFAULT_CHANNELS = 1
DEFAULT_BLOCK_SIZE = 512
DEFAULT_SILENCE_THRESHOLD = 0.01
DEFAULT_SILENCE_DURATION = 0.8
DEFAULT_MIN_RECORDING = 0.3
DEFAULT_MAX_RECORDING = 15.0


def _load_wav(path: str | Path) -> tuple[np.ndarray, int]:
    wav_path = Path(path)
    with wave.open(str(wav_path), "rb") as wav_file:
        sample_rate = wav_file.getframerate()
        channels = wav_file.getnchannels()
        sample_width = wav_file.getsampwidth()
        frames = wav_file.readframes(wav_file.getnframes())

    if sample_width == 2:
        audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    elif sample_width == 4:
        audio = np.frombuffer(frames, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"Unsupported WAV sample width: {sample_width}")

    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1)
    return audio, sample_rate


def _parse_hotkey(key_name: str) -> Any:
    from pynput import keyboard

    normalized = key_name.strip().lower()
    if normalized.startswith("f") and normalized[1:].isdigit():
        function_key = getattr(keyboard.Key, normalized, None)
        if function_key is not None:
            return function_key
    if len(normalized) == 1:
        return keyboard.KeyCode.from_char(normalized)
    named = getattr(keyboard.Key, normalized, None)
    if named is not None:
        return named
    return keyboard.KeyCode.from_char(normalized)


class VoiceListener:
    """Captures audio via mic, wake word, or push-to-talk and transcribes speech."""

    def __init__(
        self,
        config: dict[str, Any] | None = None,
        transcriber: Transcriber | None = None,
        on_transcription: Callable[[str], None] | None = None,
        on_transcription_error: Callable[[], None] | None = None,
        on_listening_start: Callable[[], None] | None = None,
        on_listening_stop: Callable[[], None] | None = None,
        *,
        synthetic_mode: bool | None = None,
        synthetic_audio_path: str | None = None,
        wake_word_enabled: bool = True,
        push_to_talk_enabled: bool = True,
    ) -> None:
        config = config or {}
        voice_cfg = config.get("voice", {})
        testing_cfg = config.get("testing", {})

        self.wake_word = voice_cfg.get("wake_word", "summon")
        self.wake_word_confidence = float(voice_cfg.get("wake_word_confidence", 0.7))
        self.push_to_talk_key = voice_cfg.get("push_to_talk_key", "f5")
        self.language = voice_cfg.get("language", "en")
        self.whisper_model = voice_cfg.get("whisper_model", "base")

        self.synthetic_mode = (
            synthetic_mode
            if synthetic_mode is not None
            else bool(testing_cfg.get("use_synthetic_audio", False))
        )
        self.synthetic_audio_path = synthetic_audio_path or testing_cfg.get(
            "synthetic_audio_path", ""
        )

        self.wake_word_enabled = wake_word_enabled
        self.push_to_talk_enabled = push_to_talk_enabled

        self.on_transcription = on_transcription
        self.on_transcription_error = on_transcription_error
        self.on_listening_start = on_listening_start
        self.on_listening_stop = on_listening_stop

        self.transcriber = transcriber or Transcriber(
            model_size=self.whisper_model,
            language=self.language,
        )

        self.sample_rate = DEFAULT_SAMPLE_RATE
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._inject_queue: queue.Queue[str] = queue.Queue()
        self._activation_queue: queue.Queue[str] = queue.Queue()
        self._recording_lock = threading.Lock()
        self._is_recording = False
        self._recording_source = ""
        self._ptt_active = False
        self._keyboard_listener: Any | None = None
        self._audio_stream: Any | None = None
        self._wake_word_model: Any | None = None
        self._record_buffer: list[np.ndarray] = []
        self._record_started_at = 0.0
        self._last_voice_at = 0.0

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="VoiceListener", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._keyboard_listener is not None:
            self._keyboard_listener.stop()
            self._keyboard_listener = None
        if self._audio_stream is not None:
            try:
                self._audio_stream.stop()
                self._audio_stream.close()
            except Exception:
                logger.exception("Failed to close audio stream")
            self._audio_stream = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def inject_audio(self, file_path: str) -> None:
        """Feed a WAV file through the same transcription path as live mic input."""
        self._inject_queue.put(file_path)

    def _run(self) -> None:
        if self.synthetic_mode and self.synthetic_audio_path:
            try:
                self.inject_audio(self.synthetic_audio_path)
            except Exception:
                logger.exception("Failed to queue synthetic audio")

        if not self.synthetic_mode:
            self._setup_input_devices()

        while not self._stop_event.is_set():
            self._process_injected_audio(timeout=0.05)
            if self.synthetic_mode:
                time.sleep(0.05)
                continue

            self._poll_activation_requests()
            if self._is_recording:
                self._continue_recording()
            time.sleep(0.01)

    def _setup_input_devices(self) -> None:
        if self.push_to_talk_enabled:
            self._start_push_to_talk_listener()
        if self.wake_word_enabled:
            self._start_wake_word_detector()
        if not self.synthetic_mode:
            self._start_microphone_stream()

    def _start_push_to_talk_listener(self) -> None:
        from pynput import keyboard

        hotkey = _parse_hotkey(self.push_to_talk_key)

        def on_press(key: keyboard.Key | keyboard.KeyCode) -> None:
            if key == hotkey and not self._ptt_active:
                self._ptt_active = True
                logger.info("Push-to-talk key pressed (%s)", self.push_to_talk_key)
                self._begin_recording("push-to-talk")

        def on_release(key: keyboard.Key | keyboard.KeyCode) -> None:
            if key == hotkey and self._ptt_active:
                self._ptt_active = False
                logger.info("Push-to-talk key released (%s)", self.push_to_talk_key)
                self._finish_recording()

        self._keyboard_listener = keyboard.Listener(on_press=on_press, on_release=on_release)
        self._keyboard_listener.start()
        logger.info("Push-to-talk listener active (key: %s)", self.push_to_talk_key)

    def _start_wake_word_detector(self) -> None:
        try:
            from openwakeword.model import Model
        except ImportError:
            logger.warning("openwakeword not installed; wake word detection disabled")
            self.wake_word_enabled = False
            return

        try:
            self._wake_word_model = Model(
                wakeword_models=[self.wake_word],
                inference_framework="onnx",
            )
        except (ValueError, FileNotFoundError, OSError, AttributeError) as e:
            logger.warning(
                "Wake word '%s' not available (%s). "
                "Wake word detection disabled. Push-to-talk still works.",
                self.wake_word,
                e,
            )
            self.wake_word_enabled = False
            self._wake_word_model = None

    def _start_microphone_stream(self) -> None:
        try:
            import sounddevice as sd
        except ImportError:
            logger.warning("sounddevice not installed; trying pyaudio")
            self._start_pyaudio_stream()
            return

        def callback(indata: np.ndarray, frames: int, time_info: Any, status: Any) -> None:
            if status:
                logger.debug("sounddevice status: %s", status)
            chunk = indata.copy().reshape(-1)
            self._handle_audio_chunk(chunk)

        self._audio_stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=DEFAULT_CHANNELS,
            blocksize=DEFAULT_BLOCK_SIZE,
            dtype="float32",
            callback=callback,
        )
        try:
            self._audio_stream.start()
            logger.info("Microphone capture started via sounddevice (16 kHz mono)")
        except Exception as exc:
            logger.warning("Failed to start sounddevice microphone: %s", exc)
            try:
                self._audio_stream.close()
            except Exception:
                pass
            self._audio_stream = None

    def _start_pyaudio_stream(self) -> None:
        try:
            import pyaudio
        except ImportError:
            logger.warning("Neither sounddevice nor pyaudio installed; mic capture disabled")
            return

        pa = pyaudio.PyAudio()
        stream = pa.open(
            format=pyaudio.paFloat32,
            channels=DEFAULT_CHANNELS,
            rate=self.sample_rate,
            input=True,
            frames_per_buffer=DEFAULT_BLOCK_SIZE,
            stream_callback=self._pyaudio_callback,
        )
        self._audio_stream = stream
        stream.start_stream()
        logger.info("Microphone capture started via pyaudio (16 kHz mono)")

    def _pyaudio_callback(self, in_data: bytes, frame_count: int, time_info: Any, status: Any) -> tuple[None, int]:
        import pyaudio

        audio = np.frombuffer(in_data, dtype=np.float32)
        self._handle_audio_chunk(audio)
        return None, pyaudio.paContinue

    def _handle_audio_chunk(self, chunk: np.ndarray) -> None:
        if self._is_recording:
            self._record_buffer.append(chunk.copy())
            if self._chunk_has_voice(chunk):
                self._last_voice_at = time.monotonic()
            return

        if not self.wake_word_enabled or self._wake_word_model is None:
            return

        prediction = self._score_wake_word(chunk)
        if prediction >= self.wake_word_confidence:
            self._request_activation("wake-word")

    def _score_wake_word(self, chunk: np.ndarray) -> float:
        if self._wake_word_model is None:
            return 0.0
        scores = self._wake_word_model.predict(chunk)
        if isinstance(scores, dict):
            return float(scores.get(self.wake_word, 0.0))
        return float(scores)

    def _request_activation(self, source: str) -> None:
        self._activation_queue.put(source)

    def _poll_activation_requests(self) -> None:
        while True:
            try:
                source = self._activation_queue.get_nowait()
            except queue.Empty:
                break
            self._begin_recording(source)

    def _begin_recording(self, source: str) -> None:
        with self._recording_lock:
            if self._is_recording:
                return
            self._is_recording = True
            self._recording_source = source
            self._record_buffer = []
            self._record_started_at = time.monotonic()
            self._last_voice_at = self._record_started_at
            logger.debug("Recording started (%s)", source)
            if source == "push-to-talk":
                logger.info("Listening for voice command (push-to-talk)...")
            self._emit_listening_start()

    def _continue_recording(self) -> None:
        now = time.monotonic()
        elapsed = now - self._record_started_at

        if elapsed >= DEFAULT_MAX_RECORDING:
            self._finish_recording()
            return

        if self._recording_source == "push-to-talk":
            return

        silence_for = now - self._last_voice_at
        if elapsed >= DEFAULT_MIN_RECORDING and silence_for >= DEFAULT_SILENCE_DURATION:
            self._finish_recording()

    def _finish_recording(self) -> None:
        with self._recording_lock:
            if not self._is_recording:
                return
            self._is_recording = False
            chunks = list(self._record_buffer)
            self._record_buffer = []

        if chunks:
            audio = np.concatenate(chunks)
            duration_sec = len(audio) / self.sample_rate
            if duration_sec < 0.5:
                logger.info("Recording too short (%.1fs) -- hold F8 longer while speaking", duration_sec)
                print(f"  >> [TOO SHORT] Only {duration_sec:.1f}s recorded. Hold the key longer while speaking!")
                self._emit_listening_stop()
                return
            threading.Thread(
                target=self._transcribe_and_emit,
                args=(audio, self.sample_rate),
                name="Transcriber",
                daemon=True,
            ).start()
        else:
            self._emit_listening_stop()

    def _process_injected_audio(self, timeout: float) -> None:
        try:
            file_path = self._inject_queue.get(timeout=timeout)
        except queue.Empty:
            return
        self._transcribe_file(file_path)

    def _transcribe_file(self, file_path: str) -> None:
        path = Path(file_path)
        if not path.exists():
            logger.error("Audio file not found: %s", file_path)
            return

        audio, sample_rate = _load_wav(path)
        self._emit_listening_start()
        self._transcribe_and_emit(audio, sample_rate)

    def _transcribe_and_emit(self, audio: np.ndarray, sample_rate: int) -> None:
        text = ""
        failed = False
        try:
            text = self.transcriber.transcribe(audio, sample_rate)
        except Exception:
            logger.exception("Transcription failed")
            failed = True
        finally:
            self._emit_listening_stop()

        if failed:
            if self.on_transcription_error:
                self.on_transcription_error()
            return

        if not text or not text.strip():
            logger.info("Transcription returned empty -- no speech detected")
            print("  >> [NO SPEECH] Couldn't detect any words. Speak louder or hold the key longer.")
            return

        if text and self.on_transcription:
            logger.info("Voice command transcribed: %s", text)
            self.on_transcription(text)

    def _emit_listening_start(self) -> None:
        if self.on_listening_start:
            self.on_listening_start()

    def _emit_listening_stop(self) -> None:
        if self.on_listening_stop:
            self.on_listening_stop()

    @staticmethod
    def _chunk_has_voice(chunk: np.ndarray, threshold: float = DEFAULT_SILENCE_THRESHOLD) -> bool:
        if chunk.size == 0:
            return False
        rms = float(np.sqrt(np.mean(np.square(chunk))))
        return rms >= threshold
