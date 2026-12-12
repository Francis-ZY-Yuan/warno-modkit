"""An operation document compiled into ``modkit.ops``: its content and profile, its checks and its build.

``to_content`` and ``to_profile`` make the same objects the Python examples make by hand, on the same template
(``modkit.ops.profile.SURVIVORS``), so ``modkit.ops.build`` and its gates run unchanged. ``check`` says what is wrong
with a document, each finding with the JSON pointer of the field it is about where one is known, then runs the gates
a build runs before it writes anything. The packs' read-back (gate 6) only a build can run.
"""
from __future__ import annotations

import contextlib
import functools
import io
import math
import os
import re
import threading
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from pydantic import ValidationError

from modkit.core import gamebuild, ndfbin, paths, trad
from modkit.core.gates import check as require
from modkit.core.glossary import stock_dictionaries
from modkit.core.models import LANGS, Point, Texts
from modkit.core.names import unit_path
from modkit.core.ndfbin import Value
from modkit.ops import build as ops_build
from modkit.ops import gates
from modkit.ops.bricks import (
    g_cmp, g_dialog, g_end_game, g_hint, g_seq, g_simul, g_start_timer, g_until, g_wait, g_zone_owner,
)
from modkit.ops.forces import formation
from modkit.ops.graph import Node
from modkit.ops.leveldesign import LD_FILE, ZONE_FILES, LdItem, derived_menu_order
from modkit.ops.maps import CUT_SHAPE_SOURCES, Cut, StockMap, camera_look_gate
from modkit.ops.mission import Lane, Leg, Wave, script_frame, wave
from modkit.ops.models import AssetRule, CampRow, ForceRow
from modkit.ops.profile import SURVIVORS, SURVIVORS_PLAYER_DECK, Content, ExtraGate, OpProfile, extracted
from modkit.ops.rekey import ScalarEdit
from modkit.ops.script import BRICK_DEFAULT, BRICK_FORCE_HIDE, PRODUCTION_DECK, deploy_phase, hold_script
from modkit.ops.shapes import (
    GE, HINT_S, LE, MAJOR_VICTORY, PACT_ALLIANCE, TRANSPORTER_SHAPE, Beat, Ctx, Minimap, add_card, beat_hint,
    camp_nodes, objective, setdeck_block,
)
from modkit.ops.zones import point_in_polygon, polygon_centroid
from modkit.studio.opdoc import (
    BEAT_KINDS, CAMP_SUFFIXES, DIALOG_DICT, DICTIONARIES, LOC_DICT, MENU_DICT, MENU_SUFFIXES, RECIPES, Card, Force,
    HintParams, HoldParams, OpDoc, WaveParams, pointer, stock_maps,
)
from modkit.studio.stock import setup_problem

# --------------------------------------------------------------------------- what every studio Operation shares

# The template's four camps, in CampList order, with a NATO player on a stock NATO deck; the other camps keep the
# template's decks. A camp's CampList index is also the Camp of the units that stand in it from the start.
PLAYER_DECK = "OP_BASE_BB_Player"
NATO = (("AllianceStyle", 0x02, 3),)
PACT = (("Alliance", 0x03, 1), ("AllianceStyle", 0x02, 4), ("Nationalite", 0x02, 1))
CAMP_ROWS = (CampRow("joueur", NATO, PLAYER_DECK), CampRow("Allie", NATO, "OP_NORTH_SURV_BEL"),
             CampRow("ordinateur_DDR", PACT, "OP_NORTH_SURV_DDR"), CampRow("ordinateur_SOV", PACT, "OP_NORTH_SURV_SOV"))
SIDES = {"player": "joueur", "ally": "Allie", "enemy": "ordinateur_SOV"}
CAMP_INDEX = {side: [row.name for row in CAMP_ROWS].index(camp) for side, camp in SIDES.items()}

ASSET_RULES = (
    AssetRule(f"PC/Texture/{SURVIVORS.source}/MapPackAssets/Textures/*.tgv", "copy", "menu pictures"),
    AssetRule("*", "drop", "the template's own texts, voices, portraits and videos; not referenced"),
)
SHAPE_SOURCES = {
    "GDScript": ("scenarios/challenge_*/NDF/Scenarios/challenge_*/GDScript.txn",),
    LD_FILE: ("scenarios/challenge_*/out/LevelDesign.ndfbin", "kreide_op/*/out/LevelDesign.ndfbin"),
    **{inner: (f"scenarios/*/{inner}", f"kreide_op/*/{inner}") for inner in ZONE_FILES.values()},
    **CUT_SHAPE_SOURCES,
}
START_DELAY_S = 1.0         # before Main runs
REFRESH_S = 2.0             # how often bought units join the player's group
BOARD_S = 60.0              # a wave's riflemen get this long to board
UNIT_SPACING_PX = 8.0       # between units that start at one point
MAX_START_UNITS = 200       # a typing slip ("count": 4000) is reported, not laid out


@dataclass(frozen=True)
class Check:
    """One finding: `id` names the check, `where` the JSON pointer of the field it is about (None: the whole)."""
    id: str
    ok: bool
    message: str
    where: str | None = None


@dataclass(frozen=True)
class BuildResult:
    """A build's outcome: where it wrote and its log, which names the failure of a failed one."""
    ok: bool
    out_dir: str
    log: list[str]


# --------------------------------------------------------------------------- names

def _map(doc: OpDoc) -> StockMap:
    known = stock_maps()
    require(doc.map.stock in known, f"unknown map {doc.map.stock!r} (known: {', '.join(sorted(known))})")
    return known[doc.map.stock]


def _namespace(doc: OpDoc) -> str:
    return doc.identity.namespace or f"warno-studio-{doc.identity.mod_folder.lower()}"


def _token(doc: OpDoc, suffix: str) -> str:
    return f"{doc.identity.prefix}_{suffix}"


def _point_items(doc: OpDoc) -> dict[str, str]:
    """Point id -> its LevelDesign item's name."""
    return {p.id: p.item or f"{doc.identity.prefix.upper()}_{p.id}" for p in doc.points}


def _force_items(doc: OpDoc, side: str) -> list[tuple[int, Force, str]]:
    """(row, force, item name) of each unit standing in `side` from the start."""
    out = []
    for row, force in enumerate(getattr(doc.forces, side)):
        base = force.item or f"{doc.identity.prefix.upper()}_{side.title()}{row + 1}"
        out += [(row, force, base if n == 0 else f"{base}_{n + 1}") for n in range(force.count)]
    return out


def _zone_item(doc: OpDoc, zone_id: str) -> str:
    return f"{doc.identity.prefix.upper()}_Zone_{zone_id}"


# --------------------------------------------------------------------------- the content

def _items(doc: OpDoc) -> tuple[LdItem, ...]:
    on = _map(doc)
    minimap = Minimap(on, {p.id: Point(*p.at) for p in doc.points})
    names = _point_items(doc)
    items = [minimap.item("Tags", names[p.id], p.id, "Name") for p in doc.points]
    for side in ("player", "enemy"):
        camp, at_point = CAMP_INDEX[side], defaultdict(list)
        for _, force, name in _force_items(doc, side):
            at_point[force.spawn].append((force, name))
        for spawn, units in at_point.items():
            spots = formation(minimap.at(spawn, f"{side} force"), len(units), UNIT_SPACING_PX,
                              math.ceil(math.sqrt(len(units))))
            items += [minimap.item(f"Camp_{camp}", name, spot, "Spawn", unit=force.unit, camp=camp,
                                   experience=force.xp or None)
                      for (force, name), spot in zip(units, spots, strict=True)]
    for z in doc.zones:
        ring = [on.px_to_world(Point(*p)) for p in z.ring]
        ring = tuple(ring if ring[0] == ring[-1] else [*ring, ring[0]])
        name, centre = _zone_item(doc, z.id), polygon_centroid(list(ring))
        if z.kind == "deploy":
            items.append(LdItem("DeploymentZone", name, *centre, "DeploymentZone", polygon=ring,
                                alliance=1 if z.side == "enemy" else None))
        else:
            items.append(LdItem("CommandPoints", name, *centre, "CommandPoints", polygon=ring, points=z.points))
    if doc.deck:
        items += on.player_arrivals(doc.identity.prefix.upper())
    return tuple(items)


def _wave_rows(p: WaveParams) -> tuple[ForceRow, ...]:
    """The wave's rows; a carrier that no row lists is added, one for each unit it carries: boarding needs it there."""
    rows = [ForceRow(u.unit, u.count, u.transport) for u in p.units]
    listed, carriers = {r.unit for r in rows}, defaultdict(int)
    for r in rows:
        if r.transport and r.transport not in listed:
            carriers[r.transport] += r.count
    return (*rows, *(ForceRow(unit, n) for unit, n in carriers.items()))


def _beat(doc: OpDoc, index: int) -> Callable[[Ctx], Node]:
    """The action of beat `index`, without its wait."""
    beat, names = doc.flow.beats[index], _point_items(doc)
    require(beat.kind in BEAT_KINDS, f"beat {beat.id}: unknown kind {beat.kind!r}")
    p = BEAT_KINDS[beat.kind].model_validate(beat.params)
    if isinstance(p, HintParams):
        return lambda ctx: g_simul([g_hint(p.text, HINT_S, "shint")])
    stops = [names[r] for r in p.route or [doc.flow.params["hold_at"]]]
    legs = (*(Leg(stop, float(p.leg_timeout_s)) for stop in stops[:-1]), Leg(stops[-1], None))

    def build(ctx: Ctx) -> Node:
        action = wave(ctx, Wave(index + 1, 0, "lane", _wave_rows(p)), {"lane": Lane(names[p.spawn], legs)},
                      side=p.side, prefix=f"{doc.identity.prefix}_wave", board_s=BOARD_S)
        return beat_hint(p.hint, action) if p.hint else action
    return build


def _script(doc: OpDoc, items: Sequence[LdItem], tpl: ndfbin.NdfBin) -> tuple[list[Node], list[Node]]:
    """The `hold` recipe: ``modkit.ops.script.hold_script``, or, with cards in the deck, the same mission inside
    ``modkit.ops.mission.script_frame``, which has the deployment phase hold_script lacks."""
    p = HoldParams.model_validate(doc.flow.params)
    folder = f"$/GDScript/{doc.identity.prefix.upper()}"
    tokens = dict(zip([row.name for row in CAMP_ROWS], (_token(doc, s) for s in CAMP_SUFFIXES), strict=True))
    ctx = Ctx(camp_nodes(CAMP_ROWS, tokens), SIDES, "player", items, doc.identity.scenario, _namespace(doc), folder)
    intro = p.intro or _token(doc, "intro")
    text, label = p.objective or _token(doc, "obj"), p.objective_label or _token(doc, "objl")
    hold_at = ctx.tag(_point_items(doc)[p.hold_at])
    beats = [Beat(float(b.at_s), b.label or b.id, _beat(doc, k)) for k, b in enumerate(doc.flow.beats)]
    owned = {side: [ctx.tag(_zone_item(doc, z.id)) for z in doc.zones if z.kind == "command" and z.side == side]
             for side in ("player", "enemy")}

    if not doc.deck:
        parallel = [g_seq([g_wait(b.t), b.build(ctx)]) for b in beats]
        return hold_script(
            tpl, SURVIVORS.objects, folder=folder, camps=list(ctx.camps.values()),
            setup=[*setdeck_block(ctx.camps, CAMP_ROWS),
                   *(g_zone_owner(ctx.camp(side), zones) for side, zones in owned.items() if zones)],
            tags=ctx.tags, player_tags=[ctx.tag(it.name) for it in items if it.addon == "Spawn" and not it.camp],
            hold_at=hold_at, hold_s=p.hold_s, intro=intro, objective=(text, label), start_delay_s=START_DELAY_S,
            parallel=parallel, variables=list(ctx.variables.values()), prod_menu_switch=BRICK_FORCE_HIDE)

    group = ctx.group("Groupe_Joueur")

    def hold(ctx: Ctx) -> Node:
        timer = ctx.timer("HoldTimer", p.hold_s)
        return g_seq([
            g_until(g_cmp(group, 1, GE)), g_start_timer(timer),
            objective(text, label, g_cmp(timer, op=LE), hold_at, timers=[timer], fail=g_cmp(group),
                      reussi=g_seq([g_end_game(MAJOR_VICTORY)]),
                      echec=g_seq([g_end_game(MAJOR_VICTORY, PACT_ALLIANCE)]))])

    def cards(ctx: Ctx) -> Node:
        return g_seq([add_card(ctx, c.unit, c.count, c.transport, c.xp or None) for c in doc.deck])

    deploy = deploy_phase(tpl, SURVIVORS.objects, ctx.camp("player"), group, owned["player"], points=p.start_points,
                          income=p.income, hint=None, refresh_export=f"{folder}/JoueurRefresh", refresh_s=REFRESH_S,
                          production_type=PRODUCTION_DECK)   # the view added cards show in [[add-unit-to-deck]]
    load = [Beat(None, "deck", cards)]
    if owned["enemy"]:
        load.append(Beat(None, "zones", lambda ctx: g_seq([g_zone_owner(ctx.camp("enemy"), owned["enemy"])])))
    return script_frame(tpl, SURVIVORS.objects, ctx, deploy, [*load, Beat(0.0, "hold", hold), *beats],
                        camp_rows=CAMP_ROWS, folder=folder, start_delay_s=START_DELAY_S,
                        prod_menu_switch=BRICK_DEFAULT, opening=(g_dialog(intro),))


def to_content(doc: OpDoc) -> Content:
    """The document as a ``modkit.ops`` content. Give it a document ``check_document`` passes: a broken one raises."""
    require(doc.flow.recipe in RECIPES, f"unknown recipe {doc.flow.recipe!r}")
    items, identity = _items(doc), doc.identity
    order = identity.menu_order
    if order is None:
        order = derived_menu_order(identity.scenario, _namespace(doc))
    return Content(
        identity.name, items, functools.partial(_script, doc, items),
        {name: {token: Texts.model_validate(texts) for token, texts in tokens.items()}
         for name, tokens in doc.texts.items()},
        (_token(doc, "name"), _token(doc, "cname")), scenario=identity.scenario, mod_name=identity.mod_folder,
        menu_renames={f"{SURVIVORS.token_prefix}{s}": _token(doc, s) for s in MENU_SUFFIXES},
        scalar_edits=(ScalarEdit("MapConfiguration", "TChallengeMapInfo", "OrderToChainMission",
                                 Value(0x03, SURVIVORS.menu_order), Value(0x03, order)),
                      ScalarEdit("MapConfiguration", "TChallengeMapInfo", "Duration", Value(0x02, 3), Value(0x02, 1))),
        extra_shapes=(TRANSPORTER_SHAPE,) if any(c.transport for c in doc.deck) else (),
        prod_menu_switch=BRICK_DEFAULT if doc.deck else BRICK_FORCE_HIDE)


def to_profile(doc: OpDoc) -> OpProfile:
    """The build profile of the document: the template moved onto its map, under its GUID namespace."""
    on = _map(doc)
    cut = Cut(on, doc.map.cut) if doc.map.cut is not None else None
    layout = tuple(CUT_SHAPE_SOURCES)     # the playable zone and the AI grid: a cut generates its own
    copies = tuple(dict.fromkeys((*on.copies, *layout)))
    return OpProfile(
        template=SURVIVORS, guid_namespace=_namespace(doc), map_strings={"_3x3_Railway": on.name},
        map_trans={"Railway": on.env_settings}, map_details=on.details,
        map_copies=tuple(c for c in copies if c not in layout) if cut else copies, ground_z=on.ground_z,
        scalar_edits=(), deck_swap={SURVIVORS_PLAYER_DECK: PLAYER_DECK}, dictionaries=DICTIONARIES,
        asset_rules=ASSET_RULES, import_rule="trie", shape_sources=SHAPE_SOURCES, player_camp=SIDES["player"],
        enemy_camp=SIDES["enemy"], end_exports=(), build_root=os.path.abspath(paths.build_root()), dumps=True,
        extra_items=(cut.items,) if cut else (),
        extra_gates=(ExtraGate("units", gates.unit_gate), ExtraGate("menu-order", gates.menu_order_gate),
                     ExtraGate("camera-looks", camera_look_gate(on)),
                     ExtraGate("zone-layout", gates.zone_layout_gate), *((cut.gate(),) if cut else ())))


# --------------------------------------------------------------------------- the document's own checks

class _Findings(list[Check]):
    def add(self, id_: str, message: str, *where: str | int) -> None:
        self.append(Check(id_, False, message, pointer(*where)))


_ID = re.compile(r"[A-Za-z][A-Za-z0-9_]*")


def _check_identity(doc: OpDoc, out: _Findings) -> None:
    i = doc.identity
    for field, pattern, rule in (
            ("name", r".*\S.*", "must not be empty"),
            ("scenario", r"challenge_[A-Za-z0-9_]+", "must be challenge_ and then letters, digits or _"),
            ("mod_folder", r"[A-Za-z][A-Za-z0-9_]*", "must be letters, digits or _, a letter first"),
            ("prefix", r"[a-z][a-z0-9]{0,2}", "must be one to three lower-case letters or digits, a letter first "
                                              "(a token holds ten characters)")):
        if not re.fullmatch(pattern, getattr(i, field)):
            out.add("identity", f"{field} {getattr(i, field)!r} {rule}", "identity", field)
    if i.scenario == SURVIVORS.source:
        out.add("identity", f"scenario {i.scenario} is a stock Operation's", "identity", "scenario")
    if i.namespace is not None and not i.namespace.strip():
        out.add("identity", "namespace must not be empty (null derives one)", "identity", "namespace")
    if i.menu_order is not None and not 0 < i.menu_order < 2 ** 32:
        out.add("identity", "menu_order must be a positive 32-bit number", "identity", "menu_order")


def _check_map(doc: OpDoc, out: _Findings) -> StockMap | None:
    on = stock_maps().get(doc.map.stock)
    if on is None:
        out.add("map", f"unknown map {doc.map.stock!r} (known: {', '.join(sorted(stock_maps()))})", "map", "stock")
    elif doc.map.cut is not None:
        (x0, y0, x1, y1), (w, h) = doc.map.cut, on.minimap_px
        if not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h):
            out.add("map", f"the cut must be x0, y0, x1, y1 inside the map's {w} x {h} px", "map", "cut")
    return on


def _check_places(doc: OpDoc, on: StockMap | None, out: _Findings) -> None:
    box = doc.map.cut or (0, 0, *(on.minimap_px if on else (math.inf, math.inf)))

    def inside(p: Sequence[float]) -> bool:
        return box[0] <= p[0] <= box[2] and box[1] <= p[1] <= box[3]

    for kind, rows in (("points", doc.points), ("zones", doc.zones)):
        seen = set()
        for k, row in enumerate(rows):
            if not _ID.fullmatch(row.id):
                out.add(kind, f"id {row.id!r} must be letters, digits or _, a letter first", kind, k, "id")
            if row.id in seen:
                out.add(kind, f"id {row.id} is used twice", kind, k, "id")
            seen.add(row.id)
    for k, p in enumerate(doc.points):
        if not inside(p.at):
            out.add("points", f"{p.id} lies off the map or its cut", "points", k, "at")
    for k, z in enumerate(doc.zones):
        ring = z.ring[:-1] if len(z.ring) > 1 and z.ring[0] == z.ring[-1] else z.ring
        area = sum(ax * by - bx * ay for (ax, ay), (bx, by) in zip(ring, [*ring[1:], *ring[:1]], strict=True))
        if len(set(ring)) < 3 or not area:
            out.add("zones", f"{z.id}: a ring needs three or more points around an area", "zones", k, "ring")
        elif not all(inside(p) for p in ring):
            out.add("zones", f"{z.id} leaves the map or its cut", "zones", k, "ring")
        elif not point_in_polygon(*polygon_centroid([*ring, ring[0]]), [*ring, ring[0]]):
            out.add("zones", f"{z.id}: the ring's centre lies outside it; draw it less bent", "zones", k, "ring")
        if z.kind == "command" and z.points < 1:
            out.add("zones", f"{z.id}: a command zone is worth 1 point or more", "zones", k, "points")


def _check_card(id_: str, card: Card, out: _Findings, *where: str | int) -> None:
    for field in ("unit", "transport"):
        unit = getattr(card, field)
        if unit is not None and not re.fullmatch(r"\w+", unit, re.ASCII):
            out.add(id_, f"{unit!r} is not a unit id", *where, field)
    if card.count < 1:
        out.add(id_, f"{card.unit}: the count must be 1 or more", *where, "count")
    if not 0 <= card.xp <= 3:
        out.add(id_, f"{card.unit}: experience goes from 0 to 3", *where, "xp")


def _check_forces(doc: OpDoc, known: set[str], out: _Findings) -> None:
    total = 0
    for side in ("player", "enemy"):
        for k, force in enumerate(getattr(doc.forces, side)):
            where = ("forces", side, k)
            _check_card("forces", force, out, *where)
            total += max(force.count, 0)
            if force.spawn not in known:
                out.add("forces", f"{force.unit}: unknown point {force.spawn!r}", *where, "spawn")
            if force.transport is not None:
                out.add("forces", f"{force.unit}: a starting unit stands on its own; give its carrier a row",
                        *where, "transport")
    if not doc.forces.player and not doc.deck:
        out.add("forces", "the player has no unit and no deck", "forces", "player")
    if total > MAX_START_UNITS:
        out.add("forces", f"{total} starting units; the most is {MAX_START_UNITS}", "forces")
    else:
        _check_items(doc, out)


def _check_items(doc: OpDoc, out: _Findings) -> None:
    """Every map item has a name of its own: the names a document gives, and the derived ones."""
    names = [(p.item or _point_items(doc)[p.id], ("points", k)) for k, p in enumerate(doc.points)]
    names += [(n, ("forces", side, row)) for side in ("player", "enemy") for row, _, n in _force_items(doc, side)]
    names += [(_zone_item(doc, z.id), ("zones", k)) for k, z in enumerate(doc.zones)]
    if doc.deck and (on := stock_maps().get(doc.map.stock)):
        names += [(it.name, ("identity", "prefix")) for it in on.player_arrivals(doc.identity.prefix.upper())]
    seen: set[str] = set()
    for name, where in names:
        if name in seen:
            out.add("items", f"two map items are named {name}", *where)
        if not _ID.fullmatch(name):
            out.add("items", f"item name {name!r} must be letters, digits or _, a letter first", *where)
        seen.add(name)


def _check_deck(doc: OpDoc, out: _Findings) -> None:
    for k, card in enumerate(doc.deck):
        _check_card("deck", card, out, "deck", k)
    deploys = any(z.kind == "deploy" and z.side == "player" for z in doc.zones)
    if doc.deck and not deploys:
        out.add("deck", "a deck needs a player deploy zone to deploy in", "deck")
    if deploys and not doc.deck:
        out.add("deck", "the player has a deploy zone but no deck to deploy", "deck")


def _params[T: (HoldParams, WaveParams, HintParams)](model: type[T], params: dict, out: _Findings,
                                                     *where: str | int) -> T | None:
    """`params` as `model`, or None with a finding per fault."""
    try:
        return model.model_validate(params)
    except ValidationError as exc:
        for e in exc.errors():
            out.add("flow", f"{'.'.join(map(str, e['loc']))}: {e['msg']}", *where, *e["loc"])
        return None


def _check_flow(doc: OpDoc, known: set[str], out: _Findings) -> None:
    def point(id_: str, *where: str | int) -> None:
        if id_ not in known:
            out.add("flow", f"unknown point {id_!r}", *where)

    def token(dictionary: str, value: str | None, *where: str | int) -> None:
        if value is not None and value not in doc.texts.get(dictionary, {}):
            out.add("flow", f"token {value!r} has no text in {dictionary}", *where)

    if doc.flow.recipe not in RECIPES:
        out.add("flow", f"unknown recipe {doc.flow.recipe!r} (known: {', '.join(RECIPES)})", "flow", "recipe")
    elif p := _params(RECIPES[doc.flow.recipe], doc.flow.params, out, "flow", "params"):
        point(p.hold_at, "flow", "params", "hold_at")
        token(DIALOG_DICT, p.intro, "flow", "params", "intro")
        token(LOC_DICT, p.objective, "flow", "params", "objective")
        token(LOC_DICT, p.objective_label, "flow", "params", "objective_label")
    seen: set[str] = set()
    for k, beat in enumerate(doc.flow.beats):
        where = ("flow", "beats", k)
        if beat.id in seen:
            out.add("flow", f"beat id {beat.id} is used twice", *where, "id")
        seen.add(beat.id)
        if beat.at_s < 0:
            out.add("flow", f"beat {beat.id} starts before the battle", *where, "at_s")
        if beat.kind not in BEAT_KINDS:
            out.add("flow", f"unknown beat kind {beat.kind!r} (known: {', '.join(BEAT_KINDS)})", *where, "kind")
            continue
        p = _params(BEAT_KINDS[beat.kind], beat.params, out, *where, "params")
        if isinstance(p, WaveParams):
            point(p.spawn, *where, "params", "spawn")
            for n, stop in enumerate(p.route):
                point(stop, *where, "params", "route", n)
            token(LOC_DICT, p.hint, *where, "params", "hint")
        elif isinstance(p, HintParams):
            token(LOC_DICT, p.text, *where, "params", "text")


def _needed_tokens(doc: OpDoc) -> dict[str, list[str]]:
    """Dictionary -> the tokens this document's build reads from it under their default names."""
    given = doc.flow.params
    return {MENU_DICT: [_token(doc, s) for s in MENU_SUFFIXES],
            DIALOG_DICT: [] if given.get("intro") else [_token(doc, "intro")],
            LOC_DICT: [*(_token(doc, s) for s in CAMP_SUFFIXES),
                       *(_token(doc, s) for s, param in (("obj", "objective"), ("objl", "objective_label"))
                         if not given.get(param))]}


def _check_texts(doc: OpDoc, out: _Findings) -> None:
    for name in doc.texts:
        if name not in DICTIONARIES:
            out.add("texts", f"unknown dictionary {name!r} (an Operation ships {', '.join(DICTIONARIES)})",
                    "texts", name)
    for name, needed in _needed_tokens(doc).items():
        for token in needed:
            if token not in doc.texts.get(name, {}):
                out.add("texts", f"{name} needs a text for {token}", "texts", *([name] if name in doc.texts else []))
    for name, tokens in doc.texts.items():
        for token, texts in tokens.items():
            where = ("texts", name, token)
            try:
                trad.token_key(token)
            except trad.TradError as exc:
                out.add("texts", str(exc), *where)
            if not texts.get("US", "").strip():
                out.add("texts", f"{token} has no US text", *where, *(["US"] if "US" in texts else []))
            for lang in texts:
                if lang not in LANGS:
                    out.add("texts", f"{token}: unknown language {lang!r} (known: {', '.join(LANGS)})", *where, lang)


_PASSED = {"identity": "the identity is well formed", "map": "the map is known", "points": "every point is on the map",
           "zones": "every zone is a ring on the map", "forces": "every starting unit has its place",
           "items": "every map item has its own name", "deck": "the deck and the deploy zone agree",
           "flow": "the recipe and its beats are complete", "texts": "every needed text has its US text"}


def check_document(doc: OpDoc) -> list[Check]:
    """The checks that need no stock data: one passing ``Check`` per subject, or one per fault."""
    out, known = _Findings(), {p.id for p in doc.points}
    _check_identity(doc, out)
    _check_places(doc, _check_map(doc, out), out)
    _check_forces(doc, known, out)
    _check_deck(doc, out)
    _check_flow(doc, known, out)
    _check_texts(doc, out)
    return [c for id_, passed in _PASSED.items()
            for c in ([bad for bad in out if bad.id == id_] or [Check(id_, True, passed)])]


# --------------------------------------------------------------------------- the gates

def _named_units(doc: OpDoc) -> Iterable[tuple[str, tuple[str | int, ...]]]:
    """(unit id, the parts of its pointer) of every unit the document names."""
    rows: list = [(card, ("deck", k)) for k, card in enumerate(doc.deck)]
    rows += [(f, ("forces", side, k)) for side in ("player", "enemy") for k, f in enumerate(getattr(doc.forces, side))]
    for k, beat in enumerate(doc.flow.beats):
        if beat.kind == "wave":
            rows += [(u, ("flow", "beats", k, "params", "units", n))
                     for n, u in enumerate(WaveParams.model_validate(beat.params).units)]
    for row, where in rows:
        yield row.unit, (*where, "unit")
        if row.transport:
            yield row.transport, (*where, "transport")


def _check_units(doc: OpDoc) -> list[Check]:
    known = gates.unit_database()
    return [Check("unit-ids", False, f"{unit} is not a unit of the game", pointer(*where))
            for unit, where in _named_units(doc) if unit_path(unit) not in known] \
        or [Check("unit-ids", True, "every unit exists in the game")]


def check(doc: OpDoc) -> list[Check]:
    """Everything wrong with `doc`: its own checks, and once those pass, the gates a build runs before it writes
    (``modkit.ops.build``: gates 1 to 5), each as one ``Check``. One gate's failure does not stop the next. Without
    stock data the gates are one failing ``setup`` check. ``game-build`` says when the installed build is one the
    toolkit was not verified on; it passes, as the build driver's warning does."""
    out = check_document(doc)
    if problem := setup_problem():
        return [*out, Check("setup", False, problem)]
    if any(not c.ok for c in out):
        return [*out, Check("gates", False, "not run: the gates run once the document's own checks pass")]
    out.append(Check("game-build", True, gamebuild.build_warning() or "no warning for the installed game build"))

    def gate[T](id_: str, run: Callable[[], T]) -> T | None:
        """`run`'s result, its report a passing Check; None and a failing one when it fails as a build would."""
        try:
            result = run()
        except ops_build.FAILURES as exc:
            out.append(Check(id_, False, str(exc)))
            return None
        report = result if isinstance(result, str) else "; ".join(result) if isinstance(result, list) else "passed"
        out.append(Check(id_, True, report))
        return result

    try:
        out += _check_units(doc)
        if os.path.isdir(extracted(f"scenarios/{doc.identity.scenario}")):
            out.append(Check("stock-scenario", False, f"{doc.identity.scenario} is a stock Operation's scenario id",
                             pointer("identity", "scenario")))
        content, profile = to_content(doc), to_profile(doc)
    except ops_build.FAILURES as exc:
        return [*out, Check("compile", False, str(exc))]
    gate("strings", lambda: gates.check_strings(content.name, content.strings, profile.dictionaries,
                                                content.menu_tokens, stock_dictionaries))
    plan = gate("plan", lambda: ops_build.plan(profile, content))
    if plan is None:
        return out
    gate("generated", lambda: ops_build.check_generated(profile, content, plan.items))
    gate("script", lambda: ops_build.check_script(profile, content, plan))
    gate("dump-diff", lambda: ops_build.check_dump_rows(profile, content, plan.items))
    gate("package", lambda: f"{gates.check_package(plan.items, content.scenario)} entries, no Gameplay file")
    gate("definition", lambda: ops_build.check_definition(profile, content, plan.items))
    return out


# --------------------------------------------------------------------------- the build

_BUILDING = threading.Lock()   # the build driver reports on stdout, which is the process's: one build at a time


def build(doc: OpDoc, out_dir: str | os.PathLike[str]) -> BuildResult:
    """``modkit.ops.build`` of the document into `out_dir`, every gate included; a bad document gives a failed result,
    not an exception. A rebuild clears its previous output only under ``paths.build_root()``, and is refused
    elsewhere."""
    out_dir = os.path.abspath(out_dir)
    bad = [c for c in check_document(doc) if not c.ok]
    if problem := setup_problem():
        bad.append(Check("setup", False, problem))
    if bad:
        return BuildResult(False, out_dir, [f"FAILED: {c.id}: {c.message}" + (f" ({c.where})" if c.where else "")
                                            for c in bad])
    log = io.StringIO()
    with _BUILDING, contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
        code = ops_build.run(lambda: to_profile(doc), lambda: to_content(doc), out_dir)
    return BuildResult(code == 0, out_dir, log.getvalue().splitlines())
