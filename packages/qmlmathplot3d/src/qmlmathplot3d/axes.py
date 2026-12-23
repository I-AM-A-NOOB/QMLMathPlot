"""Axes, grid and tick-label data for the 3-D explorer.

The geometry is plain z-up math coordinates packed as :class:`SurfaceMesh` tubes, so it
travels through the same QtQuick3D adapter as surfaces and curves.  Labels are returned as
plain dicts in both math and QtQuick3D scene coordinates; the QML overlay projects them
with ``View3D.mapFrom3DScene``.
"""
from __future__ import annotations

import math
from collections.abc import Iterable

from .surface import Point, SurfaceMesh

__all__ = ["bar_mesh", "axes_meshes", "axis_ticks_meshes", "grid_mesh", "axes_labels",
           "nice_range"]

_AXIS_COLORS = {"x": "#e06c5a", "y": "#6fbf73", "z": "#5aa9e6"}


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


def _tick_bands(axis: str, extent: float, step: float,
                length: float) -> list[tuple[Point, Point]]:
    """Short segments along the axis itself, centred on each tick value.

    Perpendicular tick bars lay in the z=0 grid plane and coincided with grid lines (and
    each other at the origin), causing coplanar z-fighting.  Colour bands on the axis avoid
    that entirely: the larger-radius tick tube replaces the axis surface locally.
    """
    count = int(math.floor(extent / step + 1e-9))
    segments: list[tuple[Point, Point]] = []
    half = length * 0.5
    for k in range(-count, count + 1):
        value = k * step
        lo = max(-extent, value - half)
        hi = min(extent, value + half)
        if hi <= lo:
            continue
        if axis == "x":
            segments.append(((lo, 0.0, 0.0), (hi, 0.0, 0.0)))
        elif axis == "y":
            segments.append(((0.0, lo, 0.0), (0.0, hi, 0.0)))
        else:
            segments.append(((0.0, 0.0, lo), (0.0, 0.0, hi)))
    return segments


def axes_meshes(extent: float = 3.0, *, axis_radius: float = 0.012) -> dict[str, SurfaceMesh]:
    """Return one mesh per coordinate axis (main line only; see axis_ticks_meshes)."""
    if extent <= 0.0:
        raise ValueError("extent must be positive")
    if axis_radius <= 0.0:
        raise ValueError("axis_radius must be positive")
    return {
        "x": bar_mesh([((-extent, 0.0, 0.0), (extent, 0.0, 0.0))], axis_radius),
        "y": bar_mesh([((0.0, -extent, 0.0), (0.0, extent, 0.0))], axis_radius),
        "z": bar_mesh([((0.0, 0.0, -extent), (0.0, 0.0, extent))], axis_radius),
    }


def axis_ticks_meshes(extent: float = 3.0, *, step: float = 1.0,
                      tick_radius: float = 0.017,
                      tick_length: float = 0.12) -> dict[str, SurfaceMesh]:
    """Light-coloured tick bands along each axis (no perpendicular tick bars)."""
    if extent <= 0.0 or step <= 0.0:
        raise ValueError("extent and step must be positive")
    if tick_radius <= 0.0 or tick_length <= 0.0:
        raise ValueError("tick_radius and tick_length must be positive")
    return {
        axis: bar_mesh(_tick_bands(axis, extent, step, tick_length), tick_radius)
        for axis in ("x", "y", "z")
    }


def grid_mesh(extent: float = 3.0, *, step: float = 1.0,
              radius: float = 0.004) -> SurfaceMesh:
    """Return the z=0 grid lines (the two axes are omitted)."""
    if extent <= 0.0 or step <= 0.0:
        raise ValueError("extent and step must be positive")
    segments: list[tuple[Point, Point]] = []
    count = int(math.floor(extent / step + 1e-9))
    for k in range(-count, count + 1):
        if k == 0:
            continue
        value = k * step
        segments.append(((-extent, value, 0.0), (extent, value, 0.0)))
        segments.append(((value, -extent, 0.0), (value, extent, 0.0)))
    return bar_mesh(segments, radius)


def axes_labels(extent: float = 3.0) -> list[dict[str, object]]:
    """Axis names and a few tick labels, in math and QtQuick3D scene coordinates."""
    labels: list[dict[str, object]] = []

    def add(x: float, y: float, z: float, text: str, color: str) -> None:
        labels.append({
            "text": text, "color": color,
            # QtQuick3D is Y-up; math (x, y, z) -> scene (x, z, -y).
            "sx": x, "sy": z, "sz": -y,
        })

    for axis, (x, y, z) in (("x", (1.0, 0.0, 0.0)), ("y", (0.0, 1.0, 0.0)),
                            ("z", (0.0, 0.0, 1.0))):
        color = _AXIS_COLORS[axis]
        offset = max(0.15, extent * 0.12)
        add(x * (extent + offset), y * (extent + offset), z * (extent + offset),
            axis.upper(), color)
        add(x * -extent, y * -extent, z * -extent, f"{-extent:g}", "#c8ccd2")
        add(x * extent, y * extent, z * extent, f"{extent:g}", "#c8ccd2")
    # one origin label
    add(0.0, 0.0, 0.0, "0", "#c8ccd2")
    return labels
