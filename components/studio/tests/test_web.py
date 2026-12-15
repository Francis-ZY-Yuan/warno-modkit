"""The browser UI's static rules, and the mock server it is developed against."""
import json
import re
import shutil
import subprocess
import types
import unittest
from unittest import mock

import mock_api
from fastapi import FastAPI
from fastapi.testclient import TestClient

from modkit.core import trad
from modkit.ops import storyboard
from modkit.ops.operation import design, page as design_page, doc as opdoc, playsheet, trials
from modkit.studio import pipeline, routes_marks, stock
from modkit.studio.server import create_app

WORDS = json.loads((mock_api.WEB / "i18n" / "en.json").read_text("utf-8"))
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
        self.assertEqual(len(calls), 6)
        for app in (create_app(), mock_api.create_mock()):
            served = {re.sub(r"\{\w+\}", "{}", path) for path in app.openapi()["paths"]}
            for path in calls:
                self.assertIn("/api" + re.sub(r"\$\{\w+\(\w+\)\}", "{}", path), served)

    def test_the_playable_area_is_chosen_not_dragged(self):
        self.assertIn("&& hit !== 'cut'", re.search(r"const holds = .+?;", self.js["map"], re.S).group(0))
        self.assertIn("boxAt(areas(), ", self.js["map"])   # the map offers what the list does
        self.assertIn("choose: chooseArea", self.js["map"])
        self.assertNotIn("data-grip", re.search(r"function cut\(\).+?\n  \}", self.js["shapes"], re.S).group(0))
        self.assertIn("t('areas.why')", self.js["areas"])
        self.assertRegex(self.js["map"], r"put\(doc\.map, 'cut', box, 'map'\)")
        self.assertIn("top === 'map' && a === 'cut'", self.js["doc"])   # its failed check leads to it

    def test_the_examples_are_listed_with_the_operations(self):
        # The start screen is a grid of two columns, the lists and the narrow one of the ways to a new Operation: the
        # examples go in the lists' column, or they push the new Operation's form under the lists.
        start = self.js["start"]
        opened = start.index("h('div', { class: 'lists' }") + len("h(")
        depth, end = 1, opened
        while depth:
            depth += {"(": 1, ")": -1}.get(start[end], 0)
            end += 1
        lists = start[opened:end]
        self.assertIn("t('operations')", lists)
        self.assertIn("class: 'examples'", lists)
        self.assertNotIn("class: 'ways'", lists)
        self.assertIn("class: 'ways'", start[end:])

    def test_every_handle_has_its_cursor(self):
        grips = re.findall(r"'(\w+)'", re.search(r"GRIPS = \[(.+?)\]", self.js["boxes"]).group(1))
        self.assertEqual(set(grips), {"n", "e", "s", "w", "nw", "ne", "se", "sw"})
        style = (mock_api.WEB / "style.css").read_text("utf-8")
        for grip in grips:
            self.assertRegex(style, rf"\.handle\.{grip}\b[^}}]*cursor:\w+-resize")

    def test_every_unit_is_shown_by_name_and_picture(self):
        for name in ("forces", "chooser"):
            self.assertRegex(self.js[name], r"\bcard\(")
            self.assertRegex(self.js[name], r"\babout\(")
        self.assertIn("t('units.noPicture')", self.js["units"])


class TestForcesByHand(unittest.TestCase):
    """What the Forces page adds, against the document's models and the authoring page's."""

    def setUp(self):
        self.js = {path.stem: path.read_text("utf-8") for path in SCRIPTS}

    def test_a_new_arrival_is_one_the_document_takes(self):
        made = re.search(r"function made\(.+?\n\}", self.js["arrivals"], re.S).group(0).rsplit("return", 1)[1]
        self.assertEqual(set(re.findall(r"\b(id|kind|start|end)\b(?=[:, ])", made)), set(opdoc.Arrival.model_fields))
        self.assertIn("top === 'arrivals'", self.js["doc"])   # its failed check leads to it

    def test_every_table_can_be_reordered(self):
        for name, count in (("forces", 1), ("arrivals", 1), ("oob", 3)):
            self.assertEqual(len(re.findall(r"\bmovers\(", self.js[name])), count, name)

    def test_a_started_order_of_battle_makes_an_authoring_page(self):
        doc = opdoc.new("Plan", "Geisa")
        self.assertIn("{ heading: t('oob.heading'), oob: [", self.js["oob"])
        self.assertIn("{ name, when: '', note: '', units: [] }", self.js["oob"])
        self.assertIn("[1, nameOf(id), id]", self.js["oob"])
        group = {"name": "First", "when": "", "note": "", "units": [[1, "A tank", "SomeTank"]]}
        doc.page.sections = [{"heading": "Order of battle", "oob": [{"title": "Player", "style": "player", "groups": [group]},
                                                                    {"title": "Enemy", "style": "enemy", "groups": []}]}]
        storyboard.Spec.read(design_page.to_storyboard(doc))

    def test_no_redraw_takes_an_open_list(self):
        self.assertIn("if (pressed || picking) return;", self.js["store"])
        chooser = self.js["chooser"]
        self.assertIn("hold(true)", chooser)
        self.assertIn("hold(false)", re.search(r"function closing\(\).+?\n\}", chooser, re.S).group(0))
        self.assertIn("if (e.newState === 'closed') closing();", chooser)   # however it closes

    def test_the_chooser_reads_the_fields_of_the_unit_list(self):
        http = TestClient(mock_api.create_mock())
        facets, unit = http.get("/api/units/facets").json(), http.get("/api/units").json()[0]
        self.assertEqual(set(unit), set(stock._row("A", None, {}, (), {})))
        for name in ("nation", "category", "cost", "command", "carries", "divisions"):
            self.assertIn(name, unit)
            self.assertRegex(self.js["chooser"], rf"\bu\.{name}\b")
        for name in set(facets) - {"total"}:
            self.assertIn(f"facets.{name}", self.js["chooser"])
        for path in SCRIPTS:    # one way to pick a unit: nothing else reads the list
            if path.stem not in ("chooser", "api"):
                self.assertNotIn("api.units(", path.read_text("utf-8"), path.name)


    def test_boxes_move_and_resize_by_key(self):
        nudge = re.search(r"function nudge\(e\).+?\n\}", self.js["map"], re.S).group(0)
        self.assertIn("!['zone', 'point'].includes(sel?.type)", nudge)   # the playable area is chosen from a list
        self.assertNotIn("edit(", nudge)            # presses that follow each other are one change, made by settleNudge
        self.assertIn("if (nudge(e)) return;", self.js["map"])

    def test_a_dragged_phase_checks_its_rows(self):
        self.assertIn("moved(doc, ['phases'], i, to, phases)", self.js["phases"])
        self.assertIn("!still(doc, [...list, i], rows[i])", self.js["editors"])


class TestRecipeByHand(unittest.TestCase):
    """The forms of the recipe and its beats against the models the compiler reads (opdoc)."""

    def setUp(self):
        self.js = {path.stem: path.read_text("utf-8") for path in SCRIPTS}

    def test_every_setting_has_its_field(self):
        beats = self.js["beats"]
        for model in (opdoc.HoldParams, opdoc.WaveParams, opdoc.HintParams, opdoc.WaveUnit):
            for name in model.model_fields:
                self.assertRegex(beats, rf"\b{name}\b", model.__name__)
        self.assertLessEqual({f"beat.{kind}" for kind in opdoc.BEAT_KINDS}, set(WORDS))
        self.assertEqual(re.findall(r"^const \w+ = '(Scripting/\w+)'", beats, re.M), [opdoc.DIALOG_DICT, opdoc.LOC_DICT])

    def test_the_usual_values_shown_are_the_compilers(self):
        for name, usual in re.findall(r"amount\('(\w+)', (\d+)\)", self.js["beats"]):
            self.assertEqual(int(usual), opdoc.HoldParams.model_fields[name].default)
        self.assertIn(f"leg_timeout_s ?? {opdoc.WaveParams.model_fields['leg_timeout_s'].default}", self.js["beats"])

    def test_a_token_it_makes_fits_the_game(self):
        self.assertIn("`${doc.identity.prefix}_msg${n}`", self.js["beats"])
        trad.token_key("abc_msg99")   # the longest prefix

    def test_the_flow_strip_moves_a_beat_as_its_field_does(self):
        self.assertIn("moveBeat(b, to)", self.js["flow"])
        self.assertEqual(self.js["beats"].count("s => moveBeat(b, s)"), 2)
        self.assertIn("top === 'flow' ? 'implementation'", self.js["doc"])


class TestPlan(unittest.TestCase):
    """The marks on the map against the document's (Contract 5)."""

    def setUp(self):
        self.js = {path.stem: path.read_text("utf-8") for path in SCRIPTS}

    def keys(self, name):
        kept = re.search(rf"const {name} = ([{{\[].+?[}}\]]);", self.js["marks"], re.S).group(1)
        return re.findall(r"(\w+): '", kept) if kept[0] == "{" else re.findall(r"'(\w+)'", kept)

    def test_every_kind_of_mark_can_be_made_and_drawn(self):
        self.assertEqual(set(self.keys("KINDS")), set(storyboard.MARKS))
        shapes = re.search(r"\{ ([\w, ]+) \}\[m\.kind\]", self.js["markshapes"]).group(1).split(", ")
        self.assertEqual({*shapes, "label"}, set(storyboard.MARKS))
        self.assertLessEqual({f"mark.{kind}" for kind in storyboard.MARKS}, set(WORDS))
        self.assertEqual(self.keys("STYLES"), list(design.STYLES))

    def test_a_new_mark_is_one_the_document_takes(self):
        made = re.search(r"export function newMark.+?\n\}", self.js["marks"], re.S).group(0)
        fields = set(re.findall(r"[{,(] ?(id|kind|at|style|phases|side|unit|symbol|text)\b", made))
        self.assertLessEqual({"id", "kind", "at", "style", "phases", "side"}, fields)
        self.assertLessEqual(fields, set(design.MarkDef.model_fields))
        self.assertIn("[] : [phase]", made)   # it shows in the phase that is looked at

    def test_the_layers_can_be_switched(self):
        layers = re.search(r"layers: \{(.+?)\}", self.js["store"]).group(1)
        for name in ("Picture", "Playable area", "Zones", "Points", "Marks"):
            self.assertIn(name, layers)

    def test_a_symbol_the_studio_lacks_is_named(self):
        doc = opdoc.new("Plan", "Geisa")
        doc.marks = [design.MarkDef(id="a", kind="units", at=(1, 1), symbol="armor", side="enemy"),
                     design.MarkDef(id="b", kind="units", at=(1, 1), symbol="dragon")]
        found = [(message, where) for id_, message, where in design.faults(doc, None) if id_ == "design-marks"]
        self.assertEqual([where for _, where in found], [("marks", 1, "symbol"), ("marks", 1, "side")])

    def test_stock_zones_are_those_the_plan_names(self):
        doc = opdoc.new("Plan", "Geisa")
        app = FastAPI()
        app.include_router(routes_marks.router(types.SimpleNamespace(load=lambda _id: (doc, "head"))))
        url = "/api/ops/plan/stock-zones"
        self.assertEqual(TestClient(app).get(url).json(), [])   # none named: the extraction is not read
        doc.page.map = {"command_zones": [{"stock": "TOWN", "name": "Town"}]}
        ring = ((0, 0), (4, 0), (4, 4), (0, 0))
        layout = storyboard.Layout(ring, (storyboard.Zone("TOWN", ring, points=2), storyboard.Zone("MILL", ring, points=1)), ())
        with mock.patch.object(storyboard.StockSource, "layout", return_value=layout):
            self.assertEqual(TestClient(app).get(url).json(), [{"name": "Town", "points": 2, "ring": [[0, 0], [4, 0], [4, 4]]}])
        with mock.patch.object(storyboard.StockSource, "layout", side_effect=FileNotFoundError("none")):
            self.assertEqual(TestClient(app).get(url).status_code, 503)


class TestBuildTab(unittest.TestCase):
    """The Build tab against the server's side of the trial loop (Contract 4)."""

    def setUp(self):
        self.page, self.loop, self.api = (
            (mock_api.WEB / "js" / f"{name}.js").read_text("utf-8") for name in ("build", "pipeline", "api"))

    def keys(self, name):
        body = re.search(rf"^const {name} = \{{(.+?)\}};", self.page, re.S | re.M).group(1)
        return set(re.findall(r"(\w+): '", body))

    def test_its_calls_are_routes_of_the_server(self):
        served = {(method.upper(), re.sub(r"\{\w+\}", "{}", path)) for path, item in create_app().openapi()["paths"].items()
                  for method in item}
        calls = re.findall(r"call\('(\w+)', `\$\{op\(id\)\}(/pipeline[^`]*)`", self.api)
        self.assertEqual(len(calls), 8)
        for method, path in calls:
            self.assertIn((method, "/api/ops/{}" + re.sub(r"\$\{\w+\}", "{}", path.partition("?")[0])), served)

    def test_it_has_words_for_every_outcome_and_group(self):
        def outcome(menu="yes", loaded="yes", end="yes", error=""):
            return trials.outcome({"reached_menu": menu, "loaded": loaded, "played_to_end": end, "error_text": error,
                                     "lines": []})
        outcomes = {outcome(), outcome(menu="no"), outcome(loaded="no"), outcome(end="no"), outcome(end="unknown"),
                    outcome(error="x")}
        self.assertEqual(self.keys("OUTCOMES"), outcomes)
        self.assertLessEqual({f"outcome.{x}" for x in outcomes} | {f"sheet.{x}" for x in playsheet.GROUPS}, set(WORDS))
        steps = re.findall(r"'(\w+)'", re.search(r"STEPS = \[(.+?)\]", self.loop).group(1))
        self.assertEqual([s for s in steps if s != "play"], list(pipeline.STEPS))

    def test_it_asks_for_no_ai(self):
        self.assertIn("/pipeline/diagnose`, {});", self.api)
        self.assertNotIn("provider", self.page + self.loop)


class TestRoute(unittest.TestCase):
    """The navigation and the design's pages against the workflow and the document (Contract 5)."""

    def setUp(self):
        self.js = {path.stem: path.read_text("utf-8") for path in SCRIPTS}

    def test_the_navigation_is_the_workflow(self):
        table = re.search(r"const STEPS = \{(.+?)\n\};", self.js["route"], re.S).group(1)
        shown = [(id_, tab, WORDS[f"step.{id_}"]) for id_, tab in re.findall(r"(\w+): '(\w+)'", table)]
        http = TestClient(mock_api.create_mock())
        steps = http.get("/api/ops/demo-ridge/workflow").json()["steps"]
        self.assertEqual([(id_, name) for id_, _, name in shown], [(s["id"], s["title"]) for s in steps])
        page = (mock_api.WEB / "index.html").read_text("utf-8")
        pages = re.search(r"const PAGES = \{(.+?)\};", self.js["main"], re.S).group(1)
        for tab in [*(tab for _, tab, _ in shown), "history"]:
            self.assertIn(f'<div id="{tab}"', page)
            self.assertIn(f"{tab}: draw", pages)
        states = set(re.findall(r"(\w+): '", re.search(r"const COLOURS = \{(.+?)\};", self.js["route"]).group(1)))
        self.assertEqual(states, {"empty", "started", "ready", "problems"})
        self.assertLessEqual({f"state.{x}" for x in states}, set(WORDS))

    def test_its_calls_are_routes_of_the_server_and_the_mock(self):
        for app in (create_app(), mock_api.create_mock()):
            served = app.openapi()["paths"]
            self.assertIn("${op(id)}/workflow`", self.js["api"])
            self.assertIn("get", served["/api/ops/{op_id}/workflow"])
            # The authoring page loads in a tab of its own, with a ticket the page asks for with its key.
            self.assertIn("${op(id)}/authoring-page?ticket=${encodeURIComponent(ticket)}`", self.js["api"])
            self.assertIn("${op(id)}/authoring-page/ticket`", self.js["api"])
            self.assertIn("get", served["/api/ops/{op_id}/authoring-page"])
            self.assertIn("post", served["/api/ops/{op_id}/authoring-page/ticket"])
            self.assertIn("post", served["/api/ops/import-storyboard"])

    def test_the_fields_it_edits_are_the_documents(self):
        brief = set(re.findall(r"^  \['(\w+)'", self.js["brief"], re.M)) | {"intent"}
        self.assertEqual(brief, set(design.Brief.model_fields))
        for text, model in (("add(['objectives'], {", design.ObjectiveDef), ("add(['endings'], {", design.EndingDef),
                            ("op: 'add', path: '/phases/-',", design.PhaseDef)):
            made = self.js["phases"].split(text, 1)[1].split("} ", 1)[0].split("}, `", 1)[0]
            for name in model.model_fields:
                self.assertRegex(made, rf"\b{name}\b", model.__name__)

    def test_what_the_page_adds_is_a_document(self):
        http = TestClient(mock_api.create_mock())
        patch = [{"op": "add", "path": "/phases/-", "value": {"id": "3", "name": "After", "time": "", "summary": "",
                                                              "ends_when": "", "deadline": "", "details": []}},
                 {"op": "replace", "path": "/implementation/kind", "value": "code"}]
        before = http.get("/api/ops/demo-ridge/workflow").json()["steps"]
        after = http.post("/api/ops/demo-ridge/patch", json={"patch": patch, "message": "", "author": "hand"}).json()
        opdoc.OpDoc.model_validate(after["doc"])
        now = http.get("/api/ops/demo-ridge/workflow").json()["steps"]
        self.assertGreater(len(now[2]["problems"]), len(before[2]["problems"]))
        self.assertTrue(all(p["where"] for p in now[2]["problems"]))   # each leads to its row

    def test_code_is_not_built_without_asking(self):
        build = re.search(r"export async function build\(\).+?\n\}", self.js["pipeline"], re.S).group(0)
        self.assertLess(build.index("confirm("), build.index("step("))
        self.assertEqual(sum(text.count("api.buildTrial") for text in self.js.values()), 1)


class TestMock(unittest.TestCase):
    def test_it_has_every_route_the_page_calls(self):
        served = {(method.upper(), re.sub(r"\{\w+\}", "{}", path)) for path, item in self.app.openapi()["paths"].items()
                  for method in item}
        text = (mock_api.WEB / "js" / "api.js").read_text("utf-8")
        calls = re.findall(r"call\('(\w+)', (?:[`'](/.*?)[`']|(op\(id\)))[,)]", text.replace("${op(id)}", "/ops/{}"))
        self.assertEqual(len(calls), text.count("call('"))
        for method, path, bare in calls:
            path = "/ops/{}" if bare else re.sub(r"\$\{[^}]*\}", "{}", path.split("?")[0])
            self.assertIn((method, f"/api{path}"), served)

    def test_a_reported_trial_drafts_a_record(self):
        http, url = TestClient(mock_api.create_mock()), "/api/ops/demo-ridge/pipeline"   # its own: a trial stays
        self.assertEqual(http.get(f"{url}/record-draft").status_code, 404)
        http.post(f"{url}/build")
        http.post(f"{url}/debrief", json={"loaded": "no", "error_text": "Fatal error"})
        draft = http.get(f"{url}/record-draft").json()
        self.assertIn("symptom: Fatal error\n", draft["text"])
        self.assertEqual(http.post(f"{url}/record", json={"n": 1, "text": draft["text"]}).json()["id"], draft["id"])

    def test_a_trial_goes_round(self):
        url = "/api/ops/demo-ridge/pipeline"
        self.assertIsNone(self.http.get(url).json()["trial"])
        state = self.http.post(f"{url}/build").json()
        self.assertEqual((state["trial"]["n"], state["changed"]), (1, False))
        self.assertEqual(self.http.post(f"{url}/install").json()["trial"]["steps"]["install"]["status"], "ok")
        lines = [{"id": line["id"], "seen": "seen", "note": ""} for line in state["trial"]["sheet"]["lines"]]
        report = {"reached_menu": "yes", "loaded": "yes", "played_to_end": "yes", "lines": lines, "error_text": "", "text": ""}
        done = self.http.post(f"{url}/debrief", json=report).json()
        self.assertEqual(done["trials"][0]["outcome"], "clean")
        self.assertEqual(self.http.get("/api/ops/demo-ridge/workflow").json()["steps"][6]["state"], "ready")
        self.http.post(f"{url}/diagnose", json={})
        self.assertEqual(self.http.post(f"{url}/build").json()["trial"]["n"], 2)

    def test_its_operation_is_one_the_recipe_reads(self):
        doc = opdoc.OpDoc.model_validate(mock_api.demo_doc())
        for beat in doc.flow.beats:
            opdoc.BEAT_KINDS[beat.kind].model_validate(beat.params)
        self.assertEqual([f for f in design.faults(doc, None) if f[0] == "design-marks"], [])
        self.assertEqual(len(self.http.get("/api/ops/demo-ridge/stock-zones").json()), 1)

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
        proposal = self.http.post(f"{url}/ai/proposals", json={**mock_api.PROPOSAL, "author": "ai:demo-ai"}).json()
        self.assertEqual(self.http.get(url).json(), before)
        after = self.http.post(f"{url}/ai/proposals/{proposal['id']}/apply").json()
        self.assertIn("FORD", [p["id"] for p in after["doc"]["points"]])
        self.assertEqual(self.http.get(f"{url}/history").json()[0]["author"], "ai:demo-ai")


@unittest.skipUnless(shutil.which("node"), "needs Node.js")
class TestLineDiff(unittest.TestCase):
    def test_the_lines_that_change(self):
        before = [f"l{i}" for i in range(12)]
        after = [*before[:5], "new", *before[6:9], *before[10:]]
        script = (f"import {{ lineDiff }} from {json.dumps((mock_api.WEB / 'js' / 'linediff.js').as_uri())};"
                  f"const said = {json.dumps([before, after])}.map(x => x.join('\\n'));"
                  "process.stdout.write(JSON.stringify([lineDiff(...said), lineDiff(said[0], said[0])]));")
        done = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script], capture_output=True, timeout=60, check=True)
        changed, same = json.loads(done.stdout)
        self.assertEqual([kind + line for kind, line in changed],
                         ["\u2026", " l3", " l4", "-l5", "+new", " l6", " l7", " l8", "-l9", " l10", " l11"])
        self.assertEqual(same, [])


if __name__ == "__main__":
    unittest.main()
