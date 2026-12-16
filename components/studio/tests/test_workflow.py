"""Tests for modkit.studio.workflow and modkit.studio.routes_design: the steps of an Operation from brief to ship, its
authoring page, and a storyboard opened as an Operation. The server, document and checks are real; no test builds."""
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock


from modkit.core import paths, workshop
from modkit.ops import storyboard
from modkit.ops.operation import page as design_page, doc as opdoc
from modkit.ops.operation import folder as operation_folder
from modkit.studio import workflow, workspace
from modkit.studio.server import create_app
from page_client import page

TWIN_STRIKE = Path(__file__).parents[2] / "ops" / "examples" / "twin-strike" / "operation.json"
IDS = ["brief", "map", "phases", "forces", "presentation", "implementation", "build", "ship"]
DESIGN = {"brief": {"intent": "Loud", "goals": ["Short"]},
          "phases": [{"id": "1", "name": "Hold", "ends_when": "Timer", "deadline": "10 min"}],
          "objectives": [{"id": "P1", "text": "Hold", "phases": ["1"]}],
          "endings": [{"id": "w", "kind": "win"}, {"id": "l", "kind": "loss"}]}


def loop(**steps):
    """The state of the trials: one trial with the steps given, or none."""
    trial = {"n": 1, "steps": {"build": None, "install": None, "debrief": None, "diagnose": None, **steps}}
    return {"running": None, "changed": False, "trial": trial if steps else None, "forces": None}


class RoutesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {workspace.ENV_HOME: str(Path(tmp.name) / "ops")})
        env.start()
        self.addCleanup(env.stop)
        self.http = page(create_app())

    def ok(self, answer):
        self.assertEqual(answer.status_code, 200, answer.text)
        return answer.json()

    def new(self):
        return self.ok(self.http.post("/api/ops", json={"name": "Hold On", "map": "Geisa"}))["id"]

    def put(self, op, **fields):
        self.ok(self.http.post(f"/api/ops/{op}/patch", json={"patch": [
            {"op": "add", "path": f"/{k}", "value": v} for k, v in fields.items()]}))

    def steps(self, op):
        got = self.ok(self.http.get(f"/api/ops/{op}/workflow"))
        self.assertEqual([s["id"] for s in got["steps"]], IDS)
        self.assertEqual(got["head"], self.ok(self.http.get(f"/api/ops/{op}"))["head"])
        return {s["id"]: s for s in got["steps"]}

    def test_a_new_operation(self):
        steps = self.steps(self.new())
        self.assertEqual({k: s["state"] for k, s in steps.items()}, {
            "brief": "empty", "map": "started", "phases": "empty", "forces": "ready", "presentation": "ready",
            "implementation": "ready", "build": "empty", "ship": "empty"})
        self.assertTrue(all(s["reason"] for s in steps.values()))
        self.assertEqual([n["id"] for n in steps["ship"]["needs"]], ["played", "item", "page", "preview", "note"])
        self.assertEqual({k: tuple(s["skills"]) for k, s in steps.items()}, workflow.SKILLS)

    def test_each_steps_skills_are_the_studio_skills_table(self):
        """The skills a step names are the warno-studio skill's table, and each is a skill of a component."""
        root = Path(__file__).parents[2]
        table = (root / "studio" / "skills" / "warno-studio" / "SKILL.md").read_text("utf-8").split(
            "## Each step and its skills", 1)[1].split("\n## ", 1)[0]
        rows = [[c.strip() for c in line.strip("|").split("|")] for line in table.splitlines() if line.startswith("| ")]
        listed = {step: tuple(re.findall(r"`([\w-]+)`", skills)) for step, skills in rows[2:]}
        titles = {s[0]: s[1] for s in workflow._STEPS} | {"build": "Build and trial", "ship": "Ship"}
        named = {"Before the first": workflow.BEFORE} | {title: workflow.SKILLS[id_] for id_, title in titles.items()}
        # The table puts the brief and the map in one row.
        listed["Brief"] = listed["Map and zones"] = listed.pop("Brief; Map and zones")
        self.assertEqual(listed, named)
        skills = {p.parent.name for p in root.glob("*/skills/*/SKILL.md")}
        self.assertLessEqual({s for names in named.values() for s in names}, skills)

    def test_the_design_fills_in(self):
        op = self.new()
        self.put(op, brief={"intent": "Loud"}, phases=DESIGN["phases"])
        steps = self.steps(op)
        self.assertEqual(steps["brief"]["state"], "started")
        self.assertEqual((steps["phases"]["state"], steps["phases"]["reason"]),
                         ("started", "No objectives and no endings yet"))
        self.put(op, **DESIGN)
        steps = self.steps(op)
        self.assertEqual((steps["brief"]["state"], steps["phases"]["state"]), ("ready", "ready"))
        self.put(op, objectives=[{"id": "P1", "phases": ["9"]}])
        phases = self.steps(op)["phases"]
        self.assertEqual((phases["state"], phases["problems"][0]["where"]), ("problems", "/objectives/0/phases/0"))

    def test_a_missing_translation(self):
        op = self.new()
        self.ok(self.http.post(f"/api/ops/{op}/patch", json={"patch": [
            {"op": "add", "path": "/texts/Scripting~1Dialog/ho_intro/SC", "value": "x"}]}))
        step = self.steps(op)["presentation"]
        self.assertEqual(step["state"], "started")
        self.assertRegex(step["reason"], r"^Texts missing: \d+ in SC$")

    def test_the_texts_and_units_of_code(self):
        op = self.new()
        self.put(op, implementation={"kind": "code", "package": "mission"})
        self.assertIn("a build shows them", self.steps(op)["forces"]["reason"])
        folder = workspace.op_dir(op) / "code" / "mission"
        folder.mkdir(parents=True)
        (folder / "strings.toml").write_text('["Scripting/Dialog".mi_a]\nUS = "Go"\nSC = "x"\n[SCENARIO_DEFINITION.mi_b]\nUS = "Go"\n',
                                             encoding="utf-8")
        (folder / "tuning.toml").write_text("[waves]\nn = 3\n", encoding="utf-8")
        self.assertEqual(self.ok(self.http.get(f"/api/ops/{op}/code/texts")),
                         {"SCENARIO_DEFINITION": {"mi_b": {"US": "Go"}}, "Scripting/Dialog": {"mi_a": {"US": "Go", "SC": "x"}}})
        self.assertEqual(self.steps(op)["presentation"]["reason"], "Texts missing: 1 in SC")

    def test_code_with_the_starters_texts(self):
        op = self.new()
        self.put(op, implementation={"kind": "code", "package": "mission"})
        self.assertEqual(self.steps(op)["presentation"]["state"], "started")
        self.put(op, map={"stock": "Elsewhere", "cut": None})
        self.assertEqual(self.steps(op)["presentation"]["state"], "ready")     # no starter to compare with, and no crash
        self.put(op, map={"stock": "Geisa", "cut": None})
        self.ok(self.http.post(f"/api/ops/{op}/patch", json={"patch": [
            {"op": "replace", "path": "/texts/Scripting~1Dialog/ho_intro/US", "value": "Open the door."}]}))
        self.assertEqual(self.steps(op)["presentation"]["state"], "ready")

    def test_import_twin_strike(self):
        raw = design_page.to_storyboard(opdoc.load(TWIN_STRIKE))     # the example's design, as a storyboard
        made = self.ok(self.http.post("/api/ops/import-storyboard", json=raw))
        self.assertEqual((made["id"], made["doc"]["identity"]["name"]), ("operation-twin-strike", raw["title"]))
        self.assertEqual(self.ok(self.http.get(f"/api/ops/{made['id']}")), made)
        back = self.ok(self.http.get(f"/api/ops/{made['id']}/storyboard"))
        self.assertEqual(storyboard.Spec.read(back), storyboard.Spec.read(raw))
        steps = self.steps(made["id"])
        self.assertEqual((steps["phases"]["state"], steps["forces"]["state"], steps["presentation"]["state"],
                          steps["implementation"]["state"]), ("problems", "ready", "empty", "empty"))

    def test_import_refused(self):
        for body in ({}, {"version": 1}):
            answer = self.http.post("/api/ops/import-storyboard", json=body)
            self.assertEqual(answer.status_code, 422)
            self.assertIn("$", answer.json()["error"])
        self.assertEqual(self.ok(self.http.get("/api/ops")), [])

    def test_the_authoring_page(self):
        op = self.new()
        with mock.patch.object(design_page, "authoring_page", return_value="<p>page</p>"):
            answer = self.http.get(f"/api/ops/{op}/authoring-page")
        self.assertEqual((answer.status_code, answer.text), (200, "<p>page</p>"))
        self.assertTrue(answer.headers["content-type"].startswith("text/html"))
        self.assertIn("default-src 'none'", answer.headers["content-security-policy"])
        with mock.patch.object(design_page, "authoring_page", side_effect=paths.NotConfigured("no extraction")):
            self.assertEqual(self.http.get(f"/api/ops/{op}/authoring-page").status_code, 503)
        self.put(op, brief={"intent": "{nostyle:words}"})
        self.assertEqual(self.http.get(f"/api/ops/{op}/authoring-page").status_code, 422)

    def test_unknown_op(self):
        for path in ("workflow", "storyboard", "authoring-page"):
            self.assertEqual(self.http.get(f"/api/ops/none/{path}").status_code, 404)

    @paths.skip_unless_extracted("basemaps", "_4x3_geisa")
    def test_the_authoring_page_of_a_new_operation(self):
        answer = self.http.get(f"/api/ops/{self.new()}/authoring-page")
        self.assertEqual(answer.status_code, 200, answer.text[:300])
        self.assertIn("Hold On", answer.text)


class TrialAndShipTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.doc = opdoc.new("Hold On", "Geisa")

    def two(self, state):
        build, ship = workflow.steps(self.doc, [], state, self.folder)[-2:]
        return build, ship

    def test_the_trial(self):
        good, bad = {"status": "ok"}, {"status": "failed"}
        for state, want in (
                (loop(build=bad), "problems"), (loop(build=good), "started"),
                (loop(build=good, install=bad), "problems"), (loop(build=good, install=good), "started"),
                (loop(build=good, debrief={"outcome": "trouble"}), "problems"),
                (loop(build=good, debrief={"outcome": "unclear"}), "started"),
                (loop(build=good, debrief={"outcome": "clean"}), "ready"),
                ({**loop(build=good, debrief={"outcome": "clean"}), "changed": True}, "started"),
                (loop(), "empty")):
            with self.subTest(state=state):
                self.assertEqual(self.two(state)[0]["state"], want)

    def test_the_forces_are_the_builds(self):
        mod = {"n": 2, "current": True, "player": {"decks": [], "groups": [
            {"name": "North", "when": "at the start", "units": [{"unit": "A", "count": 3}]}]},
            "enemy": {"decks": [], "groups": []}}
        for current, end in ((True, "enemy 0 units"), (False, "Changed since")):
            steps = workflow.steps(self.doc, [], {**loop(build={"status": "ok"}), "forces": mod | {"current": current}}, self.folder)
            forces = next(s for s in steps if s["id"] == "forces")
            self.assertEqual(forces["state"], "ready")
            self.assertRegex(forces["reason"], f"^In build 2: player 3 units.*{end}$")

    def test_what_shipping_needs(self):
        shop = self.folder / "workshop"
        shop.mkdir()
        (shop / "item.toml").write_text(
            f'id = 0\nmod_name = "{self.doc.identity.mod_folder}"\ntitle = "Hold On"\ndescription = "page.bbcode"\n'
            'preview = "main.jpg"\ngallery = []\nvars = []\nchanges = "changes.toml"\n', encoding="utf-8")
        played = loop(build={"status": "ok"}, debrief={"outcome": "clean"})

        def there():
            return {n["id"]: n["present"] for n in self.two(played)[1]["needs"]}
        self.assertEqual(there(), {"played": True, "item": True, "page": False, "preview": False, "note": False})
        (shop / "page.bbcode").write_text("A page", encoding="utf-8")
        (shop / "main.jpg").write_bytes(b"jpg")
        (shop / "changes.toml").write_text('[next]\nnote = "First"\n', encoding="utf-8")
        self.assertEqual(self.two(played)[1]["state"], "ready")
        self.doc.identity.mod_folder = "Other"
        self.assertFalse(there()["item"])

    def test_the_workshop_id_a_build_gets(self):
        self.assertEqual(operation_folder.workshop_id(self.folder), 0)
        shop = self.folder / "workshop"
        shop.mkdir()
        (shop / "item.toml").write_text("id = 7\n", encoding="utf-8")                # missing fields: 0
        self.assertEqual(operation_folder.workshop_id(self.folder), 0)
        (shop / "item.toml").write_text(
            f'id = 3838528915\nmod_name = "{self.doc.identity.mod_folder}"\ntitle = "Hold On"\n'
            'description = "page.bbcode"\npreview = "main.jpg"\ngallery = []\nvars = []\n', encoding="utf-8")
        self.assertEqual(operation_folder.workshop_id(self.folder), 3838528915)

    def test_shipping_checks_the_item_as_the_kit_does(self):
        shop = self.folder / "workshop"
        shop.mkdir()
        (shop / "page.bbcode").write_text("A page {{missing}}", encoding="utf-8")
        (shop / "main.bmp").write_bytes(b"bmp")
        (shop / "changes.toml").write_text('[next]\nnote = "First"\n', encoding="utf-8")
        (shop / "item.toml").write_text(
            f'id = 0\nmod_name = "{self.doc.identity.mod_folder}"\ntitle = "{"T" * 200}"\ndescription = "page.bbcode"\n'
            'preview = "main.bmp"\ngallery = ["shot.jpg"]\nvars = []\nchanges = "changes.toml"\n', encoding="utf-8")
        needs = {n["id"]: n for n in self.two(loop(build={"status": "ok"}, debrief={"outcome": "clean"}))[1]["needs"]}
        self.assertEqual({k: n["present"] for k, n in needs.items()},
                         {"played": True, "item": False, "page": False, "preview": False, "note": True})
        self.assertTrue(needs["item"]["detail"].startswith("title: 200 characters"), needs["item"]["detail"])
        self.assertNotIn("id:", needs["item"]["detail"])    # no ID before the first upload is no problem
        self.assertIn("{{missing}} is not in vars", needs["page"]["detail"])
        self.assertIn("gallery: shot.jpg not found", needs["page"]["detail"])
        self.assertIn("preview: main.bmp is not one of", needs["preview"]["detail"])
        self.assertEqual(needs["note"]["detail"], "Written for the next upload")
        # The same problems by their ids, for the page to translate; a row whose detail is not made of them has none.
        self.assertEqual(needs["item"]["problems"], [{"id": "title-long", "values": {"length": 200, "limit": 128}}])
        self.assertEqual([p["id"] for p in needs["page"]["problems"]], ["gallery-not-found", "description-not-in-vars"])
        self.assertNotIn("problems", needs["note"])
        for n in needs.values():
            if "problems" in n:
                self.assertEqual("; ".join(workshop.PROBLEMS[p["id"]].format(**p["values"]) for p in n["problems"]),
                                 n["detail"])

    def test_a_broken_item_names_no_local_path(self):
        (self.folder / "workshop" / "item.toml").mkdir(parents=True)       # reads as an OSError
        need = next(n for n in self.two(loop())[1]["needs"] if n["id"] == "item")
        self.assertNotIn(self.folder.name, need["detail"])

    def test_a_unit_placed_in_the_plan(self):
        self.doc.forces = opdoc.Forces()
        unit = {"id": "a", "kind": "units", "at": [1, 1], "unit": "T80BV_SOV", "side": "enemy"}
        doc = opdoc.apply_patch(self.doc, [{"op": "add", "path": "/marks/-", "value": unit}])
        self.assertEqual(workflow.steps(self.doc, [], loop(), self.folder)[3]["state"], "empty")
        self.assertEqual(workflow.steps(doc, [], loop(), self.folder)[3]["reason"], "1 placed in the plan")


if __name__ == "__main__":
    unittest.main()
