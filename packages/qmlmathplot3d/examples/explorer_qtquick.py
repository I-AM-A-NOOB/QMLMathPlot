"""Qt Quick 3D explorer demo: expression input, adaptive surface quality, orbit camera.

Run:
    uv run python packages/qmlmathplot3d/examples/explorer_qtquick.py

The demo uses SymPy only in the host process to turn the text expression into a Python
callable; the library itself still consumes geometry/Program data and does not parse text.
"""
from __future__ import annotations

import math
import sys
import time
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from qmlmathplot3d import (
    CURVE_TUBE_SIDES,
    AdaptiveSurfaceBuilder,
    CurveView3D,
    ParametricSurfaceBuilder,
    SurfaceMesh,
    adaptive_parametric_surface,
    adaptive_surface,
    axes_labels,
    axes_meshes,
    axis_ticks_meshes,
    camera_axis_layout,
    circle_operations,
    clip_mesh,
    clip_operations,
    cone_mesh,
    cylinder_mesh,
    ellipse_operations,
    ellipsoid_mesh,
    grid_mesh,
    hyperbola_operations,
    hyperboloid_mesh,
    implicit_resolution,
    implicit_surface,
    implicit_wireframe_mesh,
    parabola_operations,
    parabolic_cylinder_mesh,
    paraboloid_mesh,
    planes_mesh,
    plot_curve3d,
    regular_parametric_surface,
    regular_surface,
    sphere_mesh,
    symmetric_eigen_3x3,
    themes,
    transform_mesh,
    tube_mesh,
    uniform_wireframe_mesh,
    wireframe_mesh,
)
from qmlmathplot3d.qtquick3d import SurfaceGeometry


def _uniform_parameter_lines(lo: float, hi: float, step: float) -> tuple[float, ...]:
    """Uniform wireframe lines aligned to the 1/2/5 axis-tick grid."""
    if not math.isfinite(step) or step <= 0.0 or hi <= lo:
        return ()
    eps = step * 1e-9
    k0 = math.ceil((lo - eps) / step)
    k1 = math.floor((hi + eps) / step)
    values = tuple(
        float(k * step) for k in range(k0, k1 + 1)
        if lo - eps <= k * step <= hi + eps
    )
    return values or (0.5 * (lo + hi),)


def _auto_curve_t_range(fn, extents: tuple[float, float, float],
                         fallback: tuple[float, float] = (-2.0 * math.pi, 2.0 * math.pi),
                         samples: int = 512,
                         center: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> tuple[float, float]:
    """Choose a parameter window for the demo's curve from the visible clipping box.

    GeoGebra takes the clipping-cube range for ``GeoFunction`` curves; a parametric
    curve has an explicit parameter interval, but this explorer does not spell one out.
    Open curves (a coordinate grows with t) get the t interval that stays inside the
    visible x/y/z range, but never expand outside the bounded fallback interval.  GGB's
    ``Curve`` command always carries an explicit parameter interval; expanding the range
    with zoom (the earlier ±25 helix window at the default view) multiplied the sample and
    triangle counts without showing anything new.
    """
    ex, ey, ez = extents
    cx, cy, cz = center
    scale = max(ex, ey, ez, 1.0)
    limit = max(2.0 * math.pi, 32.0 * scale)

    def point(t: float):
        try:
            p = fn(t)
            v = (float(p[0]), float(p[1]), float(p[2]))
        except Exception:
            return None
        return v if all(math.isfinite(c) for c in v) else None

    def inside(p, margin: float = 1.05) -> bool:
        return (p is not None and abs(p[0] - cx) <= ex * margin
                and abs(p[1] - cy) <= ey * margin and abs(p[2] - cz) <= ez * margin)

    fallback_lo, fallback_hi = fallback
    p0 = point(0.0)
    p_hi, p_lo = point(limit), point(-limit)
    if p0 is None or p_hi is None or p_lo is None:
        return fallback
    # Bounded/periodic curves (circle, Lissajous, ...) keep the explicit fallback interval.
    if max(abs(p_hi[i] - p0[i]) for i in range(3)) <= 0.5 * scale and max(abs(p_lo[i] - p0[i]) for i in range(3)) <= 0.5 * scale:
        return fallback

    step = 2.0 * limit / samples
    values = []
    for i in range(samples + 1):
        t = -limit + i * step
        values.append(inside(point(t)))
    if all(values):
        return fallback
    center = samples // 2
    if values[center]:
        left = center
        while left > 0 and values[left - 1]:
            left -= 1
        right = center
        while right < samples and values[right + 1]:
            right += 1
        lo, hi = -limit + left * step, -limit + right * step
        lo = max(lo, fallback_lo)
        hi = min(hi, fallback_hi)
        return (lo, hi) if hi - lo >= 4.0 * step else fallback
    # The origin need not be visible; use the longest visible run.
    best = None
    run = None
    for i, ok in enumerate(values + [False]):
        if ok and run is None:
            run = i
        elif not ok and run is not None:
            if best is None or i - run > best[1] - best[0]:
                best = (run, i - 1)
            run = None
    if best is None:
        return fallback
    lo, hi = -limit + best[0] * step, -limit + best[1] * step
    lo = max(lo, fallback_lo)
    hi = min(hi, fallback_hi)
    return (lo, hi) if hi - lo >= 4.0 * step else fallback


class SurfaceExplorer(QObject):
    expressionChanged = Signal()
    modeChanged = Signal()
    errorChanged = Signal()
    toleranceChanged = Signal()
    maxDepthChanged = Signal()
    resolutionChanged = Signal()
    statsChanged = Signal()
    rangeChanged = Signal()
    labelsChanged = Signal()
    cameraDistanceChanged = Signal()
    curveRangeChanged = Signal()
    parametricRangeChanged = Signal()
    themeChanged = Signal()
    styleChanged = Signal()
    wireframeChanged = Signal()

    def __init__(self, geometry: SurfaceGeometry, *, grid_geometry: SurfaceGeometry | None = None,
                 axis_geometries: dict[str, SurfaceGeometry] | None = None,
                 tick_geometries: dict[str, SurfaceGeometry] | None = None,
                 wire_geometry: SurfaceGeometry | None = None,
                 async_refine: bool = False,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._geometry = geometry
        self._grid_geometry = grid_geometry
        self._wire_geometry = wire_geometry
        self._wireframe_visible = False
        self._wire_mesh = None
        self._axis_geometries = axis_geometries or {}
        self._tick_geometries = tick_geometries or {}
        self._labels: list[dict[str, object]] = []
        self._theme = "default"
        self._style: dict[str, object] = themes.defaults()
        self._style.update(themes.resolve("default"))
        self._extent = 0.0
        self._step = 0.0
        self._wire_step = 0.0
        self._camera_distance = 9.0
        self._yaw = 28.0
        self._pitch = 24.0
        self._view_distance = 9.0
        self._target: tuple[float, float, float] = (0.0, 0.0, 0.0)
        self._view_width = 900.0
        self._view_height = 700.0
        self._mesh = None
        self._layout: tuple[tuple[float, float, float], float] | None = None
        self._mode = "surface"
        self._expression = "sin(x) * cos(y)"
        self._error = ""
        self._tolerance = 1.5
        self._max_depth = 7
        self._resolution = 25
        # Optional explicit parameter interval for curve mode (GGB Curve() always
        # carries one); None means the bounded auto window below.
        self._curve_t_min: float | None = None
        self._curve_t_max: float | None = None
        self._param_u_min: float | None = None
        self._param_u_max: float | None = None
        self._param_v_min: float | None = None
        self._param_v_max: float | None = None
        self._vertices = 0
        self._triangles = 0
        self._build_ms = 0.0
        self._needs_refine = False
        self._callable_key: tuple[str, str] | None = None
        self._callable = None
        self._quadric_key: str | None = None
        self._quadric: tuple | None = None
        self._async_refine = bool(async_refine)
        self._last_live_mesh = 0.0
        self._builder: AdaptiveSurfaceBuilder | ParametricSurfaceBuilder | None = None
        self._refine_compute_ms = 0.0
        self._refine_timer = QTimer(self)
        self._refine_timer.setInterval(1)
        self._refine_timer.timeout.connect(self._refine_step)

    @Property(str, notify=expressionChanged)
    def expression(self) -> str:
        return self._expression

    @Property(str, notify=modeChanged)
    def mode(self) -> str:
        return self._mode

    @Property("QVariant", notify=curveRangeChanged)
    def curveTMin(self) -> float | None:
        """Explicit curve parameter minimum, or null for the bounded auto window."""
        return self._curve_t_min

    @Property("QVariant", notify=curveRangeChanged)
    def curveTMax(self) -> float | None:
        """Explicit curve parameter maximum, or null for the bounded auto window."""
        return self._curve_t_max

    @Property("QVariant", notify=parametricRangeChanged)
    def paramUMin(self) -> float | None:
        """Explicit parametric-surface u minimum, or null for the default ``-π``."""
        return self._param_u_min

    @Property("QVariant", notify=parametricRangeChanged)
    def paramUMax(self) -> float | None:
        """Explicit parametric-surface u maximum, or null for the default ``π``."""
        return self._param_u_max

    @Property("QVariant", notify=parametricRangeChanged)
    def paramVMin(self) -> float | None:
        """Explicit parametric-surface v minimum, or null for the default ``-π``."""
        return self._param_v_min

    @Property("QVariant", notify=parametricRangeChanged)
    def paramVMax(self) -> float | None:
        """Explicit parametric-surface v maximum, or null for the default ``π``."""
        return self._param_v_max

    @staticmethod
    def _parse_curve_bound_text(text: str) -> float | None:
        value = text.strip()
        if not value or value.lower() == "auto":
            return None
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("t bounds must be finite")
        return number

    @staticmethod
    def _validate_curve_bounds(lo: float | None, hi: float | None) -> tuple[float | None, float | None]:
        if lo is None and hi is None:
            return None, None
        if lo is None or hi is None:
            raise ValueError("enter both t min and t max, or leave both blank for auto")
        if not (math.isfinite(lo) and math.isfinite(hi)):
            raise ValueError("t bounds must be finite")
        if lo >= hi:
            raise ValueError("t min must be less than t max")
        return float(lo), float(hi)

    def _apply_curve_bounds(self, lo: float | None, hi: float | None) -> bool:
        lo, hi = self._validate_curve_bounds(lo, hi)
        if (lo, hi) == (self._curve_t_min, self._curve_t_max):
            return False
        self._curve_t_min, self._curve_t_max = lo, hi
        self.curveRangeChanged.emit()
        return True

    def set_curve_range(self, lo: float | None, hi: float | None) -> None:
        """Set (or clear with ``None, None``) the explicit curve parameter interval.

        ``plot_curve3d`` still enforces its fixed initial division count and max-depth
        bisection budget, so an explicit interval cannot make the mesh grow with zoom.
        """
        self._apply_curve_bounds(lo, hi)
        if self._mode == "curve":
            self.rebuild()

    @staticmethod
    def _parse_param_bound_text(text: str, label: str) -> float | None:
        value = text.strip()
        if not value or value.lower() == "auto":
            return None
        number = float(value)
        if not math.isfinite(number):
            raise ValueError(f"{label} bounds must be finite")
        return number

    @staticmethod
    def _validate_param_bounds(lo: float | None, hi: float | None,
                               label: str) -> tuple[float | None, float | None]:
        if lo is None and hi is None:
            return None, None
        if lo is None or hi is None:
            raise ValueError(f"enter both {label} min and {label} max, or leave both blank")
        if not (math.isfinite(lo) and math.isfinite(hi)):
            raise ValueError(f"{label} bounds must be finite")
        if lo >= hi:
            raise ValueError(f"{label} min must be less than {label} max")
        return float(lo), float(hi)

    def set_parametric_range(self, u_min: float | None, u_max: float | None,
                             v_min: float | None, v_max: float | None) -> None:
        """Set the parametric surface parameter rectangle; ``None`` pairs mean default ``±π``."""
        u_lo, u_hi = self._validate_param_bounds(u_min, u_max, "u")
        v_lo, v_hi = self._validate_param_bounds(v_min, v_max, "v")
        state = (u_lo, u_hi, v_lo, v_hi)
        if state == (self._param_u_min, self._param_u_max,
                     self._param_v_min, self._param_v_max):
            return
        self._param_u_min, self._param_u_max = u_lo, u_hi
        self._param_v_min, self._param_v_max = v_lo, v_hi
        self.parametricRangeChanged.emit()
        if self._mode == "parametric":
            self.rebuild()

    def _parametric_ranges(self) -> tuple[tuple[float, float], tuple[float, float]]:
        u_range = (
            -math.pi if self._param_u_min is None else self._param_u_min,
            math.pi if self._param_u_max is None else self._param_u_max,
        )
        v_range = (
            -math.pi if self._param_v_min is None else self._param_v_min,
            math.pi if self._param_v_max is None else self._param_v_max,
        )
        return u_range, v_range

    @Slot(str, str, str)
    def drawInput(self, expression: str, t_min: str, t_max: str) -> None:
        """QML Draw/Enter entry point: validate the range and expression atomically."""
        bounds_changed = False
        if self._mode == "curve":
            try:
                lo = self._parse_curve_bound_text(t_min)
                hi = self._parse_curve_bound_text(t_max)
                lo, hi = self._validate_curve_bounds(lo, hi)
            except Exception as exc:
                self._error = str(exc)
                self.errorChanged.emit()
                return
            if (lo, hi) != (self._curve_t_min, self._curve_t_max):
                self._curve_t_min, self._curve_t_max = lo, hi
                bounds_changed = True
        text = expression.strip()
        expression_changed = text != self._expression
        if expression_changed:
            self._expression = text
            self.expressionChanged.emit()
        if bounds_changed:
            self.curveRangeChanged.emit()
        self.rebuild()

    @Slot(str, str, str, str, str)
    def drawParametricInput(self, expression: str, u_min: str, u_max: str,
                            v_min: str, v_max: str) -> None:
        """QML Draw/Enter entry point for parametric surfaces (atomic validation)."""
        try:
            u_lo = self._parse_param_bound_text(u_min, "u")
            u_hi = self._parse_param_bound_text(u_max, "u")
            u_lo, u_hi = self._validate_param_bounds(u_lo, u_hi, "u")
            v_lo = self._parse_param_bound_text(v_min, "v")
            v_hi = self._parse_param_bound_text(v_max, "v")
            v_lo, v_hi = self._validate_param_bounds(v_lo, v_hi, "v")
        except Exception as exc:
            self._error = str(exc)
            self.errorChanged.emit()
            return
        range_changed = (u_lo, u_hi, v_lo, v_hi) != (
            self._param_u_min, self._param_u_max,
            self._param_v_min, self._param_v_max,
        )
        if range_changed:
            self._param_u_min, self._param_u_max = u_lo, u_hi
            self._param_v_min, self._param_v_max = v_lo, v_hi
            self.parametricRangeChanged.emit()
        text = expression.strip()
        if text != self._expression:
            self._expression = text
            self.expressionChanged.emit()
        self.rebuild()

    @Property(int, notify=resolutionChanged)
    def resolution(self) -> int:
        return self._resolution

    @resolution.setter
    def resolution(self, value: int) -> None:
        value = max(8, min(25, int(value)))
        if value != self._resolution:
            self._resolution = value
            self.resolutionChanged.emit()

    @Property(str, notify=errorChanged)
    def error(self) -> str:
        return self._error

    @Property(float, notify=toleranceChanged)
    def tolerance(self) -> float:
        return self._tolerance

    @tolerance.setter
    def tolerance(self, value: float) -> None:
        value = max(0.001, float(value))
        if value != self._tolerance:
            self._tolerance = value
            self.toleranceChanged.emit()

    @Property(int, notify=maxDepthChanged)
    def maxDepth(self) -> int:
        return self._max_depth

    @maxDepth.setter
    def maxDepth(self, value: int) -> None:
        value = max(1, min(9, int(value)))
        if value != self._max_depth:
            self._max_depth = value
            self.maxDepthChanged.emit()

    @Property(int, notify=statsChanged)
    def vertices(self) -> int:
        return self._vertices

    @Property(int, notify=statsChanged)
    def triangles(self) -> int:
        return self._triangles

    @Property(float, notify=statsChanged)
    def buildMs(self) -> float:
        return self._build_ms

    @Property(float, notify=rangeChanged)
    def range(self) -> float:
        return self._extent

    @Property("QVariant", notify=labelsChanged)
    def labels(self) -> list[dict[str, object]]:
        return self._labels

    @Property(float, notify=cameraDistanceChanged)
    def cameraDistance(self) -> float:
        return self._camera_distance

    @Property(bool, notify=wireframeChanged)
    def wireframeVisible(self) -> bool:
        return self._wireframe_visible

    @wireframeVisible.setter
    def wireframeVisible(self, visible: bool) -> None:
        visible = bool(visible)
        if visible == self._wireframe_visible:
            return
        self._wireframe_visible = visible
        self.wireframeChanged.emit()
        if self._wire_geometry is not None and self._mesh is not None:
            if visible and self._mode in ("surface", "parametric", "implicit"):
                self._rebuild()
            else:
                self._wire_mesh = None
                self._wire_geometry.set_mesh(
                    SurfaceMesh((), (), (), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
                )

    @Property(str, notify=styleChanged)
    def wireColor(self) -> str:
        return str(self._style_value("text_color"))

    @Property(float, notify=styleChanged)
    def wireOpacity(self) -> float:
        return 1.0

    # ------------------------------------------------------------------ themes
    @Property(str, notify=themeChanged)
    def theme(self) -> str:
        return self._theme

    @theme.setter
    def theme(self, name: str) -> None:
        self.setTheme(name)

    @Property("QVariant", notify=themeChanged)
    def availableThemes(self) -> list[str]:
        return themes.names()

    @Slot(str)
    def setTheme(self, name: str) -> None:
        """Apply a Matplotlib style sheet from :mod:`qmlmathplot3d.themes`."""
        resolved = themes.resolve(name)  # raises KeyError before changing state
        style = themes.defaults()
        style.update(resolved)
        self._style = style
        changed = name != self._theme
        self._theme = name
        if changed:
            self.themeChanged.emit()
        self.styleChanged.emit()
        # Widths and tick lengths feed the meshes; colours feed QML bindings.
        self._layout = None
        if self._mesh is not None:
            self._update_axes(self._mesh)

    def _style_value(self, key: str) -> object:
        return self._style.get(key, themes.DEFAULT_STYLE.get(key))

    @Property(str, notify=styleChanged)
    def backgroundColor(self) -> str:
        return str(self._style_value("background"))

    @Property(bool, notify=styleChanged)
    def gridVisible(self) -> bool:
        return bool(self._style_value("grid"))

    @Property(str, notify=styleChanged)
    def gridColor(self) -> str:
        return str(self._style_value("grid_color"))

    @Property(float, notify=styleChanged)
    def gridAlpha(self) -> float:
        return float(self._style_value("grid_alpha"))

    @Property(float, notify=styleChanged)
    def gridWidth(self) -> float:
        return float(self._style_value("grid_width"))

    @Property(str, notify=styleChanged)
    def gridStyle(self) -> str:
        return str(self._style_value("grid_style"))

    @Property(str, notify=styleChanged)
    def axisColor(self) -> str:
        return str(self._style_value("axis_color"))

    @Property(float, notify=styleChanged)
    def axisWidth(self) -> float:
        return float(self._style_value("axis_width"))

    @Property(str, notify=styleChanged)
    def tickColor(self) -> str:
        return str(self._style_value("tick_color"))

    @Property(float, notify=styleChanged)
    def tickWidth(self) -> float:
        return float(self._style_value("tick_width"))

    @Property(float, notify=styleChanged)
    def tickLength(self) -> float:
        return float(self._style_value("tick_length"))

    @Property(str, notify=styleChanged)
    def textColor(self) -> str:
        return str(self._style_value("text_color"))

    @Property(float, notify=styleChanged)
    def fontPixelSize(self) -> float:
        return float(self._style_value("font_size"))

    @Property(float, notify=styleChanged)
    def tickFontSize(self) -> float:
        return float(self._style_value("tick_font_size"))

    @Property(str, notify=styleChanged)
    def fontFamily(self) -> str:
        return str(self._style_value("font_family"))

    @Property(int, notify=styleChanged)
    def fontWeight(self) -> int:
        return int(self._style_value("font_weight"))

    @Property(int, notify=styleChanged)
    def labelWeight(self) -> int:
        return int(self._style_value("label_weight"))

    @Property(float, notify=styleChanged)
    def lineWidth(self) -> float:
        return float(self._style_value("line_width"))

    @Property("QVariant", notify=styleChanged)
    def colorCycle(self) -> list[str]:
        cycle = self._style_value("color_cycle")
        return list(cycle) if isinstance(cycle, list) else []

    @Property(str, notify=styleChanged)
    def objectColor(self) -> str:
        cycle = self.colorCycle
        return cycle[0] if cycle else "#1f77b4"

    @Slot(float, float, float, float, float, bool)
    def setCamera(self, yaw: float, pitch: float, distance: float,
                  width: float, height: float, interactive: bool = False) -> None:
        """Update the sampling camera without changing the pan target."""
        tx, ty, tz = (self._target[0], -self._target[2], self._target[1])
        self._set_camera(yaw, pitch, distance, width, height, interactive, tx, ty, tz)

    @Slot(float, float, float, float, float, bool, float, float, float)
    def setView(self, yaw: float, pitch: float, distance: float,
                width: float, height: float, interactive: bool,
                target_x: float, target_y: float, target_z: float) -> None:
        """Update camera plus scene-space pan target (QtQuick3D Y-up coordinates)."""
        self._set_camera(yaw, pitch, distance, width, height, interactive,
                         target_x, target_y, target_z)

    def _set_camera(self, yaw: float, pitch: float, distance: float,
                    width: float, height: float, interactive: bool,
                    target_x: float, target_y: float, target_z: float) -> None:
        yaw, pitch = float(yaw), float(pitch)
        distance = max(1e-9, float(distance))
        width = max(1.0, float(width))
        height = max(1.0, float(height))
        # scene (X,Y,Z) -> math (x,z,-y) = (X, -Z, Y)
        target = (float(target_x), -float(target_z), float(target_y))
        old_scale = (self._view_distance, self._view_width, self._view_height, self._target)
        scale_changed = (distance, width, height, target) != old_scale
        self._yaw, self._pitch = yaw, pitch
        self._view_distance = distance
        self._view_width, self._view_height = width, height
        self._target = target
        if interactive:
            # GGB updateForView(): translate/zoom rebuilds, rotation does not.  Surface
            # zoom gets a cheap fixed-grid preview; implicit uses a capped MC grid; the
            # curve resamples adaptively.  Full-quality rebuild happens when the gesture
            # settles.
            if scale_changed:
                self._rebuild(live=True)
            elif self._mesh is not None:
                self._update_axes(self._mesh)
            return
        # Rotation alone keeps the current mesh; zoom/resize rebuilds it (all three kinds).
        # A live preview from the previous interactive tick must also be refined even
        # though the final interactive tick already stored the settled scale.
        if scale_changed or self._needs_refine:
            if self._async_refine and self._mode in ("surface", "parametric"):
                self._needs_refine = False
                self._start_refinement()
            else:
                self._rebuild()
        elif self._mesh is not None:
            self._update_axes(self._mesh)

    @Slot(str)
    def setMode(self, mode: str) -> None:
        if mode not in ("surface", "implicit", "parametric", "curve",
                        "circle", "ellipse", "hyperbola", "parabola"):
            return
        if mode == self._mode:
            return
        self._mode = mode
        if mode == "implicit":
            self._expression = "x*x + y*y + z*z - 1"
        elif mode == "parametric":
            self._expression = "(2 + cos(v)) * cos(u), (2 + cos(v)) * sin(u), sin(v)"
        elif mode == "curve":
            self._expression = "cos(t), sin(t), t / 3"
        elif mode == "circle":
            self._expression = "2"
        elif mode == "ellipse":
            self._expression = "2, 1"
        elif mode == "hyperbola":
            self._expression = "1, 1"
        elif mode == "parabola":
            self._expression = "1"
        else:
            self._expression = "sin(x) * cos(y)"
        self.expressionChanged.emit()
        self.modeChanged.emit()
        self.rebuild()

    @Slot(str)
    def setExpression(self, text: str) -> None:
        text = text.strip()
        if text != self._expression:
            self._expression = text
            self.expressionChanged.emit()
        self.rebuild()

    @Slot()
    def rebuild(self) -> None:
        self._rebuild()

    def _callable_for_current(self):
        key = (self._mode, self._expression)
        if key != self._callable_key or self._callable is None:
            if self._mode == "curve":
                fn = _make_curve3d(self._expression)
            elif self._mode == "parametric":
                fn = _make_parametric_surface(self._expression)
            elif self._mode in ("circle", "ellipse", "hyperbola", "parabola"):
                fn = None
            else:
                fn = _make_function(self._expression, implicit=self._mode == "implicit")
            self._callable_key = key
            self._callable = fn
        return self._callable

    def _cancel_refinement(self) -> None:
        self._refine_timer.stop()
        self._builder = None

    def _start_refinement(self) -> None:
        """Finish the adaptive surface in bounded steps after the gesture settles."""
        self._needs_refine = False
        self._cancel_refinement()
        try:
            fn = self._callable_for_current()
        except Exception as exc:
            self._error = str(exc)
            self.errorChanged.emit()
            return
        extents, axis_step = camera_axis_layout(
            self._view_distance, 45.0, int(self._view_width), int(self._view_height),
        )
        self._wire_step = axis_step
        ex, ey, _ez = extents
        tx, ty, _tz = self._target
        if self._mode == "parametric":
            u_range, v_range = self._parametric_ranges()
            builder = ParametricSurfaceBuilder(
                fn,
                u_range=u_range,
                v_range=v_range,
                pixel_tolerance=self._tolerance,
                max_depth=self._max_depth,
                min_depth=2,
                view=self._camera_view(),
            )
        else:
            builder = AdaptiveSurfaceBuilder(
                fn,
                x_range=(tx - ex, tx + ex),
                y_range=(ty - ey, ty + ey),
                pixel_tolerance=self._tolerance,
                max_depth=self._max_depth,
                min_depth=1,
                view=self._camera_view(),
            )
        self._builder = builder
        self._refine_compute_ms = 0.0
        started = time.perf_counter()
        self._builder.step(time_budget_ms=4.0)
        self._refine_compute_ms += (time.perf_counter() - started) * 1000.0
        self._refine_timer.start()

    def _refine_step(self) -> None:
        builder = self._builder
        if builder is None:
            self._refine_timer.stop()
            return
        started = time.perf_counter()
        builder.step(time_budget_ms=4.0)
        self._refine_compute_ms += (time.perf_counter() - started) * 1000.0
        if not builder.done:
            return
        self._refine_timer.stop()
        self._builder = None
        started = time.perf_counter()
        extents, _ = camera_axis_layout(
            self._view_distance, 45.0, int(self._view_width), int(self._view_height),
        )
        ex, ey, ez = extents
        tx, ty, tz = self._target
        mesh = clip_mesh(
            builder.mesh(),
            (tx - ex, ty - ey, tz - ez),
            (tx + ex, ty + ey, tz + ez),
        )
        self._mesh = mesh
        self._geometry.set_two_sided(self._mode in ("surface", "parametric", "implicit"))
        self._geometry.set_mesh(mesh)
        self._refresh_wireframe()
        self._update_axes(mesh)
        self._vertices = mesh.vertex_count
        self._triangles = mesh.triangle_count
        self._refine_compute_ms += (time.perf_counter() - started) * 1000.0
        self._build_ms = self._refine_compute_ms
        self.statsChanged.emit()

    def _rebuild(self, *, live: bool = False) -> None:
        self._cancel_refinement()
        self._needs_refine = bool(live)
        if live and self._mode in ("curve", "circle", "ellipse", "hyperbola", "parabola", "implicit"):
            now = time.perf_counter()
            # The camera animation updates at ~60 Hz; rebuilding the tube mesh every tick
            # costs more than a frame in Python.  Keep the world-space mesh and rebuild it
            # at ~30 Hz, updating the axis range on the skipped ticks instead.
            if now - self._last_live_mesh < 0.055 and self._mesh is not None:
                self._update_axes(self._mesh)
                return
            self._last_live_mesh = now
        radius = 0.0
        semi_a = semi_b = parabola_p = 0.0
        try:
            if self._mode == "circle":
                radius = float(self._expression)
                if radius <= 0.0:
                    raise ValueError("radius must be positive")
                fn = None
            elif self._mode == "ellipse":
                parts = [part.strip() for part in self._expression.split(",")]
                if len(parts) != 2:
                    raise ValueError("expected a, b")
                semi_a, semi_b = float(parts[0]), float(parts[1])
                if semi_a <= 0.0 or semi_b <= 0.0:
                    raise ValueError("a and b must be positive")
                fn = None
            elif self._mode == "hyperbola":
                parts = [part.strip() for part in self._expression.split(",")]
                if len(parts) != 2:
                    raise ValueError("expected a, b")
                semi_a, semi_b = float(parts[0]), float(parts[1])
                if semi_a <= 0.0 or semi_b <= 0.0:
                    raise ValueError("a and b must be positive")
                fn = None
            elif self._mode == "parabola":
                parabola_p = float(self._expression)
                if parabola_p <= 0.0:
                    raise ValueError("p must be positive")
                fn = None
            elif self._mode == "parametric":
                fn = self._callable_for_current()
            else:
                fn = self._callable_for_current()
        except Exception as exc:  # show the parser error in the UI
            self._error = str(exc)
            self.errorChanged.emit()
            return
        started = time.perf_counter()
        extents, axis_step = camera_axis_layout(
            self._view_distance, 45.0, int(self._view_width), int(self._view_height),
        )
        self._wire_step = axis_step
        ex, ey, ez = extents
        tx, ty, tz = self._target
        bounds_min = (tx - ex, ty - ey, tz - ez)
        bounds_max = (tx + ex, ty + ey, tz + ez)
        if self._mode == "parametric":
            view = self._camera_view()
            u_range, v_range = self._parametric_ranges()
            if live:
                mesh = regular_parametric_surface(
                    fn, u_range=u_range, v_range=v_range, resolution=24,
                )
            else:
                mesh = adaptive_parametric_surface(
                    fn, u_range=u_range, v_range=v_range,
                    pixel_tolerance=self._tolerance,
                    max_depth=min(self._max_depth, 7),
                    min_depth=2,
                    view=view,
                )
            mesh = clip_mesh(mesh, bounds_min, bounds_max)
        elif self._mode == "implicit":
            if self._quadric_key != self._expression:
                self._quadric = _quadric_from_expression(self._expression)
                self._quadric_key = self._expression
            quadric = self._quadric
            if quadric is not None:
                # GGB draws quadrics analytically instead of Marching Cubes; this keeps
                # spheres, hyperboloids, paraboloids, cones and cylinders smooth on zoom.
                view = self._camera_view()
                kind = quadric[0]
                longitude = 32 if live else None
                rotation = _quadric_rotation(quadric)
                if rotation is not None:
                    mesh = _rotated_quadric_mesh(
                        quadric[:-1], rotation, view, bounds_min, bounds_max, longitude,
                    )
                elif kind == "planes":
                    mesh = planes_mesh(
                        quadric[1], view, bounds_min=bounds_min, bounds_max=bounds_max,
                    )
                elif kind == "ellipsoid":
                    _, center, radii = quadric
                    if (max(radii) - min(radii)
                            <= 1e-9 * max(1.0, max(radii))):
                        mesh = sphere_mesh(
                            center, radii[0], view, longitude=longitude,
                            bounds_min=bounds_min, bounds_max=bounds_max,
                        )
                    else:
                        mesh = ellipsoid_mesh(center, radii, view, longitude=longitude)
                elif kind == "hyperboloid_one":
                    _, center, radii, axis = quadric
                    mesh = hyperboloid_mesh(center, radii, view, axis=axis, sheets=1,
                                            bounds_min=bounds_min, bounds_max=bounds_max,
                                            longitude=longitude)
                elif kind == "hyperboloid_two":
                    _, center, radii, axis = quadric
                    mesh = hyperboloid_mesh(center, radii, view, axis=axis, sheets=2,
                                            bounds_min=bounds_min, bounds_max=bounds_max,
                                            longitude=longitude)
                elif kind == "cone":
                    _, center, radii, axis = quadric
                    mesh = cone_mesh(center, radii, view, axis=axis,
                                     bounds_min=bounds_min, bounds_max=bounds_max,
                                     longitude=longitude)
                elif kind == "paraboloid":
                    _, center, radii, axis, cu, cv = quadric
                    mesh = paraboloid_mesh(center, radii, view, axis=axis,
                                           coeff_u=cu, coeff_v=cv,
                                           bounds_min=bounds_min, bounds_max=bounds_max,
                                           longitude=longitude)
                elif kind == "cylinder":
                    _, center, radii, axis, hyperbolic, sign = quadric
                    mesh = cylinder_mesh(center, radii, view, axis=axis,
                                         hyperbolic=hyperbolic, sign=sign,
                                         bounds_min=bounds_min, bounds_max=bounds_max,
                                         longitude=longitude)
                elif kind == "parabolic_cylinder":
                    _, center, radii, axis, cu = quadric
                    mesh = parabolic_cylinder_mesh(center, radii, view, axis=axis,
                                                   coeff_u=cu,
                                                   bounds_min=bounds_min, bounds_max=bounds_max,
                                                   longitude=longitude)
                else:
                    raise ValueError(f"unknown quadric kind {kind!r}")
            else:
                cells = implicit_resolution(
                    extents,
                    distance=self._view_distance,
                    fov_deg=45.0,
                    height=int(self._view_height),
                    max_cells=self._resolution,
                )
                if live:
                    cells = tuple(min(cell, 8) for cell in cells)
                mesh = implicit_surface(
                    fn,
                    bounds=(bounds_min, bounds_max),
                    resolution=cells,
                )
            mesh = clip_mesh(mesh, bounds_min, bounds_max)
        elif self._mode == "curve":
            view = self._camera_view()
            if self._curve_t_min is not None and self._curve_t_max is not None:
                t_range = (self._curve_t_min, self._curve_t_max)
            else:
                t_range = _auto_curve_t_range(fn, extents, center=(tx, ty, tz))
            if live:
                operations = plot_curve3d(
                    fn, t_range, view,
                    max_depth=7, min_sample_points=max(48.0, float(self._view_width) / 14.0),
                )
            else:
                operations = plot_curve3d(fn, t_range, view)
            operations = clip_operations(operations, bounds_min, bounds_max)
            mesh = tube_mesh(operations, view, line_width=self.lineWidth, sides=6 if live else CURVE_TUBE_SIDES)
        elif self._mode == "circle":
            view = self._camera_view()
            operations = circle_operations((0.0, 0.0, 0.0), (0.0, 0.0, 1.0),
                                           radius, view,
                                           bounds_min=bounds_min, bounds_max=bounds_max)
            operations = clip_operations(operations, bounds_min, bounds_max)
            mesh = tube_mesh(operations, view, line_width=self.lineWidth, sides=6 if live else CURVE_TUBE_SIDES)
        elif self._mode == "ellipse":
            view = self._camera_view()
            operations = ellipse_operations((0.0, 0.0, 0.0), (0.0, 0.0, 1.0),
                                            semi_a, semi_b, view,
                                            bounds_min=bounds_min, bounds_max=bounds_max)
            operations = clip_operations(operations, bounds_min, bounds_max)
            mesh = tube_mesh(operations, view, line_width=self.lineWidth, sides=6 if live else CURVE_TUBE_SIDES)
        elif self._mode == "hyperbola":
            view = self._camera_view()
            operations = hyperbola_operations((0.0, 0.0, 0.0), (0.0, 0.0, 1.0),
                                              semi_a, semi_b, view,
                                              bounds_min=bounds_min, bounds_max=bounds_max)
            operations = clip_operations(operations, bounds_min, bounds_max)
            mesh = tube_mesh(operations, view, line_width=self.lineWidth, sides=6 if live else CURVE_TUBE_SIDES)
        elif self._mode == "parabola":
            view = self._camera_view()
            operations = parabola_operations((0.0, 0.0, 0.0), (0.0, 0.0, 1.0),
                                             parabola_p, view,
                                             bounds_min=bounds_min, bounds_max=bounds_max)
            operations = clip_operations(operations, bounds_min, bounds_max)
            mesh = tube_mesh(operations, view, line_width=self.lineWidth, sides=6 if live else CURVE_TUBE_SIDES)
        else:
            # GGB samples z=f(x,y) over the visible clipping-cube x/y range, not a fixed
            # domain: the adaptive surface follows the camera scale.  Rotation keeps the
            # current mesh; a zoom/resize rebuilds it once after the animation settles.
            view = self._camera_view()
            if live:
                mesh = regular_surface(
                    fn,
                    x_range=(tx - ex, tx + ex),
                    y_range=(ty - ey, ty + ey),
                    resolution=24,
                )
            else:
                mesh = adaptive_surface(
                    fn,
                    x_range=(tx - ex, tx + ex),
                    y_range=(ty - ey, ty + ey),
                    pixel_tolerance=self._tolerance,
                    max_depth=self._max_depth,
                    min_depth=1,
                    view=view,
                )
            mesh = clip_mesh(mesh, bounds_min, bounds_max)
        self._build_ms = (time.perf_counter() - started) * 1000.0
        self._mesh = mesh
        self._geometry.set_two_sided(self._mode in ("surface", "parametric", "implicit"))
        self._geometry.set_mesh(mesh)
        self._refresh_wireframe()
        self._update_axes(mesh)
        self._vertices = mesh.vertex_count
        self._triangles = mesh.triangle_count
        self._error = ""
        self.errorChanged.emit()
        self.statsChanged.emit()

    def _refresh_wireframe(self) -> None:
        """Rebuild the optional wireframe from the currently displayed surface mesh."""
        if self._wire_geometry is None:
            return
        wire_mesh = None
        if self._wireframe_visible and self._mesh is not None:
            step = self._wire_step
            if not math.isfinite(step) or step <= 0.0:
                step = camera_axis_layout(
                    self._view_distance, 45.0,
                    int(self._view_width), int(self._view_height),
                )[1]
            if self._mode == "implicit":
                if self._quadric is not None:
                    wire_mesh = wireframe_mesh(self._mesh)
                else:
                    bmin, bmax = self._mesh.bounds_min, self._mesh.bounds_max
                    wire_mesh = implicit_wireframe_mesh(
                        self._mesh,
                        x_lines=_uniform_parameter_lines(bmin[0], bmax[0], step),
                        y_lines=_uniform_parameter_lines(bmin[1], bmax[1], step),
                        z_lines=_uniform_parameter_lines(bmin[2], bmax[2], step),
                    )
            elif self._mode == "surface":
                x0, x1 = self._mesh.bounds_min[0], self._mesh.bounds_max[0]
                y0, y1 = self._mesh.bounds_min[1], self._mesh.bounds_max[1]
                wire_mesh = uniform_wireframe_mesh(
                    self._mesh,
                    x_lines=_uniform_parameter_lines(x0, x1, step),
                    y_lines=_uniform_parameter_lines(y0, y1, step),
                )
            elif self._mode == "parametric":
                wire_mesh = wireframe_mesh(self._mesh)
        self._wire_mesh = wire_mesh
        self._wire_geometry.set_mesh(
            wire_mesh if wire_mesh is not None
            else SurfaceMesh((), (), (), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        )

    def _camera_view(self) -> CurveView3D:
        yaw, pitch = math.radians(self._yaw), math.radians(self._pitch)
        d = self._view_distance
        x = d * math.cos(pitch) * math.sin(yaw)
        y = d * math.sin(pitch)
        z = d * math.cos(pitch) * math.cos(yaw)
        # Explorer scene coordinates are (X,Y,Z) = math (x,z,-y).
        tx, ty, tz = self._target
        return CurveView3D(eye=(tx + x, ty - z, tz + y), target=(tx, ty, tz),
                           fov_deg=45.0,
                           width=int(self._view_width), height=int(self._view_height))

    def _update_axes(self, mesh) -> None:
        # GGB follows the clipping-cube/view scale: the visible world half-extents come
        # from the camera and viewport, and tick spacing is the 1/2/5 rule for ~100 px.
        # The surface x/y range is the same visible extent (see _rebuild).
        extents, step = camera_axis_layout(
            self._view_distance, 45.0, int(self._view_width), int(self._view_height),
        )
        tx, ty, tz = self._target
        world_per_pixel = (2.0 * self._view_distance
                           * math.tan(math.radians(45.0) * 0.5)
                           / max(1.0, self._view_height))
        # Matplotlib-like thin neutral axes and short perpendicular tick marks, while
        # keeping GGB's zero-centred three axes and z=0 grid plane.
        axis_radius = world_per_pixel * max(0.55, self.axisWidth * 0.5)
        tick_radius = world_per_pixel * max(0.45, self.tickWidth * 0.5)
        tick_length = world_per_pixel * max(2.0, self.tickLength)
        grid_radius = world_per_pixel * max(0.35, self.gridWidth * 0.5)
        center = (tx, ty, tz)
        grid_style = self.gridStyle
        layout = (extents, step, center, axis_radius, tick_radius, tick_length, grid_radius,
                  grid_style)
        if layout != self._layout:
            self._layout = layout
            self._extent = max(extents)
            self._step = step
            if self._grid_geometry is not None:
                # The z=0 grid is part of the clipping cube: hide it when panning z
                # moves the visible range off the plane.
                visible_zero = abs(center[2]) <= extents[2]
                self._grid_geometry.set_mesh(
                    grid_mesh(extents, step=step, radius=grid_radius, center=center,
                              line_style=grid_style)
                    if visible_zero
                    else SurfaceMesh((), (), (), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
                )
            axes = axes_meshes(extents, axis_radius=axis_radius, center=center)
            ticks = axis_ticks_meshes(extents, step=step, tick_radius=tick_radius,
                                      tick_length=tick_length, center=center)
            for name, geometry in self._axis_geometries.items():
                geometry.set_mesh(axes[name])
            for name, geometry in self._tick_geometries.items():
                geometry.set_mesh(ticks[name])
            self._labels = axes_labels(
                extents, step=step, center=center,
                text_color=self.textColor, tick_color=self.tickColor,
            )
            self.rangeChanged.emit()
            self.labelsChanged.emit()


def _make_parametric_surface(text: str):
    import sympy as sp
    from sympy.parsing.sympy_parser import parse_expr

    parts = [part.strip() for part in text.split(",")]
    if len(parts) != 3:
        raise ValueError("expected x(u,v), y(u,v), z(u,v)")
    u, v = sp.symbols("u v")
    expressions = [parse_expr(part, local_dict={"u": u, "v": v}) for part in parts]
    function = sp.lambdify((u, v), tuple(expressions), modules="math")

    def evaluate(su: float, sv: float) -> tuple[float, float, float]:
        values = function(su, sv)
        if not isinstance(values, tuple) or len(values) != 3:
            raise ValueError("expected x(u,v), y(u,v), z(u,v)")
        for value in values:
            if isinstance(value, complex):
                raise ValueError("result is not real")
        return (float(values[0]), float(values[1]), float(values[2]))

    return evaluate


def _make_curve3d(text: str):
    import sympy as sp
    from sympy.parsing.sympy_parser import parse_expr

    parts = [part.strip() for part in text.split(",")]
    if len(parts) != 3:
        raise ValueError("expected x(t), y(t), z(t)")
    t = sp.Symbol("t")
    expressions = [parse_expr(part, local_dict={"t": t}) for part in parts]
    functions = [sp.lambdify(t, expr, modules="math") for expr in expressions]

    def evaluate(s: float) -> tuple[float, float, float]:
        values = []
        for fn in functions:
            value = fn(s)
            if isinstance(value, complex):
                raise ValueError("result is not real")
            values.append(float(value))
        return (values[0], values[1], values[2])

    return evaluate


def _ellipsoid_from_expression(text: str):
    """Compatibility wrapper: return (center, radii) only for ellipsoids."""
    quadric = _quadric_from_expression(text)
    if quadric is not None and quadric[0] == "ellipsoid":
        return quadric[1], quadric[2]
    return None

_AXIS_BASIS = {0: (1, 2, 0), 1: (2, 0, 1), 2: (0, 1, 2)}


def _dot3(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross3(a: tuple[float, float, float],
            b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _det3(basis: tuple[tuple[float, float, float], ...]) -> float:
    return _dot3(basis[0], _cross3(basis[1], basis[2]))


def _project_basis(lin: tuple[float, float, float],
                   basis: tuple[tuple[float, float, float], ...]) -> tuple[float, ...]:
    return tuple(_dot3(e, lin) for e in basis)


def _combine_basis(basis: tuple[tuple[float, float, float], ...],
                    local: tuple[float, float, float]) -> tuple[float, float, float]:
    return (sum(basis[i][0] * local[i] for i in range(3)),
            sum(basis[i][1] * local[i] for i in range(3)),
            sum(basis[i][2] * local[i] for i in range(3)))


def _unit3(v: tuple[float, float, float]) -> tuple[float, float, float]:
    length = math.hypot(v[0], v[1], v[2])
    if length <= 1e-15:
        return (0.0, 0.0, 1.0)
    return (v[0] / length, v[1] / length, v[2] / length)


def _plane_descriptor(lin, g):
    """Return an analytic plane descriptor for ``a*x+b*y+c*z+g = 0``."""
    a, b, c = (float(v) for v in lin)
    d = float(g)
    norm = math.hypot(a, b, c)
    scale = max(1.0, abs(a), abs(b), abs(c), abs(d))
    if norm <= 1e-12 * scale:
        return None
    n = (a / norm, b / norm, c / norm)
    point = (-d * a / (norm * norm), -d * b / (norm * norm),
             -d * c / (norm * norm))
    return ("planes", ((point, n),))


def _quadric_rotation(quadric):
    """Return the appended rigid rotation of a general quadric, if any."""
    if (len(quadric) >= 1 and isinstance(quadric[-1], tuple)
            and len(quadric[-1]) == 3
            and all(isinstance(e, tuple) and len(e) == 3 for e in quadric[-1])):
        return quadric[-1]
    return None


def _local_box(bounds_min, bounds_max, center, rotation):
    """Project the world clipping box into a rotated quadric's local frame."""
    e = rotation
    mins = [math.inf, math.inf, math.inf]
    maxs = [-math.inf, -math.inf, -math.inf]
    for x in (bounds_min[0], bounds_max[0]):
        for y in (bounds_min[1], bounds_max[1]):
            for z in (bounds_min[2], bounds_max[2]):
                rel = (x - center[0], y - center[1], z - center[2])
                c = (_dot3(e[0], rel), _dot3(e[1], rel), _dot3(e[2], rel))
                for i in range(3):
                    mins[i] = min(mins[i], c[i])
                    maxs[i] = max(maxs[i], c[i])
    return tuple(mins), tuple(maxs)


def _rotated_quadric_mesh(base, rotation, view, bounds_min, bounds_max, longitude):
    """Generate a canonical local quadric mesh and place it in the rotated frame."""
    kind = base[0]
    center = tuple(base[1])
    local_min, local_max = _local_box(bounds_min, bounds_max, center, rotation)
    zero = (0.0, 0.0, 0.0)
    if kind == "ellipsoid":
        mesh = ellipsoid_mesh(zero, base[2], view, longitude=longitude)
    elif kind in ("hyperboloid_one", "hyperboloid_two"):
        mesh = hyperboloid_mesh(
            zero, base[2], view, axis=2,
            sheets=1 if kind == "hyperboloid_one" else 2,
            bounds_min=local_min, bounds_max=local_max, longitude=longitude,
        )
    elif kind == "cone":
        mesh = cone_mesh(zero, base[2], view, axis=2,
                         bounds_min=local_min, bounds_max=local_max, longitude=longitude)
    elif kind == "paraboloid":
        mesh = paraboloid_mesh(
            zero, base[2], view, axis=2, coeff_u=base[4], coeff_v=base[5],
            bounds_min=local_min, bounds_max=local_max, longitude=longitude,
        )
    elif kind == "cylinder":
        mesh = cylinder_mesh(
            zero, base[2], view, axis=2, hyperbolic=base[4], sign=base[5],
            bounds_min=local_min, bounds_max=local_max, longitude=longitude,
        )
    elif kind == "parabolic_cylinder":
        mesh = parabolic_cylinder_mesh(
            zero, base[2], view, axis=2, coeff_u=base[4],
            bounds_min=local_min, bounds_max=local_max, longitude=longitude,
        )
    else:
        raise ValueError(f"unknown quadric kind {kind!r}")
    return transform_mesh(mesh, rotation, center)


def _general_quadric(q, cross, lin, g):
    """Classify a quadratic form with cross terms (GGB GeoQuadric3D diagonalization).

    The quadratic matrix is diagonalized into orthonormal principal directions; the
    resulting canonical quadric is returned with the rotation appended as its last item.
    """
    cxy, cxz, cyz = cross
    matrix = ((q[0], 0.5 * cxy, 0.5 * cxz),
              (0.5 * cxy, q[1], 0.5 * cyz),
              (0.5 * cxz, 0.5 * cyz, q[2]))
    vals, basis = symmetric_eigen_3x3(matrix)
    lin_t = tuple(float(v) for v in lin)
    g = float(g)
    scale = max(1.0, *(abs(v) for v in vals), *(abs(v) for v in lin_t), abs(g))
    tol = 1e-9 * scale
    rank = sum(1 for d in vals if abs(d) > tol)
    if rank == 0:
        return _plane_descriptor(lin_t, g)

    if rank == 3:
        d = vals
        a = _project_basis(lin_t, basis)
        k = g - sum(a[i] * a[i] / (4.0 * d[i]) for i in range(3))
        signs = [1 if v > 0 else -1 for v in d]
        if signs[0] == signs[1] == signs[2]:
            if all(d[i] * k < 0.0 for i in range(3)):
                radii = tuple(math.sqrt(max(0.0, -k / d[i])) for i in range(3))
                if min(radii) <= 0.0:
                    return None
                p = tuple(-a[i] / (2.0 * d[i]) for i in range(3))
                center = _combine_basis(basis, p)
                if max(radii) - min(radii) <= 1e-9 * max(1.0, max(radii)):
                    return ("ellipsoid", center, radii)
                return ("ellipsoid", center, radii, basis)
            return None
        # Mixed signs: make the distinguished axis local z and keep the frame right-handed.
        if signs[0] == signs[1]:
            single = 2
        elif signs[1] == signs[2]:
            single = 0
        else:
            single = 1
        others = [i for i in range(3) if i != single]
        e_u, e_v, e_w = basis[others[0]], basis[others[1]], basis[single]
        if _det3((e_u, e_v, e_w)) < 0.0:
            e_u = (-e_u[0], -e_u[1], -e_u[2])
        basis = (e_u, e_v, e_w)
        d = (vals[others[0]], vals[others[1]], vals[single])
        a = _project_basis(lin_t, basis)
        p = tuple(-a[i] / (2.0 * d[i]) for i in range(3))
        center = _combine_basis(basis, p)
        if abs(k) <= tol:
            radii = tuple(1.0 / math.sqrt(abs(d[i])) for i in range(3))
            return ("cone", center, radii, 2, basis)
        q_other = signs[others[0]]
        rhs = -q_other * k
        if rhs > tol:
            radii = tuple(math.sqrt(rhs / abs(d[i])) for i in range(3))
            return ("hyperboloid_one", center, radii, 2, basis)
        if rhs < -tol:
            radii = tuple(math.sqrt(-rhs / abs(d[i])) for i in range(3))
            return ("hyperboloid_two", center, radii, 2, basis)
        radii = tuple(1.0 / math.sqrt(abs(d[i])) for i in range(3))
        return ("cone", center, radii, 2, basis)

    if rank == 2:
        d0, d1 = vals[0], vals[1]
        a = _project_basis(lin_t, basis)
        k = g - a[0] * a[0] / (4.0 * d0) - a[1] * a[1] / (4.0 * d1)
        p0, p1 = -a[0] / (2.0 * d0), -a[1] / (2.0 * d1)
        if abs(a[2]) > tol:
            p2 = -k / a[2]
            center = _combine_basis(basis, (p0, p1, p2))
            radii = (1.0 / math.sqrt(abs(d0)), 1.0 / math.sqrt(abs(d1)))
            cu = -(1.0 if d0 > 0 else -1.0) / a[2]
            cv = -(1.0 if d1 > 0 else -1.0) / a[2]
            return ("paraboloid", center, radii, 2, cu, cv, basis)
        center = _combine_basis(basis, (p0, p1, 0.0))
        su = 1 if d0 > 0 else -1
        sv = 1 if d1 > 0 else -1
        if su == sv:
            rhs = -su * k
            if rhs <= tol:
                return None
            radii = (math.sqrt(rhs / abs(d0)), math.sqrt(rhs / abs(d1)), 1.0)
            return ("cylinder", center, radii, 2, False, 1.0, basis)
        if abs(k) <= tol:
            r0 = math.sqrt(abs(d0))
            r1 = math.sqrt(abs(d1))
            n0 = _unit3(_combine_basis(basis, (r0, r1, 0.0)))
            n1 = _unit3(_combine_basis(basis, (r0, -r1, 0.0)))
            return ("planes", ((center, n0), (center, n1)))
        rhs = -su * k
        radii = (math.sqrt(abs(rhs) / abs(d0)), math.sqrt(abs(rhs) / abs(d1)), 1.0)
        return ("cylinder", center, radii, 2, True, 1.0 if rhs > 0 else -1.0, basis)

    # rank == 1: parabolic cylinder; align the null-space linear term to local z.
    d0 = vals[0]
    a = _project_basis(lin_t, basis)
    k = g - a[0] * a[0] / (4.0 * d0)
    p0 = -a[0] / (2.0 * d0)
    null_norm = math.hypot(a[1], a[2])
    if null_norm <= tol:
        if abs(k) <= tol:
            offsets = (p0,)
        elif d0 * k < 0.0:
            r = math.sqrt(-k / d0)
            offsets = (p0 - r, p0 + r)
        else:
            return ("planes", ())
        normal = _unit3(basis[0])
        return ("planes", tuple(
            (_combine_basis(basis, (u_val, 0.0, 0.0)), normal)
            for u_val in offsets
        ))
    bvec = (a[1] * basis[1][0] + a[2] * basis[2][0],
            a[1] * basis[1][1] + a[2] * basis[2][1],
            a[1] * basis[1][2] + a[2] * basis[2][2])
    e_u = basis[0]
    e_w = (bvec[0] / null_norm, bvec[1] / null_norm, bvec[2] / null_norm)
    e_free = _cross3(e_w, e_u)
    rot = (e_u, e_free, e_w)
    if _det3(rot) < 0.0:
        e_free = (-e_free[0], -e_free[1], -e_free[2])
        rot = (e_u, e_free, e_w)
    center = (p0 * e_u[0] - (k / null_norm) * e_w[0],
              p0 * e_u[1] - (k / null_norm) * e_w[1],
              p0 * e_u[2] - (k / null_norm) * e_w[2])
    radii = (1.0 / math.sqrt(abs(d0)), 1.0)
    coeff_u = -(1.0 if d0 > 0 else -1.0) / null_norm
    return ("parabolic_cylinder", center, radii, 2, coeff_u, rot)


def _quadric_from_expression(text: str):
    """Second-degree F(x,y,z)=0 -> analytic quadric descriptor.

    Mirrors the role of GeoGebra's algebra kernel: classify the quadratic before choosing
    an analytic ``DrawQuadric3D`` path instead of Marching Cubes. Axis-aligned forms keep
    the canonical descriptor shapes; cross terms diagonalize the quadratic form into
    principal directions and append the rotation as the descriptor's last item.
    """
    import sympy as sp
    from sympy.parsing.sympy_parser import parse_expr

    x, y, z = sp.symbols("x y z")
    try:
        expression = parse_expr(text, local_dict={"x": x, "y": y, "z": z})
        poly = sp.Poly(expression, x, y, z)
    except Exception:
        return None
    degree = poly.total_degree()
    if degree == 1:
        return _plane_descriptor(
            [float(sp.N(poly.coeff_monomial(x))),
             float(sp.N(poly.coeff_monomial(y))),
             float(sp.N(poly.coeff_monomial(z)))],
            float(sp.N(poly.coeff_monomial(1))),
        )
    if degree != 2:
        return None

    def c(*monom) -> float:
        return float(sp.N(poly.coeff_monomial(monom[0] if len(monom) == 1 else monom)))

    q = [float(sp.N(poly.coeff_monomial(x * x))),
         float(sp.N(poly.coeff_monomial(y * y))),
         float(sp.N(poly.coeff_monomial(z * z)))]
    cross = [float(sp.N(poly.coeff_monomial(x * y))),
             float(sp.N(poly.coeff_monomial(x * z))),
             float(sp.N(poly.coeff_monomial(y * z)))]
    lin = [float(sp.N(poly.coeff_monomial(x))),
           float(sp.N(poly.coeff_monomial(y))),
           float(sp.N(poly.coeff_monomial(z)))]
    g = float(sp.N(poly.coeff_monomial(1)))
    if any(abs(v) > 1e-12 for v in cross):
        return _general_quadric(q, cross, lin, g)

    nonzero_q = [i for i, v in enumerate(q) if abs(v) > 1e-12]
    zero_q = [i for i in range(3) if i not in nonzero_q]

    # --- all three quadratic terms: ellipsoid / hyperboloid / cone -------------------
    if len(nonzero_q) == 3:
        a, b, cq = q
        center = [-lin[0] / (2 * a), -lin[1] / (2 * b), -lin[2] / (2 * cq)]
        k = g - (lin[0] ** 2 / (4 * a) + lin[1] ** 2 / (4 * b) + lin[2] ** 2 / (4 * cq))
        signs = [1 if v > 0 else -1 for v in (a, b, cq)]
        if 1e-12 < abs(k):
            if signs[0] == signs[1] == signs[2]:
                # ellipsoid only when the constant has opposite sign to the coefficients
                if (a * k < 0) and (b * k < 0) and (cq * k < 0):
                    radii = [math.sqrt(-k / a), math.sqrt(-k / b), math.sqrt(-k / cq)]
                    return ("ellipsoid", tuple(center), tuple(radii))
                return None
        else:
            if signs[0] == signs[1] == signs[2]:
                return None
        # mixed signs: the axis whose sign differs is the distinguished axis
        if signs[0] == signs[1]:
            single = 2
        elif signs[1] == signs[2]:
            single = 0
        else:
            single = 1
        if not (signs[(single + 1) % 3] == signs[(single + 2) % 3]
                and signs[single] != signs[(single + 1) % 3]):
            return None
        u_idx, v_idx, w_idx = _AXIS_BASIS[single]
        q_other = signs[u_idx]
        abs_other = abs(q[u_idx]), abs(q[v_idx]), abs(q[single])
        if abs(k) <= 1e-12:
            radii = tuple(1.0 / math.sqrt(max(1e-15, abs_other[i])) for i in range(3))
            # basis radii order (u, v, w)
            return ("cone", tuple(center), radii, single)
        rhs = -q_other * k
        if rhs > 0:
            radii = tuple(math.sqrt(rhs) / math.sqrt(abs_other[i]) for i in range(3))
            return ("hyperboloid_one", tuple(center), radii, single)
        radii = tuple(math.sqrt(-rhs) / math.sqrt(abs_other[i]) for i in range(3))
        return ("hyperboloid_two", tuple(center), radii, single)

    # --- one zero quadratic term: paraboloid or cylinder ----------------------------
    if len(nonzero_q) == 2:
        w_idx = zero_q[0]
        u_idx, v_idx, _ = _AXIS_BASIS[w_idx]
        qu, qv = q[u_idx], q[v_idx]
        cu = -lin[u_idx] / (2 * qu)
        cv = -lin[v_idx] / (2 * qv)
        center = [0.0, 0.0, 0.0]
        center[u_idx], center[v_idx] = cu, cv
        k2 = g - (lin[u_idx] ** 2 / (4 * qu) + lin[v_idx] ** 2 / (4 * qv))
        fw = lin[w_idx]
        if abs(fw) > 1e-12:
            # parabolic surface, opening along the zero-quadratic axis
            center[w_idx] = -k2 / fw
            a = 1.0 / math.sqrt(abs(qu))
            b = 1.0 / math.sqrt(abs(qv))
            coeff_u = -(1.0 if qu > 0 else -1.0) / fw
            coeff_v = -(1.0 if qv > 0 else -1.0) / fw
            return ("paraboloid", tuple(center), (a, b), w_idx, coeff_u, coeff_v)
        if abs(lin[w_idx]) > 1e-12:
            return None
        # cylinder along w_idx
        su = 1 if qu > 0 else -1
        sv = 1 if qv > 0 else -1
        if su == sv:
            rhs = -su * k2
            if rhs <= 0:
                return None
            a = math.sqrt(rhs / abs(qu))
            b = math.sqrt(rhs / abs(qv))
            return ("cylinder", tuple(center), (a, b, 1.0), w_idx, False, 1.0)
        if abs(k2) <= 1e-12:
            n0 = [0.0, 0.0, 0.0]
            n1 = [0.0, 0.0, 0.0]
            n0[u_idx] = math.sqrt(abs(qu))
            n0[v_idx] = math.sqrt(abs(qv))
            n1[u_idx] = math.sqrt(abs(qu))
            n1[v_idx] = -math.sqrt(abs(qv))
            point = tuple(center)
            return ("planes", ((point, _unit3(tuple(n0))),
                               (point, _unit3(tuple(n1)))))
        rhs = -su * k2
        if abs(rhs) <= 1e-12:
            return None
        a = math.sqrt(abs(rhs) / abs(qu))
        b = math.sqrt(abs(rhs) / abs(qv))
        sign = 1.0 if rhs > 0 else -1.0
        return ("cylinder", tuple(center), (a, b, 1.0), w_idx, True, sign)

    # --- one quadratic term: parabolic cylinder (or pair of planes) ----------------
    if len(nonzero_q) == 1:
        u_idx = nonzero_q[0]
        free = [i for i in range(3) if i != u_idx]
        qu = q[u_idx]
        cu = -lin[u_idx] / (2 * qu)
        k1 = g - lin[u_idx] ** 2 / (4 * qu)
        # With no linear term in the free axes the level set is one (double) plane or
        # two parallel planes: q_u (u-cu)^2 + k1 = 0.
        if all(abs(lin[i]) <= 1e-12 for i in free):
            base = [0.0, 0.0, 0.0]
            base[u_idx] = cu
            normal = [0.0, 0.0, 0.0]
            normal[u_idx] = 1.0
            normal_t = tuple(normal)
            if abs(k1) <= 1e-12:
                return ("planes", ((tuple(base), normal_t),))
            if qu * k1 < 0.0:
                r = math.sqrt(-k1 / qu)
                p_lo = list(base)
                p_hi = list(base)
                p_lo[u_idx] = cu - r
                p_hi[u_idx] = cu + r
                return ("planes", ((tuple(p_lo), normal_t),
                                   (tuple(p_hi), normal_t)))
            return ("planes", ())
        # find the opening axis w among the two zero terms; the other is the free extrusion
        w_candidates = [i for i in free if abs(lin[i]) > 1e-12]
        if len(w_candidates) != 1:
            return None
        w_idx = w_candidates[0]
        v_idx = next(i for i in free if i != w_idx)
        if abs(lin[v_idx]) > 1e-12:
            return None
        fw = lin[w_idx]
        center = [0.0, 0.0, 0.0]
        center[u_idx] = cu
        center[w_idx] = -k1 / fw
        center[v_idx] = 0.0
        # _AXIS_BASIS[w_idx] gives (u_free, v_free, w); we need quadratic axis as u.
        basis_u, basis_v, _ = _AXIS_BASIS[w_idx]
        if u_idx == basis_v and v_idx == basis_u:
            # swap u/v in the primitive by choosing axis mapping: handled below by radii
            pass
        a = 1.0 / math.sqrt(abs(qu))
        coeff_u = -(1.0 if qu > 0 else -1.0) / fw
        # If the quadratic axis is the basis-v axis, construct via axis basis swap not
        # available; fall back to MC for that orientation.
        if u_idx != basis_u:
            return None
        return ("parabolic_cylinder", tuple(center), (a, 1.0), w_idx, coeff_u)

    return None


def _make_function(text: str, *, implicit: bool = False):
    """Turn the demo's text into a plain Python callable using SymPy."""
    import sympy as sp
    from sympy.parsing.sympy_parser import parse_expr

    if implicit:
        x, y, z = sp.symbols("x y z")
        expression = parse_expr(text, local_dict={"x": x, "y": y, "z": z})
        fn = sp.lambdify((x, y, z), expression, modules="math")

        def evaluate3(a: float, b: float, c: float) -> float:
            value = fn(a, b, c)
            if isinstance(value, complex):
                raise ValueError("result is not real")
            return float(value)

        return evaluate3

    x, y = sp.symbols("x y")
    expression = parse_expr(text, local_dict={"x": x, "y": y})
    fn = sp.lambdify((x, y), expression, modules="math")

    def evaluate(a: float, b: float) -> float:
        value = fn(a, b)
        if isinstance(value, complex):
            raise ValueError("result is not real")
        return float(value)

    return evaluate


def main() -> int:
    app = QGuiApplication(sys.argv[:1])
    geometry = SurfaceGeometry(two_sided=True)
    grid = SurfaceGeometry()
    wire = SurfaceGeometry(primitive="lines")
    axis_geometries = {name: SurfaceGeometry() for name in ("x", "y", "z")}
    tick_geometries = {name: SurfaceGeometry() for name in ("x", "y", "z")}
    explorer = SurfaceExplorer(geometry, grid_geometry=grid,
                               axis_geometries=axis_geometries,
                               tick_geometries=tick_geometries,
                               wire_geometry=wire,
                               async_refine=True)
    explorer.rebuild()

    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("backendGeometry", geometry)
    engine.rootContext().setContextProperty("backendGridGeometry", grid)
    engine.rootContext().setContextProperty("backendWireGeometry", wire)
    for name, item in axis_geometries.items():
        engine.rootContext().setContextProperty(f"backendAxis{name.upper()}Geometry", item)
    for name, item in tick_geometries.items():
        engine.rootContext().setContextProperty(f"backendAxis{name.upper()}TicksGeometry", item)
    engine.rootContext().setContextProperty("explorer", explorer)
    qml = Path(__file__).with_suffix(".qml")
    engine.load(QUrl.fromLocalFile(str(qml)))
    if not engine.rootObjects():
        print(f"failed to load {qml}", file=sys.stderr)
        return 1
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
