"""Tests for modkit.studio.server: every route, with stand-ins for the document, compiler, stock and AI modules."""
import copy
import json
import os
import tempfile
import threading
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock


from modkit.core import paths
from modkit.studio import workspace
from modkit.studio.ai import agent, providers
from modkit.studio.server import create_app
from page_client import page

RENAME = [{"op": "replace", "path": "/identity/name", "value": "Renamed"}]


class PatchError(Exception):
    pass


def apply_patch(doc, patch):
    """Enough of RFC 6902 for the tests: add or replace one value."""
    doc = copy.deepcopy(doc)
    for step in patch:
        *parents, last = step["path"].strip("/").split("/")
        target = doc
        for key in parents:
            target = target.get(key, {})
        if step["op"] != "add" and (step["op"] != "replace" or last not in target):
            raise PatchError(f"cannot {step['op']} {step['path']}")
        target[last] = step["value"]
    return doc


def check(doc):
    if doc["identity"]["name"] == "Crash":
        raise RuntimeError("boom")
    return [types.SimpleNamespace(id="name", ok=True, message=doc["identity"]["name"], where="/identity/name")]


def new(name, map_id):
    if map_id != "SomeMap":
        raise ValueError(f"unknown map {map_id}")
    return {"identity": {"name": name}, "map": {"stock": map_id}}


def picture(map_id, kind="Preview"):
    if map_id != "SomeMap":
        raise KeyError(map_id)
    return b"png " + kind.encode()


OPDOC = types.SimpleNamespace(
    PatchError=PatchError, new=new, apply_patch=apply_patch, to_json=lambda doc: doc,
    load=lambda path: json.loads(Path(path).read_text(encoding="utf-8")),
    save=lambda doc, path: Path(path).write_text(json.dumps(doc), encoding="utf-8"))
COMPILE = types.SimpleNamespace(
    check=check, build=lambda doc, out_dir: types.SimpleNamespace(ok=True, out_dir=out_dir, log=["built"]))
STOCK = types.SimpleNamespace(
    status=lambda: {"configured": True, "game_build": "1", "verified": False, "message": ""},
    maps=lambda: [{"id": "SomeMap", "size": [1, 1], "playable": []}], map_picture=picture,
    units=lambda q="", limit=50, lang="US", **wanted: [{"id": q, "label": str(limit)}])


class ServerCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        patcher = mock.patch.dict(os.environ, {workspace.ENV_HOME: str(self.tmp / "ops"),
                                               paths.ENV_BUILD: str(self.tmp / "build")})
        patcher.start()
        self.addCleanup(patcher.stop)
        web = self.tmp / "web"
        web.mkdir()
        (web / "index.html").write_text("<p>studio</p>")
        (web / "app.js").write_text("export {}")
        self.app = create_app(opdoc=OPDOC, compile=COMPILE, stock=STOCK, ai=self.ai(), web_dir=web)
        self.http = page(self.app)

    def ai(self):
        return types.SimpleNamespace()

    def new(self, name="Op"):
        done = self.http.post("/api/ops", json={"name": name, "map": "SomeMap"})
        self.assertEqual(done.status_code, 200, done.text)
        return done.json()

    def refused(self, done, status):
        self.assertEqual(done.status_code, status, done.text)
        self.assertEqual(list(done.json()), ["error"])


class OpsTest(ServerCase):
    def test_create_list_get(self):
        made = self.new()
        self.assertEqual(made["id"], "op")
        self.assertEqual(made["doc"]["identity"]["name"], "Op")
        self.assertEqual(self.http.get("/api/ops").json(), [{"id": "op", "name": "Op"}])
        self.assertEqual(self.http.get("/api/ops/op").json(), made)

    def test_create_refused(self):
        self.refused(self.http.post("/api/ops", json={"name": "Op", "map": "Nowhere"}), 422)
        self.refused(self.http.post("/api/ops", json={"name": ""}), 422)
        self.assertEqual(self.http.get("/api/ops").json(), [])

    def test_unknown_op(self):
        for path in ("", "/checks", "/history"):
            self.refused(self.http.get("/api/ops/none" + path), 404)

    def test_patch_saves_and_commits_without_checking(self):
        made = self.new()
        done = self.http.post("/api/ops/op/patch", json={"patch": RENAME, "message": "Rename", "author": "hand"}).json()
        self.assertNotEqual(done["head"], made["head"])
        self.assertIsNone(done["checks"])
        self.assertEqual(self.http.get("/api/ops/op/checks").json(), {"head": done["head"], "results": [
            {"id": "name", "ok": True, "message": "Renamed", "where": "/identity/name"}]})
        self.assertEqual(self.http.get("/api/ops/op").json(), {"id": "op", "doc": done["doc"], "head": done["head"]})
        log = self.http.get("/api/ops/op/history").json()
        self.assertEqual([(e["message"], e["author"]) for e in log], [("Rename", "hand"), ("Create Op", "hand")])
        self.assertEqual(log[0]["sha"], done["head"])

    def test_bad_patch_changes_nothing(self):
        made = self.new()
        bad = [{"patch": [{"op": "replace", "path": "/nope", "value": 1}]}, {"patch": "x"}, {},
               {"patch": RENAME, "author": "robot"}]
        for body in bad:
            self.refused(self.http.post("/api/ops/op/patch", json=body), 422)
        self.assertEqual(self.http.get("/api/ops/op").json(), made)

    def test_a_crashing_check_is_a_failed_check(self):
        self.new("Crash")
        results = self.http.get("/api/ops/crash/checks").json()["results"]
        self.assertFalse(results[0]["ok"])
        self.assertIn("boom", results[0]["message"])

    def test_checks_wait_for_the_warm_up_and_edits_do_not(self):
        self.new()
        studio, go = self.app.state.studio, threading.Event()
        with mock.patch.object(STOCK, "warm", lambda: go.wait(10) and 1 / 0, create=True), \
                mock.patch("sys.stderr"), ThreadPoolExecutor() as pool:
            studio.warm()
            self.assertFalse(self.http.get("/api/status").json()["checks_ready"])
            waiting = pool.submit(self.http.get, "/api/ops/op/checks")
            self.assertEqual(self.http.post("/api/ops/op/patch", json={"patch": RENAME}).status_code, 200)
            self.assertFalse(waiting.done())
            go.set()   # and a warm-up that fails still lets the checks run
            self.assertTrue(waiting.result(10).json()["results"][0]["ok"])
        self.assertTrue(self.http.get("/api/status").json()["checks_ready"])

    def test_restore(self):
        made = self.new()
        self.http.post("/api/ops/op/patch", json={"patch": RENAME})
        done = self.http.post("/api/ops/op/restore", json={"sha": made["head"]}).json()
        self.assertEqual(done["doc"], made["doc"])
        self.assertIsNone(done["checks"])
        self.assertEqual(len(self.http.get("/api/ops/op/history").json()), 3)
        self.refused(self.http.post("/api/ops/op/restore", json={"sha": "deadbeef"}), 422)

    def test_rename(self):
        self.new()
        done = self.http.post("/api/ops/op/rename", json={"name": "  A new \n name "}).json()
        self.assertEqual(done["doc"]["identity"]["name"], "A new name")
        self.assertEqual(self.http.get("/api/ops").json(), [{"id": "op", "name": "A new name"}])
        self.assertEqual(self.http.get("/api/ops/op/history").json()[0]["message"], "Rename to A new name")
        self.refused(self.http.post("/api/ops/op/rename", json={"name": "  "}), 422)
        self.refused(self.http.post("/api/ops/none/rename", json={"name": "x"}), 404)

    def test_delete_keeps_the_folder_aside(self):
        self.new()
        self.assertEqual(self.http.delete("/api/ops/op").json(), {})
        self.refused(self.http.get("/api/ops/op"), 404)
        self.refused(self.http.delete("/api/ops/op"), 404)
        self.assertEqual(self.http.get("/api/ops").json(), [])
        kept, = (self.tmp / "ops" / workspace.DELETED).iterdir()
        self.assertTrue((kept / workspace.DOC_NAME).is_file() and (kept / ".git").is_dir())
        self.assertEqual(self.new()["id"], "op")

    def test_build(self):
        self.new()
        done = self.http.post("/api/ops/op/build").json()
        self.assertEqual(done, {"ok": True, "out_dir": str(self.tmp / "build" / "studio" / "op"), "log": ["built"]})
        with mock.patch.object(COMPILE, "build", side_effect=RuntimeError("gate 3")):
            done = self.http.post("/api/ops/op/build").json()
        self.assertFalse(done["ok"])
        self.assertIn("gate 3", done["log"][0])

    def test_a_good_build_marks_the_document_with_the_game_build(self):
        head = self.new()["head"]
        self.app.state.studio.proposals["op"]["p"] = {"head": head}

        def build(ok, game_build):
            done = types.SimpleNamespace(ok=ok, out_dir="out", log=[], game_build=game_build)
            with mock.patch.object(COMPILE, "build", return_value=done):
                self.http.post("/api/ops/op/build")
            return self.http.get("/api/ops/op").json()

        self.assertEqual(build(False, None)["head"], head)
        first = build(True, "123")
        self.assertEqual(first["doc"]["game_build"], "123")
        self.assertNotEqual(first["head"], head)
        self.assertEqual(self.app.state.studio.proposals["op"]["p"]["head"], first["head"])
        self.assertEqual(build(True, "123")["head"], first["head"], "the same build again is no new version")
        self.assertEqual(build(True, "124")["doc"]["game_build"], "124")


class CommentsTest(ServerCase):
    NOTE = {"text": " Too dark here. ", "tab": "map", "op": "op", "head": "abc", "viewport": [960, 950],
            "anchor": {"map": [384.5, 512]}, "element_text": "Hold here"}

    def add(self, **other):
        done = self.http.post("/api/comments", json={**self.NOTE, **other})
        self.assertEqual(done.status_code, 200, done.text)
        return done.json()

    def listed(self, query=""):
        return self.http.get("/api/comments" + query).json()["comments"]

    def test_add_change_delete(self):
        self.assertEqual(self.listed(), [])
        made = self.add()
        self.assertEqual((made["n"], made["status"], made["text"], made["anchor"]["map"]),
                         (1, "open", "Too dark here.", [384.5, 512]))
        on_row = self.add(tab="forces", anchor={"path": "#forces > table", "offset": [0.5, 0.5], "pointer": "/deck/0"})
        other = self.add(op="other")
        self.assertEqual((on_row["n"], other["n"]), (2, 1))
        self.assertEqual(self.listed(), [made, on_row, other])
        self.assertEqual(self.listed("?op=op"), [made, on_row])

        url = f"/api/comments/{made['id']}"
        self.assertEqual(self.http.patch(url, json={"status": "resolved"}).json(), {**made, "status": "resolved"})
        changed = self.http.patch(url, json={"text": "Fine \u2028 now"}).json()
        self.assertEqual((changed["text"], changed["status"]), ("Fine \u2028 now", "resolved"))
        self.assertEqual(self.listed()[0], changed)
        self.assertEqual(self.http.delete(url).json(), {})
        self.refused(self.http.delete(url), 404)
        self.refused(self.http.patch(url, json={"text": "x"}), 404)
        self.assertEqual(self.listed(), [on_row, other])

    def test_the_file_is_one_object_a_line_in_the_workspace(self):
        made = self.add(text="\u5b88\u4f4f\nhere")
        self.add()
        file = Path(self.http.get("/api/comments").json()["file"])
        self.assertEqual(file, workspace.root() / "comments.jsonl")
        lines = file.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(json.loads(lines[0]), made)

    def test_refused(self):
        for bad in ({"text": "  "}, {"viewport": None}, {"anchor": {"elsewhere": 1}}, {"element_text": "x" * 81}):
            self.refused(self.http.post("/api/comments", json={**self.NOTE, **bad}), 422)
        made = self.add()
        self.refused(self.http.patch(f"/api/comments/{made['id']}", json={"status": "gone"}), 422)

    def test_a_line_that_does_not_read_is_reported_and_kept(self):
        self.add()
        file = workspace.root() / "comments.jsonl"
        with open(file, "a", encoding="utf-8") as f:
            f.write("not json\n")
        before = file.read_bytes()
        for done in (self.http.get("/api/comments"), self.http.post("/api/comments", json=self.NOTE)):
            self.refused(done, 500)
            self.assertIn("line 2", done.json()["error"])
        self.assertEqual(file.read_bytes(), before)

    def test_a_deleted_operation_takes_its_comments_along(self):
        self.new()
        self.add()
        kept = self.add(op="other")
        self.http.delete("/api/ops/op")
        self.assertEqual(self.listed(), [kept])
        aside, = (self.tmp / "ops" / workspace.DELETED).iterdir()
        self.assertIn("Too dark here.", (aside / "comments.jsonl").read_text(encoding="utf-8"))


class AiTest(ServerCase):
    def ai(self):
        # The real provider records (kept in the temp workspace) and a scripted chat: no network.
        providers.save([providers.Provider(id="cloud", kind="openai", model="m", base_url="https://ai.example",
                                           api_key="K1")])
        self.answer = self.result("Renamed it.", RENAME, "Rename the Operation")
        self.asked = []

        def chat(doc, provider, messages, toolbox):
            self.asked.append((provider.key, messages, toolbox.search_units("x")[0]["id"],
                               toolbox.list_maps()[0]["id"], toolbox.search_knowledge("k"),
                               toolbox.run_checks([])[0].message, toolbox.run_checks(RENAME)[0].message))
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer
        return types.SimpleNamespace(providers=providers, agent=types.SimpleNamespace(chat=chat),
                                     tools=types.SimpleNamespace(search_knowledge=lambda q: [q]))

    def result(self, reply, patch=None, summary=""):
        checks = [{"id": "name", "ok": True, "message": "Renamed", "where": None}] if patch else []
        return agent.ChatResult(reply, patch, summary, checks)

    def chat(self, provider="cloud"):
        return self.http.post("/api/ops/op/ai/chat",
                              json={"provider": provider, "messages": [{"role": "user", "content": "rename it"}]})

    def test_providers_never_show_a_key(self):
        shown = {"id": "cloud", "kind": "openai", "model": "m", "base_url": "https://ai.example", "configured": True,
                 "has_key": True}
        self.assertEqual(self.http.get("/api/ai/providers").json(), [shown])
        body = [{"id": "cloud", "kind": "openai", "model": "m2", "base_url": "https://ai.example"},
                {"id": "new", "kind": "anthropic", "model": "y", "base_url": "", "api_key": "K2"}]
        done = self.http.put("/api/ai/providers", json=body)
        self.assertEqual([(p["id"], p["model"], p["configured"]) for p in done.json()],
                         [("cloud", "m2", True), ("new", "y", True)])
        self.assertNotIn("K1", done.text)
        self.assertNotIn("K2", done.text)
        self.assertEqual([p.api_key for p in providers.load()], ["K1", "K2"])

    def test_an_empty_key_clears_the_saved_one(self):
        body = [{"id": "cloud", "kind": "openai", "model": "m", "base_url": "https://ai.example", "api_key": ""}]
        done = self.http.put("/api/ai/providers", json=body).json()[0]
        self.assertEqual((done["configured"], done["has_key"]), (False, False))

    def test_bad_providers_are_refused_without_quoting_a_key(self):
        good = {"id": "a", "kind": "openai", "model": "m", "api_key": "K3"}
        for body in ([good, good], [{**good, "kind": "other"}], [{**good, "id": "a b"}], [{"api_key": "K3"}], {}):
            done = self.http.put("/api/ai/providers", json=body)
            self.refused(done, 422)
            self.assertNotIn("K3", done.text)
        self.assertEqual([p.id for p in providers.load()], ["cloud"])

    def test_a_proposal_changes_nothing_until_applied(self):
        made = self.new()
        proposal = self.chat().json()["proposal"]
        self.assertEqual((proposal["patch"], proposal["summary"]), (RENAME, "Rename the Operation"))
        self.assertEqual(proposal["checks"][0]["message"], "Renamed")
        self.assertEqual(self.asked, [("K1", [{"role": "user", "content": "rename it"}], "x", "SomeMap", ["k"],
                                       "Op", "Renamed")])
        self.assertEqual(self.http.get("/api/ops/op").json(), made)
        url = f"/api/ops/op/ai/proposals/{proposal['id']}"
        done = self.http.post(url + "/apply").json()
        self.assertEqual(done["doc"]["identity"]["name"], "Renamed")
        entry = self.http.get("/api/ops/op/history").json()[0]
        self.assertEqual((entry["sha"], entry["message"], entry["author"]),
                         (done["head"], "Rename the Operation", "ai:cloud"))
        self.refused(self.http.post(url + "/apply"), 404)

    def test_discard(self):
        made = self.new()
        url = f"/api/ops/op/ai/proposals/{self.chat().json()['proposal']['id']}"
        self.assertEqual(self.http.delete(url).json(), {})
        self.refused(self.http.delete(url), 404)
        self.refused(self.http.post(url + "/apply"), 404)
        self.assertEqual(self.http.get("/api/ops/op").json(), made)

    def test_a_proposal_for_an_earlier_version_is_refused(self):
        self.new()
        url = f"/api/ops/op/ai/proposals/{self.chat().json()['proposal']['id']}"
        self.http.post("/api/ops/op/patch", json={"patch": [{**RENAME[0], "value": "By hand"}]})
        self.refused(self.http.post(url + "/apply"), 409)
        self.assertEqual(self.http.get("/api/ops/op").json()["doc"]["identity"]["name"], "By hand")

    def test_replies_without_a_usable_patch(self):
        self.new()
        self.answer = self.result("Hello.")
        self.assertEqual(self.chat().json(), {"reply": "Hello.", "proposal": None})
        self.answer = self.result("Done.", [{"op": "replace", "path": "/nope", "value": 1}])
        done = self.chat().json()
        self.assertIsNone(done["proposal"])
        self.assertIn("does not fit", done["reply"])

    def test_chat_failures(self):
        self.new()
        self.refused(self.chat("nobody"), 404)
        self.answer = OSError("no network")
        self.refused(self.chat(), 502)
        self.answer = ValueError("the last message must be the modder's")
        self.refused(self.chat(), 422)


class StockAndPagesTest(ServerCase):
    def test_stock(self):
        self.assertTrue(self.http.get("/api/status").json()["configured"])
        self.assertEqual(self.http.get("/api/maps").json()[0]["id"], "SomeMap")
        self.assertEqual(self.http.get("/api/units?q=tank&limit=3").json(), [{"id": "tank", "label": "3"}])
        done = self.http.get("/api/maps/SomeMap/picture?kind=Big")
        self.assertEqual((done.content, done.headers["content-type"]), (b"png Big", "image/png"))
        self.refused(self.http.get("/api/maps/Nowhere/picture"), 404)

    def test_not_configured(self):
        with mock.patch.object(STOCK, "maps", side_effect=paths.NotConfigured("run warno-setup")):
            self.refused(self.http.get("/api/maps"), 503)

    def test_a_crash_answers_an_error(self):
        http = page(self.app, raise_server_exceptions=False)
        with mock.patch.object(STOCK, "units", side_effect=RuntimeError("boom")):
            self.refused(http.get("/api/units"), 500)

    def test_pages(self):
        self.assertIn("studio", self.http.get("/").text)
        self.assertTrue(self.http.get("/app.js").headers["content-type"].startswith("text/javascript"))
        self.refused(self.http.get("/api/nothing"), 404)

    def test_other_sites_are_refused(self):
        self.refused(self.http.post("/api/ops", json={"name": "Op", "map": "SomeMap"},
                                    headers={"Origin": "http://elsewhere.example"}), 403)
        own = f"http://127.0.0.1:{self.app.state.keys.port}"
        self.assertEqual(self.http.get("/api/ops", headers={"Origin": own}).status_code, 200)
        # Another port of this computer is another site (test_access has the rest).
        self.assertEqual(self.http.get("/api/ops", headers={"Origin": "http://127.0.0.1"}).status_code, 403)
        self.assertEqual(self.http.get("/api/ops", headers={"Host": "elsewhere.example"}).status_code, 400)
        self.assertEqual(self.http.get("/api/ops").json(), [])


if __name__ == "__main__":
    unittest.main()
