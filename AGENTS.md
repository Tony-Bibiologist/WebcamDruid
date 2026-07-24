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

Cross-cutting glossary: `CONTEXT.md`

## Architecture Constraints
- Webcam is exclusively owned by Python (ADR 0002)
- Image generation MUST NOT block the compositor loop (async, separate thread)
- TinyLlama runs on CPU only — never load on GPU (ADR 0003)
- Virtual camera frame rate must stay >= 20fps regardless of generation activity
