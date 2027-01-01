"""Offscreen export for a 3-D scene, mirroring ``qmlmathplot.export`` semantics.

The rendered scene is the same ``Plot3DView`` QML component used by the live widget. A
process-wide ``QQuickWidget`` and its own long-lived :class:`Plot3D` are kept offscreen;
each export copies the caller's model into that target, resizes its viewport, grabs the
frame synchronously, and leaves the caller's model untouched.

Keeping one host avoids a PySide6 QML-wrapper hazard: deleting a wrapped Python model and
recreating a QML view on every export intermittently lets Qt reuse the dead C++ address,
after which QML observes the new object through a stale wrapper (missing properties/slots
and occasional blank frames).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QCoreApplication, QSize, Qt, QUrl
from PySide6.QtGui import QColor, QImage

from qmlmathplot_core.offscreen import drain_deferred_deletes, grab_quick_widget
from qmlmathplot_core.qtapp import require_widget_app

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .scene import Plot3D, SceneObject

__all__ = ["render"]

_HOST: _OffscreenHost | None = None
_ATEXIT_REGISTERED = False


def _copy_object(target: SceneObject, source: SceneObject) -> None:
    """Copy one scene object's style and geometry references without recreating it."""
    target._name = source.name
    target.set_mesh(source.mesh, two_sided=source.twoSided)
    target.set_wire_mesh(source.wire_mesh)
    target.color = source.color
    target._auto_color = source._auto_color
    target.visible = source.visible
    target.wireframeVisible = source.wireframeVisible
    target.wireframeOpacity = source.wireframeOpacity


def _sync_objects(target_plot: Plot3D, source_plot: Plot3D,
                  pool: list[SceneObject]) -> None:
    from .scene import SceneObject

    source_objects = list(source_plot.objects)
    target_objects = list(target_plot.objects)
    for index, source in enumerate(source_objects):
        if index < len(target_objects):
            _copy_object(target_objects[index], source)
            continue
        if pool:
            target = pool.pop()
        else:
            target = SceneObject()
        _copy_object(target, source)
        target_plot.objects.add(target)
    for target in reversed(target_objects[len(source_objects):]):
        target_plot.objects.remove(target)
        # Keep the Python object (and therefore its wrapper) alive for reuse; otherwise a
        # later export adding an object could inherit its recycled C++ address in QML.
        pool.append(target)


def _sync_plot(target: Plot3D, source: Plot3D, *, transparent: bool,
               pool: list[SceneObject]) -> None:
    """Copy the caller's 3-D model into the long-lived offscreen target."""
    target._style = dict(source._style)
    if transparent:
        target._style["background"] = QColor(0, 0, 0, 0)
    changed_theme = target._theme != source.theme
    target._theme = source.theme
    if changed_theme:
        target.themeChanged.emit()
    target.styleChanged.emit()

    source_camera = source.camera
    camera = target.camera
    viewport = source_camera.viewport
    camera.set_viewport(viewport.x(), viewport.y())
    target_point = source_camera.target
    camera.set_view(
        source_camera.yaw,
        source_camera.pitch,
        source_camera.distance,
        target_point.x(),
        target_point.y(),
        target_point.z(),
    )
    camera.fov = source_camera.fov

    _sync_objects(target, source, pool)


class _OffscreenHost:
    """Process-wide offscreen widget and its long-lived target ``Plot3D``."""

    def __init__(self, size: tuple[float, float]) -> None:
        from PySide6.QtQuickWidgets import QQuickWidget

        from .scene import Plot3D
        from .view import qml_component_path, register_qml_types

        register_qml_types()
        self.widget = QQuickWidget()
        self.widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        # Always translucent: the 3-D SceneEnvironment paints its own background, while a
        # transparent export needs the clear alpha preserved. Toggling this attribute after
        # a widget is shown is not reliable across platforms.
        self.widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.widget.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        self.widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.widget.resize(round(size[0]), round(size[1]))
        self.plot = Plot3D()
        self.plot.setParent(self.widget)
        self.widget.setInitialProperties({"plot": self.plot})
        self.widget.setSource(QUrl.fromLocalFile(qml_component_path()))
        if self.widget.status() != QQuickWidget.Status.Ready:
            errors = "; ".join(error.toString() for error in self.widget.errors())
            raise RuntimeError(f"the QML component failed to load: {errors}")
        self.root = self.widget.rootObject()
        if self.root is None:
            raise RuntimeError("the QML component has no root object")
        self._object_pool: list[SceneObject] = []
        self.widget.show()

    def sync(self, source: Plot3D, *, size: tuple[float, float], transparent: bool) -> None:
        logical_width = round(size[0])
        logical_height = round(size[1])
        if (self.widget.width(), self.widget.height()) != (logical_width, logical_height):
            self.widget.resize(logical_width, logical_height)
            # Let the QML root's width/height bindings settle before the caller camera is
            # copied; otherwise its onWidthChanged handler can overwrite the export viewport.
            QCoreApplication.processEvents()
        _sync_plot(self.plot, source, transparent=transparent, pool=self._object_pool)
        clear = QColor(0, 0, 0, 0) if transparent else self.plot.background
        self.widget.setClearColor(clear)


def _host(size: tuple[float, float]) -> _OffscreenHost:
    global _ATEXIT_REGISTERED, _HOST
    if _HOST is not None:
        from shiboken6 import isValid

        if isValid(_HOST.widget) and isValid(_HOST.plot):
            return _HOST
        _HOST = None
    _HOST = _OffscreenHost(size)
    app = QCoreApplication.instance()
    if app is not None:
        app.aboutToQuit.connect(_dispose_host)
    if not _ATEXIT_REGISTERED:
        import atexit

        atexit.register(_dispose_host)
        _ATEXIT_REGISTERED = True
    return _HOST


def _dispose_host() -> None:
    global _HOST
    host = _HOST
    _HOST = None
    if host is None:
        return
    try:
        from shiboken6 import delete, isValid

        if isValid(host.widget):
            host.widget.hide()
            delete(host.widget)
    except Exception:
        pass
    host.widget = None
    host.plot = None
    host.root = None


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
    distance are never changed: only the offscreen viewport is resized for the render.
    A ``QApplication`` is required (creating a QWidget under a bare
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
    drain_deferred_deletes()
    camera = plot.camera
    live_viewport = (camera.viewport.x(), camera.viewport.y())

    host = _host((max(1.0, live_viewport[0]), max(1.0, live_viewport[1])))
    pixel_ratio = host.widget.devicePixelRatioF()
    device = (
        round((float(width) if width is not None else live_viewport[0] * pixel_ratio) * dpi),
        round((float(height) if height is not None else live_viewport[1] * pixel_ratio) * dpi),
    )
    logical = (device[0] / pixel_ratio, device[1] / pixel_ratio)

    host.sync(plot, size=logical, transparent=transparent)
    host.plot.camera.set_viewport(logical[0], logical[1])
    image = grab_quick_widget(host.widget, settle_rounds=5)

    if image.size() != QSize(device[0], device[1]):
        image = image.scaled(
            device[0],
            device[1],
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )
    return image
