"""Hand-off to matplotlib for 3-D scenes (a second, approximate renderer).

This is deliberately an **optional second renderer**, not the QtQuick3D view: the model's
triangle and line meshes are transferred as-is, the camera's orbit angles and the visible
axis ranges are mapped to ``Axes3D``, and the scene style is approximated with mplot3d's
panes, grid and tick artists.  Matplotlib's 3-D painter sorting, lighting, fonts and
projection differ from QtQuick3D, so the result is not pixel-identical; what it buys is
vector output (``.svg``/``.pdf``) and matplotlib's ecosystem.

Implicit surfaces are already triangulated before they reach :class:`Plot3D` (for example by
:func:`qmlmathplot3d.implicit.implicit_surface`), so they need no special handling here;
every visible ``SurfaceMesh`` is exported as a ``Poly3DCollection``.

matplotlib is an *optional* dependency (the ``matplotlib`` extra): this module imports
nothing until one of its functions is called, and ``import qmlmathplot3d`` never pulls it in.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover - typing only; the real imports stay lazy
    from matplotlib.figure import Figure

    from .scene import Plot3D
    from .surface import LineMesh, SurfaceMesh

__all__ = ["figure_for", "save_via_matplotlib"]

#: Logical pixels to points (96 px/inch, 72 pt/inch): our sizes are in px, matplotlib's in pt.
PX_TO_PT = 72.0 / 96.0
#: The DPI the hand-off assumes for sizes that only exist in pixels (the live viewport).
DEFAULT_DPI = 100.0
_EXTRA_HINT = (
    "the 3-D matplotlib hand-off needs the optional extra: "
    "pip install 'qmlmathplot3d[matplotlib]'"
)


def _require() -> tuple[type, type, Any, Any]:
    """The matplotlib classes for a headless 3-D figure, or a clear error naming the extra."""
    try:
        import matplotlib  # noqa: F401  (fails promptly when the extra is hidden)
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
        from mpl_toolkits.mplot3d import Axes3D  # noqa: F401  (registers projection="3d")
        from mpl_toolkits.mplot3d.art3d import Line3DCollection, Poly3DCollection
    except ImportError as exc:  # no matplotlib installed
        raise ImportError(_EXTRA_HINT) from exc
    return Figure, FigureCanvasAgg, Poly3DCollection, Line3DCollection


def _pair(value: Sequence[float], name: str) -> tuple[float, float]:
    try:
        lo, hi = float(value[0]), float(value[1])
    except (TypeError, IndexError, KeyError):
        raise ValueError(f"{name} must be a (min, max) pair, got {value!r}") from None
    if not hi > lo:
        raise ValueError(f"{name} must be increasing, got {value!r}")
    return lo, hi


def _rgba(color: object, alpha: float = 1.0) -> tuple[float, float, float, float]:
    """A QColor / color value as a matplotlib (r, g, b, a) tuple."""
    from PySide6.QtGui import QColor

    value = QColor(color)
    return (
        value.redF(),
        value.greenF(),
        value.blueF(),
        value.alphaF() * float(alpha),
    )


def _visible_ranges(
    plot: Plot3D,
    xlim: Sequence[float] | None,
    ylim: Sequence[float] | None,
    zlim: Sequence[float] | None,
) -> tuple[tuple[float, float], tuple[float, float], tuple[float, float]]:
    """Explicit limits, or the camera-derived clipping-cube bounds."""
    camera = plot.camera
    extents = camera.axis_extents
    target = camera.target
    defaults = (
        (target.x() - extents.x(), target.x() + extents.x()),
        (target.y() - extents.y(), target.y() + extents.y()),
        (target.z() - extents.z(), target.z() + extents.z()),
    )
    return (
        _pair(xlim, "xlim") if xlim is not None else defaults[0],
        _pair(ylim, "ylim") if ylim is not None else defaults[1],
        _pair(zlim, "zlim") if zlim is not None else defaults[2],
    )


def _clip_segment(
    p0: tuple[float, float, float],
    p1: tuple[float, float, float],
    lo: tuple[float, float, float],
    hi: tuple[float, float, float],
) -> tuple[tuple[float, float, float], tuple[float, float, float]] | None:
    """Liang-Barsky clipping of one line segment to an axis-aligned box."""
    t0, t1 = 0.0, 1.0
    d = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
    for axis in range(3):
        if abs(d[axis]) <= 1e-15:
            if p0[axis] < lo[axis] or p0[axis] > hi[axis]:
                return None
            continue
        a = (lo[axis] - p0[axis]) / d[axis]
        b = (hi[axis] - p0[axis]) / d[axis]
        if a > b:
            a, b = b, a
        t0 = max(t0, a)
        t1 = min(t1, b)
        if t0 > t1:
            return None
    if t1 - t0 <= 1e-12:
        return None
    start = (p0[0] + d[0] * t0, p0[1] + d[1] * t0, p0[2] + d[2] * t0)
    end = (p0[0] + d[0] * t1, p0[1] + d[1] * t1, p0[2] + d[2] * t1)
    return start, end


def _line_segments(
    mesh: LineMesh | None,
    lo: tuple[float, float, float],
    hi: tuple[float, float, float],
    clip: bool,
) -> list[tuple[tuple[float, float, float], tuple[float, float, float]]]:
    if mesh is None or not mesh.positions or not mesh.indices:
        return []
    positions = mesh.positions
    indices = mesh.indices
    segments: list[tuple[tuple[float, float, float], tuple[float, float, float]]] = []
    for k in range(0, len(indices) - 1, 2):
        a = positions[indices[k]]
        b = positions[indices[k + 1]]
        if not all(math.isfinite(value) for value in (*a, *b)):
            continue
        if clip:
            clipped = _clip_segment(a, b, lo, hi)
            if clipped is None:
                continue
            segments.append(clipped)
        else:
            segments.append((a, b))
    return segments


def _triangles(
    mesh: SurfaceMesh | None,
    lo: tuple[float, float, float],
    hi: tuple[float, float, float],
    clip: bool,
) -> list[tuple[tuple[float, float, float], ...]]:
    if mesh is None or not mesh.positions or mesh.triangle_count <= 0:
        return []
    if clip:
        from .meshclip import clip_mesh

        mesh = clip_mesh(mesh, lo, hi)
        if not mesh.triangle_count:
            return []
    positions = mesh.positions
    indices = mesh.indices
    return [
        (positions[indices[k]], positions[indices[k + 1]], positions[indices[k + 2]])
        for k in range(0, len(indices) - 2, 3)
    ]


def _style_axes(axes: Any, plot: Plot3D, transparent: bool) -> None:
    """Prepare the mplot3d axes for the QMP3D-style custom furniture."""
    axes.set_facecolor("none" if transparent else plot.background.name())
    # The QMP3D scene keeps GeoGebra's layout (axes through the origin and the z=0 grid
    # plane), not mplot3d's box panes. Hide mplot3d's furniture and draw the same furniture
    # below with Line3DCollection/text.
    axes.set_axis_off()
    axes.grid(False)


def _furniture_segments(
    plot: Plot3D,
    extents: tuple[float, float, float],
    center: tuple[float, float, float],
) -> tuple[
    list[tuple[tuple[float, float, float], tuple[float, float, float]]],
    list[tuple[tuple[float, float, float], tuple[float, float, float]]],
    list[tuple[tuple[float, float, float], tuple[float, float, float]]],
]:
    """Grid, axis and tick segments for the visible clipping cube (math coordinates)."""
    from .axes import _axis_frame, _tick_span

    bounds, pins = _axis_frame(extents, center)
    (x_lo, x_hi), (y_lo, y_hi), (z_lo, z_hi) = bounds
    px, py, pz = pins
    step = float(plot.camera.axis_step)
    grid: list[tuple[tuple[float, float, float], tuple[float, float, float]]] = []
    if plot.grid and abs(center[2]) <= extents[2]:
        kx0 = int(math.ceil(x_lo / step - 1e-9))
        kx1 = int(math.floor(x_hi / step + 1e-9))
        for k in range(kx0, kx1 + 1):
            if k:
                grid.append(((k * step, y_lo, 0.0), (k * step, y_hi, 0.0)))
        ky0 = int(math.ceil(y_lo / step - 1e-9))
        ky1 = int(math.floor(y_hi / step + 1e-9))
        for k in range(ky0, ky1 + 1):
            if k:
                grid.append(((x_lo, k * step, 0.0), (x_hi, k * step, 0.0)))
    axes_segments = [
        ((x_lo, py, pz), (x_hi, py, pz)),
        ((px, y_lo, pz), (px, y_hi, pz)),
        ((px, py, z_lo), (px, py, z_hi)),
    ]
    tick_len = plot.camera.world_per_pixel * max(2.0, float(plot.tick_length))
    x_span = _tick_span(x_lo, x_hi, px, tick_len)
    y_span = _tick_span(y_lo, y_hi, py, tick_len)
    ticks: list[tuple[tuple[float, float, float], tuple[float, float, float]]] = []
    for axis, (lo, hi) in enumerate(((x_lo, x_hi), (y_lo, y_hi), (z_lo, z_hi))):
        k0 = int(math.ceil(lo / step - 1e-9))
        k1 = int(math.floor(hi / step + 1e-9))
        for k in range(k0, k1 + 1):
            value = k * step
            if axis == 0:
                ticks.append(((value, y_span[0], pz), (value, y_span[1], pz)))
            elif axis == 1:
                ticks.append(((x_span[0], value, pz), (x_span[1], value, pz)))
            else:
                ticks.append(((x_span[0], py, value), (x_span[1], py, value)))
    return grid, axes_segments, ticks


def _draw_furniture(
    axes: Any,
    plot: Plot3D,
    extents: tuple[float, float, float],
    center: tuple[float, float, float],
    Line3DCollection: Any,
) -> None:
    """Draw QMP3D-style axes, grid plane, ticks and labels into mplot3d."""
    from .axes import axes_labels

    grid, axes_segments, ticks = _furniture_segments(plot, extents, center)
    if grid:
        collection = Line3DCollection(
            grid,
            colors=[_rgba(plot.grid_color, float(plot.grid_alpha))],
            linewidths=float(plot.grid_width) * PX_TO_PT,
            linestyles=plot.grid_style,
        )
        collection.set_gid("qmp-grid")
        axes.add_collection3d(collection)
    collection = Line3DCollection(
        axes_segments,
        colors=[_rgba(plot.axis_color)],
        linewidths=float(plot.axis_width) * PX_TO_PT,
    )
    collection.set_gid("qmp-axes")
    axes.add_collection3d(collection)
    if ticks:
        collection = Line3DCollection(
            ticks,
            colors=[_rgba(plot.tick_color)],
            linewidths=float(plot.tick_width) * PX_TO_PT,
        )
        collection.set_gid("qmp-ticks")
        axes.add_collection3d(collection)
    labels = axes_labels(
        extents,
        step=float(plot.camera.axis_step),
        center=center,
        text_color=plot.text_color.name(),
        tick_color=plot.tick_color.name(),
    )
    for label in labels:
        x = float(label["sx"])
        y = -float(label["sz"])
        z = float(label["sy"])
        is_axis = label.get("kind") == "axis"
        axes.text(
            x, y, z, str(label["text"]),
            color=str(label["color"]),
            fontsize=(float(plot.font_size) if is_axis else float(plot.tick_font_size))
            * PX_TO_PT,
            fontfamily=plot.font_family,
            fontweight=plot.label_weight if is_axis else plot.font_weight,
            ha="center",
            va="center",
        )


def figure_for(
    plot: Plot3D,
    *,
    xlim: Sequence[float] | None = None,
    ylim: Sequence[float] | None = None,
    zlim: Sequence[float] | None = None,
    size: tuple[float, float] | None = None,
    dpi: float = DEFAULT_DPI,
    transparent: bool = False,
    clip: bool = True,
) -> Figure:
    """A matplotlib ``Figure`` with one 3-D Axes, approximating this scene.

    ``xlim`` / ``ylim`` / ``zlim`` default to the camera's visible clipping-cube bounds;
    ``size`` is the figure size in pixels (default: the live viewport) and ``dpi`` turns it
    into inches.  The camera's orbit angles and target are mapped to ``view_init`` and the
    axis limits.  ``clip=True`` clips meshes and wireframes to the requested box so geometry
    beyond the visible cube does not spill outside the mplot3d axes.

    This is intentionally an approximate hand-off: mplot3d uses painter sorting instead of
    QtQuick3D's depth buffer, does not reproduce the Qt lighting/SSAO, and uses its own
    projection and typography.  Use ``to_image()`` for the live Qt renderer; use this for
    vector output and Matplotlib's ecosystem.  Implicit surfaces are exported through their
    existing triangle meshes, not re-sampled here.
    """
    if not isinstance(clip, bool):
        raise TypeError(f"clip must be a bool, got {clip!r}")
    Figure, FigureCanvasAgg, Poly3DCollection, Line3DCollection = _require()
    dpi = float(dpi)
    if not dpi > 0:
        raise ValueError(f"dpi must be positive, got {dpi!r}")
    if size is None:
        viewport = plot.camera.viewport
        size = (viewport.x(), viewport.y())
    try:
        width, height = float(size[0]), float(size[1])
    except (TypeError, IndexError, KeyError):
        raise ValueError(f"size must be a (width, height) pair, got {size!r}") from None
    if not (width > 0.0 and height > 0.0):
        raise ValueError(f"size must be positive, got {size!r}")

    x_range, y_range, z_range = _visible_ranges(plot, xlim, ylim, zlim)
    extents = (
        (x_range[1] - x_range[0]) * 0.5,
        (y_range[1] - y_range[0]) * 0.5,
        (z_range[1] - z_range[0]) * 0.5,
    )
    center = (
        (x_range[0] + x_range[1]) * 0.5,
        (y_range[0] + y_range[1]) * 0.5,
        (z_range[0] + z_range[1]) * 0.5,
    )
    figure = Figure(figsize=(width / dpi, height / dpi), dpi=dpi)
    FigureCanvasAgg(figure)  # headless canvas: no pyplot, no GUI backend
    axes = figure.add_subplot(111, projection="3d")
    figure.patch.set_facecolor("none" if transparent else plot.background.name())
    axes.set_xlim(*x_range)
    axes.set_ylim(*y_range)
    axes.set_zlim(*z_range)
    axes.set_box_aspect((
        x_range[1] - x_range[0],
        y_range[1] - y_range[0],
        z_range[1] - z_range[0],
    ))
    # Our z-up orbit: yaw 0 looks along -y, while mplot3d's azim 0 looks from +x.
    axes.view_init(elev=plot.camera.pitch, azim=plot.camera.yaw - 90.0)
    # Match the camera's vertical FOV; mplot3d expects focal_length = 1 / tan(FOV / 2).
    axes.set_proj_type(
        "persp",
        focal_length=1.0 / math.tan(math.radians(plot.camera.fov) * 0.5),
    )
    _style_axes(axes, plot, transparent)
    _draw_furniture(axes, plot, extents, center, Line3DCollection)

    lo = (x_range[0], y_range[0], z_range[0])
    hi = (x_range[1], y_range[1], z_range[1])
    for index, obj in enumerate(plot.objects):
        if not obj.visible:
            continue
        triangles = _triangles(obj.mesh, lo, hi, clip)
        if triangles:
            collection = Poly3DCollection(
                triangles,
                facecolors=_rgba(obj.color),
                edgecolors="none",
                linewidths=0.0,
                zsort="average",
            )
            collection.set_gid(f"qmp-mesh-{index}")
            axes.add_collection3d(collection)
        if obj.wireframeVisible:
            segments = _line_segments(obj.wire_mesh, lo, hi, clip)
            if segments:
                collection = Line3DCollection(
                    segments,
                    colors=[_rgba(plot.wire_color, float(obj.wireframeOpacity))],
                    linewidths=plot.line_width * PX_TO_PT,
                )
                collection.set_gid(f"qmp-wire-{index}")
                axes.add_collection3d(collection)
    return figure


def save_via_matplotlib(
    plot: Plot3D,
    path: str,
    *,
    xlim: Sequence[float] | None = None,
    ylim: Sequence[float] | None = None,
    zlim: Sequence[float] | None = None,
    width: float | None = None,
    height: float | None = None,
    dpi: float = DEFAULT_DPI,
    transparent: bool = False,
    clip: bool = True,
) -> None:
    """Write the approximate 3-D hand-off figure with matplotlib's own ``savefig``."""
    size = None
    if width is not None or height is not None:
        viewport = plot.camera.viewport
        size = (
            float(width) if width is not None else viewport.x(),
            float(height) if height is not None else viewport.y(),
        )
    figure = figure_for(
        plot,
        xlim=xlim,
        ylim=ylim,
        zlim=zlim,
        size=size,
        dpi=dpi,
        transparent=transparent,
        clip=clip,
    )
    figure.savefig(str(path), transparent=transparent)
