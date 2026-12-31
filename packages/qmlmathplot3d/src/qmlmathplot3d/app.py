"""Small launchers for standalone 3-D plot windows.

This is a script/demo convenience layer, not a Matplotlib-style frontend.  It owns no
global current scene, accepts explicit models or Python geometry and leaves expression
parsing to the host (``qmlmathplot3d`` core stays parser-free).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from qmlmathplot_core.qtapp import ensure_app, launch_window

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .scene import Plot3D
    from .surface import SurfaceMesh
    from .widget import MathPlot3DWidget

__all__ = ["show_plot", "show_surface"]


def show_plot(
    target: Plot3D | SurfaceMesh,
    *,
    title: str | None = None,
    width: int = 900,
    height: int = 700,
    block: bool | None = None,
) -> MathPlot3DWidget:
    """Open a standalone :class:`MathPlot3DWidget` window for a scene or one mesh.

    ``block=None`` runs the Qt event loop only when the launcher created the application;
    an existing host event loop receives the widget immediately.  The model remains
    reachable as ``widget.plot`` for full customisation.
    """
    from PySide6.QtCore import QCoreApplication

    from .scene import Plot3D
    from .widget import MathPlot3DWidget

    created_app = QCoreApplication.instance() is None
    app = ensure_app(widgets=True)
    if isinstance(target, Plot3D):
        plot = target
        default_title = "QMLMathPlot3D"
    else:
        plot = Plot3D()
        plot.add_mesh(target, name="surface")
        default_title = "QMLMathPlot3D — surface"
    widget = MathPlot3DWidget(plot=plot)
    widget.resize(int(width), int(height))
    launch_window(
        widget,
        app=app,
        created_app=created_app,
        block=block,
        title=title or default_title,
    )
    return widget


def show_surface(
    fn: Callable[[float, float], float],
    *,
    x_range: tuple[float, float] = (-3.0, 3.0),
    y_range: tuple[float, float] = (-3.0, 3.0),
    resolution: int = 32,
    adaptive: bool = False,
    tolerance: float = 0.01,
    max_depth: int = 7,
    title: str | None = None,
    width: int = 900,
    height: int = 700,
    block: bool | None = None,
) -> MathPlot3DWidget:
    """Open a window showing ``z = fn(x, y)`` over ``x_range`` / ``y_range``.

    ``fn`` is an ordinary Python callable: no expression parser or SymPy dependency is
    involved.  The default is the fast regular grid; ``adaptive=True`` builds the full
    adaptive surface with ``tolerance`` / ``max_depth``.
    """
    from .surface import adaptive_surface, regular_surface

    if adaptive:
        mesh = adaptive_surface(
            fn,
            x_range=x_range,
            y_range=y_range,
            tolerance=float(tolerance),
            max_depth=int(max_depth),
        )
    else:
        mesh = regular_surface(
            fn,
            x_range=x_range,
            y_range=y_range,
            resolution=int(resolution),
        )
    return show_plot(
        mesh,
        title=title or "QMLMathPlot3D — surface",
        width=width,
        height=height,
        block=block,
    )
