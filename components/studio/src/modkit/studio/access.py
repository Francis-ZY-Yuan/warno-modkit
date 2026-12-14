"""Who may call the studio's HTTP API, and with what (Contract 3, "Access").

The server listens on 127.0.0.1, which every program and every user of the computer can reach, and which a web page in
the modder's browser can send requests to. So:

* Every request must name the studio as its host: 127.0.0.1 or localhost, on the studio's own port. A page of another
  site that renames itself to this computer's address (DNS rebinding) still names its own host, and is refused.
* A request to ``/api`` whose ``Origin`` or ``Referer`` is not the studio's, or that the browser marks as sent by another
  site (``Sec-Fetch-Site``), is refused.
* Every request to ``/api`` carries a key made at each start, in the header ``X-Studio-Key`` (``Keys``), compared in
  constant time. A web page of another site cannot add that header without the server's leave, which it never gives,
  and cannot read the key; another user of the computer cannot read it either. There are two keys:

  - the **page's**, which reaches the browser only in the address the studio opens and prints at start
    (``/?key=...``): it may do everything the page does. Only it applies a proposal, agrees to run code, builds and
    installs.
  - the **agent's**, written to a file that only this user may read (``key_file``), for ``mcp_server``. It reads,
    proposes, asks and replies (``AGENT_MAY``), and is told no consent digest.

Without a key: the stock pictures, which an ``<img>`` loads and which hold nothing of the modder's, and the authoring
page, which opens in a tab of its own, with a ticket good for one load that the page gets with its key.

This keeps out web pages and the other users of the computer. It does not keep out a program that runs as the same
user: that can read the page's key from the browser's files or memory and the agent's from its file.
"""
from __future__ import annotations

import hmac
import os
import re
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse

HEADER = "X-Studio-Key"
PAGE, AGENT = "page", "agent"
NAMES = ("127.0.0.1", "localhost")
TICKET_S = 60.0
FOLDER = "modkit-studio-access"     # not the confined build's folder: nothing of the build is ever given this one

# GET, without a key: pictures read from the stock files.
OPEN = re.compile(r"/api/maps/[^/]+/picture|/api/units/[^/]+/image")
AUTHORING = re.compile(r"/api/ops/[^/]+/authoring-page")
# What an agent may do besides reading: propose, check a patch, ask for places, propose an Operation, reply to a
# comment and resolve it. Never apply, build, install, debrief, diagnose, edit, restore, rename or delete.
AGENT_MAY = [(method, re.compile(path)) for method, path in (
    ("POST", r"/api/ops/[^/]+/ai/proposals"),
    ("POST", r"/api/ops/[^/]+/ai/checks"),
    ("POST", r"/api/ops/[^/]+/places"),
    ("POST", r"/api/proposed-ops"),
    ("POST", r"/api/comments/[^/]+/replies"),
    ("PATCH", r"/api/comments/[^/]+"),
)]
READS = {"GET", "HEAD"}


class Keys:
    """The keys of one start of the studio on ``port``."""

    def __init__(self, port: int):
        self.port = port
        self.page = secrets.token_urlsafe(32)
        self.agent = secrets.token_urlsafe(32)
        self._tickets: dict[str, tuple[str, float]] = {}
        self._lock = threading.Lock()

    def hosts(self) -> set[str]:
        names = {f"{name}:{self.port}" for name in NAMES}
        return names | set(NAMES) if self.port == 80 else names

    def scope(self, given: str | None) -> str | None:
        """Whose key ``given`` is: ``PAGE``, ``AGENT``, or None."""
        if not given:
            return None
        found = given.encode()
        # Both compared, whichever it is: the time taken says nothing about either.
        page, agent = hmac.compare_digest(found, self.page.encode()), hmac.compare_digest(found, self.agent.encode())
        return PAGE if page else AGENT if agent else None

    def ticket(self, path: str) -> str:
        """A ticket that loads ``path`` once, within ``TICKET_S`` seconds."""
        made = secrets.token_urlsafe(24)
        with self._lock:
            now = time.monotonic()
            self._tickets = {k: v for k, v in self._tickets.items() if v[1] > now}
            self._tickets[made] = (path, now + TICKET_S)
        return made

    def redeem(self, path: str, given: str | None) -> bool:
        if not given:
            return False
        with self._lock:
            found = next((k for k in self._tickets if hmac.compare_digest(k.encode(), given.encode())), None)
            held = found and self._tickets.pop(found)
        return bool(held) and held[0] == path and held[1] > time.monotonic()


def scope(request: Request) -> str:
    """Whose request this is; set by the check of ``install`` before any route runs."""
    return getattr(request.state, "access", PAGE)


def _refuse(status: int, error: str) -> JSONResponse:
    return JSONResponse({"error": error}, status)


def check(keys: Keys, request: Request) -> JSONResponse | str:
    """The refusal of ``request``, or whose it is."""
    host = request.headers.get("host")
    if host not in keys.hosts():
        return _refuse(400, "this server answers only to its own address on this computer")
    path = request.url.path
    origin = request.headers.get("origin")
    if origin is not None and origin != f"http://{host}":
        return _refuse(403, "requests from other sites are refused")
    if not path.startswith("/api/") and path != "/api":
        return PAGE     # the page's own files: nothing in them is the modder's
    referer = request.headers.get("referer")
    if referer is not None and (urlsplit(referer).scheme, urlsplit(referer).netloc) != ("http", host):
        return _refuse(403, "requests from other sites are refused")
    if request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        return _refuse(403, "requests from other sites are refused")
    method = request.method
    if method in READS and OPEN.fullmatch(path):
        return PAGE
    if method in READS and AUTHORING.fullmatch(path) and keys.redeem(path, request.query_params.get("ticket")):
        return PAGE
    who = keys.scope(request.headers.get(HEADER))
    if who is None:
        return _refuse(401, "no valid key: open the address WARNO Studio printed when it started (it changes at "
                            "each start); an agent reaches the studio through its MCP server")
    if who == AGENT and method not in READS and not any(m == method and p.fullmatch(path) for m, p in AGENT_MAY):
        return _refuse(403, "an agent may read, propose, ask and reply; only the modder, on the page, applies, "
                            "builds, installs or agrees to run code")
    return who


def install(app, keys: Keys) -> None:
    """Check every request of ``app`` (the last middleware added, so the first that runs)."""
    app.state.keys = keys

    @app.middleware("http")
    async def access(request: Request, call_next):
        who = check(keys, request)
        if isinstance(who, JSONResponse):
            return who
        request.state.access = who
        return await call_next(request)


# What the agent is not told

def without_digest(state: dict) -> dict:
    """A pipeline state (Contract 4) without the consent digest of the code, nor that of the code a trial ran. It is no
    secret: anyone who reads the code can compute it. It is left out because it is what the page sends to agree."""
    out = dict(state)
    if isinstance(out.get("code"), dict):
        out["code"] = {k: v for k, v in out["code"].items() if k != "digest"}
    elif "code" in out and "steps" in out and "n" in out:    # a trial
        out.pop("code")
    if isinstance(out.get("trial"), dict):
        out["trial"] = {k: v for k, v in out["trial"].items() if k != "code"}
    return out


# The agent's key on disk

def key_file(port: int) -> Path:
    """Where the studio on ``port`` leaves the agent's key: in this user's own application data."""
    if os.name == "nt":
        if not (local := os.environ.get("LOCALAPPDATA")):
            raise OSError("the environment does not say where this user's application data is")
        base = Path(local)
    else:
        base = Path(os.environ.get("XDG_RUNTIME_DIR") or Path.home() / ".local" / "state")
    return base / FOLDER / f"agent-{port}.key"


def write_agent_key(keys: Keys) -> Path:
    """Write the agent's key where only this user may read it (the folder's permissions are the user's own on Windows;
    0700 and 0600 elsewhere)."""
    path = key_file(keys.port)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as f:
        f.write(keys.agent)
    return path


def read_agent_key(port: int) -> str | None:
    try:
        return key_file(port).read_text(encoding="ascii").strip() or None
    except OSError:
        return None


def remove_agent_key(keys: Keys) -> None:
    """At the end of the studio: the key is no use after it, and is taken away only if it is still this start's."""
    if read_agent_key(keys.port) == keys.agent:
        key_file(keys.port).unlink(missing_ok=True)
