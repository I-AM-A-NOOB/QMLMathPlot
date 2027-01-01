"""Matplotlib style sheets -> 3-D style properties (no GUI)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtGui import QColor

from qmlmathplot3d import themes

COLOR_KEYS = ("background", "grid_color", "axis_color", "text_color", "tick_color")
FLOAT_KEYS = ("grid_width", "grid_alpha", "axis_width", "line_width",
              "tick_width", "tick_length", "font_size", "tick_font_size")
INT_KEYS = ("font_weight", "label_weight")


def test_bundled_themes_are_listed() -> None:
    names = themes.names()
    assert names[0] == "default"
    for expected in ("ggplot", "dark_background", "classic", "fivethirtyeight",
                     "grayscale", "bmh", "tableau-colorblind10", "seaborn-v0_8-darkgrid"):
        assert expected in names


def test_every_bundled_theme_resolves_to_valid_values() -> None:
    for name in themes.names():
        resolved = themes.resolve(name)
        assert isinstance(resolved, dict), name
        for key, value in resolved.items():
            assert key in themes._SOURCES, f"{name}: unexpected property {key}"
            if key in COLOR_KEYS:
                assert isinstance(value, str) and QColor(value).isValid(), f"{name}.{key}"
            elif key in FLOAT_KEYS:
                assert isinstance(value, float), f"{name}.{key}"
            elif key in INT_KEYS:
                assert isinstance(value, int) and 1 <= value <= 1000, f"{name}.{key}"
            elif key == "font_family":
                assert isinstance(value, str) and value, f"{name}.{key}"
            elif key == "color_cycle":
                assert isinstance(value, list) and value, f"{name}.{key}"
                assert all(isinstance(v, str) and QColor(v).isValid() for v in value)
            elif key == "grid":
                assert isinstance(value, bool), f"{name}.{key}"
            elif key == "grid_style":
                assert value in ("-", "--", ":", "-."), f"{name}.{key} = {value!r}"


def test_default_theme_is_matplotlib_like_and_keeps_the_z0_plane() -> None:
    resolved = themes.resolve("default")
    assert resolved["background"] == "white"
    assert resolved["axis_color"] == "black"
    assert resolved["grid_color"] == "#b0b0b0"
    assert resolved["grid"] is True, "3-D default keeps GGB's z=0 grid plane"
    assert resolved["color_cycle"][0] == "#1f77b4"
    assert resolved["font_size"] == pytest.approx(10.0 * themes.PT_TO_PX)


def test_ggplot_and_dark_background_match_their_sheets() -> None:
    ggplot = themes.resolve("ggplot")
    assert ggplot["background"] == "#E5E5E5"
    assert ggplot["grid_color"] == "white"
    assert ggplot["axis_color"] == "white"
    assert ggplot["color_cycle"][0] == "#E24A33"
    dark = themes.resolve("dark_background")
    assert dark["background"] == "black"
    assert dark["text_color"] == "white"
    assert dark["axis_color"] == "white"
    assert dark["grid_color"] == "white"


def test_extra_matplotlib_style_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    classic = themes.resolve("classic")
    style = tmp_path / "extra.mplstyle"
    style.write_text(
        "font.family: ['serif', 'Fallback Sans']\n"
        "font.serif: Times New Roman, serif\n"
        "font.weight: semibold\n"
        "axes.labelweight: 750\n"
        "axes3d.grid: False\n"
        "axes.grid: True\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(themes, "THEME_DIR", tmp_path)
    resolved = themes.resolve("extra")
    assert resolved["font_family"] == "Times New Roman"
    assert resolved["font_weight"] == 600
    assert resolved["label_weight"] == 750
    assert resolved["grid"] is False
    assert classic["font_family"] == "DejaVu Sans"
    assert classic["font_weight"] == 400
    assert classic["label_weight"] == 400
    assert classic["grid"] is True


def test_custom_style_sheet_and_unknown_theme(tmp_path: Path,
                                             monkeypatch: pytest.MonkeyPatch) -> None:
    style = tmp_path / "custom.mplstyle"
    style.write_text(
        "axes.facecolor: E24A33\n"
        "axes.edgecolor: 0.2\n"
        "grid.color: C0\n"
        "grid.alpha: 0.4\n"
        "axes.prop_cycle: cycler('color', ['E24A33', '0.5'])\n"
        "xtick.major.size: 5\n"
        "xtick.major.width: 1\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(themes, "THEME_DIR", tmp_path)
    resolved = themes.resolve("custom")
    assert resolved["background"] == "#E24A33"
    assert resolved["axis_color"] == "#333333"
    assert resolved["grid_color"] == "#E24A33"
    assert resolved["grid_alpha"] == pytest.approx(0.4)
    assert resolved["color_cycle"] == ["#E24A33", "#808080"]
    assert resolved["tick_length"] == pytest.approx(5.0 * themes.PT_TO_PX)
    with pytest.raises(KeyError):
        themes.resolve("no-such-theme")
