# SPDX-FileCopyrightText: GeoGebra GmbH
# SPDX-FileCopyrightText: 2026 QMLMathPlot contributors
# SPDX-License-Identifier: GPL-3.0-only
# Portions derived from GeoGebra's PlotterSurface.java (calcSphereLongitudesNeeded) and
# DrawQuadric3D.java (EUPL-1.2); modified 2026-12-24. Retain the upstream copyright and
# licence notices; see THIRD_PARTY_NOTICES.md and LICENSES/EUPL-1.2.txt.
"""Analytic sphere/ellipsoid meshes following GeoGebra's quadric path.

GGB draws a sphere as a longitude/latitude mesh, choosing the longitude count from the
screen radius (``PlotterSurface.calcSphereLongitudesNeeded``). That is why it stays round
under zoom instead of collapsing to the coarse polygons of a fixed-resolution implicit
Marching Cubes grid.
"""
from __future__ import annotations

import math
from typing import TYPE_CHECKING

from .surface import SurfaceMesh

if TYPE_CHECKING:
    from .curves import CurveView3D

__all__ = ["calc_sphere_longitudes", "sphere_mesh", "ellipsoid_mesh"]

Point = tuple[float, float, float]


def calc_sphere_longitudes(radius: float, pixels_per_world: float,
                           *, max_longitude: int = 512) -> int:
    """GGB PlotterSurface.calcSphereLongitudesNeeded (longitude count for a sphere)."""
    if radius <= 0.0 or pixels_per_world <= 0.0:
        raise ValueError("radius and pixels_per_world must be positive")
    longitude = 8
    size = radius * pixels_per_world
    while longitude * longitude <= 16.0 * size and longitude < max_longitude:
        longitude *= 2
    return longitude


def _pixels_per_world(view: "CurveView3D", center: Point) -> float:
    world = view.world_per_pixel(center)
    if not math.isfinite(world) or world <= 0.0:
        return 1.0
    return 1.0 / world


def _mesh(center: Point, radii: Point, longitude: int) -> SurfaceMesh:
    latitude = max(4, longitude // 4)
    cx, cy, cz = center
    rx, ry, rz = radii
    positions: list[Point] = []
    normals: list[Point] = []
    for i in range(latitude + 1):
        phi = -0.5 * math.pi + math.pi * i / latitude
        cos_phi, sin_phi = math.cos(phi), math.sin(phi)
        for j in range(longitude + 1):
            theta = 2.0 * math.pi * j / longitude
            cos_theta, sin_theta = math.cos(theta), math.sin(theta)
            x, y, z = cos_phi * cos_theta, cos_phi * sin_theta, sin_phi
            positions.append((cx + rx * x, cy + ry * y, cz + rz * z))
            nx, ny, nz = x / rx, y / ry, z / rz
            inv = 1.0 / max(1e-15, math.sqrt(nx * nx + ny * ny + nz * nz))
            normals.append((nx * inv, ny * inv, nz * inv))
    indices: list[int] = []
    row = longitude + 1
    for i in range(latitude):
        for j in range(longitude):
            a = i * row + j
            b = a + 1
            c = a + row
            d = c + 1
            indices.extend((a, b, d, a, d, c))
    bounds_min = (cx - rx, cy - ry, cz - rz)
    bounds_max = (cx + rx, cy + ry, cz + rz)
    return SurfaceMesh(tuple(positions), tuple(normals), tuple(indices), bounds_min, bounds_max)


def sphere_mesh(center: Point, radius: float, view: "CurveView3D", *,
                longitude: int | None = None, max_longitude: int = 512) -> SurfaceMesh:
    """Generate a GGB-style analytic sphere mesh."""
    radius = float(radius)
    if radius <= 0.0:
        raise ValueError("radius must be positive")
    if longitude is None:
        longitude = calc_sphere_longitudes(
            radius, _pixels_per_world(view, center), max_longitude=max_longitude
        )
    longitude = max(8, min(int(longitude), max_longitude))
    return _mesh(center, (radius, radius, radius), longitude)


def ellipsoid_mesh(center: Point, radii: Point, view: "CurveView3D", *,
                   longitude: int | None = None, max_longitude: int = 512) -> SurfaceMesh:
    """Generate a GGB-style analytic ellipsoid mesh (axis-aligned radii)."""
    rx, ry, rz = (float(v) for v in radii)
    if rx <= 0.0 or ry <= 0.0 or rz <= 0.0:
        raise ValueError("radii must be positive")
    if longitude is None:
        longitude = calc_sphere_longitudes(
            max(rx, ry, rz), _pixels_per_world(view, center), max_longitude=max_longitude
        )
    longitude = max(8, min(int(longitude), max_longitude))
    return _mesh(center, (rx, ry, rz), longitude)
