"""Whether an agent works on the studio from another program: when one last called, and what it calls itself.

``mcp_server`` names its host in a header on every request, whatever the route; the page reads ``/api/agent/status``.
Kept in memory only: after a restart of the studio no agent has been seen.
"""
from __future__ import annotations

from datetime import UTC, datetime
from urllib.parse import quote, unquote

from fastapi import FastAPI, Request

HEADER = "X-Studio-Agent"


def header(name: str) -> dict[str, str]:
    """The header that says ``name`` is calling (percent-encoded: a header holds ASCII only)."""
    return {HEADER: quote(name[:80])}


def install(app: FastAPI) -> None:
    """Add the route, and the note taken of each agent's request. Goes in before the app's own checks of the host and
    origin, which then run first: a request they refuse is not an agent's."""
    seen: dict[str, str | None] = {"last_seen": None, "name": None}

    @app.middleware("http")
    async def note(request: Request, call_next):
        name = request.headers.get(HEADER)
        if name:
            seen.update(last_seen=datetime.now(UTC).isoformat(timespec="seconds"), name=unquote(name)[:80])
        return await call_next(request)

    @app.get("/api/agent/status")
    def status():
        return seen
