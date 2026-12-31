"""QtQuick3D view-model/adapter for :class:`~qmlmathplot3d.scene.Plot3D`.

This is the only layer that turns model meshes and camera/style state into
``QQuick3DGeometry`` objects.  It contains no expression parsing, no geometry maths and no
QML scene nodes; the QML ``Plot3DView`` binds to the geometries, labels and model
properties exposed here.
"""
from __future__ import annotations

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QModelIndex,
    QObject,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor

from .axes import axes_labels, axes_meshes, axis_ticks_meshes, grid_mesh
from .qtquick3d import SurfaceGeometry
from .scene import Plot3D, SceneObject
from .surface import LineMesh, SurfaceMesh

__all__ = ["SceneRenderer"]


_EMPTY_TRIANGLES = SurfaceMesh((), (), (), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
_EMPTY_LINES = LineMesh((), (), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))


def _rgb(value: QColor) -> str:
    return value.name(QColor.NameFormat.HexRgb)


class RenderObjectListModel(QAbstractListModel):
    """QML model joining each :class:`SceneObject` to its QtQuick3D geometries."""

    _SCENE_ROLE = Qt.ItemDataRole.UserRole + 1
    _GEOMETRY_ROLE = Qt.ItemDataRole.UserRole + 2
    _WIRE_ROLE = Qt.ItemDataRole.UserRole + 3

    def __init__(self, renderer: "SceneRenderer", parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._renderer = renderer
        self._objects: list[SceneObject] = []

    def set_objects(self, objects: list[SceneObject]) -> None:
        if objects == self._objects:
            return
        self.beginResetModel()
        self._objects = list(objects)
        self.endResetModel()

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._objects)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid() or index.row() >= len(self._objects):
            return None
        obj = self._objects[index.row()]
        if role == self._SCENE_ROLE:
            return obj
        if role == self._GEOMETRY_ROLE:
            return self._renderer._ensure_object(obj)[0]
        if role == self._WIRE_ROLE:
            return self._renderer._ensure_object(obj)[1]
        return None

    def roleNames(self) -> dict[int, bytes]:  # noqa: N802
        return {
            self._SCENE_ROLE: b"sceneObject",
            self._GEOMETRY_ROLE: b"geometry",
            self._WIRE_ROLE: b"wireGeometry",
        }


class SceneRenderer(QObject):
    """Adapts a :class:`Plot3D` to QtQuick3D geometries and projected axis labels."""

    plotChanged = Signal()
    labelsChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._plot: Plot3D | None = None
        self._object_geometries: dict[int, tuple[SceneObject, SurfaceGeometry]] = {}
        self._wire_geometries: dict[int, tuple[SceneObject, SurfaceGeometry]] = {}
        self._labels: list[dict[str, object]] = []
        self._axes_key: tuple[object, ...] | None = None
        self._grid = SurfaceGeometry(_EMPTY_TRIANGLES)
        self._axes = {name: SurfaceGeometry(_EMPTY_TRIANGLES) for name in ("x", "y", "z")}
        self._ticks = {name: SurfaceGeometry(_EMPTY_TRIANGLES) for name in ("x", "y", "z")}
        self._object_connections: dict[int, list[tuple[object, object]]] = {}
        self._render_objects = RenderObjectListModel(self, self)

    # --------------------------------------------------------------- model
    def _get_plot(self) -> Plot3D | None:
        return self._plot

    def _set_plot(self, plot: Plot3D | None) -> None:
        if plot is not None and not isinstance(plot, Plot3D):
            return
        if plot is self._plot:
            return
        self._disconnect_plot()
        self._plot = plot
        if plot is not None:
            plot.camera.projectionChanged.connect(self._update_axes)
            plot.styleChanged.connect(self._update_axes)
            plot.objects.objectsChanged.connect(self._sync_objects)
            self._sync_objects()
            self._update_axes()
        else:
            self._sync_objects()
            self._set_axes_empty()
        self.plotChanged.emit()

    plot: Plot3D | None = Property(
        "QVariant", _get_plot, _set_plot, notify=plotChanged
    )

    def _disconnect_plot(self) -> None:
        old = self._plot
        if old is not None:
            for signal, slot in (
                (old.camera.projectionChanged, self._update_axes),
                (old.styleChanged, self._update_axes),
                (old.objects.objectsChanged, self._sync_objects),
            ):
                try:
                    signal.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass
        for key in list(self._object_connections):
            self._disconnect_object(key)

    # ----------------------------------------------------------- objects
    def _ensure_object(self, obj: SceneObject) -> tuple[SurfaceGeometry, SurfaceGeometry]:
        key = id(obj)
        entry = self._object_geometries.get(key)
        if entry is None or entry[0] is not obj:
            geometry = SurfaceGeometry(
                obj.mesh if obj.mesh is not None else _EMPTY_TRIANGLES,
                two_sided=obj.twoSided,
            )
            wire = SurfaceGeometry(
                obj.wire_mesh if obj.wire_mesh is not None else _EMPTY_LINES,
            )
            self._object_geometries[key] = (obj, geometry)
            self._wire_geometries[key] = (obj, wire)
            self._connect_object(key, obj)
        else:
            geometry = entry[1]
            wire = self._wire_geometries[key][1]
        return geometry, wire

    def _connect_object(self, key: int, obj: SceneObject) -> None:
        if key in self._object_connections:
            return
        connections = []
        for signal, handler in (
            (obj.meshChanged, self._update_object_mesh),
            (obj.wireMeshChanged, self._update_object_wire),
            (obj.twoSidedChanged, self._update_object_two_sided),
        ):
            slot = lambda obj=obj, handler=handler: handler(obj)
            signal.connect(slot)
            connections.append((signal, slot))
        self._object_connections[key] = connections

    def _disconnect_object(self, key: int) -> None:
        for signal, slot in self._object_connections.pop(key, []):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass

    def _sync_objects(self) -> None:
        current = {id(obj): obj for obj in self._plot.objects} if self._plot is not None else {}
        for key in list(self._object_geometries):
            if key not in current:
                _obj, geometry = self._object_geometries.pop(key)
                _wire_obj, wire = self._wire_geometries.pop(key)
                self._disconnect_object(key)
                geometry.deleteLater()
                wire.deleteLater()
        for obj in current.values():
            self._ensure_object(obj)
        self._render_objects.set_objects(list(self._plot.objects) if self._plot is not None else [])

    def _update_object_mesh(self, obj: SceneObject) -> None:
        entry = self._object_geometries.get(id(obj))
        if entry is not None and entry[0] is obj:
            entry[1].set_mesh(
                obj.mesh if obj.mesh is not None else _EMPTY_TRIANGLES,
                two_sided=obj.twoSided,
            )

    def _update_object_wire(self, obj: SceneObject) -> None:
        entry = self._wire_geometries.get(id(obj))
        if entry is not None and entry[0] is obj:
            entry[1].set_mesh(obj.wire_mesh if obj.wire_mesh is not None else _EMPTY_LINES)

    def _update_object_two_sided(self, obj: SceneObject) -> None:
        entry = self._object_geometries.get(id(obj))
        if entry is not None and entry[0] is obj:
            entry[1].set_two_sided(obj.twoSided)

    @Property(QObject, constant=True)
    def renderObjects(self) -> RenderObjectListModel:
        """Repeater model: ``sceneObject``, ``geometry`` and ``wireGeometry`` roles."""
        return self._render_objects

    def geometry_for(self, obj: SceneObject) -> SurfaceGeometry:
        """Geometry for one scene object (Python-side accessor)."""
        return self._ensure_object(obj)[0]

    def wire_geometry_for(self, obj: SceneObject) -> SurfaceGeometry:
        """Line geometry for one scene object (empty when it has no wireframe)."""
        return self._ensure_object(obj)[1]

    # -------------------------------------------------------------- axes
    @Property(QObject, constant=True)
    def gridGeometry(self) -> SurfaceGeometry:
        return self._grid

    @Property(QObject, constant=True)
    def axisXGeometry(self) -> SurfaceGeometry:
        return self._axes["x"]

    @Property(QObject, constant=True)
    def axisYGeometry(self) -> SurfaceGeometry:
        return self._axes["y"]

    @Property(QObject, constant=True)
    def axisZGeometry(self) -> SurfaceGeometry:
        return self._axes["z"]

    @Property(QObject, constant=True)
    def tickXGeometry(self) -> SurfaceGeometry:
        return self._ticks["x"]

    @Property(QObject, constant=True)
    def tickYGeometry(self) -> SurfaceGeometry:
        return self._ticks["y"]

    @Property(QObject, constant=True)
    def tickZGeometry(self) -> SurfaceGeometry:
        return self._ticks["z"]

    @Property("QVariant", notify=labelsChanged)
    def labels(self) -> list[dict[str, object]]:
        return self._labels

    def _set_axes_empty(self) -> None:
        self._grid.set_mesh(_EMPTY_TRIANGLES)
        for geometry in self._axes.values():
            geometry.set_mesh(_EMPTY_TRIANGLES)
        for geometry in self._ticks.values():
            geometry.set_mesh(_EMPTY_TRIANGLES)
        if self._labels:
            self._labels = []
            self.labelsChanged.emit()
        self._axes_key = None

    def _update_axes(self) -> None:
        plot = self._plot
        if plot is None:
            self._set_axes_empty()
            return
        camera = plot.camera
        extents_v = camera.axis_extents
        extents = (extents_v.x(), extents_v.y(), extents_v.z())
        step = camera.axis_step
        target = camera.target
        center = (target.x(), target.y(), target.z())
        wpp = camera.world_per_pixel
        axis_radius = wpp * max(0.55, plot.axis_width * 0.5)
        tick_radius = wpp * max(0.45, plot.tick_width * 0.5)
        tick_length = wpp * max(2.0, plot.tick_length)
        grid_radius = wpp * max(0.35, plot.grid_width * 0.5)
        grid_visible = bool(plot.grid) and abs(center[2]) <= extents[2]
        grid_style = plot.grid_style
        text_color = _rgb(plot.text_color)
        tick_color = _rgb(plot.tick_color)
        key = (
            extents, step, center, axis_radius, tick_radius, tick_length,
            grid_radius, grid_visible, grid_style, text_color, tick_color,
        )
        if key == self._axes_key:
            return
        self._axes_key = key
        if grid_visible:
            self._grid.set_mesh(
                grid_mesh(extents, step=step, radius=grid_radius, center=center,
                          line_style=grid_style)
            )
        else:
            self._grid.set_mesh(_EMPTY_TRIANGLES)
        axes = axes_meshes(extents, axis_radius=axis_radius, center=center)
        ticks = axis_ticks_meshes(extents, step=step, tick_radius=tick_radius,
                                  tick_length=tick_length, center=center)
        for name in ("x", "y", "z"):
            self._axes[name].set_mesh(axes[name])
            self._ticks[name].set_mesh(ticks[name])
        labels = axes_labels(
            extents, step=step, center=center,
            text_color=text_color, tick_color=tick_color,
        )
        if labels != self._labels:
            self._labels = labels
            self.labelsChanged.emit()
