"""The history of one Operation: its folder is a git repository of its own, and every change is a commit.

``author`` says who made a change, ``hand`` or ``ai:<provider id>``; it is kept in the commit's last line as a
``Studio-Author`` trailer, while git's own author is always the fixed local identity below. Nothing here reads or
writes the user's git identity, and every command names the Operation's own repository, so a folder without one is an
error and never falls through to a repository further up.

``restore`` puts an earlier version back as a new commit: the versions in between stay in the history, and the trials
(``TRIALS``) stay as they are, since they are not part of a version.
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

IDENTITY = ("WARNO Studio", "studio@localhost")
TRAILER = "Studio-Author"
HAND = "hand"
TRIALS = "trials"   # the folder of an Operation's trials: what was played stays known, whichever version is restored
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


class HistoryError(RuntimeError):
    """git is missing, the folder has no history, or the version asked for is not in it."""


def valid_author(author: str) -> bool:
    """Whether ``author`` is ``hand`` or ``ai:<provider id>``."""
    return _AUTHOR.fullmatch(author) is not None


def _run(args: list[str], stdin: str | None = None) -> subprocess.CompletedProcess:
    # GIT_* variables (a hook's GIT_DIR, GIT_AUTHOR_NAME) would override the repository and the identity.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    try:
        return subprocess.run(["git", *args], input=None if stdin is None else stdin.encode("utf-8"),
                              stdin=subprocess.DEVNULL if stdin is None else None, capture_output=True, env=env)
    except FileNotFoundError:
        raise HistoryError("git was not found: install git, which keeps each Operation's history") from None


def _git(folder: Path, *args: str, stdin: str | None = None) -> str:
    folder = Path(folder).absolute()
    if not (folder / ".git").is_dir():
        raise HistoryError(f"{folder.name} has no history")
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
    try:
        return _git(folder, "rev-parse", "--verify", "--quiet", "HEAD^{commit}").strip()
    except HistoryError:
        if not (Path(folder) / ".git").is_dir():
            raise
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
    if current and not _git(folder, "status", "--porcelain", "--", *_FILES):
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
    return bool(_git(folder, "status", "--porcelain", "--", name, *_FILES[1:]))


def names(folder: Path, under: str) -> set[str]:
    """The paths the newest commit holds under the folder ``under``."""
    return set(filter(None, _git(folder, "ls-tree", "-r", "-z", "--name-only", "HEAD", "--", under).split("\0")))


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
