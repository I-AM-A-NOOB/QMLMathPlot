"""Camera layer: where we look at the infinite canvas, plus the nice-number tick algorithm.

The camera stores three numbers that do not depend on the widget at all — ``centre``,
``zoom`` (world units per *logical* pixel on x) and ``aspect`` (the x scale divided by the
y scale; ``1.0`` means square units). The visible range (``xlim`` / ``ylim``) is *derived*
from them and the last reported size, so resizing changes what is visible without touching
the state — which is what makes an infinite canvas cheap.
"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QVector2D

from qmlmathplot_core.motion import DampedSpring, smooth_time_for_duration

from .input import ViewInput

__all__ = ["HOME_SIZE", "HOME_VIEW", "Camera", "nice_ticks"]

#: Home view — a 12-wide, 4-tall reference range — as (xmin, xmax, ymin, ymax).
#:
#: The home is a *view*, but the camera stores scales, so the two meet at a reference size:
#: the first reported size turns the home view into scales for that widget, and the
#: constants below are only the fallback used before any size is known. With the default
#: ``aspect=1.0`` the x range stays 12 and y expands when the widget is taller than 3:1.
HOME_VIEW = (-6.0, 6.0, -2.0, 2.0)
#: Reference size for the home view (before the first ``set_viewport``).
HOME_SIZE = (900.0, 600.0)


def _pair(value: object) -> tuple[float, float]:
    """Two floats from a QVector2D, a QPointF or any 2-sequence."""
    if isinstance(value, (QVector2D,)):
        return (value.x(), value.y())
    x, y = value  # type: ignore[misc]  # documented: any pair-like value
    return (float(x), float(y))


def nice_ticks(lo: float, hi: float, target: int = 8) -> list[tuple[float, str]]:
    """Ticks covering ``[lo, hi]`` at nice-number steps (1/2/5 x 10^n), about ``target`` of
    them, as ``(value, label)``.

    Pure and Qt-free: the tick values are decided once per camera change (not per frame) and
    QML only positions the labels it is given.
    """
    if not hi > lo or target < 1:
        return []
    raw = (hi - lo) / target
    magnitude = 10.0 ** math.floor(math.log10(raw))
    for multiple in (1.0, 2.0, 5.0, 10.0):
        if raw <= multiple * magnitude:
            step = multiple * magnitude
            break
    else:  # pragma: no cover - the 10.0 branch always matches
        step = 10.0 * magnitude

    decimals = max(0, -math.floor(math.log10(step) + 1e-9))
    first = math.ceil(lo / step - 1e-9) * step
    out: list[tuple[float, str]] = []
    for i in range(int(math.floor((hi - first) / step + 1e-9)) + 1):
        # Round to the step's own precision: repeated addition accumulates noise (0.6000000000000001)
        # and the label would then disagree with the position.
        value = round(first + i * step, decimals)
        if abs(value) < step * 1e-6:
            value = 0.0                       # no "-0" labels
        out.append((value, _tick_label(value, step, decimals)))
    return out


def _tick_label(value: float, step: float, decimals: int) -> str:
    if abs(value) >= 1e7 or (value != 0.0 and abs(step) < 1e-7):
        return f"{value:g}"
    return f"{value:.{decimals}f}"


def _qml_pairs(ticks: list[tuple[float, str]]) -> list[list[float | str]]:
    """Ticks as two-element *lists* for QML: a Python tuple crosses a QVariant as an opaque
    value (QML cannot index it), so the pairs have to be lists to be readable there."""
    return [[value, label] for value, label in ticks]


class Camera(QObject):
    """The view onto the infinite canvas: centre, zoom (units per logical pixel) and aspect.

    ``aspect`` is the x scale divided by the y scale, so ``1.0`` means square units (a world
    circle is drawn round); it is always a positive number.
    """

    viewChanged = Signal()
    aspectChanged = Signal()
    ticksChanged = Signal()
    zoomStepChanged = Signal()
    panEnabledChanged = Signal()
    zoomEnabledChanged = Signal()
    animationDurationChanged = Signal()

    #: Scale limits (world units per pixel), to keep panning/zooming reversible.
    MIN_SCALE = 1e-12
    MAX_SCALE = 1e12

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._centre = QVector2D(0.0, 0.0)
        self._zoom = (HOME_VIEW[1] - HOME_VIEW[0]) / HOME_SIZE[0]
        self._aspect = 1.0
        self._size: tuple[float, float] | None = None
        # True while the home *view* has not been resolved for a real size: the first report
        # then sets the scales from it, so a window opened at any size shows the home window.
        self._home = True
        self._zoom_step = 0.9
        self._pan_enabled = True
        self._zoom_enabled = True
        self._ticks_key: tuple[float, float, float, float] | None = None
        self._ticks_x: list[tuple[float, str]] = []
        self._ticks_y: list[tuple[float, str]] = []
        self._ticks_x_qml: list[list[float | str]] = []
        self._ticks_y_qml: list[list[float | str]] = []
        self._input = ViewInput(self)
        self._animation_duration = 160
        # One motion controller drives every animated move (wheel, keyboard). Drags and touch
        # gestures are direct manipulation and bypass it.  The state is parameterised around
        # a screen anchor: zoom changes only log(scale) while the centre is derived from the
        # anchor, so the world point under the cursor stays fixed on every frame.
        self._motion_timer = QTimer(self)
        self._motion_timer.setInterval(16)
        self._motion_timer.timeout.connect(self._motion_tick)
        self._motion_active = False
        self._motion_last = 0.0
        self._motion_width = 0.0
        self._motion_height = 0.0
        self._anchor_u = 0.5
        self._anchor_v = 0.5
        self._anchor_world_x = 0.0
        self._anchor_world_y = 0.0
        self._zoom_spring = DampedSpring.at(math.log(self._zoom))
        self._pan_x = DampedSpring.at(0.0)
        self._pan_y = DampedSpring.at(0.0)

    # ------------------------------------------------------------- state
    def _get_centre(self) -> QVector2D:
        return QVector2D(self._centre)

    def _set_centre(self, value: object) -> None:
        x, y = _pair(value)
        if (x, y) == (self._centre.x(), self._centre.y()):
            return
        self._stop_animation()
        self._centre = QVector2D(x, y)
        self._home = False
        self._view_changed()

    # "QVariant" rather than QVector2D so a plain ``(x, y)`` from Python is accepted too.
    centre: QVector2D = Property("QVariant", _get_centre, _set_centre, notify=viewChanged)

    def _get_zoom(self) -> float:
        return self._zoom

    def _set_zoom(self, value: float) -> None:
        self._scale_to(float(value))

    zoom: float = Property(float, _get_zoom, _set_zoom, notify=viewChanged)

    def _get_aspect(self) -> float:
        return self._aspect

    def _set_aspect(self, value: float) -> None:
        try:
            aspect = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"aspect must be a positive number, got {value!r}") from None
        if not aspect > 0:
            raise ValueError(f"aspect must be positive, got {value!r}")
        if aspect == self._aspect:
            return
        self._stop_animation()
        old_y = self.scale_y
        self._aspect = aspect
        self._home = False
        # Expand, never crop: a numeric aspect may only show *more* than was visible.
        self._scale_to(max(self._zoom, aspect * old_y))
        self.aspectChanged.emit()
        self._view_changed()

    aspect: float = Property(float, _get_aspect, _set_aspect, notify=aspectChanged)

    def _get_scale_x(self) -> float:
        return self._zoom

    def _get_scale_y(self) -> float:
        return self._zoom / self._aspect

    scale_x: float = Property(float, _get_scale_x, notify=viewChanged)
    scale_y: float = Property(float, _get_scale_y, notify=viewChanged)

    def _scale_to(self, value: float) -> None:
        """Set the x scale; the y scale follows from ``aspect``."""
        value = min(max(value, self.MIN_SCALE), self.MAX_SCALE)
        if value == self._zoom:
            return
        self._stop_animation()
        self._zoom = value
        self._home = False
        self._view_changed()

    # ------------------------------------------------------- derived ranges
    def _effective_size(self) -> tuple[float, float]:
        """Size used for the derived ranges: the last reported one, or the reference."""
        return self._size if self._size is not None else HOME_SIZE

    def _get_xlim(self) -> QVector2D:
        width, _ = self._effective_size()
        half = 0.5 * width * self.scale_x
        return QVector2D(self._centre.x() - half, self._centre.x() + half)

    def _set_xlim(self, value: object) -> None:
        lo, hi = _pair(value)
        width, _ = self._effective_size()
        if not hi > lo or width <= 0:
            return
        self._stop_animation()
        self._centre = QVector2D(0.5 * (lo + hi), self._centre.y())
        self._scale_to((hi - lo) / width)

    def _get_ylim(self) -> QVector2D:
        _, height = self._effective_size()
        half = 0.5 * height * self.scale_y
        return QVector2D(self._centre.y() - half, self._centre.y() + half)

    def _set_ylim(self, value: object) -> None:
        lo, hi = _pair(value)
        _, height = self._effective_size()
        if not hi > lo or height <= 0:
            return
        self._stop_animation()
        self._centre = QVector2D(self._centre.x(), 0.5 * (lo + hi))
        self._scale_to((hi - lo) / height * self._aspect)

    xlim: QVector2D = Property("QVariant", _get_xlim, _set_xlim, notify=viewChanged)
    ylim: QVector2D = Property("QVariant", _get_ylim, _set_ylim, notify=viewChanged)

    def _get_viewport(self) -> QVector2D:
        width, height = self._effective_size()
        return QVector2D(width, height)

    #: Last reported size in logical pixels (the reference size before the first report).
    viewport: QVector2D = Property("QVariant", _get_viewport, notify=viewChanged)

    # --------------------------------------------------------------- ticks
    def _ensure_ticks(self) -> None:
        """Recompute both axes once per distinct view; the two properties share the result."""
        xlim, ylim = self._get_xlim(), self._get_ylim()
        key = (xlim.x(), xlim.y(), ylim.x(), ylim.y())
        if key == self._ticks_key:
            return
        self._ticks_key = key
        self._ticks_x = nice_ticks(xlim.x(), xlim.y())
        self._ticks_y = nice_ticks(ylim.x(), ylim.y())
        self._ticks_x_qml = _qml_pairs(self._ticks_x)
        self._ticks_y_qml = _qml_pairs(self._ticks_y)

    def tick_values(self) -> tuple[list[tuple[float, str]], list[tuple[float, str]]]:
        """Ticks for both axes of the visible range, as ``(value, label)`` pairs."""
        self._ensure_ticks()
        return self._ticks_x, self._ticks_y

    def _get_ticks_x(self) -> list[list[float | str]]:
        self._ensure_ticks()
        return self._ticks_x_qml

    def _get_ticks_y(self) -> list[list[float | str]]:
        self._ensure_ticks()
        return self._ticks_y_qml

    ticks_x: list[tuple[float, str]] = Property("QVariant", _get_ticks_x, notify=ticksChanged)
    ticks_y: list[tuple[float, str]] = Property("QVariant", _get_ticks_y, notify=ticksChanged)

    # ----------------------------------------------------------- behaviour
    def _get_zoom_step(self) -> float:
        return self._zoom_step

    def _set_zoom_step(self, value: float) -> None:
        value = float(value)
        if not 0.0 < value < 1.0:
            raise ValueError(f"zoomStep must be in (0, 1), got {value!r}")
        if value == self._zoom_step:
            return
        self._zoom_step = value
        self.zoomStepChanged.emit()

    #: Scale factor of one wheel notch (0.9 = 10% closer per notch).
    zoomStep: float = Property(float, _get_zoom_step, _set_zoom_step, notify=zoomStepChanged)

    def _get_pan_enabled(self) -> bool:
        return self._pan_enabled

    def _set_pan_enabled(self, value: bool) -> None:
        value = bool(value)
        if value == self._pan_enabled:
            return
        self._pan_enabled = value
        self.panEnabledChanged.emit()

    panEnabled: bool = Property(bool, _get_pan_enabled, _set_pan_enabled, notify=panEnabledChanged)

    def _get_zoom_enabled(self) -> bool:
        return self._zoom_enabled

    def _set_zoom_enabled(self, value: bool) -> None:
        value = bool(value)
        if value == self._zoom_enabled:
            return
        self._zoom_enabled = value
        self.zoomEnabledChanged.emit()

    zoomEnabled: bool = Property(
        bool, _get_zoom_enabled, _set_zoom_enabled, notify=zoomEnabledChanged
    )

    def _get_input(self) -> ViewInput:
        return self._input

    #: Keyboard bindings, focus switch and pan step (see :class:`ViewInput`).
    input: ViewInput = Property(ViewInput, _get_input, constant=True)

    def _get_animation_duration(self) -> int:
        return self._animation_duration

    def _set_animation_duration(self, value: int) -> None:
        value = int(value)
        if value < 0:
            raise ValueError(f"animationDuration must be >= 0, got {value!r}")
        if value == self._animation_duration:
            return
        self._animation_duration = value
        self.animationDurationChanged.emit()

    #: Duration of a wheel/keyboard camera move in ms; 0 disables the animation.
    animationDuration: int = Property(
        int, _get_animation_duration, _set_animation_duration, notify=animationDurationChanged
    )

    # --------------------------------------------------------------- animation
    def _state(self) -> tuple[float, float, float, float]:
        return (self._centre.x(), self._centre.y(), self._zoom, self._get_scale_y())

    def _clamp_state(
        self, centre_x: float, centre_y: float, scale_x: float, scale_y: float
    ) -> tuple[float, float, float, float]:
        return (
            float(centre_x),
            float(centre_y),
            min(max(float(scale_x), self.MIN_SCALE), self.MAX_SCALE),
            min(max(float(scale_y), self.MIN_SCALE), self.MAX_SCALE),
        )

    def _apply_view(
        self, centre_x: float, centre_y: float, scale_x: float, scale_y: float
    ) -> None:
        """Apply a state without stopping the animation that produced it."""
        centre_x, centre_y, scale_x, scale_y = self._clamp_state(
            centre_x, centre_y, scale_x, scale_y
        )
        if (centre_x, centre_y, scale_x, scale_y) == self._state():
            return
        self._centre = QVector2D(centre_x, centre_y)
        self._zoom = scale_x
        self._home = False
        self._view_changed()

    def _zoom_offset(
        self, u: float, v: float, scale_x: float, width: float, height: float
    ) -> tuple[float, float]:
        """World-space offset of screen point ``(u, v)`` from the canvas centre."""
        if width <= 0.0 or height <= 0.0:
            return 0.0, 0.0
        scale_y = scale_x / self._aspect
        return (u - 0.5) * width * scale_x, (0.5 - v) * height * scale_y

    def _motion_size(self, width: float, height: float) -> tuple[float, float]:
        if width > 0.0 and height > 0.0:
            return float(width), float(height)
        return self._effective_size()

    def _prepare_motion(self, u: float, v: float, width: float, height: float) -> None:
        """Normalise the idle state into the anchor model, or rebase the anchor to a new
        cursor while preserving the current animated state."""
        w, h = self._motion_size(width, height)
        scale = math.exp(self._zoom_spring.value) if self._motion_active else self._zoom
        pan_x = self._pan_x.value if self._motion_active else 0.0
        pan_y = self._pan_y.value if self._motion_active else 0.0
        ox, oy = self._zoom_offset(u, v, scale, w, h)
        self._anchor_u, self._anchor_v = float(u), float(v)
        self._anchor_world_x = self._centre.x() + ox - pan_x
        self._anchor_world_y = self._centre.y() + oy - pan_y
        self._motion_width, self._motion_height = w, h
        if not self._motion_active:
            self._motion_active = True
            self._zoom_spring.reset(math.log(self._zoom))
            self._pan_x.reset(0.0)
            self._pan_y.reset(0.0)

    def _goal_state(self) -> tuple[float, float, float, float]:
        """The state an in-flight move is heading for (target accumulation)."""
        if not self._motion_active:
            return self._state()
        scale = min(max(math.exp(self._zoom_spring.target), self.MIN_SCALE), self.MAX_SCALE)
        ox, oy = self._zoom_offset(
            self._anchor_u, self._anchor_v, scale, self._motion_width, self._motion_height
        )
        cx = self._anchor_world_x - ox + self._pan_x.target
        cy = self._anchor_world_y - oy + self._pan_y.target
        return self._clamp_state(cx, cy, scale, scale / self._aspect)

    def _motion_state(self) -> tuple[float, float, float, float]:
        scale = min(max(math.exp(self._zoom_spring.value), self.MIN_SCALE), self.MAX_SCALE)
        ox, oy = self._zoom_offset(
            self._anchor_u, self._anchor_v, scale, self._motion_width, self._motion_height
        )
        cx = self._anchor_world_x - ox + self._pan_x.value
        cy = self._anchor_world_y - oy + self._pan_y.value
        return cx, cy, scale, scale / self._aspect

    def _start_motion(self) -> None:
        self._motion_last = time.monotonic()
        if not self._motion_timer.isActive():
            self._motion_timer.start()

    def _finish_motion(self) -> None:
        if self._motion_timer.isActive():
            self._motion_timer.stop()
        if not self._motion_active:
            return
        self._apply_view(*self._motion_state())
        self._motion_active = False
        self._anchor_u = self._anchor_v = 0.5
        self._anchor_world_x = self._centre.x()
        self._anchor_world_y = self._centre.y()
        self._zoom_spring.reset(math.log(self._zoom))
        self._pan_x.reset(0.0)
        self._pan_y.reset(0.0)

    def _motion_step(self, dt: float) -> None:
        if not self._motion_active:
            return
        smooth = smooth_time_for_duration(self._animation_duration)
        if smooth <= 0.0:
            self._zoom_spring.value = self._zoom_spring.target
            self._pan_x.value = self._pan_x.target
            self._pan_y.value = self._pan_y.target
            self._zoom_spring.velocity = 0.0
            self._pan_x.velocity = 0.0
            self._pan_y.velocity = 0.0
        else:
            self._zoom_spring.step(dt, smooth)
            self._pan_x.step(dt, smooth)
            self._pan_y.step(dt, smooth)
            self._zoom_spring.snap_if_close(1e-6, 1e-4)
            for spring, ref in (
                (self._pan_x, self._anchor_world_x),
                (self._pan_y, self._anchor_world_y),
            ):
                eps = 1e-8 * max(1.0, abs(ref), abs(spring.target))
                spring.snap_if_close(eps, eps * 100.0)
        self._apply_view(*self._motion_state())
        if (self._zoom_spring.settled
                and self._pan_x.settled and self._pan_y.settled):
            self._finish_motion()

    def _motion_tick(self) -> None:
        now = time.monotonic()
        dt = min(0.1, max(0.0, now - self._motion_last))
        self._motion_last = now
        if dt > 0.0:
            self._motion_step(dt)

    def _stop_animation(self) -> None:
        if self._motion_timer.isActive():
            self._motion_timer.stop()
        if self._motion_active:
            self._motion_active = False
            self._anchor_u = self._anchor_v = 0.5
            self._anchor_world_x = self._centre.x()
            self._anchor_world_y = self._centre.y()
            self._zoom_spring.reset(math.log(self._zoom))
            self._pan_x.reset(0.0)
            self._pan_y.reset(0.0)

    @Slot()
    def stop_animation(self) -> None:
        """Freeze the camera at its current animated state (called on direct manipulation)."""
        self._stop_animation()

    def _zoom_state(
        self,
        base: tuple[float, float, float, float],
        factor: float,
        u: float,
        v: float,
        width: float,
        height: float,
    ) -> tuple[float, float, float, float]:
        """The state after scaling ``base`` by ``factor`` with (u, v) held fixed."""
        bx, by, bsx, bsy = base
        tsx = min(max(bsx * factor, self.MIN_SCALE), self.MAX_SCALE)
        tsy = tsx / self._aspect
        if width > 0 and height > 0:
            anchor_x = bx + (u - 0.5) * width * bsx
            anchor_y = by + (0.5 - v) * height * bsy
            tx = anchor_x - (u - 0.5) * width * tsx
            ty = anchor_y - (0.5 - v) * height * tsy
        else:
            tx, ty = bx, by
        return self._clamp_state(tx, ty, tsx, tsy)

    @Slot(float, float, float, float, float)
    def zoom_at(self, factor: float, u: float, v: float, width: float, height: float) -> None:
        """Magnify the view by ``factor`` (>1 closer, <1 farther) with (u, v) held fixed.

        The primitive behind a pinch: the gesture supplies the incremental magnification.
        """
        factor = float(factor)
        if not self._zoom_enabled or factor <= 0.0 or factor == 1.0:
            return
        self._stop_animation()
        self._apply_view(*self._zoom_state(self._state(), 1.0 / factor, u, v, width, height))

    @Slot(float, float, float, float, float, int)
    def animate_zoom(
        self, delta: float, u: float, v: float, width: float, height: float, duration: int
    ) -> None:
        """Animate one wheel/keyboard zoom step (``delta`` wheel units, 120 = one notch)."""
        if not self._zoom_enabled or delta == 0:
            return
        factor = self._zoom_step ** (float(delta) / 120.0)
        if duration <= 0:
            goal = self._zoom_state(self._goal_state(), factor, u, v, width, height)
            self._stop_animation()
            self._apply_view(*goal)
            return
        was_active = self._motion_active
        self._prepare_motion(u, v, width, height)
        previous = self._zoom_spring.target
        target_scale = min(
            max(math.exp(previous) * factor, self.MIN_SCALE), self.MAX_SCALE
        )
        target = math.log(target_scale)
        if target == previous:
            if not was_active:
                self._stop_animation()
            return
        self._zoom_spring.set_target(target)
        self._start_motion()

    @Slot(float, float, int)
    def animate_pan(self, dx: float, dy: float, duration: int) -> None:
        """Animate a pan by a pixel displacement (screen y points down)."""
        dx = float(dx)
        dy = float(dy)
        if not self._pan_enabled or (dx == 0.0 and dy == 0.0):
            return
        if duration <= 0:
            bx, by, bsx, bsy = self._goal_state()
            self._stop_animation()
            self._apply_view(bx - dx * bsx, by + dy * bsy, bsx, bsy)
            return
        if not self._motion_active:
            self._prepare_motion(0.5, 0.5, *self._effective_size())
        _, _, bsx, bsy = self._goal_state()
        self._pan_x.add_target(-dx * bsx)
        self._pan_y.add_target(dy * bsy)
        self._start_motion()

    def _view_changed(self) -> None:
        previous_key = self._ticks_key
        previous_x, previous_y = self._ticks_x, self._ticks_y
        self._ensure_ticks()
        self.viewChanged.emit()
        # During a pan the tick labels usually stay the same; re-emitting TicksChanged would
        # rebuild QML's tick Repeaters every frame for identical rows.
        if (previous_key is None
                or previous_x != self._ticks_x
                or previous_y != self._ticks_y):
            self.ticksChanged.emit()

    @Slot(float, float, float, float)
    def set_view(self, centre_x: float, centre_y: float, scale_x: float, scale_y: float) -> None:
        """Set the centre and *both* scales at once (world units per logical pixel).

        The camera normally derives the y scale from ``aspect``; this is the primitive for a
        caller that has two scales in hand — the exporter borrowing the camera for a render,
        and restoring it afterwards. The pair re-derives ``aspect`` so both scales are exactly
        as asked.
        """
        self._stop_animation()
        scale_x = min(max(float(scale_x), self.MIN_SCALE), self.MAX_SCALE)
        scale_y = min(max(float(scale_y), self.MIN_SCALE), self.MAX_SCALE)
        self._centre = QVector2D(float(centre_x), float(centre_y))
        self._zoom = scale_x
        aspect = scale_x / scale_y
        if aspect != self._aspect:
            self._aspect = aspect
            self.aspectChanged.emit()
        self._home = False
        self._view_changed()

    # --------------------------------------------------------------- slots
    @Slot(float, float)
    def set_viewport(self, width: float, height: float) -> None:
        """Record the widget size (logical pixels) — used by the derived ranges only.

        Drawing never depends on it: the shader derives its mapping from the camera and its
        own size. The first report resolves the home view (see ``HOME_VIEW``); later reports
        keep the scales, so nothing zooms while a window or a splitter is dragged.
        """
        if width <= 0 or height <= 0:
            return
        size = (float(width), float(height))
        if size == self._size:
            return
        self._stop_animation()
        self._size = size
        self._resolve_home()
        self._view_changed()

    def _resolve_home(self) -> None:
        """Turn the home view into scales for the known size (once, while still at home)."""
        if not self._home:
            return
        width, height = self._effective_size()
        x_scale = (HOME_VIEW[1] - HOME_VIEW[0]) / width
        y_scale = (HOME_VIEW[3] - HOME_VIEW[2]) / height
        self._zoom = max(x_scale, self._aspect * y_scale)   # expand, never crop
        if self._size is not None:
            self._home = False

    @Slot(float, float, float, float, float)
    def zoom_by(self, delta: float, u: float, v: float, width: float, height: float) -> None:
        """Zoom by ``delta`` wheel units (120 = one notch), anchored at the normalised
        cursor position ``(u, v)`` of a ``width`` x ``height`` viewport.

        The factor depends only on ``delta``, so scrolling up and down at the same position
        are exact inverses; the world point under the cursor stays put.
        """
        if not self._zoom_enabled or delta == 0:
            return
        factor = self._zoom_step ** (float(delta) / 120.0)
        self._stop_animation()
        self._apply_view(*self._zoom_state(self._state(), factor, u, v, width, height))

    @Slot(float, float)
    def pan_pixels(self, dx: float, dy: float) -> None:
        """Pan by a pixel displacement (screen y points down, world y points up)."""
        if not self._pan_enabled or (dx == 0.0 and dy == 0.0):
            return
        self._stop_animation()
        cx, cy, sx, sy = self._state()
        self._apply_view(cx - dx * sx, cy + dy * sy, sx, sy)

    @Slot()
    def reset(self) -> None:
        """Back to the home view (centre and scales as the camera was configured)."""
        self._stop_animation()
        self._centre = QVector2D(0.0, 0.0)
        self._home = True
        self._resolve_home()
        self._view_changed()
