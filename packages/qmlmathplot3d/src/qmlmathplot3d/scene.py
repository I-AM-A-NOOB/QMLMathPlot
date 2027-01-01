"""MVVM model layer for the 3-D plot (QtCore/QtGui only, no QtQuick3D).

A :class:`Plot3D` is the view-independent scene state: a :class:`Camera3D`, an ordered
list of :class:`SceneObject` meshes and the styled properties shared with the Matplotlib-
like theme system.  Geometry maths lives in the Qt-free modules (``surface``, ``quadrics``,
``curves``, ...); QtQuick3D conversion lives in the view-model/renderer layer and
expression parsing belongs to the host (for example the explorer example).
"""
from __future__ import annotations

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QModelIndex,
    QObject,
    Qt,
    Signal,
    Slot,
)
from PySide6.QtGui import QColor, QImage

from . import themes
from .camera import Camera3D
from .surface import LineMesh, SurfaceMesh

__all__ = ["Plot3D", "SceneObject", "SceneObjectListModel"]


def _color(value: object) -> QColor:
    if isinstance(value, QColor):
        return QColor(value)
    return QColor(value)


def _style(kind: object, name: str, notify: Signal, default: object) -> Property:
    """One style Property backed by the resolved theme dictionary.

    All style properties share ``styleChanged``; Qt/QML bindings re-evaluate on a theme
    switch or an individual style edit without requiring a notify signal per property.
    """
    convert = _color if kind is QColor else kind  # type: ignore[assignment]

    def getter(self: Plot3D) -> object:
        raw = self._style.get(name, default)
        return convert(raw) if convert is not None else raw  # type: ignore[operator]

    def setter(self: Plot3D, value: object) -> None:
        value = convert(value) if convert is not None else value  # type: ignore[operator]
        current = getter(self)
        if value == current:
            return
        self._style[name] = value
        notify.__get__(self, type(self)).emit()  # type: ignore[attr-defined]

    return Property(kind, getter, setter, notify=notify)


class SceneObject(QObject):
    """One display mesh in a :class:`Plot3D` scene."""

    visibleChanged = Signal()
    colorChanged = Signal()
    twoSidedChanged = Signal()
    wireframeChanged = Signal()
    meshChanged = Signal()
    wireMeshChanged = Signal()

    def __init__(
        self,
        mesh: SurfaceMesh | None = None,
        *,
        wire_mesh: LineMesh | None = None,
        color: object | None = None,
        two_sided: bool = True,
        name: str = "",
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._visible = True
        self._color = _color("#1f77b4" if color is None else color)
        self._auto_color = color is None
        self._two_sided = bool(two_sided)
        self._wireframe_visible = False
        self._wireframe_opacity = 1.0
        self._name = str(name)
        self._mesh: SurfaceMesh | None = None
        self._wire_mesh: LineMesh | None = None
        if mesh is not None:
            self.set_mesh(mesh)
        if wire_mesh is not None:
            self.set_wire_mesh(wire_mesh)

    # --------------------------------------------------------------- mesh
    @property
    def mesh(self) -> SurfaceMesh | None:
        return self._mesh

    def set_mesh(
        self, mesh: SurfaceMesh | None, *, two_sided: bool | None = None
    ) -> None:
        if mesh is not None and not isinstance(mesh, SurfaceMesh):
            raise TypeError("mesh must be a SurfaceMesh or None")
        two_sided_changed = False
        if two_sided is not None:
            value = bool(two_sided)
            two_sided_changed = value != self._two_sided
            self._two_sided = value
        if mesh is not self._mesh:
            self._mesh = mesh
            self.meshChanged.emit()
        if two_sided_changed:
            self.twoSidedChanged.emit()

    @property
    def wire_mesh(self) -> LineMesh | None:
        return self._wire_mesh

    def set_wire_mesh(self, mesh: LineMesh | None) -> None:
        if mesh is not None and not isinstance(mesh, LineMesh):
            raise TypeError("wire_mesh must be a LineMesh or None")
        if mesh is self._wire_mesh:
            return
        self._wire_mesh = mesh
        self.wireMeshChanged.emit()
        self.wireframeChanged.emit()

    # ------------------------------------------------------------- style
    @Property(str, constant=True)
    def name(self) -> str:
        return self._name

    @Property(bool, notify=visibleChanged)
    def visible(self) -> bool:
        return self._visible

    @visible.setter
    def visible(self, value: bool) -> None:
        value = bool(value)
        if value != self._visible:
            self._visible = value
            self.visibleChanged.emit()

    @Property(QColor, notify=colorChanged)
    def color(self) -> QColor:
        return QColor(self._color)

    @color.setter
    def color(self, value: object) -> None:
        color = _color(value)
        if color != self._color or self._auto_color:
            self._auto_color = False
            self._color = color
            self.colorChanged.emit()

    def _set_auto_color(self, value: object) -> None:
        color = _color(value)
        if color != self._color:
            self._color = color
            self.colorChanged.emit()

    @Property(bool, notify=twoSidedChanged)
    def twoSided(self) -> bool:
        return self._two_sided

    @twoSided.setter
    def twoSided(self, value: bool) -> None:
        value = bool(value)
        if value != self._two_sided:
            self._two_sided = value
            self.twoSidedChanged.emit()

    @Property(bool, notify=wireframeChanged)
    def wireframeVisible(self) -> bool:
        return self._wireframe_visible

    @wireframeVisible.setter
    def wireframeVisible(self, value: bool) -> None:
        value = bool(value)
        if value != self._wireframe_visible:
            self._wireframe_visible = value
            self.wireframeChanged.emit()

    @Property(float, notify=wireframeChanged)
    def wireframeOpacity(self) -> float:
        return self._wireframe_opacity

    @wireframeOpacity.setter
    def wireframeOpacity(self, value: float) -> None:
        value = max(0.0, min(1.0, float(value)))
        if value != self._wireframe_opacity:
            self._wireframe_opacity = value
            self.wireframeChanged.emit()


class SceneObjectListModel(QAbstractListModel):
    """Ordered :class:`SceneObject` list exposed to QML as ``Plot3D.objects``."""

    _OBJECT_ROLE = Qt.ItemDataRole.UserRole + 1
    objectsChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._objects: list[SceneObject] = []

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._objects)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid() or index.row() >= len(self._objects):
            return None
        if role == self._OBJECT_ROLE:
            return self._objects[index.row()]
        return None

    def roleNames(self) -> dict[int, bytes]:  # noqa: N802
        return {self._OBJECT_ROLE: b"sceneObject"}

    def __len__(self) -> int:
        return len(self._objects)

    def __iter__(self):
        return iter(self._objects)

    def at(self, index: int) -> SceneObject:
        return self._objects[index]

    def add(self, obj: SceneObject) -> SceneObject:
        row = len(self._objects)
        self.beginInsertRows(QModelIndex(), row, row)
        self._objects.append(obj)
        obj.setParent(self)
        self.endInsertRows()
        self.objectsChanged.emit()
        return obj

    def remove(self, obj: SceneObject) -> bool:
        try:
            row = self._objects.index(obj)
        except ValueError:
            return False
        self.beginRemoveRows(QModelIndex(), row, row)
        self._objects.pop(row)
        obj.setParent(None)
        self.endRemoveRows()
        self.objectsChanged.emit()
        return True

    def clear(self) -> None:
        if not self._objects:
            return
        self.beginResetModel()
        old = self._objects
        self._objects = []
        for obj in old:
            obj.setParent(None)
        self.endResetModel()
        self.objectsChanged.emit()


class Plot3D(QObject):
    """Model for one 3-D plotting scene: camera, objects and styling."""

    themeChanged = Signal()
    styleChanged = Signal()
    objectsChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._camera = Camera3D(self)
        self._objects = SceneObjectListModel(self)
        self._objects.objectsChanged.connect(self.objectsChanged)
        self._theme = "default"
        self._style: dict[str, object] = themes.defaults()
        self._style.update(themes.resolve("default"))

    # -------------------------------------------------------------- model
    def _get_camera(self) -> Camera3D:
        return self._camera

    camera: Camera3D = Property(Camera3D, _get_camera, constant=True)

    def _get_objects(self) -> SceneObjectListModel:
        return self._objects

    objects: SceneObjectListModel = Property(QObject, _get_objects, constant=True)

    @Slot("QVariant", "QVariant", bool, str, result=QObject)
    @Slot(result=QObject)
    def add_mesh(
        self,
        mesh: SurfaceMesh | None = None,
        color: object | None = None,
        two_sided: bool = True,
        name: str = "",
        *,
        wire_mesh: LineMesh | None = None,
    ) -> SceneObject:
        """Add a triangle mesh (and optional line wireframe) to the scene."""
        obj = SceneObject(mesh=mesh, wire_mesh=wire_mesh, color=color,
                          two_sided=two_sided, name=name, parent=self._objects)
        if color is None:
            obj._set_auto_color(self.object_color)
        self._objects.add(obj)
        return obj

    def add_object(self, obj: SceneObject) -> SceneObject:
        """Add an existing :class:`SceneObject` (host-managed lifecycle)."""
        self._objects.add(obj)
        return obj

    @Slot(QObject)
    def remove_object(self, obj: SceneObject) -> None:
        self._objects.remove(obj)

    @Slot()
    def clear_objects(self) -> None:
        self._objects.clear()

    # --------------------------------------------------------------- export
    @Slot(result="QVariant")
    def to_image(
        self,
        *,
        width: float | None = None,
        height: float | None = None,
        dpi: float = 1.0,
        transparent: bool = False,
    ) -> QImage:
        """Export this scene offscreen and return the grabbed image in device pixels.

        ``width`` / ``height`` default to the live viewport at its devicePixelRatio;
        ``dpi`` multiplies both.  The camera target/orientation and the live background are
        restored before returning.
        """
        from .export import render

        return render(
            self,
            width=width,
            height=height,
            dpi=dpi,
            transparent=transparent,
        )

    def to_matplotlib(
        self,
        *,
        xlim: object = None,
        ylim: object = None,
        zlim: object = None,
        clip: bool = True,
    ) -> object:
        """Hand this scene to matplotlib and return a ``matplotlib.figure.Figure``.

        The hand-off is an **approximate second renderer** using mplot3d: visible meshes
        and wireframes are transferred as collections, the camera orbit and clipping-cube
        limits are mapped, and the style is applied to panes/grid/ticks.  It is intended
        for vector output (``.svg``/``.pdf``) and matplotlib's ecosystem; use
        :meth:`to_image` for the live QtQuick3D look.  Needs the optional ``matplotlib``
        extra (``pip install 'qmlmathplot3d[matplotlib]'``).
        """
        from .mpl import figure_for

        return figure_for(self, xlim=xlim, ylim=ylim, zlim=zlim, clip=clip)

    @Slot(str)
    def savefig(self, path: str, *, backend: str = "qt", **kwargs: object) -> None:
        """Write the offscreen render to ``path`` (the format follows the suffix).

        ``backend="qt"`` writes the offscreen QtQuick3D frame; ``backend="matplotlib"``
        writes the approximate mplot3d hand-off, supporting vector formats such as
        ``.svg``/``.pdf``.  The matplotlib hand-off needs the optional ``matplotlib`` extra.
        """
        if backend == "qt":
            if not self.to_image(**kwargs).save(str(path)):  # type: ignore[arg-type]
                raise OSError(f"could not write the export to {path!r}")
            return
        if backend == "matplotlib":
            from .mpl import save_via_matplotlib

            save_via_matplotlib(self, str(path), **kwargs)  # type: ignore[arg-type]
            return
        raise ValueError(
            f'backend must be "qt" or "matplotlib" for QMLMathPlot3D, got {backend!r}'
        )

    # -------------------------------------------------------------- theme
    @Property(str, notify=themeChanged)
    def theme(self) -> str:
        return self._theme

    @theme.setter
    def theme(self, name: str) -> None:
        self.set_theme(name)

    @Property("QVariant", constant=True)
    def available_themes(self) -> list[str]:
        return themes.names()

    @Slot(str)
    def set_theme(self, name: str) -> None:
        resolved = themes.resolve(name)  # raises KeyError before changing state
        style = themes.defaults()
        style.update(resolved)
        changed = name != self._theme
        self._theme = name
        self._style = style
        if changed:
            self.themeChanged.emit()
        self.styleChanged.emit()
        for obj in self._objects:
            if obj._auto_color:
                obj._set_auto_color(self.object_color)

    def _get_object_color(self) -> QColor:
        cycle = self.color_cycle
        return _color(cycle[0] if cycle else "#1f77b4")

    object_color: QColor = Property(QColor, _get_object_color, notify=styleChanged)

    @Property(QColor, notify=styleChanged)
    def wire_color(self) -> QColor:
        return self.text_color

    @property
    def _style_value(self):  # pragma: no cover - convenience for subclasses/tests
        return self._style.get

    # ------------------------------------------------------------ styling
    background: QColor = _style(QColor, "background", styleChanged, QColor("white"))
    grid: bool = _style(bool, "grid", styleChanged, True)
    grid_color: QColor = _style(QColor, "grid_color", styleChanged, QColor("#b0b0b0"))
    grid_width: float = _style(float, "grid_width", styleChanged, 1.07)
    grid_alpha: float = _style(float, "grid_alpha", styleChanged, 1.0)
    grid_style: str = _style(str, "grid_style", styleChanged, "-")
    axis_color: QColor = _style(QColor, "axis_color", styleChanged, QColor("black"))
    axis_width: float = _style(float, "axis_width", styleChanged, 1.07)
    tick_color: QColor = _style(QColor, "tick_color", styleChanged, QColor("black"))
    tick_width: float = _style(float, "tick_width", styleChanged, 1.07)
    tick_length: float = _style(float, "tick_length", styleChanged, 4.67)
    text_color: QColor = _style(QColor, "text_color", styleChanged, QColor("black"))
    font_size: float = _style(float, "font_size", styleChanged, 13.33)
    tick_font_size: float = _style(float, "tick_font_size", styleChanged, 13.33)
    font_family: str = _style(str, "font_family", styleChanged, "sans-serif")
    font_weight: int = _style(int, "font_weight", styleChanged, 400)
    label_weight: int = _style(int, "label_weight", styleChanged, 400)
    line_width: float = _style(float, "line_width", styleChanged, 2.0)

    def _get_color_cycle(self) -> list[str]:
        value = self._style.get("color_cycle")
        return list(value) if isinstance(value, (list, tuple)) else []

    def _set_color_cycle(self, value: object) -> None:
        cycle = [str(v) for v in value]  # type: ignore[union-attr]
        if cycle == self._get_color_cycle():
            return
        self._style["color_cycle"] = cycle
        self.styleChanged.emit()
        for obj in self._objects:
            if obj._auto_color:
                obj._set_auto_color(self.object_color)

    color_cycle: list[str] = Property(
        "QVariant", _get_color_cycle, _set_color_cycle, notify=styleChanged
    )
