"""Generate a 256x256 RGBA test object (red circle on transparent background)."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

OUTPUT = Path(__file__).parent / "test_object.png"
SIZE = 256


def generate() -> Path:
    img = np.zeros((SIZE, SIZE, 4), dtype=np.uint8)
    center = (SIZE // 2, SIZE // 2)
    radius = SIZE // 3
    cv2.circle(img, center, radius, (0, 0, 255, 255), -1)
    cv2.imwrite(str(OUTPUT), img)
    print(f"Wrote {OUTPUT}")
    return OUTPUT


if __name__ == "__main__":
    generate()
