"""Tests for modkit.studio.new_ops: an agent proposes an Operation, the modder creates it, the agent learns its id."""
import asyncio
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient
from mcp import Client

from modkit.studio import mcp_server, new_ops, workspace
from modkit.studio.server import create_app


class TestNewOperations(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {workspace.ENV_HOME: str(Path(tmp.name).resolve() / "ops")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.http = TestClient(create_app(compile=types.SimpleNamespace(check=lambda doc: [])), base_url="http://127.0.0.1")
        self.server = mcp_server.create_server(self.http)

    def call(self, tool, **args):
        async def run():
            async with Client(self.server, raise_exceptions=True) as client:
                return await client.call_tool(tool, args)
        got = asyncio.run(run())
        return got.content[0].text if got.is_error else got.structured_content

    def test_created_by_the_modder_only(self):
        pid = self.call("propose_operation", name="Open Door", map="Geisa", summary="You asked for it.")["id"]
        self.assertEqual(self.http.get("/api/ops").json(), [])
        self.assertEqual(self.call("wait_for_modder", seconds=1), {"changed": [], "waiting_for": 1, "operations": []})
        made = self.http.post(f"/api/proposed-ops/{pid}/accept").json()
        self.assertEqual((made["doc"]["identity"]["name"], made["doc"]["map"]["stock"]), ("Open Door", "Geisa"))
        self.assertEqual(self.call("wait_for_modder", seconds=60)["operations"],
                         [{"name": "Open Door", "status": "created", "op": made["id"]}])
        self.assertEqual(self.http.post(f"/api/proposed-ops/{pid}/accept").status_code, 404)     # only once
        self.assertEqual(len(self.http.get("/api/ops").json()), 1)

    def test_discarded(self):
        pid = self.call("propose_operation", name="Open Door", map="Geisa")["id"]
        self.assertEqual(self.http.delete(f"/api/proposed-ops/{pid}").status_code, 200)
        self.assertEqual(self.call("wait_for_modder", seconds=60)["operations"][0]["status"], "discarded")
        self.assertEqual(self.http.get("/api/ops").json(), [])
        self.assertIn("propose_operation", self.call("wait_for_modder", seconds=1))      # nothing is asked any more

    def test_refused(self):
        self.assertIn("Geisa", self.call("propose_operation", name="X", map="Atlantis"))
        good = {"name": "X", "map": "Geisa", "author": "ai:x"}
        for wrong in ({"author": "hand"}, {"name": "  "}, {"name": "a\nb"}, {"more": 1}):
            self.assertEqual(self.http.post("/api/proposed-ops", json=good | wrong).status_code, 422, wrong)
        for _ in range(new_ops.WAITING_MAX):
            self.assertEqual(self.http.post("/api/proposed-ops", json=good).status_code, 200)
        self.assertEqual(self.http.post("/api/proposed-ops", json=good).status_code, 409)


if __name__ == "__main__":
    unittest.main()
