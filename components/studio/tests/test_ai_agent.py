"""Tests for modkit.studio.ai.agent, tools and prompt: the loop to a proposal, the repair, the step limit and the
knowledge search, with a scripted provider over a mock transport. No network."""
import json
import unittest
from types import SimpleNamespace

import httpx

from modkit.core.knowledge import schema
from modkit.studio.ai import agent, prompt, tools
from modkit.studio.ai import providers as pv

DOC = {"format": 1, "identity": {"name": "Test"}, "deck": []}
GOOD = [{"op": "replace", "path": "/identity/name", "value": "Better"}]
FAILS = [{"op": "replace", "path": "/identity/name", "value": ""}]
BROKEN = [{"op": "remove", "path": "/nowhere"}]
ASK = [{"role": "user", "content": "Rename it."}]


class Box:
    def __init__(self, always=()):
        self.always, self.patches = list(always), []

    def list_maps(self):
        return [{"id": "SomeMap"}]

    def search_units(self, q):
        raise FileNotFoundError(2, "No such file", "secret/place")

    def search_knowledge(self, q):
        return [{"id": "a-record", "summary": q}]

    def run_checks(self, patch):
        self.patches.append(patch)
        if patch == BROKEN:
            raise LookupError("nothing at /nowhere")
        return [SimpleNamespace(id="name", ok=patch != FAILS, message="name", where="/identity/name"), *self.always]


class Anthropic:
    provider = pv.Provider(id="a", kind="anthropic", model="m", api_key="k")

    @staticmethod
    def answer(text, calls, length):
        blocks = [{"type": "text", "text": text}] if text else []
        blocks += [{"type": "tool_use", "id": f"t{i}", "name": n, "input": a} for i, (n, a) in enumerate(calls)]
        return {"content": blocks, "stop_reason": "max_tokens" if length else "tool_use" if calls else "end_turn"}

    @staticmethod
    def results(sent):
        last = sent["messages"][-1]["content"]
        return [(r["content"], r.get("is_error", False)) for r in last]


class OpenAI:
    provider = pv.Provider(id="o", kind="openai", model="m", api_key="k")

    @staticmethod
    def answer(text, calls, length):
        message = {"role": "assistant", "content": text or None}
        if calls:
            message["tool_calls"] = [{"id": f"t{i}", "type": "function", "function": {
                "name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(calls)]
        return {"choices": [{"message": message,
                             "finish_reason": "length" if length else "tool_calls" if calls else "stop"}]}

    @staticmethod
    def results(sent):
        out = []
        for m in reversed(sent["messages"]):
            if m["role"] != "tool":
                break
            out.insert(0, (m["content"].removeprefix("ERROR: "), m["content"].startswith("ERROR: ")))
        return out


def turn(*calls, text="", length=False):
    return text, calls, length


def propose(patch, summary="A new name."):
    return "propose_change", {"patch": patch, "summary": summary}


class Loop:
    """Every test runs for both provider kinds."""

    def chat(self, *turns, box=None, messages=ASK, doc=DOC, **kw):
        queue, self.sent = list(turns), []

        def handle(request):
            self.sent.append(json.loads(request.content))
            return httpx.Response(200, json=self.kind.answer(*queue.pop(0)))

        self.box = box or Box()
        with httpx.Client(transport=httpx.MockTransport(handle)) as client:
            return agent.chat(doc, self.kind.provider, messages, self.box, client=client, **kw)

    def results(self, step):
        """What the model was told before its ``step``-th turn."""
        return self.kind.results(self.sent[step])

    def test_plain_reply(self):
        self.assertEqual(self.chat(turn(text="Hello.")), agent.ChatResult("Hello."))
        self.assertEqual(len(self.sent), 1)

    def test_loop_ends_in_a_proposal(self):
        got = self.chat(turn(("get_operation", {}), ("search_knowledge", {"q": "name"})),
                        turn(("run_checks", {"patch": GOOD})),
                        turn(propose(GOOD), text="I propose a name."))
        self.assertEqual((got.reply, got.patch, got.summary), ("I propose a name.", GOOD, "A new name."))
        self.assertEqual(got.checks, [{"id": "name", "ok": True, "message": "name", "where": "/identity/name"}])
        self.assertEqual([json.loads(c) for c, _ in self.results(1)], [DOC, [{"id": "a-record", "summary": "name"}]])
        self.assertTrue(json.loads(self.results(2)[0][0])[0]["ok"])
        self.assertEqual(len(self.sent), 3)

    def test_summary_stands_in_for_a_missing_reply(self):
        self.assertEqual(self.chat(turn(propose(GOOD))).reply, "A new name.")

    def test_repair(self):
        for bad, told in ((FAILS, '"id": "name"'), (BROKEN, "nothing at /nowhere")):
            with self.subTest(told):
                got = self.chat(turn(propose(bad)), turn(propose(GOOD)))
                self.assertEqual(got.patch, GOOD)
                (text, is_error), = self.results(1)
                self.assertTrue(is_error)
                self.assertIn(told, text)

    def test_repair_happens_once(self):
        got = self.chat(turn(propose(FAILS)), turn(propose(BROKEN)))
        self.assertEqual((got.patch, len(self.sent)), (BROKEN, 2))
        self.assertEqual([(c["id"], c["ok"]) for c in got.checks], [("patch", False)])

    def test_given_up_repair_still_shows_the_proposal(self):
        got = self.chat(turn(propose(FAILS)), turn(text="I cannot fix it."))
        self.assertEqual((got.reply, got.patch, got.checks[0]["ok"]), ("I cannot fix it.", FAILS, False))

    def test_old_failures_are_shown_but_not_sent_back(self):
        box = Box(always=[{"id": "setup", "ok": False, "message": "no game data", "where": None}])
        got = self.chat(turn(propose(GOOD)), box=box)
        self.assertEqual(([c["id"] for c in got.checks if not c["ok"]], len(self.sent)), (["setup"], 1))

    def test_step_limit(self):
        got = self.chat(*[turn(("list_maps", {}))] * 3, max_steps=3)
        self.assertEqual((got.patch, len(self.sent)), (None, 3))
        self.assertIn("3 steps", got.reply)

    def test_step_limit_after_a_proposal(self):
        got = self.chat(turn(propose(FAILS)), turn(("list_maps", {})), max_steps=2)
        self.assertEqual((got.patch, got.checks[0]["ok"]), (FAILS, False))

    def test_tool_errors_go_to_the_model(self):
        self.chat(turn(("nope", {}), ("run_checks", {}), ("search_units", {"q": "x"}),
                       ("run_checks", {"patch": [{"op": "move", "path": "/a"}]})), turn(text="Sorry."))
        texts = [t for t, is_error in self.results(1) if is_error]
        self.assertEqual(len(texts), 4)
        self.assertIn("no tool 'nope'", texts[0])
        self.assertIn("missing argument 'patch'", texts[1])
        self.assertNotIn("secret", texts[2])  # no local path leaves the machine
        self.assertIn("operation 0", texts[3])

    def test_patch_as_text(self):
        self.assertEqual(self.chat(turn(propose(json.dumps(GOOD)))).patch, GOOD)

    def test_second_proposal_in_a_turn(self):
        got = self.chat(turn(propose(GOOD), propose(FAILS)))
        self.assertEqual(got.patch, GOOD)

    def test_cut_off_calls_are_not_run(self):
        got = self.chat(turn(propose(GOOD), length=True), turn(text="Shorter.", length=True))
        self.assertEqual((got.patch, self.box.patches), (None, []))
        self.assertIn("cut off", self.results(1)[0][0])
        self.assertIn("cut off", got.reply)

    def test_history(self):
        self.chat(turn(text="ok"), messages=[{"role": "assistant", "content": "Welcome"}, *ASK,
                                             {"role": "assistant", "content": " "}, *ASK])
        self.assertEqual([m["role"] for m in self.sent[0]["messages"] if m["role"] != "system"], ["user", "user"])
        for bad in ([], [{"role": "assistant", "content": "x"}]):
            with self.assertRaises(ValueError):
                self.chat(messages=bad)


class LoopAnthropic(Loop, unittest.TestCase):
    kind = Anthropic


class LoopOpenAI(Loop, unittest.TestCase):
    kind = OpenAI


class Definitions(unittest.TestCase):
    def test_tools(self):
        self.assertEqual([t["name"] for t in tools.TOOLS],
                         ["get_operation", "list_maps", "search_units", "search_knowledge", "run_checks",
                          "propose_change"])
        for t in tools.TOOLS:
            self.assertLessEqual(set(t["schema"]["required"]), set(t["schema"]["properties"]))

    def test_prompt_names_only_real_tools_and_no_records(self):
        for name in ("get_operation", "run_checks", "propose_change", "search_knowledge", "search_units", "list_maps"):
            self.assertIn(name, prompt.SYSTEM)
        self.assertEqual(set(schema.CITATION_RE.findall(prompt.SYSTEM)), {"id"})


class Knowledge(unittest.TestCase):
    def test_finds_every_mechanism_by_its_id(self):
        corpus = tools._installed_corpus()
        self.assertTrue(corpus.mechanisms)
        for id_, record in list(corpus.mechanisms.items())[:5]:
            found = tools.search_knowledge(id_.replace("-", " "))
            self.assertIn({"id": id_, "kind": "mechanism", "status": record.status, "summary": record.title}, found)

    def test_limits_and_misses(self):
        self.assertLessEqual(len(tools.search_knowledge("the", limit=3)), 3)
        self.assertEqual(tools.search_knowledge("zzzqqq"), [])
        self.assertEqual(tools.search_knowledge(""), [])


if __name__ == "__main__":
    unittest.main()
