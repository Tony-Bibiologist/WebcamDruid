# WebcamDruid Documentation

Central index for project documentation. Read domain context docs **before** modifying code in that area.

## Getting Started

| Document | Audience | Description |
|----------|----------|-------------|
| [../README.md](../README.md) | Humans | Project overview, install, run |
| [../AGENTS.md](../AGENTS.md) | AI agents | Build commands, domain routing |
| [../CONTEXT.md](../CONTEXT.md) | Everyone | Cross-cutting glossary |
| [guides/QUICK_START.md](guides/QUICK_START.md) | Users | Step-by-step first run |
| [guides/OBS_SETUP.md](guides/OBS_SETUP.md) | Streamers | OBS virtual camera setup |
| [guides/ADDING_STYLES.md](guides/ADDING_STYLES.md) | Contributors | Custom style presets |

## Domain Context (SSOT)

Single source of truth per domain — read before coding:

| Domain | Document | Code paths |
|--------|----------|------------|
| Voice | [contexts/voice-pipeline.md](contexts/voice-pipeline.md) | `src/voice/`, `src/parser/` |
| Generation | [contexts/image-generation.md](contexts/image-generation.md) | `src/generator/`, `src/parser/size_classifier.py` |
| Compositing | [contexts/compositing.md](contexts/compositing.md) | `src/compositor/` |
| OBS / Output | [contexts/obs-integration.md](contexts/obs-integration.md) | `src/output/`, webcam config |

## Architectural Decisions

| Document | Description |
|----------|-------------|
| [adr/INDEX.md](adr/INDEX.md) | Domain-grouped ADR index with status legend |
| [adr/0001-virtual-camera-over-browser-source.md](adr/0001-virtual-camera-over-browser-source.md) | Virtual camera vs browser source |
| [adr/0002-exclusive-webcam-access.md](adr/0002-exclusive-webcam-access.md) | Python owns webcam exclusively |
| [adr/0003-semantic-sizing-via-tiny-llm.md](adr/0003-semantic-sizing-via-tiny-llm.md) | TinyLlama for object sizing |
| [adr/0004-sd-model-selection-and-switchability.md](adr/0004-sd-model-selection-and-switchability.md) | SD 1.5 / SDXL Turbo |
| [adr/0005-push-to-talk-primary-wake-word-secondary.md](adr/0005-push-to-talk-primary-wake-word-secondary.md) | PTT primary, wake word secondary |
| [adr/0006-pyvirtualcam-for-windows-output.md](adr/0006-pyvirtualcam-for-windows-output.md) | pyvirtualcam on Windows |
| [adr/0007-test-first-with-synthetic-inputs.md](adr/0007-test-first-with-synthetic-inputs.md) | E2E with synthetic inputs |

## Cursor Rules

Agent constraints for in-IDE development: [../.cursor/rules/WebcamDruid.mdc](../.cursor/rules/WebcamDruid.mdc)
