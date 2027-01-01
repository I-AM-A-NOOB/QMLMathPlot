from __future__ import annotations

import math

import pytest

from qmlmathplot3d import (
    CURVE_LONGITUDE_MAX,
    CURVE_TUBE_SIDES,
    CurveView3D,
    calc_arc_longitudes,
    circle_operations,
    ellipse_operations,
    plot_curve3d,
    tube_mesh,
)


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


def test_circle_uses_ggb_arc_longitude_rule_and_closes() -> None:
    view = _view()
    # radius 1, 300 px per world unit: lon^2 <= 4*pi*300 -> 64.
    assert calc_arc_longitudes(1.0, 300.0) == 64
    ops = circle_operations((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 1.0, view)
    expected = calc_arc_longitudes(1.0, 1.0 / view.world_per_pixel((0.0, 0.0, 0.0)))
    lines = [op for op in ops if op[0] == "LINE_TO"]
    assert len(lines) == expected
    first = ops[0]
    last = lines[-1]
    assert first[1:] == pytest.approx(last[1:])
    for op in lines:
        assert sum(v * v for v in op[1:]) == pytest.approx(1.0, abs=1e-5)
    mesh = tube_mesh(ops, view, sides=16)
    assert mesh.vertex_count > 0 and mesh.triangle_count > 0


def test_circle_visible_arc_is_trimmed_to_the_clipping_cube_sphere() -> None:
    view = _view()
    full = circle_operations((3.0, 0.0, 0.0), (0.0, 0.0, 1.0), 3.0, view)
    lo, hi = (-1.0, -1.0, -1.0), (1.0, 1.0, 1.0)
    clipped = circle_operations((3.0, 0.0, 0.0), (0.0, 0.0, 1.0), 3.0, view,
                                bounds_min=lo, bounds_max=hi)
    full_lines = sum(1 for op in full if op[0] == "LINE_TO")
    clipped_lines = sum(1 for op in clipped if op[0] == "LINE_TO")
    assert clipped[0][0] == "MOVE_TO" and clipped[-1][0] == "END"
    assert clipped_lines < full_lines
    assert clipped[0][1:] != pytest.approx(clipped[-2][1:])
    assert all(math.isfinite(v) for op in clipped for v in op[1:])


def test_circle_inside_the_visible_cube_stays_closed() -> None:
    view = _view()
    full = circle_operations((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 1.0, view)
    bounded = circle_operations((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 1.0, view,
                                bounds_min=(-5.0, -5.0, -5.0),
                                bounds_max=(5.0, 5.0, 5.0))
    assert len(bounded) == len(full)
    assert bounded[0][1:] == pytest.approx(bounded[-2][1:])


def test_ellipse_visible_arc_respects_bounds_and_axis_ratio() -> None:
    view = _view()
    full = ellipse_operations((4.0, 0.0, 0.0), (0.0, 0.0, 1.0), 4.0, 1.0, view)
    lo, hi = (-1.0, -1.0, -1.0), (1.0, 1.0, 1.0)
    clipped = ellipse_operations((4.0, 0.0, 0.0), (0.0, 0.0, 1.0), 4.0, 1.0, view,
                                 bounds_min=lo, bounds_max=hi)
    assert clipped[0][0] == "MOVE_TO" and clipped[-1][0] == "END"
    assert len([op for op in clipped if op[0] == "LINE_TO"]) <= len(
        [op for op in full if op[0] == "LINE_TO"])
    # The GGB axis-ratio dilation widens the wedge, but the far-side vertex x = 8
    # is still excluded (the full ellipse runs from 0 to 8 on x).
    xs = [op[1] for op in clipped if op[0] in ("MOVE_TO", "LINE_TO")]
    full_xs = [op[1] for op in full if op[0] in ("MOVE_TO", "LINE_TO")]
    assert max(full_xs) == pytest.approx(8.0, abs=1e-6)
    assert max(xs) < 6.0


def test_ellipse_is_analytic_and_closed() -> None:
    view = _view()
    ops = ellipse_operations((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 2.0, 1.0, view)
    assert ops[0][0] == "MOVE_TO" and ops[-1][0] == "END"
    assert len([op for op in ops if op[0] == "LINE_TO"]) >= 64
    # First and last points coincide; scan semi-axis extents.
    xs = [op[1] for op in ops if op[0] in ("MOVE_TO", "LINE_TO")]
    ys = [op[2] for op in ops if op[0] in ("MOVE_TO", "LINE_TO")]
    assert max(xs) == pytest.approx(2.0, abs=2e-6)
    assert max(ys) == pytest.approx(1.0, abs=2e-6)
    assert ops[0][1:] == pytest.approx(ops[-2][1:]) if ops[-2][0] == "LINE_TO" else True


def test_analytic_hyperbola_and_parabola_follow_the_visible_box() -> None:
    import math

    from qmlmathplot3d import (
        CurveView3D,
        hyperbola_operations,
        parabola_operations,
    )

    view = CurveView3D(eye=(0.0, -9.0, 3.0), target=(0.0, 0.0, 0.0),
                       width=900, height=700)
    lo, hi = (-3.0, -3.0, -3.0), (3.0, 3.0, 3.0)
    hyp = hyperbola_operations((0, 0, 0), (0, 0, 1), 1.0, 1.0, view,
                               bounds_min=lo, bounds_max=hi)
    moves = sum(1 for op in hyp if op[0] == "MOVE_TO")
    assert moves == 2
    xs = [float(op[1]) for op in hyp if op[0] in ("MOVE_TO", "LINE_TO")]
    assert max(xs) > 2.5 and min(xs) < -2.5

    par = parabola_operations((0, 0, 0), (0, 0, 1), 1.0, view,
                              bounds_min=lo, bounds_max=hi)
    assert par and par[0][0] == "MOVE_TO"
    pts = [op for op in par if op[0] in ("MOVE_TO", "LINE_TO")]
    assert max(float(p[1]) for p in pts) == pytest.approx(3.0, abs=0.2)
    assert all(math.isfinite(float(p[i])) for p in pts for i in (1, 2, 3))


def test_curve_undefined_at_an_endpoint_plots_the_defined_part() -> None:
    view = _view()
    # sqrt(t) is undefined at t = -1 and t = -2; GGB's problem interval bisection
    # must still find and plot the defined right half.
    for t_min in (-1.0, -2.0):
        ops = plot_curve3d(lambda t: (t, math.sqrt(t), 0.0), (t_min, 2.0), view)
        points = [op[1:] for op in ops if op[0] in ("MOVE_TO", "LINE_TO")]
        assert points
        assert min(p[0] for p in points) >= -1e-9
        assert max(p[0] for p in points) == pytest.approx(2.0)
        assert any(p[0] > 1.5 for p in points)


def test_curve_discontinuity_is_not_bridged() -> None:
    view = _view()
    ops = plot_curve3d(
        lambda t: (t, -1.0 if t < 0.0 else 1.0, 0.0),
        (-1.0, 1.0),
        view,
    )
    paths: list[list[tuple[float, float, float]]] = []
    current: list[tuple[float, float, float]] = []
    for op in ops:
        if op[0] == "MOVE_TO":
            if current:
                paths.append(current)
            current = [(float(op[1]), float(op[2]), float(op[3]))]
        elif op[0] == "LINE_TO" and current:
            current.append((float(op[1]), float(op[2]), float(op[3])))
        elif op[0] == "END" and current:
            paths.append(current)
            current = []
    if current:
        paths.append(current)
    assert len(paths) >= 2
    # Every stroked segment stays on one side of the jump.
    for path in paths:
        for p0, p1 in zip(path, path[1:]):
            assert (p0[1] < 0.0) == (p1[1] < 0.0)


def test_curve_offscreen_segments_are_not_emitted() -> None:
    view = _view()
    ops = plot_curve3d(lambda t: (t, 100.0, 0.0), (-1.0, 1.0), view)
    assert not any(op[0] in ("MOVE_TO", "LINE_TO") for op in ops)


def test_curve_tessellation_matches_the_ggb_brush_budget() -> None:
    assert CURVE_TUBE_SIDES == 8  # GGB EuclidianView3D.getLatitudes()
    assert CURVE_LONGITUDE_MAX == 64  # GGB ManagerShaders longitude max/default
    view = _view()
    ops = [("MOVE_TO", 0.0, 0.0, 0.0), ("LINE_TO", 1.0, 0.0, 0.0), ("END",)]
    mesh = tube_mesh(ops, view, line_width=2.0)
    assert mesh.vertex_count == 2 * CURVE_TUBE_SIDES
    assert mesh.triangle_count == 2 * CURVE_TUBE_SIDES


def test_analytic_conics_cap_sampling_under_deep_zoom() -> None:
    from qmlmathplot3d import hyperbola_operations, parabola_operations

    # A near-zero distance makes pixels_per_world huge; GGB's 64-longitude cap keeps the
    # operation count bounded instead of doubling to 1024 under deep zoom.
    view = CurveView3D(eye=(0.0002, -0.0008, 0.0003), target=(0.0, 0.0, 0.0),
                       width=1920, height=1200)
    circle = circle_operations((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 1.0, view)
    assert sum(1 for op in circle if op[0] == "LINE_TO") == CURVE_LONGITUDE_MAX
    ellipse = ellipse_operations((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 2.0, 1.0, view)
    assert sum(1 for op in ellipse if op[0] == "LINE_TO") == CURVE_LONGITUDE_MAX
    lo, hi = (-3.0, -3.0, -3.0), (3.0, 3.0, 3.0)
    hyp = hyperbola_operations((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 1.0, 1.0, view,
                               bounds_min=lo, bounds_max=hi)
    assert sum(1 for op in hyp if op[0] == "LINE_TO") <= 2 * CURVE_LONGITUDE_MAX
    par = parabola_operations((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 1.0, view,
                              bounds_min=lo, bounds_max=hi)
    assert sum(1 for op in par if op[0] == "LINE_TO") <= CURVE_LONGITUDE_MAX
