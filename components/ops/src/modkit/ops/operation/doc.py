"""The operation document (``operation.json``, format 1): its model, its file and its patches.

The model holds the document's shape only, so a half-finished document loads, saves and shows in the app; what is
still wrong with it is ``modkit.ops.operation.compile.check``'s to say. Positions are minimap pixels of the stock map, as
``modkit.ops.maps`` uses.

**The recipe** (``flow.recipe``, its ``flow.params``). ``RECIPES`` maps each name to its parameter model:

* ``hold`` (``HoldParams``): the player holds the point ``hold_at`` for ``hold_s`` seconds and wins; losing every unit
  loses. It shows the dialog token ``intro`` first and the objective tokens ``objective`` and ``objective_label``
  (its ``%1`` is the running clock); left null they are ``<prefix>_intro``, ``<prefix>_obj`` and ``<prefix>_objl``.
  With cards in ``deck`` it opens with a deployment phase: ``start_points`` command points, ``income`` per tick, and
  the Scripting/Localization token ``deploy_hint`` on screen until "Launch battle" (null: none).

**The deck** (``deck``) is the player's whole deck, exported by the Operation itself [[op-exported-deck]]; no stock card
joins it. ``page`` is the name of the buy menu's page a card sits on (empty: ``DEFAULT_PAGE``), pages in the order the
cards first name them. The compiler fills each page's platoons as the game's group rules for a Challenge deck allow,
read from its deck file (``compile.group_rules``; at build 212400 three kinds of card to a platoon and six platoons to
a page, so a page holds 18 kinds, and a deck five pages). Cards of one unit, transport and experience are one count,
whichever page they sit on. A deck needs a player ``deploy`` zone, and no deck means no deployment phase.

**Arrivals** (``arrivals``): where units bought after the launch come in, "land" or "air", from ``start`` to ``end``. Each
``end`` lies in a player ``deploy`` zone [[arrival-end-in-zone]]. Empty, with a deck: the map's own west-edge entries
(Geisa has some, TwinCities none).

**The beats** (``flow.beats``). ``at_s`` counts seconds from the start of the hold (with a deployment phase, from
"Launch battle"). ``BEAT_KINDS`` maps each kind to its parameter model:

* ``wave`` (``WaveParams``): creates ``units`` (rows of unit, count, transport) of ``side`` ("enemy" or "ally") at the
  point ``spawn``, which drive ``route``, a list of points (empty: straight to the recipe's ``hold_at``), fighting on
  the way. Each leg but the last gives up after ``leg_timeout_s``. ``hint`` is a Scripting/Localization token shown as
  the wave appears, or null.
* ``hint`` (``HintParams``): shows the Scripting/Localization token ``text`` as a notice.

**The design** (``brief``, ``phases``, ``start_phase``, ``objectives``, ``endings``, ``difficulty``, ``economy``,
``styles``, ``marks``, ``page``, ``implementation``) is ``modkit.ops.operation.design``'s. With ``implementation.kind`` "code"
the recipe is not used: ``package`` names a Python package in ``code/`` beside the document (``code_package``), and
``content`` a key of its ``CONTENTS`` ("": the only one).

**Beyond the design's format 1**, all optional: ``identity.namespace`` and ``identity.menu_order`` (null: derived),
``deck[].page``, ``zones[].label``, ``arrivals``, ``points[].item`` and ``forces.*[].item`` (the LevelDesign item's name; null: derived from the prefix and the id),
``map.layout``.

**The map's layout** (``map.layout``): the stock layout whose playable zone and AI grid the Operation plays on, whole
or cut (``map.cut``), by its name (``StockMap.layout``). Null is the map's first layout in ``LAYOUTS``, the one every
document made before a map had two plays on (Twin Cities' small ``SM_SU_3x3_TwinCities_03``); ``new`` names the last
(Twin Cities' whole map, ``_3x3_TwinCities_10vs10_CONQ``). ``stock_map`` reads it.
"""
from __future__ import annotations

import copy
import json
import os
import re
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError

from modkit.ops import maps
from modkit.ops.profile import SCENARIO_DICTIONARIES
from modkit.ops.operation.design import (
    STYLES, Brief, DifficultyDef, Economy, EndingDef, Implementation, MarkDef, ObjectiveDef, Page, PhaseDef, Styles,
)

Number = Annotated[int | float, Field(allow_inf_nan=False)]
Px = tuple[Number, Number]

# The dictionaries an Operation ships, and the tokens (after "<prefix>_") every document needs in each.
DICTIONARIES = SCENARIO_DICTIONARIES    # modkit.ops.profile's, which every clone of Survivors packs
MENU_DICT, DIALOG_DICT, LOC_DICT = DICTIONARIES
MENU_SUFFIXES = ("name", "order", "headr", "cname", "recap", "vic", "def")
CAMP_SUFFIXES = ("cnato", "cdecoy", "cddr", "csov")
DEFAULT_PAGE = "Battlegroup"     # the deck page of a card that names none


class PatchError(ValueError):
    """A patch that does not apply, or whose result is not an operation document."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Identity(_Model):
    name: str
    scenario: str
    mod_folder: str
    prefix: str
    namespace: str | None = None     # what GUIDs are derived under; null: from the mod folder
    menu_order: int | None = None    # the Operations menu order; null: derived [[content-identity-unique]]


class MapRef(_Model):
    stock: str
    cut: tuple[Number, Number, Number, Number] | None = None   # x0, y0, x1, y1 on the AI grid's tile edges
    # The stock layout, by StockMap.layout; null (left out of the file, as before layouts were named): the map's first.
    layout: str | None = Field(default=None, exclude_if=lambda v: v is None)


class PointDef(_Model):
    id: str
    at: Px
    label: str = ""
    item: str | None = None


class ZoneDef(_Model):
    id: str
    kind: Literal["deploy", "command"]
    side: Literal["player", "enemy"]
    ring: list[Px]
    points: int = 1                  # a command zone's value
    label: str = ""                  # its name on the map


class Card(_Model):
    unit: str
    count: int = 1
    transport: str | None = None
    xp: int = 0


class DeckCard(Card):
    page: str = ""                   # the buy menu's page, by name


class Arrival(_Model):
    id: str
    kind: Literal["land", "air"]
    start: Px
    end: Px


class Force(Card):
    spawn: str
    item: str | None = None


class Forces(_Model):
    player: list[Force] = []
    enemy: list[Force] = []


class BeatDef(_Model):
    id: str
    kind: str
    at_s: Number
    label: str = ""
    params: dict[str, JsonValue] = {}


class Flow(_Model):
    recipe: str = "hold"
    params: dict[str, JsonValue] = {}
    beats: list[BeatDef] = []


class OpDoc(_Model):
    """The operation document: the design (``modkit.ops.operation.design``) and what implements it."""
    format: Literal[1] = 1
    identity: Identity
    map: MapRef
    points: list[PointDef] = []
    zones: list[ZoneDef] = []
    forces: Forces = Forces()
    deck: list[DeckCard] = []
    arrivals: list[Arrival] = []
    flow: Flow = Flow()
    texts: dict[str, dict[str, dict[str, str]]] = {}
    # The design: modkit.ops.operation.design
    brief: Brief = Brief()
    phases: list[PhaseDef] = []
    start_phase: str = ""            # empty: the first
    objectives: list[ObjectiveDef] = []
    endings: list[EndingDef] = []
    difficulty: list[DifficultyDef] = []
    economy: Economy = Economy()
    styles: Styles = STYLES
    marks: list[MarkDef] = []
    page: Page = Page()
    implementation: Implementation = Implementation()
    game_build: str | None = None    # the game build it was last built for: compile.build sets it


# --------------------------------------------------------------------------- recipe and beat parameters

class HoldParams(_Model):
    hold_at: str
    hold_s: int = Field(gt=0)
    intro: str | None = None
    objective: str | None = None
    objective_label: str | None = None
    start_points: int = Field(default=3000, ge=0)
    income: int = Field(default=150, ge=0)
    deploy_hint: str | None = None


class WaveUnit(_Model):
    unit: str = Field(min_length=1)
    count: int = Field(default=1, ge=1)
    transport: str | None = None


class WaveParams(_Model):
    units: list[WaveUnit] = Field(min_length=1)
    spawn: str
    route: list[str] = []
    side: Literal["enemy", "ally"] = "enemy"
    leg_timeout_s: Number = Field(default=240, gt=0)
    hint: str | None = None


class HintParams(_Model):
    text: str


RECIPES: dict[str, type[HoldParams]] = {"hold": HoldParams}
BEAT_KINDS: dict[str, type[WaveParams] | type[HintParams]] = {"wave": WaveParams, "hint": HintParams}


# --------------------------------------------------------------------------- making, reading, writing

# The layouts of each stock map a document may play on, by the id a document names the map with (its env_settings,
# "Geisa"): the first is the one a document that names no layout plays on, the last the one a new document names.
LAYOUTS: dict[str, tuple[maps.StockMap, ...]] = {
    "Geisa": (maps.GEISA,),
    "TwinCities": (maps.TWIN_CITIES, maps.TWIN_CITIES_10VS10),
}


def stock_maps() -> dict[str, maps.StockMap]:
    """The stock maps a document may name, by the id it names them with ("Geisa"), each as its first layout: the one a
    document that names no layout plays on (``stock_map`` reads a document's own)."""
    return {map_id: layouts[0] for map_id, layouts in LAYOUTS.items()}


def stock_map(ref: MapRef) -> maps.StockMap:
    """The stock layout the document's map `ref` names: its ``layout`` of the map ``stock``, or the map's first when
    it names none. Raises KeyError, its message saying what is known, for an unknown map or layout."""
    layouts = LAYOUTS.get(ref.stock)
    if layouts is None:
        raise KeyError(f"unknown map {ref.stock!r} (known: {', '.join(sorted(LAYOUTS))})")
    if ref.layout is None:
        return layouts[0]
    found = next((m for m in layouts if m.layout == ref.layout), None)
    if found is None:
        raise KeyError(f"unknown layout {ref.layout!r} of the map {ref.stock} "
                       f"(known: {', '.join(m.layout for m in layouts)})")
    return found


def new(name: str, map_id: str) -> OpDoc:
    """A small document that compiles: one tank holding the middle of the map `map_id` for ten minutes, on the map's
    newest layout (the last in LAYOUTS)."""
    known = stock_maps()
    if map_id not in known:
        raise ValueError(f"unknown map {map_id!r} (known: {', '.join(sorted(known))})")
    known_layouts = LAYOUTS[map_id]
    words = re.findall(r"[A-Za-z0-9]+", name)
    folder = "".join(w[0].upper() + w[1:] for w in words) or "Operation"
    folder = folder if folder[0].isalpha() else f"Op{folder}"
    initials = "".join(w[0] for w in words if w[0].isalpha()).lower()
    prefix = (initials if len(initials) > 1 else folder.lower())[:2]
    title = name.strip() or folder
    w, h = known[map_id].minimap_px
    menu = {s: title for s in MENU_SUFFIXES}
    camps = dict(zip(CAMP_SUFFIXES, ("NATO", "NATO allies", "NVA", "Soviet Army"), strict=True))
    loc = {"obj": "PRIMARY: HOLD THE POSITION", "objl": "Hold for %1", **camps}

    def table(texts: dict[str, str]) -> dict[str, dict[str, str]]:
        return {f"{prefix}_{suffix}": {"US": text} for suffix, text in texts.items()}

    return OpDoc(
        identity=Identity(name=title, scenario=f"challenge_{folder}", mod_folder=folder, prefix=prefix),
        map=MapRef(stock=map_id, layout=known_layouts[-1].layout),
        points=[PointDef(id="HOLD", at=(w // 2, h // 2), label="Hold here")],
        forces=Forces(player=[Force(unit="M1A1HA_Abrams_US", spawn="HOLD")]),
        flow=Flow(params={"hold_at": "HOLD", "hold_s": 600}),
        texts={MENU_DICT: table(menu), DIALOG_DICT: table({"intro": "Hold the position for 10 minutes."}),
               LOC_DICT: table(loc)})


def to_json(doc: OpDoc) -> dict:
    """The document as plain JSON data, its keys in the model's order."""
    return doc.model_dump(mode="json")


def load(path: str | os.PathLike[str]) -> OpDoc:
    """The document in the file `path`; raises ``pydantic.ValidationError`` (a ValueError) when it is not one."""
    return OpDoc.model_validate_json(Path(path).read_bytes())


def save(doc: OpDoc, path: str | os.PathLike[str]) -> None:
    """Writes `doc` to `path`: 2-space indent, stable key order, LF. The file is replaced whole, never half-written."""
    path = Path(path)
    text = json.dumps(to_json(doc), ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name, suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


# --------------------------------------------------------------------------- patches (RFC 6902)

def pointer(*parts: str | int) -> str:
    """The JSON pointer (RFC 6901) of `parts`."""
    return "".join("/" + str(p).replace("~", "~0").replace("/", "~1") for p in parts)


def _parts(path: object) -> list[str]:
    if not isinstance(path, str) or (path and not path.startswith("/")):
        raise PatchError(f"path {path!r} is not a JSON pointer")
    if re.search(r"~(?![01])", path):
        raise PatchError(f"path {path!r}: '~' must be written ~0 (and '/' in a key ~1)")
    return [p.replace("~1", "/").replace("~0", "~") for p in path.split("/")[1:]]


def _index(part: str, size: int, path: str) -> int:
    if not re.fullmatch(r"0|[1-9][0-9]*", part) or int(part) >= size:
        raise PatchError(f"path {path!r}: no list entry {part!r}")
    return int(part)


def _apply(data: object, op: object) -> object:
    if not isinstance(op, dict):
        raise PatchError(f"{op!r} is not a patch operation")
    kind, path = op.get("op"), op.get("path")
    if kind not in ("add", "remove", "replace"):
        raise PatchError(f"operation {kind!r} is not supported (add, remove, replace)")
    parts = _parts(path)
    if kind != "remove" and "value" not in op:
        raise PatchError(f"{kind} {path!r} has no value")
    value = copy.deepcopy(op.get("value"))
    if not parts:
        if kind == "remove":
            raise PatchError("the whole document cannot be removed")
        return value
    at = data
    for part in parts[:-1]:
        if isinstance(at, list):
            at = at[_index(part, len(at), path)]
        elif isinstance(at, dict) and part in at:
            at = at[part]
        else:
            raise PatchError(f"path {path!r}: nothing at {part!r}")
    last = parts[-1]
    if isinstance(at, list):
        if kind == "add":
            at.insert(len(at) if last == "-" else _index(last, len(at) + 1, path), value)
        elif kind == "replace":
            at[_index(last, len(at), path)] = value
        else:
            del at[_index(last, len(at), path)]
    elif isinstance(at, dict):
        if kind != "add" and last not in at:
            raise PatchError(f"path {path!r}: nothing at {last!r}")
        if kind == "remove":
            del at[last]
        else:
            at[last] = value
    else:
        raise PatchError(f"path {path!r}: nothing can be at {last!r}")
    return data


def apply_patch(doc: OpDoc, patch: Sequence[dict]) -> OpDoc:
    """`doc` with the RFC 6902 `patch` applied (add, remove, replace), all of it or nothing; `doc` itself is left as it
    is. Raises ``PatchError`` for an operation that does not apply or a result that is not a document."""
    if not isinstance(patch, (list, tuple)):
        raise PatchError("a patch is a list of operations")
    data: object = to_json(doc)
    for op in patch:
        data = _apply(data, op)
    try:
        return OpDoc.model_validate(data)
    except ValidationError as exc:
        raise PatchError("; ".join(f"{pointer(*e['loc'])}: {e['msg']}" for e in exc.errors())) from None
