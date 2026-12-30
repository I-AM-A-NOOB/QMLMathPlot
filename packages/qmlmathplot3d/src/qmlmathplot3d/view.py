"""QML view layer: registered types and component lookup (like qmlmathplot.view)."""

from __future__ import annotations

from importlib.resources import files

from PySide6.QtCore import QUrl

from .camera import Camera3D
from .renderer import SceneRenderer
from .scene import Plot3D, SceneObject

__all__ = [
    "QML_URI", "QML_MAJOR", "QML_MINOR",
    "qml_component_path", "register_qml_types",
]

QML_URI = "QmlMathPlot3D"
QML_MAJOR = 1
QML_MINOR = 0

_registered = False


def register_qml_types() -> None:
    """Register model/view-model types and the reusable ``Plot3DView`` component."""
    global _registered
    if _registered:
        return
    from PySide6.QtQml import qmlRegisterType

    for qml_name, qml_type in (
        ("Plot3D", Plot3D),
        ("Camera3D", Camera3D),
        ("SceneObject", SceneObject),
        ("SceneRenderer", SceneRenderer),
    ):
        qmlRegisterType(qml_type, QML_URI, QML_MAJOR, QML_MINOR, qml_name)  # type: ignore[arg-type]
    qmlRegisterType(
        QUrl.fromLocalFile(qml_component_path()), QML_URI, QML_MAJOR, QML_MINOR, "Plot3DView"
    )
    _registered = True


def qml_component_path() -> str:
    """File path of the reusable ``Plot3DView`` QML component."""
    return str(files("qmlmathplot3d").joinpath("qml/Plot3DView.qml"))
