# Migration to 0.8

0.8 makes the renderer a **view** decision and makes `aspect` numeric-only. There are no
compatibility shims.

## At a glance

| 0.7 | 0.8 |
|---|---|
| `Plot.renderMode = "cpu"` | `PlotView.renderMode = "cpu"`, `MathPlotWidget(..., render_mode="cpu")`, or `qmlmathplot --render-mode cpu` |
| `Plot.renderMode` (read) | the view's `renderMode`; `Plot` has no renderer state |
| `qmlmathplot --software` | unchanged; still selects Qt Quick's software scene graph and CPU mode |
| `Plot.to_image()` / `savefig()` inherits `Plot.renderMode` | pass `render_mode="cpu"` / `"gpu"` explicitly; the default is `"gpu"` |
| `aspect="auto"` | removed; `aspect` is a positive float defaulting to `1.0` |
| `aspect=1.0` / `2.0` / … | unchanged: x scale / y scale, `1.0` = square units |
| `Program`, `ProgramSource`, `Plot.add_program()` | unchanged |

## Renderer: model → view

```python
# 0.7
plot = Plot(program_source=SymPyProgramSource())
plot.renderMode = "cpu"

# 0.8, Qt Quick
PlotView { plot: plot; renderMode: "cpu" }

# 0.8, QtWidgets
widget = MathPlotWidget(..., render_mode="cpu")

# 0.8, widget export: inherits widget.render_mode
widget.to_image()
widget.savefig("plot.png")

# 0.8, model export: explicit
plot.to_image(render_mode="cpu")
```

The CPU path itself is unchanged (1-D curves via QPainter; implicit curves report that they
need the GPU; `data`/numpy-only programs remain future work). `Plot` is now pure model state.

## Aspect

`"auto"` is gone. The old mode kept two independent scales; a numeric aspect now always ties
them:

```python
# 0.7
plot.aspect = "auto"

# 0.8
plot.aspect = 1.0          # square units, the new default
```

`1.0` is the default and changes the default view: with the home x range of 12 world units,
the y range expands to keep square units. If a figure depends on the old stretched default,
set an explicit aspect (for the old 900×600 home view, `aspect=2.0`; other first sizes differ).
The camera still never crops when the aspect changes; it expands the canvas.

## QML

```qml
PlotView {
    plot: backendPlot
    renderMode: "gpu"      // now a view-only property, default "gpu"
}
```

A QML-created `Plot` has no `renderMode`; set the property on `PlotView` instead.
