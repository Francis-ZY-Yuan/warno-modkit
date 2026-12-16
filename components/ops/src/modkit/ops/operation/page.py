"""A document's design as a storyboard (``modkit.ops.storyboard``), and back: its authoring page, and an Operation from
a storyboard somebody already has.

``from_storyboard`` then ``to_storyboard`` gives the same storyboard. What a storyboard holds and the design does not
(chips, proof tables, an order of battle written by hand, stock zones) stays as it is in ``page``. The other way round
is a summary: a storyboard has no goals or unit marks of its own, so those become tables and plain counters.
"""
from __future__ import annotations

import base64
import dataclasses
import re
import tempfile
from collections import defaultdict
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from modkit.ops import storyboard
from modkit.ops.operation import built, doc as opdoc
from modkit.ops.operation.design import (
    STYLES, EndingDef, Implementation, MarkDef, ObjectiveDef, Page, PhaseDef, started, unfinished,
)
from modkit.ops.operation.doc import OpDoc, ZoneDef

ALLIANCES = {"player": "0", "enemy": "1"}
ENDS, DEADLINE = "**Ends when:** ", "**Deadline:** "       # the two fields a storyboard's phase has no key for
OBJECTIVES, ENDINGS = "objectives", "endings"              # a section's table that is made from the fields
OBJECTIVE_COLUMNS = ["ID", "Objective", "Counter", "Fails when"]       # the last one only when a row has it
ENDING_COLUMNS = ["Result", "When", "Text"]
_LOSS = re.compile(r"defeat|loss|lose|lost|fail", re.IGNORECASE)


# --------------------------------------------------------------------------- the document as a storyboard

def _style(doc: OpDoc, styles: dict[str, str], side: str | None) -> str:
    style = doc.page.sides.get(side, "")
    return style if style in styles else next(iter(styles))


def _mark(doc: OpDoc, styles: dict[str, str], m: MarkDef) -> dict | None:
    """The mark as the storyboard has it; None for one it cannot draw (the checks say why)."""
    known = {p.id for p in doc.phases}
    phases = [p for p in m.phases if p in known]
    if unfinished(m) or (m.style and m.style not in styles) or (m.phases and not phases):
        return None
    out: dict[str, Any] = {"kind": m.kind, "style": m.style or _style(doc, styles, m.side), "phases": phases,
                           "title": m.title or m.unit or ""}
    at = list(m.at)
    if m.kind == "label":
        return out | {"at": at, "text": m.text, "size": m.size}
    if m.kind == "arrow":
        out |= {"points": [at, *map(list, m.via), list(m.to)], "dashed": m.dashed}
    elif m.kind == "arc":
        out |= {"from": at, "to": list(m.to), "bend": list(m.via[0])}
    else:
        out["at"] = at
        if m.kind == "ring":
            out |= {"r": m.r, "dashed": m.dashed}
        elif m.kind == "units":
            out["count"] = m.count
    return out | ({"label": {"text": m.text, "at": list(m.text_at or m.at)}} if m.text else {})


def _phases(doc: OpDoc) -> list[dict]:
    out: dict[str, dict] = {}
    for p in doc.phases:
        extra = [mark + text for mark, text in ((ENDS, p.ends_when), (DEADLINE, p.deadline)) if text.strip()]
        out.setdefault(p.id, {"id": p.id, "name": p.name, "time": p.time, "summary": p.summary,
                              "details": [*extra, *p.details]})
    return list(out.values())


def _map(doc: OpDoc, styles: dict[str, str]) -> dict:
    try:
        on = opdoc.stock_map(doc.map)
    except KeyError as exc:
        raise ValueError(exc.args[0]) from None
    given = doc.page.map
    out: dict[str, Any] = {"name": on.name, "layout": on.details,
                           "crop": list(doc.map.cut) if doc.map.cut else "playable", **given}
    zones = [z for z in doc.zones if len(z.ring) > 2]
    areas: dict[str, dict] = {}
    for z in zones:     # the storyboard draws one deployment zone for a side
        if z.kind == "deploy":
            areas.setdefault(ALLIANCES[z.side], {"style": _style(doc, styles, z.side), "label": z.label or z.id,
                                                 "area": [list(p) for p in z.ring]})
    out["deployments"] = {**(given.get("deployments") or {}), **areas}
    own = [{"name": z.label or z.id, "area": [list(p) for p in z.ring], "points": z.points}
           for z in zones if z.kind == "command"]
    if own:
        out["command_zones"] = [*(given.get("command_zones") or []), *own]
        out.pop("zone_names", None)     # not allowed beside command_zones
    return out


def _table(columns: list[str], rows: Iterable[Iterable[Any]]) -> dict:
    return {"columns": columns, "rows": [list(row) for row in rows]}


def _objectives(doc: OpDoc) -> dict:
    n = 4 if any(o.fails_when for o in doc.objectives) else 3
    return _table(OBJECTIVE_COLUMNS[:n], ([o.id, o.text, o.counter, o.fails_when][:n] for o in doc.objectives))


def _endings(doc: OpDoc) -> dict:
    n = 3 if any(e.text for e in doc.endings) else 2
    return _table(ENDING_COLUMNS[:n], ([e.grade or e.kind, e.when, e.text][:n] for e in doc.endings))


def _oob(doc: OpDoc, styles: dict[str, str]) -> list[dict]:
    """The units the document names, one card a side: the deck by page, what stands there at the start, the waves, and
    the units placed in the plan."""
    groups: dict[str, dict[tuple[str, str], list]] = {"player": defaultdict(list), "enemy": defaultdict(list)}

    def add(side: str, name: str, when: str, unit: str, count: int, transport: str | None = None) -> None:
        groups[side][name, when].append([max(count, 0), f"{unit} in {transport}" if transport else unit])
    for c in doc.deck:
        add("player", c.page or opdoc.DEFAULT_PAGE, "deck", c.unit, c.count, c.transport)
    for side in groups:
        for f in getattr(doc.forces, side):
            add(side, "On the map", "at the start", f.unit, f.count, f.transport)
    for b in doc.flow.beats:
        if b.kind != "wave":
            continue
        try:
            p = opdoc.WaveParams.model_validate(b.params)
        except ValueError:      # the checks say what is wrong with it
            continue
        for u in p.units:
            add("enemy" if p.side == "enemy" else "player", b.label or b.id, f"{b.at_s:g} s", u.unit, u.count,
                u.transport)
    for m in doc.marks:
        if m.unit and m.side:
            add(m.side, "In the plan", "", m.unit, m.count)
    return [{"title": side.title(), "style": _style(doc, styles, side),
             "groups": [{"name": name, "when": when, "units": units} for (name, when), units in rows.items()]}
            for side, rows in groups.items() if rows]


def _sections(doc: OpDoc, styles: dict[str, str], in_mod: dict | None, called: Callable[[str], str]) -> list[dict]:
    """The page's own sections, then one for each part of the design that none of them shows."""
    made, shown, out = {OBJECTIVES: _objectives, ENDINGS: _endings}, set(), []
    for section in doc.page.sections:
        tables = section.get("tables")
        if isinstance(tables, list):
            shown.update(t for t in tables if isinstance(t, str))
            section = {**section, "tables": [made[t](doc) if isinstance(t, str) and t in made else t for t in tables]}
        out.append(section)

    def add(heading: str, tables: list[dict], **more: Any) -> None:
        if tables or any(more.values()):
            out.append({"heading": heading, "tables": tables, **more})
    b, numbers = doc.brief, doc.economy.numbers
    add("Objectives and end", [make(doc) for name, make in made.items() if name not in shown and getattr(doc, name)])
    add("Goals and risks", [_table([title], ([line] for line in lines)) for title, lines in (
        ("Goals", b.goals), ("Non-goals", b.non_goals), ("Anti-goals", b.anti_goals), ("Risks", b.risks)) if lines])
    add("Economy", [_table(["Number", "Value"], ([n.name, n.value] for n in numbers))] if numbers else [],
        intro=doc.economy.text)
    add("Difficulty", [_table(["Difficulty", "What changes"], ([d.name, d.text] for d in doc.difficulty))]
        if doc.difficulty else [])
    if in_mod and (found := built.oob(in_mod, lambda side: _style(doc, styles, side), called)):
        add(f"Order of battle in build {in_mod['n']}", [], oob=found, intro="Read from the built mod"
            + ("." if in_mod["current"] else "; the Operation has changed since."))
    elif not any(s.get("oob") for s in doc.page.sections):
        add("Order of battle", [], oob=_oob(doc, styles))
    return out


def to_storyboard(doc: OpDoc, in_mod: dict | None = None, called: Callable[[str], str] = str) -> dict:
    """The document's design as a storyboard spec (JSON data). A mark that cannot be drawn yet, and a reference to a phase
    that is not there, are left out. ``in_mod``: who fights in the built mod, as the state of the trials has it, which the
    page then shows in place of the document's tables. ``called``: a unit's name by its id."""
    styles = doc.styles or STYLES
    phases = _phases(doc)
    start = doc.start_phase if any(p["id"] == doc.start_phase for p in phases) else ""
    return {"version": storyboard.VERSION, "title": doc.identity.name, "eyebrow": doc.page.eyebrow,
            "chips": [list(c) for c in doc.page.chips], "lede": doc.brief.intent, "styles": dict(styles),
            "map": _map(doc, styles), "phases": phases, **({"start_phase": start} if start else {}),
            "marks": [made for m in doc.marks if (made := _mark(doc, styles, m))],
            "sections": _sections(doc, styles, in_mod, called), "footer": list(doc.page.footer)}


# --------------------------------------------------------------------------- a storyboard as a document

def _read_mark(n: int, raw: dict) -> MarkDef:
    label = raw.get("label") or {}
    if raw["kind"] == "arrow":
        first, *via, last = raw["points"]
        places = {"at": first, "via": via, "to": last}
    elif raw["kind"] == "arc":
        places = {"at": raw["from"], "via": [raw["bend"]], "to": raw["to"]}
    else:
        places = {"at": raw["at"]}
    same = {k: raw[k] for k in ("title", "phases", "size", "r", "count", "dashed") if k in raw}
    return MarkDef(id=f"m{n}", kind=raw["kind"], style=raw["style"], text=raw.get("text", label.get("text", "")),
                   text_at=label.get("at"), **same, **places)


def _read_phase(raw: dict) -> PhaseDef:
    found, details = {ENDS: "", DEADLINE: ""}, []
    for line in raw.get("details", []):
        mark = next((m for m in found if line.startswith(m) and not found[m]), None)
        if mark:
            found[mark] = line.removeprefix(mark)
        else:
            details.append(line)
    return PhaseDef(**{**raw, "details": details}, ends_when=found[ENDS], deadline=found[DEADLINE])


def _read_table(doc: OpDoc, table: dict) -> dict | str:
    """The table, or the word for the field it went into: the first table of objectives and the first of endings, when
    the field gives the same table back."""
    columns, rows = table["columns"], table["rows"]
    if not rows or not all(isinstance(cell, str) for row in rows for cell in row):
        return table
    if not doc.objectives and columns in (OBJECTIVE_COLUMNS[:3], OBJECTIVE_COLUMNS):
        keys = ("id", "text", "counter", "fails_when")
        doc.objectives = [ObjectiveDef(**dict(zip(keys, row, strict=False))) for row in rows]
        if _objectives(doc) == table:
            return OBJECTIVES
        doc.objectives = []
    elif not doc.endings and columns in (ENDING_COLUMNS[:2], ENDING_COLUMNS):
        keys = ("grade", "when", "text")
        doc.endings = [EndingDef(id=f"end{n}", kind="loss" if _LOSS.search(row[0]) else "win",
                                 **dict(zip(keys, row, strict=False))) for n, row in enumerate(rows, 1)]
        if _endings(doc) == table:
            return ENDINGS
        doc.endings = []
    return table


def _read_map(doc: OpDoc, raw: dict, details: str) -> None:
    """The storyboard's map into the document's cut and zones; what they cannot hold stays in ``page.map``."""
    left = {k: v for k, v in raw.items() if k != "name" and not (k == "layout" and v == details)}
    if isinstance(left.get("crop"), list):
        doc.map.cut = tuple(left.pop("crop"))
    elif left.get("crop") == "playable":
        del left["crop"]
    deployments = dict(left.pop("deployments", {}))
    for side, alliance in ALLIANCES.items():
        if d := deployments.get(alliance):
            doc.page.sides[side] = d["style"]
            if d.get("area"):
                del deployments[alliance]
                doc.zones.append(ZoneDef(id=f"DEPLOY_{side.upper()}", kind="deploy", side=side, ring=d["area"],
                                         label=d["label"]))
    if deployments:
        left["deployments"] = deployments
    own = left.get("command_zones", [])
    if own and all("area" in z for z in own):      # beside stock zones they stay together, which keeps their order
        del left["command_zones"]
        doc.zones += [ZoneDef(id=f"ZONE_{n}", kind="command", side="enemy", ring=z["area"], points=z["points"],
                              label=z["name"]) for n, z in enumerate(own, 1)]
    doc.page.map = left


def from_storyboard(raw: Any) -> OpDoc:
    """A new document with the design the storyboard spec ``raw`` (parsed JSON) holds, and nothing to implement it yet.
    Raises ValueError: for a spec that breaks the storyboard's schema, with the JSON path, or a map not known here."""
    storyboard.Spec.read(raw)
    known = opdoc.stock_maps().values()
    stock = next((m for m in known if m.name == raw["map"]["name"]), None)
    if stock is None:
        raise ValueError(f"$.map.name: the studio does not know the map {raw['map']['name']!r} (it knows "
                         f"{', '.join(sorted(m.name for m in known))})")
    doc = opdoc.new(raw["title"], stock.env_settings)
    # The spec's layout, when the map has it; else the one a new document names.
    stock = next((m for m in opdoc.LAYOUTS[doc.map.stock] if m.details == raw["map"].get("layout")),
                 opdoc.stock_map(doc.map))
    doc.map.layout = stock.layout
    doc.points, doc.forces, doc.flow, doc.texts = [], opdoc.Forces(), opdoc.Flow(), {}
    doc.implementation = Implementation(kind="code")
    doc.page = Page(eyebrow=raw.get("eyebrow", ""), chips=raw.get("chips", []), footer=raw.get("footer", []),
                    stock_zones=True)
    doc.brief.intent = raw.get("lede", "")
    doc.styles = dict(raw["styles"]) or dict(STYLES)
    doc.phases = [_read_phase(p) for p in raw.get("phases", [])]
    doc.start_phase = raw.get("start_phase", "")
    doc.marks = [_read_mark(n, m) for n, m in enumerate(raw.get("marks", []), 1)]
    _read_map(doc, raw["map"], stock.details)
    doc.page.sections = [{**s, "tables": [_read_table(doc, t) for t in s["tables"]]} if "tables" in s else s
                         for s in raw.get("sections", [])]
    return OpDoc.model_validate(opdoc.to_json(doc))


# --------------------------------------------------------------------------- the page

class _OwnZones(storyboard.StockSource):
    """The stock map without the layout's deployment zones, and without its command zones unless the spec names some: a
    mod ships only its own zones."""

    def __init__(self, named: bool):
        self._named = named

    def layout(self, rel: str) -> storyboard.Layout:
        layout = super().layout(rel)
        return dataclasses.replace(layout, deployment=(), command=layout.command if self._named else ())


def stock_source(doc: OpDoc, spec: storyboard.Spec) -> storyboard.StockSource:
    """Where the page of ``doc`` (its storyboard ``spec``) reads the map from: the stock layout's own zones too when
    ``page.stock_zones`` says so, else only the command zones the spec names."""
    return storyboard.StockSource() if doc.page.stock_zones else _OwnZones(bool(spec.map.command_zones))


def problem(doc: OpDoc) -> str | None:
    """Why no authoring page can be made from a started design, whatever the install holds; None when one can."""
    if not started(doc):
        return None
    try:
        storyboard.Spec.read(to_storyboard(doc))
    except ValueError as exc:
        return str(exc)
    return None


def authoring_page(doc: OpDoc, in_mod: dict | None = None, called: Callable[[str], str] = str) -> str:
    """The design as one HTML page with the map's pictures in it. They are the game's own, read from the modder's
    install: the page is for them, not for a repository."""
    spec = storyboard.Spec.read(to_storyboard(doc, in_mod, called))
    source = stock_source(doc, spec)
    with tempfile.TemporaryDirectory() as tmp:
        storyboard.generate(spec, tmp, source)
        page = (Path(tmp) / storyboard.PAGE).read_text(encoding="utf-8")
        for name in (storyboard.MINIMAP, storyboard.SATELLITE):
            data = base64.b64encode((Path(tmp) / name).read_bytes()).decode()
            page = page.replace(f'href="{name}"', f'href="data:image/png;base64,{data}"')
    return page
