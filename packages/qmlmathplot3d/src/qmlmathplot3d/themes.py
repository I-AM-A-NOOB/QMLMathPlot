"""Matplotlib-flavoured themes for the 3-D view.

A theme is a set of overrides for the 3-D style properties consumed by the explorer (and by
hosts building their own view): background, grid plane, axes, ticks, text and the colour
cycle.  The bundled sheets live in :mod:`qmlmathplot_core.themes` (Matplotlib's own style
sheets, redistributed under Matplotlib's BSD license); this module only maps their
``rcParams`` keys onto the 3-D style properties.

Unlike Matplotlib's 2-D figure, the 3-D view keeps GeoGebra's default arrangement: three
coordinate axes through the origin and the z=0 grid plane (see the QMLMathPlot trade-off of
zero-centred axes instead of a box).  A theme changes how those objects look, not where
they are.  The built-in ``default`` sheet is resolved with ``grid=True`` so its z=0 plane
stays visible like GGB's default view.
"""

from __future__ import annotations

from pathlib import Path
from typing import cast

from qmlmathplot_core import themes as _core

__all__ = ["names", "raw", "resolve", "defaults"]

#: Package-local override directory; bundled sheets come from ``qmlmathplot_core.themes``.
THEME_DIR = Path(__file__).with_name("themes")

#: Matplotlib sizes are in points; this library's properties are logical pixels.
PT_TO_PX = _core.PT_TO_PX

#: For every 3-D style property, the style-sheet keys that can feed it, most specific first.
_SOURCES: dict[str, tuple[str, ...]] = {
    "background": ("axes.facecolor", "figure.facecolor"),
    "grid": ("axes3d.grid", "axes.grid"),
    "grid_color": ("grid.color",),
    "grid_width": ("grid.linewidth",),
    "grid_alpha": ("grid.alpha",),
    "grid_style": ("grid.linestyle",),
    "color_cycle": ("axes.prop_cycle",),
    "axis_color": ("axes.edgecolor",),
    "axis_width": ("axes.linewidth",),
    "line_width": ("lines.linewidth",),
    "text_color": ("text.color", "axes.labelcolor"),
    "tick_color": ("xtick.color", "ytick.color"),
    "tick_width": ("xtick.major.width", "ytick.major.width", "axes.linewidth"),
    "tick_length": ("xtick.major.size", "ytick.major.size"),
    "font_size": ("font.size",),
    "tick_font_size": ("xtick.labelsize", "ytick.labelsize"),
    "font_family": ("font.family",),
    "font_weight": ("font.weight",),
    "label_weight": ("axes.labelweight",),
}

#: Matplotlib default look, expressed with the style properties this package exposes.
DEFAULT_STYLE: dict[str, object] = {
    "background": "#ffffff",
    "grid": True,
    "grid_color": "#b0b0b0",
    "grid_width": 0.8 * PT_TO_PX,
    "grid_alpha": 1.0,
    "grid_style": "-",
    "axis_color": "#000000",
    "axis_width": 0.8 * PT_TO_PX,
    "line_width": 1.5 * PT_TO_PX,
    "text_color": "#000000",
    "tick_color": "#000000",
    "tick_width": 0.8 * PT_TO_PX,
    "tick_length": 3.5 * PT_TO_PX,
    "font_size": 10.0 * PT_TO_PX,
    "tick_font_size": 10.0 * PT_TO_PX,
    "font_family": "sans-serif",
    "font_weight": 400,
    "label_weight": 400,
    "color_cycle": [
        "#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd",
        "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf",
    ],
}


def names() -> list[str]:
    """Names of the bundled themes (file stems), ``"default"`` first."""
    return _core.names(THEME_DIR)


def raw(name: str) -> dict[str, str]:
    """The theme's raw ``rcParams`` (key -> text value), before conversion."""
    return _core.raw(name, THEME_DIR)


def defaults() -> dict[str, object]:
    """A copy of the package's Matplotlib-like defaults (before theme overrides)."""
    out = dict(DEFAULT_STYLE)
    out["color_cycle"] = list(cast(list[str], DEFAULT_STYLE["color_cycle"]))
    return out


def resolve(name: str) -> dict[str, object]:
    """Convert a theme into ``{style property: value}`` overrides.

    Only keys this package understands are returned; everything else in the style sheet
    (figure size, dpi, legend, markers, …) is dropped.  The built-in ``default``
    sheet is resolved with the z=0 grid plane kept on, matching GGB's default view.
    """
    values = raw(name)
    out = _core.resolve_values(values, _SOURCES)
    if (name == "default" or Path(name).stem == "default") and out.get("grid") is False:
        out["grid"] = True
    return out
