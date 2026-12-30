"""Pure-geometry tests for the adaptive surface tessellator."""
from __future__ import annotations

import math

import pytest
from qmlmathplot3d import (
    AdaptiveSurfaceBuilder,
    CurveView3D,
    SurfaceMesh,
    adaptive_surface,
    regular_surface,
)


def _plane(x: float, y: float) -> float:
    return 0.0


def _bump(x: float, y: float) -> float:
    return math.sin(x) * math.cos(y)


def _edge_counts(mesh: SurfaceMesh) -> dict[tuple[int, int], int]:
    counts: dict[tuple[int, int], int] = {}
    for i in range(0, len(mesh.indices), 3):
        a, b, c = mesh.indices[i], mesh.indices[i + 1], mesh.indices[i + 2]
        for u, v in ((a, b), (b, c), (c, a)):
            key = (u, v) if u < v else (v, u)
            counts[key] = counts.get(key, 0) + 1
    return counts


def test_plane_stops_at_min_depth() -> None:
    mesh = adaptive_surface(_plane, x_range=(-1, 1), y_range=(-1, 1),
                            tolerance=0.1, max_depth=4, min_depth=1)
    assert mesh.triangle_count == 16
    assert all(math.isfinite(c) for p in mesh.positions for c in p)
    assert mesh.bounds_min == (-1.0, -1.0, 0.0)
    assert mesh.bounds_max == (1.0, 1.0, 0.0)


def test_curved_surface_refines_and_is_watertight() -> None:
    mesh = adaptive_surface(_bump, x_range=(-3, 3), y_range=(-3, 3),
                            tolerance=0.01, max_depth=5, min_depth=1)
    assert mesh.triangle_count > 16
    assert mesh.vertex_count < 20000
    assert all(0 <= i < mesh.vertex_count for i in mesh.indices)
    counts = _edge_counts(mesh)
    # Every edge is used once (domain boundary) or twice (interior); a crack from an
    # unbalanced quadtree would leave an interior edge with count 1.
    assert max(counts.values()) <= 2
    for (a, b), count in counts.items():
        if count == 1:
            pa, pb = mesh.positions[a], mesh.positions[b]
            on_x = abs(pa[0] - 3.0) < 1e-9 and abs(pb[0] - 3.0) < 1e-9 or \
                   abs(pa[0] + 3.0) < 1e-9 and abs(pb[0] + 3.0) < 1e-9
            on_y = abs(pa[1] - 3.0) < 1e-9 and abs(pb[1] - 3.0) < 1e-9 or \
                   abs(pa[1] + 3.0) < 1e-9 and abs(pb[1] + 3.0) < 1e-9
            assert on_x or on_y, f"interior boundary edge {a}-{b}"


def test_saddle_refines_against_the_triangulation() -> None:
    # x*y is exactly bilinear, so a bilinear error test would never split it; the rendered
    # centre-fan triangles still approximate the saddle and must be refined.
    mesh = adaptive_surface(lambda x, y: x * y, x_range=(-3, 3), y_range=(-3, 3),
                            tolerance=0.05, max_depth=6, min_depth=1)
    assert mesh.triangle_count > 16


def test_surface_pack_maps_to_qtquick3d_y_up() -> None:
    mesh = adaptive_surface(lambda x, y: x + y, x_range=(0, 2), y_range=(0, 2),
                            tolerance=0.1, max_depth=3, min_depth=1)
    verts, indices, smin, smax = mesh.qtquick3d_bytes()
    assert len(verts) == mesh.vertex_count * 24
    assert len(indices) == mesh.triangle_count * 12
    assert smin == (0.0, 0.0, -2.0)
    assert smax == (2.0, 4.0, 0.0)


def test_surface_rejects_invalid_ranges_and_depth() -> None:
    with pytest.raises(ValueError, match="x_range"):
        adaptive_surface(_plane, x_range=(1, 1))
    with pytest.raises(ValueError, match="tolerance"):
        adaptive_surface(_plane, tolerance=0)
    with pytest.raises(ValueError, match="min_depth"):
        adaptive_surface(_plane, min_depth=3, max_depth=2)


def test_two_sided_pack_negates_normals_and_reverses_winding() -> None:
    import struct

    mesh = adaptive_surface(_plane, x_range=(0, 1), y_range=(0, 1),
                            tolerance=0.1, max_depth=1, min_depth=1)
    front_verts, front_idx, smin, smax = mesh.qtquick3d_bytes()
    both_verts, both_idx, smin2, smax2 = mesh.qtquick3d_bytes(two_sided=True)
    assert (smin, smax) == (smin2, smax2)
    assert len(both_verts) == 2 * len(front_verts)
    assert len(both_idx) == 2 * len(front_idx)
    count = mesh.vertex_count
    # The appended copy has the same positions and a downward-facing matched normal.
    for i in range(count):
        fx, fy, fz, fnx, fny, fnz = struct.unpack_from("<6f", front_verts, i * 24)
        bx, by, bz, bnx, bny, bnz = struct.unpack_from("<6f", both_verts, (count + i) * 24)
        assert (fx, fy, fz) == (bx, by, bz)
        assert (bnx, bny, bnz) == (-fnx, -fny, -fnz)
    # The first back triangle is the front triangle with the last two vertices swapped.
    front = struct.unpack_from("<3I", front_idx, 0)
    back = struct.unpack_from("<3I", both_idx, len(front_idx))
    assert back == (count + front[0], count + front[2], count + front[1])


def test_periodic_surface_does_not_alias_at_domain_13() -> None:
    # Quarter-point sampling hit an exact phase for sin(x)*cos(y) on [-13,13]^2 and
    # stopped at a 4-cell mesh with a false z range of ±0.42.
    mesh = adaptive_surface(_bump, x_range=(-13, 13), y_range=(-13, 13),
                            tolerance=0.01, max_depth=7, min_depth=1)
    assert mesh.triangle_count > 1000
    assert mesh.bounds_min[2] < -0.95
    assert mesh.bounds_max[2] > 0.95


def test_camera_distance_changes_screen_space_refinement() -> None:
    far = CurveView3D(eye=(0.0, -20.0, 10.0), target=(0.0, 0.0, 0.0), width=800, height=600)
    near = CurveView3D(eye=(0.0, -6.0, 3.0), target=(0.0, 0.0, 0.0), width=800, height=600)
    m_far = adaptive_surface(_bump, x_range=(-3, 3), y_range=(-3, 3), view=far,
                             pixel_tolerance=1.5, max_depth=7, min_depth=1)
    m_near = adaptive_surface(_bump, x_range=(-3, 3), y_range=(-3, 3), view=near,
                              pixel_tolerance=1.5, max_depth=7, min_depth=1)
    assert m_far.triangle_count > 32
    assert m_near.triangle_count > m_far.triangle_count


def test_incremental_builder_refines_across_steps_and_view_changes() -> None:
    far = CurveView3D(eye=(0.0, -20.0, 10.0), target=(0.0, 0.0, 0.0), width=800, height=600)
    near = CurveView3D(eye=(0.0, -6.0, 3.0), target=(0.0, 0.0, 0.0), width=800, height=600)
    builder = AdaptiveSurfaceBuilder(
        _bump, x_range=(-3, 3), y_range=(-3, 3), pixel_tolerance=1.5,
        max_depth=7, min_depth=3, view=far,
    )
    assert not builder.done
    assert not builder.step(max_splits=1)
    first = builder.mesh()
    assert first.vertex_count > 0
    while not builder.step(max_splits=8):
        pass
    coarse = builder.mesh()
    builder.set_view(near)
    assert not builder.done
    while not builder.step(max_splits=8):
        pass
    fine = builder.mesh()
    assert fine.triangle_count >= coarse.triangle_count
    assert max(_edge_counts(fine).values()) <= 2


def test_adaptive_wireframe_uses_cell_boundaries_without_fan_spokes() -> None:
    from qmlmathplot3d import wireframe_mesh

    mesh = adaptive_surface(_bump, x_range=(-3, 3), y_range=(-3, 3),
                            tolerance=0.05, max_depth=4, min_depth=1)
    assert mesh.wire_indices
    wire = wireframe_mesh(mesh)
    assert wire.positions == mesh.positions
    assert wire.indices == mesh.wire_indices
    edges = set(_edge_counts(mesh))
    pairs = [tuple(sorted(wire.indices[i:i + 2])) for i in range(0, len(wire.indices), 2)]
    assert pairs and len(pairs) == len(set(pairs))
    assert set(pairs) <= edges
    # Cell-boundary lines omit the interior centre-fan spokes (and triangle diagonals).
    assert len(pairs) < len(edges)


def test_all_edges_wireframe_keeps_unique_marching_cube_edges() -> None:
    from qmlmathplot3d import SurfaceMesh, wireframe_mesh

    # Two triangles sharing one edge: paired mode merges them into a quad outline,
    # all_edges keeps the shared internal edge too.
    mesh = SurfaceMesh(
        ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0)),
        ((0.0, 0.0, 1.0),) * 4,
        (0, 1, 2, 0, 2, 3),
        (0.0, 0.0, 0.0),
        (1.0, 1.0, 0.0),
    )
    paired = wireframe_mesh(mesh)
    all_edges = wireframe_mesh(mesh, all_edges=True)
    assert paired.line_count == 4
    assert all_edges.line_count == 5
    pairs = {
        tuple(sorted(all_edges.indices[i:i + 2]))
        for i in range(0, len(all_edges.indices), 2)
    }
    assert pairs == {(0, 1), (1, 2), (2, 3), (0, 3), (0, 2)}


def test_uniform_wireframe_slices_the_adaptive_mesh_at_fixed_lines() -> None:
    from qmlmathplot3d import uniform_wireframe_mesh

    mesh = adaptive_surface(_bump, x_range=(-3, 3), y_range=(-3, 3),
                            tolerance=0.05, max_depth=5, min_depth=1)
    wire = uniform_wireframe_mesh(mesh, x_lines=(-2.0, 0.0, 2.0),
                                  y_lines=(-2.0, 0.0, 2.0))
    assert wire.line_count > 0
    assert wire.positions != mesh.positions
    x_fixed: set[float] = set()
    y_fixed: set[float] = set()
    for i in range(0, len(wire.indices), 2):
        a = wire.positions[wire.indices[i]]
        b = wire.positions[wire.indices[i + 1]]
        if abs(a[0] - b[0]) <= 1e-9:
            x_fixed.add(round(a[0], 9))
        elif abs(a[1] - b[1]) <= 1e-9:
            y_fixed.add(round(a[1], 9))
        else:
            raise AssertionError(f"wireframe segment is diagonal: {a} -> {b}")
        # The slice lies on the adaptive surface (within its approximation error).
        assert abs(a[2] - _bump(a[0], a[1])) < 0.06
        assert abs(b[2] - _bump(b[0], b[1])) < 0.06
    assert x_fixed == {-2.0, 0.0, 2.0}
    assert y_fixed == {-2.0, 0.0, 2.0}


def test_implicit_wireframe_slices_the_marching_cubes_surface() -> None:
    from qmlmathplot3d import implicit_surface, implicit_wireframe_mesh

    def sphere(x: float, y: float, z: float) -> float:
        return x * x + y * y + z * z - 1.0

    mesh = implicit_surface(sphere, bounds=((-1.5, -1.5, -1.5), (1.5, 1.5, 1.5)),
                            resolution=12)
    wire = implicit_wireframe_mesh(mesh, x_lines=(-0.5, 0.0, 0.5),
                                   y_lines=(-0.5, 0.0, 0.5),
                                   z_lines=(-0.5, 0.0, 0.5))
    assert wire.line_count > 0
    assert wire.positions != mesh.positions
    allowed = (-0.5, 0.0, 0.5)
    fixed_axes: set[int] = set()
    for i in range(0, len(wire.indices), 2):
        a = wire.positions[wire.indices[i]]
        b = wire.positions[wire.indices[i + 1]]
        fixed = [axis for axis in range(3) if abs(a[axis] - b[axis]) <= 1e-8]
        assert fixed
        for axis in fixed:
            assert any(abs(a[axis] - value) <= 1e-6 for value in allowed)
            fixed_axes.add(axis)
        # The slice follows the displayed piecewise-linear surface (within MC error).
        for p in (a, b):
            assert abs(sphere(*p)) < 0.15
    assert len(fixed_axes) >= 2


def test_regular_surface_is_a_fast_fixed_grid_preview() -> None:
    mesh = regular_surface(
        lambda x, y: x + y,
        x_range=(-1.0, 1.0),
        y_range=(-2.0, 2.0),
        resolution=8,
    )
    assert mesh.vertex_count == 81
    assert mesh.triangle_count == 128
    assert mesh.bounds_min == (-1.0, -2.0, -3.0)
    assert mesh.bounds_max == (1.0, 2.0, 3.0)
