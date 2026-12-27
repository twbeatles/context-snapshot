from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets
from PySide6.QtNetwork import QLocalServer

from ctxsnap_win import _primary_instance_server

_APP: QtWidgets.QApplication | None = None


def _app() -> QtWidgets.QApplication:
    global _APP
    app = QtWidgets.QApplication.instance()
    _APP = app if isinstance(app, QtWidgets.QApplication) else None
    if _APP is None:
        _APP = QtWidgets.QApplication([])
    return _APP


def test_second_launch_detects_first_instance() -> None:
    _app()
    name = f"CtxSnap-test-{os.getpid()}"
    try:
        server = _primary_instance_server(name)
        assert server is not None
        assert _primary_instance_server(name) is None
    finally:
        QLocalServer.removeServer(name)
