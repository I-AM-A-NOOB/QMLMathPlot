"""Explorer host policy and geometry tests on the Plot3D MVVM model."""
from __future__ import annotations

import importlib.util
import math
import time
from pathlib import Path

import pytest

pytest.importorskip("sympy")


def _explorer_module():
    path = (Path(__file__).resolve().parents[3] / "examples" / "qmlmathplot3d"
            / "explorer_qtquick.py")
    spec = importlib.util.spec_from_file_location("explorer_qtquick", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _explorer(module, **kwargs):
    return module.SurfaceExplorer(**kwargs)


def _mesh(explorer):
    return explorer.sceneObject.mesh


def _wire(explorer):
    return explorer.sceneObject.wire_mesh


def test_explorer_owns_plot_and_scene_object() -> None:
    from qmlmathplot3d import Plot3D

    module = _explorer_module()
    plot = Plot3D()
    explorer = module.SurfaceExplorer(plot)
    assert explorer.plot is plot
    assert explorer.camera is plot.camera
    assert plot.objects.at(0) is explorer.sceneObject
    assert explorer.sceneObject.mesh is None


def test_implicit_responds_to_zoom_but_not_rotation() -> None:
    module = _explorer_module()
    explorer = _explorer(module)
    explorer.setMode("implicit")
    initial = _mesh(explorer)
    assert initial is not None and initial.triangle_count > 0

    explorer.setCamera(28.0, 24.0, 6.0, 900.0, 700.0, interactive=True)
    zoomed = _mesh(explorer)
    assert zoomed is not initial and zoomed is not None and zoomed.triangle_count > 0

    explorer.setCamera(28.0, 24.0, 6.0, 900.0, 700.0, interactive=False)
    refined = _mesh(explorer)
    assert refined is not zoomed

    explorer.setCamera(45.0, 24.0, 6.0, 900.0, 700.0, interactive=True)
    assert _mesh(explorer) is refined, "rotation must keep the implicit mesh"
    explorer.setCamera(45.0, 24.0, 6.0, 900.0, 700.0, interactive=False)
    assert _mesh(explorer) is refined


def test_curve_resamples_on_zoom_and_keeps_on_rotation() -> None:
    module = _explorer_module()
    explorer = _explorer(module)
    explorer.setMode("curve")
    initial = _mesh(explorer)
    assert initial is not None and initial.triangle_count > 0

    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    zoomed = _mesh(explorer)
    assert zoomed is not initial and zoomed is not None

    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    refined = _mesh(explorer)
    assert refined is not zoomed

    explorer.setCamera(45.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    assert _mesh(explorer) is refined
    explorer.setCamera(45.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    assert _mesh(explorer) is refined


def test_implicit_live_preview_is_capped_then_refined() -> None:
    module = _explorer_module()
    explorer = _explorer(module)
    explorer.setMode("implicit")
    initial = _mesh(explorer)
    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    preview = _mesh(explorer)
    assert preview is not initial and preview is not None
    assert preview.triangle_count < 1000
    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    refined = _mesh(explorer)
    assert refined is not preview and refined.triangle_count > preview.triangle_count


def test_live_projection_rebuild_is_throttled_but_settle_refines(app) -> None:
    module = _explorer_module()
    explorer = _explorer(module)
    explorer.rebuild()
    initial = _mesh(explorer)
    assert initial is not None

    explorer._last_live_mesh = time.perf_counter()
    explorer.plot.camera.set_viewport(800, 600)
    assert _mesh(explorer) is initial
    assert explorer._needs_refine
    assert explorer._settle_timer.isActive()

    explorer._settle_timer.stop()
    explorer._settle()
    settled = _mesh(explorer)
    assert settled is not initial
    assert explorer._last_live_mesh == 0.0

    explorer.plot.camera.set_viewport(900, 700)
    assert _mesh(explorer) is not settled


def test_curve_demo_range_is_bounded_by_the_declared_window() -> None:
    from qmlmathplot3d import camera_axis_layout

    module = _explorer_module()
    fn = module._make_curve3d("cos(t), sin(t), t / 3")
    extents, _step = camera_axis_layout(15.0, 45.0, 900, 700)
    lo, hi = module._auto_curve_t_range(fn, extents)
    assert -2.0 * math.pi <= lo < 0.0 < hi <= 2.0 * math.pi
    wider = module._auto_curve_t_range(
        fn, (extents[0] * 10.0, extents[1] * 10.0, extents[2] * 10.0)
    )
    assert wider == pytest.approx((-2.0 * math.pi, 2.0 * math.pi))


def test_curve_demo_range_follows_the_visible_extent() -> None:
    module = _explorer_module()
    fn = module._make_curve3d("cos(t), sin(t), t / 3")
    small = module._auto_curve_t_range(fn, (3.0, 3.0, 2.0))
    large = module._auto_curve_t_range(fn, (6.0, 6.0, 4.0))
    assert large[0] < small[0] and large[1] > small[1]
    circle = module._make_curve3d("cos(t), sin(t), 0")
    assert module._auto_curve_t_range(circle, (3.0, 3.0, 2.0)) == (
        -2.0 * math.pi, 2.0 * math.pi
    )


def test_curve_mesh_follows_zoom_but_not_rotation() -> None:
    module = _explorer_module()
    explorer = _explorer(module)
    explorer.setMode("curve")
    initial = _mesh(explorer)
    z_initial = initial.bounds_max[2]
    explorer.setCamera(28.0, 24.0, 15.0, 900.0, 700.0, interactive=False)
    zoomed = _mesh(explorer)
    assert zoomed is not initial and zoomed.bounds_max[2] > z_initial
    explorer.setCamera(45.0, 24.0, 15.0, 900.0, 700.0, interactive=False)
    assert _mesh(explorer) is zoomed


def test_circle_mode_rebuilds_on_zoom_not_rotation() -> None:
    module = _explorer_module()
    explorer = _explorer(module)
    explorer.setMode("circle")
    initial = _mesh(explorer)
    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    zoomed = _mesh(explorer)
    assert zoomed is not initial and zoomed is not None
    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    assert _mesh(explorer) is not zoomed
    settled = _mesh(explorer)
    explorer.setCamera(45.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    assert _mesh(explorer) is settled
    explorer.setCamera(45.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    assert _mesh(explorer) is settled


def test_ellipse_mode_rebuilds_on_zoom_and_keeps_on_rotation() -> None:
    module = _explorer_module()
    explorer = _explorer(module)
    explorer.setMode("ellipse")
    initial = _mesh(explorer)
    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    assert _mesh(explorer) is not initial
    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    settled = _mesh(explorer)
    explorer.setCamera(45.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    assert _mesh(explorer) is settled
    explorer.setCamera(45.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    assert _mesh(explorer) is settled


def test_ellipsoid_detection_uses_the_analytic_quadric_path() -> None:
    module = _explorer_module()
    assert module._ellipsoid_from_expression("x*x + y*y + z*z - 1") == (
        (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)
    )
    assert module._ellipsoid_from_expression("x*x/4 + y*y/4 + z*z - 1") == (
        (0.0, 0.0, 0.0), (2.0, 2.0, 1.0)
    )
    assert module._ellipsoid_from_expression("x*x - y*y - z*z") is None


def test_implicit_sphere_rebuilds_smoothly_on_zoom() -> None:
    module = _explorer_module()
    explorer = _explorer(module)
    explorer.setMode("implicit")
    explorer.setCamera(28.0, 24.0, 9.0, 900.0, 700.0, interactive=False)
    far = _mesh(explorer)
    explorer.setCamera(28.0, 24.0, 2.5, 900.0, 700.0, interactive=False)
    near = _mesh(explorer)
    assert near.vertex_count > far.vertex_count


def test_infinite_zoom_is_not_clamped_and_survives_extremes() -> None:
    module = _explorer_module()
    explorer = _explorer(module)
    explorer.setMode("surface")
    for distance in (0.001, 1e-5, 1e4):
        explorer.setView(28.0, 24.0, distance, 900.0, 700.0, False, 0.0, 0.0, 0.0)
        assert explorer.plot.camera.distance == pytest.approx(distance)
        assert explorer.error == ""
        mesh = _mesh(explorer)
        assert mesh is not None and mesh.triangle_count > 0


def test_pan_target_moves_sampling_center() -> None:
    module = _explorer_module()
    explorer = _explorer(module)
    explorer.setMode("surface")
    explorer.setView(28.0, 24.0, 9.0, 900.0, 700.0, False, 1.0, 2.0, 3.0)
    target = explorer.plot.camera.target
    assert (target.x(), target.y(), target.z()) == pytest.approx((1.0, -3.0, 2.0))
    mesh = _mesh(explorer)
    cx = 0.5 * (mesh.bounds_min[0] + mesh.bounds_max[0])
    cy = 0.5 * (mesh.bounds_min[1] + mesh.bounds_max[1])
    assert cx == pytest.approx(1.0, abs=0.05)
    assert cy == pytest.approx(-3.0, abs=0.05)


def test_panned_z_clips_explicit_surface_and_grid_to_visible_cube(app) -> None:
    from qmlmathplot3d import SceneRenderer

    module = _explorer_module()
    explorer = _explorer(module)
    explorer.setMode("surface")
    renderer = SceneRenderer()
    renderer.plot = explorer.plot

    explorer.setView(28.0, 24.0, 9.0, 900.0, 700.0, False, 0.0, -6.0, 0.0)
    assert _mesh(explorer) is not None and _mesh(explorer).triangle_count == 0
    assert renderer.gridGeometry.mesh is not None
    assert renderer.gridGeometry.mesh.triangle_count == 0

    explorer.setView(28.0, 24.0, 9.0, 900.0, 700.0, False, 0.0, 0.0, 0.0)
    assert _mesh(explorer).triangle_count > 0
    assert renderer.gridGeometry.mesh.triangle_count > 0


def test_explicit_surface_stays_clipped_after_async_refinement() -> None:
    from qmlmathplot3d import camera_axis_layout

    module = _explorer_module()
    explorer = _explorer(module, async_refine=True)
    explorer.setMode("surface")
    explorer.setView(28.0, 24.0, 9.0, 900.0, 700.0, False, 0.0, -1.8, 0.0)
    while explorer._builder is not None:
        explorer._refine_step()
    mesh = _mesh(explorer)
    extents, _ = camera_axis_layout(9.0, 45.0, 900, 700)
    ez = extents[2]
    assert mesh is not None and mesh.triangle_count > 0
    assert mesh.bounds_min[2] >= -1.8 - ez - 1e-6
    assert mesh.bounds_max[2] <= -1.8 + ez + 1e-6
    assert mesh.bounds_max[2] == pytest.approx(-1.8 + ez, abs=0.05)


def test_quadric_classifier_covers_rotated_analytic_families() -> None:
    module = _explorer_module()
    cases = {
        "x*x + x*y + y*y + z*z - 1": "ellipsoid",
        "x*y - 1": "cylinder",
        "x*y - z": "paraboloid",
        "x*x + y*y - z*z + 2*x*z - 1": "hyperboloid_one",
        "x*x + y*y + 2*x*z - z*z": "cone",
        "(x+y)**2 - x - z": "parabolic_cylinder",
    }
    for text, kind in cases.items():
        quadric = module._quadric_from_expression(text)
        assert quadric is not None and quadric[0] == kind, text
        rotation = module._quadric_rotation(quadric)
        assert rotation is not None, text
        assert module._det3(rotation) == pytest.approx(1.0, abs=1e-9)


def test_rotated_quadric_meshes_stay_on_the_level_set() -> None:
    import sympy as sp
    from sympy.parsing.sympy_parser import parse_expr

    module = _explorer_module()
    x, y, z = sp.symbols("x y z")
    for text in (
        "x*x + x*y + y*y + z*z - 1",
        "x*y - 1",
        "x*y - z",
        "(x+y)**2 - x - z",
    ):
        explorer = _explorer(module)
        explorer.setMode("implicit")
        explorer.setExpression(text)
        assert explorer._quadric is not None
        assert module._quadric_rotation(explorer._quadric) is not None
        mesh = _mesh(explorer)
        assert mesh is not None and mesh.triangle_count > 0, text
        fn = sp.lambdify((x, y, z), parse_expr(text, local_dict={"x": x, "y": y, "z": z}),
                         modules="math")
        assert max(abs(fn(*p)) for p in mesh.positions[:200]) < 0.05, text


def test_quadric_classifier_covers_ggb_analytic_families() -> None:
    module = _explorer_module()
    assert module._quadric_from_expression("x*x + y*y - z*z - 1")[0] == "hyperboloid_one"
    assert module._quadric_from_expression("x*x - y*y - z*z - 1")[0] == "hyperboloid_two"
    assert module._quadric_from_expression("x*x + y*y - z*z")[0] == "cone"
    assert module._quadric_from_expression("x*x + y*y - z")[0] == "paraboloid"
    assert module._quadric_from_expression("x*x - y*y - z")[0] == "paraboloid"
    assert module._quadric_from_expression("x*x + y*y - 1")[0] == "cylinder"
    assert module._quadric_from_expression("x*x - y*y - 1")[0] == "cylinder"
    assert module._quadric_from_expression("z - x*x")[0] == "parabolic_cylinder"


def test_degenerate_quadrics_render_analytic_planes() -> None:
    module = _explorer_module()
    cases = {"x + y + z - 1": 1, "x*x - 1": 2, "x*x - y*y": 2, "x*y": 2}
    for text, plane_count in cases.items():
        quadric = module._quadric_from_expression(text)
        assert quadric is not None and quadric[0] == "planes", text
        assert len(quadric[1]) == plane_count
        explorer = _explorer(module)
        explorer.setMode("implicit")
        explorer.setExpression(text)
        assert explorer._quadric is not None and explorer._quadric[0] == "planes"
        mesh = _mesh(explorer)
        assert mesh is not None and mesh.triangle_count > 0, text
        assert explorer.error == ""
        if text == "x + y + z - 1":
            assert max(abs(sum(p) - 1.0) for p in mesh.positions) < 1e-9
        elif text == "x*x - 1":
            assert max(abs(abs(p[0]) - 1.0) for p in mesh.positions) < 1e-9
        elif text == "x*x - y*y":
            assert max(abs(p[0] * p[0] - p[1] * p[1]) for p in mesh.positions) < 1e-9
        else:
            assert max(abs(p[0] * p[1]) for p in mesh.positions) < 1e-9


def test_conic_modes_build_tubes() -> None:
    module = _explorer_module()
    for mode, expression in (
        ("circle", "2"), ("ellipse", "3, 1"),
        ("hyperbola", "1, 1"), ("parabola", "1"),
    ):
        explorer = _explorer(module)
        explorer.setMode(mode)
        explorer.setExpression(expression)
        assert explorer.error == ""
        mesh = _mesh(explorer)
        assert mesh is not None and mesh.triangle_count > 0 and mesh.positions

    explorer = _explorer(module)
    explorer.setMode("ellipse")
    previous = _mesh(explorer)
    explorer.setExpression("1, -2")
    assert "positive" in explorer.error
    assert _mesh(explorer) is previous


def test_parametric_mode_builds_surface_and_uses_explicit_u_v_ranges() -> None:
    module = _explorer_module()
    explorer = _explorer(module)
    explorer.setMode("parametric")
    assert explorer.mode == "parametric"
    assert "cos(u)" in explorer.expression and "cos(v)" in explorer.expression
    mesh = _mesh(explorer)
    assert mesh is not None and mesh.triangle_count > 0
    assert mesh.bounds_min[0] == pytest.approx(-3.0, abs=1e-5)
    assert mesh.bounds_max[0] == pytest.approx(3.0, abs=1e-5)
    assert mesh.bounds_min[2] == pytest.approx(-1.0, abs=1e-5)
    assert mesh.bounds_max[2] == pytest.approx(1.0, abs=1e-5)
    assert explorer.paramUMin is None and explorer.paramVMax is None

    explorer.set_parametric_range(-math.pi / 2, math.pi / 2, -math.pi / 2, math.pi / 2)
    assert explorer.paramUMin == pytest.approx(-math.pi / 2)
    assert explorer.paramVMax == pytest.approx(math.pi / 2)
    half = _mesh(explorer)
    assert half is not None and half.bounds_min[0] >= -1e-6
    assert half.bounds_min[2] == pytest.approx(-1.0, abs=1e-5)

    explorer.drawParametricInput("cos(u), sin(u), v", "0", "3.14", "0", "1")
    assert explorer.error == "" and explorer.expression == "cos(u), sin(u), v"
    panel = _mesh(explorer)
    assert panel is not None and panel.bounds_min[2] == pytest.approx(0.0, abs=1e-6)
    assert panel.bounds_max[2] == pytest.approx(1.0, abs=1e-6)

    previous = _mesh(explorer)
    explorer.drawParametricInput("cos(u), sin(u), v", "0", "", "0", "1")
    assert "both u" in explorer.error
    assert _mesh(explorer) is previous
    assert explorer.paramUMin == pytest.approx(0.0)
    assert explorer.paramUMax == pytest.approx(3.14)
    explorer.set_parametric_range(None, None, None, None)
    assert explorer.paramUMin is None and explorer.paramVMax is None


def test_parametric_async_refinement_finishes_with_a_mesh() -> None:
    module = _explorer_module()
    explorer = _explorer(module, async_refine=True)
    explorer.setMode("parametric")
    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    assert _mesh(explorer) is not None
    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    assert explorer._builder is not None
    guard = 0
    while explorer._builder is not None:
        explorer._refine_step()
        guard += 1
        assert guard < 500
    mesh = _mesh(explorer)
    assert mesh is not None and mesh.triangle_count > 0
    assert explorer.buildMs > 0.0


def test_parametric_mode_wireframe_and_zoom_policy() -> None:
    module = _explorer_module()
    explorer = _explorer(module)
    explorer.setMode("parametric")
    explorer.sceneObject.wireframeVisible = True
    assert _wire(explorer) is not None and _wire(explorer).line_count > 0
    initial = _mesh(explorer)
    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    preview = _mesh(explorer)
    assert preview is not initial and _wire(explorer).line_count > 0
    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    settled = _mesh(explorer)
    assert settled is not preview and _wire(explorer).line_count > 0
    explorer.setCamera(45.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    assert _mesh(explorer) is settled


def test_implicit_mode_uses_analytic_quadric_meshes() -> None:
    module = _explorer_module()
    explorer = _explorer(module)
    explorer.setMode("implicit")
    for expression, kind in (
        ("x*x + y*y - z*z - 1", "hyperboloid_one"),
        ("x*x + y*y - z*z", "cone"),
        ("x*x + y*y - 1", "cylinder"),
        ("z - x*x", "parabolic_cylinder"),
    ):
        explorer.setExpression(expression)
        assert explorer._quadric is not None and explorer._quadric[0] == kind
        mesh = _mesh(explorer)
        assert mesh is not None and mesh.triangle_count > 0


def test_panned_large_sphere_uses_the_partial_visibility_window() -> None:
    from qmlmathplot3d import sphere_mesh

    module = _explorer_module()
    explorer = _explorer(module)
    explorer.setMode("implicit")
    explorer.setExpression("x*x + y*y + z*z - 100")
    explorer.setView(28.0, 24.0, 9.0, 900.0, 700.0, False, 9.0, 0.0, 0.0)
    mesh = _mesh(explorer)
    assert mesh is not None and mesh.triangle_count > 0
    full = sphere_mesh((0.0, 0.0, 0.0), 10.0, explorer.plot.camera.curve_view())
    assert mesh.vertex_count < full.vertex_count // 2
    assert all(-5.0 - 1e-6 <= p[0] <= 13.0 + 1e-6 for p in mesh.positions)


def test_curve_mode_mesh_uses_the_ggb_brush_budget() -> None:
    module = _explorer_module()
    explorer = _explorer(module)
    explorer.setMode("curve")
    explorer.setExpression("cos(t), sin(t), t / 3")
    mesh = _mesh(explorer)
    assert mesh is not None and mesh.triangle_count < 6000
    assert mesh.triangle_count % (8 * 2) == 0


def test_curve_explicit_parameter_interval_takes_precedence() -> None:
    module = _explorer_module()
    explorer = _explorer(module)
    explorer.setMode("curve")
    assert explorer.curveTMin is None and explorer.curveTMax is None
    auto_mesh = _mesh(explorer)
    assert auto_mesh.bounds_max[2] > 1.0
    explorer.set_curve_range(-0.75, 0.75)
    explicit = _mesh(explorer)
    assert explicit is not auto_mesh and explicit.bounds_max[2] == pytest.approx(0.25, abs=0.02)
    assert explicit.bounds_min[2] == pytest.approx(-0.25, abs=0.02)
    assert explorer.curveTMin == pytest.approx(-0.75)
    explorer.set_curve_range(None, None)
    assert _mesh(explorer).bounds_max[2] > 1.0


def test_curve_explicit_range_does_not_grow_triangles_with_zoom() -> None:
    module = _explorer_module()
    explorer = _explorer(module)
    explorer.setMode("curve")
    explorer.set_curve_range(-math.pi, math.pi)
    near = _mesh(explorer)
    explorer.setCamera(28.0, 24.0, 0.05, 900.0, 700.0, interactive=False)
    zoomed = _mesh(explorer)
    assert zoomed.triangle_count <= near.triangle_count * 2


def test_curve_range_validation_keeps_previous_mesh_and_reports_error() -> None:
    module = _explorer_module()
    explorer = _explorer(module)
    explorer.setMode("curve")
    explorer.set_curve_range(-1.0, 1.0)
    before = _mesh(explorer)
    with pytest.raises(ValueError):
        explorer.set_curve_range(2.0, -2.0)
    with pytest.raises(ValueError):
        explorer.set_curve_range(-1.0, None)
    assert _mesh(explorer) is before
    assert explorer.curveTMin == pytest.approx(-1.0)

    explorer.drawInput("cos(t), sin(t), t / 3", "2", "-2")
    assert "t min" in explorer.error
    assert _mesh(explorer) is before
    explorer.drawInput("cos(t), sin(t), t / 3", "-0.5", "0.5")
    assert explorer.error == ""
    assert _mesh(explorer) is not before


def test_surface_wireframe_uses_uniform_parameter_lines_on_adaptive_mesh() -> None:
    module = _explorer_module()
    explorer = _explorer(module)
    explorer.rebuild()
    explorer.sceneObject.wireframeVisible = True
    mesh = _mesh(explorer)
    wire = _wire(explorer)
    assert wire is not None and wire.line_count > 0
    assert wire.positions != mesh.positions
    x_fixed: set[float] = set()
    y_fixed: set[float] = set()
    for i in range(0, len(wire.indices), 2):
        a = wire.positions[wire.indices[i]]
        b = wire.positions[wire.indices[i + 1]]
        if abs(a[0] - b[0]) <= 1e-8:
            x_fixed.add(round(a[0], 6))
        elif abs(a[1] - b[1]) <= 1e-8:
            y_fixed.add(round(a[1], 6))
        else:
            raise AssertionError(f"wireframe segment is diagonal: {a} -> {b}")
    step = explorer.plot.camera.axis_step
    assert x_fixed and y_fixed
    assert all(abs(value / step - round(value / step)) <= 1e-6
               for value in x_fixed | y_fixed)
    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    assert _wire(explorer).line_count > 0
    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    assert _wire(explorer).line_count > 0


def test_general_implicit_wireframe_uses_uniform_coordinate_plane_slices() -> None:
    module = _explorer_module()
    explorer = _explorer(module)
    explorer.setMode("implicit")
    explorer.setExpression("sin(x)*sin(y)*sin(z) - 0.2")
    explorer.sceneObject.wireframeVisible = True
    mesh = _mesh(explorer)
    wire = _wire(explorer)
    assert explorer._quadric is None
    assert wire is not None and wire.line_count > 0
    assert wire.positions != mesh.positions
    step = explorer.plot.camera.axis_step
    fixed_axes: set[int] = set()
    for i in range(0, len(wire.indices), 2):
        a = wire.positions[wire.indices[i]]
        b = wire.positions[wire.indices[i + 1]]
        fixed = [axis for axis in range(3) if abs(a[axis] - b[axis]) <= 1e-8]
        assert fixed
        matched = False
        for axis in fixed:
            if abs(a[axis] / step - round(a[axis] / step)) <= 1e-6:
                fixed_axes.add(axis)
                matched = True
        assert matched
        for p in (a, b):
            assert all(mesh.bounds_min[k] - 1e-6 <= p[k] <= mesh.bounds_max[k] + 1e-6
                       for k in range(3))
    assert len(fixed_axes) >= 2
    explorer.sceneObject.wireframeVisible = False
    assert _wire(explorer) is None


def test_analytic_quadric_wireframe_follows_the_active_surface() -> None:
    module = _explorer_module()
    explorer = _explorer(module)
    assert explorer.sceneObject.wireframeVisible is False
    explorer.setMode("implicit")
    explorer.setExpression("x*x + y*y + z*z - 1")
    assert _wire(explorer) is None
    explorer.sceneObject.wireframeVisible = True
    assert _wire(explorer) is not None and _wire(explorer).line_count > 0
    explorer.setExpression("x*x/4 + y*y/4 + z*z - 1")
    assert _wire(explorer) is not None and _wire(explorer).line_count > 0
    explorer.setMode("surface")
    assert _wire(explorer) is not None and _wire(explorer).line_count > 0
    explorer.setMode("circle")
    assert _wire(explorer) is None


def test_explorer_themes_style_axes_and_keep_the_z0_grid_plane(app) -> None:
    from qmlmathplot3d import SceneRenderer

    module = _explorer_module()
    explorer = _explorer(module)
    explorer.rebuild()
    plot = explorer.plot
    renderer = SceneRenderer()
    renderer.plot = plot
    assert plot.theme == "default"
    assert plot.background.name().lower() in ("white", "#ffffff")
    assert plot.grid is True
    assert plot.object_color.name() == "#1f77b4"
    assert plot.wire_color.name().lower() in ("black", "#000000")
    assert plot.font_family == "sans-serif"
    assert plot.font_weight == 400 and plot.label_weight == 400
    assert renderer.labels and renderer.labels[0]["color"] == "#000000"

    plot.theme = "dark_background"
    assert plot.theme == "dark_background"
    assert plot.background.name() == "#000000"
    assert plot.text_color.name() == "#ffffff"
    assert plot.axis_color.name() == "#ffffff"
    assert plot.grid is True
    assert any(label["color"] == "#ffffff" for label in renderer.labels)

    plot.theme = "ggplot"
    assert plot.background.name().lower() == "#e5e5e5"
    assert plot.axis_color.name() == "#ffffff"
    assert plot.grid_color.name() == "#ffffff"
    assert plot.object_color.name().lower() == "#e24a33"
    assert explorer.sceneObject.color.name().lower() == "#e24a33"

    plot.theme = "classic"
    assert plot.font_family == "DejaVu Sans"
    with pytest.raises(KeyError):
        plot.set_theme("no-such-theme")
    assert plot.theme == "classic"
