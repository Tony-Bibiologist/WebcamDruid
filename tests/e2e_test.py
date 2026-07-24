"""End-to-end integration test for the full WebcamDruid pipeline."""

from __future__ import annotations

import time

import pytest

from main import WebcamDruidApp
from tests.conftest import FIXTURES_DIR, wait_for_object


def _wait_for_virtual_cam(app: WebcamDruidApp, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if app.virtual_cam is not None and app.virtual_cam.is_active:
            return
        time.sleep(0.05)
    raise AssertionError("Virtual camera did not become active")


def test_summon_cat_center(app_instance: WebcamDruidApp) -> None:
    """Full pipeline: voice command -> object appears -> fades out."""
    app_instance.start(
        config_overrides={
            "output.mode": "composite",
            "testing.use_synthetic_webcam": True,
            "testing.synthetic_video_path": str(FIXTURES_DIR / "test_video.mp4"),
            "testing.use_synthetic_audio": True,
            "testing.use_test_mocks": True,
            "testing.mock_transcript": "summon a cat center",
            "testing.mock_object_image_path": str(FIXTURES_DIR / "test_object.png"),
            "testing.mock_object_size": 256,
        }
    )

    _wait_for_virtual_cam(app_instance)
    assert app_instance.virtual_cam is not None
    assert app_instance.virtual_cam.is_active
    assert app_instance.virtual_cam.fps >= 20

    time.sleep(1)
    assert app_instance.voice is not None
    app_instance.voice.inject_audio(str(FIXTURES_DIR / "summon_cat.wav"))

    assert app_instance.compositor is not None
    obj = wait_for_object(app_instance.compositor, name="cat", timeout=15)
    assert obj is not None, "Object 'cat' never appeared"
    assert obj.position == "center"
    assert obj.image.shape[2] == 4
    assert obj.image[:, :, 3].max() > 0

    assert 230 <= max(obj.image.shape[:2]) <= 282

    time.sleep(7)
    assert not app_instance.compositor.has_object("cat")

    app_instance.stop()


@pytest.fixture
def app_instance() -> WebcamDruidApp:
    return WebcamDruidApp(config_path="config.yaml")
