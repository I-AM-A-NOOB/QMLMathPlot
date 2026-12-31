"""Tests for the small standalone-window launcher (not a pyplot frontend)."""

from __future__ import annotations

import subprocess
import sys

import pytest

from qmlmathplot import MathPlotWidget, show_plot

pytestmark = pytest.mark.gui


def test_show_plot_returns_a_customizable_widget(app) -> None:
    widget = show_plot(
        "sin(x)",
        block=False,
        width=320,
        height=240,
        line_width=3.0,
        title="launcher test",
    )
    try:
        assert isinstance(widget, MathPlotWidget)
        assert widget.expression == "sin(x)"
        assert widget.line_width == 3.0
        assert widget.plot.curves.rowCount() == 1
        assert widget.windowTitle() == "launcher test"
        assert (widget.width(), widget.height()) == (320, 240)
    finally:
        widget.close()
        widget.deleteLater()


def test_show_plot_can_open_an_empty_widget(app) -> None:
    widget = show_plot(None, program_source=None, block=False)
    try:
        assert widget.plot.curves.rowCount() == 0
    finally:
        widget.close()
        widget.deleteLater()


def test_show_plot_reports_a_missing_calculator_extra(app, monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "qmlmathplot.calc", None)
    with pytest.raises(RuntimeError, match="calculator extra"):
        show_plot("sin(x)", block=False)


def test_show_plot_creates_an_app_in_a_standalone_script() -> None:
    """The launcher owns app creation when the host has not created one."""
    script = (
        "import sys\n"
        "import qmlmathplot\n"
        "assert 'PySide6' not in sys.modules, 'package import must stay lazy'\n"
        "from qmlmathplot import show_plot\n"
        "widget = show_plot('sin(x)', block=False, width=160, height=120)\n"
        "print(type(widget).__name__, widget.expression, widget.plot.curves.rowCount())\n"
        "widget.close()\n"
        "widget.deleteLater()\n"
    )
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "MathPlotWidget sin(x) 1" in result.stdout, result.stdout
