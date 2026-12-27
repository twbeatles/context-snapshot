from __future__ import annotations

import ast
from pathlib import Path

from ctxsnap.i18n import TRANSLATIONS

ROOT = Path(__file__).resolve().parents[1]


def _literal_tr_keys() -> set[str]:
    keys: set[str] = set()
    files = [ROOT / "ctxsnap_win.py", *(ROOT / "ctxsnap").rglob("*.py")]
    for path in files:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "tr"
                and node.args
                and isinstance(node.args[0], ast.Constant)
            ):
                keys.add(str(node.args[0].value))
    return keys


def test_english_and_korean_define_the_same_keys() -> None:
    assert set(TRANSLATIONS["en"]) == set(TRANSLATIONS["ko"])


def test_every_literal_translation_key_is_defined() -> None:
    assert _literal_tr_keys() - set(TRANSLATIONS["en"]) == set()
