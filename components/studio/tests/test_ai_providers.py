"""Tests for modkit.studio.ai.providers: the saved records and their keys, and both wire formats over a mock
transport. No network."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

from modkit.studio.ai import providers as pv
from modkit.studio.ai.tools import TOOLS

KEY = "test-key-123"
ANTHROPIC = pv.Provider(id="claude", kind="anthropic", model="m-1", api_key=KEY)
LOCAL = pv.Provider(id="local", kind="openai", model="m-2", base_url="http://localhost:11434/v1/")
USER = [{"role": "user", "content": "hi"}]


def client(*answers):
    """A client that gives ``answers`` in turn (dict: 200 with it as JSON), and the requests it got."""
    queue, seen = list(answers), []

    def handle(request):
        seen.append(request)
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, httpx.Response) else httpx.Response(200, json=answer)

    return httpx.Client(transport=httpx.MockTransport(handle)), seen


def body(request):
    return json.loads(request.content)


def claude(*blocks, stop="end_turn"):
    return {"type": "message", "role": "assistant", "content": list(blocks), "stop_reason": stop}


def openai(finish="stop", **message):
    return {"choices": [{"index": 0, "finish_reason": finish, "message": {"role": "assistant", **message}}]}


class Records(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "home"
        patcher = mock.patch.dict(os.environ, {"MODKIT_STUDIO_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "MODKIT_STUDIO_KEY_MY_AI"):
            os.environ.pop(name, None)

    def test_round_trip(self):
        self.assertEqual(pv.load(), [])
        pv.save([ANTHROPIC, LOCAL])
        self.assertEqual(pv.load(), [ANTHROPIC, LOCAL])
        self.assertEqual([p.name for p in self.home.iterdir()], ["providers.json"])

    def test_saves_plain_records(self):
        pv.save([{"id": "x", "kind": "openai", "model": "m", "base_url": None, "api_key": None}])
        self.assertEqual(pv.load(), [pv.Provider(id="x", kind="openai", model="m")])

    def test_not_inside_a_repository(self):
        self.home.mkdir()
        (self.home.parent / "modkit.repo.toml").write_text("")
        with self.assertRaisesRegex(pv.ProviderError, "repository"):
            pv.save([ANTHROPIC])
        self.assertEqual(list(self.home.iterdir()), [])

    def test_duplicate_ids(self):
        with self.assertRaisesRegex(pv.ProviderError, "same id"):
            pv.save([LOCAL, LOCAL])

    def test_invalid_file_does_not_quote_the_key(self):
        self.home.mkdir()
        (self.home / "providers.json").write_text(json.dumps([{"id": "x", "kind": "other", "model": "m",
                                                               "api_key": [KEY]}]))
        with self.assertRaises(pv.ProviderError) as caught:
            pv.load()
        self.assertIn("kind", str(caught.exception))
        self.assertNotIn(KEY, str(caught.exception))

    def test_default_folder_is_the_users_config(self):
        del os.environ["MODKIT_STUDIO_HOME"]
        self.assertEqual(pv.config_path().parent.name, "modkit-studio")

    def test_key_sources(self):
        mine = pv.Provider(id="my-ai", kind="openai", model="m", base_url="https://example.org/v1")
        self.assertFalse(mine.configured)
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "vendor"}):
            self.assertEqual(mine.key, "")  # another server never gets the vendor's key
            self.assertEqual(pv.Provider(id="gpt", kind="openai", model="m").key, "vendor")
        with mock.patch.dict(os.environ, {"MODKIT_STUDIO_KEY_MY_AI": "own"}):
            self.assertEqual(mine.key, "own")
            self.assertTrue(mine.configured)
            self.assertEqual(mine.model_dump()["api_key"], "")  # never saved
        self.assertTrue(LOCAL.configured)

    def test_public_and_repr_hide_the_key(self):
        self.assertEqual(ANTHROPIC.public(), {"id": "claude", "kind": "anthropic", "model": "m-1", "base_url": "",
                                              "configured": True, "has_key": True})
        self.assertNotIn(KEY, repr(ANTHROPIC))

    def test_merge(self):
        def key(**edit):
            record = {"id": "claude", "kind": "anthropic", "model": "m-9", "base_url": ""} | edit
            return pv.merge([ANTHROPIC], [record])[0].api_key

        self.assertEqual(key(), KEY)
        self.assertEqual(key(api_key=None), KEY)
        self.assertEqual(key(api_key="new"), "new")
        self.assertEqual(key(api_key=""), "")
        self.assertEqual(key(base_url="https://example.org"), "")

    def test_bad_values(self):
        for bad in ({"id": "a\nb"}, {"id": ""}, {"base_url": "file:///x"}, {"model": ""}):
            with self.subTest(bad), self.assertRaises(ValueError):
                pv.Provider.model_validate({"id": "a", "kind": "openai", "model": "m"} | bad)


class Anthropic(unittest.TestCase):
    def test_request_and_turn(self):
        blocks = [{"type": "thinking", "thinking": "", "signature": "s"}, {"type": "text", "text": "Looking."},
                  {"type": "tool_use", "id": "t1", "name": "search_units", "input": {"q": "tank"}}]
        c, seen = client(claude(*blocks, stop="tool_use"), claude({"type": "text", "text": "Done."}))
        turn = pv.complete(ANTHROPIC, "sys", USER, TOOLS, client=c)
        self.assertEqual((turn.text, turn.stop), ("Looking.", "tools"))
        self.assertEqual(turn.tool_calls, [pv.ToolCall("t1", "search_units", {"q": "tank"})])

        request, sent = seen[0], body(seen[0])
        self.assertEqual(str(request.url), "https://api.anthropic.com/v1/messages")
        self.assertEqual(request.headers["x-api-key"], KEY)
        self.assertEqual(request.headers["anthropic-version"], pv.ANTHROPIC_VERSION)
        self.assertEqual((sent["system"], sent["messages"]), ("sys", USER))
        self.assertGreater(sent["max_tokens"], 0)
        self.assertEqual(sent["tools"][0].keys(), {"name", "description", "input_schema"})

        more = USER + [{"role": "assistant", "turn": turn},
                       {"role": "tool", "results": [pv.ToolResult("t1", "[]"), pv.ToolResult("t2", "no", True)]}]
        self.assertEqual(pv.complete(ANTHROPIC, "sys", more, TOOLS, client=c).stop, "end")
        self.assertEqual(body(seen[1])["messages"][1:], [
            {"role": "assistant", "content": blocks},  # unchanged, thinking included
            {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "t1", "content": "[]"},
                {"type": "tool_result", "tool_use_id": "t2", "content": "no", "is_error": True}]}])

    def test_stops(self):
        for reason, stop in (("max_tokens", "length"), ("model_context_window_exceeded", "length"),
                             ("refusal", "refusal"), ("something_new", "end")):
            with self.subTest(reason):
                c, _ = client(claude(stop=reason))
                self.assertEqual(pv.complete(ANTHROPIC, "s", USER, [], client=c).stop, stop)


class OpenAI(unittest.TestCase):
    def test_request_and_turn(self):
        call = {"id": "c1", "type": "function", "function": {"name": "search_units", "arguments": '{"q": "tank"}'}}
        c, seen = client(openai("tool_calls", content=None, reasoning_content="hm", tool_calls=[call]),
                         openai(content="Done."))
        turn = pv.complete(LOCAL, "sys", USER, TOOLS, client=c)
        self.assertEqual((turn.text, turn.stop), ("", "tools"))
        self.assertEqual(turn.tool_calls, [pv.ToolCall("c1", "search_units", {"q": "tank"})])

        sent = body(seen[0])
        self.assertEqual(str(seen[0].url), "http://localhost:11434/v1/chat/completions")
        self.assertNotIn("authorization", seen[0].headers)
        self.assertEqual(sent["messages"], [{"role": "system", "content": "sys"}] + USER)
        self.assertEqual(sent["tools"][0]["type"], "function")
        self.assertEqual(sent["tools"][0]["function"].keys(), {"name", "description", "parameters"})

        more = USER + [{"role": "assistant", "turn": turn},
                       {"role": "tool", "results": [pv.ToolResult("c1", "bad", True)]}]
        self.assertEqual(pv.complete(LOCAL, "sys", more, TOOLS, client=c).text, "Done.")
        self.assertEqual(body(seen[1])["messages"][2:], [
            {"role": "assistant", "content": None, "reasoning_content": "hm", "tool_calls": [call]},
            {"role": "tool", "tool_call_id": "c1", "content": "ERROR: bad"}])

    def test_key_is_a_bearer_token(self):
        c, seen = client(openai(content="x"))
        pv.complete(LOCAL.model_copy(update={"api_key": KEY}), "s", USER, [], client=c)
        self.assertEqual(seen[0].headers["authorization"], f"Bearer {KEY}")
        self.assertNotIn("tools", body(seen[0]))

    def test_loose_servers(self):
        def call(arguments):
            c, _ = client(openai(tool_calls=[{"function": {"name": "x", "arguments": arguments}}]))
            turn = pv.complete(LOCAL, "s", USER, [], client=c)
            self.assertEqual(turn.raw["tool_calls"][0]["id"], turn.tool_calls[0].id)
            return turn.tool_calls[0]

        self.assertEqual(call({"q": "a"}).arguments, {"q": "a"})
        self.assertEqual(call("").arguments, {})
        self.assertIn("not valid JSON", call('{"q": ').error)
        self.assertIn("object", call("[1]").error)

    def test_stops(self):
        for answer, stop in ((openai("length", content="a"), "length"), (openai("content_filter"), "refusal"),
                             (openai(refusal="No."), "refusal")):
            c, _ = client(answer)
            self.assertEqual(pv.complete(LOCAL, "s", USER, [], client=c).stop, stop)


class Failures(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(pv.time, "sleep")
        self.sleep = patcher.start()
        self.addCleanup(patcher.stop)

    def fail(self, *answers, provider=ANTHROPIC):
        c, seen = client(*answers)
        with self.assertRaises(pv.ProviderError) as caught:
            pv.complete(provider, "s", USER, [], client=c)
        return caught.exception, len(seen)

    def test_error_is_not_retried_and_hides_the_key(self):
        error, calls = self.fail(httpx.Response(401, json={"error": {"message": f"bad key {KEY}"}}))
        self.assertEqual((str(error), error.status, calls), ("claude answered 401: bad key [key]", 401, 1))

    def test_busy_is_retried(self):
        c, seen = client(httpx.Response(529), httpx.Response(429, headers={"retry-after": "900"}),
                         claude({"type": "text", "text": "ok"}))
        self.assertEqual(pv.complete(ANTHROPIC, "s", USER, [], client=c).text, "ok")
        self.assertEqual([c.args[0] for c in self.sleep.call_args_list], [1.0, pv.MAX_WAIT_S])
        error, calls = self.fail(*[httpx.Response(503)] * 3)
        self.assertEqual((error.status, calls), (503, 3))

    def test_unreachable(self):
        error, calls = self.fail(*[httpx.ConnectError("x")] * 3, provider=LOCAL)
        self.assertIn("cannot reach local", str(error))
        self.assertEqual(calls, 3)

    def test_not_the_api(self):
        self.assertIn("base_url", str(self.fail(httpx.Response(200, text="<html>"))[0]))
        self.assertIn("form", str(self.fail({"hello": 1})[0]))


if __name__ == "__main__":
    unittest.main()
