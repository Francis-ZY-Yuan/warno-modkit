"""Tests for modkit.studio.places: the names in a design that have no place, and an agent's questions about them."""
import asyncio
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient
from mcp import Client

from modkit.studio import mcp_server, places, workspace
from modkit.studio.server import create_app


class TestNames(unittest.TestCase):
    def test_names_that_read_as_places(self):
        for text, wanted in {
            "Fight for the three towns: Town NE, Village E and Town SE.": ["Town NE", "Village E", "Town SE"],
            "Then fall back to the Anvil and hold.": ["Anvil"],
            "The Soviets attack at dawn in July, and NATO waits.": [],
            "They come through Neck Mid.": ["Neck Mid"],
            "Hold the line. Do not give way to the Soviets.": [],
            "The Old Mill Farm burns.": ["Old Mill Farm"],
        }.items():
            self.assertEqual(places.names_in(text), wanted, text)

    def test_what_rides_and_languages_are_no_places(self):
        self.assertEqual(places.names_in("Squads in BMP-2, teams in BTR-80, scouts in UAZ, engineers in MT-LB, texts in English "
                                         "and in Simplified Chinese, shown in Operations, then on to BOX W."), ["BOX W"])

    def test_spellings_of_one_place(self):
        self.assertEqual(len({places.key(n) for n in ("Neck Mid", "NECK_MID", "the Neck  mid")}), 1)


class TestQuestions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {workspace.ENV_HOME: str(Path(tmp.name).resolve() / "ops")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.http = TestClient(create_app(compile=types.SimpleNamespace(
            check=lambda doc: [], check_document=lambda doc: [], check_design=lambda doc: [])), base_url="http://127.0.0.1")
        self.op = self.http.post("/api/ops", json={"name": "Doors", "map": "Geisa"}).json()["id"]
        self.url = f"/api/ops/{self.op}"

    def patch(self, *steps):
        answer = self.http.post(f"{self.url}/patch", json={"patch": list(steps)})
        self.assertEqual(answer.status_code, 200, answer.text)

    def place(self, label, at):
        self.patch({"op": "add", "path": "/points/-", "value": {"id": f"P{at[0]}", "at": at, "label": label}})

    def get(self):
        return self.http.get(f"{self.url}/places").json()

    def test_the_design_names_a_place(self):
        self.patch({"op": "replace", "path": "/brief/intent", "value": "Hold Town NE, then fall back to the Anvil."})
        self.assertEqual(self.get()["unplaced"], ["Town NE", "Anvil"])
        step = next(s for s in self.http.get(f"{self.url}/workflow").json()["steps"] if s["id"] == "map")
        self.assertIn("Town NE, Anvil", step["reason"])
        self.place("town ne", [650, 232])
        self.assertEqual(self.http.post(f"{self.url}/places/not-here", json={"name": "Anvil"}).json()["unplaced"], [])

    def test_an_agent_asks_and_the_modder_clicks(self):
        server = mcp_server.create_server(self.http)

        def call(tool, **args):
            async def run():
                async with Client(server, raise_exceptions=True) as client:
                    return await client.call_tool(tool, {"op": self.op} | args)
            got = asyncio.run(run())
            self.assertFalse(got.is_error, got.content)
            return got.structured_content
        self.place("Neck Mid", [395, 402])
        asked = call("ask_for_places", places=[{"name": "the neck mid"}, {"name": "Village E", "why": "The second attack."},
                                               {"name": "Atlantis"}])
        self.assertEqual([(p["name"], p["status"], p["at"]) for p in asked["places"]],
                         [("the neck mid", "placed", [395, 402]), ("Village E", "open", None), ("Atlantis", "open", None)])
        self.place("Village E", [700, 475])
        with mock.patch.object(mcp_server, "WAIT_STEP_S", 0.01):
            half = call("wait_for_modder", seconds=1)       # one is still open
            self.assertEqual((half["changed"], [p["status"] for p in half["places"]]), ([], ["placed", "open"]))
            self.http.post(f"{self.url}/places/not-here", json={"name": "Atlantis"})
            done = call("wait_for_modder", seconds=30)
        self.assertEqual(done["changed"], ["places"])
        self.assertIn("not on this map", done["places"][0]["status"])

    def test_asked_again_it_is_one_question_and_open_again(self):
        body = {"author": "ai:x", "places": [{"name": "Town NE"}]}
        first = self.http.post(f"{self.url}/places", json=body).json()["questions"][0]
        self.http.post(f"{self.url}/places/not-here", json={"name": "Town NE"})
        self.assertEqual(self.get()["questions"][0]["status"], "not_here")
        again = self.http.post(f"{self.url}/places", json=body).json()["questions"]
        self.assertEqual(again, [first])

    def test_a_deleted_operation_leaves_no_question(self):
        self.http.post(f"{self.url}/places", json={"author": "ai:x", "places": [{"name": "Town NE"}]})
        self.http.delete(self.url)
        self.assertEqual(self.http.post("/api/ops", json={"name": "Doors", "map": "Geisa"}).json()["id"], self.op)
        self.assertEqual(self.get()["questions"], [])


if __name__ == "__main__":
    unittest.main()
