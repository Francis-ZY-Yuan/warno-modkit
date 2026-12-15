"""An agent's proposals of a new Operation: a name and a map, for an empty one, or a worked example of the toolkit's
(``modkit.ops.operation.examples``) to copy. The modder creates it, on the start screen; until then there is nothing in
the workspace.

The worked examples are listed here too, and the start screen opens a copy of one (``/api/examples/<id>/copy``): only the
page may, as only the page accepts a proposal (``access``). A copy is the example's document and its ``code/``; that code
is not agreed to by copying it, and the first build asks for consent as for any code (``code_package``).

Kept in memory, as every proposal is. An answered one stays listed for a while, so that the agent learns what became of it
and which id the Operation got.
"""
from __future__ import annotations

import threading
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from modkit.ops.operation import examples
from modkit.studio import workspace

WAITING_MAX, ANSWERED_MAX = 5, 20


class NewOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80, pattern=r"^[^\x00-\x1f\x7f]+$")]
    map: str
    summary: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""
    author: str = Field(pattern=r"^ai:[^\x00-\x1f\x7f]+$", max_length=80)
    example: str | None = Field(default=None, max_length=80)    # a worked example's id: a copy of it, not an empty one


def copy_example(example_id: str, name: str | None = None) -> str:
    """A copy of the worked example ``example_id`` in the workspace, named ``name`` (the example's own when None);
    returns its id. LookupError for no such example, ValueError for one that cannot be copied."""
    doc, files = examples.files(example_id)
    name = name or doc.identity.name
    return workspace.create_from(name, files, f"Create {' '.join(name.split())} from the example {example_id}")


def _example(example_id: str) -> dict:
    found = next((row for row in examples.listed() if row["id"] == example_id), None)
    if found is None:
        raise HTTPException(404, f"there is no worked example {example_id!r}")
    return found


def router(studio: Any) -> APIRouter:
    """The routes, over the server's ``Studio``."""
    routes = APIRouter(prefix="/api/proposed-ops")
    rows: dict[str, dict] = {}
    lock = threading.Lock()

    def waiting(pid: str) -> dict:
        row = rows.get(pid)
        if row is None or row["status"] != "waiting":
            raise HTTPException(404, "that proposal is no longer waiting")
        return row

    @routes.get("")
    def proposed() -> list[dict]:
        with lock:
            return [dict(row) for row in rows.values()]

    @routes.post("")
    def propose(body: NewOperation) -> dict:
        known = sorted(studio.opdoc.stock_maps())
        if body.map not in known:
            raise HTTPException(422, f"unknown map {body.map!r} (known: {', '.join(known)})")
        if body.example is not None and _example(body.example)["map"] != body.map:
            raise HTTPException(422, f"the example {body.example!r} is on the map {_example(body.example)['map']!r}")
        with lock:
            if sum(r["status"] == "waiting" for r in rows.values()) >= WAITING_MAX:
                raise HTTPException(409, "the modder has not answered the new Operations proposed before this one")
            for old in [pid for pid, r in rows.items() if r["status"] != "waiting"][:-ANSWERED_MAX]:
                del rows[old]
            pid = uuid.uuid4().hex
            rows[pid] = {"id": pid, **body.model_dump(), "status": "waiting", "op": None}
            return dict(rows[pid])

    @routes.post("/{pid}/accept")
    def accept(pid: str) -> dict:
        with lock:
            row = waiting(pid)
            try:
                op_id = copy_example(row["example"], row["name"]) if row.get("example") \
                    else workspace.create(row["name"], row["map"], studio.opdoc)
            except (ValueError, LookupError) as exc:
                raise HTTPException(422, str(exc)) from exc
            row.update(status="created", op=op_id)
        return studio.view(op_id)

    @routes.delete("/{pid}")
    def discard(pid: str) -> dict:
        with lock:
            waiting(pid)["status"] = "discarded"
        return {"ok": True}

    return routes


def examples_router(studio: Any) -> APIRouter:
    """The worked examples, and a copy of one in the workspace."""
    routes = APIRouter(prefix="/api/examples")

    @routes.get("")
    def listed() -> list[dict]:
        return examples.listed()

    @routes.post("/{example_id}/copy")
    def copy(example_id: str) -> dict:
        _example(example_id)
        try:
            op_id = copy_example(example_id)
        except (ValueError, LookupError) as exc:
            raise HTTPException(422, str(exc)) from exc
        return studio.view(op_id)

    return routes
