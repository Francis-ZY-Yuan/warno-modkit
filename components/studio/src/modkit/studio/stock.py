"""What the app shows of the game, read from the modder's own install and extraction: the maps, their pictures and the
units, with their names and pictures. Nothing here is shipped; only the units' pictures are kept, in the modder's data
folder.
"""
from __future__ import annotations

import collections
import functools
import itertools
import os
import re
import tempfile
import threading
import zipfile
from collections.abc import Callable, Container, Iterable, Sequence
from pathlib import Path
from typing import NamedTuple

from modkit.core import edat, gamebuild, paths, tgv, trad
from modkit.core.gates import CheckError
from modkit.core.models import Box
from modkit.ops import LIST_DICS, gates
from modkit.ops.graph import decode
from modkit.ops.maps import Cut, StockMap
from modkit.ops.profile import extracted
from modkit.ops.zones import area_bbox
from modkit.studio import symbols
from modkit.studio.opdoc import stock_maps

PICTURES = ("Preview", "Minimap")
LANG = "US"   # the language of the units' names, as the game's dictionaries name it
# In the unit archive:
BUTTON_TEXTURES = "GameData/Generated/UserInterface/Textures/ButtonTexturesUnites.ndf"
DIVISIONS = "GameData/Generated/Gameplay/Decks/Divisions.ndf"
DIVISION_RULES = "GameData/Generated/Gameplay/Decks/DivisionRules.ndf"
COUNTRIES = "GameData/Generated/UserInterface/UISpecificCountriesInfos.ndf"
MENU_DIC = "localisation/Localisation/Localisation/Core/INTERFACE_OUTGAME-{lang}.dic"   # it names the countries
# The game's own categories (a unit's Factory, the rows of its deck screen), in the order shown -> (id, name).
CATEGORIES = {"Logistic": ("logistics", "Logistics"), "Recons": ("recon", "Recon"), "Infantry": ("infantry", "Infantry"),
              "Tanks": ("tanks", "Tanks"), "Art": ("artillery", "Artillery"), "DCA": ("anti_air", "Anti-air"),
              "Helis": ("helicopters", "Helicopters"), "Planes": ("aircraft", "Aircraft")}
NO_DIVISION = "none"   # the `division` filter for the units that no division fields


def setup_problem() -> str | None:
    """Why the gates and the pictures cannot be read here, or None when the extraction and the install are there."""
    try:
        for root, what in ((paths.extracted_root(), "stock extraction"), (paths.game_dir(), "WARNO game")):
            if not root.is_dir():
                return f"The {what} folder that is configured does not exist. Run the warno-setup skill."
    except paths.NotConfigured as exc:
        return str(exc)
    return None


def status() -> dict:
    """``{configured, game_build, verified, message, verified_builds, install: {found, build}}``: whether the extraction
    and the install are there, the installed build, and the builds the toolkit was verified on."""
    problem, build = setup_problem(), gamebuild.installed_build()
    return {"configured": problem is None, "game_build": build, "verified": build in gamebuild.VERIFIED_BUILDS,
            "message": problem or gamebuild.build_warning() or "ready",
            "verified_builds": list(gamebuild.VERIFIED_BUILDS), "install": {"found": _install_found(), "build": build}}


def _install_found() -> bool:
    try:
        return paths.game_dir().is_dir()
    except paths.NotConfigured:
        return False


def warm() -> None:
    """Survey the stock files now, which the unit chooser and the gates otherwise do at the first use; the results are
    kept for the life of the process."""
    if setup_problem() is None:
        units(limit=1)
        gates.stock_classes()
        gates.stock_decks()
        for map_id in stock_maps():
            cuts(map_id)


def maps() -> list[dict]:
    """``[{id, size: [w, h], playable: [[x, y], ...]}]`` in minimap px, the playable ring open; the ring is empty when
    the extraction does not hold the map."""
    out = []
    for map_id, on in sorted(stock_maps().items()):
        try:
            ring = [[round(v, 2) for v in on.world_to_px(p)] for p in on.playable_polygon()[:-1]]
        except (paths.NotConfigured, OSError):
            ring = []
        out.append({"id": map_id, "size": list(on.minimap_px), "playable": ring})
    return out


def cuts(map_id: str) -> list[list[float]]:
    """Every box a document may cut the map to, ``[x0, y0, x1, y1]`` in minimap px, the largest first. A cut's edges lie
    on edges of the map's AI tiles, and the tiles inside it cover it exactly [[ai-grid-tiles-playable-zone]]: few boxes
    do, so an editor moves a dragged box onto the nearest of these (``nearest_cut``). Raises KeyError for an unknown
    map, ``paths.NotConfigured`` or OSError when the extraction lacks it."""
    return [list(box) for box in _cuts(stock_maps()[map_id])]


@functools.cache
def _cuts(on: StockMap) -> tuple[tuple[float, float, float, float], ...]:
    areas, entries = on.ia_grid()
    boxes = [area_bbox(a) for a in areas]
    xs = gates.seam_edges([e for b in boxes for e in b[0::2]], (), on.grid_seam)
    ys = gates.seam_edges([e for b in boxes for e in b[1::2]], (), on.grid_seam)
    tiles = [(xs[b[0]], ys[b[1]], xs[b[2]], ys[b[3]]) for b in boxes]
    variants = [collections.defaultdict(set), collections.defaultdict(set)]   # the tiles' own edges one edge stands for
    for axis, edges in enumerate((xs, ys)):
        for own, edge in edges.items():
            variants[axis][edge].add(own)
    found = set()
    for x0, y0, _, _ in tiles:                          # a box starts at a tile's corner and ends at another's
        inner = [t for t in tiles if t[0] >= x0 and t[1] >= y0]
        for _, _, x1, y1 in tiles:
            if x1 <= x0 or y1 <= y0 or (x0, y0, x1, y1) in found:
                continue
            covered = sum((t[2] - t[0]) * (t[3] - t[1]) for t in inner if t[2] <= x1 and t[3] <= y1)
            if covered == (x1 - x0) * (y1 - y0):
                found.add((x0, y0, x1, y1))
    out = []
    for box in found:
        # Across a seam the tiles' own edges differ a little, and only some choices of them hold every tile.
        for own in itertools.product(*(sorted(variants[n % 2][edge]) for n, edge in enumerate(box))):
            px = tuple(round(v / on.world_per_px, 4) for v in own)   # finer than the 1 world unit between two edges
            try:                                            # the build's own rule has the last word
                gates.check_grid_subset(areas, entries, Cut(on, Box(*px)).box(areas), seam=on.grid_seam)
            except CheckError:
                continue
            out.append(px)
            break
    return tuple(sorted(out, key=lambda b: ((b[0] - b[2]) * (b[3] - b[1]), b)))


def nearest_cut(map_id: str, box: Sequence[float]) -> list[float] | None:
    """The allowed cut whose edges lie nearest `box`'s: the one whose farthest edge moves least."""
    return min(cuts(map_id), key=lambda c: max(abs(a - b) for a, b in zip(c, box, strict=True)), default=None)


def map_picture(map_id: str, kind: str = "Preview") -> bytes:
    """The map's `kind` picture ("Preview", twice the minimap's size, or "Minimap") as a PNG. Raises KeyError for an
    unknown map or kind, ``paths.NotConfigured`` or OSError when the extraction lacks it."""
    if kind not in PICTURES:
        raise KeyError(kind)
    path = extracted(stock_maps()[map_id].picture(kind))
    return _png(path, os.stat(path).st_mtime_ns)


@functools.lru_cache(maxsize=4)
def _png(path: str, _mtime: int) -> bytes:
    header, pixels = tgv.read_tgv(path)
    with tempfile.TemporaryDirectory(prefix="modkit-studio-") as folder:   # core's PNG writer writes files only
        png = os.path.join(folder, "map.png")
        tgv.write_png(png, header.width, header.height, tgv.drop_alpha(pixels), channels=3)
        with open(png, "rb") as fh:
            return fh.read()


@functools.lru_cache(maxsize=1)
def _unit_ids(archive: str, _mtime: int) -> tuple[str, ...]:
    prefix = f"{gates.UNIT_PREFIX}Descriptor_Unit_"
    return tuple(sorted(unit.removeprefix(prefix) for unit in gates.unit_database(archive)))


def unit_ids() -> tuple[str, ...]:
    """Every unit of the game's unit database, by the id a document names it with, sorted."""
    archive = os.path.join(str(paths.game_dir()), *gates.UNIT_ARCHIVE.split("/"))
    return _unit_ids(archive, os.stat(archive).st_mtime_ns)


class Unit(NamedTuple):
    """What the game's unit database says of a unit."""
    side: str            # "NATO" or "PACT"
    kind: str            # symbols.KINDS
    symbol: str          # a key of symbols.ICONS
    name_token: str      # its name in the game's UNITS dictionary
    picture: str         # the path of its card's picture, as the game's texture bank names it
    nation: str          # its MotherCountry, "US"
    category: str        # an id of CATEGORIES, "" for a Factory that is not there
    cost: int | None     # its price in command points
    command: bool        # it has the commander module: the zone capture counts it [[zone-capture-command-units]]
    carries: bool        # it has the transporter module: it carries troops


@functools.lru_cache(maxsize=1)
def _units(archive: str, _mtime: int) -> dict[str, Unit]:
    """Every unit of the unit database `archive`, by id."""
    def field(pattern: str, text: str) -> str:
        found = re.search(pattern, text)
        return found[1] if found else ""

    with zipfile.ZipFile(archive) as z:
        texts = [z.read(name).decode("utf-8", "replace") for name in gates.UNIT_DATABASE]
        bank = z.read(BUTTON_TEXTURES).decode("utf-8", "replace")
    pictures = dict(re.findall(r'\("(\w+)", MAP \[\( ~/ComponentState/Normal, TUIResourceTexture\( FileName = "([^"]+)"',
                               bank))
    out = {}
    for unit, body in re.findall(r"^export Descriptor_Unit_(\w+) is TEntityDescriptor\b(.*?)(?=^export |\Z)",
                                 "\n".join(texts), re.M | re.S):
        kind, symbol = symbols.KINDS.get(field(r"ETypeStrategicDetailedCount/(\w+)", body), symbols.BUILDING)
        if field(r"UnitRole\s*=\s*'(\w+)'", body) == "uav":
            kind, symbol = symbols.DRONE
        out[unit] = Unit(field(r"TWargameCoalition/(\w+)", body), kind, symbol,
                         field(r"NameToken\s*=\s*'(\w+)'", body),
                         pictures.get(field(r"ButtonTexture\s*=\s*'(\w+)'", body), ""),
                         field(r"MotherCountry\s*=\s*'(\w+)'", body),
                         CATEGORIES.get(field(r"FactoryType\s*=\s*Factory/(\w+)", body), ("", ""))[0],
                         int(cost) if (cost := field(r"Resource_CommandPoints,\s*(\d+)", body)) else None,
                         gates.COMMANDER_MODULE in body, "TTransporterModuleDescriptor" in body)
    return out


def _archive() -> tuple[str, int]:
    archive = os.path.join(str(paths.game_dir()), *gates.UNIT_ARCHIVE.split("/"))
    return archive, os.stat(archive).st_mtime_ns


_READING = threading.Lock()   # the page asks for units many times while the first answer is still being read


def _database() -> dict[str, Unit]:
    with _READING:
        return _units(*_archive())


class Division(NamedTuple):
    """A division the modder can build a deck of."""
    name_token: str                                   # its name in the game's UNITS dictionary
    side: str
    nation: str
    fields: dict[str, tuple[int | None, int | None]]  # unit -> (cards, units per card); (None, None): only as a transport


@functools.lru_cache(maxsize=1)
def _divisions(archive: str, _mtime: int) -> tuple[dict[str, Division], dict[str, tuple[str, str]]]:
    """(the divisions of the game's deck screen by id, in its order; each country's (name token, side) by code). The
    database also holds the campaigns' divisions, which are not tagged DEFAULT and are left out."""
    with zipfile.ZipFile(archive) as z:
        heads, rules, countries = (z.read(n).decode("utf-8", "replace") for n in (DIVISIONS, DIVISION_RULES, COUNTRIES))
    by_rule = dict(gates.top_blocks(rules))
    found = []
    for _, body in gates.top_blocks(heads):
        value = dict(re.findall(r"""^\s*(\w+)\s*=\s*['"]?([^'"\s]+)""", body, re.M))
        if not re.search(r"DivisionTags\s*=\s*\[[^\]]*'DEFAULT'", body):
            continue
        fields: dict[str, tuple[int | None, int | None]] = {}
        for rule in by_rule.get(value["DivisionRule"], "").split("TDeckUniteRule")[1:]:
            unit, *transports = re.findall(r"Descriptor_Unit_(\w+)", rule)
            cards, per_card = re.search(r"MaxPackNumber\s*=\s*(\d+)", rule), re.search(r"NumberOfUnitInPack\s*=\s*(\d+)", rule)
            fields[unit] = (int(cards[1]), int(per_card[1])) if cards and per_card else (None, None)
            for transport in transports:
                fields.setdefault(transport, (None, None))
        found.append((float(value.get("InterfaceOrder", 0)), value["CfgName"].removesuffix("_multi"),
                      Division(value["DivisionName"], value["DivisionCoalition"].rpartition("/")[2], value["CountryId"], fields)))
    nations = {code: (token, side) for code, token, side in re.findall(
        r'Country\s*=\s*"(\w+)"\s*NameToken\s*=\s*"(\w+)"\s*Coalition\s*=\s*TWargameCoalition/(\w+)', countries)}
    return {key: division for _, key, division in sorted(found, key=lambda f: f[:2])}, nations


def _groups() -> tuple[dict[str, Division], dict[str, tuple[str, str]]]:
    try:
        return _divisions(*_archive())
    except KeyError:    # an archive without these files: units are still found, by side and kind
        return {}, {}


@functools.lru_cache(maxsize=1)
def _fielded(archive: str, mtime: int) -> dict[str, list[dict]]:
    """Unit -> ``[{id, cards, per_card}]``, the divisions that field it."""
    out = collections.defaultdict(list)
    for key, division in _divisions(archive, mtime)[0].items():
        for unit, (cards, per_card) in division.fields.items():
            out[unit].append({"id": key, "cards": cards, "per_card": per_card})
    return dict(out)


@functools.lru_cache(maxsize=2)
def _dictionary(path: str, _mtime: int) -> dict[int, str]:
    with open(path, "rb") as fh:
        return dict(trad.read_dic(fh.read()))


def _names(lang: str, dic: str = LIST_DICS["UNITS"]) -> dict[int, str]:
    """The game's dictionary `dic` in `lang`, by token hash; empty when the extraction lacks it."""
    if not re.fullmatch(r"[A-Z]{2,3}", lang):
        return {}
    try:
        path = extracted(dic.format(lang=lang))
        return _dictionary(path, os.stat(path).st_mtime_ns)
    except (paths.NotConfigured, OSError):
        return {}


def _row(unit: str, info: Unit | None, names: dict[int, str], pictured: Container[str], fielded: dict[str, list]) -> dict:
    label = unit.replace("_", " ")
    name = names.get(trad.token_key(info.name_token), "") if info and info.name_token else ""
    return {"id": unit, "label": label, "name": name.strip() or label,
            "side": info.side if info else None, "kind": info.kind if info else None,
            "symbol": info.symbol if info else None,
            "image": f"/api/units/{unit}/image" if info and info.picture in pictured else None,
            "nation": info.nation if info else None, "category": (info.category or None) if info else None,
            "cost": info.cost if info else None, "command": bool(info and info.command),
            "carries": bool(info and info.carries), "divisions": fielded.get(unit, [])}


def _who_fields() -> dict[str, list[dict]]:
    _groups()
    try:
        return _fielded(*_archive())
    except KeyError:
        return {}


def _matching(q: str, names: dict[int, str]) -> list[str]:
    """The units whose id or name holds every word of `q`, the best match first."""
    words, database = q.lower().replace("_", " ").split(), _database()
    hits = []
    for unit in unit_ids():
        info = database.get(unit)
        name = names.get(trad.token_key(info.name_token), "").lower() if info and info.name_token and words else ""
        text = f"{unit.lower()} {name} {re.sub(r'[^\w ]', '', name)}"
        if all(w in text for w in words):
            hits.append((unit, name))
    if words:
        hits.sort(key=lambda h: ("_".join(words) != h[0].lower() and " ".join(words) != h[1],
                                 not h[0].lower().startswith(words[0]) and not h[1].startswith(words[0])))
    return [unit for unit, _ in hits]


FILTERS = ("side", "nation", "division", "category")


def _tests(wanted: dict[str, str | None]) -> dict[str, Callable[[str], bool]]:
    """A test of a unit's id for each filter that is set. ValueError, with the values there are, for one that is not."""
    database, fielded = _database(), _who_fields()
    there = {"side": {u.side for u in database.values()}, "nation": {u.nation for u in database.values()},
             "division": {*_groups()[0], NO_DIVISION}, "category": {key for key, _ in CATEGORIES.values()}}
    for name, value in wanted.items():
        if value and value not in there[name]:
            raise ValueError(f"no {name} {value}; there are: {', '.join(sorted(there[name] - {''}))}")

    def test(name: str, value: str) -> Callable[[str], bool]:
        if name != "division":
            return lambda unit: unit in database and getattr(database[unit], name) == value
        if value == NO_DIVISION:
            return lambda unit: unit not in fielded
        return lambda unit: any(d["id"] == value for d in fielded.get(unit, ()))
    return {name: test(name, value) for name, value in wanted.items() if value}


def units(q: str = "", limit: int = 50, lang: str = LANG, *, side: str | None = None, nation: str | None = None,
          division: str | None = None, category: str | None = None) -> list[dict]:
    """Up to `limit` units of the game's unit database whose id or name holds every word of `q` and that pass every
    filter: the unit `q` names first, then those that start with its first word. ``[{id, label, name, side, kind,
    symbol, image, nation, category, cost, command, carries, divisions: [{id, cards, per_card}]}]``.

    A document names a unit by its id; the label is the id spaced out; the name is the game's own in `lang` (the label
    when the extraction lacks it); `symbol` is a key of ``symbols.ICONS``; `image` a URL, or None for a unit with no
    picture; `category` an id of ``CATEGORIES``. `cards` and `per_card` are what a division's deck may hold of it (the
    units per card before veterancy takes some away), both None for a unit it has only as another's transport.
    ValueError for a filter's value that the game does not have; ``division="none"`` is the units in no division."""
    names, tests = _names(lang), _tests({"side": side, "nation": nation, "division": division, "category": category})
    database, pictured, fielded = _database(), _atlas(), _who_fields()
    hits = [unit for unit in _matching(q, names) if all(test(unit) for test in tests.values())]
    return [_row(unit, database.get(unit), names, pictured, fielded) for unit in hits[:max(limit, 0)]]


def unit_facets(q: str = "", lang: str = LANG, **wanted: str | None) -> dict:
    """What the units can be filtered by, named in `lang`, each with how many units it would leave: ``{total, sides:
    [{id, name, count}], nations: [{id, name, side, count}], divisions: [{id, name, side, nation, count}], categories:
    [{id, name, count}]}``. `wanted` are the filters of ``units``; a count heeds all of them but its own kind's."""
    names, tests = _names(lang), _tests(wanted)
    database, (divisions, countries), fielded = _database(), _groups(), _who_fields()
    menu, hits = _names(lang, MENU_DIC), _matching(q, names)

    def count(facet: str, of: Callable[[str], Iterable[str]]) -> collections.Counter:
        others = [test for name, test in tests.items() if name != facet]
        return collections.Counter(key for unit in hits if all(test(unit) for test in others) for key in of(unit))

    by = {facet: count(facet, lambda unit, f=facet: [getattr(database[unit], f)] if unit in database else [])
          for facet in ("side", "nation", "category")}
    by["division"] = count("division", lambda unit: [d["id"] for d in fielded.get(unit, ())] or [NO_DIVISION])
    sides = {info.nation: info.side for info in database.values() if info.nation}
    nations = [{"id": code, "name": menu.get(trad.token_key(countries[code][0]), "") if code in countries else "",
                "side": sides[code], "count": by["nation"][code]} for code in sides]
    for nation in nations:
        nation["name"] = nation["name"] or nation["id"]
    return {"total": sum(all(test(unit) for test in tests.values()) for unit in hits),
            "sides": [{"id": side, "name": side, "count": by["side"][side]} for side in sorted(set(sides.values()))],
            "nations": sorted(nations, key=lambda n: (n["side"], n["name"])),
            "divisions": [{"id": key, "name": names.get(trad.token_key(d.name_token), "").strip() or key.replace("_", " "),
                           "side": d.side, "nation": d.nation, "count": by["division"][key]}
                          for key, d in divisions.items()],
            "categories": [{"id": key, "name": name, "count": by["category"][key]} for key, name in CATEGORIES.values()]}


def unit(unit_id: str, lang: str = LANG) -> dict:
    """``units``' row of one unit; KeyError for an unknown one."""
    if unit_id not in unit_ids():
        raise KeyError(unit_id)
    return _row(unit_id, _database().get(unit_id), _names(lang), _atlas(), _who_fields())


# --------------------------------------------------------------------------- the units' pictures
# The game draws a unit's card from a texture atlas, one per side: a table of parts, each a picture's path, its page and
# its place there, and the pages, each a 4096 px wide TGV. They are in the install's own archives; the newest archive
# that holds a file is the one the game reads.

class Part(NamedTuple):
    page: str                         # the page's path in the archives
    box: tuple[int, int, int, int]    # x0, y0, x1, y1 in the page's pixels


@functools.lru_cache(maxsize=1)
def _archives(data: str) -> dict[str, tuple[str, edat.Entry]]:
    """Every file under ``PC/Atlas/UnitIcons-*`` in the archives of the install's `data` folder -> (the newest archive
    that holds it, its entry)."""
    found: dict[str, tuple[str, edat.Entry]] = {}
    archives = Path(data).rglob("ZZ_*.dat")
    for path in sorted(archives, key=lambda p: (int(p.parent.name) if p.parent.name.isdigit() else -1, p.name)):
        found.update((e.path, (str(path), e)) for e in edat.read_index(str(path))
                     if e.path.startswith("PC/Atlas/UnitIcons-"))
    return found


def _install_data() -> str:
    return str(paths.game_dir() / "Data" / "PC")


def _atlas() -> dict[str, Part]:
    """A picture's path -> its place in the atlases; empty when the install's archives cannot be read."""
    try:
        return _parts(_install_data())
    except (paths.NotConfigured, OSError, ValueError, LookupError):
        return {}


@functools.lru_cache(maxsize=1)
def _parts(data: str) -> dict[str, Part]:
    out, archives = {}, _archives(data)
    for side in ("NATO", "PACT"):
        nb, _, _ = decode(edat.read_entry(*archives[f"PC/Atlas/UnitIcons-{side}/TextureSmall.atlas"]))
        pages = {}
        for i, ob in enumerate(nb.objects):
            props = {nb.pname(p): v.v for p, v in ob.props}
            if nb.cname(ob.cls) == "TTextureSmallContainer":
                name = nb.strings[props["TextureFileName"]].decode("latin-1")
                pages[i] = (name.removeprefix("ZZ:/").removesuffix(".png") + ".tgv", props["Size"])
        for ob in nb.objects:
            props = {nb.pname(p): v.v for p, v in ob.props}
            if nb.cname(ob.cls) == "TTextureSmall":
                page, (w, h) = pages[props["Container"].index]
                (u0, v0), (u1, v1) = props.get("MinUV", (0.0, 0.0)), props["MaxUV"]
                out[nb.strings[props["TexturePartFileName"]].decode("latin-1")] = Part(
                    page, (round(u0 * w), round(v0 * h), round(u1 * w), round(v1 * h)))
    return out


_PAGES = threading.Lock()   # a page is 64 MiB of pixels, and a list of units asks for many pictures at once


@functools.lru_cache(maxsize=2)
def _page(archive: str, entry: edat.Entry) -> tuple[int, bytes]:
    """(width, RGBA pixels) of an atlas page."""
    header, pixels = tgv.decode_tgv(edat.read_entry(archive, entry))
    return header.width, pixels


def unit_picture(unit_id: str) -> bytes:
    """The picture of a unit's card as a PNG; KeyError when there is no such unit or it has none. Once cut from its
    page it stays in the data folder (``studio-unit-pictures``), under its page's checksum: an update of the game that
    changes the page makes another."""
    part = _atlas()[_database()[unit_id].picture]
    archive, entry = _archives(_install_data())[part.page]
    png = paths.data_dir() / "studio-unit-pictures" / entry.checksum.hex()[:8] / f"{unit_id}.png"
    if not png.is_file():
        with _PAGES:
            width, pixels = _page(archive, entry)
        x0, y0, x1, y1 = part.box
        rows = b"".join(pixels[4 * (y * width + x0):4 * (y * width + x1)] for y in range(y0, y1))
        png.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="cutting-", dir=png.parent) as work:   # never a half-written picture
            tgv.write_png(os.path.join(work, png.name), x1 - x0, y1 - y0, rows)
            try:
                os.replace(os.path.join(work, png.name), png)
            except PermissionError:      # another request wrote it and it is being read (Windows)
                if not png.is_file():
                    raise
    return png.read_bytes()
