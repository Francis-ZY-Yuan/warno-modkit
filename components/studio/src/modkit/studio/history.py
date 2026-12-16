"""The history of one Operation: its folder is a git repository of its own, and every change is a commit.

``author`` says who made a change, ``hand`` or ``ai:<provider id>``; it is kept in the commit's last line as a
``Studio-Author`` trailer, while git's own author is always the fixed local identity below. Nothing here reads or
writes the user's git identity, and every command names the Operation's own repository, so a folder without one is an
error and never falls through to a repository further up.

``restore`` puts an earlier version back as a new commit: the versions in between stay in the history, and the trials
(``TRIALS``) stay as they are, since they are not part of a version.

An Operation's folder may come from anyone, with a ``.git`` of its own, and git runs programs a repository names: hooks,
an fsmonitor, filter and diff drivers, an editor, a pager. So nothing of a repository's own settings is trusted, at the
one place every git command goes through (``_run``): the settings that run programs are set on each command line, which
wins over every file; the user's and the system's git settings are not read, nor the attributes in the folder or the
system's; and a repository whose ``.git`` sets anything the studio does not write itself (``_KEPT``) is refused before
git is run on it (``_check``).
"""
from __future__ import annotations

import atexit
import hashlib
import os
import re
import subprocess
import tempfile
import threading
from pathlib import Path

from modkit.ops.operation.trials import FOLDER as TRIALS  # what was played stays known, whichever version is restored

IDENTITY = ("WARNO Studio", "studio@localhost")
TRAILER = "Studio-Author"
HAND = "hand"
# Every file but the compiled ones Python leaves beside an Operation's code when the modder runs it themselves.
_FILES = (".", ":(exclude,glob)**/__pycache__/**")
_AUTHOR = re.compile(r"hand|ai:[^\x00-\x1f\x7f]+")
_SHA = re.compile(r"[0-9a-fA-F]{4,64}")

# The repository's own settings, so that the user's global ones (signing, hooks, line endings) change nothing here.
_CONFIG = {
    "user.name": IDENTITY[0],
    "user.email": IDENTITY[1],
    "commit.gpgSign": "false",
    "core.autocrlf": "false",
    "core.hooksPath": os.devnull,
    "i18n.commitEncoding": "utf-8",
    "i18n.logOutputEncoding": "utf-8",
}


EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"     # git knows it without having it
# What a repository's own .git/config may set, as `git config --list` names it ("*" one name of the user's). The rest
# of git's own defaults, what the studio writes (_CONFIG), and a clone's remote: none of these runs a program in the
# commands the studio uses, and the command line sets the ones that matter anyway (_SAFE).
_KEPT = re.compile(r"core\.(repositoryformatversion|filemode|bare|logallrefupdates|symlinks|ignorecase|precomposeunicode"
                   r"|autocrlf|hookspath)|user\.(name|email)|commit\.gpgsign|i18n\.(commitencoding|logoutputencoding)"
                   r"|remote\.[^\n]+\.(url|fetch)|branch\.[^\n]+\.(remote|merge)")
_checked: dict[bytes, list[str]] = {}       # a config's text: what it sets that _KEPT does not allow
_lock = threading.Lock()
_hooks: list[str] = []                       # the empty folder every command takes its hooks from


class HistoryError(RuntimeError):
    """git is missing, the folder has no history, or the version asked for is not in it."""


def valid_author(author: str) -> bool:
    """Whether ``author`` is ``hand`` or ``ai:<provider id>``."""
    return _AUTHOR.fullmatch(author) is not None


def _no_hooks() -> str:
    """A folder of the studio's own that stays empty: every git command looks for its hooks there, and finds none."""
    with _lock:
        if not _hooks or not os.path.isdir(_hooks[-1]):     # made again when something removed it
            made = tempfile.mkdtemp(prefix="modkit-studio-no-hooks-")
            atexit.register(lambda: os.path.isdir(made) and not os.listdir(made) and os.rmdir(made))
            _hooks.append(made)
        folder = _hooks[-1]
    if os.listdir(folder):
        raise HistoryError(f"{folder}, the studio's folder of no git hooks, is no longer empty")
    return folder


def _safe() -> list[str]:
    """The settings that would run a program, or reach a network, set on the command line, which wins over every
    configuration file: a repository's own, and so a stranger's, included. Each was looked up in git's documentation
    (git-config(1), gitattributes(5), githooks(5), gitcredentials(7)) for git 2.52."""
    pairs = {
        "core.hooksPath": _no_hooks(), "core.fsmonitor": "false", "core.untrackedCache": "false",
        "core.pager": "cat", "core.editor": ":", "sequence.editor": ":", "core.askPass": "", "core.sshCommand": "",
        "core.gitProxy": "", "core.alternateRefsCommand": "", "core.attributesFile": os.devnull,
        "credential.helper": "",          # empty: the list of helpers is reset
        "diff.external": "", "diff.ignoreSubmodules": "all", "status.submoduleSummary": "false",
        "submodule.recurse": "false", "protocol.allow": "never", "gc.auto": "0", "maintenance.auto": "false",
        "commit.gpgSign": "false", "tag.gpgSign": "false", "log.showSignature": "false",
        "core.autocrlf": "false", "user.name": IDENTITY[0], "user.email": IDENTITY[1],
        "i18n.commitEncoding": "utf-8", "i18n.logOutputEncoding": "utf-8",
    }
    return [arg for key, value in pairs.items() for arg in ("-c", f"{key}={value}")]


def _env() -> dict[str, str]:
    # GIT_* variables (a hook's GIT_DIR, GIT_AUTHOR_NAME, GIT_CONFIG_PARAMETERS, GIT_EXEC_PATH) would override the
    # repository, the identity and the settings above. Of the rest, only git's own ones come back, as the studio sets them.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_") and k.upper() != "SSH_ASKPASS"}
    return env | {
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_SYSTEM": os.devnull, "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_ATTR_SOURCE": EMPTY_TREE,    # no .gitattributes of the folder's: none names a filter or a diff driver
        "GIT_TERMINAL_PROMPT": "0", "GIT_NO_REPLACE_OBJECTS": "1", "GIT_NO_LAZY_FETCH": "1",
        "GIT_PROTOCOL_FROM_USER": "0", "GIT_EDITOR": ":", "GIT_SEQUENCE_EDITOR": ":", "GIT_PAGER": "cat",
    }


def _run(args: list[str], stdin: str | bytes | None = None) -> subprocess.CompletedProcess:
    data = stdin.encode("utf-8") if isinstance(stdin, str) else stdin
    try:
        return subprocess.run(["git", "--no-pager", *_safe(), *args], input=data,
                              stdin=subprocess.DEVNULL if data is None else None, capture_output=True, env=_env())
    except FileNotFoundError:
        raise HistoryError("git was not found: install git, which keeps each Operation's history") from None


def _is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def _check(folder: Path) -> None:
    """``HistoryError`` unless ``folder``'s ``.git`` is a repository of its own that sets nothing but what ``_KEPT``
    allows. Its configuration is read as text and listed by git without following any include, which runs nothing."""
    dot = folder / ".git"
    if _is_link(dot) or not dot.is_dir():
        raise HistoryError(f"{folder.name} has no history" if not dot.exists() and not _is_link(dot) else
                           f"{folder.name}'s .git is not a folder of its own, so the studio does not use it")
    for name in ("commondir", "info/attributes", "config.worktree"):
        if (dot / name).exists() or _is_link(dot / name):
            raise HistoryError(f"{folder.name}'s history has a .git/{name}, which the studio does not write and does "
                               "not use: remove it to open the Operation here")
    try:
        text = (dot / "config").read_bytes()
    except OSError as exc:
        raise HistoryError(f"{folder.name}'s history has no settings that read ({exc.strerror})") from None
    with _lock:
        bad = _checked.get(text)
    if bad is None:
        done = subprocess.run(["git", "config", "--file", "-", "--no-includes", "--list", "-z"], input=text,
                              capture_output=True, env=_env(), cwd=_no_hooks())
        if done.returncode:
            raise HistoryError(f"{folder.name}'s .git/config does not read: "
                               f"{done.stderr.decode('utf-8', 'replace').strip()}")
        keys = [entry.split("\n", 1)[0] for entry in done.stdout.decode("utf-8", "replace").split("\0") if entry]
        bad = sorted({key for key in keys if not _KEPT.fullmatch(key)})
        with _lock:
            _checked[text] = bad
    if bad:
        raise HistoryError(f"{folder.name}'s history was not made by the studio: its .git/config sets {', '.join(bad)}, "
                           "which the studio does not use and which could run a program on this computer. Remove "
                           "those settings to open the Operation here")


def _git(folder: Path, *args: str, stdin: str | None = None) -> str:
    folder = Path(folder).absolute()
    _check(folder)
    done = _run([f"--git-dir={folder / '.git'}", f"--work-tree={folder}", "-C", str(folder), *args], stdin)
    if done.returncode:
        raise HistoryError(f"git {args[0]} failed: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout.decode("utf-8", "replace")


def init(folder: Path) -> None:
    """Make ``folder`` a repository with the studio's identity. Safe to repeat."""
    folder = Path(folder).absolute()
    folder.mkdir(parents=True, exist_ok=True)
    done = _run(["init", "--quiet", "--template=", "--initial-branch=main", str(folder)])
    if done.returncode:
        raise HistoryError(f"git init failed: {done.stderr.decode('utf-8', 'replace').strip()}")
    for key, value in _CONFIG.items():
        _git(folder, "config", key, value)


def head(folder: Path) -> str | None:
    """The newest commit; None before the first."""
    _check(Path(folder).absolute())     # a history the studio does not use is an error, not an empty one
    try:
        return _git(folder, "rev-parse", "--verify", "--quiet", "HEAD^{commit}").strip()
    except HistoryError:
        return None


def _commit(folder: Path, message: str, author: str) -> str:
    text = message.strip() or "Change"
    _git(folder, "commit", "--quiet", "--allow-empty", "--cleanup=whitespace", "--file=-",
         stdin=f"{text}\n\n{TRAILER}: {author}\n")
    return head(folder)


def commit(folder: Path, message: str, author: str = HAND) -> str:
    """Commit everything in ``folder`` (``_FILES``) and return the commit. With nothing changed there is no new commit, and the
    newest one is returned. ``ValueError`` for an author that is neither ``hand`` nor ``ai:<provider id>``."""
    if not valid_author(author):
        raise ValueError(f"author must be 'hand' or 'ai:<provider id>', not {author!r}")
    _git(folder, "add", "--all", "--", *_FILES)
    current = head(folder)
    if current and not _git(folder, "status", "--porcelain", "--ignore-submodules=all", "--", *_FILES):
        return current
    return _commit(folder, message, author)


def same(folder: Path, a: str, b: str, name: str) -> bool:
    """Whether the file ``name`` reads the same at the commits ``a`` and ``b``; not when either is unknown."""
    try:
        return _git(folder, "rev-parse", "--verify", "--quiet", f"{a}:{name}") == \
            _git(folder, "rev-parse", "--verify", "--quiet", f"{b}:{name}")
    except HistoryError:
        return False


def edited(folder: Path, name: str) -> bool:
    """Whether ``name`` differs from the newest commit."""
    return bool(_git(folder, "status", "--porcelain", "--ignore-submodules=all", "--", name, *_FILES[1:]))


def names(folder: Path, under: str) -> set[str]:
    """The paths the newest commit holds under the folder ``under``."""
    return set(filter(None, _git(folder, "ls-tree", "-r", "-z", "--name-only", "HEAD", "--", under).split("\0")))


def blobs(folder: Path, under: str) -> dict[str, str]:
    """The files the newest commit holds under the folder ``under``, with their object ids (``blob_id``); "" for an entry
    that is not a plain file (a link, a repository)."""
    out = {}
    for row in filter(None, _git(folder, "ls-tree", "-r", "-z", "HEAD", "--", under).split("\0")):
        about, _, name = row.partition("\t")
        mode, kind, oid = about.split(" ")
        out[name] = oid if kind == "blob" and mode in ("100644", "100755") else ""
    return out


def blob_id(data: bytes) -> str:
    """The id git gives a file holding ``data``. Nothing converts the files' ends or runs a filter on them here, so it is
    the id of the bytes on disk."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def log(folder: Path) -> list[dict]:
    """The commits, newest first: ``{sha, message, author, time}``, the time in ISO 8601."""
    if head(folder) is None:
        return []
    out = []
    for entry in _git(folder, "log", "-z", "--format=%H%x1f%cI%x1f%B").split("\0"):
        if not entry.strip():
            continue
        sha, time, body = entry.split("\x1f", 2)
        message, found, author = body.rstrip().rpartition(f"\n\n{TRAILER}: ")
        if not found:   # a commit made outside the studio
            message, author = body.rstrip(), HAND
        out.append({"sha": sha.strip(), "message": message, "author": author, "time": time})
    return out


def restore(folder: Path, sha: str) -> str:
    """Put the files back as they were at ``sha``, as a new commit, which is returned. Edits made outside the studio
    and not yet committed are committed first, so they stay in the history. ``HistoryError`` when ``sha`` is not a
    commit of this history."""
    if not _SHA.fullmatch(sha):
        raise HistoryError(f"not a version: {sha!r}")
    match = [e for e in log(folder) if e["sha"].startswith(sha.lower())]
    if len(match) != 1:
        raise HistoryError(f"no version {sha} in this history")
    newest = commit(folder, "Edits made outside the studio", HAND)
    _git(folder, "read-tree", "--reset", "-u", match[0]["sha"])
    if _git(folder, "ls-tree", "--name-only", newest, TRIALS):
        _git(folder, "checkout", "--quiet", newest, "--", TRIALS)
    title = match[0]["message"].splitlines()[0]
    return _commit(folder, f"Restore {match[0]['sha'][:8]}: {title}", HAND)
