"""The routes of the design layer: an Operation's authoring page, its storyboard, a storyboard opened as an Operation, and
the workflow (Contract 5; ``modkit.studio.server`` includes them)."""
from __future__ import annotations

import types
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import HTMLResponse

from modkit.ops.operation import page as design_page
from modkit.studio import workflow, workspace
from modkit.studio.pipeline import Pipeline

# The page's text is the modder's and an agent's: it may load and run nothing but what is in it.
POLICY = "default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'"


def router(studio: Any, loop: Pipeline) -> APIRouter:
    """The routes over ``studio`` (``modkit.studio.server.Studio``) and ``loop``, the trials."""
    routes = APIRouter(prefix="/api/ops")

    def page(op_id: str) -> str:
        doc, _ = studio.load(op_id)
        try:
            return design_page.authoring_page(doc, loop.forces(op_id), loop.called)
        except FileNotFoundError as exc:
            raise HTTPException(503, f"the map does not read from the extraction: {exc}") from exc
        except ValueError as exc:
            raise HTTPException(422, f"no authoring page can be made: {exc}") from exc

    @routes.get("/{op_id}/authoring-page")
    def authoring_page(op_id: str) -> HTMLResponse:
        return HTMLResponse(page(op_id), headers={"Content-Security-Policy": POLICY})

    @routes.post("/{op_id}/authoring-page/ticket")
    def authoring_ticket(op_id: str, request: Request) -> dict:
        """A ticket that opens the authoring page once in a tab of its own, which carries no key (``access``). The page
        is made first, so that a page that cannot be made is told here."""
        page(op_id)
        return {"ticket": request.app.state.keys.ticket(f"/api/ops/{op_id}/authoring-page")}

    @routes.get("/{op_id}/storyboard")
    def storyboard(op_id: str) -> dict:
        try:
            return design_page.to_storyboard(studio.load(op_id)[0], loop.forces(op_id), loop.called)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @routes.post("/import-storyboard")
    def import_storyboard(spec: Annotated[dict[str, Any], Body()]) -> dict:
        try:
            doc = design_page.from_storyboard(spec)
        except ValueError as exc:
            raise HTTPException(422, f"not a storyboard the studio can open: {exc}") from exc
        made = types.SimpleNamespace(new=lambda _name, _map: doc, save=studio.opdoc.save)
        return studio.view(workspace.create(doc.identity.name, doc.map.stock, made))

    @routes.get("/{op_id}/workflow")
    def steps(op_id: str) -> dict:
        with studio.locks[op_id]:
            doc, head = studio.load(op_id)
            state = loop.state(op_id)
        found = [*studio.compiler.check_document(doc), *studio.compiler.check_design(doc)]
        checks = [{"id": c.id, "ok": c.ok, "message": c.message, "where": c.where} for c in found]
        if state["code"] and state["code"]["problem"]:
            checks = [c for c in checks if c["id"] != "implementation"] + [
                {"id": "implementation", "ok": False, "message": state["code"]["problem"],
                 "where": "/implementation/package"}]
        return {"head": head, "steps": workflow.steps(doc, checks, state, workspace.op_dir(op_id))}

    return routes
