"""QtQuick3D adapter for geometry produced by :mod:`qmlmathplot3d.surface`.

Only this module imports Qt; the tessellation and math code stays Qt-free.
"""
from __future__ import annotations

from PySide6.QtCore import QByteArray
from PySide6.QtGui import QVector3D
from PySide6.QtQuick3D import QQuick3DGeometry

from .surface import LineMesh, SurfaceMesh

__all__ = ["SurfaceGeometry"]


class SurfaceGeometry(QQuick3DGeometry):
    """A ``QQuick3DGeometry`` backed by a :class:`SurfaceMesh` or :class:`LineMesh`.

    The primitive type is inferred from the mesh type. Dynamic updates need
    :meth:`QQuick3DGeometry.update`; setting vertex data alone is not enough in PySide6 6.12.
    """

    def __init__(self, mesh: SurfaceMesh | LineMesh | None = None, parent=None, *,
                 two_sided: bool = False) -> None:
        super().__init__(parent)
        self._configured = False
        self._mesh: SurfaceMesh | LineMesh | None = None
        self._primitive = "triangles"
        self._two_sided = bool(two_sided)
        self._uploaded_two_sided: bool | None = None
        if mesh is not None:
            self.set_mesh(mesh)

    @property
    def mesh(self) -> SurfaceMesh | LineMesh | None:
        return self._mesh

    @property
    def primitive(self) -> str:
        """``"triangles"`` or ``"lines"``, inferred from the uploaded mesh type."""
        return self._primitive

    def set_two_sided(self, two_sided: bool) -> None:
        """Choose front-only or duplicated back-face triangle geometry (re-uploads now)."""
        two_sided = bool(two_sided)
        if two_sided == self._two_sided:
            return
        self._two_sided = two_sided
        if isinstance(self._mesh, SurfaceMesh):
            self._upload(self._mesh)

    def _configure(self) -> None:
        if self._configured:
            return
        self.setStride(24)
        attr = QQuick3DGeometry.Attribute
        comp = attr.ComponentType
        self.addAttribute(attr.Semantic.PositionSemantic, 0, comp.F32Type)
        self.addAttribute(attr.Semantic.NormalSemantic, 12, comp.F32Type)
        self.addAttribute(attr.Semantic.IndexSemantic, 0, comp.U32Type)
        self._configured = True

    def set_mesh(
        self, mesh: SurfaceMesh | LineMesh, *, two_sided: bool | None = None
    ) -> None:
        if not isinstance(mesh, (SurfaceMesh, LineMesh)):
            raise TypeError("mesh must be a SurfaceMesh or LineMesh")
        if two_sided is not None:
            self._two_sided = bool(two_sided)
        self._upload(mesh)

    def _upload(self, mesh: SurfaceMesh | LineMesh) -> None:
        primitive = "lines" if isinstance(mesh, LineMesh) else "triangles"
        two_sided = self._two_sided if primitive == "triangles" else False
        if (
            mesh is self._mesh
            and primitive == self._primitive
            and two_sided == self._uploaded_two_sided
        ):
            return
        if isinstance(mesh, SurfaceMesh):
            verts, indices, smin, smax = mesh.qtquick3d_bytes(two_sided=two_sided)
        else:
            verts, indices, smin, smax = mesh.qtquick3d_bytes()
        self._configure()
        self._primitive = primitive
        self.setPrimitiveType(
            QQuick3DGeometry.PrimitiveType.Triangles
            if primitive == "triangles"
            else QQuick3DGeometry.PrimitiveType.Lines
        )
        self._mesh = mesh
        self._uploaded_two_sided = two_sided
        self.setVertexData(QByteArray(verts))
        self.setIndexData(QByteArray(indices))
        self.setBounds(QVector3D(*smin), QVector3D(*smax))
        self.update()
