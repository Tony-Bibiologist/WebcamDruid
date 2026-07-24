# ADR 0004: SD Model Selection and Switchability

WebcamDruid supports both Stable Diffusion 1.5 and SDXL Turbo, selectable in `config.yaml`. SD 1.5 offers lower VRAM use (~4 GB); SDXL Turbo offers faster inference at ~6.5 GB. FLUX and other large models were excluded because they exceed the 12 GB VRAM budget of the target RTX 3060.
