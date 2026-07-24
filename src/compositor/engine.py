"""Frame compositor: webcam capture, alpha blending, virtual cam output."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from src.compositor.indicators import IndicatorState, StatusIndicator
from src.compositor.objects import FadeState, OverlayObject, compute_fade_opacity
from src.compositor.positions import position_to_coords
from src.output.overlay import OverlayServer
from src.output.virtual_cam import VirtualCamera

logger = logging.getLogger(__name__)


def alpha_composite(
    base: np.ndarray,
    overlay_rgba: np.ndarray,
    x: int,
    y: int,
    global_opacity: float = 1.0,
) -> np.ndarray:
    """Alpha-blend an RGBA overlay onto a BGR base frame using the over operator."""
    result = base.copy()
    h, w = overlay_rgba.shape[:2]
    frame_h, frame_w = base.shape[:2]

    x0 = max(x, 0)
    y0 = max(y, 0)
    x1 = min(x + w, frame_w)
    y1 = min(y + h, frame_h)
    if x0 >= x1 or y0 >= y1:
        return result

    ox0 = x0 - x
    oy0 = y0 - y
    ox1 = ox0 + (x1 - x0)
    oy1 = oy0 + (y1 - y0)

    overlay = overlay_rgba[oy0:oy1, ox0:ox1].astype(np.float32)
    region = result[y0:y1, x0:x1].astype(np.float32)

    alpha = (overlay[:, :, 3:4] / 255.0) * global_opacity
    alpha = np.clip(alpha, 0.0, 1.0)

    overlay_rgb = overlay[:, :, :3]
    blended = overlay_rgb * alpha + region * (1.0 - alpha)
    result[y0:y1, x0:x1] = blended.astype(np.uint8)
    return result


class FrameSource:
    """Reads frames from a webcam, video file, or callable generator."""

    def __init__(
        self,
        webcam_index: int = 0,
        video_path: str | None = None,
        frame_generator: Callable[[], np.ndarray | None] | None = None,
        width: int | None = None,
        height: int | None = None,
    ) -> None:
        self._webcam_index = webcam_index
        self._video_path = video_path
        self._frame_generator = frame_generator
        self._capture: cv2.VideoCapture | None = None
        self._width = width
        self._height = height

    def open(self) -> None:
        if self._frame_generator is not None:
            return
        if self._video_path:
            self._capture = cv2.VideoCapture(self._video_path)
        else:
            import time as _time
            logger.info("Opening webcam at index %d...", self._webcam_index)

            # Try multiple backends: MSMF (default), then DSHOW
            backends = [
                ("MSMF", cv2.CAP_MSMF),
                ("DSHOW", cv2.CAP_DSHOW),
                ("ANY", cv2.CAP_ANY),
            ]

            for backend_name, backend_id in backends:
                cap = cv2.VideoCapture(self._webcam_index, backend_id)
                if not cap.isOpened():
                    logger.info("  %s: failed to open", backend_name)
                    continue

                # Try reading with warmup retries
                ok = False
                for _ in range(5):
                    ok, _ = cap.read()
                    if ok:
                        break
                    _time.sleep(0.2)

                if ok:
                    logger.info("  %s: success", backend_name)
                    self._capture = cap
                    return
                else:
                    logger.info("  %s: opened but cannot read frames", backend_name)
                    cap.release()

            raise RuntimeError(
                f"Webcam at index {self._webcam_index}: tried all backends but none can read frames. "
                "Is another app using the camera? Close OBS/Teams/etc and try again. "
                "Run: python main.py --list-cameras"
            )

        if self._capture is not None and not self._capture.isOpened():
            raise RuntimeError(
                f"Failed to open video source. "
                "Run: python main.py --list-cameras"
            )

    def read(self) -> np.ndarray | None:
        if self._frame_generator is not None:
            return self._frame_generator()
        if self._capture is None:
            return None
        ok, frame = self._capture.read()
        if not ok:
            if self._video_path:
                self._capture.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, frame = self._capture.read()
            if not ok:
                return None
        if self._width and self._height:
            frame = cv2.resize(frame, (self._width, self._height))
        return frame

    def release(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None

    def __enter__(self) -> FrameSource:
        self.open()
        return self

    def __exit__(self, *args: Any) -> None:
        self.release()


_INDICATOR_TO_STATUS = {
    IndicatorState.LISTENING: "listening",
    IndicatorState.PROCESSING: "processing",
    IndicatorState.ERROR: "error",
    IndicatorState.IDLE: "idle",
}


class CompositorEngine:
    """Captures frames, composites overlays, and sends output to virtual camera or browser overlay."""

    def __init__(
        self,
        virtual_cam: VirtualCamera | None = None,
        frame_source: FrameSource | None = None,
        fps: float = 30.0,
        fade_in_time: float = 0.5,
        fade_out_time: float = 1.0,
        default_fade_duration: float = 5.0,
        show_status_indicator: bool = True,
        *,
        mode: str = "composite",
        overlay_server: OverlayServer | None = None,
    ) -> None:
        self.mode = mode
        self.virtual_cam = virtual_cam
        self.frame_source = frame_source or FrameSource(frame_generator=lambda: None)
        self.overlay_server = overlay_server
        self.fps = fps
        self.fade_in_time = fade_in_time
        self.fade_out_time = fade_out_time
        self.default_fade_duration = default_fade_duration
        self.show_status_indicator = show_status_indicator and mode == "composite"

        self._objects: list[OverlayObject] = []
        self._lock = threading.Lock()
        self._running = False
        self._thread: threading.Thread | None = None
        self.indicator = StatusIndicator()
        self._fps_counter = _FpsCounter()

    @property
    def current_fps(self) -> float:
        return self._fps_counter.fps

    @property
    def objects(self) -> list[OverlayObject]:
        with self._lock:
            return list(self._objects)

    def add_object(
        self,
        name: str,
        image: np.ndarray,
        position: str,
        size: int | None = None,
        duration: float | None = None,
        persistent: bool = False,
        created_at: float | None = None,
    ) -> OverlayObject:
        """Add or replace an overlay object by name."""
        rgba = _ensure_rgba(image)
        if size is not None:
            rgba = _resize_rgba(rgba, size)

        obj = OverlayObject(
            name=name,
            image=rgba,
            position=position,
            size=size or max(rgba.shape[:2]),
            duration=duration if duration is not None else self.default_fade_duration,
            persistent=persistent,
            created_at=created_at if created_at is not None else time.monotonic(),
        )
        with self._lock:
            self._objects = [o for o in self._objects if o.name != name]
            self._objects.append(obj)
        if self.mode == "overlay" and self.overlay_server is not None:
            self.overlay_server.broadcast_add(
                name=obj.name,
                image_rgba=obj.image,
                position=obj.position,
                size=obj.size,
                duration=obj.duration,
                persistent=obj.persistent,
                fade_in=self.fade_in_time,
                fade_out=self.fade_out_time,
            )
        return obj

    def remove_object(self, name: str) -> bool:
        with self._lock:
            before = len(self._objects)
            self._objects = [o for o in self._objects if o.name != name]
            removed = len(self._objects) < before
        if removed and self.mode == "overlay" and self.overlay_server is not None:
            self.overlay_server.broadcast_remove(name)
        return removed

    def clear_objects(self) -> None:
        with self._lock:
            self._objects.clear()
        if self.mode == "overlay" and self.overlay_server is not None:
            self.overlay_server.broadcast_clear()

    def clear_all(self) -> None:
        """Remove every active overlay object."""
        self.clear_objects()

    def has_object(self, name: str) -> bool:
        with self._lock:
            return any(o.name == name for o in self._objects)

    def get_object(self, name: str) -> OverlayObject | None:
        with self._lock:
            for obj in self._objects:
                if obj.name == name:
                    return obj
        return None

    def composite_frame(self, frame: np.ndarray, now: float | None = None) -> np.ndarray:
        """Composite all active objects and the status indicator onto a BGR frame."""
        if now is None:
            now = time.monotonic()

        output = frame.copy()
        if output.shape[2] == 4:
            output = cv2.cvtColor(output, cv2.COLOR_BGRA2BGR)

        frame_h, frame_w = output.shape[:2]
        to_remove: list[str] = []

        with self._lock:
            active = list(self._objects)

        for obj in active:
            opacity, fade_state = compute_fade_opacity(
                obj, now, self.fade_in_time, self.fade_out_time
            )
            obj.opacity = opacity
            obj.fade_state = fade_state

            if fade_state == FadeState.REMOVED:
                to_remove.append(obj.name)
                continue

            x, y = position_to_coords(
                obj.position, obj.width, obj.height, frame_w, frame_h
            )
            output = alpha_composite(output, obj.image, x, y, global_opacity=opacity)

        for name in to_remove:
            self.remove_object(name)

        if self.show_status_indicator:
            self.indicator.update(now, 1.0 / self.fps)
            ix, iy = self.indicator.position_on_frame(frame_w, frame_h)
            icon = self.indicator.render(frame_w, frame_h)
            output = alpha_composite(output, icon, ix, iy)

        return output

    def process_one_frame(self, now: float | None = None) -> np.ndarray | None:
        """Capture one frame, composite, and send to virtual camera."""
        if self.virtual_cam is None:
            return None
        frame = self._read_frame_with_retry()
        if frame is None:
            frame = self._make_no_signal_frame()
        composited = self.composite_frame(frame, now=now)
        try:
            self.virtual_cam.send_frame(composited)
        except Exception:
            logger.exception("Failed to send frame to virtual camera")
        self._fps_counter.tick()
        return composited

    def _read_frame_with_retry(self, retries: int = 3) -> np.ndarray | None:
        for _ in range(retries):
            try:
                frame = self.frame_source.read()
            except Exception:
                logger.exception("Webcam read failed")
                frame = None
            if frame is not None:
                return frame
        logger.warning("Webcam read failed after %d retries", retries)
        return None

    def _make_no_signal_frame(self) -> np.ndarray:
        width = self.virtual_cam.width if self.virtual_cam else 1280
        height = self.virtual_cam.height if self.virtual_cam else 720
        frame = np.zeros((height, width, 3), dtype=np.uint8)
        cv2.putText(
            frame,
            "NO SIGNAL",
            (width // 2 - 120, height // 2),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.2,
            (64, 64, 64),
            2,
            cv2.LINE_AA,
        )
        return frame

    def preflight_check(self) -> None:
        """Open the frame source and verify it can read. Call before start()."""
        if self.mode == "overlay":
            logger.info("Overlay mode: skipping webcam preflight")
            return
        self.frame_source.open()
        logger.info("Webcam preflight check passed")

    def run_overlay_loop(self) -> None:
        """Track object lifecycle and broadcast removals in overlay mode."""
        self._running = True
        tick_interval = 0.1
        while self._running:
            now = time.monotonic()
            to_remove: list[str] = []
            with self._lock:
                active = list(self._objects)
            for obj in active:
                _, fade_state = compute_fade_opacity(
                    obj, now, self.fade_in_time, self.fade_out_time
                )
                if fade_state == FadeState.REMOVED:
                    to_remove.append(obj.name)
            for name in to_remove:
                self.remove_object(name)
            time.sleep(tick_interval)

    def run_loop(self, max_frames: int | None = None) -> None:
        """Run the compositor loop until stopped or max_frames reached."""
        self._running = True
        frame_interval = 1.0 / self.fps
        frames_sent = 0

        if self.frame_source._capture is None and self.frame_source._frame_generator is None:
            self.frame_source.open()
        try:
            with self.virtual_cam:
                next_tick = time.monotonic()
                while self._running:
                    now = time.monotonic()
                    try:
                        self.process_one_frame(now=now)
                    except Exception:
                        logger.exception("Compositor frame processing failed")
                    frames_sent += 1
                    if max_frames is not None and frames_sent >= max_frames:
                        break

                    next_tick += frame_interval
                    sleep_time = next_tick - time.monotonic()
                    if sleep_time > 0:
                        time.sleep(sleep_time)
                    else:
                        next_tick = time.monotonic()
        finally:
            self.frame_source.release()

    def start(self) -> None:
        if self._running:
            return
        target = self.run_overlay_loop if self.mode == "overlay" else self.run_loop
        self._thread = threading.Thread(target=target, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None

    def set_indicator_state(self, state: IndicatorState) -> None:
        self.indicator.set_state(state)
        if self.mode == "overlay" and self.overlay_server is not None:
            status = _INDICATOR_TO_STATUS.get(state, "idle")
            self.overlay_server.broadcast_status(status)


def _ensure_rgba(image: np.ndarray) -> np.ndarray:
    if image.ndim != 3:
        raise ValueError("Image must be HxWxC")
    if image.shape[2] == 4:
        return image.copy()
    if image.shape[2] == 3:
        alpha = np.full(image.shape[:2] + (1,), 255, dtype=image.dtype)
        return np.concatenate([image, alpha], axis=2)
    raise ValueError(f"Unsupported channel count: {image.shape[2]}")


class _FpsCounter:
    """Rolling FPS estimate over a one-second window."""

    def __init__(self) -> None:
        self._frames = 0
        self._window_start = time.monotonic()
        self.fps = 0.0

    def tick(self) -> None:
        self._frames += 1
        elapsed = time.monotonic() - self._window_start
        if elapsed >= 1.0:
            self.fps = self._frames / elapsed
            self._frames = 0
            self._window_start = time.monotonic()


def _resize_rgba(image: np.ndarray, size: int) -> np.ndarray:
    h, w = image.shape[:2]
    scale = size / max(h, w)
    new_w = max(1, int(w * scale))
    new_h = max(1, int(h * scale))
    return cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_AREA)


def load_config(path: str | Path) -> dict[str, Any]:
    import yaml

    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def create_engine_from_config(
    config: dict[str, Any],
    virtual_cam: VirtualCamera | None = None,
    frame_source: FrameSource | None = None,
    overlay_server: OverlayServer | None = None,
) -> CompositorEngine:
    """Build a CompositorEngine from a loaded config dict."""
    comp = config.get("compositor", {})
    out = config.get("output", {})
    testing = config.get("testing", {})
    mode = out.get("mode", "overlay")

    width = out.get("virtual_cam_width", 1280)
    height = out.get("virtual_cam_height", 720)
    fps = comp.get("fps", out.get("virtual_cam_fps", 30))

    if mode == "overlay":
        return CompositorEngine(
            mode="overlay",
            overlay_server=overlay_server,
            fps=fps,
            fade_in_time=comp.get("fade_in_time", 0.5),
            fade_out_time=comp.get("fade_out_time", 1.0),
            default_fade_duration=comp.get("default_fade_duration", 5.0),
            show_status_indicator=comp.get("show_status_indicator", True),
        )

    if virtual_cam is None:
        virtual_cam = VirtualCamera(
            width=width,
            height=height,
            fps=fps,
            test_mode=testing.get("use_synthetic_webcam", False),
        )

    if frame_source is None:
        if testing.get("use_synthetic_webcam") and testing.get("synthetic_video_path"):
            frame_source = FrameSource(
                video_path=testing["synthetic_video_path"],
                width=width,
                height=height,
            )
        else:
            frame_source = FrameSource(
                webcam_index=comp.get("webcam_index", 0),
                width=width,
                height=height,
            )

    return CompositorEngine(
        mode="composite",
        virtual_cam=virtual_cam,
        frame_source=frame_source,
        fps=fps,
        fade_in_time=comp.get("fade_in_time", 0.5),
        fade_out_time=comp.get("fade_out_time", 1.0),
        default_fade_duration=comp.get("default_fade_duration", 5.0),
        show_status_indicator=comp.get("show_status_indicator", True),
    )
