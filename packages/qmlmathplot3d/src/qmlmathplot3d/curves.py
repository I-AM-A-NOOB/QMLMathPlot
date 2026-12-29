# SPDX-FileCopyrightText: GeoGebra GmbH
# SPDX-FileCopyrightText: 2026 QMLMathPlot contributors
# SPDX-License-Identifier: GPL-3.0-only
# Portions derived from GeoGebra, licensed under the EUPL-1.2; modified 2026-12-28.
# Retain the upstream copyright and licence notices; see THIRD_PARTY_NOTICES.md and
# LICENSES/EUPL-1.2.txt.
"""Adaptive 3-D parametric curves, informed by GeoGebra's CurvePlotter.

The sampler follows GGB's CurveSegmentPlotter: at least ``max(80, width / 6)`` parameter
divisions, a 10-pixel chord limit, a 10-degree angle limit (45 degrees off screen), a
16-level bisection budget, problem-interval bisection for undefined endpoints and an
``isContinuous`` check before a max-depth jump becomes a MOVE_TO.  The output is
world-space MOVE_TO / LINE_TO / END operations, and the renderer builds a camera-width
aware tube mesh.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable, Iterable

if TYPE_CHECKING:
    from .surface import SurfaceMesh

__all__ = [
    "CurveView3D",
    "CURVE_LONGITUDE_MAX",
    "CURVE_TUBE_SIDES",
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

MAX_PIXEL_DISTANCE = 10.0  # GGB CurveSegmentPlotter.MAX_PIXEL_DISTANCE
MAX_ANGLE = math.radians(10.0)  # GGB CurveSegmentInfo.MAX_ANGLE
MAX_ANGLE_OFF_SCREEN = math.radians(45.0)
MAX_BEND = math.tan(MAX_ANGLE)
MAX_BEND_OFF_SCREEN = math.tan(MAX_ANGLE_OFF_SCREEN)
MAX_DEFINED_BISECTIONS = 16
MAX_PROBLEM_BISECTIONS = 8
MAX_CONTINUITY_BISECTIONS = 8
MIN_SAMPLE_POINTS = 80.0
#: GGB ManagerShaders caps curve/conic longitude at 64 (Manager's old backend allowed 1024;
#: the shaders backend, which is the current renderer, returns 64 for default and max).
CURVE_LONGITUDE_MAX = 64
#: GGB EuclidianView3D.getLatitudes(): cross-section splits of the curve brush tube.
CURVE_TUBE_SIDES = 8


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
    _forward: Point = field(init=False, repr=False, compare=False)
    _right: Point = field(init=False, repr=False, compare=False)
    _true_up: Point = field(init=False, repr=False, compare=False)
    _focal: float = field(init=False, repr=False, compare=False)
    _half_width: float = field(init=False, repr=False, compare=False)
    _half_height: float = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError("viewport width and height must be positive")
        if self.fov_deg <= 0.0 or self.fov_deg >= 180.0:
            raise ValueError("fov_deg must be between 0 and 180")
        forward = _sub(self.target, self.eye)
        if _norm(forward) <= 1e-12:
            raise ValueError("eye and target must differ")
        forward = _normalize(forward)
        right_raw = _cross(forward, self.up)
        if _norm(right_raw) <= 1e-12:
            raise ValueError("up must not be parallel to the view direction")
        right = _normalize(right_raw)
        focal = self.height / (2.0 * math.tan(math.radians(self.fov_deg) * 0.5))
        object.__setattr__(self, "_forward", forward)
        object.__setattr__(self, "_right", right)
        object.__setattr__(self, "_true_up", _cross(right, forward))
        object.__setattr__(self, "_focal", focal)
        object.__setattr__(self, "_half_width", self.width * 0.5)
        object.__setattr__(self, "_half_height", self.height * 0.5)

    @property
    def _basis(self) -> tuple[Point, Point, Point]:
        return self._forward, self._right, self._true_up

    def project(self, point: Point) -> tuple[float, float, float] | None:
        """Project a math (z-up) point to (x, y, depth) in logical viewport pixels."""
        ex, ey, ez = self.eye
        rx, ry, rz = point[0] - ex, point[1] - ey, point[2] - ez
        fx, fy, fz = self._forward
        depth = rx * fx + ry * fy + rz * fz
        if not (self.near < depth < self.far):
            return None
        rgx, rgy, rgz = self._right
        ux, uy, uz = self._true_up
        inv_depth_focal = self._focal / depth
        sx = self._half_width + (rx * rgx + ry * rgy + rz * rgz) * inv_depth_focal
        sy = self._half_height - (rx * ux + ry * uy + rz * uz) * inv_depth_focal
        return (sx, sy, depth)

    def is_on_view(self, point: Point) -> bool:
        projected = self.project(point)
        if projected is None:
            return False
        x, y, _depth = projected
        return 0.0 <= x <= self.width and 0.0 <= y <= self.height

    def is_segment_off_view(self, p0: Point, p1: Point) -> bool:
        """GGB isSegmentOffView: both endpoints beyond the same view edge."""
        a, b = self.project(p0), self.project(p1)
        tolerance = 5.0  # EuclidianStatic.CLIP_DISTANCE

        if a is None and b is None:
            return True
        if a is None or b is None:
            # One endpoint is behind the near plane.  If the other is well outside the
            # viewport the segment cannot re-enter it; a huge projection from a point
            # almost on the camera plane (e.g. 1/t near its pole) is not a drawn piece.
            other = b if a is None else a
            return other is not None and not (-tolerance <= other[0] <= self.width + tolerance
                                              and -tolerance <= other[1] <= self.height + tolerance)
        return ((a[0] < -tolerance and b[0] < -tolerance)
                or (a[0] > self.width + tolerance and b[0] > self.width + tolerance)
                or (a[1] < -tolerance and b[1] < -tolerance)
                or (a[1] > self.height + tolerance and b[1] > self.height + tolerance))

    def on_screen_diff(self, p0: Point, p1: Point) -> tuple[float, float]:
        a, b = self.project(p0), self.project(p1)
        if a is None or b is None:
            return (math.inf, math.inf)
        return (b[0] - a[0], b[1] - a[1])

    def world_per_pixel(self, point: Point) -> float:
        depth = max(self.near, _dot(_sub(point, self.eye), self._forward))
        return depth / self._focal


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
    """On-screen difference in pixels; safe for points outside the viewport."""
    pa, pb = view.project(a), view.project(b)
    if pa is not None and pb is not None:
        return (pb[0] - pa[0], pb[1] - pa[1])
    # CurveSegmentPlotter's 3-D view maps world deltas through the axis scales; for a
    # perspective camera use the local pixels-per-world scale so off-screen segments still
    # have a usable sweep direction for the angle test.
    forward, right, up = view._basis
    mid = ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5, (a[2] + b[2]) * 0.5)
    depth = _dot(_sub(mid, view.eye), forward)
    scale = view._focal / depth if depth > view.near else 1.0 / view.world_per_pixel(mid)
    delta = _sub(b, a)
    return (_dot(delta, right) * scale, -_dot(delta, up) * scale)


def _is_angle_ok(prev: tuple[float, float], cur: tuple[float, float],
                 bend: float) -> bool:
    """GeoGebra CurveSegmentInfo.isAngleOK (tan of the angle between segments)."""
    if not all(math.isfinite(v) for v in (*prev, *cur)):
        return True
    # Zero-length differences are degenerate rather than a 90-degree turn; GGB relies on
    # its zero-difference budget to stop bisecting these, recursion just accepts them.
    if abs(prev[0]) <= 1e-9 and abs(prev[1]) <= 1e-9:
        return True
    if abs(cur[0]) <= 1e-9 and abs(cur[1]) <= 1e-9:
        return True
    inner = prev[0] * cur[0] + prev[1] * cur[1]
    if inner <= 0.0:
        return False
    det = abs(prev[0] * cur[1] - prev[1] * cur[0])
    return det < bend * inner


def _is_distance_ok(diff: tuple[float, float]) -> bool:
    return abs(diff[0]) <= MAX_PIXEL_DISTANCE and abs(diff[1]) <= MAX_PIXEL_DISTANCE


def _is_continuous(
    evaluate: Callable[[float], Point],
    t0: float,
    p0: Point,
    t1: float,
    p1: Point,
    max_iterations: int = MAX_CONTINUITY_BISECTIONS,
) -> bool:
    """GeoGebra CurveSegmentPlotter.isContinuous.

    Bisect the interval, always following the half with the larger endpoint-to-midpoint
    distance.  A real discontinuity keeps that distance near the original jump; a smooth
    (if steep) curve shrinks it by at least 10% within ``max_iterations``.
    """
    if not (_is_finite_point(p0) and _is_finite_point(p1)):
        return False
    if abs(t1 - t0) <= 1e-15:
        return True
    initial = max(abs(p0[i] - p1[i]) for i in range(3))
    eps = initial * 0.9
    dist = math.inf
    t_min, t_max = t0, t1
    left, right = p0, p1
    iterations = 0
    while iterations < max_iterations and dist > eps:
        iterations += 1
        mid = (t_min + t_max) * 0.5
        pm = evaluate(mid)
        if not _is_finite_point(pm):
            return False
        dist_left = max(abs(left[i] - pm[i]) for i in range(3))
        dist_right = max(abs(right[i] - pm[i]) for i in range(3))
        if dist_left > dist_right:
            dist = dist_left
            t_max = mid
            right = pm
        else:
            dist = dist_right
            t_min = mid
            left = pm
        if abs(t_min - t_max) <= 1e-15:
            return True
    return dist <= eps


class _PathOperations:
    """Build world-space path operations with GeoGebra's deferred moveTo semantics."""

    def __init__(self) -> None:
        self.operations: Operations = []
        self.active = False
        self.last: Point | None = None
        self.pending: Point | None = None
        self.prev_diff: tuple[float, float] = (0.0, 0.0)

    def skip_to(self, point: Point) -> None:
        self.pending = point

    def line_to(self, point: Point) -> None:
        if self.pending is not None:
            if self.active:
                self.operations.append(("END",))
            p = self.pending
            self.operations.append(("MOVE_TO", p[0], p[1], p[2]))
            self.active = True
            self.last = p
            self.pending = None
        elif not self.active:
            self.operations.append(("MOVE_TO", point[0], point[1], point[2]))
            self.active = True
            self.last = point
            return
        if self.last is None or _norm(_sub(point, self.last)) > 1e-12:
            self.operations.append(("LINE_TO", point[0], point[1], point[2]))
            self.last = point

    def end_path(self) -> None:
        if self.active:
            self.operations.append(("END",))
        self.active = False
        self.last = None
        self.pending = None


def _sample_defined_interval(
    evaluate: Callable[[float], Point],
    view: CurveView3D,
    t_min: float,
    p_min: Point,
    t_max: float,
    p_max: Point,
    max_depth: int,
    max_step: float,
    state: _PathOperations,
) -> None:
    """Run the GGB bisection algorithm on an interval with defined endpoints."""
    if not (_is_finite_point(p_min) and _is_finite_point(p_max)):
        _sample_problem_interval(
            evaluate, view, t_min, p_min, t_max, p_max, 1, max_depth, max_step, state
        )
        return
    if state.active and state.last is not None and _norm(_sub(state.last, p_min)) > 1e-9:
        state.end_path()
    tiny_step = max((t_max - t_min) / 65536.0, 1e-12)
    p_next = evaluate(t_min + tiny_step)
    if _is_finite_point(p_next):
        state.prev_diff = _screen_diff(view, p_min, p_next)

    def recurse(t0: float, p0: Point, t1: float, p1: Point, depth: int) -> None:
        if _is_finite_point(p0) and _is_finite_point(p1):
            diff = _screen_diff(view, p0, p1)
            off_screen = view.is_segment_off_view(p0, p1)
            distance_ok = off_screen or _is_distance_ok(diff)
            bend = MAX_BEND_OFF_SCREEN if off_screen else MAX_BEND
            angle_ok = _is_angle_ok(state.prev_diff, diff, bend)
            step_big = (t1 - t0) > max_step
            if depth < max_depth and (step_big or not distance_ok or not angle_ok):
                mid = (t0 + t1) * 0.5
                pm = evaluate(mid)
                if not _is_finite_point(pm):
                    # GGB abandons the bisector and re-plots the remainder as problem
                    # intervals; splitting at the undefined point is the same split.
                    _sample_problem_interval(
                        evaluate, view, t0, p0, mid, pm, 1, max_depth, max_step, state
                    )
                    state.end_path()
                    _sample_problem_interval(
                        evaluate, view, mid, pm, t1, p1, 1, max_depth, max_step, state
                    )
                    return
                recurse(t0, p0, mid, pm, depth + 1)
                recurse(mid, pm, t1, p1, depth + 1)
                return
            state.prev_diff = diff
            line = True
            if off_screen:
                line = False
            elif not distance_ok or not angle_ok:
                line = _is_continuous(evaluate, t0, p0, t1, p1)
            if line:
                state.line_to(p1)
            else:
                state.skip_to(p1)
            return
        # One endpoint became undefined (should only happen through problem recursion).
        _sample_problem_interval(
            evaluate, view, t0, p0, t1, p1, 0, max_depth, max_step, state
        )

    recurse(t_min, p_min, t_max, p_max, 0)


def _shrink_to_defined(
    evaluate: Callable[[float], Point],
    t_min: float,
    p_min: Point,
    t_max: float,
    p_max: Point,
) -> tuple[float, Point, float, Point]:
    """Approximate GGB getDefinedInterval when only one endpoint is defined."""
    min_defined = _is_finite_point(p_min)
    max_defined = _is_finite_point(p_max)
    if min_defined and max_defined:
        return t_min, p_min, t_max, p_max
    if not min_defined and not max_defined:
        return t_min, p_min, t_max, p_max
    lo, plo = t_min, p_min
    hi, phi = t_max, p_max
    for _ in range(MAX_CONTINUITY_BISECTIONS):
        mid = (lo + hi) * 0.5
        pm = evaluate(mid)
        if not _is_finite_point(pm):
            hi, phi = mid, pm
        elif min_defined:
            lo, plo = mid, pm
        else:
            hi, phi = mid, pm
    if min_defined and _is_finite_point(plo):
        return t_min, p_min, lo, plo
    if _is_finite_point(phi):
        return hi, phi, t_max, p_max
    return t_min, p_min, t_max, p_max


def _sample_problem_interval(
    evaluate: Callable[[float], Point],
    view: CurveView3D,
    t_min: float,
    p_min: Point,
    t_max: float,
    p_max: Point,
    interval_depth: int,
    max_depth: int,
    max_step: float,
    state: _PathOperations,
) -> None:
    """GGB CurveSegmentPlotter.plotProblemInterval / getDefinedInterval.

    Intervals with both endpoints defined re-enter the normal bisector; intervals with an
    undefined border bisect down to the domain boundary and then plot only the defined
    sub-interval (``_shrink_to_defined``), matching getDefinedInterval without symbolic
    domain knowledge.
    """
    if t_max - t_min <= 1e-15:
        return
    min_defined = _is_finite_point(p_min)
    max_defined = _is_finite_point(p_max)
    if min_defined and max_defined:
        _sample_defined_interval(
            evaluate, view, t_min, p_min, t_max, p_max, max_depth, max_step, state
        )
        return
    if interval_depth > MAX_PROBLEM_BISECTIONS:
        if min_defined or max_defined:
            lo, plo, hi, phi = _shrink_to_defined(
                evaluate, t_min, p_min, t_max, p_max
            )
            if (_is_finite_point(plo) and _is_finite_point(phi) and hi > lo
                    and not (lo == t_min and hi == t_max)):
                _sample_defined_interval(
                    evaluate, view, lo, plo, hi, phi, max_depth, max_step, state
                )
        return
    split = (t_min + t_max) * 0.5
    pm = evaluate(split)
    _sample_problem_interval(
        evaluate, view, t_min, p_min, split, pm, interval_depth + 1,
        max_depth, max_step, state,
    )
    _sample_problem_interval(
        evaluate, view, split, pm, t_max, p_max, interval_depth + 1,
        max_depth, max_step, state,
    )


def plot_curve3d(
    f: Callable[[float], tuple[float, float, float]],
    t_range: tuple[float, float],
    view: CurveView3D,
    *,
    max_depth: int = MAX_DEFINED_BISECTIONS,
    min_sample_points: float | None = None,
) -> Operations:
    """Sample a 3-D parametric curve into world-space MOVE_TO/LINE_TO/END operations.

    This follows GGB's CurveSegmentPlotter: endpoint-undefined intervals are searched for
    defined sub-intervals, midpoint-undefined intervals split into problem intervals, and
    a chord whose distance/angle is still invalid at maximum bisection depth is checked
    with ``isContinuous`` before it is turned into a MOVE_TO instead of a LINE_TO.
    """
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
    state = _PathOperations()
    try:
        p0 = evaluate(t_min)
        p1 = evaluate(t_max)
        _sample_problem_interval(
            evaluate, view, t_min, p0, t_max, p1, 0, max_depth, max_step, state
        )
        state.end_path()
    finally:
        pass
    return state.operations


def calc_arc_longitudes(radius: float, pixels_per_world: float,
                       *, max_longitude: int = CURVE_LONGITUDE_MAX,
                       half_extent: float = math.pi) -> int:
    """GGB PlotterBrush.calcArcLongitudesNeeded: choose circle segment count.

    GGB doubles the longitude from 8 while ``longitude**2 <= 4 * radius * pi * scale``
    (screen-space radius times pi), capped at the backend's maximum.  For a visible arc
    GGB passes the half sweep instead of pi (`half_extent`), so the count scales with the
    arc rather than the full circle.  The shader backend's maximum is 64.
    """
    if radius <= 0.0 or pixels_per_world <= 0.0:
        raise ValueError("radius and pixels_per_world must be positive")
    if max_longitude < 8:
        raise ValueError("max_longitude must be at least 8")
    if half_extent <= 0.0:
        raise ValueError("half_extent must be positive")
    size = radius * half_extent * pixels_per_world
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


def _ellipse_visible_arc(center: Point, u: Point, v: Point,
                         semi_u: float, semi_v: float,
                         bounds_min: Point, bounds_max: Point,
                         ) -> tuple[float, float] | None:
    """GGB DrawConic3D.calcVisibleAngles for a conic against the clipping cube.

    Returns ``(start, extent)`` for a clipped arc, or None when the whole conic should be
    generated.  The visible region is conservatively bounded by the sphere around the
    clipping cube (GGB's ``frustumRadius`` = half the cube diagonal): when the conic's
    center projects outside that sphere onto its own plane, only the wedge of angles
    facing the cube center can intersect the cube.  The ellipse case dilates the angular
    half-width by the axis ratio, matching GGB's ``eMax / eMin`` correction.
    """
    if any(bounds_max[i] <= bounds_min[i] for i in range(3)):
        return (0.0, 0.0)
    origin = tuple(0.5 * (bounds_min[i] + bounds_max[i]) for i in range(3))
    diagonal = math.sqrt(sum((bounds_max[i] - bounds_min[i]) ** 2 for i in range(3)))
    radius = 0.5 * diagonal
    if radius <= 0.0:
        return (0.0, 0.0)
    toward = _sub(origin, center)
    x, y = _dot(toward, u), _dot(toward, v)
    horizontal = math.hypot(x, y)
    if horizontal <= radius:
        return None  # center (in-plane projection) inside the bounding sphere
    alpha = math.asin(min(1.0, radius / horizontal))
    beta = math.atan2(y * semi_u, x * semi_v)
    e_max, e_min = max(semi_u, semi_v), min(semi_u, semi_v)
    if e_min > 0.0:
        if alpha * e_max >= math.pi * e_min:
            alpha = math.pi
        else:
            alpha *= e_max / e_min
    return (beta - alpha, 2.0 * alpha)


def _conic_arc_points(center: Point, u: Point, v: Point,
                      semi_u: float, semi_v: float,
                      longitude: int, arc: tuple[float, float] | None) -> list[Point]:
    if arc is None:
        start, extent = 0.0, 2.0 * math.pi
    else:
        start, extent = arc
    if extent <= 0.0:
        return []
    points: list[Point] = []
    for i in range(longitude + 1):
        angle = start + extent * i / longitude
        ca, sa = math.cos(angle), math.sin(angle)
        points.append((
            center[0] + semi_u * ca * u[0] + semi_v * sa * v[0],
            center[1] + semi_u * ca * u[1] + semi_v * sa * v[1],
            center[2] + semi_u * ca * u[2] + semi_v * sa * v[2],
        ))
    return points


def _points_ops(points: list[Point]) -> Operations:
    if not points:
        return []
    ops: Operations = [("MOVE_TO", points[0][0], points[0][1], points[0][2])]
    for p in points[1:]:
        ops.append(("LINE_TO", p[0], p[1], p[2]))
    ops.append(("END",))
    return ops


def circle_operations(center: Point, normal: Point, radius: float,
                      view: CurveView3D, *, max_longitude: int = CURVE_LONGITUDE_MAX,
                      bounds_min: Point | None = None,
                      bounds_max: Point | None = None) -> Operations:
    """Analytic circle operations (GGB DrawConic3D.calcVisibleAngles/circle path)."""
    if radius <= 0.0:
        raise ValueError("radius must be positive")
    u, v, _n = _orthonormal_basis(normal)
    scale = 1.0 / view.world_per_pixel(center)
    arc: tuple[float, float] | None = None
    if bounds_min is not None and bounds_max is not None:
        arc = _ellipse_visible_arc(center, u, v, radius, radius, bounds_min, bounds_max)
    if arc is None:
        longitude = calc_arc_longitudes(radius, scale, max_longitude=max_longitude)
    else:
        half_extent = max(1e-12, 0.5 * arc[1])
        longitude = calc_arc_longitudes(radius, scale, max_longitude=max_longitude,
                                        half_extent=half_extent)
    return _points_ops(_conic_arc_points(center, u, v, radius, radius, longitude, arc))


def ellipse_operations(center: Point, normal: Point, semi_u: float, semi_v: float,
                       view: CurveView3D, *, angle_u: float = 0.0,
                       longitude: int | None = None,
                       max_longitude: int = CURVE_LONGITUDE_MAX,
                       bounds_min: Point | None = None,
                       bounds_max: Point | None = None) -> Operations:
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
    arc: tuple[float, float] | None = None
    if bounds_min is not None and bounds_max is not None:
        arc = _ellipse_visible_arc(center, u, v, semi_u, semi_v, bounds_min, bounds_max)
    return _points_ops(_conic_arc_points(center, u, v, semi_u, semi_v, longitude, arc))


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
                         max_points: int = CURVE_LONGITUDE_MAX) -> Operations:
    """Analytic hyperbola branches (GGB DrawConic3D.updateHyperbola)."""
    a, b = float(semi_transverse), float(semi_conjugate)
    if a <= 0.0 or b <= 0.0:
        raise ValueError("semi-axes must be positive")
    u, v, _n = _orthonormal_basis(normal)
    ops: Operations = []
    for sigma in (1.0, -1.0):
        direction = (u[0] * sigma, u[1] * sigma, u[2] * sigma)
        _lo, hi = _interval_along_box(center, direction, bounds_min, bounds_max)
        if hi <= a:
            continue
        t_max = math.acosh(max(1.0, hi / a))
        # GGB PlotterBrush.hyperbolaBranch uses manager.getLongitudeDefault() (64),
        # not a radius-derived count; a radius-derived count made deep zoom explode.
        n = max(16, min(int(max_points), CURVE_LONGITUDE_MAX))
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
    # GGB PlotterBrush.parabola uses manager.getLongitudeDefault() (64) samples.
    n = max(16, min(int(max_points), CURVE_LONGITUDE_MAX))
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
    sides: int = CURVE_TUBE_SIDES,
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
