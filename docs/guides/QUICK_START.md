# Quick Start

Step-by-step guide to install WebcamDruid, run it for the first time, and verify output in OBS.

## Prerequisites

- Windows 10/11
- Python 3.10+
- NVIDIA GPU with 12 GB VRAM (RTX 3060 or better)
- Webcam and microphone
- [OBS Studio](https://obsproject.com/) installed

## 1. Clone and install

```bash
git clone <repo-url> WebcamDruid
cd WebcamDruid
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Installation may take several minutes (PyTorch, diffusers, etc.).

## 2. First run (model download)

```bash
python main.py
```

On first launch with `generator.auto_download: true` (default), Stable Diffusion and Whisper models download from Hugging Face. Progress is shown in the console. This can take 10–20 minutes depending on connection speed.

You should see log lines indicating:

- Webcam opened (index 0 by default)
- Virtual camera started
- Voice listener ready (PTT key: F5)

Leave the app running for the next steps.

## 3. Verify in OBS

1. Open OBS Studio.
2. In your scene, click **+** → **Video Capture Device**.
3. Name it (e.g. "WebcamDruid") and click OK.
4. In **Device**, select the WebcamDruid / pyvirtualcam virtual camera.
5. Click OK — you should see your live webcam feed in the preview.

**Important:** Do not add a separate webcam source for the same physical camera. WebcamDruid already captures it.

Detailed OBS settings: [OBS_SETUP.md](OBS_SETUP.md).

## 4. First voice command

1. Return to WebcamDruid (keep it running).
2. Hold **F5** (default push-to-talk).
3. While holding, say clearly: *"summon a cat center"*.
4. Release F5.
5. Watch OBS preview — a cat should appear near the center, then fade out after ~5 seconds.

First generation may take 5–15 seconds while models warm up.

## 5. Run automated tests (optional)

No hardware required:

```bash
pytest tests/e2e_test.py -v
```

This uses synthetic video and audio fixtures per ADR 0007.

## Troubleshooting

| Problem | Check |
|---------|-------|
| Black screen in OBS | WebcamDruid running? Correct virtual cam device selected? |
| "Webcam failed to open" | Close other apps using the camera; try `compositor.webcam_index: 1` |
| No response to voice | Microphone permissions; hold F5 while speaking; check `voice.push_to_talk_key` |
| CUDA out of memory | Switch to `generator.model: sd15` in `config.yaml` |
| Slow first summon | Normal — models load on first inference |

## Next steps

- Tune settings in `config.yaml`
- Try different styles: change `generator.default_style` or use presets in `presets/`
- Add custom styles: [ADDING_STYLES.md](ADDING_STYLES.md)
- Read domain docs: [../contexts/](../contexts/)
