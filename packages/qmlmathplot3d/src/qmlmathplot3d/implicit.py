# SPDX-FileCopyrightText: GeoGebra GmbH
# SPDX-FileCopyrightText: 2026 QMLMathPlot contributors
# SPDX-License-Identifier: GPL-3.0-only
# Portions derived from GeoGebra's GeoImplicitSurface.java (EUPL-1.2);
# modified 2026-12-28. Retain the upstream copyright and licence notices; see
# THIRD_PARTY_NOTICES.md and LICENSES/EUPL-1.2.txt.
"""GGB-style marching cubes for implicit surfaces ``F(x, y, z) = 0``.

The cube corner/edge numbering and the 128-entry triangle table follow GeoGebra's
``GeoImplicitSurface.Cube``/``MarchingCube``. GGB evaluates derivatives analytically;
this first port uses finite-difference gradients for the vertex normals and triangle
orientation. The result is the same plain :class:`SurfaceMesh` used by explicit surfaces,
in mathematical z-up coordinates.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Callable

from .surface import Point, SurfaceMesh

__all__ = ["implicit_resolution", "implicit_surface"]

# GeoGebra MarchingCube: one cell per ~40 screen pixels, at most 25 cells per axis.
GGB_AVE_PXL = 40
GGB_MAX_SUBDIV = 25

# GGB's EDGE_TABLE (cube configs 0x00..0x7f; configs above 0x7f are complemented).
_EDGE_TABLE: tuple[tuple[int, ...], ...] = (
    (),
    (0, 4, 3),
    (0, 5, 1),
    (1, 3, 4, 4, 5, 1),
    (1, 2, 6),
    (0, 4, 3, 1, 2, 6),
    (6, 5, 0, 0, 2, 6),
    (6, 5, 4, 6, 4, 3, 3, 2, 6),
    (2, 3, 7),
    (0, 4, 7, 7, 2, 0),
    (2, 3, 7, 0, 5, 1),
    (5, 4, 7, 7, 2, 1, 1, 5, 7),
    (1, 3, 7, 7, 6, 1),
    (4, 7, 6, 6, 1, 0, 0, 4, 6),
    (7, 6, 5, 5, 0, 3, 3, 7, 5),
    (5, 4, 7, 7, 6, 5),
    (4, 8, 11),
    (0, 8, 11, 0, 3, 11),
    (4, 8, 11, 0, 1, 5),
    (1, 3, 11, 1, 8, 11, 1, 8, 5),
    (4, 8, 11, 1, 2, 6),
    (0, 8, 11, 0, 3, 11, 1, 2, 6),
    (4, 8, 11, 2, 6, 5, 5, 0, 2),
    (8, 5, 11, 8, 10, 11, 5, 2, 3, 5, 2, 6),
    (4, 8, 11, 2, 3, 7),
    (0, 2, 8, 2, 8, 11, 11, 2, 7),
    (4, 8, 11, 2, 3, 7, 0, 1, 5),
    (1, 5, 8, 1, 2, 8, 2, 8, 11, 2, 7, 11),
    (4, 8, 11, 1, 3, 6, 3, 6, 7),
    (0, 1, 8, 1, 6, 7, 1, 7, 8, 7, 8, 11),
    (5, 6, 7, 0, 5, 7, 3, 7, 0, 4, 8, 11),
    (5, 6, 7, 5, 8, 11, 5, 11, 7),
    (5, 8, 9),
    (5, 8, 9, 0, 3, 4),
    (1, 8, 9, 1, 0, 8),
    (1, 3, 9, 9, 3, 8, 3, 8, 4),
    (5, 8, 9, 1, 2, 6),
    (5, 8, 9, 1, 2, 6, 0, 3, 4),
    (0, 2, 8, 8, 9, 2, 9, 2, 6),
    (4, 8, 9, 3, 4, 9, 2, 3, 6, 3, 6, 9),
    (5, 8, 9, 2, 3, 7),
    (5, 8, 9, 0, 4, 7, 0, 2, 7),
    (1, 8, 9, 1, 0, 8, 2, 3, 7),
    (2, 4, 7, 2, 4, 8, 1, 2, 8, 1, 8, 9),
    (5, 8, 9, 1, 3, 6, 3, 6, 7),
    (4, 6, 7, 4, 6, 1, 4, 1, 0, 5, 8, 9),
    (0, 3, 8, 3, 8, 9, 3, 7, 9, 6, 7, 9),
    (4, 6, 7, 4, 8, 9, 4, 9, 6),
    (4, 5, 9, 4, 9, 11),
    (3, 9, 11, 0, 3, 9, 0, 5, 9),
    (1, 9, 11, 0, 1, 11, 0, 4, 11),
    (1, 9, 11, 11, 3, 1),
    (4, 5, 9, 4, 9, 11, 1, 2, 6),
    (3, 9, 11, 0, 3, 9, 0, 5, 9, 1, 2, 6),
    (6, 8, 10, 4, 6, 8, 1, 4, 6, 1, 3, 4),
    (3, 9, 11, 3, 6, 9, 6, 2, 3),
    (4, 5, 9, 4, 9, 11, 2, 3, 7),
    (6, 9, 11, 4, 6, 9, 0, 2, 4, 2, 4, 6),
    (1, 9, 11, 0, 1, 11, 0, 4, 11, 2, 3, 7),
    (1, 9, 11, 1, 2, 7, 1, 7, 11),
    (4, 5, 9, 4, 9, 11, 1, 3, 6, 3, 6, 7),
    (7, 9, 11, 6, 7, 9, 0, 1, 5),
    (7, 9, 11, 6, 7, 9, 0, 3, 4),
    (7, 9, 11, 6, 7, 9),
    (6, 9, 10),
    (6, 9, 10, 0, 3, 4),
    (6, 9, 10, 0, 1, 5),
    (6, 9, 10, 1, 3, 4, 1, 4, 5),
    (1, 2, 9, 2, 9, 10),
    (1, 2, 9, 2, 9, 10, 0, 3, 4),
    (0, 2, 10, 0, 5, 10, 5, 9, 10),
    (4, 5, 9, 3, 4, 9, 2, 3, 10, 3, 9, 10),
    (6, 9, 10, 2, 3, 7),
    (6, 9, 10, 0, 4, 7, 0, 2, 7),
    (6, 9, 10, 2, 3, 7, 0, 1, 5),
    (4, 5, 7, 2, 5, 7, 1, 2, 5, 6, 9, 10),
    (1, 9, 3, 3, 9, 10, 3, 10, 7),
    (4, 7, 10, 0, 4, 10, 0, 1, 9, 0, 9, 10),
    (0, 3, 5, 3, 5, 9, 3, 7, 9, 7, 9, 10),
    (4, 5, 7, 9, 10, 7, 9, 7, 5),
    (6, 9, 10, 4, 8, 11),
    (6, 9, 10, 0, 8, 11, 0, 3, 11),
    (6, 9, 10, 4, 8, 11, 0, 1, 5),
    (1, 3, 11, 1, 8, 11, 1, 8, 5, 6, 9, 10),
    (1, 9, 10, 1, 2, 10, 3, 4, 11),
    (0, 8, 11, 0, 3, 11, 1, 9, 10, 1, 2, 10),
    (0, 2, 10, 0, 5, 10, 5, 9, 10, 4, 8, 11),
    (2, 3, 11, 2, 10, 11, 5, 8, 9),
    (2, 3, 7, 6, 9, 10, 4, 8, 11),
    (0, 2, 8, 2, 8, 11, 11, 2, 7, 6, 9, 10),
    (0, 1, 5, 2, 3, 7, 4, 8, 11, 6, 9, 10),
    (1, 2, 6, 5, 8, 9, 7, 11, 10),
    (1, 9, 3, 3, 9, 10, 3, 10, 7, 4, 8, 11),
    (0, 1, 8, 1, 8, 9, 7, 10, 11),
    (0, 3, 4, 5, 8, 9, 7, 10, 11),
    (5, 8, 9, 7, 10, 11),
    (5, 6, 10, 5, 8, 10),
    (5, 6, 10, 5, 8, 10, 0, 3, 4),
    (0, 8, 10, 0, 1, 6, 0, 6, 10),
    (6, 8, 10, 4, 6, 8, 1, 3, 4, 1, 4, 6),
    (2, 8, 10, 1, 2, 8, 1, 5, 8),
    (2, 8, 10, 1, 2, 8, 1, 5, 8, 0, 3, 4),
    (0, 2, 10, 0, 10, 8),
    (2, 8, 10, 2, 3, 4, 2, 4, 8),
    (5, 6, 10, 5, 8, 10, 2, 3, 7),
    (0, 4, 7, 0, 2, 7, 5, 6, 10, 5, 8, 10),
    (0, 8, 10, 0, 1, 6, 0, 6, 10, 2, 3, 7),
    (4, 8, 10, 10, 7, 4, 1, 2, 6),
    (7, 8, 10, 5, 7, 8, 1, 3, 5, 3, 5, 7),
    (4, 8, 10, 10, 7, 4, 0, 1, 5),
    (0, 8, 10, 0, 3, 10, 3, 7, 10),
    (4, 8, 10, 10, 7, 4),
    (4, 5, 6, 4, 6, 10, 4, 10, 11),
    (3, 10, 11, 0, 3, 10, 0, 6, 10, 0, 5, 6),
    (0, 1, 4, 1, 4, 6, 4, 6, 11, 6, 10, 11),
    (1, 3, 11, 1, 6, 10, 1, 10, 11),
    (1, 2, 10, 1, 10, 11, 1, 5, 11, 4, 5, 11),
    (3, 10, 11, 2, 3, 10, 0, 1, 5),
    (0, 2, 10, 0, 4, 10, 4, 10, 11),
    (3, 10, 11, 2, 3, 10),
    (4, 5, 6, 4, 6, 10, 4, 10, 11, 2, 3, 7),
    (7, 10, 11, 0, 5, 6, 0, 2, 6),
    (7, 10, 11, 0, 3, 4, 1, 2, 6),
    (7, 10, 11, 1, 2, 6),
    (7, 10, 11, 1, 5, 4, 4, 3, 1),
    (7, 10, 11, 0, 1, 5),
    (7, 10, 11, 0, 3, 4),
    (7, 10, 11),
)

# GGB's Cube.EDGES: each edge is a pair of cube-corner indices 0..7.
_EDGE_VERTS: tuple[tuple[int, int], ...] = (
    (0, 1), (1, 2), (2, 3), (3, 0),
    (0, 4), (1, 5), (2, 6), (3, 7),
    (4, 5), (5, 6), (6, 7), (7, 4),
)


def implicit_resolution(
    extents: tuple[float, float, float],
    *,
    distance: float,
    fov_deg: float,
    height: int,
    max_cells: int = GGB_MAX_SUBDIV,
    target_pixels: float = GGB_AVE_PXL,
) -> tuple[int, int, int]:
    """GeoGebra MarchingCube grid size for the visible clipping range.

    GGB derives each axis from the visible world range multiplied by the view scale
    (pixels per world unit): ``min(25, ceil(pixels) // 40 + 1)``.  The same rule is
    applied to the three half-extents of the clipping range; the result is at least one
    cell per axis and capped by ``max_cells``.
    """
    half_x, half_y, half_z = (float(v) for v in extents)
    if half_x <= 0.0 or half_y <= 0.0 or half_z <= 0.0:
        raise ValueError("extents must be positive")
    if distance <= 0.0 or height <= 0 or not (1.0 < fov_deg < 179.0):
        raise ValueError("invalid camera parameters")
    if max_cells < 1 or target_pixels <= 0.0:
        raise ValueError("max_cells and target_pixels must be positive")
    world_per_pixel = 2.0 * distance * math.tan(math.radians(fov_deg) * 0.5) / height

    def cells(half: float) -> int:
        pixels = 2.0 * half / world_per_pixel
        return max(1, min(int(max_cells), int(math.ceil(pixels)) // int(target_pixels) + 1))

    return (cells(half_x), cells(half_y), cells(half_z))


def implicit_surface(
    f: Callable[[float, float, float], float],
    *,
    bounds: tuple[tuple[float, float, float], tuple[float, float, float]]
    = ((-1.0, -1.0, -1.0), (1.0, 1.0, 1.0)),
    resolution: int | Sequence[int] = 24,
) -> SurfaceMesh:
    """Triangulate ``F(x, y, z) = 0`` in ``bounds`` with GGB's marching cubes.

    ``resolution`` is the number of cells per axis (an int or ``(nx, ny, nz)``). A cell
    with a non-finite corner is skipped. Normals are finite-difference gradients;
    triangle winding is chosen to point along the gradient.
    """
    (xmin, ymin, zmin), (xmax, ymax, zmax) = bounds
    if not (xmax > xmin and ymax > ymin and zmax > zmin):
        raise ValueError("bounds must be increasing and non-empty")
    if isinstance(resolution, int):
        nx = ny = nz = resolution
    else:
        nx, ny, nz = (int(v) for v in resolution)
    if nx < 1 or ny < 1 or nz < 1:
        raise ValueError("resolution must be positive")
    if max(nx, ny, nz) > 128:
        raise ValueError("resolution is limited to 128 cells per axis")

    dx = (xmax - xmin) / nx
    dy = (ymax - ymin) / ny
    dz = (zmax - zmin) / nz

    def evaluate(x: float, y: float, z: float) -> float:
        try:
            value = float(f(x, y, z))
        except (ValueError, ZeroDivisionError, OverflowError):
            return math.nan
        return value if math.isfinite(value) else math.nan

    # Grid values as a flat array indexed by (i*(ny+1)+j)*(nz+1)+k.
    sy, sz = ny + 1, nz + 1
    values = [0.0] * ((nx + 1) * sy * sz)
    for i in range(nx + 1):
        x = xmin + i * dx
        for j in range(ny + 1):
            y = ymin + j * dy
            base = (i * sy + j) * sz
            for k in range(nz + 1):
                values[base + k] = evaluate(x, y, zmin + k * dz)

    # GGB Cube.VERTICES: corner index -> (x1/x2, y1/y2, z1/z2) relative indices.
    corner_offsets = (
        (0, 1, 1), (1, 1, 1), (1, 1, 0), (0, 1, 0),
        (0, 0, 1), (1, 0, 1), (1, 0, 0), (0, 0, 0),
    )
    positions: list[Point] = []
    normals: list[Point] = []
    indices: list[int] = []
    vertex_cache: dict[tuple[tuple[int, int, int], tuple[int, int, int]], int] = {}

    h = max(1e-6, min(dx, dy, dz) * 0.25)

    def gradient(x: float, y: float, z: float) -> tuple[float, float, float]:
        gx = (evaluate(x + h, y, z) - evaluate(x - h, y, z)) / (2.0 * h)
        gy = (evaluate(x, y + h, z) - evaluate(x, y - h, z)) / (2.0 * h)
        gz = (evaluate(x, y, z + h) - evaluate(x, y, z - h)) / (2.0 * h)
        if not all(math.isfinite(v) for v in (gx, gy, gz)):
            return (0.0, 0.0, 0.0)
        return (gx, gy, gz)

    def normalize(v: tuple[float, float, float]) -> Point:
        length = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
        if length <= 1e-12:
            return (0.0, 0.0, 1.0)
        return (v[0] / length, v[1] / length, v[2] / length)

    def edge_vertex(
        corner_a: int, corner_b: int,
        gidx: tuple[tuple[int, int, int], ...],
        cpos: tuple[Point, ...],
        cval: tuple[float, ...],
    ) -> int | None:
        ga = gidx[corner_a]
        gb = gidx[corner_b]
        if ga > gb:
            corner_a, corner_b, ga, gb = corner_b, corner_a, gb, ga
            cval_a, cval_b = cval[corner_b], cval[corner_a]
            pa, pb = cpos[corner_b], cpos[corner_a]
        else:
            cval_a, cval_b = cval[corner_a], cval[corner_b]
            pa, pb = cpos[corner_a], cpos[corner_b]
        if (cval_a <= 0.0) == (cval_b <= 0.0):
            return None
        key = (ga, gb)
        cached = vertex_cache.get(key)
        if cached is not None:
            return cached
        denom = cval_a - cval_b
        t = 0.5 if denom == 0.0 else cval_a / denom
        t = min(1.0, max(0.0, t))
        p = (
            pa[0] + t * (pb[0] - pa[0]),
            pa[1] + t * (pb[1] - pa[1]),
            pa[2] + t * (pb[2] - pa[2]),
        )
        vertex_cache[key] = len(positions)
        positions.append(p)
        normals.append(normalize(gradient(*p)))
        return vertex_cache[key]

    plane = sy * sz
    for i in range(nx):
        x0, x1 = xmin + i * dx, xmin + (i + 1) * dx
        ix0 = i * plane
        ix1 = ix0 + plane
        for j in range(ny):
            y0, y1 = ymin + j * dy, ymin + (j + 1) * dy
            jx0 = ix0 + j * sz
            jx1 = jx0 + sz
            kx0 = ix1 + j * sz
            kx1 = kx0 + sz
            for k in range(nz):
                # GGB Cube corner order: (0,1,1),(1,1,1),(1,1,0),(0,1,0),
                # (0,0,1),(1,0,1),(1,0,0),(0,0,0).
                k1 = k + 1
                cval = (
                    values[jx1 + k1], values[kx1 + k1],
                    values[kx1 + k], values[jx1 + k],
                    values[jx0 + k1], values[kx0 + k1],
                    values[kx0 + k], values[jx0 + k],
                )
                if not all(math.isfinite(v) for v in cval):
                    continue
                config = 0
                for v, value in enumerate(cval):
                    if value > 0.0:
                        config |= 1 << v
                if config == 0 or config == 0xFF:
                    continue
                if config > 0x7F:
                    config ^= 0xFF
                z0 = zmin + k * dz
                gidx = tuple((i + ox, j + oy, k + oz)
                             for ox, oy, oz in corner_offsets)
                cpos = (
                    (x0, y1, z0 + dz), (x1, y1, z0 + dz), (x1, y1, z0), (x0, y1, z0),
                    (x0, y0, z0 + dz), (x1, y0, z0 + dz), (x1, y0, z0), (x0, y0, z0),
                )
                table = _EDGE_TABLE[config]
                for t_index in range(0, len(table), 3):
                    tri: list[int] = []
                    for e in table[t_index:t_index + 3]:
                        ca, cb = _EDGE_VERTS[e]
                        vi = edge_vertex(ca, cb, gidx, cpos, cval)
                        if vi is None:
                            break
                        tri.append(vi)
                    if len(tri) != 3:
                        continue
                    p0, p1, p2 = positions[tri[0]], positions[tri[1]], positions[tri[2]]
                    e1 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
                    e2 = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
                    cross = (
                        e1[1] * e2[2] - e1[2] * e2[1],
                        e1[2] * e2[0] - e1[0] * e2[2],
                        e1[0] * e2[1] - e1[1] * e2[0],
                    )
                    centroid = (
                        (p0[0] + p1[0] + p2[0]) / 3.0,
                        (p0[1] + p1[1] + p2[1]) / 3.0,
                        (p0[2] + p1[2] + p2[2]) / 3.0,
                    )
                    g = gradient(*centroid)
                    if cross[0] * g[0] + cross[1] * g[1] + cross[2] * g[2] < 0.0:
                        tri[1], tri[2] = tri[2], tri[1]
                    indices.extend(tri)

    if positions:
        bmin = (
            min(p[0] for p in positions),
            min(p[1] for p in positions),
            min(p[2] for p in positions),
        )
        bmax = (
            max(p[0] for p in positions),
            max(p[1] for p in positions),
            max(p[2] for p in positions),
        )
    else:
        bmin, bmax = (xmin, ymin, zmin), (xmax, ymax, zmax)
    return SurfaceMesh(
        positions=tuple(positions),
        normals=tuple(normals),
        indices=tuple(indices),
        bounds_min=bmin,
        bounds_max=bmax,
    )
