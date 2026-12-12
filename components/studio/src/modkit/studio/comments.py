"""The modder's notes on the running app, pinned to a place in it, for whoever works on the app or the Operation next.

They are kept in ``comments.jsonl`` in the workspace root, one JSON object per line, oldest first: a file an assistant
can read as it is. It is outside every repository and outside the Operations' own histories. ``n`` is the number on the
pin, counted per Operation and not used again while later ones stand. A comment is a thread: its ``replies`` are the
modder's (``you``) and an agent's (``ai:<name>``), oldest first.
"""
from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from modkit.studio import workspace

FILE_NAME = "comments.jsonl"
_lock = threading.RLock()

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Pair = tuple[Annotated[float, Field(allow_inf_nan=False)], Annotated[float, Field(allow_inf_nan=False)]]
Status = Literal["open", "resolved"]


class CommentsError(RuntimeError):
    """The comments file does not read; it is left as it is."""


class UnknownComment(LookupError):
    """No comment of that id."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Anchor(_Model):
    """Where the pin sits: a place on the map, or an element of the page."""
    map: Pair | None = None          # minimap px
    path: str | None = Field(None, max_length=1000)     # CSS path of the element
    offset: Pair | None = None       # the place inside the element, as fractions of its width and height
    pointer: str | None = Field(None, max_length=1000)  # JSON pointer of the document data it shows


class NewComment(_Model):
    text: Text
    tab: str = Field(max_length=40)
    op: str | None = None            # the Operation's id; None on the start page
    head: str | None = None          # the Operation's commit when the note was made
    anchor: Anchor
    element_text: str = Field("", max_length=80)
    viewport: tuple[int, int]


class Change(_Model):
    text: Text | None = None
    status: Status | None = None


class NewReply(_Model):
    author: str = Field(pattern=r"^(you|ai:[^\x00-\x1f\x7f]+)$", max_length=80)
    text: Text


class Reply(NewReply):
    time: str


class Comment(NewComment):
    id: str
    n: int
    time: str
    status: Status = "open"
    replies: list[Reply] = []


def path() -> Path:
    return workspace.root() / FILE_NAME


def _read() -> list[Comment]:
    try:
        lines = path().read_text(encoding="utf-8").split("\n")
    except FileNotFoundError:
        return []
    out = []
    for i, line in enumerate(lines, 1):
        if line.strip():
            try:
                out.append(Comment.model_validate_json(line))
            except ValidationError as exc:
                raise CommentsError(f"line {i} of {FILE_NAME} is not a comment ({exc.errors()[0]['msg']}); "
                                    f"mend or remove it") from None
    return out


def _lines(comments: list[Comment]) -> str:
    # The fields a reader wants first come first.
    first = ("n", "status", "text", "op", "tab")
    rows = [c.model_dump(mode="json") for c in comments]
    return "".join(json.dumps({k: r[k] for k in first} | r, ensure_ascii=False) + "\n" for r in rows)


def _write(comments: list[Comment]) -> None:
    file = path()
    file.parent.mkdir(parents=True, exist_ok=True)
    tmp = file.with_suffix(".tmp")
    tmp.write_text(_lines(comments), encoding="utf-8", newline="\n")
    os.replace(tmp, file)


def list_all(op: str | None = None) -> list[dict]:
    """Every comment, or those of one Operation, oldest first."""
    with _lock:
        return [c.model_dump(mode="json") for c in _read() if op is None or c.op == op]


def add(new: NewComment) -> dict:
    with _lock:
        have = _read()
        n = max((c.n for c in have if c.op == new.op), default=0) + 1
        made = Comment(**new.model_dump(), id=uuid.uuid4().hex, n=n,
                       time=_now())
        _write([*have, made])
        return made.model_dump(mode="json")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _find(have: list[Comment], comment_id: str) -> int:
    for i, c in enumerate(have):
        if c.id == comment_id:
            return i
    raise UnknownComment("no such comment: it was deleted")


def change(comment_id: str, to: Change) -> dict:
    with _lock:
        have = _read()
        i = _find(have, comment_id)
        have[i] = have[i].model_copy(update=to.model_dump(exclude_none=True))
        _write(have)
        return have[i].model_dump(mode="json")


def reply(comment_id: str, new: NewReply) -> dict:
    """The comment, with the reply at the end of its thread."""
    with _lock:
        have = _read()
        i = _find(have, comment_id)
        made = Reply(**new.model_dump(), time=_now())
        have[i] = have[i].model_copy(update={"replies": [*have[i].replies, made]})
        _write(have)
        return have[i].model_dump(mode="json")


def delete(comment_id: str) -> None:
    with _lock:
        have = _read()
        del have[_find(have, comment_id)]
        _write(have)


def set_aside(op: str, folder: Path) -> None:
    """Move a deleted Operation's comments into its set-aside `folder`: a later Operation may get the same id."""
    with _lock:
        have = _read()
        its = [c for c in have if c.op == op]
        if its:
            (folder / FILE_NAME).write_text(_lines(its), encoding="utf-8", newline="\n")
            _write([c for c in have if c.op != op])
