"""The code of an Operation that is written as code: ``code/`` in the Operation's folder, which holds the Python package
``implementation.package`` over ``modkit.ops`` (Contract 5 of the studio's design).

Reading, listing and writing it runs nothing of it. Only ``run`` does, in a process of its own
(``modkit.studio.code_build``), confined where Windows can (``code_box``), and only the pipeline's build step calls
that. Because it is a program on the modder's computer, a build also needs the modder's word for the code as it is now: ``digest`` names its exact content, and
``approve`` keeps the ones the modder agreed to in the workspace folder, outside every Operation's own.

Every path is one inside ``code/``. A name that could lead anywhere else is refused, and so is a symbolic link or a
junction anywhere on the way.
"""
from __future__ import annotations

import ast
import hashlib
import json
import ntpath
import os
import subprocess
import sys
import tempfile
import threading
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from modkit.core import gamebuild, paths
from modkit.ops.models import result
from modkit.ops.operation.compile import DICTIONARIES, BuildResult, package_problem
from modkit.studio import code_box, code_check, confine, history, workspace
from modkit.ops import strings

CODE = "code"
CACHE = "__pycache__"
APPROVED = "code-approved.json"     # in the workspace folder; an Operation's own folder could arrive with one in it
APPROVED_MAX = 50                   # kept for each Operation, so that going back a version does not ask again
TEXT_MAX, FILES_MAX = 1_000_000, 50
BUILD_TIMEOUT_S = 1800

_approvals = threading.Lock()


class CodeError(ValueError):
    """The code folder, or a path in it, is not one the studio works with. ``status`` is the HTTP answer's."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


# --------------------------------------------------------------------------- the paths

def _is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def _parts(rel: str) -> list[str]:
    """The parts of ``rel``, a path as the API gives it (``code/<package>/op.py``), or ``CodeError``."""
    parts = rel.split("/")
    if len(parts) < 2 or parts[0] != CODE:
        raise CodeError(f"{rel!r}: only files under {CODE}/ can be read or written, with / between folders")
    for part in parts[1:]:
        # isreserved: the characters, device names and ends Windows gives a meaning of their own ("nul", "x."). It takes a
        # drive ("C:") for granted, and joined to a folder that would leave it.
        if not part or part.startswith(".") or ":" in part or "\\" in part or ntpath.isreserved(part) or part.lower() == CACHE \
                or not part.isprintable():
            raise CodeError(f"{rel!r}: {part!r} is not a name for a file or folder here")
    return parts


def _file(folder: Path, rel: str) -> Path:
    """The file ``rel`` names in the Operation's ``folder``; it may not exist yet."""
    path = folder
    for part in _parts(rel):
        path /= part
        if _is_link(path):
            raise CodeError(f"{rel!r} goes through a link, which could lead out of the Operation's folder")
    if path.is_dir():
        raise CodeError(f"{rel!r} is a folder")
    return path


def files(folder: Path) -> dict[str, Path]:
    """Every file under ``code/`` by its path from the Operation's folder, Python's own caches left out. ``CodeError``
    for a link, a file with another name elsewhere (a hard link: what it holds is not the Operation's to give), or a
    repository inside it, whose files the Operation's history would not hold."""
    out: dict[str, Path] = {}

    def walk(at: Path) -> None:
        if _is_link(at):
            raise CodeError(f"{at.relative_to(folder).as_posix()} is a link, which could lead out of the Operation's "
                            "folder: put the files themselves there")
        if not at.is_dir():
            if at.stat().st_nlink > 1:
                raise CodeError(f"{at.relative_to(folder).as_posix()} is a hard link: the same file has another name "
                                "outside the Operation's code. Put a copy there")
            out[at.relative_to(folder).as_posix()] = at
            return
        for child in sorted(at.iterdir()):
            if child.name.lower() == ".git":
                raise CodeError(f"{at.relative_to(folder).as_posix()} is a git repository of its own: the Operation's "
                                "history would not hold its files. Remove its .git")
            if child.name != CACHE:
                walk(child)
    if (folder / CODE).exists() or _is_link(folder / CODE):
        walk(folder / CODE)
    return out


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def snapshot(folder: Path) -> dict[str, bytes]:
    """The bytes of every file under ``code/``, each read once, by its path under ``code/``: what a build runs."""
    return {rel.removeprefix(f"{CODE}/"): path.read_bytes() for rel, path in files(folder).items()}


def digest(folder: Path) -> str:
    """One hash for the whole of ``code/``, names included (``code_box.seal``)."""
    return code_box.seal(snapshot(folder))


# --------------------------------------------------------------------------- reading, and writing what was applied

def read(folder: Path, rel: str) -> dict:
    """``{path, text, sha256}`` of one file."""
    path = _file(folder, rel)
    if not path.is_file():
        raise CodeError(f"there is no file {rel}", 404)
    data = path.read_bytes()
    if len(data) > TEXT_MAX:
        raise CodeError(f"{rel} is too large to read here")
    try:
        return {"path": rel, "text": data.decode("utf-8"), "sha256": _sha(data)}
    except UnicodeDecodeError:
        raise CodeError(f"{rel} is not a text file") from None


class FileChange(BaseModel):
    """One file of a proposal: its whole new text, or null to delete it. ``base`` is the sha256 of the file the sender
    read, null for a file that is not there yet."""
    model_config = ConfigDict(extra="forbid")
    path: str = Field(max_length=300)
    text: str | None = Field(max_length=TEXT_MAX)
    base: str | None = None


def prepare(folder: Path, changes: Sequence[FileChange]) -> list[dict]:
    """``changes`` as a proposal holds them, ``{path, before, text}`` with the text there now, or ``CodeError``."""
    out, seen = [], set()
    for change in changes:
        path = _file(folder, change.path)
        if change.path.lower() in seen:   # Windows has one file for both spellings
            raise CodeError(f"{change.path} is in the proposal twice")
        seen.add(change.path.lower())
        there = read(folder, change.path) if path.exists() else None
        if change.base != (there and there["sha256"]):
            raise CodeError(f"{change.path} is not as you read it: read it again and redo the change" if there
                            else f"there is no file {change.path} any more", 409)
        if there is None and change.text is None:
            raise CodeError(f"there is no file {change.path} to delete", 404)
        out.append({"path": change.path, "before": there and there["text"], "text": change.text})
    return out


def write(folder: Path, changes: Sequence[dict]) -> None:
    """Make the changes ``prepare`` gave, all or none. ``CodeError`` 409 when a file is no longer as it was then."""
    targets = []
    for change in changes:
        path = _file(folder, change["path"])
        if (read(folder, change["path"])["text"] if path.exists() else None) != change["before"]:
            raise CodeError(f"{change['path']} has changed since this proposal was made; ask for it again", 409)
        targets.append((path, change))
    done: list[tuple[Path, str | None]] = []

    def put(path: Path, text: str | None) -> None:
        if text is None:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    try:
        for path, change in targets:
            done.append((path, change["before"]))
            put(path, change["text"])
    except OSError as exc:
        for path, before in done:
            try:
                put(path, before)
            except OSError:
                pass    # the history still has it
        raise CodeError(f"{change['path']} could not be written ({exc.strerror}); no file was changed", 500) from exc


def summary(text: str, changes: Sequence[dict]) -> str:
    """A proposal's summary that says which code files it changes, whatever its author wrote."""
    def what(change: dict) -> str:
        return "adds" if change["before"] is None else "deletes" if change["text"] is None else "changes"
    named = "; ".join(f"{verb} {', '.join(rows)}" for verb in ("adds", "changes", "deletes")
                      if (rows := [c["path"] for c in changes if what(c) == verb]))
    return f"{text}\n\nCode that runs on your computer when you build: {named}."


def syntax(changes: Sequence[dict]) -> list[dict]:
    """A check, as the API gives them, of the Python files among ``changes``. They are parsed, not run."""
    out = []
    for change in changes:
        if change["text"] is not None and change["path"].endswith(".py"):
            try:
                ast.parse(change["text"])
            except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
                line = f":{exc.lineno}" if isinstance(exc, SyntaxError) and exc.lineno else ""
                message = exc.msg if isinstance(exc, SyntaxError) else str(exc) or type(exc).__name__
                out.append({"id": "code-syntax", "ok": False, "message": f"{change['path']}{line}: {message}",
                            "where": None})
    return out or [{"id": "code-syntax", "ok": True, "message": "the Python files parse", "where": None}]


def names(folder: Path, changes: Sequence[dict]) -> list[dict]:
    """A check of the names and calls in the Python files among ``changes``, read with the rest of ``code/`` as it would
    be with them applied (``code_check``). Nothing of the Operation's is run."""
    texts = {}
    for rel, path in files(folder).items():
        if rel.endswith(".py") and path.stat().st_size <= TEXT_MAX:
            texts[rel] = path.read_bytes().decode("utf-8", "replace")
    for change in changes:
        texts.pop(change["path"], None)
        if change["text"] is not None:
            texts[change["path"]] = change["text"]
    found = code_check.problems(texts, {c["path"] for c in changes})
    return [{"id": "code-names", "ok": False, "message": text, "where": None} for text in found] \
        or [{"id": "code-names", "ok": True, "message": "every name the code uses exists", "where": None}]


# --------------------------------------------------------------------------- whether it can be built, and may be

def problem(folder: Path, package: str) -> str | None:
    """Why the Operation's package cannot be built, or None. Nothing of it is run."""
    if bad := package_problem(package):
        return bad
    try:
        there = files(folder)
    except CodeError as exc:
        return str(exc)
    return None if f"{CODE}/{package}/__init__.py" in there else \
        f"there is no package {CODE}/{package} in the Operation's folder (it needs an __init__.py)"


def _approved() -> dict[str, list[str]]:
    try:
        data = json.loads((workspace.root() / APPROVED).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}       # unknown is not approved
    return data if isinstance(data, dict) else {}


def approved(op_id: str, mark: str) -> bool:
    """Whether the modder has agreed to run the code ``mark`` is the ``digest`` of."""
    return mark in _approved().get(op_id, [])


def approve(op_id: str, mark: str) -> None:
    with _approvals:
        data = _approved()
        data[op_id] = [*(m for m in data.get(op_id, []) if m != mark), mark][-APPROVED_MAX:]
        path = workspace.root() / APPROVED
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
        os.replace(tmp, path)


def state(op_id: str, folder: Path, implementation: Any) -> dict | None:
    """What the page needs to ask before a build: ``{package, problem, digest, approved, confined, files}``, null for an
    Operation the recipe makes. ``confined``: whether Windows keeps the program from the modder's files and the network."""
    if implementation.kind != "code":
        return None
    bad = problem(folder, implementation.package)
    try:
        there, mark = files(folder), digest(folder)
    except CodeError:
        there, mark = {}, None
    return {"package": implementation.package, "problem": bad, "digest": mark,
            "approved": mark is not None and approved(op_id, mark), "confined": confine.AVAILABLE, "files": list(there)}


def texts(folder: Path) -> dict[str, dict[str, dict[str, str]]]:
    """What the player reads, from the string tables in ``code/`` (the TOML files with a section for one of the game's
    dictionaries): dictionary, then token, then language. Texts written in Python are not among them, and a table that does
    not read is left out: the proposal's checks and the build say what is wrong with it."""
    out: dict[str, dict[str, dict[str, str]]] = {}
    for rel, path in files(folder).items():
        if not rel.endswith(".toml"):
            continue
        try:
            table = strings.load(path)
        except (OSError, ValueError):
            continue
        for name in DICTIONARIES:
            for token, said in table.get(name, {}).items():
                out.setdefault(name, {})[token] = said.model_dump(exclude_none=True)
    return out


def uncommitted(folder: Path, code: Mapping[str, bytes]) -> str | None:
    """Why the newest commit does not hold exactly ``code`` (a ``snapshot``) under ``code/``, or None."""
    held = history.blobs(folder, CODE)
    missing = sorted(f"{CODE}/{rel}" for rel in code if f"{CODE}/{rel}" not in held)
    if missing and all(rel in files(folder) for rel in missing):
        return f"git ignores {', '.join(missing)}, so the history would not hold what is built: see the .gitignore"
    if missing or set(held) != {f"{CODE}/{rel}" for rel in code} or any(
            held[f"{CODE}/{rel}"] != history.blob_id(data) for rel, data in code.items()):
        return f"{CODE}/ changed while the build started: build again"
    return None


# --------------------------------------------------------------------------- the build

def _plain(code: Mapping[str, bytes], job: dict, out_dir: Path, agreed: str) -> code_box.Outcome:
    """The build where Windows' confinement is not to be had: a process of its own, and no more than that. It has the
    environment that names the stock data, and none of the rest."""
    with tempfile.TemporaryDirectory(prefix="warno-studio-", ignore_cleanup_errors=True) as tmp:
        told, printed, there = Path(tmp) / "result.json", Path(tmp) / "log.txt", Path(tmp) / CODE
        there.mkdir()
        job = job | {"code": str(there), "out": str(out_dir), "result": str(told)}
        env = {k: v for k, v in os.environ.items() if k in (paths.ENV_EXTRACTED, paths.ENV_GAME_DIR, paths.ENV_DATA,
                                                            paths.ENV_BUILD, "PATH", "HOME", "LANG", "TMPDIR")}
        # -I: nothing is imported from the working folder or PYTHONPATH
        command = [sys.executable, "-I", "-B", "-X", "utf8", "-m", "modkit.studio.code_build", json.dumps(job)]
        in_time = True
        code_box.lay(code, there, agreed)
        with printed.open("wb") as log:     # a file: a program the package leaves running would hold a pipe open
            try:
                subprocess.run(command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, env=env,
                               timeout=BUILD_TIMEOUT_S, check=False)
            except subprocess.TimeoutExpired:
                in_time = False
        return code_box.Outcome(in_time, code_box.read(printed).splitlines(), code_box.result(told))


def run(code: Mapping[str, bytes], agreed: str, doc: Any, out_dir: Path) -> BuildResult:
    """Build the Operation's package from ``code`` (a ``snapshot``, whose ``code_box.seal`` the modder ``agreed`` to)
    into ``out_dir`` in a process of its own, confined where that is possible (``code_box``). This runs the package, and
    nothing but those bytes of it. The log is what ``modkit.ops.build`` prints, then for a failure the ``FAILED:`` line
    with the file and line of the package it came through; ``rows`` are the build's results as data, which the confined
    process tells as ``code_box.result`` checks them."""
    made, identity = doc.implementation, doc.identity

    def failed(message: str) -> BuildResult:
        return BuildResult(False, str(out_dir), [f"FAILED: {message}"], rows=[result(None, False, message)])
    if bad := package_problem(made.package) or (
            None if f"{made.package}/__init__.py" in code else f"there is no package {CODE}/{made.package} to build"):
        return failed(bad)
    job = {"package": made.package, "content": made.content, "mod_name": identity.mod_folder, "scenario": identity.scenario}
    try:
        done = code_box.build(code, job, out_dir, BUILD_TIMEOUT_S, agreed) if confine.AVAILABLE else \
            _plain(code, job, out_dir, agreed)
    except code_box.NotAgreed as exc:
        return failed(f"{exc}, so none of it was run: build again")
    except OSError as exc:
        return failed(f"the build could not be confined, so the Operation's code was not run: {exc}")
    if (told := done.result) is None:
        ended = f"the build was stopped after {BUILD_TIMEOUT_S // 60} minutes" if not done.in_time else \
            "the package ended the build's process before the build was done"
        return BuildResult(False, str(out_dir), [*done.lines, f"FAILED: {ended}"], rows=[result(None, False, ended)])
    return BuildResult(told["ok"], str(out_dir), [*done.lines, *told["log"]],
                       gamebuild.installed_build() if told["ok"] else None, told["rows"])
