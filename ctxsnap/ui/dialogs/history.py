from __future__ import annotations

import difflib
import html
from typing import Any, Callable, Dict, List, Optional

from PySide6 import QtCore, QtWidgets

from ctxsnap.i18n import tr
from ctxsnap.ui.common import compact_combo, fit_to_screen, format_timestamp
from ctxsnap.ui.styles import COLORS, NoScrollComboBox


class RestoreHistoryDialog(QtWidgets.QDialog):
    restoreRequested = QtCore.Signal(str)

    def __init__(
        self,
        parent: QtWidgets.QWidget,
        history: Dict[str, Any],
        titles: Optional[Dict[str, str]] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Restore History"))
        self.setModal(True)
        self.setMinimumSize(560, 420)
        fit_to_screen(self, 680, 520)
        self._titles = titles or {}

        title = QtWidgets.QLabel(tr("Restore History"))
        title.setObjectName("TitleLabel")

        self.listw = QtWidgets.QListWidget()
        self.listw.setSelectionMode(
            QtWidgets.QAbstractItemView.SelectionMode.SingleSelection
        )
        self.detail = QtWidgets.QTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText(tr("Select a restore entry to view details."))

        self._items = (
            history.get("restores", [])
            if isinstance(history.get("restores"), list)
            else []
        )
        for entry in self._items:
            self.listw.addItem(
                f"{format_timestamp(entry.get('created_at', ''))}  ·  "
                f"{self._title_for(entry)}"
            )

        self.listw.currentRowChanged.connect(self._on_select)
        self.listw.itemDoubleClicked.connect(lambda _item: self._request_restore())

        btn_restore = QtWidgets.QPushButton(tr("Restore Again"))
        btn_restore.setProperty("primary", True)
        btn_restore.clicked.connect(self._request_restore)
        btn_close = QtWidgets.QPushButton(tr("Close"))
        btn_close.clicked.connect(self.accept)
        btn_row = QtWidgets.QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)
        btn_row.addWidget(btn_restore)
        btn_row.addWidget(btn_close)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.addWidget(title)
        layout.addWidget(self.listw, 1)
        layout.addWidget(self.detail, 2)
        layout.addLayout(btn_row)

    def _title_for(self, entry: Dict[str, Any]) -> str:
        sid = str(entry.get("snapshot_id", ""))
        return self._titles.get(sid) or sid

    def _on_select(self, row: int) -> None:
        if row < 0 or row >= len(self._items):
            self.detail.clear()
            return
        entry = self._items[row]
        failed_raw = entry.get("running_apps_failed")
        failed_count = entry.get("running_apps_failed_count")
        if failed_count is None:
            if isinstance(failed_raw, list):
                failed_count = len(failed_raw)
            elif isinstance(failed_raw, (int, float)):
                failed_count = int(failed_raw)
            else:
                failed_count = 0

        def yes_no(key: str) -> str:
            return tr("Yes") if entry.get(key) else tr("No")

        lines = [
            self._title_for(entry),
            format_timestamp(entry.get("created_at", "")),
            f"ID: {entry.get('snapshot_id', '')}",
            "",
            tr("Actions"),
            f"  {tr('Open folder')}: {yes_no('open_folder')}",
            f"  {tr('Open terminal')}: {yes_no('open_terminal')}",
            f"  {tr('Open VSCode')}: {yes_no('open_vscode')}",
            f"  {tr('Open running apps')}: {yes_no('open_running_apps')}",
            "",
            tr("Results"),
            f"  {tr('Apps requested')}: {entry.get('running_apps_requested', 0)}",
            f"  {tr('Apps failed')}: {failed_count}",
            f"  {tr('Root missing')}: {yes_no('root_missing')}",
            f"  {tr('VSCode opened')}: {yes_no('vscode_opened')}",
        ]
        self.detail.setPlainText("\n".join(str(line) for line in lines))

    def _request_restore(self) -> None:
        row = self.listw.currentRow()
        if row < 0 or row >= len(self._items):
            return
        sid = str(self._items[row].get("snapshot_id", "") or "").strip()
        if not sid:
            return
        self.restoreRequested.emit(sid)
        self.accept()


class CompareDialog(QtWidgets.QDialog):
    def __init__(
        self,
        parent: QtWidgets.QWidget,
        snapshots: List[Dict[str, Any]],
        loader: Callable[[str], Optional[Dict[str, Any]]],
        current_id: str = "",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Compare Snapshots"))
        self.setModal(True)
        self.setMinimumSize(640, 440)
        fit_to_screen(self, 860, 600)
        self._snaps = snapshots
        self._loader = loader

        title = QtWidgets.QLabel(tr("Compare two snapshots"))
        title.setObjectName("TitleLabel")

        # Combo boxes with labels
        label_a = QtWidgets.QLabel("A:")
        label_a.setObjectName("SubtitleLabel")
        label_b = QtWidgets.QLabel("B:")
        label_b.setObjectName("SubtitleLabel")

        self.left_combo = NoScrollComboBox()
        self.right_combo = NoScrollComboBox()
        for snap in snapshots:
            label = (
                f"{snap.get('title', '')}  ·  "
                f"{format_timestamp(snap.get('created_at', ''))}"
            )
            self.left_combo.addItem(label)
            self.right_combo.addItem(label)
        compact_combo(self.left_combo, 12)
        compact_combo(self.right_combo, 12)

        if snapshots:
            ids = [str(snap.get("id") or "") for snap in snapshots]
            first = ids.index(current_id) if current_id in ids else 0
            self.left_combo.setCurrentIndex(first)
            second = 1 if first == 0 else 0
            self.right_combo.setCurrentIndex(min(second, len(snapshots) - 1))

        row = QtWidgets.QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(label_a)
        row.addWidget(self.left_combo, 1)
        row.addSpacing(16)
        row.addWidget(label_b)
        row.addWidget(self.right_combo, 1)

        self.diff_view = QtWidgets.QTextEdit()
        self.diff_view.setReadOnly(True)
        legend = QtWidgets.QLabel(tr("Compare legend"))
        legend.setObjectName("HintLabel")
        legend.setWordWrap(True)

        # The diff follows the selection, so there is no separate run button.
        self.left_combo.currentIndexChanged.connect(lambda _i: self._run_compare())
        self.right_combo.currentIndexChanged.connect(lambda _i: self._run_compare())

        btn_close = QtWidgets.QPushButton(tr("Close"))
        btn_close.clicked.connect(self.accept)

        btn_row = QtWidgets.QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)
        btn_row.addWidget(btn_close)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.addWidget(title)
        layout.addLayout(row)
        layout.addWidget(legend)
        layout.addWidget(self.diff_view, 1)
        layout.addLayout(btn_row)
        self._run_compare()

    def _serialize(self, snap: Dict[str, Any]) -> List[str]:
        def files(entries: List[Any]) -> List[str]:
            return [
                f"  • {p.get('name', '')} → {p.get('exe', '')}" for p in entries[:10]
            ]

        recent = snap.get("recent_files", [])
        lines = [
            f"{tr('Title field')}: {snap.get('title', '')}",
            f"{tr('Created at')}: {format_timestamp(snap.get('created_at', ''))}",
            f"{tr('Root')}: {snap.get('root', '')}",
            f"{tr('Note')}:",
            *[f"  {row}" for row in str(snap.get("note", "") or "").splitlines()],
            "",
            f"{tr('Next actions')}:",
            *[f"  • {t}" for t in snap.get("todos", [])],
            "",
            f"{tr('Tags')}: " + ", ".join(snap.get("tags", []) or []),
            "",
            f"{tr('Recent files')}:",
            *[f"  • {p}" for p in recent[:10]],
        ]
        if len(recent) > 10:
            lines.append(f"  … +{len(recent) - 10}")
        lines.extend(["", f"{tr('Processes')}:", *files(snap.get("processes", []))])
        lines.extend(
            ["", f"{tr('Running apps')}:", *files(snap.get("running_apps", []))]
        )
        return lines

    def _run_compare(self) -> None:
        if not self._snaps:
            self.diff_view.setText(tr("Need at least two snapshots to compare"))
            return
        left_meta = self._snaps[self.left_combo.currentIndex()]
        right_meta = self._snaps[self.right_combo.currentIndex()]
        left_id = str(left_meta.get("id") or "")
        right_id = str(right_meta.get("id") or "")
        left = self._loader(left_id) or left_meta
        right = self._loader(right_id) or right_meta
        left_lines = self._serialize(left)
        right_lines = self._serialize(right)
        diff = list(
            difflib.unified_diff(
                left_lines,
                right_lines,
                fromfile="A",
                tofile="B",
                lineterm="",
            )
        )
        if not diff:
            self.diff_view.setPlainText(tr("No differences"))
            return
        self.diff_view.setHtml(self._diff_html(diff))

    @staticmethod
    def _diff_html(diff: List[str]) -> str:
        rows = []
        # The first two lines are the ---/+++ file headers.
        for line in diff[2:]:
            if line.startswith("@@"):
                rows.append(f"<p style='color:{COLORS['text_muted']};'>⋯</p>")
                continue
            color = COLORS["text_secondary"]
            if line.startswith("+"):
                color = COLORS["success"]
            elif line.startswith("-"):
                color = COLORS["danger"]
            rows.append(
                f"<div style='color:{color}; white-space:pre-wrap;'>"
                f"{html.escape(line) or '&nbsp;'}</div>"
            )
        return "".join(rows)


class SyncConflictsDialog(QtWidgets.QDialog):
    def __init__(self, parent: QtWidgets.QWidget, conflicts: Dict[str, Any]) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Sync Conflicts"))
        self.setModal(True)
        self.setMinimumSize(600, 420)
        fit_to_screen(self, 760, 520)

        title = QtWidgets.QLabel(tr("Sync Conflicts"))
        title.setObjectName("TitleLabel")

        self.listw = QtWidgets.QListWidget()
        self.detail = QtWidgets.QTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText(tr("Select a conflict to view details."))
        self._items = (
            conflicts.get("conflicts", [])
            if isinstance(conflicts.get("conflicts"), list)
            else []
        )
        for entry in self._items:
            label = (
                f"{format_timestamp(entry.get('at', ''))}  ·  "
                f"{entry.get('snapshot_id', '')}  ·  {entry.get('reason', '')}"
            )
            self.listw.addItem(label)
        self.listw.currentRowChanged.connect(self._on_select)

        btn_close = QtWidgets.QPushButton(tr("Close"))
        btn_close.clicked.connect(self.accept)
        btn_row = QtWidgets.QHBoxLayout()
        btn_row.addStretch(1)
        btn_row.addWidget(btn_close)

        body = QtWidgets.QHBoxLayout()
        body.addWidget(self.listw, 1)
        body.addWidget(self.detail, 2)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)
        layout.addWidget(title)
        layout.addLayout(body, 1)
        layout.addLayout(btn_row)

    def _on_select(self, row: int) -> None:
        if row < 0 or row >= len(self._items):
            self.detail.clear()
            return
        entry = self._items[row]
        local_payload = (
            entry.get("local_payload")
            if isinstance(entry.get("local_payload"), dict)
            else {}
        )
        remote_payload = (
            entry.get("remote_payload")
            if isinstance(entry.get("remote_payload"), dict)
            else {}
        )
        lines = [
            f"ID: {entry.get('snapshot_id', '')}",
            f"{tr('Occurred at')}: {format_timestamp(entry.get('at', ''))}",
            f"{tr('Provider')}: {entry.get('provider', '')}",
            f"{tr('Reason')}: {entry.get('reason', '')}",
            "",
            tr("Local copy"),
            f"  Rev: {entry.get('local_rev', '')}",
            f"  {tr('Updated at')}: "
            f"{format_timestamp(entry.get('local_updated_at', ''))}",
            f"  {tr('Title field')}: {local_payload.get('title', '')}",
            "",
            tr("Remote copy"),
            f"  Rev: {entry.get('remote_rev', '')}",
            f"  {tr('Updated at')}: "
            f"{format_timestamp(entry.get('remote_updated_at', ''))}",
            f"  {tr('Title field')}: {remote_payload.get('title', '')}",
        ]
        self.detail.setPlainText("\n".join(str(line) for line in lines))
