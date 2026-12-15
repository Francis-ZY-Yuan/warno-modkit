"""Tests for modkit.studio.pipeline and its routes: the whole loop with a stand-in build, a stand-in game folder and no
network; the share installer itself on a small folder; one real build with stock data."""
import json
import os
import subprocess
import tempfile
import types
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock


from modkit.core import gamebuild, install, paths
from modkit.ops.models import result
from modkit.ops.operation import compile as compiler
from modkit.studio import access, history, library, pipeline, stock, workspace
from modkit.studio.server import create_app
from page_client import page

RENAME = [{"op": "replace", "path": "/identity/name", "value": "Renamed"}]
WAVE = {"id": "w1", "kind": "wave", "at_s": 240, "label": "Wave 1",
        "params": {"units": [{"unit": "SomeTank", "count": 2}], "spawn": "HOLD", "route": ["HOLD"]}}


def warno_running():
    """Whether the installer would refuse, because the game has its mods open."""
    if os.name != "nt":
        return False
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq WARNO.exe", "/NH"], capture_output=True, text=True).stdout
    return "WARNO.exe" in out


def write_mod(folder, config="[Properties]\nID = 0 ;\n[Config] ; none\n", pack=b"pack"):
    (folder / "Scenarios").mkdir(parents=True, exist_ok=True)
    (folder / "Config.ini").write_text(config)
    (folder / "Scenarios" / "a.dat").write_bytes(pack)


class Loop(unittest.TestCase):
    """The server with the real document and history, a stand-in compiler, and its own Saved Games and temp folders."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.mods = self.tmp / "saved" / "EugenSystems" / "WARNO" / "mod"
        self.mods.mkdir(parents=True)
        (self.tmp / "temp").mkdir()
        self.patch_(mock.patch.dict(os.environ, {
            workspace.ENV_HOME: str(self.tmp / "ops"), paths.ENV_BUILD: str(self.tmp / "build"),
            install.ENV_SAVED_GAMES: str(self.tmp / "saved")}))
        self.patch_(mock.patch.object(tempfile, "tempdir", str(self.tmp / "temp")))
        self.patch_(mock.patch.object(gamebuild, "installed_build", return_value="999"))
        self.patch_(mock.patch.object(pipeline, "coinstall", side_effect=lambda mod: self.coinstalled))
        self.coinstalled = (True, [{"ok": True, "message": "1 mod shares nothing"}])
        self.checks = [compiler.Check("name", True, "fine")]
        self.pack = b"pack"
        self.http = page(create_app(compile=types.SimpleNamespace(check=lambda doc, **_: self.checks,
                                                                        build=self.compile)))
        made = self.ok(self.http.post("/api/ops", json={"name": "Hold On", "map": "Geisa"}))
        self.made, self.op = made, f"/api/ops/{made['id']}"
        self.mod = made["doc"]["identity"]["mod_folder"]

    def patch_(self, patcher):
        patcher.start()
        self.addCleanup(patcher.stop)

    def compile(self, doc, out_dir, mod_id=0):
        self.mod_id = mod_id
        write_mod(Path(out_dir) / doc.identity.mod_folder, pack=self.pack)
        lines = ["GAME BUILD: installed 999", "gate 1 strings: 3 tokens", "gate 4 dump diff: REVIEW PENDING: x",
                 f"wrote {out_dir}"]
        return compiler.BuildResult(True, str(out_dir), lines, rows=[
            result("game-build", None, lines[0]), result("strings", True, "3 tokens"),
            result("dump-diff", None, "REVIEW PENDING: x"), result(None, None, lines[3])])

    def ok(self, answer):
        self.assertEqual(answer.status_code, 200, answer.text)
        return answer.json()

    def refused(self, answer, status):
        self.assertEqual(answer.status_code, status, answer.text)
        return answer.json()["error"]

    def post(self, step, body=None):
        return self.http.post(f"{self.op}/pipeline/{step}", json=body)

    def state(self):
        return self.ok(self.http.get(f"{self.op}/pipeline"))

    def edit(self, *patch):
        return self.ok(self.http.post(f"{self.op}/patch", json={"patch": patch}))

    def statuses(self, state):
        return {s["id"]: (s["status"], s["available"]) for s in state["steps"]}

    def on_disk(self, n=1):
        return (workspace.op_dir(self.made["id"]) / "trials" / f"{n}.json").read_text(encoding="utf-8")


class LoopTest(Loop):
    def test_before_the_first_build(self):
        state = self.state()
        self.assertEqual((state["trial"], state["trials"], state["changed"]), (None, [], False))
        self.assertEqual(self.statuses(state), {"build": ("todo", True), "install": ("todo", False),
                                                "debrief": ("todo", False), "diagnose": ("todo", False)})
        for step, body in (("install", None), ("debrief", {}), ("diagnose", {})):
            self.refused(self.post(step, body), 409)
        self.refused(self.http.get(f"{self.op}/pipeline/play-sheet"), 404)
        self.refused(self.http.get(f"{self.op}/pipeline/trials/1"), 404)
        self.refused(self.http.get("/api/ops/none/pipeline"), 404)

    def test_build(self):
        state = self.ok(self.post("build"))
        trial = state["trial"]
        self.assertEqual(self.statuses(state)["install"], ("todo", True))
        self.assertEqual((trial["n"], trial["head"], trial["game_build"], trial["verified"]),
                         (1, self.made["head"], "999", False))
        self.assertEqual(trial["steps"]["build"]["files"], ["Config.ini", "Scenarios/a.dat"])
        rows = trial["steps"]["build"]["log"]
        self.assertEqual([(r["gate"], r["ok"]) for r in rows],
                         [("game-build", None), ("strings", True), ("dump-diff", None), (None, None)])
        self.assertIn("gate 1 strings: 3 tokens", trial["steps"]["build"]["printed"])
        self.assertNotIn(self.tmp.name, self.on_disk())
        self.assertIn("<build folder>", self.on_disk())
        log = self.ok(self.http.get(f"{self.op}/history"))
        self.assertEqual((log[0]["message"], log[0]["sha"]), ("Trial 1: built", state["head"]))
        self.assertFalse(state["changed"])
        self.edit(*RENAME)
        self.assertTrue(self.state()["changed"])

    def test_advice_on_the_design_does_not_stop_a_build(self):
        self.checks = [compiler.Check("design-phases", False, "Hold: say when it ends", "/phases/0/ends_when")]
        step = self.ok(self.post("build"))["trial"]["steps"]["build"]
        self.assertEqual((step["status"], len(step["checks"])), ("ok", 1))
        self.checks.append(compiler.Check("deck", False, "no deck"))
        step = self.ok(self.post("build"))["trial"]["steps"]["build"]
        self.assertEqual((step["status"], [r["message"] for r in step["log"]]), ("failed", ["no deck"]))

    def test_a_build_carries_the_workshop_id(self):
        """The Operation's workshop/item.toml gives Config.ini its ID; without one (or a broken one) the ID is 0."""
        self.ok(self.post("build"))
        self.assertEqual(self.mod_id, 0)
        shop = workspace.op_dir(self.made["id"]) / "workshop"
        shop.mkdir()
        (shop / "item.toml").write_text(
            f'id = 3838528915\nmod_name = "{self.mod}"\ntitle = "Hold On"\ndescription = "page.bbcode"\n'
            'preview = "main.jpg"\ngallery = []\nvars = []\n', encoding="utf-8")
        self.ok(self.post("build"))
        self.assertEqual(self.mod_id, 3838528915)

    def test_the_compilers_own_game_build_wins(self):
        def build(doc, out_dir, mod_id=0):
            self.compile(doc, out_dir)
            return types.SimpleNamespace(ok=True, log=[], game_build="212", rows=[])
        self.http.app.state.studio.compiler = types.SimpleNamespace(check=lambda doc, **_: [], build=build)
        self.assertEqual(self.ok(self.post("build"))["trial"]["game_build"], "212")

    def test_a_good_build_marks_the_document(self):
        during = []

        def build(doc, out_dir, mod_id=0):
            self.compile(doc, out_dir)
            for patch in during:
                self.edit(*patch)
            return types.SimpleNamespace(ok=passed, log=[], game_build="212", rows=[])
        self.http.app.state.studio.compiler = types.SimpleNamespace(check=lambda doc, **_: [], build=build)

        def marked():
            return self.ok(self.http.get(self.op))["doc"].get("game_build")
        passed = False
        self.ok(self.post("build"))
        self.assertIsNone(marked())
        passed = True
        state = self.ok(self.post("build"))
        self.assertEqual((marked(), state["changed"]), ("212", False))
        again = self.ok(self.post("build"))
        self.assertFalse(again["changed"])
        during.append(RENAME)   # edited while it was built: the trial is not of the document as it is now
        self.assertTrue(self.ok(self.post("build"))["changed"])

    def test_the_forces_of_the_last_good_build_stay_known(self):
        side = {"decks": [], "groups": []}
        with mock.patch.object(pipeline.built, "forces", return_value={"player": side, "enemy": side}):
            self.assertEqual(self.ok(self.post("build"))["forces"], {"n": 1, "player": side, "enemy": side, "current": True})
        self.checks = [compiler.Check("name", False, "wrong")]
        self.assertEqual(self.ok(self.post("build"))["forces"], {"n": 1, "player": side, "enemy": side, "current": False})

    def test_failed_builds_share_a_trial(self):
        self.checks = [compiler.Check("zones", False, "zone Z is open", "/zones/0")]
        for _ in range(2):
            state = self.ok(self.post("build"))
        self.assertEqual([t["n"] for t in state["trials"]], [1])
        self.assertEqual(self.statuses(state)["build"], ("failed", True))
        self.assertEqual(state["trial"]["steps"]["build"]["log"],
                         [{"gate": "zones", "ok": False, "message": "zone Z is open", "where": "/zones/0"}])
        self.refused(self.post("install"), 409)

    def test_a_trial_that_was_reported_on_is_kept(self):
        self.post("build")
        self.ok(self.post("debrief", {"reached_menu": "no"}))
        state = self.ok(self.post("build"))
        self.assertEqual([(t["n"], t["outcome"]) for t in state["trials"]], [(2, None), (1, "menu")])
        self.assertEqual(self.ok(self.http.get(f"{self.op}/pipeline/trials/1"))["n"], 1)
        self.ok(self.http.post(f"{self.op}/restore", json={"sha": self.made["head"]}))
        self.assertEqual(len(self.state()["trials"]), 2)   # a restore does not undo what was played

    def test_one_step_at_a_time(self):
        seen = []
        def check(doc, **_):
            seen.append((self.state(), self.post("build").status_code))
            return []
        self.http.app.state.studio.compiler = types.SimpleNamespace(check=check, build=self.compile)
        self.ok(self.post("build"))
        (state, status), = seen
        self.assertEqual((state["running"]["step"], status), ("build", 409))
        self.assertEqual(self.statuses(state)["build"], ("running", False))
        self.assertIsNone(self.state()["running"])

    def test_install_refusals(self):
        self.post("build")
        with mock.patch.object(pipeline, "install_mod") as installer:
            self.coinstalled = (False, [{"ok": False, "message": "both claim order 5"}])
            state = self.ok(self.post("install"))
            self.assertEqual(self.statuses(state)["install"][0], "failed")
            self.assertEqual(state["trial"]["steps"]["install"]["gates"][0]["message"], "both claim order 5")
            self.assertIsNone(state["installed_at"])
            write_mod(self.tmp / "build" / "studio" / self.made["id"] / self.mod, pack=b"another build")
            self.assertIn("build again", self.refused(self.post("install"), 409))
            installer.assert_not_called()

    @unittest.skipIf(os.name != "nt" or warno_running(), "needs Windows, with WARNO closed")
    def test_install_writes_the_mod_and_says_what(self):
        (self.mods / "Config.ini").write_text("[Config]\nActivatedMods = Other\n")
        self.post("build")
        state = self.ok(self.post("install"))
        done = state["trial"]["steps"]["install"]
        self.assertEqual(done["status"], "ok", done["log"])
        self.assertEqual([f["path"] for f in done["files"]], ["Config.ini", "Scenarios/a.dat"])
        self.assertEqual((done["active"], done["replaced"]), (["Other", self.mod], False))
        self.assertEqual(done["other_files"], ["Config.ini", f"Config.ini.before-{self.mod}.bak"])
        self.assertEqual(state["installed_at"], str(self.mods / self.mod))
        self.assertEqual((self.mods / self.mod / "Scenarios" / "a.dat").read_bytes(), b"pack")
        self.assertNotIn(self.tmp.name, self.on_disk())

    def test_debrief(self):
        self.post("build")
        self.refused(self.post("debrief", {"lines": [{"id": "nothing", "seen": "seen"}]}), 422)
        self.refused(self.post("debrief", {"lines": [{"id": "menu", "seen": "seen"}] * 2}), 422)
        self.refused(self.post("debrief", {"loaded": "maybe"}), 422)
        report = {"reached_menu": "yes", "loaded": "yes", "played_to_end": "yes",
                  "lines": [{"id": "menu", "seen": "seen"}, {"id": "end-win", "seen": "wrong", "note": " lost "}]}
        done = self.ok(self.post("debrief", report))["trial"]["steps"]["debrief"]
        self.assertEqual((done["outcome"], done["lines"][1]["note"]), ("trouble", "lost"))
        report["lines"][1]["seen"] = "not_watched"
        self.assertEqual(self.ok(self.post("debrief", report))["trials"][0]["outcome"], "clean")


class DiagnoseTest(Loop):
    def setUp(self):
        super().setUp()
        self.post("build")
        self.post("debrief", {"reached_menu": "yes", "loaded": "no", "error_text": "Fatal error: no deck found",
                              "lines": [{"id": "intro", "seen": "not_seen", "note": "black screen"}]})

    def findings(self, state):
        return {f["id"]: f for f in state["trial"]["steps"]["diagnose"]["findings"]}

    def test_findings_and_records(self):
        state = self.ok(self.post("diagnose", {}))
        found = self.findings(state)
        self.assertFalse(found["error-text"]["ok"])
        self.assertTrue(found["crash"]["ok"])
        self.assertIn("not installed", found["installed"]["message"])
        self.assertIn("black screen", found["line:intro"]["message"])
        step = state["trial"]["steps"]["diagnose"]
        self.assertIn("crash-box-hides-the-error", [r["id"] for r in step["records"]])
        self.assertEqual(set(step), {"status", "at", "findings", "records"})
        log = self.ok(self.http.get(f"{self.op}/history"))
        self.assertEqual((log[0]["message"], log[0]["author"]), ("Trial 1: diagnosed", history.HAND))
        self.assertEqual(self.ok(self.post("diagnose", {"provider": "cloud"}))["trial"]["steps"]["diagnose"]["findings"],
                         step["findings"])   # an old page's provider is ignored: no AI runs here

    def test_one_call_reads(self):
        self.refused(self.http.get(f"{self.op}/pipeline/diagnostics"), 404)
        self.post("diagnose", {})
        found = self.ok(self.http.get(f"{self.op}/pipeline/diagnostics?n=1"))
        self.assertEqual((found["n"], found["outcome"], found["game_build"]), (1, "load", "999"))
        self.assertIn("error-text", [f["id"] for f in found["findings"]])
        self.assertTrue(found["records"])
        report = self.ok(self.http.get(f"{self.op}/pipeline/debrief"))["debrief"]
        self.assertEqual((report["lines"][0]["note"], report["lines"][0]["title"]), ("black screen", "The first dialog"))
        self.refused(self.http.get(f"{self.op}/pipeline/debrief?n=9"), 404)

    def test_the_mods_folder_is_read(self):
        write_mod(self.mods / self.mod)
        write_mod(self.mods / "Units", config="[Properties]\nName = Units ;\n[Config] ;\nsomething = 1\n")
        (self.mods / "Config.ini").write_text("[Config]\nActivatedMods = Units\n")
        self.coinstalled = (False, [{"ok": False, "message": "a stale tag"}])
        found = self.findings(self.ok(self.post("diagnose", {})))
        self.assertFalse(found["installed"]["ok"])
        self.assertIn("Units", found["gameplay-mod"]["message"])
        self.assertIn("txn-tag-config-hash", found["active-mods"]["records"])

    def test_only_the_error_text_of_a_new_dump_is_kept(self):
        folder = self.tmp / "temp" / "CrashRpt_1"
        folder.mkdir()
        dump = folder / "crashdump.dmp"
        dump.write_bytes(b"x")
        text = f"Dictionary error at {hex(2**40)} in {self.tmp / 'temp' / 'x.ndf'} " + "y" * 1000
        error = pipeline.crashdump.InFlight("SomeType", [text])
        with mock.patch.object(pipeline.crashdump, "Minidump"), \
                mock.patch.object(pipeline.crashdump, "in_flight", return_value=[error]):
            message = self.findings(self.ok(self.post("diagnose", {})))["crash"]["message"]
            since = datetime.now(UTC) + timedelta(hours=1)
            self.assertIsNone(pipeline.newest_crash(since))
        self.assertIn("Dictionary error at <address> in <temp>", message)
        self.assertLess(len(message), 400)
        self.assertNotIn("SomeType", self.on_disk())
        with mock.patch.object(pipeline.crashdump, "Minidump", side_effect=pipeline.crashdump.DumpError("bad")):
            self.assertIn("does not read", self.findings(self.ok(self.post("diagnose", {})))["crash"]["message"])


class RecordTest(Loop):
    """A reported play drafts a knowledge record; the modder's page keeps it in the workspace's knowledge folder."""

    def test_no_report_no_draft(self):
        self.post("build")
        self.refused(self.http.get(f"{self.op}/pipeline/record-draft"), 404)
        self.refused(self.http.post(f"{self.op}/pipeline/record", json={"text": "---"}), 404)

    def test_a_record_is_drafted_and_kept(self):
        self.post("build")
        self.post("debrief", {"reached_menu": "yes", "loaded": "no", "error_text": "Fatal error: no deck found"})
        draft = self.ok(self.http.get(f"{self.op}/pipeline/record-draft?n=1"))
        self.assertEqual((draft["n"], draft["folder"]), (1, "knowledge/trials"))
        self.assertTrue(draft["id"].endswith(f"-{self.made['id']}-trial1"), draft["id"])
        self.assertIn("symptom: Fatal error: no deck found\n", draft["text"])
        self.assertNotIn(self.tmp.name, draft["text"])
        self.refused(self.http.get(f"{self.op}/pipeline/record-draft?n=9"), 404)

        agent = page(self.http.app, access.AGENT)
        self.assertEqual(self.ok(agent.get(f"{self.op}/pipeline/record-draft"))["text"], draft["text"])
        self.assertEqual(agent.post(f"{self.op}/pipeline/record", json={"text": draft["text"], "n": 1}).status_code, 403)

        text = draft["text"].replace("result: The Operation did not load", "result: No deck: the gate missed it")
        kept = self.ok(self.http.post(f"{self.op}/pipeline/record", json={"text": text, "n": 1}))
        self.assertEqual(kept, {"id": draft["id"], "path": f"knowledge/trials/{draft['id']}.md"})
        self.assertEqual((workspace.root() / kept["path"]).read_text(encoding="utf-8"), text)
        self.assertIn(draft["id"], [r["id"] for r in workspace.search("the gate missed it")])
        self.assertEqual(library.record(draft["id"])["kind"], "trial")
        self.refused(self.http.post(f"{self.op}/pipeline/record", json={"text": text}), 409)
        self.refused(self.http.post(f"{self.op}/pipeline/record", json={"text": "---\nid: x\n---\n"}), 422)
        self.assertEqual((workspace.root() / kept["path"]).read_text(encoding="utf-8"), text)


@unittest.skipIf(stock.setup_problem(), "no stock data configured")
class StockTest(unittest.TestCase):
    def test_a_real_build_and_its_play_sheet(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, \
                mock.patch.dict(os.environ, {workspace.ENV_HOME: str(Path(tmp) / "ops"),
                                             paths.ENV_BUILD: str(Path(tmp) / "build")}):
            http = page(create_app())
            op = f"/api/ops/{http.post('/api/ops', json={'name': 'Hold On', 'map': 'Geisa'}).json()['id']}"
            zone = {"id": "Z", "kind": "command", "side": "player", "points": 1,
                    "ring": [[385, 722], [516, 743], [516, 839], [420, 839]]}
            http.post(f"{op}/patch", json={"patch": [{"op": "add", "path": "/zones/-", "value": zone}]})
            state = http.post(f"{op}/pipeline/build").json()
            build = state["trial"]["steps"]["build"]
            self.assertEqual(build["status"], "ok", build["log"])
            self.assertIn("definition", [r["gate"] for r in build["log"] if r["ok"]])
            self.assertIn("Config.ini", build["files"])
            forces = state["forces"]                                # read from the mod's own files
            self.assertTrue(forces["current"])
            self.assertEqual([(g["when"], g["units"]) for g in forces["player"]["groups"]],
                             [("at the start", [{"unit": "M1A1HA_Abrams_US", "count": 1}])])
            section = http.get(f"{op}/storyboard").json()["sections"][-1]
            self.assertEqual((section["heading"], section["oob"][0]["groups"][0]["units"][0][::2]),
                             ("Order of battle in build 1", [1, "M1A1HA_Abrams_US"]))
            http.post(f"{op}/patch", json={"patch": [{"op": "replace", "path": "/forces/player/0/count", "value": 2}]})
            self.assertFalse(http.get(f"{op}/pipeline").json()["forces"]["current"])
            self.assertEqual(state["trial"]["game_build"], gamebuild.installed_build())
            self.assertNotIn(Path(tmp).name, json.dumps(state["trial"]))
            sheet = http.get(f"{op}/pipeline/play-sheet").json()
            self.assertIn("Victory (10:00)", sheet["markdown"])


if __name__ == "__main__":
    unittest.main()
