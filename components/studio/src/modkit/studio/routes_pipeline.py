"""The routes of the build, play and debug loop (``pipeline``), under ``/api/ops/{id}/pipeline``: Contract 4."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from modkit.studio import access
from modkit.studio.pipeline import Debrief, Pipeline, PipelineError


class Build(BaseModel):
    run_code: str | None = None   # the modder agrees to run the Operation's code: the state's code.digest they were shown


class Diagnose(BaseModel):
    provider: str | None = None   # none: the findings and the matching records only


def _answer[T](call: Callable[..., T], *args: Any) -> T:
    try:
        return call(*args)
    except PipelineError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


def router(loop: Pipeline) -> APIRouter:
    """The routes over ``loop``, the trials. Each step answers with the whole state."""
    routes = APIRouter(prefix="/api/ops/{op_id}/pipeline")

    def told(request: Request, data: dict) -> dict:
        return access.without_digest(data) if access.scope(request) == access.AGENT else data

    @routes.get("")
    def state(op_id: str, request: Request):
        return told(request, _answer(loop.state, op_id))

    @routes.get("/trials/{n}")
    def trial(op_id: str, n: int, request: Request):
        return told(request, _answer(loop.trial, op_id, n))

    @routes.post("/build")
    def build(op_id: str, body: Build | None = None):
        return _answer(loop.build, op_id, body and body.run_code)

    @routes.post("/install")
    def install(op_id: str):
        return _answer(loop.install, op_id)

    @routes.get("/play-sheet")
    def play_sheet(op_id: str, n: int | None = None):
        return _answer(loop.sheet, op_id, n)

    @routes.get("/debrief")
    def report(op_id: str, n: int | None = None):
        return _answer(loop.report, op_id, n)

    @routes.get("/diagnostics")
    def diagnostics(op_id: str, n: int | None = None):
        return _answer(loop.diagnostics, op_id, n)

    @routes.post("/debrief")
    def debrief(op_id: str, body: Debrief):
        return _answer(loop.debrief, op_id, body)

    @routes.post("/diagnose")
    def diagnose(op_id: str, body: Diagnose):
        return _answer(loop.diagnose, op_id, body.provider)

    return routes
