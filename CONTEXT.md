# WebcamDruid — Cross-Cutting Glossary

Terms used across multiple modules. Domain-specific detail lives in `docs/contexts/`.

## Compositor

The real-time frame pipeline that captures webcam frames, alpha-blends summoned objects and status indicators, and sends the result to the virtual camera. Runs on the main thread at ~30 fps and must never block on image generation.

## Virtual Camera

A software webcam device exposed to OBS and other apps via `pyvirtualcam`. WebcamDruid composites the webcam feed plus overlays into this device; OBS reads it as a standard "Video Capture Device" (see ADR 0001, ADR 0006).

## Wake Word

A spoken trigger (default: `"summon"`) detected continuously by `openwakeword` on the microphone stream. When confidence exceeds `wake_word_confidence`, the following audio is sent to STT. Secondary to push-to-talk to reduce false triggers from stream audio (ADR 0005).

## Push-to-Talk (PTT)

Primary voice input mode. User holds a configurable hotkey (default F5) while speaking; audio during the hold is transcribed. Avoids accidental commands from game or stream audio.

## Object Lifecycle

How a summoned object appears, persists, and disappears:

- **Fade in** — default 0.5 s alpha ramp on spawn
- **Hold** — default 5 s visible at full opacity
- **Fade out** — default 1 s alpha ramp before removal
- **Persistent** — triggered by phrases like "keep it" or "scene mode"; object stays until explicitly removed
- **Removal** — `"remove {name}"` or `"clear all"` ends lifecycle early

## Style Preset

A YAML-defined prompt template (`presets/*.yaml`) with prefix/suffix strings that steer Stable Diffusion output (e.g. sticker, realistic, cartoon). Selected via config or web UI.

## Semantic Sizing

Inferring display size for an object from its real-world scale. When the user does not specify size in voice, TinyLlama (CPU) classifies the object as tiny/small/medium/large/huge; voice overrides skip the LLM (ADR 0003). Maps to pixel dimensions via `config.yaml` `size_map`.

## Generation Queue

Async queue between command processing and the generator thread. Commands enqueue work; the compositor continues at full frame rate while generation runs in the background.

## Object Store / Cache

In-memory list of active composited objects plus on-disk cache (`cache/`) keyed by `(object_name, style)`. Re-summoning a cached object skips SD inference.

## Position Grid

Nine named zones on the frame: `top-left`, `top`, `top-right`, `left`, `center`, `right`, `bot-left`, `bottom`, `bot-right`. Parser accepts aliases (`upper` → top, `middle` → center, etc.).

## Status Indicator

Small semi-transparent overlay (bottom-right) showing listening, processing, or error state. Blended last, on top of all objects.

## Exclusive Webcam Access

WebcamDruid opens the physical webcam directly via OpenCV. OBS does not capture the raw webcam — only the virtual camera output (ADR 0002).

## Structured Command

Parser output from a transcription, e.g. `{action: summon, object: cat, position: center, size: auto, duration: 5s}`. Voice produces text; parser produces commands; generator and compositor consume commands.

## Synthetic Inputs

Test mode that feeds pre-recorded video and audio files instead of hardware. Enables CI and headless E2E tests (ADR 0007).
