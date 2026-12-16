"""Named places: which of the names in an Operation's design have no place on the map yet, and an agent's questions about
them ("where is Village E?").

A place is a point of the document with that name as its label, so the modder answers by putting one there, as any edit
of the map. Nothing about an answer is kept here: a question is ``placed`` while such a point exists, whoever made it.
Kept, in ``places.json`` in the workspace root, are the questions themselves and the names the modder said are not on
the map.
"""
from __future__ import annotations

import json
import os
import re
import threading
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from modkit.studio import workspace

FILE_NAME = "places.json"
OPEN_MAX = 40
NAMED_MAX = 12
_lock = threading.RLock()

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60, pattern=r"\w")]

# A capitalised name after one of these words is read as a place, and so is one that holds a word of KINDS. A wrong
# guess costs the modder one press.
_BEFORE = "at|near|toward|towards|through|around|behind|past|between|into|from|to|in|on|onto|west of|east of|north of|south of"
_KINDS = ("town village hamlet hill neck bridge river stream forest wood woods farm crossroads station ridge valley pass "
          "airfield road junction factory mill quarry height heights ford castle church lake pond depot").split()
_WORD = r"[A-Z][\w'’]*(?:-\w+)*"
_RUN = re.compile(rf"\b{_WORD}(?: {_WORD})*")
_AFTER = re.compile(rf"\b(?:{_BEFORE})\s+(?:the\s+)?$", re.IGNORECASE)
_NOT = set("""nato pact warsaw soviet soviets us usa uk american americans german germans british french belgian dutch
polish west east north south western eastern bundeswehr army division corps brigade battalion easy medium hard
january february march april may june july august september october november december monday tuesday wednesday thursday
friday saturday sunday operation operations phase total major minor victory defeat i
english chinese simplified russian front ai uaz brdm fob pivads""".split())
_KIT = re.compile(r".*\d|[A-Z]{2,}-[A-Z]+$")      # "BMP-2", "T-80U", "MT-LB": what is in it, not where


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Asked(_Model):
    name: Name
    why: str = Field("", max_length=400)


class Questions(_Model):
    places: list[Asked] = Field(min_length=1, max_length=20)
    author: str = Field(pattern=r"^ai:[^\x00-\x1f\x7f]+$", max_length=80)


class Dismissed(_Model):
    name: Name


def key(name: str) -> str:
    """What two spellings of one place have in common: "the Neck Mid", "NECK_MID"."""
    return re.sub(r"[\W_]+", " ", name).strip().casefold().removeprefix("the ")


def find(doc: Any, name: str) -> Any | None:
    """The point that is the place ``name``: by its label, else by its id."""
    wanted = key(name)
    return next((p for p in doc.points if key(p.label) == wanted), None) \
        or next((p for p in doc.points if key(p.id) == wanted), None)


# --------------------------------------------------------------------------- the names in the design

def _prose(node: Any) -> list[str]:
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [t for k, v in node.items() if k not in ("id", "phases") for t in _prose(v)]
    return [t for v in node for t in _prose(v)] if isinstance(node, list) else []


def names_in(text: str) -> list[str]:
    """The names in ``text`` that read as places."""
    out = []
    for m in _RUN.finditer(text):
        words = m[0].split()
        if words[0] == "The":
            words = words[1:]
        elif len(words) > 2 and re.search(r"(?:^|[.!?:;]\s+|\n\s*)$", text[:m.start()]):
            words = words[1:]       # "Hold Town NE": a sentence's first word has a capital of its own
        known = [w for w in words if w.lower() not in _NOT and not _KIT.match(w)]
        is_kind = len(words) > 1 and any(w.lower() in _KINDS for w in words)
        if words and known and len(words) <= 4 and (is_kind or _AFTER.search(text[:m.start()])):
            out.append(" ".join(words))
    return out


def unplaced(op_id: str, doc: Any) -> list[str]:
    """The places the brief, the phases, the objectives and the endings name that have no point, each once. A name of a
    zone counts as placed, and so does one the modder said is not on this map."""
    data = [part.model_dump(mode="json") for part in (doc.brief, *doc.phases, *doc.objectives, *doc.endings)]
    with _lock:
        settled = {key(n) for n in _load().get(op_id, {}).get("not_here", [])}
    settled |= {key(z.label or z.id) for z in doc.zones} | {key(doc.identity.name), key(doc.map.stock)}
    found: dict[str, str] = {}
    for text in _prose(data):
        for name in names_in(text):
            if key(name) not in settled and find(doc, name) is None:
                found.setdefault(key(name), name)
    return list(found.values())[:NAMED_MAX]


# --------------------------------------------------------------------------- the file

def _load() -> dict[str, dict]:
    path = workspace.root() / FILE_NAME
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise workspace.WorkspaceError(f"{FILE_NAME} in the workspace folder does not read; mend or remove it") from exc
    return data if isinstance(data, dict) else {}


def _save(data: dict[str, dict]) -> None:
    path = workspace.root() / FILE_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def state(op_id: str, doc: Any) -> dict:
    """``{questions, unplaced}``. A question is ``{id, name, why, author, status, at}``: ``open``, ``placed`` (with where
    it is now) or ``not_here``."""
    with _lock:
        mine = _load().get(op_id, {})
    gone = {key(n) for n in mine.get("not_here", [])}
    questions = []
    for q in mine.get("questions", []):
        point = find(doc, q["name"])
        status = "placed" if point else "not_here" if key(q["name"]) in gone else "open"
        questions.append({**q, "status": status, "at": list(point.at) if point else None})
    asked = {key(q["name"]) for q in questions}
    return {"questions": questions, "unplaced": [n for n in unplaced(op_id, doc) if key(n) not in asked]}


def ask(op_id: str, doc: Any, body: Questions) -> dict:
    """The questions of ``body`` as they stand. A place that is asked for again is the same question, opened again when
    the modder had said it is not on the map."""
    with _lock:
        data = _load()
        mine = data.setdefault(op_id, {})
        questions = mine.setdefault("questions", [])
        wanted = {key(p.name) for p in body.places}
        mine["not_here"] = [n for n in mine.get("not_here", []) if key(n) not in wanted]
        for place in body.places:
            if not any(key(q["name"]) == key(place.name) for q in questions):
                questions.append({"id": uuid.uuid4().hex, "name": place.name, "why": place.why.strip(), "author": body.author})
        if sum(find(doc, q["name"]) is None for q in questions) > OPEN_MAX:
            raise HTTPException(422, f"more than {OPEN_MAX} places would be open: wait for the modder to answer some")
        _save(data)
        return {"questions": [q for q in state(op_id, doc)["questions"] if key(q["name"]) in wanted]}


def dismiss(op_id: str, name: str) -> None:
    """The modder says that ``name`` is no place on this map."""
    with _lock:
        data = _load()
        gone = data.setdefault(op_id, {}).setdefault("not_here", [])
        if key(name) not in map(key, gone):
            gone.append(name)
            _save(data)


def forget(op_id: str) -> None:
    """Drop what is kept of a deleted Operation: a later one may get the same id."""
    with _lock:
        data = _load()
        if data.pop(op_id, None) is not None:
            _save(data)


def router(studio: Any) -> APIRouter:
    """The routes, over the server's ``Studio``."""
    routes = APIRouter(prefix="/api/ops/{op_id}/places")

    @routes.get("")
    def get(op_id: str):
        return state(op_id, studio.load(op_id)[0])

    @routes.post("")
    def put(op_id: str, body: Questions):
        return ask(op_id, studio.load(op_id)[0], body)

    @routes.post("/not-here")
    def not_here(op_id: str, body: Dismissed):
        workspace.op_dir(op_id)
        dismiss(op_id, body.name)
        return state(op_id, studio.load(op_id)[0])

    return routes
