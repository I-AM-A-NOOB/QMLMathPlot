"""P3b: the Python CurvePlotter against GGB's real CurveSegmentPlotter path."""
from __future__ import annotations

import ggb_curve_plotter_oracle
import ggb_oracle
import pytest

from qmlmathplot.curveplotter import PlotView, plot_curve, world_stroke_vertices


def _view(data: dict) -> PlotView:
    view = data["view"]
    return PlotView(view["xmin"], view["xmax"], view["ymin"], view["ymax"],
                    view["width"], view["height"])


@pytest.mark.parametrize("name", ggb_curve_plotter_oracle.names())
def test_the_curve_plotter_matches_ggb(name: str) -> None:
    data = ggb_curve_plotter_oracle.load(name)
    assert data.get("error") is None, (name, data.get("error"))
    expression = ggb_oracle.sympy_expr(data["expression"])
    view = _view(data)
    actual = plot_curve(expression, view, view.xmin, view.xmax)
    expected = data["operations"]
    assert len(actual) == len(expected), name
    for index, (got, want) in enumerate(zip(actual, expected)):
        assert got[0] == want["op"], (name, index, got, want)
        if got[0] in {"MOVE_TO", "LINE_TO", "CORNER"}:
            assert got[1] == pytest.approx(want["x"], abs=1e-8), (name, index, got, want)
            assert got[2] == pytest.approx(want["y"], abs=1e-8), (name, index, got, want)

def test_world_stroke_sparse_joins_halve_dense_polylines() -> None:
    points = 1000
    operations = [("MOVE_TO", -6.0, 0.0)]
    operations.extend(("LINE_TO", -6.0 + 12.0 * i / (points - 1), 0.0)
                      for i in range(1, points))
    _, full = world_stroke_vertices(operations)
    _, sparse = world_stroke_vertices(operations, sparse_joins=True)
    assert full == (points - 1) * 6 + points * 6       # segment quads + a disc per point
    assert sparse == (points - 1) * 6 + 2 * 6          # segment quads + endpoint discs


def test_world_stroke_keeps_a_sharp_corner() -> None:
    operations = [("MOVE_TO", 0.0, 0.0), ("LINE_TO", 1.0, 0.0), ("LINE_TO", 1.0, 1.0)]
    _, full = world_stroke_vertices(operations)
    _, sparse = world_stroke_vertices(operations, sparse_joins=True)
    assert sparse == full                              # the 90° corner still gets a disc
