# Third-party notices

`qmlmathplot-core` is the shared runtime for QMLMathPlot and QMLMathPlot3D (QSB/shader,
camera motion, and Matplotlib style-sheet loading). It contains no GeoGebra-derived code;
the GeoGebra attribution and EUPL-1.2 notices for the 2D plotter live in
`packages/qmlmathplot/THIRD_PARTY_NOTICES.md` (included in the `qmlmathplot` distribution).
The project licence is GPL-3.0-only; see [`LICENSE`](LICENSE).

## Qt / PySide6

PySide6 is licensed under `LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only`; this project uses
it under GPL-3.0-only.

## Matplotlib style sheets

`qmlmathplot-core` vendors Matplotlib's bundled style sheets
(`src/qmlmathplot_core/themes/*.mplstyle`) from
<https://github.com/matplotlib/matplotlib> under Matplotlib's BSD license; see
`src/qmlmathplot_core/themes/LICENSE.matplotlib` and `themes/README.md` for the origin
commit and terms. The style-sheet loader converts their `rcParams` values; Matplotlib itself
is not a runtime dependency.
