"""The build's rules for an Operation's texts, asked before a build: a character the game's font may lack, a token the
game cannot name, a translation that lost a placeholder.

The rules are ``modkit.ops.strings``', the functions gate 1 runs (``modkit.ops.gates.check_strings``), over the same stock
dictionaries. Gate 1 also holds the titles to a length and the table to its dictionaries, which the Operation's profile
names: that waits for the build.
"""
from __future__ import annotations

import functools
import tempfile
from collections.abc import Sequence
from pathlib import Path

from modkit.core import paths
from modkit.core.glossary import stock_dictionaries
from modkit.core.models import LANGS, StringTable
from modkit.ops import strings
from modkit.ops.operation.setup import setup_problem


@functools.cache
def _chars(_root: str, lang: str) -> frozenset[str]:
    return frozenset(strings.stock_chars(stock_dictionaries(lang)))


def faults(table: StringTable) -> list[str]:
    """What gate 1 would say of the texts in ``table``, a line each. Without an extraction the characters are not looked
    at; the checks say elsewhere that it is missing."""
    chars = {}
    if not setup_problem():
        root = str(paths.extracted_root())
        chars = {lang: set(found) for lang in LANGS if (found := _chars(root, lang))}
    out: list[str] = []
    for rule, *more in ((strings.check_parity,), (strings.check_glyphs, chars)):
        try:
            rule(table, *more)
        except strings.StringError as exc:
            out += str(exc).splitlines()
    return out


def in_files(changes: Sequence[dict], dictionaries: Sequence[str]) -> list[dict]:
    """A check, as the API gives them, of the string tables among a proposal's files: each TOML file with a section for
    one of the game's ``dictionaries``. They are read as data. Texts written in Python have only the build's check."""
    out, read = [], 0
    for change in changes:
        if change["text"] is None or not change["path"].endswith(".toml"):
            continue
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "table.toml"
            path.write_text(change["text"], encoding="utf-8", newline="\n")
            try:
                table = strings.load(path)
            except strings.StringError as exc:
                if not any(f"[{name}" in change["text"] for name in dictionaries):
                    continue        # some other table of the Operation's own
                found = [line.replace(f"{path}: ", "") for line in str(exc).splitlines()]
            else:
                if not set(table) & set(dictionaries):
                    continue
                found = faults(table)
        read += 1
        out += [{"id": "code-texts", "ok": False, "message": f"{change['path']}: {line}", "where": None} for line in found]
    if not read:
        return []
    return out or [{"id": "code-texts", "ok": True, "message": "the texts use the game's characters, and every token is a "
                    "name it can have", "where": None}]
