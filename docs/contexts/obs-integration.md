# OBS Integration

## Purpose

Expose WebcamDruid's composited feed as a standard virtual webcam for OBS Studio and other capture apps. Manage exclusive physical webcam capture, resolution/FPS matching, and the OBS-side source configuration workflow.

## Key Concepts

| Term | Definition |
|------|------------|
| **Exclusive webcam** | OpenCV opens `webcam_index` directly; no other app reads the raw device |
| **Virtual camera** | Software device created by `pyvirtualcam` visible as "Video Capture Device" |
| **Passthrough** | Base webcam frames forwarded through compositor even with zero active objects |
| **Resolution matching** | Virtual cam width/height should match capture resolution (default 1280×720) |
| **OBS Video Capture Device** | Standard OBS source type pointing at the virtual camera |

## Architecture

```
Physical Webcam (OpenCV, exclusive)
    → Compositor (main thread)
    → pyvirtualcam (src/output/virtual_cam.py)
    → OS virtual camera device
    → OBS "Video Capture Device" source
```

**Modules:**

- `src/output/virtual_cam.py` — pyvirtualcam wrapper, frame send, FPS tracking
- Webcam capture lives in `src/compositor/engine.py` (see compositing context)

**Config (`config.yaml`):**

- `compositor.webcam_index` — which physical camera to open
- `output.virtual_cam_fps`, `output.virtual_cam_width`, `output.virtual_cam_height`

**OBS workflow (summary):**

1. Start WebcamDruid (`python main.py`) — virtual camera registers automatically.
2. In OBS, add **Video Capture Device** (not Display Capture, not Browser Source).
3. Select the WebcamDruid / pyvirtualcam device from the dropdown.
4. Do **not** add a separate webcam source for the same physical camera.

See [guides/OBS_SETUP.md](../guides/OBS_SETUP.md) for detailed steps.

## Invariants

1. OBS **never** captures the physical webcam directly — ADR 0002.
2. Virtual camera uses **pyvirtualcam >= 0.4.0** with bundled Windows device — ADR 0006.
3. Output resolution and FPS in config **must match** what is sent each frame (no dimension mismatch).
4. Virtual camera **must report >= 20 fps** under normal load — golden E2E test criterion.
5. Browser source and NDI were rejected in favor of virtual camera for future compositing features — ADR 0001.

## Related ADRs

- [ADR 0001: Virtual Camera Over Browser Source](../adr/0001-virtual-camera-over-browser-source.md)
- [ADR 0002: Exclusive Webcam Access](../adr/0002-exclusive-webcam-access.md)
- [ADR 0006: pyvirtualcam for Windows Output](../adr/0006-pyvirtualcam-for-windows-output.md)
