"""Tests for the small 3-D standalone-window launcher."""

from __future__ import annotations

import subprocess
import sys

import pytest

from qmlmathplot3d import (
    MathPlot3DWidget,
    Plot3D,
    regular_surface,
    show_plot,
    show_surface,
)

pytestmark = pytest.mark.gui


def _mesh():
    return regular_surface(
        lambda x, y: x * x - y * y,
        x_range=(-1.0, 1.0),
        y_range=(-1.0, 1.0),
        resolution=8,
    )


def test_show_surface_builds_a_scene_and_returns_a_widget(app) -> None:
    widget = show_surface(
        lambda x, y: x * x - y * y,
        x_range=(-1.0, 1.0),
        y_range=(-1.0, 1.0),
        resolution=8,
        width=300,
        height=220,
        block=False,
        title="surface test",
    )
    try:
        assert isinstance(widget, MathPlot3DWidget)
        assert widget.plot.objects.rowCount() == 1
        assert widget.plot.objects.at(0).mesh.vertex_count > 0
        assert widget.windowTitle() == "surface test"
        assert (widget.width(), widget.height()) == (300, 220)
    finally:
        widget.close()
        widget.deleteLater()


def test_show_surface_supports_the_adaptive_path(app) -> None:
    widget = show_surface(
        lambda x, y: x * x + y * y,
        x_range=(-1.0, 1.0),
        y_range=(-1.0, 1.0),
        adaptive=True,
        tolerance=0.05,
        max_depth=4,
        block=False,
    )
    try:
        assert widget.plot.objects.rowCount() == 1
        assert widget.plot.objects.at(0).mesh.triangle_count > 0
    finally:
        widget.close()
        widget.deleteLater()


def test_show_plot_accepts_a_mesh(app) -> None:
    widget = show_plot(_mesh(), block=False)
    try:
        assert isinstance(widget, MathPlot3DWidget)
        assert widget.plot.objects.rowCount() == 1
    finally:
        widget.close()
        widget.deleteLater()


def test_show_plot_does_not_reparent_an_injected_plot(app) -> None:
    plot = Plot3D()
    widget = show_plot(plot, block=False)
    try:
        assert widget.plot is plot
        assert plot.parent() is None
    finally:
        widget.close()
        widget.deleteLater()


def test_launcher_stays_parser_free_in_a_standalone_script() -> None:
    script = (
        "import sys\n"
        "import qmlmathplot3d\n"
        "assert 'PySide6' not in sys.modules, 'package import must stay lazy'\n"
        "from qmlmathplot3d import show_surface\n"
        "widget = show_surface(lambda x, y: x + y, x_range=(-1, 1), y_range=(-1, 1), "
        "resolution=6, width=160, height=120, block=False)\n"
        "print(type(widget).__name__, widget.plot.objects.rowCount(), 'sympy' in sys.modules)\n"
        "widget.close()\n"
        "widget.deleteLater()\n"
    )
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "MathPlot3DWidget 1 False" in result.stdout, result.stdout
