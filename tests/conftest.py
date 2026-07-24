"""Shared pytest fixtures for WebcamDruid tests."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import cv2
import numpy as np
import pytest

from src.compositor.engine import CompositorEngine, FrameSource, alpha_composite
from src.output.virtual_cam import VirtualCamera

FIXTURES_DIR = Path(__file__).parent / "fixtures"
TEST_VIDEO_PATH = FIXTURES_DIR / "test_video.mp4"
TEST_OBJECT_PATH = FIXTURES_DIR / "test_object.png"
SYNTHETIC_AUDIO_PATH = FIXTURES_DIR / "summon_cat.wav"

FRAME_WIDTH = 1280
FRAME_HEIGHT = 720
FPS = 30


def _ensure_fixtures() -> None:
    """Generate fixture files if they don't exist."""
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    gen_video = FIXTURES_DIR / "generate_test_video.py"
    gen_object = FIXTURES_DIR / "generate_test_object.py"
    gen_audio = FIXTURES_DIR / "generate_summon_cat.py"
    if not TEST_VIDEO_PATH.exists() and gen_video.exists():
        subprocess.run([sys.executable, str(gen_video)], check=True)
    if not TEST_OBJECT_PATH.exists() and gen_object.exists():
        subprocess.run([sys.executable, str(gen_object)], check=True)
    if not SYNTHETIC_AUDIO_PATH.exists() and gen_audio.exists():
        subprocess.run([sys.executable, str(gen_audio)], check=True)


@pytest.fixture(scope="session", autouse=True)
def ensure_fixtures() -> None:
    _ensure_fixtures()


@pytest.fixture
def frame_size() -> tuple[int, int]:
    return FRAME_WIDTH, FRAME_HEIGHT


@pytest.fixture
def solid_blue_frame(frame_size: tuple[int, int]) -> np.ndarray:
    width, height = frame_size
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    frame[:, :] = (255, 128, 0)  # BGR blue
    return frame


@pytest.fixture
def test_object_image() -> np.ndarray:
    _ensure_fixtures()
    if TEST_OBJECT_PATH.exists():
        img = cv2.imread(str(TEST_OBJECT_PATH), cv2.IMREAD_UNCHANGED)
        if img is not None:
            return img
    return _make_red_circle_rgba(256)


def _make_red_circle_rgba(size: int) -> np.ndarray:
    img = np.zeros((size, size, 4), dtype=np.uint8)
    center = (size // 2, size // 2)
    radius = size // 3
    cv2.circle(img, center, radius, (0, 0, 255, 255), -1)
    return img


@pytest.fixture
def mock_virtual_cam() -> Iterator[VirtualCamera]:
    cam = VirtualCamera(
        width=FRAME_WIDTH,
        height=FRAME_HEIGHT,
        fps=FPS,
        test_mode=True,
    )
    cam.open()
    yield cam
    cam.close()


@pytest.fixture
def frame_generator(solid_blue_frame: np.ndarray) -> Callable[[], np.ndarray | None]:
    """Returns the same synthetic frame on every call."""
    def _gen() -> np.ndarray:
        return solid_blue_frame.copy()
    return _gen


@pytest.fixture
def mock_webcam(frame_generator: Callable[[], np.ndarray | None]) -> FrameSource:
    return FrameSource(frame_generator=frame_generator, width=FRAME_WIDTH, height=FRAME_HEIGHT)


@pytest.fixture
def mock_webcam_from_video() -> FrameSource:
    _ensure_fixtures()
    if not TEST_VIDEO_PATH.exists():
        pytest.skip("test_video.mp4 not generated")
    return FrameSource(video_path=str(TEST_VIDEO_PATH), width=FRAME_WIDTH, height=FRAME_HEIGHT)


@pytest.fixture
def compositor_engine(
    mock_virtual_cam: VirtualCamera,
    mock_webcam: FrameSource,
) -> CompositorEngine:
    return CompositorEngine(
        virtual_cam=mock_virtual_cam,
        frame_source=mock_webcam,
        fps=FPS,
        fade_in_time=0.5,
        fade_out_time=1.0,
        default_fade_duration=5.0,
        show_status_indicator=False,
    )


class MockAudioInput:
    """Simulates microphone input from a WAV file for E2E tests."""

    def __init__(self) -> None:
        self._queue: list[str] = []
        self._injected: list[str] = []

    def inject_audio(self, path: str) -> None:
        self._injected.append(path)

    def pending_files(self) -> list[str]:
        return list(self._injected)


@pytest.fixture
def mock_audio_input() -> MockAudioInput:
    return MockAudioInput()


@pytest.fixture
def synthetic_webcam(mock_webcam_from_video: FrameSource) -> FrameSource:
    return mock_webcam_from_video


@pytest.fixture
def synthetic_audio(mock_audio_input: MockAudioInput) -> MockAudioInput:
    return mock_audio_input


def wait_for_object(
    compositor: CompositorEngine,
    name: str,
    timeout: float = 15.0,
) -> object | None:
    """Poll compositor until named object appears or timeout."""
    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        obj = compositor.get_object(name)
        if obj is not None:
            return obj
        time.sleep(0.1)
    return None


def pixel_at_region_mean(frame: np.ndarray, x: int, y: int, w: int, h: int) -> np.ndarray:
    """Return mean BGR of a rectangular region."""
    region = frame[y : y + h, x : x + w]
    return region.mean(axis=(0, 1))
