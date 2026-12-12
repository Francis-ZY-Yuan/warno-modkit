"""``python -m modkit.studio.mcp_server [--port N]``: the studio as an MCP server over stdio, so that an agent the
modder already has (Claude Desktop, Claude Code, any MCP host) can work on their Operations.

It is a client of the studio's own HTTP API and holds no data: the studio must be running. The agent gets what the
built-in AI gets (the same rules, tool descriptions and patch format, from ``modkit.studio.ai``), and like it changes
nothing: ``propose_change`` leaves a proposal on the modder's page, and no tool here applies one.
"""
from __future__ import annotations

import argparse
import sys
from typing import Annotated, Any
from urllib.parse import quote

import httpx
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field, WithJsonSchema

from modkit.studio.__main__ import DEFAULT_PORT
from modkit.studio.ai import prompt, tools
from modkit.studio.server import HOST

AUTHOR = "ai:mcp"
TIMEOUT = httpx.Timeout(300.0, connect=5.0)   # the first checks of a studio wait for its survey of the stock files

INSTRUCTIONS = prompt.SYSTEM + """
In this program:
- You reach the studio through these tools, and the studio must be running. The modder may have several Operations: \
list_operations gives each one's id, which the other tools take as op. If it is not clear which one is meant, ask.
- A proposal appears on the modder's studio page, with Apply and Discard. You are not told which they press: \
list_proposals shows those still waiting, and history the changes that were applied.
- If a tool says the Operation has changed, read it again with get_operation and redo the patch against what it returns.
"""

ABOUT = {t["name"]: t["description"] for t in tools.TOOLS}
READS = ToolAnnotations(read_only_hint=True, open_world_hint=False)
PROPOSES = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)

Op = Annotated[str, Field(description="The Operation's id, from list_operations.")]
Patch = Annotated[list[dict[str, Any]], WithJsonSchema(tools.PATCH_SCHEMA)]


class StudioApi:
    """The running studio's HTTP API. Every failure is a ``ToolError`` in words the agent can act on."""

    def __init__(self, http: httpx.Client):
        self.http = http

    def call(self, method: str, path: str, **kw) -> Any:
        try:
            answer = self.http.request(method, "/api" + path, **kw)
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
            raise ToolError(error or f"WARNO Studio answered {answer.status_code}")
        return data


def create_server(http: httpx.Client) -> MCPServer:
    """The MCP server over ``http``, a client whose base URL is the studio's."""
    api = StudioApi(http)
    server = MCPServer("warno-studio", title="WARNO Studio", instructions=INSTRUCTIONS, log_level="WARNING")
    # The version of each Operation the agent last read, so that a patch made for an older one is refused.
    read: dict[str, str | None] = {}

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

    @server.tool(annotations=READS, description=ABOUT["search_units"])
    def search_units(q: str) -> list[dict[str, Any]]:
        return api.call("GET", "/units", params={"q": q})

    @server.tool(annotations=READS, description=ABOUT["search_knowledge"])
    def search_knowledge(q: str) -> list[dict[str, Any]]:
        return tools.search_knowledge(q)

    @server.tool(annotations=READS, description=ABOUT["run_checks"])
    def run_checks(op: Op, patch: Patch) -> list[dict[str, Any]]:
        return api.call("POST", path(op, "/ai/checks"), json={"patch": patch, "head": read.get(op)})["results"]

    @server.tool(annotations=READS, description="The checks of the Operation as it is now.")
    def get_checks(op: Op) -> list[dict[str, Any]]:
        return api.call("GET", path(op, "/checks"))["results"]

    @server.tool(annotations=PROPOSES, description="Offer a change to the modder, whose studio page shows it with "
                 "Apply and Discard. Changes nothing itself. Run run_checks on the same patch first.")
    def propose_change(op: Op, patch: Patch, summary: Annotated[str, Field(
            description="One or two sentences for the modder: what changes and why.")]) -> dict[str, Any]:
        made = api.call("POST", path(op, "/ai/proposals"),
                        json={"patch": patch, "summary": summary, "author": AUTHOR, "head": read.get(op)})
        return {"proposal": made["id"], "status": "waiting for the modder to press Apply or Discard; nothing has "
                "changed yet", "failing_checks": [c for c in made["checks"] if not c["ok"]]}

    @server.tool(annotations=READS, description="The proposals still waiting for the modder, the built-in AI's "
                 "included. One made for an earlier version of the Operation is stale: it can only be discarded.")
    def list_proposals(op: Op) -> list[dict[str, Any]]:
        head = api.call("GET", path(op))["head"]
        return [{"id": p["id"], "author": p["author"], "summary": p["summary"], "patch": p["patch"],
                 "stale": p["head"] != head} for p in api.call("GET", path(op, "/ai/proposals"))]

    @server.tool(annotations=READS, description="The changes made to the Operation, newest first: when, what, and by "
                 "whom (hand, or ai:<name> for an applied proposal).")
    def history(op: Op) -> list[dict[str, Any]]:
        return api.call("GET", path(op, "/history"))

    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m modkit.studio.mcp_server",
                                     description="WARNO Studio for an MCP host, over stdio")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT,
                        help=f"the port the studio runs on (default {DEFAULT_PORT})")
    args = parser.parse_args(argv)
    # trust_env: a proxy set for the internet must not get requests meant for this computer
    with httpx.Client(base_url=f"http://{HOST}:{args.port}", timeout=TIMEOUT, trust_env=False) as http:
        create_server(http).run(transport="stdio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
