"""Clip triangle meshes against an axis-aligned clipping cube.

GeoGebra draws analytic quadrics inside its clipping cube; without this step a zoomed-in
sphere or hyperboloid keeps its full world extent and can overlap the frame beyond the
visible axis range.  This is a small Sutherland-Hodgman clip per triangle (positions and
normals interpolate, then quad fans are re-triangulated).
"""
from __future__ import annotations

import math

from .surface import Point, SurfaceMesh

__all__ = ["clip_mesh"]


def _interp(a: Point, b: Point, t: float) -> Point:
    return (a[0] + (b[0] - a[0]) * t,
            a[1] + (b[1] - a[1]) * t,
            a[2] + (b[2] - a[2]) * t)


def _norm(v: Point) -> Point:
    length = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if length <= 1e-15:
        return (0.0, 0.0, 1.0)
    return (v[0] / length, v[1] / length, v[2] / length)


def _clip_polygon(poly: list[tuple[Point, Point]], axis: int,
                  bound: float, keep_low: bool) -> list[tuple[Point, Point]]:
    if not poly:
        return []
    out: list[tuple[Point, Point]] = []

    def inside(v: Point) -> bool:
        return v[axis] >= bound if keep_low else v[axis] <= bound

    prev_p, prev_n = poly[-1]
    prev_in = inside(prev_p)
    for cur_p, cur_n in poly:
        cur_in = inside(cur_p)
        if cur_in != prev_in:
            denom = cur_p[axis] - prev_p[axis]
            t = 0.0 if abs(denom) <= 1e-15 else (bound - prev_p[axis]) / denom
            t = max(0.0, min(1.0, t))
            out.append((_interp(prev_p, cur_p, t),
                        _norm(_interp(prev_n, cur_n, t))))
        if cur_in:
            out.append((cur_p, cur_n))
        prev_p, prev_n = cur_p, cur_n
        prev_in = cur_in
    return out


def clip_mesh(mesh: SurfaceMesh, lo: Point, hi: Point) -> SurfaceMesh:
    """Clip ``mesh`` to the axis-aligned box ``[lo, hi]``."""
    if not mesh.positions:
        return mesh
    eps = 1e-12
    xs = [p[0] for p in mesh.positions]
    ys = [p[1] for p in mesh.positions]
    zs = [p[2] for p in mesh.positions]
    if (min(xs) >= lo[0] - eps and max(xs) <= hi[0] + eps
            and min(ys) >= lo[1] - eps and max(ys) <= hi[1] + eps
            and min(zs) >= lo[2] - eps and max(zs) <= hi[2] + eps):
        return mesh
    positions: list[Point] = []
    normals: list[Point] = []
    indices: list[int] = []
    planes = ((0, lo[0], True), (0, hi[0], False),
              (1, lo[1], True), (1, hi[1], False),
              (2, lo[2], True), (2, hi[2], False))
    for i in range(0, len(mesh.indices) - 2, 3):
        poly = [(mesh.positions[mesh.indices[i + k]],
                 mesh.normals[mesh.indices[i + k]]) for k in range(3)]
        for axis, bound, keep_low in planes:
            poly = _clip_polygon(poly, axis, bound, keep_low)
            if not poly:
                break
        if len(poly) < 3:
            continue
        base = len(positions)
        for p, n in poly:
            positions.append(p)
            normals.append(n)
        for k in range(1, len(poly) - 1):
            indices.extend((base, base + k, base + k + 1))
    if not positions:
        return SurfaceMesh((), (), (), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    smin = (min(p[0] for p in positions), min(p[1] for p in positions),
            min(p[2] for p in positions))
    smax = (max(p[0] for p in positions), max(p[1] for p in positions),
            max(p[2] for p in positions))
    return SurfaceMesh(tuple(positions), tuple(normals), tuple(indices), smin, smax)
