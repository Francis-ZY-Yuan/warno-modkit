"""The op-domain records more than one module or example shares, in one place.

``ForceRow`` is a row of units: a deck card (``shapes.add_card``, or a platoon's card of an op's own deck,
``forces.Platoon``, with its experience), a wave's or a company's row (``mission.create_rows``), a stock deck's pack
(``gates.deck_packs``) or a row of a force table (``forces.rows_of``), which also says where and in which group it
spawns. ``CampRow`` is one camp of a template's CampList
(``shapes.camp_nodes``), ``Ending`` one row of an end funnel (``mission.end_funnel``), ``Knobs`` a difficulty knob's
three values (``mission.difficulty``) and ``Buttons`` a two-button dialog's buttons (``mission.reask_loop``).

A profile's and a content's settings: ``AssetRule`` (what a build does with a template Assets file),
``ExtraShape`` (a GDScript shape a content admits, ``profile.Content.extra_shapes``) and ``MenuEntry`` (an Operations
menu entry: a mod's, read by ``coinstall``, or a stock Operation's, ``gates.stock_operations``).

A check's outcome as data: ``Result``, one row ``{id, ok, message}`` of a build's gates (``build.build``) or of the
co-install check (``coinstall.results``), beside the line each prints.

A map's zones: ``ZoneArea`` is one area of a DeploymentZone or CommandZone Details file as the file holds it
(``zones.read_zone_areas``, ``zones.zone_areas_graph``, ``leveldesign.zone_area``), and ``Zone`` what a reader wants of
it (``ZoneArea.zone``): its name, ring, points and side, which the gates read back (``gates.zone_polygons``,
``gates.ZoneLayout``) and the storyboard draws (``storyboard.Layout``). The zone a content authors is a LevelDesign
item (``leveldesign.LdItem``): every add-on kind is one, a zone's carrying its ring, and it writes both the LevelDesign
item and its ZoneArea, so it stays the write side's record.

Rows are frozen pydantic dataclasses, so a table stays positional and terse: ``ForceRow("T80BV_SOV", 4)``. Each field
is checked against its type when a row is made.
"""
from __future__ import annotations

from dataclasses import field
from typing import Literal, TypedDict

from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from modkit.core.models import Point
from modkit.ops.graph import Str

_ROW = ConfigDict(extra="forbid")


@dataclass(frozen=True, config=_ROW)
class ForceRow:
    """`count` units of `unit` (its bare stock name, ``T80BV_SOV`` for ``Descriptor_Unit_T80BV_SOV``), riding in
    `transport` (the carrier's bare name) or None. A force table's row (``forces.rows_of``) also names its scripted
    `group`, the side it is created in (`camp`, a key of the content's sides), its `spawn` (a point of the content's
    map), its `echelon` (the order-of-battle label for the briefing), and whether it is `fixed` (not multiplied by the
    scale knob); a bare row leaves them empty. A card of an op's own deck (``forces.Platoon``) also has its experience
    level `xp` (0 to 3; stock packs leave 0 out)."""
    unit: str
    count: int
    transport: str | None = None
    group: str = field(default="", kw_only=True)
    camp: str = field(default="", kw_only=True)
    spawn: str = field(default="", kw_only=True)
    echelon: str = field(default="", kw_only=True)
    fixed: bool = field(default=False, kw_only=True)
    xp: int = field(default=0, kw_only=True)

    @property
    def key(self) -> tuple[str, str | None, int]:
        """A deck card's key: the game pools a deck's cards by (unit, transport, experience), so every card of one key
        is one count in the buy menu, whichever pack or page holds it [[op-exported-deck]]."""
        return self.unit, self.transport, self.xp


@dataclass(frozen=True, config=_ROW)
class CampRow:
    """One camp of a template's CampList: its export `name`, its TGDVariableCamp scalars before PlayerName as
    (property, value tag, value), and its SetDeck id (`deck`)."""
    name: str
    scalars: tuple[tuple[str, int, int], ...]
    deck: str


@dataclass(frozen=True, config=_ROW)
class Ending:
    """An end funnel's row (``mission.end_funnel``): the dialog `token` it shows, the TriggerEndGame's EVictoryType
    (`kind`), and whether the player `loses`."""
    token: str
    kind: int
    loses: bool


@dataclass(frozen=True, config=_ROW)
class Knobs:
    """A difficulty knob's values (``mission.difficulty``): Easy's, Medium's and Hard's."""
    easy: int
    medium: int
    hard: int

    def at(self, level: int) -> int:
        """The value at `level`, an EGameDifficulty (``shapes.EASY``, ``MEDIUM`` or ``HARD``: 0, 1, 2)."""
        return (self.easy, self.medium, self.hard)[level]


@dataclass(frozen=True, config=_ROW)
class Buttons:
    """A two-button dialog's buttons, stock INTERFACE_INGAME tokens (``bricks.g_choice``): button 0 (`yes`, the "now"
    answer) and button 1 (`no`)."""
    yes: str
    no: str


@dataclass(frozen=True, config=_ROW)
class AssetRule:
    """What a build does with a template Assets file (``items.plan_assets``): the first rule whose fnmatch `pattern`
    matches decides; `action` is 'copy' (re-pathed to the new id) or 'drop', listed in the manifest with `why`."""
    pattern: str
    action: Literal["copy", "drop"]
    why: str


@dataclass(frozen=True, config=_ROW)
class ExtraShape:
    """A GDScript shape gate 2 admits although no stock file uses it (``profile.Content.extra_shapes``): a property
    `prop` of the native class `cls` with value tag `tag`, and its reference `target` (None: not a reference). The
    class is admitted too."""
    cls: str
    prop: str
    tag: int
    target: str | None


@dataclass(frozen=True, config=_ROW)
class MenuEntry:
    """An Operations menu entry: its `scenario`, its menu order (MapConfiguration's OrderToChainMission; None: the
    object holds none) and its MapConfiguration `guid` (None: it holds none)."""
    scenario: str
    order: int | None
    guid: bytes | None


class Result(TypedDict):
    """One outcome of a check, as data: `id` names the gate or the kind of finding (None: a line that names none, such
    as a file written), `ok` is True for a pass, False for a failure and None for a line that passes no judgement (a
    note, a warning, a failure under review), and `message` is what the printed line says of it."""
    id: str | None
    ok: bool | None
    message: str


def result(id_: str | None, ok: bool | None, message: str) -> Result:
    """A ``Result``."""
    return {"id": id_, "ok": ok, "message": message}


@dataclass(frozen=True, config=_ROW)
class Zone:
    """A deployment or command zone of a map: its `name` (the add-on's Name), its `polygon` (closed: the first vertex
    is repeated last), a command zone's `points` (None: a deployment zone) and its `alliance` (AllianceNum; absent,
    as on every command zone: 0)."""
    name: str
    polygon: tuple[Point, ...]
    points: int | None = None
    alliance: int = 0


@dataclass(frozen=True, config=_ROW)
class ZoneArea:
    """One TMapArea of a DeploymentZone or CommandZone Details file, world units: its closed `polygon`
    (BasePolygon2D), its `center` (vec3), its add-on's class (`addon`, TGameDesignAddOn_DeploymentZone or
    _CommandPoints) and properties (`props`, strings as graph.Str), and its `rotation` (None: the area has none)."""
    polygon: tuple[Point, ...]
    center: tuple[float, float, float]
    addon: str
    props: list[tuple[str, object]]
    rotation: float | None = None

    def prop(self, name: str) -> object:
        """The add-on property `name`'s value (a string's text), None when it has none."""
        return next((v.text if isinstance(v, Str) else v.v for k, v in self.props if k == name), None)

    def zone(self) -> Zone:
        """The area as a Zone: its Name, polygon, Points and AllianceNum."""
        return Zone(self.prop("Name"), self.polygon, self.prop("Points"), self.prop("AllianceNum") or 0)
