"""The browser UI's static rules, and the mock server it is developed against."""
import re
import unittest

import mock_api
from fastapi.testclient import TestClient

from modkit.studio import pipeline, playsheet
from modkit.studio.server import create_app

SCRIPTS = sorted((mock_api.WEB / "js").glob("*.js"))


class TestWebFiles(unittest.TestCase):
    def test_every_import_names_an_export(self):
        for path in SCRIPTS:
            text = path.read_text("utf-8")
            for names, source in re.findall(r"import (.+?) from '(.+?)';", text, re.S):
                target = path.parent / source
                self.assertTrue(target.is_file(), f"{path.name} imports {source}")
                exported = set(re.findall(r"^export (?:async )?(?:const|let|function) ([\w$]+)", target.read_text("utf-8"), re.M))
                wanted = set() if names.startswith("*") else set(re.findall(r"[\w$]+", names))
                self.assertLessEqual(wanted, exported, f"{path.name} from {source}")

    def test_nothing_is_fetched_from_elsewhere(self):
        for path in [*SCRIPTS, mock_api.WEB / "index.html", mock_api.WEB / "style.css", mock_api.WEB / "theme.css"]:
            urls = re.findall(r"https?://[^\s'\"]+", path.read_text("utf-8"))
            self.assertEqual([u for u in urls if u != "http://www.w3.org/2000/svg"], [], path.name)

    def test_text_never_becomes_markup(self):
        for path in SCRIPTS:
            self.assertNotRegex(path.read_text("utf-8"), r"innerHTML|outerHTML|insertAdjacentHTML|document\.write", path.name)


class TestMapAndForces(unittest.TestCase):
    """The map's boxes and the unit rows against the routes they read (Contract 3)."""

    def setUp(self):
        self.js = {path.stem: path.read_text("utf-8") for path in SCRIPTS}

    def test_its_calls_are_routes_of_the_server_and_the_mock(self):
        calls = re.findall(r"call\('GET', [`'](/(?:maps|units|symbols)[^`'?]*)", self.js["api"])
        self.assertEqual(len(calls), 5)
        for app in (create_app(), mock_api.create_mock()):
            served = {re.sub(r"\{\w+\}", "{}", path) for path in app.openapi()["paths"]}
            for path in calls:
                self.assertIn("/api" + re.sub(r"\$\{\w+\(\w+\)\}", "{}", path), served)

    def test_a_dragged_area_gives_way_to_one_the_map_allows(self):
        settle = re.search(r"async function settleCut\(.+?\n\}", self.js["map"], re.S).group(0)
        self.assertIn("nearest(boxes, box)", settle)
        self.assertNotIn("setCut(box)", settle)
        self.assertRegex(self.js["map"], r"put\(doc\.map, 'cut', box, 'map'\)")
        self.assertIn("top === 'map' && a === 'cut'", self.js["doc"])   # its failed check leads to it

    def test_every_handle_has_its_cursor(self):
        grips = re.findall(r"'(\w+)'", re.search(r"GRIPS = \[(.+?)\]", self.js["boxes"]).group(1))
        self.assertEqual(set(grips), {"n", "e", "s", "w", "nw", "ne", "se", "sw"})
        style = (mock_api.WEB / "style.css").read_text("utf-8")
        for grip in grips:
            self.assertRegex(style, rf"\.handle\.{grip}\b[^}}]*cursor:\w+-resize")

    def test_every_unit_is_shown_by_name_and_picture(self):
        for name in ("forces", "combo"):
            self.assertRegex(self.js[name], r"\bcard\(")
            self.assertRegex(self.js[name], r"\babout\(")
        self.assertIn("No picture", self.js["units"])


class TestBuildTab(unittest.TestCase):
    """The Build tab against the server's side of the trial loop (Contract 4)."""

    def setUp(self):
        self.page, self.loop, self.api = (
            (mock_api.WEB / "js" / f"{name}.js").read_text("utf-8") for name in ("build", "pipeline", "api"))

    def keys(self, name):
        body = re.search(rf"^const {name} = \{{(.+?)\}};", self.page, re.S | re.M).group(1)
        return set(re.findall(r"(\w+): (?=\[|')", body))

    def test_its_calls_are_routes_of_the_server(self):
        served = {(method.upper(), re.sub(r"\{\w+\}", "{}", path)) for path, item in create_app().openapi()["paths"].items()
                  for method in item}
        calls = re.findall(r"call\('(\w+)', `\$\{op\(id\)\}(/pipeline[^`]*)`", self.api)
        self.assertEqual(len(calls), 6)
        for method, path in calls:
            self.assertIn((method, "/api/ops/{}" + re.sub(r"\$\{\w+\}", "{}", path)), served)

    def test_it_has_words_for_every_outcome_and_group(self):
        def outcome(menu="yes", loaded="yes", end="yes", error=""):
            return pipeline.outcome({"reached_menu": menu, "loaded": loaded, "played_to_end": end, "error_text": error,
                                     "lines": []})
        outcomes = {outcome(), outcome(menu="no"), outcome(loaded="no"), outcome(end="no"), outcome(end="unknown"),
                    outcome(error="x")}
        self.assertEqual(self.keys("OUTCOMES"), outcomes)
        self.assertEqual(self.keys("GROUPS"), set(playsheet.GROUPS))
        steps = re.findall(r"'(\w+)'", re.search(r"STEPS = \[(.+?)\]", self.loop).group(1))
        self.assertEqual([s for s in steps if s != "play"], list(pipeline.STEPS))

    def test_it_asks_for_no_ai(self):
        self.assertIn("/pipeline/diagnose`, {});", self.api)
        self.assertNotIn("provider", self.page + self.loop)


class TestMock(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = mock_api.create_mock()

    def setUp(self):
        self.http = TestClient(self.app)

    def test_serves_the_page_and_its_modules(self):
        self.assertIn("js/main.js", self.http.get("/").text)
        self.assertTrue(self.http.get("/js/main.js").headers["content-type"].startswith("text/javascript"))
        self.assertTrue(self.http.get("/api/maps/DemoValley/picture").content.startswith(b"\x89PNG"))

    def test_units_have_names_pictures_and_symbols(self):
        symbols = self.http.get("/api/symbols").json()
        for unit in self.http.get("/api/units?q=mk").json():
            self.assertEqual(self.http.get(f"/api/units/{unit['id']}").json(), unit)
            self.assertIn(unit["symbol"], symbols["icons"])
            if unit["image"]:
                self.assertTrue(self.http.get(unit["image"]).content.startswith(b"\x89PNG"))
        self.assertEqual(self.http.get("/api/units/None").status_code, 404)
        boxes = self.http.get("/api/maps/DemoValley/cuts").json()["boxes"]
        self.assertTrue(all(x0 < x1 and y0 < y1 for x0, y0, x1, y1 in boxes))

    def test_patch_history_and_restore(self):
        made = self.http.post("/api/ops", json={"name": "Patch Test", "map": "DemoValley"}).json()
        url = f"/api/ops/{made['id']}"
        step = {"op": "add", "path": "/points/-", "value": {"id": "A", "at": [1, 2], "label": ""}}
        done = self.http.post(f"{url}/patch", json={"patch": [step], "message": "Add point A", "author": "hand"}).json()
        self.assertEqual(done["doc"]["points"], [step["value"]])
        self.assertEqual(self.http.get(f"{url}/history").json()[0]["message"], "Add point A")
        back = self.http.post(f"{url}/restore", json={"sha": made["head"]}).json()
        self.assertEqual(back["doc"], made["doc"])
        bad = self.http.post(f"{url}/patch", json={"patch": [{"op": "remove", "path": "/points/9"}], "message": "", "author": "hand"})
        self.assertEqual(bad.status_code, 422)
        self.assertIn("error", bad.json())

    def test_a_proposal_changes_nothing_until_applied(self):
        url = "/api/ops/demo-ridge"
        before = self.http.get(url).json()
        said = {"provider": "demo-ai", "messages": [{"role": "user", "content": "flank"}]}
        proposal = self.http.post(f"{url}/ai/chat", json=said).json()["proposal"]
        self.assertEqual(self.http.get(url).json(), before)
        after = self.http.post(f"{url}/ai/proposals/{proposal['id']}/apply").json()
        self.assertIn("FORD", [p["id"] for p in after["doc"]["points"]])
        self.assertEqual(self.http.get(f"{url}/history").json()[0]["author"], "ai:demo-ai")

    def test_a_key_is_never_returned(self):
        sent = {"id": "x", "kind": "openai", "model": "m", "base_url": None, "api_key": "k"}
        got = self.http.put("/api/ai/providers", json=[sent]).json()
        self.assertEqual(got, [{"id": "x", "kind": "openai", "model": "m", "base_url": None, "configured": True, "has_key": True}])


if __name__ == "__main__":
    unittest.main()
