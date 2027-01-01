# QMLMathPlot3D API and architecture (0.3.0)

This document is the layer contract for `qmlmathplot3d`. The design mirrors
 [QMLMathPlot's MVVM](api.md): a Qt-independent geometry layer, a model layer of
 QObjects, a QtQuick3D view-model, a QML view, and hosts that own parsing.
 Throughout the docs, `qmp3d` abbreviates QMLMathPlot3D and `qmp` abbreviates QMLMathPlot;
 Python package and import names remain `qmlmathplot3d` and `qmlmathplot`.

## Layers

| Layer | Modules | Qt imports | Must not depend on |
|---|---|---|---|
| Geometry | `surface`, `parametric`, `implicit`, `quadrics`, `curves`, `axes`, `meshclip` | none | PySide6, QML, SymPy |
| Theme | `themes` | none | Qt, SymPy |
| Model | `camera`, `scene` | QtCore/QtGui | QtQuick3D, QML, SymPy |
| View-model | `renderer`, `qtquick3d` | QtCore/QtGui/QtQuick3D | QML files, SymPy |
| View | `view`, `qml/Plot3DView.qml` | QML/QtQuick3D | geometry maths, SymPy |
| Launcher / export | `app`, `export`, `mpl` | QtWidgets/QtQuickWidgets (Qt path); QtGui + optional matplotlib (hand-off) | expression parsing, SymPy |
| Widget | `widget` | QtWidgets/QtQuickWidgets | expression parsing |
| Host | `examples/qmlmathplot3d/explorer_qtquick.py` | SymPy + Qt | library internals |

`import qmlmathplot3d` resolves names lazily and does not import Qt. `SurfaceGeometry` is
the only QtQuick3D object that packs meshes; `SceneRenderer` is the only object that turns
model state into QtQuick3D geometry and axis labels.

## Geometry layer

### Meshes

- `SurfaceMesh(positions, normals, indices, bounds_min, bounds_max, wire_indices=())`:
  triangles (`indices` is three per triangle). `wire_indices` optionally stores two
  indices per parameter-grid segment for an exact mesh-derived wireframe.
- `LineMesh(positions, indices, bounds_min, bounds_max)`: line segments (two indices per
  segment). No normals; `SurfaceGeometry` uploads it with
  `QQuick3DGeometry.PrimitiveType.Lines`.

The split prevents triangle and segment index conventions from being mixed at the API
boundary. `SurfaceMesh.qtquick3d_bytes(two_sided=...)` packs triangles;
`LineMesh.qtquick3d_bytes()` packs zero-normal line vertices.

### Builders and generators

- `AdaptiveSurfaceBuilder(f, x_range, y_range, *, tolerance=..., max_depth=..., min_depth=...,
  view=None, pixel_tolerance=...)`: incremental `step(time_budget_ms=...)`, `done`, `mesh()`.
- `adaptive_surface(...)`, `regular_surface(...)`.
- `ParametricSurfaceBuilder(fn, u_range, v_range, ...)`, `adaptive_parametric_surface(...)`,
  `regular_parametric_surface(...)`.
- `implicit_resolution(extents, ...)`, `implicit_surface(fn, bounds, resolution)`.
- Analytic quadrics: `sphere_mesh`, `ellipsoid_mesh`, `hyperboloid_mesh`, `cone_mesh`,
  `paraboloid_mesh`, `cylinder_mesh`, `parabolic_cylinder_mesh`, `plane_mesh`,
  `planes_mesh`, `transform_mesh`, `symmetric_eigen_3x3`.
- Curves/conics: `plot_curve3d`, `tube_mesh`, `clip_operations`, `circle_operations`,
  `ellipse_operations`, `hyperbola_operations`, `parabola_operations`, `clip_mesh`.
- Axes/furniture: `axes_meshes`, `axis_ticks_meshes`, `grid_mesh`, `axes_labels`,
  `camera_axis_layout`, `nice_range`, `bar_mesh`.
- Wireframe slicing: `wireframe_mesh(mesh)`, `uniform_wireframe_mesh(mesh, x_lines=...,
  y_lines=...)`, `implicit_wireframe_mesh(mesh, x_lines=..., y_lines=..., z_lines=...)`.
  All return `LineMesh`. The old `offset`, `both_sides` and `all_edges` options are removed;
  depth alignment belongs to the rendering layer (clip-space bias), not world geometry.

## Model layer (QtCore/QtGui only)

### `Camera3D`

Properties: `yaw`, `pitch`, `distance`, `target` (mathematical z-up coordinates),
`fov`, `viewport` (`QVector2D`), `eye`, `scene_eye`, `scene_target`, `euler_rotation`,
`clip_near`, `clip_far`, `world_per_pixel`, `axis_extents`, `axis_step`, `range`,
`home_distance`.

Signals: `orientationChanged` (yaw/pitch), `projectionChanged` (distance/target/viewport/
fov), `viewChanged` (all). Geometry rebuilds bind to `projectionChanged`; orbit only changes
orientation and never triggers surface rebuilds.

Slots: `set_viewport(w, h)`, `orbit_by(dx, dy)`, `pan_pixels(dx, dy)`, `pan_view(dx, dy)`,
`animate_orbit(yaw_delta, pitch_delta)`, `animate_pan_pixels(dx, dy)`,
`zoom_by(factor, anchor_u=0.5, anchor_v=0.5)`, `zoom_wheel(angle_delta, u, v)`,
`stop_animation()`, `reset()`, `set_view(yaw, pitch, distance, tx, ty, tz)`.

Animated moves use the shared `qmlmathplot_core.motion` critically damped spring, integrated
by elapsed time (same policy as `qmp`); `animationDuration` (ms) sets the nominal move time,
with `0` making wheel/keyboard moves immediate. Zoom interpolates `log(distance)` and derives
`target` from the fixed screen anchor on every frame, so the cursor world point stays put
during the whole animation. Direct drags call the immediate slots and cancel in-flight motion.

`curve_view()` returns the pure `CurveView3D` projection object used by geometry builders.
The model performs all camera mathematics; QML only forwards input actions.

### `SceneObject`

QObject properties: `name` (constant), `visible`, `color` (QColor), `twoSided`,
`wireframeVisible`, `wireframeOpacity`. Python mesh API: `mesh`, `wire_mesh`,
`set_mesh(SurfaceMesh | None)`, `set_wire_mesh(LineMesh | None)` with `meshChanged` and
`wireMeshChanged`. Objects live in `Plot3D.objects` (`SceneObjectListModel`, QML role
`sceneObject`).

### `Plot3D`

Properties: `camera` (constant `Camera3D`), `objects` (`SceneObjectListModel`), `theme`,
`available_themes`, `object_color`, `wire_color`, and style properties using QMLMathPlot's
snake_case convention: `background`, `grid`, `grid_color`, `grid_width`, `grid_alpha`,
`grid_style`, `axis_color`, `axis_width`, `tick_color`, `tick_width`, `tick_length`,
`text_color`, `font_size`, `tick_font_size`, `font_family`, `font_weight`,
`label_weight`, `line_width`, `color_cycle`.

Methods: `add_mesh(mesh=None, color=None, two_sided=True, name="", *, wire_mesh=None)`,
`add_object(obj)`, `remove_object(obj)`, `clear_objects()`, `set_theme(name)`,
`to_image(*, width=None, height=None, dpi=1.0, transparent=False)`,
`to_matplotlib(*, xlim=None, ylim=None, zlim=None, clip=True)`,
`savefig(path, *, backend="qt", **kwargs)`.
Theme changes update auto-coloured objects (the default colour is `object_color`); an
explicitly assigned object colour wins.

### Export

`export.render(plot, *, width=None, height=None, dpi=1.0, transparent=False)` renders the
same `Plot3DView` through a hidden `QQuickWidget` (`WA_DontShowOnScreen`) and returns a
`QImage` in device pixels. `width` / `height` default to the live viewport at its
`devicePixelRatio`; `dpi` multiplies both. Only the borrowed viewport and background are
changed and both are restored before returning; the camera orientation, target and distance
are untouched. A `QApplication` is required (a bare `QGuiApplication` raises the same clear
error as 2-D). `savefig` writes the image by suffix (Qt raster formats), or with
`backend="matplotlib"` writes the approximate mplot3d hand-off (vector formats such as
`.svg`/`.pdf` work; needs the optional `matplotlib` extra). The hand-off transfers visible
triangles and wireframes as `Poly3DCollection`/`Line3DCollection`, maps the camera orbit and
vertical FOV (`focal_length = 1 / tan(fov / 2)`) and clipping-cube limits, clips geometry to
the requested box by default (`clip=False` keeps off-box objects), and draws QMP3D-style
axes through the origin, the z=0 grid plane, ticks and labels with the scene style instead
of mplot3d's box panes. It is intentionally approximate: mplot3d uses painter sorting rather than
the QtQuick3D depth buffer, and cannot reproduce Qt lighting/projection/typography. Note
that `clip=True` matches the clipping-cube view rather than a live Qt scene whose meshes
extend beyond the visible axis range; pass `clip=False` for that case.
Implicit 3-D surfaces need no separate path: they arrive at `Plot3D` as triangle meshes
(for example from `implicit_surface`) and are exported like any other mesh.
The shared `QApplication` / paint-wait mechanics live in `qmlmathplot_core.qtapp` and
`qmlmathplot_core.offscreen`.

## View-model layer

### `SurfaceGeometry(QQuick3DGeometry)`

`SurfaceGeometry(mesh=None, parent=None, *, two_sided=False)` accepts `SurfaceMesh` or
`LineMesh`; `primitive` is inferred and exposed read-only. `set_mesh(mesh)` uploads and
switches primitive type; `set_two_sided(flag)` re-uploads triangle geometry when changed.

### `SceneRenderer(QObject)`

QML/registered view-model bound to a `Plot3D`:

- `plot`: model.
- `gridGeometry`, `axisXGeometry`, `axisYGeometry`, `axisZGeometry`,
  `tickXGeometry`, `tickYGeometry`, `tickZGeometry`: stable `SurfaceGeometry` objects.
- `labels`: projected axis/tick label dictionaries (math-to-scene mapping is done in
  `axes_labels`; QML maps scene points to screen and declutters).
- `renderObjects`: `QAbstractListModel` with roles `sceneObject`, `geometry`,
  `wireGeometry` consumed by `Repeater3D` delegates.

It listens to `plot.camera.projectionChanged` (not orbit-only changes), `plot.styleChanged`
and `plot.objects.objectsChanged`. Objects are lazily connected to mesh/wire/two-sided
signals; removed objects release their geometries.

## View layer

### `Plot3DView.qml`

Reusable QML item registered as `QmlMathPlot3D 1.0 Plot3DView`. Inject the model:

```qml
import QmlMathPlot3D 1.0
Plot3DView { plot: myPlot; anchors.fill: parent }
```

Input is forwarded to `Camera3D`: left drag orbits, right/shift drag pans, wheel zooms at
the cursor; arrow keys smoothly orbit, Shift+arrows pan like right-drag, `=`/`-` zoom,
and `Home`/`R` reset. Held keys use a 16 ms timer integrated by elapsed time (a tap is one
spring-driven step, holding adds target steps continuously). Label layout is view-layer
concern: it projects `renderer.labels` with `View3D.mapFrom3DScene`, offsets along the
projected axis normal, clamps inside the viewport and drops overlapping tick labels.
Wireframe rendering uses `qml/wire.vert`/`wire.frag` with clip-space depth bias `1e-7`.

### `MathPlot3DWidget`

`QQuickWidget` host exposing `.plot`, `.camera`, `to_image(**kwargs)` and
`savefig(path, backend="qt", **kwargs)` (also `backend="matplotlib"`); reports its size to
`camera.set_viewport`.
An injected `plot=` is host-owned and not reparented (only a default model created by the
widget belongs to it). Construct a `QApplication` first. A minimal QtWidgets host lives in
`examples/qmlmathplot3d/widget_minimal.py`.

### Standalone launchers

```python
from qmlmathplot3d import show_plot, show_surface

show_surface(lambda x, y: x * x - y * y)          # Python callable; no SymPy
widget = show_plot(plot_or_mesh, block=False)    # returns MathPlot3DWidget
```

These live in `qmlmathplot3d.app` and are script/demo conveniences, not a Matplotlib
frontend: there is no global current scene, and expressions are not parsed. `block=None`
runs the Qt event loop only when the launcher created the application; an existing host
event loop receives the widget immediately. `show_surface` defaults to a fast regular grid
and supports `adaptive=True` with `tolerance` / `max_depth`. The model stays reachable as
`widget.plot`.

## Host boundary and migration (0.1 → 0.2)

- Expression parsing/classification stays in `examples/qmlmathplot3d/explorer_qtquick.py` (SymPy).
  `show_plot` / `show_surface` accept explicit models, meshes or Python callables only; no
  parser or SymPy dependency is added to the package.
  `SurfaceExplorer` now owns only host policy and geometry generation:
  `SurfaceExplorer(plot: Plot3D | None = None, *, async_refine=False)`.
  It exposes `plot`, `sceneObject`, `camera`, expression/mode/interval controls, and
  helper `setCamera`/`setView` for deterministic tests. Axes/labels/style/wire geometry are
  no longer explorer properties; use `explorer.plot` and `explorer.sceneObject`.
- `wireframe_mesh` returns `LineMesh`; `SurfaceGeometry(primitive=...)` is gone.
- Style properties use QMLMathPlot's snake_case names on `Plot3D`; colour properties are
  `QColor`.
- `qmlmathplot3d` declares `qmlmathplot-core` for the shared camera-motion primitives
  (`qmlmathplot_core.motion`); it still has no 2D dependency and no SymPy/Matplotlib extras.
  The explorer example uses SymPy directly.
