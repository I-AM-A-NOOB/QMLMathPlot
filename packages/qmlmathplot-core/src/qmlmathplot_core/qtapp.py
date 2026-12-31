"""Qt application lifecycle helpers shared by QMLMathPlot and QMLMathPlot3D.

The modules stay import-light: PySide6 is imported only when a helper is called, so
``import qmlmathplot_core`` never loads Qt.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from typing import Any

__all__ = ["ensure_app", "launch_window", "require_widget_app"]

# Keep the created application alive for hosts that call a launcher with block=False.
_created_application: Any = None


def ensure_app(
    argv: Sequence[str] | None = None,
    *,
    widgets: bool = True,
) -> Any:
    """Return the process application, creating one when none exists.

    With ``widgets=True`` the application must be a ``QApplication`` because
    ``QQuickWidget`` cannot exist under a bare ``QGuiApplication`` (constructing a QWidget
    there aborts inside Qt).  With ``widgets=False`` a ``QGuiApplication`` is enough.
    """
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtGui import QGuiApplication

    existing = QCoreApplication.instance()
    if existing is not None:
        if widgets:
            from PySide6.QtWidgets import QApplication

            if not isinstance(existing, QApplication):
                raise RuntimeError(
                    "this host has a QGuiApplication/QCoreApplication, not a QApplication; "
                    "create a QApplication before using QtWidgets or offscreen export"
                )
        elif not isinstance(existing, QGuiApplication):
            raise RuntimeError(
                "this host has a QCoreApplication, not a QGuiApplication; "
                "Qt Quick needs a GUI application"
            )
        return existing

    arguments = list(argv) if argv is not None else sys.argv[:1]
    if widgets:
        from PySide6.QtWidgets import QApplication

        application = QApplication(arguments)
    else:
        application = QGuiApplication(arguments)
    global _created_application
    _created_application = application
    return application


def require_widget_app(*, context: str, hint: str) -> Any:
    """Return the existing ``QApplication`` or raise a clear, non-fatal error.

    Used by offscreen export: creating a QWidget under a bare ``QGuiApplication`` aborts
    inside Qt, so the check has to happen before any widget is constructed.
    """
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtWidgets import QApplication

    application = QCoreApplication.instance()
    if not isinstance(application, QApplication):
        raise RuntimeError(f"{context} needs a QApplication: {hint}")
    return application


def launch_window(
    widget: Any,
    *,
    app: Any,
    created_app: bool,
    block: bool | None = None,
    title: str | None = None,
) -> bool:
    """Show a top-level widget and optionally run the Qt event loop.

    ``block=None`` means "run the event loop only when this launcher created the
    application"; an existing host event loop keeps control and receives the widget
    immediately.  Returns whether the event loop was entered.
    """
    if title:
        widget.setWindowTitle(title)
    widget.show()
    should_block = created_app if block is None else bool(block)
    if should_block:
        app.exec()
    return should_block
