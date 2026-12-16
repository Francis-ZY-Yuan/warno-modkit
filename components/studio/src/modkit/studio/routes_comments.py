"""The routes of the talk between the modder and an agent in another program: the replies to a comment, and how to
start the MCP server from this checkout. The other comment routes are in ``server``."""
from __future__ import annotations

import sys

from fastapi import APIRouter

from modkit.studio import comments


def router() -> APIRouter:
    routes = APIRouter(prefix="/api")

    @routes.post("/comments/{comment_id}/replies")
    def reply(comment_id: str, body: comments.NewReply):
        return comments.reply(comment_id, body)

    @routes.get("/agent/command")
    def command():
        """What an MCP host runs. The path is this computer's, for the modder to paste into their own configuration."""
        return {"command": sys.executable, "args": ["-m", "modkit.studio.mcp_server"]}

    return routes
