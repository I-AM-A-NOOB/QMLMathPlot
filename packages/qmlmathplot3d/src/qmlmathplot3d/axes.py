"""Axes, grid and tick-label data for the 3-D explorer.

The geometry is plain z-up math coordinates packed as :class:`SurfaceMesh` tubes, so it
travels through the same QtQuick3D adapter as surfaces and curves.  Labels are returned as
plain dicts in both math and QtQuick3D scene coordinates; the QML overlay projects them
with ``View3D.mapFrom3DScene``.

The arrangement stays GeoGebra's: three zero-centred coordinate axes and the z=0 grid
plane.  The default appearance follows Matplotlib (neutral axes, perpendicular tick marks,
lower-case axis names); themes change colours/widths through :mod:`qmlmathplot3d.themes`.
"""
from __future__ import annotations

import math
from collections.abc import Iterable

from .surface import Point, SurfaceMesh

__all__ = ["bar_mesh", "axes_meshes", "axis_ticks_meshes", "grid_mesh", "axes_labels",
           "nice_range"]

def _sub(a: Point, b: Point) -> Point:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a: Point, b: Point) -> Point:
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _norm(a: Point) -> Point:
    length = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
    if length <= 1e-12:
        return (0.0, 0.0, 0.0)
    return (a[0] / length, a[1] / length, a[2] / length)


def _mesh(positions: list[Point], normals: list[Point], indices: list[int]) -> SurfaceMesh:
    if not positions:
        return SurfaceMesh((), (), (), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    smin = (min(p[0] for p in positions), min(p[1] for p in positions),
            min(p[2] for p in positions))
    smax = (max(p[0] for p in positions), max(p[1] for p in positions),
            max(p[2] for p in positions))
    return SurfaceMesh(tuple(positions), tuple(normals), tuple(indices), smin, smax)


def bar_mesh(segments: Iterable[tuple[Point, Point]], radius: float,
             sides: int = 6) -> SurfaceMesh:
    """Build round bars for a list of math-coordinate segments."""
    if radius <= 0.0:
        raise ValueError("radius must be positive")
    if sides < 3:
        raise ValueError("sides must be at least 3")
    positions: list[Point] = []
    normals: list[Point] = []
    indices: list[int] = []
    for p0, p1 in segments:
        d = _sub(p1, p0)
        if math.sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]) <= 1e-12:
            continue
        d = _norm(d)
        ref: Point = (0.0, 0.0, 1.0) if abs(d[2]) < 0.9 else (1.0, 0.0, 0.0)
        u = _norm(_cross(d, ref))
        v = _cross(d, u)
        base = len(positions)
        for p in (p0, p1):
            for i in range(sides):
                angle = 2.0 * math.pi * i / sides
                c, s = math.cos(angle), math.sin(angle)
                n = (u[0] * c + v[0] * s, u[1] * c + v[1] * s, u[2] * c + v[2] * s)
                normals.append(n)
                positions.append((p[0] + n[0] * radius, p[1] + n[1] * radius,
                                  p[2] + n[2] * radius))
        for i in range(sides):
            j = (i + 1) % sides
            a0, b0 = base + i, base + j
            a1, b1 = base + sides + i, base + sides + j
            indices.extend((a0, b0, b1, a0, b1, a1))
    return _mesh(positions, normals, indices)


def _extents3(extent: float | tuple[float, float, float]) -> tuple[float, float, float]:
    if isinstance(extent, (int, float)):
        e = float(extent)
        if e <= 0.0:
            raise ValueError("extent must be positive")
        return (e, e, e)
    if len(extent) != 3 or any(float(v) <= 0.0 for v in extent):
        raise ValueError("extent tuple must contain three positive values")
    return (float(extent[0]), float(extent[1]), float(extent[2]))


def _nice_step_leq(value: float) -> float:
    """Largest 1/2/5 * 10^n not exceeding ``value`` (GeoGebra's tick rule)."""
    exponent = math.floor(math.log10(value))
    scale = 10.0 ** exponent
    fraction = value / scale
    if fraction > 5.0:
        return 5.0 * scale
    if fraction > 2.0:
        return 2.0 * scale
    return scale


# GeoGebra's clipping-cube reductions (DrawClippingCube3D.REDUCTION_VALUES).  The default
# is MEDIUM: the horizontal plane's projected diagonal equals the viewport width, which is
# what GGB uses to keep the clipping cube inside the view while rotating.
_GGB_REDUCTION_VALUES = (
    (1.0 - 1.0 / math.sqrt(3.0)) / 2.0,
    (1.0 - 1.0 / math.sqrt(2.0)) / 2.0,
    0.0,
)


def camera_axis_layout(distance: float, fov_deg: float, width: int, height: int,
                       *, target_pixels: float = 100.0,
                       reduction: int = 1) -> tuple[tuple[float, float, float], float]:
    """Axis extents and tick step that follow the camera scale.

    Mirrors GGB's clipping-cube bounds (medium reduction) and ``setAxesIntervals`` rule:
    the horizontal x/y plane is scaled so its projected diagonal equals the viewport width,
    z follows the viewport height, and the major tick step is the largest 1/2/5 * 10^n
    at most ``target_pixels`` apart.  ``reduction`` 0/1/2 selects GGB's small/medium/large
    clipping cube.
    """
    if distance <= 0.0 or width <= 0 or height <= 0 or not (1.0 < fov_deg < 179.0):
        raise ValueError("invalid camera layout parameters")
    if reduction not in (0, 1, 2):
        raise ValueError("reduction must be 0, 1 or 2")
    world_per_pixel = 2.0 * distance * math.tan(math.radians(fov_deg) * 0.5) / height
    factor = 1.0 - 2.0 * _GGB_REDUCTION_VALUES[reduction]
    half_width = width * world_per_pixel * 0.5 * factor
    half_height = height * world_per_pixel * 0.5 * factor
    step = _nice_step_leq(target_pixels * world_per_pixel)
    return (half_width, half_width, half_height), float(step)


def nice_range(bounds_min: Point, bounds_max: Point) -> tuple[float, float]:
    """Pick a symmetric axis extent and a 1/2/5 tick step covering a mesh's bounds.

    The result is ``(extent, step)`` with ``extent`` an integer multiple of ``step`` and at
    least large enough to contain every coordinate; zero/degenerate bounds fall back to
    ``(1.0, 0.5)``.
    """
    values = [abs(v) for v in (*bounds_min, *bounds_max) if math.isfinite(v)]
    max_abs = max(values, default=0.0)
    if max_abs <= 1e-12:
        return 1.0, 0.5
    raw = max_abs / 3.0
    exponent = math.floor(math.log10(raw))
    scale = 10.0 ** exponent
    fraction = raw / scale
    if fraction <= 1.0:
        step = scale
    elif fraction <= 2.0:
        step = 2.0 * scale
    elif fraction <= 5.0:
        step = 5.0 * scale
    else:
        step = 10.0 * scale
    extent = math.ceil(max_abs / step - 1e-9) * step
    return float(extent), float(step)


def _tick_marks(axis: str, extent: float, step: float, length: float,
                center: float = 0.0) -> list[tuple[Point, Point]]:
    """Short perpendicular tick marks centered on each visible axis tick.

    Matplotlib's 3-D axes show tick marks, not the long bright bands GeoGebra uses to
    replace the axis surface locally.  Keeping them centered on the axis avoids a
    one-sided offset while preserving the zero-centred axis layout.
    """
    lo_bound, hi_bound = center - extent, center + extent
    k0 = int(math.ceil(lo_bound / step - 1e-9))
    k1 = int(math.floor(hi_bound / step + 1e-9))
    segments: list[tuple[Point, Point]] = []
    half = length * 0.5
    for k in range(k0, k1 + 1):
        value = k * step
        if axis == "x":
            segments.append(((value, -half, 0.0), (value, half, 0.0)))
        elif axis == "y":
            segments.append(((-half, value, 0.0), (half, value, 0.0)))
        else:
            segments.append(((-half, 0.0, value), (half, 0.0, value)))
    return segments


def axes_meshes(extent: float | tuple[float, float, float] = 3.0, *,
                axis_radius: float = 0.012,
                center: Point = (0.0, 0.0, 0.0)) -> dict[str, SurfaceMesh]:
    """Return one mesh per coordinate axis, covering the visible range around ``center``."""
    ex, ey, ez = _extents3(extent)
    if axis_radius <= 0.0:
        raise ValueError("axis_radius must be positive")
    cx, cy, cz = (float(v) for v in center)
    return {
        "x": bar_mesh([((cx - ex, 0.0, 0.0), (cx + ex, 0.0, 0.0))], axis_radius),
        "y": bar_mesh([((0.0, cy - ey, 0.0), (0.0, cy + ey, 0.0))], axis_radius),
        "z": bar_mesh([((0.0, 0.0, cz - ez), (0.0, 0.0, cz + ez))], axis_radius),
    }


def axis_ticks_meshes(extent: float | tuple[float, float, float] = 3.0, *,
                      step: float = 1.0,
                      tick_radius: float = 0.012,
                      tick_length: float = 0.12,
                      center: Point = (0.0, 0.0, 0.0)) -> dict[str, SurfaceMesh]:
    """Matplotlib-style perpendicular tick marks on each axis."""
    ex, ey, ez = _extents3(extent)
    if step <= 0.0:
        raise ValueError("step must be positive")
    if tick_radius <= 0.0 or tick_length <= 0.0:
        raise ValueError("tick_radius and tick_length must be positive")
    cx, cy, cz = (float(v) for v in center)
    return {
        "x": bar_mesh(_tick_marks("x", ex, step, tick_length, cx), tick_radius),
        "y": bar_mesh(_tick_marks("y", ey, step, tick_length, cy), tick_radius),
        "z": bar_mesh(_tick_marks("z", ez, step, tick_length, cz), tick_radius),
    }


def _dash_pattern(style: str) -> tuple[tuple[float, float], ...]:
    """Repeat distances for a Matplotlib linestyle, as fractions of the tick step."""
    if style in ("", "solid", "-"):
        return ()
    if style in ("--", "dashed"):
        return ((0.14, 0.10),)
    if style in (":", "dotted"):
        return ((0.025, 0.08),)
    if style in ("-.", "dashdot"):
        return ((0.14, 0.06), (0.025, 0.06))
    return ()


def _dash_segments(p0: Point, p1: Point, step: float,
                   pattern: tuple[tuple[float, float], ...]) -> list[tuple[Point, Point]]:
    if not pattern:
        return [(p0, p1)]
    dx, dy, dz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    if length <= 1e-12:
        return []
    segments: list[tuple[Point, Point]] = []
    distance = 0.0
    pattern_index = 0
    draw = True
    while distance < length - 1e-12:
        dash, gap = pattern[pattern_index]
        span = max(1e-9, step * (dash if draw else gap))
        end = min(length, distance + span)
        if draw:
            t0, t1 = distance / length, end / length
            segments.append((
                (p0[0] + dx * t0, p0[1] + dy * t0, p0[2] + dz * t0),
                (p0[0] + dx * t1, p0[1] + dy * t1, p0[2] + dz * t1),
            ))
        distance = end
        if draw:
            draw = False
        else:
            draw = True
            pattern_index = (pattern_index + 1) % len(pattern)
    return segments


def grid_mesh(extent: float | tuple[float, float, float] = 3.0, *, step: float = 1.0,
              radius: float = 0.004,
              center: Point = (0.0, 0.0, 0.0),
              line_style: str = "-") -> SurfaceMesh:
    """Return the z=0 grid lines over the visible x/y range around ``center``.

    ``line_style`` mirrors Matplotlib's ``grid.linestyle``; dashed/dotted grids emit thin
    bar dashes rather than one continuous tube, so the theme's line style is visible in
    the 3-D view as well.
    """
    ex, ey, _ = _extents3(extent)
    if step <= 0.0:
        raise ValueError("step must be positive")
    cx, cy, _cz = (float(v) for v in center)
    x0, x1 = cx - ex, cx + ex
    y0, y1 = cy - ey, cy + ey
    raw_segments: list[tuple[Point, Point]] = []
    kx0 = int(math.ceil(x0 / step - 1e-9))
    kx1 = int(math.floor(x1 / step + 1e-9))
    for k in range(kx0, kx1 + 1):
        if k == 0:
            continue
        raw_segments.append(((k * step, y0, 0.0), (k * step, y1, 0.0)))
    ky0 = int(math.ceil(y0 / step - 1e-9))
    ky1 = int(math.floor(y1 / step + 1e-9))
    for k in range(ky0, ky1 + 1):
        if k == 0:
            continue
        raw_segments.append(((x0, k * step, 0.0), (x1, k * step, 0.0)))
    pattern = _dash_pattern(line_style)
    segments: list[tuple[Point, Point]] = []
    for p0, p1 in raw_segments:
        segments.extend(_dash_segments(p0, p1, step, pattern))
    return bar_mesh(segments, radius)


def axes_labels(extent: float | tuple[float, float, float] = 3.0, *,
                step: float | None = None,
                center: Point = (0.0, 0.0, 0.0),
                text_color: str = "#000000",
                tick_color: str | None = None) -> list[dict[str, object]]:
    """Axis names and visible tick labels, in math and QtQuick3D scene coordinates.

    Matplotlib-style neutral labels: lower-case axis names and the same text colour for
    every axis (the 3-D view no longer colours X/Y/Z separately).
    """
    ex, ey, ez = _extents3(extent)
    cx, cy, cz = (float(v) for v in center)
    extents = {"x": ex, "y": ey, "z": ez}
    centers = {"x": cx, "y": cy, "z": cz}
    tick_color = text_color if tick_color is None else tick_color
    labels: list[dict[str, object]] = []

    def add(x: float, y: float, z: float, text: str, color: str,
            axis: str | None = None, kind: str = "origin") -> None:
        labels.append({
            "text": text, "color": color,
            # QtQuick3D is Y-up; math (x, y, z) -> scene (x, z, -y).
            "sx": x, "sy": z, "sz": -y,
            "axis": axis, "kind": kind,
        })

    def axis_point(axis: str, value: float) -> tuple[float, float, float]:
        if axis == "x":
            return (value, 0.0, 0.0)
        if axis == "y":
            return (0.0, value, 0.0)
        return (0.0, 0.0, value)

    for axis, (x, y, z) in (("x", (1.0, 0.0, 0.0)), ("y", (0.0, 1.0, 0.0)),
                            ("z", (0.0, 0.0, 1.0))):
        e = extents[axis]
        c = centers[axis]
        offset = max(0.15, e * 0.12)
        add(x * (c + e + offset), y * (c + e + offset), z * (c + e + offset),
            axis, text_color, axis, "axis")
        if step is None:
            add(x * (c - e), y * (c - e), z * (c - e), f"{c - e:g}", tick_color,
                axis, "tick")
            add(x * (c + e), y * (c + e), z * (c + e), f"{c + e:g}", tick_color,
                axis, "tick")
        else:
            k0 = int(math.ceil((c - e) / step - 1e-9))
            k1 = int(math.floor((c + e) / step + 1e-9))
            for k in range(k0, k1 + 1):
                if k == 0:
                    continue
                px, py, pz = axis_point(axis, k * step)
                add(px, py, pz, f"{k * step:g}", tick_color, axis, "tick")
    # one origin label (the QML overlay hides it when it projects off screen)
    add(0.0, 0.0, 0.0, "0", tick_color, None, "origin")
    return labels
