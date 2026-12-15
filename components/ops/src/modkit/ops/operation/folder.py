"""An Operation folder from the command line: ``python -m modkit.ops.operation <command> <folder>``.

The folder holds ``operation.json`` (``modkit.ops.operation.doc``), for an Operation written as code its package in
``code/<package>/``, and ``workshop/item.toml`` once it has a Steam Workshop page. The commands:

* ``check``: the document's checks (``compile.check``), one line each; exit 1 when one that a build waits for fails
  (the design's advice, ``design.ADVICE``, does not).
* ``build [--out DIR]``: a recipe through ``compile.build``, its Config.ini's ID the one in ``workshop/item.toml``; an
  Operation written as code by importing ``code/<package>`` and building its ``CONTENTS`` and ``profile()`` through
  ``modkit.ops.build``, as an example's ``build.py`` does. That runs the folder's own code as you, with nothing around
  it: the Studio's build step is the one that confines it. DIR defaults to the folder's name in the build folder
  (``modkit.core.paths.build_root``). The document is not written: a build here does not mark it.
* ``page [--out DIR]``: the authoring page (``page.authoring_page``), written to DIR (by default the build folder's)
  as ``<folder name>.html``.
* ``sheet``: the play sheet (``playsheet.sheet_markdown``) on stdout.
* ``record [N]``: a draft knowledge record of trial N's report (``trials.record_draft``) on stdout, in
  warno-record-finding's format; by default of the latest trial with a report. Trials are the Studio's, in
  ``trials/<N>.json``.

``load`` and ``make`` are also how the Studio's confined build (``modkit.studio.code_build``) reads a package.
"""
from __future__ import annotations

import argparse
import importlib
import importlib.util
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from modkit.core import gamebuild, paths, workshop
from modkit.core.gates import check
from modkit.ops import build as ops_build
from modkit.ops.profile import Content, OpProfile

DOC, CODE, ITEM = "operation.json", "code", "workshop/item.toml"
RUNS_YOUR_CODE = ("This builds the Operation's own code ({code}) by running it as your user, with nothing around it: "
                  "build it in the Studio to have it confined.")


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


def make(package: str, content: str, mod_name: str, scenario: str) -> tuple[OpProfile, Content]:
    """The package's profile and content (``load``), which must have the document's mod folder and scenario."""
    make_profile, make_content = load(package, content)
    profile, made = make_profile(), make_content()
    for what, value, field, want in (("mod_name", made.mod_name, "mod_folder", mod_name),
                                     ("scenario", made.scenario, "scenario", scenario)):
        check(value == want, f"the package's {what} is {value!r}, and the document's identity.{field} is {want!r}: "
              "make them the same")
    return profile, made


def workshop_id(folder: Path) -> int:
    """The Steam Workshop ID in the folder's ``workshop/item.toml``; 0, as before a first upload, when the file is
    absent or does not read."""
    try:
        return workshop.load_item(folder / ITEM).id
    except (OSError, ValueError):
        return 0


# --------------------------------------------------------------------------- the commands

def _check(doc, folder: Path, args) -> int:
    from modkit.ops.operation import compile as compiler
    from modkit.ops.operation.design import ADVICE
    bad = 0
    for c in compiler.check(doc):
        advice = not c.ok and c.id.startswith(ADVICE)
        bad += not c.ok and not advice
        where = f" ({c.where})" if c.where else ""
        print(f"{'ok' if c.ok else 'advice' if advice else 'FAILED'} {c.id}: {c.message}{where}")
    return 1 if bad else 0


def _build(doc, folder: Path, args) -> int:
    out = os.path.abspath(args.out or os.path.join(paths.build_root(), folder.name))
    if doc.implementation.kind != "code":
        from modkit.ops.operation import compile as compiler
        done = compiler.build(doc, out, workshop_id(folder))
        print("\n".join(done.log))      # the build's log, its FAILED lines included (it keeps them in one)
        return 0 if done.ok else 1
    from modkit.ops.operation.compile import package_problem
    package = doc.implementation.package
    if problem := package_problem(package):
        return ops_build._failed(problem)
    print(RUNS_YOUR_CODE.format(code=f"{CODE}/{package}"))
    sys.path.insert(0, str(folder / CODE))
    made: list = []

    def profile() -> OpProfile:
        made[:] = make(package, doc.implementation.content, doc.identity.mod_folder, doc.identity.scenario)
        return made[0]
    return ops_build.run(profile, lambda: made[1], out)


def _page(doc, folder: Path, args) -> int:
    from modkit.ops.operation.page import authoring_page, problem
    if why := problem(doc):
        return ops_build._failed(f"no authoring page can be made: {why}")
    out = Path(os.path.abspath(args.out or paths.build_root()))
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{folder.name}.html"
    path.write_text(authoring_page(doc), encoding="utf-8")
    print(f"wrote {path}")
    return 0


def _sheet(doc, folder: Path, args) -> int:
    from modkit.ops.operation.doc import to_json
    from modkit.ops.operation.playsheet import play_sheet, sheet_markdown
    game = doc.game_build or gamebuild.installed_build()
    trial = {"n": args.trial, "game_build": game, "verified": game in gamebuild.VERIFIED_BUILDS}
    print(sheet_markdown(play_sheet(to_json(doc)), trial))
    return 0


def _record(doc, folder: Path, args) -> int:
    from modkit.ops.operation import trials
    n = args.n
    if n is None:
        told = [k for k in reversed(trials.numbers(folder)) if (trials.read(folder, k).get("steps") or {}).get("debrief")]
        if not told:
            return ops_build._failed(f"no trial in {trials.FOLDER}/ has a report yet")
        n = told[0]
    try:
        trial = trials.read(folder, n)
    except FileNotFoundError:
        return ops_build._failed(f"there is no trial {n} in {trials.FOLDER}/")
    print(trials.record_draft(trial, doc, folder.name), end="")
    return 0


COMMANDS = {"check": _check, "build": _build, "page": _page, "sheet": _sheet, "record": _record}


def main(argv: Sequence[str] | None = None) -> int:
    ops_build._utf8_streams()
    ap = argparse.ArgumentParser(prog="python -m modkit.ops.operation",
                                 description="Check, build, page, sheet or record an Operation folder.")
    ap.add_argument("command", choices=sorted(COMMANDS))
    ap.add_argument("folder", help=f"the Operation's folder, which holds {DOC}")
    ap.add_argument("n", nargs="?", type=int, help="record: the trial (default: the latest with a report)")
    ap.add_argument("--out", help="build and page: the folder to write in (default: in the build folder)")
    ap.add_argument("--trial", type=int, default=1, help="sheet: the trial number it heads (default 1)")
    args = ap.parse_args(argv)
    folder = Path(args.folder).resolve()
    try:
        from modkit.ops.operation.doc import load as load_doc
        doc = load_doc(folder / DOC)
    except (OSError, ValueError) as exc:
        return ops_build._failed(f"{folder / DOC} is not an Operation's document: {exc}")
    try:
        return COMMANDS[args.command](doc, folder, args)
    except ops_build.FAILURES as exc:
        return ops_build._failed(exc)
