# QMLMathPlot3D

A 3-D mathematical plotting component for Qt Quick, developed alongside
[QMLMathPlot](../../README.md). The renderer is mesh-first QtQuick3D with CPU geometry
generation; the geometry maths is pure Python and carries no Qt dependency.

## Architecture (MVVM)

| Layer | Modules | Responsibility |
|---|---|---|
| Geometry/maths (no Qt) | `surface`, `parametric`, `implicit`, `quadrics`, `curves`, `axes`, `meshclip` | Adaptive tessellation, Marching Cubes, analytic quadrics/conics, clipping, wireframe slicing, `SurfaceMesh` / `LineMesh` |
| Model (QtCore/QtGui only) | `camera.Camera3D`, `scene.Plot3D`, `scene.SceneObject` | Camera state and interaction, scene object list, theme/style properties, signals |
| View-model (QtQuick3D adapter) | `renderer.SceneRenderer`, `qtquick3d.SurfaceGeometry` | Converts model meshes to `QQuick3DGeometry`, builds axes/grid/ticks/labels, synchronises object changes |
| View (QML) | `qml/Plot3DView.qml` | `View3D`, camera, lights, models, wireframe material, label layout, pointer/keyboard input |
| QtWidgets bridge | `widget.MathPlot3DWidget` | Hosts `Plot3DView` in a `QQuickWidget` |
| Host | `examples/qmlmathplot3d/explorer_qtquick.py` | SymPy parsing/classification and adaptive rebuild policy only |

`import qmlmathplot3d` is lazy and does not import Qt. Expression parsing is intentionally
outside the library (same boundary as QMLMathPlot's `ProgramSource`).

## Python model

```python
from qmlmathplot3d import Plot3D, regular_surface, wireframe_mesh

plot = Plot3D()
mesh = regular_surface(lambda x, y: x * x - y * y, resolution=32)
obj = plot.add_mesh(mesh, name="saddle")
obj.set_wire_mesh(wireframe_mesh(mesh))
obj.wireframeVisible = True

plot.camera.yaw = 35.0
plot.camera.distance = 7.0
plot.theme = "ggplot"          # any bundled Matplotlib style sheet
```

`Plot3D` owns a `Camera3D` and an `objects` list model. `Camera3D` exposes `yaw`, `pitch`,
`distance`, `math`-coordinate `target`, viewport, scene-space `scene_eye`/`scene_target`,
and the interaction slots used by the view (`orbit_by`, `animate_orbit`, `pan_pixels`,
`animate_pan_pixels`, `pan_view`, `zoom_by`, `zoom_wheel`, `reset`). All style knobs
(`background`, `grid`, `grid_color`,
`axis_color`, `text_color`, `font_family`, `font_weight`, …) live on `Plot3D` and are shared
with `qmlmathplot3d.themes`.

## QML view

```python
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickView
from PySide6.QtCore import QUrl
from qmlmathplot3d import Plot3D, qml_component_path, register_qml_types

app = QGuiApplication([])
register_qml_types()
plot = Plot3D()
view = QQuickView()
view.setSource(QUrl.fromLocalFile(qml_component_path()))
view.rootObject().setProperty("plot", plot)
view.show()
```

or from QML (`import QmlMathPlot3D 1.0`):

```qml
Plot3DView { plot: myPlot; anchors.fill: parent }
```

The view owns no persistent camera state: `Plot3DView` binds model properties and forwards
mouse/wheel/key input to `Camera3D`. `MathPlot3DWidget` embeds the same component in
QtWidgets layouts and exposes `.plot`.

## Geometry API highlights

- `adaptive_surface` / `AdaptiveSurfaceBuilder` and `adaptive_parametric_surface` /
  `ParametricSurfaceBuilder` for adaptive meshes with `pixel_tolerance` and incremental
  `step`.
- `implicit_surface` / `implicit_resolution` for Marching Cubes level sets.
- `sphere_mesh`, `ellipsoid_mesh`, `hyperboloid_mesh`, `cone_mesh`, `paraboloid_mesh`,
  `cylinder_mesh`, `parabolic_cylinder_mesh`, `plane_mesh`, `planes_mesh`,
  `transform_mesh`, `symmetric_eigen_3x3` for analytic quadrics and planes.
- `circle_operations`, `ellipse_operations`, `hyperbola_operations`,
  `parabola_operations`, `plot_curve3d`, `tube_mesh`, `clip_operations` for 3-D curves.
- `axes_meshes`, `axis_ticks_meshes`, `grid_mesh`, `axes_labels`, `camera_axis_layout`.
- Triangle meshes are `SurfaceMesh`; line overlays are a distinct `LineMesh`.
  `SurfaceGeometry` infers the QtQuick3D primitive from the mesh type.

## Explorer

```bash
uv run python examples/qmlmathplot3d/explorer_qtquick.py
uv run python examples/qmlmathplot3d/widget_minimal.py
```

The explorer is a host demo: it parses text with SymPy, generates geometry, and injects a
`Plot3D` into `Plot3DView`. It supports explicit, implicit, parametric, curve and four
analytic conic modes, themes, wireframes and adaptive refinement.

## Launcher, QtWidgets and export

```python
from qmlmathplot3d import show_plot, show_surface

show_surface(lambda x, y: x * x - y * y)          # standalone window; no SymPy
widget = show_plot(plot_or_mesh, block=False)    # existing host: returns MathPlot3DWidget
```

`qmlmathplot3d.app` is a small script/demo launcher, not a Matplotlib frontend; `Plot3D`
and `MathPlot3DWidget.plot` remain the full customisation API. `MathPlot3DWidget` and
`Plot3D` expose `to_image()` / `savefig()` for the offscreen QtQuick3D render (raster Qt
backend), plus `Plot3D.to_matplotlib()` / `savefig(..., backend="matplotlib")` for an
optional approximate mplot3d hand-off (`.svg`/`.pdf` vector output; requires the
`matplotlib` extra). The hand-off transfers the existing triangle/line meshes, maps the
orbit angles, vertical FOV and visible box, draws axes through the origin with the z=0 grid
plane/ticks/labels, and clips to that box by default (`clip=False` keeps off-box geometry).
Implicit surfaces are exported through their meshes; it cannot reproduce QtQuick3D lighting
or depth sorting. A `QApplication` is required for widgets and Qt offscreen export;
`qmlmathplot_core.qtapp` and `qmlmathplot_core.offscreen` share the application lifecycle
and paint-wait mechanics with QMLMathPlot.

## Matplotlib-like themes

The default look keeps GeoGebra's layout — three axes through the origin and the z=0 grid
plane — while using Matplotlib colours, typography and line styles. The style sheets are
shared with the 2-D package in `qmlmathplot_core/themes/` under Matplotlib's BSD license
(`qmlmathplot_core/themes/LICENSE.matplotlib`); `qmlmathplot3d/themes/` holds local overrides.

```python
from qmlmathplot3d import themes

themes.names()        # bundled sheets, "default" first
themes.resolve("ggplot")
themes.defaults()     # package defaults before overrides
```

See [`docs/3d-api.md`](../../docs/3d-api.md) for the full layer/API reference.
