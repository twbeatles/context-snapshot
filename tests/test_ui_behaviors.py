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
    # Search refresh is debounced; flush the pending timer for a sync assert.
    window._search_debounce.stop()
    window._reset_pagination_and_refresh()
    assert window.list_stack.currentWidget() is window.empty_state
    assert not window.btn_restore.isEnabled()
    assert not window.act_delete.isEnabled()
    window._run_empty_action()
    assert window.btn_restore.isEnabled()


def test_search_refresh_is_debounced(window: MainWindow) -> None:
    window.search.setText("no-such-snapshot")
    # Not applied yet: the debounce timer is pending instead of a sync rescan.
    assert window._search_debounce.isActive()
    assert window.list_stack.currentWidget() is not window.empty_state
    window._search_debounce.timeout.emit()
    assert window.list_stack.currentWidget() is window.empty_state


def test_restore_by_id_with_missing_root_warns_instead_of_crashing(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    snap = {
        "id": "noroot1",
        "title": "broken",
        "created_at": "2026-01-01T00:00:00",
        "todos": ["a", "b", "c"],
        "tags": [],
    }
    save_snapshot_file(window.snaps_dir / "noroot1.json", snap)
    window.index["snapshots"].append(dict(snap))
    save_json(window.index_path, window.index)
    window.settings["restore_preview_default"] = False
    warned: list = []
    monkeypatch.setattr(
        QtWidgets.QMessageBox, "warning", lambda *a, **k: warned.append(a)
    )
    window._restore_by_id("noroot1")  # must not raise KeyError
    assert warned


def test_delete_keeps_file_and_index_when_index_save_fails(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    import ctxsnap.ui.main_window_sections.snapshot_crud as crudmod

    window._reset_pagination_and_refresh()
    window.select_snapshot("old")
    monkeypatch.setattr(
        QtWidgets.QMessageBox,
        "question",
        lambda *a, **k: QtWidgets.QMessageBox.StandardButton.Yes,
    )
    monkeypatch.setattr(crudmod, "save_json", lambda path, data: False)
    warned: list = []
    monkeypatch.setattr(
        QtWidgets.QMessageBox, "warning", lambda *a, **k: warned.append(a)
    )
    window.delete_selected()
    assert (window.snaps_dir / "old.json").exists()
    assert any(it.get("id") == "old" for it in window.index["snapshots"])
    assert warned


def test_duplicate_auto_snapshot_matches_unnormalized_root(
    window: MainWindow, tmp_path: Path
) -> None:
    root = tmp_path.resolve()
    window.index["snapshots"].append(
        {
            "id": "a1",
            "root": str(root).replace("\\", "/"),
            "source": "auto_timer",
            "auto_fingerprint": "fp1",
        }
    )
    assert window._is_duplicate_auto_snapshot(root, "fp1") is True
    assert window._is_duplicate_auto_snapshot(root, "other") is False


def test_recent_files_ready_skips_deleted_snapshot(window: MainWindow) -> None:
    sid = "gone"
    path = window.snaps_dir / f"{sid}.json"
    raw = '{"id": "gone", "created_at": "2026-01-01T00:00:00"}'
    path.write_text(raw, encoding="utf-8")
    # "gone" is not in the index: it was deleted while the scan was running.
    window._on_recent_files_ready(sid, ["C:/x.py"])
    assert path.read_text(encoding="utf-8") == raw
    assert all(it.get("id") != sid for it in window.index["snapshots"])


def test_preview_with_every_app_unchecked_selects_none() -> None:
    _app()
    parent = QtWidgets.QWidget()
    snap = {"title": "t", "running_apps": [{"name": "a", "exe": "a.exe"}]}
    dlg = RestorePreviewDialog(parent, snap, True, True, True, True)
    assert dlg.choices()["running_apps"] == snap["running_apps"]
    dlg.apps_list.item(0).setCheckState(QtCore.Qt.CheckState.Unchecked)
    assert dlg.choices()["running_apps"] == []
