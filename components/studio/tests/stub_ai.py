"""An AI that costs nothing: a local server speaking the OpenAI chat-completions format from a script.

    .venv/Scripts/python components/studio/tests/stub_ai.py [port]

Whatever the modder asks, it calls ``run_checks`` on ``PATCH`` and then ``propose_change`` with it, through the same
wire format a real model uses. In the studio's AI settings: type OpenAI-compatible, address http://127.0.0.1:8792/v1,
any model name, no key.
"""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SUMMARY = "An enemy tank platoon attacks from the north-east after four minutes."
PATCH = [
    {"op": "add", "path": "/points/-", "value": {"id": "NORTH_EAST", "at": [560, 300], "label": "North-east"}},
    {"op": "add", "path": "/flow/beats/-", "value": {
        "id": "wave1", "kind": "wave", "at_s": 240, "label": "Wave 1",
        "params": {"units": [{"unit": "T72B1_SOV", "count": 2}], "spawn": "NORTH_EAST", "route": ["HOLD"]}}},
]


def answer(messages: list[dict]) -> dict:
    """The next assistant message: which step of the script this is follows from the tool results so far."""
    asked = max(i for i, m in enumerate(messages) if m["role"] == "user")
    results = sum(m["role"] == "tool" for m in messages[asked:])
    name, args = [("run_checks", {"patch": PATCH}),
                  ("propose_change", {"patch": PATCH, "summary": SUMMARY})][min(results, 1)]
    return {"role": "assistant", "content": "I checked it first." if results else None, "tool_calls": [
        {"id": f"call_{results}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


class StubAi:
    """The server on a thread; ``seen`` holds every request body, in order."""

    def __init__(self, port: int = 0):
        seen: list[dict] = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                seen.append(body)
                found = self.path == "/v1/chat/completions"
                data = json.dumps({"choices": [{"message": answer(body["messages"]), "finish_reason": "tool_calls"}]}
                                  if found else {"error": "no such route"}).encode()
                self.send_response(200 if found else 404)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_args):
                pass

        self.seen = seen
        self.http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.url = f"http://127.0.0.1:{self.http.server_port}/v1"
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.http.shutdown()
        self.http.server_close()


if __name__ == "__main__":
    stub = StubAi(int(sys.argv[1]) if len(sys.argv) > 1 else 8792)
    print(stub.url, flush=True)
    stub.thread.join()
