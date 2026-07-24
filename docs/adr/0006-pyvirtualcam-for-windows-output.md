# ADR 0006: pyvirtualcam for Windows Output

Virtual camera output uses `pyvirtualcam` (>= 0.4.0), which bundles its own Windows virtual camera device. No separate driver install is required. OBS and other apps see a standard Video Capture Device matching the configured resolution and frame rate.
