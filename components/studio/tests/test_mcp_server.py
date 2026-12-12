"""Tests for modkit.studio.mcp_server and modkit.studio.proposals: the SDK's in-memory client, against a fake studio API
for the tools' own words and errors, and against the real server (with stand-ins for the compiler and stock) for the
path from an agent's proposal to the modder's Apply."""
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import httpx
from fastapi.testclient import TestClient
from mcp import Client

from modkit.studio import mcp_server, workspace
from modkit.studio.ai import prompt, tools
from modkit.studio.server import create_app

NAMES = ["list_operations", "get_operation", "list_maps", "search_units", "search_knowledge", "run_checks",
         "get_checks", "propose_change", "list_proposals", "history"]
PATCH = [{"op": "replace", "path": "/identity/name", "value": "Renamed"}]


def ask(server, do):
    """``do(client)`` with the SDK's in-memory client. What the agent has read is kept by the server, so each call may
    have a connection of its own."""
    async def run():
        async with Client(server, raise_exceptions=True) as client:
            return await do(client)
    return asyncio.run(run())


class McpCase(unittest.TestCase):
    def ok(self, server, tool, **args):
        result = ask(server, lambda client: client.call_tool(tool, args))
        self.assertFalse(result.is_error, result.content)
        data = result.structured_content
        return data["result"] if list(data) == ["result"] else data

    def error(self, server, tool, **args):
        result = ask(server, lambda client: client.call_tool(tool, args))
        self.assertTrue(result.is_error, result.content)
        return result.content[0].text


class FakeStudio(McpCase):
    """What each tool asks of the API, and what it says when the API does not answer as hoped."""

    def fake(self, *answers):
        self.sent, queue = [], list(answers)

        def handle(request):
            self.sent.append((request.method, request.url.raw_path.decode(),
                              json.loads(request.content) if request.content else None))
            answer = queue.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer if isinstance(answer, httpx.Response) else httpx.Response(200, json=answer)

        http = httpx.Client(transport=httpx.MockTransport(handle), base_url="http://127.0.0.1:8765")
        self.addCleanup(http.close)
        return mcp_server.create_server(http)

    def test_tools_and_instructions(self):
        server = self.fake()

        async def look(client):
            return (await client.list_tools()).tools, client.instructions
        listed, instructions = ask(server, look)
        listed = {t.name: t for t in listed}
        self.assertEqual(sorted(listed), sorted(NAMES))
        self.assertTrue(instructions.startswith(prompt.SYSTEM))
        for name in ("run_checks", "propose_change"):
            self.assertEqual(listed[name].input_schema["properties"]["patch"]["items"], tools.PATCH_SCHEMA["items"])
        self.assertEqual([n for n, t in listed.items() if not t.annotations.read_only_hint], ["propose_change"])

    def test_reads(self):
        server = self.fake([{"id": "a", "name": "A"}], [{"id": "SomeMap"}], [], {"head": "1", "results": []}, [])
        self.assertEqual(self.ok(server, "list_operations"), [{"id": "a", "name": "A"}])
        self.assertEqual(self.ok(server, "list_maps"), [{"id": "SomeMap"}])
        self.assertEqual(self.ok(server, "search_units", q="a b"), [])
        self.assertEqual(self.ok(server, "get_checks", op="../x"), [])
        self.assertEqual(self.ok(server, "history", op="a"), [])
        self.assertEqual([s[:2] for s in self.sent], [
            ("GET", "/api/ops"), ("GET", "/api/maps"), ("GET", "/api/units?q=a+b"),
            ("GET", "/api/ops/..%2Fx/checks"), ("GET", "/api/ops/a/history")])

    def test_knowledge_needs_no_studio(self):
        server = self.fake()
        self.assertTrue(self.ok(server, "search_knowledge", q="deployment"))
        self.assertEqual(self.sent, [])

    def test_a_patch_carries_the_version_that_was_read(self):
        failing = {"id": "name", "ok": False, "message": "no", "where": None}
        made = {"id": "p1", "checks": [failing, {"id": "x", "ok": True, "message": "", "where": None}]}
        server = self.fake({"head": "h1", "results": []}, {"id": "a", "doc": {"format": 1}, "head": "h1"}, made)
        self.ok(server, "run_checks", op="a", patch=PATCH)
        self.assertEqual(self.ok(server, "get_operation", op="a"), {"format": 1})
        got = self.ok(server, "propose_change", op="a", patch=PATCH, summary="Why.")
        self.assertEqual((got["proposal"], got["failing_checks"]), ("p1", [failing]))
        self.assertIn("nothing has changed yet", got["status"])
        self.assertEqual(self.sent[0], ("POST", "/api/ops/a/ai/checks", {"patch": PATCH, "head": None}))
        self.assertEqual(self.sent[2], ("POST", "/api/ops/a/ai/proposals", {
            "patch": PATCH, "summary": "Why.", "author": "ai:mcp", "head": "h1"}))

    def test_errors(self):
        for answer, told in ((httpx.ConnectError("x"), "not running at http://127.0.0.1:8765"),
                             (httpx.ReadTimeout("x"), "did not answer in time"),
                             (httpx.Response(200, text="<html>"), "is not WARNO Studio"),
                             (httpx.Response(404, json={"error": "no Operation a"}), "no Operation a"),
                             (httpx.Response(500, json=[]), "answered 500")):
            with self.subTest(told):
                server = self.fake(answer)
                self.assertIn(told, self.error(server, "propose_change", op="a", patch=PATCH, summary="Why."))

    def test_nothing_listens_on_the_port(self):
        with mock.patch.object(httpx.Client, "request", side_effect=httpx.ConnectError("refused")):
            server = mcp_server.create_server(httpx.Client(base_url="http://127.0.0.1:1"))
            self.assertIn("start it", self.error(server, "list_operations"))


class RealStudio(McpCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {workspace.ENV_HOME: str(Path(tmp.name).resolve() / "ops")})
        patcher.start()
        self.addCleanup(patcher.stop)
        compiler = types.SimpleNamespace(check=self.check)
        self.http = TestClient(create_app(compile=compiler), base_url="http://127.0.0.1")
        self.during_checks = lambda: None
        self.op = self.http.post("/api/ops", json={"name": "Hold the Neck", "map": "Geisa"}).json()["id"]
        self.url = f"/api/ops/{self.op}"

    def check(self, doc):
        self.during_checks()
        return [types.SimpleNamespace(id="name", ok=doc.identity.name != "Bad", message="name", where=None)]

    def edit(self, name="Edited by hand"):
        answer = self.http.post(f"{self.url}/patch", json={"patch": [PATCH[0] | {"value": name}]})
        self.assertEqual(answer.status_code, 200, answer.text)

    def propose(self, **changes):
        return self.http.post(f"{self.url}/ai/proposals",
                              json={"patch": PATCH, "summary": "Why.", "author": "ai:mcp"} | changes)

    def test_from_proposal_to_apply(self):
        server = mcp_server.create_server(self.http)
        before = self.ok(server, "get_operation", op=self.op)
        self.assertTrue((self.ok(server, "run_checks", op=self.op, patch=PATCH))[0]["ok"])
        made = self.ok(server, "propose_change", op=self.op, patch=PATCH, summary="A better name.")
        self.assertEqual(self.ok(server, "get_operation", op=self.op), before)

        card, = self.http.get(f"{self.url}/ai/proposals").json()
        self.assertEqual({k: card[k] for k in ("id", "patch", "summary", "author")}, {
            "id": made["proposal"], "patch": PATCH, "summary": "A better name.", "author": "ai:mcp"})
        self.assertEqual(card["head"], self.http.get(self.url).json()["head"])
        self.assertEqual([c["id"] for c in card["checks"]], ["name"])
        self.assertFalse((self.ok(server, "list_proposals", op=self.op))[0]["stale"])

        applied = self.http.post(f"{self.url}/ai/proposals/{card['id']}/apply")
        self.assertEqual(applied.json()["doc"]["identity"]["name"], "Renamed")
        newest = (self.ok(server, "history", op=self.op))[0]
        self.assertEqual((newest["message"], newest["author"]), ("A better name.", "ai:mcp"))
        self.assertEqual(self.ok(server, "list_proposals", op=self.op), [])

    def test_discard(self):
        pid = self.propose().json()["id"]
        self.assertEqual(self.http.delete(f"{self.url}/ai/proposals/{pid}").status_code, 200)
        self.assertEqual(self.http.get(f"{self.url}/ai/proposals").json(), [])

    def test_an_edit_since_the_read_is_refused(self):
        server = mcp_server.create_server(self.http)
        self.ok(server, "get_operation", op=self.op)
        self.ok(server, "propose_change", op=self.op, patch=PATCH, summary="Why.")
        self.edit()
        for tool, more in (("run_checks", {}), ("propose_change", {"summary": "Why."})):
            self.assertIn("read it again", self.error(server, tool, op=self.op, patch=PATCH, **more))
        self.assertTrue((self.ok(server, "list_proposals", op=self.op))[0]["stale"])
        self.ok(server, "get_operation", op=self.op)
        self.ok(server, "propose_change", op=self.op, patch=PATCH, summary="Why.")

    def test_an_edit_during_the_checks_is_refused(self):
        self.during_checks = self.edit
        self.assertEqual(self.propose().status_code, 409)
        self.assertEqual(self.http.get(f"{self.url}/ai/proposals").json(), [])

    def test_failing_checks_are_reported_and_shown(self):
        server = mcp_server.create_server(self.http)
        got = self.ok(server, "propose_change", op=self.op, patch=[PATCH[0] | {"value": "Bad"}], summary="Why.")
        self.assertEqual([c["id"] for c in got["failing_checks"]], ["name"])

    def test_refused_proposals(self):
        for changes in ({"author": "hand"}, {"author": "me"}, {"patch": []}, {"summary": " "},
                        {"patch": [{"op": "remove", "path": "/nowhere"}]}):
            with self.subTest(changes):
                answer = self.propose(**changes)
                self.assertEqual(answer.status_code, 422)
                self.assertTrue(answer.json()["error"])
        self.assertEqual(self.http.get(f"{self.url}/ai/proposals").json(), [])
        self.assertEqual(self.http.get("/api/ops/nope/ai/proposals").status_code, 404)

    def test_proposals_of_the_built_in_chat_are_listed_too(self):
        self.http.app.state.studio.proposals[self.op]["p"] = {
            "patch": PATCH, "summary": "s", "head": "h", "author": "ai:local"}
        self.assertEqual(self.http.get(f"{self.url}/ai/proposals").json(), [
            {"id": "p", "patch": PATCH, "summary": "s", "head": "h", "author": "ai:local", "checks": None}])


class Stdio(unittest.TestCase):
    def test_the_program_speaks_the_protocol_on_stdout_alone(self):
        hello = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}}
        with subprocess.Popen([sys.executable, "-m", "modkit.studio.mcp_server", "--port", "1"], text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as program:
            self.addCleanup(program.kill)
            program.stdin.write(json.dumps(hello) + "\n")
            program.stdin.flush()
            answer = json.loads(program.stdout.readline())
            program.stdin.close()
            self.assertEqual(program.wait(30), 0)
        self.assertEqual(answer["result"]["serverInfo"]["name"], "warno-studio")


if __name__ == "__main__":
    unittest.main()
