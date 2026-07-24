# Voice Pipeline

## Purpose

Capture microphone audio, detect wake words and push-to-talk, transcribe speech to text, and produce raw transcriptions for the command parser. This domain ends at text output — it has no knowledge of images, positions, or generation.

## Key Concepts

| Term | Definition |
|------|------------|
| **Mic capture** | Continuous audio stream from the system default or configured input device |
| **Wake word** | Lightweight keyword spotting via `openwakeword`; triggers STT on the following utterance |
| **Push-to-talk (PTT)** | Hotkey-gated capture via `pynput`; primary input mode (ADR 0005) |
| **STT** | Speech-to-text via `faster-whisper` (CTranslate2-optimized Whisper, GPU) |
| **Transcription** | Plain-text string passed to `src/parser/command_parser.py` |
| **Synthetic audio** | Test mode: WAV file injected instead of live mic (ADR 0007) |

## Architecture

```
Microphone (or synthetic WAV)
    ├── Voice Thread (daemon)
    │   ├── openwakeword → on trigger → buffer audio → faster-whisper
    │   └── pynput PTT → while held → buffer audio → faster-whisper
    └── transcriber.py → text callback → parser
```

**Modules:**

- `src/voice/listener.py` — mic capture, wake word loop, PTT key listener, audio buffering
- `src/voice/transcriber.py` — Whisper model wrapper, GPU inference, language config

**Config (`config.yaml` → `voice`):**

- `wake_word`, `wake_word_confidence`
- `push_to_talk_key` (default `f5`)
- `whisper_model` (`tiny` / `base` / `small` / `medium`)
- `language`

**Testing overrides (`testing.use_synthetic_audio`, `testing.synthetic_audio_path`):**

- `inject_audio(path)` feeds a file through the same transcription path

## Invariants

1. Voice runs on a **dedicated daemon thread** — never blocks the compositor main loop.
2. Voice produces **text only** — no structured commands, no image references.
3. PTT takes precedence when both PTT and wake word could fire; document behavior if both are active.
4. Whisper model stays loaded in VRAM between transcriptions (no per-request load/unload).
5. Wake word confidence must be configurable to reduce false positives from stream audio.
6. Transcription errors surface to the parser/compositor as failed commands (error indicator), not silent drops.

## Related ADRs

- [ADR 0005: Push-to-Talk Primary, Wake Word Secondary](../adr/0005-push-to-talk-primary-wake-word-secondary.md)
- [ADR 0007: Test-First with Synthetic Inputs](../adr/0007-test-first-with-synthetic-inputs.md)
