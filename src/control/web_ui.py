"""Optional FastAPI web control panel for runtime configuration."""

from __future__ import annotations

import asyncio
import logging
import socket
import threading
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from src.output.overlay import OverlayServer

if TYPE_CHECKING:
    from main import WebcamDruidApp

logger = logging.getLogger(__name__)

OVERLAY_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>WebcamDruid Overlay</title>
  <style>
    html, body {
      margin: 0;
      padding: 0;
      width: 100%;
      height: 100%;
      overflow: hidden;
      background: transparent;
    }
    #overlay-root {
      position: fixed;
      inset: 0;
      background: transparent;
      pointer-events: none;
    }
    .overlay-object {
      position: absolute;
      opacity: 0;
      transition: opacity var(--fade-in, 0.5s) ease-in;
      image-rendering: auto;
    }
    .overlay-object.visible {
      opacity: 1;
    }
    .overlay-object.fading-out {
      opacity: 0;
      transition: opacity var(--fade-out, 1s) ease-out;
    }
    #status-indicator {
      position: fixed;
      bottom: 16px;
      right: 16px;
      display: flex;
      align-items: center;
      gap: 8px;
      padding: 8px 16px;
      border-radius: 20px;
      background: rgba(30, 30, 30, 0.85);
      color: white;
      font-family: system-ui, sans-serif;
      font-size: 14px;
      font-weight: 500;
      opacity: 0;
      transition: opacity 0.3s, transform 0.3s;
      transform: translateY(10px);
      pointer-events: none;
    }
    #status-indicator.active {
      opacity: 1;
      transform: translateY(0);
    }
    #status-indicator .dot {
      width: 12px;
      height: 12px;
      border-radius: 50%;
      background: rgba(128, 128, 128, 0.8);
      flex-shrink: 0;
    }
    #status-indicator.listening .dot { background: #4caf50; animation: pulse 1s infinite; }
    #status-indicator.processing .dot { background: #ffc107; animation: pulse 0.6s infinite; }
    #status-indicator.error .dot { background: #f44336; }
    #status-indicator.idle .dot { background: rgba(128, 128, 128, 0.6); }
    #status-indicator .label { white-space: nowrap; }
    @keyframes pulse {
      0%, 100% { transform: scale(1); opacity: 1; }
      50% { transform: scale(1.3); opacity: 0.7; }
    }
    #connection-badge {
      position: fixed;
      top: 8px;
      right: 8px;
      padding: 4px 10px;
      border-radius: 12px;
      font-family: system-ui, sans-serif;
      font-size: 11px;
      font-weight: 600;
      pointer-events: none;
      opacity: 0.9;
    }
    #connection-badge.connected { background: #2e7d32; color: white; }
    #connection-badge.disconnected { background: #c62828; color: white; }
    #progress-bar {
      position: fixed;
      bottom: 60px;
      left: 50%;
      transform: translateX(-50%) translateY(20px);
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 6px;
      padding: 12px 24px;
      border-radius: 12px;
      background: rgba(20, 20, 20, 0.9);
      color: white;
      font-family: system-ui, sans-serif;
      font-size: 14px;
      opacity: 0;
      transition: opacity 0.3s, transform 0.3s;
      pointer-events: none;
      max-width: 80%;
      text-align: center;
    }
    #progress-bar.visible {
      opacity: 1;
      transform: translateX(-50%) translateY(0);
    }
    #progress-bar .stage {
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: 1px;
      color: rgba(255,255,255,0.6);
    }
    #progress-bar .message {
      font-size: 16px;
      font-weight: 500;
    }
    #progress-bar .spinner {
      display: inline-block;
      width: 14px;
      height: 14px;
      border: 2px solid rgba(255,255,255,0.3);
      border-top-color: white;
      border-radius: 50%;
      animation: spin 0.8s linear infinite;
      margin-right: 8px;
      vertical-align: middle;
    }
    @keyframes spin {
      to { transform: rotate(360deg); }
    }
  </style>
</head>
<body style="background: transparent;">
  <div id="overlay-root"></div>
  <div id="connection-badge" class="disconnected">DISCONNECTED</div>
  <div id="progress-bar">
    <span class="stage"></span>
    <span class="message"></span>
  </div>
  <div id="status-indicator">
    <span class="dot"></span>
    <span class="label">Ready</span>
  </div>
  <script>
    const POSITIONS = {
      'top-left': [0, 0], 'top': [1, 0], 'top-right': [2, 0],
      'left': [0, 1], 'center': [1, 1], 'right': [2, 1],
      'bot-left': [0, 2], 'bottom': [1, 2], 'bot-right': [2, 2],
    };

    const root = document.getElementById('overlay-root');
    const statusEl = document.getElementById('status-indicator');
    const statusLabel = statusEl.querySelector('.label');
    const connBadge = document.getElementById('connection-badge');
    const progressBar = document.getElementById('progress-bar');
    const progressStage = progressBar.querySelector('.stage');
    const progressMsg = progressBar.querySelector('.message');
    const objects = new Map();
    const fadeTimers = new Map();
    let statusHideTimer = null;
    let progressHideTimer = null;

    function zoneCoords(position, imgW, imgH) {
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      const zoneW = vw / 3;
      const zoneH = vh / 3;
      const pos = POSITIONS[position] || POSITIONS['center'];
      const zoneX = pos[0] * zoneW;
      const zoneY = pos[1] * zoneH;
      const x = zoneX + (zoneW - imgW) / 2;
      const y = zoneY + (zoneH - imgH) / 2;
      return { left: Math.max(0, x), top: Math.max(0, y) };
    }

    function clearFadeTimer(name) {
      const t = fadeTimers.get(name);
      if (t) { clearTimeout(t); fadeTimers.delete(name); }
    }

    function addObject(msg) {
      clearFadeTimer(msg.name);
      let el = objects.get(msg.name);
      if (!el) {
        el = document.createElement('img');
        el.className = 'overlay-object';
        el.alt = msg.name;
        root.appendChild(el);
        objects.set(msg.name, el);
      }
      el.src = 'data:image/png;base64,' + msg.image_data;
      el.dataset.position = msg.position;
      el.style.setProperty('--fade-in', (msg.fade_in || 0.5) + 's');
      el.style.setProperty('--fade-out', (msg.fade_out || 1.0) + 's');
      el.classList.remove('visible', 'fading-out');
      el.onload = () => {
        const coords = zoneCoords(msg.position, el.naturalWidth, el.naturalHeight);
        el.style.left = coords.left + 'px';
        el.style.top = coords.top + 'px';
        requestAnimationFrame(() => el.classList.add('visible'));
      };
      if (!msg.persistent && msg.duration > 0) {
        const holdMs = (msg.fade_in || 0.5) * 1000 + msg.duration * 1000;
        const timer = setTimeout(() => fadeOutObject(msg.name, msg.fade_out || 1.0), holdMs);
        fadeTimers.set(msg.name, timer);
      }
    }

    function fadeOutObject(name, fadeOutSec) {
      clearFadeTimer(name);
      const el = objects.get(name);
      if (!el) return;
      el.classList.remove('visible');
      el.classList.add('fading-out');
      setTimeout(() => removeObject(name), fadeOutSec * 1000);
    }

    function removeObject(name) {
      clearFadeTimer(name);
      const el = objects.get(name);
      if (el) { el.remove(); objects.delete(name); }
    }

    function clearAll() {
      for (const name of [...objects.keys()]) removeObject(name);
    }

    const STATUS_LABELS = {
      'listening': 'Listening...',
      'processing': 'Generating image...',
      'error': 'Error occurred',
      'idle': 'Ready',
    };
    function setStatus(state) {
      if (statusHideTimer) { clearTimeout(statusHideTimer); statusHideTimer = null; }
      statusEl.className = 'active ' + (state || 'idle');
      statusLabel.textContent = STATUS_LABELS[state] || 'Ready';
      if (state === 'idle' || state === 'error') {
        statusHideTimer = setTimeout(() => {
          statusEl.classList.remove('active');
        }, state === 'error' ? 4000 : 2000);
      }
    }

    function showProgress(stage, text) {
      if (progressHideTimer) { clearTimeout(progressHideTimer); progressHideTimer = null; }
      progressStage.textContent = stage;
      const needsSpinner = (stage !== 'done' && stage !== 'error');
      progressMsg.innerHTML = (needsSpinner ? '<span class="spinner"></span>' : '') + text;
      progressBar.classList.add('visible');
      if (stage === 'done' || stage === 'error') {
        progressHideTimer = setTimeout(() => {
          progressBar.classList.remove('visible');
        }, stage === 'error' ? 5000 : 3000);
      }
    }

    function hideProgress() {
      progressBar.classList.remove('visible');
    }

    function connect() {
      const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
      const ws = new WebSocket(proto + '//' + location.host + '/ws');
      ws.onopen = () => {
        connBadge.className = 'connected';
        connBadge.textContent = 'CONNECTED';
        setTimeout(() => { connBadge.style.opacity = '0'; }, 3000);
      };
      ws.onmessage = (event) => {
        const msg = JSON.parse(event.data);
        switch (msg.type) {
          case 'add': addObject(msg); hideProgress(); break;
          case 'remove': fadeOutObject(msg.name, 1.0); break;
          case 'clear': clearAll(); break;
          case 'status': setStatus(msg.state); break;
          case 'progress': showProgress(msg.stage, msg.text); break;
        }
      };
      ws.onclose = () => {
        connBadge.className = 'disconnected';
        connBadge.textContent = 'DISCONNECTED';
        connBadge.style.opacity = '0.9';
        setTimeout(connect, 1000);
      };
    }

    window.addEventListener('resize', () => {
      for (const [name, el] of objects) {
        if (el.naturalWidth) {
          const pos = el.dataset.position || 'center';
          const coords = zoneCoords(pos, el.naturalWidth, el.naturalHeight);
          el.style.left = coords.left + 'px';
          el.style.top = coords.top + 'px';
        }
      }
    });

    connect();
  </script>
</body>
</html>
"""

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>WebcamDruid Control</title>
  <style>
    :root { font-family: system-ui, sans-serif; color: #1a1a2e; background: #f4f6fb; }
    body { max-width: 960px; margin: 0 auto; padding: 1.5rem; }
    h1 { margin-bottom: 0.25rem; }
    .subtitle { color: #555; margin-top: 0; }
    section { background: #fff; border-radius: 8px; padding: 1rem 1.25rem; margin: 1rem 0;
              box-shadow: 0 1px 3px rgba(0,0,0,.08); }
    label { display: block; margin: 0.5rem 0 0.25rem; font-weight: 600; }
    input, select, button { font: inherit; padding: 0.4rem 0.6rem; }
    input, select { width: 100%; box-sizing: border-box; }
    button { margin-top: 0.75rem; cursor: pointer; background: #3d5afe; color: #fff;
             border: none; border-radius: 4px; padding: 0.5rem 1rem; }
    button.secondary { background: #607d8b; margin-left: 0.5rem; }
    pre { background: #eef1f8; padding: 0.75rem; border-radius: 6px; overflow-x: auto; }
    .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 0.75rem; }
    @media (max-width: 640px) { .grid { grid-template-columns: 1fr; } }
    .msg { margin-top: 0.5rem; color: #2e7d32; }
    .err { color: #c62828; }
  </style>
</head>
<body>
  <h1>WebcamDruid</h1>
  <p class="subtitle">Voice-triggered overlay control panel</p>

  <section>
    <h2>Status</h2>
    <pre id="status">Loading...</pre>
    <button type="button" onclick="refreshStatus()">Refresh</button>
  </section>

  <section>
    <h2>Manual Summon</h2>
    <form id="summon-form" onsubmit="return summon(event)">
      <div class="grid">
        <div>
          <label for="object_name">Object</label>
          <input id="object_name" name="object_name" required placeholder="cat">
        </div>
        <div>
          <label for="position">Position</label>
          <select id="position" name="position">
            <option value="center">center</option>
            <option value="top-left">top-left</option>
            <option value="top">top</option>
            <option value="top-right">top-right</option>
            <option value="left">left</option>
            <option value="right">right</option>
            <option value="bottom-left">bottom-left</option>
            <option value="bottom">bottom</option>
            <option value="bottom-right">bottom-right</option>
          </select>
        </div>
        <div>
          <label for="style">Style</label>
          <select id="style" name="style"></select>
        </div>
        <div>
          <label for="size">Size (optional)</label>
          <select id="size" name="size">
            <option value="">auto</option>
            <option value="tiny">tiny</option>
            <option value="small">small</option>
            <option value="medium">medium</option>
            <option value="large">large</option>
            <option value="huge">huge</option>
          </select>
        </div>
      </div>
      <button type="submit">Summon</button>
      <button type="button" class="secondary" onclick="clearAll()">Clear All</button>
      <p id="summon-msg" class="msg"></p>
    </form>
  </section>

  <script>
    async function refreshStatus() {
      const res = await fetch('/status');
      const data = await res.json();
      document.getElementById('status').textContent = JSON.stringify(data, null, 2);
    }

    async function loadStyles() {
      const res = await fetch('/styles');
      const data = await res.json();
      const select = document.getElementById('style');
      select.innerHTML = '';
      for (const name of data.styles || []) {
        const opt = document.createElement('option');
        opt.value = name;
        opt.textContent = name;
        select.appendChild(opt);
      }
    }

    async function summon(event) {
      event.preventDefault();
      const msg = document.getElementById('summon-msg');
      msg.textContent = '';
      msg.className = 'msg';
      const body = {
        object_name: document.getElementById('object_name').value,
        position: document.getElementById('position').value,
        style: document.getElementById('style').value,
      };
      const size = document.getElementById('size').value;
      if (size) body.size = size;
      const res = await fetch('/summon', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const data = await res.json();
      if (!res.ok) {
        msg.textContent = data.detail || 'Summon failed';
        msg.className = 'msg err';
      } else {
        msg.textContent = data.message || 'Summoned';
        refreshStatus();
      }
      return false;
    }

    async function clearAll() {
      await fetch('/clear', { method: 'POST' });
      refreshStatus();
    }

    loadStyles();
    refreshStatus();
    setInterval(refreshStatus, 3000);
  </script>
</body>
</html>
"""


class SummonRequest(BaseModel):
    object_name: str
    position: str = "center"
    style: str | None = None
    size: str | None = None


class RemoveRequest(BaseModel):
    object_name: str


class ConfigUpdateRequest(BaseModel):
    updates: dict[str, Any] = Field(default_factory=dict)


def find_available_port(host: str, start_port: int, max_attempts: int = 10) -> int:
    """Return the first port in [start_port, start_port + max_attempts) that can bind."""
    for offset in range(max_attempts):
        port = start_port + offset
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
            return port
        except OSError:
            logger.warning("Port %d unavailable, trying next", port)
        finally:
            sock.close()
    raise RuntimeError(
        f"No available port in range {start_port}-{start_port + max_attempts - 1}"
    )


def create_app(app: WebcamDruidApp, overlay_server: OverlayServer) -> FastAPI:
    """Build a FastAPI application wired to a WebcamDruidApp instance."""
    api = FastAPI(title="WebcamDruid Control", version="1.0")

    @api.on_event("startup")
    async def startup() -> None:
        overlay_server.set_event_loop(asyncio.get_running_loop())

    @api.middleware("http")
    async def localhost_only(request: Request, call_next):  # type: ignore[no-untyped-def]
        host = request.client.host if request.client else ""
        if host not in ("127.0.0.1", "::1", "localhost"):
            return JSONResponse({"detail": "Forbidden"}, status_code=403)
        return await call_next(request)

    @api.get("/", response_class=HTMLResponse)
    async def dashboard() -> str:
        return DASHBOARD_HTML

    @api.get("/overlay", response_class=HTMLResponse)
    async def overlay_page() -> str:
        return OVERLAY_HTML

    @api.websocket("/ws")
    async def overlay_websocket(websocket: WebSocket) -> None:
        await overlay_server.connect(websocket)

    @api.get("/status")
    async def status() -> dict[str, Any]:
        return app.get_status()

    @api.get("/styles")
    async def styles() -> dict[str, list[str]]:
        return {"styles": app.get_available_styles()}

    @api.post("/summon")
    async def summon(body: SummonRequest) -> dict[str, str]:
        try:
            app.summon_manual(
                object_name=body.object_name,
                position=body.position,
                style=body.style,
                size=body.size,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"message": f"Summoning '{body.object_name}'"}

    @api.post("/remove")
    async def remove(body: RemoveRequest) -> dict[str, str]:
        removed = app.remove_manual(body.object_name)
        if not removed:
            raise HTTPException(status_code=404, detail=f"Object '{body.object_name}' not found")
        return {"message": f"Removed '{body.object_name}'"}

    @api.post("/clear")
    async def clear() -> dict[str, str]:
        app.clear_all()
        return {"message": "All objects cleared"}

    @api.post("/config")
    async def update_config(body: ConfigUpdateRequest) -> dict[str, Any]:
        applied = app.update_runtime_config(body.updates)
        return {"applied": applied}

    return api


class WebControlPanel:
    """Runs the FastAPI control panel on a background thread."""

    def __init__(
        self,
        app: WebcamDruidApp,
        overlay_server: OverlayServer,
        host: str = "127.0.0.1",
        port: int = 8765,
    ) -> None:
        self._app = app
        self._overlay_server = overlay_server
        self._host = host
        self._requested_port = port
        self.port = port
        self._thread: threading.Thread | None = None
        self._server: Any = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return

        import uvicorn

        self.port = find_available_port(self._host, self._requested_port)
        if self.port != self._requested_port:
            logger.warning(
                "Requested port %d in use; using %d instead",
                self._requested_port,
                self.port,
            )

        fastapi_app = create_app(self._app, self._overlay_server)
        config = uvicorn.Config(
            fastapi_app,
            host=self._host,
            port=self.port,
            log_level="warning",
            access_log=False,
        )
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(
            target=self._server.run,
            name="WebControlPanel",
            daemon=True,
        )
        self._thread.start()
        logger.info(
            "Web server at http://%s:%s (overlay: http://%s:%s/overlay)",
            self._host,
            self.port,
            self._host,
            self.port,
        )

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None
        self._server = None
