"""The routes that show the game's units, the symbols they are drawn with and the cuts a map allows
(``modkit.studio.server`` includes them)."""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from modkit.ops.operation import symbols

DAY = "max-age=86400"


def _wanted(side: str | None = None, nation: str | None = None, division: str | None = None,
            category: str | None = None) -> dict[str, str | None]:
    return {"side": side, "nation": nation, "division": division, "category": category}


Wanted = Annotated[dict, Depends(_wanted)]   # the filters of the unit list


def routes(stock: Any) -> APIRouter:
    """The router, over `stock` (``modkit.studio.stock`` or a stand-in for it)."""
    router = APIRouter(prefix="/api")

    @router.get("/units")
    def units(wanted: Wanted, q: str = "", limit: Annotated[int, Query(ge=1, le=5000)] = 50, lang: str = "US") -> list[dict]:
        try:
            return stock.units(q, limit, lang, **wanted)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    @router.get("/units/facets")   # before the route of one unit, which would take it for an id
    def facets(wanted: Wanted, q: str = "", lang: str = "US") -> dict:
        try:
            return stock.unit_facets(q, lang, **wanted)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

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
    def cuts(map_id: str, layout: str | None = None) -> dict:
        """The boxes the map's ``layout`` (null or empty: its first) may be cut to."""
        try:
            return {"boxes": stock.cuts(map_id, layout or None)}
        except (KeyError, FileNotFoundError):
            raise HTTPException(404, f"no cuts of {map_id}" + (f" {layout}" if layout else "")) from None

    return router
