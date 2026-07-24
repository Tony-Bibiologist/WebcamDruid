"""Browser-source overlay WebSocket broadcaster for OBS."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import threading
from typing import Any

import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)


def rgba_to_base64_png(rgba: np.ndarray) -> str:
    """Encode an RGBA numpy array as a base64 PNG string."""
    if rgba.ndim != 3 or rgba.shape[2] != 4:
        raise ValueError("Expected HxWx4 RGBA image")
    img = Image.fromarray(rgba.astype(np.uint8), mode="RGBA")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


class OverlayServer:
    """Maintains WebSocket clients and broadcasts overlay object events."""

    def __init__(self) -> None:
        self._connections: set[Any] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = threading.Lock()

    def set_event_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def connect(self, websocket: Any) -> None:
        await websocket.accept()
        with self._lock:
            self._connections.add(websocket)
        logger.debug("Overlay WebSocket client connected (%d total)", len(self._connections))
        try:
            while True:
                await websocket.receive_text()
        except Exception:
            pass
        finally:
            with self._lock:
                self._connections.discard(websocket)
            logger.debug("Overlay WebSocket client disconnected")

    @property
    def client_count(self) -> int:
        with self._lock:
            return len(self._connections)

    def broadcast_add(
        self,
        name: str,
        image_rgba: np.ndarray,
        position: str,
        size: int,
        duration: float,
        persistent: bool,
        *,
        fade_in: float = 0.5,
        fade_out: float = 1.0,
    ) -> None:
        message = {
            "type": "add",
            "name": name,
            "position": position,
            "image_data": rgba_to_base64_png(image_rgba),
            "size": size,
            "duration": duration,
            "persistent": persistent,
            "fade_in": fade_in,
            "fade_out": fade_out,
        }
        self._schedule_broadcast(message)

    def broadcast_remove(self, name: str) -> None:
        self._schedule_broadcast({"type": "remove", "name": name})

    def broadcast_clear(self) -> None:
        self._schedule_broadcast({"type": "clear"})

    def broadcast_status(self, state: str) -> None:
        self._schedule_broadcast({"type": "status", "state": state})

    def broadcast_progress(self, stage: str, text: str) -> None:
        """Show a progress message on the overlay (stage + descriptive text)."""
        self._schedule_broadcast({"type": "progress", "stage": stage, "text": text})

    def _schedule_broadcast(self, message: dict[str, Any]) -> None:
        loop = self._loop
        if loop is None or not loop.is_running():
            logger.debug("No event loop; dropping overlay message: %s", message.get("type"))
            return
        asyncio.run_coroutine_threadsafe(self._broadcast(message), loop)

    async def _broadcast(self, message: dict[str, Any]) -> None:
        text = json.dumps(message)
        with self._lock:
            clients = list(self._connections)
        if not clients:
            return
        dead: list[Any] = []
        for ws in clients:
            try:
                await ws.send_text(text)
            except Exception:
                dead.append(ws)
        if dead:
            with self._lock:
                for ws in dead:
                    self._connections.discard(ws)
