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
    AdaptiveSurfaceBuilder,
    CurveView3D,
    adaptive_surface,
    axes_labels,
    axes_meshes,
    axis_ticks_meshes,
    camera_axis_layout,
    circle_operations,
    clip_operations,
    ellipsoid_mesh,
    grid_mesh,
    implicit_resolution,
    implicit_surface,
    plot_curve3d,
    regular_surface,
    tube_mesh,
)
from qmlmathplot3d.qtquick3d import SurfaceGeometry


def _auto_curve_t_range(fn, extents: tuple[float, float, float],
                         fallback: tuple[float, float] = (-2.0 * math.pi, 2.0 * math.pi),
                         samples: int = 512,
                         center: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> tuple[float, float]:
    """Choose a parameter window for the demo's curve from the visible clipping box.

    GeoGebra takes the clipping-cube range for ``GeoFunction`` curves; a parametric
    curve has an explicit parameter interval, but this explorer does not spell one out.
    Open curves (a coordinate grows with t) get the t interval that stays inside the
    visible x/y/z range; bounded/periodic curves keep the full fallback interval.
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

    def __init__(self, geometry: SurfaceGeometry, *, grid_geometry: SurfaceGeometry | None = None,
                 axis_geometries: dict[str, SurfaceGeometry] | None = None,
                 tick_geometries: dict[str, SurfaceGeometry] | None = None,
                 async_refine: bool = False,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._geometry = geometry
        self._grid_geometry = grid_geometry
        self._axis_geometries = axis_geometries or {}
        self._tick_geometries = tick_geometries or {}
        self._labels: list[dict[str, object]] = []
        self._extent = 0.0
        self._step = 0.0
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
        self._vertices = 0
        self._triangles = 0
        self._build_ms = 0.0
        self._needs_refine = False
        self._callable_key: tuple[str, str] | None = None
        self._callable = None
        self._ellipsoid_key: str | None = None
        self._ellipsoid: tuple[tuple[float, float, float], tuple[float, float, float]] | None = None
        self._async_refine = bool(async_refine)
        self._last_live_mesh = 0.0
        self._builder: AdaptiveSurfaceBuilder | None = None
        self._refine_timer = QTimer(self)
        self._refine_timer.setInterval(16)
        self._refine_timer.timeout.connect(self._refine_step)

    @Property(str, notify=expressionChanged)
    def expression(self) -> str:
        return self._expression

    @Property(str, notify=modeChanged)
    def mode(self) -> str:
        return self._mode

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
            if self._async_refine and self._mode == "surface":
                self._needs_refine = False
                self._start_refinement()
            else:
                self._rebuild()
        elif self._mesh is not None:
            self._update_axes(self._mesh)

    @Slot(str)
    def setMode(self, mode: str) -> None:
        if mode not in ("surface", "implicit", "curve", "circle"):
            return
        if mode == self._mode:
            return
        self._mode = mode
        if mode == "implicit":
            self._expression = "x*x + y*y + z*z - 1"
        elif mode == "curve":
            self._expression = "cos(t), sin(t), t / 3"
        elif mode == "circle":
            self._expression = "2"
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
            elif self._mode == "circle":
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
        extents, _ = camera_axis_layout(
            self._view_distance, 45.0, int(self._view_width), int(self._view_height),
        )
        ex, ey, _ez = extents
        tx, ty, _tz = self._target
        self._builder = AdaptiveSurfaceBuilder(
            fn,
            x_range=(tx - ex, tx + ex),
            y_range=(ty - ey, ty + ey),
            pixel_tolerance=self._tolerance,
            max_depth=self._max_depth,
            min_depth=1,
            view=self._camera_view(),
        )
        self._builder.step(time_budget_ms=4.0)
        self._refine_timer.start()

    def _refine_step(self) -> None:
        builder = self._builder
        if builder is None:
            self._refine_timer.stop()
            return
        started = time.perf_counter()
        builder.step(time_budget_ms=4.0)
        if not builder.done:
            return
        self._refine_timer.stop()
        self._builder = None
        mesh = builder.mesh()
        self._mesh = mesh
        self._geometry.set_two_sided(self._mode in ("surface", "implicit"))
        self._geometry.set_mesh(mesh)
        self._update_axes(mesh)
        self._vertices = mesh.vertex_count
        self._triangles = mesh.triangle_count
        self._build_ms = (time.perf_counter() - started) * 1000.0
        self.statsChanged.emit()

    def _rebuild(self, *, live: bool = False) -> None:
        self._cancel_refinement()
        self._needs_refine = bool(live)
        if live and self._mode in ("curve", "circle", "implicit"):
            now = time.perf_counter()
            # The camera animation updates at ~60 Hz; rebuilding the tube mesh every tick
            # costs more than a frame in Python.  Keep the world-space mesh and rebuild it
            # at ~30 Hz, updating the axis range on the skipped ticks instead.
            if now - self._last_live_mesh < 0.055 and self._mesh is not None:
                self._update_axes(self._mesh)
                return
            self._last_live_mesh = now
        try:
            if self._mode == "circle":
                radius = float(self._expression)
                if radius <= 0.0:
                    raise ValueError("radius must be positive")
                fn = None
            else:
                fn = self._callable_for_current()
        except Exception as exc:  # show the parser error in the UI
            self._error = str(exc)
            self.errorChanged.emit()
            return
        started = time.perf_counter()
        extents, _ = camera_axis_layout(
            self._view_distance, 45.0, int(self._view_width), int(self._view_height),
        )
        ex, ey, ez = extents
        tx, ty, tz = self._target
        bounds_min = (tx - ex, ty - ey, tz - ez)
        bounds_max = (tx + ex, ty + ey, tz + ez)
        if self._mode == "implicit":
            if self._ellipsoid_key != self._expression:
                self._ellipsoid = _ellipsoid_from_expression(self._expression)
                self._ellipsoid_key = self._expression
            quadric = self._ellipsoid
            if quadric is not None:
                # GGB draws spheres/ellipsoids as analytic longitude/latitude quadrics,
                # not Marching Cubes; this keeps them round under zoom.
                center, radii = quadric
                view = self._camera_view()
                mesh = ellipsoid_mesh(center, radii, view,
                                      longitude=32 if live else None)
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
        elif self._mode == "curve":
            view = self._camera_view()
            t_range = _auto_curve_t_range(fn, extents, center=(tx, ty, tz))
            if live:
                operations = plot_curve3d(
                    fn, t_range, view,
                    max_depth=7, min_sample_points=max(48.0, float(self._view_width) / 14.0),
                )
            else:
                operations = plot_curve3d(fn, t_range, view)
            operations = clip_operations(operations, bounds_min, bounds_max)
            mesh = tube_mesh(operations, view, line_width=3.0, sides=6 if live else 16)
        elif self._mode == "circle":
            view = self._camera_view()
            operations = circle_operations((0.0, 0.0, 0.0), (0.0, 0.0, 1.0),
                                           radius, view)
            operations = clip_operations(operations, bounds_min, bounds_max)
            mesh = tube_mesh(operations, view, line_width=3.0, sides=6 if live else 16)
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
        self._build_ms = (time.perf_counter() - started) * 1000.0
        self._mesh = mesh
        self._geometry.set_two_sided(self._mode in ("surface", "implicit"))
        self._geometry.set_mesh(mesh)
        self._update_axes(mesh)
        self._vertices = mesh.vertex_count
        self._triangles = mesh.triangle_count
        self._error = ""
        self.errorChanged.emit()
        self.statsChanged.emit()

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
        axis_radius = world_per_pixel * 1.25
        tick_radius = world_per_pixel * 1.75
        tick_length = world_per_pixel * 10.0
        grid_radius = world_per_pixel * 0.45
        center = (tx, ty, tz)
        layout = (extents, step, center, axis_radius, tick_radius, tick_length, grid_radius)
        if layout != self._layout:
            self._layout = layout
            self._extent = max(extents)
            self._step = step
            if self._grid_geometry is not None:
                self._grid_geometry.set_mesh(
                    grid_mesh(extents, step=step, radius=grid_radius, center=center))
            axes = axes_meshes(extents, axis_radius=axis_radius, center=center)
            ticks = axis_ticks_meshes(extents, step=step, tick_radius=tick_radius,
                                      tick_length=tick_length, center=center)
            for name, geometry in self._axis_geometries.items():
                geometry.set_mesh(axes[name])
            for name, geometry in self._tick_geometries.items():
                geometry.set_mesh(ticks[name])
            self._labels = axes_labels(extents, step=step, center=center)
            self.rangeChanged.emit()
            self.labelsChanged.emit()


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
    """Recognise an axis-aligned ellipsoid/sphere in the demo's F(x,y,z) input.

    The library itself does not parse algebra; this host-side convenience mirrors the
    role of GeoGebra's algebra kernel, which classifies a quadratic as a quadric before
    choosing DrawQuadric3D instead of the implicit Marching-Cubes path.
    """
    import sympy as sp
    from sympy.parsing.sympy_parser import parse_expr

    x, y, z = sp.symbols("x y z")
    try:
        expression = parse_expr(text, local_dict={"x": x, "y": y, "z": z})
        poly = sp.Poly(expression, x, y, z)
    except Exception:
        return None
    if poly.total_degree() != 2:
        return None
    a = poly.coeff_monomial(x * x)
    b = poly.coeff_monomial(y * y)
    c = poly.coeff_monomial(z * z)
    if not (a and b and c):
        return None
    # Reject cross terms and other quadratic monomials.
    if any(poly.coeff_monomial(m) != 0 for m in (x * y, x * z, y * z)):
        return None
    d = poly.coeff_monomial(x)
    e = poly.coeff_monomial(y)
    f = poly.coeff_monomial(z)
    g = poly.coeff_monomial(1)
    cx, cy, cz = -d / (2 * a), -e / (2 * b), -f / (2 * c)
    g0 = g - (a * cx * cx + b * cy * cy + c * cz * cz)
    if not (a * g0 < 0 and b * g0 < 0 and c * g0 < 0):
        return None
    radii = (sp.sqrt(-g0 / a), sp.sqrt(-g0 / b), sp.sqrt(-g0 / c))
    if any(not r.is_real or float(r) <= 0.0 for r in radii):
        return None
    return (float(cx), float(cy), float(cz)), tuple(float(r) for r in radii)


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
    axis_geometries = {name: SurfaceGeometry() for name in ("x", "y", "z")}
    tick_geometries = {name: SurfaceGeometry() for name in ("x", "y", "z")}
    explorer = SurfaceExplorer(geometry, grid_geometry=grid,
                               axis_geometries=axis_geometries,
                               tick_geometries=tick_geometries,
                               async_refine=True)
    explorer.rebuild()

    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("backendGeometry", geometry)
    engine.rootContext().setContextProperty("backendGridGeometry", grid)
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
