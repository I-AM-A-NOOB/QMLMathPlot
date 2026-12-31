"""Minimal QtWidgets host for the 3-D plot: a widget in a normal layout.

    python examples/qmlmathplot3d/widget_minimal.py

The model is reachable as ``widget.plot`` for full customisation; expression parsing is
not part of this package, so the demo builds a regular mesh from a Python lambda.
"""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from qmlmathplot3d import MathPlot3DWidget, Plot3D, regular_surface


def main() -> int:
    app = QApplication(sys.argv[:1])
    plot = Plot3D()
    mesh = regular_surface(
        lambda x, y: x * x - y * y,
        x_range=(-2.5, 2.5),
        y_range=(-2.5, 2.5),
        resolution=32,
    )
    plot.add_mesh(mesh, name="saddle")

    window = QWidget()
    window.setWindowTitle("QMLMathPlot3D — QtWidget minimal")
    layout = QVBoxLayout(window)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(MathPlot3DWidget(plot=plot))
    window.resize(900, 700)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
