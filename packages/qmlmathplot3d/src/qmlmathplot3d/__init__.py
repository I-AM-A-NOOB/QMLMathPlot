"""QMLMathPlot3D — 3-D mathematical plotting for Qt Quick.

Layers are independent by construction:

* geometry maths (``surface``, ``parametric``, ``implicit``, ``quadrics``, ``curves``,
  ``axes``, ``meshclip``) is Qt-free;
* the MVVM model (``camera``, ``scene``) uses QtCore/QtGui only;
* ``renderer``/``qtquick3d`` adapt models to QtQuick3D geometry;
* ``Plot3DView.qml`` and ``widget`` are the Qt Quick / QtWidgets view layers;
* expression text parsing belongs to the host (see the explorer example).

Importing this package stays lazy, so ``import qmlmathplot3d`` does not import Qt.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

__version__ = "0.2.0"

if TYPE_CHECKING:
    from . import themes
    from .app import show_plot, show_surface
    from .axes import (
        axes_labels,
        axes_meshes,
        axis_ticks_meshes,
        bar_mesh,
        camera_axis_layout,
        grid_mesh,
        nice_range,
    )
    from .camera import Camera3D
    from .curves import (
        CURVE_LONGITUDE_MAX,
        CURVE_TUBE_SIDES,
        CurveView3D,
        calc_arc_longitudes,
        circle_operations,
        clip_operations,
        ellipse_operations,
        hyperbola_operations,
        parabola_operations,
        plot_curve3d,
        tube_mesh,
    )
    from .implicit import implicit_resolution, implicit_surface
    from .meshclip import clip_mesh
    from .parametric import (
        ParametricSurfaceBuilder,
        adaptive_parametric_surface,
        regular_parametric_surface,
    )
    from .qtquick3d import SurfaceGeometry
    from .quadrics import (
        calc_sphere_longitudes,
        cone_mesh,
        cylinder_mesh,
        ellipsoid_mesh,
        hyperboloid_mesh,
        parabolic_cylinder_mesh,
        paraboloid_mesh,
        plane_mesh,
        planes_mesh,
        sphere_mesh,
        symmetric_eigen_3x3,
        transform_mesh,
    )
    from .renderer import SceneRenderer
    from .scene import Plot3D, SceneObject, SceneObjectListModel
    from .surface import (
        AdaptiveSurfaceBuilder,
        LineMesh,
        SurfaceMesh,
        adaptive_surface,
        implicit_wireframe_mesh,
        regular_surface,
        uniform_wireframe_mesh,
        wireframe_mesh,
    )
    from .view import (
        QML_MAJOR,
        QML_MINOR,
        QML_URI,
        qml_component_path,
        register_qml_types,
    )
    from .widget import MathPlot3DWidget

__all__ = [
    "__version__",
    "show_plot",
    "show_surface",
    "themes",
    # geometry: meshes and surfaces
    "CurveView3D",
    "SurfaceMesh",
    "LineMesh",
    "AdaptiveSurfaceBuilder",
    "adaptive_surface",
    "regular_surface",
    "wireframe_mesh",
    "uniform_wireframe_mesh",
    "implicit_wireframe_mesh",
    "ParametricSurfaceBuilder",
    "adaptive_parametric_surface",
    "regular_parametric_surface",
    "clip_mesh",
    # geometry: implicit, curves, quadrics
    "implicit_resolution",
    "implicit_surface",
    "CURVE_LONGITUDE_MAX",
    "CURVE_TUBE_SIDES",
    "calc_arc_longitudes",
    "circle_operations",
    "ellipse_operations",
    "hyperbola_operations",
    "parabola_operations",
    "clip_operations",
    "plot_curve3d",
    "tube_mesh",
    "calc_sphere_longitudes",
    "sphere_mesh",
    "ellipsoid_mesh",
    "hyperboloid_mesh",
    "cone_mesh",
    "paraboloid_mesh",
    "cylinder_mesh",
    "parabolic_cylinder_mesh",
    "plane_mesh",
    "planes_mesh",
    "symmetric_eigen_3x3",
    "transform_mesh",
    "axes_labels",
    "axes_meshes",
    "axis_ticks_meshes",
    "bar_mesh",
    "grid_mesh",
    "nice_range",
    "camera_axis_layout",
    # model / view-model / view
    "Camera3D",
    "Plot3D",
    "SceneObject",
    "SceneObjectListModel",
    "SceneRenderer",
    "SurfaceGeometry",
    "MathPlot3DWidget",
    "QML_URI",
    "QML_MAJOR",
    "QML_MINOR",
    "qml_component_path",
    "register_qml_types",
]

_LAZY: dict[str, tuple[str, str | None]] = {
    "show_plot": (".app", "show_plot"),
    "show_surface": (".app", "show_surface"),
    "themes": (".themes", None),
    "Camera3D": (".camera", "Camera3D"),
    "Plot3D": (".scene", "Plot3D"),
    "SceneObject": (".scene", "SceneObject"),
    "SceneObjectListModel": (".scene", "SceneObjectListModel"),
    "CurveView3D": (".curves", "CurveView3D"),
    "SurfaceMesh": (".surface", "SurfaceMesh"),
    "LineMesh": (".surface", "LineMesh"),
    "AdaptiveSurfaceBuilder": (".surface", "AdaptiveSurfaceBuilder"),
    "adaptive_surface": (".surface", "adaptive_surface"),
    "regular_surface": (".surface", "regular_surface"),
    "wireframe_mesh": (".surface", "wireframe_mesh"),
    "uniform_wireframe_mesh": (".surface", "uniform_wireframe_mesh"),
    "implicit_wireframe_mesh": (".surface", "implicit_wireframe_mesh"),
    "ParametricSurfaceBuilder": (".parametric", "ParametricSurfaceBuilder"),
    "adaptive_parametric_surface": (".parametric", "adaptive_parametric_surface"),
    "regular_parametric_surface": (".parametric", "regular_parametric_surface"),
    "clip_mesh": (".meshclip", "clip_mesh"),
    "implicit_resolution": (".implicit", "implicit_resolution"),
    "implicit_surface": (".implicit", "implicit_surface"),
    "CURVE_LONGITUDE_MAX": (".curves", "CURVE_LONGITUDE_MAX"),
    "CURVE_TUBE_SIDES": (".curves", "CURVE_TUBE_SIDES"),
    "calc_arc_longitudes": (".curves", "calc_arc_longitudes"),
    "circle_operations": (".curves", "circle_operations"),
    "ellipse_operations": (".curves", "ellipse_operations"),
    "hyperbola_operations": (".curves", "hyperbola_operations"),
    "parabola_operations": (".curves", "parabola_operations"),
    "clip_operations": (".curves", "clip_operations"),
    "plot_curve3d": (".curves", "plot_curve3d"),
    "tube_mesh": (".curves", "tube_mesh"),
    "calc_sphere_longitudes": (".quadrics", "calc_sphere_longitudes"),
    "sphere_mesh": (".quadrics", "sphere_mesh"),
    "ellipsoid_mesh": (".quadrics", "ellipsoid_mesh"),
    "hyperboloid_mesh": (".quadrics", "hyperboloid_mesh"),
    "cone_mesh": (".quadrics", "cone_mesh"),
    "paraboloid_mesh": (".quadrics", "paraboloid_mesh"),
    "cylinder_mesh": (".quadrics", "cylinder_mesh"),
    "parabolic_cylinder_mesh": (".quadrics", "parabolic_cylinder_mesh"),
    "plane_mesh": (".quadrics", "plane_mesh"),
    "planes_mesh": (".quadrics", "planes_mesh"),
    "symmetric_eigen_3x3": (".quadrics", "symmetric_eigen_3x3"),
    "transform_mesh": (".quadrics", "transform_mesh"),
    "axes_labels": (".axes", "axes_labels"),
    "axes_meshes": (".axes", "axes_meshes"),
    "axis_ticks_meshes": (".axes", "axis_ticks_meshes"),
    "bar_mesh": (".axes", "bar_mesh"),
    "grid_mesh": (".axes", "grid_mesh"),
    "nice_range": (".axes", "nice_range"),
    "camera_axis_layout": (".axes", "camera_axis_layout"),
    "SceneRenderer": (".renderer", "SceneRenderer"),
    "SurfaceGeometry": (".qtquick3d", "SurfaceGeometry"),
    "MathPlot3DWidget": (".widget", "MathPlot3DWidget"),
    "QML_URI": (".view", "QML_URI"),
    "QML_MAJOR": (".view", "QML_MAJOR"),
    "QML_MINOR": (".view", "QML_MINOR"),
    "qml_component_path": (".view", "qml_component_path"),
    "register_qml_types": (".view", "register_qml_types"),
}


def __getattr__(name: str) -> object:
    """Resolve public names lazily so importing the package does not load Qt."""
    target = _LAZY.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    from importlib import import_module

    module = import_module(target[0], __name__)
    value = module if target[1] is None else getattr(module, target[1])
    globals()[name] = value
    return value
