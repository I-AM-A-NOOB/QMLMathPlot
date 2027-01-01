# AGENTS.md — QMLMathPlot3D

Working notes for agents and contributors. Keep this file current: decisions, traps, and
"what not to retry" belong here. The package is at 0.2 and follows the MVVM layering below.

## Identity and relationship to QMLMathPlot

- Project name: **QMLMathPlot3D** (package `qmlmathplot3d`). Chosen for consistency with
  `QMLMathPlot` / `qmlmathplot`; `QML3DPlot` was rejected because it breaks the family name
  and module naming (`qml3dplot`).
- Monorepo: this package lives in `packages/qmlmathplot3d/` of the QMLMathPlot repository.
  The 2D package lives in `packages/qmlmathplot/`; shared runtime (QSB baking, shader
  assembly, camera-motion primitives) lives in `packages/qmlmathplot-core/` (import
  `qmlmathplot_core`). `qmlmathplot3d` depends on `qmlmathplot-core` for
  `qmlmathplot_core.motion` (the same critically damped springs as qmp) and must not depend
  on the 2D `qmlmathplot` package.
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

## Layer architecture (0.2, MVVM — keep this boundary)

- **Geometry/maths (Qt-free):** `surface`, `parametric`, `implicit`, `quadrics`, `curves`,
  `axes`, `meshclip`. `SurfaceMesh` is triangles only; `LineMesh` is segments only (see
  `SurfaceGeometry` which infers the primitive from the mesh type). Wireframe helpers return
  `LineMesh`; the old `offset`/`both_sides`/`all_edges` knobs are gone.
- **Model (QtCore/QtGui only):** `camera.Camera3D` (orbit state, viewport, smooth cursor
  zoom, `curve_view()`, axis extents), `scene.Plot3D` (camera, `SceneObject` list model,
  theme/style properties using QMLMathPlot's snake_case and `QColor`), `scene.SceneObject`
  (mesh, wire mesh, visibility/colour/two-sided/wireframe flags).
- **View-model (QtQuick3D):** `renderer.SceneRenderer` turns the model into stable
  `SurfaceGeometry` objects, axes/grid/ticks and labels, and exposes a
  `renderObjects` list model (`sceneObject`/`geometry`/`wireGeometry` roles) for
  `Repeater3D`. It listens to `camera.projectionChanged` (not orbit-only changes),
  `Plot3D.styleChanged` and `objectsChanged`. QML must bind geometry via model roles, not
  slot-returned QObjects: a QObject returned from a QML slot can lose its C++ lifetime.
- **View (QML):** `view.register_qml_types()` registers `QmlMathPlot3D 1.0` types and the
  reusable `qml/Plot3DView.qml` (`View3D`, materials, `qml/wire.vert|frag`, input, labels).
  The view owns no persistent camera state; pointer/wheel/key input calls `Camera3D` slots.
  `MathPlot3DWidget` hosts it in a QQuickWidget (create the QQuickWidget before the model
  so teardown cannot leave bindings pointing at a destroyed plot).
- **Host:** `examples/qmlmathplot3d/explorer_qtquick.py` owns SymPy parsing/classification and adaptive
  rebuild policy; it injects a `Plot3D` into `Plot3DView` and updates `SceneObject` meshes.
  No axes/camera/style/geometry objects live on the host anymore.
- **Public imports:** `qmlmathplot3d/__init__.py` is a lazy map (`import qmlmathplot3d`
  must not import PySide6 or SymPy). Package metadata declares `qmlmathplot-core` for
  `qmlmathplot_core.motion` and has no unused extras.

## Technology decisions (initial; revisit after the spike)

### Renderer: QtQuick3D mesh-first; custom QRhi only for a raymarch/compute PoC

Decision after the 2026-12-23 PoC: **QtQuick3D is the default renderer**, with GGB-style
geometry generated on the CPU and uploaded through `QQuick3DGeometry`. Custom QRhi is kept
only as a side PoC for a per-pixel raymarch implicit surface or a compute-heavy sampler; do
not maintain both as production renderers.

Why QtQuick3D now fits: GeoGebra's own 3D path is mesh-based (`DrawSurface3D` adaptive
triangles, `GeoImplicitSurface` marching cubes), so the renderer only needs triangles.
QtQuick3D supplies camera, depth, MSAA, materials, lights, shadows, culling and the
scene graph; the mathematical work stays in CPU geometry code that can be unit-tested
against GGB oracles.

PoC results (Windows, D3D11 and OpenGL, PySide6 6.12, 640x480 logical / DPR 1.5):

- `QQuick3DGeometry` works from Python: positions + normals + U16/U32 indices, bounds.
- Dynamic updates need `geometry.update()` after `setVertexData`. `markAllDirty()` and
  emitting `geometryChanged` alone produced zero pixel change in the PySide6 test;
  `update()` changed ~32.5k sampled pixels. Remember this for every mesh refresh.
- CPU mesh build (pure Python `struct` loop): N=64 ~8 ms, N=128 ~37 ms, N=256 ~89 ms;
  first grab ~23-39 ms, steady grab ~15-20 ms (grab includes readback; machine-specific).
  N=256 uses U32 indices; U16 overflows above 65,535 vertices.
- `CustomMaterial` vertex-shader displacement works on D3D11 and OpenGL for a **fixed**
  grid: upload a flat XZ grid and compute `y = f(x,z)` on the GPU (64x64 PoC: ~63k non-bg
  pixels, same as the CPU mesh). It cannot refine topology or run Marching Cubes.
- QtQuick3D exposes no general compute/indirect geometry pipeline. GPU adaptive
  subdivision or marching cubes would need a separate `QQuickRhiItem`/custom RHI pass plus
  readback or custom scene integration; not worth it for the first milestone.
- `QQuickWidget` offscreen `grabFramebuffer()` works with `View3D` (32x32 sphere/mesh PoC:
  ~30.9k non-bg pixels at 320x240), so the 2D export approach is viable.
- Coordinate trap: QtQuick3D is Y-up; our math convention is Z-up. Map math `(x,y,z)` to
  scene `(x,z,-y)` (and transform normals the same way) in the geometry adapter.
- Winding trap: wrong index winding makes the mesh invisible under the default back-face
  culling; use CCW triangles. For a height-field surface visible from both sides, generate a
  second copy with negated normals and reversed winding (`qtquick3d_bytes(two_sided=True)`)
  instead of disabling culling: with `NoCulling` both sides keep the same normal and receive
  identical lighting.
- Do not fake underside lighting with a dimmer light opposite the key light; it looks
  artificial and depends on exact light/vector conventions. Put a `DirectionalLight` under
  the `PerspectiveCamera` (a camera-following headlight) plus the fixed key. Each visible
  side then uses its own normal and stays readable as the camera orbits. QtQuick3D has no
  `AmbientLight` type.
- GPU timing note: the PoC timings include `grabToImage` readback; do not report them as
  pure GPU frame time.

Why not `CustomMaterial` as the main evaluation path: a vertex shader snippet must be a
file per expression, and it only displaces a fixed grid. CPU geometry is required for
adaptive tessellation, GGB semantics, picking and export; use GPU displacement only as a
fixed-grid optimization later.

### Rendering pipelines (proposed)

- `mesh`: explicit/parametric surfaces; CPU adaptive tessellation or compute displacement;
  triangle mesh with normal/depth; optional wireframe.
- `implicit`: CPU Marching Cubes first (GGB-aligned mesh); GGB `MarchingCube` sizes the
  grid from the visible range in screen pixels (`ceil(pixels) // 40 + 1`, cap 25), so
  zoom/translate rebuilds it over the new bounds; rotation keeps it. A raymarch fragment-shader
  prototype is a separate side PoC, not the default until it proves a clear advantage.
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
- optional adapter only: `qmlmathplot3d.mpl` (lazy import, `Plot3D.to_matplotlib()` /
  `savefig(backend="matplotlib")`) or a host-side exporter consuming a neutral
  `export_state()`. Core import must not load matplotlib.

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
- `implicit.py` ports GGB's `GeoImplicitSurface` cube numbering and 128-entry marching-cube
  table; it carries the EUPL/GPL header and is listed in both notice copies. Continue running
  `tools/check_notices.py --update/--check` for every new derived file.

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

## Adaptive surface path (implemented first slice)

`qmlmathplot3d.surface` now provides the CPU quadtree for explicit surfaces:

- 9-point cell error (4 corners, centre, 4 edge midpoints) against bilinear interpolation;
  split while `error > tolerance` up to `max_depth` (`min_depth` forces the base grid);
- a 2:1 balance pass splits leaves whose neighbour is more than one level finer;
- each leaf is a centre fan; an edge shared with a finer neighbour gets one midpoint
  (restricted quadtree stitching, so the mesh has no T-junction cracks);
- vertices are deduplicated by dyadic grid coordinates; normals use finite differences;
- `SurfaceMesh.qtquick3d_bytes()` maps math z-up `(x,y,z)` to scene y-up `(x,z,-y)` and
  emits U32 indices; `SurfaceGeometry` (lazy imported QtQuick3D module) uploads and calls
  `geometry.update()`.

Verified by `packages/qmlmathplot3d/tests/test_surface.py` (plane/min-depth, curved
refinement, edge-count watertightness, pack bounds, invalid inputs),
`examples/qmlmathplot3d/adaptive_surface.py` (640x480 QtQuick3D render, ~63k non-bg pixels) and
`examples/qmlmathplot3d/explorer_qtquick.py` (interactive controls, orbit/zoom, expression rebuild,
1350x1080 probe with ~26k non-bg pixels). The first slice is pure Python and single-threaded;
generate meshes on a worker and chunk before using large domains. Implicit marching cubes
are implemented in `implicit.py` and exposed in the explorer's implicit mode.

## Implicit surface (implemented)

`qmlmathplot3d.implicit.implicit_surface()` renders `F(x,y,z)=0` with GGB's cube
numbering and 128-entry `EDGE_TABLE` from `GeoImplicitSurface.java`. It evaluates a regular
grid, skips cells with non-finite corners, interpolates edge crossings, deduplicates edge
vertices, and stores finite-difference normals; triangle winding follows the gradient.
`resolution` is cells per axis (int or `(nx,ny,nz)`), clamped to 128. The explorer's
implicit mode uses bounds `(-3,3)^3` and a resolution control; a unit sphere at resolution
24 is about 1.2k vertices / 2.3k triangles.

## 3-D curves (implemented first slice)

`qmlmathplot3d.curves` ports the GGB `CurvePlotter`/`CurveSegmentPlotter` sampling
criteria to 3-D parametric curves: at least `max(80, width/6)` parameter divisions, the
GGB 10-pixel chord limit and 10-degree angle limit (45 degrees off screen), a 16-level
bisection budget, problem-interval bisection for undefined endpoints/midpoints (split to
`MAX_PROBLEM_BISECTIONS`, then `_shrink_to_defined` approximates GGB `getDefinedInterval`),
and an `isContinuous` max-depth jump check before turning a segment into a `MOVE_TO`.
Off-screen segments are skipped (`CurveView3D.is_segment_off_view`, 5 px clip tolerance).
Tessellation budgets match GGB's shader backend: the tube cross-section is
`CURVE_TUBE_SIDES = 8` (`EuclidianView3D.getLatitudes()`), and analytic conic sampling is
capped at `CURVE_LONGITUDE_MAX = 64` (`ManagerShaders.getLongitudeMax/Default`: circle and
ellipse use `calc_arc_longitudes` capped at 64; hyperbola and parabola use 64 samples per
branch/curve, not the old `calc_arc_longitudes * 4` up to 512).  The explorer's
`_auto_curve_t_range` is also bounded to its fallback interval (`±2π`) — like GGB's
`Curve()` command, which always carries an explicit parameter interval.  Expanding the
window with zoom was the count explosion: default helix t ∈ ±25 / 16-side tube gave 12,960
triangles, now t ∈ ±2π / 8 sides gives 4,384; hyperbola 24,128 → 2,048; parabola
8,192 → 1,024. Deep zoom no longer doubles circle longitude to 1024.

The explorer's curve mode also accepts an explicit parameter interval (`t ∈ [min, max]`
fields, `SurfaceExplorer.curveTMin`/`curveTMax` and `set_curve_range(lo, hi)`), mirroring
GGB's `Curve(..., t, tmin, tmax)`: the defaults are undefined (`None` in Python, rendered as
an empty field with the `undefined` placeholder — QVariant None reaches QML as `undefined`,
so compare against both null and undefined before `String(...)`); blank/undefined means the
bounded auto window; one undefined bound or `min >= max` is rejected without replacing the
current mesh. The QML Draw/Enter path calls
`drawInput(expression, tMin, tMax)` so validation and rebuild happen once. `plot_curve3d`
keeps its fixed `min_sample_points` and max-depth bisection budget for any explicit range,
so an explicit interval does not reintroduce zoom-dependent triangle growth; the clipping
box still trims the world-space path after sampling.
`CurveView3D` is a pure math-coordinate perspective camera used only for sampling/tube
width; `tube_mesh()` builds a camera-width-aware radial tube (parallel-transport frame,
outward winding) as a `SurfaceMesh`, so the existing `SurfaceGeometry`/`QQuick3DGeometry`
upload path renders it.  The explorer's `curve (t -> x,y,z)` mode resamples/rebuilds the
tube on zoom/resize (GGB `DrawCurve3D.updateForView`), while rotation keeps the uploaded
mesh.  For open demo curves the explorer's t range is clamped to the bounded fallback
`±2π`; the full-quality tube uses 8 sides (live preview 6).

## Axes, grid and labels

`qmlmathplot3d.axes` builds z-up math tube meshes for the three zero-centred axes, a z=0
grid plane and short perpendicular tick marks (`axis_ticks_meshes`), plus projection-label
dicts.  The layout stays GeoGebra's (axes through the origin, grid plane at z=0); only the
appearance follows Matplotlib: one neutral `axis_color`, thin strokes, perpendicular ticks,
lower-case `x`/`y`/`z` labels and neutral text colours.  The earlier GGB-style bright tick
bands along the axes were replaced; the perpendicular marks are centered on the axis and
short enough that they read as Matplotlib ticks without the old z-fighting bars.
`SceneRenderer` turns the model into stable `SurfaceGeometry` objects for axes, ticks and
the z=0 grid; `Plot3DView.qml` binds them with `PrincipledMaterial { lighting:
NoLighting }` so theme colours render exactly.  Bars use `NoCulling` so thin tubes do not
disappear on winding mistakes.  `SceneRenderer.labels` holds projected axis/tick dicts;
`Plot3DView.qml` maps them with `View3D.mapFrom3DScene` (needs `View3D.camera`; returned z
is depth, hide when <= 0).
Wireframe: the geometry helpers return a distinct `LineMesh`; `SurfaceGeometry` infers
`QQuick3DGeometry.PrimitiveType.Lines` from it and ignores `two_sided`.  Analytic quadrics
use paired-grid `wireframe_mesh`; explicit surfaces use GGB's fixed axis-step rule
(`uniform_wireframe_mesh` slices the currently displayed adaptive/regular triangles at
uniform x/y lines); general Marching-Cubes implicit surfaces use
`implicit_wireframe_mesh(mesh, x_lines=..., y_lines=..., z_lines=...)`, slicing the MC mesh
at fixed coordinate planes at the same uniform step so the result is a regular grid instead
of MC triangulation; parametric surfaces use `wireframe_mesh` (adaptive `wire_indices`).
The older leaf-boundary, normal-offset, mirrored-copy and `all_edges` variants were removed
with the 0.2 `LineMesh` API.  `SceneObject.wireframeVisible`/`wireframeOpacity` drive the
per-object overlay in `Plot3DView`; `SceneRenderer.renderObjects` exposes geometries via
`Repeater3D` roles.  The wireframe material is `qml/wire.vert`/`wire.frag` with
`depthBias: 0.0000001` (1e-7), unshaded `wire_color` (= text colour), alpha 1.0 and
`SrcAlpha`/`OneMinusSrcAlpha`.  Keep the bias near the depth-buffer precision floor (0.0005
leaked back-side lines through the surface; 5e-8..5e-7 hide a wire 0.2 world behind a
surface while covering coincident front lines).

`qml/Plot3DView.qml` projects all labels in one `axisLabelLayer` binding
(`layoutLabels()`, depends on camera/window size/labels): axis names and the origin are
placed first, tick labels next, rectangles are clamped fully inside the viewport and
overlapping tick labels are dropped (axis names/origin are never dropped).  The binding
guards on `view3d.camera` so it does not query `mapFrom3DScene` before QtQuick3D has
assigned the camera.  Probe: 520x300 at yaw=0/pitch=89 reduced 22 labels to 15, all
clamped.

`axes_meshes`, `axis_ticks_meshes` and `axes_labels` clamp each transverse zero plane
independently into the visible cube `center ± extents`; when panning moves the theoretical
axis through `(0, 0, 0)` outside the cube, the axis is pinned to the nearest face instead
of floating far away.  Ticks follow the pinned axis and extend inward at a face; the
origin label is omitted once any zero plane is outside the visible cube.  This mirrors the
2-D `PlotFurniture.qml` axis pinning (`test_axis_pins_to_the_edge_when_the_origin_is_off_screen`).

## Themes (Matplotlib style sheets)

`qmlmathplot3d.themes` maps the shared resolver in `qmlmathplot_core.themes` onto the 3-D style
properties: `names()`, `raw()`, `resolve()`, `defaults()`.  Matplotlib's own `.mplstyle` sheets are
vendored under `qmlmathplot-core/src/qmlmathplot_core/themes/` with `LICENSE.matplotlib` (the
package-local `qmlmathplot3d/themes/` holds only optional overrides); mapping covers background,
grid plane (`axes3d.grid` then `axes.grid`), grid/axis/tick colours and widths, tick length,
text/font sizes, `font.family` (generic families resolved through `font.<family>`),
`font.weight`, `axes.labelweight` (Qt 1..1000 weights applied to labels/ticks),
`lines.linewidth` and `axes.prop_cycle`.  Matplotlib has no rcParam for
surface material/alpha (only 3-D pane colours), so the surface stays a normal lit PBR
material; the QML labels/tick/axis chrome use the mapped font family and weights.  The
built-in `default` sheet resolves with `grid=True` so the GGB z=0 plane stays visible by
default; other sheets can hide it via `axes3d.grid`/`axes.grid`.
`Plot3D` exposes QMLMathPlot-style snake_case style properties (`background` QColor,
`grid`, `grid_color`, `grid_width`, `grid_alpha`, `grid_style`, `axis_color`, `axis_width`,
`tick_color`, `tick_width`, `tick_length`, `text_color`, `font_size`, `tick_font_size`,
`font_family`, `font_weight`, `label_weight`, `line_width`, `color_cycle`), plus
`theme`/`set_theme()`, `available_themes`, `object_color` and `wire_color`.  A theme switch
emits `styleChanged`; `SceneRenderer` rebuilds axes/tick/label/grid geometry and updates
QML material colours; auto-coloured `SceneObject`s follow `object_color`, explicit colours
win.  `grid_mesh(..., line_style=...)` implements `-`/`--`/`:`/`-.` with short bar dashes.
The QML scene has no per-axis X/Y/Z colours: all axes use `axis_color` and ticks
`tick_color`.

Axes/grid/labels and the surface x/y range are **camera-derived**.  GeoGebra's
`SurfaceParameter.initBorder` treats `GeoFunctionNVar` as borderless: when its parameter
min/max are NaN it substitutes the clipping cube's min/max (`getMinMax()[index]`) and uses
the axis numbering distance as the wireframe step.  So zoom/pan changes the sampled x/y
range, not just where a fixed mesh is clipped.  Our explorer calls
`camera_axis_layout(distance, fov, width, height)` to obtain x/y/z extents and the 1/2/5
tick step, samples `z=f(x,y)` over those visible x/y extents (and implicit bounds over
x/y/z), and rebuilds axes/ticks/grid/labels.  The old `domain ±` control was removed.  Yaw/
pitch stay user-controlled; there is no camera auto-fit from mesh bounds (it would feed back
into the visible range).  `SceneRenderer.labels` is the QVariant list bound by the QML
Repeater.

GeoGebra 3D axis behaviour (`EuclidianView3D.viewChangedOwnDrawables` /
`DrawAxis3D` / `EuclidianView.setAxesIntervals`):

- zoom/translate recompute the clipping-cube min/max from viewport half-size divided by
  x/y/z scales (`DrawClippingCube3D.doUpdateMinMax`); each axis draws that visible extent;
- the zero planes of an axis are clamped independently to the visible cube faces (see the
  axis-pinning note above), keeping axes/ticks/labels inside the visible range while
  panning;
- the major tick interval is `maxPix = 100` -> `units = 100 / scale` rounded down to
  1/2/5 * 10^n (so roughly 50-100 px between labels);
- pure rotation does not change the axis min/max/tick interval; `updateAxesDecoration`
  only recomputes label offsets from the projected axis direction.

Our explorer uses `camera_axis_layout(distance, fov, width, height)` to derive per-axis
extents (`x/y` from viewport width, `z` from height) and the 1/2/5 step from the camera
distance; `axes_labels(..., step=...)` now labels every major tick. Zooming in/out changes
axis extent/ticks; orbit keeps them and lets the projected labels move.

Camera-aware sampling: `adaptive_surface(..., view=CurveView3D, pixel_tolerance=…)` measures
screen-space deviation instead of world z error; zooming in refines, zooming out coarsens.
`Camera3D` owns the camera state and emits `projectionChanged` only when distance,
target or viewport change; `orientationChanged` covers orbit.  `Plot3DView` forwards
interaction to camera slots; the explorer host listens to `projectionChanged`, rebuilds a
24x24 regular preview live and restarts a 30 ms single-shot settle timer.  Settling runs
full adaptive refinement when `async_refine=True` (`_start_refinement` / 1 ms chunk timer)
or a synchronous rebuild otherwise.  Rotation keeps the mesh; axes/labels move via QML
camera bindings.  `SurfaceExplorer.setCamera`/`setView(..., interactive=...)` remain host/
test helpers that set `Plot3D.camera` under a suspension flag and apply the same policy.
Parsed Python callables are cached per expression/mode.  The full Python tessellation is
~17 ms for the default surface after caching `CurveView3D`'s projection basis/focal;
`implicit_surface` uses flat corner indices and builds tuples only for surface cells
(~30 ms for the default 25^3 sphere).  Geometry remains CPU-bound, not upload-bound.

P0/P1 measurements (this machine, default explorer): regular live rebuild <1.2 ms
(surface ~0.9 ms, analytic implicit ~0.2 ms, circle ~0.6 ms, curve ~2.9 ms, parametric
~4.8 ms); settled async default refine adds ~11 ms over the 4 ms chunks.  Do **not**
throttle live preview rebuilds below the camera update rate: a 30 Hz cap (`0.033 s`)
made surface edges step while the camera and axes moved at 60 Hz (visible zoom/pan
jitter).  Live preview now rebuilds on every `projectionChanged`; only the final adaptive
refinement is debounced by the 30 ms settle timer.  `SurfaceGeometry` skips identical
mesh/two-sided uploads, and `SceneObject.set_mesh(..., two_sided=...)` / `SceneRenderer`
update both atomically (100 duplicate `set_mesh` calls: ~71 ms → 0.04 ms).  U32 index
packing uses `array('I')` with a little-endian guard; 64×64 mesh packing improved
~1.10 → 0.92 ms (one-sided) and ~3.60 → 3.45 ms (two-sided).  Do not add GPU
compute/readback for this: no per-frame GPU→CPU round trip exists in the current
CPU-mesh + QtQuick3D path.

## Status at 0.2

- **Implemented:** QtQuick3D mesh-first rendering; CPU adaptive explicit/parametric
  surfaces; Marching Cubes implicit surfaces; analytic quadrics, rotated quadrics and
  planes; 3-D curves and four analytic conics; clipping-cube clipping; fixed-parameter
  wireframes; Matplotlib theme system; MVVM model (`Plot3D`, `Camera3D`, `SceneObject`),
  `SceneRenderer` view-model, reusable `Plot3DView`, `MathPlot3DWidget`, and the explorer
  host. Expression parsing and adaptive rebuild policy stay in the host (SymPy).
- **Not in scope yet:** offscreen 3D export, picking, CPU/software renderer, transparency,
  a standalone calculator/Program3D protocol (the model consumes meshes directly).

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

## Adaptive error criterion

- The cell error must be measured against the **triangulated centre-fan surface**, not a
  bilinear patch. `x*y` is exactly bilinear, so a bilinear test never refines it even though
  the rendered triangles have large saddle error; the 3D explorer verifies this case.
- Defaults for `adaptive_surface`/the explorer are `tolerance=0.01`, `max_depth=7`; the
  explorer slider still allows `0.005` for finer grids.


Adaptive surface refinement is incremental: `AdaptiveSurfaceBuilder` starts with a small
root mesh at `min_depth` and `step(time_budget_ms=...)` processes a bounded number of
quadtree leaves per call; `mesh()` can be called after any step to upload the current
partial mesh.  It remains available for hosts that can tolerate per-frame partial meshes;
the bundled explorer defers the rebuild until the gesture settles to avoid zoom jitter.


Camera/range alignment with GeoGebra: `camera_axis_layout` uses the medium clipping-cube
reduction, so the horizontal (math x/y) plane's projected diagonal equals the viewport
width; z follows the viewport height.  Rotation only changes the camera (the existing
adaptive mesh is kept); zoom/resize changes the visible range and rebuilds the mesh at the
same target tolerance after the gesture settles (no lowered LOD).


Explorer zoom accumulates wheel targets into `targetDistance` and approaches it in a
16 ms timer (`distance += delta * 0.28`, ~200 ms to 95%).  Restarting a `NumberAnimation`
on every wheel event stuttered fast zooms.  The live camera timer at 16 ms updates the
clipping range/axes/grid/labels and a regular preview surface; rotation never rebuilds the
mesh.  After the zoom settles the adaptive surface (or curve tube) is rebuilt once at the
new visible range.  With GGB's visible-range clipping the surface fills the visible x/y
region at every zoom; zooming changes the sampled function detail, not the screen footprint.

## GeoGebra special-shape paths (do not send everything through Marching Cubes)

GGB's 3D view classifies quadratic objects before choosing a plotter:

- **Conics** (`GeoConic3D` -> `DrawConic3D`): circle / ellipse / hyperbola / parabola.
  Circles use `PlotterBrush.calcArcLongitudesNeeded` and, when the circle is only partly
  visible, draw the visible angular arc.  Our `curves.py` ports the longitude formula
  (`calc_arc_longitudes`) capped at GGB's shader-backend `CURVE_LONGITUDE_MAX = 64`, and
  `circle_operations` / `ellipse_operations`; hyperbola/parabola use GGB's 64 samples.
  `circle_operations` / `ellipse_operations` accept `bounds_min` / `bounds_max` and port
  `DrawConic3D.calcVisibleAngles`: when the conic center's in-plane projection is outside
  the clipping-cube sphere (`sqrt(w²+h²+d²)/2`), only the wedge facing the cube center is
  generated (ellipse half-width dilated by `eMax/eMin`); circle longitude uses GGB's
  `calcArcLongitudesNeeded(radius, alpha, scale)` overload. The explorer passes its cube
  bounds, then `clip_operations` cuts the remainder, like GGB's global clip planes.
- **Quadrics** (`GeoQuadric3D` -> `DrawQuadric3D`): sphere, ellipsoid, hyperboloids,
  paraboloids, cone, cylinder, planes.  Sphere/ellipsoid use analytic longitude/latitude meshes with
  `PlotterSurface.calcSphereLongitudesNeeded`, so they stay round under zoom instead of
  showing Marching-Cubes facets.  Our `quadrics.py` ports that longitude rule, analytic
  sphere/ellipsoid meshes and the other analytic quadrics; the explorer's implicit mode
  classifies them in the host-side SymPy parser, including rotated forms via principal-axis
  decomposition (see below).
- **Sphere partial visibility**: `sphere_mesh(..., bounds_min=..., bounds_max=...)` ports
  GGB `DrawQuadric3D.checkSphereVisible` + `PlotterSurface.drawSphere` windowing. The
  explorer routes equal-radius ellipsoids to `sphere_mesh` with the visible box; a sphere
  outside the cube's bounding sphere draws only the visible longitude arc/latitude rows,
  and a sphere whose surface cannot meet the cube is empty. GGB draws ellipsoids in full,
  so non-spherical ellipsoids keep the full mesh and are trimmed by `clip_mesh`.
- **Rotated quadrics**: `symmetric_eigen_3x3` (in `quadrics.py`) diagonalizes the
  quadratic form; the explorer's `_general_quadric` builds principal-axis canonical
  descriptors and appends the right-handed rotation. `_rotated_quadric_mesh` projects the
  clipping cube into the local frame, runs the existing canonical generator at `axis=2`
  (local center 0) with those local bounds, then `transform_mesh` rotates/translates
  positions and normals; the existing world-space `clip_mesh` trims the result. Handles
  rotated ellipsoids, one/two-sheet hyperboloids, cones, elliptic/hyperbolic paraboloids,
  elliptic/hyperbolic cylinders and parabolic cylinders. Axis-aligned descriptors keep
  their old tuple shapes; rotated descriptors append `(e0, e1, e2)` as the last item.
- **Degenerate planes**: first-degree level sets and rank-0/rank-1/rank-2 degenerate
  quadrics (`x+y+z=1`, `x^2-1=0`, `x^2-y^2=0`, `x*y=0`) are classified as
  `("planes", ((point, normal), ...))` and rendered by `quadrics.plane_mesh` /
  `planes_mesh`.  `plane_mesh` builds a large in-plane quad and clips it with `clip_mesh`;
  no-real roots return an empty plane descriptor instead of falling through to Marching
  Cubes. Do not route a recognised sphere/ellipsoid through `implicit_surface` again.
- **Explicit surfaces / curves**: `DrawSurface3D` adaptive tessellation and `DrawCurve3D`
  adaptive `CurvePlotter`; `DrawImplicitSurface3D` uses CPU Marching Cubes.

## Explorer controls and unbounded zoom

- Left drag orbits; Shift+left or right drag pans (content follows the mouse); wheel zooms
  anchored at the cursor in `Camera3D`; `=`/`-` zoom around the target; arrow keys smoothly
  orbit the view and Shift+arrows pan like right-drag (content follows the cursor); Home/R
  reset. Animated moves use `qmlmathplot_core.motion` critically damped springs, integrated
  by elapsed time on the camera's 16 ms timer; `animationDuration` (ms) maps to the spring
  smooth time, `0` makes moves immediate. Zoom integrates `log(distance)` and derives the
  target from a fixed screen anchor every frame so the cursor stays on the same world point.
  Held keys add target steps on the 16 ms view timer (diagonal-normalized, opposite keys
  cancel); direct drags call the immediate slots and clear the springs.
- Zoom has no GGB-style 2.5..30 clamp. Extreme zooms intentionally leave the adaptive
  surface undersampled; `clipNear/clipFar` and axis/tick tube radii scale with distance.
- The pan target is stored in mathematical z-up coordinates on `Camera3D.target`; the
  QtQuick3D scene mapping `(X,Y,Z) = (x,z,-y)` is provided by `Camera3D.scene_eye` /
  `scene_target`. The explorer's `setView` test helper accepts the old scene-space triple
  `(X,Y,Z)` and converts it, while `Camera3D.set_view` takes math `(x,y,z)`.
- Axis/grid/labels and surface sampling ranges follow the pan target; the analytic
  ellipsoid stays world-fixed (only its camera target moves).

## Analytic quadrics

- Spheres/ellipsoids, one-/two-sheet hyperboloids, cones, elliptic/hyperbolic
  paraboloids, elliptic/hyperbolic cylinders and parabolic cylinders use analytic
  parametric meshes (GGB ``DrawQuadric3D`` families), not Marching Cubes.
- The demo host classifies first- and second-degree expressions, including rotated
  quadrics (principal-axis decomposition) and degenerate planes (`("planes", ...)`).
- Longitude follows GGB's ``calcSphereLongitudesNeeded`` screen-size rule; live zoom uses
  a lower fixed longitude and full analytic resolution is rebuilt when the gesture stops.

## Parametric surfaces

`qmlmathplot3d.parametric` implements adaptive CPU tessellation for
`(u, v) -> (x, y, z)` surfaces over an explicit parameter rectangle, mirroring GGB's
`Surface(u, v, ...)` interval contract:

- `ParametricSurfaceBuilder` uses the same dyadic quadtree/centre-fan helpers as the
  explicit surface path, with screen-space error against the current triangle fan;
  `adaptive_parametric_surface` runs it to completion and `regular_parametric_surface`
  provides the cheap fixed-grid live preview.
- Normals are finite-difference `∂r/∂u × ∂r/∂v` with a one-sided fallback for singular
  parameterisations (sphere poles); invalid parameter points are skipped as holes.
- The explorer's `parametric` mode parses `x(u,v), y(u,v), z(u,v)` in the host and lets
  the user set optional `u`/`v` intervals (blank means the default `±π`), using the same
  atomic Draw validation pattern as curves. Live zoom uses the regular preview, settled
  rebuilds use the asynchronous 4 ms-budget builder, and wireframe uses the adaptive mesh
  boundary indices (`wireframe_mesh`). `regular_parametric_surface` and the adaptive
  builder are exported from `qmlmathplot3d`.

## Analytic conics

- Circles, ellipses, hyperbolas and parabolas use GGB's analytic conic parameterisation
  (`DrawConic3D`: ``calcArcLongitudesNeeded`` / `hyperbolaBranch` / `parabola`) rather
  than adaptive curve sampling.
- Hyperbola/parabola parameter ranges come from the clipping box projection along the
  transverse/eigen direction, then the operations are clipped with `clip_operations`.
- The explorer exposes circle, ellipse (``a, b``), hyperbola (``a, b``) and parabola
  (``p``) modes; ellipse uses the same analytic path and `clip_operations` clipping.

## Launchers, widget and offscreen export

- `qmlmathplot3d.app.show_plot(plot_or_mesh)` and `show_surface(fn)` are thin standalone
  window launchers (no global current scene; no expression parser / SymPy). `show_surface`
  accepts an ordinary Python callable, uses `regular_surface` by default and
  `adaptive_surface` with `adaptive=True`.
- `MathPlot3DWidget(plot=...)` does not reparent an injected model (matches 2-D
  `MathPlotWidget`); only a default model created by the widget is parented to it.
- `Plot3D.to_image/savefig` and `MathPlot3DWidget.to_image/savefig` (in `export.render`)
  use one process-wide hidden `QQuickWidget` and long-lived target `Plot3D`, copying each
  caller's style, camera, objects, meshes and wireframes into it (the PySide6 wrapper
  rationale is 2-D AGENTS item 83); the shared
  `qmlmathplot_core.offscreen.grab_quick_widget` waits/grab; the caller's camera and
  background are untouched. QtQuick3D renders in the hidden quick widget on this setup
  (verified), including `transparent=True` (alpha 0). `backend="matplotlib"` uses the
  optional `mpl.py` hand-off: visible `SurfaceMesh`/`LineMesh` geometry becomes
  `Poly3DCollection`/`Line3DCollection`, clipped to the camera/requested box by default,
  with camera orbit/vertical FOV/limits/style mapped to mplot3d (`focal_length =
  1 / tan(fov / 2)`). mplot3d's own box panes are disabled; origin axes, the z=0 grid plane,
  ticks and labels are drawn with `Line3DCollection` + `axes.text` from the same
  `axes.py` layout helpers as the live view. It is approximate (painter sorting, no Qt
  lighting) and lazy-imports matplotlib. `clip=True` matches the clipping-cube view;
  `clip=False` matches a live Qt scene whose meshes extend beyond the box. Implicit 3-D
  surfaces are already meshes and need no special branch.
- `qmlmathplot_core.qtapp.ensure_app/launch_window/require_widget_app` unify the
  `QApplication` lifecycle across both packages. Export still refuses a bare
  `QGuiApplication` before constructing a QWidget (Qt would abort).
- `examples/qmlmathplot3d/widget_minimal.py` is the minimal QtWidgets host demo.

## Clipping cube

- `meshclip.clip_mesh()` applies GGB's clipping-cube idea to analytic quadric meshes
  (Sutherland-Hodgman per triangle, interpolating normals). It is a fast no-op when all
  vertices are already inside; the explorer clips analytic quadrics to the visible box.
- Curve/conic paths use `clip_operations` on the same box before tube generation.
- Explicit `z=f(x,y)` meshes are clipped to the same visible cube in both the live
  `_rebuild()` path and the settled `_refine_step()` path. The settled path runs
  `AdaptiveSurfaceBuilder.mesh()` asynchronously and bypasses `_rebuild()`, so clipping only
  in `_rebuild()` made z clipping appear to work while dragging and disappear at rest.
  The explorer hides the z=0 grid when the panned z range no longer contains z=0; axis
  line/tick/label pinning is unchanged.

