"""Parametric surface ``(u, v) -> (x, y, z)`` meshes and parameter bounds."""
from __future__ import annotations

import math

import pytest

from qmlmathplot3d import (
    CurveView3D,
    ParametricSurfaceBuilder,
    adaptive_parametric_surface,
    regular_parametric_surface,
)


def _torus(u: float, v: float):
    r = 2.0 + math.cos(v)
    return (r * math.cos(u), r * math.sin(u), math.sin(v))


def _sphere(u: float, v: float):
    cv = math.cos(v)
    return (math.cos(u) * cv, math.sin(u) * cv, math.sin(v))


def test_regular_parametric_surface_builds_a_closed_torus() -> None:
    mesh = regular_parametric_surface(
        _torus,
        u_range=(-math.pi, math.pi),
        v_range=(-math.pi, math.pi),
        resolution=12,
    )
    assert mesh.vertex_count == 13 * 13
    assert mesh.triangle_count == 12 * 12 * 2
    assert mesh.bounds_min == pytest.approx((-3.0, -3.0, -1.0), abs=1e-6)
    assert mesh.bounds_max == pytest.approx((3.0, 3.0, 1.0), abs=1e-6)
    for x, y, z in mesh.positions:
        rho = math.hypot(x, y)
        assert (rho - 2.0) ** 2 + z * z == pytest.approx(1.0, abs=1e-9)
    for nx, ny, nz in mesh.normals:
        assert math.sqrt(nx * nx + ny * ny + nz * nz) == pytest.approx(1.0, abs=1e-6)
    # u=0, v=0 is the outer equator point (3, 0, 0): its normal points along +x.
    equator = next(
        i for i, p in enumerate(mesh.positions)
        if max(abs(p[k] - (3.0, 0.0, 0.0)[k]) for k in range(3)) < 1e-9
    )
    assert mesh.normals[equator] == pytest.approx((1.0, 0.0, 0.0), abs=1e-6)


def test_parametric_surface_respects_parameter_ranges() -> None:
    view = CurveView3D(eye=(5.0, -7.0, 4.0), target=(0.0, 0.0, 0.0),
                       width=900, height=700)
    mesh = adaptive_parametric_surface(
        lambda u, v: (math.cos(u), math.sin(u), v),
        u_range=(0.0, 0.5 * math.pi), v_range=(0.0, 1.0),
        max_depth=4, min_depth=1, view=view, pixel_tolerance=2.0,
    )
    assert mesh.triangle_count > 0
    assert all(x >= -1e-9 and y >= -1e-9 and -1e-9 <= z <= 1.0 + 1e-9
               for x, y, z in mesh.positions)


def test_adaptive_parametric_surface_is_watertight_and_stays_on_the_surface() -> None:
    view = CurveView3D(eye=(5.0, -7.0, 4.0), target=(0.0, 0.0, 0.0),
                       width=900, height=700)
    mesh = adaptive_parametric_surface(
        _sphere,
        u_range=(-math.pi, math.pi),
        v_range=(-math.pi / 2.0, math.pi / 2.0),
        max_depth=5, min_depth=2, view=view, pixel_tolerance=2.0,
    )
    assert mesh.triangle_count > 0
    assert mesh.bounds_min[2] == pytest.approx(-1.0, abs=1e-6)
    assert mesh.bounds_max[2] == pytest.approx(1.0, abs=1e-6)
    for x, y, z in mesh.positions:
        assert x * x + y * y + z * z == pytest.approx(1.0, abs=1e-9)


def test_parametric_builder_can_be_stepped_and_finishes() -> None:
    builder = ParametricSurfaceBuilder(
        _torus,
        u_range=(-math.pi, math.pi),
        v_range=(-math.pi, math.pi),
        tolerance=0.002,
        max_depth=4, min_depth=1,
    )
    guard = 0
    while not builder.done:
        builder.step(max_splits=1)
        guard += 1
        assert guard < 2000
    mesh = builder.mesh()
    assert mesh.triangle_count > 0
    assert mesh.bounds_min == pytest.approx((-3.0, -3.0, -1.0), abs=1e-6)
    assert mesh.bounds_max == pytest.approx((3.0, 3.0, 1.0), abs=1e-6)


def test_parametric_surface_rejects_invalid_ranges() -> None:
    with pytest.raises(ValueError):
        regular_parametric_surface(_torus, u_range=(1.0, 1.0), v_range=(0.0, 1.0))
    with pytest.raises(ValueError):
        adaptive_parametric_surface(_torus, u_range=(0.0, 1.0), v_range=(0.0, 1.0),
                                    max_depth=2, min_depth=3)
    empty = regular_parametric_surface(
        lambda u, v: (u, v, math.nan), resolution=4,
    )
    assert empty.triangle_count == 0
