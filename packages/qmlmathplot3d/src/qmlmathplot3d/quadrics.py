# SPDX-FileCopyrightText: GeoGebra GmbH
# SPDX-FileCopyrightText: 2026 QMLMathPlot contributors
# SPDX-License-Identifier: GPL-3.0-only
# Portions derived from GeoGebra's PlotterSurface.java (calcSphereLongitudesNeeded) and
# DrawQuadric3D.java (EUPL-1.2); modified 2026-12-28. Retain the upstream copyright and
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

from .meshclip import clip_mesh
from .surface import Point, SurfaceMesh

if TYPE_CHECKING:
    from .curves import CurveView3D

__all__ = [
    "calc_sphere_longitudes",
    "sphere_mesh",
    "ellipsoid_mesh",
    "hyperboloid_mesh",
    "cone_mesh",
    "paraboloid_mesh",
    "cylinder_mesh",
    "parabolic_cylinder_mesh",
    "plane_mesh",
    "planes_mesh",
    "symmetric_eigen_3x3",
    "transform_mesh",
]


def _dot(a: Point, b: Point) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Point, b: Point) -> Point:
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _normalize(v: Point) -> Point:
    length = math.sqrt(_dot(v, v))
    if length <= 1e-15:
        return (0.0, 0.0, 1.0)
    return (v[0] / length, v[1] / length, v[2] / length)


def symmetric_eigen_3x3(
    matrix: tuple[tuple[float, float, float], tuple[float, float, float],
                  tuple[float, float, float]],
) -> tuple[tuple[float, float, float], tuple[Point, Point, Point]]:
    """Orthonormal eigenpairs of a real symmetric 3x3 matrix (Jacobi rotations).

    Returns ``(eigenvalues, (e0, e1, e2))`` with eigenvalues ordered by decreasing
    magnitude (a null direction comes last) and the eigenvectors as columns.  The basis
    is right-handed; callers build a rotated quadric from it.
    """
    a = [[float(matrix[i][j]) for j in range(3)] for i in range(3)]
    v = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    scale = max(1.0, max(abs(a[i][j]) for i in range(3) for j in range(3)))
    for _ in range(60):
        pairs = ((0, 1), (0, 2), (1, 2))
        p, q = max(pairs, key=lambda pq: abs(a[pq[0]][pq[1]]))
        if abs(a[p][q]) <= 1e-14 * scale:
            break
        app, aqq, apq = a[p][p], a[q][q], a[p][q]
        theta = 0.5 * math.atan2(2.0 * apq, aqq - app)
        c, s = math.cos(theta), math.sin(theta)
        a[p][p] = c * c * app - 2.0 * s * c * apq + s * s * aqq
        a[q][q] = s * s * app + 2.0 * s * c * apq + c * c * aqq
        a[p][q] = a[q][p] = 0.0
        for r in range(3):
            if r != p and r != q:
                arp, arq = a[r][p], a[r][q]
                a[r][p] = a[p][r] = c * arp - s * arq
                a[r][q] = a[q][r] = s * arp + c * arq
        for r in range(3):
            vrp, vrq = v[r][p], v[r][q]
            v[r][p] = c * vrp - s * vrq
            v[r][q] = s * vrp + c * vrq
    values = [a[i][i] for i in range(3)]
    cols = [(v[0][j], v[1][j], v[2][j]) for j in range(3)]
    order = sorted(range(3), key=lambda i: abs(values[i]), reverse=True)
    values = [values[i] for i in order]
    cols = [cols[i] for i in order]
    if _dot(cols[0], _cross(cols[1], cols[2])) < 0.0:
        cols[2] = (-cols[2][0], -cols[2][1], -cols[2][2])
    return (values[0], values[1], values[2]), (cols[0], cols[1], cols[2])


def transform_mesh(mesh: SurfaceMesh, rotation: tuple[Point, Point, Point],
                   translation: Point) -> SurfaceMesh:
    """Apply a rigid transform ``translation + rotation @ point`` to a mesh.

    ``rotation`` is a tuple of three orthonormal column vectors (local x, y, z in world
    coordinates).  Normals use the same linear map and are re-normalized.
    """
    if not mesh.positions:
        return mesh
    e0, e1, e2 = rotation
    tx, ty, tz = translation

    def point(p: Point) -> Point:
        x, y, z = p
        return (tx + e0[0] * x + e1[0] * y + e2[0] * z,
                ty + e0[1] * x + e1[1] * y + e2[1] * z,
                tz + e0[2] * x + e1[2] * y + e2[2] * z)

    positions: list[Point] = []
    normals: list[Point] = []
    for p, n in zip(mesh.positions, mesh.normals):
        positions.append(point(p))
        nx = e0[0] * n[0] + e1[0] * n[1] + e2[0] * n[2]
        ny = e0[1] * n[0] + e1[1] * n[1] + e2[1] * n[2]
        nz = e0[2] * n[0] + e1[2] * n[1] + e2[2] * n[2]
        normals.append(_normalize((nx, ny, nz)))
    xs = [p[0] for p in positions]
    ys = [p[1] for p in positions]
    zs = [p[2] for p in positions]
    return SurfaceMesh(tuple(positions), tuple(normals), tuple(mesh.indices),
                       (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)))


def plane_mesh(point: Point, normal: Point, view: "CurveView3D | None" = None, *,
                bounds_min: Point = (-1.0, -1.0, -1.0),
                bounds_max: Point = (1.0, 1.0, 1.0)) -> SurfaceMesh:
    """Clip one analytic plane to the visible clipping cube.

    The plane is ``normal · (p - point) = 0``.  A large in-plane quad is constructed and
    clipped with the same Sutherland-Hodgman pass as analytic quadrics; this keeps flat
    level sets (and degenerate quadrics such as ``x^2 - 1 = 0``) exact without Marching
    Cubes.
    """
    del view
    length = math.sqrt(_dot(normal, normal))
    if length <= 1e-15:
        raise ValueError("plane normal must be nonzero")
    n = (normal[0] / length, normal[1] / length, normal[2] / length)
    box_center = tuple(0.5 * (bounds_min[i] + bounds_max[i]) for i in range(3))
    distance = _dot((box_center[0] - point[0], box_center[1] - point[1],
                     box_center[2] - point[2]), n)
    center = (box_center[0] - distance * n[0],
              box_center[1] - distance * n[1],
              box_center[2] - distance * n[2])
    helper = (1.0, 0.0, 0.0) if abs(n[0]) < 0.9 else (0.0, 1.0, 0.0)
    u = _normalize(_cross(helper, n))
    v = _cross(n, u)
    ex = 0.5 * (bounds_max[0] - bounds_min[0])
    ey = 0.5 * (bounds_max[1] - bounds_min[1])
    ez = 0.5 * (bounds_max[2] - bounds_min[2])
    half = max(1.0, math.sqrt(ex * ex + ey * ey + ez * ez)) * 1.5
    positions = tuple(
        (center[0] + su * half * u[0] + sv * half * v[0],
         center[1] + su * half * u[1] + sv * half * v[1],
         center[2] + su * half * u[2] + sv * half * v[2])
        for su, sv in ((-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0))
    )
    mesh = SurfaceMesh(
        positions,
        (n, n, n, n),
        (0, 1, 2, 0, 2, 3),
        (min(p[0] for p in positions), min(p[1] for p in positions),
         min(p[2] for p in positions)),
        (max(p[0] for p in positions), max(p[1] for p in positions),
         max(p[2] for p in positions)),
    )
    return clip_mesh(mesh, bounds_min, bounds_max)


def planes_mesh(planes: tuple[tuple[Point, Point], ...],
                view: "CurveView3D | None" = None, *,
                bounds_min: Point = (-1.0, -1.0, -1.0),
                bounds_max: Point = (1.0, 1.0, 1.0)) -> SurfaceMesh:
    """Combine one or more analytic planes (double/intersecting degenerate quadrics)."""
    positions: list[Point] = []
    normals: list[Point] = []
    indices: list[int] = []
    for point, normal in planes:
        part = plane_mesh(point, normal, view, bounds_min=bounds_min, bounds_max=bounds_max)
        if not part.positions:
            continue
        base = len(positions)
        positions.extend(part.positions)
        normals.extend(part.normals)
        indices.extend(base + index for index in part.indices)
    if not positions:
        return SurfaceMesh((), (), (), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    xs = [p[0] for p in positions]
    ys = [p[1] for p in positions]
    zs = [p[2] for p in positions]
    return SurfaceMesh(tuple(positions), tuple(normals), tuple(indices),
                       (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)))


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


def _mesh(center: Point, radii: Point, longitude: int, *,
          theta_start: float = 0.0, theta_count: int | None = None,
          latitude_start: int = 0, latitude_end: int | None = None) -> SurfaceMesh:
    latitude = max(4, longitude // 4)
    if latitude_end is None:
        latitude_end = latitude
    latitude_start = max(0, min(latitude, int(latitude_start)))
    latitude_end = max(latitude_start, min(latitude, int(latitude_end)))
    if latitude_end <= latitude_start:
        return SurfaceMesh((), (), (), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    theta_count = longitude if theta_count is None else max(1, min(longitude, int(theta_count)))
    cx, cy, cz = center
    rx, ry, rz = radii
    positions: list[Point] = []
    normals: list[Point] = []
    rows = latitude_end - latitude_start + 1
    cols = theta_count + 1
    for r in range(rows):
        i = latitude_start + r
        phi = -0.5 * math.pi + math.pi * i / latitude
        cos_phi, sin_phi = math.cos(phi), math.sin(phi)
        for j in range(cols):
            theta = theta_start + 2.0 * math.pi * j / longitude
            cos_theta, sin_theta = math.cos(theta), math.sin(theta)
            x, y, z = cos_phi * cos_theta, cos_phi * sin_theta, sin_phi
            positions.append((cx + rx * x, cy + ry * y, cz + rz * z))
            nx, ny, nz = x / rx, y / ry, z / rz
            inv = 1.0 / max(1e-15, math.sqrt(nx * nx + ny * ny + nz * nz))
            normals.append((nx * inv, ny * inv, nz * inv))
    indices: list[int] = []
    for i in range(rows - 1):
        for j in range(theta_count):
            a = i * cols + j
            b = a + 1
            c = a + cols
            d = c + 1
            indices.extend((a, b, d, a, d, c))
    if not positions:
        return SurfaceMesh((), (), (), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    xs = [p[0] for p in positions]
    ys = [p[1] for p in positions]
    zs = [p[2] for p in positions]
    return SurfaceMesh(tuple(positions), tuple(normals), tuple(indices),
                       (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)))


def _clamp_unit(v: float) -> float:
    return max(-1.0, min(1.0, v))


def _sphere_visibility_window(
    center: Point, radius: float, longitude: int,
    bounds_min: Point, bounds_max: Point,
) -> tuple[float, int, int, int] | None:
    """GGB DrawQuadric3D.checkSphereVisible + PlotterSurface latitude/longitude windows.

    The clipping cube lies inside the sphere of radius half its diagonal around its center.
    When the quadric center is outside that sphere, only a longitude arc around the
    direction to the view center can be visible; latitude rows outside the cube's z range
    cannot be visible either.  Returning ``None`` is GGB's TOTALLY_OUTSIDE case (which
    also covers a cube entirely inside the sphere: the surface lies outside the cube).
    """
    bx = 0.5 * (bounds_min[0] + bounds_max[0])
    by = 0.5 * (bounds_min[1] + bounds_max[1])
    bz = 0.5 * (bounds_min[2] + bounds_max[2])
    ex = 0.5 * (bounds_max[0] - bounds_min[0])
    ey = 0.5 * (bounds_max[1] - bounds_min[1])
    ez = 0.5 * (bounds_max[2] - bounds_min[2])
    frustum_radius = math.sqrt(ex * ex + ey * ey + ez * ez)
    dx, dy, dz = bx - center[0], by - center[1], bz - center[2]
    distance = math.sqrt(dx * dx + dy * dy + dz * dz)
    if distance > radius + frustum_radius:
        return None
    if distance + frustum_radius < radius:
        return None

    # Latitude rows: the z slice of the sphere that can meet the clipping cube.
    z_min = max(center[2] - radius, bounds_min[2])
    z_max = min(center[2] + radius, bounds_max[2])
    if z_min > z_max:
        return None
    phi_min = math.asin(_clamp_unit((z_min - center[2]) / radius))
    phi_max = math.asin(_clamp_unit((z_max - center[2]) / radius))
    latitude = max(4, longitude // 4)
    lat_start = int(math.floor((phi_min + 0.5 * math.pi) / math.pi * latitude)) - 2
    lat_end = int(math.ceil((phi_max + 0.5 * math.pi) / math.pi * latitude)) + 2
    lat_start = max(0, min(latitude, lat_start))
    lat_end = max(lat_start, min(latitude, lat_end))
    if lat_end <= lat_start:
        if lat_start >= latitude:
            lat_start = max(0, latitude - 1)
            lat_end = latitude
        else:
            lat_end = min(latitude, lat_start + 1)

    # Longitude arc: GGB doubles the column width until it covers the visible cone.
    horizontal = math.hypot(dx, dy)
    theta_start = 0.0
    theta_count = longitude
    if horizontal > frustum_radius + 1e-12:
        alpha = math.asin(min(1.0, frustum_radius / horizontal))
        beta = math.atan2(dy, dx)
        longitude_alpha = 8
        while longitude_alpha * math.pi < alpha * longitude and longitude_alpha < longitude:
            longitude_alpha *= 2
        longitude_alpha = min(longitude, longitude_alpha)
        if longitude_alpha < longitude:
            theta_start = beta - longitude_alpha * math.pi / longitude
            theta_count = longitude_alpha
    return theta_start, theta_count, lat_start, lat_end


def sphere_mesh(center: Point, radius: float, view: "CurveView3D", *,
                longitude: int | None = None, max_longitude: int = 512,
                bounds_min: Point | None = None,
                bounds_max: Point | None = None) -> SurfaceMesh:
    """Generate a GGB-style analytic sphere mesh.

    Passing the clipping-cube bounds enables GGB's partial-visibility sphere path: a sphere
    whose center lies outside the clipping cube's bounding sphere emits only the visible
    longitude arc and latitude rows (and emits nothing when the sphere surface misses the
    cube entirely).
    """
    radius = float(radius)
    if radius <= 0.0:
        raise ValueError("radius must be positive")
    if longitude is None:
        longitude = calc_sphere_longitudes(
            radius, _pixels_per_world(view, center), max_longitude=max_longitude
        )
    longitude = max(8, min(int(longitude), max_longitude))
    radii = (radius, radius, radius)
    if bounds_min is not None and bounds_max is not None:
        window = _sphere_visibility_window(center, radius, longitude,
                                           bounds_min, bounds_max)
        if window is None:
            return SurfaceMesh((), (), (), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        theta_start, theta_count, lat_start, lat_end = window
        return _mesh(center, radii, longitude, theta_start=theta_start,
                     theta_count=theta_count, latitude_start=lat_start,
                     latitude_end=lat_end)
    return _mesh(center, radii, longitude)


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


def _basis(axis: int) -> tuple[int, int, int]:
    """Canonical (u, v, w) math-axis indices for distinguished axis w."""
    if axis == 0:
        return 1, 2, 0
    if axis == 1:
        return 2, 0, 1
    return 0, 1, 2


def _math_point(center: Point, basis: tuple[int, int, int],
                u: float, v: float, w: float) -> Point:
    coords = [0.0, 0.0, 0.0]
    coords[basis[0]] = center[basis[0]] + u
    coords[basis[1]] = center[basis[1]] + v
    coords[basis[2]] = center[basis[2]] + w
    return (coords[0], coords[1], coords[2])


def _math_normal(basis: tuple[int, int, int],
                 gu: float, gv: float, gw: float) -> Point:
    coords = [0.0, 0.0, 0.0]
    coords[basis[0]] = gu
    coords[basis[1]] = gv
    coords[basis[2]] = gw
    length = math.sqrt(sum(c * c for c in coords))
    if length <= 1e-12:
        return (0.0, 0.0, 1.0)
    return (coords[0] / length, coords[1] / length, coords[2] / length)


def _surface_from_grid(positions: list[Point], normals: list[Point],
                       indices: list[int]) -> SurfaceMesh:
    if not positions:
        return SurfaceMesh((), (), (), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    smin = (min(p[0] for p in positions), min(p[1] for p in positions),
            min(p[2] for p in positions))
    smax = (max(p[0] for p in positions), max(p[1] for p in positions),
            max(p[2] for p in positions))
    return SurfaceMesh(tuple(positions), tuple(normals), tuple(indices), smin, smax)


def _grid(rows: int, cols: int, fn, *, close_cols: bool = False):
    positions: list[Point] = []
    normals: list[Point] = []
    for i in range(rows):
        for j in range(cols):
            p, n = fn(i, j)
            positions.append(p)
            normals.append(n)
    indices: list[int] = []
    for i in range(rows - 1):
        for j in range(cols - 1):
            a = i * cols + j
            b = a + 1
            c = a + cols
            d = c + 1
            indices.extend((a, b, d, a, d, c))
    if close_cols:
        for i in range(rows - 1):
            a = i * cols + (cols - 1)
            c = a + cols
            b = i * cols
            d = b + cols
            indices.extend((a, b, d, a, d, c))
    return _surface_from_grid(positions, normals, indices)


def _local_bounds(bounds_min: Point, bounds_max: Point, center: Point,
                  idx: int) -> tuple[float, float]:
    return bounds_min[idx] - center[idx], bounds_max[idx] - center[idx]


def _longitude_for(radius: float, view: "CurveView3D", center: Point,
                   max_longitude: int = 512) -> int:
    return calc_sphere_longitudes(max(radius, 1e-9), _pixels_per_world(view, center),
                                  max_longitude=max_longitude)


def hyperboloid_mesh(center: Point, radii: Point, view: "CurveView3D", *,
                     axis: int = 2, sheets: int = 1,
                     bounds_min: Point = (-1.0, -1.0, -1.0),
                     bounds_max: Point = (1.0, 1.0, 1.0),
                     longitude: int | None = None,
                     max_longitude: int = 512) -> SurfaceMesh:
    """Analytic one-/two-sheet hyperboloid around ``axis`` (GGB quadric path)."""
    a, b, c = (float(v) for v in radii)
    if a <= 0.0 or b <= 0.0 or c <= 0.0:
        raise ValueError("radii must be positive")
    if sheets not in (1, 2):
        raise ValueError("sheets must be 1 or 2")
    basis = _basis(axis)
    cx = (float(center[0]), float(center[1]), float(center[2]))
    w_min, w_max = _local_bounds(bounds_min, bounds_max, cx, basis[2])
    w_max_abs = max(abs(w_min), abs(w_max), 1e-9)
    if sheets == 1:
        s_max = max(0.25, math.asinh(w_max_abs / c))
        radial = max(a, b) * math.cosh(s_max)
        long = longitude or _longitude_for(radial, view, cx, max_longitude)
        long = max(8, min(int(long), max_longitude))
        rows = max(8, min(128, long // 2 + 1))
        cols = long + 1

        def fn(i: int, j: int):
            s = -s_max + 2.0 * s_max * i / (rows - 1)
            th = 2.0 * math.pi * j / long
            u, v, w = a * math.cosh(s) * math.cos(th), b * math.cosh(s) * math.sin(th), c * math.sinh(s)
            grad = (2.0 * u / (a * a), 2.0 * v / (b * b), -2.0 * w / (c * c))
            return _math_point(cx, basis, u, v, w), _math_normal(basis, *grad)
    else:
        s_max = max(0.0, math.acosh(max(1.0, w_max_abs / c))) if w_max_abs >= c else 0.5
        s_max = max(1.0, s_max)
        radial = max(a, b) * math.sinh(s_max)
        long = longitude or _longitude_for(max(radial, c), view, cx, max_longitude)
        long = max(8, min(int(long), max_longitude))
        rows_per_sheet = max(8, min(64, long // 2 + 1))
        cols = long + 1

        def fn(i: int, j: int):
            sheet = 0 if i < rows_per_sheet else 1
            local_i = i if sheet == 0 else i - rows_per_sheet
            s = s_max * local_i / (rows_per_sheet - 1)
            th = 2.0 * math.pi * j / long
            u, v = a * math.sinh(s) * math.cos(th), b * math.sinh(s) * math.sin(th)
            w = (1.0 if sheet == 0 else -1.0) * c * math.cosh(s)
            grad = (2.0 * u / (a * a), 2.0 * v / (b * b), -2.0 * w / (c * c))
            return _math_point(cx, basis, u, v, w), _math_normal(basis, *grad)
        # replace the two disjoint sheets with separate grid indices
        positions0: list[Point] = []
        normals0: list[Point] = []
        indices0: list[int] = []
        for sheet in (0, 1):
            base = len(positions0)
            for ii in range(rows_per_sheet):
                s = s_max * ii / (rows_per_sheet - 1)
                for j in range(cols):
                    th = 2.0 * math.pi * j / long
                    u, v = a * math.sinh(s) * math.cos(th), b * math.sinh(s) * math.sin(th)
                    w = (1.0 if sheet == 0 else -1.0) * c * math.cosh(s)
                    grad = (2.0 * u / (a * a), 2.0 * v / (b * b), -2.0 * w / (c * c))
                    positions0.append(_math_point(cx, basis, u, v, w))
                    normals0.append(_math_normal(basis, *grad))
            for i in range(rows_per_sheet - 1):
                for j in range(long):
                    p0 = base + i * cols + j
                    p1 = p0 + 1
                    p2 = p0 + cols
                    p3 = p2 + 1
                    indices0.extend((p0, p1, p3, p0, p3, p2))
        return _surface_from_grid(positions0, normals0, indices0)
    return _grid(rows, cols, fn)


def cone_mesh(center: Point, radii: Point, view: "CurveView3D", *,
              axis: int = 2,
              bounds_min: Point = (-1.0, -1.0, -1.0),
              bounds_max: Point = (1.0, 1.0, 1.0),
              longitude: int | None = None,
              max_longitude: int = 512) -> SurfaceMesh:
    a, b, c = (float(v) for v in radii)
    if a <= 0.0 or b <= 0.0 or c <= 0.0:
        raise ValueError("radii must be positive")
    basis = _basis(axis)
    cx = (float(center[0]), float(center[1]), float(center[2]))
    w_min, w_max = _local_bounds(bounds_min, bounds_max, cx, basis[2])
    s_max = max(0.25, max(abs(w_min), abs(w_max)) / c)
    long = longitude or _longitude_for(max(a, b) * s_max, view, cx, max_longitude)
    long = max(8, min(int(long), max_longitude))
    rows = max(8, min(128, long // 2 + 1))
    cols = long + 1

    def fn(i: int, j: int):
        s = -s_max + 2.0 * s_max * i / (rows - 1)
        th = 2.0 * math.pi * j / long
        u, v, w = a * s * math.cos(th), b * s * math.sin(th), c * s
        grad = (2.0 * u / (a * a), 2.0 * v / (b * b), -2.0 * w / (c * c))
        return _math_point(cx, basis, u, v, w), _math_normal(basis, *grad)
    return _grid(rows, cols, fn)


def paraboloid_mesh(center: Point, radii: tuple[float, float], view: "CurveView3D", *,
                    axis: int = 2, coeff_u: float = 1.0, coeff_v: float = 1.0,
                    bounds_min: Point = (-1.0, -1.0, -1.0),
                    bounds_max: Point = (1.0, 1.0, 1.0),
                    longitude: int | None = None,
                    max_longitude: int = 256) -> SurfaceMesh:
    """Canonical w = coeff_u*u^2/a^2 + coeff_v*v^2/b^2 (elliptic or hyperbolic)."""
    a, b = (float(v) for v in radii)
    if a <= 0.0 or b <= 0.0:
        raise ValueError("radii must be positive")
    basis = _basis(axis)
    cx = (float(center[0]), float(center[1]), float(center[2]))
    u0, u1 = _local_bounds(bounds_min, bounds_max, cx, basis[0])
    v0, v1 = _local_bounds(bounds_min, bounds_max, cx, basis[1])
    if u1 <= u0 or v1 <= v0:
        raise ValueError("invalid bounds")
    long = longitude or _longitude_for(max(abs(u0), abs(u1), abs(v0), abs(v1)),
                                       view, cx, max_longitude)
    long = max(8, min(int(long), max_longitude))
    nu = max(8, min(96, long // 2 + 1))
    nv = max(8, min(96, long // 2 + 1))

    def fn(i: int, j: int):
        u = u0 + (u1 - u0) * i / (nu - 1)
        v = v0 + (v1 - v0) * j / (nv - 1)
        w = coeff_u * (u * u) / (a * a) + coeff_v * (v * v) / (b * b)
        grad = (2.0 * coeff_u * u / (a * a), 2.0 * coeff_v * v / (b * b), -1.0)
        return _math_point(cx, basis, u, v, w), _math_normal(basis, *grad)
    return _grid(nu, nv, fn)


def cylinder_mesh(center: Point, radii: Point, view: "CurveView3D", *,
                  axis: int = 2, hyperbolic: bool = False, sign: float = 1.0,
                  bounds_min: Point = (-1.0, -1.0, -1.0),
                  bounds_max: Point = (1.0, 1.0, 1.0),
                  longitude: int | None = None,
                  max_longitude: int = 512) -> SurfaceMesh:
    a, b, c = (float(v) for v in radii)
    if a <= 0.0 or b <= 0.0 or c <= 0.0:
        raise ValueError("radii must be positive")
    basis = _basis(axis)
    cx = (float(center[0]), float(center[1]), float(center[2]))
    w0, w1 = _local_bounds(bounds_min, bounds_max, cx, basis[2])
    if w1 <= w0:
        raise ValueError("invalid bounds")
    if not hyperbolic:
        long = longitude or _longitude_for(max(a, b), view, cx, max_longitude)
        long = max(8, min(int(long), max_longitude))
        rows = 3
        cols = long + 1

        def fn(i: int, j: int):
            th = 2.0 * math.pi * j / long
            u, v = a * math.cos(th), b * math.sin(th)
            w = w0 + (w1 - w0) * i / (rows - 1)
            grad = (u / (a * a), v / (b * b), 0.0)
            return _math_point(cx, basis, u, v, w), _math_normal(basis, *grad)
        return _grid(rows, cols, fn)
    u0, u1 = _local_bounds(bounds_min, bounds_max, cx, basis[0])
    v0, v1 = _local_bounds(bounds_min, bounds_max, cx, basis[1])
    s_max = max(0.25, math.acosh(max(1.0, max(abs(u0), abs(u1)) / a)),
                math.asinh(max(abs(v0), abs(v1)) / b))
    long = longitude or _longitude_for(max(a, b) * math.cosh(s_max), view, cx, max_longitude)
    long = max(8, min(int(long), max_longitude))
    rows = max(8, min(96, long // 2 + 1))
    cols = long + 1
    # Rebuild cleanly: two branches, rows s, 2 w levels.
    # Each branch is a ruled surface parameterised by (s, w).
    positions = []
    normals = []
    indices = []
    for sigma in (1.0, -1.0):
        base = len(positions)
        for i in range(rows):
            s = -s_max + 2.0 * s_max * i / (rows - 1)
            for w in (w0, w1):
                if sign >= 0:
                    u = sigma * a * math.cosh(s)
                    v = b * math.sinh(s)
                else:
                    u = a * math.sinh(s)
                    v = sigma * b * math.cosh(s)
                grad = (sign * 2.0 * u / (a * a), -sign * 2.0 * v / (b * b), 0.0)
                positions.append(_math_point(cx, basis, u, v, w))
                normals.append(_math_normal(basis, *grad))
        for i in range(rows - 1):
            a00 = base + i * 2
            a01 = a00 + 1
            b00 = a00 + 2
            b01 = b00 + 1
            indices.extend((a00, a01, b01, a00, b01, b00))
    return _surface_from_grid(positions, normals, indices)


def parabolic_cylinder_mesh(center: Point, radii: tuple[float, float], view: "CurveView3D", *,
                            axis: int = 2, coeff_u: float = 1.0,
                            bounds_min: Point = (-1.0, -1.0, -1.0),
                            bounds_max: Point = (1.0, 1.0, 1.0),
                            longitude: int | None = None,
                            max_longitude: int = 256) -> SurfaceMesh:
    """Canonical w = coeff_u*u^2/a^2, extruded along v (free axis)."""
    a, b = (float(v) for v in radii)
    if a <= 0.0 or b <= 0.0:
        raise ValueError("radii must be positive")
    basis = _basis(axis)
    cx = (float(center[0]), float(center[1]), float(center[2]))
    u0, u1 = _local_bounds(bounds_min, bounds_max, cx, basis[0])
    v0, v1 = _local_bounds(bounds_min, bounds_max, cx, basis[1])
    long = longitude or _longitude_for(max(abs(u0), abs(u1), abs(v0), abs(v1)),
                                       view, cx, max_longitude)
    long = max(8, min(int(long), max_longitude))
    nu = max(8, min(96, long // 2 + 1))

    def fn(i: int, j: int):
        u = u0 + (u1 - u0) * i / (nu - 1)
        v = v0 + (v1 - v0) * j
        w = coeff_u * u * u / (a * a)
        grad = (2.0 * coeff_u * u / (a * a), 0.0, -1.0)
        return _math_point(cx, basis, u, v, w), _math_normal(basis, *grad)
    return _grid(nu, 2, fn)
