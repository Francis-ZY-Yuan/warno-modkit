"""The routes that read the code of an Operation written as code (``code_package``; Contract 5). None of them runs it, and
none writes it: a change is a proposal with ``files`` (``proposals``)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from modkit.studio import code_package, workspace


def router(studio: Any) -> APIRouter:
    """The routes over ``studio`` (``modkit.studio.server.Studio``)."""
    routes = APIRouter(prefix="/api/ops/{op_id}/code")

    @routes.get("")
    def listing(op_id: str) -> dict:
        with studio.locks[op_id]:
            made, folder = studio.load(op_id)[0].implementation, workspace.op_dir(op_id)
            return {"kind": made.kind, "package": made.package, "content": made.content,
                    "problem": code_package.problem(folder, made.package) if made.kind == "code" else None,
                    "files": [{"path": rel, "size": path.stat().st_size}
                              for rel, path in code_package.files(folder).items()]}

    @routes.get("/texts")
    def texts(op_id: str) -> dict:
        with studio.locks[op_id]:
            made, folder = studio.load(op_id)[0].implementation, workspace.op_dir(op_id)
            return code_package.texts(folder) if made.kind == "code" else {}

    @routes.get("/file")
    def file(op_id: str, path: str) -> dict:
        with studio.locks[op_id]:
            return code_package.read(workspace.op_dir(op_id), path)

    return routes
