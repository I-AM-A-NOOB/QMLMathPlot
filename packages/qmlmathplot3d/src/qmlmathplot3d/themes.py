"""Matplotlib-flavoured themes for the 3-D view.

A theme is a set of overrides for the 3-D style properties consumed by the explorer (and by
hosts building their own view): background, grid plane, axes, ticks, text and the colour
cycle.  The bundled sheets are Matplotlib's own style sheets, vendored verbatim into
``qmlmathplot3d/themes/*.mplstyle`` and redistributed under Matplotlib's BSD license (see
``themes/LICENSE.matplotlib``).  They are converted at load time; rcParams keys without a
3-D equivalent (spines, figure size, dpi, legend, marker styles, …) are ignored.

Unlike Matplotlib's 2-D figure, the 3-D view keeps GeoGebra's default arrangement: three
coordinate axes through the origin and the z=0 grid plane (see the QMLMathPlot trade-off of
zero-centred axes instead of a box).  A theme changes how those objects look, not where
they are.  The built-in ``default`` sheet is resolved with ``grid=True`` so its z=0 plane
stays visible like GGB's default view.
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

#: Keys whose value is a boolean rather than text.
_BOOL_KEYS = frozenset({"axes.grid", "axes3d.grid"})
#: Keys whose value is a size in points (converted to logical pixels).
_PT_KEYS = frozenset({
    "grid.linewidth", "lines.linewidth", "axes.linewidth",
    "xtick.major.size", "ytick.major.size", "xtick.major.width", "ytick.major.width",
    "font.size", "xtick.labelsize", "ytick.labelsize",
})
#: Keys whose value is a colour.
_COLOR_KEYS = frozenset({
    "xtick.color", "ytick.color", "text.color", "axes.labelcolor",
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


def defaults() -> dict[str, object]:
    """A copy of the package's Matplotlib-like defaults (before theme overrides)."""
    out = dict(DEFAULT_STYLE)
    out["color_cycle"] = list(DEFAULT_STYLE["color_cycle"])  # type: ignore[arg-type]
    return out


def resolve(name: str) -> dict[str, object]:
    """Convert a theme into ``{style property: value}`` overrides.

    Only keys this package understands are returned; everything else in the style sheet
    (spines, figure size, dpi, legend, markers, …) is dropped.  The built-in ``default``
    sheet is resolved with the z=0 grid plane kept on, matching GGB's default view.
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
    if (name == "default" or Path(name).stem == "default") and out.get("grid") is False:
        out["grid"] = True
    return out


def _convert(key: str, text: str, cycle: list[str]) -> object | None:
    """One style-sheet value -> the value a Plot property expects (``None`` = skip)."""
    if key == "axes.prop_cycle":
        return cycle or None
    if key in _BOOL_KEYS:
        return text.strip().lower() in ("true", "1", "yes", "on")
    if key == "grid.linestyle":
        return _LINE_STYLES.get(text.strip().lower())
    if key == "grid.alpha":
        return _number(text)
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
