"""Who fights in a built mod, read from its own files: what stands on the map, what the script brings in, and the decks.

This is how the studio knows the forces of an Operation written as code. Nobody is asked and nothing of the Operation's
runs: the packs are decoded as data, as the gates read them. What a script does with a group is its own affair, so a
count here is what one pass of the script makes: a branch may never come, and a loop may come again.
"""
from __future__ import annotations

import struct
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from modkit.core.ndfbin import Value
from modkit.ops import packs
from modkit.ops.gates import SET_DECK, TXN, read_decks
from modkit.ops.graph import Imp, Node, decode, nodes_of
from modkit.ops.leveldesign import read_ld_items

SIDES = ("player", "enemy")      # by a camp's Alliance: 0 is the player's
STANDS, HIDDEN, ARRIVES, CARDS = "at the start", "when the script shows them", "when the script brings them", \
    "cards the script adds"
_UNIT = "Descriptor_Unit_"


def _unit(path: str | None) -> str | None:
    """A unit's id from its export path."""
    name = (path or "").rsplit("/", 1)[-1]
    return name.removeprefix(_UNIT) if name.startswith(_UNIT) else None


def _path(spec: object) -> str | None:
    return spec.path if isinstance(spec, Imp) else None


def _number(spec: object) -> int | None:
    """The number of a property: one it holds, or one its variable starts with. None: the script works it out."""
    if isinstance(spec, Node):
        spec = dict(spec.props).get("Value")
    return spec.v if isinstance(spec, Value) and isinstance(spec.v, int) and not isinstance(spec.v, bool) else None


class _Side:
    def __init__(self) -> None:
        self.decks: list[dict] = []
        self.groups: dict[tuple[str, str], dict[str, int]] = {}

    def add(self, name: str, when: str, unit: str, count: int) -> None:
        units = self.groups.setdefault((name, when), {})
        units[unit] = units.get(unit, 0) + count

    def data(self) -> dict:
        order = (STANDS, HIDDEN, ARRIVES, CARDS)
        return {"decks": self.decks, "groups": [
            {"name": name, "when": when, "units": [{"unit": u, "count": n} for u, n in units.items()]}
            for (name, when), units in sorted(self.groups.items(), key=lambda g: order.index(g[0][1]))]}


def _file(files: Iterable[tuple[str, bytes]], name: str) -> bytes | None:
    return next((raw for path, raw in files if path.replace("\\", "/").rsplit("/", 1)[-1] == name), None)


def read_forces(script: bytes | None, level: bytes | None) -> dict:
    """``{player, enemy}``, each ``{decks, groups}``. A deck is ``{name, own, cards}``: one of the game's is named only,
    one the mod brings has its ``cards`` (``{unit, transport, xp, count}``). A group is ``{name, when, units}``."""
    sides = {name: _Side() for name in SIDES}
    nb = decode(script)[0] if script else None
    nodes = nodes_of(nb) if nb else []
    camps = next((c for nd in nodes if isinstance(c := dict(nd.props).get("CampList"), list)), [])

    def side(camp: object) -> _Side:
        alliance = _number(dict(camp.props).get("Alliance")) if isinstance(camp, Node) else 0
        return sides[SIDES[1 if alliance else 0]]

    for item in read_ld_items(level) if level else []:
        unit = _unit(item.get("ClassName")) if item["addon"] == "Spawn" else None
        if unit:
            camp = item.get("Camp") or 0
            name = str(item.get("Name", "")).rstrip("0123456789").strip("_") or "On the map"
            owner = side(camps[camp]) if camp < len(camps) else sides["enemy" if camp else "player"]
            owner.add(name, HIDDEN if item.get("DisableAutoSpawn") else STANDS, unit, 1)
    own = {d.identifier: d for d in read_decks(nb)} if nb else {}
    for nd in nodes:
        props = dict(nd.props)
        if nd.cls == "TGDDescriptorCreateUnitOnPosition" and (unit := _unit(_path(props.get("TypeUnit")))):
            group = props.get("Group")
            name = (group.export or "").rsplit("/", 1)[-1] if isinstance(group, Node) else ""
            side(props.get("Camp")).add(name or "Others", ARRIVES, unit, _number(props.get("NbUnit", Value(0x02, 1))) or 1)
        elif nd.cls == "TGDDescriptorAddUnitToDeck" and (unit := _unit(_path(props.get("TypeUnit")))):
            side(props.get("Camp")).add("Deck", CARDS, unit, _number(props.get("NbUnitsToAdd")) or 1)
        elif nd.cls == SET_DECK and isinstance(ident := props.get("DeckIdentifier"), Value):
            name = nb.strings[ident.v].decode("latin-1")
            deck = own.get(name)
            row = {"name": name, "own": deck is not None, "cards": [
                {"unit": _unit(p.unit), "transport": _unit(p.carrier), "xp": p.xp, "count": p.number}
                for p in deck.packs if _unit(p.unit)] if deck else []}
            decks = side(props.get("Camp")).decks
            if row not in decks:
                decks.append(row)
    return {name: s.data() for name, s in sides.items()}


def forces(mod_dir: Path, scenario: str) -> dict | None:
    """The forces of the scenario in a built mod folder; None when its files do not read (the build's own gates speak of
    that)."""
    try:
        kinds: dict[str, Any] = packs.mod_scenarios(mod_dir).get(scenario, {})
        return read_forces(_file(kinds.get("Definition", []), f"GDScript.{TXN}"),
                           _file(kinds.get("Details", []), "LevelDesign.ndfbin"))
    except (OSError, ValueError, KeyError, IndexError, AttributeError, TypeError, struct.error):
        return None


def _count(n: int, what: str) -> str:
    return f"{n} {what}" + "s" * (n != 1)


def in_a_line(found: dict) -> str:
    """How many units each side has, for the workflow."""
    said = []
    for name in SIDES:
        cards = sum(len(d["cards"]) for d in found[name]["decks"])
        units = sum(u["count"] for g in found[name]["groups"] for u in g["units"])
        said.append(f"{name} {_count(units, 'unit')}" + (f" and {_count(cards, 'deck card')}" if cards else ""))
    return ", ".join(said)


def oob(found: dict, style: Callable[[str], str], called: Callable[[str], str] = str) -> list[dict]:
    """The same as an order of battle of the authoring page. ``style(side)``: the style its card has; ``called(unit)``: the
    unit's name."""
    out = []
    for name in SIDES:
        side = found[name]
        groups = [{"name": "Deck", "when": "to call in", "units": [
            [c["count"], f"{called(c['unit'])} in {called(c['transport'])}" if c["transport"] else called(c["unit"]),
             c["unit"]] for c in d["cards"]]} for d in side["decks"] if d["cards"]]
        groups += [{"name": g["name"], "when": g["when"],
                    "units": [[u["count"], called(u["unit"]), u["unit"]] for u in g["units"]]} for g in side["groups"]]
        if groups:
            out.append({"title": name.title(), "style": style(name), "groups": groups})
    return out
