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
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Iterable

if TYPE_CHECKING:
    from .curves import CurveView3D

__all__ = ["SurfaceMesh", "adaptive_surface"]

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

    @property
    def vertex_count(self) -> int:
        return len(self.positions)

    @property
    def triangle_count(self) -> int:
        return len(self.indices) // 3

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
    """Build an adaptive triangulation of ``z = f(x, y)`` over a rectangular domain.

    Without ``view`` the split criterion is the absolute z-error ``tolerance`` against the
    centre-fan triangle interpolation.  With ``view`` it is the screen-space deviation of
    the actual point from the interpolated point in pixels (``pixel_tolerance``), so zooming
    in refines the mesh and zooming out coarsens it.  Either way the 2:1 balance pass avoids
    T-junction cracks, and non-finite samples are skipped.
    """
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

    n = 1 << max_depth
    z_cache: dict[tuple[int, int], float] = {}

    def sample(gx: int, gy: int) -> float:
        key = (gx, gy)
        value = z_cache.get(key)
        if value is None:
            x = xmin + (xmax - xmin) * gx / n
            y = ymin + (ymax - ymin) * gy / n
            try:
                value = float(f(x, y))
            except (ValueError, ZeroDivisionError, OverflowError):
                value = math.nan
            if not math.isfinite(value):
                value = math.nan
            z_cache[key] = value
        return value

    def sample_grid_float(x: float, y: float) -> float:
        try:
            value = float(f(x, y))
        except (ValueError, ZeroDivisionError, OverflowError):
            return math.nan
        return value if math.isfinite(value) else math.nan

    def error(node: _Node, limit: float) -> float:
        step = n >> node.level
        gx = node.ix * step
        gy = node.iy * step
        h = step >> 1
        if h == 0:
            return 0.0
        z00, z10 = sample(gx, gy), sample(gx + step, gy)
        z01, z11 = sample(gx, gy + step), sample(gx + step, gy + step)
        corners = (z00, z10, z11, z01)
        if not all(math.isfinite(z) for z in corners):
            return math.inf
        centres = (sample(gx + h, gy + h), sample(gx + h, gy), sample(gx + step, gy + h),
                   sample(gx + h, gy + step), sample(gx, gy + h))
        if not all(math.isfinite(z) for z in centres):
            return math.inf
        zc, zb, zr, zt, zl = centres
        x0 = xmin + (xmax - xmin) * gx / n
        y0 = ymin + (ymax - ymin) * gy / n
        dx = (xmax - xmin) * step / n
        dy = (ymax - ymin) * step / n
        mid_x, mid_y = x0 + dx * 0.5, y0 + dy * 0.5

        def sample_error(x: float, y: float, za: float, zp: float) -> float:
            if view is None:
                return abs(za - zp)
            pa, pp = view.project((x, y, za)), view.project((x, y, zp))
            if pa is None or pp is None:
                return 0.0
            return math.hypot(pa[0] - pp[0], pa[1] - pp[1])

        # Edge midpoints first.
        for x, y, za, zp in (
            (mid_x, y0, zb, (z00 + z10) * 0.5),
            (x0 + dx, mid_y, zr, (z10 + z11) * 0.5),
            (mid_x, y0 + dy, zt, (z01 + z11) * 0.5),
            (x0, mid_y, zl, (z00 + z01) * 0.5),
        ):
            err = sample_error(x, y, za, zp)
            if err > limit:
                return err
        # Sample a 4x4 interior grid, not just the four quarter points: quarter points
        # can alias a periodic function (domain 13 for sin(x)cos(y) hit an exact phase
        # where the error vanished and the whole surface stopped at a 4-cell mesh).
        # Stop as soon as the cell is known to need a split.
        max_err = 0.0
        for u, v, (tri, wa, wb, wc) in _FAN_PROBES:
            px, py = x0 + u * dx, y0 + v * dy
            z = sample_grid_float(px, py)
            if not math.isfinite(z):
                return math.inf
            zp = wa * zc + wb * corners[tri] + wc * corners[(tri + 1) & 3]
            err = sample_error(px, py, z, zp)
            if err > limit:
                return err
            if err > max_err:
                max_err = err
        return max_err

    root = _Node(0, 0, 0)

    threshold = pixel_tolerance if view is not None else tolerance

    def build(node: _Node) -> None:
        if node.level >= max_depth:
            return
        if node.level < min_depth or error(node, threshold) > threshold:
            node.split()
            for child in node.children:  # type: ignore[union-attr]
                build(child)

    build(root)

    # Enforce a 2:1 balance across every side so a leaf never touches a leaf more than one
    # level finer.  A split can make the new children adjacent to an even finer leaf, so
    # iterate until stable.
    while True:
        changed = False
        for leaf in list(_leaves(root)):
            if leaf.level >= max_depth:
                continue
            step = n >> leaf.level
            x0, y0 = leaf.ix * step, leaf.iy * step
            eps = max(1e-9, step * 1e-6)
            probes = (
                (x0 + step + eps, y0 + step * 0.5),   # right
                (x0 - eps, y0 + step * 0.5),           # left
                (x0 + step * 0.5, y0 + step + eps),   # top
                (x0 + step * 0.5, y0 - eps),           # bottom
            )
            for qx, qy in probes:
                neighbour = _find_leaf(root, qx, qy, n)
                if neighbour is not None and neighbour.level > leaf.level + 1:
                    leaf.split()
                    changed = True
                    break
        if not changed:
            break

    positions: list[Point] = []
    normals: list[Point] = []
    vertex_map: dict[tuple[int, int], int] = {}

    def vertex(gx: int, gy: int) -> int | None:
        key = (gx, gy)
        found = vertex_map.get(key)
        if found is not None:
            return found
        x = xmin + (xmax - xmin) * gx / n
        y = ymin + (ymax - ymin) * gy / n
        z = sample(gx, gy)
        if not math.isfinite(z):
            return None
        h = (xmax - xmin) / n
        hy = (ymax - ymin) / n
        ex, ey = max(h * 0.5, 1e-9), max(hy * 0.5, 1e-9)
        x0, x1 = max(xmin, x - ex), min(xmax, x + ex)
        y0, y1 = max(ymin, y - ey), min(ymax, y + ey)
        fx = (sample_grid_float(x1, y) - sample_grid_float(x0, y)) / (x1 - x0)
        fy = (sample_grid_float(x, y1) - sample_grid_float(x, y0)) / (y1 - y0)
        length = math.sqrt(fx * fx + fy * fy + 1.0)
        index = len(positions)
        vertex_map[key] = index
        positions.append((x, y, z))
        normals.append((-fx / length, -fy / length, 1.0 / length))
        return index

    indices: list[int] = []
    for leaf in _leaves(root):
        step = n >> leaf.level
        gx, gy = leaf.ix * step, leaf.iy * step
        h = step >> 1
        # A midpoint is needed on a side shared with a finer neighbour (2:1 balance means
        # at most one level finer, so a single midpoint suffices).
        sides = {
            "bottom": _neighbour_level(root, gx + h, gy - 1, n) > leaf.level,
            "right": _neighbour_level(root, gx + step + 1, gy + h, n) > leaf.level,
            "top": _neighbour_level(root, gx + h, gy + step + 1, n) > leaf.level,
            "left": _neighbour_level(root, gx - 1, gy + h, n) > leaf.level,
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
        if h == 0:
            # Maximum-depth leaf: no finer neighbour can exist, so use a diagonal.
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
    )


def _neighbour_level(root: _Node, gx: int, gy: int, n: int) -> int:
    node = _find_leaf(root, float(gx), float(gy), n)
    return node.level if node is not None else -1
