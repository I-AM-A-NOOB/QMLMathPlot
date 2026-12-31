"""Matplotlib-flavoured themes.

A theme is a set of overrides for a :class:`~qmlmathplot.plot.Plot`'s style properties.
The bundled style sheets live in :mod:`qmlmathplot_core.themes` (Matplotlib's own style
sheets, redistributed under Matplotlib's BSD license); this module only maps their
``rcParams`` keys onto the 2-D Plot's property names.

    plot.theme = "ggplot"
    plot.theme = "dark_background"
    plot.theme = "seaborn-v0_8-darkgrid"
    plot.theme = "my-style"                  # themes/my-style.mplstyle (package override dir)
    plot.theme = "path/to/any.mplstyle"      # any file with the same format

The file format is Matplotlib's: ``key: value`` lines, ``#`` starts a comment. Only the
keys listed in ``_SOURCES`` are converted; the rest are dropped silently, so a style sheet
can be dropped in without editing.
"""

from __future__ import annotations

from pathlib import Path

from qmlmathplot_core import themes as _core

__all__ = ["names", "raw", "resolve"]

#: Package-local override directory; bundled sheets come from ``qmlmathplot_core.themes``.
THEME_DIR = Path(__file__).with_name("themes")

#: Matplotlib sizes are in points; this library's properties are logical pixels.
PT_TO_PX = _core.PT_TO_PX

#: For every Plot property, the style-sheet keys that can feed it, most specific first.
#: A key that is absent is skipped; unknown keys are dropped entirely.
_SOURCES: dict[str, tuple[str, ...]] = {
    "background": ("axes.facecolor", "figure.facecolor"),
    "grid": ("axes.grid",),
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
    "tick_length": ("xtick.major.size", "ytick.major.size"),
    "tick_width": ("xtick.major.width", "ytick.major.width", "axes.linewidth"),
    "tick_pad": ("xtick.major.pad", "ytick.major.pad"),
    "ticks_top": ("xtick.major.top",),
    "ticks_right": ("ytick.major.right",),
    "font_size": ("font.size",),
    "tick_font_size": ("xtick.labelsize", "ytick.labelsize"),
    "font_family": ("font.family",),
    "font_weight": ("font.weight",),
    "label_weight": ("axes.labelweight",),
    "title_color": ("axes.titlecolor",),
    "title_font_size": ("axes.titlesize",),
    "title_bold": ("axes.titleweight",),
    "grid_x": ("axes.grid.axis",),
    "grid_y": ("axes.grid.axis",),
    "spine_top": ("axes.spines.top",),
    "spine_bottom": ("axes.spines.bottom",),
    "spine_left": ("axes.spines.left",),
    "spine_right": ("axes.spines.right",),
}


def names() -> list[str]:
    """Names of the bundled themes (file stems), ``"default"`` first."""
    return _core.names(THEME_DIR)


def raw(name: str) -> dict[str, str]:
    """The theme's raw ``rcParams`` (key -> text value), before conversion."""
    return _core.raw(name, THEME_DIR)


def resolve(name: str) -> dict[str, object]:
    """Convert a theme into ``{plot property: value}`` overrides.

    Only keys this library understands are returned; figure size, dpi, legend entries,
    marker styles and other figure-only keys are dropped.  The Plot keeps its zero-centred
    axes by default (``axes_position`` is user state, not a theme property); the spine
    booleans matter when a host explicitly selects ``axes_position="box"``.
    """
    values = raw(name)
    out = _core.resolve_values(values, _SOURCES)
    axis = values.get("axes.grid.axis", "").strip().lower()
    if axis in ("both", "x", "y"):
        out["grid_x"] = axis in ("both", "x")
        out["grid_y"] = axis in ("both", "y")
    return out
