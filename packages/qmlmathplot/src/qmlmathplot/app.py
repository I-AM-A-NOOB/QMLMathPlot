"""MVP entry point: wraps the component into a minimal verifiable window.

Reachable as the installed ``qmlmathplot`` console script, as ``python -m qmlmathplot``, and as
``examples/qmlmathplot/minimal.py``:

    python -m qmlmathplot --backend d3d11 "sin(1/x)"
    uv run qmlmathplot "tan(x)"

The RHI backend comes from the launch argument; without it, Qt's default backend is used. When
specified it must be written to ``QSG_RHI_BACKEND`` *before* ``QGuiApplication`` — Qt reads it
during platform initialization, so calling ``QQuickWindow.setGraphicsApi()`` later has no effect
(the window's surface has already been created for the default backend).
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import TYPE_CHECKING

from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickView

from qmlmathplot_core.qtapp import ensure_app, launch_window

from .plot import Plot
from .protocol import ProgramSource
from .view import normalise_render_mode, qml_component_path, register_qml_types

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .widget import MathPlotWidget

__all__ = ["BACKENDS", "DEFAULT_EXPRESSION", "build_parser", "main", "show_plot"]

# Valid QSG_RHI_BACKEND values (Qt 6); unset = Qt default (d3d11 on Windows)
BACKENDS = ("d3d11", "d3d12", "vulkan", "metal", "opengl", "null")

DEFAULT_EXPRESSION = "sin(x)"


def _sympy_source() -> ProgramSource:
    """The optional SymPy calculator for the string-expression convenience entry points."""
    try:
        from .calc import SymPyProgramSource
    except ImportError as exc:
        raise RuntimeError(
            "showing an expression needs the calculator extra: pip install 'qmlmathplot[calc]'"
        ) from exc
    return SymPyProgramSource()


def show_plot(
    expression: str | None = DEFAULT_EXPRESSION,
    *,
    program_source: ProgramSource | None = None,
    title: str | None = None,
    width: int = 900,
    height: int = 600,
    block: bool | None = None,
    **widget_options: object,
) -> MathPlotWidget:
    """Open a standalone :class:`MathPlotWidget` window with one expression.

    This is a small script/demo launcher, not a pyplot compatibility layer: it keeps no
    global current figure, returns the widget when control stays with the caller, and all
    options other than ``title`` / ``width`` / ``height`` / ``block`` are forwarded to
    :class:`MathPlotWidget`.  The underlying ``Plot`` remains reachable as ``widget.plot``.

    ``block=None`` runs the Qt event loop only when the launcher created the application;
    an existing host event loop receives the widget immediately.  Passing a string needs
    the optional ``qmlmathplot[calc]`` extra unless ``program_source`` is supplied.
    """
    if program_source is None and expression is not None:
        program_source = _sympy_source()
    from PySide6.QtCore import QCoreApplication

    created_app = QCoreApplication.instance() is None
    app = ensure_app(widgets=True)
    from .widget import MathPlotWidget

    widget = MathPlotWidget(
        expression,
        program_source=program_source,
        **widget_options,  # type: ignore[arg-type]
    )
    widget.resize(int(width), int(height))
    launch_window(
        widget,
        app=app,
        created_app=created_app,
        block=block,
        title=title or f"QMLMathPlot — {expression or ''}",
    )
    return widget


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qmlmathplot",
        description="Minimal verifiable window for QMLMathPlot (drag to pan, wheel to zoom).",
    )
    parser.add_argument("expression", nargs="?", default=DEFAULT_EXPRESSION,
                        help=f"expression in sympy syntax (default {DEFAULT_EXPRESSION})")
    parser.add_argument("--backend", choices=BACKENDS, default=None,
                        help="RHI backend for Qt Quick; Qt's default when not specified")
    parser.add_argument("--render-mode", choices=("gpu", "cpu"), default="gpu",
                        help="curve renderer: RHI shaders or QPainter paths (default gpu)")
    parser.add_argument("--msaa", type=int, choices=(1, 2, 4, 8), default=4,
                        help="MSAA samples for the RHI target (default 4)")
    parser.add_argument("--software", action="store_true",
                        help="use Qt Quick's software scene-graph backend (implies --render-mode cpu)")
    parser.add_argument("--width", type=int, default=900, help="window width (default 900)")
    parser.add_argument("--height", type=int, default=600, help="window height (default 600)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)

    if args.software:
        # Must be set before QGuiApplication (Qt reads the backend during platform init).
        os.environ["QT_QUICK_BACKEND"] = "software"
        args.render_mode = "cpu"
    elif args.backend is not None:
        # An explicitly given backend wins over the environment: the command line overrides all
        os.environ["QSG_RHI_BACKEND"] = args.backend

    app = QGuiApplication(sys.argv[:1])
    register_qml_types()

    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.setTitle(f"QMLMathPlot — {args.expression}")
    view.resize(args.width, args.height)
    view.setSource(QUrl.fromLocalFile(qml_component_path()))
    if view.status() is not QQuickView.Status.Ready:
        for err in view.errors():
            print(err.toString(), file=sys.stderr)
        return 1

    root = view.rootObject()
    if root is None:
        print("failed to create the QML root object", file=sys.stderr)
        return 1

    # MVVM: the app side owns the model and injects it into the component (which also
    # brings its own when nothing is injected)
    try:
        from .calc import SymPyProgramSource
    except ImportError:  # pragma: no cover - the CLI is a developer tool
        print("the command line needs the calculator extra: pip install 'qmlmathplot[calc]'",
              file=sys.stderr)
        return 1
    render_mode = normalise_render_mode(args.render_mode)
    plot = Plot(program_source=SymPyProgramSource())
    if render_mode == "gpu":
        plot.sampleCount = args.msaa
    plot.add_curve(args.expression)
    root.setProperty("plot", plot)
    root.setProperty("renderMode", render_mode)

    view.show()
    print(f"RHI backend: {view.graphicsApi()}  (QSG_RHI_BACKEND={os.environ.get('QSG_RHI_BACKEND', 'not set')})",
          flush=True)
    return app.exec()
