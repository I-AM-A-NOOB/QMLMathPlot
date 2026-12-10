# Rendering modes

`PlotView.renderMode` selects how curves are rasterised:

| value | path |
|---|---|
| `"gpu"` (default) | `CurveRhiItem` (`QQuickRhiItem`) inside Qt Quick's RHI scene graph |
| `"cpu"` | `PathCurveItem` (`QQuickPaintedItem`) per curve, drawing with QPainter |

It is a **view** choice, not model state. A host sets it on the QML root, passes
`render_mode=` to `MathPlotWidget`, passes `render_mode=` to `Plot.to_image` / `savefig`, or
uses `qmlmathplot --render-mode` / `--software`. MSAA is selectable with
`MathPlotWidget(..., sample_count=2)` or `qmlmathplot --msaa {1,2,4,8}` (default 4).

There is **no runtime `"auto"` probe**. The backend is a deployment decision: Qt reads
`QSG_RHI_BACKEND` / `QT_QUICK_BACKEND` during platform initialisation, before
`QGuiApplication`, and a live window cannot switch scene-graph backends.

## Screenshot vs export

| need | API | renderer |
|---|---|---|
| live pixels of the view | QML `grabToImage()`, `QQuickWidget.grabFramebuffer()` | the view's own renderer |
| export the widget's current view | `MathPlotWidget.to_image()` / `savefig()` | inherits the widget's `render_mode` |
| export a model with no widget | `Plot.to_image()` / `savefig(backend="qt")` | explicit `render_mode="gpu"` (default) or `"cpu"` |

`Plot.to_image()` is not a screenshot: it re-renders an offscreen QML view so the region and
pixel size are deterministic. A live screenshot should not go through the export path.

## GPU mode

Everything is drawn through the single `CurveRhiItem` in one pass:

| `Program.kind` | geometry |
|---|---|
| `intervals` | compute shader (`shaders/interval_path.comp`): one sequential invocation walks the screen columns and emits the GeoGebra interval path into a storage buffer; `path.vert/path.frag` draws it |
| `implicit` | fragment shader (`shaders/implicit.frag`): per-pixel signed distance with domain/pole guards and a marching cell |
| `adaptive` | `curveplotter` produces a world-space path on the CPU (cached per expression/camera/viewport, not per style); `world_path.vert` expands it to screen quads with the shared line width/colour |
| `data` | world-space polyline; `world_path.vert` expands it to screen quads from a per-curve uniform, so pan/zoom reuses the uploaded geometry. Dense data polylines keep round joins only at endpoints and sharp corners |

Compute shaders are baked with GLSL ES 3.10 **and** desktop GLSL 4.30/4.50 variants, so
the interval path runs on both D3D11 and Qt's OpenGL RHI backend (OpenGL 4.3+ for compute).
The compute and CPU-path producers share the stroke pipeline (vertex layout, width,
round joins, MSAA), so their visual weight is the same even though the geometry source
differs. Data curves upload camera-independent world vertices; the vertex shader applies the
camera and expands the stroke, so a pan or zoom changes only the uniform buffer.


`Plot.sampleCount` sets the RHI target's MSAA level (default 4; 8/2/1 are accepted). The
multisample colour/depth buffers are the largest per-view RHI allocation, so a host that
needs the higher edge quality can set `plot.sampleCount = 8`, or 2/1 for a lower peak, before the first frame; changing
it later recreates the pipelines. Measured (900×700, two curves, D3D11, peak commit):
8× **358.8 MiB**, 4× **301.9 MiB**, 2× **276.7 MiB**, 1× **254.3 MiB**. With no curves the
GPU item and its render target are unloaded entirely (`PlotCurves.qml` keeps the `Loader` inactive), and removing a curve
releases its pipeline, path/CPU vertex buffers and captured CPU vertices. Per-renderer caches
are bounded by byte budgets (≈16 MiB of pipelines by estimate, 24 MiB path buffers, 24 MiB
CPU vertex buffers, plus 32 MiB of CPU vertex capture).

Costs (measured on the development machine, 900×600, including `grabToImage` readback):
`sin(1/x)` ≈ 13–14 ms, `tan(x)` ≈ 12 ms per grab; the first frame of a new compute
expression additionally creates the QRhi pipeline (≈0.3–1.2 s, a QRhi limitation — the
shader is already baked before that).

## CPU mode

CPU mode is a **first-class platform target** for machines without a usable RHI backend,
not only an error fallback. Start Qt Quick with its software scene graph and select the
mode before the window is shown:

```python
import os
os.environ["QT_QUICK_BACKEND"] = "software"   # before QGuiApplication

from qmlmathplot import Plot
from qmlmathplot.calc import SymPyProgramSource

plot = Plot(program_source=SymPyProgramSource())

# QML: PlotView { plot: plot; renderMode: "cpu" }
# QtWidgets: MathPlotWidget(..., render_mode="cpu")
# export: plot.to_image(render_mode="cpu")
```

or:

```bash
qmlmathplot --software "sin(1/x)"
```

In CPU mode the RHI item is put behind an inactive `Loader`; it is **not instantiated**, so
a software-backend window does not log `No QRhi found for window … QQuickRhiItem will not be
functional`. Furniture (grid, axes, ticks, title, legend, annotations, guides, input) is QML
and does not depend on the curve renderer.

### Coverage

| content | CPU mode |
|---|---|
| 1-D `intervals` / `adaptive` | drawn: `curveplotter` samples `Program.math` into one `QPainterPath` per curve |
| `implicit` | **not drawn**: the view shows “implicit curves need the GPU renderer” |
| `data` (`add_points`) | **not drawn yet** (silent blank); tracked for a later release |
| programs with only `numpy` (no `math`) | **not drawn yet** (silent blank); the CPU sampler compiles `math` |
| grid / axes / ticks / title / legend / annotations / guides | drawn (QML, independent of the renderer) |
| pan / zoom | re-samples and repaints on the GUI thread |

Performance: one camera change costs about 1–7 ms per curve for typical expressions
(`curveplotter` + QPainter), more for deep/oscillatory views. Multi-curve panning on a
software backend is the main CPU-mode bottleneck.

### Export in CPU mode

`Plot.to_image()` / `savefig(backend="qt")` render an offscreen `QQuickWidget`; the model
has no view, so `render_mode` is explicit (default `"gpu"`). The widget-level wrappers
inherit their own mode:

```python
widget = MathPlotWidget(..., render_mode="cpu")
image = widget.to_image()                    # CPU, no render_mode argument
widget.savefig("plot.png")                   # CPU as well
```

`Plot.to_image(render_mode="cpu")` remains available for a model that has no widget. This was
verified on a normal (RHI) desktop: `MathPlotWidget(..., render_mode="cpu")` followed by
`to_image()` produces the curve. A fully software `QQuickWidget` environment is
host-dependent (Qt Widgets still needs a platform plugin).

## Runtime failure behaviour

- A parse/analysis error is a `Program.error`: `curve.error` is set and the previous
  drawing stays.
- A failed shader bake keeps the previous shaders and sets `curve.error`.
- Pipeline/resource creation failures in the renderer currently propagate (there is no
  automatic GPU→CPU switch); use `PlotView.renderMode="cpu"` up front on a platform where the RHI is
  unreliable.
- CLI/API errors do not throw into QML: the component never calls `add_curve` by itself.

## Known limitations

- The implicit (level-set) renderer is GPU-only in 0.7; CPU mode says so explicitly.
- CPU mode does not draw data curves or numpy-only programs yet.
- The compute pipeline creation remains on the render thread; the `.qsb` bake does not.
- The adaptive path is regenerated when the camera/viewport changes (its GGB criteria are
  view-dependent); it is not sampled again for colour/width changes, which only update the
  uniform block.
- A window without a usable RHI must start with the software scene graph; switching
  backends in a live window is not possible.
