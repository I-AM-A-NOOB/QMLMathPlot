"""Explorer view-change policy for the three geometry modes (GGB updateForView)."""
from __future__ import annotations

import importlib.util
import math
from pathlib import Path

import pytest

pytest.importorskip("sympy")


def _explorer_module():
    path = Path(__file__).resolve().parents[1] / "examples" / "explorer_qtquick.py"
    spec = importlib.util.spec_from_file_location("explorer_qtquick", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class _Geometry:
    def __init__(self) -> None:
        self.mesh = None

    def set_mesh(self, mesh) -> None:
        self.mesh = mesh

    def set_two_sided(self, two_sided: bool) -> None:
        self.two_sided = two_sided


def test_implicit_responds_to_zoom_but_not_rotation() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry)
    explorer.setMode("implicit")
    initial = geometry.mesh
    assert initial is not None and initial.triangle_count > 0

    explorer.setCamera(28.0, 24.0, 6.0, 900.0, 700.0, interactive=True)
    zoomed = geometry.mesh
    assert zoomed is not initial
    assert zoomed is not None and zoomed.triangle_count > 0

    explorer.setCamera(28.0, 24.0, 6.0, 900.0, 700.0, interactive=False)
    refined = geometry.mesh
    assert refined is not zoomed, "settling a zoom must refine the preview"

    explorer.setCamera(45.0, 24.0, 6.0, 900.0, 700.0, interactive=True)
    assert geometry.mesh is refined, "rotation must keep the implicit mesh"

    explorer.setCamera(45.0, 24.0, 6.0, 900.0, 700.0, interactive=False)
    assert geometry.mesh is refined, "a settled rotation still must not rebuild"


def test_curve_resamples_on_zoom_and_keeps_on_rotation() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry)
    explorer.setMode("curve")
    initial = geometry.mesh
    assert initial is not None and initial.triangle_count > 0

    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    zoomed = geometry.mesh
    assert zoomed is not initial
    assert zoomed is not None and zoomed.triangle_count > 0

    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    refined = geometry.mesh
    assert refined is not zoomed

    explorer.setCamera(45.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    assert geometry.mesh is refined, "rotation must keep the curve mesh"

    explorer.setCamera(45.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    assert geometry.mesh is refined


def test_implicit_live_preview_is_capped_then_refined() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry)
    explorer.setMode("implicit")
    initial = geometry.mesh

    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    preview = geometry.mesh
    assert preview is not initial and preview is not None
    assert preview.triangle_count < 1000, "live preview must stay coarse"

    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    refined = geometry.mesh
    assert refined is not preview
    assert refined is not None and refined.triangle_count > preview.triangle_count


def test_curve_demo_range_is_bounded_by_the_declared_window() -> None:
    """Like GGB's Curve(), the parameter interval is bounded and must not grow with zoom."""
    from qmlmathplot3d import camera_axis_layout

    module = _explorer_module()
    fn = module._make_curve3d("cos(t), sin(t), t / 3")
    extents, _step = camera_axis_layout(15.0, 45.0, 900, 700)
    lo, hi = module._auto_curve_t_range(fn, extents)
    assert -2.0 * math.pi <= lo < 0.0 < hi <= 2.0 * math.pi
    # Zooming out further does not expand the parameter window.
    wider = module._auto_curve_t_range(fn, (extents[0] * 10.0, extents[1] * 10.0,
                                            extents[2] * 10.0))
    assert wider == pytest.approx((-2.0 * math.pi, 2.0 * math.pi))


def test_curve_demo_range_follows_the_visible_extent() -> None:
    module = _explorer_module()
    fn = module._make_curve3d("cos(t), sin(t), t / 3")
    small = module._auto_curve_t_range(fn, (3.0, 3.0, 2.0))
    large = module._auto_curve_t_range(fn, (6.0, 6.0, 4.0))
    assert large[0] < small[0] and large[1] > small[1]
    circle = module._make_curve3d("cos(t), sin(t), 0")
    assert module._auto_curve_t_range(circle, (3.0, 3.0, 2.0)) == (-2.0 * math.pi, 2.0 * math.pi)


def test_curve_mesh_follows_zoom_but_not_rotation() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry)
    explorer.setMode("curve")
    initial = geometry.mesh
    assert initial is not None
    z_initial = initial.bounds_max[2]

    explorer.setCamera(28.0, 24.0, 15.0, 900.0, 700.0, interactive=False)
    zoomed = geometry.mesh
    assert zoomed is not None and zoomed is not initial
    assert zoomed.bounds_max[2] > z_initial

    explorer.setCamera(45.0, 24.0, 15.0, 900.0, 700.0, interactive=False)
    assert geometry.mesh is zoomed, "rotation alone must not rebuild the curve"


def test_circle_mode_rebuilds_on_zoom_not_rotation() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry)
    explorer.setMode("circle")
    initial = geometry.mesh
    assert initial is not None and initial.triangle_count > 0

    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    zoomed = geometry.mesh
    assert zoomed is not initial and zoomed is not None
    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    assert geometry.mesh is not zoomed

    settled = geometry.mesh
    explorer.setCamera(45.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    assert geometry.mesh is settled
    explorer.setCamera(45.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    assert geometry.mesh is settled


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
    geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry)
    explorer.setMode("implicit")
    explorer.setCamera(28.0, 24.0, 9.0, 900.0, 700.0, interactive=False)
    far = geometry.mesh
    explorer.setCamera(28.0, 24.0, 2.5, 900.0, 700.0, interactive=False)
    near = geometry.mesh
    assert far is not None and near is not None
    assert near.vertex_count > far.vertex_count


def test_infinite_zoom_is_not_clamped_and_survives_extremes() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry)
    explorer.setMode("surface")
    for distance in (0.001, 1e-5, 1e4):
        explorer.setView(28.0, 24.0, distance, 900.0, 700.0, False, 0.0, 0.0, 0.0)
        assert explorer._view_distance == pytest.approx(distance)
        assert explorer.error == ""
        assert geometry.mesh is not None
        assert geometry.mesh.triangle_count > 0


def test_pan_target_moves_sampling_and_axes_center() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry)
    explorer.setMode("surface")
    # QtQuick3D scene target (1, 2, 3) -> math target (1, -3, 2)
    explorer.setView(28.0, 24.0, 9.0, 900.0, 700.0, False, 1.0, 2.0, 3.0)
    assert explorer._target == pytest.approx((1.0, -3.0, 2.0))
    mesh = geometry.mesh
    assert mesh is not None
    cx = 0.5 * (mesh.bounds_min[0] + mesh.bounds_max[0])
    cy = 0.5 * (mesh.bounds_min[1] + mesh.bounds_max[1])
    assert cx == pytest.approx(1.0, abs=0.05)
    assert cy == pytest.approx(-3.0, abs=0.05)
    layout_center = explorer._layout[2]
    assert layout_center == pytest.approx((1.0, -3.0, 2.0))


def test_panned_z_clips_explicit_surface_and_grid_to_visible_cube() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    grid_geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry, grid_geometry=grid_geometry)
    explorer.setMode("surface")

    explorer.setView(28.0, 24.0, 9.0, 900.0, 700.0, False, 0.0, -6.0, 0.0)
    assert geometry.mesh is not None and geometry.mesh.triangle_count == 0
    assert grid_geometry.mesh is not None and grid_geometry.mesh.triangle_count == 0

    explorer.setView(28.0, 24.0, 9.0, 900.0, 700.0, False, 0.0, 0.0, 0.0)
    assert geometry.mesh is not None and geometry.mesh.triangle_count > 0
    assert grid_geometry.mesh is not None and grid_geometry.mesh.triangle_count > 0


def test_explicit_surface_stays_clipped_after_async_refinement() -> None:
    from qmlmathplot3d import camera_axis_layout

    module = _explorer_module()
    geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry, async_refine=True)
    explorer.setMode("surface")
    explorer.setView(28.0, 24.0, 9.0, 900.0, 700.0, False, 0.0, -1.8, 0.0)
    while explorer._builder is not None:
        explorer._refine_step()
    mesh = geometry.mesh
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
    expressions = (
        "x*x + x*y + y*y + z*z - 1",
        "x*y - 1",
        "x*y - z",
        "(x+y)**2 - x - z",
    )
    for text in expressions:
        geometry = _Geometry()
        explorer = module.SurfaceExplorer(geometry)
        explorer.setMode("implicit")
        explorer.setExpression(text)
        assert explorer._quadric is not None
        assert module._quadric_rotation(explorer._quadric) is not None
        mesh = geometry.mesh
        assert mesh is not None and mesh.triangle_count > 0, text
        assert explorer.error == ""
        fn = sp.lambdify((x, y, z), parse_expr(text, local_dict={"x": x, "y": y, "z": z}),
                         modules="math")
        samples = mesh.positions[:200]
        residual = max(abs(fn(*p)) for p in samples)
        assert residual < 0.05, (text, residual)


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
    cases = {
        "x + y + z - 1": 1,
        "x*x - 1": 2,
        "x*x - y*y": 2,
        "x*y": 2,
    }
    for text, plane_count in cases.items():
        quadric = module._quadric_from_expression(text)
        assert quadric is not None and quadric[0] == "planes", text
        assert len(quadric[1]) == plane_count, text
        geometry = _Geometry()
        explorer = module.SurfaceExplorer(geometry)
        explorer.setMode("implicit")
        explorer.setExpression(text)
        assert explorer._quadric is not None and explorer._quadric[0] == "planes"
        mesh = geometry.mesh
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


def test_parametric_mode_builds_surface_and_uses_explicit_u_v_ranges() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry)
    explorer.setMode("parametric")
    assert explorer.mode == "parametric"
    assert "cos(u)" in explorer.expression and "cos(v)" in explorer.expression
    assert explorer.error == ""
    mesh = geometry.mesh
    assert mesh is not None and mesh.triangle_count > 0
    assert mesh.bounds_min[0] == pytest.approx(-3.0, abs=1e-5)
    assert mesh.bounds_max[0] == pytest.approx(3.0, abs=1e-5)
    assert mesh.bounds_min[2] == pytest.approx(-1.0, abs=1e-5)
    assert mesh.bounds_max[2] == pytest.approx(1.0, abs=1e-5)
    assert explorer.paramUMin is None and explorer.paramVMax is None

    explorer.set_parametric_range(-math.pi / 2, math.pi / 2,
                                  -math.pi / 2, math.pi / 2)
    assert explorer.paramUMin == pytest.approx(-math.pi / 2)
    assert explorer.paramVMax == pytest.approx(math.pi / 2)
    half = geometry.mesh
    assert half is not None
    assert half.bounds_min[0] >= -1e-6
    assert half.bounds_min[2] == pytest.approx(-1.0, abs=1e-5)

    explorer.drawParametricInput("cos(u), sin(u), v", "0", "3.14", "0", "1")
    assert explorer.error == ""
    assert explorer.expression == "cos(u), sin(u), v"
    panel = geometry.mesh
    assert panel is not None
    assert panel.bounds_min[2] == pytest.approx(0.0, abs=1e-6)
    assert panel.bounds_max[2] == pytest.approx(1.0, abs=1e-6)
    assert panel.bounds_min[1] >= -1e-6

    previous = geometry.mesh
    explorer.drawParametricInput("cos(u), sin(u), v", "0", "", "0", "1")
    assert "both u" in explorer.error
    assert geometry.mesh is previous
    assert explorer.paramUMin == pytest.approx(0.0)
    assert explorer.paramUMax == pytest.approx(3.14)

    explorer.set_parametric_range(None, None, None, None)
    assert explorer.paramUMin is None and explorer.paramUMax is None
    assert explorer.paramVMin is None and explorer.paramVMax is None


def test_parametric_async_refinement_finishes_with_a_mesh() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry, async_refine=True)
    explorer.setMode("parametric")
    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    assert geometry.mesh is not None
    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    assert explorer._builder is not None
    guard = 0
    while explorer._builder is not None:
        explorer._refine_step()
        guard += 1
        assert guard < 500
    mesh = geometry.mesh
    assert mesh is not None and mesh.triangle_count > 0
    assert explorer.buildMs > 0.0


def test_parametric_mode_wireframe_and_zoom_policy() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    wire = _Geometry()
    explorer = module.SurfaceExplorer(geometry, wire_geometry=wire)
    explorer.setMode("parametric")
    explorer.wireframeVisible = True
    assert wire.mesh is not None and wire.mesh.line_count > 0
    initial = geometry.mesh
    assert initial is not None and initial.triangle_count > 0

    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    zoomed = geometry.mesh
    assert zoomed is not initial and zoomed is not None
    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    settled = geometry.mesh
    assert settled is not zoomed

    explorer.setCamera(45.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    assert geometry.mesh is settled
    explorer.setCamera(45.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    assert geometry.mesh is settled


def test_ellipse_mode_rebuilds_on_zoom_and_keeps_on_rotation() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry)
    explorer.setMode("ellipse")
    initial = geometry.mesh
    assert initial is not None and initial.triangle_count > 0

    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    zoomed = geometry.mesh
    assert zoomed is not initial and zoomed is not None
    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    settled = geometry.mesh
    assert settled is not zoomed

    explorer.setCamera(45.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    assert geometry.mesh is settled
    explorer.setCamera(45.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    assert geometry.mesh is settled


def test_implicit_mode_uses_analytic_quadric_meshes() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry)
    explorer.setMode("implicit")
    for expression, kind in (
        ("x*x + y*y - z*z - 1", "hyperboloid_one"),
        ("x*x + y*y - z*z", "cone"),
        ("x*x + y*y - 1", "cylinder"),
        ("z - x*x", "parabolic_cylinder"),
    ):
        explorer.setExpression(expression)
        assert explorer._quadric is not None
        assert explorer._quadric[0] == kind
        assert geometry.mesh is not None and geometry.mesh.triangle_count > 0


def test_conic_modes_build_tubes() -> None:
    module = _explorer_module()
    for mode, expression in (
        ("circle", "2"), ("ellipse", "3, 1"),
        ("hyperbola", "1, 1"), ("parabola", "1"),
    ):
        geometry = _Geometry()
        explorer = module.SurfaceExplorer(geometry)
        explorer.setMode(mode)
        explorer.setExpression(expression)
        assert explorer.error == ""
        assert geometry.mesh is not None
        assert geometry.mesh.triangle_count > 0
        assert geometry.mesh.positions, mode

    bad = _Geometry()
    explorer = module.SurfaceExplorer(bad)
    explorer.setMode("ellipse")
    previous = bad.mesh
    explorer.setExpression("1, -2")
    assert "positive" in explorer.error
    assert bad.mesh is previous


def test_explorer_themes_style_axes_and_keep_the_z0_grid_plane() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry)
    explorer.rebuild()
    assert explorer.theme == "default"
    assert explorer.backgroundColor.lower() in ("white", "#ffffff")
    assert explorer.gridVisible is True, "GGB z=0 grid plane remains the default"
    assert explorer.objectColor == "#1f77b4"
    assert explorer.wireColor.lower() in ("black", "#000000")
    assert explorer.wireOpacity == 1.0
    assert explorer.fontFamily == "sans-serif"
    assert explorer.fontWeight == 400
    assert explorer.labelWeight == 400
    default_layout = explorer._layout
    assert default_layout is not None

    explorer.setTheme("dark_background")
    assert explorer.theme == "dark_background"
    assert explorer.backgroundColor == "black"
    assert explorer.textColor == "white"
    assert explorer.axisColor == "white"
    assert explorer.gridVisible is True
    assert explorer._layout is not default_layout
    assert any(label["color"] == "white" for label in explorer.labels)

    explorer.setTheme("ggplot")
    assert explorer.backgroundColor == "#E5E5E5"
    assert explorer.axisColor == "white"
    assert explorer.gridColor == "white"
    assert explorer.objectColor == "#E24A33"

    explorer.setTheme("classic")
    assert explorer.fontFamily == "DejaVu Sans"

    with pytest.raises(KeyError):
        explorer.setTheme("no-such-theme")
    assert explorer.theme == "classic", "a failed lookup must keep the current theme"


def test_panned_large_sphere_uses_the_partial_visibility_window() -> None:
    from qmlmathplot3d import sphere_mesh

    module = _explorer_module()
    geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry)
    explorer.setMode("implicit")
    explorer.setExpression("x*x + y*y + z*z - 100")
    # Scene target (9, 0, 0) = math (9, 0, 0); the cube [~5.9, ~12.1] cuts a cap
    # near x = 10 of the radius-10 sphere centred at the origin.
    explorer.setView(28.0, 24.0, 9.0, 900.0, 700.0, False, 9.0, 0.0, 0.0)
    mesh = geometry.mesh
    assert mesh is not None and mesh.triangle_count > 0
    full = sphere_mesh((0.0, 0.0, 0.0), 10.0, explorer._camera_view())
    assert mesh.vertex_count < full.vertex_count // 2
    assert all(-5.0 - 1e-6 <= p[0] <= 13.0 + 1e-6 for p in mesh.positions)


def test_curve_mode_mesh_uses_the_ggb_brush_budget() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry)
    explorer.setMode("curve")
    explorer.setExpression("cos(t), sin(t), t / 3")
    mesh = geometry.mesh
    assert mesh is not None
    # The default view uses the bounded +-2*pi parameter window and GGB's 8-side brush;
    # previously the auto-range expanded to +-25 and the 16-side tube exceeded 12k tris.
    assert mesh.triangle_count < 6000
    assert mesh.triangle_count % (8 * 2) == 0


def test_curve_explicit_parameter_interval_takes_precedence() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry)
    explorer.setMode("curve")
    assert explorer.curveTMin is None and explorer.curveTMax is None
    auto_mesh = geometry.mesh
    assert auto_mesh is not None
    # Default helix z = t/3 spans +-2pi/3 with the bounded auto window.
    assert auto_mesh.bounds_max[2] > 1.0

    explorer.set_curve_range(-0.75, 0.75)
    explicit = geometry.mesh
    assert explicit is not None and explicit is not auto_mesh
    assert explicit.bounds_max[2] == pytest.approx(0.25, abs=0.02)
    assert explicit.bounds_min[2] == pytest.approx(-0.25, abs=0.02)
    assert explorer.curveTMin == pytest.approx(-0.75)
    assert explorer.curveTMax == pytest.approx(0.75)

    # Clearing goes back to the bounded auto window.
    explorer.set_curve_range(None, None)
    restored = geometry.mesh
    assert restored is not None and restored.bounds_max[2] > 1.0


def test_curve_explicit_range_does_not_grow_triangles_with_zoom() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry)
    explorer.setMode("curve")
    explorer.set_curve_range(-math.pi, math.pi)
    near = geometry.mesh
    assert near is not None
    explorer.setCamera(28.0, 24.0, 0.05, 900.0, 700.0, interactive=False)
    zoomed = geometry.mesh
    assert zoomed is not None
    # Same explicit interval: the plotter's division/bisection budget bounds the mesh.
    assert zoomed.triangle_count <= near.triangle_count * 2


def test_curve_range_validation_keeps_previous_mesh_and_reports_error() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry)
    explorer.setMode("curve")
    explorer.set_curve_range(-1.0, 1.0)
    before = geometry.mesh
    assert before is not None

    with pytest.raises(ValueError):
        explorer.set_curve_range(2.0, -2.0)
    with pytest.raises(ValueError):
        explorer.set_curve_range(-1.0, None)
    assert geometry.mesh is before
    assert explorer.curveTMin == pytest.approx(-1.0)

    # drawInput is the QML path: an invalid string shows the error, keeps state/mesh.
    explorer.drawInput("cos(t), sin(t), t / 3", "2", "-2")
    assert "t min" in explorer.error
    assert geometry.mesh is before
    assert explorer.curveTMin == pytest.approx(-1.0)
    explorer.drawInput("cos(t), sin(t), t / 3", "-0.5", "0.5")
    assert explorer.error == ""
    assert explorer.curveTMin == pytest.approx(-0.5)
    assert explorer.curveTMax == pytest.approx(0.5)
    assert geometry.mesh is not before


def _fixed_wire_axes(wire_mesh) -> tuple[set[float], set[float]]:
    x_fixed: set[float] = set()
    y_fixed: set[float] = set()
    for i in range(0, len(wire_mesh.indices), 2):
        a = wire_mesh.positions[wire_mesh.indices[i]]
        b = wire_mesh.positions[wire_mesh.indices[i + 1]]
        if abs(a[0] - b[0]) <= 1e-8:
            x_fixed.add(round(a[0], 6))
        elif abs(a[1] - b[1]) <= 1e-8:
            y_fixed.add(round(a[1], 6))
        else:
            raise AssertionError(f"wireframe segment is diagonal: {a} -> {b}")
    return x_fixed, y_fixed


def test_surface_wireframe_uses_uniform_parameter_lines_on_adaptive_mesh() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    wire = _Geometry()
    explorer = module.SurfaceExplorer(geometry, wire_geometry=wire)
    explorer.rebuild()
    explorer.wireframeVisible = True
    mesh = geometry.mesh
    assert mesh is not None and wire.mesh is not None
    assert wire.mesh.line_count > 0
    assert wire.mesh.positions != mesh.positions
    x_fixed, y_fixed = _fixed_wire_axes(wire.mesh)
    step = explorer._wire_step
    assert x_fixed and y_fixed
    assert all(abs(value / step - round(value / step)) <= 1e-6
               for value in x_fixed | y_fixed)
    # Every fixed line is spaced by the uniform axis step (no 1/2/4 quadtree cells).
    xs = sorted(x_fixed)
    ys = sorted(y_fixed)
    if len(xs) > 1:
        assert all(abs((xs[i + 1] - xs[i]) - step) <= 1e-6 for i in range(len(xs) - 1))
    if len(ys) > 1:
        assert all(abs((ys[i + 1] - ys[i]) - step) <= 1e-6 for i in range(len(ys) - 1))

    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    live_mesh = geometry.mesh
    assert live_mesh is not None and wire.mesh is not None and wire.mesh.line_count > 0
    live_x, live_y = _fixed_wire_axes(wire.mesh)
    assert live_x and live_y
    # The final adaptive mesh and its fixed-spacing wireframe update together.
    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    final_mesh = geometry.mesh
    assert final_mesh is not None and wire.mesh is not None
    assert final_mesh is not live_mesh
    assert wire.mesh.line_count > 0
    final_x, final_y = _fixed_wire_axes(wire.mesh)
    assert final_x and final_y


def test_general_implicit_wireframe_uses_uniform_coordinate_plane_slices() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    wire = _Geometry()
    explorer = module.SurfaceExplorer(geometry, wire_geometry=wire)
    explorer.setMode("implicit")
    explorer.setExpression("sin(x)*sin(y)*sin(z) - 0.2")
    explorer.wireframeVisible = True
    mesh = geometry.mesh
    assert mesh is not None and wire.mesh is not None
    assert explorer._quadric is None
    assert wire.mesh.line_count > 0
    assert wire.mesh.positions != mesh.positions
    # Every slice segment lies in a fixed coordinate plane at a uniform axis step,
    # rather than exposing the Marching-Cubes triangulation edges.
    step = explorer._wire_step
    assert step > 0.0
    fixed_axes: set[int] = set()
    for i in range(0, len(wire.mesh.indices), 2):
        a = wire.mesh.positions[wire.mesh.indices[i]]
        b = wire.mesh.positions[wire.mesh.indices[i + 1]]
        fixed = [axis for axis in range(3) if abs(a[axis] - b[axis]) <= 1e-8]
        assert fixed
        matched = False
        for axis in fixed:
            if abs(a[axis] / step - round(a[axis] / step)) <= 1e-6:
                fixed_axes.add(axis)
                matched = True
        assert matched, f"slice segment is not on a uniform coordinate plane: {a} -> {b}"
        for p in (a, b):
            assert all(mesh.bounds_min[k] - 1e-6 <= p[k] <= mesh.bounds_max[k] + 1e-6
                       for k in range(3))
    assert len(fixed_axes) >= 2
    explorer.wireframeVisible = False
    assert wire.mesh is not None and wire.mesh.line_count == 0


def test_analytic_quadric_wireframe_follows_the_active_surface() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    wire = _Geometry()
    explorer = module.SurfaceExplorer(geometry, wire_geometry=wire)
    assert explorer.wireframeVisible is False
    explorer.setMode("implicit")
    explorer.setExpression("x*x + y*y + z*z - 1")
    assert wire.mesh is not None and wire.mesh.line_count == 0
    explorer.wireframeVisible = True
    assert wire.mesh is not None and wire.mesh.line_count > 0
    assert explorer.wireframeVisible is True
    explorer.setExpression("x*x/4 + y*y/4 + z*z - 1")
    assert wire.mesh is not None and wire.mesh.line_count > 0
    explorer.setMode("surface")
    assert wire.mesh is not None and wire.mesh.line_count > 0
    explorer.setMode("circle")
    assert wire.mesh is not None and wire.mesh.line_count == 0
