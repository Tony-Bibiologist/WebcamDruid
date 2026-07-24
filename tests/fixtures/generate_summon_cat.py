"""Generate a minimal WAV placeholder for E2E inject_audio (transcript comes from mock)."""

from __future__ import annotations

import struct
import wave
from pathlib import Path

OUTPUT = Path(__file__).parent / "summon_cat.wav"
SAMPLE_RATE = 16000
DURATION_SECONDS = 1.0


def generate() -> Path:
    sample_count = int(SAMPLE_RATE * DURATION_SECONDS)
    silent = struct.pack("<" + "h" * sample_count, *([0] * sample_count))

    with wave.open(str(OUTPUT), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(SAMPLE_RATE)
        wav_file.writeframes(silent)

    print(f"Wrote {OUTPUT}")
    return OUTPUT


if __name__ == "__main__":
    generate()
