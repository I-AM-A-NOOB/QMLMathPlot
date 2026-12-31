"""Camera model for the 3-D view (QtCore/QtGui only, no QtQuick3D).

The model owns the orbit state (``yaw``/``pitch``/``distance``/``target``), the
viewport, cursor-anchored smooth zoom and the camera-derived scale used by the
renderer and geometry builders.  :class:`~qmlmathplot3d.curves.CurveView3D` is
constructed on demand by :meth:`curve_view`; the QML view never computes camera
maths itself.
"""
from __future__ import annotations

import math
import time

from PySide6.QtCore import Property, QCoreApplication, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QVector2D, QVector3D

from qmlmathplot_core.motion import DampedSpring, smooth_time_for_duration

from .axes import camera_axis_layout
from .curves import CurveView3D

__all__ = ["Camera3D", "HOME_YAW", "HOME_PITCH", "HOME_DISTANCE", "FOV_DEG"]

HOME_YAW = 28.0
HOME_PITCH = 24.0
HOME_DISTANCE = 9.0
FOV_DEG = 45.0
_PITCH_LIMIT = 85.0


def _vector3(value: object) -> QVector3D:
    if isinstance(value, QVector3D):
        return QVector3D(value)
    x, y, z = value  # type: ignore[misc]
    return QVector3D(float(x), float(y), float(z))


class Camera3D(QObject):
    """Orbit camera for the mathematical (z-up) 3-D scene.

    The camera state is independent of the view; the QML ``Plot3DView`` calls the
    interaction slots (``orbit_by``, ``animate_orbit``, ``pan_pixels``,
    ``animate_pan_pixels``, ``pan_view``, ``zoom_by``, ``zoom_wheel``, ``reset``) and
    reports its size through ``set_viewport``.  Keyboard tap/held steps update animation
    goals (orientation, target and distance) on the same 16 ms timer.
    """

    viewChanged = Signal()
    orientationChanged = Signal()
    projectionChanged = Signal()
    animationDurationChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._yaw = HOME_YAW
        self._pitch = HOME_PITCH
        self._distance = HOME_DISTANCE
        self._fov = FOV_DEG
        self._target = QVector3D(0.0, 0.0, 0.0)
        self._width = 900.0
        self._height = 700.0
        self._home_distance = HOME_DISTANCE
        self._animation_duration = 160
        self._zoom_timer = QTimer(self)
        self._zoom_timer.setInterval(16)
        self._zoom_timer.timeout.connect(self._animate_tick)
        self._motion_active = False
        self._motion_last = 0.0
        self._motion_width = self._width
        self._motion_height = self._height
        self._anchor_u = 0.5
        self._anchor_v = 0.5
        self._anchor_world = QVector3D(0.0, 0.0, 0.0)
        self._yaw_spring = DampedSpring.at(self._yaw)
        self._pitch_spring = DampedSpring.at(self._pitch)
        self._log_dist_base_distance = self._distance
        self._log_dist_base = math.log(self._distance)
        self._log_dist_spring = DampedSpring.at(self._log_dist_base)
        self._pan_x = DampedSpring.at(0.0)
        self._pan_y = DampedSpring.at(0.0)
        self._pan_z = DampedSpring.at(0.0)

    # ------------------------------------------------------------------ state
    def _get_yaw(self) -> float:
        return self._yaw

    def _set_yaw(self, value: float) -> None:
        yaw = float(value)
        if not math.isfinite(yaw) or yaw == self._yaw:
            return
        self._stop_timer()
        self._yaw = yaw
        self._sync_idle_motion()
        self.orientationChanged.emit()
        self.viewChanged.emit()

    yaw: float = Property(float, _get_yaw, _set_yaw, notify=orientationChanged)

    def _get_pitch(self) -> float:
        return self._pitch

    def _set_pitch(self, value: float) -> None:
        pitch = max(-_PITCH_LIMIT, min(_PITCH_LIMIT, float(value)))
        if not math.isfinite(pitch) or pitch == self._pitch:
            return
        self._stop_timer()
        self._pitch = pitch
        self._sync_idle_motion()
        self.orientationChanged.emit()
        self.viewChanged.emit()

    pitch: float = Property(float, _get_pitch, _set_pitch, notify=orientationChanged)

    def _get_distance(self) -> float:
        return self._distance

    def _set_distance(self, value: float) -> None:
        distance = float(value)
        if not math.isfinite(distance):
            return
        distance = max(1e-9, min(1e12, distance))
        if distance == self._distance:
            return
        self._stop_timer()
        self._distance = distance
        self._sync_idle_motion()
        self.projectionChanged.emit()
        self.viewChanged.emit()

    distance: float = Property(float, _get_distance, _set_distance, notify=projectionChanged)

    def _get_fov(self) -> float:
        return self._fov

    def _set_fov(self, value: float) -> None:
        fov = float(value)
        if not (10.0 <= fov <= 120.0) or fov == self._fov:
            return
        self._fov = fov
        self.projectionChanged.emit()
        self.viewChanged.emit()

    fov: float = Property(float, _get_fov, _set_fov, notify=projectionChanged)

    def _get_target(self) -> QVector3D:
        return QVector3D(self._target)

    def _set_target(self, value: object) -> None:
        target = _vector3(value)
        if target == self._target:
            return
        self._stop_timer()
        self._target = target
        self._sync_idle_motion()
        self.projectionChanged.emit()
        self.viewChanged.emit()

    target: QVector3D = Property("QVariant", _get_target, _set_target, notify=projectionChanged)

    def _get_viewport(self) -> QVector2D:
        return QVector2D(self._width, self._height)

    viewport: QVector2D = Property("QVariant", _get_viewport, notify=projectionChanged)

    def _get_animation_duration(self) -> int:
        return self._animation_duration

    def _set_animation_duration(self, value: int) -> None:
        duration = int(value)
        if duration < 0:
            raise ValueError(f"animationDuration must be >= 0, got {value!r}")
        if duration == self._animation_duration:
            return
        self._animation_duration = duration
        self.animationDurationChanged.emit()

    #: Nominal duration of a smooth move in ms; 0 makes wheel/keyboard moves immediate.
    animationDuration: int = Property(
        int,
        _get_animation_duration,
        _set_animation_duration,
        notify=animationDurationChanged,
    )

    @Slot(float, float)
    def set_viewport(self, width: float, height: float) -> None:
        """Report the logical viewport size from the QML view."""
        width = max(1.0, float(width))
        height = max(1.0, float(height))
        if (width, height) == (self._width, self._height):
            return
        self._width, self._height = width, height
        self.projectionChanged.emit()
        self.viewChanged.emit()

    # ----------------------------------------------------------- derived view
    def curve_view(self) -> CurveView3D:
        """Build the pure projection object consumed by geometry builders."""
        yaw, pitch = math.radians(self._yaw), math.radians(self._pitch)
        d = self._distance
        x = d * math.cos(pitch) * math.sin(yaw)
        y = d * math.sin(pitch)
        z = d * math.cos(pitch) * math.cos(yaw)
        tx, ty, tz = self._target.x(), self._target.y(), self._target.z()
        return CurveView3D(
            eye=(tx + x, ty - z, tz + y),
            target=(tx, ty, tz),
            fov_deg=self._fov,
            width=max(1, int(self._width)),
            height=max(1, int(self._height)),
        )

    def _get_eye(self) -> QVector3D:
        yaw, pitch = math.radians(self._yaw), math.radians(self._pitch)
        d = self._distance
        return QVector3D(
            self._target.x() + d * math.cos(pitch) * math.sin(yaw),
            self._target.y() - d * math.cos(pitch) * math.cos(yaw),
            self._target.z() + d * math.sin(pitch),
        )

    eye: QVector3D = Property(QVector3D, _get_eye, notify=viewChanged)

    def _get_scene_target(self) -> QVector3D:
        return QVector3D(self._target.x(), self._target.z(), -self._target.y())

    def _get_scene_eye(self) -> QVector3D:
        e = self._get_eye()
        return QVector3D(e.x(), e.z(), -e.y())

    def _get_euler_rotation(self) -> QVector3D:
        return QVector3D(-self._pitch, self._yaw, 0.0)

    scene_target: QVector3D = Property(QVector3D, _get_scene_target, notify=viewChanged)
    scene_eye: QVector3D = Property(QVector3D, _get_scene_eye, notify=viewChanged)
    euler_rotation: QVector3D = Property(QVector3D, _get_euler_rotation, notify=viewChanged)

    def _get_clip_near(self) -> float:
        return max(1e-7, self._distance * 1e-4)

    def _get_clip_far(self) -> float:
        return max(100.0, self._distance * 1e4)

    clip_near: float = Property(float, _get_clip_near, notify=viewChanged)
    clip_far: float = Property(float, _get_clip_far, notify=viewChanged)

    def _get_world_per_pixel(self) -> float:
        return 2.0 * self._distance * math.tan(math.radians(self._fov) * 0.5) / max(1.0, self._height)

    world_per_pixel: float = Property(float, _get_world_per_pixel, notify=projectionChanged)

    def _get_axis_extents(self) -> QVector3D:
        extents, _step = camera_axis_layout(
            self._distance, self._fov, max(1, int(self._width)), max(1, int(self._height))
        )
        return QVector3D(*extents)

    def _get_axis_step(self) -> float:
        return camera_axis_layout(
            self._distance, self._fov, max(1, int(self._width)), max(1, int(self._height))
        )[1]

    def _get_range(self) -> float:
        extents = self._get_axis_extents()
        return max(extents.x(), extents.y(), extents.z())

    axis_extents: QVector3D = Property(QVector3D, _get_axis_extents, notify=projectionChanged)
    axis_step: float = Property(float, _get_axis_step, notify=projectionChanged)
    range: float = Property(float, _get_range, notify=projectionChanged)

    # ------------------------------------------------------------ interaction
    @Slot(float, float)
    def orbit_by(self, dx: float, dy: float) -> None:
        """Orbit from a pointer drag delta in logical pixels."""
        self._stop_timer()
        yaw = self._yaw - float(dx) * 0.25
        pitch = max(-_PITCH_LIMIT, min(_PITCH_LIMIT, self._pitch + float(dy) * 0.25))
        changed = yaw != self._yaw or pitch != self._pitch
        self._yaw, self._pitch = yaw, pitch
        self._sync_idle_motion()
        if changed:
            self.orientationChanged.emit()
            self.viewChanged.emit()

    def _screen_basis(
        self, yaw: float | None = None, pitch: float | None = None
    ) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        """Screen right/up axes in the mathematical z-up coordinate system."""
        yaw = self._yaw if yaw is None else yaw
        pitch = self._pitch if pitch is None else pitch
        yaw_r, pitch_r = math.radians(yaw), math.radians(pitch)
        right = (math.cos(yaw_r), math.sin(yaw_r), 0.0)
        up = (
            -math.sin(yaw_r) * math.sin(pitch_r),
            math.cos(yaw_r) * math.sin(pitch_r),
            math.cos(pitch_r),
        )
        return right, up

    def _pan_vector(
        self,
        dx: float,
        dy: float,
        content_follows: bool,
        *,
        yaw: float | None = None,
        pitch: float | None = None,
        distance: float | None = None,
    ) -> QVector3D:
        distance = self._distance if distance is None else distance
        wpp = 2.0 * distance * math.tan(math.radians(self._fov) * 0.5) / max(
            1.0, self._height
        )
        right, up = self._screen_basis(yaw, pitch)
        # A grab-pan moves the camera opposite to horizontal mouse travel, while a
        # downward mouse delta (+dy) moves the camera along screen-up so the scene
        # follows the cursor down.  Keyboard pan moves the view in the pressed direction.
        dx_world = (-dx if content_follows else dx) * wpp
        dy_world = dy * wpp
        return QVector3D(
            dx_world * right[0] + dy_world * up[0],
            dx_world * right[1] + dy_world * up[1],
            dx_world * right[2] + dy_world * up[2],
        )

    def _anchor_offset(
        self, distance: float, yaw: float, pitch: float, u: float, v: float
    ) -> QVector3D:
        """World offset of screen point ``(u, v)`` from the camera target."""
        ux = (u - 0.5) * 2.0
        uy = (0.5 - v) * 2.0
        half_h = distance * math.tan(math.radians(self._fov) * 0.5)
        aspect = max(1.0, self._motion_width) / max(1.0, self._motion_height)
        right, up = self._screen_basis(yaw, pitch)
        return QVector3D(
            ux * half_h * aspect * right[0] + uy * half_h * up[0],
            ux * half_h * aspect * right[1] + uy * half_h * up[1],
            ux * half_h * aspect * right[2] + uy * half_h * up[2],
        )

    def _prepare_motion(self, u: float, v: float) -> None:
        """Normalise the idle state into the anchor model, or rebase the anchor to a new
        cursor while preserving the current animated state."""
        if not self._motion_active:
            self._motion_width, self._motion_height = self._width, self._height
        yaw = self._yaw_spring.value if self._motion_active else self._yaw
        pitch = self._pitch_spring.value if self._motion_active else self._pitch
        distance = (
            math.exp(self._log_dist_spring.value) if self._motion_active else self._distance
        )
        pan = QVector3D(
            self._pan_x.value if self._motion_active else 0.0,
            self._pan_y.value if self._motion_active else 0.0,
            self._pan_z.value if self._motion_active else 0.0,
        )
        offset = self._anchor_offset(distance, yaw, pitch, u, v)
        self._anchor_u, self._anchor_v = float(u), float(v)
        self._anchor_world = QVector3D(
            self._target.x() + offset.x() - pan.x(),
            self._target.y() + offset.y() - pan.y(),
            self._target.z() + offset.z() - pan.z(),
        )
        if not self._motion_active:
            self._motion_active = True
            self._yaw_spring.reset(self._yaw)
            self._pitch_spring.reset(self._pitch)
            self._log_dist_base_distance = self._distance
            self._log_dist_base = math.log(self._distance)
            self._log_dist_spring.reset(self._log_dist_base)
            self._pan_x.reset(0.0)
            self._pan_y.reset(0.0)
            self._pan_z.reset(0.0)

    def _state_from_springs(self, use_targets: bool) -> tuple[float, float, float, QVector3D]:
        if use_targets:
            yaw = self._yaw_spring.target
            pitch = self._pitch_spring.target
            log_distance = self._log_dist_spring.target
            pan = (self._pan_x.target, self._pan_y.target, self._pan_z.target)
        else:
            yaw = self._yaw_spring.value
            pitch = self._pitch_spring.value
            log_distance = self._log_dist_spring.value
            pan = (self._pan_x.value, self._pan_y.value, self._pan_z.value)
        distance = (
            self._log_dist_base_distance
            if log_distance == self._log_dist_base
            else math.exp(log_distance)
        )
        distance = max(1e-9, min(1e12, distance))
        offset = self._anchor_offset(
            distance, yaw, pitch, self._anchor_u, self._anchor_v
        )
        target = QVector3D(
            self._anchor_world.x() - offset.x() + pan[0],
            self._anchor_world.y() - offset.y() + pan[1],
            self._anchor_world.z() - offset.z() + pan[2],
        )
        return yaw, pitch, distance, target

    def _goal_state(self) -> tuple[float, float, float, QVector3D]:
        if not self._motion_active:
            return self._yaw, self._pitch, self._distance, QVector3D(self._target)
        return self._state_from_springs(True)

    def _motion_state(self) -> tuple[float, float, float, QVector3D]:
        return self._state_from_springs(False)

    def _apply_motion_state(self) -> bool:
        yaw, pitch, distance, target = self._motion_state()
        orientation_changed = yaw != self._yaw or pitch != self._pitch
        projection_changed = distance != self._distance or target != self._target
        if not orientation_changed and not projection_changed:
            return False
        if orientation_changed:
            self._yaw, self._pitch = yaw, pitch
        if projection_changed:
            self._distance = distance
            self._target = target
        if orientation_changed:
            self.orientationChanged.emit()
        if projection_changed:
            self.projectionChanged.emit()
        self.viewChanged.emit()
        return True

    def _sync_idle_motion(self) -> None:
        self._motion_active = False
        self._anchor_u = self._anchor_v = 0.5
        self._anchor_world = QVector3D(self._target)
        self._motion_width, self._motion_height = self._width, self._height
        self._yaw_spring.reset(self._yaw)
        self._pitch_spring.reset(self._pitch)
        self._log_dist_base_distance = self._distance
        self._log_dist_base = math.log(self._distance)
        self._log_dist_spring.reset(self._log_dist_base)
        self._pan_x.reset(0.0)
        self._pan_y.reset(0.0)
        self._pan_z.reset(0.0)

    def _apply_pan(self, delta: QVector3D) -> None:
        if delta.x() == 0.0 and delta.y() == 0.0 and delta.z() == 0.0:
            return
        self._target += delta
        self._sync_idle_motion()
        self.projectionChanged.emit()
        self.viewChanged.emit()

    @Slot(float, float)
    def pan_pixels(self, dx: float, dy: float) -> None:
        """Grab-the-scene pan from a pointer drag delta."""
        self.stop_animation()
        self._apply_pan(self._pan_vector(float(dx), float(dy), True))

    @Slot(float, float)
    def pan_view(self, dx: float, dy: float) -> None:
        """Keyboard pan: move the camera target in the pressed screen direction."""
        self.stop_animation()
        self._apply_pan(self._pan_vector(float(dx), float(dy), False))

    @Slot(float, float)
    def animate_orbit(self, yaw_delta: float, pitch_delta: float) -> None:
        """Smoothly rotate the view by degrees (keyboard orbit)."""
        dyaw = float(yaw_delta)
        dpitch = float(pitch_delta)
        if not math.isfinite(dyaw) or not math.isfinite(dpitch):
            return
        if not self._motion_active:
            self._prepare_motion(0.5, 0.5)
        self._yaw_spring.add_target(dyaw)
        self._pitch_spring.set_target(
            max(-_PITCH_LIMIT, min(_PITCH_LIMIT, self._pitch_spring.target + dpitch))
        )
        self._start_animation()

    @Slot(float, float)
    def animate_pan_pixels(self, dx: float, dy: float) -> None:
        """Smoothly pan the scene as if grabbed by a pointer drag (keyboard pan)."""
        dx = float(dx)
        dy = float(dy)
        if not math.isfinite(dx) or not math.isfinite(dy) or (dx == 0.0 and dy == 0.0):
            return
        if not self._motion_active:
            self._prepare_motion(0.5, 0.5)
        yaw, pitch, distance, _target = self._goal_state()
        delta = self._pan_vector(
            dx, dy, True, yaw=yaw, pitch=pitch, distance=distance
        )
        self._pan_x.add_target(delta.x())
        self._pan_y.add_target(delta.y())
        self._pan_z.add_target(delta.z())
        self._start_animation()

    def _start_animation(self) -> None:
        if self._animation_duration <= 0 or QCoreApplication.instance() is None:
            self._finish_to_goal()
        elif not self._zoom_timer.isActive():
            self._motion_last = time.monotonic()
            self._zoom_timer.start()

    def _finish_to_goal(self) -> None:
        for spring in (
            self._yaw_spring,
            self._pitch_spring,
            self._log_dist_spring,
            self._pan_x,
            self._pan_y,
            self._pan_z,
        ):
            spring.value = spring.target
            spring.velocity = 0.0
        self._apply_motion_state()
        self._finish_motion()

    def _zoom_goal(self, factor: float, anchor_u: float, anchor_v: float) -> None:
        if not math.isfinite(factor) or factor <= 0.0:
            return
        base_distance = (
            math.exp(self._log_dist_spring.target)
            if self._motion_active
            else self._distance
        )
        next_distance = base_distance * factor
        if not math.isfinite(next_distance) or next_distance <= 0.0:
            return
        next_distance = max(1e-6, min(1e12, next_distance))
        target_log = math.log(next_distance)
        if self._motion_active and target_log == self._log_dist_spring.target:
            return
        self._prepare_motion(float(anchor_u), float(anchor_v))
        self._log_dist_spring.set_target(target_log)
        self._start_animation()

    @Slot(float)
    @Slot(float, float, float)
    def zoom_by(self, factor: float, anchor_u: float = 0.5, anchor_v: float = 0.5) -> None:
        """Smoothly zoom by ``factor`` around a normalized viewport anchor."""
        self._zoom_goal(float(factor), float(anchor_u), float(anchor_v))

    @Slot(float)
    @Slot(float, float, float)
    def zoom_wheel(self, angle_delta: float, anchor_u: float = 0.5,
                   anchor_v: float = 0.5) -> None:
        """Wheel input: pixels of wheel delta mapped to the same smooth zoom."""
        self._zoom_goal(math.exp(-float(angle_delta) / 900.0), float(anchor_u), float(anchor_v))

    def _stop_timer(self) -> None:
        if self._zoom_timer.isActive():
            self._zoom_timer.stop()
        self._sync_idle_motion()

    @Slot()
    def stop_animation(self) -> None:
        """Freeze the camera at its current animated state."""
        self._stop_timer()

    def _finish_motion(self) -> None:
        if self._zoom_timer.isActive():
            self._zoom_timer.stop()
        if not self._motion_active:
            return
        self._apply_motion_state()
        self._sync_idle_motion()

    def _animate_tick(self) -> None:
        now = time.monotonic()
        dt = min(0.1, max(0.0, now - self._motion_last))
        self._motion_last = now
        if dt > 0.0:
            self._animate_step(dt)

    def _animate_step(self, dt: float = 1.0 / 60.0) -> None:
        if not self._motion_active:
            return
        smooth = smooth_time_for_duration(self._animation_duration)
        springs = (
            self._yaw_spring,
            self._pitch_spring,
            self._log_dist_spring,
            self._pan_x,
            self._pan_y,
            self._pan_z,
        )
        if smooth <= 0.0:
            for spring in springs:
                spring.value = spring.target
                spring.velocity = 0.0
        else:
            for spring in springs:
                spring.step(dt, smooth)
            self._yaw_spring.snap_if_close(1e-5, 1e-3)
            self._pitch_spring.snap_if_close(1e-5, 1e-3)
            self._log_dist_spring.snap_if_close(1e-6, 1e-4)
            for spring, ref in (
                (self._pan_x, self._anchor_world.x()),
                (self._pan_y, self._anchor_world.y()),
                (self._pan_z, self._anchor_world.z()),
            ):
                eps = 1e-8 * max(1.0, abs(ref), abs(spring.target))
                spring.snap_if_close(eps, eps * 100.0)
        self._apply_motion_state()
        if all(spring.settled for spring in springs):
            self._finish_motion()

    # ----------------------------------------------------------------- home
    def _get_home_distance(self) -> float:
        return self._home_distance

    def _set_home_distance(self, value: float) -> None:
        distance = float(value)
        if math.isfinite(distance) and distance > 0.0:
            self._home_distance = max(1e-6, min(1e12, distance))

    home_distance: float = Property(float, _get_home_distance, _set_home_distance)

    @Slot()
    def reset(self) -> None:
        """Return to the home orbit and target (QMLMathPlot camera.reset analogue)."""
        self._stop_timer()
        self._yaw = HOME_YAW
        self._pitch = HOME_PITCH
        self._distance = self._home_distance
        self._target = QVector3D(0.0, 0.0, 0.0)
        self._sync_idle_motion()
        self.orientationChanged.emit()
        self.projectionChanged.emit()
        self.viewChanged.emit()

    @Slot(float, float, float, float, float, float)
    def set_view(self, yaw: float, pitch: float, distance: float,
                 target_x: float, target_y: float, target_z: float) -> None:
        """Set orientation/distance/maths target atomically (host and test helper)."""
        self._stop_timer()
        self._yaw = float(yaw)
        self._pitch = max(-_PITCH_LIMIT, min(_PITCH_LIMIT, float(pitch)))
        self._distance = max(1e-9, min(1e12, float(distance)))
        self._target = QVector3D(float(target_x), float(target_y), float(target_z))
        self._sync_idle_motion()
        self.orientationChanged.emit()
        self.projectionChanged.emit()
        self.viewChanged.emit()
