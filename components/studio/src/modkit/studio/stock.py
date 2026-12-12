"""What the app shows of the game, read from the modder's own install and extraction: the maps, their pictures and the
units. Nothing here is shipped, and nothing is kept on disk.
"""
from __future__ import annotations

import functools
import os
import tempfile

from modkit.core import gamebuild, paths, tgv
from modkit.ops import gates
from modkit.ops.profile import extracted
from modkit.studio.opdoc import stock_maps

PICTURES = ("Preview", "Minimap")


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
    """``{configured, game_build, verified, message}``: whether the extraction and the install are there, and whether
    the toolkit was verified on the installed build."""
    problem, build = setup_problem(), gamebuild.installed_build()
    return {"configured": problem is None, "game_build": build, "verified": build in gamebuild.VERIFIED_BUILDS,
            "message": problem or gamebuild.build_warning() or "ready"}


def warm() -> None:
    """Survey the stock files now, which the gates otherwise do at the first check; ``modkit.ops`` keeps the results for
    the life of the process."""
    if setup_problem() is None:
        gates.stock_classes()
        gates.stock_decks()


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


def units(q: str = "", limit: int = 50) -> list[dict]:
    """``[{id, label}]``: up to `limit` units of the game's unit database whose id holds every word of `q`: the unit
    `q` names first, then those that start with its first word. A document names a unit by its id; the label is the
    id spaced out."""
    words = q.lower().replace("_", " ").split()
    hits = [u for u in unit_ids() if all(w in u.lower() for w in words)]
    if words:
        hits.sort(key=lambda u: (u.lower() != "_".join(words), not u.lower().startswith(words[0])))
    return [{"id": u, "label": u.replace("_", " ")} for u in hits[:max(limit, 0)]]
