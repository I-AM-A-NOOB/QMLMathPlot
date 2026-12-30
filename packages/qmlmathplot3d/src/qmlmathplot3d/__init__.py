"""QMLMathPlot3D — 3D mathematical plotting for Qt Quick.

Importing this package must not import Qt; :class:`SurfaceGeometry` resolves lazily through
the module-level ``__getattr__``.
"""
from __future__ import annotations

__version__ = "0.1.0"

from . import themes
from .axes import (
    axes_labels,
    axes_meshes,
    axis_ticks_meshes,
    bar_mesh,
    camera_axis_layout,
    grid_mesh,
    nice_range,
)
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
from .surface import (
    AdaptiveSurfaceBuilder,
    SurfaceMesh,
    adaptive_surface,
    implicit_wireframe_mesh,
    regular_surface,
    uniform_wireframe_mesh,
    wireframe_mesh,
)

__all__ = ["__version__", "themes", "CurveView3D", "SurfaceMesh", "AdaptiveSurfaceBuilder", "adaptive_surface",
           "clip_mesh",
    "ParametricSurfaceBuilder", "adaptive_parametric_surface", "regular_parametric_surface",
    "regular_surface", "wireframe_mesh", "uniform_wireframe_mesh",
    "implicit_wireframe_mesh",
    "implicit_resolution", "implicit_surface",
           "CURVE_LONGITUDE_MAX", "CURVE_TUBE_SIDES",
           "calc_arc_longitudes", "circle_operations", "ellipse_operations",
           "hyperbola_operations", "parabola_operations",
           "clip_operations", "plot_curve3d", "tube_mesh",
           "calc_sphere_longitudes", "sphere_mesh", "ellipsoid_mesh",
           "hyperboloid_mesh", "cone_mesh", "paraboloid_mesh", "cylinder_mesh",
           "parabolic_cylinder_mesh", "plane_mesh", "planes_mesh",
           "symmetric_eigen_3x3", "transform_mesh",
           "axes_labels", "axes_meshes", "axis_ticks_meshes",
           "bar_mesh",
           "grid_mesh", "nice_range", "camera_axis_layout", "SurfaceGeometry"]


def __getattr__(name: str):
    if name == "SurfaceGeometry":
        from .qtquick3d import SurfaceGeometry
        return SurfaceGeometry
    raise AttributeError(name)
