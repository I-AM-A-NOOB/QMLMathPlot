# SPDX-FileCopyrightText: GeoGebra GmbH
# SPDX-FileCopyrightText: 2026 QMLMathPlot contributors
# SPDX-License-Identifier: GPL-3.0-only
# Portions derived from GeoGebra, licensed under the EUPL-1.2; modified 2026-12-27.
# Retain the upstream copyright and licence notices; see THIRD_PARTY_NOTICES.md and
# LICENSES/EUPL-1.2.txt.
"""Adaptive 3-D parametric curves, informed by GeoGebra's CurvePlotter.

The sampler uses the same screen-space criteria as GGB's CurveSegmentPlotter: at least
``max(80, width / 6)`` parameter divisions, an 8-pixel chord limit, a 5-degree angle limit
and a 16-level bisection budget.  It is a focused 3-D version: the output is world-space
MOVE_TO / LINE_TO / END operations, and the renderer builds a camera-width-aware tube mesh.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Iterable

if TYPE_CHECKING:
    from .surface import SurfaceMesh

__all__ = [
    "CurveView3D",
    "calc_arc_longitudes",
    "circle_operations",
    "ellipse_operations",
    "hyperbola_operations",
    "parabola_operations",
    "clip_operations",
    "plot_curve3d",
    "tube_mesh",
]

Point = tuple[float, float, float]
Operations = list[tuple[object, ...]]

MAX_PIXEL_DISTANCE = 8.0
MAX_ANGLE = math.radians(5.0)
MAX_DEFINED_BISECTIONS = 16
MAX_PROBLEM_BISECTIONS = 8
MIN_SAMPLE_POINTS = 80.0


def _is_finite_point(p: object) -> bool:
    return (
        isinstance(p, tuple)
        and len(p) == 3
        and all(isinstance(v, (int, float)) and math.isfinite(float(v)) for v in p)
    )


def _sub(a: Point, b: Point) -> Point:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a: Point, b: Point) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Point, b: Point) -> Point:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm(a: Point) -> float:
    return math.sqrt(_dot(a, a))


def _normalize(a: Point) -> Point:
    length = _norm(a)
    if length <= 1e-15:
        return (1.0, 0.0, 0.0)
    return (a[0] / length, a[1] / length, a[2] / length)


@dataclass(frozen=True, slots=True)
class CurveView3D:
    """A perspective camera and viewport used only for adaptive sampling and tube width."""

    eye: Point
    target: Point
    up: Point = (0.0, 0.0, 1.0)
    fov_deg: float = 45.0
    width: int = 800
    height: int = 600
    near: float = 1e-4
    far: float = 1e9

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError("viewport width and height must be positive")
        if self.fov_deg <= 0.0 or self.fov_deg >= 180.0:
            raise ValueError("fov_deg must be between 0 and 180")
        forward = _sub(self.target, self.eye)
        if _norm(forward) <= 1e-12:
            raise ValueError("eye and target must differ")
        forward = _normalize(forward)
        right = _cross(forward, self.up)
        if _norm(right) <= 1e-12:
            raise ValueError("up must not be parallel to the view direction")

    @property
    def _basis(self) -> tuple[Point, Point, Point]:
        forward = _normalize(_sub(self.target, self.eye))
        right = _normalize(_cross(forward, self.up))
        true_up = _cross(right, forward)
        return forward, right, true_up

    def project(self, point: Point) -> tuple[float, float, float] | None:
        """Project a math (z-up) point to (x, y, depth) in logical viewport pixels."""
        forward, right, true_up = self._basis
        rel = _sub(point, self.eye)
        depth = _dot(rel, forward)
        if depth <= self.near or depth >= self.far:
            return None
        focal = self.height / (2.0 * math.tan(math.radians(self.fov_deg) * 0.5))
        sx = self.width * 0.5 + _dot(rel, right) / depth * focal
        sy = self.height * 0.5 - _dot(rel, true_up) / depth * focal
        return (sx, sy, depth)

    def is_on_view(self, point: Point) -> bool:
        projected = self.project(point)
        if projected is None:
            return False
        x, y, _depth = projected
        return 0.0 <= x <= self.width and 0.0 <= y <= self.height

    def on_screen_diff(self, p0: Point, p1: Point) -> tuple[float, float]:
        a, b = self.project(p0), self.project(p1)
        if a is None or b is None:
            return (math.inf, math.inf)
        return (b[0] - a[0], b[1] - a[1])

    def world_per_pixel(self, point: Point) -> float:
        forward, _right, _up = self._basis
        depth = max(self.near, _dot(_sub(point, self.eye), forward))
        return 2.0 * depth * math.tan(math.radians(self.fov_deg) * 0.5) / self.height


def _angle_between(a: tuple[float, float], b: tuple[float, float]) -> float:
    if not all(math.isfinite(v) for v in (*a, *b)):
        return 0.0
    la = math.hypot(*a)
    lb = math.hypot(*b)
    if la <= 1e-9 or lb <= 1e-9:
        return 0.0
    cross = abs(a[0] * b[1] - a[1] * b[0])
    inner = a[0] * b[0] + a[1] * b[1]
    if inner <= 0.0:
        return math.pi
    return math.atan2(cross, inner)


def _screen_diff(view: CurveView3D, a: Point, b: Point) -> tuple[float, float]:
    pa, pb = view.project(a), view.project(b)
    if pa is None or pb is None:
        return (0.0, 0.0)
    return (pb[0] - pa[0], pb[1] - pa[1])


def _refine(
    evaluate: Callable[[float], Point],
    view: CurveView3D,
    t0: float,
    p0: Point,
    t1: float,
    p1: Point,
    depth: int,
    max_depth: int,
    max_step: float,
    out: list[Point | None],
) -> None:
    if not (_is_finite_point(p0) and _is_finite_point(p1)):
        out.append(None)
        return
    if depth < max_depth and (t1 - t0) > max_step:
        split = True
    else:
        split = False
    mid = (t0 + t1) * 0.5
    pm = evaluate(mid)
    pm_valid = _is_finite_point(pm)
    if not pm_valid:
        # An undefined midpoint is a path break; do not bridge it with a chord.
        out.append(None)
        if _is_finite_point(p1):
            out.append(p1)
        return
    if not split:
        p0s, p1s = view.project(p0), view.project(p1)
        pms = view.project(pm)
        if p0s is not None and p1s is not None:
            chord = (p1s[0] - p0s[0], p1s[1] - p0s[1])
            if math.hypot(*chord) > MAX_PIXEL_DISTANCE:
                split = True
            elif pms is not None:
                a = (pms[0] - p0s[0], pms[1] - p0s[1])
                b = (p1s[0] - pms[0], p1s[1] - pms[1])
                if _angle_between(a, b) > MAX_ANGLE:
                    split = True
    if split and depth < max_depth:
        _refine(evaluate, view, t0, p0, mid, pm, depth + 1, max_depth, max_step, out)
        _refine(evaluate, view, mid, pm, t1, p1, depth + 1, max_depth, max_step, out)
    else:
        out.append(p1)


def plot_curve3d(
    f: Callable[[float], tuple[float, float, float]],
    t_range: tuple[float, float],
    view: CurveView3D,
    *,
    max_depth: int = MAX_DEFINED_BISECTIONS,
    min_sample_points: float | None = None,
) -> Operations:
    """Sample a 3-D parametric curve into world-space MOVE_TO/LINE_TO/END operations."""
    t_min, t_max = float(t_range[0]), float(t_range[1])
    if not (math.isfinite(t_min) and math.isfinite(t_max) and t_max > t_min):
        raise ValueError("t_range must be finite and increasing")
    if max_depth < 0 or max_depth > MAX_DEFINED_BISECTIONS:
        raise ValueError("max_depth must be in [0, 16]")

    def evaluate(t: float) -> Point:
        try:
            value = f(t)
            return (float(value[0]), float(value[1]), float(value[2]))
        except (ValueError, TypeError, IndexError, ZeroDivisionError, OverflowError):
            return (math.nan, math.nan, math.nan)

    if min_sample_points is None:
        min_points = max(MIN_SAMPLE_POINTS, float(view.width) / 6.0)
    else:
        min_points = max(8.0, float(min_sample_points))
    max_step = (t_max - t_min) / min_points
    p0 = evaluate(t_min)
    p1 = evaluate(t_max)
    out: list[Point | None] = [p0]
    _refine(evaluate, view, t_min, p0, t_max, p1, 0, max_depth, max_step, out)
    operations: Operations = []
    has_current = False
    last: Point | None = None
    for point in out:
        if not _is_finite_point(point):
            if has_current:
                operations.append(("END",))
            has_current = False
            last = None
            continue
        p = point
        if not has_current or last is None:
            operations.append(("MOVE_TO", p[0], p[1], p[2]))
            has_current = True
        elif p != last:
            operations.append(("LINE_TO", p[0], p[1], p[2]))
        last = p
    if has_current:
        operations.append(("END",))
    return operations


def calc_arc_longitudes(radius: float, pixels_per_world: float,
                       *, max_longitude: int = 1024) -> int:
    """GGB PlotterBrush.calcArcLongitudesNeeded: choose circle segment count.

    GGB doubles the longitude from 8 while ``longitude**2 <= 4 * radius * pi * scale``
    (screen-space radius times pi), capped at the backend's maximum.  This keeps a
    circle visually round instead of letting an adaptive curve sampler collapse it.
    """
    if radius <= 0.0 or pixels_per_world <= 0.0:
        raise ValueError("radius and pixels_per_world must be positive")
    if max_longitude < 8:
        raise ValueError("max_longitude must be at least 8")
    size = radius * math.pi * pixels_per_world
    if size > 262144.0:
        return max_longitude
    longitude = 8
    while longitude * longitude <= 4.0 * size and longitude < max_longitude:
        longitude *= 2
    return min(longitude, max_longitude)


def _orthonormal_basis(normal: Point) -> tuple[Point, Point, Point]:
    n = _normalize(normal)
    # Prefer the x axis as the first in-plane axis so an xy ellipse has semi_u on x.
    ref = (1.0, 0.0, 0.0)
    if abs(_dot(n, ref)) > 0.9:
        ref = (0.0, 1.0, 0.0)
    u = _normalize(_sub(ref, (n[0] * _dot(ref, n), n[1] * _dot(ref, n), n[2] * _dot(ref, n))))
    v = _normalize(_cross(n, u))
    return u, v, n


def circle_operations(center: Point, normal: Point, radius: float,
                      view: CurveView3D, *, max_longitude: int = 1024) -> Operations:
    """Analytic circle operations (GGB DrawConic3D circle path)."""
    if radius <= 0.0:
        raise ValueError("radius must be positive")
    u, v, _n = _orthonormal_basis(normal)
    scale = 1.0 / view.world_per_pixel(center)
    longitude = calc_arc_longitudes(radius, scale, max_longitude=max_longitude)
    points: list[Point] = []
    for i in range(longitude + 1):
        angle = 2.0 * math.pi * i / longitude
        ca, sa = math.cos(angle), math.sin(angle)
        points.append((
            center[0] + radius * (u[0] * ca + v[0] * sa),
            center[1] + radius * (u[1] * ca + v[1] * sa),
            center[2] + radius * (u[2] * ca + v[2] * sa),
        ))
    ops: Operations = [("MOVE_TO", points[0][0], points[0][1], points[0][2])]
    for p in points[1:]:
        ops.append(("LINE_TO", p[0], p[1], p[2]))
    ops.append(("END",))
    return ops


def ellipse_operations(center: Point, normal: Point, semi_u: float, semi_v: float,
                       view: CurveView3D, *, angle_u: float = 0.0,
                       longitude: int | None = None, max_longitude: int = 1024) -> Operations:
    """Analytic ellipse operations in the plane ``normal`` (GGB arcEllipse path)."""
    if semi_u <= 0.0 or semi_v <= 0.0:
        raise ValueError("semi-axes must be positive")
    u, v, _n = _orthonormal_basis(normal)
    if angle_u:
        ca, sa = math.cos(angle_u), math.sin(angle_u)
        u2 = (u[0] * ca + v[0] * sa, u[1] * ca + v[1] * sa, u[2] * ca + v[2] * sa)
        v2 = (-u[0] * sa + v[0] * ca, -u[1] * sa + v[1] * ca, -u[2] * sa + v[2] * ca)
        u, v = u2, v2
    if longitude is None:
        scale = 1.0 / view.world_per_pixel(center)
        longitude = max(64, calc_arc_longitudes(max(semi_u, semi_v), scale,
                                                max_longitude=max_longitude))
    if longitude < 8:
        raise ValueError("longitude must be at least 8")
    points: list[Point] = []
    for i in range(longitude + 1):
        angle = 2.0 * math.pi * i / longitude
        ca, sa = math.cos(angle), math.sin(angle)
        points.append((
            center[0] + semi_u * ca * u[0] + semi_v * sa * v[0],
            center[1] + semi_u * ca * u[1] + semi_v * sa * v[1],
            center[2] + semi_u * ca * u[2] + semi_v * sa * v[2],
        ))
    ops: Operations = [("MOVE_TO", points[0][0], points[0][1], points[0][2])]
    for p in points[1:]:
        ops.append(("LINE_TO", p[0], p[1], p[2]))
    ops.append(("END",))
    return ops


def _interval_along_box(center: Point, direction: Point, lo: Point, hi: Point) -> tuple[float, float]:
    values = []
    for x in (lo[0], hi[0]):
        for y in (lo[1], hi[1]):
            for z in (lo[2], hi[2]):
                p = (x - center[0], y - center[1], z - center[2])
                values.append(_dot(p, direction))
    return min(values), max(values)


def _polyline_ops(points: list[Point]) -> Operations:
    if not points:
        return []
    ops: Operations = [("MOVE_TO", points[0][0], points[0][1], points[0][2])]
    for p in points[1:]:
        ops.append(("LINE_TO", p[0], p[1], p[2]))
    ops.append(("END",))
    return ops


def hyperbola_operations(center: Point, normal: Point, semi_transverse: float,
                         semi_conjugate: float, view: CurveView3D, *,
                         bounds_min: Point = (-1.0, -1.0, -1.0),
                         bounds_max: Point = (1.0, 1.0, 1.0),
                         max_points: int = 512) -> Operations:
    """Analytic hyperbola branches (GGB DrawConic3D.updateHyperbola)."""
    a, b = float(semi_transverse), float(semi_conjugate)
    if a <= 0.0 or b <= 0.0:
        raise ValueError("semi-axes must be positive")
    u, v, _n = _orthonormal_basis(normal)
    scale = 1.0 / view.world_per_pixel(center)
    ops: Operations = []
    for sigma in (1.0, -1.0):
        direction = (u[0] * sigma, u[1] * sigma, u[2] * sigma)
        _lo, hi = _interval_along_box(center, direction, bounds_min, bounds_max)
        if hi <= a:
            continue
        t_max = math.acosh(max(1.0, hi / a))
        n = calc_arc_longitudes(max(a * math.cosh(t_max), b * math.sinh(t_max)),
                               scale, max_longitude=max_points)
        n = max(16, min(max_points, n * 4))
        pts: list[Point] = []
        for i in range(n + 1):
            t = -t_max + 2.0 * t_max * i / n
            ch, sh = math.cosh(t), math.sinh(t)
            pts.append((
                center[0] + sigma * a * ch * u[0] + b * sh * v[0],
                center[1] + sigma * a * ch * u[1] + b * sh * v[1],
                center[2] + sigma * a * ch * u[2] + b * sh * v[2],
            ))
        ops.extend(_polyline_ops(pts))
    return ops


def parabola_operations(center: Point, normal: Point, p: float,
                        view: CurveView3D, *,
                        bounds_min: Point = (-1.0, -1.0, -1.0),
                        bounds_max: Point = (1.0, 1.0, 1.0),
                        max_points: int = 512) -> Operations:
    """Analytic parabola (GGB DrawConic3D.updateParabola)."""
    p = float(p)
    if p <= 0.0:
        raise ValueError("p must be positive")
    u, v, _n = _orthonormal_basis(normal)
    _lo, hi = _interval_along_box(center, u, bounds_min, bounds_max)
    if hi <= 0.0:
        return []
    t_max = math.sqrt(2.0 * hi / p)
    scale = 1.0 / view.world_per_pixel(center)
    radius = max(p * t_max * t_max * 0.5, p * t_max)
    n = calc_arc_longitudes(max(1e-9, radius), scale, max_longitude=max_points)
    n = max(32, min(max_points, n * 4))
    pts: list[Point] = []
    for i in range(n + 1):
        t = -t_max + 2.0 * t_max * i / n
        uu = p * t * t * 0.5
        vv = p * t
        pts.append((
            center[0] + uu * u[0] + vv * v[0],
            center[1] + uu * u[1] + vv * v[1],
            center[2] + uu * u[2] + vv * v[2],
        ))
    return _polyline_ops(pts)


def _paths(operations: Iterable[tuple[object, ...]]) -> list[list[Point]]:
    paths: list[list[Point]] = []
    current: list[Point] = []
    for op in operations:
        kind = op[0]
        if kind == "MOVE_TO":
            if current:
                paths.append(current)
            current = [(float(op[1]), float(op[2]), float(op[3]))]  # type: ignore[arg-type]
        elif kind == "LINE_TO" and current:
            current.append((float(op[1]), float(op[2]), float(op[3])))  # type: ignore[arg-type]
        elif kind == "END":
            if current:
                paths.append(current)
            current = []
    if current:
        paths.append(current)
    return paths


def _clip_segment(p0: Point, p1: Point, lo: Point, hi: Point) -> tuple[Point, Point] | None:
    """Liang-Barsky clip of one 3-D segment against an axis-aligned box."""
    d = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
    t0, t1 = 0.0, 1.0
    for axis in range(3):
        if abs(d[axis]) < 1e-15:
            if p0[axis] < lo[axis] or p0[axis] > hi[axis]:
                return None
            continue
        inv = 1.0 / d[axis]
        a = (lo[axis] - p0[axis]) * inv
        b = (hi[axis] - p0[axis]) * inv
        enter, leave = (a, b) if a <= b else (b, a)
        t0 = max(t0, enter)
        t1 = min(t1, leave)
        if t0 > t1 + 1e-12:
            return None
    return (
        (p0[0] + d[0] * t0, p0[1] + d[1] * t0, p0[2] + d[2] * t0),
        (p0[0] + d[0] * t1, p0[1] + d[1] * t1, p0[2] + d[2] * t1),
    )


def clip_operations(operations: Operations, lo: Point, hi: Point) -> Operations:
    """Clip world-space path operations to an axis-aligned box.

    GGB renders into a clipping cube; a conic/curve is cut at the cube faces.  Rebuilding
    the clipped polyline here keeps us from drawing outside that visible range (a full
    tube otherwise stays visible until the GPU frustum cuts it at the viewport edge).
    """
    if any(hi[i] <= lo[i] for i in range(3)):
        return []
    out: Operations = []
    current: Point | None = None
    active = False
    last: Point | None = None

    def end_path() -> None:
        nonlocal active, last
        if active:
            out.append(("END",))
        active = False
        last = None

    for operation in operations:
        kind = operation[0]
        if kind == "MOVE_TO":
            end_path()
            current = (float(operation[1]), float(operation[2]), float(operation[3]))
        elif kind == "LINE_TO":
            point = (float(operation[1]), float(operation[2]), float(operation[3]))
            if current is None:
                current = point
                continue
            clipped = _clip_segment(current, point, lo, hi)
            if clipped is None:
                end_path()
                current = point
                continue
            start, end = clipped
            if not active or last is None or _norm(_sub(last, start)) > 1e-12:
                out.append(("MOVE_TO", start[0], start[1], start[2]))
                active = True
            if _norm(_sub(end, start)) > 1e-12:
                out.append(("LINE_TO", end[0], end[1], end[2]))
                last = end
            else:
                last = start
            # If the segment left the box, the next visible segment must start a new path.
            if _norm(_sub(end, point)) > 1e-12:
                end_path()
            current = point
        elif kind == "END":
            end_path()
            current = None
    end_path()
    return out


def tube_mesh(
    operations: Operations,
    view: CurveView3D,
    *,
    line_width: float = 3.0,
    sides: int = 6,
) -> SurfaceMesh:
    """Turn world 3-D operations into a camera-width-aware triangle tube mesh."""
    from .surface import SurfaceMesh

    if sides < 3:
        raise ValueError("sides must be at least 3")
    if line_width <= 0.0:
        raise ValueError("line_width must be positive")
    positions: list[Point] = []
    normals: list[Point] = []
    indices: list[int] = []
    for path in _paths(operations):
        if len(path) < 2:
            continue
        # Remove consecutive duplicates while preserving endpoints.
        clean = [path[0]]
        for p in path[1:]:
            if _norm(_sub(p, clean[-1])) > 1e-12:
                clean.append(p)
        if len(clean) < 2:
            continue
        base = len(positions)
        tangents: list[Point] = []
        for i, p in enumerate(clean):
            prev_p = clean[i - 1] if i > 0 else p
            next_p = clean[i + 1] if i + 1 < len(clean) else p
            tangent = _sub(next_p, prev_p)
            if _norm(tangent) <= 1e-12:
                tangent = _sub(clean[min(i + 1, len(clean) - 1)], p)
            tangents.append(_normalize(tangent))
        ref = (0.0, 0.0, 1.0)
        if abs(_dot(tangents[0], ref)) > 0.9:
            ref = (1.0, 0.0, 0.0)
        normal = _normalize(_cross(tangents[0], ref))
        for i, p in enumerate(clean):
            t = tangents[i]
            if i > 0:
                transported = _sub(normal, (t[0] * _dot(normal, t), t[1] * _dot(normal, t), t[2] * _dot(normal, t)))
                normal = _normalize(transported) if _norm(transported) > 1e-12 else _normalize(_cross(t, ref))
            binormal = _cross(t, normal)
            radius = 0.5 * line_width * view.world_per_pixel(p)
            for j in range(sides):
                angle = 2.0 * math.pi * j / sides
                radial = (
                    normal[0] * math.cos(angle) + binormal[0] * math.sin(angle),
                    normal[1] * math.cos(angle) + binormal[1] * math.sin(angle),
                    normal[2] * math.cos(angle) + binormal[2] * math.sin(angle),
                )
                positions.append((p[0] + radial[0] * radius, p[1] + radial[1] * radius, p[2] + radial[2] * radius))
                normals.append(radial)
        for i in range(len(clean) - 1):
            ring0 = base + i * sides
            ring1 = base + (i + 1) * sides
            for j in range(sides):
                a = ring0 + j
                b = ring0 + (j + 1) % sides
                c = ring1 + j
                d = ring1 + (j + 1) % sides
                # Outward-facing winding for the radial normals.
                indices.extend((a, b, c, b, d, c))
    if not positions:
        return SurfaceMesh((), (), (), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    xs = [p[0] for p in positions]
    ys = [p[1] for p in positions]
    zs = [p[2] for p in positions]
    return SurfaceMesh(
        tuple(positions),
        tuple(normals),
        tuple(indices),
        (min(xs), min(ys), min(zs)),
        (max(xs), max(ys), max(zs)),
    )
