"""Tests for modkit.studio.ai.diagnose: what the model may read, the report, and the one repair, with scripted turns."""
import json
import unittest
from types import SimpleNamespace
from unittest import mock

from modkit.studio.ai import diagnose
from modkit.studio.ai.providers import Provider, ToolCall, Turn

PATCH = [{"op": "replace", "path": "/identity/name", "value": "Better"}]
BROKEN = [{"op": "remove", "path": "/nowhere"}]
TRIAL = {"n": 2, "sheet": None, "steps": {
    "build": {"status": "ok"}, "install": None, "debrief": {"text": "it stopped"},
    "diagnose": {"findings": [{"id": "crash", "ok": False, "message": "boom", "records": ["named"]}],
                 "records": [{"id": "matched"}]}}}


class Box:
    def search_knowledge(self, q):
        return [{"id": "searched"}]

    def run_checks(self, patch):
        if patch == BROKEN:
            raise LookupError("nothing at /nowhere")
        return [SimpleNamespace(id="name", ok=True, message="", where=None)]


def report(explanation="It is [[matched]].", patch=None, records=("named",)):
    suspects = [{"title": "The deck", "why": "It stopped.", "records": list(records)}]
    return (diagnose.REPORT, {"explanation": explanation, "suspects": suspects} | ({"patch": patch} if patch else {}))


class DiagnoseTest(unittest.TestCase):
    def run_(self, *turns, **options):
        """Run over scripted turns, each a text or a list of (tool, arguments); ``self.sent`` is each conversation."""
        self.sent = []
        script = iter(turns)

        def complete(provider, system, messages, tools, client=None):
            self.sent.append(list(messages))
            self.tools = [t["name"] for t in tools]
            turn = next(script)
            if isinstance(turn, str):
                return Turn(turn)
            return Turn("", [ToolCall(f"c{i}", name, args) for i, (name, args) in enumerate(turn)], "tools")
        with mock.patch.object(diagnose, "complete", complete):
            return diagnose.run({}, TRIAL, Box(), Provider(id="a", kind="openai", model="m"), **options)

    def results(self, at=-1):
        return [(r.content, r.is_error) for r in self.sent[at][-1]["results"]]

    def test_reads_then_reports(self):
        done = self.run_([("read_trial", {}), ("read_diagnostics", {}), ("search_knowledge", {"q": "deck"})],
                         [report("See [[matched]] and [[searched]].", PATCH)])
        trial, found, _search = (json.loads(content) for content, _ in self.results())
        self.assertEqual((trial["steps"]["debrief"]["text"], "diagnose" in trial["steps"]), ("it stopped", False))
        self.assertEqual(found["findings"][0]["message"], "boom")
        self.assertEqual((done.explanation, done.patch), ("See [[matched]] and [[searched]].", PATCH))
        self.assertEqual((done.suspects[0]["records"], done.checks[0]["ok"]), (["named"], True))
        self.assertTrue(done.summary)
        self.assertNotIn("propose_change", self.tools)

    def test_an_invented_record_goes_back_once_then_is_cut(self):
        bad = [report("It is [[invented]].", records=("named", "made-up"))]
        done = self.run_(bad, bad)
        self.assertIn("invented", self.results()[0][0])
        self.assertEqual((done.explanation, done.suspects[0]["records"]), ("It is invented.", ["named"]))

    def test_a_patch_that_does_not_apply_goes_back_once_then_is_cut(self):
        bad = [report(patch=BROKEN)]
        self.assertEqual(self.run_(bad, [report(patch=PATCH)]).patch, PATCH)
        done = self.run_(bad, bad)
        self.assertEqual((done.patch, done.checks), (None, []))
        self.assertEqual(done.explanation, "It is [[matched]].")

    def test_wrong_calls_are_the_models_to_fix(self):
        done = self.run_([(diagnose.REPORT, {}), ("propose_change", {"patch": PATCH, "summary": "x"}), ("nothing", {})],
                         "I cannot tell from [[nowhere]].")
        self.assertTrue(all(is_error for _, is_error in self.results()))
        self.assertEqual((done.explanation, done.suspects), ("I cannot tell from nowhere.", []))

    def test_the_step_limit(self):
        done = self.run_(*[[("read_trial", {})]] * 3, max_steps=3)
        self.assertIn("3 steps", done.explanation)


if __name__ == "__main__":
    unittest.main()
