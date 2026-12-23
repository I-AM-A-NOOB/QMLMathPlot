from __future__ import annotations

import pytest
from qmlmathplot3d import axes_labels, axes_meshes, bar_mesh, grid_mesh


def test_axis_meshes_contain_lines_and_ticks() -> None:
    meshes = axes_meshes(3.0, step=1.0)
    assert set(meshes) == {"x", "y", "z"}
    for mesh in meshes.values():
        assert mesh.vertex_count > 0
        assert mesh.triangle_count > 0
        assert mesh.bounds_min[0] <= mesh.bounds_max[0]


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
