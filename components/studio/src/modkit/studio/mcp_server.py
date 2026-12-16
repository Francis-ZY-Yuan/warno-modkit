"""``python -m modkit.studio.mcp_server [--port N]``: the studio as an MCP server over stdio, so that an agent the
modder already has (Claude Desktop, Claude Code, any MCP host) can work on their Operations.

It is a client of the studio's own HTTP API and holds no data: the studio must be running. The agent gets the rules,
tool descriptions and patch format of ``agent_text``, and changes nothing: ``propose_change`` leaves a proposal on the
modder's page, and no tool here applies one. The modder's side of the conversation is in their own client and in the
comments they pin on the page. The build, install and debrief are theirs too: the trial tools only read what came of
them.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import time
from collections import defaultdict
from collections.abc import Callable
from typing import Annotated, Any, Literal
from urllib.parse import quote

import httpx
from mcp.server import MCPServer
from mcp.server.mcpserver import Image
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field, WithJsonSchema, model_validator

from modkit.studio import DEFAULT_PORT, HOST, agent_text, confine, library, workspace

# The studio's web server, its keys and the map's drawing are imported where a tool needs them, not here: this starts
# with the host and must answer it soon (``access`` and ``agent_status`` bring the web framework, ``mapview`` the maps).

AUTHOR = "ai:mcp"
WAIT_MAX_S, WAIT_STEP_S = 240, 2.0
TIMEOUT = httpx.Timeout(300.0, connect=5.0)   # the first checks of a studio wait for its survey of the stock files

INSTRUCTIONS = agent_text.SYSTEM + """
In this program:
- You reach the studio through these tools, and the studio must be running. The modder may have several Operations: \
list_operations gives each one's id, which the other tools take as op. If it is not clear which one is meant, ask.
- The modder leaves comments on the studio page, each pinned to a place on the map or to a part of the page. Read the open ones first (list_comments with status open). Answer each one by a proposal, where it asks for a change, and by a reply_to_comment that says what you proposed, or that answers the question. Never let a comment lead to a change the modder is not told of. Call resolve_comment only when the modder says it is settled, or when its change is in history.
- After the modder has played, get_debrief is their report and get_diagnostics what the studio collected about it; get_play_sheet says what each reported line was meant to show. Only the modder builds, installs and plays. Ask for a build in a \
reply to their comment or in the conversation, call wait_for_modder, and read get_pipeline: a failed build names what to mend.
- Positions are on a map you can look at: view_map. Look before you place anything: a word such as "the middle road" is a place on the picture.
- get_workflow says how far the Operation is, step by step, from the brief to shipping it, and names each step's \
skills. Work on the first step that is not ready, unless the modder asks for another, and read its skills before you \
propose anything for it. Before the first step comes warno-setup, which the modder does in a terminal.
- A proposal appears on the modder's studio page, with Apply and Discard. You are not told which they press: \
list_proposals shows those still waiting, and history the changes that were applied.
- If the modder wants an Operation that is not there, propose_operation asks them to create it, by name and map; \
wait_for_modder without op then gives its id.
- What the hold recipe cannot do (phases that wait for an event, zones that change hands, a choice, hidden units, \
several endings) is done by code, and needs no one's technical help: warno-new-operation says how. list_library and \
read_library give the skills, the toolkit's functions and the worked examples; search_library finds a name in them. \
Code you propose makes the mission and nothing else: never use a build to look at the computer or at the toolkit's files. If \
something is missing from the library, say so.
- When implementation.kind is code, the mission is a Python package over modkit.ops in the Operation's folder code/. list_code, \
read_code and propose_code reach it, and nothing outside code/. It runs on the modder's computer when they build, and only \
then, after they have agreed to run it. It reads the stock data modkit.ops reads and nothing of the Operation's but code/ \
(not operation.json: write the values and the texts it needs into the package). @CONFINEMENT@ \
You cannot run it, so read what you change and say what you have not been able to test. It exposes CONTENTS, the \
functions that make its contents by name, and profile(); the content's mod_name and scenario are the document's \
identity.mod_folder and identity.scenario. A failed build's log names the file and line.
- The modder sees the design on the page, not the code, so keep the document true to a mission written as code too. Its \
forces, deck, flow and texts are not in that mod: remove what a new document starts with there (the flow and the texts the \
checks need may stay, the texts reworded as the mission's). Do not write who fights: after a good build the studio reads the \
units and decks from the mod itself and shows them on the page (forces, in get_pipeline). Compare them with what you meant.
- Never guess where a place is that the modder named ("Town NE", "the Shoulder", "Neck Mid"), however clear the map looks to \
you: the map has many villages, and a wrong one spoils the mission. Before you place anything, look which of the names have \
a point with that label in the document, and ask for all the others at once with ask_for_places; wait_for_modder says where \
the modder put them, and the document then has the points. What you place yourself, such as a waypoint between two of them, \
is yours to choose from the picture.
- If a tool says the Operation has changed, read it again with get_operation and redo the patch against what it returns.
"""
# What confines that code, said as it is on the system this runs on: the studio it serves is on the same computer.
CONFINED = ("On Windows the studio confines it: it can open none of the modder's own files and none of their user folder, "
            "though it can read what every program on the computer may read, such as Program Files; it has no network and "
            "can start no other program. Windows enforces this on the process, so native code it loads is confined the same "
            "way; it is no reason to write any.")
UNCONFINED = ("On this system nothing confines it: it runs with everything the modder may do, their files and the network "
              "included. Write nothing that reaches past the mission.")


def instructions(confined: bool) -> str:
    return INSTRUCTIONS.replace("@CONFINEMENT@", CONFINED if confined else UNCONFINED)

ABOUT = agent_text.ABOUT
READS = ToolAnnotations(read_only_hint=True, open_world_hint=False)
PROPOSES = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
WRITES = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)

Op = Annotated[str, Field(description="The Operation's id, from list_operations.")]
CommentId = Annotated[str, Field(description="The comment's id, from list_comments.")]
Nation = Annotated[str | None, Field(description="The game's code of a country, such as US, SOV, RFA or DDR. A code that \
is not one is answered with those there are.")]
Division = Annotated[str | None, Field(description="A division's id, as the units' rows give it: only units its deck may \
hold. 'none': units in no division. An id that is not one is answered with those there are.")]
Category = Annotated[Literal["logistics", "recon", "infantry", "tanks", "artillery", "anti_air", "helicopters", "aircraft"] | None,
                     Field(description="The row of the game's deck screen the unit is in.")]
Patch = Annotated[list[dict[str, Any]], WithJsonSchema(agent_text.PATCH_SCHEMA)]


class CodeEdit(BaseModel):
    old: str = Field(min_length=1, description="Text that is in the file exactly once.")
    new: str = Field(description="What takes its place.")


class CodeFile(BaseModel):
    path: str = Field(description="Its path in the Operation's folder: code/<package>/<file>, with / between folders.")
    text: str | None = Field(default=None, description="The whole new text of the file; null, with no edits, deletes it.")
    edits: list[CodeEdit] = Field(default=[], description="Instead of text, for a file that is there: replacements made in "
                                  "order.")

    @model_validator(mode="after")
    def _one_of(self) -> CodeFile:
        if self.edits and self.text is not None:
            raise ValueError("give text or edits, not both")
        return self


class PlaceAsked(BaseModel):
    name: str = Field(min_length=1, max_length=60, description="The place's name, as the modder wrote it.")
    why: str = Field(default="", max_length=400, description="What they need to know to point at it, in a few words: what "
                     "happens there.")


class AgentKey(httpx.Auth):
    """The agent's key (``modkit.studio.access``), read from the file the studio on ``port`` writes at each start, at
    every request: a studio started again after this server is still reached. It may read, propose, ask and reply;
    only the modder, on the page, applies, builds, installs or agrees to run code."""

    def __init__(self, port: int):
        self.port = port

    def auth_flow(self, request: httpx.Request):
        from modkit.studio import access
        if key := access.read_agent_key(self.port):
            request.headers[access.HEADER] = key
        yield request


class StudioApi:
    """The running studio's HTTP API. Every failure is a ``ToolError`` in words the agent can act on."""

    def __init__(self, http: httpx.Client):
        self.http = http
        self.agent = "MCP"   # what the agent's program calls itself, once it has said so

    def call(self, method: str, path: str, **kw) -> Any:
        from modkit.studio import agent_status
        try:
            answer = self.http.request(method, "/api" + path, headers=agent_status.header(self.agent), **kw)
        except httpx.ConnectError:
            raise ToolError(f"WARNO Studio is not running at {self.http.base_url}. Nothing was read or proposed. Ask "
                            "the modder to start it (python -m modkit.studio), then try again.") from None
        except httpx.TimeoutException:
            raise ToolError("WARNO Studio did not answer in time. Call list_proposals before proposing again: the "
                            "proposal may have arrived.") from None
        except httpx.HTTPError as exc:
            raise ToolError(f"the request to WARNO Studio failed ({type(exc).__name__})") from None
        try:
            data = answer.json()
        except ValueError:
            raise ToolError(f"what answers at {self.http.base_url} is not WARNO Studio") from None
        if not answer.is_success:
            error = data.get("error") if isinstance(data, dict) else None
            if answer.status_code == 404 and str(error).startswith("no /api/"):   # the server's answer for no route
                raise ToolError("the running WARNO Studio does not have this feature: it is older than this MCP "
                                "server. Go on without it, and tell the modder to update and restart the studio.")
            if answer.status_code == 401:
                raise ToolError("WARNO Studio did not take this MCP server's key: the studio was started again, or "
                                "is older than this server, or runs as another user. Ask the modder to restart the "
                                "studio, then try again.")
            raise ToolError(error or f"WARNO Studio answered {answer.status_code}")
        return data

    def picture(self, map_id: str, kind: str) -> bytes:
        from modkit.studio import agent_status
        try:
            answer = self.http.get(f"/api/maps/{quote(map_id, safe='')}/picture", params={"kind": kind},
                                   headers=agent_status.header(self.agent))
        except httpx.HTTPError as exc:
            raise ToolError(f"the map's picture could not be read ({type(exc).__name__}): is the studio running?") from None
        if not answer.is_success:
            raise ToolError("the studio has no picture of this map: the modder's WARNO is not set up in it")
        return answer.content


def in_brief(trial: dict) -> dict:
    """A trial without what went well: the play sheet has its own tool, and a build logs hundreds of passed gates."""
    def step(data: dict | None) -> dict | None:
        if data is None:
            return None
        return {k: [row for row in v if row.get("ok") is not True] if k in ("checks", "log", "gates") else v
                for k, v in data.items() if k not in ("files", "other_files", "forces")}
    return {k: v for k, v in trial.items() if k not in ("sheet", "steps")} | {
        "steps": {name: step(data) for name, data in trial["steps"].items()}}


def create_server(http: httpx.Client) -> MCPServer:
    """The MCP server over ``http``, a client whose base URL is the studio's."""
    api = StudioApi(http)

    async def learn_name(ctx: Any, call_next: Any) -> Any:
        client = ctx.session.client_params
        if client is not None and client.client_info.name:
            api.agent = client.client_info.title or client.client_info.name
        return await call_next(ctx)

    server = MCPServer("warno-studio", title="WARNO Studio", instructions=instructions(confine.AVAILABLE), log_level="WARNING",
                       middleware=[learn_name])
    # The version of each Operation the agent last read, so that a patch made for an older one is refused.
    read: dict[str, str | None] = {}
    proposed: defaultdict[str, set[str]] = defaultdict(set)     # this agent's proposals it has not waited on yet
    asked: defaultdict[str, set[str]] = defaultdict(set)        # the places it asked for and has not been told of
    founding: set[str] = set()         # the new Operations it proposed and has not been told of
    trials: dict[str, list] = {}                                # the steps of the trial it last heard of
    code_read: dict[tuple[str, str], str] = {}   # and the sha256 of each code file, for the same reason

    def path(op: str, rest: str = "") -> str:
        return f"/ops/{quote(op, safe='')}{rest}"

    @server.tool(annotations=READS, description="The modder's Operations, each with its id and name.")
    def list_operations() -> list[dict[str, Any]]:
        return api.call("GET", "/ops")

    @server.tool(annotations=READS, description=ABOUT["get_operation"])
    def get_operation(op: Op) -> dict[str, Any]:
        got = api.call("GET", path(op))
        read[op] = got["head"]
        return got["doc"]

    @server.tool(annotations=READS, description=ABOUT["list_maps"])
    def list_maps() -> list[dict[str, Any]]:
        return api.call("GET", "/maps")

    @server.tool(annotations=READS, structured_output=False, description="A picture of the Operation's map, or of a part "
                 "of it, north up, with a grid numbered in the minimap pixels that every position is given in, and the "
                 "document's zones (blue the player's, red the enemy's) and points. Look at the whole map first, then "
                 "at each part you place something in.")
    def view_map(op: Op, box: Annotated[list[float] | None, Field(
            min_length=4, max_length=4, description="The part to show: x0, y0, x1, y1. Left out, the whole map.")] = None,
            picture: Annotated[Literal["roads", "satellite"], Field(
                description="roads: roads, towns and forests, drawn. satellite: the ground itself.")] = "roads",
            draft_points: Annotated[dict[str, tuple[float, float]] | None, Field(
                description="Places you are thinking of, by name, to see where they fall: {name: [x, y]}.")] = None,
            draft_rings: Annotated[dict[str, list[tuple[float, float]]] | None, Field(
                description="The same for areas: {name: [[x, y], ...]}.")] = None) -> list[Any]:
        from modkit.studio import mapview
        doc = api.call("GET", path(op))["doc"]
        on = next((m for m in api.call("GET", "/maps") if m["id"] == doc["map"]["stock"]), None)
        if on is None:
            raise ToolError(f"the studio does not know the map {doc['map']['stock']!r}")
        png = api.picture(on["id"], "Minimap" if picture == "roads" else "Preview")
        rings = [(z["label"] or z["id"], mapview.PLAYER if z["side"] == "player" else mapview.ENEMY, z["ring"])
                 for z in doc["zones"] if z["ring"]] + [(n, mapview.DRAFT, r) for n, r in (draft_rings or {}).items() if r]
        marks = {p["id"]: (mapview.POINT, p["at"]) for p in doc["points"]} \
            | {n: (mapview.DRAFT, at) for n, at in (draft_points or {}).items()}
        try:
            image, about = mapview.view(png, (on["size"][0], on["size"][1]), box, rings, marks)
        except ValueError as exc:
            raise ToolError(str(exc)) from None
        return [Image(data=image, format="png"), f"x {about['box'][0]} to {about['box'][2]}, y {about['box'][1]} to "
                f"{about['box'][3]}; a grid line every {about['grid']}; {about['pixels_per_unit']} picture pixels to one."]

    @server.tool(annotations=READS, description=ABOUT["search_units"])
    def search_units(q: str = "", side: Literal["NATO", "PACT"] | None = None, nation: Nation = None,
                     division: Division = None, category: Category = None) -> list[dict[str, Any]]:
        wanted = {"q": q, "side": side, "nation": nation, "division": division, "category": category}
        return api.call("GET", "/units", params={k: v for k, v in wanted.items() if v is not None})

    @server.tool(annotations=READS, description=ABOUT["search_knowledge"])
    def search_knowledge(q: str) -> list[dict[str, Any]]:
        return workspace.search(q)

    def shelf[T](call: Callable[..., T], *args: Any) -> T:
        try:
            return call(*args)
        except library.LibraryError as exc:
            raise ToolError(str(exc)) from None

    @server.tool(annotations=READS, description="One knowledge record in full, by its id: what the game does, the shape "
                 "that works and the traps. search_knowledge gives summaries only.")
    def read_knowledge(id: Annotated[str, Field(description="A record's id, from search_knowledge or a [[citation]].")]) \
            -> dict[str, Any]:
        return shelf(library.record, id)

    # The toolkit's own text: its skills, its modules and its worked examples

    @server.tool(annotations=READS, description="What there is to read: the skills of every installed component "
                 "(skill/<name>/SKILL.md and its references, the same instructions Claude Code follows), the toolkit's "
                 "modules, the worked examples, and the fields of the document with each beat's parameters. A shelf "
                 "marked missing is not installed: tell the modder what it says.")
    def list_library() -> list[dict[str, Any]]:
        return library.listing()

    @server.tool(annotations=READS, description="One text of the library. A toolkit module (ops/..., core/...) comes as "
                 "an outline: every function and class with its signature and what it does; define gives one of them in "
                 "full. A long text comes in parts: go on from next_line.")
    def read_library(file: Annotated[str, Field(description="Its name from list_library.")],
                     define: Annotated[str | None, Field(description="In a .py file, the one function, class or constant "
                                                         "to read whole.")] = None,
                     from_line: int = 1) -> dict[str, Any]:
        return shelf(library.read, file, define, from_line)

    @server.tool(annotations=READS, description="Find a word or a name in the library: each line that holds it, with its "
                 "file and the definition it is in. Use it to see how a function is called in the examples.")
    def search_library(q: str) -> list[dict[str, Any]]:
        return shelf(library.search, q)

    @server.tool(annotations=READS, description=ABOUT["run_checks"])
    def run_checks(op: Op, patch: Patch) -> list[dict[str, Any]]:
        return api.call("POST", path(op, "/ai/checks"), json={"patch": patch, "head": read.get(op)})["results"]

    @server.tool(annotations=READS, description="The checks of the Operation as it is now.")
    def get_checks(op: Op) -> list[dict[str, Any]]:
        return api.call("GET", path(op, "/checks"))["results"]

    @server.tool(annotations=READS, description="How far the Operation is on its way from an idea to a shared mod: the "
                 "steps in order (brief, map and zones, phases and objectives, forces and deck, presentation, "
                 "implementation, build and trial, ship), each with its state (empty, started, ready or problems), the "
                 "reason, its problems, and the document fields it is about, which propose_change can change.")
    def get_workflow(op: Op) -> list[dict[str, Any]]:
        return api.call("GET", path(op, "/workflow"))["steps"]

    @server.tool(annotations=PROPOSES, description="Offer a change to the modder, whose studio page shows it with "
                 "Apply and Discard. Changes nothing itself. Run run_checks on the same patch first.")
    def propose_change(op: Op, patch: Patch, summary: Annotated[str, Field(
            description="One or two sentences for the modder: what changes and why.")]) -> dict[str, Any]:
        made = api.call("POST", path(op, "/ai/proposals"),
                        json={"patch": patch, "summary": summary, "author": AUTHOR, "head": read.get(op)})
        proposed[op].add(made["id"])
        return {"proposal": made["id"], "status": "waiting for the modder to press Apply or Discard; nothing has "
                "changed yet", "failing_checks": [c for c in made["checks"] if not c["ok"]]}

    # The code of an Operation that is written as code

    @server.tool(annotations=READS, description="The files of the Operation's code (code/ in its folder), the package "
                 "its document names, and problem, why that package cannot be built, or null.")
    def list_code(op: Op) -> dict[str, Any]:
        return api.call("GET", path(op, "/code"))

    @server.tool(annotations=READS, description="One text file of the Operation's code.")
    def read_code(op: Op, file: Annotated[str, Field(description="Its path from list_code, such as "
                                                     "code/<package>/op.py.")]) -> str:
        code_read.pop((op, file), None)     # a new file whose proposal was discarded is not there
        got = api.call("GET", path(op, "/code/file"), params={"path": file})
        code_read[op, file] = got["sha256"]
        return got["text"]

    def edited(op: str, f: CodeFile) -> str:
        got = api.call("GET", path(op, "/code/file"), params={"path": f.path})
        if (op, f.path) in code_read and code_read[op, f.path] != got["sha256"]:
            raise ToolError(f"{f.path} is not as you last saw it (a proposal that still waits, or was discarded, or a "
                            "change by hand): read it with read_code and redo the edits")
        text = got["text"]
        for n, e in enumerate(f.edits, 1):
            if (found := text.count(e.old)) != 1:
                raise ToolError(f"{f.path}, edit {n}: its old text is there {found} times; it must be there once")
            text = text.replace(e.old, e.new)
        return text

    @server.tool(annotations=PROPOSES, description="Offer a change to the Operation's code, as one proposal: whole files, "
                 "or edits of a file that is there, with the change of the document that belongs to it, if any. Writes "
                 "nothing itself: the files are written when the modder presses Apply, and run only when they build. A "
                 "file that is already there must have been read with read_code, or proposed by you, first. The checks "
                 "that come back read the code without running it: a code-names failure is a name or a call that does "
                 "not exist.")
    def propose_code(op: Op, files: Annotated[list[CodeFile], Field(min_length=1)], summary: Annotated[str, Field(
            description="One or two sentences for the modder: what changes and why.")],
            patch: Patch | None = None) -> dict[str, Any]:
        sent = []
        for f in files:
            text = edited(op, f) if f.edits else f.text
            sent.append({"path": f.path, "text": text, "base": code_read.get((op, f.path))})
        made = api.call("POST", path(op, "/ai/proposals"), json={
            "patch": patch or [], "summary": summary, "author": AUTHOR, "head": read.get(op), "files": sent})
        for f in sent:      # once applied, the file is what was sent: an edit of it needs no reading again
            if f["text"] is not None:
                code_read[op, f["path"]] = hashlib.sha256(f["text"].encode()).hexdigest()
        proposed[op].add(made["id"])
        return {"proposal": made["id"], "status": "waiting for the modder to press Apply or Discard; nothing has been "
                "written", "failing_checks": [c for c in made["checks"] if not c["ok"]]}

    @server.tool(annotations=READS, description="The proposals still waiting for the modder, yours and any other "
                 "agent's (author). One made for an earlier version of the Operation is stale: it can only be discarded.")
    def list_proposals(op: Op) -> list[dict[str, Any]]:
        head = api.call("GET", path(op))["head"]
        return [{"id": p["id"], "author": p["author"], "summary": p["summary"], "patch": p["patch"],
                 "files": [f["path"] for f in p.get("files", [])], "stale": p["head"] != head} for p in api.call("GET", path(op, "/ai/proposals"))]

    @server.tool(annotations=READS, description="The changes made to the Operation, newest first: when, what, and by "
                 "whom (hand, or ai:<name> for an applied proposal).")
    def history(op: Op) -> list[dict[str, Any]]:
        return api.call("GET", path(op, "/history"))

    # The modder's comments

    @server.tool(annotations=READS, description="The modder's comments on the studio page, oldest first: the text, "
                 "its thread of replies, and what it is pinned to: the tab, the element's own text, and the JSON "
                 "pointer of the document data it shows or its place on the map in minimap pixels. One with op null "
                 "is about the studio itself.")
    def list_comments(op: Annotated[str | None, Field(description="Only this Operation's; left out, all.")] = None,
                      status: Annotated[Literal["open", "resolved"] | None, Field(
                          description="Left out, both.")] = None) -> list[dict[str, Any]]:
        found = api.call("GET", "/comments", params={} if op is None else {"op": op})["comments"]
        return [{"id": c["id"], "n": c["n"], "status": c["status"], "text": c["text"], "op": c["op"], "tab": c["tab"],
                 "element_text": c["element_text"], "pointer": c["anchor"]["pointer"], "map": c["anchor"]["map"],
                 "element": c["anchor"]["path"], "time": c["time"], "head": c["head"],
                 "replies": c.get("replies", [])} for c in found if status in (None, c["status"])]

    @server.tool(annotations=WRITES, description="Add a reply under a comment, which the modder sees on the page. Say "
                 "what you proposed, or answer the question.")
    def reply_to_comment(id: CommentId, text: Annotated[str, Field(min_length=1, max_length=4000)]) -> dict[str, Any]:
        return api.call("POST", f"/comments/{quote(id, safe='')}/replies", json={"text": text, "author": AUTHOR})

    @server.tool(annotations=WRITES, description="Mark a comment as resolved, which takes it off the modder's open "
                 "ones. Reply first, so that they know why.")
    def resolve_comment(id: CommentId) -> dict[str, Any]:
        return api.call("PATCH", f"/comments/{quote(id, safe='')}", json={"status": "resolved"})

    def told(found: list[dict]) -> list[dict[str, Any]]:
        return [{"name": q["name"], "status": {"not_here": "the modder says it is not on this map"}.get(
            q["status"], q["status"]), "at": q["at"]} for q in found]

    @server.tool(annotations=WRITES, description="Ask the modder where places they named are on the map. Each becomes a "
                 "question on their page, which they answer by a click on the map; the document then has a point with that "
                 "name as its label. Ask for all the names at once, then call wait_for_modder, which returns when they are "
                 "answered. Never guess a place that was named.")
    def ask_for_places(op: Op, places: Annotated[list[PlaceAsked], Field(min_length=1, max_length=20)]) -> dict[str, Any]:
        made = api.call("POST", path(op, "/places"), json={"author": AUTHOR, "places": [p.model_dump() for p in places]})
        found = made["questions"]
        asked[op] |= {q["id"] for q in found if q["status"] == "open"}
        return {"places": told(found), "waiting_for": sum(q["status"] == "open" for q in found)}

    @server.tool(annotations=PROPOSES, description="Propose a new, empty Operation: a name and one of list_maps' maps. "
                 "The modder creates or discards it on the studio's start screen. Then call wait_for_modder without op, "
                 "which gives the Operation's id once it is there. Only for one that list_operations does not have.")
    def propose_operation(name: Annotated[str, Field(min_length=1, max_length=80)],
                          map: Annotated[str, Field(description="The map's id, from list_maps.")],
                          summary: Annotated[str, Field(max_length=1000, description="Why, for the modder.")] = "",
                          ) -> dict[str, Any]:
        made = api.call("POST", "/proposed-ops", json={"name": name, "map": map, "summary": summary, "author": AUTHOR})
        founding.add(made["id"])
        return {k: made[k] for k in ("id", "name", "map", "status")}

    @server.tool(annotations=READS, description="The toolkit's worked examples, each a finished Operation written as code: "
                 "id, name, map, package and what it is. propose_example offers the modder a copy of one.")
    def list_examples() -> list[dict[str, Any]]:
        return api.call("GET", "/examples")

    @server.tool(annotations=PROPOSES, description="Propose a copy of one of list_examples' worked examples as a new "
                 "Operation: its document and its code. The modder creates or discards it on the studio's start screen, "
                 "and agrees to its code before the first build, as to any code. Then call wait_for_modder without op, "
                 "which gives the copy's id.")
    def propose_example(example: Annotated[str, Field(min_length=1, max_length=80,
                                                      description="The example's id, from list_examples.")],
                        summary: Annotated[str, Field(max_length=1000, description="Why, for the modder.")] = "",
                        ) -> dict[str, Any]:
        found = next((e for e in api.call("GET", "/examples") if e["id"] == example), None)
        if found is None:
            raise ToolError(f"there is no worked example {example!r}: list_examples gives their ids")
        made = api.call("POST", "/proposed-ops", json={"name": found["name"], "map": found["map"], "summary": summary,
                                                       "author": AUTHOR, "example": example})
        founding.add(made["id"])
        return {k: made[k] for k in ("id", "name", "map", "example", "status")}

    def wait_for_operation(seconds: int) -> dict[str, Any]:
        """The answer to what ``propose_operation`` asked: ``operations``, each with the id it got."""
        if not founding:
            raise ToolError("say which Operation: op may be left out only after propose_operation")
        until = time.monotonic() + seconds
        while True:
            rows = {r["id"]: r for r in api.call("GET", "/proposed-ops")}
            lost = [{"name": None, "status": "gone: the studio was restarted, propose it again", "op": None}
                    for pid in founding if pid not in rows]
            done = [r for pid, r in rows.items() if pid in founding and r["status"] != "waiting"]
            if done or lost or time.monotonic() >= until:
                founding.intersection_update(pid for pid, r in rows.items() if r["status"] == "waiting")
                return {"changed": ["operations"] if done or lost else [], "waiting_for": len(founding),
                        "operations": [{k: r[k] for k in ("name", "status", "op")} for r in done] + lost}
            time.sleep(min(WAIT_STEP_S, max(until - time.monotonic(), 0)))

    @server.tool(annotations=READS, description="Wait until the modder has done something: applied or discarded a "
                 "proposal, finished a build, reported a play, written a comment, or shown every place you asked for. Call "
                 "it after you propose or ask for something. Says what changed, or that nothing has yet. places: the "
                 "answers to ask_for_places. The answers change the document: read it again before your next patch. "
                 "Without op: waits for the answer to propose_operation.")
    def wait_for_modder(op: Op | None = None, seconds: Annotated[int, Field(ge=1, le=WAIT_MAX_S)] = 120) -> dict[str, Any]:
        if op is None:
            return wait_for_operation(seconds)

        def now() -> dict[str, Any]:
            loop = api.call("GET", path(op, "/pipeline"))
            notes = api.call("GET", "/comments", params={"op": op})["comments"]
            return {"proposals": sorted(p["id"] for p in api.call("GET", path(op, "/ai/proposals"))),
                    "trial": [[s["id"], s["status"], s["at"]] for s in loop["steps"]],
                    "comments": [[c["id"], c["status"], c["text"], sum(r["author"] == "you" for r in c["replies"])]
                                 for c in notes], "running": (loop["running"] or {}).get("step"),
                    "places": [q for q in (api.call("GET", path(op, "/places"))["questions"] if asked[op] else [])
                               if q["id"] in asked[op]]}

        def news(a: dict[str, Any], b: dict[str, Any]) -> list[str]:
            """What differs. The places count once the last of them is answered: the modder clicks them one by one."""
            found = [k for k in ("proposals", "trial", "comments") if a[k] != b[k]]
            return found + ["places"] * bool(a["places"] and all(q["status"] != "open" for q in a["places"]))
        after, until = now(), time.monotonic() + seconds
        # What was done before this call is news too: the modder may press Apply while the agent is still writing.
        before = after | {"trial": trials.get(op, after["trial"]),
                          "proposals": sorted({*after["proposals"], *proposed.pop(op, ())})}
        while time.monotonic() < until and (not news(after, before) or after["running"]):
            time.sleep(min(WAIT_STEP_S, max(until - time.monotonic(), 0)))
            after = now()
        trials[op] = after["trial"]
        asked[op] = {q["id"] for q in after["places"] if q["status"] == "open"}
        return {"changed": news(after, before), "places": told(after["places"]),
                "proposals_waiting": len(after["proposals"]), "running": after["running"],
                "steps": {name: status for name, status, _ in after["trial"]}}

    # The trials: each build of the Operation, with what came of playing it

    def newest_with(op: str, step: str) -> dict | None:
        """The newest trial in which ``step`` was done."""
        n = next((t["n"] for t in api.call("GET", path(op, "/pipeline"))["trials"] if t["steps"][step] != "todo"), None)
        return None if n is None else api.call("GET", path(op, f"/pipeline/trials/{n}"))

    @server.tool(annotations=READS, description="Where the Operation stands in the loop of build, install, play, "
                 "debrief and diagnosis: each step's status, the current trial with whatever failed in it, the "
                 "earlier trials, whether the document has changed since the build, and forces: the units and decks read "
                 "from the last good build's own files.")
    def get_pipeline(op: Op) -> dict[str, Any]:
        state = api.call("GET", path(op, "/pipeline"))
        trials[op] = [[s["id"], s["status"], s["at"]] for s in state["steps"]]
        trial = state.pop("trial")
        placed = state.pop("installed_at")   # a folder on the modder's computer, which the agent has no use for
        return state | {"installed": placed is not None, "trial": in_brief(trial) if trial else None}

    @server.tool(annotations=READS, description="What the modder should see and when in one play of the built mod, as "
                 "Markdown and as lines with ids, which the debrief refers to.")
    def get_play_sheet(op: Op, n: Annotated[int | None, Field(description="A trial's number; left out, the current "
                                                              "one.")] = None) -> dict[str, Any]:
        return api.call("GET", path(op, "/pipeline/play-sheet"), params={} if n is None else {"n": n})

    @server.tool(annotations=READS, description="The modder's latest report of a play: how far it got, what they saw "
                 "of each line of the play sheet, and their own words. debrief is null when there is none yet.")
    def get_debrief(op: Op) -> dict[str, Any]:
        trial = newest_with(op, "debrief")
        return {"trial": trial and trial["n"], "debrief": trial and trial["steps"]["debrief"]}

    @server.tool(annotations=READS, description="What the studio collected about the latest diagnosed play (the "
                 "files, crash and log findings, and the knowledge records that match them). diagnostics is null "
                 "when nothing was collected yet: the modder does that on the page.")
    def get_diagnostics(op: Op) -> dict[str, Any]:
        trial = newest_with(op, "diagnose")
        return {"trial": trial and trial["n"], "diagnostics": trial and trial["steps"]["diagnose"]}

    @server.tool(annotations=READS, description="A draft knowledge record of a debriefed play, in warno-record-finding's "
                 "format: of the current trial, or of trial n. Only the modder keeps it, from the Debrief "
                 "panel; you may suggest what to change in it.")
    def get_record_draft(op: Op, n: Annotated[int | None, Field(
            description="The trial's number; the current one when left out.")] = None) -> dict[str, Any]:
        return api.call("GET", path(op, "/pipeline/record-draft"), params={} if n is None else {"n": n})

    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m modkit.studio.mcp_server",
                                     description="WARNO Studio for an MCP host, over stdio")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT,
                        help=f"the port the studio runs on (default {DEFAULT_PORT})")
    args = parser.parse_args(argv)
    # trust_env: a proxy set for the internet must not get requests meant for this computer
    with httpx.Client(base_url=f"http://{HOST}:{args.port}", timeout=TIMEOUT, trust_env=False,
                      auth=AgentKey(args.port)) as http:
        create_server(http).run(transport="stdio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
