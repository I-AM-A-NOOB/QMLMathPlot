"""Small helpers shared by the 2-D and 3-D offscreen export paths.

The helpers deliberately keep Qt imports lazy and contain no plot semantics: package
export modules own camera save/restore and sizing, while this module owns the mechanics
of pumping queued events, draining deferred deletes and taking the synchronous
``QQuickWidget.grabFramebuffer()`` readback.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover - typing only
    from PySide6.QtGui import QImage

__all__ = ["drain_deferred_deletes", "grab_quick_widget"]


def drain_deferred_deletes() -> None:
    """Run Qt's deferred-delete events before creating another offscreen widget."""
    from PySide6.QtCore import QCoreApplication, QEvent

    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def grab_quick_widget(
    widget: Any,
    *,
    settle_rounds: int = 3,
    timeout_ms: int = 2000,
) -> QImage:
    """Process queued work and read back a shown offscreen ``QQuickWidget``.

    QML ``Canvas`` furniture and the first QtQuick3D frame both need queued events to run
    before the synchronous grab; a short bounded retry covers slow first frames without
    adding a permanent event-loop dependency.  Returns a non-null image or raises rather
    than silently writing an empty file.
    """
    from PySide6.QtCore import QCoreApplication, QElapsedTimer, QThread

    for _ in range(max(1, int(settle_rounds))):
        QCoreApplication.processEvents()
    image = widget.grabFramebuffer()
    if not image.isNull():
        return image

    timer = QElapsedTimer()
    timer.start()
    while timer.elapsed() < timeout_ms:
        QCoreApplication.processEvents()
        QThread.msleep(10)
        image = widget.grabFramebuffer()
        if not image.isNull():
            return image
    raise RuntimeError("the offscreen widget produced no image")
