from __future__ import annotations

import sys

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from ctxsnap import i18n
from ctxsnap.app_storage import (
    app_dir,
    ensure_storage,
    load_json,
    migrate_settings,
    save_json,
)
from ctxsnap.core.logging import get_logger, setup_logging
from ctxsnap.i18n import set_language, tr
from ctxsnap.restore import open_folder
from ctxsnap.ui.dialogs.onboarding import OnboardingDialog
from ctxsnap.ui.hotkey import HotkeyFilter, register_hotkey, unregister_hotkey
from ctxsnap.ui.main_window import MainWindow
from ctxsnap.ui.styles import build_app_qss, set_pretty_style
from ctxsnap.utils import log_exc, resource_path

# -------- Logging --------
LOGGER = get_logger()


def build_tray(
    app: QtWidgets.QApplication, win: MainWindow
) -> QtWidgets.QSystemTrayIcon:
    tray = QtWidgets.QSystemTrayIcon(win)
    icon = app.windowIcon()
    tray.setIcon(icon)
    tray.setToolTip("CtxSnap")

    menu = QtWidgets.QMenu()

    act_quick = menu.addAction(f"{tr('Quick Snapshot')} ({win.hotkey_label()})")
    act_restore_last = menu.addAction(tr("Restore Last"))
    menu.addSeparator()
    act_settings = menu.addAction(tr("Settings"))
    act_onboarding = menu.addAction(tr("Onboarding"))
    act_open_folder = menu.addAction(tr("Open App Folder"))
    menu.addSeparator()
    act_show = menu.addAction(tr("Show/Hide"))
    act_quit = menu.addAction(tr("Quit"))

    act_quick.triggered.connect(win.quick_snapshot)
    act_restore_last.triggered.connect(win.restore_last)
    act_settings.triggered.connect(win.open_settings)
    act_onboarding.triggered.connect(win.show_onboarding)
    act_open_folder.triggered.connect(lambda: open_folder(app_dir()))

    def toggle_show():
        if win.isVisible():
            win.hide()
        else:
            win.show()
            win.raise_()
            win.activateWindow()

    act_show.triggered.connect(toggle_show)
    act_quit.triggered.connect(win.request_quit)

    tray.setContextMenu(menu)
    # keep references for live updates
    tray.act_quick = act_quick  # type: ignore[attr-defined]
    tray.activated.connect(
        lambda reason: (
            toggle_show()
            if reason == QtWidgets.QSystemTrayIcon.ActivationReason.Trigger
            else None
        )
    )
    tray.show()
    return tray


def install_qt_translator(app: QtWidgets.QApplication) -> None:
    """Translate Qt's own buttons (Yes/No, file dialogs) to match the app."""
    if i18n.CURRENT_LANG == "en":
        return
    translator = QtCore.QTranslator(app)
    path = QtCore.QLibraryInfo.path(QtCore.QLibraryInfo.LibraryPath.TranslationsPath)
    if translator.load(f"qtbase_{i18n.CURRENT_LANG}", path):
        app.installTranslator(translator)


SINGLE_INSTANCE_NAME = "CtxSnap-single-instance"


def _primary_instance_server(name: str = SINGLE_INSTANCE_NAME) -> QLocalServer | None:
    """Return a listening server when this is the first instance.

    A second launch finds the live server, so it can exit and let the
    running instance come forward instead of overwriting shared files.
    """
    probe = QLocalSocket()
    probe.connectToServer(name)
    if probe.waitForConnected(500):
        probe.disconnectFromServer()
        return None
    QLocalServer.removeServer(name)
    server = QLocalServer()
    if not server.listen(name):
        return None
    return server


def main() -> None:
    app = QtWidgets.QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    single_server = _primary_instance_server()
    if single_server is None:
        QtWidgets.QMessageBox.information(
            None, "CtxSnap", tr("Another instance is already running.")
        )
        return
    set_pretty_style(app)
    app.setStyleSheet(build_app_qss())

    # Logging
    log_file = setup_logging()
    LOGGER.info("Starting CtxSnap (log: %s)", log_file)

    # App icon (.ico) if present
    icon_path = resource_path("assets/icon.ico")
    if icon_path.exists():
        app.setWindowIcon(QtGui.QIcon(str(icon_path)))
    else:
        app.setWindowIcon(
            app.style().standardIcon(QtWidgets.QStyle.StandardPixmap.SP_ComputerIcon)
        )

    _, _, settings_path = ensure_storage()
    settings = migrate_settings(load_json(settings_path))
    if not save_json(settings_path, settings):
        LOGGER.warning("Failed to save migrated settings at startup.")

    set_language(settings.get("language"))
    install_qt_translator(app)
    win = MainWindow()
    win.show()

    def _raise_window() -> None:
        pending = single_server.nextPendingConnection()
        if pending is not None:
            pending.deleteLater()
        win.show()
        win.raise_()
        win.activateWindow()

    single_server.newConnection.connect(_raise_window)

    # First-run onboarding (in-app guide)
    if not bool(win.settings.get("onboarding_shown", False)):
        dlg = OnboardingDialog(win)
        dlg.exec()
        win.settings["onboarding_shown"] = True
        if not save_json(win.settings_path, win.settings):
            LOGGER.warning("Failed to save onboarding flag.")

        # Keep menu/hotkey label consistent after onboarding
        win._build_menus()
        win.sync_hotkey_labels()

    tray = build_tray(app, win)

    # Global hotkey (re-applied when settings change)
    hotkey_id = 0xC7A5
    hotkey_filter = HotkeyFilter(hotkey_id)

    app_instance = QtCore.QCoreApplication.instance()
    if app_instance is None:
        LOGGER.warning(
            "QCoreApplication instance is unavailable for native event filter."
        )
    else:
        app_instance.installNativeEventFilter(hotkey_filter)
    hotkey_filter.hotkeyPressed.connect(win.quick_snapshot)

    def apply_hotkey_from_settings():
        unregister_hotkey(hotkey_id)
        hk = migrate_settings(win.settings).get("hotkey", {})
        if not hk.get("enabled", True):
            win.statusBar().showMessage(tr("Hotkey disabled"), 2500)
            return
        ok = register_hotkey(
            hotkey_id,
            bool(hk.get("ctrl", True)),
            bool(hk.get("alt", True)),
            bool(hk.get("shift", False)),
            str(hk.get("vk", "S")),
        )
        if ok:
            mods = "+".join(
                [
                    m
                    for m, on in [
                        ("Ctrl", hk.get("ctrl", True)),
                        ("Alt", hk.get("alt", True)),
                        ("Shift", hk.get("shift", False)),
                    ]
                    if on
                ]
            )
            win.statusBar().showMessage(
                f"{tr('Hotkey enabled')}: {mods}+{hk.get('vk', 'S')}", 3500
            )
        else:
            win.statusBar().showMessage(tr("Hotkey failed"), 6000)

            # Conflict handling: offer alternatives
            try:
                dlg = QtWidgets.QMessageBox(win)
                dlg.setWindowTitle(tr("Hotkey conflict"))
                dlg.setText(tr("Hotkey conflict msg"))
                dlg.setInformativeText(tr("Hotkey conflict info"))
                btn_try = dlg.addButton(
                    tr("Try alternatives"),
                    QtWidgets.QMessageBox.ButtonRole.AcceptRole,
                )
                btn_disable = dlg.addButton(
                    tr("Disable hotkey"),
                    QtWidgets.QMessageBox.ButtonRole.DestructiveRole,
                )
                dlg.addButton(
                    tr("Keep as is"),
                    QtWidgets.QMessageBox.ButtonRole.RejectRole,
                )
                dlg.exec()
                if dlg.clickedButton() == btn_try:
                    candidates = [
                        {"ctrl": True, "alt": True, "shift": False, "vk": "S"},
                        {"ctrl": True, "alt": True, "shift": False, "vk": "D"},
                        {"ctrl": True, "alt": True, "shift": False, "vk": "Q"},
                        {"ctrl": True, "alt": False, "shift": True, "vk": "S"},
                    ]
                    for cand in candidates:
                        unregister_hotkey(hotkey_id)
                        if register_hotkey(
                            hotkey_id,
                            cand["ctrl"],
                            cand["alt"],
                            cand["shift"],
                            cand["vk"],
                        ):
                            win.settings.setdefault("hotkey", {})
                            win.settings["hotkey"].update({"enabled": True, **cand})
                            if not save_json(win.settings_path, win.settings):
                                LOGGER.warning(
                                    "Failed to persist updated hotkey candidate."
                                )
                            win.statusBar().showMessage(
                                f"{tr('Hotkey updated to')} {win.hotkey_label()}", 4500
                            )
                            break
                elif dlg.clickedButton() == btn_disable:
                    win.settings.setdefault("hotkey", {})
                    win.settings["hotkey"].update({"enabled": False})
                    if not save_json(win.settings_path, win.settings):
                        LOGGER.warning("Failed to persist hotkey disable option.")
                    unregister_hotkey(hotkey_id)
                    win.statusBar().showMessage(tr("Hotkey disabled"), 3500)
            except Exception as e:
                log_exc("hotkey conflict dialog", e)

        # Update UI labels that depend on hotkey
        win._build_menus()
        win.sync_hotkey_labels()
        if hasattr(tray, "act_quick"):
            tray.act_quick.setText(f"{tr('Quick Snapshot')} ({win.hotkey_label()})")  # type: ignore[attr-defined]

    win.on_settings_applied = apply_hotkey_from_settings
    apply_hotkey_from_settings()

    def cleanup():
        tray.hide()
        unregister_hotkey(hotkey_id)

    app.aboutToQuit.connect(cleanup)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
