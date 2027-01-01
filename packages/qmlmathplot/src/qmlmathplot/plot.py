"""Plot layer: what the view binds to — a camera, a list of curves, and the styling.

The plot owns no pixels: it is a plain QObject, so the same plot can be shown by
``PlotView``, embedded through ``MathPlotWidget`` or rendered offscreen. Styling lives here
(one property per knob, each with a notify signal) so a theme is just a dict of property
names — see ``theme``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtGui import QColor, QImage, QVector2D

from .camera import Camera
from .curve import DEFAULT_COLOR_CYCLE, Curve, CurveListModel
from .overlay import Annotation, AnnotationListModel, Guide, GuideListModel
from .protocol import Program, ProgramSource
from .themes import names, resolve

if TYPE_CHECKING:  # annotations only; the model never parses expressions itself
    import sympy as sp

__all__ = ["Plot"]


def _to_color(value: object) -> QColor:
    return QColor(value) if not isinstance(value, QColor) else QColor(value)


#: Value conversions per style kind (QML hands over whatever JS has: 1 for a bool, a string
#: for a colour, …).
_CONVERTERS = {
    bool: bool,
    int: int,
    float: float,
    str: str,
    QColor: _to_color,
}


def _style(kind: object, name: str, notify: Signal, default: object) -> Property:
    """One style Property, with the house rules baked in: converts, idempotent, and emits its
    notify signal only on a real change (a theme writes every knob in a row).

    ``notify`` must be the signal *object* (PySide6 needs it to wire the property up; a name
    string silently leaves the property without a notify signal, and QML bindings then never
    refresh). Emitting goes through the descriptor protocol to reach this instance's signal.
    """
    convert = _CONVERTERS.get(kind)

    def getter(self: Plot) -> object:
        return getattr(self, "_" + name, default)

    def setter(self: Plot, value: object) -> None:
        value = convert(value) if convert is not None else value  # type: ignore[operator]
        if value == getattr(self, "_" + name, default):
            return
        setattr(self, "_" + name, value)
        notify.__get__(self, type(self)).emit()

    return Property(kind, getter, setter, notify=notify)


def _normalise_ticks(
    values: object, labels: object = None
) -> list[list[float | str]]:
    """``[value, ...]`` or ``[[value, label], ...]`` -> QML-readable pairs."""
    if values is None:
        return []
    label_list = list(labels) if labels is not None else []
    out: list[list[float | str]] = []
    for index, item in enumerate(values):  # type: ignore[union-attr]
        if isinstance(item, (list, tuple)):
            if len(item) < 2:
                raise ValueError(f"tick pair must be (value, label), got {item!r}")
            value, label = item[0], item[1]
        else:
            value = item
            label = label_list[index] if index < len(label_list) else f"{float(value):g}"
        out.append([float(value), str(label)])
    return out


class Plot(QObject):
    """The canvas state: a camera, the curves, and how they are dressed."""

    cameraChanged = Signal()
    curvesChanged = Signal()
    programSourceChanged = Signal()
    plotErrorChanged = Signal()
    sampleCountChanged = Signal()
    viewChanged = Signal()
    aspectChanged = Signal()  # forwarded from the camera (the forwarded `aspect`)
    themeChanged = Signal()

    backgroundChanged = Signal()
    axisColorChanged = Signal()
    axisWidthChanged = Signal()
    axesPositionChanged = Signal()
    available_themesChanged = Signal()
    gridChanged = Signal()
    gridColorChanged = Signal()
    gridWidthChanged = Signal()
    gridAlphaChanged = Signal()
    gridStyleChanged = Signal()
    colorCycleChanged = Signal()
    lineWidthChanged = Signal()
    textColorChanged = Signal()
    tickColorChanged = Signal()
    tickLengthChanged = Signal()
    fontSizeChanged = Signal()
    tickFontSizeChanged = Signal()
    fontFamilyChanged = Signal()
    fontWeightChanged = Signal()
    labelWeightChanged = Signal()
    titleChanged = Signal()
    titleColorChanged = Signal()
    titleFontSizeChanged = Signal()
    titleBoldChanged = Signal()
    xlabelChanged = Signal()
    ylabelChanged = Signal()
    ticksVisibleChanged = Signal()
    annotationsChanged = Signal()
    guidesChanged = Signal()
    legendChanged = Signal()
    legendPositionChanged = Signal()
    xticksChanged = Signal()
    yticksChanged = Signal()
    gridXChanged = Signal()
    gridYChanged = Signal()
    tickWidthChanged = Signal()
    tickPadChanged = Signal()
    ticksTopChanged = Signal()
    ticksRightChanged = Signal()
    minorTicksChanged = Signal()
    spineTopChanged = Signal()
    spineBottomChanged = Signal()
    spineLeftChanged = Signal()
    spineRightChanged = Signal()

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        program_source: ProgramSource | None = None,
    ) -> None:
        super().__init__(parent)
        self._camera = Camera(self)
        self._theme = ""
        self._program_source = program_source
        self._curves = CurveListModel(DEFAULT_COLOR_CYCLE, self.line_width, self,
                                      program_source=program_source)
        self._curves.curveErrorChanged.connect(self._on_curve_error)
        self._annotations = AnnotationListModel(self)
        self._guides = GuideListModel(self)
        self._camera.viewChanged.connect(self.viewChanged)
        self._camera.aspectChanged.connect(self.aspectChanged)
        self.cameraChanged.emit()
        self.curvesChanged.emit()
        # matplotlib's look out of the box: the theme file is the single source of truth, so
        # the fallbacks above and the theme agree instead of drifting apart.
        self._set_theme("default")

    # ------------------------------------------------------------- the model
    def _get_camera(self) -> Camera:
        return self._camera

    camera: Camera = Property(Camera, _get_camera, notify=cameraChanged)

    def _get_sample_count(self) -> int:
        return int(getattr(self, "_sample_count", 4))

    def _set_sample_count(self, value: object) -> None:
        # MSAA level of the RHI render target. 4x is the default (visually indistinguishable
        # from 8x here, with half the multisample memory); 8x/2x/1x remain available.
        samples = int(value)  # type: ignore[arg-type]
        if samples not in (1, 2, 4, 8):
            raise ValueError(f"sampleCount must be 1, 2, 4 or 8, got {samples!r}")
        if samples == self._get_sample_count():
            return
        self._sample_count = samples
        self.sampleCountChanged.emit()

    #: MSAA sample count of the RHI target (1, 2, 4 or 8). 4 by default.
    sampleCount: int = Property(int, _get_sample_count, _set_sample_count,
                                notify=sampleCountChanged)

    @property
    def program_source(self) -> ProgramSource | None:
        """The text -> Program source; pass one explicitly (see ``qmlmathplot.calc``)."""
        return self._program_source

    @program_source.setter
    def program_source(self, source: ProgramSource | None) -> None:
        if source is self._program_source:
            return
        self._program_source = source
        self._curves.set_program_source(source)
        self.programSourceChanged.emit()

    def _on_curve_error(self) -> None:
        self.plotErrorChanged.emit()

    def _get_plot_error(self) -> str:
        for curve in self._curves:
            if curve.error:
                return curve.error
        return ""

    #: The first non-empty curve error (what a plot pane should show).
    plotError: str = Property(str, _get_plot_error, notify=plotErrorChanged)

    def _get_curves(self) -> CurveListModel:
        return self._curves

    # Declared as QObject: PySide6 cannot register a Python QAbstractListModel subclass as a
    # Qt property type (the meta-object rejects "QAbstractListModel*"), and QML only needs the
    # object to *be* a list model.
    curves: CurveListModel = Property(QObject, _get_curves, notify=curvesChanged)

    def _get_annotations(self) -> AnnotationListModel:
        return self._annotations

    annotations: AnnotationListModel = Property(QObject, _get_annotations, constant=True)

    def _get_guides(self) -> GuideListModel:
        return self._guides

    guides: GuideListModel = Property(QObject, _get_guides, constant=True)

    @Slot(str, "QVariant", "QVariant", bool, "QVariant", float, result=QObject)
    @Slot(str, "QVariant", "QVariant", bool, result=QObject)
    def add_annotation(
        self,
        text: str,
        xy: object,
        xytext: object = (0.0, 0.0),
        arrow: bool = False,
        color: object = None,
        font_size: float | None = None,
    ) -> Annotation:
        """Add a label at world ``xy``, offset by ``xytext`` logical pixels."""
        item = Annotation(
            text,
            xy,
            xytext,
            arrow=arrow,
            color=self.text_color if color is None else color,
            font_size=self.font_size if font_size is None else font_size,
            parent=self._annotations,
        )
        self._annotations.add(item)
        self.annotationsChanged.emit()
        return item

    def add_text(self, x: float, y: float, text: str, **kwargs: object) -> Annotation:
        """Place a text label at world ``(x, y)`` (no arrow)."""
        return self.add_annotation(text, (x, y), (0.0, 0.0), False, **kwargs)

    def annotate(
        self,
        text: str,
        xy: object,
        xytext: object = (24.0, -18.0),
        arrowprops: dict[str, object] | None = None,
        **kwargs: object,
    ) -> Annotation:
        """Matplotlib-style ``annotate(text, xy=..., xytext=..., arrowprops=...)``."""
        color = kwargs.pop("color", None)
        font_size = kwargs.pop("font_size", kwargs.pop("fontsize", None))
        if color is None and arrowprops is not None:
            color = arrowprops.get("color")
        return self.add_annotation(
            text, xy, xytext, arrowprops is not None, color, font_size
        )

    @Slot(QObject)
    def remove_annotation(self, annotation: Annotation) -> None:
        self._annotations.remove(annotation)
        self.annotationsChanged.emit()

    def clear_annotations(self) -> None:
        self._annotations.clear()
        self.annotationsChanged.emit()

    @Slot(float, "QVariant", float, str, result=QObject)
    def add_hline(
        self, y: float, color: object = None, width: float = 1.0, style: str = "--"
    ) -> Guide:
        guide = Guide(
            "h",
            float(y),
            color=self.grid_color if color is None else color,
            width=width,
            style=style,
            parent=self._guides,
        )
        self._guides.add(guide)
        self.guidesChanged.emit()
        return guide

    @Slot(float, "QVariant", float, str, result=QObject)
    def add_vline(
        self, x: float, color: object = None, width: float = 1.0, style: str = "--"
    ) -> Guide:
        guide = Guide(
            "v",
            float(x),
            color=self.grid_color if color is None else color,
            width=width,
            style=style,
            parent=self._guides,
        )
        self._guides.add(guide)
        self.guidesChanged.emit()
        return guide

    @Slot(QObject)
    def remove_guide(self, guide: Guide) -> None:
        self._guides.remove(guide)
        self.guidesChanged.emit()

    def clear_guides(self) -> None:
        self._guides.clear()
        self.guidesChanged.emit()

    def _get_xlim(self) -> QVector2D:
        return self._camera.xlim

    def _set_xlim(self, value: object) -> None:
        self._camera.xlim = value

    def _get_ylim(self) -> QVector2D:
        return self._camera.ylim

    def _set_ylim(self, value: object) -> None:
        self._camera.ylim = value

    def _get_aspect(self) -> float:
        return self._camera.aspect

    def _set_aspect(self, value: object) -> None:
        self._camera.aspect = value

    # Forwarded to the camera; "QVariant" so a plain (lo, hi) pair is accepted as well.
    xlim: QVector2D = Property("QVariant", _get_xlim, _set_xlim, notify=viewChanged)
    ylim: QVector2D = Property("QVariant", _get_ylim, _set_ylim, notify=viewChanged)
    # `aspect` is forwarded too because a QML *binding* cannot reach through an object chain
    # (`plot.camera.aspect: 1.0` is rejected by QML), while a direct property binds fine.
    aspect: float = Property(float, _get_aspect, _set_aspect, notify=aspectChanged)

    # "QVariant" for the expression so a sympy expression arrives *unconverted*: a `str` slot
    # would have PySide stringify it first, i.e. the very Expr -> str -> Expr round trip this
    # signature exists to avoid (QML passes a string, which is unchanged).
    @Slot("QVariant", "QVariant", "QVariant", str, result=QObject)
    @Slot("QVariant", result=QObject)
    def add_curve(
        self,
        expression: "str | sp.Basic",
        color: object = None,
        line_width: object = None,
        label: str = "",
    ) -> Curve:
        """Add a curve (colour and width default to the plot's cycle and ``lineWidth``).

        The artist follows the expression's free symbols: ``x`` (or none) is a 1-D curve
        ``y = f(x)``, ``x`` **and** ``y`` is an implicit curve — the level set ``F(x, y) = 0``,
        so ``add_curve("x**2 + y**2 - 1")`` is a circle. Any other free symbol is reported on
        ``curve.error`` (substitute parameters first). A sympy ``Eq(lhs, rhs)`` is normalized
        to ``lhs - rhs`` and treated as a level set even when only ``x`` is free. Requires a
        ``program_source`` (``Plot(program_source=...)``); without one, add_curve raises
        ``ProgramSourceMissingError``.
        """
        return self._curves.add_curve(expression, color, line_width, label)

    def add_program(
        self,
        program: Program,
        color: object = None,
        line_width: object = None,
        label: str = "",
    ) -> Curve:
        """Add a curve from a program built elsewhere (no parsing, no source)."""
        return self._curves.add_program(program, color=color, line_width=line_width, label=label)

    @Slot("QVariant", "QVariant", "QVariant", "QVariant", str, result=QObject)
    @Slot("QVariant", "QVariant", result=QObject)
    def add_points(
        self,
        x: object,
        y: object,
        color: object = None,
        line_width: object = None,
        label: str = "",
    ) -> Curve:
        """Add a data curve: the polyline through ``(x, y)`` (numpy arrays work; NaN breaks)."""
        return self._curves.add_points(x, y, color, line_width, label)

    @Slot("QVariant", "QVariant", "QVariant", str, result=QObject)
    @Slot("QVariant", result=QObject)
    def add_implicit(
        self,
        expression: str | sp.Basic,
        color: object = None,
        line_width: object = None,
        label: str = "",
    ) -> Curve:
        """Add an implicit curve — the level set ``F(x, y) = 0`` — explicitly, whatever the
        expression's free symbols (``x`` alone gives vertical lines; ``Eq(lhs, rhs)`` is
        normalized to ``lhs - rhs``).

        Drawn per pixel like the other artists, with no sampling: ``|F|`` divided by ``|grad F|``
        in pixels is the distance to the level set. Smooth, single-sheet level sets only for now
        — thin features and several branches through one pixel are not handled yet.
        """
        return self._curves.add_implicit(expression, color, line_width, label)

    @Slot(QObject)
    def remove_curve(self, curve: Curve) -> None:
        self._curves.remove_curve(curve)

    # --------------------------------------------------------------- export
    @Slot(result="QVariant")
    def to_image(
        self,
        *,
        xlim: object = None,
        ylim: object = None,
        width: float | None = None,
        height: float | None = None,
        dpi: float = 1.0,
        adjustable: str | None = None,
        transparent: bool = False,
        render_mode: str = "gpu",
    ) -> QImage:
        """Export this canvas region offscreen and return it (device pixels).

        This is an **export**, not a live screenshot: it re-renders an offscreen QML view.
        QML's ``grabToImage()`` is the screenshot API. QML calls this with no arguments to
        export the live view at its own size; the model has no view renderer, so
        ``render_mode`` is ``"gpu"`` (default) or ``"cpu"``. ``MathPlotWidget.to_image()``
        forwards the widget's own mode.
        """
        from .export import render  # lazy: a pure-QML app never needs QtWidgets

        return render(
            self,
            xlim=xlim,
            ylim=ylim,
            width=width,
            height=height,
            dpi=dpi,
            adjustable=adjustable,
            transparent=transparent,
            render_mode=render_mode,
        )

    def to_matplotlib(
        self,
        *,
        xlim: object = None,
        ylim: object = None,
        samples: int = 2000,
        implicit_grid: int = 240,
        adjustable: str = "box",
    ) -> object:
        """Hand this plot to matplotlib and return a ``matplotlib.figure.Figure`` (one Axes).

        This is a **second renderer**, and a *sampled* one: matplotlib draws polylines, so an
        oscillating function such as ``sin(1/x)`` aliases (exactly what the Qt view avoids by
        evaluating the expression per pixel), the fonts and antialiasing differ from the Qt
        view, and the style mapping is partial — background, grid, per-curve colour/width,
        tick/text colours, font sizes, title, axis colour/width, the limits, the aspect with
        matplotlib's ``adjustable``, and ``axes_position="zero"`` (spines through the origin).
        Implicit curves are drawn as contour lines on an ``implicit_grid`` × ``implicit_grid``
        sample grid. What it buys is vector output and matplotlib's ecosystem, nothing else.
        Needs the optional ``matplotlib`` extra (``pip install 'qmlmathplot[matplotlib]'``).
        """
        from .mpl import figure_for

        return figure_for(
            self,
            xlim=xlim,
            ylim=ylim,
            samples=samples,
            implicit_grid=implicit_grid,
            adjustable=adjustable,
        )

    @Slot(str)
    def savefig(self, path: str, *, backend: str = "qt", **kwargs: object) -> None:
        """Write the plot to ``path`` (the format comes from the suffix); QML passes a path only.

        ``backend="qt"`` (the default) renders through the offscreen Qt view — device pixels,
        with :meth:`to_image`'s keywords. ``backend="matplotlib"`` renders a *sampled* figure
        through :meth:`to_matplotlib` and calls matplotlib's own ``savefig``, so vector formats
        (``.svg``, ``.pdf``) work and the look is matplotlib's, not the Qt view's.
        """
        if backend == "qt":
            if not self.to_image(**kwargs).save(str(path)):
                raise OSError(f"could not write the export to {path!r}")
            return
        if backend == "matplotlib":
            from .mpl import save_via_matplotlib

            save_via_matplotlib(self, str(path), **kwargs)
            return
        raise ValueError(f'backend must be "qt" or "matplotlib", got {backend!r}')

    # -------------------------------------------------------------- styling
    # The fallbacks repeat matplotlib's default style (themes/default.mplstyle, applied in
    # __init__) so a plot looks the same whether or not a theme was applied.
    background: QColor = _style(
        QColor, "background", backgroundChanged, QColor("white")
    )
    grid: bool = _style(bool, "grid", gridChanged, False)
    grid_color: QColor = _style(
        QColor, "grid_color", gridColorChanged, QColor("#b0b0b0")
    )
    grid_width: float = _style(float, "grid_width", gridWidthChanged, 1.07)
    grid_alpha: float = _style(float, "grid_alpha", gridAlphaChanged, 1.0)
    #: "-" | "--" | ":" | "-." (QML turns it into a dash pattern).
    grid_style: str = _style(str, "grid_style", gridStyleChanged, "-")
    axis_color: QColor = _style(QColor, "axis_color", axisColorChanged, QColor("black"))
    axis_width: float = _style(float, "axis_width", axisWidthChanged, 1.07)
    text_color: QColor = _style(QColor, "text_color", textColorChanged, QColor("black"))
    tick_color: QColor = _style(QColor, "tick_color", tickColorChanged, QColor("black"))
    tick_length: float = _style(float, "tick_length", tickLengthChanged, 4.67)
    font_size: float = _style(float, "font_size", fontSizeChanged, 13.33)
    tick_font_size: float = _style(float, "tick_font_size", tickFontSizeChanged, 13.33)
    font_family: str = _style(str, "font_family", fontFamilyChanged, "sans-serif")
    font_weight: int = _style(int, "font_weight", fontWeightChanged, 400)
    label_weight: int = _style(int, "label_weight", labelWeightChanged, 400)
    title: str = _style(str, "title", titleChanged, "")
    #: Axis labels, drawn in `text_color` / `font_size` (Matplotlib's `axes.labelcolor` /
    #: `font.size`, which the theme converter already maps).
    xlabel: str = _style(str, "xlabel", xlabelChanged, "")
    ylabel: str = _style(str, "ylabel", ylabelChanged, "")
    title_color: QColor = _style(
        QColor, "title_color", titleColorChanged, QColor("black")
    )
    title_font_size: float = _style(
        float, "title_font_size", titleFontSizeChanged, 16.0
    )
    title_bold: bool = _style(bool, "title_bold", titleBoldChanged, False)
    ticks_visible: bool = _style(bool, "ticks_visible", ticksVisibleChanged, True)

    # ------------------------------------------------------------ legend/ticks
    legend: bool = _style(bool, "legend", legendChanged, False)

    _LEGEND_POSITIONS = ("best", "upper right", "upper left", "lower right", "lower left")

    def _get_legend_position(self) -> str:
        return getattr(self, "_legend_position", "upper right")

    def _set_legend_position(self, value: str) -> None:
        value = str(value)
        if value not in self._LEGEND_POSITIONS:
            raise ValueError(
                f"legendPosition must be one of {self._LEGEND_POSITIONS}, got {value!r}"
            )
        if value == self._get_legend_position():
            return
        self._legend_position = value
        self.legendPositionChanged.emit()

    legend_position: str = Property(
        str, _get_legend_position, _set_legend_position, notify=legendPositionChanged
    )

    def _get_xticks(self) -> list[list[float | str]]:
        return list(getattr(self, "_xticks", []))

    def _set_xticks(self, value: object) -> None:
        ticks = _normalise_ticks(value)
        if ticks == getattr(self, "_xticks", []):
            return
        self._xticks = ticks
        self.xticksChanged.emit()

    #: Explicit x tick positions/labels; empty means automatic nice numbers.
    xticks: list[list[float | str]] = Property(
        "QVariant", _get_xticks, _set_xticks, notify=xticksChanged
    )

    def _get_yticks(self) -> list[list[float | str]]:
        return list(getattr(self, "_yticks", []))

    def _set_yticks(self, value: object) -> None:
        ticks = _normalise_ticks(value)
        if ticks == getattr(self, "_yticks", []):
            return
        self._yticks = ticks
        self.yticksChanged.emit()

    yticks: list[list[float | str]] = Property(
        "QVariant", _get_yticks, _set_yticks, notify=yticksChanged
    )

    @Slot("QVariant", "QVariant")
    @Slot("QVariant")
    def set_xticks(self, values: object, labels: object = None) -> None:
        self.xticks = _normalise_ticks(values, labels)

    @Slot("QVariant", "QVariant")
    @Slot("QVariant")
    def set_yticks(self, values: object, labels: object = None) -> None:
        self.yticks = _normalise_ticks(values, labels)

    def clear_xticks(self) -> None:
        self.xticks = []

    def clear_yticks(self) -> None:
        self.yticks = []

    grid_x: bool = _style(bool, "grid_x", gridXChanged, True)
    grid_y: bool = _style(bool, "grid_y", gridYChanged, True)
    tick_width: float = _style(float, "tick_width", tickWidthChanged, 1.0)
    tick_pad: float = _style(float, "tick_pad", tickPadChanged, 3.0)
    ticks_top: bool = _style(bool, "ticks_top", ticksTopChanged, False)
    ticks_right: bool = _style(bool, "ticks_right", ticksRightChanged, False)
    minor_ticks: bool = _style(bool, "minor_ticks", minorTicksChanged, False)
    spine_top: bool = _style(bool, "spine_top", spineTopChanged, True)
    spine_bottom: bool = _style(bool, "spine_bottom", spineBottomChanged, True)
    spine_left: bool = _style(bool, "spine_left", spineLeftChanged, True)
    spine_right: bool = _style(bool, "spine_right", spineRightChanged, True)

    def _get_color_cycle(self) -> list[str]:
        return list(getattr(self, "_color_cycle", DEFAULT_COLOR_CYCLE))

    def _set_color_cycle(self, value: object) -> None:
        cycle = [str(entry) for entry in value] or [DEFAULT_COLOR_CYCLE[0]]  # type: ignore[union-attr]
        if cycle == self._get_color_cycle():
            return
        self._color_cycle = cycle
        self._curves.set_color_cycle(tuple(cycle))
        self.colorCycleChanged.emit()

    color_cycle: list[str] = Property(
        "QVariant", _get_color_cycle, _set_color_cycle, notify=colorCycleChanged
    )

    def _get_line_width(self) -> float:
        return float(getattr(self, "_line_width", 2.0))

    def _set_line_width(self, value: float) -> None:
        value = float(value)
        if value == self._get_line_width():
            return
        self._line_width = value
        self._curves.set_default_line_width(value)  # default for the curves added later
        self.lineWidthChanged.emit()

    #: Default line width of new curves (logical pixels).
    line_width: float = Property(
        float, _get_line_width, _set_line_width, notify=lineWidthChanged
    )

    def _get_axes_position(self) -> str:
        return getattr(self, "_axes_position", "zero")

    def _set_axes_position(self, value: str) -> None:
        value = str(value)
        if value not in ("zero", "edge", "box"):
            raise ValueError(
                f'axesPosition must be "zero", "edge" or "box", got {value!r}'
            )
        if value == self._get_axes_position():
            return
        self._axes_position = value
        self.axesPositionChanged.emit()

    #: Where the ticks ride: axes through world (0,0) ("zero"), the item's edges without
    #: lines ("edge"), or four Matplotlib-style spines around the viewport ("box").
    axes_position: str = Property(
        str, _get_axes_position, _set_axes_position, notify=axesPositionChanged
    )

    def _get_available_themes(self) -> list[str]:
        return list(names())

    #: Theme names a host can offer (``themes.names()``); read-only.
    available_themes: list[str] = Property(
        "QVariant", _get_available_themes, notify=available_themesChanged
    )

    def _get_theme(self) -> str:
        return getattr(self, "_theme", "")

    def _set_theme(self, name: str) -> None:
        """Apply a named theme: every entry is a style property of this object.

        Assigning a theme always applies it — that is what makes ``plot.theme = "default"`` a
        reset back to matplotlib's look. The style setters emit only on a real change, so a
        re-application does not churn. An unknown name raises ``KeyError`` before applying
        anything, leaving the current look alone.
        """
        name = str(name)
        resolved = resolve(name)
        for key, value in resolved.items():
            setattr(self, key, value)
        if name == self._get_theme():
            return
        self._theme = name
        self.themeChanged.emit()

    theme: str = Property(str, _get_theme, _set_theme, notify=themeChanged)
