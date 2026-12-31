# API design — an infinite canvas on Qt

Status: **decided**; supersedes the earlier `Figure`/`Axes` framing of this document: those
exist to serve a *bounded canvas with subplots*, and QMLMathPlot has neither.

**0.7 update:** the current documentation is [index.md](index.md),
[architecture.md](architecture.md) and [api.md](api.md); this page is the original design
rationale. The 0.7 notes: the core consumes `Program` from an explicit, synchronous `ProgramSource`
(`Plot(program_source=...)`) and owns no process and no text parser; `add_program()` and
`add_points()` need no source. The `Figure`/`Axes`/`pyplot` facade and `Plot.to_sympy()` were
removed in 0.6, and the matplotlib hand-off now samples `Program.numpy` (no SymPy). Sections
that still describe the facade are historical.

**Implemented** (see the build order): §2–§7 — `Plot` / `Camera` / `Curve` / `CurveListModel`,
multiple curves, grid, axes, ticks, titles, the theme system (§7b) — and §9, the export
including the matplotlib hand-off.
**Not implemented yet**: §8 annotations and `underlay`/`overlay`, plus the rest of the gap list
in §11.2 (the vector-output row left it when the hand-off landed) (which is the honest comparison against Matplotlib — verified by grepping the code, not
recalled). Everything else in this document is the plan of record, not a description of the
current code.

---

## 1. What this thing actually is

Three facts decide the whole design, and none of them matches Matplotlib's model:

1. **The canvas is infinite.** There is no figure rectangle, no inches, no dpi-bounded page.
   The state is *where you are looking*, not *what the picture contains*.
2. **One view per widget, and the widget keeps changing size.** There are no subplots and no
   axes boxes: several panels are several `Plot` objects in a Qt layout. The visible range is
   therefore a *consequence* of the camera and the current size — never a stored promise.
3. **Artists are shaders.** A curve is an expression evaluated per pixel; the grid is a
   shader; text and vector furniture are QML. There is no artist list to rasterise.

So the model is a **camera on an infinite canvas**, and the Matplotlib flavour is kept only
where it is vocabulary rather than mechanism (§10).

## 2. Object model

```mermaid
graph TD
    P[Plot] -->|camera| C["Camera: centre + units/px + aspect"]
    P -->|curves| L["CurveListModel (QAbstractListModel)"]
    P -->|annotations| N["AnnotationListModel"]
    P -->|grid / tick settings| G[Plot properties]
    L --> L1["Curve: expression, color, lineWidth, visible, label, error"]
    N --> N1["Annotation: text, xy, xytext, arrow, color"]
    Q["PlotView.qml"] -->|binds| P
    Q --> Q1["grid ShaderEffect (static, baked once)"]
    Q --> Q2["Repeater over curves -> one ShaderEffect per curve"]
    Q --> Q3["Canvas/Text: ticks, labels, title"]
    Q --> Q4["Repeater over annotations"]
    Q --> Q5["underlay / overlay default properties (arbitrary QML)"]
```

`Plot` is a plain `QObject` (no widget, no window): the same plot can be shown in a
`QQuickView`, embedded through `MathPlotWidget`, or rendered offscreen for an export. The
model owns state; `PlotView.qml` owns pixels.

**Why a camera and not limits.** A camera stores `(centre, units-per-pixel, aspect)` — three
numbers that do not depend on the widget at all. The visible range is *derived* from the
camera and the item's own size, which is exactly what an infinite canvas needs:

* resizing shows more or less canvas **at the same zoom** — the natural camera behaviour, not
  a special rule (an earlier limits-based design needed a "keep the scale" patch plus three
  ordering fixes for the same effect);
* the shader derives its mapping from the camera plus its own size, so nothing depends on a
  size report arriving in the right order;
* an export is "render this canvas region at this pixel size", which is the same operation
  with different arguments.

## 3. Python API

```python
from qmlmathplot import Plot

plot = Plot()                          # the canvas + its artists
cam = plot.camera
cam.centre = (0.0, 0.0)                # world coordinates at the middle of the view
cam.zoom = 0.0133                      # world units per pixel on x
cam.aspect = 1.0                       # positive; x scale / y scale (1.0 = square units)
cam.set_view(0.0, 0.0, 0.0133, 0.00667)   # both scales at once
cam.xlim = (-6.0, 6.0)                 # assigning one axis re-derives the other

plot.xlim, plot.ylim = (-6.0, 6.0), (-2.0, 2.0)     # same, forwarded for ergonomics
plot.grid = True
plot.grid_color = "#2a2a3a"
plot.title = "sin(1/x)"
plot.ticks = "auto"                    # "auto" | [(pos, "label"), ...] | None

c1 = plot.add_curve("sin(1/x)", color="#33ccff", line_width=1.5, label="sin(1/x)")
c2 = plot.add_curve("tan(x)", color="#ff8866", label="tan")
c1.expression = "sin(2/x)"             # one signal -> re-bake -> QML swaps the shader
c2.visible = False
plot.remove_curve(c2)

ann = plot.annotate("pole", xy=(0.0, 0.0), xytext=(24, -18), arrow=True)

plot.save_image("out.png", xlim=(-1, 1), ylim=(-1, 1), width=1200, height=400)
img = plot.to_image(width=800, height=600)          # -> QImage

# plt-flavoured one-liner for scripts and notebooks (module-level, no global state):
qmlmathplot.quickplot("sin(1/x)", xlim=(-1, 1), ylim=(-1, 1))
```

Every setter is a Qt `Property` with a `notify` signal, so the same calls work from QML, from
a Qt Designer slot or from a `QTimer`:

```python
QTimer.singleShot(1000, lambda: setattr(c1, "expression", "sin(3/x)"))
```

## 4. QML surface

```qml
import QmlMathPlot 2.0

PlotView {
    plot: myPlot                     // inject the model (or let it create one)
    anchors.fill: parent
    underlay: Item { }               // below the curves; mapToScreen() available
    overlay: Item { }                // above everything (legends, readouts, badges)
}
```

`PlotView` exposes `mapToScreen(x, y)` and `mapFromScreen(point)` so any QML element can sit
at world coordinates without re-deriving the transform. Without an injected `plot` the
component creates an empty one; a curve needs a host-injected Plot with a ProgramSource,
so the reusable component has no hidden artist. The implementation is split into
`PlotCurves.qml` (shader passes), `PlotFurniture.qml` (grid, axes, ticks, title, labels) and
`PlotInput.qml` (mouse/wheel/touch); `PlotView.qml` owns the model injection, the camera
mapping and keyboard focus.

## 5. The Qt contract (what makes runtime changes free)

| Object | Property | Type | Notify | Effect |
|---|---|---|---|---|
| `Plot` | `camera` | `Camera*` | `cameraChanged` | rebind the view |
| | `curves` | `CurveListModel*` | model signals | `Repeater` adds/removes one ShaderEffect |
| | `annotations` | `AnnotationListModel*` | model signals | `Repeater` adds/removes one Item |
| | `xlim`, `ylim` | `QVector2D` | forwarded from `camera` | convenience; keeps the aspect ratio |
| | `grid`, `gridColor`, `gridWidth` | `bool`, `QColor`, `double` | `gridChanged` | grid shader uniforms only |
| | `ticks` | `QVariant` | `ticksChanged` | tick positions + labels |
| | `title` | `QString` | `titleChanged` | text item |
| `Camera` | `centre` | `QVector2D` | `viewChanged` | everything that reads the view |
| | `zoom` | `double` (units/px) | `viewChanged` | idem |
| | `aspect` | `float` (default `1.0`) | `aspectChanged` | x scale / y scale |
| | `xlim`, `ylim` | `QVector2D` | `viewChanged` | derived get/set onto the camera |
| `Curve` | `expression` | `QString` | `expressionChanged` → `shadersChanged` | re-bake (cached), swap `.qsb` |
| | `color`, `lineWidth` | `QColor`, `double` | `styleChanged` | shader uniforms |
| | `visible`, `label` | `bool`, `QString` | `visibleChanged`, `labelChanged` | Repeater visibility; host legend |
| | `error` | `QString` | `errorChanged` | red text; the previous shader stays |
| `Annotation` | `text`, `xy`, `xytext`, `arrow`, `color` | … | `changed` | that one item |

Rules: setters are idempotent and emit only on a real change; a failed expression keeps the
last working shader and fills `error` (never a blank plot); the bake is cached by source hash,
so re-setting the same expression is free. The **initial** construction bakes synchronously, so
a new `Curve` always has shaders. Later `expression` assignments generate GLSL on the calling
thread (microseconds) and run qsb on Qt's thread pool; the result is applied only if its
generation is still current, so a fast second edit discards the first. A cache miss costs about
126 ms off the GUI thread, and a failed or pending bake keeps the previous shaders and `expr`.

The cache lives in `tempfile.gettempdir()/qmlmathplot-qsb` (overridable with
`QMLMATHPLOT_QSB_CACHE`). It is maintained automatically: the first bake in a process and at
most once a minute afterwards removes entries older than 30 days, prunes the LRU tail to 75%
of a 32 MiB cap (override with `QMLMATHPLOT_QSB_CACHE_MB`), and deletes interrupted-bake
sources/temps older than an hour. `qmlmathplot.cache_info()`, `clear_cache()` and `prune_cache()`
are the explicit equivalents; unrelated files in the directory are never touched.

## 6. Curves (many of them)

* One `ShaderEffect` per curve, produced by a `Repeater` over `CurveListModel`. Each pass is
  independent: its own expression, colour, width, visibility, bake.
* Cost: **one full-screen fragment pass per visible curve** (the per-pixel work of the README
  times the number of curves). Per-pixel gating keeps each pass cheap where nothing is drawn,
  but the pass is not free, so `visible` is the intended lever; "merge N curves into one
  generated shader" is the documented optimisation if a figure needs many at once (it costs a
  re-bake per curve-count change and a fixed maximum N).
* The 1-D stroke samples **14 points over ±2 columns** in the live view and in exports. An
  earlier interaction mode halved the sample count while dragging, but it was visible as a
  quality change and was removed. Anti-aliasing is the analytic coverage ramp, not the sample
  count. Measured tuning: 8 samples overfills `sin(1/x)` and breaks the `log` descent, 12 still
  overfills slightly, 14 passes the render suite.
* A conservative interval over the ±2-column sample window rejects a pixel before the sample
  loop when its `y` is farther than the stroke radius from that window's range. It is not a
  column cache: each row still evaluates the same samples; it only removes background work.
  The wider stroke-footprint interval is likewise evaluated only for an empty column, so the
  common path pays two interval evaluations (`wide`, `own`) rather than three.
* **Data series are a different artist.** `plot(x, y)` with arrays is a QML-geometry polyline
  (a `Shape`), not a shader — finite data has no aliasing problem and does not need the
  per-pixel machinery. `add_series(x, y)` is reserved for it so `add_curve` never has to
  pretend to accept arrays and silently change how the curve is drawn.

## 6b. Implicit curves (`F(x, y) = 0`) — implemented

`add_curve` routes by the expression's free symbols — `{x}` (or none) to the 1-D stroke,
`{x, y}` to the level set, anything else raises ("must be substituted first") — and
`add_implicit(...)` forces the level-set artist. Assignment re-routes the same curve, so the
explorers' text field and `MathPlotWidget.expression` turn `sin(x)` into a circle in place.

A sympy `Eq(lhs, rhs)` is normalized to `lhs - rhs` and treated as a level set **regardless of
its free symbols**: `Eq(x**2, 1)` is the pair of vertical lines, not the function
`y = x**2 - 1`. The canonical `expression` string keeps the `Eq(...)` form; `expr` is the
normalized difference used by the shader and the hand-off. `add_curve(Eq(...))` keeps the
ordinary `Curve` class so a later assignment can re-route it; `add_implicit(Eq(...))` is an
`ImplicitCurve`.

The renderer is unusually well suited to this: the coverage is the *same* idea as the 1-D
stroke, one dimension up.

```glsl
F       = <the expression>            // one evaluation
Fx, Fy  = <sympy derivatives>         // inlined by the generator, exactly like DF today
gx      = Fx * spanx / size.x         // |grad F| per pixel, axis by axis
gy      = Fy * spany / size.y
d       = abs(F) / sqrt(gx*gx + gy*gy)   // distance to the level set, in pixels
cov     = clamp(lineWidth/2 + 0.5 - d, 0, 1)
```

Measured after implementing it (900x900 device pixels, one world unit = 225 px, the unit circle
in a [-2, 2]² view): the centre column lights rows 223..676 — the geometry says 225 and 675, i.e.
the crossings at ±1/4 of the height — the middle 9x9 block is blank, the extent is 223..676 on
both axes, and the stroke width by the coverage integral (AGENTS item 24's method) is
**3.00 / 2.96 / 3.00 / 2.96** device pixels at 0°/45°/90°/135° for a nominal 3.0, a spread of
0.04.

Before this, `x**2+y**2-1` went to the 1-D renderer, where `y` is the *pixel's* coordinate, so it
stroked the solution set of `y = F(x, y)` — a different conic. That is exactly what the
maintainer reported: centres at y = 1/2, 3/2 and −3/2 for `x**2+y**2-1`, `(x**2)/4+(y**2)/3-1`
and `(x**2)/4-(y**2)/3-1`, which are the y-vertices `-b/(2a)` of `y - F = 0` (AGENTS item 41).

**Cheap**: the shader (three inlined expressions, about ten lines), the API
(`add_implicit("x**2 + y**2 - 1")`, taking a string or an `Expr` like `add_curve`), and
everything around it — camera, themes, export, QML — is already artist-agnostic.

**Where the work is**:

* **Thin features and multiple sheets** — the 2-D analogue of the envelope band. One pixel can be
  crossed by several branches (`F = sin(1/(x*x + y*y))`), and the first-order `|F|/|grad F|`
  cannot see them; an honest answer needs several samples per pixel plus a spread test, i.e. a
  two-dimensional version of the 1-D criteria (a2)/(d).
* **Domain and poles in 2-D** — a pole is a curve rather than a point, and
  `|F|/|grad F|` is a pseudo-zero at both a pole and a diverging domain boundary. The renderer
  keeps the sympy domain predicate (guarded *before* evaluating, since `log(negative)` returns
  finite garbage on this driver) and **certifies** the first-order distance with two damped
  Newton steps onto the level set: only a converged residual
  (`|F| <= 0.25·R·|grad F|`) and a bounded step are accepted, and the coverage uses the
  distance to the projected point. Outside the domain the projection starts from the nearest
  in-domain sample (8 directions × 3 radii), so the domain clips the *curve*, not the stroke —
  the old dark boundary strip is gone, and a curve approaching the boundary keeps its width.
  A `POLE(x, y)` factor (e.g. `cos(y)` for `tan(y)`) rejects a normal probe that crosses a
  singularity, so the asymptote is not painted. Both mechanisms are symbol-free.
* **Cost** — three evaluations per pixel, plus two Newton iterations (`F` + two partials each)
  inside the stroke-width candidate band; the 8×3 outside search only runs for pixels outside
  the domain. Still cheap next to the 1-D stroke's 1 + 8 + 16, but a bigger shader, since
  `Fx`/`Fy` are inlined the way `DF` is.

Against Matplotlib: it has no first-class implicit plotter — `contour(X, Y, Z, levels=[0])` on a
sampled grid is the idiom, grid-resolution limited but **vector** output. Ours would be
resolution-independent with analytic antialiasing, and raster-only (the §9 hand-off is the
vector route).

## 7. The camera, ticks and grid

* `zoom` is the x scale (world units per pixel); `aspect` is the x scale divided by the y
  scale. Together they give the two scales; `aspect` is always a positive number and defaults
  to `1.0` (square units).
* `xlim` / `ylim` are *derived* from the camera and the current size, and assigning them
  moves the camera. What an app reads is always what is on screen (the camera is the single
  source of truth, so no second hidden range exists).
* Changing `aspect` **reduces the zoom if necessary so nothing that was visible disappears**
  (expand, never crop) and keeps the centre.
* Panning/zooming never touch the size; resizing never touches the camera. That is the whole
  reason the camera exists.
* Tick *values* are computed in Python (`Camera.tick_values()` — nice-number algorithm, pure
  and unit-tested) and pushed through `ticksChanged`; QML only positions and formats them.
  Both axes are computed once per distinct view and cached, and `ticksChanged` is emitted only
  when the tick set actually changes, so a pan that keeps the same labels does not rebuild the
  QML Repeaters (their screen positions still follow `viewChanged`).
* The axes are drawn **through the origin** by default (`axes_position = "zero"`): the x-axis
  is the horizontal line at world y=0, the y-axis the vertical at x=0, and the tick marks and
  labels sit on them. When 0 is outside the visible range that axis sticks to the nearest edge,
  so labels are never lost while panning (`"edge"` keeps the labels at the edges without line
  axes; `"box"` draws the four Matplotlib-style spines around the viewport, with ticks and
  labels on the bottom/left edges). The box is QML furniture like the rest, so an offscreen
  export captures it.
* The grid, axes, tick marks and labels are **drawn in QML** (a `Canvas`/`Shape` regenerated
  when the camera changes). Simple and crisp enough for the tens of lines a grid has; moving it
  into a static shader (tick positions as uniforms, baked once) stays the documented
  optimisation if a figure ever needs many lines.
* **Input policy lives beside the camera.** ``Camera.input`` is a `ViewInput` object, so the
  camera stays geometry + ticks. `PlotView` forwards wheel, drag, keyboard and touch to
  `Camera`/`ViewInput`, so the same bindings work in both embedding modes and a host can drive
  the view without synthesising events. Keys are active only while the view has focus
  (`QQuickWidget` is `StrongFocus`; the widget uses it as its focus proxy, and the QML root is
  `activeFocusOnTab`). The shortcuts
  (`input.panLeftShortcut` … `input.zoomOutShortcut`) are `QKeySequence` text, so rebinding
  needs no QML change; `|` separates alternatives. Methods are snake_case
  (`set_viewport`, `zoom_by`, `pan_pixels`, `stop_animation`); Qt properties stay camelCase.
  Held directions are tracked by `PlotView` and integrated by a frame-rate timer
  (`ViewInput.keyPanRepeatInterval` is the time per step, 100 ms; the first press still
  animates one step), not by the OS auto-repeat, so there is no initial delay or granular
  stepping and several arrows combine (diagonal movement is normalized). Zoom keys use the
  same held-key mechanism.
  Discrete moves (wheel, keys) are animated through the shared `qmlmathplot_core.motion`
  critically damped spring (`Camera.animationDuration`), integrated by real elapsed time;
  zoom runs in log space and derives the centre from the screen anchor every frame, so the
  cursor stays fixed during the animation. Rapid wheel/key input accumulates onto the target
  without restarting or losing velocity; drags and touch gestures are direct manipulation and
  cancel any in-flight move. Two-finger pinch is incremental (`zoom_at(magnification)`) plus a centroid
  pan, which keeps the world point under the fingers without storing gesture-start state in QML.

## 7b. Themes

The style system copies Matplotlib's, because that is where the good defaults live and it
costs nothing to be compatible with them: a theme is a set of style overrides, and the
bundled ones are **Matplotlib's own style sheets, vendored verbatim** into
`qmlmathplot_core/themes/*.mplstyle` (27 files, redistributed under Matplotlib's BSD license — see
`qmlmathplot_core/themes/LICENSE.matplotlib`), converted at load time.

```python
plot.theme = "ggplot"
plot.theme = "dark_background"
plot.theme = "seaborn-v0_8-darkgrid"
plot.theme = "my-style"                 # themes/my-style.mplstyle
plot.theme = "path/to/any.mplstyle"     # any file in the same format
qmlmathplot.themes.names()              # everything available
```

The file format is Matplotlib's (`key: value`, `#` comments), so a new style sheet can be
dropped in without touching code. ``"default"`` is Matplotlib's own default style
(`themes/default.mplstyle`, written out because Matplotlib keeps its defaults in `rcParams`
rather than in a stylelib file); a plot with no theme applied uses exactly those values, so
`plot.theme = "default"` is a reset and the out-of-the-box look is a matplotlib look. `themes.resolve(name)` converts `rcParams` into our
property names:

| Matplotlib | Plot property |
|---|---|
| `axes.facecolor` (else `figure.facecolor`) | `background` |
| `axes.grid` | `grid` |
| `axes.edgecolor` / `axes.linewidth` | `axisColor` / `axisWidth` (the axes drawn through the origin) |
| `grid.color` / `grid.linewidth` / `grid.alpha` / `grid.linestyle` | `gridColor` / `gridWidth` / `gridAlpha` / `gridStyle` |
| `axes.prop_cycle` | `colorCycle` |
| `lines.linewidth` | `lineWidth` (default for new curves) |
| `text.color`, `axes.labelcolor` | `textColor` |
| `xtick.color`, `ytick.color` | `tickColor` |
| `xtick.major.size`, `ytick.major.size` | `tickLength` |
| `xtick.major.width`, `ytick.major.width` | `tickWidth` |
| `xtick.major.pad`, `ytick.major.pad` | `tickPad` |
| `xtick.major.top`, `ytick.major.right` | `ticksTop`, `ticksRight` |
| `axes.grid.axis` | `gridX` / `gridY` |
| `axes.spines.*` | `spineTop` / `spineBottom` / `spineLeft` / `spineRight` (used by `axes_position="box"`) |
| `font.size` | `fontSize` |
| `xtick.labelsize`, `ytick.labelsize` | `tickFontSize` |
| `font.family` | `fontFamily` (generic families resolve through `font.<family>`) |
| `font.weight`, `axes.labelweight` | `fontWeight`, `labelWeight` (Qt's 1..1000 scale) |
| `axes.titlecolor` / `axes.titlesize` / `axes.titleweight` | `titleColor` / `titleFontSize` / `titleBold` |

Values are converted the way Matplotlib reads them: points become logical pixels (×4/3),
`w`/`k` short names, bare hex (`E5E5E5`), float grayscale (`0.8`) and `C0`… cycle references
are all accepted; quoted `font.family` lists and named weights (`semibold`, `heavy`, …) are
accepted too. Keys describing things this library does not have (figure size, dpi, legend
entries, marker styles) are dropped silently, which is what makes dropping in an unmodified
`.mplstyle` work. `axes_position` remains user state rather than a theme property, so the
default axes stay zero-centred.

Themes set the *defaults* for new artists and the plot's own furniture; an explicit
`add_curve(color=...)` still wins, and nothing is global — a theme belongs to one `Plot`.

## 8. Annotations, labels and custom elements — implemented

* `plot.annotate(text, xy, xytext=(24, -18), arrowprops=...)`: `xy` is a world coordinate,
  `xytext` a **logical-pixel** offset, so the label stays attached to data while keeping a
  stable screen offset. `plot.text(x, y, s)` is the no-arrow form.
* `plot.add_hline(y, ...)` / `plot.add_vline(x, ...)` are model-driven `Guide` objects
  (colour, width, dash style), painted above the grid and below the labels.
* `plot.legend=True` + `legend_position` renders `Curve.label` entries in a QML legend box;
  `plot.set_xticks(values, labels)` / `set_yticks` override the automatic nice numbers.
* Furniture knobs: `grid_x`/`grid_y`, `tick_width`, `tick_pad`, `ticks_top`, `ticks_right`,
  `minor_ticks` (four interpolated marks per major interval) and per-spine visibility in
  `"box"` mode. `Axes.tick_params()`/`grid(axis=...)` forward to them.
* Annotations, guides and the legend live in `PlotOverlay.qml` / `PlotLegend.qml`, part of the
  same scene as the curves. The export drains the queued Canvas paints before
  `grabFramebuffer()`, so grid, guides and annotations are in the image as well.
* Not ported: Matplotlib's bbox/arrowstyle/connectionstyle engine, figure-level `text`, and
  `spines[...]` proxies. A straight arrow + pixel offset covers the useful part of the
  annotation vocabulary without duplicating Matplotlib's layout engine.

## 9. Export / screenshots

An export takes **two independent parameter sets** and reconciles them:

```python
plot.savefig("out.png", xlim=(-1, 1), ylim=(-1, 1), width=1200, height=400)
plot.savefig("hi.png", dpi=2.0)                      # the live view, twice the pixels
img = plot.to_image(width=800, height=600)           # -> QImage
```

* **The canvas range** — `xlim` / `ylim` — defaults to the *camera*: the region the live view
  shows, i.e. its centre and scales applied to the size the camera was told it has (that *is*
  `camera.xlim` / `ylim`). The camera makes this trivial, which is one of the reasons it is the
  state.
* **The image size** — `width` / `height` — defaults to the live view's size, and is in *device*
  pixels: the offscreen view is sized `width / devicePixelRatio` logically so the grabbed image
  is exactly `width` × `height`. `dpi` multiplies it for high-resolution output.

The two are independent: a requested pixel size (and `dpi`) changes the number of pixels, never
the region — `dpi=2.0` is the live view at twice the pixels — and in particular the region never
depends on the screen's `devicePixelRatio`. Deriving it from the export's *logical* size
(`width / dpr`) crops the view by that factor, silently: at DPR 1.5 a `±2.5` view exported at
400×400 came out as `±1.67`, so a level set whose visible arc sat at `|x| > 1.67` was not drawn
at all. A caller who wants another region passes `xlim` / `ylim`.

### Reconciliation (`adjustable`)

Matplotlib does not have this problem in the same form: a figure has a fixed size, the axes
occupy a sub-rectangle of it, and the data is mapped into that rectangle — so the range always
fits, at the price of margins, and `set_aspect(..., adjustable='box'|'datalim')` chooses whether
the box or the limits give way. **We have no axes box** (the plot fills its item, an explicit
earlier requirement), so the two parameter sets can genuinely disagree and the library must be
told which one wins:

The parameter is named after Matplotlib's and its **default is Matplotlib's default**
(`rcParams["axes.adjustable"]` = `"box"`), because that is the mode that never distorts:

| `adjustable` | What happens | Matplotlib analogue |
|---|---|---|
| `"box"` (**default**) | one scale, taken from the live unit ratio, and the **largest** one for which the requested range still fits: the binding axis is exact, the other keeps background margins. Nothing is ever cropped | `adjustable="box"` (its default) |
| `"datalim"` | the camera's own scale is used and the limits *expand* (never cropped) to fill the size | `adjustable="datalim"` |
| `"stretch"` | the requested range maps onto the requested size exactly — the two scales are independent, so a mismatched aspect **distorts** | none; ours, for the "report figure" case |

So the default honours the *aspect* and pads, exactly as Matplotlib does; a report figure that
must fill the frame asks for `adjustable="stretch"` explicitly and accepts the distortion.
Cropping is deliberately not offered: it silently loses visible content, which no other mode
does. With no explicit range the three modes agree whenever the export size has the camera
view's aspect — the common case, since the size defaults to the live view's and `dpi` scales it
uniformly.

Because the region is a parameter, an export can cover **more** canvas than the widget shows —
something a bounded figure cannot do.

### Offscreen rendering

A hidden `QQuickWidget` (`WA_DontShowOnScreen`, `setResizeMode(SizeRootObjectToView)`, resized
to the target, `show()`n offscreen) with the figure attached and the limits set, read back with
the synchronous `QQuickWidget.grabFramebuffer()`. Verified: `sin(1/x)`, `xlim=ylim=(-1,1)`,
800×200 logical → 1200×300 device pixels with the curve stretched 4:1.

Dead ends, recorded so they are not retried (AGENTS.md item 26): PySide6 6.11 has no
`QQuickRenderControl.grab()` and no `QRhi` binding, and `QQuickItem.grabToImage()` returns
**null** on a window that was never exposed.

`transparent=True` clears to alpha 0; everything else follows the live styling, so an export
cannot drift from what the user sees.

### Hand-off to matplotlib (and sympy's plotting)

The Qt path above is the *only* renderer this library has, and curves are shader-rendered, so
they have no vector form (§11.3). For vector output and for matplotlib's ecosystem there is a
second, explicitly separate path:

```python
fig = plot.to_matplotlib()          # -> matplotlib.figure.Figure, one Axes, headless
                                    #    (Figure + FigureCanvasAgg: no pyplot, no GUI
                                    #     backend, so it works with no QApplication at all)
plot.savefig("out.svg", backend="matplotlib")
```

**matplotlib is not a dependency.** It is an optional extra
(`pip install qmlmathplot[matplotlib]`), imported lazily by these methods, which raise a clear
error naming the extra when it is missing — the same arrangement sympy uses for its own
plotting.

This path **samples** each expression into arrays, so it is a different renderer with different
guarantees: oscillating functions alias (the very thing the Qt renderer exists to avoid), the
look will not match (Qt fonts and antialiasing vs matplotlib's), and only the style properties
that map are carried over. SymPy does not solve the oscillation either, and its adaptive mode
does not help: measured on `sin(1/x)` over [-1, 1], `adaptive=True` produced **289** points
(fewer than a fixed 2000), no warning in sympy 1.14, and the same block of vertical connectors.
The difference is how the two fail — a sampled renderer draws an artefact, the Qt renderer draws
the envelope the data supports. Its value is vector output (SVG/PDF) and matplotlib's ecosystem —
nothing else.

## 10. How Matplotlib-familiar should this be?

**Verdict: copy the vocabulary, not the mechanism.** The vocabulary (limits, grid, title,
ticks, `annotate`) is a user-facing language: it costs nothing and lets a Matplotlib user
guess right on the first try. The mechanism exists to serve a bounded, subplot-hosting,
imperatively rasterised canvas — none of which we have.

| Matplotlib | Copy? | Why |
|---|---|---|
| `xlim` / `ylim` / `grid` / `title` / `xlabel` / `ylabel` / `ticks` | **yes** | pure vocabulary; no mechanism attached |
| `aspect` (+ `adjustable`) | **`aspect` yes, `adjustable` no** | `'box'` letterboxing needs an axes box inside a figure; on an infinite canvas the camera just zooms out instead |
| `NavigationToolbar2QT` | **no** | its features assume a rasterising canvas (rubber-band box zoom, blitting), it would have to be written twice (QWidget + QML) and would fight host UI frameworks (qfluentwidgets, RinUI). Expose primitives instead (§13) |
| `Figure` / `Axes` / `subplots()` / `GridSpec` | **facade only** | the core has one `Plot` per widget. `Figure`/`Axes` exist as compatibility names over that model (§14); `GridSpec`/multiple axes do not, and `subplots(2, 1)` is refused |
| `legend()` | **yes, model-driven** | `Curve.label` + `Plot.legend`; a legend inside the scene is captured by exports, unlike host chrome |
| `annotate()` / `text()` / `axhline` / `axvline` | **basic** | world anchor + pixel offset + straight arrow, guides; the bbox/connectionstyle engine is not ported |
| `savefig()` | **no, but the same spirit** | a bounded figure can be re-rendered at a new dpi; an infinite canvas needs a *region* (§9). The facade keeps that semantics |
| `plot(x, y)` with arrays | **as `add_series`** | a data polyline is a different artist with a different quality path (§6); the facade refuses arrays rather than faking them |
| `FigureCanvas` / `draw()` / `Artist` / `Transform` | **facade only, no mechanism** | `FigureCanvasQt` is a host widget; `draw()` is a no-op because the Qt scene is live. `Artist`/`Transform` do not exist |
| `mpl_connect("button_press_event", …)` | **no** | Qt signals are the runtime's own event system |
| `plt.*` global current figure | **`qmlmathplot.pyplot` for scripts** | applications must use explicit `Figure`/`Plot` objects; the module is a compatibility surface, not the core |

Litmus test for anything else: *does the name describe a thing the user thinks about (a
region, a label, a file) or a step our renderer performs (draw, blit, rasterise)?* Copy the
first, refuse the second — the compatibility facade may expose a name, but it must not
pretend the mechanism exists.

## 11. How this compares to Matplotlib today

Three kinds of difference, and which is which matters: **by design** (the model does not have
that concept), **reasonable gap** (it fits the model and is simply not built), and
**fundamental** (the renderer cannot, or the model deliberately has no such thing).

### 11.1 By design

| Matplotlib | Here | Why |
|---|---|---|
| bounded figure at a dpi | infinite canvas + camera | panning off the "page" must work; nothing bounds the world |
| `Figure` / `Axes` / `subplots()` / `GridSpec` | one `Plot` per widget; panels are a Qt layout. The compatibility facade wraps one `Plot` as `Figure`/`Axes` | there is no page and no axes box; layouts already size, space and resize |
| data-space limits as the state | camera (centre/zoom/aspect) as the state, limits derived | the widget resizes constantly; a stored range would need a patch per resize |
| `plt.*` global current figure | explicit objects; `qmlmathplot.pyplot` exists for scripts | a Qt app has many plots and no global state |
| `plot(x, y)` with data arrays as the native artist | `add_curve("f(x)")` — a fragment shader; the facade refuses arrays | the renderer evaluates the expression per pixel |
| artist list redrawn per figure | one QML item per curve, driven by model signals | Qt owns invalidation; no redraw loop |
| transforms stack (data→axes→figure→display) | one camera→item mapping | only one coordinate space exists |
| `savefig(dpi=)` re-rendering the figure | offscreen render of a canvas region at a size | the plot *is* a Qt scene, and the region is a parameter |
| `NavigationToolbar2QT`, rubber band, box zoom | host chrome: `mapFromScreen()` + `xlim`/`ylim` *is* the zoom | two toolkits to maintain; it clashes with host UI frameworks |
| legend | `Curve.label` + `PlotView.overlay` | a legend is screen-space chrome |
| four spines | two axes through the origin, edge-clamped | a function plotter wants the axes where the maths is |
| `draw()` / `FigureCanvas` / blitting | `FigureCanvasQt` is a host widget; `draw()` is a no-op because the scene is live; no blitting | the mechanism is refused even when the name is offered |
| `rcParams` global state | one `Theme` per `Plot`, loaded from Matplotlib's own style sheets | no global state in a Qt app |
| blocking `show()` | the widget / `PlotView` is a live item; `pyplot.show()` blocks only when it created the application | Qt's event loop is the app's |

### 11.2 Reasonable gaps (they fit the model; not built yet)

| Missing | Note |
|---|---|
| `quickplot()` | the one-liner can be `pyplot.figure(); pyplot.plot(...)` today; a dedicated function is not built |
| `add_series(x, y)` | data polylines as a QML-geometry artist; designed (§6) |
| tick formatters / log-scale tick locators | automatic nice numbers and explicit values work; formatters do not |
| **log axes** | needs a non-linear camera→item mapping in the shader; common enough to matter |
| markers / `scatter` | a different artist (points, not a stroke) |
| `fill_between`, spans, bars | QML geometry, like `add_series` |
| `bbox_inches="tight"` | trim an export to the drawn extent |
| more style keys (cycler over line style/marker, font stretch/style) | the converter drops what it cannot map |
| style *stacking* (`with plt.style.context([...])`) | one theme per `Plot` today |

### 11.3 Fundamental

* **Curves are shader-rendered, so they have no vector form.** An export from the Qt renderer
  would embed a raster. The way to vector output is the matplotlib hand-off (§9), which samples
  the expression instead — a different renderer with different guarantees, not the same
  picture in another format.
* **Cost is pixels × curves**, not data points: every visible curve is a full-screen pass, so
  many curves at once are expensive and a large window costs more. Matplotlib pays per point.
* **Data arrays are a guest artist, not the native path** (11.2); expressions are native.
* **No 3D, no images, no contours, no statistics** — this is a function plotter.

The other side of the same design: oscillating functions do not alias (the envelope band),
deep zoom stays exact (no polyline resampling), and a pole is a gap rather than a connector.

### 11.4 What we have that Matplotlib's Qt backend does not

* A Qt property with a notify signal for *every* knob: a change is one signal, there is no
  `draw()` to call.
* One live item that embeds both ways — `MathPlotWidget` in QtWidgets, `PlotView` in Qt Quick.
* Cursor-anchored wheel zoom and 1:1 drag pan out of the box, each with a switch.
* An infinite canvas: pan/zoom off the page, and an export may cover more canvas than the
  widget shows.
* Matplotlib's own style sheets, applied per plot (26 of them, plus its default).

## 12. Migration from today's code

| Today | Becomes |
|---|---|
| `PlotController` (expression + shaders + view) | `Curve` (expression + shaders + style) and `Camera` (the view) |
| `ViewRect` | `Camera` (centre/zoom/aspect); `xlim`/`ylim` are derived onto it |
| `PlotController.setViewport` | gone: the shader derives its mapping from the camera + its own size, so no size round-trip is needed for drawing |
| `MathPlot.qml` | `PlotView.qml` (grid shader + Repeater + furniture) |
| `MathPlotWidget` | same public shape, backed by `Plot` |
| `DEFAULT_VIEW` | `Camera.home` (centre/zoom as configured) |

The **core** has no compatibility layer: `PlotController`, `ViewRect` and `MathPlot.qml` were
deleted and every caller (widget, CLI, demos, tests) migrated in the same change. For a
single-curve caller the rename is mechanical (`controller.expression` →
`plot.curves.at(0).expression`), and `Camera` replaces `ViewRect` one-for-one.

A separate facade (§14) now offers Matplotlib-shaped names for porting: `Figure`, `Axes`,
`FigureCanvasQt` and `qmlmathplot.pyplot`. It is deliberately not a second model — every
operation forwards to `Plot`/`Camera`, and the mechanisms that need a bounded page or a
redraw loop are refused with an explanation.

## 13. Host chrome: primitives, not a toolbar

The library ships **no toolbar and no chrome**. A toolbar belongs to the host application (or
to a UI framework it already uses: qfluentwidgets, RinUI, Material, a QML `ToolBar`…). What
the library owes the host is state and actions in Qt's own vocabulary:

| Kind | Members |
|---|---|
| Slots (actions) | `camera.reset()`, `camera.zoom_by(delta, u, v)`, `camera.pan_pixels(dx, dy, w, h)`, `plot.save_image(…)`, `plot.to_image(…)` |
| Properties (state) | `camera.centre`, `camera.zoom`, `camera.aspect`, `camera.xlim`, `camera.ylim`, `plot.grid`, … — readable *and* writable, each with a notify signal |
| Signals (events) | `viewChanged`, `aspectChanged`, `gridChanged`, … one per property |
| Helpers | `PlotView.mapToScreen(x, y)` / `mapFromScreen(point)` |

That set is enough for chrome without the library guessing at it:

```python
home_button.clicked.connect(camera.reset)        # any framework: PySide signal -> Slot
```

```qml
Button { text: "Home"; onClicked: camera.reset() }   // any QML UI framework
```

Two consequences worth stating:

* **Box zoom / rubber band is not a library feature, and needs nothing new.** A host reads the
  two corners with `mapFromScreen()` and assigns `camera.xlim` / `camera.ylim`; that *is* the
  zoom. No mode, overlay or cursor is shipped, because the host owns its input gestures.
* **A view history is the host's ten lines.** `xlim` / `ylim` are readable and `viewChanged`
  fires on every change, so back/forward is `stack.append((camera.centre, camera.zoom))` plus
  an assignment.

## 14. Interaction model

* Wheel = zoom, anchored at the cursor, multiplicative `zoomStep` (0.9/notch, so up and down
  are exact inverses). Drag = pan, 1:1 with the cursor.
* Both are **on by default** (a plot that works out of the box) and both are switchable:
  `camera.panEnabled`, `camera.zoomEnabled`, plus `zoomStep`. A host that needs the wheel for
  its own scrolling turns zoom off; a host that wants Ctrl+wheel binds it itself.
* The anchor is a parameter of the slot (`zoom_by(delta, u, v)`), so a host can zoom about the
  centre or about a keyboard-driven cursor without us inventing a mode.
* **No autoscale.** An expression has no sample set to autoscale from, and sampling one on the
  CPU would contradict the per-pixel model. This is the Desmos model: a fixed home view that
  you pan and zoom.
* `camera.reset()` returns to `home` (the camera as configured), not to a hard-coded default.
* Keyboard and touch are first-class too: arrow keys pan, `+`/`=` / `-`/`_` zoom (all
  rebindable as `QKeySequence` text on the camera), one finger pans and two fingers pinch.
  Wheel/keyboard moves are driven by the camera's shared critically damped spring; drags and
  touch gestures are direct manipulation and cancel any in-flight animation.

## 15. Compatibility facade (implemented)

The core still refuses Matplotlib's mechanism. A separate facade offers the **names** for
porting, with every operation forwarding to the same `Plot`/`Camera`:

| Module | Contents |
|---|---|
| `qmlmathplot.figure` | `Figure` (one `Plot`, one `Axes`, a canvas slot, `savefig`/`to_image`) and `Axes` (`plot(expression)`, limits, title/labels, grid, aspect) |
| `qmlmathplot.canvas` | `FigureCanvasQt`: a `MathPlotWidget` attached to a `Figure`; `draw`/`draw_idle` are no-ops because the scene is live |
| `qmlmathplot.pyplot` | current figure, `figure`/`subplots`/`subplot`/`gca`/`plot`/`xlim`/`ylim`/`title`/`xlabel`/`ylabel`/`grid`/`show`/`close`/`savefig` |

Rules that keep it honest:

* **One axes per figure.** `add_subplot(211)` and `subplots(2, 1)` raise
  `NotImplementedError`; panels are a Qt layout of `Figure`s.
* **Expressions, not arrays.** `ax.plot("sin(x)")` is the native form; `ax.plot(x, y)` is
  refused with a pointer to `to_matplotlib()` rather than silently sampling.
* **No redraw loop.** `draw()`/`draw_idle()` do nothing (the Qt scene is live); `mpl_connect`
  and `blit` are absent because Qt signals/`QQuickItem` are the mechanism.
* **Export is a region at a size**, not a page at a dpi; `backend="matplotlib"` remains the
  vector route.
* **Global state only in `pyplot`**, which is a scripting surface. Applications use explicit
  `Figure`/`Plot` objects; a pure-QML import still never loads QtWidgets (`FigureCanvasQt`
  and `MathPlotWidget` are lazy attributes).

## 16. Build order

1. `Camera` + `Curve` split out of `PlotController`; `PlotView.qml` renders one curve, the
   shader takes the camera (no size round-trip for drawing). No visual change; existing tests
   keep passing.
2. `CurveListModel` + `Repeater` → multiple curves, per-curve visibility.
3. Grid shader + ticks + labels + title.
4. `AnnotationListModel` + `underlay`/`overlay` + `mapToScreen`.
5. **Themes**: the style properties, `plot.theme`, `themes.resolve()` and the vendored
   Matplotlib style sheets (done alongside step 1).
6. Offscreen exporter (`to_image` / `save_image`) — done, with the matplotlib hand-off (§9).
7. Deprecation shims removed.

Each step is independently shippable and testable; steps 1–2 change existing files, the rest
are additive.
