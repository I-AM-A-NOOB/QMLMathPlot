# Changelog

## 0.3.0 — 2027-01-02

This minor release supersedes the incorrectly numbered `0.2.1` patch release (identical
API; keep the older build yanked/superseded).

### Added
- Standalone `show_plot` / `show_surface` launchers and `Plot3D` / `MathPlot3DWidget`
  offscreen `to_image()` and `savefig()`.
- Optional Matplotlib hand-off (`Plot3D.to_matplotlib()`, `savefig(backend="matplotlib")`)
  with camera-orientation/FOV mapping, clipping, origin axes and z=0 grid furniture,
  wireframes and implicit meshes exported through their existing `SurfaceMesh`es; the
  `matplotlib`/`mpl` extras install the optional dependency.
- Shared Matplotlib style-sheet loading through `qmlmathplot_core.themes`, with local
  package overrides preserved.

### Fixed
- Repeated offscreen exports reuse one hidden Qt Quick host and target model, avoiding
  intermittent blank frames/QML wrapper errors when temporary `Plot3D` objects are
  destroyed between calls and lowering steady-state export time.

### Changed
- Requires `qmlmathplot-core>=0.2.0`.

## 0.2.0 — 2026-12-31

### Added
- First public release of QMLMathPlot3D with MVVM layers: Qt-free geometry modules, the
  `Plot3D`/`Camera3D`/`SceneObject` model, `SceneRenderer`/`SurfaceGeometry` view-model,
  the `Plot3DView` QML component and the `MathPlot3DWidget` QtWidgets bridge.
- Explicit, adaptive parametric and implicit (`F(x, y, z) = 0`, Marching Cubes) surfaces,
  with visible-range clipping and fixed-spacing wireframe slices.
- Analytic quadrics, planes, degenerate planar conics and 3D parametric curves, including
  rotated quadrics via principal-axis decomposition, GGB-style partial sphere visibility
  and conic/circle clipping.
- Coordinate axes, z=0 grid, ticks and labels with visible-cube axis pinning, edge
  clamping and label de-cluttering.
- Matplotlib-style themes for 3D colours, typography, grid line styles and axes.
- QtQuick3D input: orbit/pan, cursor-anchored smooth wheel zoom, smooth 16 ms keyboard
  camera control and offscreen widget rendering.
- `qmlmathplot-core` dependency for shared camera motion.

### Changed
- Package imports are lazy; importing `qmlmathplot3d` does not load Qt.
- Demo hosts live outside the package in `examples/qmlmathplot3d/`.
- Performance work: cached camera projection basis, faster Marching Cubes cell sampling,
  redundant mesh upload suppression and faster index packing.
