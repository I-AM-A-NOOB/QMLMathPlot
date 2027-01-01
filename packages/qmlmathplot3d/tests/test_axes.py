from __future__ import annotations

import math

import pytest

from qmlmathplot3d import (
    axes_labels,
    axes_meshes,
    axis_ticks_meshes,
    bar_mesh,
    camera_axis_layout,
    grid_mesh,
    nice_range,
)


def test_axis_meshes_are_lines_and_ticks_are_perpendicular_marks() -> None:
    meshes = axes_meshes(3.0)
    assert set(meshes) == {"x", "y", "z"}
    x_axis = meshes["x"]
    assert x_axis.vertex_count > 0
    # The x-axis tube stays thin in y/z.
    assert x_axis.bounds_min[1] > -0.013 and x_axis.bounds_max[1] < 0.013
    assert x_axis.bounds_min[2] > -0.012 and x_axis.bounds_max[2] < 0.012

    ticks = axis_ticks_meshes(3.0, step=1.0)
    assert set(ticks) == {"x", "y", "z"}
    x_ticks = ticks["x"]
    assert x_ticks.vertex_count > 0
    # Matplotlib-style marks are centered on each axis tick and extend perpendicular.
    assert x_ticks.bounds_min[0] == pytest.approx(-3.0, abs=0.03)
    assert x_ticks.bounds_max[0] == pytest.approx(3.0, abs=0.03)
    assert x_ticks.bounds_max[1] > 0.05
    assert x_ticks.bounds_min[1] < -0.05
    assert x_ticks.bounds_min[2] > -0.015 and x_ticks.bounds_max[2] < 0.015
    y_ticks = ticks["y"]
    assert y_ticks.bounds_max[0] > 0.05 and y_ticks.bounds_min[0] < -0.05
    z_ticks = ticks["z"]
    assert z_ticks.bounds_max[0] > 0.05 and z_ticks.bounds_min[0] < -0.05


def test_grid_is_a_z_zero_plane_of_bars() -> None:
    mesh = grid_mesh(3.0, step=1.0, radius=0.01)
    assert mesh.vertex_count > 0
    assert -0.0101 <= mesh.bounds_min[2] <= -0.008
    assert 0.008 <= mesh.bounds_max[2] <= 0.0101
    assert -3.011 <= mesh.bounds_min[0] <= -3.0
    assert 3.0 <= mesh.bounds_max[1] <= 3.011


def test_labels_are_mapped_from_z_up_math_to_y_up_scene() -> None:
    labels = axes_labels(3.0)
    by_text = {str(label["text"]): label for label in labels}
    assert {"x", "y", "z", "0"} <= set(by_text)
    # Math +Y maps to scene -Z; math +Z maps to scene +Y.
    assert by_text["y"]["sx"] == pytest.approx(0.0)
    assert by_text["y"]["sy"] == pytest.approx(0.0)
    assert float(by_text["y"]["sz"]) < 0.0
    assert by_text["z"]["sx"] == pytest.approx(0.0)
    assert float(by_text["z"]["sy"]) > 0.0
    assert by_text["z"]["sz"] == pytest.approx(0.0)


def test_grid_linestyle_draws_dashes_and_dots() -> None:
    solid = grid_mesh(2.0, step=1.0, radius=0.01)
    dashed = grid_mesh(2.0, step=1.0, radius=0.01, line_style="--")
    dotted = grid_mesh(2.0, step=1.0, radius=0.01, line_style=":")
    assert dashed.vertex_count > solid.vertex_count * 2
    assert dotted.vertex_count > dashed.vertex_count
    assert dashed.bounds_min[2] == pytest.approx(solid.bounds_min[2])
    assert dashed.bounds_max[2] == pytest.approx(solid.bounds_max[2])
    # Dashes do not close across the line: the dashed mesh has more separate tubes.
    assert dotted.triangle_count > 0


def test_axes_pin_to_cube_faces_when_zero_leaves_the_visible_range() -> None:
    # Visible cube is x [3, 7], y [4, 8], z [5, 9]: the zero planes are all outside.
    meshes = axes_meshes(2.0, center=(5.0, 6.0, 7.0), axis_radius=0.01)
    x_axis = meshes["x"]
    assert x_axis.bounds_min[0] == pytest.approx(3.0, abs=0.02)
    assert x_axis.bounds_max[0] == pytest.approx(7.0, abs=0.02)
    assert x_axis.bounds_min[1] == pytest.approx(4.0, abs=0.02)
    assert x_axis.bounds_max[1] == pytest.approx(4.0, abs=0.02)
    assert x_axis.bounds_min[2] == pytest.approx(5.0, abs=0.02)
    assert x_axis.bounds_max[2] == pytest.approx(5.0, abs=0.02)

    y_axis = meshes["y"]
    assert y_axis.bounds_min[0] == pytest.approx(3.0, abs=0.02)
    assert y_axis.bounds_max[0] == pytest.approx(3.0, abs=0.02)
    assert y_axis.bounds_min[1] == pytest.approx(4.0, abs=0.02)
    assert y_axis.bounds_max[1] == pytest.approx(8.0, abs=0.02)
    assert y_axis.bounds_min[2] == pytest.approx(5.0, abs=0.02)
    assert y_axis.bounds_max[2] == pytest.approx(5.0, abs=0.02)

    z_axis = meshes["z"]
    assert z_axis.bounds_min[0] == pytest.approx(3.0, abs=0.02)
    assert z_axis.bounds_max[0] == pytest.approx(3.0, abs=0.02)
    assert z_axis.bounds_min[1] == pytest.approx(4.0, abs=0.02)
    assert z_axis.bounds_max[1] == pytest.approx(4.0, abs=0.02)
    assert z_axis.bounds_min[2] == pytest.approx(5.0, abs=0.02)
    assert z_axis.bounds_max[2] == pytest.approx(9.0, abs=0.02)


def test_axis_clamping_is_independent_per_transverse_axis() -> None:
    # x range contains 0, y is above 0 (pinned to y=4), z is below 0 (pinned to z=-5).
    meshes = axes_meshes(2.0, center=(0.0, 6.0, -7.0), axis_radius=0.01)
    x_axis = meshes["x"]
    assert x_axis.bounds_min[1] == pytest.approx(4.0, abs=0.02)
    assert x_axis.bounds_max[1] == pytest.approx(4.0, abs=0.02)
    assert x_axis.bounds_min[2] == pytest.approx(-5.0, abs=0.02)
    assert x_axis.bounds_max[2] == pytest.approx(-5.0, abs=0.02)
    y_axis = meshes["y"]
    assert y_axis.bounds_min[0] == pytest.approx(0.0, abs=0.02)
    assert y_axis.bounds_min[2] == pytest.approx(-5.0, abs=0.02)
    assert y_axis.bounds_max[2] == pytest.approx(-5.0, abs=0.02)
    z_axis = meshes["z"]
    assert z_axis.bounds_min[0] == pytest.approx(0.0, abs=0.02)
    assert z_axis.bounds_min[1] == pytest.approx(4.0, abs=0.02)
    assert z_axis.bounds_max[1] == pytest.approx(4.0, abs=0.02)


def test_ticks_and_labels_follow_pinned_axes() -> None:
    ticks = axis_ticks_meshes(2.0, step=1.0, tick_radius=0.01, tick_length=0.4,
                              center=(5.0, 6.0, 7.0))
    # Pinned x-axis at y=4, z=5; its ticks extend inward into the cube (y 4..4.4).
    x_ticks = ticks["x"]
    assert x_ticks.bounds_min[1] == pytest.approx(4.0, abs=0.02)
    assert x_ticks.bounds_max[1] == pytest.approx(4.4, abs=0.02)
    assert x_ticks.bounds_min[2] == pytest.approx(5.0, abs=0.02)
    assert x_ticks.bounds_max[2] == pytest.approx(5.0, abs=0.02)

    labels = axes_labels((2.0, 2.0, 2.0), step=1.0, center=(5.0, 6.0, 7.0))
    assert all(label["kind"] != "origin" for label in labels)
    x_tick = next(label for label in labels
                  if label["axis"] == "x" and label["text"] == "5")
    # x tick labels sit on the pinned x-axis; scene coords are (x, z, -y).
    assert x_tick["sx"] == pytest.approx(5.0)
    assert x_tick["sy"] == pytest.approx(5.0)
    assert x_tick["sz"] == pytest.approx(-4.0)
    # Axis names ride the pinned axes too.
    by_text = {str(label["text"]): label for label in labels
               if label["kind"] == "axis"}
    assert by_text["x"]["sy"] == pytest.approx(5.0)
    assert by_text["x"]["sz"] == pytest.approx(-4.0)
    assert by_text["z"]["sx"] == pytest.approx(3.0)
    assert by_text["z"]["sz"] == pytest.approx(-4.0)


def test_bar_mesh_rejects_bad_parameters() -> None:
    with pytest.raises(ValueError):
        bar_mesh([], 0.0)
    with pytest.raises(ValueError):
        bar_mesh([], 0.1, sides=2)
    with pytest.raises(ValueError):
        axes_meshes(0.0)
    with pytest.raises(ValueError):
        grid_mesh(3.0, step=0.0)


def test_nice_range_covers_bounds_with_nice_steps() -> None:
    assert nice_range((-3.0, -3.0, -1.0), (3.0, 3.0, 1.0)) == (3.0, 1.0)
    assert nice_range((-1.0, -1.0, -1.0), (1.0, 1.0, 1.0)) == (1.0, 0.5)
    assert nice_range((-2.1, -1.0, -2.1), (2.1, 1.0, 2.1)) == (3.0, 1.0)
    assert nice_range((-0.1, -0.1, -0.1), (0.1, 0.1, 0.1)) == (0.1, 0.05)
    assert nice_range((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)) == (1.0, 0.5)


def test_camera_axis_layout_follows_zoom():
    extents, step = camera_axis_layout(8.33, 45.0, 900, 700)
    assert extents == pytest.approx((3.136886, 3.136886, 2.439801))
    assert step == pytest.approx(0.5)
    near_extents, near_step = camera_axis_layout(4.0, 45.0, 900, 700)
    assert near_extents == pytest.approx((1.506308, 1.506308, 1.171573))
    assert near_step == pytest.approx(0.2)
    far_extents, far_step = camera_axis_layout(15.0, 45.0, 900, 700)
    assert far_extents == pytest.approx((5.648655, 5.648655, 4.393398))
    assert far_step == pytest.approx(1.0)


def test_camera_axis_horizontal_diagonal_equals_viewport_width():
    """GGB's clipping cube uses medium reduction: horizontal plane diagonal = width."""
    distance, fov, width, height = 8.33, 45.0, 900, 700
    extents, _ = camera_axis_layout(distance, fov, width, height)
    wpp = 2.0 * distance * math.tan(math.radians(fov) * 0.5) / height
    projected_diagonal = 2.0 * extents[0] * math.sqrt(2.0) / wpp
    assert projected_diagonal == pytest.approx(width)
    # reduction=2 is GGB's large cube: the horizontal diagonal is sqrt(2) * width.
    large, _ = camera_axis_layout(distance, fov, width, height, reduction=2)
    large_diagonal = 2.0 * large[0] * math.sqrt(2.0) / wpp
    assert large_diagonal == pytest.approx(width * math.sqrt(2.0))


def test_axes_labels_can_include_tick_values():
    labels = axes_labels((2.0, 2.0, 1.0), step=0.5)
    texts = [entry["text"] for entry in labels]
    assert texts.count("0") == 1
    assert "2" in texts and "-2" in texts
    assert "1" in texts and "-1" in texts


def test_tick_labels_carry_axis_metadata_for_screen_normal_offset():
    labels = axes_labels((2.0, 2.0, 1.0), step=0.5)
    ticks = [entry for entry in labels if entry["kind"] == "tick"]
    assert ticks
    assert {entry["axis"] for entry in ticks} == {"x", "y", "z"}
    assert any(entry["kind"] == "origin" and entry["text"] == "0" for entry in labels)
    assert any(entry["kind"] == "axis" and entry["text"] == "x" for entry in labels)


def test_axis_labels_use_a_single_matplotlib_style_colour() -> None:
    labels = axes_labels(2.0, step=1.0, text_color="#123456", tick_color="#654321")
    axes = [entry for entry in labels if entry["kind"] == "axis"]
    ticks = [entry for entry in labels if entry["kind"] in ("tick", "origin")]
    assert axes and all(entry["color"] == "#123456" for entry in axes)
    assert ticks and all(entry["color"] == "#654321" for entry in ticks)
    assert {entry["text"] for entry in axes} == {"x", "y", "z"}
