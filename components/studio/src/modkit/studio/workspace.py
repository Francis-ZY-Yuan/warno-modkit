"""The folder the modder's Operations live in: ``<root>/<op id>/operation.json``, each Operation a git repository of
its own (``history``).

The root is ``MODKIT_STUDIO_HOME`` when set, else ``studio`` beside the build folder. It is never inside a checkout of
this toolkit, whose tree is public: when the build folder is in one, the default is ``warno-studio`` beside the
checkout, and a ``MODKIT_STUDIO_HOME`` inside one is refused.

The modder's own knowledge records are in ``<root>/knowledge/`` (``modkit.core.knowledge``'s project folder): the trial
records they keep from their plays (``save_record``). The Studio's record search reads them beside the installed
components' public records (``corpus``, ``search``).
"""
from __future__ import annotations

import json
import ntpath
import os
import re
import shutil
import stat
import threading
import time
import unicodedata
from pathlib import Path

from modkit.core import knowledge, paths
from modkit.core.knowledge import corpus as kcorpus, frontmatter, schema
from modkit.ops.operation import trials
from modkit.studio import history

ENV_HOME = "MODKIT_STUDIO_HOME"
DOC_NAME = "operation.json"
DELETED = ".deleted"   # not an Operation id, so never listed
CHECKOUT_MARK = "modkit.repo.toml"   # the file at the top of every checkout of a modkit repository
KNOWLEDGE = trials.RECORDS   # the modder's own records, beside the Operations: never an Operation's id
_OP_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_RESERVED = re.compile(r"con|prn|aux|nul|com[0-9]|lpt[0-9]")   # names Windows gives no folder


class WorkspaceError(RuntimeError):
    """The workspace folder may not be used."""


class UnknownOp(LookupError):
    """No Operation of that id."""


def _checkout_of(folder: Path) -> Path | None:
    """The outermost modkit checkout holding ``folder``, or None."""
    return next((p for p in reversed([folder, *folder.parents]) if (p / CHECKOUT_MARK).is_file()), None)


def root() -> Path:
    """The workspace folder (it may not exist yet)."""
    value = os.environ.get(ENV_HOME)
    if value:
        folder = Path(value).expanduser().resolve()
        if _checkout_of(folder):
            raise WorkspaceError(f"{ENV_HOME} is inside a checkout of this toolkit; choose a folder outside it")
        return folder
    folder = (paths.build_root().absolute().parent / "studio").resolve()
    checkout = _checkout_of(folder)
    return checkout.parent / "warno-studio" if checkout else folder


def op_dir(op_id: str) -> Path:
    """The folder of an existing Operation; ``UnknownOp`` when there is none."""
    if _OP_ID.fullmatch(op_id):   # also keeps an id from naming a path outside the root
        folder = root() / op_id
        if (folder / DOC_NAME).is_file():
            return folder
    raise UnknownOp(f"no Operation {op_id!r}")


def doc_path(op_id: str) -> Path:
    """The document of an existing Operation; ``UnknownOp`` when there is none."""
    return op_dir(op_id) / DOC_NAME


def _name(folder: Path) -> str:
    try:
        return str(json.loads((folder / DOC_NAME).read_text(encoding="utf-8"))["identity"]["name"])
    except (OSError, ValueError, KeyError, TypeError):
        return folder.name   # a document that does not read is still listed, so that its history can be opened


def list_ops() -> list[dict]:
    """``{id, name}`` of every Operation, by name."""
    folder = root()
    if not folder.is_dir():
        return []
    found = [p for p in folder.iterdir() if _OP_ID.fullmatch(p.name) and (p / DOC_NAME).is_file()]
    return sorted(({"id": p.name, "name": _name(p)} for p in found), key=lambda o: (o["name"].lower(), o["id"]))


def _slug(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:40].strip("-")
    return f"op-{slug}" if _RESERVED.fullmatch(slug) or slug == KNOWLEDGE else slug or "operation"


def _claim(name: str) -> Path:
    """A new folder for ``name``, numbered when the plain one is taken."""
    base = root()
    base.mkdir(parents=True, exist_ok=True)
    slug, n = _slug(name), 1
    while True:
        folder = base / (slug if n == 1 else f"{slug}-{n}")
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            n += 1


def _remove(folder: Path) -> None:
    def writable(fn, path, _exc):   # git's object files are read-only, which Windows will not delete
        os.chmod(path, stat.S_IWRITE)
        fn(path)
    shutil.rmtree(folder, onexc=writable)


def delete(op_id: str) -> Path:
    """Take an Operation out of the workspace. Its folder, history included, moves to ``.deleted`` in the root, where
    the modder can still find it; nothing is erased. Returns where it went."""
    folder = op_dir(op_id)
    bin_ = folder.parent / DELETED
    bin_.mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    n = 1
    while (to := bin_ / (f"{op_id}-{stamp}" + (f"-{n}" if n > 1 else ""))).exists():
        n += 1
    try:
        folder.rename(to)
    except OSError as exc:   # on Windows, a program that has a file of it open
        raise WorkspaceError(f"{op_id} could not be deleted; is one of its files open in another program? "
                             f"({exc.strerror})") from exc
    return to


def create(name: str, map_id: str, opdoc=None) -> str:
    """A new Operation with its first commit; returns its id. ``opdoc`` stands in for ``modkit.ops.operation.doc``."""
    if opdoc is None:
        from modkit.ops.operation import doc as opdoc
    doc = opdoc.new(name, map_id)   # before the folder, so that a refused name or map leaves nothing behind
    folder = _claim(name)
    try:
        opdoc.save(doc, folder / DOC_NAME)
        history.init(folder)
        history.commit(folder, f"Create {' '.join(name.split())}", history.HAND)
    except BaseException:
        _remove(folder)
        raise
    return folder.name


def _place(folder: Path, rel: str) -> Path:
    """Where ``rel`` (``operation.json``, or a ``/``-separated path under ``code/``) goes in ``folder``; ValueError for
    any other path, or for a name that could lead out of the folder or that the history keeps no file under."""
    parts = rel.split("/")
    if rel != DOC_NAME and (len(parts) < 3 or parts[0] != "code"):
        raise ValueError(f"{rel!r}: a copy holds {DOC_NAME} and files under code/<package>/ only")
    for part in parts:
        if not part or part.startswith(".") or ":" in part or "\\" in part or ntpath.isreserved(part) \
                or part.lower() == "__pycache__" or not part.isprintable():
            raise ValueError(f"{rel!r}: {part!r} is not a name for a file or folder here")
    return folder.joinpath(*parts)


def create_from(name: str, files: dict[str, bytes], message: str) -> str:
    """A new Operation holding ``files`` (by path from its folder, ``operation.json`` among them: a copy of a worked
    example) with its first commit, ``message``; returns its id. A refused path leaves nothing behind."""
    if DOC_NAME not in files:
        raise ValueError(f"a copy needs its {DOC_NAME}")
    folder = _claim(name)
    try:
        for rel, data in sorted(files.items()):
            path = _place(folder, rel)
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "xb") as out:     # never over a file already written: two paths may not name one file
                out.write(data)
        history.init(folder)
        history.commit(folder, message, history.HAND)
    except BaseException:
        _remove(folder)
        raise
    return folder.name


# --------------------------------------------------------------------------- the modder's own records

class RecordError(ValueError):
    """A record that is not kept: it does not read, or (``RecordTaken``) its ID is taken."""


class RecordTaken(RecordError):
    """There is a record of that ID already."""


_kept: dict = {}
_keeping = threading.Lock()


def corpus() -> kcorpus.Corpus:
    """The records the Studio searches: the installed components' public ones (``knowledge.installed_corpus``) and the
    modder's own, in the workspace's ``knowledge/`` (a project folder, ``kcorpus.discover(project=...)``). Read again
    when one of the modder's files changes."""
    folder = root()
    own = folder / KNOWLEDGE
    if not own.is_dir():
        return knowledge.installed_corpus()
    files = tuple(sorted((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in own.rglob("*.md")))
    with _keeping:
        if _kept.get("key") != (folder, files):
            roots = [r for r in kcorpus.discover(project=folder) if r.is_project or r.visibility == "public"]
            _kept.update(key=(folder, files), corpus=kcorpus.load(roots))
        return _kept["corpus"]


def search(q: str, limit: int = 8) -> list[dict]:
    """``knowledge.search`` over ``corpus()``: the modder's findings are found with the kit's."""
    return knowledge.search(q, limit, corpus())


def save_record(text: str) -> Path:
    """Keep a trial record (``modkit.ops.operation.trials.record_draft``, as the modder mended it) in the workspace's
    ``knowledge/trials/<id>.md``; returns that path. ``RecordError`` when it does not read as a trial record, when its
    ID is taken, or when the file is there already: nothing is replaced."""
    try:
        meta, body = frontmatter.parse(text)
        record = schema.Trial.read(meta, body, schema.Where(kcorpus.PROJECT, "private", "", ""))
    except ValueError as exc:      # FrontMatterError, SchemaError
        raise RecordError(f"the record does not read: {exc}") from None
    folder = root()
    if _checkout_of(folder):
        raise WorkspaceError("the workspace is inside a checkout of this toolkit; no record is written there")
    own = folder / KNOWLEDGE
    if (own / DOC_NAME).exists() or any(p.is_symlink() or p.is_junction() for p in (own, own / "trials")):
        raise RecordError(f"{KNOWLEDGE} in the workspace is not a folder of records")
    if corpus().record(record.id) is not None:
        raise RecordTaken(f"there is a record {record.id} already: give this one another id")
    path = own / "trials" / f"{record.id}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, "x", encoding="utf-8", newline="\n") as out:
            out.write(text.replace("\r\n", "\n").rstrip("\n") + "\n")
    except FileExistsError:
        raise RecordTaken(f"there is a record {record.id} already: give this one another id") from None
    return path
