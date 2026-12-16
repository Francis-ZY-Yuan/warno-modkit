"""The design layer of an operation document: what the Operation is meant to be, written before anything implements it.

It follows the route Operation Twin Strike was made by: the brief, the phases, the objectives and endings, and the plan
drawn on the map (``marks``). Contract 5 of the studio's design describes every field. All of it is optional, and what is
wrong or missing is advice (``faults``): it never stops a save or a build. The mark kinds, style names and colours are
``modkit.ops.storyboard``'s, whose page ``modkit.ops.operation.page`` makes from a document.
"""
from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from modkit.ops import storyboard
from modkit.ops.operation import symbols

Number = Annotated[int | float, Field(allow_inf_nan=False)]
Px = tuple[Number, Number]
Styles = dict[storyboard.StyleName, storyboard.Colour]
Side = Literal["player", "enemy"]
# The styles of a new document, which adds its own: a storyboard brings its styles with it.
STYLES = {"player": "#4e92e3", "enemy": "#e2543e", "fires": "#e9a53b"}

ADVICE = "design-"     # how the id of each check here starts: a build does not wait for these
Fault = tuple[str, str, tuple[str | int, ...]]    # check id, message, the parts of the field's JSON pointer


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Brief(_Model):
    intent: str = ""
    goals: list[str] = []
    non_goals: list[str] = []
    anti_goals: list[str] = []
    risks: list[str] = []


class PhaseDef(_Model):
    id: str
    name: str = ""
    time: str = ""
    summary: str = ""
    ends_when: str = ""
    deadline: str = ""               # what ends it if the player does nothing; a timed phase's timer
    details: list[str] = []


class ObjectiveDef(_Model):
    id: str
    text: str = ""
    counter: str = ""
    fails_when: str = ""
    phases: list[str] = []


class EndingDef(_Model):
    id: str
    kind: Literal["win", "loss"]
    grade: str = ""
    text: str = ""
    when: str = ""


class DifficultyDef(_Model):
    name: str
    text: str = ""


class EconomyNumber(_Model):
    name: str
    value: Number


class Economy(_Model):
    text: str = ""
    numbers: list[EconomyNumber] = []


class MarkDef(_Model):
    """One mark of the plan. ``at`` is where it starts or stands; which other fields count depends on ``kind``."""
    id: str
    kind: Literal[storyboard.MARKS]
    at: Px
    style: str = ""                  # empty: its side's, else the first
    via: list[Px] = []               # an arrow's points between at and to; an arc's one bend
    to: Px | None = None
    text: str = ""                   # the label, or a label mark's words
    text_at: Px | None = None        # null: at
    title: str = ""                  # shown on hover
    phases: list[str] = []           # empty: every phase
    size: Literal["small", "large"] = "small"
    r: Number | None = None          # a ring's radius in px
    count: int = 1
    dashed: bool = False
    unit: str | None = None          # a unit placed on the map: a units mark with unit and side
    symbol: str | None = None        # without a unit: the kind of unit, a key of modkit.ops.operation.symbols.ICONS
    side: Side | None = None


class Page(_Model):
    """What the authoring page shows that no other field holds."""
    eyebrow: str = ""
    chips: list[tuple[str, str]] = []
    footer: list[str] = []
    sides: dict[Side, str] = {"player": "player", "enemy": "enemy"}      # the style each side is drawn in
    map: dict[str, JsonValue] = {}   # keys of the storyboard's map, over what the document gives
    stock_zones: bool = False        # also draw the stock layout's own zones
    sections: list[dict[str, JsonValue]] = []


class Implementation(_Model):
    """How the design becomes a mod: ``recipe`` is the document's own flow, forces and deck; ``code`` a Python package
    over modkit.ops in the Operation's folder, ``code/<package>/`` (``code_package``)."""
    kind: Literal["recipe", "code"] = "recipe"
    package: str = ""
    content: str = ""


# --------------------------------------------------------------------------- advice

def mark_points(mark: MarkDef) -> Iterator[tuple[Px, tuple[str | int, ...]]]:
    """Every place of the mark itself, with its field. Its label's place may well lie outside the cut."""
    yield mark.at, ("at",)
    if mark.kind in ("arrow", "arc"):
        yield from ((p, ("via", n)) for n, p in enumerate(mark.via))
        if mark.to is not None:
            yield mark.to, ("to",)


def unfinished(mark: MarkDef) -> tuple[str, str] | None:
    """(what it lacks, the field), or None for a mark that can be drawn."""
    if mark.kind in ("arrow", "arc") and mark.to is None:
        return "it has no end", "to"
    if mark.kind == "arc" and len(mark.via) != 1:
        return "an arc needs one point in via, its bend", "via"
    if mark.kind == "ring" and not (mark.r and mark.r > 0):
        return "a ring needs a radius r above 0", "r"
    if mark.kind == "units" and not 1 <= mark.count <= 60:
        return "the count goes from 1 to 60", "count"
    if mark.kind == "label" and not mark.text.strip():
        return "a label needs a text", "text"
    return None


def started(doc: Any) -> bool:
    return bool(doc.phases or doc.objectives or doc.endings or doc.marks)


def _twice(id_: str, field: str, rows: Sequence[Any]) -> Iterator[Fault]:
    seen: set[str] = set()
    for k, row in enumerate(rows):
        if row.id in seen:
            yield id_, f"id {row.id!r} is used twice", (field, k, "id")
        seen.add(row.id)


def faults(doc: Any, box: Sequence[float] | None) -> list[Fault]:
    """What the design still lacks, or says against itself. ``box`` is the map's cut, or the whole map, in px (None:
    unknown). Nothing for a design that is not started."""
    if not started(doc):
        return []
    phases = {p.id for p in doc.phases}
    out: list[Fault] = []

    def unknown_phases(id_: str, field: str, k: int, row: Any) -> None:
        out.extend((id_, f"{row.id}: there is no phase {p!r}", (field, k, "phases", n))
                   for n, p in enumerate(row.phases) if p not in phases)

    out += _twice("design-phases", "phases", doc.phases)
    for k, p in enumerate(doc.phases):
        name = p.name or p.id
        if not p.ends_when.strip():
            out.append(("design-phases", f"{name}: say when it ends", ("phases", k, "ends_when")))
        if not p.deadline.strip():
            out.append(("design-phases", f"{name} could hang: give it a deadline or a timer, so that it ends even if "
                                         "the player does nothing", ("phases", k, "deadline")))
    if doc.start_phase and doc.start_phase not in phases:
        out.append(("design-phases", f"the start phase {doc.start_phase!r} is not one of the phases",
                    ("start_phase",)))
    out += _twice("design-objectives", "objectives", doc.objectives)
    for k, o in enumerate(doc.objectives):
        unknown_phases("design-objectives", "objectives", k, o)
    out += _twice("design-marks", "marks", doc.marks)
    for k, m in enumerate(doc.marks):
        unknown_phases("design-marks", "marks", k, m)
        if m.style and m.style not in doc.styles:
            out.append(("design-marks", f"{m.id}: there is no style {m.style!r}", ("marks", k, "style")))
        if m.symbol is not None and m.symbol not in symbols.ICONS:
            out.append(("design-marks", f"{m.id}: there is no symbol {m.symbol!r}", ("marks", k, "symbol")))
        if (m.unit or m.symbol) is not None and m.side is None:
            out.append(("design-marks", f"{m.id}: say whose the unit is, player or enemy", ("marks", k, "side")))
        if lack := unfinished(m):
            out.append(("design-marks", f"{m.id}: {lack[0]}", ("marks", k, lack[1])))
        if box:
            out += [("design-marks", f"{m.id} lies outside the map or its cut", ("marks", k, *field))
                    for (x, y), field in mark_points(m) if not (box[0] <= x <= box[2] and box[1] <= y <= box[3])]
    out += _twice("design-endings", "endings", doc.endings)
    kinds = {e.kind for e in doc.endings}
    out += [("design-endings", f"no ending is a {kind}", ("endings",)) for kind in ("win", "loss") if kind not in kinds]
    return out
