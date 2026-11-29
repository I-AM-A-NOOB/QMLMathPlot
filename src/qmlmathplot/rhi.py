"""One QRhi pass for every curve, instead of one QML ``ShaderEffect`` per curve.

The item is a single ``QQuickRhiItem`` covering the plot. Its renderer reads the
``CurveListModel``, bakes/downloads each curve's shader, and draws the full-screen
triangles in one pass. This is the pure-Python path to ``QQuickRhiItem``; no C++ plugin
and no Python binding to qsb are involved.
"""

from __future__ import annotations

import struct
from pathlib import Path

from PySide6.QtCore import Property, QByteArray, QObject, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QRhiBuffer,
    QRhiComputePipeline,
    QRhiDepthStencilClearValue,
    QRhiGraphicsPipeline,
    QRhiShaderResourceBinding,
    QRhiShaderResourceBindings,
    QRhiShaderStage,
    QRhiVertexInputAttribute,
    QRhiVertexInputBinding,
    QRhiVertexInputLayout,
    QRhiViewport,
    QShader,
    QVector4D,
)
from PySide6.QtQuick import QQuickRhiItem, QQuickRhiItemRenderer

from .curve import points_operations
from .curveplotter import PlotView, plot_curve, stroke_vertices, world_stroke_vertices
from .qsb import bake
from .shaderbuild import render, shader_source

#: The stroke pipeline shared by every CPU-generated path (CurvePlotter and, later, data).
PATH_VERTEX = shader_source("path.vert")
PATH_FRAGMENT = shader_source("path.frag")
WORLD_PATH_VERTEX = render("world_path.vert")

__all__ = ["CurveRhiItem"]

_UNIFORM_SIZE = 128

# Cache budgets. Path/CPU vertex buffers are exact bytes; pipeline sizes are not exposed by
# QRhi, so pipelines use a conservative estimate and a byte budget as well.
_ESTIMATED_PIPELINE_BYTES = 2 * 1024 * 1024
_MAX_PIPELINE_CACHE_BYTES = 16 * 1024 * 1024
_MAX_PATH_BUFFER_BYTES = 24 * 1024 * 1024
_MAX_CPU_BUFFER_BYTES = 24 * 1024 * 1024
_MAX_WORLD_BUFFER_BYTES = 32 * 1024 * 1024
_MAX_CPU_CACHE_BYTES = 32 * 1024 * 1024

_VERTEX_SOURCE = """#version 440
layout(location = 0) out vec2 vUV;
void main() {
    vec2 p = vec2(float((gl_VertexIndex << 1) & 2), float(gl_VertexIndex & 2));
    vUV = vec2(p.x, 1.0 - p.y);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""






def _qshader(path: QUrl) -> QShader:
    return QShader.fromSerialized(QByteArray(Path(path.toLocalFile()).read_bytes()))


class _Renderer(QQuickRhiItemRenderer):
    def __init__(self, item: "CurveRhiItem") -> None:
        super().__init__()
        self._vertex = None
        self._pipelines: dict[tuple[str, ...], QRhiGraphicsPipeline] = {}
        self._ubuf: QRhiBuffer | None = None
        self._srb = None
        self._stride = 0
        self._capacity = 0
        self._last_uniforms: dict[int, bytes] = {}
        self._path_vertex_pipeline = None
        self._world_path_pipeline = None
        self._path_compute_pipelines: dict[str, QRhiComputePipeline] = {}
        self._path_compute_srbs: dict[str, QRhiShaderResourceBindings] = {}
        self._path_buffers: dict[str, QRhiBuffer] = {}
        self._path_buffer_sizes: dict[str, int] = {}
        self._path_fragment = None
        self._cpu_buffers: dict[int, tuple[QRhiBuffer, int, bytes]] = {}
        self._world_buffers: dict[int, tuple[QRhiBuffer, int, bytes]] = {}
        self._curves: list[tuple] = []
        self._camera = QVector4D(0.0, 0.0, 1.0, 1.0)
        self._size = (1.0, 1.0)
        self._sample_count = 0

    def initialize(self, cb) -> None:  # noqa: ARG002 - Qt API
        self._vertex = _qshader(QUrl.fromLocalFile(str(bake(_VERTEX_SOURCE, "vert"))))
        self._path_fragment = _qshader(
            QUrl.fromLocalFile(str(bake(PATH_FRAGMENT, "frag"))))

    @staticmethod
    def _destroy(resource) -> None:
        if resource is None:
            return
        try:
            resource.destroy()
        except (AttributeError, RuntimeError):
            pass

    def _clear_graphics_pipelines(self) -> None:
        for pipeline in self._pipelines.values():
            self._destroy(pipeline)
        self._pipelines.clear()
        self._destroy(self._path_vertex_pipeline)
        self._path_vertex_pipeline = None
        self._destroy(self._world_path_pipeline)
        self._world_path_pipeline = None
        for pipeline in self._path_compute_pipelines.values():
            self._destroy(pipeline)
        self._path_compute_pipelines.clear()
        for srb in self._path_compute_srbs.values():
            self._destroy(srb)
        self._path_compute_srbs.clear()

    def _trim_pipelines(self, active: set[str]) -> None:
        while len(self._pipelines) * _ESTIMATED_PIPELINE_BYTES > _MAX_PIPELINE_CACHE_BYTES:
            for key in list(self._pipelines):
                if key[0] in active:
                    continue
                self._destroy(self._pipelines.pop(key))
                break
            else:
                return

    def _trim_path_buffers(self, active: set[str]) -> None:
        while sum(self._path_buffer_sizes.values()) > _MAX_PATH_BUFFER_BYTES:
            for key in list(self._path_buffers):
                if key in active:
                    continue
                self._destroy(self._path_buffers.pop(key))
                self._path_buffer_sizes.pop(key, None)
                self._destroy(self._path_compute_srbs.pop(key, None))
                self._destroy(self._path_compute_pipelines.pop(key, None))
                break
            else:
                return

    def _trim_cpu_buffers(self, active: set[int]) -> None:
        total = sum(len(entry[2]) for entry in self._cpu_buffers.values())
        while total > _MAX_CPU_BUFFER_BYTES:
            for row in list(self._cpu_buffers):
                if row in active:
                    continue
                self._destroy(self._cpu_buffers.pop(row)[0])
                total = sum(len(entry[2]) for entry in self._cpu_buffers.values())
                break
            else:
                return

    def _trim_world_buffers(self, active: set[int]) -> None:
        total = sum(len(entry[2]) for entry in self._world_buffers.values())
        while total > _MAX_WORLD_BUFFER_BYTES:
            for row in list(self._world_buffers):
                if row in active:
                    continue
                self._destroy(self._world_buffers.pop(row)[0])
                total = sum(len(entry[2]) for entry in self._world_buffers.values())
                break
            else:
                return

    def _prune(self, curves: list[tuple]) -> None:
        active_pipes = {spec[0].toString() for spec in curves if spec[3] is None}
        active_paths = {spec[4].toString() for spec in curves if spec[3] == "compute"}
        active_cpu = {row for row, spec in enumerate(curves) if spec[3] == "cpu"}
        active_world = {row for row, spec in enumerate(curves) if spec[3] == "data"}
        for key in list(self._pipelines):
            if key[0] not in active_pipes:
                self._destroy(self._pipelines.pop(key))
        for key in list(self._path_buffers):
            if key not in active_paths:
                self._destroy(self._path_buffers.pop(key))
                self._path_buffer_sizes.pop(key, None)
                self._destroy(self._path_compute_srbs.pop(key, None))
                self._destroy(self._path_compute_pipelines.pop(key, None))
        for row in list(self._cpu_buffers):
            if row not in active_cpu:
                self._destroy(self._cpu_buffers.pop(row)[0])
        for row in list(self._world_buffers):
            if row not in active_world:
                self._destroy(self._world_buffers.pop(row)[0])
        for row in list(self._last_uniforms):
            if row >= len(curves):
                del self._last_uniforms[row]
        self._trim_path_buffers(active_paths)
        self._trim_cpu_buffers(active_cpu)
        self._trim_world_buffers(active_world)
        if not curves:
            self._clear_graphics_pipelines()
            self._destroy(self._ubuf)
            self._ubuf = None
            self._destroy(self._srb)
            self._srb = None
            self._stride = 0
            self._capacity = 0
            self._last_uniforms.clear()
        elif self._capacity > max(8, 2 * len(curves)) and self._srb is not None:
            self._destroy(self._ubuf)
            self._ubuf = None
            self._destroy(self._srb)
            self._srb = None
            self._capacity = 0
            self._last_uniforms.clear()

    def _uniforms_for(self, count: int) -> None:
        """One uniform buffer, one binding object, one dynamic offset per curve."""
        if count <= self._capacity and self._srb is not None:
            return
        rhi = self.rhi()
        self._stride = max(_UNIFORM_SIZE, rhi.ubufAlignment())
        self._capacity = max(8, count)
        self._ubuf = rhi.newBuffer(QRhiBuffer.Dynamic, QRhiBuffer.UniformBuffer,
                                   self._stride * self._capacity)
        if not self._ubuf.create():
            raise RuntimeError("cannot create the curve uniform buffer")
        self._last_uniforms.clear()
        self._path_compute_srbs.clear()
        self._destroy(self._world_path_pipeline)
        self._world_path_pipeline = None
        self._srb = rhi.newShaderResourceBindings()
        self._srb.setBindings([QRhiShaderResourceBinding.uniformBufferWithDynamicOffset(
            0,
            QRhiShaderResourceBinding.VertexStage | QRhiShaderResourceBinding.FragmentStage,
            self._ubuf,
            _UNIFORM_SIZE,
        )])
        if not self._srb.create():
            raise RuntimeError("cannot create the curve shader resource bindings")

    def _pipeline(self, spec, srb) -> QRhiGraphicsPipeline | None:
        fragment = spec[0]
        key = (fragment.toString(),)
        pipe = self._pipelines.pop(key, None)
        if pipe is not None:
            self._pipelines[key] = pipe  # LRU: a hit moves the pipeline to the end
            return pipe
        try:
            fs = _qshader(fragment)
        except (OSError, ValueError):
            return None
        if not fs.isValid():
            return None
        pipe = self.rhi().newGraphicsPipeline()
        pipe.setShaderStages([
            QRhiShaderStage(QRhiShaderStage.Vertex, self._vertex),
            QRhiShaderStage(QRhiShaderStage.Fragment, fs),
        ])
        pipe.setVertexInputLayout(QRhiVertexInputLayout())
        pipe.setShaderResourceBindings(srb)
        pipe.setRenderPassDescriptor(self.renderTarget().renderPassDescriptor())
        pipe.setSampleCount(max(1, self.renderTarget().sampleCount()))
        blend = QRhiGraphicsPipeline.TargetBlend()
        blend.enable = True
        blend.srcColor = QRhiGraphicsPipeline.BlendFactor.One
        blend.dstColor = QRhiGraphicsPipeline.BlendFactor.OneMinusSrcAlpha
        blend.srcAlpha = QRhiGraphicsPipeline.BlendFactor.One
        blend.dstAlpha = QRhiGraphicsPipeline.BlendFactor.OneMinusSrcAlpha
        blend.opColor = QRhiGraphicsPipeline.BlendOp.Add
        blend.opAlpha = QRhiGraphicsPipeline.BlendOp.Add
        pipe.setTargetBlends([blend])
        if not pipe.create():
            return None
        self._pipelines[key] = pipe
        self._trim_pipelines({s[0].toString() for s in self._curves if s[3] is None})
        return pipe

    def _ensure_path_pipeline(self) -> None:
        if self._path_vertex_pipeline is not None:
            return
        rhi = self.rhi()
        layout = QRhiVertexInputLayout()
        layout.setBindings([QRhiVertexInputBinding(32, QRhiVertexInputBinding.Classification.PerVertex)])
        layout.setAttributes([
            QRhiVertexInputAttribute(0, 0, QRhiVertexInputAttribute.Format.Float2, 0),
            QRhiVertexInputAttribute(0, 1, QRhiVertexInputAttribute.Format.Float4, 8),
            QRhiVertexInputAttribute(0, 2, QRhiVertexInputAttribute.Format.Float2, 24),
        ])
        pipe = rhi.newGraphicsPipeline()
        pipe.setShaderStages([
            QRhiShaderStage(QRhiShaderStage.Vertex, _qshader(
                QUrl.fromLocalFile(str(bake(PATH_VERTEX, "vert"))))),
            QRhiShaderStage(QRhiShaderStage.Fragment, self._path_fragment),
        ])
        pipe.setVertexInputLayout(layout)
        pipe.setCullMode(QRhiGraphicsPipeline.CullMode.None_)
        empty_srb = rhi.newShaderResourceBindings()
        if not empty_srb.create():
            raise RuntimeError("cannot create the path shader resource bindings")
        pipe.setShaderResourceBindings(empty_srb)
        pipe.setRenderPassDescriptor(self.renderTarget().renderPassDescriptor())
        pipe.setSampleCount(max(1, self.renderTarget().sampleCount()))
        blend = QRhiGraphicsPipeline.TargetBlend()
        blend.enable = True
        blend.srcColor = QRhiGraphicsPipeline.BlendFactor.One
        blend.dstColor = QRhiGraphicsPipeline.BlendFactor.OneMinusSrcAlpha
        blend.srcAlpha = QRhiGraphicsPipeline.BlendFactor.One
        blend.dstAlpha = QRhiGraphicsPipeline.BlendFactor.OneMinusSrcAlpha
        blend.opColor = QRhiGraphicsPipeline.BlendOp.Add
        blend.opAlpha = QRhiGraphicsPipeline.BlendOp.Add
        pipe.setTargetBlends([blend])
        if not pipe.create():
            raise RuntimeError("cannot create the path pipeline")
        self._path_vertex_pipeline = pipe

    def _ensure_world_path_pipeline(self) -> None:
        if self._world_path_pipeline is not None:
            return
        if self._srb is None:
            raise RuntimeError("world path pipeline needs the curve uniform bindings")
        rhi = self.rhi()
        layout = QRhiVertexInputLayout()
        layout.setBindings([QRhiVertexInputBinding(32, QRhiVertexInputBinding.Classification.PerVertex)])
        layout.setAttributes([
            QRhiVertexInputAttribute(0, 0, QRhiVertexInputAttribute.Format.Float2, 0),
            QRhiVertexInputAttribute(0, 1, QRhiVertexInputAttribute.Format.Float2, 8),
            QRhiVertexInputAttribute(0, 2, QRhiVertexInputAttribute.Format.Float, 16),
            QRhiVertexInputAttribute(0, 3, QRhiVertexInputAttribute.Format.Float, 20),
            QRhiVertexInputAttribute(0, 4, QRhiVertexInputAttribute.Format.Float2, 24),
        ])
        pipe = rhi.newGraphicsPipeline()
        pipe.setShaderStages([
            QRhiShaderStage(QRhiShaderStage.Vertex, _qshader(
                QUrl.fromLocalFile(str(bake(WORLD_PATH_VERTEX, "vert"))))),
            QRhiShaderStage(QRhiShaderStage.Fragment, self._path_fragment),
        ])
        pipe.setVertexInputLayout(layout)
        pipe.setCullMode(QRhiGraphicsPipeline.CullMode.None_)
        pipe.setShaderResourceBindings(self._srb)
        pipe.setRenderPassDescriptor(self.renderTarget().renderPassDescriptor())
        pipe.setSampleCount(max(1, self.renderTarget().sampleCount()))
        blend = QRhiGraphicsPipeline.TargetBlend()
        blend.enable = True
        blend.srcColor = QRhiGraphicsPipeline.BlendFactor.One
        blend.dstColor = QRhiGraphicsPipeline.BlendFactor.OneMinusSrcAlpha
        blend.srcAlpha = QRhiGraphicsPipeline.BlendFactor.One
        blend.dstAlpha = QRhiGraphicsPipeline.BlendFactor.OneMinusSrcAlpha
        blend.opColor = QRhiGraphicsPipeline.BlendOp.Add
        blend.opAlpha = QRhiGraphicsPipeline.BlendOp.Add
        pipe.setTargetBlends([blend])
        if not pipe.create():
            raise RuntimeError("cannot create the world path pipeline")
        self._world_path_pipeline = pipe

    def _path_resources(self, spec):
        shader_url = spec[4]
        key = shader_url.toString()
        cols = int(max(1.0, self._size[0]))
        size = cols * 18 * 8 * 4
        buf = self._path_buffers.get(key)
        if buf is None or self._path_buffer_sizes.get(key) != size:
            if buf is not None:
                self._destroy(buf)
            buf = self.rhi().newBuffer(
                QRhiBuffer.Static,
                QRhiBuffer.StorageBuffer | QRhiBuffer.VertexBuffer,
                size)
            if not buf.create():
                raise RuntimeError("cannot create the path vertex buffer")
            self._path_buffers[key] = buf
            self._path_buffer_sizes[key] = size
            self._destroy(self._path_compute_pipelines.pop(key, None))
            self._destroy(self._path_compute_srbs.pop(key, None))
        pipe = self._path_compute_pipelines.get(key)
        if pipe is None:
            shader = _qshader(shader_url)
            pipe = self.rhi().newComputePipeline()
            pipe.setShaderStage(QRhiShaderStage(QRhiShaderStage.Compute, shader))
            srb = self.rhi().newShaderResourceBindings()
            srb.setBindings([
                QRhiShaderResourceBinding.uniformBufferWithDynamicOffset(
                    0, QRhiShaderResourceBinding.ComputeStage, self._ubuf, 128),
                QRhiShaderResourceBinding.bufferLoadStore(
                    1, QRhiShaderResourceBinding.ComputeStage, buf),
            ])
            if not srb.create():
                raise RuntimeError("cannot create the path compute bindings")
            pipe.setShaderResourceBindings(srb)
            if not pipe.create():
                raise RuntimeError("cannot create the path compute pipeline")
            self._path_compute_pipelines[key] = pipe
            self._path_compute_srbs[key] = srb
        self._trim_path_buffers({s[4].toString() for s in self._curves if s[3] == "compute"})
        return buf, pipe, self._path_compute_srbs[key], cols

    def _cpu_buffer(self, row: int, spec) -> tuple[QRhiBuffer | None, int]:
        vertices = spec[5][0] if len(spec) > 5 and spec[5] else b""
        count = spec[5][1] if len(spec) > 5 and spec[5] else 0
        if count <= 0 or not vertices:
            return None, 0
        old = self._cpu_buffers.get(row)
        if old is not None and old[0] and old[2] == vertices:
            return old[0], old[1]
        if old is not None:
            self._destroy(old[0])
        used = self._pending
        if used is None:
            return None, 0
        buf = self.rhi().newBuffer(QRhiBuffer.Static, QRhiBuffer.VertexBuffer, len(vertices))
        if not buf.create():
            return None, 0
        used.uploadStaticBuffer(buf, vertices)
        self._cpu_buffers[row] = (buf, count, vertices)
        self._trim_cpu_buffers({i for i, s in enumerate(self._curves) if s[3] in ("cpu", "data")})
        return buf, count

    def _world_buffer(self, row: int, spec) -> tuple[QRhiBuffer | None, int]:
        vertices = spec[5][0] if len(spec) > 5 and spec[5] else b""
        count = spec[5][1] if len(spec) > 5 and spec[5] else 0
        if count <= 0 or not vertices:
            return None, 0
        old = self._world_buffers.get(row)
        if old is not None and old[0] and old[2] == vertices:
            return old[0], old[1]
        if old is not None:
            self._destroy(old[0])
        used = self._pending
        if used is None:
            return None, 0
        buf = self.rhi().newBuffer(QRhiBuffer.Static, QRhiBuffer.VertexBuffer, len(vertices))
        if not buf.create():
            return None, 0
        used.uploadStaticBuffer(buf, vertices)
        self._world_buffers[row] = (buf, count, vertices)
        self._trim_world_buffers({i for i, s in enumerate(self._curves) if s[3] == "data"})
        return buf, count

    def synchronize(self, item: "CurveRhiItem") -> None:
        self._camera = QVector4D(item.camera)
        self._size = (max(1.0, item.width()), max(1.0, item.height()))
        sample_count = int(item.sampleCount())
        if sample_count != self._sample_count:
            # Pipelines carry the target's sample count; a new target needs new pipelines.
            self._clear_graphics_pipelines()
            self._sample_count = sample_count
        curves = list(item._snapshot)
        self._prune(curves)
        self._curves = curves

    def _uniforms(self, spec) -> bytes:
        data = bytearray(_UNIFORM_SIZE)
        struct.pack_into("<16f", data, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1)
        struct.pack_into("<f", data, 64, 1.0)
        c = self._camera
        struct.pack_into("<4f", data, 80, c.x(), c.y(), c.z(), c.w())
        struct.pack_into("<2f", data, 96, *self._size)
        struct.pack_into("<f", data, 104, spec[1])
        struct.pack_into("<4f", data, 112, *spec[2])
        return bytes(data)

    def render(self, cb) -> None:
        if not self._curves:
            cb.beginPass(self.renderTarget(), QColor(0, 0, 0, 0),
                         QRhiDepthStencilClearValue(1.0, 0))
            cb.endPass()
            return
        self._uniforms_for(len(self._curves))
        shader_draws = []
        path_draws = []
        cpu_draws = []
        world_draws = []
        dirty: list[tuple[int, bytes]] = []
        for row, spec in enumerate(self._curves):
            offset = row * self._stride
            data = self._uniforms(spec)
            if self._last_uniforms.get(row) != data:
                dirty.append((offset, data))
                self._last_uniforms[row] = data
            if spec[3] is None:
                pipe = self._pipeline(spec, self._srb)
                if pipe is not None:
                    shader_draws.append((pipe, offset))
            elif spec[3] == "cpu":
                cpu_draws.append((row, spec))
            elif spec[3] == "data":
                world_draws.append((row, spec, offset))
            else:                          # "compute"
                buf, compute, csrb, cols = self._path_resources(spec)
                path_draws.append((buf, compute, csrb, offset, cols))
        if not shader_draws and not path_draws and not cpu_draws and not world_draws:
            cb.beginPass(self.renderTarget(), QColor(0, 0, 0, 0),
                         QRhiDepthStencilClearValue(1.0, 0))
            cb.endPass()
            return

        if path_draws or cpu_draws:
            self._ensure_path_pipeline()
        if world_draws:
            self._ensure_world_path_pipeline()

        used = None
        if dirty or cpu_draws or world_draws:
            used = self.rhi().nextResourceUpdateBatch()
            if used is None:
                return
            for offset, data in dirty:
                used.updateDynamicBuffer(self._ubuf, offset, data)
            self._pending = used
            cpu_draws = [
                (row, buf, count)
                for row, spec in cpu_draws
                for buf, count in [self._cpu_buffer(row, spec)]
                if buf is not None and count > 0
            ]
            world_draws = [
                (offset, buf, count)
                for _row, spec, offset in world_draws
                for buf, count in [self._world_buffer(_row, spec)]
                if buf is not None and count > 0
            ]
            self._pending = None

        if path_draws:
            # One sequential invocation per path curve: interval per column + GGB path
            # state -> storage buffer. The uniform upload is committed with this pass.
            cb.beginComputePass(used)
            for _buf, compute, csrb, offset, _cols in path_draws:
                cb.setComputePipeline(compute)
                cb.setShaderResources(csrb, 1, (0, offset))
                cb.dispatch(1, 1, 1)
            cb.endComputePass()
            used = None

        try:
            cb.beginPass(self.renderTarget(), QColor(0, 0, 0, 0),
                         QRhiDepthStencilClearValue(1.0, 0), used)
            target = self.colorTexture() or self.resolveTexture()
            size = target.pixelSize()
            cb.setViewport(QRhiViewport(0, 0, size.width(), size.height()))
            for pipe, offset in shader_draws:
                cb.setGraphicsPipeline(pipe)
                cb.setShaderResources(self._srb, 1, (0, offset))
                cb.draw(3)
            if path_draws or cpu_draws:
                cb.setGraphicsPipeline(self._path_vertex_pipeline)
                cb.setShaderResources(None)
                for buf, _compute, _csrb, _offset, cols in path_draws:
                    cb.setVertexInput(0, [(buf, 0)])
                    cb.draw(cols * 18, 1, 0, 0)
                for _row, buf, count in cpu_draws:
                    cb.setVertexInput(0, [(buf, 0)])
                    cb.draw(count, 1, 0, 0)
            if world_draws:
                cb.setGraphicsPipeline(self._world_path_pipeline)
                for offset, buf, count in world_draws:
                    cb.setShaderResources(self._srb, 1, (0, offset))
                    cb.setVertexInput(0, [(buf, 0)])
                    cb.draw(count, 1, 0, 0)
            cb.endPass()
        finally:
            if used is not None:
                # PySide's beginPass does not hand the batch back to QRhi; without this
                # release the pool exhausts after 64 frames.
                used.release()





class CurveRhiItem(QQuickRhiItem):
    """The whole plot drawn by one QRhi pass."""

    curvesChanged = Signal()
    cameraChanged = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._curves_model = None
        self._snapshot: list[tuple[QUrl, float, tuple[float, float, float, float], object, object]] = []
        self._camera = QVector4D(0.0, 0.0, 1.0, 1.0)
        self._renderer = None
        self._pending = None
        self._cpu_cache: dict[tuple, tuple[bytes, int]] = {}
        self._cpu_cache_bytes = 0
        self.setAlphaBlending(True)
        self.setSampleCount(4)
        self.widthChanged.connect(self._refresh)
        self.heightChanged.connect(self._refresh)

    def createRenderer(self):
        self._renderer = _Renderer(self)
        return self._renderer

    @Property(QObject, notify=curvesChanged)
    def curves(self):
        return self._curves_model

    @curves.setter
    def curves(self, value) -> None:
        if self._curves_model is not None:
            try:
                self._curves_model.rowsInserted.disconnect(self._curves_changed)
                self._curves_model.rowsRemoved.disconnect(self._curves_changed)
                self._curves_model.dataChanged.disconnect(self._curves_changed)
            except (RuntimeError, TypeError):
                pass
        self._curves_model = value
        if value is not None:
            value.rowsInserted.connect(self._curves_changed)
            value.rowsRemoved.connect(self._curves_changed)
            value.dataChanged.connect(self._curves_changed)
        self._refresh()
        self.curvesChanged.emit()

    def _cpu_vertices(self, curve, camera: QVector4D, width: float, height: float):
        color = curve.color
        key = (id(curve), curve.mathSource, float(curve.lineWidth),
               color.redF(), color.greenF(), color.blueF(), color.alphaF(),
               camera.x(), camera.y(), camera.z(), camera.w(), width, height)
        cached = self._cpu_cache.get(key)
        if cached is not None:
            return cached
        sx, sy = camera.z(), camera.w()
        if width <= 1 or height <= 1 or abs(sx) < 1e-15 or abs(sy) < 1e-15:
            return b"", 0
        cx, cy = camera.x(), camera.y()
        view = PlotView(cx - width * 0.5 * sx, cx + width * 0.5 * sx,
                        cy - height * 0.5 * sy, cy + height * 0.5 * sy,
                        int(width), int(height))
        operations = plot_curve(curve.mathSource, view, view.xmin, view.xmax)
        vertices, count = stroke_vertices(
            operations, view, (width, height), curve.lineWidth,
            (color.redF(), color.greenF(), color.blueF(), color.alphaF()))
        self._cache_put(key, vertices, count)
        return vertices, count

    def _points_vertices(self, curve) -> tuple[bytes, int]:
        """Camera-independent world stroke vertices for a data curve."""
        key = (id(curve), id(curve.points))
        cached = self._cpu_cache.get(key)
        if cached is not None:
            return cached
        points = curve.points
        if points is None:
            return b"", 0
        vertices, count = world_stroke_vertices(points_operations(points))
        self._cache_put(key, vertices, count)
        return vertices, count

    def _cache_put(self, key: tuple, vertices: bytes, count: int) -> None:
        old = self._cpu_cache.pop(key, None)
        if old is not None:
            self._cpu_cache_bytes -= len(old[0])
        self._cpu_cache[key] = (vertices, count)
        self._cpu_cache_bytes += len(vertices)
        while self._cpu_cache_bytes > _MAX_CPU_CACHE_BYTES and len(self._cpu_cache) > 1:
            oldest = next(iter(self._cpu_cache))
            old_vertices, old_count = self._cpu_cache.pop(oldest)
            self._cpu_cache_bytes -= len(old_vertices)

    def _prune_cpu_cache(self, active: set[int]) -> None:
        for key in list(self._cpu_cache):
            if key[0] not in active:
                vertices, count = self._cpu_cache.pop(key)
                self._cpu_cache_bytes -= len(vertices)

    def _refresh(self) -> None:
        """Snapshot the model on the GUI thread; the renderer must not touch it."""
        self._snapshot = []
        model = self._curves_model
        active_ids: set[int] = set()
        if model is not None:
            active_ids = {id(model.at(row)) for row in range(model.rowCount())}
        self._prune_cpu_cache(active_ids)
        camera = self._camera
        width = max(1.0, self.width())
        height = max(1.0, self.height())
        if model is not None:
            for row in range(model.rowCount()):
                curve = model.at(row)
                if curve is None or not curve.visible:
                    continue
                # The program decides the renderer; a curve whose program has not arrived
                # yet simply is not in this snapshot (it keeps drawing the previous frame).
                compute_url = curve.computeShader
                fragment_url = curve.fragmentShader
                if curve.is_data:
                    url = QUrl()
                    kind = "data"
                    compute_url = QUrl()
                    cpu = self._points_vertices(curve)
                elif compute_url.isLocalFile():
                    url = QUrl()
                    kind = "compute"
                    cpu = None
                elif fragment_url.isLocalFile():
                    url = fragment_url
                    kind = None
                    cpu = None
                elif curve.mathSource:
                    url = QUrl()
                    kind = "cpu"
                    cpu = self._cpu_vertices(curve, camera, width, height)
                else:
                    continue
                col = curve.color
                self._snapshot.append((
                    QUrl(url),
                    float(curve.lineWidth),
                    (col.redF(), col.greenF(), col.blueF(), col.alphaF()),
                    kind,
                    QUrl(compute_url),
                    cpu,
                ))
        self.update()

    def _curves_changed(self, *args) -> None:  # noqa: ARG002 - Qt signal payload
        self._refresh()

    @Property(QVector4D, notify=cameraChanged)
    def camera(self) -> QVector4D:
        return self._camera

    @camera.setter
    def camera(self, value: QVector4D) -> None:
        self._camera = QVector4D(value)
        self._refresh()
        self.cameraChanged.emit()
        self.update()
