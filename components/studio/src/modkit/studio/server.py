"""The studio's HTTP API (JSON under ``/api``) and its static pages, for one modder on their own computer.

``create_app`` takes the modules it calls (``opdoc``, ``compile``, ``stock``) as arguments, so that a test can
pass small fakes; what is not given is imported at its first use. Every failure answers ``{"error": "..."}``.

Every change of a document goes through one path (``Studio.change``): apply the patch, save, commit. Its answer does not
wait for the checks, which take seconds: the page asks for them after. The first checks of a process also survey the
stock files, which takes far longer, so ``Studio.warm`` does that in the background from the start. An AI, connected over
MCP (``mcp_server``), changes nothing: its patch waits in memory as a proposal until the modder applies it, and a
proposal made for an earlier version of the document is refused (409), because its list positions may name other things
by then.

The server listens on 127.0.0.1 only, answers only to its own address, refuses a request another web site's page sends,
and takes a request to ``/api`` only with a key made at its start (``access``).
"""
from __future__ import annotations

import importlib
import mimetypes
import sys
import threading
from collections import defaultdict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from modkit.core import paths
from modkit.ops.operation.doc import pointer
from modkit.ops.operation import folder as operation_folder
from modkit.studio import (
    DEFAULT_PORT, access, agent_status, code_package, comments, history, new_ops, places, proposals, workspace,
)
from modkit.studio import routes_code, routes_comments, routes_design, routes_marks, routes_pipeline
from modkit.studio.pipeline import Pipeline
from modkit.studio.routes_stock import routes as stock_routes

WEB_DIR = Path(__file__).parent / "web"

# Windows reads these from the registry, where other programs change them; a browser refuses a module sent as text.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/javascript", ".mjs")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")


class NewOp(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    map: str


class Rename(BaseModel):
    name: str = Field(min_length=1, max_length=200, pattern=r"\S")


class Patch(BaseModel):
    patch: list[dict[str, Any]]
    message: str = ""
    author: str = history.HAND


class Restore(BaseModel):
    sha: str


class Lazy:
    """A module imported at its first use, or the stand-in given for it."""

    def __init__(self, name: str, given: Any = None):
        self._name, self._given = name, given

    def __getattr__(self, attr: str) -> Any:
        if self._given is not None:
            return getattr(self._given, attr)
        return getattr(importlib.import_module(self._name), attr)


def check_json(check: Any) -> dict:
    return {"id": check.id, "ok": check.ok, "message": check.message, "where": check.where}


class Studio:
    """The state behind the routes: the modules, one lock per Operation, and the waiting proposals."""

    def __init__(self, opdoc: Any, compiler: Any, stock: Any):
        self.opdoc, self.compiler, self.stock = opdoc, compiler, stock
        self.locks: defaultdict[str, threading.RLock] = defaultdict(threading.RLock)
        self.proposals: defaultdict[str, dict[str, dict]] = defaultdict(dict)
        self.ready = threading.Event()   # clear while ``warm`` runs: checks and builds wait for it
        self.ready.set()

    def warm(self) -> None:
        """Read in the background what the first checks need. Whatever fails here, the checks themselves report."""
        def run():
            try:
                self.stock.warm()
            except Exception as exc:
                print(f"The checks could not be warmed up: {type(exc).__name__}: {exc}", file=sys.stderr)
            finally:
                self.ready.set()
        self.ready.clear()
        threading.Thread(target=run, name="warm-checks", daemon=True).start()

    def load(self, op_id: str) -> tuple[Any, str | None]:
        path = workspace.doc_path(op_id)
        with self.locks[op_id]:
            try:
                return self.opdoc.load(path), history.head(path.parent)
            except (ValueError, OSError) as exc:
                raise HTTPException(422, f"the document of {op_id} does not read: {exc}") from exc

    def view(self, op_id: str) -> dict:
        doc, head = self.load(op_id)
        return {"id": op_id, "doc": self.opdoc.to_json(doc), "head": head}

    def check(self, doc: Any) -> list:
        self.ready.wait()   # running beside the warm-up would do its work twice
        return self.compiler.check(doc, unit_ids=self.stock.unit_ids, nearest_cut=self.stock.nearest_cut)

    def checks(self, doc: Any) -> list[dict]:
        """The document's checks. A check that crashes is a failed check: the change it follows is already saved."""
        try:
            return [check_json(c) for c in self.check(doc)]
        except Exception as exc:
            return [{"id": "check", "ok": False, "message": f"the checks stopped: {type(exc).__name__}: {exc}",
                     "where": None}]

    def patched(self, doc: Any, patch: list[dict]) -> Any:
        try:
            return self.opdoc.apply_patch(doc, patch)
        except (self.opdoc.PatchError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc

    def change(self, op_id: str, patch: list[dict], message: str, author: str, files: list[dict] | None = None) -> dict:
        """Apply ``patch`` to the document and ``files`` (``code_package.prepare``'s) to the Operation's code."""
        if not history.valid_author(author):
            raise HTTPException(422, "author must be 'hand' or 'ai:<provider id>'")
        with self.locks[op_id]:
            doc = self.patched(self.load(op_id)[0], patch)
            path = workspace.doc_path(op_id)
            if files:
                code_package.write(path.parent, files)
            self.opdoc.save(doc, path)
            head = history.commit(path.parent, message or "Edit", author)
        return {"doc": self.opdoc.to_json(doc), "head": head, "checks": None}

    def built_for(self, op_id: str, game_build: str | None) -> None:
        """Record in the document the game build a good build was for. Nothing else in it changes, so a proposal waiting
        on the version before stays good."""
        with self.locks[op_id]:
            doc, before = self.load(op_id)
            if game_build is None or self.opdoc.to_json(doc).get("game_build") == game_build:
                return
            step = {"op": "add", "path": pointer("game_build"), "value": game_build}
            head = self.change(op_id, [step], f"Built for game build {game_build}", history.HAND)["head"]
            for proposal in self.proposals[op_id].values():
                if proposal["head"] == before:
                    proposal["head"] = head

    def restore(self, op_id: str, sha: str) -> dict:
        folder = workspace.op_dir(op_id)
        with self.locks[op_id]:
            try:
                history.restore(folder, sha)
            except history.HistoryError as exc:
                raise HTTPException(422, str(exc)) from exc
            doc, head = self.load(op_id)
        return {"doc": self.opdoc.to_json(doc), "head": head, "checks": None}

    def rename(self, op_id: str, name: str) -> dict:
        """A new name for the Operation, and for each text that still reads as the old one (a new document's menu texts
        do). Its id, folder and scenario stay: saved games and the build output go by them."""
        name = " ".join(name.split())
        with self.locks[op_id]:
            doc = self.opdoc.to_json(self.load(op_id)[0])
            old = doc["identity"]["name"]
            steps = [{"op": "replace", "path": "/identity/name", "value": name}]
            for dictionary, tokens in doc.get("texts", {}).items():
                for token, languages in tokens.items():
                    steps += [{"op": "replace", "path": pointer("texts", dictionary, token, language), "value": name}
                              for language, text in languages.items() if text == old]
            return self.change(op_id, steps, f"Rename to {name}", history.HAND)

    def delete(self, op_id: str) -> dict:
        with self.locks[op_id]:
            folder = workspace.delete(op_id)
            self.proposals.pop(op_id, None)   # a later Operation may get the same id
            comments.set_aside(op_id, folder)
            places.forget(op_id)
        return {}

    # The proposals of an AI

    def proposal(self, op_id: str, pid: str) -> dict:
        workspace.op_dir(op_id)
        try:
            return self.proposals[op_id][pid]
        except KeyError:
            raise HTTPException(404, "no such proposal: it was applied or discarded, or the studio restarted") from None

    def apply(self, op_id: str, pid: str) -> dict:
        with self.locks[op_id]:
            proposal = self.proposal(op_id, pid)
            if proposal["head"] != self.load(op_id)[1]:
                raise HTTPException(409, "the Operation has changed since this proposal was made; ask the AI again")
            done = self.change(op_id, proposal["patch"], proposal["summary"] or "AI change", proposal["author"],
                               proposal.get("files"))
            del self.proposals[op_id][pid]
        return done

    def discard(self, op_id: str, pid: str) -> dict:
        with self.locks[op_id]:
            self.proposal(op_id, pid)
            del self.proposals[op_id][pid]
        return {}


def create_app(*, opdoc: Any = None, compile: Any = None, stock: Any = None,
               web_dir: Path | None = None, port: int = DEFAULT_PORT) -> FastAPI:
    """The application, for the port it is served on; its keys are ``app.state.keys`` (``access.Keys``). Each other
    argument stands in for the module of its name (``modkit.ops.operation.doc`` and ``.compile``,
    ``modkit.studio.stock``)."""
    studio = Studio(Lazy("modkit.ops.operation.doc", opdoc), Lazy("modkit.ops.operation.compile", compile),
                    Lazy("modkit.studio.stock", stock))
    app = FastAPI(title="WARNO Studio", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.studio = studio
    agent_status.install(app)

    @app.middleware("http")
    async def fresh(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("Cache-Control", "no-cache")   # an updated page is seen at the next load
        return response

    access.install(app, access.Keys(port))   # added last, so it runs first

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_request, exc):
        return JSONResponse({"error": str(exc.detail)}, exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def bad_request(_request, exc):
        return JSONResponse({"error": "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}"
                                                for e in exc.errors())}, 422)

    @app.exception_handler(comments.UnknownComment)
    @app.exception_handler(workspace.UnknownOp)
    async def unknown_op(_request, exc):
        return JSONResponse({"error": str(exc)}, 404)

    @app.exception_handler(code_package.CodeError)
    async def bad_code(_request, exc):
        return JSONResponse({"error": str(exc)}, exc.status)

    @app.exception_handler(paths.NotConfigured)
    async def not_configured(_request, exc):
        return JSONResponse({"error": str(exc)}, 503)

    @app.exception_handler(comments.CommentsError)
    @app.exception_handler(history.HistoryError)
    @app.exception_handler(workspace.WorkspaceError)
    async def local_error(_request, exc):
        return JSONResponse({"error": str(exc)}, 500)

    @app.exception_handler(Exception)
    async def crash(_request, exc):   # uvicorn still prints the traceback in the terminal
        return JSONResponse({"error": f"{type(exc).__name__}: {exc}"}, 500)

    # The stock game

    @app.get("/api/status")
    def status():
        return {**studio.stock.status(), "checks_ready": studio.ready.is_set()}

    @app.get("/api/maps")
    def maps():
        return studio.stock.maps()

    @app.get("/api/maps/{map_id}/picture")
    def picture(map_id: str, kind: str = "Preview"):
        try:
            return Response(studio.stock.map_picture(map_id, kind), media_type="image/png")
        except (LookupError, ValueError, FileNotFoundError) as exc:
            raise HTTPException(404, f"no {kind} picture of {map_id}: {exc}") from exc

    app.include_router(stock_routes(studio.stock))

    # Operations

    @app.get("/api/ops")
    def list_ops():
        return workspace.list_ops()

    @app.post("/api/ops")
    def new_op(body: NewOp):
        try:
            op_id = workspace.create(body.name, body.map, studio.opdoc)
        except (ValueError, LookupError) as exc:
            raise HTTPException(422, str(exc)) from exc
        return studio.view(op_id)

    @app.get("/api/ops/{op_id}")
    def get_op(op_id: str):
        return studio.view(op_id)

    @app.delete("/api/ops/{op_id}")
    def delete_op(op_id: str):
        return studio.delete(op_id)

    @app.post("/api/ops/{op_id}/rename")
    def rename_op(op_id: str, body: Rename):
        return studio.rename(op_id, body.name)

    @app.post("/api/ops/{op_id}/patch")
    def patch_op(op_id: str, body: Patch):
        return studio.change(op_id, body.patch, body.message, body.author)

    @app.get("/api/ops/{op_id}/checks")
    def checks(op_id: str):
        doc, head = studio.load(op_id)
        return {"head": head, "results": studio.checks(doc)}

    @app.post("/api/ops/{op_id}/build")
    def build(op_id: str):
        doc, _ = studio.load(op_id)
        # Under the build folder, the only place a rebuild may delete its previous output in.
        out_dir = paths.build_root() / "studio" / op_id
        studio.ready.wait()
        try:
            done = studio.compiler.build(doc, out_dir, operation_folder.workshop_id(workspace.op_dir(op_id)))
        except Exception as exc:   # a document that does not build is an answer, not a server fault
            return {"ok": False, "out_dir": str(out_dir), "log": [f"{type(exc).__name__}: {exc}"]}
        if done.ok:
            studio.built_for(op_id, getattr(done, "game_build", None))
        return {"ok": done.ok, "out_dir": str(done.out_dir), "log": list(done.log)}

    @app.get("/api/ops/{op_id}/history")
    def op_history(op_id: str):
        return history.log(workspace.op_dir(op_id))

    @app.post("/api/ops/{op_id}/restore")
    def restore(op_id: str, body: Restore):
        return studio.restore(op_id, body.sha)

    # The proposals of an AI

    @app.post("/api/ops/{op_id}/ai/proposals/{pid}/apply")
    def apply(op_id: str, pid: str):
        return studio.apply(op_id, pid)

    @app.delete("/api/ops/{op_id}/ai/proposals/{pid}")
    def discard(op_id: str, pid: str):
        return studio.discard(op_id, pid)

    app.include_router(proposals.router(studio))
    app.include_router(routes_code.router(studio))
    app.include_router(places.router(studio))
    app.include_router(new_ops.router(studio))
    app.include_router(new_ops.examples_router(studio))

    # The modder's comments on the app

    @app.get("/api/comments")
    def get_comments(op: str | None = None):
        return {"file": str(comments.path()), "comments": comments.list_all(op)}

    @app.post("/api/comments")
    def add_comment(body: comments.NewComment):
        return comments.add(body)

    @app.patch("/api/comments/{comment_id}")
    def change_comment(comment_id: str, body: comments.Change):
        return comments.change(comment_id, body)

    app.include_router(routes_comments.router())

    @app.delete("/api/comments/{comment_id}")
    def delete_comment(comment_id: str):
        comments.delete(comment_id)
        return {}

    loop = Pipeline(studio)
    app.include_router(routes_pipeline.router(loop))
    app.include_router(routes_design.router(studio, loop))
    app.include_router(routes_marks.router(studio))

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
    def no_route(rest: str):
        raise HTTPException(404, f"no /api/{rest}")

    web = WEB_DIR if web_dir is None else web_dir
    if web.is_dir():
        app.mount("/", StaticFiles(directory=web, html=True), name="web")
    return app
