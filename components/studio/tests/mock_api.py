"""A stand-in for the studio's server: serves ``web/`` and answers the HTTP API from memory, with invented data.

    .venv/Scripts/python components/studio/tests/mock_api.py [port]

For work on the browser UI without a game install, a workspace or an AI. The map, its picture, the units and the
"AI" are made up here; nothing comes from the game.
"""
import copy
import math
import mimetypes
import struct
import sys
import uuid
import zlib
from pathlib import Path

from fastapi import Body, FastAPI
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from modkit.ops.operation import design, page as design_page, playsheet, symbols, trials
from modkit.ops.operation.doc import OpDoc
from modkit.studio import pipeline, places, stock, workflow

WEB = Path(__file__).resolve().parents[1] / "src" / "modkit" / "studio" / "web"
LEFT, TOP, RIGHT, BOTTOM = 60, 90, 708, 930
MAP = {"id": "DemoValley", "size": [768, 1024],
       "playable": [[LEFT, TOP], [RIGHT, TOP], [RIGHT, BOTTOM], [LEFT, BOTTOM]]}
KINDS = {"Tank": "Armor", "Rifles": "Infantry", "Truck": "Transport", "Scout": "Reco", "Gun": "Howitzer"}   # in the game's words
CATEGORY = {"Tank": "tanks", "Rifles": "infantry", "Truck": "tanks", "Scout": "recon", "Gun": "artillery"}
UNITS = [{"id": f"Demo_{name}_{n}", "label": f"Demo {name} {n}", "name": f"{name} Mk {n}",
          "side": "PACT" if n == 3 else "NATO", "kind": symbols.KINDS[kind][0], "symbol": symbols.KINDS[kind][1],
          "image": f"/api/units/Demo_{name}_{n}/image" if n < 3 else None,   # the third of each has no picture
          "nation": "SOV" if n == 3 else "US", "category": CATEGORY[name], "cost": 40 * n, "command": name == "Scout" and n == 1,
          "carries": name == "Truck", "divisions": [{"id": "DEMO_1", "cards": 2, "per_card": 4}] if n == 1 else []}
         for name, kind in KINDS.items() for n in (1, 2, 3)]
CUTS = sorted(([x0, y0, x1, y1] for x0 in range(LEFT, RIGHT, 108) for x1 in range(x0 + 108, RIGHT + 1, 108)
               for y0 in range(TOP, BOTTOM, 120) for y1 in range(y0 + 120, BOTTOM + 1, 120)),
              key=lambda b: (b[0] - b[2]) * (b[3] - b[1]))

# Windows may take the type of .js from the registry, and a browser refuses a module served as text/plain.
mimetypes.add_type("text/javascript", ".js")


def new_doc(name: str, map_id: str) -> dict:
    slug = "".join(c for c in name.title() if c.isalnum()) or "Op"
    made = {"format": 1,
            "identity": {"name": name, "scenario": f"challenge_{slug}", "mod_folder": slug, "prefix": "demo"},
            "map": {"stock": map_id, "cut": None}, "points": [], "zones": [],
            "forces": {"player": [], "enemy": []}, "deck": [],
            "flow": {"recipe": "hold", "params": {}, "beats": []}, "texts": {"Scripting/Dialog": {}}}
    return OpDoc.model_validate(made).model_dump(mode="json")   # with the design layer, empty


def demo_doc() -> dict:
    doc = new_doc("Demo Ridge", MAP["id"])
    doc["points"] = [{"id": "BRIDGE", "at": [380, 520], "label": "Bridge"},
                     {"id": "HILL", "at": [250, 730], "label": "Hill"},
                     {"id": "ROAD_EAST", "at": [640, 250], "label": ""}]
    doc["zones"] = [
        {"id": "START", "kind": "deploy", "side": "player", "ring": [[120, 660], [400, 640], [430, 860], [140, 880]],
         "points": 0},
        {"id": "CROSSING", "kind": "command", "side": "player",
         "ring": [[300, 430], [480, 440], [470, 590], [290, 580]], "points": 2},
        {"id": "WOODS", "kind": "command", "side": "enemy", "ring": [[500, 150], [690, 130], [740, 330], [540, 350]],
         "points": 1}]
    doc["forces"] = {
        "player": [{"unit": "Demo_Tank_1", "count": 4, "transport": None, "spawn": "HILL", "xp": 1},
                   {"unit": "Demo_Rifles_2", "count": 3, "transport": "Demo_Truck_1", "spawn": "BRIDGE", "xp": 0}],
        "enemy": [{"unit": "Demo_Tank_3", "count": 8, "transport": None, "spawn": "ROAD_EAST", "xp": 0}]}
    doc["deck"] = [{"unit": "Demo_Scout_1", "count": 2, "transport": None, "xp": 2}]
    doc["flow"] = {"recipe": "hold", "params": {"hold_at": "BRIDGE", "hold_s": 900}, "beats": [
        {"id": "intro", "kind": "hint", "at_s": 5, "label": "Briefing", "params": {"text": "demo_intro"}},
        {"id": "wave1", "kind": "wave", "at_s": 240, "label": "Wave 1",
         "params": {"units": [{"unit": "Demo_Tank_3", "count": 4, "transport": None}], "spawn": "ROAD_EAST",
                    "route": ["BRIDGE"]}},
        {"id": "warn", "kind": "hint", "at_s": 270, "label": "Warning", "params": {"text": "demo_warn"}},
        {"id": "wave2", "kind": "wave", "at_s": 600, "label": "Wave 2",
         "params": {"units": [{"unit": "Demo_Gun_3", "count": 2, "transport": "Demo_Truck_3"}], "spawn": "ROAD_EAST",
                    "route": ["HILL"]}}]}
    doc["texts"] = {"Scripting/Dialog": {"demo_intro": {"US": "Hold the bridge.", "SC": "守住大桥。"}},
                    "Scripting/Localization": {"demo_intro": {"US": "The bridge is yours."},
                                               "demo_warn": {"US": "Tanks on the east road!"}}}
    doc["brief"]["intent"] = "Hold the bridge until the relief arrives."
    doc["phases"] = [{"id": "1", "name": "Dig in", "time": "4 min", "summary": "Place the tanks.", "ends_when": "The launch",
                      "deadline": "4 min", "details": []},
                     {"id": "2", "name": "The waves", "time": "~10 min", "summary": "Two waves from the east.",
                      "ends_when": "", "deadline": "", "details": ["The second one is larger."]}]
    doc["objectives"] = [{"id": "P1", "text": "Hold the bridge", "counter": "", "fails_when": "", "phases": ["2"]}]
    doc["arrivals"] = [{"id": "WEST", "kind": "land", "start": [60, 780], "end": [220, 780]}]
    doc["marks"] = [{"id": "m1", "kind": "units", "at": [180, 760], "unit": "Demo_Tank_1", "side": "player",
                     "style": "player", "count": 4, "phases": []},
                    {"id": "m2", "kind": "arrow", "at": [640, 250], "via": [[560, 400]], "to": [400, 510], "style": "enemy",
                     "text": "first wave", "phases": ["2"]},
                    {"id": "m3", "kind": "ring", "at": [380, 520], "r": 60, "style": "fires", "phases": ["2"]}]
    doc["page"]["map"] = {"command_zones": [{"stock": "MILL", "name": "Mill"}]}
    doc["endings"] = [{"id": "end1", "kind": "win", "grade": "Victory", "text": "", "when": "15 min held"}]
    return doc


def picture(width: int, height: int) -> bytes:
    """A made-up relief picture, as PNG."""
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(width):
            relief = math.sin(x / 71) * math.cos(y / 93) + 0.6 * math.sin((x + 2 * y) / 157)
            river = abs(y - 520 - 60 * math.sin(x / 120)) < 12
            rows += bytes((52, 82, 110) if river else
                          (int(70 + 18 * relief), int(84 + 20 * relief), int(62 + 12 * relief)))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b""))


def patched(doc: dict, patch: list[dict]) -> dict:
    """``patch`` (add, remove, replace) applied to a copy. Any mistake in it raises."""
    doc = copy.deepcopy(doc)
    for step in patch:
        op, value = step["op"], step.get("value")
        *path, last = [k.replace("~1", "/").replace("~0", "~") for k in step["path"].split("/")[1:]]
        node = doc
        for key in path:
            node = node[int(key)] if isinstance(node, list) else node[key]
        if isinstance(node, list):
            last = len(node) if last == "-" else int(last)
            if not 0 <= last < len(node) + (op == "add"):
                raise IndexError(f"{step['path']} is outside the list")
            if op == "add":
                node.insert(last, value)
                continue
        elif op != "add" and last not in node:
            raise KeyError(step["path"])
        if op == "remove":
            del node[last]
        else:
            node[last] = value
    return doc


def check(doc: dict) -> list[dict]:
    points = {p["id"] for p in doc["points"]}
    out = [{"id": "document", "ok": True, "message": "The document is well formed", "where": None}]
    for i, zone in enumerate(doc["zones"]):
        outside = next((j for j, (x, y) in enumerate(zone["ring"])
                        if not (LEFT <= x <= RIGHT and TOP <= y <= BOTTOM)), None)
        ok = outside is None
        out.append({"id": f"zone-inside-{i}", "ok": ok, "where": None if ok else f"/zones/{i}/ring/{outside}",
                    "message": f"Zone {zone['id']} {'is inside' if ok else 'leaves'} the playable area"})
    for side, rows in doc["forces"].items():
        for i, row in enumerate(rows):
            ok = row["spawn"] in points
            out.append({"id": f"spawn-{side}-{i}", "ok": ok, "where": f"/forces/{side}/{i}/spawn",
                        "message": f"{row['unit']} spawns at {row['spawn'] if ok else 'a point that does not exist'}"})
    return out


TIME = "2030-01-01T00:00:00Z"
GAME = "000003"   # the installed game build: newer than the ones the mock's kit is verified on
MILL = {"name": "Mill", "points": 2, "ring": [[420, 720], [560, 720], [560, 820], [420, 820]]}   # a zone of the "stock" map

PROPOSAL = {
    "summary": "One new point, a wider crossing zone, one flank wave and its message.",
    "patch": [
        {"op": "add", "path": "/points/-", "value": {"id": "FORD", "at": [600, 640], "label": "Ford"}},
        {"op": "replace", "path": "/zones/1/ring/1", "value": [560, 420]},
        {"op": "add", "path": "/flow/beats/-", "value": {"id": "flank", "kind": "wave", "at_s": 720,
                                                         "label": "Flank wave",
                                                         "params": {"units": [{"unit": "Demo_Scout_3", "count": 2, "transport": None}],
                                                                    "spawn": "FORD", "route": ["HILL"],
                                                                    "hint": "demo_flank"}}},
        {"op": "add", "path": "/texts/Scripting~1Localization/demo_flank", "value": {"US": "They found the ford!"}}]}


class Op:
    def __init__(self, doc: dict):
        self.log: list[dict] = []
        self.docs: dict[str, dict] = {}
        self.proposals: dict[str, dict] = {}
        self.trials: list[dict] = []     # oldest first, as Contract 4 has them
        self.agreed: str | None = None   # the digest of the code the modder agreed to run
        self.commit(doc, "Create the Operation", "hand")

    def commit(self, doc: dict, message: str, author: str) -> dict:
        n = len(self.log) + 1
        self.doc, self.head = doc, f"{n:040x}"
        self.docs[self.head] = doc
        self.log.insert(0, {"sha": self.head, "message": message, "author": author,
                            "time": f"2030-01-01T{n // 60 % 24:02}:{n % 60:02}:00Z"})
        return {"doc": doc, "head": self.head, "checks": None}

    # The trial loop (Contract 4). Each step is done at once, and nothing is written or run.

    def code(self) -> dict | None:
        made = self.doc["implementation"]
        if made["kind"] != "code":
            return None
        name = made["package"]
        return {"package": name, "problem": None if name else "name the Operation's package in implementation.package",
                "digest": f"digest-of-{name}", "approved": self.agreed == f"digest-of-{name}", "confined": True,
                "files": [f"code/{name}/__init__.py", f"code/{name}/op.py"] if name else []}

    def state(self) -> dict:
        trial = self.trials[-1] if self.trials else None
        done = trial["steps"] if trial else dict.fromkeys(pipeline.STEPS)
        built = trial is not None and done["build"]["status"] == "ok"
        placed = done["install"] is not None
        return {"head": self.head, "running": None, "code": self.code(), "trial": trial,
                "changed": trial is not None and self.docs[trial["head"]] != self.doc,
                "steps": [{"id": name, "status": done[name]["status"] if done[name] else "todo",
                           "at": done[name]["at"] if done[name] else None, "available": name == "build" or built}
                          for name in pipeline.STEPS],
                "forces": self.forces(trial), "installed_at": f"mock/mod/{trial['sheet']['mod_folder']}" if placed else None,
                "trials": [pipeline.Pipeline._row(t) for t in reversed(self.trials)]}

    def forces(self, trial: dict | None) -> dict | None:
        """The document's own rows, as if the mod had been read."""
        if trial is None:
            return None

        def side(name: str) -> dict:
            rows = [{"unit": r["unit"], "count": r["count"]} for r in self.doc["forces"][name]]
            cards = [{k: c[k] for k in ("unit", "transport", "xp", "count")} for c in self.doc["deck"]]
            return {"decks": [{"name": "Mock", "own": True, "cards": cards}] if name == "player" and cards else [],
                    "groups": [{"name": "North", "when": "at the start", "units": rows}] if rows else []}
        return {"n": trial["n"], "player": side("player"), "enemy": side("enemy"),
                "current": self.docs[trial["head"]] == self.doc}

    def step(self, name: str, message: str, **fields) -> dict:
        trial = self.trials[-1]
        trial["steps"][name] = {"status": "ok", "at": TIME, **fields}
        self.commit(self.doc, f"Trial {trial['n']}: {message}", "hand")
        return self.state()

    def build(self) -> dict:
        last = self.trials[-1]["steps"] if self.trials else None
        if last and not (last["install"] or last["debrief"]):
            self.trials.pop()
        self.commit({**self.doc, "game_build": GAME}, f"Built for game version {GAME}", "hand")
        self.trials.append({"format": 1, "n": len(self.trials) + 1, "started": TIME, "head": self.head, "game_build": GAME,
                            "verified": False, "sheet": playsheet.play_sheet(self.doc), "code": None,
                            "steps": dict.fromkeys(pipeline.STEPS)})
        return self.step("build", "built", checks=check(self.doc), files=["demo.dat"], fingerprint="mock", log=[
            {"gate": "mock", "ok": True, "message": "the mock server builds nothing", "where": None}])


def create_mock() -> FastAPI:
    app = FastAPI()
    ops = {"demo-ridge": Op(demo_doc())}
    image, card = picture(*MAP["size"]), picture(300, 153)

    def error(text: str, code: int = 422) -> JSONResponse:
        return JSONResponse({"error": text}, code)

    def change(op: Op, patch: list[dict], message: str, author: str):
        try:
            return op.commit(patched(op.doc, patch), message, author)
        except (KeyError, IndexError, ValueError, TypeError) as wrong:
            return error(f"The change does not fit the document: {wrong}")

    @app.get("/api/status")
    def status():
        return {"configured": True, "game_build": GAME, "verified": False, "checks_ready": True,
                "message": "Invented data: this is the mock server.", "verified_builds": ["000001", "000002"],
                "install": {"found": True, "build": GAME}}

    @app.get("/api/maps")
    def maps():
        return [MAP]

    @app.get("/api/maps/{map_id}/picture")
    def map_picture(map_id: str, kind: str = "Preview"):
        return Response(image, media_type="image/png")

    @app.get("/api/units")
    def units(q: str = "", limit: int = 50):
        return [u for u in UNITS if q.lower() in f"{u['id']} {u['label']} {u['name']}".lower()][:limit]

    @app.get("/api/units/facets")
    def unit_facets():
        def count(key, value):
            return sum(u[key] == value for u in UNITS)
        return {"total": len(UNITS), "sides": [{"id": s, "name": s, "count": count("side", s)} for s in ("NATO", "PACT")],
                "nations": [{"id": n, "name": f"Demo nation {n}", "side": s, "count": count("nation", n)} for n, s in (("US", "NATO"), ("SOV", "PACT"))],
                "divisions": [{"id": "DEMO_1", "name": "1st Demo Division", "side": "NATO", "nation": "US", "count": len(KINDS)}],
                "categories": [{"id": key, "name": name, "count": count("category", key)} for key, name in stock.CATEGORIES.values()]}

    @app.get("/api/units/{unit_id}")
    def unit(unit_id: str):
        return next((u for u in UNITS if u["id"] == unit_id), None) or error(f"no unit {unit_id}", 404)

    @app.get("/api/units/{unit_id}/image")
    def unit_image(unit_id: str):
        return Response(card, media_type="image/png")

    @app.get("/api/symbols")
    def symbol_table():
        return symbols.table()

    @app.get("/api/maps/{map_id}/cuts")
    def cuts(map_id: str, layout: str | None = None):
        return {"boxes": CUTS}

    @app.get("/api/ops")
    def list_ops():
        return [{"id": op_id, "name": op.doc["identity"]["name"]} for op_id, op in ops.items()]

    @app.post("/api/ops")
    def create(body: dict = Body()):
        op_id = "-".join(body["name"].lower().split())
        if op_id in ops:
            return error("An Operation with that name is already there.")
        ops[op_id] = Op(new_doc(body["name"], body["map"]))
        return get_op(op_id)

    proposed = [{"id": "n1", "name": "Night Crossing", "map": "DemoValley", "summary": "You asked for a river crossing.",
                 "author": "ai:mock", "status": "waiting", "op": None}]

    @app.get("/api/proposed-ops")
    def proposed_ops():
        return proposed

    @app.post("/api/proposed-ops/{pid}/accept")
    def accept_op(pid: str):
        row = next(r for r in proposed if r["id"] == pid)
        row["status"] = "created"
        return create({"name": row["name"], "map": row["map"]})

    @app.delete("/api/proposed-ops/{pid}")
    def discard_op(pid: str):
        next(r for r in proposed if r["id"] == pid)["status"] = "discarded"
        return {"ok": True}

    examples = [{"id": "demo-raid", "name": "Operation Demo Raid", "map": "DemoValley", "package": "demoraid",
                 "summary": "A worked example, written as code."}]

    @app.get("/api/examples")
    def list_examples():
        return examples

    @app.post("/api/examples/{example_id}/copy")
    def copy_example(example_id: str):
        found = next((e for e in examples if e["id"] == example_id), None)
        if found is None:
            return error(f"There is no worked example {example_id}.", 404)
        return create({"name": found["name"], "map": found["map"]})

    @app.get("/api/ops/{op_id}")
    def get_op(op_id: str):
        if op_id not in ops:
            return error(f"There is no Operation {op_id}.", 404)
        return {"id": op_id, "doc": ops[op_id].doc, "head": ops[op_id].head}

    @app.delete("/api/ops/{op_id}")
    def delete_op(op_id: str):
        del ops[op_id]
        return {}

    @app.post("/api/ops/{op_id}/rename")
    def rename_op(op_id: str, body: dict = Body()):
        step = {"op": "replace", "path": "/identity/name", "value": body["name"]}
        return change(ops[op_id], [step], f"Rename to {body['name']}", "hand")

    @app.post("/api/ops/{op_id}/patch")
    def patch_op(op_id: str, body: dict = Body()):
        return change(ops[op_id], body["patch"], body["message"], body["author"])

    @app.get("/api/ops/{op_id}/checks")
    def checks(op_id: str):
        return {"head": ops[op_id].head, "results": check(ops[op_id].doc)}

    @app.get("/api/ops/{op_id}/workflow")
    def steps(op_id: str):
        op = ops[op_id]
        doc = OpDoc.model_validate(op.doc)
        advice = [{"id": id_, "ok": False, "message": message, "where": "".join(f"/{part}" for part in where)}
                  for id_, message, where in design.faults(doc, None)]
        return {"head": op.head, "steps": workflow.steps(doc, advice, op.state(), Path("no-such-folder"))}

    @app.get("/api/ops/{op_id}/code/texts")
    def code_texts(op_id: str):
        made = ops[op_id].doc["implementation"]["kind"] == "code"
        return {"Scripting/Dialog": {"demo_intro": {"US": "Take the ridge.", "SC": "夺取山脊。"}}} if made else {}

    @app.get("/api/ops/{op_id}/stock-zones")
    def stock_zones(op_id: str):
        page = ops[op_id].doc["page"]
        return [MILL] if page["stock_zones"] or page["map"].get("command_zones") else []

    @app.get("/api/ops/{op_id}/pipeline")
    def loop(op_id: str):
        return ops[op_id].state()

    @app.get("/api/ops/{op_id}/pipeline/trials/{n}")
    def trial(op_id: str, n: int):
        return next((t for t in ops[op_id].trials if t["n"] == n), None) or error(f"no trial {n}", 404)

    @app.post("/api/ops/{op_id}/pipeline/build")
    def build_trial(op_id: str, body: dict | None = Body(None)):
        op, code = ops[op_id], ops[op_id].code()
        if code and not code["problem"] and not code["approved"]:
            if (body or {}).get("run_code") != code["digest"]:
                return error("building runs this Operation's own program: look at it, then confirm the build", 409)
            op.agreed = code["digest"]
        return op.build()

    def started(op_id: str) -> bool:
        return bool(ops[op_id].trials)

    @app.post("/api/ops/{op_id}/pipeline/install")
    def install(op_id: str):
        if not started(op_id):
            return error("build the mod first", 409)
        folder = ops[op_id].trials[-1]["sheet"]["mod_folder"]
        return ops[op_id].step("install", "installed", gates=[], log=["The mock server installs nothing."], folder=folder,
                               replaced=False, files=[{"path": f"{folder}/demo.dat", "size": 1024, "sha256": "0" * 64}],
                               other_files=[], active=[folder])

    @app.post("/api/ops/{op_id}/pipeline/debrief")
    def debrief(op_id: str, body: trials.Debrief):
        if not started(op_id):
            return error("build the mod first", 409)
        report = body.model_dump()
        ops[op_id].trials[-1]["steps"]["diagnose"] = None
        return ops[op_id].step("debrief", "reported", outcome=trials.outcome(report), **report)

    @app.post("/api/ops/{op_id}/pipeline/diagnose")
    def diagnose(op_id: str):
        if not started(op_id):
            return error("build the mod first", 409)
        finding = {"id": "mock", "ok": None, "message": "The mock server looks at nothing.", "records": [], "where": None}
        return ops[op_id].step("diagnose", "diagnosed", findings=[finding], records=[])

    def reported(op_id: str, n: int | None) -> dict | None:
        found = [t for t in ops[op_id].trials if n is None or t["n"] == n]
        return found[-1] if found and found[-1]["steps"]["debrief"] else None

    @app.get("/api/ops/{op_id}/pipeline/record-draft")
    def record_draft(op_id: str, n: int | None = None):
        trial = reported(op_id, n)
        if trial is None:
            return error("no report yet: a record is drafted from the modder's report of the play", 404)
        return {"n": trial["n"], "id": trials.record_id(trial, op_id), "folder": "knowledge/trials",
                "text": trials.record_draft(trial, OpDoc.model_validate(ops[op_id].doc), op_id)}

    @app.post("/api/ops/{op_id}/pipeline/record")
    def keep_record(op_id: str, body: dict = Body()):
        trial = reported(op_id, body.get("n"))
        if trial is None:
            return error("no report yet: a record is drafted from the modder's report of the play", 404)
        record_id = trials.record_id(trial, op_id)
        return {"id": record_id, "path": f"knowledge/trials/{record_id}.md"}    # the mock keeps nothing

    @app.post("/api/ops/{op_id}/authoring-page/ticket")
    def authoring_ticket(op_id: str):
        return {"ticket": "mock"}       # the mock checks no key, so no ticket either

    @app.get("/api/ops/{op_id}/authoring-page")
    def authoring_page(op_id: str):
        return Response(f"<!doctype html><title>{op_id}</title><p>The mock draws no page.", media_type="text/html")

    @app.post("/api/ops/import-storyboard")
    def import_storyboard(spec: dict = Body()):
        try:
            doc = design_page.from_storyboard(spec).model_dump(mode="json")
        except ValueError as wrong:
            return error(f"not a storyboard the studio can open: {wrong}")
        op_id = f"imported-{len(ops)}"
        ops[op_id] = Op({**doc, "map": {"stock": MAP["id"], "cut": None}})   # the only map here
        return get_op(op_id)

    @app.post("/api/ops/{op_id}/build")
    def build(op_id: str):
        op = ops[op_id]
        op.commit({**op.doc, "game_build": GAME}, f"Built for game version {GAME}", "hand")
        return {"ok": True, "out_dir": f"mock/{op_id}", "log": ["The mock server builds nothing."]}

    @app.get("/api/ops/{op_id}/history")
    def history(op_id: str):
        return ops[op_id].log

    @app.post("/api/ops/{op_id}/restore")
    def restore(op_id: str, body: dict = Body()):
        op = ops[op_id]
        message = next(c["message"] for c in op.log if c["sha"] == body["sha"])
        return op.commit(op.docs[body["sha"]], f"Restore: {message}", "hand")

    @app.get("/api/ops/{op_id}/ai/proposals")
    def waiting(op_id: str):
        return list(ops[op_id].proposals.values())

    @app.post("/api/ops/{op_id}/ai/proposals")
    def propose(op_id: str, body: dict = Body()):
        op = ops[op_id]
        try:
            after = patched(op.doc, body["patch"])
        except (KeyError, IndexError) as wrong:
            return error(f"The change does not fit the document: {wrong}")
        pid = uuid.uuid4().hex
        op.proposals[pid] = {"id": pid, "patch": body["patch"], "summary": body["summary"], "head": op.head,
                             "author": body["author"], "checks": check(after)}
        return op.proposals[pid]

    @app.post("/api/ops/{op_id}/ai/proposals/{pid}/apply")
    def apply(op_id: str, pid: str):
        proposal = ops[op_id].proposals.get(pid)
        if not proposal:
            return error("That proposal is gone.", 404)
        if proposal["head"] != ops[op_id].head:
            return error("The Operation has changed since this proposal was made; ask the AI again.", 409)
        del ops[op_id].proposals[pid]
        return change(ops[op_id], proposal["patch"], proposal["summary"], proposal["author"])

    @app.delete("/api/ops/{op_id}/ai/proposals/{pid}")
    def discard(op_id: str, pid: str):
        ops[op_id].proposals.pop(pid, None)
        return {}

    questions = [{"id": "q1", "name": "Mill Farm", "why": "The second wave stops there.", "author": "ai:mock"}]
    gone: set[str] = set()

    @app.get("/api/ops/{op_id}/places")
    def get_places(op_id: str):
        doc = OpDoc.model_validate(ops[op_id].doc)

        def status(name: str) -> str:
            return "placed" if places.find(doc, name) else "not_here" if places.key(name) in gone else "open"
        return {"questions": [{**q, "status": status(q["name"]), "at": None} for q in questions],
                "unplaced": [n for n in ("Old Quarry",) if status(n) == "open"]}

    @app.post("/api/ops/{op_id}/places/not-here")
    def not_here(op_id: str, body: places.Dismissed):
        gone.add(places.key(body.name))
        return get_places(op_id)

    comments: list[dict] = []

    def comment(comment_id: str) -> dict:
        return next(c for c in comments if c["id"] == comment_id)

    @app.get("/api/comments")
    def get_comments():
        return {"file": "mock/comments.jsonl", "comments": comments}

    @app.post("/api/comments")
    def add_comment(body: dict = Body()):
        n = 1 + max((c["n"] for c in comments if c["op"] == body["op"]), default=0)
        comments.append({**body, "id": uuid.uuid4().hex, "n": n, "time": TIME, "status": "open", "replies": []})
        return comments[-1]

    @app.patch("/api/comments/{comment_id}")
    def change_comment(comment_id: str, body: dict = Body()):
        comment(comment_id).update(body)
        return comment(comment_id)

    @app.post("/api/comments/{comment_id}/replies")
    def reply(comment_id: str, body: dict = Body()):
        comment(comment_id)["replies"].append({**body, "time": TIME})
        return comment(comment_id)

    @app.delete("/api/comments/{comment_id}")
    def delete_comment(comment_id: str):
        comments.remove(comment(comment_id))
        return {}

    @app.get("/api/agent/status")
    def agent_status():
        return {"last_seen": None, "name": None}

    @app.get("/api/agent/command")
    def agent_command():
        return {"command": "python", "args": ["-m", "modkit.studio.mcp_server"]}

    app.mount("/", StaticFiles(directory=WEB, html=True))
    return app


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(create_mock(), host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else 8791,
                log_level="warning")
