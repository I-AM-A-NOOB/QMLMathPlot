"""Real QML input tests for Plot3DView: mouse orbit/pan, wheel zoom, keys and focus.

Mirrors the 2-D interaction suite: events go through a real QQuickWidget/QQuickView, so a
missing Python ``@Slot`` or a focus regression fails here instead of only in an interactive
host.
"""
from __future__ import annotations

import contextlib
import math
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QUrl, qInstallMessageHandler
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtQuick import QQuickView
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from qmlmathplot3d import MathPlot3DWidget, register_qml_types

pytestmark = pytest.mark.gui


def _shown_widget(app: QApplication):
    widget = MathPlot3DWidget()
    widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    widget.resize(600, 420)
    widget.show()
    for _ in range(30):
        app.processEvents()
    quick = widget._quick
    assert quick.rootObject() is not None
    return widget, quick


def _send(window: QQuickView, kind: QEvent.Type, pos: QPointF,
          button: Qt.MouseButton, buttons: Qt.MouseButton) -> None:
    from PySide6.QtGui import QGuiApplication

    QGuiApplication.sendEvent(
        window,
        QMouseEvent(kind, pos, QPointF(window.mapToGlobal(pos.toPoint())), button, buttons,
                    Qt.KeyboardModifier.NoModifier),
    )


def _close(widget: MathPlot3DWidget, app: QApplication) -> None:
    widget.close()
    for _ in range(10):
        app.processEvents()


def _focus(quick) -> None:
    QTest.mouseClick(quick, Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier,
                     QPoint(quick.width() // 2, quick.height() // 2))
    for _ in range(8):
        QApplication.processEvents()
    assert quick.rootObject().property("activeFocus"), "click did not focus Plot3DView"


def _drag(quick, *, button=Qt.MouseButton.LeftButton,
          modifiers=Qt.KeyboardModifier.NoModifier,
          delta=QPoint(40, 20), steps: int = 8) -> None:
    start = QPoint(quick.width() // 2, quick.height() // 2)
    QTest.mousePress(quick, button, modifiers, start)
    for i in range(1, steps + 1):
        QTest.mouseMove(quick, start + QPoint(int(delta.x() * i / steps),
                                               int(delta.y() * i / steps)))
        QApplication.processEvents()
    QTest.mouseRelease(quick, button, modifiers, start + delta)
    for _ in range(8):
        QApplication.processEvents()


def _wheel(quick, x: float, y: float, *, angle: int = 120, pixel: int = 0) -> None:
    pos = QPointF(x, y)
    event = QWheelEvent(
        pos,
        QPointF(quick.mapToGlobal(pos.toPoint())),
        QPoint(0, pixel),
        QPoint(0, angle),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(quick, event)


def _wait_stopped(camera, timeout_ms: int = 2000) -> None:
    for _ in range(timeout_ms // 10):
        QTest.qWait(10)
        QApplication.processEvents()
        if not camera._zoom_timer.isActive():
            return
    raise AssertionError("camera zoom animation did not settle")


def _target(camera) -> tuple[float, float, float]:
    t = camera.target
    return (t.x(), t.y(), t.z())


def _world_under_pixel(camera, px: float, py: float) -> tuple[float, float, float]:
    width = camera.viewport.x()
    height = camera.viewport.y()
    anchor_u = px / width
    anchor_v = py / height
    yaw, pitch = math.radians(camera.yaw), math.radians(camera.pitch)
    right = (math.cos(yaw), math.sin(yaw), 0.0)
    up = (-math.sin(yaw) * math.sin(pitch),
          math.cos(yaw) * math.sin(pitch), math.cos(pitch))
    target = camera.target
    half_h = camera.distance * math.tan(math.radians(camera.fov) * 0.5)
    aspect = width / height
    ux = (anchor_u - 0.5) * 2.0
    uy = (0.5 - anchor_v) * 2.0
    return (
        target.x() + ux * half_h * aspect * right[0] + uy * half_h * up[0],
        target.y() + ux * half_h * aspect * right[1] + uy * half_h * up[1],
        target.z() + ux * half_h * aspect * right[2] + uy * half_h * up[2],
    )


@contextlib.contextmanager
def _capture_qml_messages():
    messages: list[str] = []

    def handler(mode, context, text) -> None:  # noqa: ANN001
        messages.append(str(text))

    previous = qInstallMessageHandler(handler)
    try:
        yield messages
    finally:
        qInstallMessageHandler(previous)


def test_camera_interaction_slots_are_exposed_to_qml(app: QApplication) -> None:
    widget, _quick = _shown_widget(app)
    try:
        mo = widget.camera.metaObject()
        signatures = {
            bytes(mo.method(i).methodSignature()).decode("utf-8")
            for i in range(mo.methodCount())
        }
        for signature in (
            "stop_animation()",
            "orbit_by(double,double)",
            "animate_orbit(double,double)",
            "pan_pixels(double,double)",
            "animate_pan_pixels(double,double)",
            "pan_view(double,double)",
            "zoom_by(double)",
            "zoom_by(double,double,double)",
            "zoom_wheel(double)",
            "zoom_wheel(double,double,double)",
            "reset()",
            "set_viewport(double,double)",
        ):
            assert signature in signatures, f"missing QML-callable slot {signature}"
    finally:
        _close(widget, app)


def test_left_drag_orbits_and_clamps_pitch(app: QApplication) -> None:
    widget, quick = _shown_widget(app)
    camera = widget.camera
    try:
        initial_yaw, initial_pitch = camera.yaw, camera.pitch
        _focus(quick)
        _drag(quick, delta=QPoint(40, 20))
        assert camera.yaw == pytest.approx(initial_yaw - 10.0)
        assert camera.pitch == pytest.approx(initial_pitch + 5.0)
        assert camera.distance == pytest.approx(9.0)
        assert _target(camera) == pytest.approx((0.0, 0.0, 0.0))

        _drag(quick, delta=QPoint(0, 2000))
        assert camera.pitch == pytest.approx(85.0)
        _drag(quick, delta=QPoint(0, -4000))
        assert camera.pitch == pytest.approx(-85.0)
    finally:
        _close(widget, app)


def test_right_drag_pans_the_scene_without_orbiting(app: QApplication) -> None:
    widget, quick = _shown_widget(app)
    camera = widget.camera
    try:
        before_angle = (camera.yaw, camera.pitch)
        view_before = camera.curve_view()
        origin_before = view_before.project((0.0, 0.0, 0.0))
        assert origin_before is not None
        _drag(quick, button=Qt.MouseButton.RightButton, delta=QPoint(40, 0))
        view_after = camera.curve_view()
        origin_after = view_after.project((0.0, 0.0, 0.0))
        assert origin_after is not None
        assert origin_after[0] == pytest.approx(origin_before[0] + 40.0, abs=1.5)
        assert origin_after[1] == pytest.approx(origin_before[1], abs=1.5)
        assert (camera.yaw, camera.pitch) == pytest.approx(before_angle)
    finally:
        _close(widget, app)


def test_right_drag_top_down_moves_y_axis_with_the_cursor(app: QApplication) -> None:
    widget, quick = _shown_widget(app)
    camera = widget.camera
    try:
        camera.set_view(0.0, 85.0, 9.0, 0.0, 0.0, 0.0)
        view_before = camera.curve_view()
        origin_before = view_before.project((0.0, 0.0, 0.0))
        y_before = view_before.project((0.0, 1.0, 0.0))
        assert origin_before is not None and y_before is not None
        assert y_before[0] == pytest.approx(origin_before[0], abs=1e-5)
        y_screen_direction = y_before[1] - origin_before[1]
        assert abs(y_screen_direction) > 10.0

        _drag(quick, button=Qt.MouseButton.RightButton, delta=QPoint(0, 60))
        view_after = camera.curve_view()
        origin_after = view_after.project((0.0, 0.0, 0.0))
        y_after = view_after.project((0.0, 1.0, 0.0))
        assert origin_after is not None and y_after is not None
        assert origin_after[0] == pytest.approx(origin_before[0], abs=1.5)
        assert origin_after[1] == pytest.approx(origin_before[1] + 60.0, abs=1.5)
        # The y axis keeps its orientation and travels in the same direction as the mouse.
        assert y_after[0] == pytest.approx(origin_after[0], abs=1.5)
        assert (y_after[1] - origin_after[1]) * y_screen_direction > 0.0
        assert y_after[1] - origin_after[1] == pytest.approx(
            y_screen_direction, abs=1.5
        )
    finally:
        _close(widget, app)


def test_shift_left_drag_also_pans(app: QApplication) -> None:
    widget, quick = _shown_widget(app)
    camera = widget.camera
    try:
        before = _target(camera)
        _drag(quick, modifiers=Qt.KeyboardModifier.ShiftModifier,
              delta=QPoint(30, 10))
        assert _target(camera) != pytest.approx(before)
        assert (camera.yaw, camera.pitch) == pytest.approx((28.0, 24.0))
    finally:
        _close(widget, app)


def test_wheel_zoom_is_smooth_and_anchored_at_the_cursor(app: QApplication) -> None:
    widget, quick = _shown_widget(app)
    camera = widget.camera
    try:
        start_distance = camera.distance
        px, py = quick.width() * 0.25, quick.height() * 0.30
        world = _world_under_pixel(camera, px, py)
        before = camera.curve_view().project(world)
        assert before is not None

        _wheel(quick, px, py, angle=120)
        final_distance = start_distance * math.exp(-120.0 / 900.0)
        mid = start_distance
        for _ in range(100):
            QTest.qWait(5)
            QApplication.processEvents()
            mid = camera.distance
            if mid != start_distance:
                break
        assert mid != start_distance, "wheel did not start a zoom"
        assert final_distance < mid < start_distance, "zooming jumped directly to its goal"
        _wait_stopped(camera)
        assert camera.distance == pytest.approx(final_distance, rel=1e-6)

        after = camera.curve_view().project(world)
        assert after is not None
        assert after[0] == pytest.approx(before[0], abs=0.25)
        assert after[1] == pytest.approx(before[1], abs=0.25)
    finally:
        _close(widget, app)


def test_wheel_zoom_keeps_the_cursor_anchor_during_the_animation(
    app: QApplication,
) -> None:
    widget, quick = _shown_widget(app)
    camera = widget.camera
    try:
        camera.animationDuration = 300
        start_distance = camera.distance
        px, py = quick.width() * 0.25, quick.height() * 0.30
        world = _world_under_pixel(camera, px, py)
        before = camera.curve_view().project(world)
        assert before is not None
        _wheel(quick, px, py, angle=120)
        QTest.qWait(80)
        QApplication.processEvents()
        assert camera.distance != start_distance, "the wheel did not start a zoom"
        mid = camera.curve_view().project(world)
        assert mid is not None
        assert mid[0] == pytest.approx(before[0], abs=0.5)
        assert mid[1] == pytest.approx(before[1], abs=0.5)
        _wait_stopped(camera)
        camera.animationDuration = 160
    finally:
        _close(widget, app)


def test_wheel_pixel_delta_is_supported(app: QApplication) -> None:
    widget, quick = _shown_widget(app)
    camera = widget.camera
    try:
        _wheel(quick, quick.width() / 2, quick.height() / 2, angle=0, pixel=60)
        _wait_stopped(camera)
        assert camera.distance == pytest.approx(9.0 * math.exp(-60.0 / 900.0), rel=1e-5)
    finally:
        _close(widget, app)


def test_keyboard_orbits_zooms_and_resets(app: QApplication) -> None:
    widget, quick = _shown_widget(app)
    camera = widget.camera
    try:
        _focus(quick)
        QTest.keyClick(quick, Qt.Key.Key_Right)
        _wait_stopped(camera)
        assert camera.yaw == pytest.approx(38.0)
        assert camera.pitch == pytest.approx(24.0)
        assert _target(camera) == pytest.approx((0.0, 0.0, 0.0))

        QTest.keyClick(quick, Qt.Key.Key_Up)
        _wait_stopped(camera)
        assert camera.pitch == pytest.approx(34.0)
        QTest.keyClick(quick, Qt.Key.Key_Down)
        _wait_stopped(camera)
        assert camera.pitch == pytest.approx(24.0)
        QTest.keyClick(quick, Qt.Key.Key_Left)
        _wait_stopped(camera)
        assert camera.yaw == pytest.approx(28.0)

        QTest.keyClick(quick, Qt.Key.Key_Home)
        for _ in range(4):
            QApplication.processEvents()
        assert (camera.yaw, camera.pitch, camera.distance) == pytest.approx((28.0, 24.0, 9.0))

        QTest.keyClick(quick, Qt.Key.Key_Equal)
        _wait_stopped(camera)
        assert camera.distance == pytest.approx(9.0 * 0.9)
        assert _target(camera) == pytest.approx((0.0, 0.0, 0.0))

        QTest.keyClick(quick, Qt.Key.Key_Minus)
        _wait_stopped(camera)
        assert camera.distance == pytest.approx(9.0)

        QTest.keyClick(quick, Qt.Key.Key_R)
        for _ in range(4):
            QApplication.processEvents()
        assert camera.distance == pytest.approx(9.0)
    finally:
        _close(widget, app)


def test_focusing_the_widget_enables_the_keyboard(app: QApplication) -> None:
    widget = MathPlot3DWidget()
    widget.resize(600, 420)
    widget.show()
    assert QTest.qWaitForWindowExposed(widget), "no usable display/GPU scenegraph"
    QTest.qWait(30)
    quick = widget._quick
    camera = widget.camera
    try:
        widget.setFocus()
        QTest.qWait(30)
        QApplication.processEvents()
        assert quick.rootObject().property("activeFocus"), \
            "MathPlot3DWidget.setFocus did not reach the QML view"
        before_yaw = camera.yaw
        QTest.keyClick(quick, Qt.Key.Key_Right)
        _wait_stopped(camera)
        assert camera.yaw == pytest.approx(before_yaw + 10.0)
    finally:
        _close(widget, app)


def test_held_arrow_rotates_continuously_without_os_repeat_delay(
    app: QApplication,
) -> None:
    widget, quick = _shown_widget(app)
    camera = widget.camera
    try:
        _focus(quick)
        start_yaw = camera.yaw
        QTest.keyPress(quick, Qt.Key.Key_Right)
        QTest.qWait(300)
        held_yaw = camera.yaw
        QTest.keyRelease(quick, Qt.Key.Key_Right)
        _wait_stopped(camera)
        settled_yaw = camera.yaw
        QTest.qWait(120)
        QApplication.processEvents()
        assert held_yaw > start_yaw + 20.0, "holding Right did not keep orbiting"
        assert camera.yaw == pytest.approx(settled_yaw, abs=1e-9), \
            "the view kept orbiting after key release"
    finally:
        _close(widget, app)


def test_shift_arrows_pan_like_right_button_drag(app: QApplication) -> None:
    widget, quick = _shown_widget(app)
    camera = widget.camera
    try:
        _focus(quick)
        camera.set_view(0.0, 85.0, 9.0, 0.0, 0.0, 0.0)
        before = camera.curve_view().project((0.0, 0.0, 0.0))
        assert before is not None

        QTest.keyClick(quick, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
        _wait_stopped(camera)
        after = camera.curve_view().project((0.0, 0.0, 0.0))
        assert after is not None
        assert after[0] == pytest.approx(before[0] - 0.1 * quick.width(), abs=1.5)
        assert after[1] == pytest.approx(before[1], abs=1.5)

        camera.set_view(0.0, 85.0, 9.0, 0.0, 0.0, 0.0)
        before = camera.curve_view().project((0.0, 0.0, 0.0))
        assert before is not None
        QTest.keyClick(quick, Qt.Key.Key_Up, Qt.KeyboardModifier.ShiftModifier)
        _wait_stopped(camera)
        after = camera.curve_view().project((0.0, 0.0, 0.0))
        assert after is not None
        assert after[0] == pytest.approx(before[0], abs=1.5)
        assert after[1] == pytest.approx(before[1] + 0.1 * quick.height(), abs=1.5)
    finally:
        _close(widget, app)


def test_held_shift_arrows_pan_diagonally(app: QApplication) -> None:
    widget, quick = _shown_widget(app)
    camera = widget.camera
    try:
        _focus(quick)
        camera.set_view(0.0, 85.0, 9.0, 0.0, 0.0, 0.0)
        before = camera.curve_view().project((0.0, 0.0, 0.0))
        assert before is not None
        step_x = 0.1 * quick.width()
        step_y = 0.1 * quick.height()
        QTest.keyPress(quick, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
        QTest.keyPress(quick, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
        QTest.qWait(250)
        QTest.keyRelease(quick, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
        QTest.keyRelease(quick, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
        _wait_stopped(camera)
        after = camera.curve_view().project((0.0, 0.0, 0.0))
        assert after is not None
        assert after[0] < before[0] - 1.5 * step_x
        assert after[1] < before[1] - 1.5 * step_y
    finally:
        _close(widget, app)


def test_releasing_one_of_two_opposite_keys_resumes_panning(
    app: QApplication,
) -> None:
    widget, quick = _shown_widget(app)
    camera = widget.camera
    try:
        _focus(quick)
        camera.set_view(0.0, 85.0, 9.0, 0.0, 0.0, 0.0)
        step = 0.1 * quick.width()
        QTest.keyPress(quick, Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier)
        QTest.keyPress(quick, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
        QTest.qWait(100)
        before_release = camera.curve_view().project((0.0, 0.0, 0.0))
        assert before_release is not None
        QTest.keyRelease(quick, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
        QTest.qWait(250)
        QTest.keyRelease(quick, Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier)
        _wait_stopped(camera)
        after = camera.curve_view().project((0.0, 0.0, 0.0))
        assert after is not None
        assert after[0] > before_release[0] + step, \
            "releasing the opposite key did not resume the held pan"
    finally:
        _close(widget, app)


def test_held_zoom_key_keeps_zooming(app: QApplication) -> None:
    widget, quick = _shown_widget(app)
    camera = widget.camera
    try:
        _focus(quick)
        QTest.keyPress(quick, Qt.Key.Key_Equal)
        QTest.qWait(300)
        QTest.keyRelease(quick, Qt.Key.Key_Equal)
        _wait_stopped(camera)
        assert camera.distance < 9.0 * 0.9 ** 2
        settled = camera.distance
        QTest.qWait(120)
        QApplication.processEvents()
        assert camera.distance == pytest.approx(settled, abs=1e-9)
    finally:
        _close(widget, app)


def test_pointer_press_stops_an_in_flight_zoom(app: QApplication) -> None:
    widget, quick = _shown_widget(app)
    camera = widget.camera
    try:
        _wheel(quick, quick.width() / 2, quick.height() / 2, angle=120)
        for _ in range(100):
            QTest.qWait(5)
            QApplication.processEvents()
            if camera.distance != 9.0:
                break
        assert camera.distance != 9.0
        yaw_before = camera.yaw
        _drag(quick, delta=QPoint(40, 0))
        assert camera.yaw == pytest.approx(yaw_before - 10.0)
        frozen = camera.distance
        QTest.qWait(180)
        QApplication.processEvents()
        assert camera.distance == pytest.approx(frozen, abs=1e-9), \
            "the zoom animation kept running after a drag"
    finally:
        _close(widget, app)


def test_interactions_emit_no_qml_warnings(app: QApplication) -> None:
    with _capture_qml_messages() as messages:
        widget, quick = _shown_widget(app)
        camera = widget.camera
        _drag(quick, delta=QPoint(20, 10))
        _drag(quick, button=Qt.MouseButton.RightButton, delta=QPoint(20, 0))
        _wheel(quick, quick.width() / 2, quick.height() / 2, angle=120)
        _wait_stopped(camera)
        _focus(quick)
        QTest.keyClick(quick, Qt.Key.Key_Right)
        _wait_stopped(camera)
        QTest.keyClick(quick, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
        _wait_stopped(camera)
        QTest.keyClick(quick, Qt.Key.Key_Equal)
        _wait_stopped(camera)
        QTest.keyClick(quick, Qt.Key.Key_Minus)
        _wait_stopped(camera)
        QTest.keyClick(quick, Qt.Key.Key_Home)
        for _ in range(4):
            QApplication.processEvents()
        assert not [m for m in messages if "TypeError" in m or "Error" in m], messages
        _close(widget, app)


def test_drag_over_plot_in_a_flickable_orbits_instead_of_flicking(
    app: QApplication, tmp_path: Path
) -> None:
    register_qml_types()
    qml = """
import QtQuick
import QmlMathPlot3D 1.0

Item {
    width: 480
    height: 360
    Flickable {
        id: flick
        objectName: "flick"
        anchors.fill: parent
        contentWidth: 1200
        contentHeight: 800
        Plot3DView {
            objectName: "plot"
            width: 1200
            height: 800
        }
    }
}
"""
    path = tmp_path / "qmlmathplot3d_flickable_test.qml"
    path.write_text(qml, encoding="utf-8")
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.setSource(QUrl.fromLocalFile(str(path)))
    assert view.status() is QQuickView.Status.Ready, [e.toString() for e in view.errors()]
    view.show()
    for _ in range(200):
        app.processEvents()
        if view.isExposed():
            break
    else:
        pytest.skip("no exposed scene graph")

    root = view.rootObject()
    plot_item = root.findChild(object, "plot")
    assert plot_item is not None
    # Read the Python camera through a QML property forwarder is not needed here: the
    # QML-created default plot is reachable through the Camera3D QObject's Python wrapper.
    camera = plot_item.property("camera")
    assert camera is not None
    start_yaw = camera.yaw

    flick = root.findChild(object, "flick")
    assert flick is not None
    start_x = QPointF(240.0, 180.0)
    _send(view, QEvent.Type.MouseButtonPress, start_x, Qt.MouseButton.LeftButton,
          Qt.MouseButton.LeftButton)
    for i in range(1, 13):
        _send(view, QEvent.Type.MouseMove, start_x + QPointF(300.0 * i / 12, 0.0),
              Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
    _send(view, QEvent.Type.MouseButtonRelease, start_x + QPointF(300.0, 0.0),
          Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
    for _ in range(10):
        app.processEvents()
    assert camera.yaw != start_yaw, "the drag did not orbit the 3-D camera"
    assert flick.property("contentX") == 0.0, "the Flickable stole the drag"
    view.close()
