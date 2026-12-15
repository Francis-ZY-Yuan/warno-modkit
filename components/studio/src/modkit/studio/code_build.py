"""``python -m modkit.studio.code_build <job>``: the process an Operation's own package is built in
(``modkit.studio.code_package.run`` starts it, for the pipeline's build step and nothing else).

The job is a JSON object: ``code`` (the folder the package is in), ``package``, ``content`` (a key of its ``CONTENTS``;
"" for the only one), ``out``, the ``mod_name`` and ``scenario`` its content must have, and ``result``, the file the
outcome goes to as ``{ok, log, rows}``: ``rows`` are ``modkit.ops.build``'s results as data, ``{id, ok, message}``,
and a failure's has the ``file`` and ``line`` of the package it came through, when it did. The outcome has a file of its
own because the package may print anything, or end the process.

The package gives ``CONTENTS`` and ``profile()`` as Twin Strike's does: ``profile`` is a function in the package, or one
in its module ``profile`` (``modkit.ops.operation.folder.load``, which ``python -m modkit.ops.operation build`` uses
too). They go through ``modkit.ops.build.build``, which is what the package's own build script runs.
"""
from __future__ import annotations

import json
import os
import sys
import traceback
from typing import Any

from modkit.ops import build as ops_build
from modkit.ops.operation.folder import make

CALLERS_MAX = 5


def build(job: dict, rows: list[dict] | None = None) -> None:
    """Build the job's content; `rows` gets the build's results (``modkit.ops.build``)."""
    sys.path.insert(0, job["code"])
    profile, content = make(job["package"], job["content"], job["mod_name"], job["scenario"])
    ops_build.build(profile, content, job["out"], rows)


def failure(exc: BaseException, code: str) -> list[str]:
    """The ``FAILED:`` line of ``exc``, with the place in the package it came through, then the package's callers of
    that place. An expected failure reads as the build driver writes it; any other has its type."""
    place, first, rest = _failure(exc, code)
    return [f"FAILED: {place + ': ' if place else ''}{first}", *rest]


def failure_rows(rows: list[dict], exc: BaseException, code: str) -> list[dict]:
    """`rows` (the build's results so far) ending in ``exc`` as data: the gate's row it failed in ("code" when it came
    through the package, else the gate's id, else none) with ``failure``'s message, and its ``file`` and ``line`` in the
    package; then the lines after the ``FAILED:`` line, as notes."""
    place, first, rest = _failure(exc, code)
    gate = None
    if rows and rows[-1]["ok"] is False and rows[-1]["message"] == str(exc):
        gate = rows.pop()["id"]
    row = {"id": "code" if place else gate, "ok": False, "message": f"{place + ': ' if place else ''}{first}"}
    if place:
        file, _, line = place.rpartition(":")
        row |= {"file": file, "line": int(line)}
    return [*rows, row, *({"id": None, "ok": None, "message": line} for line in rest)]


def _failure(exc: BaseException, code: str) -> tuple[str | None, str, list[str]]:
    """``failure``'s parts: the place in the package (``code/<file>:<line>``, or None), the first line of the message,
    and the lines after it."""
    root = os.path.normcase(os.path.realpath(code)) + os.sep

    def place(name: str | None, line: int | None) -> str | None:
        real = os.path.realpath(name or "")
        if not os.path.normcase(real).startswith(root):
            return None
        return f"code/{real[len(root):].replace(os.sep, '/')}:{line or 1}"
    places = [p for f in traceback.extract_tb(exc.__traceback__) if (p := place(f.filename, f.lineno))]
    text = str(exc)
    if isinstance(exc, SyntaxError):
        text = exc.msg
        if at := place(exc.filename, exc.lineno):
            places.append(at)
    if not isinstance(exc, ops_build.FAILURES) or isinstance(exc, UnicodeError) or not text:
        text = f"{type(exc).__name__}: {text}" if text else type(exc).__name__
    first, *rest = text.splitlines()
    if rest and first.endswith(":"):     # a gate's list: its name alone says nothing
        more = f" (and {len(rest) - 1} more)" if len(rest) > 1 else ""
        first, rest = f"{first} {rest[0].strip()}{more}", rest[1:]
    return (places[-1] if places else None), first, [*rest, *(f"called from {p}" for p in places[-2:-2 - CALLERS_MAX:-1])]


def main(argv: list[str]) -> int:
    job: dict[str, Any] = json.loads(argv[0])
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="backslashreplace")
    rows: list[dict] = []
    try:
        build(job, rows)
        result = {"ok": True, "log": [], "rows": rows}
    except (Exception, SystemExit) as exc:      # whatever the package raises is an answer, not a traceback
        result = {"ok": False, "log": failure(exc, job["code"]), "rows": failure_rows(rows, exc, job["code"])}
    sys.stdout.flush()
    with open(job["result"], "w", encoding="utf-8") as out:
        json.dump(result, out)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
