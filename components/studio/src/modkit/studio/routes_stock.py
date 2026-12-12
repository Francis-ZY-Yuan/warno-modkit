"""The routes that show the symbols units are drawn with
(``modkit.studio.server`` includes them)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from modkit.studio import symbols


def routes(stock: Any) -> APIRouter:
    """The router, over `stock` (``modkit.studio.stock`` or a stand-in for it)."""
    router = APIRouter(prefix="/api")

    @router.get("/symbols")
    def symbol_table() -> dict:
        return symbols.table()

    return router
