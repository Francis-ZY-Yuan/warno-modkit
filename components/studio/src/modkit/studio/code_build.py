"""``python -m modkit.studio.code_build <job>``: the process an Operation's own package is built in
(``modkit.studio.code_package.run`` starts it, for the pipeline's build step and nothing else).

The job is a JSON object: ``code`` (the folder the package is in), ``package``, ``content`` (a key of its ``CONTENTS``;
"" for the only one), ``out``, the ``mod_name`` and ``scenario`` its content must have, and ``result``, the file the
outcome goes to as ``{ok, log}``. The outcome has a file of its own because the package may print anything, or end the
process.

The package gives ``CONTENTS`` and ``profile()`` as Twin Strike's does: ``profile`` is a function in the package, or one
in its module ``profile``. They go through ``modkit.ops.build.build``, which is what the package's own build script runs.
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import os
import sys
import traceback
from collections.abc import Callable, Mapping
from typing import Any

from modkit.core.gates import check
from modkit.ops import build as ops_build
from modkit.ops.profile import Content, OpProfile

CALLERS_MAX = 5


def load(package: str, content: str) -> tuple[Callable[[], OpProfile], Callable[[], Content]]:
    """The package's profile function and the function making the content, with the package imported."""
    module = importlib.import_module(package)
    contents = getattr(module, "CONTENTS", None)
    check(isinstance(contents, Mapping) and bool(contents),
          f"the package {package} has no CONTENTS, the functions that make its contents by name")
    names = ", ".join(sorted(map(str, contents)))
    if not content:
        check(len(contents) == 1, f"the package has several contents ({names}): name one in implementation.content")
        content = next(iter(contents))
    check(content in contents, f"the package has no content {content!r} (it has: {names})")
    profile = getattr(module, "profile", None)
    if not callable(profile):
        if importlib.util.find_spec(f"{package}.profile") is not None:
            profile = getattr(importlib.import_module(f"{package}.profile"), "profile", None)
        check(callable(profile), f"the package {package} has no function profile(), in itself or in its module profile")
    return profile, contents[content]


def build(job: dict) -> None:
    sys.path.insert(0, job["code"])
    make_profile, make_content = load(job["package"], job["content"])
    profile, content = make_profile(), make_content()
    for what, made, field in (("mod_name", content.mod_name, "mod_folder"), ("scenario", content.scenario, "scenario")):
        check(made == job[what], f"the package's {what} is {made!r}, and the document's identity.{field} is "
              f"{job[what]!r}: make them the same")
    ops_build.build(profile, content, job["out"])


def failure(exc: BaseException, code: str) -> list[str]:
    """The ``FAILED:`` line of ``exc``, with the place in the package it came through, then the package's callers of
    that place. An expected failure reads as the build driver writes it; any other has its type."""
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
    at = f"{places[-1]}: " if places else ""
    return [f"FAILED: {at}{first}", *rest, *(f"called from {p}" for p in places[-2:-2 - CALLERS_MAX:-1])]


def main(argv: list[str]) -> int:
    job: dict[str, Any] = json.loads(argv[0])
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="backslashreplace")
    try:
        build(job)
        result = {"ok": True, "log": []}
    except (Exception, SystemExit) as exc:      # whatever the package raises is an answer, not a traceback
        result = {"ok": False, "log": failure(exc, job["code"])}
    sys.stdout.flush()
    with open(job["result"], "w", encoding="utf-8") as out:
        json.dump(result, out)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
