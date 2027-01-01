"""QtWidgets wrapper for the 3-D view, mirroring ``qmlmathplot.MathPlotWidget``."""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QImage
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from .scene import Plot3D
from .view import qml_component_path, register_qml_types

__all__ = ["MathPlot3DWidget"]


class MathPlot3DWidget(QWidget):
    """A QQuickWidget hosting :class:`Plot3DView` and a :class:`Plot3D` model.

    The model is reachable as :attr:`plot`; add meshes with ``widget.plot.add_mesh(...)``
    and drive the camera through ``widget.plot.camera``.  Expression parsing is a host
    concern (see ``examples/qmlmathplot3d/explorer_qtquick.py``).
    """

    def __init__(self, plot: Plot3D | None = None, parent: QWidget | None = None) -> None:
        if not isinstance(QApplication.instance(), QApplication):
            raise RuntimeError("please create a QApplication first — QQuickWidget needs QtWidgets")
        super().__init__(parent)
        register_qml_types()
        self._quick = QQuickWidget(self)
        self._quick.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self._quick.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFocusProxy(self._quick)
        # An injected model is host-owned (as in MathPlotWidget); only a default model
        # created here belongs to the widget.
        self._plot = plot if plot is not None else Plot3D(self)
        self._quick.setSource(QUrl.fromLocalFile(qml_component_path()))
        if self._quick.status() is not QQuickWidget.Status.Ready:
            raise RuntimeError(
                "QML component failed to load: "
                + "; ".join(e.toString() for e in self._quick.errors())
            )
        self._root = self._quick.rootObject()
        self._root.setProperty("plot", self._plot)

        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self._quick)

    @property
    def plot(self) -> Plot3D:
        """The underlying MVVM model."""
        return self._plot

    @property
    def camera(self):
        return self._plot.camera

    def to_image(self, **kwargs: object) -> QImage:
        """Render this widget's scene offscreen; see :meth:`Plot3D.to_image`."""
        return self._plot.to_image(**kwargs)  # type: ignore[arg-type]

    def savefig(self, path: str, *, backend: str = "qt", **kwargs: object) -> None:
        """Write the scene to ``path``; see :meth:`Plot3D.savefig` for the backends."""
        self._plot.savefig(path, backend=backend, **kwargs)  # type: ignore[arg-type]

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        self._plot.camera.set_viewport(float(self._quick.width()), float(self._quick.height()))
