# P3 benchmark: interval path decision

Date: 2026-11-18. Hardware: Windows, D3D11, development machine; Qt/PySide 6.12,
`sampleCount = 4`, plot furniture (grid/ticks) disabled. This is a decision record, not a
regression test.

## Method

- `QQuickView` + `PlotView`, inject a `Plot` with 1 or 4 copies of the expression.
- `t0` immediately before `view.show()`; `exposed` is the first `isExposed()`;
  `first_total` adds the first `grabToImage()` (the RHI pipeline is created by then).
- `steady` = mean of 10 `grabToImage()` cycles (includes readback, so it is an upper bound).
- `pan60` = 60 `camera.pan_pixels(1, 0)` + two `processEvents()` each, no grab.
- `cpu10` = 10 iterations of `plot_curve()` + `world_stroke_vertices()` for the same view,
  on the CPU, no GPU; shown as total for 10 iterations and therefore an indicative cost per
  camera change. **This is the adaptive `CurvePlotter`, not the GGB interval path**; it
  measures the cost of producing world geometry, not interval semantics.
- Peak commit via `psapi.GetProcessMemoryInfo().PeakPagefileUsage`.

## Results

| expression | curves | view | exposed | first total | steady grab | pan60 | cpu10 (path+vertices) | vertices |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| `sin(x)` | 1 | 900×600 | 170 ms | 186 ms | 12.4 ms | 26.0 ms | 1.3 ms | 3,078 |
| `sin(x)` | 4 | 900×600 | 175 ms | 205 ms | 12.5 ms | 46.7 ms | 1.5 ms | 3,078 |
| `tan(x)` | 1 | 900×600 | 177 ms | 193 ms | 12.5 ms | 27.3 ms | 2.1 ms | 3,858 |
| `tan(x)` | 4 | 900×600 | 168 ms | 201 ms | 12.6 ms | 56.2 ms | 2.2 ms | 3,858 |
| `sin(1/x)` | 1 | 900×600 | 180 ms | 198 ms | 11.9 ms | 30.8 ms | 4.2 ms | 8,934 |
| `sin(1/x)` | 4 | 900×600 | 171 ms | 211 ms | 12.2 ms | 55.7 ms | 4.2 ms | 8,934 |
| `log(x)` | 1 | 900×600 | 177 ms | 196 ms | 12.2 ms | 32.9 ms | 2.3 ms | 1,650 |
| `log(x)` | 4 | 900×600 | 174 ms | 198 ms | 12.4 ms | 31.0 ms | 2.4 ms | 1,650 |
| `sin(1/x)` | 1 | 1920×1200 | 203 ms | 268 ms | 28.2 ms | 43.8 ms | 8.2 ms | 16,932 |

Peak commit at 900×600 was 286–296 MiB; at 1920×1200 it was 529 MiB.

## Decision

**Do not rewrite the interval path now.**

- Steady frame is ~12 ms at 900×600 and ~28 ms at 1920×1200, independent of expression and
  nearly independent of curve count; the interval compute path is not the dominant stage.
- Adding curves costs little steady time; the visible 4-curve effect is in pan/refresh
  (~+20–30 ms per 60 pans, still ≤1 ms/frame).
- The first-frame cost is dominated by window/QML/RHI setup (~170 ms exposed); there is no
  interval-specific 0.3–1.2 s cost in this cached-shader run.
- The CPU geometry proxy is cheap (0.13–0.42 ms per 900×600 curve; 0.82 ms at 1920 for
  `sin(1/x)`), but it is not the GGB interval algorithm. A switch would still need a
  production float64 interval evaluator, topology parity, uploads and float32/float64
  decisions; no measured win justifies that now.
- `grabToImage` includes readback, so these numbers are deliberately conservative.

Revisit P3 only if a GPU-timestamp profile shows the compute dispatch itself above a frame
budget, or if first-frame interval-specific cost grows beyond ~100 ms. In that case the
first comparison should be CPU path generation + upload, not a per-column GPU state-machine
rewrite.
