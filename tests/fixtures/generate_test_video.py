"""Generate a synthetic 5-second 720p test video for E2E tests."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

OUTPUT = Path(__file__).parent / "test_video.mp4"
WIDTH = 1280
HEIGHT = 720
FPS = 30
DURATION_SECONDS = 5


def generate() -> Path:
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(OUTPUT), fourcc, FPS, (WIDTH, HEIGHT))

    total_frames = FPS * DURATION_SECONDS
    center = (WIDTH // 2, HEIGHT // 2)
    radius = 80

    for _ in range(total_frames):
        frame = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
        frame[:, :] = (255, 128, 0)  # BGR solid blue
        cv2.circle(frame, center, radius, (255, 255, 255), -1)
        writer.write(frame)

    writer.release()
    print(f"Wrote {OUTPUT} ({total_frames} frames)")
    return OUTPUT


if __name__ == "__main__":
    generate()
