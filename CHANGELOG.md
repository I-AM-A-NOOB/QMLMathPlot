# Changelog

## 0.9.0 — 2027-01-02

This minor release supersedes the incorrectly numbered `0.8.4` patch release (identical
API; keep the older build yanked/superseded).

### Added
- `qmlmathplot.app.show_plot` standalone launcher and shared `qmlmathplot_core.qtapp` /
  `qmlmathplot_core.offscreen` application/offscreen helpers; Matplotlib style-sheet
  loading now lives in `qmlmathplot_core.themes`.
- `qmlmathplot3d` has an optional Matplotlib hand-off: `Plot3D.to_matplotlib()` and
  `savefig(path, backend="matplotlib")` (with the `matplotlib` extra) transfer visible
  meshes/wireframes as `Poly3DCollection`/`Line3DCollection`, map the camera orbit, vertical
  FOV and clipping-cube limits, and write SVG/PDF/PNG through matplotlib. This is explicitly
  an approximate second renderer (mplot3d painter sorting/projection/typography differ from
  QtQuick3D); implicit 3-D surfaces export through their existing meshes. The hand-off draws
  axes through the origin and the z=0 grid plane instead of mplot3d box panes.
- The 2-D Matplotlib hand-off now draws implicit curves as `contour` lines on a sampled
  grid (`implicit_grid`, default 240) instead of skipping them; explicit curves continue to
  use sampled polylines.

### Fixed
- Repeated offscreen `to_image()` / `savefig()` exports no longer intermittently produce
  blank frames or QML property errors when temporary 2-D or 3-D models are destroyed
  between calls. Exports now copy into a process-wide hidden host, so caller models are
  left untouched.
- Repeated exports reuse the offscreen Qt Quick/RHI host instead of creating and
  destroying a `QQuickWidget` per image, removing the associated memory growth and
  lowering steady-state export time to roughly 20–25 ms per image.

### Changed
- The first offscreen export in a process now retains the hidden Qt Quick/RHI host
  (about 120 MB RSS in 2-D and 190 MB in 3-D on Windows) for the life of the process.

## 0.8.3 — 2026-12-31

### Added
- Matplotlib theme mapping now covers font family/weights and tick/spine details
  (`font_family`, `font_weight`, `label_weight`, `tick_width`, `tick_pad`, per-axis grid
  and spine visibility) in both 2D and 3D.
- Shared camera motion lives in `qmlmathplot-core.motion`: critically damped springs with
  frame-time integration, target accumulation and screen-anchored logarithmic zoom for
  wheel and keyboard movement in 2D and 3D.

### Fixed
- Offscreen `QQuickWidget` exports flush deferred widget deletes before and after each
  render, so earlier widgets cannot consume paint events and leave a stale frame.

### Changed
- `qmlmathplot` now depends on `qmlmathplot-core>=0.1.0` for QSB/shader runtime and camera
  motion. The camera animation module was replaced by the shared motion controller.
- Demos moved out of the package directories to top-level `examples/qmlmathplot/` and
  `examples/qmlmathplot3d/`, so published wheels/sdists do not contain demo hosts.

## 0.8.2 — 2026-12-19

### Changed
- Build with `uv_build>=0.14`; source distributions now use PAX/POSIX tar headers instead of
  GNU headers, as required by PyPI. The publish workflow checks the built sdist with
  `tools/check_sdist.py`.
- GeoGebra-derived files now carry an exact modification date; `tools/check_notices.py`
  validates/updates the attribution headers, the central notice, and `pyproject.toml`
  `license-files`. The publish workflow runs the check before building.

## 0.8.1 — 2026-12-19

### Fixed
- Completed the GeoGebra attribution and licence notices: corrected the derived-file paths,
  added SPDX and modification notices to every ported source/shader, retained the upstream
  GeoGebra notice verbatim, and documented the oracle harness/test fixtures.
- `THIRD_PARTY_NOTICES.md` is now listed in `license-files` and ships in the wheel/sdist
  alongside `LICENSE` and `LICENSES/EUPL-1.2.txt`.

## 0.8.0 — 2026-12-10

### Breaking
- **The renderer moved from the model to the view.** `Plot.renderMode` /
  `Plot.renderModeChanged` were removed. Set `PlotView.renderMode`, pass
  `MathPlotWidget(..., render_mode=...)`, `qmlmathplot --render-mode`, or the new
  `render_mode=` keyword of `to_image()` / `savefig()`. The CPU path itself is unchanged.
- **`aspect="auto"` was removed.** `Camera.aspect` / `Plot.aspect` / `MathPlotWidget.aspect`
  are positive floats and default to `1.0` (square units). The default view is now square:
  the home x range stays 12 world units and the y range expands. Explicit numeric aspects
  keep working; migration is in `docs/migration-0.8.md`.

### Fixed
- Compute shaders now include desktop GLSL 430/450 variants as well as GLSL ES 3.10.
  Qt's OpenGL RHI backend rejected the ES-only compute shader, so interval curves were
  blank under `QSG_RHI_BACKEND=opengl`.

### Added
- `MathPlotWidget.to_image()` and `MathPlotWidget.savefig()`: the common export path inherits
  the widget's `render_mode`; an explicit `render_mode=` still wins. `Plot.to_image()` remains
  the lower-level export (and is not a live screenshot; QML `grabToImage()` is).

### Changed
- Data curves now upload **world-space** stroke vertices and expand them in
  `world_path.vert`; panning/zooming no longer rebuilds their geometry on the CPU. The data
  curve still uses the same line width, joins, colour and MSAA as the other path curves.
- Dense data polylines now emit round joins only at endpoints and corners sharper than
  10°; collinear samples are covered by the segment quads. A 100k-point curve drops from
  1.2M to 0.6M stroke vertices and its measured grab fell from ~39 ms to ~17 ms.
- Adaptive (`CurvePlotter`) paths use the same world pipeline. Their path operations are
  cached per expression/camera/viewport and are no longer regenerated for colour/width
  changes; the existing screen-space path pipeline remains for compute curves.
- The offscreen export takes `render_mode="gpu" | "cpu"` explicitly, matching the view
  selector; it no longer reads a model property.

## 0.7.2 — 2026-11-18

### Fixed
- Endpoint x/y tick labels keep the `tick_pad`/axis inset instead of clamping to the bare
  item edge, and `PlotView` clips its scene (`clip: true`), so a host's square 1px frame no
  longer shows antialiased label overflow.

## 0.7.1 — 2026-11-16

### Added
- **`Plot.sampleCount`** (1, 2, 4 or 8; default 4): MSAA level of the RHI render target.
  Lower values shrink the largest per-view GPU allocation; the host can pick 4/2/1 for a
  lower peak. Changing it invalidates and recreates the sample-count-dependent pipelines.
  Measured (900×700, two curves, D3D11, peak commit): 8× 358.8 MiB, 4× 301.9, 2× 276.7,
  1× 254.3.

### Changed
- The grid, minor-tick and guide Canvas layers are created **lazily** (a `Loader` active only
  while the layer is enabled / has guides). A default `PlotView` now keeps none of their
  full-pane textures; measured commit at 900×700: **101.8 MiB** without layers vs **163.6
  MiB** with all three (≈62 MiB for the unused set).
- `MathPlotWidget(..., sample_count=…)` and `qmlmathplot --msaa {1,2,4,8}` expose the MSAA
  level (default 4) outside the QML explorer.
- The Qt Quick explorer has an **MSAA selector** (8×/4×/2×/1×) wired to
  `plot.sampleCount`, so the render-target memory/quality trade-off is visible in the demo.
- The GPU `CurveRhiItem` is unloaded when the plot has no curves, releasing its render
  target and device resources; `remove_curve` releases that curve's pipeline and vertex
  buffers. Renderer caches (pipelines, path buffers, CPU vertex buffers, CPU vertex capture)
  now have explicit byte budgets instead of a fixed entry count.

### Fixed
- The Qt Quick explorer kept `backendPlot` only as an inline temporary; `setContextProperty`
  stores a pointer, so the model could be collected before QML bound it. The launcher now
  keeps the `Plot` alive for the engine's lifetime.

## 0.7.0 — 2026-11-13

### Breaking

- **The core owns no process and no parser.** Text is resolved by an explicit, synchronous
  `ProgramSource` (`Plot(program_source=SymPyProgramSource())`); without one,
  `add_curve("...")` raises `ProgramSourceMissingError`. `add_program()` / `set_program()` and
  `add_points()` work without a source. Removed: `qmlmathplot.client`, `Plot.calculator`,
  `Curve.expr`, `Plot.to_sympy`.
- Construction resolves the `Program` synchronously; **the first qsb bake is asynchronous**
  (thread pool) as well as later ones. A failed bake keeps the previous shaders and reports
  the error (the new program is still the one the curve describes).
- QML `defaultExpression` was removed: a QML-created `Plot` has no text->Program source,
  so curves are always added by the host (which injects the model).
- QML `renderMode` is `"gpu"` (default) or `"cpu"`; the runtime `"auto"` value is gone. In cpu
  mode an implicit curve shows an explicit warning instead of a blank area.
- `Program.compile` uses an explicit `__builtins__ = {}`; programs cannot reach builtins.
- The matplotlib hand-off samples `Program.numpy`; the `matplotlib` extra no longer needs
  sympy. Implicit curves are still skipped there.

### Added

- `Plot.renderMode` (`"gpu"` / `"cpu"`): a Python host can select the QPainter path before the
  window shows; `MathPlotWidget(..., render_mode=...)` and `qmlmathplot --software` expose it.
  The RHI item is created through a `Loader` and is absent in cpu mode, so Qt Quick's software
  scene graph (`QT_QUICK_BACKEND=software`) works without "no QRhi" warnings.
- `qmlmathplot.calc.SymPyProgramSource` (`[calc]`) as the synchronous SymPy front end.
- `Plot.add_program()` / `Curve.set_program()`; `Plot.plotError`; `Curve.program`.
- `ProgramSource` / `ProgramSourceMissingError` in `qmlmathplot.protocol`.


## 0.6.0 — 2026-11-10

### Breaking

- **The model no longer parses expressions.** A calculator turns text into a `Program`
  (`qmlmathplot.protocol`) and the model only consumes that; sympy is no longer imported by
  the UI process. The library ships `InlineCalculator` (default, in-process) and
  `ProcessCalculator` (`python -m qmlmathplot.calc`), and does not manage process lifecycle.
- `Curve` is asynchronous: `add_curve`/`expression` request a program and the shaders arrive
  later (`ready` state via `expressionChanged`/`shadersChanged`; a failure keeps the last
  drawing). `Curve.expr` is a deprecated, lazily imported sympy view.
- `Curve.expr` is no longer the internal representation; routing (function / interval path /
  level set) is decided by the calculator and exposed as `Program.kind`.
- `add_curve("a*x")` no longer raises: the third-symbol error is reported on the curve.
- Removed the Matplotlib-shaped front end: `Figure`, `Axes`, `FigureCanvasQt`, `pyplot`.
  `MathPlotWidget` stays.
- `pyproject`: sympy moved to the `[calc]` extra; `numpy` is a core dependency (programs may
  carry numpy sources); new `mpl` alias for the matplotlib hand-off.

### Added

- `qmlmathplot.protocol`: `Program` + framed JSON, the stable boundary for host implementations.
- `qmlmathplot.client`: `Calculator`, `InlineCalculator`, `ProcessCalculator` (framed JSON,
  timeouts, restart-after-crash, caller tokens).
- `qmlmathplot.calc`: text → `Program` (GLSL fragment/compute, `math` and `numpy` sources).
- `Curve.computeShader`, `Curve.mathSource`; `CurveListModel` gained a `mathSource` role for
  the CPU fallback.
- Examples: `process_calculator.py` (the process split, with `--check-isolation`) and
  `widget_minimal.py`; `explorer_qtwidgets.py` was removed.
- Tests: protocol, program construction, the worker round trip, and a subprocess test that
  proves the UI process never imports sympy.


## 0.5.0 — 2026-10-30

### Added

- **GeoGebra's interval path on the GPU.** `ggb_path.py` is the topology-in/segments-out
  specification of `IntervalPath`, `DrawInterval`, `DrawInvertedInterval` and `JoinLines`;
  `ggb_compute.py` mirrors it in a sequential compute shader. The compute path covers every
  expression whose operations GGB's `IntervalFunctionSupport` accepts (all except floor/sign/
  Min/Max/Piecewise and dependent quotients such as `x/sqrt(x**2)`).
- **Shader resources.** GLSL lives in `src/qmlmathplot/shaders/` (9 files + 5 common
  `@INCLUDE` blocks) and is assembled by `shaderbuild.py`, which rejects unresolved
  placeholders. The interval renderer is compute-only; the fragment is the sampled fallback
  (`oned_sampled.frag`).
- **Explicit CPU fallback** (`view.cpuRenderer`) drawing GGB's interval path as one
  `QPainterPath` per curve.
- **GPL-3.0-only**, with the GeoGebra-derived files attributed under EUPL-1.2
  (`THIRD_PARTY_NOTICES.md`, `LICENSES/EUPL-1.2.txt`).

### Changed

- Compute curves no longer bake the unused sampled fragment: `Curve.fragmentShader` and
  `vertexShader` are empty for them; the RHI builds the compute path from `expr`.
- The 1-D fragment is the sampled march only; the interval band lives in the compute path.
- The wrapped-pole (`exp(tan(x))`) rule is a Nyquist test on the expression's pole spacing;
  below it the branch ray is drawn, above it the attained half-plane is filled uniformly.
- `JoinLines` now matches GGB's tolerance and screen-space difference comparisons (fixes the
  wide-view `tan` breaks).
- Module layout: `model.py` is expression analysis/printing; `interval.py` the interval
  emitter; `shaderbuild.py` + `shaders/` the GLSL resources.

### Fixed

- `tan`/`1/x` asymptotes: no connector, correct branch width at large `|y|`.
- `exp(tan(x))` spike tops and the undersampled moiré.
- `sin(1/x)` envelope overfill; `log`'s deep descent width.
- Native test crash from a collection-time matplotlib import (lazy import in `test_handoff`).
