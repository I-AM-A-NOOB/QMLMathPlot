"""Layer and MVVM tests: Qt-free geometry, model, QtQuick3D view-model and QML view."""
from __future__ import annotations

import math
import subprocess
import sys

import pytest

from qmlmathplot3d import (
    Camera3D,
    LineMesh,
    Plot3D,
    SceneObject,
    SceneRenderer,
    SurfaceGeometry,
    SurfaceMesh,
    regular_surface,
    wireframe_mesh,
)


def test_package_import_does_not_import_qt() -> None:
    code = (
        "import sys, qmlmathplot3d; "
        "assert not any(name.startswith('PySide6') for name in sys.modules), "
        "[n for n in sys.modules if n.startswith('PySide6')][:5]"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_camera_projection_and_signal_layers() -> None:
    plot = Plot3D()
    camera = plot.camera
    assert isinstance(camera, Camera3D)
    view = camera.curve_view()
    eye = camera.eye
    assert view.eye == pytest.approx((eye.x(), eye.y(), eye.z()))
    target = camera.target
    assert view.target == pytest.approx((target.x(), target.y(), target.z()))
    scene = camera.scene_eye
    assert (scene.x(), scene.y(), scene.z()) == pytest.approx((eye.x(), eye.z(), -eye.y()))

    orientation = []
    projection = []
    camera.orientationChanged.connect(lambda: orientation.append(1))
    camera.projectionChanged.connect(lambda: projection.append(1))
    camera.yaw = camera.yaw + 10.0
    assert orientation and not projection, "orbit only changes orientation"
    camera.distance = camera.distance * 0.5
    assert projection
    camera.set_viewport(800, 600)
    assert camera.viewport.x() == 800 and camera.viewport.y() == 600


def test_camera_pan_zoom_and_reset(app) -> None:
    plot = Plot3D()
    camera = plot.camera
    camera.set_viewport(900, 700)
    start = camera.target
    camera.pan_pixels(20.0, 0.0)
    moved = camera.target
    assert (moved.x(), moved.y(), moved.z()) != (start.x(), start.y(), start.z())
    camera.reset()
    reset = camera.target
    assert (reset.x(), reset.y(), reset.z()) == pytest.approx((0.0, 0.0, 0.0))

    # Zoom keeps the world point under the cursor on the same screen ray.
    yaw, pitch = math.radians(camera.yaw), math.radians(camera.pitch)
    right = (math.cos(yaw), math.sin(yaw), 0.0)
    up = (-math.sin(yaw) * math.sin(pitch),
          math.cos(yaw) * math.sin(pitch), math.cos(pitch))
    anchor_u, anchor_v = 0.25, 0.30
    target = camera.target
    base_distance = camera.distance
    half_h = base_distance * math.tan(math.radians(camera.fov) * 0.5)
    aspect = 900.0 / 700.0
    ux = (anchor_u - 0.5) * 2.0
    uy = (0.5 - anchor_v) * 2.0
    point = (
        target.x() + ux * half_h * aspect * right[0] + uy * half_h * up[0],
        target.y() + ux * half_h * aspect * right[1] + uy * half_h * up[1],
        target.z() + ux * half_h * aspect * right[2] + uy * half_h * up[2],
    )
    before = camera.curve_view().project(point)
    assert before is not None
    camera.zoom_by(0.5, anchor_u, anchor_v)
    for _ in range(300):
        camera._animate_step()
        if not camera._zoom_timer.isActive():
            break
    after = camera.curve_view().project(point)
    assert after is not None
    assert after[0] == pytest.approx(before[0], abs=1e-4)
    assert after[1] == pytest.approx(before[1], abs=1e-4)
    camera.reset()
    assert camera.distance == pytest.approx(9.0)


@pytest.mark.parametrize(
    ("yaw", "pitch"),
    [
        (0.0, 85.0),   # top-down, y axis vertical on screen
        (28.0, 24.0),  # home view
        (90.0, 40.0),
        (180.0, -30.0),
        (-45.0, 60.0),
    ],
)
def test_grab_pan_moves_the_scene_with_the_cursor_in_every_view(
    app, yaw: float, pitch: float
) -> None:
    plot = Plot3D()
    camera = plot.camera
    camera.set_viewport(900, 700)
    camera.set_view(yaw, pitch, 9.0, 0.0, 0.0, 0.0)
    before = camera.curve_view().project((0.0, 0.0, 0.0))
    assert before is not None
    dx, dy = 37.0, -23.0
    camera.pan_pixels(dx, dy)
    after = camera.curve_view().project((0.0, 0.0, 0.0))
    assert after is not None
    assert after[0] - before[0] == pytest.approx(dx, abs=1e-6)
    assert after[1] - before[1] == pytest.approx(dy, abs=1e-6)
    assert camera.distance == pytest.approx(9.0)


@pytest.mark.parametrize(
    ("yaw", "pitch"),
    [(0.0, 85.0), (90.0, 45.0), (28.0, 24.0)],
)
def test_zoom_keeps_the_anchor_point_fixed_in_every_view(
    app, yaw: float, pitch: float
) -> None:
    plot = Plot3D()
    camera = plot.camera
    camera.set_viewport(900, 700)
    camera.set_view(yaw, pitch, 9.0, 0.0, 0.0, 0.0)
    anchor_u, anchor_v = 0.25, 0.30
    yaw_r, pitch_r = math.radians(yaw), math.radians(pitch)
    right = (math.cos(yaw_r), math.sin(yaw_r), 0.0)
    up = (-math.sin(yaw_r) * math.sin(pitch_r),
          math.cos(yaw_r) * math.sin(pitch_r), math.cos(pitch_r))
    half_h = camera.distance * math.tan(math.radians(camera.fov) * 0.5)
    aspect = 900.0 / 700.0
    ux = (anchor_u - 0.5) * 2.0
    uy = (0.5 - anchor_v) * 2.0
    point = (
        ux * half_h * aspect * right[0] + uy * half_h * up[0],
        ux * half_h * aspect * right[1] + uy * half_h * up[1],
        ux * half_h * aspect * right[2] + uy * half_h * up[2],
    )
    before = camera.curve_view().project(point)
    assert before is not None
    camera.zoom_by(0.5, anchor_u, anchor_v)
    for _ in range(300):
        camera._animate_step()
        if not camera._zoom_timer.isActive():
            break
    after = camera.curve_view().project(point)
    assert after is not None
    assert after[0] == pytest.approx(before[0], abs=1e-4)
    assert after[1] == pytest.approx(before[1], abs=1e-4)


def test_keyboard_pan_moves_the_target_along_screen_right_and_up(app) -> None:
    plot = Plot3D()
    camera = plot.camera
    camera.set_viewport(900, 700)
    camera.set_view(0.0, 85.0, 9.0, 0.0, 0.0, 0.0)
    camera.pan_view(40.0, 0.0)
    target = camera.target
    assert (target.x(), target.y(), target.z()) == pytest.approx(
        (40.0 * camera.world_per_pixel, 0.0, 0.0)
    )
    camera.set_view(0.0, 85.0, 9.0, 0.0, 0.0, 0.0)
    camera.pan_view(0.0, 40.0)
    target = camera.target
    wpp = camera.world_per_pixel
    pitch = math.radians(85.0)
    assert (target.x(), target.y(), target.z()) == pytest.approx(
        (0.0, 40.0 * wpp * math.sin(pitch), 40.0 * wpp * math.cos(pitch))
    )


def test_camera_keyboard_orbit_and_pan_are_animated(app) -> None:
    plot = Plot3D()
    camera = plot.camera
    camera.set_viewport(900, 700)
    camera.set_view(28.0, 24.0, 9.0, 0.0, 0.0, 0.0)
    orientation: list[int] = []
    projection: list[int] = []
    camera.orientationChanged.connect(lambda: orientation.append(1))
    camera.projectionChanged.connect(lambda: projection.append(1))

    camera.animate_orbit(10.0, -5.0)
    assert camera.yaw == pytest.approx(28.0)
    assert camera.pitch == pytest.approx(24.0)
    assert camera._zoom_timer.isActive()
    for _ in range(300):
        camera._animate_step()
        if not camera._zoom_timer.isActive():
            break
    assert camera.yaw == pytest.approx(38.0)
    assert camera.pitch == pytest.approx(19.0)
    assert orientation and not projection

    orientation.clear()
    camera.animate_pan_pixels(60.0, 30.0)
    target_before = camera.target
    assert (target_before.x(), target_before.y(), target_before.z()) == pytest.approx(
        (0.0, 0.0, 0.0)
    )
    for _ in range(300):
        camera._animate_step()
        if not camera._zoom_timer.isActive():
            break
    target_after = camera.target
    assert (target_after.x(), target_after.y(), target_after.z()) != pytest.approx(
        (0.0, 0.0, 0.0)
    )
    assert projection and not orientation


def test_plot3d_objects_theme_and_list_model(app) -> None:
    plot = Plot3D()
    mesh = surface_mesh()
    wire = wireframe_mesh(mesh)
    assert isinstance(wire, LineMesh)
    obj = plot.add_mesh(mesh, name="wave")
    obj.set_wire_mesh(wire)
    assert isinstance(obj, SceneObject)
    assert plot.objects.rowCount() == 1
    assert plot.objects.at(0) is obj
    assert obj.color.name() == "#1f77b4"

    plot.theme = "ggplot"
    assert obj.color.name().lower() == "#e24a33"
    assert plot.background.name().lower() == "#e5e5e5"
    obj.color = "#123456"
    plot.theme = "default"
    assert obj.color.name() == "#123456", "explicit colour wins over theme changes"
    with pytest.raises(KeyError):
        plot.set_theme("missing")
    assert plot.theme == "default"

    wire_role = plot.objects.roleNames()
    assert b"sceneObject" in wire_role.values()
    assert plot.objects.remove(obj) is True
    assert plot.objects.rowCount() == 0


def _point_under_anchor(camera: Camera3D, anchor_u: float, anchor_v: float) -> tuple[float, float, float]:
    yaw, pitch = math.radians(camera.yaw), math.radians(camera.pitch)
    right = (math.cos(yaw), math.sin(yaw), 0.0)
    up = (-math.sin(yaw) * math.sin(pitch),
          math.cos(yaw) * math.sin(pitch), math.cos(pitch))
    target = camera.target
    half_h = camera.distance * math.tan(math.radians(camera.fov) * 0.5)
    aspect = camera.viewport.x() / camera.viewport.y()
    ux = (anchor_u - 0.5) * 2.0
    uy = (0.5 - anchor_v) * 2.0
    return (
        target.x() + ux * half_h * aspect * right[0] + uy * half_h * up[0],
        target.y() + ux * half_h * aspect * right[1] + uy * half_h * up[1],
        target.z() + ux * half_h * aspect * right[2] + uy * half_h * up[2],
    )


def test_camera_zoom_anchor_is_fixed_every_frame(app) -> None:
    plot = Plot3D()
    camera = plot.camera
    camera.set_viewport(900, 700)
    camera.set_view(28.0, 24.0, 9.0, 0.0, 0.0, 0.0)
    anchor = (0.25, 0.30)
    point = _point_under_anchor(camera, *anchor)
    before = camera.curve_view().project(point)
    assert before is not None
    camera.zoom_by(0.5, *anchor)
    try:
        for _ in range(5):
            camera._animate_step(1.0 / 60.0)
            mid = camera.curve_view().project(point)
            assert mid is not None
            assert mid[0] == pytest.approx(before[0], abs=1e-4)
            assert mid[1] == pytest.approx(before[1], abs=1e-4)
    finally:
        camera.stop_animation()


def test_camera_zoom_motion_is_frame_rate_independent(app) -> None:
    plots = []
    cameras = []
    for _ in range(2):
        plot = Plot3D()
        plots.append(plot)
        camera = plot.camera
        camera.set_viewport(900, 700)
        camera.set_view(28.0, 24.0, 9.0, 0.0, 0.0, 0.0)
        camera.animationDuration = 160
        camera.zoom_by(0.5, 0.25, 0.30)
        cameras.append(camera)
    slow, fast = cameras
    try:
        for _ in range(15):
            slow._animate_step(1.0 / 60.0)
        for _ in range(60):
            fast._animate_step(1.0 / 240.0)
        assert slow.distance == pytest.approx(fast.distance, rel=1e-9)
        target_slow, target_fast = slow.target, fast.target
        assert (target_slow.x(), target_slow.y(), target_slow.z()) == pytest.approx(
            (target_fast.x(), target_fast.y(), target_fast.z()), rel=1e-9
        )
    finally:
        slow.stop_animation()
        fast.stop_animation()


def test_camera_rapid_zooms_accumulate_and_zero_duration_is_immediate(app) -> None:
    plot = Plot3D()
    camera = plot.camera
    camera.set_viewport(900, 700)
    camera.set_view(28.0, 24.0, 9.0, 0.0, 0.0, 0.0)
    camera.animationDuration = 160
    camera.zoom_by(0.5, 0.25, 0.30)
    camera.zoom_by(0.5, 0.25, 0.30)
    try:
        for _ in range(1000):
            camera._animate_step(1.0 / 60.0)
            if not camera._zoom_timer.isActive():
                break
        assert not camera._zoom_timer.isActive()
        assert camera.distance == pytest.approx(9.0 * 0.25)
        camera.animationDuration = 0
        camera.set_view(28.0, 24.0, 9.0, 0.0, 0.0, 0.0)
        camera.zoom_by(0.5, 0.25, 0.30)
        assert camera.distance == pytest.approx(4.5)
        assert not camera._zoom_timer.isActive()
    finally:
        camera.stop_animation()


def surface_mesh():
    return regular_surface(
        lambda x, y: math.sin(x) * math.cos(y),
        x_range=(-1.0, 1.0),
        y_range=(-1.0, 1.0),
        resolution=4,
    )


def test_surface_geometry_infers_triangle_and_line_primitives(app) -> None:
    mesh = surface_mesh()
    wire = wireframe_mesh(mesh)
    triangles = SurfaceGeometry(mesh, two_sided=True)
    lines = SurfaceGeometry(wire)
    assert triangles.primitive == "triangles"
    assert lines.primitive == "lines"
    assert len(triangles.mesh.qtquick3d_bytes(two_sided=True)[1]) > 0
    assert len(lines.mesh.qtquick3d_bytes()[1]) == 8 * wire.line_count
    with pytest.raises(TypeError):
        SurfaceGeometry("not a mesh")  # type: ignore[arg-type]


def test_surface_geometry_skips_redundant_uploads(app, monkeypatch) -> None:
    mesh = surface_mesh()
    calls = 0
    original = SurfaceMesh.qtquick3d_bytes

    def counting_pack(self, **kwargs):
        nonlocal calls
        calls += 1
        return original(self, **kwargs)

    monkeypatch.setattr(SurfaceMesh, "qtquick3d_bytes", counting_pack)
    geometry = SurfaceGeometry(mesh)
    assert calls == 1
    geometry.set_mesh(mesh)
    assert calls == 1
    geometry.set_mesh(mesh, two_sided=True)
    assert calls == 2
    geometry.set_mesh(mesh, two_sided=True)
    assert calls == 2
    geometry.set_two_sided(False)
    assert calls == 3
    geometry.set_two_sided(False)
    assert calls == 3


def test_scene_object_mesh_and_side_update_uploads_once(app, monkeypatch) -> None:
    plot = Plot3D()
    renderer = SceneRenderer()
    renderer.plot = plot
    mesh = surface_mesh()
    obj = plot.add_mesh(mesh)
    geometry = renderer.geometry_for(obj)
    calls = 0
    original = SurfaceMesh.qtquick3d_bytes

    def counting_pack(self, **kwargs):
        nonlocal calls
        calls += 1
        return original(self, **kwargs)

    monkeypatch.setattr(SurfaceMesh, "qtquick3d_bytes", counting_pack)
    replacement = regular_surface(
        lambda x, y: x - y, x_range=(-1.0, 1.0), y_range=(-1.0, 1.0), resolution=3
    )
    obj.set_mesh(replacement, two_sided=False)
    assert calls == 1
    assert geometry.mesh is replacement
    assert obj.mesh is replacement
    assert obj.twoSided is False


def test_scene_renderer_adapts_model_axes_and_objects(app) -> None:
    plot = Plot3D()
    renderer = SceneRenderer()
    renderer.plot = plot
    assert renderer.labels and renderer.gridGeometry.mesh.triangle_count > 0

    mesh = surface_mesh()
    wire = wireframe_mesh(mesh)
    obj = plot.add_mesh(mesh, name="surface")
    obj.set_wire_mesh(wire)
    assert renderer.renderObjects.rowCount() == 1
    index = renderer.renderObjects.index(0, 0)
    roles = {v: k for k, v in renderer.renderObjects.roleNames().items()}
    assert renderer.renderObjects.data(index, roles[b"sceneObject"]) is obj
    surface_geometry = renderer.renderObjects.data(index, roles[b"geometry"])
    wire_geometry = renderer.renderObjects.data(index, roles[b"wireGeometry"])
    assert surface_geometry.primitive == "triangles"
    assert wire_geometry.primitive == "lines"

    # Style changes rebuild axes/labels and auto-coloured objects.
    plot.theme = "dark_background"
    assert renderer.labels[0]["color"] == "#ffffff"
    assert obj.color.name() == plot.object_color.name()

    # Panned z hides the z=0 grid and surfaces clipped by the update.
    plot.camera.target = (0.0, 0.0, -6.0)
    assert renderer.gridGeometry.mesh.triangle_count == 0
    plot.camera.target = (0.0, 0.0, 0.0)
    assert renderer.gridGeometry.mesh.triangle_count > 0

    plot.remove_object(obj)
    assert renderer.renderObjects.rowCount() == 0


@pytest.mark.gui
def test_plot3d_view_and_widget_render_offscreen(app) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QApplication

    from qmlmathplot3d import MathPlot3DWidget

    assert isinstance(QApplication.instance(), QApplication)
    widget = MathPlot3DWidget()
    widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    widget.resize(360, 260)
    widget.show()
    widget.plot.add_mesh(surface_mesh(), name="surface")
    for _ in range(20):
        app.processEvents()
    image = widget._quick.grabFramebuffer()
    assert not image.isNull()
    bg = QColor(widget.plot.background)
    non_bg = 0
    for y in range(0, image.height(), 4):
        for x in range(0, image.width(), 4):
            color = QColor(image.pixel(x, y))
            if (abs(color.red() - bg.red()) + abs(color.green() - bg.green())
                    + abs(color.blue() - bg.blue()) > 20):
                non_bg += 1
    assert non_bg > 100, "Plot3DView must draw axes/grid/surface offscreen"
    widget.close()


def test_explorer_automatic_camera_rebuild_uses_plot3d_camera(app) -> None:
    import importlib.util
    from pathlib import Path

    pytest.importorskip("sympy")
    path = (Path(__file__).resolve().parents[3] / "examples" / "qmlmathplot3d"
            / "explorer_qtquick.py")
    spec = importlib.util.spec_from_file_location("explorer_qtquick_mvvm", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    explorer = module.SurfaceExplorer(async_refine=True)
    explorer.rebuild()
    initial = explorer.sceneObject.mesh
    # A direct camera change (as Plot3DView performs) must drive live rebuild + settle.
    explorer.plot.camera.set_viewport(800, 600)
    live = explorer.sceneObject.mesh
    assert live is not None and live is not initial
    explorer._settle_timer.stop()
    explorer._settle()
    assert explorer._builder is not None
    while explorer._builder is not None:
        explorer._refine_step()
    settled = explorer.sceneObject.mesh
    assert settled is not live
