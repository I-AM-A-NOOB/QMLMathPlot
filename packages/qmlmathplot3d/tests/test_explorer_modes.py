"""Explorer view-change policy for the three geometry modes (GGB updateForView)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("sympy")


def _explorer_module():
    path = Path(__file__).resolve().parents[1] / "examples" / "explorer_qtquick.py"
    spec = importlib.util.spec_from_file_location("explorer_qtquick", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class _Geometry:
    def __init__(self) -> None:
        self.mesh = None

    def set_mesh(self, mesh) -> None:
        self.mesh = mesh


def test_implicit_responds_to_zoom_but_not_rotation() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry)
    explorer.setMode("implicit")
    initial = geometry.mesh
    assert initial is not None and initial.triangle_count > 0

    explorer.setCamera(28.0, 24.0, 6.0, 900.0, 700.0, interactive=True)
    zoomed = geometry.mesh
    assert zoomed is not initial
    assert zoomed is not None and zoomed.triangle_count > 0

    explorer.setCamera(28.0, 24.0, 6.0, 900.0, 700.0, interactive=False)
    refined = geometry.mesh
    assert refined is not zoomed, "settling a zoom must refine the preview"

    explorer.setCamera(45.0, 24.0, 6.0, 900.0, 700.0, interactive=True)
    assert geometry.mesh is refined, "rotation must keep the implicit mesh"

    explorer.setCamera(45.0, 24.0, 6.0, 900.0, 700.0, interactive=False)
    assert geometry.mesh is refined, "a settled rotation still must not rebuild"


def test_curve_resamples_on_zoom_and_keeps_on_rotation() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry)
    explorer.setMode("curve")
    initial = geometry.mesh
    assert initial is not None and initial.triangle_count > 0

    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    zoomed = geometry.mesh
    assert zoomed is not initial
    assert zoomed is not None and zoomed.triangle_count > 0

    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    refined = geometry.mesh
    assert refined is not zoomed

    explorer.setCamera(45.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    assert geometry.mesh is refined, "rotation must keep the curve mesh"

    explorer.setCamera(45.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    assert geometry.mesh is refined


def test_implicit_live_preview_is_capped_then_refined() -> None:
    module = _explorer_module()
    geometry = _Geometry()
    explorer = module.SurfaceExplorer(geometry)
    explorer.setMode("implicit")
    initial = geometry.mesh

    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=True)
    preview = geometry.mesh
    assert preview is not initial and preview is not None
    assert preview.triangle_count < 1000, "live preview must stay coarse"

    explorer.setCamera(28.0, 24.0, 4.0, 900.0, 700.0, interactive=False)
    refined = geometry.mesh
    assert refined is not preview
    assert refined is not None and refined.triangle_count > preview.triangle_count
