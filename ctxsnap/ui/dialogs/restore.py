from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide6 import QtCore, QtWidgets

from ctxsnap.i18n import tr
from ctxsnap.ui.common import compact_combo, fit_to_screen, make_scrollable
from ctxsnap.ui.styles import NoScrollComboBox


class RestorePreviewDialog(QtWidgets.QDialog):
    def __init__(
        self,
        parent: QtWidgets.QWidget,
        snap: Dict[str, Any],
        open_folder: bool,
        open_terminal: bool,
        open_vscode: bool,
        open_running_apps: bool,
        *,
        show_checklist: bool = True,
        profiles: Optional[List[Dict[str, Any]]] = None,
        selected_profile: str = "",
    ):
        super().__init__(parent)
        self.setWindowTitle(tr("Restore preview"))
        self.setModal(True)
        self.setMinimumSize(560, 420)

        # Title section
        title = QtWidgets.QLabel(str(snap.get("title", "Snapshot")))
        title.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        title.setWordWrap(True)
        title.setObjectName("TitleLabel")

        hint = QtWidgets.QLabel(tr("Restore hint"))
        hint.setObjectName("HintLabel")
        hint.setWordWrap(True)

        # Restore options groupbox
        options_group = QtWidgets.QGroupBox(tr("Restore Options"))
        options_layout = QtWidgets.QVBoxLayout(options_group)
        options_layout.setSpacing(8)

        self.cb_folder = QtWidgets.QCheckBox(tr("Open folder"))
        self.cb_terminal = QtWidgets.QCheckBox(tr("Open terminal"))
        self.cb_vscode = QtWidgets.QCheckBox(tr("Open VSCode"))
        self.cb_running_apps = QtWidgets.QCheckBox(tr("Open running apps"))
        self.cb_checklist = QtWidgets.QCheckBox(tr("Show post-restore checklist"))
        self.cb_folder.setChecked(open_folder)
        self.cb_terminal.setChecked(open_terminal)
        self.cb_vscode.setChecked(open_vscode)
        self.cb_running_apps.setChecked(open_running_apps)
        self.cb_checklist.setChecked(show_checklist)

        options_layout.addWidget(self.cb_folder)
        options_layout.addWidget(self.cb_terminal)
        options_layout.addWidget(self.cb_vscode)
        options_layout.addWidget(self.cb_running_apps)
        options_layout.addWidget(self.cb_checklist)

        self.profile_combo: Optional[QtWidgets.QComboBox] = None
        self._profiles = [
            p
            for p in (profiles or [])
            if isinstance(p, dict) and str(p.get("name", "")).strip()
        ]
        if self._profiles:
            profile_row = QtWidgets.QHBoxLayout()
            profile_label = QtWidgets.QLabel(tr("Restore Profile"))
            self.profile_combo = NoScrollComboBox()
            compact_combo(self.profile_combo, 10)
            for profile in self._profiles:
                self.profile_combo.addItem(str(profile.get("name", "")), profile)
            idx = self.profile_combo.findText(selected_profile)
            if idx >= 0:
                self.profile_combo.setCurrentIndex(idx)
            self.profile_combo.currentIndexChanged.connect(self._apply_selected_profile)
            profile_row.addWidget(profile_label)
            profile_row.addWidget(self.profile_combo, 1)
            options_layout.addLayout(profile_row)
            self._apply_selected_profile(self.profile_combo.currentIndex())

        security_error = str(snap.get("_security_error", "") or "").strip()
        if security_error:
            warning = QtWidgets.QLabel(tr("Security warning"))
            warning.setObjectName("WarningLabel")
            warning.setWordWrap(True)
            options_layout.addWidget(warning)

        root = snap.get("root", "")
        note = snap.get("note", "")
        todos = snap.get("todos", [])
        recent = snap.get("recent_files", [])
        running_apps = snap.get("running_apps", [])

        # Apps list (if any)
        self.apps_list = QtWidgets.QListWidget()
        self.apps_list.setSelectionMode(
            QtWidgets.QAbstractItemView.SelectionMode.NoSelection
        )
        self.apps_list.setMaximumHeight(120)
        for app in running_apps:
            if not isinstance(app, dict):
                continue
            label = f"{app.get('name', '')}  ·  {app.get('exe', '')}"
            cmdline = app.get("cmdline") or []
            if isinstance(cmdline, list) and any(str(p).strip() for p in cmdline):
                args = " ".join(str(p) for p in cmdline[:3])
                if len(cmdline) > 3 or len(args) > 120:
                    args = args[:120] + "…"
                label += f"  ·  {args}"
            item = QtWidgets.QListWidgetItem(label)
            item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
            # Preselected; the list is only active when app restore is on.
            item.setCheckState(QtCore.Qt.CheckState.Checked)
            item.setData(QtCore.Qt.ItemDataRole.UserRole, app)
            self.apps_list.addItem(item)

        # Snapshot info display
        info = QtWidgets.QTextEdit()
        info.setReadOnly(True)
        info.setMinimumHeight(160)
        info.setPlaceholderText(tr("Snapshot details"))

        none = f"  {tr('None')}"
        todo_text = "\n".join([f"  {i + 1}. {t}" for i, t in enumerate(todos[:3]) if t])
        recent_text = "\n".join([f"  • {p}" for p in recent[:8]])

        note_text = "\n".join(f"  {row}" for row in str(note or "").splitlines())
        info.setPlainText(
            f"{tr('Next actions')}\n{todo_text or none}\n\n"
            f"{tr('Note')}\n{note_text or none}\n\n"
            f"{tr('Root')}\n  {root}\n\n"
            f"{tr('Recent files')} ({len(recent)})\n{recent_text or none}"
        )

        # Buttons
        btn_restore = QtWidgets.QPushButton(tr("Restore"))
        btn_restore.setProperty("primary", True)
        btn_restore.setDefault(True)
        btn_cancel = QtWidgets.QPushButton(tr("Cancel"))
        btn_cancel.setAutoDefault(False)
        btn_restore.clicked.connect(self.accept)
        btn_cancel.clicked.connect(self.reject)

        btn_row = QtWidgets.QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_restore)

        # Main layout: the body scrolls, title and buttons stay visible.
        body = QtWidgets.QWidget()
        body_layout = QtWidgets.QVBoxLayout(body)
        body_layout.setSpacing(10)
        body_layout.setContentsMargins(0, 0, 4, 0)
        body_layout.addWidget(options_group)

        if running_apps:
            apps_label = QtWidgets.QLabel(tr("Running apps to restore"))
            apps_label.setObjectName("SubtitleLabel")
            body_layout.addWidget(apps_label)
            body_layout.addWidget(self.apps_list)
        self.apps_list.setEnabled(self.cb_running_apps.isChecked())
        self.cb_running_apps.toggled.connect(self.apps_list.setEnabled)

        body_layout.addWidget(info, 1)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addWidget(make_scrollable(body), 1)
        layout.addLayout(btn_row)
        fit_to_screen(self, 700, 720)

    def _apply_selected_profile(self, row: int) -> None:
        if not self.profile_combo:
            return
        profile = self.profile_combo.itemData(row)
        if not isinstance(profile, dict):
            return
        self.cb_folder.setChecked(
            bool(profile.get("open_folder", self.cb_folder.isChecked()))
        )
        self.cb_terminal.setChecked(
            bool(profile.get("open_terminal", self.cb_terminal.isChecked()))
        )
        self.cb_vscode.setChecked(
            bool(profile.get("open_vscode", self.cb_vscode.isChecked()))
        )
        self.cb_running_apps.setChecked(
            bool(profile.get("open_running_apps", self.cb_running_apps.isChecked()))
        )
        self.cb_checklist.setChecked(
            bool(profile.get("show_checklist", self.cb_checklist.isChecked()))
        )

    def choices(self) -> Dict[str, Any]:
        selected_apps = []
        for i in range(self.apps_list.count()):
            it = self.apps_list.item(i)
            if it.checkState() == QtCore.Qt.CheckState.Checked:
                selected_apps.append(it.data(QtCore.Qt.ItemDataRole.UserRole))
        profile_name = ""
        if self.profile_combo is not None:
            profile_name = str(self.profile_combo.currentText() or "")
        return {
            "open_folder": self.cb_folder.isChecked(),
            "open_terminal": self.cb_terminal.isChecked(),
            "open_vscode": self.cb_vscode.isChecked(),
            "open_running_apps": self.cb_running_apps.isChecked(),
            "show_checklist": self.cb_checklist.isChecked(),
            "profile_name": profile_name,
            "running_apps": selected_apps,
        }


class ChecklistDialog(QtWidgets.QDialog):
    def __init__(self, parent: QtWidgets.QWidget, todos: List[str]) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Checklist"))
        self.setModal(True)
        self.setMinimumSize(440, 320)

        title = QtWidgets.QLabel(tr("Post-restore checklist"))
        title.setObjectName("TitleLabel")

        hint = QtWidgets.QLabel(tr("Checklist hint"))
        hint.setObjectName("HintLabel")

        self.listw = QtWidgets.QListWidget()
        self.listw.setSelectionMode(
            QtWidgets.QAbstractItemView.SelectionMode.NoSelection
        )
        for i, t in enumerate(todos):
            if t:  # Skip empty todos
                it = QtWidgets.QListWidgetItem(f"{i + 1}. {t}")
                it.setFlags(it.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(QtCore.Qt.CheckState.Unchecked)
                self.listw.addItem(it)

        self.listw.setWordWrap(True)

        btn_ok = QtWidgets.QPushButton(tr("Done"))
        btn_ok.setProperty("primary", True)
        btn_ok.clicked.connect(self.accept)

        btn_row = QtWidgets.QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)
        btn_row.addWidget(btn_ok)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addWidget(self.listw, 1)
        layout.addLayout(btn_row)
