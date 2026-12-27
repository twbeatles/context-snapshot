from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6 import QtCore, QtWidgets

from ctxsnap.app_storage import ensure_storage, load_json, save_json, save_snapshot_file
from ctxsnap.ui.dialogs.restore import RestorePreviewDialog
from ctxsnap.ui.main_window import MainWindow

_APP: QtWidgets.QApplication | None = None


def _app() -> QtWidgets.QApplication:
    global _APP
    app = QtWidgets.QApplication.instance()
    _APP = app if isinstance(app, QtWidgets.QApplication) else None
    if _APP is None:
        _APP = QtWidgets.QApplication([])
    return _APP


@pytest.fixture
def window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MainWindow:
    monkeypatch.setenv("APPDATA", str(tmp_path))
    _app()
    snaps_dir, index_path, _ = ensure_storage()
    index = load_json(index_path)
    for sid, created in (
        ("old", "2026-01-01T00:00:00"),
        ("new", "2026-02-01T00:00:00"),
    ):
        snap = {
            "id": sid,
            "title": f"{sid} <b>title</b>",
            "created_at": created,
            "root": str(tmp_path),
            "todos": ["a", "b", "c"],
            "tags": [],
        }
        save_snapshot_file(snaps_dir / f"{sid}.json", snap)
        index["snapshots"].append(dict(snap))
    save_json(index_path, index)
    return MainWindow()


def test_list_keeps_markup_in_titles_literal(window: MainWindow) -> None:
    index = window.list_model.index(0, 0)
    assert window.list_model.data(index) == "new <b>title</b>"
    assert window.detail_title.text() == "new <b>title</b>"


def test_selection_survives_a_refresh(window: MainWindow) -> None:
    window.select_snapshot("old")
    window.toggle_pin()
    assert window.selected_id() == "old"
    assert window.act_pin.isEnabled()


def test_actions_disable_and_detail_clears_without_results(window: MainWindow) -> None:
    window.search.setText("no-such-snapshot")
    assert window.list_stack.currentWidget() is window.empty_state
    assert not window.btn_restore.isEnabled()
    assert not window.act_delete.isEnabled()
    window._run_empty_action()
    assert window.btn_restore.isEnabled()


def test_preview_with_every_app_unchecked_selects_none() -> None:
    _app()
    parent = QtWidgets.QWidget()
    snap = {"title": "t", "running_apps": [{"name": "a", "exe": "a.exe"}]}
    dlg = RestorePreviewDialog(parent, snap, True, True, True, True)
    assert dlg.choices()["running_apps"] == snap["running_apps"]
    dlg.apps_list.item(0).setCheckState(QtCore.Qt.CheckState.Unchecked)
    assert dlg.choices()["running_apps"] == []
