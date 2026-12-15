"""APP-6 symbols for the map, as SVG the page draws as it is: a frame per side, and an icon inside it per kind of unit.

The frames are those of the example Operations' authoring pages (``examples/*/docs/authoring-page.html``): the player's
blue rectangle, the enemy's red diamond. Every fragment is centred on (0, 0) and fits ``VIEW_BOX``. A frame tells whose
the unit is in the Operation (player or enemy), not its alliance. An icon that runs to its frame's corners or edges is
drawn per side.
"""
from __future__ import annotations

VIEW_BOX = (-24, -24, 48, 48)
INK = 'stroke="#000" stroke-width="1.8" fill="none"'
FRAMES = {
    "player": '<rect x="-19.5" y="-13" width="39" height="26" fill="#80e0ff" stroke="#000" stroke-width="1.8"/>',
    "enemy": '<path d="M0 -18.7L18.7 0L0 18.7L-18.7 0Z" fill="#ff8080" stroke="#000" stroke-width="1.8"/>',
}


def _line(d: str) -> str:
    return f'<path d="{d}" {INK}/>'


def _solid(d: str) -> str:
    return f'<path d="{d}" fill="#000"/>'


def _letters(text: str) -> str:
    return (f'<text y="4" text-anchor="middle" font-family="sans-serif" font-weight="700" font-size="11" '
            f'fill="#000">{text}</text>')


def _both(svg: str) -> dict[str, str]:
    return dict.fromkeys(FRAMES, svg)


_OVAL = f'<ellipse rx="11.7" ry="5.5" {INK}/>'
_CROSS = {"player": _line("M-19.5 -13L19.5 13M-19.5 13L19.5 -13"),
          "enemy": _line("M-9.35 -9.35L9.35 9.35M-9.35 9.35L9.35 -9.35")}

# Symbol key -> (what it stands for, its icon by side).
ICONS: dict[str, tuple[str, dict[str, str]]] = {
    "armor": ("Armour", _both(_OVAL)),
    "infantry": ("Infantry", _CROSS),
    "mechanized": ("Mechanized infantry", {side: cross + _OVAL for side, cross in _CROSS.items()}),
    "recon": ("Reconnaissance", {"player": _line("M-19.5 13L19.5 -13"), "enemy": _line("M-9.35 9.35L9.35 -9.35")}),
    "anti_tank": ("Anti-tank", {"player": _line("M-19.5 13L0 -13L19.5 13"),
                                "enemy": _line("M-9.35 9.35L0 -18.7L9.35 9.35")}),
    "engineer": ("Engineers", _both(_line("M-9 5V-5H9V5M0 -5V5"))),
    "artillery": ("Artillery", _both('<circle r="3.5" fill="#000"/>')),
    "mortar": ("Mortar", _both(f'<circle cy="5" r="2.8" {INK}/>' + _line("M0 2V-8M-3.5 -4.5L0 -8L3.5 -4.5"))),
    "rocket_artillery": ("Rocket artillery", _both('<circle cy="5" r="3" fill="#000"/>'
                                                   + _line("M-6 -1L0 -5L6 -1M-6 -5L0 -9L6 -5"))),
    "air_defence": ("Air defence", {"player": _line("M-19.5 13C-12 -1 12 -1 19.5 13"),
                                    "enemy": _line("M-9.35 9.35C-6 -1 6 -1 9.35 9.35")}),
    "helicopter": ("Helicopter", _both(_solid("M-11 -5L0 0L11 -5V5L0 0L-11 5Z"))),
    "plane": ("Aircraft", _both(_solid("M0 0C4 -6 12 -6 12 0S4 6 0 0C-4 -6 -12 -6 -12 0S-4 6 0 0Z"))),
    "drone": ("Drone", _both(_solid("M-11 -4L0 1L11 -4L0 5Z"))),
    "logistics": ("Supply", {"player": _line("M-19.5 4.7H19.5"), "enemy": _line("M-14 4.7H14")}),
    "transport": ("Transport", {"player": _line("M0 -13V13"), "enemy": _line("M0 -18.7V18.7")}),
    "command": ("Command", _both(_letters("HQ"))),
    "support": ("Combat support", _both(_letters("SPT"))),
}

# The game's own class of a unit (its database's ETypeStrategicDetailedCount) -> (kind, symbol key).
KINDS: dict[str, tuple[str, str]] = {
    "Armor": ("tank", "armor"), "Armor_Heavy": ("tank", "armor"),
    "Infantry": ("infantry", "infantry"), "Ifv": ("ifv", "mechanized"), "Engineer": ("engineer", "engineer"),
    "Reco": ("recon", "recon"), "Reco_Inf": ("recon", "recon"), "Reco_Veh": ("recon", "recon"),
    "Reco_Hel": ("helicopter", "helicopter"),
    "AT": ("anti_tank", "anti_tank"), "AT_Veh": ("anti_tank", "anti_tank"), "AT_Gun": ("anti_tank", "anti_tank"),
    "Howitzer": ("artillery", "artillery"), "Mortar": ("artillery", "mortar"),
    "Mlrs": ("artillery", "rocket_artillery"),
    "AA": ("air_defence", "air_defence"), "AA_Veh": ("air_defence", "air_defence"),
    "Manpad": ("air_defence", "air_defence"),
    "Hel_Support": ("helicopter", "helicopter"), "Hel_Transport": ("helicopter", "helicopter"),
    "AT_Hel": ("helicopter", "helicopter"), "AA_Hel": ("helicopter", "helicopter"),
    "Supply_Hel": ("helicopter", "helicopter"), "CMD_Hel": ("command", "helicopter"),
    "Air_Support": ("plane", "plane"), "Air_AA": ("plane", "plane"), "Air_AT": ("plane", "plane"),
    "Air_Sead": ("plane", "plane"),
    "Supply": ("logistics", "logistics"), "Transport": ("transport", "transport"), "Support": ("support", "support"),
    "CMD_Inf": ("command", "command"), "CMD_Veh": ("command", "command"), "CMD_Tank": ("command", "command"),
}
DRONE = ("plane", "drone")          # the database's UnitRole 'uav'
BUILDING = ("logistics", "logistics")   # the buildings a document can name are the FOBs


def table() -> dict:
    """``{view_box, frames: {side: svg}, icons: {key: {label, player: svg, enemy: svg}}}``."""
    return {"view_box": list(VIEW_BOX), "frames": dict(FRAMES),
            "icons": {key: {"label": label, **by_side} for key, (label, by_side) in ICONS.items()}}
