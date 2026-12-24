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

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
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
    grid_mesh,
    implicit_surface,
    plot_curve3d,
    tube_mesh,
)
from qmlmathplot3d.qtquick3d import SurfaceGeometry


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
        self._view_width = 900.0
        self._view_height = 700.0
        self._mesh = None
        self._layout: tuple[tuple[float, float, float], float] | None = None
        self._mode = "surface"
        self._expression = "sin(x) * cos(y)"
        self._error = ""
        self._tolerance = 1.5
        self._max_depth = 7
        self._resolution = 24
        self._vertices = 0
        self._triangles = 0
        self._build_ms = 0.0
        self._callable_key: tuple[str, str] | None = None
        self._callable = None
        self._surface_builder: AdaptiveSurfaceBuilder | None = None
        self._surface_builder_key: tuple[object, ...] | None = None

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
        value = max(8, min(64, int(value)))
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
        """Update the sampling camera.

        ``interactive`` refreshes the visible axis range/ticks immediately while a drag or
        wheel is in progress but defers the expensive mesh rebuild; call with
        ``interactive=False`` when the gesture stops to refine the surface/curve.
        """
        yaw, pitch = float(yaw), float(pitch)
        distance = max(0.1, float(distance))
        width = max(1.0, float(width))
        height = max(1.0, float(height))
        old_scale = (self._view_distance, self._view_width, self._view_height)
        changed = (yaw, pitch, distance, width, height) != (
            self._yaw, self._pitch, self._view_distance, self._view_width, self._view_height
        )
        scale_changed = (distance, width, height) != old_scale
        self._yaw, self._pitch = yaw, pitch
        self._view_distance = distance
        self._view_width, self._view_height = width, height
        if interactive:
            # Rotation does not change the clipping range or the sampled geometry: let the
            # existing mesh rotate.  Only zoom/resize rebuilds the surface, and it keeps the
            # full tolerance (incremental steps make the update cheap enough).
            if self._mode == "surface":
                if scale_changed:
                    self._rebuild(live=True)
            elif self._mode == "curve":
                if changed:
                    self._rebuild(live=True)
                elif self._mesh is not None:
                    self._update_axes(self._mesh)
            elif self._mesh is not None:
                self._update_axes(self._mesh)
            return
        self._surface_builder = None
        self._surface_builder_key = None
        if self._mode == "surface":
            if scale_changed:
                self._rebuild()
        elif self._mode == "curve":
            self._rebuild()
        elif self._mesh is not None:
            self._update_axes(self._mesh)

    @Slot(str)
    def setMode(self, mode: str) -> None:
        if mode not in ("surface", "implicit", "curve"):
            return
        if mode == self._mode:
            return
        self._mode = mode
        if mode == "implicit":
            self._expression = "x*x + y*y + z*z - 1"
        elif mode == "curve":
            self._expression = "cos(t), sin(t), t / 3"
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
            else:
                fn = _make_function(self._expression, implicit=self._mode == "implicit")
            self._callable_key = key
            self._callable = fn
        return self._callable

    def _rebuild(self, *, live: bool = False) -> None:
        try:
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
        if self._mode == "implicit":
            mesh = implicit_surface(
                fn,
                bounds=((-ex, -ey, -ez), (ex, ey, ez)),
                resolution=self._resolution,
            )
        elif self._mode == "curve":
            view = self._camera_view()
            operations = plot_curve3d(fn, (-2.0 * math.pi, 2.0 * math.pi), view)
            mesh = tube_mesh(operations, view, line_width=3.0, sides=8)
        else:
            # GGB samples z=f(x,y) over the visible clipping-cube x/y range, not a fixed
            # domain: the adaptive surface follows the camera scale.  Rotation keeps the
            # current mesh; zoom/resize uses the incremental builder with the same target
            # tolerance, advancing under a per-frame budget until the gesture stops.
            view = self._camera_view()
            if live:
                key = (self._mode, self._expression, -ex, ex, -ey, ey,
                       self._tolerance, self._max_depth)
                builder = self._surface_builder
                if builder is None or self._surface_builder_key != key:
                    builder = AdaptiveSurfaceBuilder(
                        fn,
                        x_range=(-ex, ex),
                        y_range=(-ey, ey),
                        pixel_tolerance=self._tolerance,
                        max_depth=self._max_depth,
                        min_depth=2,
                        view=view,
                    )
                    self._surface_builder = builder
                    self._surface_builder_key = key
                else:
                    builder.set_view(view)
                builder.step(time_budget_ms=8.0)
                mesh = builder.mesh()
            else:
                self._surface_builder = None
                self._surface_builder_key = None
                mesh = adaptive_surface(
                    fn,
                    x_range=(-ex, ex),
                    y_range=(-ey, ey),
                    pixel_tolerance=self._tolerance,
                    max_depth=self._max_depth,
                    min_depth=1,
                    view=view,
                )
        self._build_ms = (time.perf_counter() - started) * 1000.0
        self._mesh = mesh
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
        return CurveView3D(eye=(x, -z, y), target=(0.0, 0.0, 0.0), fov_deg=45.0,
                           width=int(self._view_width), height=int(self._view_height))

    def _update_axes(self, mesh) -> None:
        # GGB follows the clipping-cube/view scale: the visible world half-extents come
        # from the camera and viewport, and tick spacing is the 1/2/5 rule for ~100 px.
        # The surface x/y range is the same visible extent (see _rebuild).
        extents, step = camera_axis_layout(
            self._view_distance, 45.0, int(self._view_width), int(self._view_height),
        )
        layout = (extents, step)
        if layout != self._layout:
            self._layout = layout
            self._extent = max(extents)
            self._step = step
            if self._grid_geometry is not None:
                self._grid_geometry.set_mesh(grid_mesh(extents, step=step))
            axes = axes_meshes(extents)
            ticks = axis_ticks_meshes(extents, step=step)
            for name, geometry in self._axis_geometries.items():
                geometry.set_mesh(axes[name])
            for name, geometry in self._tick_geometries.items():
                geometry.set_mesh(ticks[name])
            self._labels = axes_labels(extents, step=step)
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
                               tick_geometries=tick_geometries)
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
