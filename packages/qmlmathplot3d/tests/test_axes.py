from __future__ import annotations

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


def test_axis_meshes_are_lines_and_tick_bands_stay_on_the_axis() -> None:
    meshes = axes_meshes(3.0)
    assert set(meshes) == {"x", "y", "z"}
    x_axis = meshes["x"]
    assert x_axis.vertex_count > 0
    # No perpendicular tick bars: the x-axis tube stays thin in y/z.
    assert x_axis.bounds_min[1] > -0.013 and x_axis.bounds_max[1] < 0.013
    assert x_axis.bounds_min[2] > -0.012 and x_axis.bounds_max[2] < 0.012

    ticks = axis_ticks_meshes(3.0, step=1.0)
    assert set(ticks) == {"x", "y", "z"}
    x_ticks = ticks["x"]
    assert x_ticks.vertex_count > 0
    assert x_ticks.bounds_min[0] == pytest.approx(-3.0)
    assert x_ticks.bounds_max[0] == pytest.approx(3.0)
    # Tick bands are along the axis, not perpendicular bars.
    assert x_ticks.bounds_max[1] < 0.02
    assert x_ticks.bounds_min[2] > -0.016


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
    assert {"X", "Y", "Z", "0"} <= set(by_text)
    # Math +Y maps to scene -Z; math +Z maps to scene +Y.
    assert by_text["Y"]["sx"] == pytest.approx(0.0)
    assert by_text["Y"]["sy"] == pytest.approx(0.0)
    assert float(by_text["Y"]["sz"]) < 0.0
    assert by_text["Z"]["sx"] == pytest.approx(0.0)
    assert float(by_text["Z"]["sy"]) > 0.0
    assert by_text["Z"]["sz"] == pytest.approx(0.0)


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
    assert extents == pytest.approx((4.5, 4.5, 3.5))
    assert step == pytest.approx(0.5)
    near_extents, near_step = camera_axis_layout(4.0, 45.0, 900, 700)
    assert near_extents == pytest.approx((2.2, 2.2, 1.8))
    assert near_step == pytest.approx(0.2)
    far_extents, far_step = camera_axis_layout(15.0, 45.0, 900, 700)
    assert far_extents == pytest.approx((8.0, 8.0, 7.0))
    assert far_step == pytest.approx(1.0)


def test_axes_labels_can_include_tick_values():
    labels = axes_labels((2.0, 2.0, 1.0), step=0.5)
    texts = [entry["text"] for entry in labels]
    assert texts.count("0") == 1
    assert "2" in texts and "-2" in texts
    assert "1" in texts and "-1" in texts
