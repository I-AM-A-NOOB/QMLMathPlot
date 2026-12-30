"""3D test fixtures: reuse QApplication when the full suite already created one."""
from __future__ import annotations

import sys

import pytest


@pytest.fixture(scope="session")
def app():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        application = QApplication(sys.argv[:1])
    return application
