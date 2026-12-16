"""Zones and other Details files: graph builders for the playable zone, deployment and command zones, camera paths
and the AI strategic grid, their readers, and plane geometry.

Every builder emits the stock shape: the shape gate re-checks it against every stock file of its kind, and
``modkit.ops.gates.check_details_generators`` rebuilds stock files from their own values, image for image.
"""
from __future__ import annotations

import math

from modkit.core.gates import check
from modkit.core.models import Box, Point
from modkit.core.ndfbin import Value, as_f32  # noqa: F401 - as_f32 is core's, re-exported here
from modkit.ops.files import read_file
from modkit.ops.graph import Node, Str, decode, f32
from modkit.ops.models import ZoneArea

# --------------------------------------------------------------------------- geometry


def lerp(a: Point, b: Point, t: float) -> Point:
    """The point `t` of the way from `a` to `b`, rounded to whole units."""
    return Point(round(a[0] + (b[0] - a[0]) * t), round(a[1] + (b[1] - a[1]) * t))


def rect_polygon(box: Box) -> tuple[Point, ...]:
    """The ring of `box`, closed, in Kreide's PlayableZone vertex order."""
    x0, y0, x1, y1 = box
    return Point(x0, y0), Point(x1, y0), Point(x1, y1), Point(x0, y1), Point(x0, y0)


def heading(a: Point, b: Point) -> float:
    return math.atan2(b[1] - a[1], b[0] - a[0])


def polygon_centroid(poly: list[Point]) -> Point:
    """Area centroid of a closed polygon; every non-empty stock zone's Center x/y equals it (float32)."""
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(poly, poly[1:]):
        cr = x0 * y1 - x1 * y0
        a, cx, cy = a + cr, cx + (x0 + x1) * cr, cy + (y0 + y1) * cr
    return Point(cx / (3 * a), cy / (3 * a))


def point_in_polygon(x: float, y: float, poly: list) -> bool:
    inside = False
    for (ax, ay), (bx, by) in zip(poly, poly[1:]):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            inside = not inside
    return inside


# --------------------------------------------------------------------------- deployment and command zones

def read_zone_areas(raw: bytes) -> list[ZoneArea]:
    """The TMapAreas of a DeploymentZone/CommandZone ndfbin as zone_areas_graph inputs (strings as Str)."""
    nb, _, _ = decode(raw)
    out = []
    for ob in nb.objects:
        if nb.cname(ob.cls) != "TMapArea":
            continue
        d = {nb.pname(pi): v for pi, v in ob.props}
        check(list(d) in (["BasePolygon2D", "Center", "AddOn"], ["BasePolygon2D", "Center", "AddOn", "Rotation"]),
              f"zone file: unexpected TMapArea props {list(d)}")
        addon = nb.objects[d["AddOn"].v.index]
        props = [(nb.pname(pi), Str(nb.strings[v.v].decode("latin-1"), v.tag) if v.tag in (0x07, 0x1C) else v)
                 for pi, v in addon.props]
        out.append(ZoneArea(tuple(Point(*x.v) for x in d["BasePolygon2D"].v), d["Center"].v, nb.cname(addon.cls),
                            props, d["Rotation"].v if "Rotation" in d else None))
    return out


def zone_areas_graph(areas: list[ZoneArea]) -> list[Node]:
    """DeploymentZone / CommandZone file (HUR's out/ files): a TMapAreaSet, one TMapArea per zone with a closed
    BasePolygon2D, its Center (vec3), the zone add-on (Name, Ranking, GUID, AllianceNum | Points ...) and an
    optional Rotation."""
    return [Node("TMapAreaSet", [("Areas", [Node("TMapArea", [
        ("BasePolygon2D", [Value(0x21, (float(x), float(y))) for x, y in a.polygon]),
        ("Center", Value(0x0B, tuple(float(c) for c in a.center))),
        ("AddOn", Node(a.addon, a.props)),
        *([("Rotation", f32(a.rotation))] if a.rotation is not None else [])]) for a in areas])])]


# --------------------------------------------------------------------------- playable zone and camera paths

def playable_zone_graph(polygon: list[Point], center: tuple[float, float, float]) -> list[Node]:
    """TMapAreaSet with one TMapArea: a closed BasePolygon2D (float2 list) and its Center (vec3)."""
    return [Node("TMapAreaSet", [("Areas", [Node("TMapArea", [
        ("BasePolygon2D", [Value(0x21, (float(x), float(y))) for x, y in polygon]),
        ("Center", Value(0x0B, tuple(float(c) for c in center)))])])])]


def read_playable_polygon(raw: bytes) -> list[Point]:
    """The ring of a PlayableZone file's one area, in world units (closed: the first vertex is repeated last)."""
    nb, _, _ = decode(raw)
    (area,) = [{nb.pname(pi): v for pi, v in ob.props} for ob in nb.objects if nb.cname(ob.cls) == "TMapArea"]
    return [Point(float(x), float(y)) for x, y in (v.v for v in area["BasePolygon2D"].v)]


def camera_paths_graph(paths: list[tuple[str, list, list]]) -> list[Node]:
    """One TCameraPath per (name, position keys, direction keys); each key is a TCameraPathKey vec3 Coord."""
    def keys(coords: list) -> list[Node]:
        return [Node("TCameraPathKey", [("Coord", Value(0x0B, tuple(float(c) for c in xyz)))]) for xyz in coords]
    return [Node("TCameraPath", [("PositionKeyVector", keys(pos)), ("DirectionKeyVector", keys(dirs)),
                                 ("Name", Str(name))]) for name, pos, dirs in paths]


# --------------------------------------------------------------------------- AI strategic grid

def ia_zone_graph(areas: list[tuple[list[Value], Value, list[tuple[str, object]]]]) -> list[Node]:
    """TMapAreaSet of AI strategic zones: per area its BasePolygon2D points (float2 Values), Center (vec3 Value)
    and the props of its TGameDesignAddOn_IAStratZoneInfos (Name, Ranking as Str; GUID as is)."""
    return [Node("TMapAreaSet", [("Areas", [Node("TMapArea", [
        ("BasePolygon2D", list(poly)), ("Center", center),
        ("AddOn", Node("TGameDesignAddOn_IAStratZoneInfos", addon))]) for poly, center, addon in areas])])]


def path_cache_graph(entries: list[tuple[Value | None, str, str, Value, Value, Value]]) -> list[Node]:
    """TIAStratZoneCostCacheMetadataHolder over one TZoneToZoneCost per (NavGraph or None, start name, end name,
    StartCenter, EndCenter, Cost); zones are named by their IAStratZoneInfos Name (a STRG entry). Stock caches
    hold one table per navigation graph (NavGraph absent, then e.g. 3), each with every unordered pair once."""
    return [Node("TIAStratZoneCostCacheMetadataHolder", [("Metadata", [Node("TZoneToZoneCost", [
        *([("NavGraph", nav)] if nav is not None else []),
        ("ZoneStartTag", Str(a)), ("ZoneEndTag", Str(b)), ("StartCenter", sc), ("EndCenter", ec), ("Cost", cost)])
        for nav, a, b, sc, ec, cost in entries])])]


def read_ia_grid(zone_file: str, cache_file: str):
    """A stock IAStratZone + IAStrat_PathCache pair as generator inputs: (areas, entries), see the two above."""
    return ia_grid(read_file(zone_file), read_file(cache_file), zone_file, cache_file)


def ia_grid(zone_raw: bytes, cache_raw: bytes, zone_file: str = "IAStratZone",
            cache_file: str = "IAStrat_PathCache"):
    """read_ia_grid of the two files' bytes (named in errors as `zone_file` and `cache_file`)."""
    nb, _, _ = decode(zone_raw)
    p = [{nb.pname(pi): v for pi, v in ob.props} for ob in nb.objects]

    def plain(v: Value) -> object:
        return Str(nb.strings[v.v].decode("latin-1"), v.tag) if v.tag in (0x07, 0x1C) else v

    areas = []
    for ob, d in zip(nb.objects, p):
        if nb.cname(ob.cls) == "TMapArea":
            addon = nb.objects[d["AddOn"].v.index]
            check(nb.cname(addon.cls) == "TGameDesignAddOn_IAStratZoneInfos", f"{zone_file}: unexpected add-on")
            areas.append((d["BasePolygon2D"].v, d["Center"],
                          [(nb.pname(pi), plain(v)) for pi, v in addon.props]))
    cb, _, _ = decode(cache_raw)
    entries = []
    for ob in cb.objects:
        if cb.cname(ob.cls) == "TZoneToZoneCost":
            d = {cb.pname(pi): v for pi, v in ob.props}
            check(set(d) <= {"NavGraph", "ZoneStartTag", "ZoneEndTag", "StartCenter", "EndCenter", "Cost"},
                  f"{cache_file}: unexpected TZoneToZoneCost props {sorted(d)}")
            entries.append((d.get("NavGraph"), cb.strings[d["ZoneStartTag"].v].decode("latin-1"),
                            cb.strings[d["ZoneEndTag"].v].decode("latin-1"),
                            d["StartCenter"], d["EndCenter"], d["Cost"]))
    return areas, entries


def area_name(area) -> str:
    return next(v.text for k, v in area[2] if k == "Name")


def area_bbox(area) -> Box:
    xs, ys = [pt.v[0] for pt in area[0]], [pt.v[1] for pt in area[0]]
    return Box(min(xs), min(ys), max(xs), max(ys))


def box_within(inner: Box, outer: Box) -> bool:
    """Whether the box `inner` lies inside `outer` (both x0, y0, x1, y1), edges included."""
    return outer[0] <= inner[0] and inner[2] <= outer[2] and outer[1] <= inner[1] and inner[3] <= outer[3]


def area_ring(area) -> list[tuple[float, float]]:
    """An AI tile's own polygon (read_ia_grid's area, its BasePolygon2D): the vertices in order, the ring open. Stock's
    tiles are not all rectangles: some are L shapes and steps of 6 to 12 vertices."""
    ring = [tuple(pt.v[:2]) for pt in area[0]]
    return ring[:-1] if len(ring) > 1 and ring[0] == ring[-1] else ring


def ring_area(ring: list) -> float:
    """The area of an open ring (the shoelace formula), positive when it runs anticlockwise."""
    return sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(ring, [*ring[1:], *ring[:1]])) / 2


def is_rectilinear(ring: list) -> bool:
    """Whether every edge of an open ring is horizontal or vertical."""
    return all(a[0] == b[0] or a[1] == b[1] for a, b in zip(ring, [*ring[1:], *ring[:1]]))


def tiles_cover(rings: list, box: Box) -> bool:
    """Whether the open rings `rings`, each simple and rectilinear (is_rectilinear), tile `box` (x0, y0, x1, y1)
    exactly: every point of the box lies in exactly one ring, and no ring reaches outside it. Exact, with no tolerance:
    the plane is cut into cells by every vertex's x and y and the box's edges, and each ring's winding number is
    counted cell by cell, so a gap or an overlap of any size fails."""
    x0, y0, x1, y1 = box
    xs = sorted({x0, x1, *(p[0] for r in rings for p in r)})
    ys = sorted({y0, y1, *(p[1] for r in rings for p in r)})
    col, row = {x: i for i, x in enumerate(xs)}, {y: j for j, y in enumerate(ys)}
    count = [[0] * (len(xs) - 1) for _ in ys[1:]]
    for ring in rings:
        turn = 1 if ring_area(ring) > 0 else -1
        steps: dict[int, dict[int, int]] = {}         # row -> column -> change of the winding number there
        for (ax, ay), (bx, by) in zip(ring, [*ring[1:], *ring[:1]]):
            if ay == by:
                continue
            step = turn if by < ay else -turn           # anticlockwise, a downward edge has the inside on its east
            for j in range(row[min(ay, by)], row[max(ay, by)]):
                at = steps.setdefault(j, {})
                at[col[ax]] = at.get(col[ax], 0) + step
        for j, at in steps.items():
            winding, cols = 0, sorted(at)
            for i, end in zip(cols, [*cols[1:], len(xs) - 1]):
                winding += at[i]
                if winding not in (0, 1):
                    return False
                for c in range(i, end):
                    count[j][c] += winding
    inside_x, inside_y = range(col[x0], col[x1]), range(row[y0], row[y1])
    return all(n == (j in inside_y and i in inside_x) for j, cells in enumerate(count) for i, n in enumerate(cells))


def ia_grid_subset(areas: list, entries: list, box: Box) -> tuple[list, list]:
    """The part of a map's AI grid (read_ia_grid's areas and entries) under a rectangular playable zone `box`
    (x0, y0, x1, y1): the areas whose tile, its own polygon, lies inside it (every vertex does, which is its bbox
    lying inside it), and the path-cache entries between two of them, in their order. These are the ia_zone_graph and
    path_cache_graph inputs of a playable zone smaller than the map (gates.check_grid_subset holds the cut to the
    tile-aligned convention, and the kept grid to stock's rule)."""
    kept = [a for a, b in zip(areas, map(area_bbox, areas)) if box_within(b, box)]
    names = {area_name(a) for a in kept}
    return kept, [e for e in entries if e[1] in names and e[2] in names]
