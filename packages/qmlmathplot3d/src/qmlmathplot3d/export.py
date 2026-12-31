"""Offscreen export for a 3-D scene, mirroring ``qmlmathplot.export`` semantics.

The rendered scene is the same ``Plot3DView`` QML component used by the live widget: a
``QQuickWidget`` is created with ``WA_DontShowOnScreen``, the camera viewport and
background are borrowed for the requested size, the frame is grabbed synchronously, and
both are restored before the next event-loop iteration.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QImage

from qmlmathplot_core.offscreen import drain_deferred_deletes, grab_quick_widget
from qmlmathplot_core.qtapp import require_widget_app

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .scene import Plot3D

__all__ = ["render"]


def render(
    plot: Plot3D,
    *,
    width: float | None = None,
    height: float | None = None,
    dpi: float = 1.0,
    transparent: bool = False,
) -> QImage:
    """Render ``plot`` offscreen and return the grabbed image in device pixels.

    ``width`` / ``height`` are device pixels and default to the live viewport at its
    devicePixelRatio; ``dpi`` multiplies both.  The camera orientation, target and
    distance are never changed: only the borrowed viewport is resized for the render and
    restored afterwards.  A ``QApplication`` is required (creating a QWidget under a bare
    ``QGuiApplication`` is fatal inside Qt).
    """
    dpi = float(dpi)
    if not dpi > 0:
        raise ValueError(f"dpi must be positive, got {dpi!r}")
    for name, value in (("width", width), ("height", height)):
        if value is not None and not float(value) > 0:
            raise ValueError(f"{name} must be positive, got {value!r}")

    require_widget_app(
        context="exporting",
        hint=(
            "the offscreen render uses a QQuickWidget; create one (MathPlot3DWidget or "
            "show_plot does it for you) or use a widgets host"
        ),
    )
    from .widget import MathPlot3DWidget

    drain_deferred_deletes()
    camera = plot.camera
    live_viewport = (camera.viewport.x(), camera.viewport.y())
    background = QColor(plot.background)

    widget = MathPlot3DWidget(plot=plot)
    widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    image = QImage()
    device = (0, 0)
    try:
        if transparent:
            plot.background = QColor(0, 0, 0, 0)
            widget._quick.setClearColor(QColor(0, 0, 0, 0))
            widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        pixel_ratio = widget.devicePixelRatioF()
        device = (
            round((float(width) if width is not None else live_viewport[0] * pixel_ratio) * dpi),
            round((float(height) if height is not None else live_viewport[1] * pixel_ratio) * dpi),
        )
        logical = (device[0] / pixel_ratio, device[1] / pixel_ratio)
        widget.resize(round(logical[0]), round(logical[1]))
        camera.set_viewport(logical[0], logical[1])
        widget.show()
        image = grab_quick_widget(widget._quick, settle_rounds=5)
    finally:
        camera.set_viewport(live_viewport[0], live_viewport[1])
        plot.background = background
        widget.hide()
        widget.deleteLater()
        drain_deferred_deletes()

    if image.size() != QSize(device[0], device[1]):
        image = image.scaled(
            device[0],
            device[1],
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )
    return image
