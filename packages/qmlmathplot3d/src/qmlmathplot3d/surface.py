"""CPU adaptive tessellation for explicit surfaces ``z = f(x, y)``.

The surface is sampled on a dyadic quadtree.  A cell is split when its interior quarter
points or edge midpoints deviate from the piecewise-linear centre-fan triangulation by more
than ``tolerance``.  Testing against the triangulation (not the bilinear patch) matters for
saddle shapes such as ``x*y``, whose bilinear interpolation is exact while its triangles are
not.  The tree is balanced to a 2:1 ratio and each leaf is triangulated as a centre fan, with
a midpoint inserted on every edge shared with a finer neighbour.  The result is a watertight
triangle mesh; positions and normals stay in mathematical coordinates (z-up), and the
QtQuick3D adapter performs the Y-up mapping.
"""
from __future__ import annotations

import math
import struct
import time
from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Iterable

if TYPE_CHECKING:
    from .curves import CurveView3D

__all__ = ["SurfaceMesh", "AdaptiveSurfaceBuilder", "adaptive_surface", "regular_surface",
           "wireframe_mesh", "uniform_wireframe_mesh", "implicit_wireframe_mesh"]

Point = tuple[float, float, float]


def _fan_probe(u: float, v: float) -> tuple[int, float, float, float]:
    """Barycentric weights for ``(u, v)`` on the unit-square centre fan."""
    corners = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))
    for i in range(4):
        bx, by = corners[i]
        cx, cy = corners[(i + 1) % 4]
        ax, ay = 0.5, 0.5
        denom = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        wa = ((by - cy) * (u - cx) + (cx - bx) * (v - cy)) / denom
        wb = ((cy - ay) * (u - cx) + (ax - cx) * (v - cy)) / denom
        wc = 1.0 - wa - wb
        if wa >= -1e-9 and wb >= -1e-9 and wc >= -1e-9:
            return i, wa, wb, wc
    return 0, 1.0, 0.0, 0.0


# Fixed interior probe grid (avoids quarter-point aliasing); weights are geometry-only.
_FAN_PROBES = tuple(
    (u, v, _fan_probe(u, v))
    for u in (0.2, 0.4, 0.6, 0.8)
    for v in (0.2, 0.4, 0.6, 0.8)
)


@dataclass(frozen=True, slots=True)
class SurfaceMesh:
    """A triangle mesh in mathematical coordinates (x, y, z), z-up."""

    positions: tuple[Point, ...]
    normals: tuple[Point, ...]
    indices: tuple[int, ...]
    bounds_min: Point
    bounds_max: Point
    # Optional parameter-grid line indices (two indices per line segment).  Adaptive
    # surfaces put cell-boundary segments here so a wireframe can follow the exact mesh
    # without triangle fan spokes; empty means derive from paired triangles.
    wire_indices: tuple[int, ...] = ()

    @property
    def vertex_count(self) -> int:
        return len(self.positions)

    @property
    def triangle_count(self) -> int:
        return len(self.indices) // 3

    @property
    def line_count(self) -> int:
        """Number of line pairs when this mesh is packed with the Lines primitive."""
        return len(self.indices) // 2

    def qtquick3d_bytes(
        self, *, two_sided: bool = False
    ) -> tuple[bytes, bytes, tuple[float, float, float], tuple[float, float, float]]:
        """Pack positions/normals for a 24-byte QtQuick3D vertex and map z-up to Y-up.

        Math ``(x, y, z)`` becomes scene ``(x, z, -y)``; normals follow the same rotation.
        Indices are always U32 (QtQuick3D accepts it and it avoids a U16/U32 switch when a
        mesh crosses 65,535 vertices).

        With ``two_sided=True`` a second copy of the vertices is appended with negated
        normals and reversed winding. QtQuick3D's default back-face culling then selects the
        correct side, so the underside is lit by its own (downward) normal instead of
        reusing the front normal with culling disabled.
        """
        count = len(self.positions)
        copies = 2 if two_sided else 1
        verts = bytearray(24 * count * copies)
        offset = 0
        for (x, y, z), (nx, ny, nz) in zip(self.positions, self.normals):
            struct.pack_into("<6f", verts, offset, x, z, -y, nx, nz, -ny)
            offset += 24
        if two_sided:
            for (x, y, z), (nx, ny, nz) in zip(self.positions, self.normals):
                struct.pack_into("<6f", verts, offset, x, z, -y, -nx, -nz, ny)
                offset += 24
        index_values = list(self.indices)
        if two_sided:
            index_values.extend(
                count + self.indices[i + side]
                for i in range(0, len(self.indices), 3)
                for side in (0, 2, 1)
            )
        indices = struct.pack("<" + "I" * len(index_values), *index_values)
        smin = (self.bounds_min[0], self.bounds_min[2], -self.bounds_max[1])
        smax = (self.bounds_max[0], self.bounds_max[2], -self.bounds_min[1])
        return bytes(verts), indices, smin, smax


class _Node:
    __slots__ = ("level", "ix", "iy", "children")

    def __init__(self, level: int, ix: int, iy: int) -> None:
        self.level = level
        self.ix = ix
        self.iy = iy
        self.children: tuple[_Node, _Node, _Node, _Node] | None = None

    def split(self) -> bool:
        if self.children is not None:
            return True
        ix, iy = self.ix * 2, self.iy * 2
        level = self.level + 1
        self.children = (
            _Node(level, ix, iy),
            _Node(level, ix + 1, iy),
            _Node(level, ix, iy + 1),
            _Node(level, ix + 1, iy + 1),
        )
        return True


def _leaves(root: _Node) -> Iterable[_Node]:
    stack = [root]
    while stack:
        node = stack.pop()
        if node.children is None:
            yield node
        else:
            stack.extend(reversed(node.children))


def _find_leaf(root: _Node, gx: float, gy: float, n: int) -> _Node | None:
    """Find the leaf containing grid coordinates ``(gx, gy)`` in ``[0, n]``."""
    if gx < 0.0 or gy < 0.0 or gx > n or gy > n:
        return None
    node = root
    while node.children is not None:
        step = n / (1 << node.level)
        x0 = node.ix * step
        y0 = node.iy * step
        right = gx >= x0 + step * 0.5
        top = gy >= y0 + step * 0.5
        node = node.children[(2 if top else 0) + (1 if right else 0)]
    return node


class AdaptiveSurfaceBuilder:
    """Incremental adaptive surface builder.

    A small root mesh is always available; each :meth:`step` processes a bounded number of
    pending quadtree leaves, so interactive callers can spread refinement over several
    frames (the same idea as GeoGebra's per-update split budget).
    """

    def __init__(
        self,
        f: Callable[[float, float], float],
        *,
        x_range: tuple[float, float] = (-1.0, 1.0),
        y_range: tuple[float, float] = (-1.0, 1.0),
        tolerance: float = 0.01,
        max_depth: int = 7,
        min_depth: int = 1,
        view: "CurveView3D | None" = None,
        pixel_tolerance: float = 1.5,
    ) -> None:
        xmin, xmax = float(x_range[0]), float(x_range[1])
        ymin, ymax = float(y_range[0]), float(y_range[1])
        if not (xmax > xmin and ymax > ymin):
            raise ValueError("x_range and y_range must be increasing and non-empty")
        if not math.isfinite(tolerance) or tolerance <= 0.0:
            raise ValueError("tolerance must be a positive finite number")
        if view is not None and (not math.isfinite(pixel_tolerance) or pixel_tolerance <= 0.0):
            raise ValueError("pixel_tolerance must be a positive finite number")
        if max_depth < 0 or min_depth < 0 or min_depth > max_depth or max_depth > 12:
            raise ValueError("require 0 <= min_depth <= max_depth <= 12")
        self._f = f
        self.xmin, self.xmax = xmin, xmax
        self.ymin, self.ymax = ymin, ymax
        self.tolerance = tolerance
        self.max_depth = max_depth
        self.min_depth = min_depth
        self.view = view
        self.pixel_tolerance = pixel_tolerance
        self.n = 1 << max_depth
        self._z_cache: dict[tuple[int, int], float] = {}
        self._root = _Node(0, 0, 0)
        self._pending: deque[_Node] = deque()
        self._init_tree(self._root)
        self._done = not self._pending

    def _init_tree(self, node: _Node) -> None:
        if node.level < self.min_depth:
            node.split()
            for child in node.children:  # type: ignore[union-attr]
                self._init_tree(child)
        elif node.level < self.max_depth:
            self._pending.append(node)

    def set_view(self, view: "CurveView3D | None") -> None:
        if view == self.view:
            return
        self.view = view
        if view is not None:
            # Screen-space errors change with the camera; re-evaluate every leaf.  The
            # sample cache is kept, so only the error probes (not f) are repeated.
            self._pending = deque(
                leaf for leaf in _leaves(self._root) if leaf.level < self.max_depth
            )
            self._done = not self._pending

    def _sample(self, gx: int, gy: int) -> float:
        key = (gx, gy)
        value = self._z_cache.get(key)
        if value is None:
            x = self.xmin + (self.xmax - self.xmin) * gx / self.n
            y = self.ymin + (self.ymax - self.ymin) * gy / self.n
            try:
                value = float(self._f(x, y))
            except (ValueError, ZeroDivisionError, OverflowError):
                value = math.nan
            if not math.isfinite(value):
                value = math.nan
            self._z_cache[key] = value
        return value

    def _sample_grid_float(self, x: float, y: float) -> float:
        try:
            value = float(self._f(x, y))
        except (ValueError, ZeroDivisionError, OverflowError):
            return math.nan
        return value if math.isfinite(value) else math.nan

    def _error(self, node: _Node, limit: float) -> float:
        step = self.n >> node.level
        gx = node.ix * step
        gy = node.iy * step
        h = step >> 1
        if h == 0:
            return 0.0
        z00, z10 = self._sample(gx, gy), self._sample(gx + step, gy)
        z01, z11 = self._sample(gx, gy + step), self._sample(gx + step, gy + step)
        corners = (z00, z10, z11, z01)
        if not all(math.isfinite(z) for z in corners):
            return math.inf
        centres = (
            self._sample(gx + h, gy + h), self._sample(gx + h, gy),
            self._sample(gx + step, gy + h), self._sample(gx + h, gy + step),
            self._sample(gx, gy + h),
        )
        if not all(math.isfinite(z) for z in centres):
            return math.inf
        zc, zb, zr, zt, zl = centres
        x0 = self.xmin + (self.xmax - self.xmin) * gx / self.n
        y0 = self.ymin + (self.ymax - self.ymin) * gy / self.n
        dx = (self.xmax - self.xmin) * step / self.n
        dy = (self.ymax - self.ymin) * step / self.n
        mid_x, mid_y = x0 + dx * 0.5, y0 + dy * 0.5

        def sample_error(x: float, y: float, za: float, zp: float) -> float:
            if self.view is None:
                return abs(za - zp)
            pa, pp = self.view.project((x, y, za)), self.view.project((x, y, zp))
            if pa is None or pp is None:
                return 0.0
            return math.hypot(pa[0] - pp[0], pa[1] - pp[1])

        for x, y, za, zp in (
            (mid_x, y0, zb, (z00 + z10) * 0.5),
            (x0 + dx, mid_y, zr, (z10 + z11) * 0.5),
            (mid_x, y0 + dy, zt, (z01 + z11) * 0.5),
            (x0, mid_y, zl, (z00 + z01) * 0.5),
        ):
            err = sample_error(x, y, za, zp)
            if err > limit:
                return err
        max_err = 0.0
        for u, v, (tri, wa, wb, wc) in _FAN_PROBES:
            px, py = x0 + u * dx, y0 + v * dy
            z = self._sample_grid_float(px, py)
            if not math.isfinite(z):
                return math.inf
            zp = wa * zc + wb * corners[tri] + wc * corners[(tri + 1) & 3]
            err = sample_error(px, py, z, zp)
            if err > limit:
                return err
            if err > max_err:
                max_err = err
        return max_err

    def step(
        self,
        *,
        max_splits: int | None = None,
        time_budget_ms: float | None = None,
    ) -> bool:
        """Process pending leaves; returns True when no refinement is pending."""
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
        self._done = not self._pending
        return self._done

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

        def vertex(gx: int, gy: int) -> int | None:
            key = (gx, gy)
            found = vertex_map.get(key)
            if found is not None:
                return found
            x = self.xmin + (self.xmax - self.xmin) * gx / self.n
            y = self.ymin + (self.ymax - self.ymin) * gy / self.n
            z = self._sample(gx, gy)
            if not math.isfinite(z):
                return None
            h = (self.xmax - self.xmin) / self.n
            hy = (self.ymax - self.ymin) / self.n
            ex, ey = max(h * 0.5, 1e-9), max(hy * 0.5, 1e-9)
            x0, x1 = max(self.xmin, x - ex), min(self.xmax, x + ex)
            y0, y1 = max(self.ymin, y - ey), min(self.ymax, y + ey)
            fx = (self._sample_grid_float(x1, y) - self._sample_grid_float(x0, y)) / (x1 - x0)
            fy = (self._sample_grid_float(x, y1) - self._sample_grid_float(x, y0)) / (y1 - y0)
            length = math.sqrt(fx * fx + fy * fy + 1.0)
            index = len(positions)
            vertex_map[key] = index
            positions.append((x, y, z))
            normals.append((-fx / length, -fy / length, 1.0 / length))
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

    @property
    def done(self) -> bool:
        return not self._pending


def adaptive_surface(
    f: Callable[[float, float], float],
    *,
    x_range: tuple[float, float] = (-1.0, 1.0),
    y_range: tuple[float, float] = (-1.0, 1.0),
    tolerance: float = 0.01,
    max_depth: int = 7,
    min_depth: int = 1,
    view: "CurveView3D | None" = None,
    pixel_tolerance: float = 1.5,
) -> SurfaceMesh:
    """Build an adaptive triangulation of ``z = f(x, y)`` over a rectangular domain."""
    builder = AdaptiveSurfaceBuilder(
        f, x_range=x_range, y_range=y_range, tolerance=tolerance,
        max_depth=max_depth, min_depth=min_depth, view=view,
        pixel_tolerance=pixel_tolerance,
    )
    builder.step()
    return builder.mesh()


def regular_surface(
    fn: Callable[[float, float], float],
    *,
    x_range: tuple[float, float],
    y_range: tuple[float, float],
    resolution: int = 32,
) -> SurfaceMesh:
    """Fast fixed-grid preview of ``z = fn(x, y)`` used while the camera is moving.

    The final mesh is adaptive; this regular grid is cheap enough to rebuild on every
    zoom tick and makes the surface visibly follow the scrolling range.
    """
    n = max(2, int(resolution))
    x0, x1 = float(x_range[0]), float(x_range[1])
    y0, y1 = float(y_range[0]), float(y_range[1])
    nx, ny = n, n
    xs = [x0 + (x1 - x0) * i / nx for i in range(nx + 1)]
    ys = [y0 + (y1 - y0) * j / ny for j in range(ny + 1)]
    zs: list[list[float]] = []
    for y in ys:
        row: list[float] = []
        for x in xs:
            try:
                value = float(fn(x, y))
            except Exception:
                value = math.nan
            row.append(value if math.isfinite(value) else math.nan)
        zs.append(row)
    if not any(math.isfinite(v) for row in zs for v in row):
        return SurfaceMesh((), (), (), (x0, y0, 0.0), (x1, y1, 0.0))
    dx = (x1 - x0) / nx
    dy = (y1 - y0) / ny
    positions: list[Point] = []
    normals: list[Point] = []
    index: list[int] = []
    for j in range(ny + 1):
        for i in range(nx + 1):
            z = zs[j][i]
            if not math.isfinite(z):
                z = 0.0
            positions.append((xs[i], ys[j], z))
            if 0 < i < nx and 0 < j < ny and all(
                math.isfinite(zs[j + dj][i + di])
                for di, dj in ((-1, 0), (1, 0), (0, -1), (0, 1))
            ):
                dzdx = (zs[j][i + 1] - zs[j][i - 1]) / (2.0 * dx)
                dzdy = (zs[j + 1][i] - zs[j - 1][i]) / (2.0 * dy)
                length = math.sqrt(dzdx * dzdx + dzdy * dzdy + 1.0)
                normals.append((-dzdx / length, -dzdy / length, 1.0 / length))
            else:
                normals.append((0.0, 0.0, 1.0))
    for j in range(ny):
        for i in range(nx):
            if not all(
                math.isfinite(zs[j + dj][i + di])
                for di, dj in ((0, 0), (1, 0), (1, 1), (0, 1))
            ):
                continue
            a = j * (nx + 1) + i
            b = a + 1
            c = a + nx + 2
            d = a + nx + 1
            index.extend((a, b, c, a, c, d))
    xs_finite = [p[0] for p in positions]
    ys_finite = [p[1] for p in positions]
    zs_finite = [p[2] for p in positions]
    return SurfaceMesh(
        tuple(positions), tuple(normals), tuple(index),
        (min(xs_finite), min(ys_finite), min(zs_finite)),
        (max(xs_finite), max(ys_finite), max(zs_finite)),
    )


def _neighbour_level(root: _Node, gx: int, gy: int, n: int) -> int:
    node = _find_leaf(root, float(gx), float(gy), n)
    return node.level if node is not None else -1


def wireframe_mesh(mesh: SurfaceMesh, *, offset: float = 0.0,
                   both_sides: bool = False,
                   all_edges: bool = False) -> SurfaceMesh:
    """Return parameter-grid lines from a triangle mesh as a Lines-primitive mesh.

    Meshes carrying ``wire_indices`` (adaptive surfaces) expose their cell-boundary
    segments directly, keeping longitude/latitude lines without triangle fan spokes.
    Otherwise paired triangles forming a quad (analytic quadric parameter grids use
    ``(a, b, d, a, d, c)`` blocks) omit the shared diagonal; unpaired triangles fall back
    to all three edges.  Shared edges are emitted once.  ``all_edges=True`` emits every
    unique triangle edge regardless of pairing (used for Marching-Cubes implicit meshes,
    which have no parameter quad topology).

    ``offset``/``both_sides`` are kept for callers that need an explicit overlay offset;
    the explorer's default wireframe uses ``offset=0`` so it follows the surface exactly.
    """
    if mesh.wire_indices:
        lines = list(mesh.wire_indices)
    else:
        indices = mesh.indices
        n = len(indices)
        if n == 0:
            return SurfaceMesh((), (), (), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        seen: set[tuple[int, int]] = set()
        lines: list[int] = []

        def add(a: int, b: int) -> None:
            if a == b:
                return
            key = (a, b) if a < b else (b, a)
            if key in seen:
                return
            seen.add(key)
            lines.extend((a, b))

        def add_triangle(ia: int, ib: int, ic: int) -> None:
            add(ia, ib)
            add(ib, ic)
            add(ic, ia)

        if all_edges:
            for i in range(0, n - 2, 3):
                add_triangle(indices[i], indices[i + 1], indices[i + 2])
        else:
            i = 0
            while i + 5 < n:
                t1 = (indices[i], indices[i + 1], indices[i + 2])
                t2 = (indices[i + 3], indices[i + 4], indices[i + 5])
                shared = [v for v in t1 if v in t2]
                if len(shared) == 2:
                    s0, s1 = shared
                    for tri in (t1, t2):
                        for k in range(3):
                            a, b = tri[k], tri[(k + 1) % 3]
                            if (a == s0 and b == s1) or (a == s1 and b == s0):
                                continue
                            add(a, b)
                else:
                    add_triangle(*t1)
                    add_triangle(*t2)
                i += 6
            while i + 2 < n:
                add_triangle(indices[i], indices[i + 1], indices[i + 2])
                i += 3
    if not lines:
        return SurfaceMesh((), (), (), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    if offset == 0.0:
        return SurfaceMesh(mesh.positions, mesh.normals, tuple(lines),
                           mesh.bounds_min, mesh.bounds_max)
    if offset < 0.0:
        raise ValueError("offset must be non-negative")
    copies = 2 if both_sides else 1
    positions: list[Point] = []
    normals: list[Point] = []
    all_lines: list[int] = []
    for copy in range(copies):
        sign = 1.0 if copy == 0 else -1.0
        base = len(positions)
        for p, n in zip(mesh.positions, mesh.normals):
            length = math.sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2])
            if length <= 1e-15:
                nx, ny, nz = 0.0, 0.0, 0.0
            else:
                nx, ny, nz = n[0] / length, n[1] / length, n[2] / length
            positions.append((p[0] + sign * offset * nx,
                              p[1] + sign * offset * ny,
                              p[2] + sign * offset * nz))
            normals.append(n)
        all_lines.extend(base + index for index in lines)
    smin = (min(p[0] for p in positions), min(p[1] for p in positions),
            min(p[2] for p in positions))
    smax = (max(p[0] for p in positions), max(p[1] for p in positions),
            max(p[2] for p in positions))
    return SurfaceMesh(tuple(positions), tuple(normals), tuple(all_lines), smin, smax)


def uniform_wireframe_mesh(
    mesh: SurfaceMesh,
    *,
    x_lines: Iterable[float] = (),
    y_lines: Iterable[float] = (),
) -> SurfaceMesh:
    """Slice a height-field mesh along fixed parameter lines.

    Unlike ``wireframe_mesh`` (which follows quadtree leaf boundaries), the line positions
    here are caller-chosen uniform values.  Each line is intersected with the displayed
    triangles and emits the exact piecewise-linear surface slice, so the wireframe keeps
    GGB-like uniform square spacing while still following an adaptive surface without
    falling behind it in z.  Segment endpoints are shared within a line; duplicate slices
    from triangles meeting along an edge are removed.
    """
    empty = SurfaceMesh((), (), (), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    positions = mesh.positions
    normals = mesh.normals
    indices = mesh.indices
    if not positions or not indices:
        return empty

    xs = [float(v) for v in x_lines]
    ys = [float(v) for v in y_lines]
    if not xs and not ys:
        return empty

    span = max(
        mesh.bounds_max[0] - mesh.bounds_min[0],
        mesh.bounds_max[1] - mesh.bounds_min[1],
        1e-12,
    )
    eps = span * 1e-10
    quantum = max(span * 1e-9, 1e-15)

    out_positions: list[Point] = []
    out_normals: list[Point] = []
    out_lines: list[int] = []

    def slice_line(axis: int, value: float) -> None:
        if value < mesh.bounds_min[axis] - eps or value > mesh.bounds_max[axis] + eps:
            return
        other = 1 - axis
        point_map: dict[int, int] = {}
        segment_map: set[tuple[int, int]] = set()

        def add_vertex(point: Point, normal: Point) -> int:
            key = int(round(point[other] / quantum))
            found = point_map.get(key)
            if found is not None:
                return found
            length = math.sqrt(normal[0] * normal[0] + normal[1] * normal[1]
                               + normal[2] * normal[2])
            if length <= 1e-15:
                unit = (0.0, 0.0, 1.0)
            else:
                unit = (normal[0] / length, normal[1] / length, normal[2] / length)
            index = len(out_positions)
            point_map[key] = index
            out_positions.append(point)
            out_normals.append(unit)
            return index

        for base in range(0, len(indices), 3):
            i0, i1, i2 = indices[base], indices[base + 1], indices[base + 2]
            p0, p1, p2 = positions[i0], positions[i1], positions[i2]
            d0, d1, d2 = p0[axis] - value, p1[axis] - value, p2[axis] - value
            if (d0 > eps and d1 > eps and d2 > eps) or (
                d0 < -eps and d1 < -eps and d2 < -eps
            ):
                continue
            n0, n1, n2 = normals[i0], normals[i1], normals[i2]
            cut_points: list[tuple[Point, Point]] = []
            for pa, pb, na, nb, da, db in (
                (p0, p1, n0, n1, d0, d1),
                (p1, p2, n1, n2, d1, d2),
                (p2, p0, n2, n0, d2, d0),
            ):
                if abs(da) <= eps:
                    cut_points.append((pa, na))
                if (da < -eps and db > eps) or (da > eps and db < -eps):
                    t = da / (da - db)
                    point = (
                        pa[0] + (pb[0] - pa[0]) * t,
                        pa[1] + (pb[1] - pa[1]) * t,
                        pa[2] + (pb[2] - pa[2]) * t,
                    )
                    normal = (
                        na[0] + (nb[0] - na[0]) * t,
                        na[1] + (nb[1] - na[1]) * t,
                        na[2] + (nb[2] - na[2]) * t,
                    )
                    cut_points.append((point, normal))
            if len(cut_points) < 2:
                continue
            unique: dict[int, tuple[Point, Point]] = {}
            for point, normal in cut_points:
                key = int(round(point[other] / quantum))
                if key not in unique:
                    unique[key] = (point, normal)
            if len(unique) < 2:
                continue
            ordered = [unique[key] for key in sorted(unique)]
            first, last = ordered[0], ordered[-1]
            if abs(first[0][other] - last[0][other]) <= eps:
                continue
            a = add_vertex(*first)
            b = add_vertex(*last)
            if a == b:
                continue
            key = (a, b) if a < b else (b, a)
            if key in segment_map:
                continue
            segment_map.add(key)
            out_lines.extend((a, b))

    for value in xs:
        slice_line(0, value)
    for value in ys:
        slice_line(1, value)

    if not out_lines:
        return empty
    xs_out = [p[0] for p in out_positions]
    ys_out = [p[1] for p in out_positions]
    zs_out = [p[2] for p in out_positions]
    return SurfaceMesh(
        tuple(out_positions),
        tuple(out_normals),
        tuple(out_lines),
        (min(xs_out), min(ys_out), min(zs_out)),
        (max(xs_out), max(ys_out), max(zs_out)),
    )


def implicit_wireframe_mesh(
    mesh: SurfaceMesh,
    *,
    x_lines: Iterable[float] = (),
    y_lines: Iterable[float] = (),
    z_lines: Iterable[float] = (),
) -> SurfaceMesh:
    """Slice a general 3-D triangle surface with fixed world-coordinate planes.

    An explicit surface has natural ``x=const`` / ``y=const`` parameter lines; for a
    Marching-Cubes level set the analogous regular grid is its intersection with fixed
    ``x``, ``y`` and ``z`` planes. Each triangle crossing a plane contributes its exact
    cut segment, and shared cut points/segments are deduplicated so the result is a clean
    uniform-spaced wireframe rather than the MC triangle triangulation.
    """
    empty = SurfaceMesh((), (), (), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    positions = mesh.positions
    normals = mesh.normals
    indices = mesh.indices
    if not positions or not indices:
        return empty

    planes = [(0, float(v)) for v in x_lines]
    planes.extend((1, float(v)) for v in y_lines)
    planes.extend((2, float(v)) for v in z_lines)
    if not planes:
        return empty

    span = max(
        mesh.bounds_max[0] - mesh.bounds_min[0],
        mesh.bounds_max[1] - mesh.bounds_min[1],
        mesh.bounds_max[2] - mesh.bounds_min[2],
        1e-12,
    )
    eps = span * 1e-10
    quantum = max(span * 1e-9, 1e-15)
    out_positions: list[Point] = []
    out_normals: list[Point] = []
    out_lines: list[int] = []
    point_map: dict[tuple[int, int, int], int] = {}
    segment_map: set[tuple[int, int]] = set()

    def add_vertex(point: Point, normal: Point) -> int:
        key = (
            int(round(point[0] / quantum)),
            int(round(point[1] / quantum)),
            int(round(point[2] / quantum)),
        )
        found = point_map.get(key)
        if found is not None:
            return found
        length = math.sqrt(normal[0] * normal[0] + normal[1] * normal[1]
                           + normal[2] * normal[2])
        if length <= 1e-15:
            unit = (0.0, 0.0, 1.0)
        else:
            unit = (normal[0] / length, normal[1] / length, normal[2] / length)
        index = len(out_positions)
        point_map[key] = index
        out_positions.append(point)
        out_normals.append(unit)
        return index

    def add_segment(a: int, b: int) -> None:
        if a == b:
            return
        key = (a, b) if a < b else (b, a)
        if key in segment_map:
            return
        segment_map.add(key)
        out_lines.extend((a, b))

    for axis, value in planes:
        if value < mesh.bounds_min[axis] - eps or value > mesh.bounds_max[axis] + eps:
            continue
        for base in range(0, len(indices), 3):
            i0, i1, i2 = indices[base], indices[base + 1], indices[base + 2]
            p0, p1, p2 = positions[i0], positions[i1], positions[i2]
            d0, d1, d2 = p0[axis] - value, p1[axis] - value, p2[axis] - value
            if (d0 > eps and d1 > eps and d2 > eps) or (
                d0 < -eps and d1 < -eps and d2 < -eps
            ):
                continue
            n0, n1, n2 = normals[i0], normals[i1], normals[i2]

            if abs(d0) <= eps and abs(d1) <= eps and abs(d2) <= eps:
                a = add_vertex(p0, n0)
                b = add_vertex(p1, n1)
                c = add_vertex(p2, n2)
                add_segment(a, b)
                add_segment(b, c)
                add_segment(c, a)
                continue

            cut_points: list[tuple[Point, Point]] = []
            for pa, pb, na, nb, da, db in (
                (p0, p1, n0, n1, d0, d1),
                (p1, p2, n1, n2, d1, d2),
                (p2, p0, n2, n0, d2, d0),
            ):
                if abs(da) <= eps:
                    cut_points.append((pa, na))
                if (da < -eps and db > eps) or (da > eps and db < -eps):
                    t = da / (da - db)
                    point = (
                        pa[0] + (pb[0] - pa[0]) * t,
                        pa[1] + (pb[1] - pa[1]) * t,
                        pa[2] + (pb[2] - pa[2]) * t,
                    )
                    normal = (
                        na[0] + (nb[0] - na[0]) * t,
                        na[1] + (nb[1] - na[1]) * t,
                        na[2] + (nb[2] - na[2]) * t,
                    )
                    cut_points.append((point, normal))
            if len(cut_points) < 2:
                continue
            unique: dict[tuple[int, int, int], tuple[Point, Point]] = {}
            for point, normal in cut_points:
                key = (
                    int(round(point[0] / quantum)),
                    int(round(point[1] / quantum)),
                    int(round(point[2] / quantum)),
                )
                if key not in unique:
                    unique[key] = (point, normal)
            ordered = list(unique.values())
            if len(ordered) < 2:
                continue
            if len(ordered) == 2:
                first, last = ordered
            else:
                best = (-1.0, ordered[0], ordered[1])
                for i in range(len(ordered)):
                    for j in range(i + 1, len(ordered)):
                        dx = ordered[i][0][0] - ordered[j][0][0]
                        dy = ordered[i][0][1] - ordered[j][0][1]
                        dz = ordered[i][0][2] - ordered[j][0][2]
                        dist2 = dx * dx + dy * dy + dz * dz
                        if dist2 > best[0]:
                            best = (dist2, ordered[i], ordered[j])
                if best[0] <= eps * eps:
                    continue
                first, last = best[1], best[2]
            a = add_vertex(*first)
            b = add_vertex(*last)
            add_segment(a, b)

    if not out_lines:
        return empty
    smin = (min(p[0] for p in out_positions), min(p[1] for p in out_positions),
            min(p[2] for p in out_positions))
    smax = (max(p[0] for p in out_positions), max(p[1] for p in out_positions),
            max(p[2] for p in out_positions))
    return SurfaceMesh(tuple(out_positions), tuple(out_normals), tuple(out_lines),
                       smin, smax)
