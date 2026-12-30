"""CPU adaptive tessellation for 3-D parametric surfaces ``(u, v) -> (x, y, z)``.

This is the parametric analogue of :mod:`qmlmathplot3d.surface`: a dyadic quadtree in the
parameter rectangle, refined against the piecewise-linear centre fan in world or screen
space.  It reuses the quadtree helpers and centre-fan probe weights from ``surface``.
GeoGebra's ``Surface(u, v, ...)`` carries explicit parameter intervals, and callers pass
those intervals here; the mesh generation itself never expands them with zoom.
"""
from __future__ import annotations

import math
import time
from collections import deque
from typing import TYPE_CHECKING, Callable

from .surface import _FAN_PROBES, SurfaceMesh, _find_leaf, _leaves, _Node

if TYPE_CHECKING:
    from .curves import CurveView3D

__all__ = ["ParametricSurfaceBuilder", "adaptive_parametric_surface", "regular_parametric_surface"]

Point = tuple[float, float, float]
ParametricFn = Callable[[float, float], Point]


def _sub(a: Point, b: Point) -> Point:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a: Point, b: Point) -> Point:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _length(v: Point) -> float:
    return math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])


def _normalize(v: Point) -> Point:
    length = _length(v)
    if length <= 1e-15 or not math.isfinite(length):
        return (0.0, 0.0, 1.0)
    return (v[0] / length, v[1] / length, v[2] / length)


def _eval_point(fn: ParametricFn, u: float, v: float) -> Point | None:
    try:
        p = fn(u, v)
        point = (float(p[0]), float(p[1]), float(p[2]))
    except (ValueError, ZeroDivisionError, OverflowError, IndexError, TypeError):
        return None
    if not all(math.isfinite(c) for c in point):
        return None
    return point


def _normal(fn: ParametricFn, u: float, v: float, point: Point,
            du: float, dv: float,
            u_range: tuple[float, float], v_range: tuple[float, float]) -> Point:
    """Finite-difference normal ``∂r/∂u × ∂r/∂v`` with a one-sided fallback."""
    u0, u1 = u_range
    v0, v1 = v_range
    ua = max(u0, u - du)
    ub = min(u1, u + du)
    if ub - ua <= 1e-14:
        ua, ub = u0, u1
    va = max(v0, v - dv)
    vb = min(v1, v + dv)
    if vb - va <= 1e-14:
        va, vb = v0, v1

    def diff(delta_u: float, delta_v: float) -> Point:
        pa = _eval_point(fn, u - delta_u, v - delta_v)
        pb = _eval_point(fn, u + delta_u, v + delta_v)
        if pa is None:
            pa = point
        if pb is None:
            pb = point
        return (pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2])

    du_vec = diff(0.5 * (ub - ua), 0.0)
    dv_vec = diff(0.0, 0.5 * (vb - va))
    cross = _cross(du_vec, dv_vec)
    if _length(cross) <= 1e-12 * max(1.0, _length(point)):
        # Singular parameterisation (for example a sphere pole): sample just inside the
        # domain so the normal still points away from the surface.
        nu = u + (du if u + du <= u1 else -du)
        nv = v + (dv if v + dv <= v1 else -dv)
        if u0 <= nu <= u1 and v0 <= nv <= v1:
            p_u = _eval_point(fn, nu, v)
            p_v = _eval_point(fn, u, nv)
            if p_u is not None and p_v is not None:
                cross = _cross(_sub(p_u, point), _sub(p_v, point))
    return _normalize(cross)


class ParametricSurfaceBuilder:
    def __init__(
        self,
        fn: ParametricFn,
        *,
        u_range: tuple[float, float],
        v_range: tuple[float, float],
        tolerance: float = 0.01,
        max_depth: int = 6,
        min_depth: int = 2,
        view: "CurveView3D | None" = None,
        pixel_tolerance: float = 1.5,
    ) -> None:
        u0, u1 = float(u_range[0]), float(u_range[1])
        v0, v1 = float(v_range[0]), float(v_range[1])
        if not (math.isfinite(u0) and math.isfinite(u1) and u1 > u0):
            raise ValueError("u_range must be finite and increasing")
        if not (math.isfinite(v0) and math.isfinite(v1) and v1 > v0):
            raise ValueError("v_range must be finite and increasing")
        if not math.isfinite(tolerance) or tolerance <= 0.0:
            raise ValueError("tolerance must be positive and finite")
        if view is not None and (not math.isfinite(pixel_tolerance) or pixel_tolerance <= 0.0):
            raise ValueError("pixel_tolerance must be positive and finite")
        if max_depth < 0 or min_depth < 0 or min_depth > max_depth or max_depth > 12:
            raise ValueError("require 0 <= min_depth <= max_depth <= 12")
        self._fn = fn
        self.u0, self.u1 = u0, u1
        self.v0, self.v1 = v0, v1
        self.tolerance = tolerance
        self.max_depth = max_depth
        self.min_depth = min_depth
        self.view = view
        self.pixel_tolerance = pixel_tolerance
        self.n = 1 << max_depth
        self._cache: dict[tuple[int, int], Point | None] = {}
        self._root = _Node(0, 0, 0)
        self._pending: deque[_Node] = deque()
        self._init_tree(self._root)

    def _init_tree(self, node: _Node) -> None:
        if node.level < self.min_depth:
            node.split()
            for child in node.children:  # type: ignore[union-attr]
                self._init_tree(child)
        elif node.level < self.max_depth:
            self._pending.append(node)

    def _sample(self, gx: int, gy: int) -> Point | None:
        key = (gx, gy)
        if key in self._cache:
            return self._cache[key]
        u = self.u0 + (self.u1 - self.u0) * gx / self.n
        v = self.v0 + (self.v1 - self.v0) * gy / self.n
        point = _eval_point(self._fn, u, v)
        self._cache[key] = point
        return point

    def _sample_float(self, u: float, v: float) -> Point | None:
        return _eval_point(self._fn, u, v)

    def _distance(self, a: Point, b: Point) -> float:
        if self.view is None:
            return math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2])
        pa, pb = self.view.project(a), self.view.project(b)
        if pa is None or pb is None:
            return 0.0
        return math.hypot(pa[0] - pb[0], pa[1] - pb[1])

    def _error(self, node: _Node, limit: float) -> float:
        step = self.n >> node.level
        gx, gy = node.ix * step, node.iy * step
        h = step >> 1
        if h == 0:
            return 0.0
        corners = (
            self._sample(gx, gy), self._sample(gx + step, gy),
            self._sample(gx + step, gy + step), self._sample(gx, gy + step),
        )
        if any(p is None for p in corners):
            return 0.0
        c00, c10, c11, c01 = corners  # type: ignore[misc]
        mid_center = self._sample(gx + h, gy + h)
        mid_bottom = self._sample(gx + h, gy)
        mid_right = self._sample(gx + step, gy + h)
        mid_top = self._sample(gx + h, gy + step)
        mid_left = self._sample(gx, gy + h)
        if any(p is None for p in (mid_center, mid_bottom, mid_right, mid_top, mid_left)):
            return 0.0
        pc, pb, pr, pt, pl = (  # type: ignore[misc]
            mid_center, mid_bottom, mid_right, mid_top, mid_left
        )

        def average(a: Point, b: Point) -> Point:
            return ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5, (a[2] + b[2]) * 0.5)

        for actual, predicted in (
            (pc, average(average(c00, c10), average(c01, c11))),
            (pb, average(c00, c10)),
            (pr, average(c10, c11)),
            (pt, average(c01, c11)),
            (pl, average(c00, c01)),
        ):
            err = self._distance(actual, predicted)
            if err > limit:
                return err

        u0 = self.u0 + (self.u1 - self.u0) * gx / self.n
        v0 = self.v0 + (self.v1 - self.v0) * gy / self.n
        du = (self.u1 - self.u0) * step / self.n
        dv = (self.v1 - self.v0) * step / self.n
        max_err = 0.0
        for fu, fv, (tri, wa, wb, wc) in _FAN_PROBES:
            actual = self._sample_float(u0 + fu * du, v0 + fv * dv)
            if actual is None:
                return 0.0
            c_a, c_b = corners[tri], corners[(tri + 1) & 3]  # type: ignore[index]
            predicted = (
                wa * pc[0] + wb * c_a[0] + wc * c_b[0],
                wa * pc[1] + wb * c_a[1] + wc * c_b[1],
                wa * pc[2] + wb * c_a[2] + wc * c_b[2],
            )
            err = self._distance(actual, predicted)
            if err > limit:
                return err
            if err > max_err:
                max_err = err
        return max_err

    def step(self, *, max_splits: int | None = None,
             time_budget_ms: float | None = None) -> bool:
        started = time.perf_counter()
        splits = 0
        threshold = self.pixel_tolerance if self.view is not None else self.tolerance
        while self._pending:
            node = self._pending.popleft()
            if node.children is not None or node.level >= self.max_depth:
                continue
            if self._error(node, threshold) > threshold:
                node.split()
                splits += 1
                if node.level + 1 < self.max_depth:
                    self._pending.extend(node.children or ())
            if max_splits is not None and splits >= max_splits:
                break
            if time_budget_ms is not None and (
                time.perf_counter() - started
            ) * 1000.0 >= time_budget_ms:
                break
        return not self._pending

    @property
    def done(self) -> bool:
        return not self._pending

    def _balance(self) -> None:
        while True:
            changed = False
            for leaf in list(_leaves(self._root)):
                if leaf.level >= self.max_depth:
                    continue
                step = self.n >> leaf.level
                x0, y0 = leaf.ix * step, leaf.iy * step
                eps = max(1e-9, step * 1e-6)
                probes = (
                    (x0 + step + eps, y0 + step * 0.5),
                    (x0 - eps, y0 + step * 0.5),
                    (x0 + step * 0.5, y0 + step + eps),
                    (x0 + step * 0.5, y0 - eps),
                )
                for qx, qy in probes:
                    neighbour = _find_leaf(self._root, qx, qy, self.n)
                    if neighbour is not None and neighbour.level > leaf.level + 1:
                        leaf.split()
                        if leaf.level + 1 < self.max_depth:
                            self._pending.extend(leaf.children or ())
                        changed = True
                        break
            if not changed:
                break

    def mesh(self) -> SurfaceMesh:
        self._balance()
        positions: list[Point] = []
        normals: list[Point] = []
        vertex_map: dict[tuple[int, int], int] = {}
        du = (self.u1 - self.u0) / self.n
        dv = (self.v1 - self.v0) / self.n

        def vertex(gx: int, gy: int) -> int | None:
            key = (gx, gy)
            found = vertex_map.get(key)
            if found is not None:
                return found
            point = self._sample(gx, gy)
            if point is None:
                return None
            u = self.u0 + (self.u1 - self.u0) * gx / self.n
            v = self.v0 + (self.v1 - self.v0) * gy / self.n
            normal = _normal(self._fn, u, v, point, du, dv,
                             (self.u0, self.u1), (self.v0, self.v1))
            index = len(positions)
            positions.append(point)
            normals.append(normal)
            vertex_map[key] = index
            return index

        indices: list[int] = []
        wire_indices: list[int] = []
        wire_seen: set[tuple[int, int]] = set()

        def add_wire(a: int | None, b: int | None) -> None:
            if a is None or b is None or a == b:
                return
            key = (a, b) if a < b else (b, a)
            if key in wire_seen:
                return
            wire_seen.add(key)
            wire_indices.extend((a, b))

        n = self.n
        for leaf in _leaves(self._root):
            step = n >> leaf.level
            gx, gy = leaf.ix * step, leaf.iy * step
            h = step >> 1
            sides = {
                "bottom": _neighbour_level(self._root, gx + h, gy - 1, n) > leaf.level,
                "right": _neighbour_level(self._root, gx + step + 1, gy + h, n) > leaf.level,
                "top": _neighbour_level(self._root, gx + h, gy + step + 1, n) > leaf.level,
                "left": _neighbour_level(self._root, gx - 1, gy + h, n) > leaf.level,
            }
            boundary = [(gx, gy)]
            if sides["bottom"] and h:
                boundary.append((gx + h, gy))
            boundary.append((gx + step, gy))
            if sides["right"] and h:
                boundary.append((gx + step, gy + h))
            boundary.append((gx + step, gy + step))
            if sides["top"] and h:
                boundary.append((gx + h, gy + step))
            boundary.append((gx, gy + step))
            if sides["left"] and h:
                boundary.append((gx, gy + h))
            ring = [vertex(px, py) for px, py in boundary]
            if any(v is None for v in ring):
                continue
            for k, a in enumerate(ring):
                add_wire(a, ring[(k + 1) % len(ring)])
            if h == 0:
                if len(ring) == 4:
                    a, b, c, d = ring
                    if a is not None and b is not None and c is not None and d is not None:
                        indices.extend((a, b, c, a, c, d))
                continue
            centre_i = vertex(gx + h, gy + h)
            if centre_i is None:
                continue
            for i, a in enumerate(ring):
                b = ring[(i + 1) % len(ring)]
                if a is None or b is None:
                    continue
                indices.extend((centre_i, a, b))

        if not positions:
            return SurfaceMesh((), (), (), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        xs = [p[0] for p in positions]
        ys = [p[1] for p in positions]
        zs = [p[2] for p in positions]
        return SurfaceMesh(
            tuple(positions), tuple(normals), tuple(indices),
            (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)),
            tuple(wire_indices),
        )


def _neighbour_level(root: _Node, gx: int, gy: int, n: int) -> int:
    leaf = _find_leaf(root, gx, gy, n)
    return leaf.level if leaf is not None else -1


def adaptive_parametric_surface(
    fn: ParametricFn,
    *,
    u_range: tuple[float, float] = (-math.pi, math.pi),
    v_range: tuple[float, float] = (-math.pi, math.pi),
    tolerance: float = 0.01,
    max_depth: int = 6,
    min_depth: int = 2,
    view: "CurveView3D | None" = None,
    pixel_tolerance: float = 1.5,
) -> SurfaceMesh:
    """Adaptive triangle mesh for ``(u, v) -> (x, y, z)`` over explicit parameter bounds."""
    builder = ParametricSurfaceBuilder(
        fn, u_range=u_range, v_range=v_range, tolerance=tolerance,
        max_depth=max_depth, min_depth=min_depth, view=view,
        pixel_tolerance=pixel_tolerance,
    )
    builder.step()
    return builder.mesh()


def regular_parametric_surface(
    fn: ParametricFn,
    *,
    u_range: tuple[float, float] = (-math.pi, math.pi),
    v_range: tuple[float, float] = (-math.pi, math.pi),
    resolution: int = 24,
) -> SurfaceMesh:
    """Fixed-grid preview for a parametric surface, used while the camera moves."""
    n = max(2, min(128, int(resolution)))
    u0, u1 = float(u_range[0]), float(u_range[1])
    v0, v1 = float(v_range[0]), float(v_range[1])
    if not (u1 > u0 and v1 > v0):
        raise ValueError("u_range and v_range must be increasing")
    du = (u1 - u0) / n
    dv = (v1 - v0) / n
    grid: list[list[int | None]] = []
    positions: list[Point] = []
    normals: list[Point] = []
    for j in range(n + 1):
        row: list[int | None] = []
        v = v0 + dv * j
        for i in range(n + 1):
            u = u0 + du * i
            point = _eval_point(fn, u, v)
            if point is None:
                row.append(None)
                continue
            row.append(len(positions))
            positions.append(point)
            normals.append(_normal(fn, u, v, point, du, dv, (u0, u1), (v0, v1)))
        grid.append(row)
    indices: list[int] = []
    for j in range(n):
        for i in range(n):
            a = grid[j][i]
            b = grid[j][i + 1]
            c = grid[j + 1][i + 1]
            d = grid[j + 1][i]
            if a is None or b is None or c is None or d is None:
                continue
            indices.extend((a, b, c, a, c, d))
    if not positions:
        return SurfaceMesh((), (), (), (u0, v0, 0.0), (u1, v1, 0.0))
    xs = [p[0] for p in positions]
    ys = [p[1] for p in positions]
    zs = [p[2] for p in positions]
    return SurfaceMesh(
        tuple(positions), tuple(normals), tuple(indices),
        (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)),
    )
