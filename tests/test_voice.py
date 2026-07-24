"""Unit tests for VoiceListener with mocked audio hardware."""

from __future__ import annotations

import time
import wave
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from src.voice.listener import VoiceListener
from src.voice.transcriber import Transcriber


@pytest.fixture
def wav_file(tmp_path: Path) -> Path:
    path = tmp_path / "command.wav"
    sample_rate = 16000
    duration_seconds = 0.5
    samples = np.zeros(int(sample_rate * duration_seconds), dtype=np.int16)
    samples[1000:3000] = 12000

    with wave.open(str(path), "wb") as wav_out:
        wav_out.setnchannels(1)
        wav_out.setsampwidth(2)
        wav_out.setframerate(sample_rate)
        wav_out.writeframes(samples.tobytes())
    return path


@pytest.fixture
def mock_transcriber() -> MagicMock:
    transcriber = MagicMock(spec=Transcriber)
    transcriber.transcribe.return_value = "summon a cat center"
    return transcriber


def test_inject_audio_triggers_transcription_callback(
    wav_file: Path,
    mock_transcriber: MagicMock,
) -> None:
    transcriptions: list[str] = []
    listening_events: list[str] = []

    listener = VoiceListener(
        config={},
        transcriber=mock_transcriber,
        synthetic_mode=True,
        wake_word_enabled=False,
        push_to_talk_enabled=False,
        on_transcription=lambda text: transcriptions.append(text),
        on_listening_start=lambda: listening_events.append("start"),
        on_listening_stop=lambda: listening_events.append("stop"),
    )
    listener.start()
    listener.inject_audio(str(wav_file))

    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and not transcriptions:
        time.sleep(0.05)
    listener.stop()

    assert transcriptions == ["summon a cat center"]
    assert listening_events == ["start", "stop"]
    mock_transcriber.transcribe.assert_called_once()
    audio_arg, sample_rate = mock_transcriber.transcribe.call_args.args
    assert sample_rate == 16000
    assert isinstance(audio_arg, np.ndarray)
    assert audio_arg.size > 0


def test_synthetic_mode_reads_configured_file(
    wav_file: Path,
    mock_transcriber: MagicMock,
) -> None:
    transcriptions: list[str] = []

    listener = VoiceListener(
        config={
            "testing": {
                "use_synthetic_audio": True,
                "synthetic_audio_path": str(wav_file),
            }
        },
        transcriber=mock_transcriber,
        wake_word_enabled=False,
        push_to_talk_enabled=False,
        on_transcription=lambda text: transcriptions.append(text),
    )
    listener.start()

    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and not transcriptions:
        time.sleep(0.05)
    listener.stop()

    assert transcriptions == ["summon a cat center"]
    mock_transcriber.transcribe.assert_called_once()


def test_push_to_talk_activation(monkeypatch: pytest.MonkeyPatch, mock_transcriber: MagicMock) -> None:
    import sys
    import types

    captured: dict[str, object] = {}

    class FakeListener:
        def __init__(self, on_press, on_release) -> None:
            captured["on_press"] = on_press
            captured["on_release"] = on_release

        def start(self) -> None:
            captured["started"] = True

        def stop(self) -> None:
            captured["stopped"] = True

    fake_keyboard = MagicMock()
    fake_keyboard.Listener = FakeListener
    fake_keyboard.Key = MagicMock()
    fake_keyboard.Key.f5 = "f5"
    fake_keyboard.KeyCode = MagicMock()
    fake_keyboard.KeyCode.from_char = lambda char: char

    for module_name in list(sys.modules):
        if module_name == "pynput" or module_name.startswith("pynput."):
            monkeypatch.delitem(sys.modules, module_name, raising=False)

    pynput_module = types.ModuleType("pynput")
    pynput_module.keyboard = fake_keyboard
    monkeypatch.setitem(sys.modules, "pynput", pynput_module)
    monkeypatch.setitem(sys.modules, "pynput.keyboard", fake_keyboard)

    listener = VoiceListener(
        config={"voice": {"push_to_talk_key": "f5"}},
        transcriber=mock_transcriber,
        synthetic_mode=True,
        wake_word_enabled=False,
        push_to_talk_enabled=True,
    )
    listener._start_push_to_talk_listener()

    on_press = captured["on_press"]
    on_release = captured["on_release"]
    assert callable(on_press)
    assert callable(on_release)

    on_press("f5")
    assert listener._ptt_active is True
    assert listener._is_recording is True

    voice_chunk = np.full(16000, 0.2, dtype=np.float32)
    listener._record_buffer.append(voice_chunk.copy())
    listener._last_voice_at = time.monotonic()

    on_release("f5")
    assert listener._ptt_active is False
    mock_transcriber.transcribe.assert_called_once()


def test_wake_word_activation_requests_recording() -> None:
    listener = VoiceListener(
        config={"voice": {"wake_word": "summon", "wake_word_confidence": 0.5}},
        transcriber=MagicMock(spec=Transcriber),
        synthetic_mode=True,
        wake_word_enabled=True,
        push_to_talk_enabled=False,
    )
    listener._wake_word_model = MagicMock()
    listener._wake_word_model.predict.return_value = {"summon": 0.95}

    chunk = np.full(512, 0.05, dtype=np.float32)
    listener._handle_audio_chunk(chunk)

    assert listener._activation_queue.get_nowait() == "wake-word"
