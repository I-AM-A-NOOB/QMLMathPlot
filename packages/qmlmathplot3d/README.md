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
