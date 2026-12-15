"""Tests for modkit.studio.new_ops: an agent proposes an Operation, the modder creates it, the agent learns its id."""
import asyncio
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from mcp import Client

from modkit.ops.operation import examples
from modkit.studio import access, code_package, history, mcp_server, new_ops, workspace
from modkit.studio.server import create_app
from page_client import page


class TestNewOperations(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {workspace.ENV_HOME: str(Path(tmp.name).resolve() / "ops")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.http = page(create_app(compile=types.SimpleNamespace(check=lambda doc, **_: [])))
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


class TestExamples(unittest.TestCase):
    """The worked examples: listed, copied by the modder only, and their code not agreed to by the copy."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {workspace.ENV_HOME: str(Path(tmp.name).resolve() / "ops")})
        patcher.start()
        self.addCleanup(patcher.stop)
        app = create_app(compile=types.SimpleNamespace(check=lambda doc, **_: []))
        self.http, self.agent = page(app), page(app, access.AGENT)
        self.server = mcp_server.create_server(self.agent)

    call = TestNewOperations.call

    def test_listed(self):
        listed = {e["id"]: e for e in self.http.get("/api/examples").json()}
        self.assertLessEqual({"twin-strike", "open-door"}, set(listed))
        self.assertEqual((listed["twin-strike"]["package"], listed["open-door"]["map"]), ("twinstrike", "Geisa"))
        self.assertEqual(self.call("list_examples")["result"], self.http.get("/api/examples").json())

    def test_a_copy_is_the_documents_and_its_code_not_agreed_to(self):
        self.assertEqual(self.agent.post("/api/examples/open-door/copy").status_code, 403)     # only the modder copies
        self.assertEqual(self.http.get("/api/ops").json(), [])
        made = self.http.post("/api/examples/open-door/copy").json()
        folder = workspace.op_dir(made["id"])
        self.assertEqual(made["doc"]["implementation"]["package"], "opendoor")
        shown = examples.folder() / "open-door"
        self.assertEqual((folder / "operation.json").read_bytes(), (shown / "operation.json").read_bytes())
        self.assertEqual(code_package.snapshot(folder), {rel.removeprefix("code/"): data
                                                         for rel, data in examples.files("open-door")[1].items()
                                                         if rel.startswith("code/")})
        self.assertFalse(history.edited(folder, "operation.json"))            # all of it in the first commit
        self.assertFalse(code_package.approved(made["id"], code_package.digest(folder)))
        self.assertEqual(self.http.post("/api/examples/open-door/copy").json()["id"], made["id"] + "-2")
        for wrong in ("nothing", "..", "OPEN-DOOR"):
            self.assertIn(self.http.post(f"/api/examples/{wrong}/copy").status_code, (404, 405), wrong)

    def test_proposed_by_the_agent_and_created_by_the_modder(self):
        self.assertIn("list_examples", self.call("propose_example", example="nothing"))
        pid = self.call("propose_example", example="twin-strike", summary="To start from.")["id"]
        self.assertEqual(self.http.get("/api/ops").json(), [])
        self.assertEqual(self.agent.post(f"/api/proposed-ops/{pid}/accept").status_code, 403)
        made = self.http.post(f"/api/proposed-ops/{pid}/accept").json()
        self.assertEqual(made["doc"]["implementation"]["package"], "twinstrike")
        self.assertTrue((workspace.op_dir(made["id"]) / "code" / "twinstrike" / "op.py").is_file())
        self.assertEqual(self.call("wait_for_modder", seconds=60)["operations"],
                         [{"name": "Operation Twin Strike", "status": "created", "op": made["id"]}])
        wrong = {"name": "X", "map": "Geisa", "author": "ai:x", "example": "twin-strike"}     # not the example's map
        self.assertEqual(self.http.post("/api/proposed-ops", json=wrong).status_code, 422)

    def test_a_copy_takes_no_path_out_of_its_folder(self):
        doc, up = {"operation.json": b"{}"}, ".."     # parts of the hostile paths below, which name nothing here
        for rel in (f"{up}/x.py", f"code/{up}/{up}/x.py", "code/p/.git/config", "/abs.py", "code/p\\x.py",
                    "code/p/c:x.py", "notes.txt", "code/x.py", "code/p/__pycache__/x.pyc"):
            with self.subTest(rel=rel):
                with self.assertRaises(ValueError):
                    workspace.create_from("Copy", doc | {rel: b"x"}, "Copy")
        self.assertEqual(workspace.list_ops(), [])


if __name__ == "__main__":
    unittest.main()
