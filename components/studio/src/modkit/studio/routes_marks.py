"""GET /ops/{id}/stock-zones: the map's own command zones that an Operation's plan names, for the map under its marks. A
document holds their names only; where they lie is read from the modder's extraction."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from modkit.ops import storyboard
from modkit.ops.operation import page as design_page


def router(studio: Any) -> APIRouter:
    """The route over ``studio`` (``modkit.studio.server.Studio``)."""
    routes = APIRouter(prefix="/api/ops")

    @routes.get("/{op_id}/stock-zones")
    def stock_zones(op_id: str) -> list[dict]:
        doc, _ = studio.load(op_id)
        if not (doc.page.stock_zones or doc.page.map.get("command_zones")):
            return []
        try:
            spec = storyboard.Spec.read(design_page.to_storyboard(doc))
            zones = storyboard.command_zones(spec, storyboard.StockSource().layout(spec.map.layout))
        except FileNotFoundError as exc:
            raise HTTPException(503, f"the map does not read from the extraction: {exc}") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return [{"name": name, "points": zone.points, "ring": [list(p) for p in zone.polygon[:-1]]}
                for name, zone, stock in zones if stock]

    return routes
