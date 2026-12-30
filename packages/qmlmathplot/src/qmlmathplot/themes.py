"""Matplotlib-flavoured themes.

A theme is a set of overrides for a :class:`~qmlmathplot.plot.Plot`'s style properties.
The bundled ones are Matplotlib's own style sheets, vendored verbatim into
``qmlmathplot/themes/*.mplstyle`` and redistributed under Matplotlib's BSD license (see
``themes/LICENSE.matplotlib``). They are converted at load time: Matplotlib's ``rcParams``
keys are mapped onto this library's property names, and keys that describe things this
library does not have (spines, figure size, dpi, legend, marker styles, …) are ignored.

    plot.theme = "ggplot"
    plot.theme = "dark_background"
    plot.theme = "seaborn-v0_8-darkgrid"
    plot.theme = "my-style"                  # themes/my-style.mplstyle
    plot.theme = "path/to/any.mplstyle"      # any file with the same format

The file format is Matplotlib's: ``key: value`` lines, ``#`` starts a comment. Only the
keys listed in ``_KEY_MAP`` are converted; the rest are dropped silently, so a style sheet
can be dropped in without editing.
"""

from __future__ import annotations

import re
from pathlib import Path

__all__ = ["names", "raw", "resolve"]

THEME_DIR = Path(__file__).with_name("themes")

#: Matplotlib sizes are in points; this library's properties are logical pixels.
PT_TO_PX = 4.0 / 3.0

#: Matplotlib's named font sizes, in points.
_NAMED_SIZES = {
    "xx-small": 5.79, "x-small": 6.94, "small": 8.33, "medium": 10.0,
    "large": 12.0, "x-large": 14.4, "xx-large": 17.28,
}

_LINE_STYLES = {
    "solid": "-", "dashed": "--", "dotted": ":", "dashdot": "-.", "none": "", "": "",
    "-": "-", "--": "--", ":": ":", "-.": "-.",
}

#: matplotlib's single-letter colour names.
_SHORT_COLORS = {
    "b": "blue", "g": "green", "r": "red", "c": "cyan",
    "m": "magenta", "y": "yellow", "k": "black", "w": "white",
}

#: Font weights that mean "bold" (matplotlib's ``axes.titleweight``).
_BOLD_WEIGHTS = frozenset({"bold", "heavy", "semibold", "black"})

#: Matplotlib font-weight names -> Qt's 1..1000 numeric weight scale.
_FONT_WEIGHTS = {
    "thin": 100, "hairline": 100,
    "extra-light": 200, "extra light": 200, "ultralight": 200, "ultra-light": 200,
    "light": 300, "demilight": 350,
    "book": 400, "normal": 400, "regular": 400, "roman": 400,
    "medium": 500,
    "semibold": 600, "semi-bold": 600, "demibold": 600, "demi-bold": 600, "demi": 600,
    "bold": 700,
    "heavy": 800, "extra-bold": 800, "extrabold": 800, "ultrabold": 800,
    "black": 900, "extra-black": 950, "extra black": 950,
}
_FONT_GENERICS = ("sans-serif", "serif", "monospace", "cursive", "fantasy")
_WEIGHT_KEYS = frozenset({"font.weight", "axes.labelweight"})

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

#: Keys whose value is a boolean rather than text.
_BOOL_KEYS = frozenset({
    "axes.grid", "axes.titleweight", "xtick.major.top", "ytick.major.right",
    "axes.spines.top", "axes.spines.bottom", "axes.spines.left", "axes.spines.right",
})
#: Keys whose value is a size in points (converted to logical pixels).
_PT_KEYS = frozenset({
    "grid.linewidth", "lines.linewidth", "axes.linewidth",
    "xtick.major.size", "ytick.major.size",
    "xtick.major.width", "ytick.major.width",
    "xtick.major.pad", "ytick.major.pad",
    "font.size", "xtick.labelsize", "ytick.labelsize", "axes.titlesize",
})
#: Keys whose value is a colour.
_COLOR_KEYS = frozenset({
    "xtick.color", "ytick.color", "text.color", "axes.labelcolor", "axes.titlecolor",
    "grid.color", "axes.facecolor", "figure.facecolor", "axes.edgecolor",
})


def names() -> list[str]:
    """Names of the bundled themes (file stems), ``"default"`` first.

    ``"default"`` is Matplotlib's default style (``themes/default.mplstyle``), which is also
    what a Plot uses before any theme is applied, so ``plot.theme = "default"`` restores it.
    """
    stems = sorted(p.stem for p in THEME_DIR.glob("*.mplstyle")) if THEME_DIR.is_dir() else []
    return ["default", *(s for s in stems if s != "default")]


def raw(name: str) -> dict[str, str]:
    """The theme's raw ``rcParams`` (key -> text value), before conversion."""
    path = Path(name)
    if not path.is_file():
        path = THEME_DIR / f"{name}.mplstyle"
    if not path.is_file():
        raise KeyError(f"unknown theme {name!r}; available: {', '.join(names())}")
    return _parse(path.read_text(encoding="utf-8"))


def resolve(name: str) -> dict[str, object]:
    """Convert a theme into ``{plot property: value}`` overrides.

    Only keys this library understands are returned; figure size, dpi, legend entries,
    marker styles and other figure-only keys are dropped.  The Plot keeps its zero-centred
    axes by default (``axes_position`` is user state, not a theme property); the spine
    booleans matter when a host explicitly selects ``axes_position="box"``.
    """
    values = raw(name)
    cycle = _parse_cycle(values.get("axes.prop_cycle", ""))
    out: dict[str, object] = {}
    for prop, keys in _SOURCES.items():
        for key in keys:
            if key not in values:
                continue
            value = _convert(key, values[key], cycle)
            if value is not None:
                out[prop] = value
                break
    family = _font_family(values)
    if family is not None:
        out["font_family"] = family
    axis = values.get("axes.grid.axis", "").strip().lower()
    if axis in ("both", "x", "y"):
        out["grid_x"] = axis in ("both", "x")
        out["grid_y"] = axis in ("both", "y")
    return out


def _convert(key: str, text: str, cycle: list[str]) -> object | None:
    """One style-sheet value -> the value a Plot property expects (``None`` = skip)."""
    if key == "axes.prop_cycle":
        return cycle or None
    if key == "axes.titleweight":
        return text.strip().lower() in _BOLD_WEIGHTS
    if key in _BOOL_KEYS:
        return text.strip().lower() in ("true", "1", "yes", "on")
    if key == "grid.linestyle":
        return _LINE_STYLES.get(text.strip().lower())
    if key in _WEIGHT_KEYS:
        return _font_weight(text)
    if key in _PT_KEYS:
        return _size(text) * PT_TO_PX if key.endswith("size") else _number(text) * PT_TO_PX
    if key in _COLOR_KEYS:
        return _color(text, cycle)
    return None


# --------------------------------------------------------------------------- parsing


def _parse(text: str) -> dict[str, str]:
    """Parse ``key: value`` lines; later keys win (Matplotlib semantics)."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip() if not line.lstrip().startswith("#") else ""
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        out[key.strip()] = value.strip()
    return out


def _family_list(text: str) -> list[str]:
    """Matplotlib's ``font.family`` value (a name or a quoted/bracketed list)."""
    text = text.strip()
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1]
    names = []
    for part in text.split(","):
        name = part.strip().strip("'\"").strip()
        if name:
            names.append(name)
    return names


def _font_family(values: dict[str, str]) -> str | None:
    """Resolve ``font.family``, including generic families via ``font.<generic>``."""
    families = _family_list(values.get("font.family", ""))
    if not families:
        return None
    first = families[0]
    generic = first.lower()
    if generic in _FONT_GENERICS:
        for candidate in _family_list(values.get(f"font.{generic}", "")):
            if candidate.lower() not in _FONT_GENERICS:
                return candidate
        return generic
    return first


def _font_weight(text: str) -> int | None:
    """Matplotlib font weight (name or number) -> Qt's 1..1000 numeric scale."""
    low = text.strip().lower()
    if low in _FONT_WEIGHTS:
        return _FONT_WEIGHTS[low]
    try:
        value = float(low)
    except ValueError:
        return None
    if value <= 0:
        return None
    return max(1, min(1000, int(round(value))))


def _number(text: str) -> float:
    try:
        return float(text.strip())
    except ValueError:
        return 0.0


def _size(text: str) -> float:
    """A font size: a number in points, a named size, or a relative one."""
    text = text.strip().lower()
    if text in _NAMED_SIZES:
        return _NAMED_SIZES[text]
    try:
        return float(text)
    except ValueError:
        return _NAMED_SIZES["medium"]


_CYCLE_LIST = re.compile(r"\[([^\]]*)\]")
_QUOTED = re.compile(r"['\"]([^'\"]+)['\"]")


def _parse_cycle(text: str) -> list[str]:
    """``cycler('color', ['#1f77b4', …])`` -> the colour list.

    Only the quoted strings *inside the list* count: the first argument of ``cycler`` is the
    property name (``'color'``) and must not be mistaken for a colour.
    """
    if "cycler" not in text:
        return []
    inside = _CYCLE_LIST.search(text)
    if not inside:
        return []
    out: list[str] = []
    for item in _QUOTED.findall(inside.group(1)):
        value = _color(item, [])
        if isinstance(value, str):
            out.append(value)
    return out


def _gray(value: float) -> str:
    """A 0..1 grayscale value as ``#rrggbb`` (matplotlib's float colour shorthand)."""
    level = int(round(max(0.0, min(1.0, value)) * 255))
    return f"#{level:02x}{level:02x}{level:02x}"


def _normalise_hex(text: str) -> str:
    """Matplotlib accepts hex colours without the leading ``#`` (``E24A33``)."""
    text = text.strip()
    if re.fullmatch(r"[0-9a-fA-F]{6}", text) or re.fullmatch(r"[0-9a-fA-F]{3}", text):
        return f"#{text}"
    return text


def _color(text: str, cycle: list[str]) -> str | float | None:
    """A colour value: ``#rrggbb``, a name, a grayscale float, or ``C0``… from the cycle.

    Returns ``None`` for values that mean "nothing" (``none``), which have no equivalent
    here because there is no frame or spine to hide.
    """
    text = text.strip()
    low = text.lower()
    if low in ("none", ""):
        return None
    match = re.fullmatch(r"c(\d+)", low)
    if match:
        index = int(match.group(1))
        return cycle[index % len(cycle)] if cycle else None
    if text in _SHORT_COLORS:       # matplotlib's single-letter names ("w", "k")
        return _SHORT_COLORS[text]
    if re.fullmatch(r"[0-9a-fA-F]{6}", text) or re.fullmatch(r"[0-9a-fA-F]{3}", text):
        return f"#{text}"           # matplotlib accepts hex without the leading '#'
    try:
        value = float(text)
    except ValueError:
        return text                 # a colour name ("white", "steelblue", …)
    return _gray(value) if 0.0 <= value <= 1.0 else None   # grayscale shorthand ("0.8")
