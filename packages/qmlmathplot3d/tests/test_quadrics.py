from __future__ import annotations

import math

import pytest
from qmlmathplot3d import (
    CurveView3D,
    calc_sphere_longitudes,
    circle_operations,
    clip_operations,
    ellipsoid_mesh,
    plane_mesh,
    planes_mesh,
    sphere_mesh,
)


def _view(distance: float = 9.0, width: int = 900, height: int = 700) -> CurveView3D:
    return CurveView3D(eye=(distance * 0.5, -distance, distance * 0.4),
                       target=(0.0, 0.0, 0.0), width=width, height=height)


def test_sphere_longitudes_follow_ggb_formula() -> None:
    assert calc_sphere_longitudes(1.0, 94.0) == 64
    zoomed = calc_sphere_longitudes(1.0, 400.0)
    assert zoomed > 64
    assert zoomed == 128 or zoomed == 256
    with pytest.raises(ValueError):
        calc_sphere_longitudes(0.0, 100.0)


def test_sphere_and_ellipsoid_meshes_are_outward_and_resize_with_zoom() -> None:
    near = sphere_mesh((0.0, 0.0, 0.0), 1.0, _view(distance=2.5))
    far = sphere_mesh((0.0, 0.0, 0.0), 1.0, _view(distance=15.0))
    assert near.vertex_count > far.vertex_count
    assert near.triangle_count > far.triangle_count
    for mesh in (near, far):
        for i in range(0, len(mesh.indices), 3):
            a, b, c = (mesh.positions[k] for k in mesh.indices[i:i + 3])
            u = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
            v = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
            n = mesh.normals[mesh.indices[i]]
            cross = (u[1] * v[2] - u[2] * v[1],
                     u[2] * v[0] - u[0] * v[2],
                     u[0] * v[1] - u[1] * v[0])
            dot = cross[0] * n[0] + cross[1] * n[1] + cross[2] * n[2]
            assert dot >= -1e-9
    ell = ellipsoid_mesh((0.0, 0.0, 0.0), (2.0, 2.0, 1.0), _view())
    assert ell.bounds_min == (-2.0, -2.0, -1.0)
    assert ell.bounds_max == (2.0, 2.0, 1.0)


def test_circle_is_clipped_to_the_visible_box() -> None:
    view = _view()
    ops = circle_operations((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 2.0, view)
    clipped = clip_operations(ops, (-1.5, -1.5, -1.5), (1.5, 1.5, 1.5))
    points = [p for op in clipped if op[0] in ("MOVE_TO", "LINE_TO")
              for p in (op[1:],)]
    assert points
    assert all(abs(v) <= 1.5 + 1e-9 for p in points for v in p)
    # The circle (radius 2) is entirely outside the ±1 box, so nothing is drawn.
    assert clip_operations(ops, (-1.0, -1.0, -1.0), (1.0, 1.0, 1.0)) == []


def test_axis_aligned_quadric_meshes_are_finite_and_cover_the_visible_box() -> None:
    from qmlmathplot3d import (
        cone_mesh,
        cylinder_mesh,
        hyperboloid_mesh,
        parabolic_cylinder_mesh,
        paraboloid_mesh,
    )

    view = _view()
    bounds_min, bounds_max = (-2.0, -2.0, -2.0), (2.0, 2.0, 2.0)
    cases = [
        hyperboloid_mesh((0, 0, 0), (1, 1, 1), view, axis=2, sheets=1,
                         bounds_min=bounds_min, bounds_max=bounds_max),
        hyperboloid_mesh((0, 0, 0), (1, 1, 1), view, axis=0, sheets=2,
                         bounds_min=bounds_min, bounds_max=bounds_max),
        cone_mesh((0, 0, 0), (1, 1, 1), view, axis=2,
                  bounds_min=bounds_min, bounds_max=bounds_max),
        paraboloid_mesh((0, 0, 0), (1, 1), view, axis=2, coeff_u=1, coeff_v=1,
                        bounds_min=bounds_min, bounds_max=bounds_max),
        paraboloid_mesh((0, 0, 0), (1, 1), view, axis=2, coeff_u=1, coeff_v=-1,
                        bounds_min=bounds_min, bounds_max=bounds_max),
        cylinder_mesh((0, 0, 0), (1, 1, 1), view, axis=2,
                      bounds_min=bounds_min, bounds_max=bounds_max),
        cylinder_mesh((0, 0, 0), (1, 1, 1), view, axis=2, hyperbolic=True,
                      bounds_min=bounds_min, bounds_max=bounds_max),
        parabolic_cylinder_mesh((0, 0, 0), (1, 1), view, axis=2, coeff_u=1,
                                bounds_min=bounds_min, bounds_max=bounds_max),
    ]
    for mesh in cases:
        assert mesh.vertex_count > 0
        assert mesh.triangle_count > 0
        assert all(math.isfinite(v) for p in mesh.positions for v in p)
        assert all(math.isfinite(v) for n in mesh.normals for v in n)


def test_eigen_decomposition_and_rigid_mesh_transform() -> None:
    from qmlmathplot3d import SurfaceMesh, symmetric_eigen_3x3, transform_mesh

    matrix = ((2.0, 1.0, 0.0), (1.0, 2.0, 1.0), (0.0, 1.0, 2.0))
    values, basis = symmetric_eigen_3x3(matrix)
    # Orthonormal, right-handed eigenvectors, A e_i = lambda_i e_i.
    for i, e in enumerate(basis):
        assert sum(c * c for c in e) == pytest.approx(1.0)
        for j in range(i):
            assert sum(e[k] * basis[j][k] for k in range(3)) == pytest.approx(0.0, abs=1e-10)
        product = [sum(matrix[r][c] * e[c] for c in range(3)) for r in range(3)]
        assert product == pytest.approx([values[i] * e[r] for r in range(3)], abs=1e-9)
    assert sum(basis[0][k] * (basis[1][(k + 1) % 3] * basis[2][(k + 2) % 3]
                              - basis[1][(k + 2) % 3] * basis[2][(k + 1) % 3])
               for k in range(3)) == pytest.approx(1.0)

    rotation = ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))
    mesh = SurfaceMesh(((1.0, 0.0, 0.0),), ((0.0, 1.0, 0.0),), (), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    moved = transform_mesh(mesh, rotation, (2.0, 3.0, 4.0))
    # column basis e0=(0,1,0), e1=(0,0,1), e2=(1,0,0): (1,0,0) -> (2,4,4)
    assert moved.positions[0] == pytest.approx((2.0, 4.0, 4.0))
    assert moved.normals[0] == pytest.approx((0.0, 0.0, 1.0))


def test_plane_and_degenerate_plane_meshes_clip_to_the_cube() -> None:
    view = _view()
    bounds_min, bounds_max = (-1.0, -1.0, -1.0), (1.0, 1.0, 1.0)
    plane = plane_mesh((0.0, 0.0, 0.0), (1.0, 1.0, 1.0), view,
                       bounds_min=bounds_min, bounds_max=bounds_max)
    assert plane.triangle_count > 0
    assert all(-1.0 - 1e-9 <= c <= 1.0 + 1e-9
               for p in plane.positions for c in p)
    assert max(abs(sum(p)) for p in plane.positions) == pytest.approx(0.0, abs=1e-9)
    for n in plane.normals:
        assert n == pytest.approx((1.0 / math.sqrt(3.0),) * 3, abs=1e-9)

    paired = planes_mesh((((1.0, 0.0, 0.0), (1.0, 0.0, 0.0)),
                          ((-1.0, 0.0, 0.0), (1.0, 0.0, 0.0))),
                         view, bounds_min=bounds_min, bounds_max=bounds_max)
    assert paired.triangle_count > 0
    assert {round(p[0], 6) for p in paired.positions} == {-1.0, 1.0}

    outside = plane_mesh((5.0, 0.0, 0.0), (1.0, 0.0, 0.0), view,
                         bounds_min=bounds_min, bounds_max=bounds_max)
    assert outside.triangle_count == 0


def test_clip_mesh_trims_analytic_quadrics_to_the_clipping_cube() -> None:
    from qmlmathplot3d import clip_mesh

    view = _view()
    mesh = ellipsoid_mesh((0.0, 0.0, 0.0), (1.5, 1.5, 1.5), view)
    clipped = clip_mesh(mesh, (-1.0, -1.0, -1.0), (1.0, 1.0, 1.0))
    assert clipped.triangle_count > 0
    assert clipped.bounds_min == pytest.approx((-1.0, -1.0, -1.0), abs=1e-6)
    assert clipped.bounds_max == pytest.approx((1.0, 1.0, 1.0), abs=1e-6)
    empty = clip_mesh(mesh, (5.0, 5.0, 5.0), (6.0, 6.0, 6.0))
    assert empty.triangle_count == 0
    # A mesh already inside the box is returned unchanged.
    small = ellipsoid_mesh((0.0, 0.0, 0.0), (0.5, 0.5, 0.5), view)
    assert clip_mesh(small, (-1.0, -1.0, -1.0), (1.0, 1.0, 1.0)) is small


def test_sphere_partial_visibility_emits_only_the_visible_cap() -> None:
    from qmlmathplot3d import clip_mesh

    view = _view()
    lo, hi = (-1.0, -1.0, -1.0), (1.0, 1.0, 1.0)
    full = sphere_mesh((9.0, 0.0, 0.0), 10.0, view, longitude=128)
    partial = sphere_mesh((9.0, 0.0, 0.0), 10.0, view, longitude=128,
                          bounds_min=lo, bounds_max=hi)
    assert partial.vertex_count > 0
    assert partial.vertex_count < full.vertex_count // 4
    clipped = clip_mesh(partial, lo, hi)
    assert clipped.triangle_count > 0
    assert all(-1.0 - 1e-9 <= v <= 1.0 + 1e-9
               for p in clipped.positions for v in p)


def test_sphere_visibility_rejects_outside_and_enclosing_boxes() -> None:
    view = _view()
    lo, hi = (-1.0, -1.0, -1.0), (1.0, 1.0, 1.0)
    outside = sphere_mesh((100.0, 0.0, 0.0), 1.0, view,
                          bounds_min=lo, bounds_max=hi)
    assert outside.vertex_count == 0
    # A cube wholly inside a large sphere cannot meet the sphere surface.
    enclosing = sphere_mesh((0.0, 0.0, 0.0), 10.0, view,
                            bounds_min=lo, bounds_max=hi)
    assert enclosing.vertex_count == 0
    # A sphere wholly inside the clipping cube keeps the full mesh.
    full = sphere_mesh((0.0, 0.0, 0.0), 0.5, view, longitude=64)
    inside = sphere_mesh((0.0, 0.0, 0.0), 0.5, view, longitude=64,
                         bounds_min=(-2.0, -2.0, -2.0), bounds_max=(2.0, 2.0, 2.0))
    assert inside.vertex_count == full.vertex_count
    assert inside.triangle_count == full.triangle_count


def test_wireframe_mesh_keeps_quad_rows_without_triangle_diagonals() -> None:
    from qmlmathplot3d import wireframe_mesh

    view = _view()
    mesh = ellipsoid_mesh((0.0, 0.0, 0.0), (1.5, 1.0, 1.5), view, longitude=16)
    wire = wireframe_mesh(mesh)
    assert wire.line_count > 0
    assert len(wire.indices) % 2 == 0
    assert wire.line_count < mesh.triangle_count * 3 // 2
    # No line pair repeats (shared quad edges are emitted once).
    pairs = [tuple(sorted(wire.indices[i:i + 2]))
             for i in range(0, len(wire.indices), 2)]
    assert len(pairs) == len(set(pairs))
    # Every emitted line is a quad boundary edge, not the diagonal shared by its two
    # triangles: recover the quad blocks and compare against their four outer edges.
    outer = set()
    for i in range(0, len(mesh.indices), 6):
        t1 = mesh.indices[i:i + 3]
        t2 = mesh.indices[i + 3:i + 6]
        shared = {v for v in t1 if v in t2}
        for tri in (t1, t2):
            for k in range(3):
                a, b = tri[k], tri[(k + 1) % 3]
                if a in shared and b in shared:
                    continue
                outer.add((a, b) if a < b else (b, a))
    assert set(pairs) == outer
    assert wire.bounds_min == mesh.bounds_min
    assert wire.bounds_max == mesh.bounds_max


def test_wireframe_normal_offset_has_two_sided_copies() -> None:
    from qmlmathplot3d import wireframe_mesh

    view = _view()
    mesh = ellipsoid_mesh((0.0, 0.0, 0.0), (1.0, 1.0, 1.0), view, longitude=8)
    base = wireframe_mesh(mesh)
    offset = wireframe_mesh(mesh, offset=0.05, both_sides=True)
    assert offset.line_count == base.line_count * 2
    assert offset.vertex_count == base.vertex_count * 2
    assert offset.bounds_min[0] < -1.04 and offset.bounds_max[0] > 1.04
    # The first copy is pushed outward along the normal; the second is mirrored inward.
    assert offset.positions[0] != base.positions[0]
    assert offset.line_count > 0
