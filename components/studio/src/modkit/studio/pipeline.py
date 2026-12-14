"""The loop of one Operation: build it, install it, play it, say what happened, find out why, change it, build again.

Each pass is a **trial**, ``trials/<n>.json`` in the Operation's folder and history. A trial belongs to one build, and
holds a step for each thing done with it (``STEPS``). A build starts a new trial once the last one was installed or
reported on; until then it takes the last one's place, so a run of failed builds is one trial. The shapes are
Contract 4 of the studio's design; ``routes_pipeline`` serves them.

* ``build``: the checks, then ``compile.build``, or for an Operation written as code ``code_package.run``, which runs the
  Operation's own program and so needs the modder's word for that program as it is. The play sheet is made from the document at the same moment,
  and who fights is read from the built files (``modkit.studio.built``).
* ``install``: the co-install check (``modkit.ops.coinstall``) and then the share installer (``modkit.core.install``),
  run here on the modder's own computer. Only the build the trial recorded is installed.
* ``debrief``: the modder's answers, line by line of the play sheet.
* ``diagnose``: what can be read after a bad load or play, as findings, and the records that match. With an AI, its
  diagnosis too (``modkit.studio.ai.diagnose``), and its patch waits as a proposal like any other.

Nothing here starts the game. What a trial stores is put to an AI and may be shared with the folder, so local paths are
replaced by names (``scrub``), and of a crash dump only the game's own error text is kept, shortened.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import threading
import uuid
from collections.abc import Callable, Iterable
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from modkit.core import crashdump, gamebuild, install, mods, paths
from modkit.studio import built, code_box, code_package, history, workspace
from modkit.studio.design import ADVICE
from modkit.studio.playsheet import play_sheet, sheet_markdown

STEPS = ("build", "install", "debrief", "diagnose")
INSTALL_TIMEOUT_S = 300
MOD_FOLDER = re.compile(r"[A-Za-z][A-Za-z0-9_]*")    # as the document's own check of identity.mod_folder
DUMP_NAME, DUMP_FOLDERS = "crashdump.dmp", "CrashRpt_*"
MESSAGES_MAX, MESSAGE_MAX = 3, 300    # what is kept of a crash dump
RECORDS_MAX = 8


class PipelineError(RuntimeError):
    """A step that cannot be taken now. ``status`` is the HTTP answer's."""

    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


# --------------------------------------------------------------------------- the modder's report

class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


Words = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]
Answer = Literal["yes", "no", "unknown"]


class LineReport(_Model):
    id: str
    seen: Literal["seen", "not_seen", "wrong", "not_watched"]
    note: Words = ""


class Debrief(_Model):
    """What the modder saw. "unknown" and "not_watched" are answers: a blank is data, a guess is noise."""
    reached_menu: Answer = "unknown"
    loaded: Answer = "unknown"
    played_to_end: Answer = "unknown"
    lines: list[LineReport] = Field(default=[], max_length=500)
    error_text: Words = ""           # of any error box, copied word for word
    text: Words = ""


def outcome(debrief: dict) -> str:
    """One word for a report: "menu" (never reached the menu), "load" (did not load), "stopped" (loaded, not played to
    the end), "trouble" (played, with an error or a line missing or wrong), "clean", or "unclear"."""
    if debrief["reached_menu"] == "no":
        return "menu"
    if debrief["loaded"] == "no":
        return "load"
    if debrief["played_to_end"] == "no":
        return "stopped"
    if debrief["error_text"] or any(line["seen"] in ("not_seen", "wrong") for line in debrief["lines"]):
        return "trouble"
    return "clean" if debrief["played_to_end"] == "yes" else "unclear"


# --------------------------------------------------------------------------- what may be stored

def _known_places() -> list[tuple[str, str]]:
    """(local path, the name it is stored as), longest first."""
    def of(find: Callable[[], Path]) -> Path | None:
        try:
            return find()
        except (RuntimeError, OSError):
            return None
    found = {"<build folder>": of(paths.build_root), "<extraction>": of(paths.extracted_root),
             "<game>": of(paths.game_dir), "<workshop>": paths.workshop_dir(), "<data>": of(paths.data_dir),
             "<workspace>": of(workspace.root), "<Saved Games>": of(install.saved_games),
             "<temp>": Path(tempfile.gettempdir()), "<home>": of(Path.home)}
    places = {str(form): name for name, path in found.items() if path is not None
              for form in (path, Path(os.path.realpath(path)))}
    return sorted(places.items(), key=lambda p: -len(p[0]))


def scrubber() -> Callable[[Any], Any]:
    """A function that gives JSON data back without local paths (a known folder is named, any other drive path cut) and
    without memory addresses."""
    places = [(re.compile(r"[\\/]+".join(re.escape(p) for p in re.split(r"[\\/]+", path)), re.IGNORECASE), name)
              for path, name in _known_places() if len(path) > 3]

    def scrub(value: Any) -> Any:
        if isinstance(value, list):
            return [scrub(v) for v in value]
        if isinstance(value, dict):
            return {k: scrub(v) for k, v in value.items()}
        if not isinstance(value, str):
            return value
        for pattern, name in places:
            value = pattern.sub(lambda _m, n=name: n, value)
        value = re.sub(r"\b[A-Za-z]:[\\/][^\s'\"<>|*?]*", "<path>", value)
        return re.sub(r"\b0x[0-9A-Fa-f]{5,}\b", "<address>", value)
    return scrub


# --------------------------------------------------------------------------- the build's log

_GATE_LINE = re.compile(r"gate \d+ ([^:]+):\s*(.*)")
_CODE_LINE = re.compile(r"(code/[^:]+):(\d+): .*")   # code_build names the place in the Operation's package so
_PENDING_LINE = re.compile(r"REVIEW PENDING(?:, did not fire)?: ([^:]+): .*")


def log_rows(lines: Iterable[str], checks: Iterable[dict] = ()) -> list[dict]:
    """A build's log as ``{gate, ok, message, where}``. ``ok`` is null for a line that passes no judgement, such as a
    file written or a failure under review; ``gate`` is null when the line names none. A failure that came through the
    Operation's own code has ``gate`` "code", and its ``file`` and ``line`` too."""
    failing = [c for c in checks if not c["ok"]]
    rows = []
    for line in filter(None, (raw.strip() for raw in lines)):
        gate, ok, message, where = None, None, line, None
        if m := _GATE_LINE.fullmatch(line):
            gate, message = m[1], m[2]
            ok = None if "REVIEW PENDING" in message else True
        elif m := _PENDING_LINE.fullmatch(line):
            gate = m[1]
        elif line.startswith("GAME BUILD: "):
            gate = "game-build"
        elif line.startswith("FAILED: "):
            ok, message = False, line.removeprefix("FAILED: ")
            for c in failing:
                if c["message"] and c["message"] in message:
                    gate, message, where = c["id"], c["message"], c["where"]
                    break
        row = {"gate": gate, "ok": ok, "message": message, "where": where}
        if ok is False and gate is None and (m := _CODE_LINE.fullmatch(message)):
            row |= {"gate": "code", "file": m[1], "line": int(m[2])}
        rows.append(row)
    return rows


# --------------------------------------------------------------------------- the mod on disk

def hashes(mod_dir: Path) -> dict[str, str]:
    """The SHA-256 of every file of a mod folder, by its path in it."""
    return {rel: hashlib.sha256(path.read_bytes()).hexdigest() for rel, path in install.mod_files(mod_dir)}


def fingerprint(mod_dir: Path) -> str:
    """One hash for a whole built mod, names included."""
    return hashlib.sha256(json.dumps(hashes(mod_dir), sort_keys=True).encode()).hexdigest()


def coinstall(mod_dir: Path | None) -> tuple[bool, list[dict]]:
    """``modkit.ops.coinstall`` beside every active mod, as ``(passed, [{ok, message}])``; ``mod_dir`` joins them as if
    it were installed. It runs in a process of its own: it reports on stdout, which is the whole server's."""
    command = [sys.executable, "-m", "modkit.ops.coinstall", *(("--build", str(mod_dir)) if mod_dir else ())]
    done = subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL, timeout=INSTALL_TIMEOUT_S,
                          env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    rows = []
    for line in (done.stdout + b"\n" + done.stderr).decode("utf-8", "replace").splitlines():
        kind, colon, message = line.partition(": ")
        if colon and kind in ("FAILED", "WARNING", "ok"):
            rows.append({"ok": {"FAILED": False, "ok": True}.get(kind), "message": message.strip()})
    if done.returncode and not any(r["ok"] is False for r in rows):
        rows.append({"ok": False, "message": "the check beside the other mods stopped before its end"})
    return done.returncode == 0, rows


def install_mod(mod_dir: Path, title: str, out: Path) -> dict:
    """Install a built mod with the share installer, as its one-click file would: ``{ok, log}``, and when it is in, what
    is there now: ``folder``, ``replaced``, ``files`` (with hashes), ``other_files`` (what else changed beside the mod
    folders) and ``active`` (the mods switched on)."""
    if not title or not title.isascii() or not title.isprintable():   # only the installer's messages show it
        title = mod_dir.name
    try:
        install.package(mod_dir, title, out)
    except install.ShareError as exc:
        return {"ok": False, "log": [str(exc)]}
    root = install.mod_root()
    dest = root / mod_dir.name

    def beside() -> dict[str, bytes]:
        return {p.name: p.read_bytes() for p in root.glob("Config.ini*") if p.is_file()}
    before, replaced = beside(), dest.is_dir()
    done = subprocess.run(["cmd", "/c", str(out / f"Install {mod_dir.name}.cmd")], capture_output=True,
                          stdin=subprocess.DEVNULL, timeout=INSTALL_TIMEOUT_S,
                          env={**os.environ, install.ENV_NO_PAUSE: "1"})
    log = [line.strip() for line in done.stdout.decode("utf-8", "replace").splitlines() if line.strip()]
    if done.returncode:
        return {"ok": False, "log": log or ["the installer stopped without a message"]}
    built, there = hashes(mod_dir), hashes(dest)
    # The installer keeps a Workshop item's ID in the installed Config.ini, so that one file may differ.
    wrong = sorted(rel for rel in {*built, *there} - {mods.CONFIG} if built.get(rel) != there.get(rel))
    if wrong:
        return {"ok": False, "log": [*log, f"the installed copy differs from the build: {', '.join(wrong)}"]}
    return {"ok": True, "log": log, "folder": mod_dir.name, "replaced": replaced,
            "files": [{"path": rel, "size": (dest / rel).stat().st_size, "sha256": sha} for rel, sha in there.items()],
            "other_files": sorted(name for name, data in beside().items() if before.get(name) != data),
            "active": mods.activated_mods(root) or []}


# --------------------------------------------------------------------------- after a bad load or play

def newest_crash(since: datetime) -> dict | None:
    """The newest crash folder WARNO left after ``since``: ``{time, messages, note}``, with the game's own error texts
    shortened. Nothing else of the dump is kept, nor the error's type, which is read out of the executable
    [[crash-dump-names-the-error]]."""
    dumps = []
    for path in Path(tempfile.gettempdir()).glob(f"{DUMP_FOLDERS}/{DUMP_NAME}"):
        try:
            dumps.append((path.stat().st_mtime, path))
        except OSError:
            continue
    dumps = [d for d in dumps if d[0] >= since.timestamp()]
    if not dumps:
        return None
    when, path = max(dumps)
    found: list[str] = []
    note = ""
    try:
        for error in crashdump.in_flight(crashdump.Minidump(path.read_bytes())):
            found += [m for m in error.messages if m not in found]
        if not found:
            note = "The dump holds no error text of the game's: the crash itself is the first fault."
    except (OSError, crashdump.DumpError, struct.error) as exc:
        note = f"The dump does not read ({type(exc).__name__})."
    scrub = scrubber()
    return {"time": datetime.fromtimestamp(when, UTC).isoformat(timespec="seconds"), "note": note,
            "messages": [scrub(m)[:MESSAGE_MAX] for m in found[:MESSAGES_MAX]]}


def collect(trial: dict, mod_dir: Path) -> list[dict]:
    """What the launch-triage steps find that a program can take: ``{id, ok, message, records, where}``. ``ok`` is
    null for what is only worth knowing."""
    out: list[dict] = []

    def add(id_: str, ok: bool | None, message: str, *records: str, where: str | None = None) -> None:
        out.append({"id": id_, "ok": ok, "message": message, "records": list(records), "where": where})

    steps = trial["steps"]
    report, placed = steps["debrief"] or {}, steps["install"] or {}
    crash = newest_crash(datetime.fromisoformat((placed or steps["build"])["at"]))
    if crash is None:
        add("crash", True, "WARNO left no crash folder since this build.")
    else:
        for message in crash["messages"]:
            add("crash", False, f"The game's own error in the crash of {crash['time']}: {message}",
                "crash-dump-names-the-error", "crash-box-hides-the-error")
        if crash["note"]:
            add("crash", False, f"WARNO crashed at {crash['time']}. {crash['note']}", "crash-dump-names-the-error")
    if report.get("error_text"):
        add("error-text", False, f"The error box read: {report['error_text']}", "crash-box-hides-the-error")

    root = install.mod_root()
    installed = root / mod_dir.name
    if not installed.is_dir():
        add("installed", False, f"The mod folder {mod_dir.name} is not installed.", "operation-menu-registration")
    else:
        active = mods.activated_mods(root) or []
        on = mod_dir.name in active or (mods.mod_id(installed) or "-") in active
        if on:
            add("installed", True, "The mod is installed and switched on.")
        else:
            add("installed", False, "The mod is installed but not switched on. WARNO switches mods off itself after "
                "some failed launches.", "gameplay-mod-relaunch")
        if placed.get("files"):
            same = hashes(installed) == {f["path"]: f["sha256"] for f in placed["files"]}
            add("installed-files", same, "Every installed file is the one this trial installed." if same else
                "The installed files are not the ones this trial installed: what was played may be another build.")
        for entry in active:
            folder = mods.find_mod(entry, root, paths.workshop_dir())
            if folder is not None and (folder / mods.CONFIG).is_file() and install.is_gameplay(folder):
                add("gameplay-mod", False, f"A Gameplay mod is switched on ({mods.mod_name(folder)}): no Operation "
                    "starts beside one.", "gameplay-mod-relaunch")
    try:
        for row in coinstall(None if installed.is_dir() else mod_dir)[1]:
            if row["ok"]:
                add("active-mods", True, row["message"])
            elif row["ok"] is False:
                add("active-mods", False, row["message"], "check-against-every-active-mod",
                    "txn-tag-config-hash" if "tag" in row["message"] else "content-identity-unique")
    except (OSError, subprocess.SubprocessError) as exc:
        add("active-mods", None, f"The check beside the other active mods did not run ({type(exc).__name__}).")

    build = gamebuild.installed_build()
    if build != trial["game_build"]:
        add("game-build", False, f"The game is now version {build}; this trial was built for {trial['game_build']}. "
            "Build again.", "txn-tag-config-hash")
    elif not trial["verified"]:
        add("game-build", None, f"The kit has not been verified on game version {build}: a passing gate says less.")
    for row in steps["build"]["log"]:
        if "REVIEW PENDING" in row["message"]:
            add("review-pending", None, row["message"])

    sheet = {line["id"]: line for line in trial["sheet"]["lines"]}
    for answer in report.get("lines", []):
        if answer["seen"] in ("not_seen", "wrong"):
            line = sheet[answer["id"]]
            add(f"line:{answer['id']}", False, f"{line['title']}: {answer['seen'].replace('_', ' ')}. Expected: "
                f"{line['watch']}" + (f" The modder: {answer['note']}" if answer["note"] else ""),
                *re.findall(r"\[\[([a-z0-9-]+)\]\]", " ".join(line["readings"])), where=line["where"])
    return out


def matching_records(findings: list[dict], search: Callable[[str], list[dict]]) -> list[dict]:
    """The knowledge records for what went wrong: those a finding names, then the best matches of each finding's words,
    the crash's and the error box's first."""
    wrong = sorted((f for f in findings if f["ok"] is False), key=lambda f: f["id"] not in ("crash", "error-text"))
    matches = [search(f["message"]) for f in wrong]
    by_id = {r["id"]: r for rows in matches for r in rows}
    found: dict[str, dict] = {}
    for id_ in dict.fromkeys(r for f in wrong for r in f["records"]):
        row = by_id.get(id_) or next((r for r in search(id_.replace("-", " ")) if r["id"] == id_), None)
        if row:
            found[id_] = row
    most = max(RECORDS_MAX, len(found))
    for rank in range(max(map(len, matches), default=0)):
        for rows in matches:
            if rank < len(rows) and len(found) < most:
                found.setdefault(rows[rank]["id"], rows[rank])
    return list(found.values())


# --------------------------------------------------------------------------- the loop

class Pipeline:
    """The trials of every Operation of ``studio`` (``modkit.studio.server.Studio``)."""

    def __init__(self, studio: Any):
        self.studio = studio
        self._running: dict[str, dict] = {}
        self._guard = threading.Lock()
        # The good builds this process made and gated, by Operation: {n, mod_folder, fingerprint}. Held here and nowhere
        # else, because the only proof that a mod folder was built and gated is that this studio did it: a trial's file is
        # in the Operation's own folder, which anything that edits the Operation, or a folder from someone else, can write.
        self._good: dict[str, dict] = {}

    @contextmanager
    def _step(self, op_id: str, step: str):
        """One step at a time for each Operation: they take seconds to minutes, and each builds on the last."""
        workspace.op_dir(op_id)
        with self._guard:
            if busy := self._running.get(op_id):
                raise PipelineError(f"the {busy['step']} step is still running")
            self._running[op_id] = {"step": step, "since": now()}
        try:
            yield
        finally:
            with self._guard:
                del self._running[op_id]

    # The files

    def numbers(self, op_id: str) -> list[int]:
        folder = workspace.op_dir(op_id) / history.TRIALS
        return sorted(int(p.stem) for p in folder.glob("*.json") if re.fullmatch(r"[1-9][0-9]*", p.stem))

    def trial(self, op_id: str, n: int) -> dict:
        try:
            return json.loads((workspace.op_dir(op_id) / history.TRIALS / f"{n}.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise PipelineError(f"no trial {n}", 404) from None
        except ValueError:
            raise PipelineError(f"the file of trial {n} does not read", 422) from None

    def current(self, op_id: str) -> dict | None:
        numbers = self.numbers(op_id)
        return self.trial(op_id, numbers[-1]) if numbers else None

    def _built(self, op_id: str) -> dict:
        trial = self.current(op_id)
        if trial is None or trial["steps"]["build"]["status"] != "ok":
            raise PipelineError("build the mod first: there is no trial with a finished build")
        return trial

    def _commit(self, op_id: str, message: str, author: str = history.HAND) -> None:
        """Commit the folder. Unless the document was edited outside the studio it does not change, so a proposal waiting
        on it stays good."""
        with self.studio.locks[op_id]:
            folder = workspace.op_dir(op_id)
            before, edited = history.head(folder), history.edited(folder, workspace.DOC_NAME)
            head = history.commit(folder, message, author)
            if not edited:
                for proposal in self.studio.proposals[op_id].values():
                    if proposal["head"] == before:
                        proposal["head"] = head

    def _write(self, op_id: str, trial: dict, message: str, author: str = history.HAND) -> None:
        """Save and commit the trial."""
        with self.studio.locks[op_id]:
            folder = workspace.op_dir(op_id)
            path = folder / history.TRIALS / f"{trial['n']}.json"
            path.parent.mkdir(exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(scrubber()(trial), ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
                           newline="\n")
            os.replace(tmp, path)
            self._commit(op_id, f"Trial {trial['n']}: {message}", author)

    def _out(self, op_id: str) -> Path:
        # Under the build folder, the only place a rebuild may delete its previous output in.
        return paths.build_root() / "studio" / op_id

    def _mod(self, op_id: str, name: str) -> Path:
        """The mod folder ``name`` in the Operation's build folder, or ``PipelineError``: a plain name, and a folder of its
        own there, not a link to one elsewhere."""
        if not isinstance(name, str) or not MOD_FOLDER.fullmatch(name):
            raise PipelineError(f"{name!r} is not a mod folder's name: letters, digits or _, a letter first")
        out = self._out(op_id)
        mod = out / name
        if any(p.is_symlink() or p.is_junction() for p in (mod, out, out.parent)):
            raise PipelineError(f"{mod} is a link, and only a folder the studio built is installed")
        root = out.resolve()
        if mod.resolve().parent != root or not root.is_relative_to(paths.build_root().resolve()):
            raise PipelineError(f"{mod} is not in the studio's build folder")
        return mod

    # The state

    def state(self, op_id: str) -> dict:
        """The whole loop, for the page to draw (Contract 4)."""
        with self.studio.locks[op_id]:
            folder = workspace.op_dir(op_id)
            head, trial = history.head(folder), self.current(op_id)
            changed = trial is not None and (history.edited(folder, workspace.DOC_NAME) or not history.same(
                folder, trial["head"], head, workspace.DOC_NAME))
            code = code_package.state(op_id, folder, self.studio.load(op_id)[0].implementation)
            if trial and code and trial.get("code"):
                changed = changed or trial["code"] != code["digest"]
            waiting = [{"id": pid, "patch": p["patch"], "summary": p["summary"], "checks": p["checks"]}
                       for pid, p in self.studio.proposals[op_id].items() if trial and p.get("trial") == trial["n"]]
            trials = [self._row(self.trial(op_id, n)) for n in reversed(self.numbers(op_id))]
        with self._guard:
            running = self._running.get(op_id)
        done = trial["steps"] if trial else dict.fromkeys(STEPS)
        built = bool(done["build"]) and done["build"]["status"] == "ok"
        steps = [{"id": name,
                  "status": "running" if running and running["step"] == name else
                            done[name]["status"] if done[name] else "todo",
                  "at": done[name]["at"] if done[name] else None,
                  "available": running is None and (name == "build" or built)} for name in STEPS]
        placed = done["install"]
        forces = done["build"] and done["build"].get("forces")      # an older trial has none
        return {"head": head, "running": running, "changed": changed, "code": code,
                "forces": forces and {**forces, "current": built and not changed}, "steps": steps, "trial": trial,
                "installed_at": str(install.mod_root() / placed["folder"]) if placed and placed["status"] == "ok"
                else None, "proposal": waiting[-1] if waiting else None, "trials": trials}

    def forces(self, op_id: str) -> dict | None:
        """Who fights in the last good build (``modkit.studio.built``), with ``n``, the trial, and ``current``: whether that
        is the Operation as it is now."""
        return self.state(op_id)["forces"]

    @staticmethod
    def _row(trial: dict) -> dict:
        steps = trial["steps"]
        return {"n": trial["n"], "started": trial["started"], "head": trial["head"], "game_build": trial["game_build"],
                "steps": {name: steps[name]["status"] if steps[name] else "todo" for name in STEPS},
                "outcome": (steps["debrief"] or {}).get("outcome")}

    def _pick(self, op_id: str, n: int | None) -> dict | None:
        return self.current(op_id) if n is None else self.trial(op_id, n)

    def report(self, op_id: str, n: int | None = None) -> dict:
        """The modder's report, each line with what the play sheet told them to look for."""
        trial = self._pick(op_id, n)
        if trial is None or not trial["steps"]["debrief"]:
            raise PipelineError("no report yet: the modder has not said how the play went", 404)
        sheet = {line["id"]: line for line in trial["sheet"]["lines"]}
        report = trial["steps"]["debrief"]
        lines = [{**line, **{k: sheet[line["id"]][k] for k in ("title", "at_s", "watch", "where")}}
                 for line in report["lines"]]
        return {"n": trial["n"], "debrief": {**report, "lines": lines}}

    def diagnostics(self, op_id: str, n: int | None = None) -> dict:
        """What was collected after the play, for whoever looks for the cause."""
        trial = self._pick(op_id, n)
        if trial is None or not trial["steps"]["diagnose"]:
            raise PipelineError("no diagnostics yet: collect them with the diagnose step", 404)
        step = trial["steps"]["diagnose"]
        return {"n": trial["n"], "head": trial["head"], "game_build": trial["game_build"],
                "verified": trial["verified"], "outcome": (trial["steps"]["debrief"] or {}).get("outcome"),
                "at": step["at"], "findings": step["findings"], "records": step["records"]}

    def called(self, unit_id: str) -> str:
        """What the game calls a unit; its id when the stock files cannot say."""
        try:
            return self.studio.stock.unit(unit_id)["name"] or unit_id
        except Exception:   # a sheet with ids is still a sheet
            return unit_id

    def sheet(self, op_id: str, n: int | None = None) -> dict:
        trial = self._pick(op_id, n)
        if trial is None or not trial["sheet"]:
            raise PipelineError("no play sheet yet: it is made with the build", 404)
        return {"n": trial["n"], "sheet": trial["sheet"], "markdown": sheet_markdown(trial["sheet"], trial, self.called)}

    # The steps

    def _stamp(self, op_id: str, head: str, game_build: str | None) -> str:
        """Record the game build in the document that was built at `head`; the version the trial is of. That is the one
        with the stamp, unless the document was edited while it was built: then it stays `head`, and the trial shows as
        changed since."""
        with self.studio.locks[op_id]:
            folder = workspace.op_dir(op_id)
            as_built = history.head(folder) == head and not any(
                history.edited(folder, name) for name in (workspace.DOC_NAME, code_package.CODE))
            self.studio.built_for(op_id, game_build)
            return history.head(folder) if as_built else head

    def _ready_code(self, op_id: str, run_code: str | None) -> dict | None:
        """The state of the Operation's code (``code_package.state``; None for a recipe), with ``snapshot``, the bytes the
        build runs, read once, and ``digest``, theirs. They are committed, and the commit is checked to hold exactly them,
        so that the version the trial names is what is built. ``PipelineError`` unless the modder agreed to run them:
        before, or with this request, whose ``run_code`` is the digest they were shown."""
        with self.studio.locks[op_id]:
            folder = workspace.op_dir(op_id)
            made = self.studio.load(op_id)[0].implementation
            code = code_package.state(op_id, folder, made)
            if code is None or code["problem"]:
                return code
            try:
                snapshot = code_package.snapshot(folder)
            except (code_package.CodeError, OSError) as exc:
                return code | {"problem": str(exc)}
            mark = code_box.seal(snapshot)
            if run_code == mark:
                code_package.approve(op_id, run_code)
            elif not code_package.approved(op_id, mark):
                raise PipelineError(
                    f"building runs this Operation's own program on your computer ({len(snapshot)} files in "
                    f"{code_package.CODE}/), and it is new or has changed since you last agreed to that: look at it, then "
                    "confirm the build")
            self._commit(op_id, "Edits made outside the studio")
            return code | {"digest": mark, "approved": True, "snapshot": snapshot,
                           "problem": code_package.uncommitted(folder, snapshot)}

    def build(self, op_id: str, run_code: str | None = None) -> dict:
        """Build the document as it is now. ``run_code``: see ``_ready_code``."""
        with self._step(op_id, "build"):
            studio, last = self.studio, self.current(op_id)
            code = self._ready_code(op_id, run_code)
            doc, head = studio.load(op_id)
            data, checks = studio.opdoc.to_json(doc), studio.checks(doc)
            if code and code["problem"] and all(c["ok"] for c in checks if c["id"] == "implementation"):
                checks = [c for c in checks if c["id"] != "implementation"] + [
                    {"id": "implementation", "ok": False, "message": code["problem"], "where": "/implementation/package"}]
            bad = [c for c in checks if not c["ok"] and not c["id"].startswith(ADVICE)]
            passed, stamp, files, mark, forces = not bad, None, [], None, None
            lines = [f"FAILED: {c['message']}" for c in bad]
            if passed:
                try:
                    done = code_package.run(code["snapshot"], code["digest"], doc, self._out(op_id)) if code else \
                        studio.compiler.build(doc, self._out(op_id))
                    passed, lines, stamp = done.ok, list(done.log), getattr(done, "game_build", None)
                except Exception as exc:   # a document that does not build is an answer, not a server fault
                    passed, lines = False, [f"FAILED: {type(exc).__name__}: {exc}"]
            if passed:
                try:
                    mod = self._mod(op_id, data["identity"]["mod_folder"])
                except PipelineError as exc:
                    passed, lines = False, [*lines, f"FAILED: {exc}"]
            if passed:
                forces = built.forces(mod, data["identity"]["scenario"])
                files, mark = [rel for rel, _ in install.mod_files(mod)], fingerprint(mod)
                head = self._stamp(op_id, head, stamp)
            game = stamp or gamebuild.installed_build()
            used = last and (last["steps"]["debrief"] or (last["steps"]["install"] or {}).get("status") == "ok")
            n = 1 if last is None else last["n"] + 1 if used else last["n"]
            # What the last good build held stays known after a build that failed.
            forces = {"n": n, **forces} if forces else last and last["steps"]["build"].get("forces")
            with self._guard:
                self._good.pop(op_id, None)
                if passed:
                    self._good[op_id] = {"n": n, "mod_folder": data["identity"]["mod_folder"], "fingerprint": mark}
            self._write(op_id, {
                "format": 1, "n": n, "started": now(), "head": head, "game_build": game,
                "verified": game in gamebuild.VERIFIED_BUILDS, "sheet": play_sheet(data) if passed else None,
                "code": code and code["digest"],
                "steps": {"build": {"status": "ok" if passed else "failed", "at": now(), "checks": checks,
                                    "log": log_rows(lines, checks), "files": files, "fingerprint": mark, "forces": forces},
                          "install": None, "debrief": None, "diagnose": None}},
                        "built" if passed else "the build failed")
        return self.state(op_id)

    def install(self, op_id: str) -> dict:
        with self._step(op_id, "install"):
            trial = self._built(op_id)
            with self._guard:
                made = self._good.get(op_id)
            # What is installed is named by what this studio built and gated, never by the trial's file.
            if made is None or made["n"] != trial["n"] or made["fingerprint"] != trial["steps"]["build"]["fingerprint"]:
                raise PipelineError("this trial's build was not made by the studio since it started: build again")
            mod = self._mod(op_id, made["mod_folder"])
            if not mod.is_dir() or fingerprint(mod) != made["fingerprint"]:
                raise PipelineError("the build folder no longer holds this trial's build: build again")
            passed, gates = coinstall(mod)
            done = install_mod(mod, trial["sheet"]["title"], self._out(op_id) / "share") if passed else \
                {"ok": False, "log": ["not installed: the check beside the mods you have on failed"]}
            ok = done.pop("ok")
            trial["steps"]["install"] = {"status": "ok" if ok else "failed", "at": now(), "gates": gates, **done}
            self._write(op_id, trial, "installed" if ok else "the install failed")
        return self.state(op_id)

    def debrief(self, op_id: str, report: Debrief) -> dict:
        with self._step(op_id, "debrief"):
            trial = self._built(op_id)
            known, given = {line["id"] for line in trial["sheet"]["lines"]}, [line.id for line in report.lines]
            if unknown := sorted(set(given) - known):
                raise PipelineError(f"the play sheet has no line {', '.join(unknown)}", 422)
            if len(set(given)) != len(given):
                raise PipelineError("a play sheet line is answered twice", 422)
            data = report.model_dump()
            trial["steps"]["debrief"] = {"status": "ok", "at": now(), "outcome": outcome(data), **data}
            trial["steps"]["diagnose"] = None   # it was about the earlier report
            self._write(op_id, trial, f"reported, {outcome(data)}")
        return self.state(op_id)

    def diagnose(self, op_id: str, provider_id: str | None = None) -> dict:
        with self._step(op_id, "diagnose"):
            studio, trial, provider = self.studio, self._built(op_id), None
            if provider_id is not None:
                provider = next((p for p in studio.ai.providers.load() if p.id == provider_id), None)
                if provider is None:
                    raise PipelineError(f"no AI provider {provider_id!r}", 404)
            findings = collect(trial, self._mod(op_id, trial["sheet"]["mod_folder"]))
            trial["steps"]["diagnose"] = {
                "status": "ok", "at": now(), "findings": findings,
                "records": matching_records(findings, studio.ai.tools.search_knowledge), "provider": provider_id,
                "diagnosis": None, "error": None}
            trial = scrubber()(trial)   # the AI reads what is stored, and no more
            step, author = trial["steps"]["diagnose"], history.HAND
            if provider is not None and self._ask(op_id, trial, step, provider):
                author = f"ai:{provider_id}"
            self._write(op_id, trial, "diagnosed", author)
        return self.state(op_id)

    def _ask(self, op_id: str, trial: dict, step: dict, provider: Any) -> bool:
        """Put the trial to the AI: its diagnosis goes into ``step``, its patch waits as a proposal. Without an answer
        the findings stand, with the reason in ``error``."""
        from modkit.studio.ai import diagnose
        from modkit.studio.server import Tools
        studio = self.studio
        doc, head = studio.load(op_id)
        try:
            result = diagnose.run(doc, trial, Tools(studio, doc), provider)
        except Exception as exc:   # an adapter's network, key or format failure
            step["error"] = f"the AI did not answer: {exc or type(exc).__name__}"
            return False
        step["diagnosis"] = {"explanation": result.explanation, "suspects": result.suspects,
                             "summary": result.summary, "patch": result.patch}
        if result.patch:
            try:
                studio.opdoc.apply_patch(doc, result.patch)
            except (studio.opdoc.PatchError, ValueError) as exc:
                step["error"] = f"the proposed change does not fit the document: {exc}"
            else:   # before the trial's commit, which carries the waiting proposals to the new version
                studio.proposals[op_id][uuid.uuid4().hex] = {
                    "patch": result.patch, "summary": result.summary, "head": head, "author": f"ai:{provider.id}",
                    "trial": trial["n"], "checks": result.checks}
        return True
