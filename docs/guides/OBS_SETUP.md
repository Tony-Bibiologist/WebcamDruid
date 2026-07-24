# OBS Setup

How to configure OBS Studio to use WebcamDruid's virtual camera output.

## Overview

WebcamDruid captures your physical webcam, composites AI objects on top, and outputs the result as a virtual camera. OBS reads only the virtual camera — never the raw webcam (see [ADR 0002](../adr/0002-exclusive-webcam-access.md)).

```
Physical webcam → WebcamDruid → Virtual camera → OBS
```

## Before you start

1. Install [OBS Studio](https://obsproject.com/).
2. Start WebcamDruid: `python main.py`
3. Confirm the console shows virtual camera active.

## Add the source

1. Open OBS and select or create a **Scene**.
2. In the **Sources** panel, click **+**.
3. Choose **Video Capture Device**.
4. Enter a name (e.g. `WebcamDruid Overlay`) → **OK**.
5. In the properties dialog:
   - **Device:** Select the WebcamDruid or pyvirtualcam virtual camera (exact name varies by OS/driver).
   - **Resolution/FPS type:** Prefer **Device default** or match `config.yaml` output settings (default 1280×720 @ 30 fps).
6. Click **OK**.

You should see your webcam feed immediately (passthrough with no objects until you summon something).

## Recommended settings

### Video Capture Device properties

| Setting | Recommendation |
|---------|----------------|
| Device | WebcamDruid virtual camera |
| Deactivate when not showing | Off (keeps feed alive) |
| Buffering | Off or default |

### OBS video settings (Settings → Video)

Match WebcamDruid's output when possible:

- **Base (Canvas) Resolution:** 1280×720 or your stream resolution
- **Output (Scaled) Resolution:** Same or downscaled for stream
- **FPS:** 30 (match `output.virtual_cam_fps`)

Mismatch causes letterboxing or scaling in OBS — adjust either OBS or `config.yaml` `output` section.

## What NOT to add

| Source type | Why avoid |
|-------------|-----------|
| Separate **Video Capture Device** for your physical webcam | Conflicts with exclusive access; duplicate feed |
| **Browser Source** for WebcamDruid | Not supported — use virtual camera (ADR 0001) |
| **Window Capture** of WebcamDruid | Unnecessary; virtual cam is the intended path |

## Verify the pipeline

1. With WebcamDruid running and OBS preview visible, hold **F5** and say *"summon a cat center"*.
2. Within ~15 seconds, a cat overlay should appear in the OBS preview.
3. After ~5 seconds hold + fade, the cat disappears.

If passthrough works but overlays do not, the issue is in WebcamDruid (voice/generation), not OBS wiring.

## Multi-scene setups

You can reuse the same Video Capture Device source across scenes. Only one WebcamDruid instance should run at a time.

## Streaming checklist

- [ ] WebcamDruid started **before** going live
- [ ] OBS source points to virtual camera, not physical webcam
- [ ] Test PTT command in preview before stream
- [ ] `wake_word_confidence` tuned if using wake word near loud stream audio

## Related docs

- [QUICK_START.md](QUICK_START.md) — install and first run
- [../contexts/obs-integration.md](../contexts/obs-integration.md) — architecture SSOT
- [../adr/0006-pyvirtualcam-for-windows-output.md](../adr/0006-pyvirtualcam-for-windows-output.md) — pyvirtualcam decision
