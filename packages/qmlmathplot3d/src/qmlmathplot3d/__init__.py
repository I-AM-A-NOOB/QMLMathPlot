"""QMLMathPlot3D — 3D mathematical plotting for Qt Quick.

Importing this package must not import Qt; :class:`SurfaceGeometry` resolves lazily through
the module-level ``__getattr__``.
"""
from __future__ import annotations

__version__ = "0.1.0"

from .implicit import implicit_surface
from .surface import SurfaceMesh, adaptive_surface

__all__ = ["__version__", "SurfaceMesh", "adaptive_surface", "implicit_surface", "SurfaceGeometry"]


def __getattr__(name: str):
    if name == "SurfaceGeometry":
        from .qtquick3d import SurfaceGeometry
        return SurfaceGeometry
    raise AttributeError(name)
