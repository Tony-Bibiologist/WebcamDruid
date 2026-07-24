---
name: WebcamDruid Voice Overlay
overview: Build a Python application that listens for voice commands, generates AI objects (via Stable Diffusion), composites them onto a live webcam feed, and outputs the result as a virtual camera for OBS Studio. Includes an E2E test that must pass before delivery.
todos:
  - id: docs-scaffold
    content: "Establish documentation system: AGENTS.md, CONTEXT.md, README.md, docs/adr/ with INDEX.md and 7 initial ADRs, docs/contexts/ (4 domain docs), docs/guides/, .cursor/rules/WebcamDruid.mdc"
    status: completed
  - id: e2e-test-harness
    content: "Build E2E test infrastructure first: synthetic webcam (video file), simulated voice (audio file), frame assertion helpers. Define the golden test case."
    status: completed
  - id: webcam-passthrough
    content: Build webcam capture + pyvirtualcam output passthrough (prove pipeline). E2E checkpoint - virtual cam outputs frames.
    status: completed
  - id: static-compositing
    content: Implement compositor with static PNG overlay at named positions + semantic sizing via tiny LLM
    status: completed
  - id: image-generation
    content: Set up SD 1.5 / SDXL Turbo pipeline with rembg background removal + auto-download from HuggingFace
    status: completed
  - id: voice-module
    content: Implement voice listener (openwakeword + faster-whisper + push-to-talk via pynput)
    status: completed
  - id: command-parser
    content: Build command parser (extract object, position, duration, size, action from transcript)
    status: completed
  - id: object-lifecycle
    content: Implement fade-in/out (5s default), persistence ('keep it'), removal, visual error indicator
    status: completed
  - id: style-presets
    content: Create style preset system with YAML configs and prompt templates
    status: completed
  - id: e2e-test-pass
    content: "Run full E2E test: simulated 'summon a cat center' -> verify object appears in virtual cam output within 15s -> verify fade-out"
    status: completed
  - id: web-control
    content: Optional FastAPI web UI for runtime configuration
    status: completed
  - id: caching-polish
    content: Add object caching, error handling, logging, and final polish
    status: completed
isProject: false
---

# WebcamDruid: Voice-Triggered Object Overlay for Live Streams

## Architecture

```mermaid
flowchart TB
    subgraph voiceInput [Voice Input]
        Mic[Microphone] --> WakeWord[Wake Word Detector\nopenwakeword]
        Mic --> PTT[Push-to-Talk\npynput]
        WakeWord --> Whisper[faster-whisper\nSTT]
        PTT --> Whisper
    end

    subgraph processing [Command Processing]
        Whisper --> Parser[Command Parser]
        Parser --> SizeLLM[Size Classifier\nTinyLLM on CPU]
        SizeLLM --> GenQueue[Generation Queue]
    end

    subgraph generation [Image Generation]
        GenQueue --> SD[Stable Diffusion\nSD1.5 / SDXL Turbo]
        SD --> RemBG[Background Removal\nrembg]
        RemBG --> ObjectStore[Object Store\nwith alpha + size]
    end

    subgraph compositing [Compositing + Output]
        Webcam[Webcam\nOpenCV exclusive] --> Compositor[Frame Compositor]
        ObjectStore --> Compositor
        ErrorState[Error Indicator] --> Compositor
        Compositor --> VCam[Virtual Camera\npyvirtualcam]
        VCam --> OBS[OBS Studio\nVideo Capture Device]
    end

    subgraph config [Control Layer]
        WebUI[Web Config Panel\nFastAPI] --> StylePresets[Style Presets]
        WebUI --> Settings[Settings]
        StylePresets --> SD
    end
```



## Key Constraints (Round 2 Decisions)

- **Webcam exclusive access**: Python owns the webcam. OBS only sees the virtual camera output. No raw webcam source in OBS.
- **Audio input**: Both push-to-talk (primary, avoids false triggers from stream audio) AND wake word (secondary). Wake word confidence threshold configurable.
- **Object sizing**: Semantic sizing via tiny LLM (CPU inference, ~1 token output), overridable by voice ("summon a large butterfly").
- **Error feedback**: Small visual indicator overlaid on the composited feed (e.g., pulsing icon in corner) when voice isn't understood or generation fails.
- **Model download**: Auto-download from HuggingFace on first run with progress display.

## Threading Model

The app must maintain real-time webcam throughput (~30fps) while generating images asynchronously:

- **Main Thread**: Compositor loop (webcam capture -> blend objects -> virtual camera output)
- **Voice Thread**: Continuous microphone listening (wake word detection + Whisper transcription)
- **Generator Thread**: Image generation queue processor (non-blocking, signals compositor when done)
- **Size Classifier**: Tiny LLM on CPU (1-token inference, negligible latency, no GPU contention)
- **Control Thread**: FastAPI web server for config UI (optional, low priority)

## Project Structure

```
WebcamDruid/
├── AGENTS.md                  # AI agent entry point (routing table, build/test commands)
├── CONTEXT.md                 # Cross-cutting glossary (terms used across all modules)
├── README.md                  # Human quick-start (install, run, OBS setup)
├── main.py                    # Entry point, orchestrates all modules
├── config.yaml                # User configuration
├── requirements.txt
│
├── docs/
│   ├── README.md              # Documentation hub / index
│   ├── adr/
│   │   ├── INDEX.md           # Domain-grouped ADR index with status legend
│   │   ├── 0001-virtual-camera-over-browser-source.md
│   │   ├── 0002-exclusive-webcam-access.md
│   │   ├── 0003-semantic-sizing-via-tiny-llm.md
│   │   ├── 0004-sd-model-selection-and-switchability.md
│   │   ├── 0005-push-to-talk-primary-wake-word-secondary.md
│   │   ├── 0006-pyvirtualcam-for-windows-output.md
│   │   └── 0007-test-first-with-synthetic-inputs.md
│   ├── contexts/              # Domain SSOT — read BEFORE coding in that area
│   │   ├── voice-pipeline.md  # Voice capture -> transcription -> command parsing
│   │   ├── image-generation.md # SD pipeline, styles, caching, sizing logic
│   │   ├── compositing.md     # Frame blending, positions, object lifecycle, indicators
│   │   └── obs-integration.md # Virtual camera output, OBS workflow, exclusive webcam
│   └── guides/
│       ├── QUICK_START.md     # Install deps, first run, verify in OBS
│       ├── OBS_SETUP.md       # Detailed OBS scene/source configuration
│       └── ADDING_STYLES.md   # How to create and register custom style presets
│
├── .cursor/
│   └── rules/
│       └── WebcamDruid.mdc    # Cursor agent rules (architecture constraints, domain routing)
│
├── src/
│   ├── __init__.py
│   ├── voice/
│   │   ├── __init__.py
│   │   ├── listener.py        # Mic capture + wake word + PTT
│   │   └── transcriber.py     # Whisper STT wrapper
│   ├── parser/
│   │   ├── __init__.py
│   │   ├── command_parser.py  # NL command -> structured intent
│   │   └── size_classifier.py # Tiny LLM size inference (CPU)
│   ├── generator/
│   │   ├── __init__.py
│   │   ├── pipeline.py        # SD pipeline manager (SD1.5/SDXL Turbo)
│   │   ├── styles.py          # Style preset templates
│   │   └── postprocess.py     # rembg background removal + resize by semantic size
│   ├── compositor/
│   │   ├── __init__.py
│   │   ├── engine.py          # Frame blending + object placement
│   │   ├── objects.py         # Object state (position, fade, lifetime, size)
│   │   ├── positions.py       # Named position grid -> pixel coords
│   │   └── indicators.py     # Visual error/status indicators
│   ├── output/
│   │   ├── __init__.py
│   │   └── virtual_cam.py     # pyvirtualcam wrapper
│   └── control/
│       ├── __init__.py
│       └── web_ui.py          # Optional FastAPI config panel
├── tests/
│   ├── __init__.py
│   ├── e2e_test.py            # Full end-to-end integration test
│   ├── test_compositor.py     # Unit tests for compositing
│   ├── test_parser.py         # Unit tests for command parsing
│   ├── fixtures/
│   │   ├── test_video.mp4     # 5-second synthetic webcam feed (static scene)
│   │   ├── summon_cat.wav     # Pre-recorded "summon a cat center" audio
│   │   └── test_object.png    # Known-good transparent PNG for compositing tests
│   └── conftest.py            # Shared pytest fixtures (mock webcam, mock mic)
├── presets/
│   ├── sticker.yaml
│   ├── realistic.yaml
│   ├── cartoon.yaml
│   └── pixel.yaml
└── cache/                     # Generated object cache
```

## Key Technical Decisions

### Voice Recognition

- **Wake word**: `openwakeword` (lightweight, runs alongside Whisper, customizable wake words)
- **STT**: `faster-whisper` (CTranslate2-optimized Whisper, ~2-4x faster than original, runs on GPU)
- **Push-to-talk**: `pynput` keyboard listener, configurable hotkey

### Command Parsing

Parse voice transcription into structured commands using keyword extraction:

- **Pattern**: `[action] [a/an] [size?] [object] [position] [duration]`
- **Examples**:
  - "summon a dragon top-left" -> `{action: summon, object: dragon, position: top-left, size: auto, duration: 5s}`
  - "summon a large butterfly center" -> `{action: summon, object: butterfly, position: center, size: large, duration: 5s}`
  - "put a castle in the center and keep it" -> `{action: summon, object: castle, position: center, size: auto, duration: persistent}`
  - "remove dragon" -> `{action: remove, target: dragon}`
  - "clear all" -> `{action: clear}`
- Implementation: regex patterns + keyword dictionaries for action/position/duration extraction
- Size: if not specified in voice, delegates to `size_classifier.py` (tiny LLM)

### Semantic Size Classification

- Uses a quantized tiny LLM (TinyLlama 1.1B Q4, ~600MB) via `llama-cpp-python`
- Runs on **CPU only** (no GPU contention with SD)
- Prompt: `"Classify the real-world size of '{object}'. Answer exactly one word: tiny, small, medium, large, or huge."`
- Maps to pixel sizes: tiny=96px, small=160px, medium=256px, large=384px, huge=512px
- Inference is ~50-100ms (single token output on CPU), negligible latency
- Voice override ("big", "small", "tiny", "huge") skips LLM entirely

### Image Generation (RTX 3060 12GB)

- **SD 1.5**: 512x512, 15-20 steps with LCM-LoRA (~4-6s)
- **SDXL Turbo**: 512x512, 1-4 steps (~3-5s)
- Both use float16 precision, model stays loaded in VRAM
- Prompt template: `"{style_prefix}, {object_name}, {style_suffix}, transparent background, isolated object, no background"`
- Background removal: `rembg` (U2-Net) adds ~1-2s, ensures clean alpha

### Position Grid

Screen divided into 9 named zones:

```
┌───────────┬───────────┬───────────┐
│ top-left  │ top       │ top-right │
├───────────┼───────────┼───────────┤
│ left      │ center    │ right     │
├───────────┼───────────┼───────────┤
│ bot-left  │ bottom    │ bot-right │
└───────────┴───────────┴───────────┘
```

Position aliases (handled in parser): "upper" = top, "lower" = bottom, "middle" = center

### Object Lifecycle

- Default: fade in over 0.5s, hold for 5s, fade out over 1s
- "keep it" / "let it stay" / "scene mode" -> persistent until explicitly removed
- Each object tracked by name for targeted removal ("remove dragon")

### Error/Status Visual Indicator

- Small semi-transparent icon in bottom-right corner of composited feed
- States:
  - **Listening** (wake word active): faint mic icon
  - **Processing** (generating): spinning/pulsing icon
  - **Error** (voice not understood / generation failed): brief red flash icon, auto-clears after 2s
- Implemented in `compositor/indicators.py`, blended last (on top of everything)

### Virtual Camera Output

- `pyvirtualcam` (>= 0.4.0 bundles its own Windows virtual camera device)
- Match webcam resolution and frame rate
- OBS sees it as a standard "Video Capture Device"

### Style Presets (in `presets/*.yaml`)

Each preset defines prompt prefix/suffix:

- **sticker**: "clean vector sticker of, bold outlines, flat colors, white border"
- **realistic**: "photorealistic 3D render of, studio lighting, high detail"
- **cartoon**: "cartoon illustration of, vibrant colors, animated style"
- **pixel**: "pixel art sprite of, 32-bit era, clean pixels"
- **sketch**: "pencil sketch of, hand-drawn, cross-hatching"

### Object Caching

- Cache generated images by `(object_name, style)` key
- Instant re-summon for previously generated objects
- Cache stored in `cache/` directory as transparent PNGs

## Configuration (`config.yaml`)

```yaml
voice:
  wake_word: "summon"
  wake_word_confidence: 0.7   # threshold to avoid false triggers from stream audio
  push_to_talk_key: "f5"
  whisper_model: "base"       # tiny/base/small/medium
  language: "en"

generator:
  model: "sdxl-turbo"         # sd15 / sdxl-turbo
  default_style: "sticker"
  steps_sd15: 15
  steps_sdxl: 4
  auto_download: true         # auto-download models from HuggingFace on first run

compositor:
  webcam_index: 0
  fps: 30
  default_fade_duration: 5.0
  fade_in_time: 0.5
  fade_out_time: 1.0
  show_status_indicator: true

sizing:
  method: "llm"              # llm / fixed / voice-only
  llm_model: "TinyLlama/TinyLlama-1.1B-Chat-v1.0"  # GGUF Q4 quantized
  default_size: 256          # pixels, used when method=fixed
  size_map:
    tiny: 96
    small: 160
    medium: 256
    large: 384
    huge: 512

output:
  virtual_cam_fps: 30
  virtual_cam_width: 1280
  virtual_cam_height: 720

control:
  web_ui_enabled: true
  web_ui_port: 8765

# Testing mode (used by E2E tests)
testing:
  use_synthetic_webcam: false   # if true, reads from video file instead of webcam
  synthetic_video_path: ""
  use_synthetic_audio: false    # if true, reads from audio file instead of mic
  synthetic_audio_path: ""
```

## Dependencies (`requirements.txt`)

```
torch>=2.0
diffusers>=0.25
transformers
accelerate
safetensors
faster-whisper>=1.0
openwakeword>=0.6
rembg>=2.0
opencv-python>=4.8
pyvirtualcam>=0.4
pynput>=1.7
llama-cpp-python>=0.2    # tiny LLM for size classification (CPU)
numpy
Pillow
pyyaml
fastapi
uvicorn
pytest>=7.0
pytest-timeout>=2.0
```

## End-to-End Test Specification

### Golden Test Case: "Summon a Cat Center"

This is the single pass/fail gate for the entire system. The app is not considered working until this test passes.

**Test Setup:**

- Synthetic webcam: 5-second looping video file (720p, solid colored background with a shape for visual reference)
- Synthetic audio: pre-recorded WAV of the phrase "summon a cat center" (recorded once during development)
- Config overrides: `testing.use_synthetic_webcam=true`, `testing.use_synthetic_audio=true`

**Test Sequence:**

1. App starts with synthetic inputs (no hardware required)
2. Virtual camera begins outputting frames (passthrough of synthetic video)
3. At t=1s, the synthetic audio is fed to the voice pipeline
4. Voice module transcribes -> parser extracts `{action: summon, object: cat, position: center}`
5. Generator produces a cat image with transparent background
6. Compositor places it at center position with fade-in
7. After 5s hold, object fades out

**Pass Criteria (all must be true):**

- [ ] Virtual camera outputs frames at >= 20fps continuously (no freezes)
- [ ] Within 15 seconds of audio input, compositor's object list contains an object named "cat" at position "center"
- [ ] The object's image has non-zero alpha channel (transparent background was removed)
- [ ] The object's pixel dimensions match the semantic size classification for "cat" (expected: medium=256px, +/-10%)
- [ ] After `fade_duration + fade_out_time` (6s), the object is removed from the compositor's object list
- [ ] No unhandled exceptions throughout the entire run

**Implementation (`tests/e2e_test.py`):**

```python
def test_summon_cat_center(app_instance, synthetic_webcam, synthetic_audio):
    """Full pipeline: voice command -> object appears -> fades out."""
    app_instance.start(config_overrides={
        "testing.use_synthetic_webcam": True,
        "testing.synthetic_video_path": "tests/fixtures/test_video.mp4",
        "testing.use_synthetic_audio": True,
        "testing.synthetic_audio_path": "tests/fixtures/summon_cat.wav",
    })
    
    # Verify virtual cam is running
    assert app_instance.virtual_cam.is_active
    assert app_instance.virtual_cam.fps >= 20
    
    # Feed the audio command at t=1s
    time.sleep(1)
    app_instance.voice.inject_audio("tests/fixtures/summon_cat.wav")
    
    # Wait for generation (up to 15s timeout)
    obj = wait_for_object(app_instance.compositor, name="cat", timeout=15)
    assert obj is not None, "Object 'cat' never appeared"
    assert obj.position == "center"
    assert obj.image.shape[2] == 4  # RGBA (has alpha)
    assert obj.image[:,:,3].max() > 0  # non-zero alpha
    
    # Check semantic size (cat = medium = ~256px)
    assert 230 <= max(obj.image.shape[:2]) <= 282  # 256 +/- 10%
    
    # Wait for fade-out
    time.sleep(7)  # 5s hold + 1s fade + 1s buffer
    assert not app_instance.compositor.has_object("cat")
    
    app_instance.stop()
```

### Manual Hardware Test (supplementary)

For real-hardware verification after the synthetic test passes:

1. Run `python main.py` (default config, real webcam + mic)
2. Open OBS -> Add "Video Capture Device" -> select WebcamDruid virtual camera
3. Press F5 (push-to-talk) and say "summon a cat center"
4. Visually confirm: cat appears at center of frame, fades out after ~5s
5. Verify OBS preview shows the webcam feed with the cat overlay

## Implementation Order

Build in this order to have a testable system at each stage:

0. **Documentation scaffold** - AGENTS.md, CONTEXT.md, docs/adr/ (7 initial ADRs + INDEX), docs/contexts/ (4 domain docs), .cursor/rules/WebcamDruid.mdc. This establishes the decision record and agent routing before any code is written.
1. **E2E test harness + fixtures** - Build test infrastructure, synthetic inputs, assertion helpers. Write the golden test (it will fail initially).
2. **Webcam + Virtual Camera passthrough** - Prove the pipeline works (synthetic video in -> virtual cam out)
3. **Static object compositing** - Load a test PNG, place it at a position, verify overlay works
4. **Image generation** - SD pipeline + rembg, generate objects from text prompts (auto-download models)
5. **Voice recognition** - Whisper + wake word + push-to-talk, transcribe commands
6. **Command parser + size classifier** - Wire voice to generation, semantic sizing via tiny LLM
7. **Object lifecycle + error indicators** - Fade-in/out, persistence, removal, visual feedback
8. **E2E test must pass** - Run the golden test, iterate until green
9. **Style presets + config** - YAML-driven style system
10. **Web control panel** - Optional FastAPI UI for runtime config
11. **Caching + polish** - Object cache, error handling, logging

## VRAM Budget (RTX 3060 12GB)


| Component               | VRAM Usage  |
| ----------------------- | ----------- |
| SDXL Turbo (float16)    | ~6.5 GB     |
| faster-whisper (base)   | ~0.5 GB     |
| rembg (U2-Net)          | ~0.3 GB     |
| OpenCV/compositor       | ~0.2 GB     |
| TinyLlama Q4 (CPU only) | 0 GB GPU    |
| **Total GPU**           | **~7.5 GB** |


SD 1.5 alternative uses ~4 GB, leaving more headroom. Both fit comfortably in 12GB.
TinyLlama runs exclusively on CPU (~600MB RAM), no GPU contention.

## Documentation System

Adapted from [Verqura's agent-first documentation model](C:\Users\zhaoy\AndroidStudioProjects\Verqura), scaled to WebcamDruid's scope.

### Philosophy (from Verqura's ADR-FORMAT.md)

- An ADR can be a single paragraph. The value is recording *that* a decision was made and *why*.
- Only create an ADR when all three are true: (1) hard to reverse, (2) surprising without context, (3) result of a real trade-off.
- Context docs are the SSOT for a domain — read BEFORE coding in that area.

### ADR Format

```md
# ADR NNNN: {Short title}

{1-3 sentences: context, decision, and why.}
```

Optional sections (only when they add value): Status frontmatter, Considered Options, Consequences, References.

Numbering: sequential from 0001. Filename: `NNNN-kebab-case-slug.md`.

Status values: `proposed | accepted | deprecated | superseded by ADR-NNNN`

### Initial ADRs (capturing decisions from planning sessions)

| ADR | Title | Rationale |
|-----|-------|-----------|
| 0001 | Virtual Camera Over Browser Source | We chose virtual camera for future occlusion/body-tracking despite browser source being simpler, because pixel-level compositing is on the roadmap |
| 0002 | Exclusive Webcam Access | Python exclusively owns webcam; OBS only sees virtual cam output. Eliminates webcam-sharing conflicts on Windows. |
| 0003 | Semantic Sizing via Tiny LLM | Object size inferred by TinyLlama (CPU) rather than fixed size or lookup table. Gives unlimited object vocabulary without manual curation. |
| 0004 | SD Model Selection and Switchability | Support both SD 1.5 and SDXL Turbo, switchable in config. FLUX excluded (exceeds 12GB VRAM). |
| 0005 | Push-to-Talk Primary, Wake Word Secondary | PTT avoids false triggers from stream audio; wake word is opt-in with configurable confidence threshold. |
| 0006 | pyvirtualcam for Windows Output | Uses pyvirtualcam's bundled Windows virtual camera device (>= 0.4.0). No extra driver install needed. |
| 0007 | Test-First with Synthetic Inputs | E2E test uses synthetic video + audio files; no hardware needed. Virtual cam layer mocked in automated tests. |

### ADR INDEX.md Structure

Domain-grouped table (adapted from Verqura):

```md
# ADR Index

## Status Legend
| Status | Meaning |
|--------|---------|
| **accepted** | Active decision — follow this |
| **proposed** | Drafted — not yet validated |
| **superseded** | Replaced by newer ADR |

## Output Pipeline (OBS Integration)
| ADR | Title | Status |
|-----|-------|--------|
| 0001 | Virtual Camera Over Browser Source | accepted |
| 0002 | Exclusive Webcam Access | accepted |
| 0006 | pyvirtualcam for Windows Output | accepted |

## Voice & Commands
| ADR | Title | Status |
|-----|-------|--------|
| 0005 | Push-to-Talk Primary, Wake Word Secondary | accepted |

## Image Generation & Sizing
| ADR | Title | Status |
|-----|-------|--------|
| 0003 | Semantic Sizing via Tiny LLM | accepted |
| 0004 | SD Model Selection and Switchability | accepted |

## Testing & Development
| ADR | Title | Status |
|-----|-------|--------|
| 0007 | Test-First with Synthetic Inputs | accepted |
```

### Context Docs (`docs/contexts/`)

Each context doc is the SSOT for its domain. Structure:

```md
# {Domain Name}

## Purpose
{What this domain handles}

## Key Concepts
{Terms, their definitions, and relationships}

## Architecture
{How this domain's code is organized, key classes/functions}

## Invariants
{Rules that must always hold — use these when reviewing code}

## Related ADRs
{Links to relevant architectural decisions}
```

Four context docs for WebcamDruid:

| Context | Covers | Read before touching |
|---------|--------|---------------------|
| `voice-pipeline.md` | Mic capture, wake word, Whisper, PTT, audio threading | `src/voice/`, `src/parser/` |
| `image-generation.md` | SD pipeline, rembg, styles, size classifier, caching | `src/generator/`, `src/parser/size_classifier.py` |
| `compositing.md` | Frame blending, positions, object lifecycle, fade logic, indicators | `src/compositor/` |
| `obs-integration.md` | Virtual camera output, webcam exclusive capture, OBS workflow | `src/output/`, webcam config |

### AGENTS.md (AI Entry Point)

```md
# WebcamDruid — Agent Instructions

## Build & Test
- Install: `pip install -r requirements.txt`
- Run: `python main.py`
- Test (synthetic, no hardware): `pytest tests/e2e_test.py -v`
- Test (unit): `pytest tests/ -v --ignore=tests/e2e_test.py`

## Required Context Loading

Before making changes, identify which domain and read the context doc FIRST.

| Domain | Context doc | Load when touching |
|--------|-------------|-------------------|
| Voice | `docs/contexts/voice-pipeline.md` | `src/voice/`, `src/parser/` |
| Generation | `docs/contexts/image-generation.md` | `src/generator/`, `src/parser/size_classifier.py` |
| Compositing | `docs/contexts/compositing.md` | `src/compositor/` |
| OBS/Output | `docs/contexts/obs-integration.md` | `src/output/`, `config.yaml` output section |

ADR index: `docs/adr/INDEX.md`

## Architecture Constraints
- Webcam is exclusively owned by Python (ADR 0002)
- Image generation MUST NOT block the compositor loop (async, separate thread)
- TinyLlama runs on CPU only — never load on GPU (ADR 0003)
- Virtual camera frame rate must stay >= 20fps regardless of generation activity
```

### .cursor/rules/WebcamDruid.mdc

```md
---
description: Core architecture rules for WebcamDruid
globs: ["src/**/*.py", "main.py", "tests/**/*.py"]
---

# WebcamDruid Architecture Rules

## Threading
- The compositor loop (main thread) MUST never block on image generation
- Image generation runs in a dedicated thread with queue communication
- Voice listening is a separate daemon thread

## GPU/VRAM
- Only SD pipeline + Whisper + rembg may use GPU
- TinyLlama size classifier MUST use CPU (llama-cpp-python with n_gpu_layers=0)
- Models stay loaded between generations (no load/unload per request)

## Domain boundaries
- Voice module produces text transcriptions only — no awareness of images
- Parser produces structured commands only — no awareness of generation
- Generator produces RGBA images only — no awareness of positioning
- Compositor handles ALL visual output (objects + indicators + virtual cam)

## Before coding
- Read the relevant context doc in `docs/contexts/` before modifying a domain
- Check `docs/adr/INDEX.md` for decisions that constrain the area you're working on
```

### When to Create New ADRs

Follow Verqura's three-part test:
1. Hard to reverse (meaningful cost to change later)
2. Surprising without context (future reader would wonder "why?")
3. Result of a real trade-off (genuine alternatives existed)

Examples of future ADRs that might arise:
- Switching from rembg to a different background removal model
- Adding body tracking (MediaPipe vs alternative)
- Changing from keyword parsing to an LLM-based command interpreter
- Adding a second virtual camera for "clean feed" vs "overlay feed"