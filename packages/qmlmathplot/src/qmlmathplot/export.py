"""Export layer: render a region of this canvas at a pixel size (docs/api-design.md §9).

An export is not a re-draw at another ``dpi`` — the plot *is* a Qt scene, so the same scene is
rendered into a hidden ``QQuickWidget`` and read back synchronously. Everything (curves, grid,
axes, theme) follows the live styling, so an export cannot drift from what the user sees; only
the camera is *borrowed* for the duration of the render and restored before the event loop runs
again, so the live view never repaints the export state.

QtWidgets is imported lazily (a pure-QML app that never exports never loads it).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from PySide6.QtCore import QCoreApplication, QSize, Qt, QUrl
from PySide6.QtGui import QColor, QImage

from qmlmathplot_core.offscreen import drain_deferred_deletes, grab_quick_widget
from qmlmathplot_core.qtapp import require_widget_app

if TYPE_CHECKING:  # pragma: no cover - typing only; the real imports stay lazy
    from .curve import Curve
    from .plot import Plot

__all__ = ["ADJUSTABLES", "render"]

#: How a requested range and a requested pixel size are reconciled (see the module docstring).
ADJUSTABLES = ("box", "datalim", "stretch")

#: One offscreen widget and one long-lived target model per process. Recreating a
#: QQuickWidget and deleting the Python model it wraps on every export periodically lets
#: PySide6 recycle a dead Python wrapper's C++ address; QML then reads the new model
#: through the stale wrapper and occasionally draws an empty frame. The host is never
#: destroyed until Qt shuts down, and every export copies the caller's model into it.
_HOST: _OffscreenHost | None = None


def _copy_curve(target: Curve, source: Curve) -> None:
    """Copy a curve's state without re-parsing or re-baking its shaders."""
    target._expression = source.expression
    target._program = source.program
    target._points = source.points
    target._error = source.error
    target._last_valid_text = source.expression
    target._force_implicit = source._force_implicit
    target._color = QColor(source.color)
    target._line_width = float(source.lineWidth)
    target._label = source.label
    target._visible = bool(source.visible)
    target._vertex = QUrl(source.vertexShader)
    target._fragment = QUrl(source.fragmentShader)
    target._compute = QUrl(source.computeShader)
    target._generation += 1
    for signal in (
        target.expressionChanged,
        target.exprChanged,
        target.styleChanged,
        target.visibleChanged,
        target.labelChanged,
        target.shadersChanged,
        target.errorChanged,
    ):
        signal.emit()


def _sync_curves(target_plot: Plot, source_plot: Plot) -> None:
    from .curve import Curve

    source_curves = list(source_plot.curves)
    target_curves = list(target_plot.curves)
    # Reuse rows so a QML delegate/snapshot never sees a Python QObject that may be freed
    # and reused by the allocator on the next export.
    for target, source in zip(target_curves, source_curves):
        _copy_curve(target, source)
    for source in source_curves[len(target_curves):]:
        target = Curve("", color=source.color, line_width=source.lineWidth,
                       label=source.label, parent=target_plot.curves)
        _copy_curve(target, source)
        target_plot.curves._append(target)
    for target in reversed(target_curves[len(source_curves):]):
        target_plot.curves.remove_curve(target)


def _sync_guides(target_plot: Plot, source_plot: Plot) -> None:
    source_guides = [source_plot.guides.at(i) for i in range(source_plot.guides.rowCount())]
    target_guides = [target_plot.guides.at(i) for i in range(target_plot.guides.rowCount())]
    if [g.kind for g in target_guides] != [g.kind for g in source_guides[:len(target_guides)]]:
        target_plot.clear_guides()
        target_guides = []
    for index, source in enumerate(source_guides):
        if index < len(target_guides):
            target = target_guides[index]
            target.value = source.value
            target.color = source.color
            target.width = source.width
            target.style = source.style
            target.visible = source.visible
            continue
        guide = (target_plot.add_hline(source.value, source.color, source.width, source.style)
                 if source.kind == "h"
                 else target_plot.add_vline(source.value, source.color, source.width, source.style))
        guide.visible = source.visible
    for index in range(target_plot.guides.rowCount() - 1, len(source_guides) - 1, -1):
        target_plot.remove_guide(target_plot.guides.at(index))


def _sync_annotations(target_plot: Plot, source_plot: Plot) -> None:
    source_annotations = [
        source_plot.annotations.at(i) for i in range(source_plot.annotations.rowCount())
    ]
    target_count = target_plot.annotations.rowCount()
    for index, source in enumerate(source_annotations):
        if index < target_count:
            target = target_plot.annotations.at(index)
            target.text = source.text
            target.xy = source.xy
            target.xytext = source.xytext
            target.arrow = source.arrow
            target.color = source.color
            target.fontSize = source.fontSize
            target.visible = source.visible
            continue
        target = target_plot.add_annotation(
            source.text, source.xy, source.xytext, source.arrow, source.color,
            source.fontSize,
        )
        target.visible = source.visible
    for index in range(target_plot.annotations.rowCount() - 1, len(source_annotations) - 1, -1):
        target_plot.remove_annotation(target_plot.annotations.at(index))


def _sync_plot(target: Plot, source: Plot, *, transparent: bool) -> None:
    """Copy the caller's model into the long-lived offscreen model."""
    # Theme first: every style property below then reproduces any per-plot overrides.
    target.theme = source.theme
    meta = source.metaObject()
    skipped = {
        "objectName", "camera", "curves", "annotations", "guides", "plotError",
        "available_themes", "xlim", "ylim", "aspect", "theme",
    }
    for index in range(meta.propertyCount()):
        prop = meta.property(index)
        name = prop.name()
        if name in skipped or not prop.isWritable():
            continue
        setattr(target, name, getattr(source, name))

    source_camera = source.camera
    camera = target.camera
    camera.stop_animation()
    viewport = source_camera.viewport
    camera.set_viewport(viewport.x(), viewport.y())
    camera.set_view(source_camera.centre.x(), source_camera.centre.y(),
                    source_camera.scale_x, source_camera.scale_y)
    _sync_curves(target, source)
    _sync_guides(target, source)
    _sync_annotations(target, source)
    if transparent:
        target.background = QColor(0, 0, 0, 0)


class _OffscreenHost:
    """The process-wide offscreen widget and its long-lived target ``Plot``."""

    def __init__(self, size: tuple[float, float], render_mode: str) -> None:
        from PySide6.QtQuickWidgets import QQuickWidget as quick_widget

        from .plot import Plot
        from .view import qml_component_path, register_qml_types

        register_qml_types()
        self.widget = quick_widget()
        self.widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        self.widget.setResizeMode(quick_widget.ResizeMode.SizeRootObjectToView)
        self.widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.widget.resize(round(size[0]), round(size[1]))
        self.plot = Plot(program_source=None)
        self.plot.setParent(self.widget)
        self.widget.setInitialProperties(
            {"plot": self.plot, "renderMode": render_mode}
        )
        self.widget.setSource(QUrl.fromLocalFile(qml_component_path()))
        if self.widget.status() != quick_widget.Status.Ready:
            errors = "; ".join(error.toString() for error in self.widget.errors())
            raise RuntimeError(f"the QML component failed to load: {errors}")
        self.root = self.widget.rootObject()
        if self.root is None:
            raise RuntimeError("the QML component has no root object")
        self.widget.show()
        self.render_mode = render_mode

    def sync(self, source: Plot, *, size: tuple[float, float], render_mode: str,
             transparent: bool) -> None:
        logical_width = round(size[0])
        logical_height = round(size[1])
        if (self.widget.width(), self.widget.height()) != (logical_width, logical_height):
            self.widget.resize(logical_width, logical_height)
        if render_mode != self.render_mode:
            self.root.setProperty("renderMode", render_mode)
            self.render_mode = render_mode
        _sync_plot(self.plot, source, transparent=transparent)
        background = QColor(0, 0, 0, 0) if transparent else self.plot.background
        self.widget.setClearColor(background)


def _host(size: tuple[float, float], render_mode: str) -> _OffscreenHost:
    global _ATEXIT_REGISTERED, _HOST
    if _HOST is not None:
        from shiboken6 import isValid

        if isValid(_HOST.widget) and isValid(_HOST.plot):
            return _HOST
        _HOST = None
    _HOST = _OffscreenHost(size, render_mode)
    app = QCoreApplication.instance()
    if app is not None:
        app.aboutToQuit.connect(_dispose_host)
    if not _ATEXIT_REGISTERED:
        import atexit

        atexit.register(_dispose_host)
        _ATEXIT_REGISTERED = True
    return _HOST


_ATEXIT_REGISTERED = False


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


def _pair(value: Sequence[float], name: str) -> tuple[float, float]:
    try:
        lo, hi = (float(value[0]), float(value[1]))
    except (TypeError, IndexError, KeyError):
        raise ValueError(f"{name} must be a (min, max) pair, got {value!r}") from None
    if not hi > lo:
        raise ValueError(f"{name} must be increasing, got {value!r}")
    return lo, hi




def render(
    plot: Plot,
    *,
    xlim: Sequence[float] | None = None,
    ylim: Sequence[float] | None = None,
    width: float | None = None,
    height: float | None = None,
    dpi: float = 1.0,
    adjustable: str | None = None,
    transparent: bool = False,
    render_mode: str = "gpu",
) -> QImage:
    """Render ``plot`` offscreen and return the grabbed image, in device pixels.

    ``xlim`` / ``ylim`` default to the camera's own view (its centre and scales applied to the
    size it was told it has — that is exactly ``camera.xlim`` / ``ylim``), ``width`` /
    ``height`` default to the live view's device size (``dpi`` multiplies both), and
    ``adjustable`` reconciles the two parameter sets. The pixel size changes the resolution,
    never the region: the region cannot depend on the screen's ``devicePixelRatio``.
    ``render_mode`` is the same view choice as ``PlotView.renderMode``.
    """
    from .view import normalise_render_mode

    render_mode = normalise_render_mode(render_mode)
    dpi = float(dpi)
    if not dpi > 0:
        raise ValueError(f"dpi must be positive, got {dpi!r}")
    mode = "box" if adjustable is None else str(adjustable)      # matplotlib's own default
    if mode not in ADJUSTABLES:
        raise ValueError(f"adjustable must be one of {ADJUSTABLES}, got {adjustable!r}")
    for name, value in (("width", width), ("height", height)):
        if value is not None and not float(value) > 0:
            raise ValueError(f"{name} must be positive, got {value!r}")

    require_widget_app(
        context="exporting",
        hint=(
            "the offscreen render uses a QQuickWidget; create one (MathPlotWidget does it "
            "for you) or use a widgets host"
        ),
    )
    # Finish deletion of previous offscreen widgets before creating this one.  Otherwise the
    # deferred deletes run during the paint wait below, delaying this widget's first paint
    # under load and leaving grabFramebuffer() with a stale frame.
    drain_deferred_deletes()
    camera = plot.camera
    live = (camera.centre.x(), camera.centre.y(), camera.scale_x, camera.scale_y)
    live_size = (camera.viewport.x(), camera.viewport.y())

    host = _host(
        (max(1.0, live_size[0]), max(1.0, live_size[1])),
        render_mode,
    )
    widget = host.widget

    # width/height are device pixels, so the offscreen view gets the logical size
    pixel_ratio = widget.devicePixelRatioF()
    device = (
        round((float(width) if width is not None else live_size[0] * pixel_ratio) * dpi),
        round((float(height) if height is not None else live_size[1] * pixel_ratio) * dpi),
    )
    logical = (device[0] / pixel_ratio, device[1] / pixel_ratio)

    # The range: the camera's own view — its centre and scales applied to the size it was
    # told it has, which is exactly ``camera.xlim``/``ylim`` — unless the caller asked for
    # one. Not ``logical`` (the export's size): the scale is world units per logical pixel
    # *of the live view*, so deriving the range from the offscreen widget's logical size
    # made the region depend on the screen's devicePixelRatio and silently cropped it by
    # that factor (at DPR 1.5 a ±2.5 view came out as ±1.67 at 400×400 device pixels, and a
    # level set whose visible arc sat at |x| > 1.67 was not drawn at all). ``width``,
    # ``height`` and ``dpi`` change the number of pixels, never the region; a caller that
    # wants a different region passes ``xlim``/``ylim``.
    range_x = _pair(xlim, "xlim") if xlim is not None else (
        live[0] - 0.5 * live_size[0] * live[2], live[0] + 0.5 * live_size[0] * live[2])
    range_y = _pair(ylim, "ylim") if ylim is not None else (
        live[1] - 0.5 * live_size[1] * live[3], live[1] + 0.5 * live_size[1] * live[3])
    span_x, span_y = range_x[1] - range_x[0], range_y[1] - range_y[0]
    centre = (0.5 * (range_x[0] + range_x[1]), 0.5 * (range_y[0] + range_y[1]))

    if mode == "stretch":               # the range maps onto the size exactly
        scale = (span_x / logical[0], span_y / logical[1])
    elif mode == "box":                 # the live ratio, the range drawn as large as it fits
        # The largest scale (the smallest world units per pixel) for which the requested
        # range still fits: the binding axis is exact, the other keeps background margins.
        # Drawn without distortion — a world circle stays round, only the visible span
        # changes when the requested range's aspect differs from the size's.
        ratio = live[2] / live[3]
        scale_x = max(span_x / logical[0], ratio * span_y / logical[1])
        scale = (scale_x, scale_x / ratio)
    else:                               # "datalim": the live scales, the limits expand
        scale = (max(live[2], span_x / logical[0]), max(live[3], span_y / logical[1]))

    host.sync(plot, size=logical, render_mode=render_mode, transparent=transparent)
    target_camera = host.plot.camera
    target_camera.set_viewport(logical[0], logical[1])
    target_camera.set_view(centre[0], centre[1], scale[0], scale[1])
    # Let QML's Canvas-based furniture (grid, guides) handle its queued paint before the
    # synchronous readback; the scene-graph items are already ready, Canvas is not.
    image = grab_quick_widget(widget, settle_rounds=3)

    if image.size() != QSize(device[0], device[1]):
        # At a fractional devicePixelRatio the offscreen widget can land within one pixel of the
        # requested size; make the promise exact (a 1 px nearest resample is invisible).
        image = image.scaled(
            device[0], device[1],
            Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation,
        )
    return image
