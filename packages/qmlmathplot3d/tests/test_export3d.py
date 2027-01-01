"""Offscreen export tests for Plot3D, mirroring the 2-D export contract."""

from __future__ import annotations

import subprocess
import sys

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QGuiApplication, QImage

from qmlmathplot3d import MathPlot3DWidget, Plot3D, regular_surface

pytestmark = pytest.mark.gui


def _plot() -> Plot3D:
    plot = Plot3D()
    plot.add_mesh(
        regular_surface(
            lambda x, y: x * x - y * y,
            x_range=(-2.0, 2.0),
            y_range=(-2.0, 2.0),
            resolution=12,
        ),
        name="saddle",
    )
    return plot


def _non_background(image: QImage) -> int:
    background = image.pixelColor(2, 2)
    count = 0
    for y in range(0, image.height(), 4):
        for x in range(0, image.width(), 4):
            color = image.pixelColor(x, y)
            if (
                abs(color.red() - background.red())
                + abs(color.green() - background.green())
                + abs(color.blue() - background.blue())
                > 20
            ):
                count += 1
    return count


def test_the_image_has_exactly_the_requested_device_size(app) -> None:
    plot = _plot()
    for width, height in ((480, 320), (300, 200), (401, 199)):
        image = plot.to_image(width=width, height=height)
        assert image.size() == QSize(width, height)
        assert not image.isNull()
    assert plot.to_image(width=300, height=200, dpi=2.0).size() == QSize(600, 400)
    assert plot.to_image(width=300, height=200, dpi=0.5).size() == QSize(150, 100)


def test_default_size_uses_the_live_viewport(app) -> None:
    plot = _plot()
    viewport = plot.camera.viewport
    ratio = QGuiApplication.primaryScreen().devicePixelRatio()
    image = plot.to_image()
    assert image.width() == pytest.approx(viewport.x() * ratio, abs=2)
    assert image.height() == pytest.approx(viewport.y() * ratio, abs=2)


def test_offscreen_render_contains_the_scene(app) -> None:
    image = _plot().to_image(width=360, height=260)
    assert _non_background(image) > 100, "the mesh/axes must be visible in the export"


def test_parameter_validation(app) -> None:
    plot = _plot()
    with pytest.raises(ValueError):
        plot.to_image(dpi=0.0)
    with pytest.raises(ValueError):
        plot.to_image(width=-1)
    with pytest.raises(ValueError):
        plot.to_image(height=0)


def test_transparent_export_and_state_restore(app) -> None:
    plot = _plot()
    camera = plot.camera
    camera.set_viewport(640.0, 480.0)
    camera.yaw, camera.pitch, camera.distance = 33.0, 21.0, 7.5
    camera.target = (0.2, -0.3, 0.4)
    before_background = QColor(plot.background)
    before = (
        camera.yaw,
        camera.pitch,
        camera.distance,
        camera.target.x(),
        camera.target.y(),
        camera.target.z(),
        camera.viewport.x(),
        camera.viewport.y(),
    )
    image = plot.to_image(width=300, height=200, transparent=True)
    assert image.pixelColor(2, 2).alpha() == 0
    assert plot.background == before_background
    after = (
        camera.yaw,
        camera.pitch,
        camera.distance,
        camera.target.x(),
        camera.target.y(),
        camera.target.z(),
        camera.viewport.x(),
        camera.viewport.y(),
    )
    assert after == before


def test_savefig_and_widget_forwarding(app, tmp_path) -> None:
    plot = _plot()
    path = tmp_path / "scene.png"
    plot.savefig(str(path), width=320, height=240)
    assert path.exists()
    assert QImage(str(path)).size() == QSize(320, 240)

    widget = MathPlot3DWidget(plot=plot)
    try:
        image = widget.to_image(width=200, height=150)
        assert image.size() == QSize(200, 150)
        widget_path = tmp_path / "widget.png"
        widget.savefig(str(widget_path), width=200, height=150)
        assert widget_path.exists()
    finally:
        widget.close()
        widget.deleteLater()

    with pytest.raises(ValueError, match="backend"):
        plot.savefig(str(tmp_path / "x.svg"), backend="matplotlib")
    with pytest.raises(OSError):
        plot.savefig(str(tmp_path / "missing" / "x.png"), width=100, height=100)


def test_repeated_exports_survive_destroyed_source_plots(app) -> None:
    """Temporary Plot3D sources can be destroyed between exports."""
    for index in range(30):
        plot = _plot()
        plot.camera.yaw = 20.0 + index
        image = plot.to_image(width=240, height=160)
        del plot
        assert _non_background(image) > 60, f"export {index} was empty"


def test_a_pure_qml_host_gets_a_clear_error() -> None:
    script = (
        "import sys\n"
        "from PySide6.QtGui import QGuiApplication\n"
        "app = QGuiApplication(sys.argv[:1])\n"
        "from qmlmathplot3d import Plot3D, regular_surface\n"
        "plot = Plot3D()\n"
        "plot.add_mesh(regular_surface(lambda x, y: x + y, x_range=(-1, 1), y_range=(-1, 1), resolution=4))\n"
        "plot.to_image(width=64, height=64)\n"
    )
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert result.returncode != 0
    assert "needs a QApplication" in result.stderr, result.stderr
    assert result.returncode > 0, "the process must not be aborted by Qt"
