from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from ctxsnap.restore import open_vscode_at


def test_open_vscode_at_never_uses_shell(
    tmp_path: Path, monkeypatch
) -> None:
    captured: dict = {}

    class FakePopen:
        def __init__(self, args, **kwargs):
            captured["args"] = args
            captured["kwargs"] = kwargs

    monkeypatch.setattr(subprocess, "Popen", FakePopen)
    monkeypatch.setattr(shutil, "which", lambda name: "C:/VSC/code.cmd")
    target = tmp_path / "weird & name"
    target.mkdir()
    ok, _ = open_vscode_at(target)
    assert ok is True
    assert captured["kwargs"].get("shell") is False


def test_open_vscode_at_plain_exe_without_shell(
    tmp_path: Path, monkeypatch
) -> None:
    captured: dict = {}

    class FakePopen:
        def __init__(self, args, **kwargs):
            captured["args"] = args
            captured["kwargs"] = kwargs

    monkeypatch.setattr(subprocess, "Popen", FakePopen)
    monkeypatch.setattr(shutil, "which", lambda name: "C:/VSC/Code.exe")
    target = tmp_path
    ok, _ = open_vscode_at(target)
    assert ok is True
    assert captured["args"] == ["C:/VSC/Code.exe", str(target)]
    assert captured["kwargs"].get("shell") is False
