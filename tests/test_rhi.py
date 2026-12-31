"""The single-pass QRhi renderer: every curve is drawn by one QQuickRhiItem."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QEventLoop, QTimer, QUrl
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtQuick import QQuickView

from qmlmathplot import Plot, qml_component_path
from qmlmathplot.rhi import CurveRhiItem

pytestmark = pytest.mark.gui

WIDTH, HEIGHT = 900, 600
BLUE = (31, 119, 180)
RED = (214, 39, 40)


def _wait_exposed(app: QGuiApplication, view: QQuickView) -> None:
    for _ in range(200):
        app.processEvents()
        if view.isExposed():
            return
    pytest.skip("no usable display/GPU scenegraph")


def _grab(app: QGuiApplication, root) -> QImage:
    for _ in range(30):
        app.processEvents()
    result = root.grabToImage()
    loop = QEventLoop()
    result.ready.connect(loop.quit)
    QTimer.singleShot(10_000, loop.quit)
    loop.exec()
    return result.image()


def _render(app: QGuiApplication, plot: Plot) -> tuple[QQuickView, object, CurveRhiItem, QImage]:
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.resize(WIDTH, HEIGHT)
    view.setSource(QUrl.fromLocalFile(qml_component_path()))
    assert view.status() is QQuickView.Status.Ready, [e.toString() for e in view.errors()]
    root = view.rootObject()
    root.setProperty("plot", plot)
    view.show()
    _wait_exposed(app, view)
    camera = plot.camera
    camera.set_viewport(float(WIDTH), float(HEIGHT))
    camera.xlim = (-6.0, 6.0)
    camera.ylim = (-2.0, 2.0)
    item = root.findChild(CurveRhiItem)  # None for an empty plot (the Loader is inactive)
    return view, root, item, _grab(app, root)


def _count(image: QImage, rgb: tuple[int, int, int], tolerance: int = 40) -> int:
    r, g, b = rgb
    return sum(
        1
        for y in range(image.height())
        for x in range(image.width())
        if (lambda c: abs(c.red() - r) + abs(c.green() - g) + abs(c.blue() - b) < tolerance)(
            image.pixelColor(x, y)
        )
    )


def test_all_curves_are_drawn_by_one_rhi_item(app: QGuiApplication) -> None:
    plot = Plot()
    plot.add_curve("sin(x)", color="#1f77b4")
    plot.add_curve("cos(x)", color="#d62728")
    view, root, item, image = _render(app, plot)
    try:
        assert _count(image, BLUE) > 1000
        assert _count(image, RED) > 1000
        assert item.curves is plot.curves
    finally:
        view.close()


def test_visibility_and_style_changes_reach_the_renderer(app: QGuiApplication) -> None:
    plot = Plot()
    first = plot.add_curve("sin(x)", color="#1f77b4")
    second = plot.add_curve("cos(x)", color="#d62728")
    view, root, item, image = _render(app, plot)
    try:
        assert _count(image, RED) > 1000

        second.visible = False
        image = _grab(app, root)
        assert _count(image, RED) < 100

        second.visible = True
        first.color = "#d62728"
        image = _grab(app, root)
        assert _count(image, RED) > 1000
    finally:
        view.close()


def test_a_curve_added_after_exposure_is_drawn(app: QGuiApplication) -> None:
    plot = Plot()
    view, root, item, image = _render(app, plot)
    try:
        assert item is None, "an empty plot must not keep an RHI item/render target"
        assert _count(image, BLUE) < 100
        curve = plot.add_curve("sin(x)", color="#1f77b4")
        image = _grab(app, root)
        assert _count(image, BLUE) > 1000
        item = root.findChild(CurveRhiItem)
        assert item is not None
        plot.remove_curve(curve)
        _grab(app, root)
        assert root.findChild(CurveRhiItem) is None
    finally:
        view.close()


@pytest.mark.parametrize("samples", [1, 4])
def test_sample_count_is_configurable(app: QGuiApplication, samples: int) -> None:
    plot = Plot()
    plot.sampleCount = samples
    plot.add_curve("sin(x)", color="#1f77b4")
    view, root, item, image = _render(app, plot)
    try:
        assert item is not None
        assert item.sampleCount() == samples
        assert _count(image, BLUE) > 1000
    finally:
        view.close()



def test_zooming_does_not_exhaust_the_update_batch_pool() -> None:
    """A subprocess: a Qt message handler on the scene-graph thread can deadlock pytest."""
    script = r"""
import sys
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QUrl, qInstallMessageHandler
from PySide6.QtQuick import QQuickView
from qmlmathplot import Plot, qml_component_path, register_qml_types
from qmlmathplot.calc import SymPyProgramSource

bad = []
qInstallMessageHandler(lambda mode, ctx, msg: bad.append(msg)
                       if "Resource update batch pool exhausted" in msg else None)
app = QApplication(sys.argv[:1])
register_qml_types()
view = QQuickView()
view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
view.resize(900, 600)
view.setSource(QUrl.fromLocalFile(qml_component_path()))
root = view.rootObject()
plot = Plot(program_source=SymPyProgramSource())
plot.add_curve("sin(x)")
root.setProperty("plot", plot)
plot.camera.set_viewport(900.0, 600.0)
plot.camera.xlim = (-6.0, 6.0)
plot.camera.ylim = (-2.0, 2.0)
view.show()
for _ in range(200):
    app.processEvents()
    if view.isExposed():
        break
for i in range(150):
    plot.camera.zoom_by(120.0 if i % 2 else -120.0, 0.5, 0.5, 900.0, 600.0)
    app.processEvents()
print("EXHAUSTED" if bad else "OK")
# Tear the QML tree down while the window is alive: destroying the RhiItem through the
# Loader during interpreter shutdown raced the scene-graph thread (0xC0000005).
view.setSource(QUrl())
app.processEvents()
view.close()
"""
    env = os.environ.copy()
    root = Path(__file__).resolve().parents[1]
    src = str(root / "packages" / "qmlmathplot" / "src")
    core = str(root / "packages" / "qmlmathplot-core" / "src")
    env["PYTHONPATH"] = src + os.pathsep + core + os.pathsep + env.get("PYTHONPATH", "")
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    assert "OK" in result.stdout, result.stdout + result.stderr

def test_sample_count_can_change_after_exposure(app: QGuiApplication) -> None:
    plot = Plot()
    plot.add_curve("sin(x)", color="#1f77b4")
    view, root, item, image = _render(app, plot)
    try:
        assert item is not None
        plot.sampleCount = 2
        image = _grab(app, root)
        assert item.sampleCount() == 2
        assert _count(image, BLUE) > 1000
    finally:
        view.close()


def test_the_cpu_vertex_capture_has_a_byte_budget(app: QGuiApplication) -> None:
    item = CurveRhiItem()
    try:
        for index in range(8):
            item._cache_put((index,), b"x" * (8 * 1024 * 1024), 1)
        assert item._cpu_cache_bytes <= 32 * 1024 * 1024
        assert len(item._cpu_cache) <= 4
    finally:
        item.deleteLater()

def test_a_data_curve_uses_camera_independent_world_vertices(app: QGuiApplication) -> None:
    import math

    plot = Plot()
    xs = [-6.0 + 12.0 * i / 299 for i in range(300)]
    ys = [math.sin(x) for x in xs]
    plot.add_points(xs, ys, color="#1f77b4", line_width=3.0)
    view, root, item, image = _render(app, plot)
    try:
        assert _count(image, BLUE) > 1000
        assert item is not None
        cached_before = len(item._cpu_cache)
        assert cached_before == 1, "the data curve's world geometry should be cached once"

        plot.camera.xlim = (-3.0, 3.0)
        plot.camera.ylim = (-1.5, 1.5)
        image = _grab(app, root)
        assert _count(image, BLUE) > 500
        assert len(item._cpu_cache) == cached_before, "a camera change must not rebuild data geometry"
    finally:
        view.close()

def test_adaptive_curve_caches_path_separately_from_style(app: QGuiApplication) -> None:
    plot = Plot()
    curve = plot.add_curve("floor(x)", color="#1f77b4", line_width=3.0)
    view, root, item, image = _render(app, plot)
    try:
        assert item is not None
        assert _count(image, BLUE) > 500
        path_entries = len(item._path_cache)
        vertex_entries = len(item._cpu_cache)

        curve.lineWidth = 2.0
        curve.color = "#d62728"
        image = _grab(app, root)
        assert _count(image, RED) > 500
        assert len(item._path_cache) == path_entries, "style must not re-run CurvePlotter"
        assert len(item._cpu_cache) == vertex_entries, "style must not rebuild world geometry"

        plot.camera.xlim = (-3.0, 3.0)
        plot.camera.ylim = (-1.5, 1.5)
        _grab(app, root)
        assert len(item._path_cache) > path_entries, "a camera change regenerates the path"
    finally:
        view.close()

def test_compute_path_runs_on_the_opengl_backend() -> None:
    """The interval compute shader must be usable with Qt's desktop OpenGL RHI backend."""
    import os
    import subprocess
    import sys
    import textwrap

    script = textwrap.dedent(
        """
        import sys
        from PySide6.QtCore import QEventLoop, QTimer, QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQuick import QQuickView
        from qmlmathplot import Plot, qml_component_path, register_qml_types
        from qmlmathplot.calc import SymPyProgramSource

        app = QGuiApplication(sys.argv[:1])
        register_qml_types()
        plot = Plot(program_source=SymPyProgramSource())
        plot.grid = False
        plot.ticks_visible = False
        plot.add_curve("sin(x)", color="#1f77b4")
        view = QQuickView()
        view.resize(900, 600)
        view.setSource(QUrl.fromLocalFile(qml_component_path()))
        root = view.rootObject()
        root.setProperty("plot", plot)
        view.show()
        print("API", view.graphicsApi(), flush=True)
        for _ in range(300):
            app.processEvents()
            if view.isExposed():
                break
        plot.camera.set_viewport(900, 600)
        plot.camera.xlim = (-6.0, 6.0)
        plot.camera.ylim = (-2.0, 2.0)
        for _ in range(50):
            app.processEvents()
        result = root.grabToImage()
        loop = QEventLoop()
        result.ready.connect(loop.quit)
        QTimer.singleShot(10000, loop.quit)
        loop.exec()
        image = result.image()
        lit = sum(
            1
            for y in range(image.height())
            for x in range(image.width())
            if image.pixelColor(x, y).blue() > 150
            and image.pixelColor(x, y).red() < 100
        )
        print("LIT", lit, flush=True)
        view.setSource(QUrl())
        app.processEvents()
        view.close()
        """
    )
    env = os.environ.copy()
    env["QSG_RHI_BACKEND"] = "opengl"
    done = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True,
        env=env, timeout=60,
    )
    output = done.stdout + done.stderr
    if "GraphicsApi.OpenGL" not in output:
        pytest.skip(f"OpenGL RHI backend unavailable: {output[-500:]}")
    assert done.returncode == 0, output
    assert "No GLSL shader code" not in output, output
    lit = int(output.split("LIT")[-1].split()[0])
    assert lit > 1000, output

