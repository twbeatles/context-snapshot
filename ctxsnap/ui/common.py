"""Small layout and input helpers shared by the main window and dialogs."""

from __future__ import annotations

from typing import Callable

from PySide6 import QtCore, QtWidgets

from ctxsnap.utils import safe_parse_datetime


def format_timestamp(value: object) -> str:
    """Return a readable local timestamp, or the raw value if it cannot be parsed."""
    raw = str(value or "")
    parsed = safe_parse_datetime(raw)
    return parsed.strftime("%Y-%m-%d %H:%M") if parsed else raw


def make_scrollable(widget: QtWidgets.QWidget) -> QtWidgets.QScrollArea:
    """Wrap a widget so it scrolls instead of being squeezed."""
    scroll = QtWidgets.QScrollArea()
    scroll.setWidget(widget)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    return scroll


def fit_to_screen(window: QtWidgets.QWidget, width: int, height: int) -> None:
    """Resize to the preferred size without exceeding the available screen."""
    screen = window.screen() or QtWidgets.QApplication.primaryScreen()
    if screen is not None:
        available = screen.availableGeometry()
        width = min(width, available.width() - 32)
        height = min(height, available.height() - 56)
    window.resize(width, height)


def compact_combo(combo: QtWidgets.QComboBox, chars: int = 8) -> None:
    """Stop long items from dictating the minimum width of the whole window."""
    combo.setSizeAdjustPolicy(
        QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
    )
    combo.setMinimumContentsLength(chars)


class _ReturnKeyFilter(QtCore.QObject):
    def __init__(self, parent: QtCore.QObject, callback: Callable[[], None]) -> None:
        super().__init__(parent)
        self._callback = callback

    def eventFilter(self, obj: QtCore.QObject, event: QtCore.QEvent) -> bool:
        if event.type() == QtCore.QEvent.Type.KeyPress and event.key() in (  # type: ignore[attr-defined]
            QtCore.Qt.Key.Key_Return,
            QtCore.Qt.Key.Key_Enter,
        ):
            self._callback()
            return True
        return False


def bind_return_key(edit: QtWidgets.QLineEdit, callback: Callable[[], None]) -> None:
    """Handle Enter locally so it does not also trigger the dialog default button."""
    edit.installEventFilter(_ReturnKeyFilter(edit, callback))
