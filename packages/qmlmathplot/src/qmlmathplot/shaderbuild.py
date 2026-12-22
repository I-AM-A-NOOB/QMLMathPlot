"""2D shader resources bound to ``qmlmathplot.shaders`` (implementation in core)."""
from __future__ import annotations

from qmlmathplot_core.shaderbuild import bind

_library = bind("qmlmathplot.shaders")
render = _library.render
shader_source = _library.shader_source

__all__ = ["render", "shader_source"]
