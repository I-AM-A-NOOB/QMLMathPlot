"""Camera model for the 3-D view (QtCore/QtGui only, no QtQuick3D).

The model owns the orbit state (``yaw``/``pitch``/``distance``/``target``), the
viewport, cursor-anchored smooth zoom and the camera-derived scale used by the
renderer and geometry builders.  :class:`~qmlmathplot3d.curves.CurveView3D` is
constructed on demand by :meth:`curve_view`; the QML view never computes camera
maths itself.
"""
from __future__ import annotations

import math

from PySide6.QtCore import Property, QCoreApplication, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QVector2D, QVector3D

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
        self._goal_distance = self._distance
        self._goal_target = QVector3D(self._target)
        self._goal_yaw = self._yaw
        self._goal_pitch = self._pitch
        self._zoom_timer = QTimer(self)
        self._zoom_timer.setInterval(16)
        self._zoom_timer.timeout.connect(self._animate_step)

    # ------------------------------------------------------------------ state
    def _get_yaw(self) -> float:
        return self._yaw

    def _set_yaw(self, value: float) -> None:
        yaw = float(value)
        if not math.isfinite(yaw):
            return
        if yaw == self._yaw:
            return
        self._yaw = yaw
        self._goal_yaw = yaw
        self.orientationChanged.emit()
        self.viewChanged.emit()

    yaw: float = Property(float, _get_yaw, _set_yaw, notify=orientationChanged)

    def _get_pitch(self) -> float:
        return self._pitch

    def _set_pitch(self, value: float) -> None:
        pitch = max(-_PITCH_LIMIT, min(_PITCH_LIMIT, float(value)))
        if not math.isfinite(pitch) or pitch == self._pitch:
            return
        self._pitch = pitch
        self._goal_pitch = pitch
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
        self._goal_distance = distance
        self._goal_target = QVector3D(self._target)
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
        self._goal_target = QVector3D(target)
        self.projectionChanged.emit()
        self.viewChanged.emit()

    target: QVector3D = Property("QVariant", _get_target, _set_target, notify=projectionChanged)

    def _get_viewport(self) -> QVector2D:
        return QVector2D(self._width, self._height)

    viewport: QVector2D = Property("QVariant", _get_viewport, notify=projectionChanged)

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
        self.stop_animation()
        yaw = self._yaw - float(dx) * 0.25
        pitch = max(-_PITCH_LIMIT, min(_PITCH_LIMIT, self._pitch + float(dy) * 0.25))
        changed = yaw != self._yaw or pitch != self._pitch
        self._yaw, self._pitch = yaw, pitch
        self._goal_yaw, self._goal_pitch = yaw, pitch
        if changed:
            self.orientationChanged.emit()
            self.viewChanged.emit()

    def _screen_basis(self) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        """Screen right/up axes in the mathematical z-up coordinate system."""
        yaw, pitch = math.radians(self._yaw), math.radians(self._pitch)
        right = (math.cos(yaw), math.sin(yaw), 0.0)
        up = (
            -math.sin(yaw) * math.sin(pitch),
            math.cos(yaw) * math.sin(pitch),
            math.cos(pitch),
        )
        return right, up

    def _pan_vector(self, dx: float, dy: float, content_follows: bool) -> QVector3D:
        wpp = self._get_world_per_pixel()
        right, up = self._screen_basis()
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

    def _apply_pan(self, delta: QVector3D) -> None:
        if delta.x() == 0.0 and delta.y() == 0.0 and delta.z() == 0.0:
            return
        self._target += delta
        self._goal_target += delta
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
        self._goal_yaw += dyaw
        self._goal_pitch = max(
            -_PITCH_LIMIT, min(_PITCH_LIMIT, self._goal_pitch + dpitch)
        )
        self._start_animation()

    @Slot(float, float)
    def animate_pan_pixels(self, dx: float, dy: float) -> None:
        """Smoothly pan the scene as if grabbed by a pointer drag (keyboard pan)."""
        dx = float(dx)
        dy = float(dy)
        if not math.isfinite(dx) or not math.isfinite(dy) or (dx == 0.0 and dy == 0.0):
            return
        base = QVector3D(self._goal_target if self._zoom_timer.isActive() else self._target)
        delta = self._pan_vector(dx, dy, True)
        self._goal_target = QVector3D(
            base.x() + delta.x(),
            base.y() + delta.y(),
            base.z() + delta.z(),
        )
        self._start_animation()

    def _start_animation(self) -> None:
        if QCoreApplication.instance() is None:
            self._apply_goal()
        elif not self._zoom_timer.isActive():
            self._zoom_timer.start()

    def _apply_goal(self) -> None:
        orientation_changed = (
            self._goal_yaw != self._yaw or self._goal_pitch != self._pitch
        )
        projection_changed = (
            self._goal_distance != self._distance or self._goal_target != self._target
        )
        if not orientation_changed and not projection_changed:
            return
        self._yaw = self._goal_yaw
        self._pitch = self._goal_pitch
        self._distance = self._goal_distance
        self._target = QVector3D(self._goal_target)
        if orientation_changed:
            self.orientationChanged.emit()
        if projection_changed:
            self.projectionChanged.emit()
        self.viewChanged.emit()

    def _zoom_goal(self, factor: float, anchor_u: float, anchor_v: float) -> None:
        if not math.isfinite(factor) or factor <= 0.0:
            return
        active = self._zoom_timer.isActive()
        base_distance = self._goal_distance if active else self._distance
        base_target = QVector3D(self._goal_target if active else self._target)
        next_distance = base_distance * factor
        if not math.isfinite(next_distance) or next_distance <= 0.0:
            return
        next_distance = max(1e-6, min(1e12, next_distance))
        actual = next_distance / base_distance
        ux = (float(anchor_u) - 0.5) * 2.0
        uy = (0.5 - float(anchor_v)) * 2.0
        half_h = base_distance * math.tan(math.radians(self._fov) * 0.5)
        aspect = max(1.0, self._width) / max(1.0, self._height)
        right, up = self._screen_basis()
        ox = ux * half_h * aspect * right[0] + uy * half_h * up[0]
        oy = ux * half_h * aspect * right[1] + uy * half_h * up[1]
        oz = ux * half_h * aspect * right[2] + uy * half_h * up[2]
        shift = 1.0 - actual
        self._goal_distance = next_distance
        self._goal_target = QVector3D(
            base_target.x() + shift * ox,
            base_target.y() + shift * oy,
            base_target.z() + shift * oz,
        )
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
        self._goal_distance = self._distance
        self._goal_target = QVector3D(self._target)
        self._goal_yaw = self._yaw
        self._goal_pitch = self._pitch

    @Slot()
    def stop_animation(self) -> None:
        """Freeze the camera at its current animated state."""
        self._stop_timer()

    def _animate_step(self) -> None:
        d_dist = self._goal_distance - self._distance
        if abs(d_dist) < 0.002:
            new_distance = self._goal_distance
        else:
            new_distance = self._distance + d_dist * 0.28
        dx = self._goal_target.x() - self._target.x()
        dy = self._goal_target.y() - self._target.y()
        dz = self._goal_target.z() - self._target.z()
        if abs(dx) + abs(dy) + abs(dz) < 1e-5:
            new_target = QVector3D(self._goal_target)
        else:
            new_target = QVector3D(
                self._target.x() + dx * 0.28,
                self._target.y() + dy * 0.28,
                self._target.z() + dz * 0.28,
            )
        d_yaw = self._goal_yaw - self._yaw
        new_yaw = self._goal_yaw if abs(d_yaw) < 0.002 else self._yaw + d_yaw * 0.28
        d_pitch = self._goal_pitch - self._pitch
        if abs(d_pitch) < 0.002:
            new_pitch = self._goal_pitch
        else:
            new_pitch = self._pitch + d_pitch * 0.28
        orientation_changed = new_yaw != self._yaw or new_pitch != self._pitch
        projection_changed = new_distance != self._distance or new_target != self._target
        if orientation_changed:
            self._yaw = new_yaw
            self._pitch = new_pitch
        if projection_changed:
            self._distance = new_distance
            self._target = new_target
        if orientation_changed or projection_changed:
            if orientation_changed:
                self.orientationChanged.emit()
            if projection_changed:
                self.projectionChanged.emit()
            self.viewChanged.emit()
        if (abs(self._goal_distance - self._distance) <= 1e-6
                and abs(self._goal_target.x() - self._target.x()) <= 1e-7
                and abs(self._goal_target.y() - self._target.y()) <= 1e-7
                and abs(self._goal_target.z() - self._target.z()) <= 1e-7
                and abs(self._goal_yaw - self._yaw) <= 1e-6
                and abs(self._goal_pitch - self._pitch) <= 1e-6):
            self._stop_timer()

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
        self._goal_distance = self._distance
        self._goal_target = QVector3D(0.0, 0.0, 0.0)
        self._goal_yaw = self._yaw
        self._goal_pitch = self._pitch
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
        self._goal_distance = self._distance
        self._goal_target = QVector3D(self._target)
        self._goal_yaw = self._yaw
        self._goal_pitch = self._pitch
        self.orientationChanged.emit()
        self.projectionChanged.emit()
        self.viewChanged.emit()
