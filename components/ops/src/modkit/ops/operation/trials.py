"""The trials of an Operation folder: each build that was played, in ``trials/<n>.json``, with the modder's report of the
play, and the knowledge record a report becomes.

A trial is one build and what was done with it: ``{format, n, started, head, game_build, verified, sheet, code, steps}``,
its ``steps`` the ``build``, ``install``, ``debrief`` and ``diagnose`` of the Studio's loop (``modkit.studio.pipeline``,
which makes them). Here is what needs no web server:

* the report (``Debrief``, ``LineReport``) and its ``outcome`` in one word;
* the files: ``numbers``, ``read``, ``write``;
* ``record_draft``: a trial record in ``warno-record-finding``'s form, which the modder edits and keeps;
* ``plain``: a text without drive paths or memory addresses, as a record and a trial file may hold it.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

FOLDER = "trials"           # in the Operation's folder
RECORDS = "knowledge"       # where a project keeps its own records (``modkit.core.knowledge``): its ``trials/`` folder
BUILD_CHARS = 12            # of a build's fingerprint, as the record's ``build``
SAID_MAX = 300              # of the modder's own words, in a record's body
SHORT = 3                   # line titles named in a record's body, of each answer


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


# --------------------------------------------------------------------------- what may be kept

def plain(value: Any) -> Any:
    """JSON data with every drive path cut to ``<path>`` and every memory address to ``<address>``. The Studio first
    names the folders it knows (``modkit.studio.pipeline.scrubber``)."""
    if isinstance(value, list):
        return [plain(v) for v in value]
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if not isinstance(value, str):
        return value
    value = re.sub(r"\b[A-Za-z]:[\\/][^\s'\"<>|*?]*", "<path>", value)
    return re.sub(r"\b0x[0-9A-Fa-f]{5,}\b", "<address>", value)


# --------------------------------------------------------------------------- the files

def numbers(folder: Path) -> list[int]:
    """The trials of the Operation in ``folder``, in order."""
    return sorted(int(p.stem) for p in (Path(folder) / FOLDER).glob("*.json") if re.fullmatch(r"[1-9][0-9]*", p.stem))


def read(folder: Path, n: int) -> dict:
    """Trial ``n`` of the Operation in ``folder``: ``FileNotFoundError`` when there is none, ``ValueError`` when its file
    does not read."""
    return json.loads((Path(folder) / FOLDER / f"{n}.json").read_text(encoding="utf-8"))


def write(folder: Path, trial: dict) -> Path:
    """Save ``trial`` as it is given (the Studio scrubs it first), whole or not at all."""
    path = Path(folder) / FOLDER / f"{trial['n']}.json"
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(trial, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, path)
    return path


# --------------------------------------------------------------------------- the record of a play

# outcome -> (the record's kind, its outcome, its result)
_RECORDED = {
    "menu": ("launch", "fail", "WARNO did not reach its menu with the mod on"),
    "load": ("launch", "fail", "the Operation did not load"),
    "stopped": ("play", "fail", "it loaded and stopped before its end"),
    "trouble": ("play", "mixed", "played, with something missing or wrong"),
    "clean": ("play", "pass", "played to its end as the play sheet said"),
    "unclear": ("play", "mixed", "played; the report does not say whether to its end"),
}
FILL_MECHANISMS = ("# Fill mechanisms with the records this play touched, and update each one "
                   "(warno-record-finding, step 2).")


def slug(name: str) -> str:
    """A name as the lower-case kebab-case words of a record's ID."""
    words = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower())
    return words.strip("-")[:40].strip("-") or "operation"


def _scalar(text: str) -> str:
    """A front-matter value (``modkit.core.knowledge.frontmatter``): plain when it reads back as itself, else quoted."""
    if text and text == text.strip() and text[0] not in "[\"'-#" and text.isprintable():
        return text
    escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("\r\n", "\n").replace("\n", "\\n")
    return '"' + escaped.replace("\t", "\\t") + '"'


def _date(trial: dict) -> str:
    steps = trial["steps"]
    for step in (steps.get("debrief"), steps.get("build")):
        if step and re.match(r"\d{4}-\d{2}-\d{2}", str(step.get("at", ""))):
            return step["at"][:10]
    return datetime.now(UTC).date().isoformat()


def record_id(trial: dict, op_slug: str) -> str:
    """``<date of the report>-<op_slug>-trial<n>``."""
    return f"{_date(trial)}-{slug(op_slug)}-trial{trial['n']}"


def _mechanisms(trial: dict) -> tuple[list[str], list[str]]:
    """(the mechanisms a failing finding of the diagnosis names, the other records it matched)."""
    diagnosis = trial["steps"].get("diagnose") or {}
    records = diagnosis.get("records") or []
    named = {r for f in diagnosis.get("findings") or [] if f.get("ok") is False for r in f.get("records") or []}
    mechanisms = [r["id"] for r in records if r.get("kind") == "mechanism" and r["id"] in named]
    return mechanisms, [r["id"] for r in records if r["id"] not in mechanisms]


def _titles(lines: list[dict]) -> str:
    named = ", ".join(line["title"] for line in lines[:SHORT])
    return named + (f" and {len(lines) - SHORT} more" if len(lines) > SHORT else "")


def record_draft(trial: dict, doc: Any, op_slug: str | None = None) -> str:
    """The trial's record as ``warno-record-finding`` writes one, for the modder to read, mend and keep: the play's kind
    (``launch`` when the game or the Operation did not load, else ``play``), the build's fingerprint as its ``build``,
    the outcome from the report, the error box's text as its ``symptom``, word for word, and the mechanisms that the
    diagnosis's failing findings name (none without a diagnosis: a comment then says to fill them). ``doc`` is the
    Operation's document (``modkit.ops.operation.doc``); ``op_slug`` names it in the ID, by default its name.
    ``ValueError`` when the trial has no report yet."""
    report = trial["steps"].get("debrief")
    if not report:
        raise ValueError(f"trial {trial['n']} has no report yet: the modder says how the play went first")
    said = outcome(report)
    kind, result_of, result = _RECORDED[said]
    build = trial["steps"]["build"]
    mark = (build.get("fingerprint") or trial.get("head") or "unknown")[:BUILD_CHARS]
    mechanisms, others = _mechanisms(trial)
    name = doc.identity.name
    sheet = {line["id"]: line for line in (trial.get("sheet") or {}).get("lines", [])}
    answers = {seen: [{**sheet.get(a["id"], {"title": a["id"]}), **a} for a in report["lines"] if a["seen"] == seen]
               for seen in ("seen", "not_seen", "wrong")}
    if said == "trouble" and not answers["not_seen"] and not answers["wrong"]:
        result = "played, with an error box"
    front = ["---", f"id: {record_id(trial, op_slug or name)}", f"kind: {kind}", f"build: {_scalar(mark)}",
             f"game_version: {_scalar(str(trial.get('game_build') or 'unknown'))}",
             f"mechanisms: [{', '.join(mechanisms)}]"]
    if not mechanisms:
        front.append(FILL_MECHANISMS)
    if others:
        front.append(f"# The diagnosis also matched: {', '.join(others)}")
    front.append(f"outcome: {result_of}")
    if report.get("error_text"):
        front.append(f"symptom: {_scalar(report['error_text'])}")
    front += [f"result: {_scalar(result[0].upper() + result[1:])}", "---"]
    # An Operation's name often starts with the word already: "Operation Twin Strike", not "the Operation Operation ...".
    called = name if name.split(" ", 1)[0].casefold() == "operation" else f"the Operation {name}"
    body = [f"Trial {trial['n']} of {called} (mod folder {doc.identity.mod_folder}), built for game version "
            f"{trial.get('game_build') or 'unknown'}" + ("" if trial.get("verified") else ", which the kit has not "
                                                         "verified") + ", played by the modder."]
    counts = [f"{len(answers[s])} {s.replace('_', ' ')}" for s in ("seen", "not_seen", "wrong") if answers[s]]
    if counts:
        body.append(f"Of the play sheet's {len(sheet) or len(report['lines'])} lines: {', '.join(counts)}"
                    + "".join(f"; {s.replace('_', ' ')}: {_titles(answers[s])}" for s in ("not_seen", "wrong")
                              if answers[s]) + ".")
    else:
        body.append("No line of the play sheet was answered.")
    if report.get("text"):
        words = " ".join(report["text"].split())
        body.append(f"The modder: {words[:SAID_MAX]}" + ("…" if len(words) > SAID_MAX else ""))
    return plain("\n".join(front) + "\n" + "\n".join(body) + "\n")
