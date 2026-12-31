"""Shared Qt/QML runtime for QMLMathPlot and QMLMathPlot3D.

Only infrastructure lives here: QSB baking, shader assembly, shared camera-motion primitives,
shared Matplotlib style-sheet parsing, and later generic program/export helpers. Neither 2D
nor 3D plotting semantics belong in this package.
"""
from __future__ import annotations

__all__ = ["__version__"]
__version__ = "0.1.0"
