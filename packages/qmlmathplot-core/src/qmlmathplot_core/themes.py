"""Shared Matplotlib ``.mplstyle`` loader and value conversion.

The bundled style sheets are Matplotlib's own files, vendored verbatim under
``qmlmathplot_core/themes/*.mplstyle`` and redistributed under Matplotlib's BSD license
(see ``themes/LICENSE.matplotlib``).  This module only parses the sheets and converts
individual values; 2D and 3D keep their own property maps and rendering semantics.

A package may pass its own ``theme_dir`` to support user-supplied style sheets without
duplicating the bundled set.  File names are resolved in this order: an existing path,
``theme_dir/<name>.mplstyle``, then the bundled directory.
"""

from __future__ import annotations

import re
from pathlib import Path

__all__ = [
    "DEFAULT_THEME_DIR",
    "PT_TO_PX",
    "color",
    "convert_value",
    "font_family",
    "font_size_pt",
    "font_weight",
    "is_bold_weight",
    "line_style",
    "names",
    "number",
    "parse_cycle",
    "parse_style",
    "raw",
    "resolve_values",
]

#: Directory containing the bundled Matplotlib style sheets.
DEFAULT_THEME_DIR = Path(__file__).with_name("themes")

#: Matplotlib sizes are in points; the plot properties are logical pixels.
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

#: Matplotlib's single-letter colour names.
_SHORT_COLORS = {
    "b": "blue", "g": "green", "r": "red", "c": "cyan",
    "m": "magenta", "y": "yellow", "k": "black", "w": "white",
}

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

#: Keys whose value is a boolean rather than text.
_BOOL_KEYS = frozenset({
    "axes.grid", "axes3d.grid", "axes.titleweight",
    "xtick.major.top", "ytick.major.right",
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

_CYCLE_LIST = re.compile(r"\[([^\]]*)\]")
_QUOTED = re.compile(r"['\"]([^'\"]+)['\"]")


def names(theme_dir: Path | str | None = None) -> list[str]:
    """Bundled and local theme stems, ``"default"`` first."""
    dirs: list[Path] = []
    if theme_dir is not None:
        dirs.append(Path(theme_dir))
    dirs.append(DEFAULT_THEME_DIR)
    stems: set[str] = set()
    for directory in dirs:
        if directory.is_dir():
            stems.update(p.stem for p in directory.glob("*.mplstyle"))
    ordered = sorted(stems)
    return ["default", *(stem for stem in ordered if stem != "default")]


def raw(name: str, theme_dir: Path | str | None = None) -> dict[str, str]:
    """The theme's raw ``rcParams`` (key -> text value), before conversion."""
    path = Path(name)
    if not path.is_file():
        dirs: list[Path] = []
        if theme_dir is not None:
            dirs.append(Path(theme_dir))
        dirs.append(DEFAULT_THEME_DIR)
        path = next((d / f"{name}.mplstyle" for d in dirs
                     if (d / f"{name}.mplstyle").is_file()), None)
        if path is None:
            raise KeyError(f"unknown theme {name!r}; available: {', '.join(names(theme_dir))}")
    return parse_style(path.read_text(encoding="utf-8"))


def parse_style(text: str) -> dict[str, str]:
    """Parse ``key: value`` lines; later keys win (Matplotlib semantics)."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip() if not line.lstrip().startswith("#") else ""
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        out[key.strip()] = value.strip()
    return out


def resolve_values(values: dict[str, str],
                   sources: dict[str, tuple[str, ...]]) -> dict[str, object]:
    """Map raw ``rcParams`` to property overrides using a caller-supplied key map.

    ``sources`` maps property names to candidate style-sheet keys, most specific first.
    Keys not listed by the caller are ignored.  The resolved font family is added
    separately because it can require expanding a generic family via ``font.<generic>``.
    """
    cycle = parse_cycle(values.get("axes.prop_cycle", ""))
    out: dict[str, object] = {}
    for prop, keys in sources.items():
        for key in keys:
            if key not in values:
                continue
            value = convert_value(key, values[key], cycle)
            if value is not None:
                out[prop] = value
                break
    family = font_family(values)
    if family is not None:
        out["font_family"] = family
    return out


def convert_value(key: str, text: str, cycle: list[str]) -> object | None:
    """One style-sheet value -> the value a property expects (``None`` = skip)."""
    if key == "axes.prop_cycle":
        return cycle or None
    if key == "axes.titleweight":
        return is_bold_weight(text)
    if key in _BOOL_KEYS:
        return text.strip().lower() in ("true", "1", "yes", "on")
    if key == "grid.linestyle":
        return line_style(text)
    if key == "grid.alpha":
        return number(text)
    if key in _WEIGHT_KEYS:
        return font_weight(text)
    if key in _PT_KEYS:
        return font_size_pt(text) * PT_TO_PX if key.endswith("size") else number(text) * PT_TO_PX
    if key in _COLOR_KEYS:
        return color(text, cycle)
    return None


def is_bold_weight(text: str) -> bool:
    return text.strip().lower() in _BOLD_WEIGHTS


def line_style(text: str) -> str | None:
    return _LINE_STYLES.get(text.strip().lower())


def _family_list(text: str) -> list[str]:
    """Matplotlib's ``font.family`` value (a name or a quoted/bracketed list)."""
    text = text.strip()
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1]
    names_out: list[str] = []
    for part in text.split(","):
        name = part.strip().strip("'\"").strip()
        if name:
            names_out.append(name)
    return names_out


def font_family(values: dict[str, str]) -> str | None:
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


def font_weight(text: str) -> int | None:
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


def number(text: str) -> float:
    try:
        return float(text.strip())
    except ValueError:
        return 0.0


def font_size_pt(text: str) -> float:
    """A font size: a number in points, a named size, or a relative one."""
    text = text.strip().lower()
    if text in _NAMED_SIZES:
        return _NAMED_SIZES[text]
    try:
        return float(text)
    except ValueError:
        return _NAMED_SIZES["medium"]


def parse_cycle(text: str) -> list[str]:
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
        value = color(str(item), [])
        if isinstance(value, str):
            out.append(value)
    return out


def _gray(value: float) -> str:
    """A 0..1 grayscale value as ``#rrggbb`` (Matplotlib's float colour shorthand)."""
    level = int(round(max(0.0, min(1.0, value)) * 255))
    return f"#{level:02x}{level:02x}{level:02x}"


def color(text: str, cycle: list[str]) -> str | float | None:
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
