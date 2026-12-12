"""The routes that show the game's units, the symbols they are drawn with and the cuts a map allows
(``modkit.studio.server`` includes them)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from modkit.studio import symbols

DAY = "max-age=86400"


def routes(stock: Any) -> APIRouter:
    """The router, over `stock` (``modkit.studio.stock`` or a stand-in for it)."""
    router = APIRouter(prefix="/api")

    @router.get("/units/{unit_id}")
    def unit(unit_id: str, lang: str = "US") -> dict:
        try:
            return stock.unit(unit_id, lang)
        except KeyError:
            raise HTTPException(404, f"no unit {unit_id}") from None

    @router.get("/units/{unit_id}/image")
    def image(unit_id: str) -> Response:
        try:
            return Response(stock.unit_picture(unit_id), media_type="image/png", headers={"Cache-Control": DAY})
        except (KeyError, FileNotFoundError):
            raise HTTPException(404, f"no picture of {unit_id}") from None

    @router.get("/symbols")
    def symbol_table() -> dict:
        return symbols.table()

    @router.get("/maps/{map_id}/cuts")
    def cuts(map_id: str) -> dict:
        try:
            return {"boxes": stock.cuts(map_id)}
        except (KeyError, FileNotFoundError):
            raise HTTPException(404, f"no cuts of {map_id}") from None

    return router
