"""Unit tests for compositor: positions, alpha blending, fade calculations."""

from __future__ import annotations

import time

import cv2
import numpy as np
import pytest

from src.compositor.engine import CompositorEngine, FrameSource, alpha_composite
from src.compositor.indicators import IndicatorState, StatusIndicator
from src.compositor.objects import FadeState, OverlayObject, compute_fade_opacity
from src.compositor.positions import POSITIONS, resolve_position, position_to_coords
from src.output.virtual_cam import VirtualCamera


FRAME_W = 1280
FRAME_H = 720
OBJ_SIZE = 100


@pytest.fixture
def blue_frame() -> np.ndarray:
    frame = np.zeros((FRAME_H, FRAME_W, 3), dtype=np.uint8)
    frame[:, :] = (255, 128, 0)
    return frame


@pytest.fixture
def red_rgba_object() -> np.ndarray:
    img = np.zeros((OBJ_SIZE, OBJ_SIZE, 4), dtype=np.uint8)
    cv2.circle(img, (OBJ_SIZE // 2, OBJ_SIZE // 2), OBJ_SIZE // 3, (0, 0, 255, 255), -1)
    return img


class TestPositionGrid:
    @pytest.mark.parametrize("position", POSITIONS)
    def test_all_positions_resolve(self, position: str) -> None:
        assert resolve_position(position) == position

    @pytest.mark.parametrize(
        ("alias", "expected"),
        [
            ("upper", "top"),
            ("lower", "bottom"),
            ("middle", "center"),
            ("bottom-left", "bot-left"),
            ("bottom-right", "bot-right"),
        ],
    )
    def test_aliases(self, alias: str, expected: str) -> None:
        assert resolve_position(alias) == expected

    def test_unknown_position_raises(self) -> None:
        with pytest.raises(ValueError, match="Unknown position"):
            resolve_position("nowhere")

    @pytest.mark.parametrize("position", POSITIONS)
    def test_object_centered_in_zone(self, position: str) -> None:
        x, y = position_to_coords(position, OBJ_SIZE, OBJ_SIZE, FRAME_W, FRAME_H)
        zone_w = FRAME_W // 3
        zone_h = FRAME_H // 3
        col = {"top-left": 0, "top": 1, "top-right": 2, "left": 0, "center": 1, "right": 2,
               "bot-left": 0, "bottom": 1, "bot-right": 2}[position]
        row = {"top-left": 0, "top": 0, "top-right": 0, "left": 1, "center": 1, "right": 1,
               "bot-left": 2, "bottom": 2, "bot-right": 2}[position]
        expected_x = col * zone_w + (zone_w - OBJ_SIZE) // 2
        expected_y = row * zone_h + (zone_h - OBJ_SIZE) // 2
        assert x == expected_x
        assert y == expected_y


class TestAlphaBlending:
    def test_full_opaque_overlay_replaces_region(self, blue_frame: np.ndarray) -> None:
        overlay = np.zeros((50, 50, 4), dtype=np.uint8)
        overlay[:, :] = (0, 255, 0, 255)  # green
        result = alpha_composite(blue_frame, overlay, 100, 100)
        region = result[100:150, 100:150]
        assert region[:, :, 0].mean() < 50  # blue channel low
        assert region[:, :, 1].mean() > 200  # green channel high

    def test_semi_transparent_blend(self, blue_frame: np.ndarray) -> None:
        overlay = np.zeros((50, 50, 4), dtype=np.uint8)
        overlay[:, :] = (0, 0, 255, 128)  # semi-transparent red
        result = alpha_composite(blue_frame, overlay, 0, 0, global_opacity=1.0)
        pixel = result[25, 25]
        assert 50 < pixel[2] < 200  # blended red, not full 255

    def test_global_opacity_scales_alpha(self, blue_frame: np.ndarray) -> None:
        overlay = np.zeros((50, 50, 4), dtype=np.uint8)
        overlay[:, :] = (0, 0, 255, 255)
        full = alpha_composite(blue_frame, overlay, 0, 0, global_opacity=1.0)
        half = alpha_composite(blue_frame, overlay, 0, 0, global_opacity=0.5)
        assert half[25, 25, 2] < full[25, 25, 2]

    def test_transparent_overlay_leaves_base_unchanged(self, blue_frame: np.ndarray) -> None:
        overlay = np.zeros((50, 50, 4), dtype=np.uint8)
        result = alpha_composite(blue_frame, overlay, 200, 200)
        np.testing.assert_array_equal(result[200:250, 200:250], blue_frame[200:250, 200:250])

    def test_clips_at_frame_edges(self, blue_frame: np.ndarray) -> None:
        overlay = np.full((100, 100, 4), (0, 255, 0, 255), dtype=np.uint8)
        result = alpha_composite(blue_frame, overlay, FRAME_W - 50, FRAME_H - 50)
        assert result.shape == blue_frame.shape


class TestFadeCalculations:
    def _make_obj(self, created_at: float = 0.0, duration: float = 5.0, persistent: bool = False) -> OverlayObject:
        img = np.zeros((10, 10, 4), dtype=np.uint8)
        return OverlayObject(
            name="test",
            image=img,
            position="center",
            size=10,
            created_at=created_at,
            duration=duration,
            persistent=persistent,
        )

    def test_fade_in_at_start(self) -> None:
        obj = self._make_obj(created_at=100.0)
        opacity, state = compute_fade_opacity(obj, now=100.0, fade_in_time=0.5, fade_out_time=1.0)
        assert state == FadeState.FADE_IN
        assert opacity == pytest.approx(0.0)

    def test_fade_in_midpoint(self) -> None:
        obj = self._make_obj(created_at=100.0)
        opacity, state = compute_fade_opacity(obj, now=100.25, fade_in_time=0.5, fade_out_time=1.0)
        assert state == FadeState.FADE_IN
        assert opacity == pytest.approx(0.5)

    def test_hold_at_full_opacity(self) -> None:
        obj = self._make_obj(created_at=100.0, duration=5.0)
        opacity, state = compute_fade_opacity(obj, now=103.0, fade_in_time=0.5, fade_out_time=1.0)
        assert state == FadeState.HOLD
        assert opacity == pytest.approx(1.0)

    def test_fade_out_after_hold(self) -> None:
        obj = self._make_obj(created_at=100.0, duration=5.0)
        # fade_in=0.5, hold=5.0 -> fade_out starts at 105.5
        opacity, state = compute_fade_opacity(obj, now=106.0, fade_in_time=0.5, fade_out_time=1.0)
        assert state == FadeState.FADE_OUT
        assert 0.0 < opacity < 1.0

    def test_removed_after_lifecycle(self) -> None:
        obj = self._make_obj(created_at=100.0, duration=5.0)
        opacity, state = compute_fade_opacity(obj, now=107.0, fade_in_time=0.5, fade_out_time=1.0)
        assert state == FadeState.REMOVED
        assert opacity == pytest.approx(0.0)

    def test_persistent_never_fades_out(self) -> None:
        obj = self._make_obj(created_at=100.0, persistent=True)
        opacity, state = compute_fade_opacity(obj, now=200.0, fade_in_time=0.5, fade_out_time=1.0)
        assert state == FadeState.HOLD
        assert opacity == pytest.approx(1.0)


class TestCompositorEngine:
    @pytest.fixture
    def engine(self) -> CompositorEngine:
        cam = VirtualCamera(width=FRAME_W, height=FRAME_H, fps=30, test_mode=True)
        source = FrameSource(
            frame_generator=lambda: np.full((FRAME_H, FRAME_W, 3), (255, 128, 0), dtype=np.uint8),
        )
        return CompositorEngine(
            virtual_cam=cam,
            frame_source=source,
            fps=30,
            fade_in_time=0.5,
            fade_out_time=1.0,
            default_fade_duration=5.0,
            show_status_indicator=False,
        )

    @pytest.mark.parametrize("position", POSITIONS)
    def test_overlay_at_each_position(
        self,
        engine: CompositorEngine,
        red_rgba_object: np.ndarray,
        position: str,
    ) -> None:
        engine.add_object("obj", red_rgba_object, position=position)
        base = np.full((FRAME_H, FRAME_W, 3), (255, 128, 0), dtype=np.uint8)
        # Force full opacity (skip fade-in)
        obj = engine.get_object("obj")
        assert obj is not None
        obj.created_at = time.monotonic() - 1.0  # past fade-in, still in hold

        result = engine.composite_frame(base)
        x, y = position_to_coords(position, OBJ_SIZE, OBJ_SIZE, FRAME_W, FRAME_H)
        cx, cy = x + OBJ_SIZE // 2, y + OBJ_SIZE // 2
        assert result[cy, cx, 2] > 200  # red channel at object center

    def test_object_removed_after_fade_out(self, engine: CompositorEngine, red_rgba_object: np.ndarray) -> None:
        past = time.monotonic() - 10.0
        engine.add_object("fade_me", red_rgba_object, position="center", duration=0.1, created_at=past)
        base = np.full((FRAME_H, FRAME_W, 3), (255, 128, 0), dtype=np.uint8)
        engine.composite_frame(base, now=time.monotonic())
        assert not engine.has_object("fade_me")

    def test_process_one_frame_sends_to_virtual_cam(self, engine: CompositorEngine) -> None:
        with engine.virtual_cam:
            result = engine.process_one_frame()
        assert result is not None
        assert engine.virtual_cam.frames_sent >= 1
        assert engine.virtual_cam.last_frame is not None

    def test_add_and_remove_object(self, engine: CompositorEngine, red_rgba_object: np.ndarray) -> None:
        engine.add_object("cat", red_rgba_object, position="center")
        assert engine.has_object("cat")
        assert engine.remove_object("cat")
        assert not engine.has_object("cat")


class TestStatusIndicator:
    def test_renders_rgba_icon(self) -> None:
        indicator = StatusIndicator(size=32)
        icon = indicator.render(1280, 720)
        assert icon.shape == (32, 32, 4)

    def test_error_auto_clears(self) -> None:
        indicator = StatusIndicator(error_clear_seconds=2.0)
        indicator.set_state(IndicatorState.ERROR, now=100.0)
        indicator.update(now=101.0, dt=0.033)
        assert indicator.state == IndicatorState.ERROR
        indicator.update(now=102.1, dt=0.033)
        assert indicator.state == IndicatorState.IDLE

    def test_bottom_right_position(self) -> None:
        indicator = StatusIndicator(size=32, margin=12)
        x, y = indicator.position_on_frame(1280, 720)
        assert x == 1280 - 32 - 12
        assert y == 720 - 32 - 12


class TestVirtualCamera:
    def test_test_mode_buffer(self) -> None:
        cam = VirtualCamera(width=640, height=480, fps=30, test_mode=True)
        with cam:
            assert cam.is_active
            frame = np.zeros((480, 640, 3), dtype=np.uint8)
            cam.send_frame(frame)
            assert cam.frames_sent == 1
            assert len(cam.get_frames()) == 1

    def test_resizes_mismatched_frames(self) -> None:
        cam = VirtualCamera(width=640, height=480, fps=30, test_mode=True)
        with cam:
            small = np.zeros((240, 320, 3), dtype=np.uint8)
            cam.send_frame(small)
            assert cam.last_frame is not None
            assert cam.last_frame.shape == (480, 640, 3)
