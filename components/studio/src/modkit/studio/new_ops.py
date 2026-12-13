"""An agent's proposals of a new, empty Operation: a name and a map. The modder creates it, on the start screen; until
then there is nothing in the workspace.

Kept in memory, as every proposal is. An answered one stays listed for a while, so that the agent learns what became of it
and which id the Operation got.
"""
from __future__ import annotations

import threading
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from modkit.studio import workspace

WAITING_MAX, ANSWERED_MAX = 5, 20


class NewOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80, pattern=r"^[^\x00-\x1f\x7f]+$")]
    map: str
    summary: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""
    author: str = Field(pattern=r"^ai:[^\x00-\x1f\x7f]+$", max_length=80)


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
                op_id = workspace.create(row["name"], row["map"], studio.opdoc)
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
