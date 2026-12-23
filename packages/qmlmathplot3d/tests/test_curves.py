from __future__ import annotations

import math

import pytest
from qmlmathplot3d import CurveView3D, plot_curve3d, tube_mesh


def _view() -> CurveView3D:
    return CurveView3D(eye=(0.0, -8.0, 5.0), target=(0.0, 0.0, 0.0),
                       fov_deg=45.0, width=800, height=600)


def test_projection_uses_the_math_z_up_camera() -> None:
    view = CurveView3D(eye=(0.0, -10.0, 0.0), target=(0.0, 0.0, 0.0),
                       fov_deg=90.0, width=800, height=600)
    origin = view.project((0.0, 0.0, 0.0))
    right = view.project((1.0, 0.0, 0.0))
    assert origin == pytest.approx((400.0, 300.0, 10.0))
    assert right is not None and right[0] > 400.0
    assert view.project((0.0, -10.0, 0.0)) is None  # at the camera


def test_parametric_curve_is_sampled_adaptively_and_tubed() -> None:
    view = _view()
    ops = plot_curve3d(
        lambda t: (math.cos(t), math.sin(t), t / 4.0),
        (-2.0 * math.pi, 2.0 * math.pi),
        view,
    )
    assert ops[0][0] == "MOVE_TO"
    assert ops[-1][0] == "END"
    lines = [op for op in ops if op[0] == "LINE_TO"]
    assert len(lines) >= 80
    mesh = tube_mesh(ops, view, line_width=3.0, sides=6)
    assert mesh.vertex_count == (len(lines) + 1) * 6
    assert mesh.triangle_count == len(lines) * 6 * 2
    assert all(math.isfinite(v) for p in mesh.positions for v in p)


def test_undefined_midpoint_breaks_the_curve() -> None:
    view = _view()
    ops = plot_curve3d(
        lambda t: (t, 1.0 / t, 0.0),
        (-1.0, 1.0),
        view,
    )
    assert sum(1 for op in ops if op[0] == "MOVE_TO") >= 2
    assert any(op[0] == "END" for op in ops)


def test_tube_winding_matches_outward_normals() -> None:
    view = _view()
    ops = plot_curve3d(lambda t: (math.cos(t), math.sin(t), t / 4.0), (-1.0, 1.0), view)
    mesh = tube_mesh(ops, view, sides=6)
    for k in range(0, min(len(mesh.indices), 36), 3):
        a, b, c = mesh.indices[k:k + 3]
        p0, p1, p2 = mesh.positions[a], mesh.positions[b], mesh.positions[c]
        u = tuple(p1[i] - p0[i] for i in range(3))
        w = tuple(p2[i] - p0[i] for i in range(3))
        normal = (
            u[1] * w[2] - u[2] * w[1],
            u[2] * w[0] - u[0] * w[2],
            u[0] * w[1] - u[1] * w[0],
        )
        radial = tuple(mesh.normals[a][i] + mesh.normals[b][i] + mesh.normals[c][i]
                       for i in range(3))
        assert sum(normal[i] * radial[i] for i in range(3)) > 0.0


def test_invalid_inputs_are_rejected() -> None:
    with pytest.raises(ValueError):
        CurveView3D(eye=(0.0, 0.0, 0.0), target=(0.0, 0.0, 0.0))
    view = _view()
    with pytest.raises(ValueError):
        plot_curve3d(lambda t: (t, 0.0, 0.0), (1.0, 1.0), view)
    ops = plot_curve3d(lambda t: (t, 0.0, 0.0), (0.0, 1.0), view)
    with pytest.raises(ValueError):
        tube_mesh(ops, view, sides=2)
