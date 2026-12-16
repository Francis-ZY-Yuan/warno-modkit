"""The studio's parts together: the real server, document, compiler, history and proposals, over HTTP."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from modkit.core import paths
from modkit.studio import stock, workspace
from modkit.studio.server import create_app
from page_client import page


SUMMARY = "An enemy tank platoon attacks from the north-east after four minutes."
PATCH = [
    {"op": "add", "path": "/points/-", "value": {"id": "NORTH_EAST", "at": [560, 300], "label": "North-east"}},
    {"op": "add", "path": "/flow/beats/-", "value": {
        "id": "wave1", "kind": "wave", "at_s": 240, "label": "Wave 1",
        "params": {"units": [{"unit": "T72B1_SOV", "count": 2}], "spawn": "NORTH_EAST", "route": ["HOLD"]}}},
]


class RealStudio(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        patcher = mock.patch.dict(os.environ, {workspace.ENV_HOME: str(self.tmp / "ops"),
                                               paths.ENV_BUILD: str(self.tmp / "build")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.http = page(create_app())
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

    def test_a_rename_reaches_the_texts_that_held_the_old_name(self):
        self.patch({"op": "replace", "path": "/texts/SCENARIO_DEFINITION/ht_recap/US", "value": "My own words."})
        doc = self.ok(self.http.post(f"{self.op}/rename", json={"name": "Last Stand"}))["doc"]
        menu = doc["texts"]["SCENARIO_DEFINITION"]
        self.assertEqual((doc["identity"]["name"], menu["ht_name"]["US"], menu["ht_recap"]["US"]),
                         ("Last Stand", "Last Stand", "My own words."))
        self.assertEqual(doc["identity"]["scenario"], self.made["doc"]["identity"]["scenario"])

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


class ProposalTest(RealStudio):
    """A proposal as an AI connected over MCP sends it: checked against the real document, shown, then applied."""

    def ask(self):
        said = {"patch": PATCH, "summary": SUMMARY, "author": "ai:stub"}
        return self.ok(self.http.post(f"{self.op}/ai/proposals", json=said))

    def test_a_proposal_is_checked_shown_and_applied(self):
        proposal = self.ask()
        self.assertEqual((proposal["patch"], proposal["summary"]), (PATCH, SUMMARY))
        self.assertGreater(len(proposal["checks"]), 5)
        self.assertEqual([c for c in proposal["checks"] if not c["ok"] and c["id"] != "setup"], [])
        self.assertEqual(self.ok(self.http.get(self.op)), self.made)

        done = self.ok(self.http.post(f"{self.op}/ai/proposals/{proposal['id']}/apply"))
        self.assertEqual([b["id"] for b in done["doc"]["flow"]["beats"]], ["wave1"])
        newest = self.ok(self.http.get(f"{self.op}/history"))[0]
        self.assertEqual((newest["sha"], newest["message"], newest["author"]),
                         (done["head"], SUMMARY, "ai:stub"))

    def test_a_proposal_for_an_earlier_version_is_refused(self):
        proposal = self.ask()
        now = self.patch({"op": "replace", "path": "/points/0/at", "value": [400, 500]})
        refused = self.http.post(f"{self.op}/ai/proposals/{proposal['id']}/apply")
        self.assertEqual(refused.status_code, 409)
        self.assertEqual(self.ok(self.http.get(self.op))["head"], now["head"])
