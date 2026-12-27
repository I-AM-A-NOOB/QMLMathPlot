# QMLMathPlot3D

A 3D mathematical plotting component for Qt Quick, developed alongside
[QMLMathPlot](../../README.md). The design is informed by GeoGebra's 3D view, but the
renderer and math protocol are independent.

Status: **project scaffold with a QtQuick3D PoC**. The renderer decision is mesh-first
QtQuick3D with CPU geometry generation; see `AGENTS.md` for the PoC results and licensing.
Run the self-contained surface PoC with:

```bash
uv run python packages/qmlmathplot3d/examples/poc_qtquick3d.py --grid 64
uv run python packages/qmlmathplot3d/examples/poc_qtquick3d.py --grid 64 --gpu
```

The first CPU adaptive tessellator (quadtree, 2:1 balance, stitched centre fans) can be
rendered with:

```bash
uv run python packages/qmlmathplot3d/examples/adaptive_surface.py --tolerance 0.05 --depth 6
```

The interactive explorer demo adds a surface/implicit mode selector, expression field,
presets, tolerance/depth or resolution controls, orbit/zoom and a stats/log pane:

```bash
uv run python packages/qmlmathplot3d/examples/explorer_qtquick.py
```

The demo host uses SymPy to turn text into a Python callable; the library itself does not
parse expressions.

## Matplotlib-like themes

The explorer has a Matplotlib look by default: white background, thin neutral black axes,
perpendicular tick marks, grey z=0 grid plane, dark labels and tab10 blue surface/curve
colours. It deliberately keeps GeoGebra's layout — three axes through the origin and the
z=0 grid plane — instead of Matplotlib's edge panes and box spines (the same trade-off as
QMLMathPlot's zero-centred 2-D axes).

The theme picker uses `qmlmathplot3d.themes`, which converts Matplotlib `.mplstyle` sheets
into style properties:

```python
from qmlmathplot3d import themes

themes.names()                    # bundled sheets, "default" first
themes.resolve("ggplot")          # style overrides from the sheet
themes.defaults()                 # Matplotlib-like defaults used by the explorer
```

`SurfaceExplorer.theme` / `setTheme(name)` applies a sheet; `availableThemes` lists the
bundled names. The vendored sheets live in `qmlmathplot3d/themes/` under Matplotlib's BSD
license (`themes/LICENSE.matplotlib`); unknown `rcParams` keys are ignored.
