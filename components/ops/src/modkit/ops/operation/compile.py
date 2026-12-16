"""An operation document compiled into ``modkit.ops``: its content and profile, its checks and its build.

``to_content`` and ``to_profile`` make the same objects the Python examples make by hand, on the same template
(``modkit.ops.profile.SURVIVORS``), so ``modkit.ops.build`` and its gates run unchanged. ``check`` says what is wrong
with a document, each finding with the JSON pointer of the field it is about where one is known, then runs the gates
a build runs before it writes anything. The packs' read-back (gate 6) only a build can run.
"""
from __future__ import annotations

import contextlib
import dataclasses
import functools
import io
import keyword
import math
import os
import re
import sys
import threading
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from pydantic import ValidationError

from modkit.core import gamebuild, ndfbin, paths, trad
from modkit.core.gates import CheckError
from modkit.core.gates import check as require
from modkit.core.glossary import stock_dictionaries
from modkit.core.models import LANGS, Box, Point, Texts
from modkit.core.names import unit_path
from modkit.core.ndfbin import Value
from modkit.ops import build as ops_build
from modkit.ops import gates
from modkit.ops.bricks import (
    g_cmp, g_dialog, g_end_game, g_hint, g_seq, g_simul, g_start_timer, g_until, g_wait, g_zone_owner,
)
from modkit.ops.forces import DeckPage, Platoon, formation
from modkit.ops.graph import Node
from modkit.ops.leveldesign import LdItem, derived_deck_identifier, derived_menu_order
from modkit.ops.maps import CUT_SHAPE_SOURCES, Cut, StockMap, camera_look_gate
from modkit.ops.mission import Lane, Leg, Wave, script_frame, wave
from modkit.ops import units as ops_units
from modkit.ops.models import AssetRule, ForceRow, Result, result
from modkit.ops.profile import (
    CLONE_SHAPE_SOURCES, DECK_LISTS, DECK_PAGE_DICT, DECK_PLATOON_DICT, NATO_PLAYER_CAMP_ROWS, NATO_PLAYER_DECK_SWAP,
    SURVIVORS, SURVIVORS_MENU_PICTURES, Content, ExtraGate, OpProfile, extracted, no_template_name,
)
from modkit.ops.rekey import ScalarEdit
from modkit.ops.script import BRICK_FORCE_HIDE, deploy_phase, hold_script
from modkit.ops.shapes import (
    DECK_SHAPE_SOURCES, GE, HINT_S, LE, MAJOR_VICTORY, PACT_ALLIANCE, Beat, Ctx, Minimap, beat_hint, camp_nodes,
    objective, player_deck, setdeck_block, with_deck,
)
from modkit.ops.zones import point_in_polygon, polygon_centroid
from modkit.ops.operation import design, page as design_page, texts as text_check
from modkit.ops.operation.doc import (
    BEAT_KINDS, CAMP_SUFFIXES, DEFAULT_PAGE, DIALOG_DICT, DICTIONARIES, LOC_DICT, MENU_DICT, MENU_SUFFIXES, RECIPES, Card,
    DeckCard, Force, HintParams, HoldParams, OpDoc, WaveParams, WaveUnit, pointer, stock_map, stock_maps,
)
from modkit.ops.operation.setup import setup_problem

# --------------------------------------------------------------------------- what every studio Operation shares

# The template's four camps, in CampList order, with a NATO player on a stock NATO deck (modkit.ops.profile's
# NATO_PLAYER_CAMP_ROWS, as the examples' on Geisa); the other camps keep the template's decks. A camp's CampList index
# is also the Camp of the units that stand in it from the start.
CAMP_ROWS = NATO_PLAYER_CAMP_ROWS
SIDES = {"player": "joueur", "ally": "Allie", "enemy": "ordinateur_SOV"}
CAMP_INDEX = {side: [row.name for row in CAMP_ROWS].index(camp) for side, camp in SIDES.items()}

# A recipe's own asset rules, on purpose shorter than the examples' (modkit.ops.profile.clone_asset_rules): the menu
# pictures copied, everything else dropped under one reason, since a recipe names no token prefix of its texts.
ASSET_RULES = (
    AssetRule(SURVIVORS_MENU_PICTURES, "copy", "menu pictures"),
    AssetRule("*", "drop", "the template's own texts, voices, portraits and videos; not referenced"),
)
SHAPE_SOURCES = {**CLONE_SHAPE_SOURCES, **CUT_SHAPE_SOURCES}
# The Operation's own deck [[op-exported-deck]]: of the stock player deck's division and under its name (a token of the
# game's UNITS list), its page and platoon names in two dictionaries of the Operation's own, appended to the game's
# lists [[deck-names-from-op-dictionaries]] (modkit.ops.profile.DECK_LISTS).
DECK_DIVISION = "Descriptor_Deck_Division_US_3rd_Arm_challenge"
DECK_NAME = "XIGLNUDIWS"
PAGE_DICT, PLATOON_DICT = DECK_PAGE_DICT, DECK_PLATOON_DICT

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
    """A build's outcome: where it wrote and its log, which names the failure of a failed one; ``rows``, the same as
    data (``modkit.ops.build``'s results, ``{id, ok, message}``)."""
    ok: bool
    out_dir: str
    log: list[str]
    game_build: str | None = None    # the game build a good build is for
    rows: list[Result] = dataclasses.field(default_factory=list)


# --------------------------------------------------------------------------- names

def _map(doc: OpDoc) -> StockMap:
    """The stock layout the document plays on (doc.stock_map); an unknown map or layout fails."""
    try:
        return stock_map(doc.map)
    except KeyError as exc:
        raise CheckError(exc.args[0]) from None


def _known(doc: OpDoc) -> StockMap | None:
    """The stock layout the document plays on, or None for an unknown map or layout (_check_map says which)."""
    try:
        return stock_map(doc.map)
    except KeyError:
        return None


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


def group_rules() -> gates.DeckRules | None:
    """A Challenge deck's group rules (pages, platoons a page, cards a platoon) as the game's deck file gives them, read
    as the decks gate reads them (gates.stock_decks); None without the stock data, where the document's deck limits
    are left to that gate: without it, the setup check fails and nothing builds."""
    try:
        return gates.stock_decks().rules
    except ops_build.FAILURES:
        return None


def _packs() -> int:
    """The cards a platoon holds (group_rules), for a build: without the stock data it raises, as the build would."""
    return gates.stock_decks().rules.packs


def _deck_layout(doc: OpDoc, packs: int) -> dict[str, list[list[DeckCard]]]:
    """Page name -> its platoons, each up to `packs` cards (group_rules); a page's cards of one key are one card."""
    pages: dict[str, dict[tuple, DeckCard]] = {}
    for card in doc.deck:
        page, key = pages.setdefault(card.page.strip() or DEFAULT_PAGE, {}), (card.unit, card.transport, card.xp)
        count = card.count + (page[key].count if key in page else 0)
        page[key] = card.model_copy(update={"count": count})
    return {name: [list(cards.values())[k:k + packs] for k in range(0, len(cards), packs)]
            for name, cards in pages.items()}


def _deck_pages(doc: OpDoc) -> tuple[DeckPage, ...]:
    return tuple(DeckPage(_token(doc, f"pg{p + 1}"), tuple(
        Platoon(_token(doc, f"pl{k + 1}"), tuple(ForceRow(c.unit, c.count, c.transport, xp=c.xp) for c in cards))
        for k, cards in enumerate(platoons))) for p, platoons in enumerate(_deck_layout(doc, _packs()).values()))


def _deck_texts(doc: OpDoc) -> dict[str, dict[str, Texts]]:
    """The dictionaries of the deck's page and platoon names."""
    layout = _deck_layout(doc, _packs())
    most = max(map(len, layout.values()))
    return {PAGE_DICT: {_token(doc, f"pg{p + 1}"): Texts(US=name) for p, name in enumerate(layout)},
            PLATOON_DICT: {_token(doc, f"pl{k + 1}"): Texts(US=f"Platoon {k + 1}") for k in range(most)}}


def _deck_id(doc: OpDoc) -> str:
    return derived_deck_identifier(doc.identity.scenario, _namespace(doc), doc.identity.prefix.upper(), "Player")


def _arrivals(doc: OpDoc) -> list[LdItem]:
    """Where bought units come in, with a deck: the document's entries, else the map's own."""
    on, prefix = _map(doc), doc.identity.prefix.upper()
    if not doc.deck:
        return []
    if not doc.arrivals:
        return on.player_arrivals(prefix)
    return [Minimap(on, {}).arrival_item(ranking, f"{prefix}_Entry_{a.id}", Point(*a.start), Point(*a.end), addon)
            for a in doc.arrivals
            for ranking, addon in [("ReinforcementLocations", "ReinforcementLocation") if a.kind == "land"
                                   else ("AerialCorridors", "AerialCorridor")]]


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
    return (*items, *_arrivals(doc))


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
    camp_rows = with_deck(CAMP_ROWS, SIDES["player"], _deck_id(doc)) if doc.deck else CAMP_ROWS
    ctx = Ctx(camp_nodes(camp_rows, tokens), SIDES, "player", items, doc.identity.scenario, _namespace(doc), folder)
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
            setup=[*setdeck_block(ctx.camps, camp_rows),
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

    deploy = deploy_phase(tpl, SURVIVORS.objects, ctx.camp("player"), group, owned["player"], points=p.start_points,
                          income=p.income, hint=p.deploy_hint, refresh_export=f"{folder}/JoueurRefresh",
                          refresh_s=REFRESH_S)
    if owned["enemy"]:
        deploy = dataclasses.replace(deploy, setup=(*deploy.setup, g_zone_owner(ctx.camp("enemy"), owned["enemy"])))
    roots, exports = script_frame(tpl, SURVIVORS.objects, ctx, deploy, [Beat(0.0, "hold", hold), *beats],
                                  camp_rows=camp_rows, folder=folder, start_delay_s=START_DELAY_S,
                                  prod_menu_switch=BRICK_FORCE_HIDE, opening=(g_dialog(intro),))
    return roots, [*exports, player_deck(f"{folder}/PlayerDeck", _deck_id(doc), DECK_NAME, DECK_DIVISION,
                                         _deck_pages(doc))]


def to_content(doc: OpDoc) -> Content:
    """The document as a ``modkit.ops`` content. Give it a document ``check_document`` passes: a broken one raises."""
    require(doc.flow.recipe in RECIPES, f"unknown recipe {doc.flow.recipe!r}")
    items, identity = _items(doc), doc.identity
    order = identity.menu_order
    if order is None:
        order = derived_menu_order(identity.scenario, _namespace(doc))
    return Content(
        identity.name, items, functools.partial(_script, doc, items),
        {**{name: {token: Texts.model_validate(texts) for token, texts in tokens.items()}
            for name, tokens in doc.texts.items()}, **(_deck_texts(doc) if doc.deck else {})},
        (_token(doc, "name"), _token(doc, "cname")), scenario=identity.scenario, mod_name=identity.mod_folder,
        menu_renames={f"{SURVIVORS.token_prefix}{s}": _token(doc, s) for s in MENU_SUFFIXES},
        scalar_edits=(ScalarEdit("MapConfiguration", "TChallengeMapInfo", "OrderToChainMission",
                                 Value(0x03, SURVIVORS.menu_order), Value(0x03, order)),
                      ScalarEdit("MapConfiguration", "TChallengeMapInfo", "Duration", Value(0x02, 3), Value(0x02, 1))),
        list_tokens={"UNITS": (DECK_NAME,)} if doc.deck else {})


def to_profile(doc: OpDoc, mod_id: int = 0) -> OpProfile:
    """The build profile of the document: the template moved onto its map, under its GUID namespace, with the Steam
    Workshop ID `mod_id` for Config.ini (0 before the first upload; the Studio reads it from the Operation's
    ``workshop/item.toml``). Its extra gates are the examples' (Open Door's, Twin Strike's) but the end funnel and the
    fire range, which a recipe has nothing for, and with the camera looks: the unit database, no leftover template
    name, the menu order, the zone layout, and the AI grid, stock's rule on a whole map (gates.grid_gate, the map's
    own grid) or the cut's own gate."""
    on = _map(doc)
    cut = Cut(on, doc.map.cut) if doc.map.cut is not None else None
    layout = tuple(CUT_SHAPE_SOURCES)     # the playable zone and the AI grid: a cut generates its own
    shapes = {**SHAPE_SOURCES, "GDScript": (*SHAPE_SOURCES["GDScript"], *(DECK_SHAPE_SOURCES if doc.deck else ()))}
    copies = tuple(dict.fromkeys((*on.copies, *layout)))
    return OpProfile(
        template=SURVIVORS, guid_namespace=_namespace(doc), map_strings={"_3x3_Railway": on.name},
        map_trans={"Railway": on.env_settings}, map_details=on.details,
        map_copies=tuple(c for c in copies if c not in layout) if cut else copies, ground_z=on.ground_z,
        scalar_edits=(), deck_swap=NATO_PLAYER_DECK_SWAP,   # the menu's deck stays a stock one
        dictionaries=(*DICTIONARIES, *(DECK_LISTS if doc.deck else ())), dictionary_lists=DECK_LISTS if doc.deck else {},
        asset_rules=ASSET_RULES, import_rule="trie", shape_sources=shapes, player_camp=SIDES["player"],
        enemy_camp=SIDES["enemy"], end_exports=(), build_root=os.path.abspath(paths.build_root()), dumps=True,
        mod_id=mod_id, extra_items=(cut.items,) if cut else (),
        extra_gates=(ExtraGate("units", gates.unit_gate), no_template_name(SURVIVORS),
                     ExtraGate("menu-order", gates.menu_order_gate), ExtraGate("camera-looks", camera_look_gate(on)),
                     ExtraGate("zone-layout", gates.zone_layout_gate),
                     cut.gate() if cut else ExtraGate("grid", gates.grid_gate)))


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
    try:
        on = stock_map(doc.map)
    except KeyError as exc:
        out.add("map", exc.args[0], "map", "stock" if doc.map.stock not in stock_maps() else "layout")
        return None
    if doc.map.cut is not None:
        (x0, y0, x1, y1), (w, h) = doc.map.cut, on.minimap_px
        if not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h):
            out.add("map", f"the cut must be x0, y0, x1, y1 inside the map's {w} x {h} px", "map", "cut")
    return on


def _check_places(doc: OpDoc, on: StockMap | None, out: _Findings) -> None:
    box = doc.map.cut or (0, 0, *(on.minimap_px if on else (math.inf, math.inf)))

    def inside(p: Sequence[float]) -> bool:
        return box[0] <= p[0] <= box[2] and box[1] <= p[1] <= box[3]

    for kind, rows in (("points", doc.points), ("zones", doc.zones), ("arrivals", doc.arrivals)):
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
    for k, a in enumerate(doc.arrivals):
        for field in ("start", "end"):
            if not inside(getattr(a, field)):
                out.add("arrivals", f"{a.id}: its {field} lies off the map or its cut", "arrivals", k, field)
        if a.start == a.end:
            out.add("arrivals", f"{a.id} starts where it ends", "arrivals", k, "end")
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
    if _known(doc) is not None:
        names += [(it.name, ("arrivals", k) if doc.arrivals else ("identity", "prefix"))
                  for k, it in enumerate(_arrivals(doc))]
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
    if rules := group_rules():
        layout = _deck_layout(doc, rules.packs)
        if len(layout) > rules.pages:
            out.add("deck", f"the deck has {len(layout)} pages; the game allows {rules.pages}", "deck")
        for name, platoons in layout.items():
            if len(platoons) > rules.platoons:
                out.add("deck", f"page {name!r} holds {sum(map(len, platoons))} kinds of card; the most is "
                                f"{rules.platoons * rules.packs}: move some to another page", "deck")
    zones = [z for z in doc.zones if z.kind == "deploy" and z.side == "player"]
    if not doc.deck:
        if zones:
            out.add("deck", "the player has a deployment zone but no deck: add cards, or remove the zone", "deck")
        if doc.arrivals:
            out.add("arrivals", "arrivals are for bought units, and there is no deck to buy from", "arrivals")
        return
    if not zones:
        out.add("deck", "a deck needs a player deployment zone: add a zone of kind deploy, side player", "zones")
    if _known(doc) is not None:
        _check_arrivals(doc, [[*z.ring, z.ring[0]] for z in zones if z.ring], out)


def _check_arrivals(doc: OpDoc, zones: list[list], out: _Findings) -> None:
    """With a deck, bought units need a land and an air entry, each ending in a player deployment zone."""
    entries, on = _arrivals(doc), _map(doc)
    for addon, what in (("ReinforcementLocation", "land"), ("AerialCorridor", "air")):
        if not any(it.addon == addon for it in entries):
            own = "" if doc.arrivals else f" ({doc.map.stock} has none of its own)"
            out.add("arrivals", f"a deck needs an arrival of kind {what}, where bought units come in{own}", "arrivals")
    for k, it in enumerate(entries if zones else []):
        x, y = on.world_to_px(it.end)
        if any(point_in_polygon(x, y, ring) for ring in zones):
            continue
        if doc.arrivals:
            out.add("arrivals", f"{doc.arrivals[k].id}: its end must lie in a player deployment zone, or what comes "
                                f"that way never arrives", "arrivals", k, "end")
        else:
            out.add("arrivals", f"the map's own entry ends at ({x:.0f}, {y:.0f}), outside every player deployment zone: "
                                f"stretch a zone over it, or give arrivals of your own", "arrivals")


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
        token(LOC_DICT, p.deploy_hint, "flow", "params", "deploy_hint")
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
           "items": "every map item has its own name", "deck": "the deck and the deployment zone agree",
           "arrivals": "bought units have a way in",
           "flow": "the recipe and its beats are complete", "texts": "every needed text has its US text"}
_CODE_CHECKS = ("identity", "map", "points", "zones")     # what a document says of an Operation written as code
CODE_ELSEWHERE = "an Operation written as code is built by the Build tab, which runs its package in a process of its own"


def package_problem(package: str) -> str | None:
    """Why ``package`` cannot be the name of an Operation's package."""
    if not package:
        return "name the Operation's package in implementation.package"
    if not (package.isascii() and package.isidentifier()) or keyword.iskeyword(package):
        return f"{package!r} is not a Python package name"
    if package in sys.stdlib_module_names or package == "modkit":
        return f"{package!r} is the name of a module the build itself uses: choose another"
    return None


def check_document(doc: OpDoc) -> list[Check]:
    """The checks that need no stock data: one passing ``Check`` per subject, or one per fault. With an
    Operation written as code the recipe's fields are not looked at; whether its package is there, the build says."""
    out, known = _Findings(), {p.id for p in doc.points}
    _check_identity(doc, out)
    _check_places(doc, _check_map(doc, out), out)
    _check_forces(doc, known, out)
    _check_deck(doc, out)
    _check_flow(doc, known, out)
    _check_texts(doc, out)
    code = doc.implementation.kind == "code"
    found = [c for id_, passed in _PASSED.items() if not code or id_ in _CODE_CHECKS
             for c in ([bad for bad in out if bad.id == id_] or [Check(id_, True, passed)])]
    if code:
        bad = package_problem(doc.implementation.package)
        found.append(Check("implementation", not bad, bad or "the package has a name",
                           pointer("implementation", "package") if bad else None))
    return found


def _is_token(token: str) -> bool:
    try:
        trad.token_key(token)
    except trad.TradError:
        return False
    return True


def _advise_texts(doc: OpDoc) -> list[Check]:
    """What gate 1 would say of the document's texts (``texts``), each at its token. Only advice with an Operation
    written as code, whose mod has the package's own texts."""
    out = []
    for name, tokens in doc.texts.items():
        for token, texts in tokens.items():
            if texts.get("US", "").strip() and set(texts) <= set(LANGS) and _is_token(token):     # else check_document says it
                out += [Check(f"{design.ADVICE}texts", False, line, pointer("texts", name, token))
                        for line in text_check.faults({name: {token: Texts.model_validate(texts)}})]
    return out


def check_design(doc: OpDoc) -> list[Check]:
    """The design's checks: one per fault, each id starting with ``design.ADVICE``, or one that passes."""
    on = _known(doc)
    out = [Check(id_, False, message, pointer(*where))
           for id_, message, where in design.faults(doc, doc.map.cut or ((0, 0, *on.minimap_px) if on else None))]
    if on and (problem := design_page.problem(doc)):
        out.append(Check(f"{design.ADVICE}page", False, f"no authoring page can be made: {problem}"))
    if doc.implementation.kind == "code":       # a recipe's texts go through the gate itself
        out += _advise_texts(doc)
    return out or [Check("design", True, "the design holds together" if design.started(doc)
                         else "no phase, objective, ending or mark is written down yet")]


# --------------------------------------------------------------------------- the gates

def _unit_rows(doc: OpDoc) -> Iterable[tuple[Card | WaveUnit, tuple[str | int, ...]]]:
    """(row, the parts of its pointer) of every row of units in the document; a wave whose params do not read is left
    to the document's own checks."""
    rows: list = [(card, ("deck", k)) for k, card in enumerate(doc.deck)]
    rows += [(f, ("forces", side, k)) for side in ("player", "enemy") for k, f in enumerate(getattr(doc.forces, side))]
    for k, beat in enumerate(doc.flow.beats):
        if beat.kind == "wave" and (p := _params(WaveParams, beat.params, _Findings())):
            rows += [(u, ("flow", "beats", k, "params", "units", n)) for n, u in enumerate(p.units)]
    return rows


type NearestCut = Callable[[str, Sequence[float], str | None], Sequence[float] | None]


def stock_unit_ids() -> tuple[str, ...]:
    """Every unit of the installed game's unit database, by the id a document names it with, sorted
    (``modkit.ops.units.unit_ids``)."""
    return ops_units.unit_ids()


def _check_units(doc: OpDoc, unit_ids: Callable[[], Iterable[str]]) -> list[Check]:
    """Every unit the document names is in the game's unit database (as ``unit_ids`` reads it), and every transport of a
    deck card or a wave can carry its unit, by the game's own rule for a deck's packs (``gates.deck_load_violations``)."""
    known, out = set(unit_ids()), _Findings()
    for row, where in _unit_rows(doc):
        unknown = [field for field in ("unit", "transport")
                   if (unit := getattr(row, field)) is not None and unit not in known]
        for field in unknown:
            out.add("unit-ids", f"{getattr(row, field)!r} is not a unit of the game", *where, field)
        if row.transport is not None and not unknown and where[0] != "forces":
            pack = gates.DeckPack(unit_path(row.unit), unit_path(row.transport), 0, row.count)
            if gates.deck_load_violations(gates.DeckRead("", None, None, (pack,), ()), gates.stock_carriage()):
                out.add("transports", f"{row.transport} cannot carry {row.unit}", *where, "transport")
    return [c for id_, passed in (("unit-ids", "every unit exists in the game"),
                                  ("transports", "every transport can carry its unit"))
            for c in ([bad for bad in out if bad.id == id_] or [Check(id_, True, passed)])]


def _check_cut(doc: OpDoc, found: Sequence[Check], nearest_cut: NearestCut | None) -> list[Check]:
    """Whether the map can be cut where the document cuts it; nothing for a whole map, or a cut already `found` wrong.
    A wrong cut names the nearest allowed one when ``nearest_cut`` is given."""
    if doc.map.cut is None or any(not c.ok and c.id == "map" for c in found):
        return []
    on, where = _map(doc), pointer("map", "cut")
    try:
        areas, entries = on.ia_grid()
        gates.check_grid_subset(areas, entries, Cut(on, Box(*doc.map.cut)).box(areas), seam=on.grid_seam)
    except CheckError:
        near = nearest_cut(doc.map.stock, doc.map.cut, doc.map.layout) if nearest_cut else None
        return [Check("cut", False, "the map cannot be cut there: a cut runs along the edges of the map's AI tiles, "
                      "and whole tiles fill it" + (f". The nearest that does is {near}" if near else ""), where)]
    except ops_build.FAILURES as exc:
        return [Check("cut", False, str(exc), where)]
    return [Check("cut", True, "the cut follows the map's AI tiles")]


def check(doc: OpDoc, *, unit_ids: Callable[[], Iterable[str]] = stock_unit_ids,
          nearest_cut: NearestCut | None = None) -> list[Check]:
    """Everything wrong with `doc`: its own checks and its units' (``unit-ids``, ``transports``), and once the document's
    own pass, the gates a build runs before it writes
    (``modkit.ops.build``: gates 1 to 5), each as one ``Check``. One gate's failure does not stop the next. Without
    stock data the gates are one failing ``setup`` check. ``game-build`` says when the installed build is one the
    toolkit was not verified on; it passes, as the build driver's warning does. The design's checks come last; a
    build does not wait for them. ``unit_ids`` reads the units of the game (by default ``stock_unit_ids``);
    ``nearest_cut(map, box, layout)`` gives the allowed cut of the map's layout (doc.MapRef) nearest a wrong one, which is
    then named (by default none is)."""
    return [*_check_build(doc, unit_ids, nearest_cut), *check_design(doc)]


def _check_build(doc: OpDoc, unit_ids: Callable[[], Iterable[str]], nearest_cut: NearestCut | None) -> list[Check]:
    out = check_document(doc)
    if problem := setup_problem():
        return [*out, Check("setup", False, problem)]
    out += _check_cut(doc, out, nearest_cut)
    if doc.implementation.kind == "code":     # its gates need the package, which only a build may run
        out.append(Check("game-build", True, gamebuild.build_warning() or "no warning for the installed game build"))
        return out
    sound = all(c.ok for c in out)
    try:
        out += _check_units(doc, unit_ids)
    except ops_build.FAILURES as exc:
        out.append(Check("unit-ids", False, str(exc)))
    if not sound:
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


def build(doc: OpDoc, out_dir: str | os.PathLike[str], mod_id: int = 0) -> BuildResult:
    """``modkit.ops.build`` of the document into `out_dir`, every gate included, its Config.ini's ID the Steam Workshop
    ID `mod_id` (to_profile); a bad document gives a failed result, not an exception. A rebuild clears its previous
    output only under ``paths.build_root()``, and is refused elsewhere. A good build leaves the installed game's build
    number in ``doc.game_build`` (and in the result): the caller saves the document."""
    out_dir = os.path.abspath(out_dir)
    if doc.implementation.kind == "code":
        return BuildResult(False, out_dir, [f"FAILED: {CODE_ELSEWHERE}"], rows=[result(None, False, CODE_ELSEWHERE)])
    bad = [c for c in check_document(doc) if not c.ok]
    if problem := setup_problem():
        bad.append(Check("setup", False, problem))
    if bad:
        return BuildResult(False, out_dir, [f"FAILED: {c.id}: {c.message}" + (f" ({c.where})" if c.where else "")
                                            for c in bad], rows=[result(c.id, False, c.message) for c in bad])
    log, rows = io.StringIO(), []
    with _BUILDING, contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
        code = ops_build.run(lambda: to_profile(doc, mod_id), lambda: to_content(doc), out_dir, rows)
    if code == 0:
        doc.game_build = gamebuild.installed_build()
    return BuildResult(code == 0, out_dir, log.getvalue().splitlines(), doc.game_build if code == 0 else None, rows)
