"""GeoGebra-style marching cubes for implicit surfaces F(x,y,z)=0."""
from __future__ import annotations

import pytest

from qmlmathplot3d import implicit_resolution, implicit_surface


def _sphere(x: float, y: float, z: float) -> float:
    return x * x + y * y + z * z - 1.0


def test_sphere_triangulates_on_the_unit_sphere() -> None:
    mesh = implicit_surface(
        _sphere,
        bounds=((-1.5, -1.5, -1.5), (1.5, 1.5, 1.5)),
        resolution=24,
    )
    assert mesh.vertex_count > 1000
    assert mesh.triangle_count > 2000
    # Every vertex is an edge interpolation of the implicit function.
    assert max(abs(_sphere(*p)) for p in mesh.positions) < 0.02
    assert all(abs(c + 1.0) < 0.02 for c in mesh.bounds_min)
    assert all(abs(c - 1.0) < 0.02 for c in mesh.bounds_max)
    # Triangle winding follows the outward gradient; normals point radially out.
    assert all(
        nx * x + ny * y + nz * z > 0.9
        for (x, y, z), (nx, ny, nz) in zip(mesh.positions, mesh.normals)
    )


def test_plane_is_cut_at_zero() -> None:
    mesh = implicit_surface(
        lambda x, y, z: z,
        bounds=((-1.0, -1.0, -1.0), (1.0, 1.0, 1.0)),
        resolution=(4, 4, 4),
    )
    assert mesh.vertex_count > 0
    assert all(abs(p[2]) < 1e-9 for p in mesh.positions)
    assert mesh.triangle_count > 0


def test_implicit_rejects_invalid_bounds_and_resolution() -> None:
    with pytest.raises(ValueError, match="bounds"):
        implicit_surface(_sphere, bounds=((1, 0, 0), (1, 1, 1)))
    with pytest.raises(ValueError, match="resolution"):
        implicit_surface(_sphere, resolution=0)
    with pytest.raises(ValueError, match="resolution"):
        implicit_surface(_sphere, resolution=129)


def test_no_surface_returns_empty_mesh() -> None:
    mesh = implicit_surface(
        lambda x, y, z: 1.0,
        bounds=((-1, -1, -1), (1, 1, 1)),
        resolution=4,
    )
    assert mesh.vertex_count == 0
    assert mesh.triangle_count == 0
    assert mesh.bounds_min == (-1.0, -1.0, -1.0)
    assert mesh.bounds_max == (1.0, 1.0, 1.0)


def test_implicit_resolution_follows_ggb_screen_pixel_budget() -> None:
    extents = (2.0, 2.0, 2.0)
    small = implicit_resolution(extents, distance=8.33, fov_deg=45.0, height=200)
    large = implicit_resolution(extents, distance=8.33, fov_deg=45.0, height=800)
    assert all(cell >= 1 for cell in small)
    assert all(big >= little for little, big in zip(small, large))
    assert max(large) <= 25
    capped = implicit_resolution(extents, distance=8.33, fov_deg=45.0, height=800, max_cells=3)
    assert all(cell <= 3 for cell in capped)
    with pytest.raises(ValueError, match="extents"):
        implicit_resolution((0, 1, 1), distance=8.33, fov_deg=45.0, height=800)
