from __future__ import annotations

from pathlib import PureWindowsPath
from typing import Any, Dict, List, Optional, cast

from PySide6 import QtCore, QtGui, QtWidgets

from ctxsnap.i18n import tr
from ctxsnap.ui.common import format_timestamp
from ctxsnap.ui.styles import COLORS

ITEM_ROLE = int(QtCore.Qt.ItemDataRole.UserRole) + 1

_PAD_X = 12
_PAD_Y = 9
_GAP = 4


class SnapshotItemDelegate(QtWidgets.QStyledItemDelegate):
    """Three-line snapshot row: title, folder and time, state and tags.

    Text is painted directly so user input is never interpreted as markup, and
    every line elides to the available width.
    """

    @staticmethod
    def _fonts(
        base: QtGui.QFont,
    ) -> tuple[QtGui.QFont, QtGui.QFont]:
        title = QtGui.QFont(base)
        title.setPixelSize(14)
        title.setWeight(QtGui.QFont.Weight.DemiBold)
        small = QtGui.QFont(base)
        small.setPixelSize(12)
        return title, small

    def paint(
        self,
        painter: QtGui.QPainter,
        option: QtWidgets.QStyleOptionViewItem,
        index: QtCore.QModelIndex | QtCore.QPersistentModelIndex,
    ) -> None:
        options = QtWidgets.QStyleOptionViewItem(option)
        self.initStyleOption(options, index)
        options_any = cast(Any, options)
        style = (
            options_any.widget.style()
            if options_any.widget
            else QtWidgets.QApplication.style()
        )
        options_any.text = ""
        style.drawControl(
            QtWidgets.QStyle.ControlElement.CE_ItemViewItem,
            options,
            painter,
            options_any.widget,
        )

        item: Dict[str, Any] = index.data(ITEM_ROLE) or {}
        title_font, small_font = self._fonts(options_any.font)
        title_metrics = QtGui.QFontMetrics(title_font)
        small_metrics = QtGui.QFontMetrics(small_font)
        rect = options_any.rect.adjusted(_PAD_X, _PAD_Y, -_PAD_X, -_PAD_Y)

        painter.save()

        def line(
            top: int,
            font: QtGui.QFont,
            metrics: QtGui.QFontMetrics,
            color: str,
            text: str,
            mode: QtCore.Qt.TextElideMode = QtCore.Qt.TextElideMode.ElideRight,
        ) -> int:
            painter.setFont(font)
            painter.setPen(QtGui.QColor(color))
            painter.drawText(
                QtCore.QRect(rect.left(), top, rect.width(), metrics.height()),
                int(
                    QtCore.Qt.AlignmentFlag.AlignLeft
                    | QtCore.Qt.AlignmentFlag.AlignVCenter
                ),
                metrics.elidedText(text, mode, rect.width()),
            )
            return top + metrics.height() + _GAP

        top = line(
            rect.top(),
            title_font,
            title_metrics,
            COLORS["text"],
            str(item.get("title", "")),
        )

        root = str(item.get("root", ""))
        folder = PureWindowsPath(root).name or root
        meta = "  ·  ".join(
            part
            for part in (format_timestamp(item.get("created_at", "")), folder)
            if part
        )
        top = line(
            top,
            small_font,
            small_metrics,
            COLORS["text_secondary"],
            meta,
            QtCore.Qt.TextElideMode.ElideMiddle,
        )

        labels = []
        if item.get("pinned"):
            labels.append(tr("Pinned badge"))
        if item.get("archived"):
            labels.append(tr("Archived badge"))
        labels.extend(f"#{tag}" for tag in (item.get("tags") or []))
        line(top, small_font, small_metrics, COLORS["accent_text"], "  ".join(labels))

        painter.restore()

    def sizeHint(
        self,
        option: QtWidgets.QStyleOptionViewItem,
        index: QtCore.QModelIndex | QtCore.QPersistentModelIndex,
    ) -> QtCore.QSize:
        title_font, small_font = self._fonts(cast(Any, option).font)
        height = (
            QtGui.QFontMetrics(title_font).height()
            + 2 * QtGui.QFontMetrics(small_font).height()
            + 2 * _GAP
            + 2 * _PAD_Y
        )
        # Width follows the viewport; lines elide instead of scrolling sideways.
        return QtCore.QSize(0, height)


class SnapshotListModel(QtCore.QAbstractListModel):
    def __init__(self, parent: Optional[QtCore.QObject] = None) -> None:
        super().__init__(parent)
        self._items: List[Dict[str, Any]] = []

    def set_items(self, items: List[Dict[str, Any]]) -> None:
        self.beginResetModel()
        self._items = items
        self.endResetModel()

    def rowCount(
        self,
        parent: QtCore.QModelIndex
        | QtCore.QPersistentModelIndex = QtCore.QModelIndex(),
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._items)

    def id_for_index(self, index: QtCore.QModelIndex) -> Optional[str]:
        if not index.isValid():
            return None
        row = index.row()
        if row < 0 or row >= len(self._items):
            return None
        return str(self._items[row].get("id") or "")

    def row_for_id(self, sid: str) -> int:
        for row, item in enumerate(self._items):
            if str(item.get("id") or "") == sid:
                return row
        return -1

    def data(
        self,
        index: QtCore.QModelIndex | QtCore.QPersistentModelIndex,
        role: int = int(QtCore.Qt.ItemDataRole.DisplayRole),
    ) -> Any:
        if not index.isValid():
            return None
        row = index.row()
        if row < 0 or row >= len(self._items):
            return None

        item = self._items[row]
        if role == int(QtCore.Qt.ItemDataRole.DisplayRole):
            # Plain text: used by screen readers and keyboard type-ahead.
            return str(item.get("title", ""))
        if role == int(QtCore.Qt.ItemDataRole.ToolTipRole):
            title = str(item.get("title", ""))
            root = str(item.get("root", ""))
            # Leading newline-joined plain text; Qt only treats tags as rich text.
            return f"{title}\n{root}".replace("<", "‹").replace(">", "›")
        if role == int(QtCore.Qt.ItemDataRole.UserRole):
            return str(item.get("id") or "")
        if role == ITEM_ROLE:
            return item
        return None
