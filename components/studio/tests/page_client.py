"""A test client that calls the studio as its page does: at its own address and port, with the page's key
(``modkit.studio.access``)."""
from __future__ import annotations

from fastapi.testclient import TestClient

from modkit.studio import access


def page(app, scope: str = access.PAGE, **kw) -> TestClient:
    """A client of ``app`` (``modkit.studio.server.create_app``) holding the key of ``scope``: the page's, or the
    agent's."""
    keys = app.state.keys
    key = keys.page if scope == access.PAGE else keys.agent
    return TestClient(app, base_url=f"http://127.0.0.1:{keys.port}", headers={access.HEADER: key}, **kw)
