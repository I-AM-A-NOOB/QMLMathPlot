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

__all__ = ["bar_mesh", "axes_meshes", "grid_mesh", "axes_labels"]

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


def _ticks(axis: str, extent: float, step: float, length: float) -> list[tuple[Point, Point]]:
    count = int(math.floor(extent / step + 1e-9))
    segments: list[tuple[Point, Point]] = []
    for k in range(-count, count + 1):
        value = k * step
        if axis == "x":
            segments.append(((value, -length, 0.0), (value, length, 0.0)))
        elif axis == "y":
            segments.append(((-length, value, 0.0), (length, value, 0.0)))
        else:
            segments.append(((-length, 0.0, value), (length, 0.0, value)))
    return segments


def axes_meshes(extent: float = 3.0, *, step: float = 1.0,
                axis_radius: float = 0.012,
                tick_length: float = 0.10) -> dict[str, SurfaceMesh]:
    """Return one mesh per coordinate axis (main line plus its tick marks)."""
    if extent <= 0.0 or step <= 0.0:
        raise ValueError("extent and step must be positive")
    return {
        "x": bar_mesh(
            [((-extent, 0.0, 0.0), (extent, 0.0, 0.0)),
             *_ticks("x", extent, step, tick_length)], axis_radius),
        "y": bar_mesh(
            [((0.0, -extent, 0.0), (0.0, extent, 0.0)),
             *_ticks("y", extent, step, tick_length)], axis_radius),
        "z": bar_mesh(
            [((0.0, 0.0, -extent), (0.0, 0.0, extent)),
             *_ticks("z", extent, step, tick_length)], axis_radius),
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
        add(x * (extent + 0.35), y * (extent + 0.35), z * (extent + 0.35),
            axis.upper(), color)
        add(x * -extent, y * -extent, z * -extent, f"{-extent:g}", "#c8ccd2")
        add(x * extent, y * extent, z * extent, f"{extent:g}", "#c8ccd2")
    # one origin label
    add(0.0, 0.0, 0.0, "0", "#c8ccd2")
    return labels
