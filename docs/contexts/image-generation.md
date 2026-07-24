# Image Generation

## Purpose

Turn structured summon commands into RGBA PNG objects with transparent backgrounds, sized semantically for compositing. Handles Stable Diffusion inference, background removal, style presets, optional caching, and CPU-based size classification when voice does not specify size.

## Key Concepts

| Term | Definition |
|------|------------|
| **SD pipeline** | `diffusers`-based Stable Diffusion 1.5 or SDXL Turbo inference |
| **Style preset** | YAML prompt prefix/suffix in `presets/*.yaml` (sticker, realistic, cartoon, etc.) |
| **Prompt template** | `"{style_prefix}, {object_name}, {style_suffix}, transparent background, isolated object, no background"` |
| **rembg** | U2-Net background removal producing clean alpha channel |
| **Semantic sizing** | TinyLlama classifies object → tiny/small/medium/large/huge → pixel dimensions |
| **Voice size override** | Keywords like "large" or "tiny" skip the LLM entirely |
| **Generation queue** | Async queue; generator thread pulls jobs without blocking compositor |
| **Object cache** | Disk cache in `cache/` keyed by `(object_name, style)` for instant re-summon |

## Architecture

```
Structured command (from parser)
    → Size classifier (CPU, if size=auto) → pixel dimension
    → Cache lookup (object_name, style) → hit: return PNG
    → Miss: SD pipeline → rembg → resize → store cache → signal compositor
```

**Modules:**

- `src/generator/pipeline.py` — model load, SD 1.5 / SDXL Turbo switch, inference steps, HuggingFace auto-download
- `src/generator/styles.py` — load and apply YAML presets
- `src/generator/postprocess.py` — rembg, resize to semantic pixel size
- `src/parser/size_classifier.py` — TinyLlama via `llama-cpp-python`, `n_gpu_layers=0`

**VRAM budget (RTX 3060 12 GB):**

| Component | ~VRAM |
|-----------|-------|
| SDXL Turbo (float16) | 6.5 GB |
| SD 1.5 (float16) | 4 GB |
| faster-whisper (base) | 0.5 GB |
| rembg (U2-Net) | 0.3 GB |

**Size map (default):** tiny=96, small=160, medium=256, large=384, huge=512 px (longest side).

**Config (`config.yaml`):**

- `generator.model`, `generator.default_style`, `generator.steps_sd15`, `generator.steps_sdxl`, `generator.auto_download`
- `sizing.method`, `sizing.llm_model`, `sizing.size_map`

## Invariants

1. Generation runs on a **dedicated thread** with queue communication — never on the compositor main thread.
2. TinyLlama **MUST run on CPU only** (`n_gpu_layers=0`) — ADR 0003.
3. Generator outputs **RGBA images only** — no position, fade, or compositing logic.
4. Models (SD, rembg) stay **loaded in VRAM** between requests.
5. Cache key is `(object_name, style)`; cache files are transparent PNGs in `cache/`.
6. FLUX and models exceeding 12 GB VRAM are out of scope — ADR 0004.
7. On generation failure, signal compositor to show error indicator; do not crash the app.

## Related ADRs

- [ADR 0003: Semantic Sizing via Tiny LLM](../adr/0003-semantic-sizing-via-tiny-llm.md)
- [ADR 0004: SD Model Selection and Switchability](../adr/0004-sd-model-selection-and-switchability.md)
