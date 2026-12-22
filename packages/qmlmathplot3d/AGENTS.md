# AGENTS.md — QMLMathPlot3D

Working notes for agents and contributors. Keep this file current: decisions, traps, and
"what not to retry" belong here. This is a new project; the renderer is not implemented yet.

## Identity and relationship to QMLMathPlot

- Project name: **QMLMathPlot3D** (package `qmlmathplot3d`). Chosen for consistency with
  `QMLMathPlot` / `qmlmathplot`; `QML3DPlot` was rejected because it breaks the family name
  and module naming (`qml3dplot`).
- Monorepo: this package lives in `packages/qmlmathplot3d/` of the QMLMathPlot repository.
  The 2D package lives in `packages/qmlmathplot/`; shared runtime (QSB baking, shader
  assembly, generic Qt plumbing) lives in `packages/qmlmathplot-core/` (import
  `qmlmathplot_core`). **Do not duplicate `qsb.py` or shader assembly in 3D** and do not
  make 3D depend on the 2D `qmlmathplot` package.
- It is a **new package**, not a fork of the 2D renderer. Do not copy the 2D renderer,
  camera, QML furniture or API wholesale.
- QMLMathPlot (2D) remains the working reference for project conventions: explicit
  `Program`/`ProgramSource` boundary, no SymPy in the UI process, QSB shader baking, RHI
  resource budgets, export and licence automation.

## Product scope

QMLMathPlot3D is a **mathematical 3D plotter for Qt Quick**, informed by GeoGebra's 3D view:

- explicit surfaces `z = f(x, y)`;
- parametric surfaces `(u, v) -> (x, y, z)`;
- implicit surfaces `F(x, y, z) = 0`;
- 3D curves (explicit/parametric/implicit space curves);
- orbit/orthographic camera, coordinate axes, grid, tick labels, legend/annotations later;
- live Qt Quick embedding, offscreen export, and a calculator-independent model.

Non-goals for the first milestone: general-purpose 3D engine, CSG, PBR/lighting showcase,
full GeoGebra algebra kernel, 2D API compatibility, CPU renderer.

## Technology decisions (initial; revisit after the spike)

### Renderer: custom QRhi first, QtQuick3D as a PoC/alternative

Default plan: one `QQuickRhiItem` per 3D plot, custom QRhi renderer, reusing the patterns
learned in QMLMathPlot (QSB baking, dynamic uniform buffer, pipeline budgets, offscreen
`QQuickWidget` export).

Why not QtQuick3D as the foundation:

- implicit surfaces need a per-pixel raymarch/analytic pipeline; QtQuick3D's material/scene
  model is mesh- and PBR-oriented;
- 3D curves need screen-space constant width and adaptive geometry;
- axes/ticks/export need the same coordinate and test control as 2D;
- a second scene-graph renderer would make implicit surfaces, depth and export hardest.

QtQuick3D is still worth a short side-by-side spike for **parametric mesh surfaces** if a
built-in PBR scene saves time; do not start both as production renderers. Decision gate:
implicit surface prototype, depth/transparency, line width, offscreen export and
dependency/licence cost.

### Rendering pipelines (proposed)

- `mesh`: explicit/parametric surfaces; CPU adaptive tessellation or compute displacement;
  triangle mesh with normal/depth; optional wireframe.
- `implicit`: full-screen or bounded-box fragment shader raymarching `F` with domain/pole
  guards, step budget and depth output; no triangle mesh.
- `curves`: 3D polyline/tube with screen-space stroke expansion; depth tested.
- `axes`: 3D lines + projected QML/2D labels; labels should not affect plot geometry.
- Transparency is deferred until the opaque depth paths are correct.

### Camera and coordinates

- Camera is a mathematical 3D camera (centre, yaw/pitch or quaternion, distance, perspective/
  orthographic, near/far), not a QtQuick3D `Camera` node unless the spike chooses it.
- Preserve units-per-pixel semantics where possible; a world-space point must map to screen
  through one documented projection function shared by rendering, labels and picking.
- Default home view and aspect/scale policy must be defined before rendering tests.

### Math boundary

- The core consumes plain `Program3D` data (`kind`, `glsl`, `math`, `numpy`, `args`, `error`)
  from an explicit `ProgramSource`; it never imports SymPy in the UI process.
- Suggested kinds: `surface`, `parametric_surface`, `implicit`, `curve3d`, `data3d`.
- `glsl` carries only renderer stages; CPU/numpy/math are optional and must not all be
  required (implicit has no polyline; data has no expression).
- The calculator can live in a separate process; the core must not start or restart one.

### CPU/software

- Initially **GPU-only**, with explicit `renderMode="cpu"` not provided. Do not revive a
  QPainter/Numpy 3D renderer before the GPU model is stable.
- Software Vulkan/lavapipe is a future deployment option, not a core dependency; do not
  promise it until visible-window/swapchain behaviour is verified on Windows.

## Matplotlib: concepts, not the core API

Borrow matplotlib's **concepts**:

- explicit object state (`Plot3D` / `Camera3D` / curves/surfaces / style), not a pyplot global
  state machine;
- named style sheets/themes, axes furniture, labels and export;
- a neutral export snapshot for downstream tools.

Do **not** make matplotlib a core dependency or the reference renderer:

- matplotlib 3D (`mplot3d`) does not provide GeoGebra-style implicit/raymarch/adaptive
  semantics and cannot be pixel-equivalent;
- the 2D project already learned that a second sampler style drifts from the GPU renderer;
- optional adapter only: `qmlmathplot3d.matplotlib` (lazy import) or a host-side exporter
  consuming a neutral `export_state()`. Core import must not load matplotlib.

## Licensing

- Project licence: **GPL-3.0-only**, `LICENSE` at the root.
- GeoGebra is EUPL-1.2 + upstream non-commercial notice; reference/porting requires:
  - `THIRD_PARTY_NOTICES.md` with the verbatim upstream notice and derived-file list;
  - `LICENSES/EUPL-1.2.txt`;
  - an SPDX + "modified YYYY-MM-DD" header on every derived source/shader;
  - a notice check in the publish workflow before build/upload;
  - `license-files` in `pyproject.toml` includes LICENSE, EUPL and notices.
- Use the date of the **latest modification** (not first import); "see Git history" is not a
  substitute because wheels/sdists have no `.git`.
- No GeoGebra-derived code is present in the scaffold; when the first port lands, copy
  `tools/check_notices.py` from QMLMathPlot and run `--update --date YYYY-MM-DD`.

## Repository conventions (inherit QMLMathPlot unless changed)

- Python >= 3.11, PySide6 >= 6.12, `uv` + `uv_build` 0.14 (PAX sdists required by PyPI).
- Importing the package must not import Qt or SymPy; `__init__` stays lazy.
- One QGuiApplication per process; GUI tests use a session fixture. On this machine pytest's
  faulthandler plugin has wedged GUI runs: use `uv run pytest -p no:faulthandler`.
- `QQuickWidget` for offscreen export (it owns its FBO and works offscreen with
  `WA_DontShowOnScreen`); read pixels asynchronously with `QQuickItem.grabToImage()`; drain
  queued Canvas/event work before `grabFramebuffer()`.
- Set `QSG_RHI_BACKEND` / `QT_QUICK_BACKEND` before `QGuiApplication`; `setGraphicsApi()`
  afterwards is too late.
- Shader sources are `.vert`/`.frag`/`.comp` files under
  `packages/qmlmathplot3d/src/qmlmathplot3d/shaders/` and bind through
  `qmlmathplot_core.shaderbuild.bind("qmlmathplot3d.shaders")`;
  QSB stage is chosen from the suffix; bake compute shaders with desktop GLSL variants
  (`430`/`450`) as well as `310 es`, and bump the QSB cache key when target lists change.
- Use `camera.set_view(...)`-style atomic setters when two axes/scales must be exact; do not
  assign x then y and expect both to survive a fixed-aspect re-derivation.
- Do not treat a `processEvents()`-only harness as a leak test: it does not process
  `DeferredDelete`; use a real event loop and measure commit (not only working set).

## First milestones

1. **Spike (1-2 weeks)**: same scene in custom QRhi and QtQuick3D: `z = sin(x)cos(y)`,
   implicit unit sphere, 3D helix, orbit camera, axes, PNG export. Record decision in this
   file.
2. **Core skeleton**: `Plot3D`, `Camera3D`, `Program3D`, `ProgramSource`, one mesh surface
   pipeline, `PlotView3D`, offscreen export.
3. **Implicit**: raymarch `F(x,y,z)=0` with domain/pole guards and depth; image tests against
   known spheres/cones.
4. **Curves**: 3D parametric/explicit curves with constant screen width; pan/zoom/reuse.
5. **Furniture**: 3D axes/grid + projected labels; tick policy; export parity.
6. **Only then**: transparency, picking, CPU/software, matplotlib adapter, extra surfaces.

## Traps already known from QMLMathPlot (do not re-learn)

- QSB stage is selected by file suffix (`.glsl` => vertex); compute shaders need explicit
  desktop GLSL targets for Qt's OpenGL RHI backend.
- GPU `sin`/`cos` of large arguments are unreliable on some drivers; wrap into `[0, 2π)`.
- A `processEvents()`-only leak harness does not process `DeferredDelete`, so old QML items
  appear to accumulate; the QML Connections/Canvas "leak" in QMLMathPlot was such an
  artifact. Use a real event loop before adding weak-connection workarounds. Lazily loading
  unused Canvas layers still reduces cold/steady memory.
- Global aliases / chains in QML (`property alias a: root.b.c`) fail; forward objects instead.
- Synchronous `QQuickWindow.grabWindow()` can deadlock with Python scene-graph objects.
- An old sdist from `uv_build 0.12` uses GNU tar headers; use `uv_build >= 0.14` and check
  the PAX header before publishing.
