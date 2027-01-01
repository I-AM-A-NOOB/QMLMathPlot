"""Optional Matplotlib hand-off tests for 3-D scenes.

matplotlib stays an optional extra: this file checks for it with ``find_spec`` at collection
time and imports it only inside the test bodies, so a cold test session does not pull
matplotlib in before the Qt Quick tests.
"""

from __future__ import annotations

import importlib.util
import math
import subprocess
import sys

import pytest

from qmlmathplot3d import LineMesh, Plot3D, implicit_surface, regular_surface, wireframe_mesh

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("matplotlib") is None,
    reason="the 3-D hand-off needs the matplotlib extra",
)


def _object_collections(axes) -> list[object]:
    return [
        collection for collection in axes.collections
        if (collection.get_gid() or "").startswith(("qmp-mesh-", "qmp-wire-"))
    ]


def _plot() -> Plot3D:
    plot = Plot3D()
    plot.add_mesh(
        regular_surface(
            lambda x, y: x * x - y * y,
            x_range=(-2.0, 2.0),
            y_range=(-2.0, 2.0),
            resolution=8,
        ),
        color="#1f77b4",
        name="saddle",
        wire_mesh=None,
    )
    return plot


def test_importing_the_package_does_not_import_matplotlib() -> None:
    script = "import qmlmathplot3d, sys; print('matplotlib' in sys.modules)"
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "False", "importing qmlmathplot3d imported matplotlib"


def test_missing_matplotlib_names_the_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "matplotlib", None)
    with pytest.raises(ImportError, match=r"qmlmathplot3d\[matplotlib\]"):
        _plot().to_matplotlib()


def test_figure_maps_camera_limits_objects_and_style() -> None:
    plot = _plot()
    plot.background = "#101010"
    plot.grid = False
    plot.axis_color = "#202020"
    plot.camera.set_viewport(800.0, 600.0)
    plot.camera.set_view(40.0, 25.0, 7.0, 0.5, -0.25, 0.75)
    plot.camera.fov = 60.0
    figure = plot.to_matplotlib()
    assert len(figure.axes) == 1
    axes = figure.axes[0]
    assert axes.name == "3d"
    assert axes.elev == pytest.approx(25.0)
    assert axes.azim == pytest.approx(40.0 - 90.0)
    assert axes._focal_length == pytest.approx(1.0 / math.tan(math.radians(30.0)))
    extents = plot.camera.axis_extents
    target = plot.camera.target
    assert axes.get_xlim() == pytest.approx((target.x() - extents.x(), target.x() + extents.x()))
    assert axes.get_ylim() == pytest.approx((target.y() - extents.y(), target.y() + extents.y()))
    assert axes.get_zlim() == pytest.approx((target.z() - extents.z(), target.z() + extents.z()))
    assert axes.axison is False
    assert [type(c).__name__ for c in _object_collections(axes)] == ["Poly3DCollection"]
    assert axes.get_facecolor()[:3] == pytest.approx((0x10 / 255, 0x10 / 255, 0x10 / 255))
    assert not any(c.get_gid() == "qmp-grid" for c in axes.collections)
    axis_collection = next(c for c in axes.collections if c.get_gid() == "qmp-axes")
    assert axis_collection.get_color()[0][:3] == pytest.approx((0x20 / 255,) * 3)
    assert {"x", "y", "z"} <= {text.get_text() for text in axes.texts}

    from qmlmathplot3d.mpl import figure_for

    transparent = figure_for(plot, transparent=True, clip=False)
    assert transparent.get_facecolor()[3] == pytest.approx(0.0)
    assert transparent.axes[0].get_facecolor()[3] == pytest.approx(0.0)
    assert transparent.axes[0].axison is False
    assert len(_object_collections(transparent.axes[0])) == 1


def test_origin_axes_and_z0_grid_are_drawn() -> None:
    plot = Plot3D()
    axes = plot.to_matplotlib(xlim=(-2.0, 2.0), ylim=(-2.0, 2.0), zlim=(-2.0, 2.0)).axes[0]
    assert axes.axison is False
    grid = next(c for c in axes.collections if c.get_gid() == "qmp-grid")
    segments = getattr(grid, "_segments3d", [])
    assert segments
    assert all(point[2] == 0.0 for segment in segments for point in segment)
    axes_lines = next(c for c in axes.collections if c.get_gid() == "qmp-axes")
    assert len(getattr(axes_lines, "_segments3d", [])) == 3
    assert {"x", "y", "z", "0"} <= {text.get_text() for text in axes.texts}


def test_implicit_surface_and_wireframe_are_exported() -> None:
    mesh = implicit_surface(
        lambda x, y, z: x * x + y * y + z * z - 1.0,
        bounds=((-1.2, -1.2, -1.2), (1.2, 1.2, 1.2)),
        resolution=10,
    )
    plot = Plot3D()
    obj = plot.add_mesh(mesh, color="#ff7f0e", name="sphere")
    obj.set_wire_mesh(wireframe_mesh(mesh))
    obj.wireframeVisible = True
    axes = plot.to_matplotlib(xlim=(-1.5, 1.5), ylim=(-1.5, 1.5), zlim=(-1.5, 1.5)).axes[0]
    names = [type(collection).__name__ for collection in _object_collections(axes)]
    assert names == ["Poly3DCollection", "Line3DCollection"]
    assert axes.get_xlim() == pytest.approx((-1.5, 1.5))


def test_clipping_removes_geometry_outside_the_requested_box() -> None:
    plot = Plot3D()
    plot.add_mesh(
        regular_surface(
            lambda x, y: 0.0,
            x_range=(2.0, 3.0),
            y_range=(2.0, 3.0),
            resolution=3,
        ),
        color="#1f77b4",
    )
    assert len(_object_collections(plot.to_matplotlib(
        xlim=(-1.0, 1.0), ylim=(-1.0, 1.0), zlim=(-1.0, 1.0), clip=True
    ).axes[0])) == 0
    assert len(_object_collections(plot.to_matplotlib(
        xlim=(-1.0, 1.0), ylim=(-1.0, 1.0), zlim=(-1.0, 1.0), clip=False
    ).axes[0])) == 1


def test_wireframe_only_object_is_clipped_to_the_requested_box() -> None:
    plot = Plot3D()
    wire = LineMesh(((2.0, 2.0, 0.0), (3.0, 3.0, 0.0)), (0, 1),
                    (2.0, 2.0, 0.0), (3.0, 3.0, 0.0))
    obj = plot.add_mesh(None, color="#1f77b4", wire_mesh=wire)
    obj.wireframeVisible = True
    box = {"xlim": (-1.0, 1.0), "ylim": (-1.0, 1.0), "zlim": (-1.0, 1.0)}
    assert len(_object_collections(plot.to_matplotlib(clip=True, **box).axes[0])) == 0
    assert len(_object_collections(plot.to_matplotlib(clip=False, **box).axes[0])) == 1


def test_parameter_validation() -> None:
    plot = _plot()
    with pytest.raises(ValueError, match="xlim"):
        plot.to_matplotlib(xlim=(1.0, -1.0))
    with pytest.raises(ValueError, match="zlim"):
        plot.to_matplotlib(zlim=(0.0, 0.0))
    with pytest.raises(TypeError):
        plot.to_matplotlib(clip=1)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="backend"):
        plot.savefig("unused.svg", backend="sympy")


def test_savefig_matplotlib_backend_writes_vector_and_raster_output(tmp_path) -> None:
    plot = _plot()
    svg = tmp_path / "scene.svg"
    plot.savefig(str(svg), backend="matplotlib", xlim=(-2, 2), ylim=(-2, 2), zlim=(-2, 2))
    assert svg.exists() and svg.stat().st_size > 0
    assert "<svg" in svg.read_text(encoding="utf-8")

    pdf = tmp_path / "scene.pdf"
    plot.savefig(str(pdf), backend="matplotlib")
    assert pdf.read_bytes()[:4] == b"%PDF"

    png = tmp_path / "scene.png"
    plot.savefig(str(png), backend="matplotlib", width=400, height=300, dpi=100)
    assert png.stat().st_size > 0
    from matplotlib.image import imread

    assert imread(str(png)).shape[:2] == (300, 400)

    transparent = tmp_path / "transparent.png"
    plot.savefig(str(transparent), backend="matplotlib", width=200, height=150, transparent=True)
    rgba = imread(str(transparent))
    assert rgba.shape[:2] == (150, 200)
    assert rgba.shape[2] == 4
    assert float(rgba[0, 0, 3]) == 0.0
