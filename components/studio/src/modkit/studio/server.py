"""The studio's HTTP API (JSON under ``/api``) and its static pages, for one modder on their own computer.

``create_app`` takes the modules it calls (``opdoc``, ``compile``, ``stock``, ``ai``) as arguments, so that a test can
pass small fakes; what is not given is imported at its first use. Every failure answers ``{"error": "..."}``.

Every change of a document goes through one path (``Studio.change``): apply the patch, save, commit. Its answer does not
wait for the checks, which take seconds: the page asks for them after. The first checks of a process also survey the
stock files, which takes far longer, so ``Studio.warm`` does that in the background from the start. The AI changes nothing: its patch waits in memory as a proposal until the modder applies it, and a proposal made for an
earlier version of the document is refused (409), because its list positions may name other things by then.

The server has no sign-in, so it listens on 127.0.0.1 only, answers only to a local host name, and refuses a request
another web site's page sends.
"""
from __future__ import annotations

import importlib
import mimetypes
import sys
import threading
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from modkit.core import paths
from modkit.studio import agent_status, code_package, comments, history, proposals, workspace
from modkit.studio import routes_code, routes_comments, routes_design, routes_marks, routes_pipeline
from modkit.studio.opdoc import pointer
from modkit.studio.pipeline import Pipeline
from modkit.studio.routes_stock import routes as stock_routes

HOST = "127.0.0.1"
LOCAL_NAMES = [HOST, "localhost"]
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


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class Chat(BaseModel):
    provider: str
    messages: list[Message] = Field(min_length=1)


class Lazy:
    """A module imported at its first use, or the stand-in given for it."""

    def __init__(self, name: str, given: Any = None):
        self._name, self._given = name, given

    def __getattr__(self, attr: str) -> Any:
        if self._given is not None:
            return getattr(self._given, attr)
        return getattr(importlib.import_module(self._name), attr)


class Ai:
    """The ``modkit.studio.ai`` package's modules, imported at their first use."""

    providers = Lazy("modkit.studio.ai.providers")
    agent = Lazy("modkit.studio.ai.agent")
    tools = Lazy("modkit.studio.ai.tools")


class Tools:
    """What the AI may look up while it works on ``doc``: the ``Toolbox`` of ``modkit.studio.ai.tools``. Nothing here
    writes, and an error is left to the chat, which puts it to the model without a local path."""

    def __init__(self, studio: Studio, doc: Any):
        self._studio, self._doc = studio, doc

    def list_maps(self) -> list[dict]:
        return self._studio.stock.maps()

    def search_units(self, q: str) -> list[dict]:
        return self._studio.stock.units(q)

    def search_knowledge(self, q: str) -> list[dict]:
        return self._studio.ai.tools.search_knowledge(q)

    def run_checks(self, patch: list[dict]) -> list:
        doc = self._studio.opdoc.apply_patch(self._doc, patch) if patch else self._doc
        return self._studio.check(doc)


def check_json(check: Any) -> dict:
    return {"id": check.id, "ok": check.ok, "message": check.message, "where": check.where}


class Studio:
    """The state behind the routes: the modules, one lock per Operation, and the waiting proposals."""

    def __init__(self, opdoc: Any, compiler: Any, stock: Any, ai: Any):
        self.opdoc, self.compiler, self.stock, self.ai = opdoc, compiler, stock, ai
        self.locks: defaultdict[str, threading.RLock] = defaultdict(threading.RLock)
        self.providers_lock = threading.Lock()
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
        return self.compiler.check(doc)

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
        return {}

    # The AI: its providers, and its proposals

    def providers(self) -> list[dict]:
        return [p.public() for p in self.ai.providers.load()]

    def save_providers(self, given: list[dict]) -> list[dict]:
        with self.providers_lock:
            try:
                self.ai.providers.save(self.ai.providers.merge(self.ai.providers.load(), given))
            except ValidationError as exc:   # its own text would quote the record, key included
                raise HTTPException(422, "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}"
                                                   for e in exc.errors())) from None
            except self.ai.providers.ProviderError as exc:
                raise HTTPException(422, str(exc)) from exc
            return self.providers()

    def chat(self, op_id: str, body: Chat) -> dict:
        doc, head = self.load(op_id)
        provider = next((p for p in self.ai.providers.load() if p.id == body.provider), None)
        if provider is None:
            raise HTTPException(404, f"no AI provider {body.provider!r}")
        try:
            result = self.ai.agent.chat(doc, provider, [m.model_dump() for m in body.messages], Tools(self, doc))
        except ValueError as exc:   # the messages are not a conversation
            raise HTTPException(422, str(exc)) from exc
        except Exception as exc:   # an adapter's network, key or format failure
            raise HTTPException(502, f"the AI did not answer: {exc or type(exc).__name__}") from exc
        if not result.patch:
            return {"reply": result.reply, "proposal": None}
        try:
            self.patched(doc, result.patch)
        except HTTPException as exc:
            return {"reply": f"{result.reply}\n\n(The proposed change does not fit the document: {exc.detail})".strip(),
                    "proposal": None}
        pid = uuid.uuid4().hex
        self.proposals[op_id][pid] = {"patch": result.patch, "summary": result.summary, "head": head,
                                      "author": f"ai:{body.provider}"}
        return {"reply": result.reply, "proposal": {"id": pid, "patch": result.patch, "summary": result.summary,
                                                    "checks": result.checks}}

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


def create_app(*, opdoc: Any = None, compile: Any = None, stock: Any = None, ai: Any = None,
               web_dir: Path | None = None) -> FastAPI:
    """The application. Each argument stands in for the ``modkit.studio`` module of its name (``ai`` for an object with
    ``providers``, ``agent`` and ``tools``)."""
    studio = Studio(Lazy("modkit.studio.opdoc", opdoc), Lazy("modkit.studio.compile", compile),
                    Lazy("modkit.studio.stock", stock), ai or Ai())
    app = FastAPI(title="WARNO Studio", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.studio = studio
    agent_status.install(app)

    @app.middleware("http")
    async def own_pages_only(request: Request, call_next):
        origin = request.headers.get("origin")
        if origin is not None and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"error": "requests from other sites are refused"}, 403)
        response = await call_next(request)
        response.headers.setdefault("Cache-Control", "no-cache")   # an updated page is seen at the next load
        return response

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=LOCAL_NAMES)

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

    @app.get("/api/units")
    def units(q: str = "", limit: Annotated[int, Query(ge=1, le=5000)] = 50):
        return studio.stock.units(q, limit)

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
            done = studio.compiler.build(doc, out_dir)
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

    # The AI

    @app.get("/api/ai/providers")
    def get_providers():
        return studio.providers()

    @app.put("/api/ai/providers")
    def put_providers(body: Annotated[list[dict[str, Any]], Body()]):
        return studio.save_providers(body)

    @app.post("/api/ops/{op_id}/ai/chat")
    def chat(op_id: str, body: Chat):
        return studio.chat(op_id, body)

    @app.post("/api/ops/{op_id}/ai/proposals/{pid}/apply")
    def apply(op_id: str, pid: str):
        return studio.apply(op_id, pid)

    @app.delete("/api/ops/{op_id}/ai/proposals/{pid}")
    def discard(op_id: str, pid: str):
        return studio.discard(op_id, pid)

    app.include_router(proposals.router(studio))
    app.include_router(routes_code.router(studio))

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
