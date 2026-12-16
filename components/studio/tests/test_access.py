"""Tests for modkit.studio.access: who may call the studio's HTTP API (Contract 3, "Access").

The threats: a web page in the modder's browser (another site, DNS rebinding), another user of the computer, and an
agent, which may propose but never apply, agree to run code, build or install."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx
from fastapi.testclient import TestClient
from mcp.server.mcpserver.exceptions import ToolError

from modkit.studio import access, code_box, code_package, mcp_server
from modkit.studio.server import DEFAULT_PORT
from page_client import page
from test_code_package import CodeCase

GOOD = "CONTENTS = {}\n"
OWN = f"127.0.0.1:{DEFAULT_PORT}"


def stopped(code, job, out, *_):
    """A build that runs nothing: what matters here is whether it is reached."""
    return code_box.Outcome(True, [], {"ok": False, "log": ["FAILED: the test stops here"],
                                                         "rows": [{"id": None, "ok": False, "message": "the test stops here"}]})


class AccessCase(CodeCase):
    def setUp(self):
        super().setUp()
        self.app = self.http.app
        self.keys = self.app.state.keys
        # No key at all, as a page of another site or another user's program has: at the studio's own address.
        self.bare = TestClient(self.app, base_url=f"http://{OWN}")
        self.agent = page(self.app, access.AGENT)

    def status(self, client, method, path, **kw):
        return client.request(method, path, **kw).status_code


class NoKeyTest(AccessCase):
    def test_no_key_reads_and_changes_nothing(self):
        for method, path, body in (("GET", "/api/ops", None), ("GET", f"{self.url}/pipeline", None),
                                   ("GET", f"{self.url}/code/file?path=code/mission/__init__.py", None),
                                   ("GET", "/api/comments", None),
                                   ("POST", "/api/ops", {"name": "X Y", "map": "Geisa"}),
                                   ("POST", f"{self.url}/pipeline/build", {"run_code": "0" * 64}),
                                   ("POST", f"{self.url}/pipeline/install", None)):
            self.assertEqual(self.status(self.bare, method, path, json=body), 401, (method, path))

    def test_a_wrong_key_is_no_key(self):
        for wrong in ("", "x", self.keys.page[:-1], self.keys.page + "x", self.keys.page.upper()):
            self.assertEqual(self.status(self.bare, "GET", "/api/ops", headers={access.HEADER: wrong}), 401, wrong)
        self.assertEqual(self.status(self.bare, "GET", "/api/ops", headers={access.HEADER: self.keys.page}), 200)

    def test_each_start_has_new_keys(self):
        other = access.Keys(DEFAULT_PORT)
        self.assertNotIn(other.page, (self.keys.page, self.keys.agent))
        self.assertNotEqual(self.keys.page, self.keys.agent)
        self.assertGreaterEqual(len(self.keys.page), 40)
        self.assertEqual(self.status(self.bare, "GET", "/api/ops", headers={access.HEADER: other.page}), 401)

    def test_the_page_and_its_pictures_need_no_key(self):
        self.assertEqual(self.status(self.bare, "GET", "/"), 200)
        self.assertNotEqual(self.status(self.bare, "GET", "/api/maps/Geisa/picture"), 401)
        self.assertNotEqual(self.status(self.bare, "GET", "/api/units/Any/image"), 401)
        # ...and nothing else that looks like them
        self.assertEqual(self.status(self.bare, "GET", "/api/maps/Geisa/picture/x"), 401)
        self.assertEqual(self.status(self.bare, "POST", "/api/maps/Geisa/picture"), 401)


class SitesTest(AccessCase):
    def test_only_its_own_address_and_port(self):
        for host in ("elsewhere.example", "127.0.0.1.elsewhere.example", "127.0.0.1", "localhost",
                     f"127.0.0.1:{DEFAULT_PORT + 1}", f"elsewhere.example:{DEFAULT_PORT}", f"[::1]:{DEFAULT_PORT}"):
            self.assertEqual(self.status(self.http, "GET", "/api/ops", headers={"Host": host}), 400, host)
            self.assertEqual(self.status(self.http, "GET", "/", headers={"Host": host}), 400, host)
        for host in (OWN, f"localhost:{DEFAULT_PORT}"):
            self.assertEqual(self.status(self.http, "GET", "/api/ops", headers={"Host": host}), 200, host)

    def test_another_sites_page_is_refused_even_with_the_key(self):
        own = f"http://{OWN}"
        for header, value in (("Origin", "http://elsewhere.example"), ("Origin", "null"),
                              ("Origin", "http://127.0.0.1"), ("Origin", f"http://localhost:{DEFAULT_PORT}"),
                              ("Origin", f"https://{OWN}"), ("Referer", "http://elsewhere.example/page"),
                              ("Referer", f"http://127.0.0.1:{DEFAULT_PORT + 1}/"), ("Sec-Fetch-Site", "cross-site"),
                              ("Sec-Fetch-Site", "same-site")):
            for method in ("GET", "POST"):
                answer = self.http.request(method, "/api/ops", headers={header: value},
                                           json={"name": "X Y", "map": "Geisa"} if method == "POST" else None)
                self.assertEqual(answer.status_code, 403, (header, value, method))
        self.assertEqual(self.status(self.http, "GET", "/api/ops", headers={"Origin": own, "Referer": own + "/#op",
                                                                          "Sec-Fetch-Site": "same-origin"}), 200)

    def test_without_origin_the_key_decides(self):
        body = {"name": "No Origin", "map": "Geisa"}
        self.assertEqual(self.status(self.bare, "POST", "/api/ops", json=body), 401)
        self.assertEqual(self.status(self.http, "POST", "/api/ops", json=body), 200)

    def test_a_simple_request_of_another_site_reaches_nothing(self):
        # A form or text/plain POST needs no leave of the browser, and has no way to add the key's header.
        answer = self.bare.post("/api/ops", content='{"name": "Z Z", "map": "Geisa"}',
                                headers={"Content-Type": "text/plain"})
        self.assertEqual(answer.status_code, 401)


class AgentTest(AccessCase):
    """The review's probe (propose, apply, build with the digest read from the API), as the agent and with no key."""

    def propose(self, client):
        return client.post(f"{self.url}/ai/proposals", json={
            "files": [{"path": "code/mission/__init__.py", "text": GOOD}], "summary": "s", "author": "ai:mcp"})

    def test_no_key_cannot_even_propose(self):
        self.assertEqual(self.propose(self.bare).status_code, 401)

    def test_the_agent_proposes_and_nothing_more(self):
        ran = []

        def build(code, job, out, *_):
            ran.append(sorted(code))
            return stopped(code, job, out)

        made = self.propose(self.agent)
        self.assertEqual(made.status_code, 200, made.text)
        pid = made.json()["id"]
        self.assertEqual(self.status(self.agent, "POST", f"{self.url}/ai/proposals/{pid}/apply"), 403)
        self.assertEqual(self.status(self.agent, "DELETE", f"{self.url}/ai/proposals/{pid}"), 403)
        self.put(__init__=GOOD)                                 # as if the modder had applied it
        digest = self.state()["code"]["digest"]                 # the page's view
        told = self.good(self.agent.get(f"{self.url}/pipeline"))
        self.assertNotIn("digest", told["code"])
        with mock.patch.object(code_box, "build", build), mock.patch.object(code_package, "_plain", build):
            for body in (None, {"run_code": digest}):
                self.assertEqual(self.status(self.agent, "POST", f"{self.url}/pipeline/build", json=body), 403)
            self.assertEqual(ran, [])
            self.assertEqual(self.status(self.agent, "POST", f"{self.url}/pipeline/install"), 403)
            for path in ("patch", "restore", "rename", "pipeline/debrief", "pipeline/diagnose", "authoring-page/ticket"):
                self.assertEqual(self.status(self.agent, "POST", f"{self.url}/{path}", json={}), 403, path)
            self.assertEqual(self.status(self.agent, "DELETE", self.url), 403)
            # The page, which the modder uses, still builds what it was shown.
            built = self.good(self.build(run_code=digest))
        self.assertEqual(ran, [["mission/__init__.py"]])
        trial = self.good(self.agent.get(f"{self.url}/pipeline/trials/{built['trial']['n']}"))
        self.assertNotIn("code", trial)
        self.assertNotIn("code", self.good(self.agent.get(f"{self.url}/pipeline"))["trial"] or {})
        self.assertEqual(self.good(self.http.get(f"{self.url}/pipeline/trials/1"))["code"], digest)

    def test_the_agent_reads_and_replies(self):
        self.assertEqual(self.status(self.agent, "GET", "/api/ops"), 200)
        self.assertEqual(self.status(self.agent, "GET", f"{self.url}/code"), 200)
        self.assertEqual(self.status(self.agent, "POST", "/api/proposed-ops", json={}), 422)   # reached the route


class TicketTest(AccessCase):
    def test_a_ticket_opens_its_page_once(self):
        path = f"{self.url}/authoring-page"
        self.assertEqual(self.status(self.bare, "GET", path), 401)
        ticket = self.keys.ticket(path)
        self.assertEqual(self.status(self.bare, "GET", f"{self.url}/workflow?ticket={ticket}"), 401)   # not its page
        self.assertNotEqual(self.status(self.bare, "GET", f"{path}?ticket={ticket}"), 401)
        self.assertEqual(self.status(self.bare, "GET", f"{path}?ticket={ticket}"), 401)               # used
        old = self.keys.ticket(path)
        with mock.patch.object(access.time, "monotonic", return_value=access.time.monotonic() + access.TICKET_S + 1):
            self.assertEqual(self.status(self.bare, "GET", f"{path}?ticket={old}"), 401)              # too late


class KeyFileTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        env = {"LOCALAPPDATA": tmp.name} if os.name == "nt" else {"XDG_RUNTIME_DIR": tmp.name}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = Path(tmp.name)

    def test_the_agents_key_is_written_read_and_taken_away(self):
        keys = access.Keys(DEFAULT_PORT + 7)
        path = access.write_agent_key(keys)
        self.assertTrue(path.is_relative_to(self.root))
        self.assertEqual(access.read_agent_key(keys.port), keys.agent)
        self.assertNotIn(keys.page, path.read_text(encoding="ascii"))
        later = access.Keys(keys.port)
        access.write_agent_key(later)
        access.remove_agent_key(keys)               # not this start's any more: left alone
        self.assertEqual(access.read_agent_key(keys.port), later.agent)
        access.remove_agent_key(later)
        self.assertIsNone(access.read_agent_key(keys.port))

    def test_the_mcp_server_sends_the_key_of_the_file_at_each_request(self):
        keys, seen = access.Keys(DEFAULT_PORT + 8), []

        def answer(request):
            seen.append(request.headers.get(access.HEADER))
            return httpx.Response(200 if keys.scope(seen[-1]) else 401, json=[] if keys.scope(seen[-1]) else
                                  {"error": "no valid key"})

        http = httpx.Client(transport=httpx.MockTransport(answer), base_url=f"http://127.0.0.1:{keys.port}",
                            auth=mcp_server.AgentKey(keys.port))
        api = mcp_server.StudioApi(http)
        with self.assertRaisesRegex(ToolError, "restart the studio"):
            api.call("GET", "/ops")                 # no file yet
        access.write_agent_key(keys)
        self.assertEqual(api.call("GET", "/ops"), [])
        restarted = access.Keys(keys.port)
        access.write_agent_key(restarted)
        keys = restarted
        self.assertEqual(api.call("GET", "/ops"), [])
        self.assertEqual(seen[1:], [seen[1], keys.agent])


if __name__ == "__main__":
    unittest.main()
