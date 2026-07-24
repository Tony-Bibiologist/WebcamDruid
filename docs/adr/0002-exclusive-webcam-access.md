# ADR 0002: Exclusive Webcam Access

WebcamDruid opens the physical webcam exclusively via OpenCV; OBS and other apps never capture the raw device. OBS only receives the composited feed from the virtual camera. This eliminates Windows webcam-sharing conflicts and guarantees a single owner of capture timing and resolution.
