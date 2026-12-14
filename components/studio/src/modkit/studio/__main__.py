"""``python -m modkit.studio [--port N] [--no-browser]``: serve the studio on this computer and open the browser."""
from __future__ import annotations

import argparse
import sys
import threading
import webbrowser

from modkit.studio import access, comments, server, workspace

DEFAULT_PORT = server.DEFAULT_PORT


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m modkit.studio", description="WARNO Studio, an Operation editor")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"port on 127.0.0.1 (default {DEFAULT_PORT})")
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser")
    args = parser.parse_args(argv)
    try:
        home = workspace.root()
    except workspace.WorkspaceError as exc:
        print(exc, file=sys.stderr)
        return 1

    import uvicorn

    app = server.create_app(port=args.port)
    keys = app.state.keys
    # The page's key reaches the browser only in this address; the page keeps it and takes it out of the address bar.
    url = f"http://{server.HOST}:{args.port}/?key={keys.page}"

    class Server(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            if not self.started:
                return
            # Only once the port is ours: a second studio that could not start must not take the first one's key file.
            try:
                written = access.write_agent_key(keys)
                print(f"Agent key (for the MCP server; it changes at each start): {written}")
            except OSError as exc:
                print(f"The agent's key was not written, so no MCP server can reach this studio: {exc}", file=sys.stderr)
            if not args.no_browser:
                threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()

    app.state.studio.warm()
    print(f"WARNO Studio: {url}\n(the key in this address changes at each start; it lets a page do what the modder "
          f"does, so do not share it)\nOperations: {home}\nComments: {comments.path()}\nCtrl+C stops it.")
    try:
        Server(uvicorn.Config(app, host=server.HOST, port=args.port, log_level="warning")).run()
    except KeyboardInterrupt:
        pass
    finally:
        try:
            access.remove_agent_key(keys)
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
