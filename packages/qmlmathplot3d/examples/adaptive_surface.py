"""Render an adaptive CPU-tessellated z = sin(x)cos(y) surface with QtQuick3D.

Run:
    uv run python packages/qmlmathplot3d/examples/adaptive_surface.py --tolerance 0.05 --depth 6

This exercises the CPU quadtree/2:1 balance and QQuick3DGeometry upload; it is not the
GPU fixed-grid displacement path.
"""
from __future__ import annotations

import argparse
import math
import sys
import tempfile
import time
from pathlib import Path

from poc_qtquick3d import make_qml
from PySide6.QtCore import QEventLoop, QTimer, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickView
from qmlmathplot3d import adaptive_surface
from qmlmathplot3d.qtquick3d import SurfaceGeometry


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tolerance", type=float, default=0.05)
    parser.add_argument("--depth", type=int, default=6)
    parser.add_argument("--out", default="adaptive_surface.png")
    args = parser.parse_args()

    started = time.perf_counter()
    mesh = adaptive_surface(
        lambda x, y: math.sin(x) * math.cos(y),
        x_range=(-3.0, 3.0), y_range=(-3.0, 3.0),
        tolerance=args.tolerance, max_depth=args.depth, min_depth=1,
    )
    build_ms = (time.perf_counter() - started) * 1000.0
    geom = SurfaceGeometry(mesh)

    app = QGuiApplication(sys.argv[:1])
    with tempfile.TemporaryDirectory(prefix="qmlmathplot3d-adaptive-") as tmp:
        root = Path(tmp)
        (root / "main.qml").write_bytes(make_qml(False))
        view = QQuickView()
        view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
        view.resize(640, 480)
        view.rootContext().setContextProperty("backendGeometry", geom)
        view.setSource(QUrl.fromLocalFile(str(root / "main.qml")))
        if view.status() != QQuickView.Status.Ready:
            print([e.toString() for e in view.errors()], file=sys.stderr)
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
        bg = image.pixelColor(0, 0)
        lit = sum(1 for y in range(0, image.height(), 2) for x in range(0, image.width(), 2)
                  if image.pixelColor(x, y) != bg)
        image.save(args.out)
        print(
            f"tolerance={args.tolerance} depth={args.depth} "
            f"verts={mesh.vertex_count} tris={mesh.triangle_count} build_ms={build_ms:.1f} "
            f"non_bg={lit} image={image.width()}x{image.height()} out={args.out}",
        )
        view.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
