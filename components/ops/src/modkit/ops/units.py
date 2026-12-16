"""The game's unit database, read from the install: the mod SDK's unit and building descriptors in ``base.zip``, the
units' ids, and what the database says of each unit (its side, name, card picture, cost, modules). The gates hold a
build's units to it (``modkit.ops.gates``: ``unit_database``, ``commander_units``); the Studio lists and draws the
units from it. Nothing here is shipped.
"""
from __future__ import annotations

import functools
import os
import re
import zipfile
from collections.abc import Iterable
from typing import NamedTuple

from modkit.core import paths
from modkit.core.gates import check

UNIT_PREFIX = "$/GFX/Unit/"
# The mod SDK's unit database, in the game install: its unit and its building descriptors (FOBs share the namespace).
# Build 210942's SDK renamed the units' file to TacticalUnits.ndf (3,341 units; 201602's Gfx/UniteDescriptor.ndf held
# 1,052), the file the modding manual names for unit descriptors.
UNIT_ARCHIVE = "Mods/ModData/base.zip"
UNIT_DATABASE = ("GameData/Generated/Gameplay/TacticalUnits.ndf",
                 "GameData/Generated/Gameplay/Gfx/BuildingDescriptors.ndf")
# Beside them in UNIT_ARCHIVE: the texture bank that names each unit's card picture.
BUTTON_TEXTURES = "GameData/Generated/UserInterface/Textures/ButtonTexturesUnites.ndf"
COMMANDER_MODULE = "TCommanderModuleDescriptor"
TRANSPORTER_MODULE = "TTransporterModuleDescriptor"
_HEAD = re.compile(r"(?m)^(?:export )?(\w+) is \w+")


def unit_archive(archive: str | None = None) -> str:
    """`archive`, or the game's UNIT_ARCHIVE (raises paths.NotConfigured without a game folder)."""
    return archive or os.path.join(str(paths.game_dir()), *UNIT_ARCHIVE.split("/"))


@functools.cache
def database_text(archive: str, inner: str) -> str:
    """The text of the file `inner` of the database archive `archive`."""
    with zipfile.ZipFile(archive) as z:
        return z.read(inner).decode("utf-8", "replace")


def top_blocks(text: str) -> Iterable[tuple[str, str]]:
    """(name, text) of each top-level `<name> is <class>` object of an NDF text, exported or not."""
    heads = list(_HEAD.finditer(text))
    for head, after in zip(heads, [*heads[1:], None]):
        yield head.group(1), text[head.start():after.start() if after else len(text)]


def unit_database(archive: str | None = None, *, minimum: int = 1001) -> set[str]:
    """The `$/GFX/Unit/Descriptor_Unit_*` names the unit database exports (UNIT_DATABASE in `archive`, by default the
    game's UNIT_ARCHIVE): every unit a script or a LevelDesign may name. Fewer than `minimum` means the files were not
    read right (stock has thousands)."""
    archive = unit_archive(archive)
    with zipfile.ZipFile(archive) as z:
        text = "".join(z.read(name).decode("utf-8", "replace") for name in UNIT_DATABASE)
    known = {UNIT_PREFIX + m for m in re.findall(r"export (Descriptor_Unit_\w+) is TEntityDescriptor", text)}
    check(len(known) >= minimum, f"{archive}: only {len(known)} unit descriptors found, want at least {minimum}")
    return known


def unit_ids(archive: str | None = None) -> tuple[str, ...]:
    """Every unit of unit_database, by its bare id (`T80BV_SOV`, the name a document gives it), sorted. Kept until the
    archive changes."""
    archive = unit_archive(archive)
    return _unit_ids(archive, os.stat(archive).st_mtime_ns)


@functools.lru_cache(maxsize=1)
def _unit_ids(archive: str, _mtime: int) -> tuple[str, ...]:
    prefix = f"{UNIT_PREFIX}Descriptor_Unit_"
    return tuple(sorted(unit.removeprefix(prefix) for unit in unit_database(archive)))


def is_commander(body: str) -> bool:
    """Whether a unit descriptor's text carries the commander module: the units the game's zone capture counts
    [[zone-capture-command-units]]."""
    return COMMANDER_MODULE in body


def commander_units(archive: str | None = None) -> frozenset[str]:
    """{unit path}: the units of the unit database (UNIT_DATABASE[0] in `archive`, by default the game's) that carry
    the commander module (a COMMANDER_MODULE among their modules), the units the game's zone capture counts
    [[zone-capture-command-units]]. Build 211352: 357 of its units, among them helicopters the "Commandant" search tag
    leaves out (that tag marks 337), so the module, not the tag, is the test."""
    return _commander_units(unit_archive(archive))


@functools.cache
def _commander_units(archive: str) -> frozenset[str]:
    out = frozenset(UNIT_PREFIX + name for name, body in top_blocks(database_text(archive, UNIT_DATABASE[0]))
                    if name.startswith("Descriptor_Unit_") and is_commander(body))
    check(bool(out), f"{archive}: no unit carries {COMMANDER_MODULE}; the unit database was not read right")
    return out


class UnitFacts(NamedTuple):
    """What the game's unit database says of a unit, as its descriptor writes it ("" for what it does not say)."""
    side: str            # its TWargameCoalition: "NATO" or "PACT"
    strategic: str       # its ETypeStrategicDetailedCount, the kind its counter shows ("Armor", "Infantry", ...)
    role: str            # its UnitRole ("uav" for a drone)
    name_token: str      # its name in the game's UNITS dictionary
    picture: str         # the path of its card's picture, as the game's texture bank (BUTTON_TEXTURES) names it
    nation: str          # its MotherCountry, "US"
    factory: str         # its FactoryType, the row of the deck screen ("Tanks", "Logistic", ...)
    cost: int | None     # its price in command points
    command: bool        # it has the commander module (is_commander)
    carries: bool        # it has the transporter module: it carries troops


def unit_facts(archive: str | None = None) -> dict[str, UnitFacts]:
    """Every unit descriptor of UNIT_DATABASE in `archive` (by default the game's), by bare id. Kept until the archive
    changes."""
    archive = unit_archive(archive)
    return _unit_facts(archive, os.stat(archive).st_mtime_ns)


@functools.lru_cache(maxsize=1)
def _unit_facts(archive: str, _mtime: int) -> dict[str, UnitFacts]:
    def field(pattern: str, text: str) -> str:
        found = re.search(pattern, text)
        return found[1] if found else ""

    with zipfile.ZipFile(archive) as z:
        texts = [z.read(name).decode("utf-8", "replace") for name in UNIT_DATABASE]
        bank = z.read(BUTTON_TEXTURES).decode("utf-8", "replace")
    pictures = dict(re.findall(r'\("(\w+)", MAP \[\( ~/ComponentState/Normal, TUIResourceTexture\( FileName = "([^"]+)"',
                               bank))
    out = {}
    for text in texts:
        for name, body in top_blocks(text):
            if not name.startswith("Descriptor_Unit_") or not re.match(rf"export {name} is TEntityDescriptor\b", body):
                continue
            out[name.removeprefix("Descriptor_Unit_")] = UnitFacts(
                field(r"TWargameCoalition/(\w+)", body), field(r"ETypeStrategicDetailedCount/(\w+)", body),
                field(r"UnitRole\s*=\s*'(\w+)'", body), field(r"NameToken\s*=\s*'(\w+)'", body),
                pictures.get(field(r"ButtonTexture\s*=\s*'(\w+)'", body), ""),
                field(r"MotherCountry\s*=\s*'(\w+)'", body), field(r"FactoryType\s*=\s*Factory/(\w+)", body),
                int(cost) if (cost := field(r"Resource_CommandPoints,\s*(\d+)", body)) else None,
                is_commander(body), TRANSPORTER_MODULE in body)
    return out
