"""QtQuick3D adapter for geometry produced by :mod:`qmlmathplot3d.surface`.

Only this module imports Qt; the tessellation and math code stays Qt-free.
"""
from __future__ import annotations

from PySide6.QtCore import QByteArray
from PySide6.QtGui import QVector3D
from PySide6.QtQuick3D import QQuick3DGeometry

from .surface import SurfaceMesh

__all__ = ["SurfaceGeometry"]


class SurfaceGeometry(QQuick3DGeometry):
    """A ``QQuick3DGeometry`` backed by a :class:`SurfaceMesh`.

    Dynamic updates need :meth:`QQuick3DGeometry.update`; setting vertex data alone is not
    enough in PySide6 6.12 (verified in the OpenGL/D3D11 PoC).
    """

    def __init__(self, mesh: SurfaceMesh | None = None, parent=None, *,
                 two_sided: bool = False, primitive: str = "triangles") -> None:
        super().__init__(parent)
        self._configured = False
        self._mesh: SurfaceMesh | None = None
        if primitive not in ("triangles", "lines"):
            raise ValueError("primitive must be 'triangles' or 'lines'")
        self._primitive = primitive
        self._two_sided = bool(two_sided) and primitive == "triangles"
        if mesh is not None:
            self.set_mesh(mesh)

    @property
    def mesh(self) -> SurfaceMesh | None:
        return self._mesh

    def set_two_sided(self, two_sided: bool) -> None:
        """Choose front-only or duplicated back-face geometry for subsequent uploads."""
        two_sided = bool(two_sided) and self._primitive == "triangles"
        if two_sided != self._two_sided:
            self._two_sided = two_sided

    def _configure(self) -> None:
        if self._configured:
            return
        self.setStride(24)
        self.setPrimitiveType(
            QQuick3DGeometry.PrimitiveType.Triangles
            if self._primitive == "triangles"
            else QQuick3DGeometry.PrimitiveType.Lines
        )
        attr = QQuick3DGeometry.Attribute
        comp = attr.ComponentType
        self.addAttribute(attr.Semantic.PositionSemantic, 0, comp.F32Type)
        self.addAttribute(attr.Semantic.NormalSemantic, 12, comp.F32Type)
        self.addAttribute(attr.Semantic.IndexSemantic, 0, comp.U32Type)
        self._configured = True

    def set_mesh(self, mesh: SurfaceMesh) -> None:
        two_sided = self._two_sided and self._primitive == "triangles"
        verts, indices, smin, smax = mesh.qtquick3d_bytes(two_sided=two_sided)
        self._configure()
        self._mesh = mesh
        self.setVertexData(QByteArray(verts))
        self.setIndexData(QByteArray(indices))
        self.setBounds(QVector3D(*smin), QVector3D(*smax))
        self.update()
