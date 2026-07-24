# Adding Style Presets

How to create and register custom Stable Diffusion style presets for WebcamDruid.

## What is a style preset?

A style preset is a YAML file in `presets/` that defines prompt fragments applied when generating objects. The generator builds the full prompt as:

```
{style_prefix}, {object_name}, {style_suffix}, transparent background, isolated object, no background
```

Example for object `"dragon"` with the `sticker` preset:

```
clean vector sticker of, dragon, bold outlines, flat colors, white border, transparent background, isolated object, no background
```

## Built-in presets

| File | Character |
|------|-----------|
| `presets/sticker.yaml` | Clean vector sticker, bold outlines |
| `presets/realistic.yaml` | Photorealistic 3D render |
| `presets/cartoon.yaml` | Vibrant cartoon illustration |
| `presets/pixel.yaml` | Pixel art sprite |
| `presets/sketch.yaml` | Pencil sketch (if present) |

## Create a new preset

### 1. Add a YAML file

Create `presets/my-style.yaml`:

```yaml
name: my-style
display_name: My Custom Style
prefix: "watercolor painting of"
suffix: "soft edges, pastel palette, artistic"
```

| Field | Required | Description |
|-------|----------|-------------|
| `name` | Yes | Internal ID — matches filename without `.yaml` |
| `display_name` | No | Human label for web UI |
| `prefix` | Yes | Inserted before object name in prompt |
| `suffix` | Yes | Inserted after object name in prompt |

### 2. Use the preset

**Config (default for all summons):**

```yaml
generator:
  default_style: my-style
```

**Runtime:** Change via FastAPI web UI when `control.web_ui_enabled: true`, or edit `config.yaml` and restart.

### 3. Test

```bash
python main.py
```

Hold F5 and say *"summon a butterfly center"*. Verify the visual style matches your prompt fragments.

Clear cache if re-testing the same object name with a new style — cache key is `(object_name, style)`.

## Prompt writing tips

1. **Emphasize isolated objects** — the template already adds "transparent background, isolated object, no background"; avoid prompts that describe full scenes.
2. **Keep prefixes short** — SD performs best with focused descriptors, not paragraph-length prefixes.
3. **Match rembg expectations** — presets that generate busy backgrounds may leave artifacts after background removal; prefer "isolated", "single object", "cutout".
4. **Test multiple objects** — sizing and style interact; test small (bee) and large (castle) objects.

## Registration (code path)

Presets are discovered from `presets/*.yaml` by `src/generator/styles.py`. No code changes are needed if you only add a new YAML file with a valid `name` field. If you rename the loading logic or add validation, read [../contexts/image-generation.md](../contexts/image-generation.md) first.

## Cache behavior

Generated images cache to `cache/{object_name}_{style}.png` (exact naming may vary in implementation). Changing a preset's prefix/suffix does not invalidate existing cache entries — delete relevant files in `cache/` to force regeneration.

## Example: neon glow preset

`presets/neon.yaml`:

```yaml
name: neon
display_name: Neon Glow
prefix: "glowing neon sign style"
suffix: "dark background glow, vivid colors, cyberpunk aesthetic"
```

Set `generator.default_style: neon` and summon *"summon a coffee cup bottom-right"*.

## Related docs

- [../contexts/image-generation.md](../contexts/image-generation.md) — generation domain SSOT
- [QUICK_START.md](QUICK_START.md) — first run
- [../adr/0004-sd-model-selection-and-switchability.md](../adr/0004-sd-model-selection-and-switchability.md) — SD model choice
