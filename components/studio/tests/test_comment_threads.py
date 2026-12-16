"""The replies to a comment, and the command an MCP host is given."""
from pathlib import Path

import test_server


class ThreadsTest(test_server.ServerCase):
    def setUp(self):
        super().setUp()
        note = {"text": "Too dark.", "tab": "map", "op": "op", "viewport": [960, 950], "anchor": {"map": [1, 2]}}
        self.made = self.http.post("/api/comments", json=note).json()
        self.url = f"/api/comments/{self.made['id']}/replies"

    def test_replies_are_kept_in_order_with_the_comment(self):
        self.assertEqual(self.made["replies"], [])
        self.http.post(self.url, json={"author": "ai:mcp", "text": " Lighter now? "})
        done = self.http.post(self.url, json={"author": "you", "text": "Yes"}).json()
        self.assertEqual([(r["author"], r["text"]) for r in done["replies"]], [("ai:mcp", "Lighter now?"), ("you", "Yes")])
        self.assertEqual(self.http.get("/api/comments").json()["comments"], [done])
        changed = self.http.patch(f"/api/comments/{done['id']}", json={"status": "resolved"}).json()
        self.assertEqual(changed["replies"], done["replies"])

    def test_refused(self):
        for bad in ({"author": "hand", "text": "x"}, {"author": "ai:", "text": "x"}, {"author": "you", "text": " "},
                    {"text": "x"}):
            self.refused(self.http.post(self.url, json=bad), 422)
        self.refused(self.http.post("/api/comments/none/replies", json={"author": "you", "text": "x"}), 404)

    def test_the_agent_command_runs_this_python(self):
        done = self.http.get("/api/agent/command").json()
        self.assertTrue(Path(done["command"]).is_file())
        self.assertEqual(done["args"], ["-m", "modkit.studio.mcp_server"])
