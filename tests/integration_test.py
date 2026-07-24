"""Integration tests for overlay mode WebSocket pipeline."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import pytest
import urllib.request

from main import WebcamDruidApp
from tests.conftest import FIXTURES_DIR


def _wait_for_server(port: int, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    url = f"http://127.0.0.1:{port}/status"
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1) as resp:
                if resp.status == 200:
                    return
        except OSError:
            time.sleep(0.1)
    raise AssertionError(f"Server on port {port} did not become ready")


async def _collect_ws_messages(
    port: int,
    *,
    timeout: float = 15.0,
) -> list[dict[str, Any]]:
    try:
        import websockets
    except ImportError:
        pytest.skip("websockets package required for integration tests")

    messages: list[dict[str, Any]] = []
    uri = f"ws://127.0.0.1:{port}/ws"
    deadline = time.monotonic() + timeout
    async with websockets.connect(uri) as ws:
        while time.monotonic() < deadline:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=min(remaining, 1.0))
            except asyncio.TimeoutError:
                continue
            messages.append(json.loads(raw))
    return messages


def _run_ws_collect(port: int, timeout: float = 15.0) -> list[dict[str, Any]]:
    return asyncio.run(_collect_ws_messages(port, timeout=timeout))


@pytest.fixture
def overlay_app() -> WebcamDruidApp:
    return WebcamDruidApp(config_path="config.yaml")


def test_overlay_page_served(overlay_app: WebcamDruidApp) -> None:
    """Overlay HTML is served with transparent background and WebSocket code."""
    overlay_app.start(
        config_overrides={
            "output.mode": "overlay",
            "testing.use_test_mocks": True,
        }
    )
    try:
        assert overlay_app.web_ui is not None
        port = overlay_app.web_ui.port
        _wait_for_server(port)

        url = f"http://127.0.0.1:{port}/overlay"
        with urllib.request.urlopen(url, timeout=5) as resp:
            html = resp.read().decode("utf-8")

        assert "background: transparent" in html
        assert "WebSocket" in html
        assert "/ws" in html
    finally:
        overlay_app.stop()


def test_overlay_voice_pipeline(overlay_app: WebcamDruidApp) -> None:
    """Voice command -> WebSocket add with image -> remove after fade."""
    overlay_app.start(
        config_overrides={
            "output.mode": "overlay",
            "testing.use_test_mocks": True,
            "testing.mock_transcript": "summon a cat center",
            "testing.mock_object_image_path": str(FIXTURES_DIR / "test_object.png"),
            "testing.mock_object_size": 256,
            "compositor.default_fade_duration": 0.5,
            "compositor.fade_in_time": 0.1,
            "compositor.fade_out_time": 0.2,
        }
    )
    try:
        assert overlay_app.web_ui is not None
        port = overlay_app.web_ui.port
        _wait_for_server(port)

        assert overlay_app.voice is not None
        assert overlay_app.voice._thread is not None
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and not overlay_app.voice._thread.is_alive():
            time.sleep(0.05)
        assert overlay_app.voice._thread.is_alive(), "VoiceListener thread died on startup"

        async def run_flow() -> list[dict[str, Any]]:
            try:
                import websockets
            except ImportError:
                pytest.skip("websockets package required for integration tests")

            messages: list[dict[str, Any]] = []
            uri = f"ws://127.0.0.1:{port}/ws"
            async with websockets.connect(uri) as ws:
                overlay_app.voice.inject_audio(str(FIXTURES_DIR / "summon_cat.wav"))

                recv_deadline = time.monotonic() + 15.0
                got_add = False
                got_remove = False
                while time.monotonic() < recv_deadline and not got_remove:
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=1.0)
                    except asyncio.TimeoutError:
                        continue
                    msg = json.loads(raw)
                    messages.append(msg)
                    if msg.get("type") == "add" and msg.get("name") == "cat":
                        got_add = True
                        assert msg.get("position") == "center"
                        assert msg.get("image_data")
                        assert len(msg["image_data"]) > 100
                    if msg.get("type") == "remove" and msg.get("name") == "cat":
                        got_remove = True

                assert got_add, f"Expected add message, got: {messages}"
                assert got_remove, f"Expected remove message, got: {messages}"
            return messages

        asyncio.run(run_flow())
    finally:
        overlay_app.stop()


def test_voice_listener_starts_without_crash(overlay_app: WebcamDruidApp) -> None:
    """VoiceListener initializes in overlay mode without raising."""
    overlay_app.start(
        config_overrides={
            "output.mode": "overlay",
            "testing.use_test_mocks": True,
        }
    )
    try:
        assert overlay_app.voice is not None
        assert overlay_app.voice._thread is not None
        assert overlay_app.voice._thread.is_alive()
    finally:
        overlay_app.stop()
