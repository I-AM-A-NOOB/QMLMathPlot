"""Regression: the baked .qsb must match its intended use (stage + coverage of every RHI backend).

This is the root cause of the D3D11 "first frame hangs": qsb decides the stage from the
**source file suffix**, so a fragment shader written as ``.glsl`` is treated as a vertex
shader -- the fragment shader comes out as a vertex shader and D3D's pixel stage receives
invalid HLSL. The GL backend does not expose the problem (ShaderEffect assigns stages by
slot), so this must be tested on its own.
"""

import pytest
import sympy as sp
from PySide6.QtGui import QShader, QShaderVersion

from qmlmathplot.calc import model
from qmlmathplot.calc.ggb_compute import path_compute_source
from qmlmathplot.qsb import bake

X = sp.Symbol("x")


def test_baked_stage_matches_use():
    vert_src, frag_src = model.implicit_shader_sources(sp.sympify("x**2 + y**2 - 1"))
    for stage, expected in (("vert", QShader.Stage.VertexStage),
                            ("frag", QShader.Stage.FragmentStage)):
        data = bake(vert_src if stage == "vert" else frag_src, stage).read_bytes()
        shader = QShader.fromSerialized(data)
        assert shader.isValid()
        assert shader.stage() == expected


def test_baked_shader_covers_every_backend():
    """The target set of qsb --qt6: GLSL(OpenGL) / HLSL(D3D11) / MSL(Metal) / SPIR-V(Vulkan)."""
    _, frag_src = model.implicit_shader_sources(sp.sympify("x**2 + y**2 - 1"))
    shader = QShader.fromSerialized(bake(frag_src, "frag").read_bytes())
    sources = {key.source() for key in shader.availableShaders()}
    assert {
        QShader.Source.GlslShader,
        QShader.Source.HlslShader,
        QShader.Source.MslShader,
        QShader.Source.SpirvShader,
    } <= sources


def test_compute_shader_has_a_desktop_glsl_variant():
    """OpenGL's QRhi backend will not use a GLSL ES-only compute shader."""
    source = path_compute_source("sin(x)")
    shader = QShader.fromSerialized(bake(source, "comp").read_bytes())
    desktop = {
        key.sourceVersion().version()
        for key in shader.availableShaders()
        if key.source() == QShader.Source.GlslShader
        and not (key.sourceVersion().flags() & QShaderVersion.Flag.GlslEs)
    }
    assert any(version >= 430 for version in desktop), desktop


def test_bake_rejects_unknown_stage():
    with pytest.raises(ValueError):
        bake("void main() {}", "geom")
