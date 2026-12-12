"""The studio's parts together: the real server, document, compiler, history and AI layer, over HTTP."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from modkit.core import paths
from modkit.studio import stock, workspace
from modkit.studio.server import create_app


class RealStudio(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        patcher = mock.patch.dict(os.environ, {workspace.ENV_HOME: str(self.tmp / "ops"),
                                               paths.ENV_BUILD: str(self.tmp / "build")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.http = TestClient(create_app(), base_url="http://127.0.0.1")
        self.made = self.ok(self.http.post("/api/ops", json={"name": "Hold the Neck", "map": "Geisa"}))
        self.op = f"/api/ops/{self.made['id']}"

    def ok(self, answer):
        self.assertEqual(answer.status_code, 200, answer.text)
        return answer.json()

    def patch(self, *steps):
        return self.ok(self.http.post(f"{self.op}/patch", json={"patch": steps, "message": "Edit", "author": "hand"}))


class EditAndBuildTest(RealStudio):
    def test_edit_and_restore(self):
        moved = self.patch({"op": "replace", "path": "/points/0/at", "value": [400, 500]})
        self.assertEqual(moved["doc"]["points"][0]["at"], [400, 500])
        self.assertIsNone(moved["checks"])
        self.assertEqual(self.ok(self.http.get(f"{self.op}/checks"))["head"], moved["head"])
        back = self.ok(self.http.post(f"{self.op}/restore", json={"sha": self.made["head"]}))
        self.assertEqual(back["doc"], self.made["doc"])
        self.assertEqual(len(self.ok(self.http.get(f"{self.op}/history"))), 3)

    @unittest.skipIf(stock.setup_problem(), "no stock data configured")
    def test_checks_pass_and_the_build_writes_a_mod(self):
        self.patch({"op": "add", "path": "/zones/-", "value": {
            "id": "ZONE_1", "kind": "command", "side": "player", "points": 1,
            "ring": [[385, 722], [516, 743], [516, 839], [420, 839]]}})
        results = self.ok(self.http.get(f"{self.op}/checks"))["results"]
        self.assertEqual([c for c in results if not c["ok"]], [])
        done = self.ok(self.http.post(f"{self.op}/build"))
        self.assertTrue(done["ok"], done["log"])
        mod = Path(done["out_dir"]) / self.made["doc"]["identity"]["mod_folder"]
        self.assertTrue((mod / "Config.ini").is_file())
        self.assertEqual(len(list((mod / "Scenarios").glob("*.dat"))), 3)
