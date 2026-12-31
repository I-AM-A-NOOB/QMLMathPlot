"""Shared camera motion policy: critically damped springs and 2-D anchored zoom."""
from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication

from qmlmathplot.camera import Camera
from qmlmathplot_core.motion import (
    DampedSpring,
    critically_damped_step,
    smooth_time_for_duration,
)

W, H = 900.0, 600.0


def _size(camera: Camera) -> None:
    camera.set_viewport(W, H)


def _camera_state(camera: Camera) -> tuple[float, float, float, float]:
    xlim, ylim = camera.xlim, camera.ylim
    return xlim.x(), xlim.y(), ylim.x(), ylim.y()


def _screen_uv(camera: Camera, world_x: float, world_y: float) -> tuple[float, float]:
    xlim, ylim = camera.xlim, camera.ylim
    return (
        (world_x - xlim.x()) / (xlim.y() - xlim.x()),
        (ylim.y() - world_y) / (ylim.y() - ylim.x()),
    )


def test_critically_damped_step_is_frame_rate_independent() -> None:
    value_slow, velocity_slow = 12.0, 0.0
    value_fast, velocity_fast = 12.0, 0.0
    smooth = 0.08
    for _ in range(30):
        value_slow, velocity_slow = critically_damped_step(
            value_slow, 0.0, velocity_slow, 1.0 / 60.0, smooth
        )
    for _ in range(120):
        value_fast, velocity_fast = critically_damped_step(
            value_fast, 0.0, velocity_fast, 1.0 / 240.0, smooth
        )
    assert value_slow == pytest.approx(value_fast, rel=1e-12, abs=1e-12)
    assert velocity_slow == pytest.approx(velocity_fast, rel=1e-10, abs=1e-12)
    assert value_slow > 0.0, "critically damped motion must not overshoot its target"


def test_spring_target_updates_keep_velocity_and_snap() -> None:
    spring = DampedSpring.at(0.0)
    spring.set_target(10.0)
    spring.step(1.0 / 60.0, 0.05)
    velocity = spring.velocity
    assert velocity > 0.0
    spring.add_target(5.0)
    assert spring.velocity == velocity, "changing the target must preserve momentum"
    assert spring.step(1.0 / 60.0, 0.05)
    spring.value = spring.target - 1e-9
    spring.velocity = 0.0
    assert spring.snap_if_close(1e-6, 1e-4)
    assert spring.settled and spring.value == spring.target


def test_smooth_time_maps_duration_and_zero_is_immediate() -> None:
    assert smooth_time_for_duration(0) == 0.0
    assert smooth_time_for_duration(160) == pytest.approx(0.06752)
    assert smooth_time_for_duration(320) == pytest.approx(2 * smooth_time_for_duration(160))


def test_2d_zoom_keeps_anchor_fixed_on_every_frame(app: QApplication) -> None:
    camera = Camera()
    _size(camera)
    anchor = (0.25, 0.30)
    xlim, ylim = camera.xlim, camera.ylim
    world = (
        xlim.x() + (xlim.y() - xlim.x()) * anchor[0],
        ylim.y() - (ylim.y() - ylim.x()) * anchor[1],
    )
    camera.animationDuration = 250
    camera.animate_zoom(240.0, *anchor, W, H, camera.animationDuration)
    try:
        for _ in range(4):
            camera._motion_step(1.0 / 60.0)
            u, v = _screen_uv(camera, *world)
            assert u == pytest.approx(anchor[0], abs=1e-6)
            assert v == pytest.approx(anchor[1], abs=1e-6)
    finally:
        camera.stop_animation()


def test_2d_zoom_animation_is_frame_rate_independent(app: QApplication) -> None:
    slow, fast = Camera(), Camera()
    for camera in (slow, fast):
        _size(camera)
        camera.animationDuration = 250
        camera.animate_zoom(240.0, 0.25, 0.30, W, H, camera.animationDuration)
    try:
        for _ in range(15):
            slow._motion_step(1.0 / 60.0)
        for _ in range(60):
            fast._motion_step(1.0 / 240.0)
        assert slow.zoom == pytest.approx(fast.zoom, rel=1e-9)
        assert (slow.centre.x(), slow.centre.y()) == pytest.approx(
            (fast.centre.x(), fast.centre.y()), rel=1e-9
        )
    finally:
        slow.stop_animation()
        fast.stop_animation()


def test_2d_rapid_zoom_notches_accumulate_target(app: QApplication) -> None:
    camera = Camera()
    _size(camera)
    camera.animationDuration = 160
    before = camera.zoom
    camera.animate_zoom(120.0, 0.5, 0.5, W, H, camera.animationDuration)
    camera.animate_zoom(120.0, 0.5, 0.5, W, H, camera.animationDuration)
    try:
        for _ in range(600):
            camera._motion_step(1.0 / 60.0)
            if not camera._motion_timer.isActive():
                break
        assert not camera._motion_timer.isActive()
        assert camera.zoom == pytest.approx(before * camera.zoomStep ** 2)
    finally:
        camera.stop_animation()


def test_2d_direct_manipulation_freezes_animation(app: QApplication) -> None:
    camera = Camera()
    _size(camera)
    camera.animationDuration = 250
    camera.animate_zoom(240.0, 0.25, 0.30, W, H, camera.animationDuration)
    camera._motion_step(1.0 / 60.0)
    frozen_zoom = camera.zoom
    before = _camera_state(camera)
    camera.pan_pixels(30.0, -20.0)
    assert not camera._motion_timer.isActive()
    assert camera.zoom == frozen_zoom, "panning must freeze the in-flight zoom"
    frozen = _camera_state(camera)
    camera._motion_step(1.0 / 60.0)
    assert _camera_state(camera) == frozen, "the zoom animation kept running"
    assert frozen != before
