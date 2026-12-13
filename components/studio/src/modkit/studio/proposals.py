"""Proposals from outside the page: the routes an agent in another program reaches the waiting proposals through
(``mcp_server`` does). They wait in the same place as the built-in AI's, and only the modder applies one, on the page.

The sender may say which version of the document it worked from (``head``). When that is no longer the current one the
request is refused, because a patch's list positions may name other things by now.

A proposal may also change the Operation's code (``code_package``): ``files``, each with its whole new text. They are
written when the modder applies it, and run only when the modder builds.
"""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

from modkit.studio import code_package, history, text_check, workspace
from modkit.studio.opdoc import DICTIONARIES


class Trial(BaseModel):
    patch: list[dict[str, Any]]
    head: str | None = None


class NewProposal(Trial):
    patch: list[dict[str, Any]] = []
    files: list[code_package.FileChange] = Field(default=[], max_length=code_package.FILES_MAX)
    summary: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    author: str

    @model_validator(mode="after")
    def _changes_something(self) -> NewProposal:
        if not self.patch and not self.files:
            raise ValueError("a proposal needs a patch or files")
        return self


def router(studio: Any) -> APIRouter:
    """The routes, over the server's ``Studio``."""
    routes = APIRouter(prefix="/api/ops/{op_id}/ai")

    def patched(op_id: str, body: Trial) -> tuple[Any, str | None]:
        doc, head = studio.load(op_id)
        # A failed build and every other step of a trial commit without touching the document, so the patch still fits.
        if body.head is not None and body.head != head \
                and not history.same(workspace.op_dir(op_id), body.head, head, workspace.DOC_NAME):
            raise HTTPException(409, "the Operation has changed since you read it; read it again and redo the patch")
        return studio.patched(doc, body.patch), head

    @routes.post("/checks")
    def checks_with(op_id: str, body: Trial):
        doc, head = patched(op_id, body)
        return {"head": head, "results": studio.checks(doc)}

    @routes.get("/proposals")
    def waiting(op_id: str):
        workspace.op_dir(op_id)
        # dict(): another request may add one meanwhile. The built-in chat keeps its checks in the conversation.
        return [{"id": pid, "checks": None, **p} for pid, p in dict(studio.proposals.get(op_id, {})).items()]

    @routes.post("/proposals")
    def propose(op_id: str, body: NewProposal):
        if body.author == history.HAND or not history.valid_author(body.author):
            raise HTTPException(422, "a proposal's author must be 'ai:<name>'")
        doc, head = patched(op_id, body)
        files = code_package.prepare(workspace.op_dir(op_id), body.files)
        proposal = {"patch": body.patch, "summary": body.summary.strip(), "head": head, "author": body.author,
                    "checks": studio.checks(doc)}
        if files:
            proposal |= {"files": files, "summary": code_package.summary(proposal["summary"], files),
                         "checks": [*proposal["checks"], *code_package.syntax(files),
                                    *code_package.names(workspace.op_dir(op_id), files),
                                    *text_check.in_files(files, DICTIONARIES)]}
        pid = uuid.uuid4().hex
        with studio.locks[op_id]:
            if studio.load(op_id)[1] != head:   # edited, or deleted, while the checks ran
                raise HTTPException(409, "the Operation changed while the proposal was checked; read it again and redo "
                                         "the patch")
            studio.proposals[op_id][pid] = proposal
        return {"id": pid, **proposal}

    return routes
