# WebcamDruid

Voice-triggered AI object overlays for live streams. Speak a command, and WebcamDruid generates an image, removes its background, composites it onto your webcam feed, and outputs the result as a virtual camera for OBS Studio.

**Example:** Hold F5 and say *"summon a cat center"* — a cat appears in the middle of your frame, then fades out after a few seconds.

## Requirements

- **Python** 3.10 or newer
- **GPU** NVIDIA RTX 3060 12 GB or better (Stable Diffusion + Whisper)
- **OBS Studio** (or any app that accepts a webcam source)
- **Windows** (primary target; virtual camera via pyvirtualcam)
- Microphone and webcam (not required for automated tests)

## Install

```bash
git clone https://github.com/Tony-Bibiologist/WebcamDruid.git
cd WebcamDruid
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
```

On first run, Stable Diffusion and Whisper models download automatically from Hugging Face when `generator.auto_download` is enabled in config.

## Run

```bash
python main.py
```

1. WebcamDruid captures your webcam and starts the virtual camera.
2. Open OBS → add **Video Capture Device** → select the WebcamDruid virtual camera.
3. Hold **F5** (default push-to-talk) and say a command, e.g. *"summon a dragon top-left"*.
4. Generated objects fade in, hold, then fade out unless you say *"keep it"*.

See [docs/guides/QUICK_START.md](docs/guides/QUICK_START.md) for a full walkthrough and [docs/guides/OBS_SETUP.md](docs/guides/OBS_SETUP.md) for OBS configuration.

## Configure

Edit `config.yaml` in the project root:

| Section | Key settings |
|---------|----------------|
| `voice` | Wake word, PTT hotkey, Whisper model size |
| `generator` | SD 1.5 vs SDXL Turbo, default style, inference steps |
| `compositor` | Webcam index, FPS, fade timings |
| `sizing` | Semantic size method, LLM model, pixel size map |
| `output` | Virtual camera resolution and FPS |
| `control` | Optional FastAPI web UI on port 8765 |

Style presets live in `presets/*.yaml`. See [docs/guides/ADDING_STYLES.md](docs/guides/ADDING_STYLES.md).

## Test

```bash
# E2E (synthetic video + audio, no hardware)
pytest tests/e2e_test.py -v

# Unit tests
pytest tests/ -v --ignore=tests/e2e_test.py
```

## Documentation

- [AGENTS.md](AGENTS.md) — AI agent entry point and domain routing
- [CONTEXT.md](CONTEXT.md) — Cross-cutting glossary
- [docs/README.md](docs/README.md) — Full documentation index
- [docs/adr/INDEX.md](docs/adr/INDEX.md) — Architectural decision records

## Architecture (brief)

```
Microphone → Wake word / PTT → Whisper → Command parser → Generation queue
Webcam → Compositor ← Generated objects (RGBA) + status indicators → Virtual camera → OBS
```

WebcamDruid exclusively owns the physical webcam; OBS only sees the composited virtual camera feed.
