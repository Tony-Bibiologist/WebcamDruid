# ADR 0001: Virtual Camera Over Browser Source

We chose a virtual camera output path instead of an OBS browser source or NDI feed. Browser sources are simpler to wire up but cannot support future pixel-level compositing features such as body occlusion and tracking. Virtual camera keeps the full frame pipeline under Python control while OBS treats the result as a standard webcam.
