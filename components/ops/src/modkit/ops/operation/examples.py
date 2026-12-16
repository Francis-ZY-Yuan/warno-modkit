"""The worked examples, as Operation folders: ``examples/<id>/`` of the ops component holds ``operation.json`` and the
package its ``implementation`` names, in ``code/``, the shape the Studio makes. The Studio lists them and opens a copy
of one in its workspace (``files``); the example itself is never written to.

The folder is found through the installed component (``modkit.core.components.installed_components``), so a plain
install from the plugin's folder lists them as a clone does.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from modkit.core.components import installed_components
from modkit.ops.operation import doc as opdoc

DOC = "operation.json"
CODE = "code"
SKIP = {"__pycache__"}                  # what a build or a test run leaves in code/: never copied
SUMMARY_MAX = 200
_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_MARK = re.compile(r"\{[a-z]+:([^{}]*)\}")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")


class ExampleError(LookupError):
    """No such example, or one that cannot be copied."""


def folder() -> Path | None:
    """The examples' folder of the installed ops component; None when it is not installed from a folder."""
    found = installed_components().get("ops")
    return found / "examples" if found is not None else None


def _doc(path: Path) -> opdoc.OpDoc | None:
    try:
        return opdoc.load(path)
    except (OSError, ValueError):
        return None


def listed() -> list[dict]:
    """Each example with a document: its id (the folder's name), name, map, package and the first sentence of its
    intent, by id."""
    base = folder()
    out = []
    for path in sorted(base.iterdir()) if base is not None and base.is_dir() else []:
        if _ID.fullmatch(path.name) and (doc := _doc(path / DOC)) is not None:
            out.append({"id": path.name, "name": doc.identity.name, "map": doc.map.stock,
                        "package": doc.implementation.package, "summary": summary(doc.brief.intent)})
    return out


def summary(intent: str, most: int = SUMMARY_MAX) -> str:
    """The first sentences of ``intent`` that fit in ``most`` characters (the first one in any case), as plain text: a
    side's mark (``{sov:you}``) is its words, and bold is dropped."""
    plain = " ".join(_MARK.sub(r"\1", intent).replace("**", "").split())
    out = ""
    for sentence in _SENTENCE.split(plain):
        if out and len(out) + 1 + len(sentence) > most:
            break
        out = f"{out} {sentence}".strip()
    return out


def _code(root: Path) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    for top, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in SKIP and not Path(top, d).is_symlink())
        for name in sorted(names):
            path = Path(top, name)
            if path.is_symlink() or not path.is_file() or name.endswith((".pyc", ".pyo")):
                continue
            out[path.relative_to(root.parent).as_posix()] = path.read_bytes()
    return out


def files(example_id: str) -> tuple[opdoc.OpDoc, dict[str, bytes]]:
    """The example's document and the files a copy of it holds: ``operation.json`` and ``code/`` (its paths relative
    to the Operation's folder, ``/``-separated), without what a run leaves there. Raises ExampleError."""
    base = folder()
    if not _ID.fullmatch(example_id) or base is None or not (base / example_id / DOC).is_file():
        raise ExampleError(f"there is no example {example_id!r}")
    path = base / example_id
    doc = _doc(path / DOC)
    if doc is None:
        raise ExampleError(f"the example {example_id!r} has no document that loads")
    out = {DOC: (path / DOC).read_bytes()}
    if (path / CODE).is_dir():
        out |= _code(path / CODE)
    return doc, out
