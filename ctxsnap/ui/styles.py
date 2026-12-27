"""
CtxSnap design tokens and application stylesheet (dark, violet accent).
"""

from PySide6 import QtCore, QtGui, QtWidgets

from ctxsnap.utils import resource_path

_WHEEL_FILTERS: dict[int, QtCore.QObject] = {}


# ============================================================
# Scroll-Safe Widgets (prevent accidental value changes on scroll)
# ============================================================
class NoScrollMixin:
    """Mixin to prevent wheel events from changing values unless focused."""

    def wheelEvent(self, event: QtGui.QWheelEvent) -> None:
        widget = self if isinstance(self, QtWidgets.QWidget) else None
        if widget is not None and widget.hasFocus():
            super_widget = super()
            casted = super_widget if isinstance(super_widget, object) else None
            if casted is not None:
                # Delegate to the underlying widget implementation.
                getattr(casted, "wheelEvent")(event)
        else:
            event.ignore()


class NoScrollComboBox(NoScrollMixin, QtWidgets.QComboBox):
    """ComboBox that ignores wheel events unless focused."""

    pass


class NoScrollSpinBox(NoScrollMixin, QtWidgets.QSpinBox):
    """SpinBox that ignores wheel events unless focused."""

    pass


class NoScrollDoubleSpinBox(NoScrollMixin, QtWidgets.QDoubleSpinBox):
    """DoubleSpinBox that ignores wheel events unless focused."""

    pass


def disable_wheel_scroll(widget: QtWidgets.QWidget) -> None:
    """
    Install an event filter on a widget to prevent wheel events
    from changing its value unless it has focus.
    """

    class WheelFilter(QtCore.QObject):
        def eventFilter(self, obj: QtCore.QObject, event: QtCore.QEvent) -> bool:
            if event.type() == QtCore.QEvent.Type.Wheel:
                if isinstance(obj, QtWidgets.QWidget) and not obj.hasFocus():
                    event.ignore()
                    return True
            return False

    # Hold a strong reference to the filter to prevent garbage collection.
    wheel_filter = WheelFilter(widget)
    widget_id = id(widget)
    _WHEEL_FILTERS[widget_id] = wheel_filter
    widget.destroyed.connect(
        lambda _=None, wid=widget_id: _WHEEL_FILTERS.pop(wid, None)
    )
    widget.installEventFilter(wheel_filter)
    widget.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)


# ============================================================
# Design Tokens
# ============================================================
# Text colors keep at least 4.5:1 contrast on every surface they are used on.
COLORS = {
    "bg": "#0f0f14",
    "surface": "#171720",
    "raised": "#24243a",
    "raised_hover": "#2e2e48",
    "border": "#2a2a40",
    "border_strong": "#44445e",
    "text": "#f0f0f5",
    "text_secondary": "#a8a8bf",
    "text_muted": "#8c8ca6",
    "text_disabled": "#66667c",
    "accent": "#6d4ee8",
    "accent_hover": "#7a5cf5",
    "accent_pressed": "#5b3fd0",
    "accent_text": "#b3a0ff",
    "selection": "#2b2350",
    "success": "#4ade80",
    "warning": "#fbbf24",
    "danger": "#f87171",
}

_QSS_TEMPLATE = """
QWidget {
    color: @text@;
    font-family: 'Segoe UI', 'Malgun Gothic', sans-serif;
    font-size: 13px;
}
QMainWindow, QDialog { background-color: @bg@; }

QLabel#TitleLabel { font-size: 18px; font-weight: 700; }
QLabel#SubtitleLabel { font-size: 14px; font-weight: 600; color: @accent_text@; }
QLabel#HintLabel { font-size: 12px; color: @text_muted@; }
QLabel#WarningLabel { color: @warning@; font-weight: 600; }
QLabel#ErrorLabel { color: @danger@; font-weight: 600; }

QGroupBox {
    background-color: @surface@;
    border: 1px solid @border@;
    border-radius: 12px;
    margin-top: 24px;
    padding: 10px;
    font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    padding: 2px 4px;
    color: @accent_text@;
}

QLineEdit, QTextEdit, QPlainTextEdit, QTextBrowser {
    background-color: @bg@;
    border: 1px solid @border@;
    border-radius: 8px;
    padding: 7px 10px;
    selection-background-color: @accent@;
    selection-color: #ffffff;
}
QLineEdit:hover, QTextEdit:hover { border-color: @border_strong@; }
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QTextBrowser:focus {
    border-color: @accent_text@;
}
QLineEdit:disabled { color: @text_disabled@; background-color: @surface@; }

QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: @surface@;
    border: 1px solid @border@;
    border-radius: 8px;
    padding: 6px 10px;
    min-height: 20px;
}
QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover { border-color: @border_strong@; }
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { border-color: @accent_text@; }
QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {
    color: @text_disabled@;
}
QComboBox::drop-down { border: none; width: 26px; }
QComboBox::down-arrow { image: url("@icons@/chevron-down.png"); width: 14px; height: 14px; }
QComboBox QAbstractItemView {
    background-color: @surface@;
    border: 1px solid @border_strong@;
    selection-background-color: @accent@;
    selection-color: #ffffff;
    outline: none;
    padding: 4px;
}
QSpinBox::up-button, QDoubleSpinBox::up-button {
    subcontrol-origin: border; subcontrol-position: top right;
    width: 22px; border: none;
}
QSpinBox::down-button, QDoubleSpinBox::down-button {
    subcontrol-origin: border; subcontrol-position: bottom right;
    width: 22px; border: none;
}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {
    image: url("@icons@/chevron-up.png"); width: 11px; height: 11px;
}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {
    image: url("@icons@/chevron-down.png"); width: 11px; height: 11px;
}

QPushButton, QToolButton {
    background-color: @raised@;
    border: 1px solid @border_strong@;
    border-radius: 8px;
    padding: 7px 14px;
}
QPushButton:hover, QToolButton:hover { background-color: @raised_hover@; }
QPushButton:pressed, QToolButton:pressed { background-color: @surface@; }
QPushButton:focus, QToolButton:focus { border: 1px solid @accent_text@; }
QPushButton:disabled, QToolButton:disabled {
    background-color: @surface@;
    color: @text_disabled@;
    border-color: @border@;
}
QToolButton::menu-indicator { image: none; }

QPushButton[primary="true"] {
    background-color: @accent@;
    border-color: @accent@;
    color: #ffffff;
    font-weight: 600;
}
QPushButton[primary="true"]:hover { background-color: @accent_hover@; }
QPushButton[primary="true"]:pressed { background-color: @accent_pressed@; }
QPushButton[primary="true"]:focus { border: 1px solid #ffffff; }
QPushButton[primary="true"]:disabled {
    background-color: @surface@;
    border-color: @border@;
    color: @text_disabled@;
}
QPushButton[danger="true"] { color: @danger@; border-color: @danger@; }

QListView {
    background-color: @bg@;
    border: 1px solid @border@;
    border-radius: 10px;
    outline: none;
    padding: 4px;
}
QListView:focus { border-color: @accent_text@; }
QListView::item { border: 1px solid transparent; border-radius: 6px; padding: 5px 8px; }
QListView::item:hover { background-color: @surface@; }
QListView::item:selected {
    background-color: @selection@;
    border-color: @accent@;
    color: @text@;
}
QListView#SnapshotList::item { padding: 0; margin: 2px 0; border-radius: 10px; }
QListView#ChipList::item { padding: 0 4px; }

QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }

QScrollBar:vertical { background: transparent; width: 10px; margin: 4px 2px; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px 4px; }
QScrollBar::handle { background: @border_strong@; border-radius: 3px; }
QScrollBar::handle:vertical { min-height: 30px; }
QScrollBar::handle:horizontal { min-width: 30px; }
QScrollBar::handle:hover { background: @text_disabled@; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }

QSplitter::handle { background-color: @border@; width: 1px; }
QSplitter::handle:hover { background-color: @accent@; }

QTabWidget::pane { border: none; border-top: 1px solid @border@; }
QTabBar::tab {
    background: transparent;
    border: none;
    border-bottom: 2px solid transparent;
    padding: 8px 12px;
    color: @text_secondary@;
}
QTabBar::tab:hover { color: @text@; background-color: @surface@; }
QTabBar::tab:selected { color: @text@; border-bottom-color: @accent_text@; }

QCheckBox, QRadioButton { spacing: 8px; padding: 2px 0; }
QCheckBox:disabled, QRadioButton:disabled { color: @text_disabled@; }
QCheckBox::indicator, QListView::indicator {
    width: 16px;
    height: 16px;
    border: 1px solid @text_disabled@;
    border-radius: 4px;
    background-color: @bg@;
}
QCheckBox::indicator:hover, QCheckBox::indicator:focus { border-color: @accent_text@; }
QCheckBox::indicator:checked, QListView::indicator:checked {
    background-color: @accent@;
    border-color: @accent_text@;
    image: url("@icons@/check.png");
}
QCheckBox::indicator:disabled { border-color: @border@; }

QStatusBar { color: @text_muted@; border-top: 1px solid @border@; font-size: 12px; }

QMenuBar { background-color: @bg@; border-bottom: 1px solid @border@; padding: 2px; }
QMenuBar::item { background: transparent; padding: 5px 10px; border-radius: 6px; }
QMenuBar::item:selected { background-color: @raised@; }
QMenu {
    background-color: @surface@;
    border: 1px solid @border_strong@;
    padding: 4px;
}
QMenu::item { padding: 7px 24px; border-radius: 6px; }
QMenu::item:selected { background-color: @selection@; }
QMenu::item:disabled { color: @text_disabled@; }
QMenu::separator { height: 1px; background-color: @border@; margin: 4px 10px; }

QToolTip {
    background-color: @raised@;
    color: @text@;
    border: 1px solid @border_strong@;
    padding: 6px 8px;
}
"""


def build_app_qss() -> str:
    """Return the application stylesheet with tokens and icon paths resolved."""
    qss = _QSS_TEMPLATE.replace("@icons@", resource_path("assets/ui").as_posix())
    for name, value in COLORS.items():
        qss = qss.replace(f"@{name}@", value)
    return qss


def set_pretty_style(app: QtWidgets.QApplication) -> None:
    """Apply the dark Fusion palette used underneath the stylesheet."""
    app.setStyle("Fusion")
    hints = app.styleHints()
    if hasattr(hints, "setColorScheme"):
        # Keeps the native Windows title bar dark as well.
        hints.setColorScheme(QtCore.Qt.ColorScheme.Dark)

    palette = QtGui.QPalette()
    role = QtGui.QPalette.ColorRole
    for color_role, token in (
        (role.Window, "bg"),
        (role.WindowText, "text"),
        (role.Base, "surface"),
        (role.AlternateBase, "raised"),
        (role.Text, "text"),
        (role.PlaceholderText, "text_muted"),
        (role.Button, "raised"),
        (role.ButtonText, "text"),
        (role.Highlight, "accent"),
        (role.ToolTipBase, "raised"),
        (role.ToolTipText, "text"),
        (role.Link, "accent_text"),
        (role.LinkVisited, "accent_text"),
    ):
        palette.setColor(color_role, QtGui.QColor(COLORS[token]))
    palette.setColor(role.HighlightedText, QtGui.QColor("#ffffff"))
    for color_role in (role.Text, role.ButtonText, role.WindowText):
        palette.setColor(
            QtGui.QPalette.ColorGroup.Disabled,
            color_role,
            QtGui.QColor(COLORS["text_disabled"]),
        )
    app.setPalette(palette)
