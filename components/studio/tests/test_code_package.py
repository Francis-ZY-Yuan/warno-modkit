"""Tests for modkit.studio.code_package, modkit.studio.code_build and what the server, the pipeline and the MCP server do
with an Operation written as code. The packages here are invented; ``modkit.ops.build`` is real only in the last test,
which needs stock data: Twin Strike's storyboard opened in the studio, its own package put beside it, and the build the
same as the one its own build script makes."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


from modkit.core import gamebuild, paths
from modkit.core.gates import CheckError
from modkit.ops.operation import doc as opdoc, folder
from modkit.ops.operation.playsheet import play_sheet
from modkit.studio import code_box, code_build, code_package, history, mcp_server, pipeline, stock, workspace
from modkit.studio.server import create_app
from test_mcp_server import McpCase
from page_client import page

TWIN_STRIKE = Path(__file__).parents[2] / "ops" / "examples" / "twin-strike"
RAN = "the package ran"
UP, DRIVE = "..", "C:"   # parts of the hostile paths below, which name nothing here
INIT = ("from mission import op\n"
        f"print('{RAN}')\n"
        "CONTENTS = {'op': op.content}\n\n\ndef profile():\n    return None\n")
OP = "def content():\n    return helper()\n\n\ndef helper():\n    raise ValueError('no such place')\n"


def junction(link, target):
    """A folder link any Windows user may make; a symbolic link elsewhere."""
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)
    else:
        link.symlink_to(target, target_is_directory=True)


_box = tempfile.TemporaryDirectory(prefix="box-", ignore_cleanup_errors=True)


def share_the_box(case):
    """One kit for every test: it is the same files, and copying them takes a while."""
    patcher = mock.patch.object(code_box, "home", lambda: Path(_box.name).resolve() / "box")
    patcher.start()
    case.addCleanup(patcher.stop)


class CodeCase(McpCase):
    """The real server on a workspace of its own, with an Operation whose document names the package ``mission``."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        for patcher in (mock.patch.dict(os.environ, {workspace.ENV_HOME: str(self.tmp / "ops"),
                                                     paths.ENV_BUILD: str(self.tmp / "build")}),
                        mock.patch.object(gamebuild, "installed_build", return_value="999")):
            patcher.start()
            self.addCleanup(patcher.stop)
        share_the_box(self)
        self.http = page(create_app())
        studio = self.http.app.state.studio     # the document's own checks: the same with and without stock data
        patcher = mock.patch.object(studio, "check", lambda doc: studio.compiler.check_document(doc))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.id = self.good(self.http.post("/api/ops", json={"name": "Hold On", "map": "Geisa"}))["id"]
        self.url, self.folder = f"/api/ops/{self.id}", workspace.op_dir(self.id)
        self.patch_doc({"kind": "code", "package": "mission"})

    def good(self, answer):
        self.assertEqual(answer.status_code, 200, answer.text)
        return answer.json()

    def refused(self, answer, status):
        self.assertEqual(answer.status_code, status, answer.text)
        return answer.json()["error"]

    def patch_doc(self, implementation):
        return self.good(self.http.post(f"{self.url}/patch", json={"patch": [
            {"op": "add", "path": "/implementation", "value": implementation}]}))

    def put(self, **files):
        for name, text in files.items():
            path = self.folder / "code" / "mission" / f"{name}.py"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")

    def state(self):
        return self.good(self.http.get(f"{self.url}/pipeline"))

    def build(self, **body):
        return self.http.post(f"{self.url}/pipeline/build", json=body or None)

    def agreed(self):
        return self.good(self.build(run_code=self.state()["code"]["digest"]))

    def failed(self, state):
        step = state["trial"]["steps"]["build"]
        self.assertEqual(step["status"], "failed")
        return [r for r in step["log"] if r["ok"] is False]


class PathsTest(CodeCase):
    def test_no_path_leaves_the_code_folder(self):
        (self.tmp / "secret.txt").write_text("secret")
        bad = [f"{UP}/secret.txt", f"code/{UP}/operation.json", f"code/{UP}/{UP}/{UP}/secret.txt", "operation.json", "code", "code/",
               "trials/1.json", ".git/config", "code/.git/hooks/x", "code//x.py", "code/./x.py", "/code/x.py",
               "code\\x.py", f"code/{UP}\\{UP}\\x.py", f"code/{DRIVE}/x.py", "code/x.py:stream", "code/nul", "code/x./a.py",
               "code/__pycache__/x.pyc", "code/x\n.py", str(self.tmp / "secret.txt"), "Code/x.py", ""]
        for path in bad:
            with self.subTest(path):
                self.refused(self.http.get(f"{self.url}/code/file", params={"path": path}), 422)
                self.refused(self.propose([{"path": path, "text": "x"}]), 422)
        self.assertEqual(self.http.get(f"{self.url}/ai/proposals").json(), [])

    def propose(self, files, **more):
        return self.http.post(f"{self.url}/ai/proposals",
                              json={"files": files, "summary": "Why.", "author": "ai:mcp"} | more)

    def test_links_are_refused(self):
        outside = self.tmp / "outside"
        (outside / "mission").mkdir(parents=True)
        (outside / "mission" / "__init__.py").write_text("CONTENTS = {}")
        junction(self.folder / "code", outside)
        for rel in ("code/mission/__init__.py", "code/new.py"):
            self.assertIn("link", self.refused(self.propose([{"path": rel, "text": "x"}]), 422))
        self.assertIn("link", self.refused(self.http.get(f"{self.url}/code/file?path=code/mission/__init__.py"), 422))
        self.assertIn("link", self.state()["code"]["problem"])
        with mock.patch.object(code_package, "_plain") as run, mock.patch.object(code_box, "build", run):
            self.assertIn("link", self.failed(self.good(self.build()))[0]["message"])
            run.assert_not_called()
        os.rmdir(self.folder / "code") if os.name == "nt" else os.unlink(self.folder / "code")
        self.put(__init__=INIT)
        junction(self.folder / "code" / "mission" / "more", outside)
        self.assertIn("code/mission/more is a link", self.state()["code"]["problem"])
        self.assertFalse((outside / "new.py").exists())

    def test_a_link_made_after_the_proposal(self):
        pid = self.good(self.propose([{"path": "code/mission/a.py", "text": "x = 1"}]))["id"]
        outside = self.tmp / "outside"
        outside.mkdir()
        junction(self.folder / "code", outside)
        self.refused(self.http.post(f"{self.url}/ai/proposals/{pid}/apply"), 422)
        self.assertEqual(list(outside.iterdir()), [])


class ProposalTest(CodeCase):
    def test_from_an_agent_to_the_folder(self):
        server = mcp_server.create_server(self.http)
        self.assertIn("no package code/mission", self.ok(server, "list_code", op=self.id)["problem"])
        self.ok(server, "get_operation", op=self.id)
        made = self.ok(server, "propose_code", op=self.id, summary="A start.", files=[
            {"path": "code/mission/__init__.py", "text": INIT}, {"path": "code/mission/op.py", "text": "def content(:\n"}])
        self.assertEqual([(c["id"], c["message"]) for c in made["failing_checks"]],
                         [("code-syntax", "code/mission/op.py:1: invalid syntax")])
        self.assertFalse((self.folder / "code").exists())
        card, = self.good(self.http.get(f"{self.url}/ai/proposals"))
        self.assertIn("runs on your computer when you build: adds code/mission/__init__.py, code/mission/op.py",
                      card["summary"])
        self.assertEqual([f["before"] for f in card["files"]], [None, None])
        listed, = self.ok(server, "list_proposals", op=self.id)
        self.assertEqual(listed["files"], ["code/mission/__init__.py", "code/mission/op.py"])

        self.good(self.http.post(f"{self.url}/ai/proposals/{card['id']}/apply"))
        self.assertEqual((self.folder / "code/mission/__init__.py").read_text(encoding="utf-8"), INIT)
        self.assertEqual(self.good(self.http.get(f"{self.url}/history"))[0]["author"], "ai:mcp")
        self.assertFalse((self.folder / RAN).exists())

        fix = {"op": self.id, "summary": "Fix.", "files": [{"path": "code/mission/op.py", "text": OP}]}
        other = mcp_server.create_server(self.http)
        self.assertIn("read it again", self.error(other, "propose_code", **fix))     # never read: it would be lost
        self.ok(server, "get_operation", op=self.id)
        self.assertEqual(self.ok(server, "read_code", op=self.id, file="code/mission/op.py"), "def content(:\n")
        made = self.ok(server, "propose_code", **fix)
        self.put(op="edited = 'by hand'\n")
        answer = self.http.post(f"{self.url}/ai/proposals/{made['proposal']}/apply")
        self.assertIn("has changed since", self.refused(answer, 409))
        self.assertIn("by hand", (self.folder / "code/mission/op.py").read_text(encoding="utf-8"))

    def test_the_document_and_a_deleted_file_in_one(self):
        self.put(__init__=INIT, op=OP)
        base = self.good(self.http.get(f"{self.url}/code/file?path=code/mission/op.py"))["sha256"]
        made = self.good(self.http.post(f"{self.url}/ai/proposals", json={
            "files": [{"path": "code/mission/op.py", "text": None, "base": base}], "author": "ai:mcp", "summary": "Drop.",
            "patch": [{"op": "replace", "path": "/implementation/content", "value": "op"}]}))
        done = self.good(self.http.post(f"{self.url}/ai/proposals/{made['id']}/apply"))
        self.assertEqual(done["doc"]["implementation"]["content"], "op")
        self.assertFalse((self.folder / "code/mission/op.py").exists())

    def test_a_write_that_fails_leaves_the_files(self):
        self.put(a="1", b="2")
        changes = [{"path": f"code/mission/{n}.py", "before": b, "text": "new"} for n, b in (("a", "1"), ("b", "2"))]
        write, calls = Path.write_bytes, []

        def second_fails(path, data):
            calls.append(path.name)
            if len(calls) == 2:
                raise PermissionError(13, "in use")
            return write(path, data)
        with mock.patch.object(Path, "write_bytes", second_fails), self.assertRaises(code_package.CodeError):
            code_package.write(self.folder, changes)
        self.assertEqual([(self.folder / f"code/mission/{n}.py").read_text() for n in "ab"], ["1", "2"])


    def test_edits_of_a_file_that_is_there(self):
        self.put(__init__=INIT, op="a = 1\nb = 1\n")
        server, file = mcp_server.create_server(self.http), "code/mission/op.py"

        def fix(*edits):
            return {"op": self.id, "summary": "Fix.", "files": [
                {"path": file, "edits": [{"old": old, "new": new} for old, new in edits]}]}
        self.assertIn("read it again", self.error(server, "propose_code", **fix(("a = 1", "a = 2"))))
        self.ok(server, "read_code", op=self.id, file=file)
        self.assertIn("edit 2: its old text is there 2 times",
                      self.error(server, "propose_code", **fix(("a = 1", "a = 1"), ("= 1", "= 2"))))
        made = self.ok(server, "propose_code", **fix(("a = 1", "a = 2"), ("b = 1", "b = a")))
        self.good(self.http.post(f"{self.url}/ai/proposals/{made['proposal']}/apply"))
        self.assertEqual((self.folder / file).read_text(encoding="utf-8"), "a = 2\nb = a\n")
        self.ok(server, "propose_code", **fix(("b = a", "b = 3")))      # as it sent it, so it need not read it again
        self.error(server, "propose_code", **fix(("b = a", "b = 4")) | {"files": [{"path": file, "text": "", "edits": [
            {"old": "a", "new": "b"}]}]})

    def test_names_that_do_not_exist_are_found_without_running(self):
        self.put(__init__="", forces="ROWS = ()\n")
        text = ("from modkit.ops import shapes\nfrom modkit.ops.bricks import g_wait, g_nothing\n"
                "from mission.forces import ROWS, MORE\nfrom .missing import x\n\n\ndef content():\n    shapes.nothing()\n"
                "    return g_wait(), g_wait(1.0), typo, ROWS\n")
        made = self.good(self.propose_files({"path": "code/mission/op.py", "text": text}))
        told = sorted(c["message"] for c in made["checks"] if c["id"] == "code-names" and not c["ok"])
        self.assertEqual([t.removeprefix("code/mission/op.py:").split(";")[0] for t in told], [
            "2: modkit.ops.bricks has no g_nothing", "3: code/mission/forces.py has no MORE",
            "4: there is no module mission.missing in the Operation's code", "8: modkit.ops.shapes has no nothing",
            "9: missing a required argument: 'seconds'", "9: typo is not defined"])

    def propose_files(self, *files):
        return self.http.post(f"{self.url}/ai/proposals", json={"files": files, "summary": "Why.", "author": "ai:mcp"})


class BuildTest(CodeCase):
    def test_only_an_agreed_build_runs_the_code(self):
        self.put(__init__=INIT, op=OP)
        code = self.state()["code"]
        self.assertEqual((code["problem"], code["approved"], code["files"]),
                         (None, False, ["code/mission/__init__.py", "code/mission/op.py"]))
        for path in ("", "/checks", "/workflow", "/code", "/pipeline"):
            self.good(self.http.get(self.url + path))
        self.assertFalse(self.good(self.http.post(f"{self.url}/build"))["ok"])
        self.assertIn("runs this Operation's own program", self.refused(self.build(), 409))
        self.refused(self.build(run_code="0" * 64), 409)
        self.assertEqual(self.state()["trials"], [])

        step = self.agreed()["trial"]["steps"]["build"]
        self.assertIn(RAN, step["printed"])         # what the package printed is kept, beside the results
        self.assertNotIn(RAN, [row["message"] for row in step["log"]])
        self.assertTrue(self.state()["code"]["approved"])
        self.good(self.build())                     # the same code: no second question
        self.put(op=OP + "# changed\n")
        self.assertTrue(self.state()["changed"])
        self.refused(self.build(), 409)
        self.put(op=OP)
        self.good(self.build())                     # back as it was agreed to

    def test_a_failure_names_the_file_and_line(self):
        self.put(__init__=INIT, op=OP)
        state = self.agreed()
        row, = self.failed(state)
        self.assertEqual({k: row[k] for k in ("gate", "file", "line", "message")}, {
            "gate": "code", "file": "code/mission/op.py", "line": 6, "message": "code/mission/op.py:6: no such place"})
        self.assertIn("called from code/mission/op.py:2", [r["message"] for r in state["trial"]["steps"]["build"]["log"]])
        self.assertNotIn(self.tmp.name, json.dumps(state["trial"]))
        for op, line, told in (("x = 1\ndef content(:\n", 2, "invalid syntax"), ("\nimport nowhere_at_all\n", 2,
                               "ModuleNotFoundError"), ("def content():\n    return {}['k']\n", 2, "KeyError: 'k'")):
            with self.subTest(told):
                self.put(op=op)
                row, = self.failed(self.agreed())
                self.assertEqual((row["file"], row["line"]), ("code/mission/op.py", line))
                self.assertIn(told, row["message"])

    def test_a_package_that_ends_the_process_has_not_built(self):
        self.put(__init__="import os\nprint('gate 1 strings: fine', flush=True)\nos._exit(0)\n")
        self.assertIn("ended the build's process", self.failed(self.agreed())[0]["message"])
        self.put(__init__="import sys\nsys.exit(0)\n")
        self.assertIn("SystemExit", self.failed(self.agreed())[0]["message"])

    def test_a_build_that_never_ends(self):
        self.put(__init__="import time\ntime.sleep(60)\n")
        with mock.patch.object(code_package, "BUILD_TIMEOUT_S", 5):
            self.assertIn("was stopped", self.failed(self.agreed())[0]["message"])

    def test_what_is_built_is_in_the_history(self):
        self.put(__init__=INIT, op=OP)
        cache = self.folder / "code" / "mission" / "__pycache__"
        cache.mkdir()
        (cache / "op.pyc").write_bytes(b"x")
        head = self.agreed()["trial"]["head"]
        self.assertIsNone(code_package.uncommitted(self.folder, code_package.snapshot(self.folder)))
        self.assertEqual(history.names(self.folder, "code"), {"code/mission/__init__.py", "code/mission/op.py"})
        self.assertEqual(history.commit(self.folder, "Nothing new"), history.head(self.folder))
        self.assertTrue(history.same(self.folder, head, "HEAD", "code/mission/op.py"))
        (self.folder / "code" / ".gitignore").write_text("secret.py\n")
        self.put(secret="x = 1\n")
        self.assertIn("git ignores code/mission/secret.py", self.failed(self.agreed())[0]["message"])

    def test_what_stops_a_build_before_the_code_runs(self):
        with mock.patch.object(code_package, "_plain") as run, mock.patch.object(code_box, "build", run):
            for package, told in (("", "name the Operation's package"), (f"{UP}/up", "not a Python package name"),
                                  ("json", "a module the build itself uses"), ("mission", "no package code/mission")):
                with self.subTest(package):
                    self.patch_doc({"kind": "code", "package": package})
                    self.assertIn(told, self.failed(self.good(self.build()))[0]["message"])
                    step = next(s for s in self.good(self.http.get(f"{self.url}/workflow"))["steps"]
                                if s["id"] == "implementation")
                    self.assertIn(step["state"], ("empty", "problems"))
            (self.folder / "code" / "mission" / ".git").mkdir(parents=True)
            self.assertIn("a git repository of its own", self.failed(self.good(self.build()))[0]["message"])
            run.assert_not_called()

    def test_a_good_build_is_a_trial_like_any_other(self):
        self.put(__init__=INIT, op=OP)
        self.http.post(f"{self.url}/patch", json={"patch": [{"op": "add", "path": "/objectives", "value": [
            {"id": "P1", "text": "Take {player:the **village**}"}]}]})

        def run(code, agreed, doc, out):
            mod = Path(out) / doc.identity.mod_folder
            mod.mkdir(parents=True, exist_ok=True)
            (mod / "Config.ini").write_text("[Properties]\n")
            return code_package.BuildResult(True, str(out), ["gate 1 strings: fine"], "999",
                                            [{"id": "strings", "ok": True, "message": "fine"}])
        with mock.patch.object(code_package, "run", run):
            state = self.agreed()
        trial = state["trial"]
        self.assertEqual((trial["steps"]["build"]["status"], trial["game_build"], state["changed"]), ("ok", "999", False))
        self.assertEqual(self.good(self.http.get(self.url))["doc"]["game_build"], "999")
        lines = {line["id"]: line for line in trial["sheet"]["lines"]}
        self.assertIn("Take the village.", lines["objective-P1"]["watch"])
        self.put(op=OP + "# changed\n")
        self.assertTrue(self.state()["changed"])


class CodeBuildTest(unittest.TestCase):
    """The child process's own part, over packages that are never imported by the studio."""

    def load(self, content="", **files):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        name = f"pkg_{self.id().rsplit('.', 1)[1]}_{len(sys.modules)}"
        for stem, text in files.items():
            path = Path(tmp.name) / name / f"{stem}.py"
            path.parent.mkdir(exist_ok=True)
            path.write_text(text)
        with mock.patch.object(sys, "path", [tmp.name, *sys.path]), mock.patch.object(sys, "dont_write_bytecode", True):
            try:
                return folder.load(name, content)
            finally:
                for module in [m for m in sys.modules if m.split(".")[0] == name]:
                    del sys.modules[module]

    def test_where_profile_is(self):
        for files in ({"__init__": "CONTENTS = {'a': int}\ndef profile(): return 'p'\n"},
                      {"__init__": "CONTENTS = {'a': int}\n", "profile": "def profile(): return 'p'\n"}):
            profile, content = self.load(**files)
            self.assertEqual((profile(), content), ("p", int))

    def test_what_a_package_must_give(self):
        two = "CONTENTS = {'a': int, 'b': str}\ndef profile(): pass\n"
        self.assertIs(self.load("b", __init__=two)[1], str)
        for content, init, told in (("", two, "several contents"), ("c", two, "no content 'c'"), ("", "", "no CONTENTS"),
                                    ("", "CONTENTS = {'a': int}\n", "no function profile")):
            with self.subTest(told), self.assertRaisesRegex(CheckError, told):
                self.load(content, __init__=init)


class PlaySheetTest(unittest.TestCase):
    def test_lines_come_from_the_design(self):
        doc = opdoc.to_json(opdoc.new("Hold On", "Geisa")) | {
            "implementation": {"kind": "code"}, "phases": [{"id": "1", "name": "Assault", "ends_when": "It falls"}] * 2,
            "endings": [{"id": "w", "kind": "win", "grade": "Total victory"}]}
        sheet = play_sheet(doc)
        self.assertEqual([line["id"] for line in sheet["lines"]],
                         ["menu", "intro", "phase-1", "phase-1-2", "ending-w"])
        self.assertIn("It ends when: It falls.", sheet["lines"][2]["watch"])


@unittest.skipIf(stock.setup_problem(), "no stock data configured")
class StockTest(CodeCase):
    def test_twin_strike_through_the_studio(self):
        """The same gate lines and the same mod as its own build script gives, which runs meanwhile."""
        mock.patch.stopall()
        share_the_box(self)
        own_root = self.tmp / "own"
        with mock.patch.dict(os.environ, {workspace.ENV_HOME: str(self.tmp / "ops"),
                                          paths.ENV_BUILD: str(self.tmp / "build")}), \
                (self.tmp / "own.log").open("wb") as log:
            own = subprocess.Popen([sys.executable, "-B", str(TWIN_STRIKE / "build.py"), "--content", "op", "--out",
                                    str(own_root / "op")], stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                   env=os.environ | {paths.ENV_BUILD: str(own_root)})
            self.addCleanup(own.wait)
            self.addCleanup(own.kill)
            http = self.http = page(create_app())
            spec = json.loads((TWIN_STRIKE / "docs" / "storyboard.json").read_text(encoding="utf-8"))
            self.id = self.good(http.post("/api/ops/import-storyboard", json=spec))["id"]
            self.url, folder = f"/api/ops/{self.id}", workspace.op_dir(self.id)
            shutil.copytree(TWIN_STRIKE / "twinstrike", folder / "code" / "twinstrike",
                            ignore=shutil.ignore_patterns("__pycache__"))
            self.good(http.post(f"{self.url}/patch", json={"patch": [
                {"op": "replace", "path": "/implementation/package", "value": "twinstrike"}]}))
            row, = self.failed(self.agreed())
            self.assertIn("identity.", row["message"])      # the imported document has a name of its own making
            self.good(http.post(f"{self.url}/patch", json={"patch": [
                {"op": "replace", "path": "/identity/mod_folder", "value": "TwinStrike"},
                {"op": "replace", "path": "/identity/scenario", "value": "challenge_OperationTwinStrike"}]}))
            state = self.good(self.build())
            step = state["trial"]["steps"]["build"]
            self.assertEqual(step["status"], "ok", step["log"])
            self.assertEqual(own.wait(1200), 0)
            printed = (self.tmp / "own.log").read_bytes().decode("utf-8")
            lines = printed.splitlines()        # each gate's line, then each pack read back: the Studio's good rows
            expected = [m[1] for line in lines if (m := re.fullmatch(r"gate \d+ [^:]+: (.*)", line))] + [
                line.strip() for line in lines[lines.index("gate 6 packs read back:") + 1:] if line.startswith("  ")]
            self.assertGreater(len(expected), 10)
            self.assertEqual([r["message"] for r in step["log"] if r["ok"]], expected)
            mod = paths.build_root() / "studio" / self.id / "TwinStrike"
            self.assertEqual(pipeline.hashes(mod), pipeline.hashes(own_root / "op" / "TwinStrike"))
            self.assertEqual(state["trial"]["game_build"], gamebuild.installed_build())
            self.assertFalse(state["changed"])
            self.assertIn("phase-1", [line["id"] for line in state["trial"]["sheet"]["lines"]])


class TestFailure(unittest.TestCase):
    def test_a_gates_list_starts_on_the_line_the_page_shows(self):
        said = code_build.failure(ValueError("fire range:\n  A is too near\n  B is too near"), "no-such-folder")
        self.assertEqual([line.strip() for line in said], ["FAILED: fire range: A is too near (and 1 more)", "B is too near"])
        self.assertEqual(code_build.failure(ValueError("map:\n  A"), "no-such-folder"), ["FAILED: map: A"])
        self.assertEqual(code_build.failure(ValueError("one line"), "no-such-folder"), ["FAILED: one line"])


if __name__ == "__main__":
    unittest.main()
