"""``python -m modkit.studio [--port N] [--no-browser]``: serve the studio on this computer and open the browser."""
from __future__ import annotations

import argparse
import sys
import threading
import webbrowser

from modkit.studio import comments, server, workspace

DEFAULT_PORT = 8765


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

    url = f"http://{server.HOST}:{args.port}/"

    class Server(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            if self.started and not args.no_browser:   # only once the port is ours
                threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()

    app = server.create_app()
    app.state.studio.warm()
    print(f"WARNO Studio: {url}\nOperations: {home}\nComments: {comments.path()}\nCtrl+C stops it.")
    try:
        Server(uvicorn.Config(app, host=server.HOST, port=args.port, log_level="warning")).run()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
