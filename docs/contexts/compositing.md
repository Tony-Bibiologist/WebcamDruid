# Compositing

## Purpose

Maintain real-time webcam throughput while blending summoned objects and status indicators onto each frame, managing object lifecycle (fade-in, hold, fade-out, persistence, removal), and handing finished frames to the virtual camera output.

## Key Concepts

| Term | Definition |
|------|------------|
| **Compositor loop** | Main-thread loop: capture → blend objects → blend indicators → send frame |
| **Alpha blending** | OpenCV/PIL-based RGBA overlay onto BGR webcam frames |
| **Position grid** | Nine named zones mapped to pixel coordinates via `positions.py` |
| **Object state** | Name, RGBA image, position, alpha multiplier, lifetime, persistent flag |
| **Fade-in / fade-out** | Alpha ramps: default 0.5 s in, 1 s out |
| **Hold duration** | Default 5 s at full opacity before fade-out begins |
| **Persistent object** | Skips auto fade-out until `"remove {name}"` or `"clear all"` |
| **Status indicator** | Bottom-right overlay: listening, processing, error states |
| **Visual error indicator** | Red flash on parse/generation failure; auto-clears after ~2 s |

## Architecture

```
Main Thread (compositor loop, target ~30 fps)
    Webcam frame (OpenCV)
    → For each active object: compute alpha from lifecycle → blend at position
    → indicators.py: blend status icon (always last, on top)
    → virtual_cam.send(frame)
    
Generator Thread → on complete: add/update object in compositor object list
Voice/Parser → on command: enqueue generation or trigger remove/clear
```

**Modules:**

- `src/compositor/engine.py` — main loop, frame capture, blend orchestration
- `src/compositor/objects.py` — object state machine, fade math, lifetime tracking
- `src/compositor/positions.py` — named zone → (x, y) with anchor semantics
- `src/compositor/indicators.py` — mic/spinner/error icons, semi-transparent

**Position grid:**

```
┌───────────┬───────────┬───────────┐
│ top-left  │ top       │ top-right │
├───────────┼───────────┼───────────┤
│ left      │ center    │ right     │
├───────────┼───────────┼───────────┤
│ bot-left  │ bottom    │ bot-right │
└───────────┴───────────┴───────────┘
```

Parser aliases: `upper`→top, `lower`→bottom, `middle`→center.

**Config (`config.yaml` → `compositor`):**

- `webcam_index`, `fps`, `default_fade_duration`, `fade_in_time`, `fade_out_time`, `show_status_indicator`

## Invariants

1. Compositor loop **MUST NOT block** on image generation — objects appear when the generator signals ready.
2. Virtual camera output **MUST stay >= 20 fps** even during active SD inference.
3. All visual output (objects + indicators) is owned by compositor — generator never touches frames.
4. Objects are tracked **by name** for targeted removal.
5. Status indicator is blended **after** all objects (topmost layer).
6. Default lifecycle: 0.5 s fade-in → 5 s hold → 1 s fade-out unless persistent.
7. `"clear all"` removes every object immediately (respect fade-out if specified in implementation).

## Related ADRs

- [ADR 0002: Exclusive Webcam Access](../adr/0002-exclusive-webcam-access.md)
- [ADR 0007: Test-First with Synthetic Inputs](../adr/0007-test-first-with-synthetic-inputs.md)
