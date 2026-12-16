"""Where an Operation's own code is built on Windows: confined (``confine``), with copies of what a build reads.

The program may open nothing of the modder's: not the extraction, the game, the Python the studio runs on, or the
checkout. Their permissions are theirs and stay as they are. A build gets copies in a folder of the studio's, ``home``,
one for each user of the computer:

* ``kit``, which it may only read: Python, ``modkit.core`` and ``modkit.ops`` with what they import, the extraction, and
  the few files of the game and of the derived data that the gates read. It is kept, and brought up to date before each
  build.
* a work folder for this one build, which it may write: the Operation's code, and the output. It is removed afterwards.

What comes out is the mod folder, the dumps, the plain files beside them, and the log. They are taken by the studio, not
put there by the program, and no link is followed.
"""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import re
import shutil
import stat
import sys
import tempfile
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any, NamedTuple

import modkit.core
import modkit.ops
from modkit.core import ndfrules, paths
from modkit.core.packaging import clean_out
from modkit.ops.gates import UNIT_ARCHIVE
from modkit.studio import code_build, confine

BOX = "modkit-studio"
PATH_MAX = 259                                          # longer, and Windows opens it for some programs only
BESIDE = {".tsv", ".txt", ".md", ".json", ".png"}       # what may come out beside the mod: nothing that runs
# What a mod folder holds: the game's data and its settings, and pictures. Nothing that runs, so nothing that runs is
# installed or shared.
MOD_FILES = {".ndf", ".ini", ".dat", ".tgv", ".csv", ".png", ".jpg", ".jpeg", ".gif"}
# Twin Strike's build, the largest measured (2026-12-14): 15 files, 4.6 MB in all, its largest file 2.2 MB; Open Door's
# mod 5 files, 1.4 MB. The limits leave room for far larger maps' data.
FILE_MAX, OUT_MAX, FILES_MAX = 64 << 20, 256 << 20, 1000
TOLD_MAX = 8_000_000                                    # characters of log or result that are read
ROWS_MAX = 10_000                                       # results a build tells, at most
# A result row's keys and the kinds of value each may hold (``modkit.ops.build``'s rows, ``code_build``'s place).
_ROW = {"id": (str, type(None)), "ok": (bool, type(None)), "message": (str,), "file": (str,), "line": (int,)}
_LEFT_OUT = {"test", "tests", "idlelib", "tkinter", "turtledemo", "ensurepip", "site-packages"}


class Outcome(NamedTuple):
    in_time: bool
    lines: list[str]         # what the program printed
    result: dict | None      # what ``code_build`` wrote; None: it did not get that far


def home() -> Path:
    """In the user's local application data: a short path, because the names under the extraction are long, and the same one
    wherever the build folder is."""
    if not (local := os.environ.get("LOCALAPPDATA")):
        raise OSError("the environment does not say where this user's application data is")
    return Path(local) / BOX


# --------------------------------------------------------------------------- the kit

def _under(root: Path, left_out: Iterator[str] | set[str] = frozenset()) -> Iterator[tuple[str, Path]]:
    for folder, names, files in os.walk(root):
        names[:] = [n for n in names if n not in left_out]
        for name in files:
            path = Path(folder) / name
            yield path.relative_to(root).as_posix(), path


def _libraries() -> set[str]:
    """The distributions ``modkit.core`` and ``modkit.ops`` need, themselves left out."""
    found, wanted = set(), ["modkit-core", "modkit-ops", "pydantic"]
    while wanted:
        name = wanted.pop()
        if name in found:
            continue
        found.add(name)
        try:
            needs = importlib.metadata.requires(name) or []
        except importlib.metadata.PackageNotFoundError:
            continue
        wanted += [re.match(r"[\w.-]+", need)[0].lower().replace("_", "-") for need in needs if "extra ==" not in need]
    return {name for name in found if not name.startswith("modkit")}


def _wanted() -> dict[str, Path]:
    """Every file of the kit, by its path in it, and where it comes from."""
    out: dict[str, Path] = {}
    python = Path(sys.base_prefix)
    out |= {f"python/{p.name}": p for p in python.iterdir() if p.suffix == ".dll" or p.name == "python.exe"}
    for part in ("DLLs", "Lib"):
        out |= {f"python/{part}/{rel}": p for rel, p in _under(python / part, _LEFT_OUT)}
    for name in _libraries():
        try:
            dist = importlib.metadata.distribution(name)
        except importlib.metadata.PackageNotFoundError:
            continue
        out |= {f"site/{f.as_posix()}": Path(dist.locate_file(f)) for f in dist.files or () if ".." not in f.parts}
    for package in (modkit.core, modkit.ops):
        for folder in package.__path__:
            out |= {f"site/{package.__name__.replace('.', '/')}/{rel}": p for rel, p in _under(Path(folder))}
    for name in ("__init__.py", Path(code_build.__file__).name):
        out[f"site/modkit/studio/{name}"] = Path(code_build.__file__).with_name(name)
    # A folder that is not configured is not there for the build either: its own gates say so.
    try:
        out |= {f"extracted/{rel}": p for rel, p in _under(paths.extracted_root())}
        out[f"data/{ndfrules.TABLE_NAME}"] = paths.data_dir() / ndfrules.TABLE_NAME
    except paths.NotConfigured:
        pass
    try:
        out[f"game/{UNIT_ARCHIVE}"] = paths.game_dir() / UNIT_ARCHIVE
        if packs := paths.stock_scenarios_dir():
            out |= {f"game/{p.relative_to(paths.game_dir()).as_posix()}": p for p in packs.glob("*_Definition.dat")}
    except paths.NotConfigured:
        pass
    return {rel: p for rel, p in out.items() if p.is_file()}


def _refresh(kit: Path) -> None:
    """Make ``kit`` hold the files it should, copying only what is new or changed."""
    if not kit.is_dir():
        kit.mkdir(parents=True)
        try:
            confine.grant(kit)      # before anything is in it: what is made there has the same permissions
        except BaseException:
            kit.rmdir()
            raise
    wanted = _wanted()
    if (longest := max((len(str(kit / rel)) for rel in wanted), default=0)) > PATH_MAX:
        raise OSError(f"a file's path in {kit} would have {longest} characters, and Windows allows {PATH_MAX}")
    part = kit / "part"
    build = paths.game_build()
    for rel, source in wanted.items():
        target, now = kit / rel, source.stat()
        try:
            had = target.stat()
        except FileNotFoundError:
            target.parent.mkdir(parents=True, exist_ok=True)
        else:
            if (had.st_size, int(had.st_mtime)) == (now.st_size, int(now.st_mtime)):
                continue
        shutil.copy2(source, part)
        os.replace(part, target)
    # With this file beside it Python looks nowhere else, whatever the environment or the registry say.
    pth = f"python/python{sys.version_info[0]}{sys.version_info[1]}._pth"
    (kit / pth).parent.mkdir(parents=True, exist_ok=True)
    (kit / pth).write_text("Lib\nDLLs\n../site\n", encoding="utf-8")
    if build:
        (kit / "game" / "Data" / "PC" / build).mkdir(parents=True, exist_ok=True)      # its name is the game's version
    for rel, path in list(_under(kit)):
        if rel not in wanted and rel != pth:
            path.unlink()
    for folder in (kit / "game" / "Data" / "PC").glob("*"):
        if folder.name != build and not any(p.is_file() for p in folder.rglob("*")):
            shutil.rmtree(folder)


# --------------------------------------------------------------------------- what comes out

def _plain_files(root: Path) -> Iterator[tuple[str, Path]]:
    """Every file under ``root``; ``ValueError`` for a link of any kind, which could lead to a file that the program itself
    could not read."""
    with os.scandir(root) as rows:
        for row in sorted(rows, key=lambda r: r.name):
            about = row.stat(follow_symlinks=False)
            if about.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT or row.is_symlink():
                raise ValueError(f"the build left a link, {row.name}, which is not taken")
            if row.is_dir(follow_symlinks=False):
                yield from ((f"{row.name}/{rel}", path) for rel, path in _plain_files(Path(row.path)))
            else:
                yield row.name, Path(row.path)


def _take(made: Path, out_dir: Path, mod_folder: str) -> None:
    """Put what the build made in ``made`` into ``out_dir``, in the place of an earlier build's: the mod folder, with only
    the kinds of file a mod holds, the dumps and the plain files beside them, within ``FILE_MAX``, ``OUT_MAX`` and
    ``FILES_MAX``. ``ValueError``, and nothing taken, for anything else in the mod folder or past a limit."""
    if made.stat(follow_symlinks=False).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("the build's output folder is a link, which is not taken")
    found, total = {}, 0
    for rel, path in _plain_files(made):
        suffix = Path(rel).suffix.lower()
        if rel.startswith(f"{mod_folder}/"):
            if suffix not in MOD_FILES:
                raise ValueError(f"the build left {rel} in the mod, and a mod holds no {suffix or 'file without a type'}")
        elif not ((rel.startswith("dumps/") or "/" not in rel) and suffix in BESIDE):
            continue
        size = path.stat().st_size
        if size > FILE_MAX:
            raise ValueError(f"the build left {rel}, of {size >> 20} MB; a file of more than {FILE_MAX >> 20} MB is not taken")
        if (total := total + size) > OUT_MAX or len(found) >= FILES_MAX:
            raise ValueError(f"the build left more than {OUT_MAX >> 20} MB or {FILES_MAX} files, which are not taken")
        found[rel] = path
    if not any(rel.startswith(f"{mod_folder}/") for rel in found):
        raise ValueError(f"the build says it is done, and there is no mod folder {mod_folder}")
    clean_out(str(out_dir), (mod_folder, "dumps"))
    for rel, path in found.items():
        target = out_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        with path.open("rb") as source, target.open("wb") as copy:
            shutil.copyfileobj(source, copy)


def read(path: Path) -> str:
    try:
        with path.open("rb") as fh:
            return fh.read(TOLD_MAX).decode("utf-8", "replace")
    except OSError:
        return ""


def _row(row: object) -> bool:
    return isinstance(row, dict) and {"id", "ok", "message"} <= row.keys() <= _ROW.keys() \
        and all(isinstance(value, _ROW[key]) and not (key == "line" and isinstance(value, bool))
                for key, value in row.items())


def result(path: Path) -> dict | None:
    """The build's outcome as ``code_build`` told it, ``{ok, log, rows}``, or None when it is not that shape."""
    try:
        told = json.loads(read(path))
    except (ValueError, RecursionError):
        return None
    good = isinstance(told, dict) and isinstance(told.get("ok"), bool) and isinstance(told.get("log"), list) \
        and all(isinstance(line, str) for line in told["log"]) and isinstance(told.get("rows"), list) \
        and len(told["rows"]) <= ROWS_MAX and all(_row(row) for row in told["rows"])
    return {"ok": told["ok"], "log": told["log"], "rows": told["rows"]} if good else None


def _failed(message: str) -> dict:
    """An outcome the box gives in the build's place: ``FAILED: message``."""
    return {"ok": False, "log": [f"FAILED: {message}"], "rows": [{"id": None, "ok": False, "message": message}]}


# --------------------------------------------------------------------------- the code, as agreed

class NotAgreed(ValueError):
    """The code about to run is not the code the modder agreed to; nothing of it has run."""


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def seal(code: Mapping[str, bytes]) -> str:
    """One hash for the files of a code folder, by their path under it, names included: what the modder agrees to run
    (``code_package.digest`` is this of ``code/`` on disk)."""
    return _sha(json.dumps({f"code/{rel}": _sha(data) for rel, data in code.items()}, sort_keys=True).encode())


def lay(code: Mapping[str, bytes], there: Path, agreed: str) -> None:
    """Write ``code`` into the empty folder ``there``, then read back what is there and refuse it (``NotAgreed``) unless
    its ``seal`` is ``agreed``. The last thing before the program starts: what runs is what was agreed to, or nothing."""
    if seal(code) != agreed:
        raise NotAgreed("the code to build is not the code you agreed to run")
    for rel, data in code.items():
        target = there / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    try:
        laid = {rel: path.read_bytes() for rel, path in _plain_files(there)}
    except ValueError as exc:
        raise NotAgreed(f"the code folder of the build was changed before it ran: {exc}") from None
    if seal(laid) != agreed:
        raise NotAgreed("the code folder of the build was changed before it ran")


# --------------------------------------------------------------------------- the build

def build(code: Mapping[str, bytes], job: dict[str, Any], out_dir: Path, timeout_s: float, agreed: str) -> Outcome:
    """Build the package in ``code`` (the files' bytes by their path under the code folder) and put what it makes in
    ``out_dir``. ``job`` is ``code_build``'s without its folders. ``agreed`` is the ``seal`` the modder agreed to:
    ``NotAgreed`` when ``code``, or the copy the program would run, is not that. ``OSError`` when the program cannot be
    confined. Either way nothing of it has run."""
    with confine.alone():
        kit = home() / "kit"
        _refresh(kit)
        work = Path(tempfile.mkdtemp(prefix="work-", dir=home()))
        try:
            confine.grant(work, write=True)
            for name in ("code", "out", "tmp"):
                (work / name).mkdir()
            told = work / "result.json"
            job = job | {"code": str(work / "code"), "out": str(work / "out"), "result": str(told)}
            env = {"SystemRoot": confine.windows(), "TEMP": str(work / "tmp"),
                   "TMP": str(work / "tmp"), paths.ENV_BUILD: str(work),
                   **{var: str(kit / name) for var, name in ((paths.ENV_EXTRACTED, "extracted"), (paths.ENV_DATA, "data"),
                                                             (paths.ENV_GAME_DIR, "game")) if (kit / name).is_dir()}}
            # -B: the kit cannot be written, and the code folder is gone afterwards.
            command = [str(kit / "python" / "python.exe"), "-X", "utf8", "-B", "-m", code_build.__name__, json.dumps(job)]
            lay(code, work / "code", agreed)
            ended = confine.run(command, work, env, home() / f"{work.name}.log", timeout_s)
            lines, outcome = read(home() / f"{work.name}.log").splitlines(), result(told)
            if ended is None and (home() / f"{work.name}.log").stat().st_size > confine.LOG_MAX:
                outcome = _failed(f"the build printed more than {confine.LOG_MAX >> 20} MB, and was stopped")
            elif outcome and outcome["ok"]:
                try:
                    _take(work / "out", out_dir, job["mod_name"])
                except ValueError as exc:
                    outcome = _failed(str(exc))
            real = [(work / "out", out_dir)]
            for name, find in (("extracted", paths.extracted_root), ("data", paths.data_dir), ("game", paths.game_dir)):
                if (kit / name).is_dir():
                    real.append((kit / name, find()))

            def known(line: str) -> str:        # the copies are no place the modder knows
                for copy, place in real:
                    line = line.replace(str(copy), str(place)).replace(copy.as_posix(), place.as_posix())
                return line
            return Outcome(ended is not None, [known(line) for line in lines],
                           outcome and {"ok": outcome["ok"], "log": [known(line) for line in outcome["log"]],
                                        "rows": [row | {"message": known(row["message"])} for row in outcome["rows"]]})
        finally:
            (home() / f"{work.name}.log").unlink(missing_ok=True)
            shutil.rmtree(work, ignore_errors=True)
