"""QtQuick3D custom-geometry PoC for QMLMathPlot3D.

Run:
    uv run python packages/qmlmathplot3d/examples/poc_qtquick3d.py --grid 64
    uv run python packages/qmlmathplot3d/examples/poc_qtquick3d.py --grid 128 --gpu

The CPU path builds a z = sin(x)cos(y) mesh and uploads it through QQuick3DGeometry.
The GPU path uploads a flat grid and lets a CustomMaterial vertex shader compute the
height; it is a fixed-grid displacement PoC, not adaptive tessellation or marching cubes.
"""
from __future__ import annotations

import argparse
import math
import struct
import sys
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QByteArray, QEventLoop, QTimer, QUrl
from PySide6.QtGui import QGuiApplication, QVector3D
from PySide6.QtQuick import QQuickView
from PySide6.QtQuick3D import QQuick3DGeometry

GRID_MIN, GRID_MAX = -3.0, 3.0


def build_surface(n: int) -> tuple[bytes, bytes]:
    """Math (x, y, z) -> QtQuick3D (x, z, -y); y-up scene, z-up math."""
    verts = bytearray(24 * (n + 1) * (n + 1))
    offset = 0
    for j in range(n + 1):
        y = GRID_MIN + (GRID_MAX - GRID_MIN) * j / n
        for i in range(n + 1):
            x = GRID_MIN + (GRID_MAX - GRID_MIN) * i / n
            z = math.sin(x) * math.cos(y)
            fx = math.cos(x) * math.cos(y)
            fy = -math.sin(x) * math.sin(y)
            nx, ny, nz = -fx, -fy, 1.0
            length = math.sqrt(nx * nx + ny * ny + nz * nz)
            struct.pack_into(
                "<6f", verts, offset,
                x, z, -y, nx / length, nz / length, -ny / length,
            )
            offset += 24
    indices = []
    for j in range(n):
        for i in range(n):
            a = j * (n + 1) + i
            b = a + 1
            c = a + (n + 1)
            d = c + 1
            indices += [a, b, c, b, d, c]
    fmt = "<" + ("I" if (n + 1) * (n + 1) > 65535 else "H") * len(indices)
    return bytes(verts), struct.pack(fmt, *indices)


def build_flat_grid(n: int) -> tuple[bytes, bytes]:
    """A fixed grid in the XZ plane with UV0; the vertex shader supplies Y."""
    verts = bytearray(32 * (n + 1) * (n + 1))
    offset = 0
    for j in range(n + 1):
        v = j / n
        y = GRID_MIN + (GRID_MAX - GRID_MIN) * v
        for i in range(n + 1):
            u = i / n
            x = GRID_MIN + (GRID_MAX - GRID_MIN) * u
            struct.pack_into("<8f", verts, offset, x, 0.0, -y, 0.0, 1.0, 0.0, u, v)
            offset += 32
    indices = []
    for j in range(n):
        for i in range(n):
            a = j * (n + 1) + i
            b = a + 1
            c = a + (n + 1)
            d = c + 1
            indices += [a, b, c, b, d, c]
    fmt = "<" + ("I" if (n + 1) * (n + 1) > 65535 else "H") * len(indices)
    return bytes(verts), struct.pack(fmt, *indices)


def make_geometry(verts: bytes, indices: bytes, n: int, gpu: bool) -> QQuick3DGeometry:
    geom = QQuick3DGeometry()
    geom.setStride(32 if gpu else 24)
    geom.setPrimitiveType(QQuick3DGeometry.PrimitiveType.Triangles)
    geom.addAttribute(
        QQuick3DGeometry.Attribute.Semantic.PositionSemantic, 0,
        QQuick3DGeometry.Attribute.ComponentType.F32Type,
    )
    geom.addAttribute(
        QQuick3DGeometry.Attribute.Semantic.NormalSemantic, 12,
        QQuick3DGeometry.Attribute.ComponentType.F32Type,
    )
    if gpu:
        geom.addAttribute(
            QQuick3DGeometry.Attribute.Semantic.TexCoordSemantic, 24,
            QQuick3DGeometry.Attribute.ComponentType.F32Type,
        )
    index_type = (
        QQuick3DGeometry.Attribute.ComponentType.U32Type
        if (n + 1) * (n + 1) > 65535
        else QQuick3DGeometry.Attribute.ComponentType.U16Type
    )
    geom.addAttribute(
        QQuick3DGeometry.Attribute.Semantic.IndexSemantic, 0, index_type,
    )
    geom.setVertexData(QByteArray(verts))
    geom.setIndexData(QByteArray(indices))
    geom.setBounds(QVector3D(GRID_MIN, -1.0, GRID_MIN), QVector3D(GRID_MAX, 1.0, GRID_MAX))
    return geom


def make_qml(gpu: bool) -> bytes:
    material = (
        "CustomMaterial { cullMode: Material.NoCulling; "
        "vertexShader: 'poc_surface.vert'; fragmentShader: 'poc_surface.frag' }"
        if gpu
        else 'PrincipledMaterial { baseColor: "#48a9c5"; roughness: 0.6 }'
    )
    return f"""import QtQuick
import QtQuick3D
Item {{
    width: 640; height: 480
    View3D {{
        anchors.fill: parent
        environment: SceneEnvironment {{
            clearColor: "#20242a"
            backgroundMode: SceneEnvironment.Color
            antialiasingMode: SceneEnvironment.MSAA
            antialiasingQuality: SceneEnvironment.High
        }}
        PerspectiveCamera {{
            position: Qt.vector3d(0, 3, 7)
            eulerRotation.x: -20
            clipNear: 0.1
            clipFar: 100
            fieldOfView: 45
        }}
        DirectionalLight {{ eulerRotation.x: -35; eulerRotation.y: 45 }}
        Model {{
            geometry: backendGeometry
            materials: {material}
        }}
    }}
}}
""".encode()


VERT = """void MAIN()
{
    float x = VERTEX.x;
    float y = -VERTEX.z;
    float fx = cos(x) * cos(y);
    float fy = -sin(x) * sin(y);
    VERTEX.y = sin(x) * cos(y);
    NORMAL = normalize(vec3(-fx, 1.0, fy));
}
"""
FRAG = """void MAIN()
{
    BASE_COLOR = vec4(0.28, 0.66, 0.77, 1.0);
    ROUGHNESS = 0.6;
}
"""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--grid", type=int, default=64)
    parser.add_argument("--gpu", action="store_true", help="fixed-grid vertex-shader displacement")
    parser.add_argument("--out", default="poc_qtquick3d.png")
    args = parser.parse_args()

    app = QGuiApplication(sys.argv[:1])
    started = time.perf_counter()
    verts, indices = build_flat_grid(args.grid) if args.gpu else build_surface(args.grid)
    build_ms = (time.perf_counter() - started) * 1000.0
    geom = make_geometry(verts, indices, args.grid, args.gpu)

    with tempfile.TemporaryDirectory(prefix="qmlmathplot3d-poc-") as tmp:
        root = Path(tmp)
        (root / "main.qml").write_bytes(make_qml(args.gpu))
        if args.gpu:
            (root / "poc_surface.vert").write_text(VERT, encoding="utf-8")
            (root / "poc_surface.frag").write_text(FRAG, encoding="utf-8")
        view = QQuickView()
        view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
        view.resize(640, 480)
        view.rootContext().setContextProperty("backendGeometry", geom)
        view.setSource(QUrl.fromLocalFile(str(root / "main.qml")))
        print("status", view.status(), [e.toString() for e in view.errors()])
        if view.status() != QQuickView.Status.Ready:
            return 1
        view.show()
        for _ in range(300):
            app.processEvents()
            if view.isExposed():
                break
        loop = QEventLoop()
        result = view.rootObject().grabToImage()
        result.ready.connect(loop.quit)
        QTimer.singleShot(10_000, loop.quit)
        loop.exec()
        image = result.image()
        background = image.pixelColor(0, 0)
        lit = sum(
            1 for y in range(0, image.height(), 2) for x in range(0, image.width(), 2)
            if image.pixelColor(x, y) != background
        )
        image.save(args.out)
        print(
            f"grid={args.grid} gpu={args.gpu} build_ms={build_ms:.1f} "
            f"image={image.width()}x{image.height()} api={view.graphicsApi()} "
            f"non_bg={lit} out={args.out}",
        )
        view.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
