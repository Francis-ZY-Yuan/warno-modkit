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
from mcp import Client
from mcp.types import Implementation

from modkit.core.knowledge import schema
from modkit.ops.operation import doc as opdoc
from modkit.studio import access, agent_text, confine, history, mcp_server, stock, workspace
from modkit.studio.server import create_app
from page_client import page

NAMES = ["list_operations", "get_operation", "list_maps", "search_units", "search_knowledge", "run_checks",
         "get_checks", "propose_change", "list_proposals", "history", "list_comments", "reply_to_comment",
         "resolve_comment", "get_pipeline", "get_play_sheet", "get_debrief", "get_diagnostics", "get_workflow",
         "list_code", "read_code", "propose_code", "view_map", "read_knowledge", "list_library", "read_library",
         "search_library", "wait_for_modder", "ask_for_places", "propose_operation", "list_examples",
         "propose_example", "get_record_draft"]
CHANGES = {"propose_change", "propose_code", "reply_to_comment", "resolve_comment", "ask_for_places", "propose_operation",
           "propose_example"}
NOTE = {"text": "Too close.", "tab": "map", "op": None, "head": None, "element_text": "Neck mid",
        "anchor": {"map": [412, 530], "path": "#map", "offset": None, "pointer": "/points/0"}, "viewport": [1200, 800]}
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


class FakeStudio(McpCase):
    """What each tool asks of the API, and what it says when the API does not answer as hoped."""

    def test_what_the_agent_is_told_of_the_box_is_true_where_it_runs(self):
        """Review F7: the confinement was described on every system, and "no ctypes" as one of its barriers."""
        here, there = mcp_server.instructions(True), mcp_server.instructions(False)
        self.assertNotIn("@CONFINEMENT@", here + there)
        self.assertNotIn("ctypes", here + there)
        self.assertIn("Program Files", here)
        self.assertIn("nothing confines it", there)
        self.assertNotIn("no network", there)

    def test_tools_and_instructions(self):
        server = self.fake()

        async def look(client):
            return (await client.list_tools()).tools, client.instructions
        listed, instructions = ask(server, look)
        listed = {t.name: t for t in listed}
        self.assertEqual(sorted(listed), sorted(NAMES))
        self.assertTrue(instructions.startswith(agent_text.SYSTEM))
        self.assertIn(mcp_server.CONFINED if confine.AVAILABLE else mcp_server.UNCONFINED, instructions)
        for name in ("run_checks", "propose_change"):
            self.assertEqual(listed[name].input_schema["properties"]["patch"]["items"], agent_text.PATCH_SCHEMA["items"])
        self.assertEqual({n for n, t in listed.items() if not t.annotations.read_only_hint}, CHANGES)
        for name, about in agent_text.ABOUT.items():
            self.assertEqual(listed[name].description, about)

    def test_reads(self):
        server = self.fake([{"id": "a", "name": "A"}], [{"id": "SomeMap"}], [], {"head": "1", "results": []}, [])
        self.assertEqual(self.ok(server, "list_operations"), [{"id": "a", "name": "A"}])
        self.assertEqual(self.ok(server, "list_maps"), [{"id": "SomeMap"}])
        self.assertEqual(self.ok(server, "search_units", q="a b"), [])
        self.assertEqual(self.ok(server, "get_checks", op="a/x"), [])
        self.assertEqual(self.ok(server, "history", op="a"), [])
        self.assertEqual([s[:2] for s in self.sent], [
            ("GET", "/api/ops"), ("GET", "/api/maps"), ("GET", "/api/units?q=a+b"),
            ("GET", "/api/ops/a%2Fx/checks"), ("GET", "/api/ops/a/history")])

    def test_units_are_filtered_as_on_the_page(self):
        server = self.fake([])
        self.ok(server, "search_units", side="PACT", nation="SOV", category="tanks")
        self.assertEqual(self.sent[0][1], "/api/units?q=&side=PACT&nation=SOV&category=tanks")
        listed = ask(server, lambda client: client.list_tools()).tools
        (tool,) = [t for t in listed if t.name == "search_units"]
        self.assertIn(str([key for key, _ in stock.CATEGORIES.values()])[1:-1].replace("'", '"'), json.dumps(tool.input_schema))

    def test_the_rules_name_every_field_of_the_document(self):
        for field in set(opdoc.OpDoc.model_fields) - {"format", "game_build"}:
            self.assertIn(field, agent_text.SYSTEM)

    def test_the_rules_name_only_real_tools_and_no_records(self):
        for name in ("get_operation", "run_checks", "propose_change", "search_knowledge", "search_units", "list_maps"):
            self.assertIn(name, NAMES)
            self.assertIn(name, agent_text.SYSTEM)
        self.assertEqual(set(schema.CITATION_RE.findall(agent_text.SYSTEM)), {"id"})

    def test_workflow(self):
        steps = [{"id": "brief", "state": "empty"}]
        self.assertEqual(self.ok(self.fake({"head": "h", "steps": steps}), "get_workflow", op="a b"), steps)
        self.assertEqual(self.sent, [("GET", "/api/ops/a%20b/workflow", None)])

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


class FakeTrials(McpCase):
    """The comment thread and the trials, over the API as the contracts write it."""

    def trial(self, n, **steps):
        return {"n": n, "head": "h", "sheet": {"title": "t", "lines": []},
                "steps": dict.fromkeys(("build", "install", "debrief", "diagnose")) | steps}

    def state(self, *rows, trial=None, **more):
        steps = ("build", "install", "debrief", "diagnose")
        return {"head": "h", "changed": False, "installed_at": None, "trial": trial, "steps": [], "trials": [
            {"n": n, "steps": {s: "ok" if s in done else "todo" for s in steps}} for n, done in rows]} | more

    def test_a_reply_says_who_wrote_it(self):
        server = self.fake({"id": "c/1"})
        self.ok(server, "reply_to_comment", id="c/1", text="I propose to move it.")
        self.assertEqual(self.sent, [("POST", "/api/comments/c%2F1/replies",
                                      {"text": "I propose to move it.", "author": "ai:mcp"})])

    def test_pipeline_keeps_what_failed_and_no_folder(self):
        build = {"status": "failed", "at": "t", "files": ["a"], "checks": [{"id": "a", "ok": True}],
                 "log": [{"gate": "g", "ok": False}, {"gate": "w", "ok": None}, {"gate": "fine", "ok": True}]}
        server = self.fake(self.state((1, {"build"}), trial=self.trial(1, build=build), installed_at="some/folder"),
                           self.state())
        got = self.ok(server, "get_pipeline", op="a")
        self.assertEqual(got["trial"]["steps"]["build"], {"status": "failed", "at": "t", "checks": [], "log": [
            {"gate": "g", "ok": False}, {"gate": "w", "ok": None}]})
        self.assertTrue(got["installed"])
        self.assertNotIn("some/folder", json.dumps(got))
        self.assertNotIn("sheet", got["trial"])
        self.assertIsNone(self.ok(server, "get_pipeline", op="a")["trial"])

    def test_play_sheet(self):
        server = self.fake({"n": 2, "markdown": "# t"}, {"n": 1, "markdown": "# t"})
        self.ok(server, "get_play_sheet", op="a")
        self.ok(server, "get_play_sheet", op="a", n=1)
        self.assertEqual([s[1] for s in self.sent], ["/api/ops/a/pipeline/play-sheet",
                                                     "/api/ops/a/pipeline/play-sheet?n=1"])

    def test_record_draft(self):
        server = self.fake({"n": 2, "id": "x", "text": "---"}, {"n": 1, "id": "y", "text": "---"})
        self.ok(server, "get_record_draft", op="a")
        self.ok(server, "get_record_draft", op="a", n=1)
        self.assertEqual([s[1] for s in self.sent], ["/api/ops/a/pipeline/record-draft",
                                                     "/api/ops/a/pipeline/record-draft?n=1"])

    def test_the_latest_report_may_be_of_an_earlier_trial(self):
        rows = (3, {"build"}), (2, {"build", "debrief"}), (1, {"build", "debrief", "diagnose"})
        server = self.fake(self.state(*rows), self.trial(2, debrief={"outcome": "clean"}),
                           self.state(*rows), self.trial(1, diagnose={"findings": []}), self.state(), self.state())
        self.assertEqual(self.ok(server, "get_debrief", op="a"), {"trial": 2, "debrief": {"outcome": "clean"}})
        self.assertEqual(self.ok(server, "get_diagnostics", op="a"), {"trial": 1, "diagnostics": {"findings": []}})
        self.assertEqual([self.sent[i][1] for i in (1, 3)], [f"/api/ops/a/pipeline/trials/{n}" for n in (2, 1)])
        self.assertEqual(self.ok(server, "get_debrief", op="a"), {"trial": None, "debrief": None})
        self.assertEqual(self.ok(server, "get_diagnostics", op="a"), {"trial": None, "diagnostics": None})

    def test_an_older_studio(self):
        missing = httpx.Response(404, json={"error": "no /api/ops/a/pipeline"})
        server = self.fake(missing, missing)
        for tool in ("get_pipeline", "get_debrief"):
            self.assertIn("does not have this feature", self.error(server, tool, op="a"))


class WaitTest(McpCase):
    def test_it_ends_when_a_build_has(self):
        def seen(status, running=None):
            step = {"id": "build", "status": status, "at": status}
            return [{"steps": [step], "running": running and {"step": running}}, {"comments": []}, []]
        server = self.fake(*seen("todo"), *seen("running", "build"), *seen("ok"))
        with mock.patch.object(mcp_server, "WAIT_STEP_S", 0.01):
            got = self.ok(server, "wait_for_modder", op="a", seconds=5)
        self.assertEqual((got["changed"], got["steps"], got["running"]), (["trial"], {"build": "ok"}, None))

    def test_what_was_done_before_the_call_ends_it_at_once(self):
        def seen(status):
            return [{"steps": [{"id": "build", "status": status, "at": status}], "running": None}, {"comments": []}, []]
        server = self.fake({"id": "p1", "checks": []}, *seen("todo"), *seen("failed"))
        self.ok(server, "propose_change", op="a", patch=PATCH, summary="Why.")
        self.assertEqual(self.ok(server, "wait_for_modder", op="a", seconds=60)["changed"], ["proposals"])
        self.assertEqual(self.ok(server, "wait_for_modder", op="a", seconds=60)["changed"], ["trial"])


class RealStudio(McpCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {workspace.ENV_HOME: str(Path(tmp.name).resolve() / "ops")})
        patcher.start()
        self.addCleanup(patcher.stop)
        compiler = types.SimpleNamespace(check=self.check)
        app = create_app(compile=compiler)
        self.http = page(app)                   # the modder, on the page
        self.agent = page(app, access.AGENT)    # the MCP server, with the agent's key
        self.during_checks = lambda: None
        self.op = self.http.post("/api/ops", json={"name": "Hold the Neck", "map": "Geisa"}).json()["id"]
        self.url = f"/api/ops/{self.op}"

    def check(self, doc, **_):
        self.during_checks()
        return [types.SimpleNamespace(id="name", ok=doc.identity.name != "Bad", message="name", where=None)]

    def edit(self, name="Edited by hand"):
        answer = self.http.post(f"{self.url}/patch", json={"patch": [PATCH[0] | {"value": name}]})
        self.assertEqual(answer.status_code, 200, answer.text)

    def propose(self, **changes):
        return self.http.post(f"{self.url}/ai/proposals",
                              json={"patch": PATCH, "summary": "Why.", "author": "ai:mcp"} | changes)

    def test_from_proposal_to_apply(self):
        server = mcp_server.create_server(self.agent)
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
        server = mcp_server.create_server(self.agent)
        self.ok(server, "get_operation", op=self.op)
        self.ok(server, "propose_change", op=self.op, patch=PATCH, summary="Why.")
        self.edit()
        for tool, more in (("run_checks", {}), ("propose_change", {"summary": "Why."})):
            self.assertIn("read it again", self.error(server, tool, op=self.op, patch=PATCH, **more))
        self.assertTrue((self.ok(server, "list_proposals", op=self.op))[0]["stale"])
        self.ok(server, "get_operation", op=self.op)
        self.ok(server, "propose_change", op=self.op, patch=PATCH, summary="Why.")

    def test_a_version_that_only_adds_a_trial_is_no_edit(self):
        server = mcp_server.create_server(self.agent)
        self.ok(server, "get_operation", op=self.op)
        folder = workspace.op_dir(self.op)
        (folder / "trials").mkdir()
        (folder / "trials" / "1.json").write_text("{}", encoding="utf-8")
        head = history.commit(folder, "Build 1: failed")
        self.ok(server, "propose_change", op=self.op, patch=PATCH, summary="Why.")
        card, = self.http.get(f"{self.url}/ai/proposals").json()
        self.assertEqual(card["head"], head)
        self.assertEqual(self.http.post(f"{self.url}/ai/proposals/{card['id']}/apply").status_code, 200)

    def test_an_edit_during_the_checks_is_refused(self):
        self.during_checks = self.edit
        self.assertEqual(self.propose().status_code, 409)
        self.assertEqual(self.http.get(f"{self.url}/ai/proposals").json(), [])

    def test_failing_checks_are_reported_and_shown(self):
        server = mcp_server.create_server(self.agent)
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

    def test_proposals_made_in_the_server_are_listed_too(self):
        self.http.app.state.studio.proposals[self.op]["p"] = {
            "patch": PATCH, "summary": "s", "head": "h", "author": "ai:local"}
        self.assertEqual(self.http.get(f"{self.url}/ai/proposals").json(), [
            {"id": "p", "patch": PATCH, "summary": "s", "head": "h", "author": "ai:local", "checks": None}])


    def test_comments(self):
        server = mcp_server.create_server(self.agent)
        for op in (self.op, None):
            self.assertEqual(self.http.post("/api/comments", json=NOTE | {"op": op}).status_code, 200)
        self.assertEqual(len(self.ok(server, "list_comments")), 2)
        note, = self.ok(server, "list_comments", op=self.op, status="open")
        self.assertEqual({k: note[k] for k in ("text", "tab", "element_text", "pointer", "map", "element", "replies")}, {
            "text": "Too close.", "tab": "map", "element_text": "Neck mid", "pointer": "/points/0", "map": [412, 530],
            "element": "#map", "replies": []})
        self.ok(server, "resolve_comment", id=note["id"])
        self.assertEqual(self.ok(server, "list_comments", op=self.op, status="open"), [])
        self.assertEqual(self.ok(server, "list_comments", op=self.op, status="resolved")[0]["id"], note["id"])
        self.assertIn("no such comment", self.error(server, "resolve_comment", id="nope"))

    def test_agent_status(self):
        def status():
            return self.http.get("/api/agent/status").json()

        self.assertEqual(status(), {"last_seen": None, "name": None})   # the page's own requests do not count
        server = mcp_server.create_server(self.agent)

        async def named(name):
            async with Client(server, client_info=Implementation(name=name, version="1")) as client:
                await client.call_tool("list_operations", {})
        asyncio.run(named("Zoë's client"))
        self.assertEqual(status()["name"], "Zoë's client")
        self.assertTrue(status()["last_seen"])
        refused = self.http.get("/api/ops", headers={"X-Studio-Agent": "x", "Origin": "http://elsewhere.example"})
        self.assertEqual((refused.status_code, status()["name"]), (403, "Zoë's client"))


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
