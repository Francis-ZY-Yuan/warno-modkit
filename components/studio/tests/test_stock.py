"""Tests for what the app reads of the game: with stock data where it is there, and without it."""
from __future__ import annotations

import os
import struct
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from xml.etree import ElementTree

from fastapi import FastAPI
from fastapi.testclient import TestClient

from modkit.core import edat, gamebuild, paths
from modkit.core.models import Box
from modkit.ops import LIST_DICS
from modkit.ops import gates
from modkit.ops.maps import GEISA, TWIN_CITIES, TWIN_CITIES_10VS10, Cut
from modkit.ops.operation import doc as opdoc, symbols
from modkit.studio import routes_stock, stock

PICTURE = paths.skip_unless_extracted(*GEISA.picture("Minimap").split("/"))
DETAILS = paths.skip_unless_extracted(*GEISA.details.split("/"))
TWIN = paths.skip_unless_extracted(*TWIN_CITIES.details.split("/"))
TWIN_WHOLE = paths.skip_unless_extracted(*TWIN_CITIES_10VS10.details.split("/"))
NAMES = paths.skip_unless_extracted(*LIST_DICS["UNITS"].format(lang="US").split("/"))
GAME = paths.skip_unless_game_dir("Mods", "ModData", "base.zip")


class WithoutStock(unittest.TestCase):
    def setUp(self):
        missing = os.path.join(os.path.dirname(__file__), "no-such-folder")
        patcher = mock.patch.dict(os.environ, {paths.ENV_EXTRACTED: missing, paths.ENV_GAME_DIR: missing})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_status_says_so(self):
        status = stock.status()
        self.assertEqual((status["configured"], status["game_build"], status["verified"]), (False, None, False))
        self.assertIn("warno-setup", status["message"])
        self.assertNotIn("no-such-folder", status["message"])
        self.assertEqual(status["install"], {"found": False, "build": None})
        self.assertEqual(status["verified_builds"], list(gamebuild.VERIFIED_BUILDS))

    def test_maps_have_their_size_and_no_ring(self):
        self.assertIn({"id": "Geisa", "size": [768, 1024], "playable": [], "layouts": {"_4x3_geisa_10vs10_CONQ": []}},
                      stock.maps())
        (twin,) = [m for m in stock.maps() if m["id"] == "TwinCities"]
        self.assertEqual(list(twin["layouts"]), ["SM_SU_3x3_TwinCities_03", "_3x3_TwinCities_10vs10_CONQ"])

    def test_pictures(self):
        with self.assertRaises(OSError):
            stock.map_picture("Geisa")
        for map_id, kind in (("Atlantis", "Preview"), ("Geisa", "Cover")):
            with self.subTest(map=map_id, kind=kind), self.assertRaises(KeyError):
                stock.map_picture(map_id, kind)


class WithStock(unittest.TestCase):
    @DETAILS
    def test_the_playable_ring_is_open_and_on_the_map(self):
        (geisa,) = [m for m in stock.maps() if m["id"] == "Geisa"]
        ring = geisa["playable"]
        self.assertGreaterEqual(len(ring), 3)
        self.assertNotEqual(ring[0], ring[-1])
        self.assertTrue(all(0 <= x <= 768 and 0 <= y <= 1024 for x, y in ring))

    @PICTURE
    def test_the_picture_is_a_png_of_the_maps_size(self):
        png = stock.map_picture("Geisa", "Minimap")
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(struct.unpack(">II", png[16:24]), (768, 1024))

    @GAME
    def test_units(self):
        hits = stock.units("abrams us", limit=5)
        self.assertTrue(0 < len(hits) <= 5)
        self.assertTrue(all("abrams" in h["id"].lower() and "us" in h["id"].lower() for h in hits))
        self.assertEqual(stock.units("M1A1HA_Abrams_US")[0], stock.unit("M1A1HA_Abrams_US"))
        self.assertEqual(stock.units("no such unit at all"), [])
        self.assertEqual(len(stock.units()), 50)

    @GAME
    def test_every_unit_has_a_side_a_kind_and_a_symbol(self):
        rows = stock.units(limit=9999)
        self.assertGreater(len(rows), 1000)
        self.assertEqual({r["side"] for r in rows}, {"NATO", "PACT"})
        self.assertLessEqual({r["symbol"] for r in rows}, set(symbols.ICONS))
        found = {u: stock.unit(u) for u in ("M1A1HA_Abrams_US", "Rifles_US", "T80BV_SOV", "FOB_US")}
        self.assertEqual({u: (r["side"], r["kind"], r["symbol"]) for u, r in found.items()}, {
            "M1A1HA_Abrams_US": ("NATO", "tank", "armor"), "Rifles_US": ("NATO", "infantry", "infantry"),
            "T80BV_SOV": ("PACT", "tank", "armor"), "FOB_US": ("NATO", "logistics", "logistics")})
        with self.assertRaises(KeyError):
            stock.unit("No_Such_Unit")

    @GAME
    def test_every_unit_has_a_nation_a_category_and_a_cost(self):
        rows = stock.units(limit=9999)
        self.assertEqual([r["id"] for r in rows if not (r["nation"] and r["category"] and r["cost"])], [])
        self.assertEqual({r["category"] for r in rows}, {key for key, _ in stock.CATEGORIES.values()})
        self.assertTrue(stock.unit("T80BV_CMD_SOV")["command"])
        self.assertFalse(stock.unit("T80BV_SOV")["command"])
        self.assertTrue(stock.unit("M113A3_US")["carries"])

    @GAME
    def test_filters_combine(self):
        want = {"side": "PACT", "nation": "SOV", "category": "tanks", "division": "SOV_79_Gds_Tank"}
        hits = stock.units("t80", 9999, **want)
        self.assertIn("T80BV_SOV", [h["id"] for h in hits])
        for h in hits:
            self.assertEqual((h["side"], h["nation"], h["category"]), ("PACT", "SOV", "tanks"))
            self.assertIn("SOV_79_Gds_Tank", [d["id"] for d in h["divisions"]])
        self.assertTrue(all(not h["divisions"] for h in stock.units(limit=99, division="none")))
        for name in want:
            with self.subTest(filter=name), self.assertRaisesRegex(ValueError, f"no {name} Atlantis; there are: "):
                stock.units(**{name: "Atlantis"})

    @GAME
    def test_facets_count_what_each_choice_would_leave(self):
        want = {"nation": "SOV", "category": "tanks"}
        facets = stock.unit_facets(**want)
        self.assertEqual(facets["total"], len(stock.units(limit=9999, **want)))
        for facet, name in (("nations", "nation"), ("categories", "category"), ("divisions", "division")):
            for row in facets[facet][::7]:
                with self.subTest(facet=facet, id=row["id"]):
                    self.assertEqual(row["count"], len(stock.units(limit=9999, **{**want, name: row["id"]})))
        sides = {d["id"]: d["side"] for d in facets["divisions"]}
        self.assertGreater(len(sides), 50)
        for r in stock.units(limit=9999):    # no division fields a unit of the other side
            self.assertLessEqual({sides[d["id"]] for d in r["divisions"]}, {r["side"]})

    @GAME
    @NAMES
    def test_names_are_the_games_own_and_found(self):
        unit = stock.unit("M1A1HA_Abrams_US")
        self.assertNotEqual(unit["name"], unit["label"])
        self.assertIn(unit, stock.units(unit["name"]))
        self.assertEqual(stock.unit("M1A1HA_Abrams_US", "no/US")["name"], unit["label"])

    @GAME
    @NAMES
    def test_a_unit_picture_is_kept_in_the_data_folder(self):
        with tempfile.TemporaryDirectory() as data, mock.patch.dict(os.environ, {paths.ENV_DATA: data}):
            self.assertEqual(stock.unit("T80BV_SOV")["image"], "/api/units/T80BV_SOV/image")
            png = stock.unit_picture("T80BV_SOV")
            self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertEqual([p.read_bytes() for p in Path(data).rglob("*.png")], [png])
            self.assertEqual(stock.unit_picture("T80BV_SOV"), png)
            with self.assertRaises(KeyError):
                stock.unit_picture("No_Such_Unit")

    @DETAILS
    @TWIN
    def test_cuts(self):
        """Every map has some, each inside it; Twin Strike's is one of them, and the nearest to a box dragged near it."""
        for map_id, on in opdoc.stock_maps().items():
            with self.subTest(map=map_id):
                boxes, (w, h) = stock.cuts(map_id), on.minimap_px
                self.assertTrue(boxes)
                self.assertTrue(all(-1 < x0 < x1 < w + 1 and -1 < y0 < y1 < h + 1 for x0, y0, x1, y1 in boxes))
        # Only another tile's own edge, 1/8 px along the same seam, holds every tile of this one.
        self.assertTrue(any(max(abs(a - b) for a, b in zip(box, (0, 211.603, 216.125, 523.603))) < 0.01
                            for box in stock.cuts("TwinCities")))
        near = stock.nearest_cut("TwinCities", [6, 150, 210, 520])
        self.assertTrue(all(abs(a - b) < 0.5 for a, b in zip(near, (0, 146, 216, 524))), near)
        with self.assertRaises(KeyError):
            stock.cuts("Atlantis")

    @DETAILS
    @TWIN
    def test_cuts_measure_the_tiles_by_their_polygons(self):
        """The tiles cover a cut by their own polygons, not their bounding boxes, so both maps have more cuts than the
        bounding boxes allowed (762 and 527), the largest now the whole layout; every one passes the build's rule."""
        for map_id, before, largest in (("TwinCities", 762, [0.0, 145.6027, 432.125, 768.0]),
                                        ("Geisa", 527, [0.0426, 0.0637, 767.9184, 1023.8387])):
            with self.subTest(map=map_id):
                on, boxes = opdoc.stock_maps()[map_id], stock.cuts(map_id)
                self.assertGreater(len(boxes), before)
                self.assertEqual(boxes[0], largest)
                areas, entries = on.ia_grid()
                for px in boxes:
                    gates.check_grid_subset(areas, entries, Cut(on, Box(*px)).box(areas), seam=on.grid_seam)


    @TWIN_WHOLE
    def test_twin_cities_whole_map_layout_is_cut_anywhere(self):
        """A new Operation's layout of Twin Cities, its whole map, has cuts all over it, the largest the whole map; every
        one passes the build's rule. None of them has been played."""
        layout = TWIN_CITIES_10VS10.layout
        boxes = stock.cuts("TwinCities", layout)
        self.assertGreater(len(boxes), 1500)
        self.assertEqual(boxes[0], [0.0, 0.0, 768.0, 768.0])
        self.assertEqual((min(b[0] for b in boxes), min(b[1] for b in boxes)), (0.0, 0.0))
        self.assertEqual((max(b[2] for b in boxes), max(b[3] for b in boxes)), (768.0, 768.0))
        areas, entries = TWIN_CITIES_10VS10.ia_grid()
        for px in boxes:
            gates.check_grid_subset(areas, entries, Cut(TWIN_CITIES_10VS10, Box(*px)).box(areas),
                                    seam=TWIN_CITIES_10VS10.grid_seam)
        self.assertEqual(stock.nearest_cut("TwinCities", [60, 670, 760, 765], layout), [66.0, 672.0, 768.0, 768.0])
        (twin,) = [m for m in stock.maps() if m["id"] == "TwinCities"]
        ring = twin["layouts"][layout]
        self.assertEqual((min(x for x, _ in ring), max(x for x, _ in ring)), (0, 768))
        self.assertNotEqual(twin["playable"], ring)
        with self.assertRaises(KeyError):
            stock.cuts("TwinCities", "Atlantis")


class NewestArchive(unittest.TestCase):
    """A unit picture's atlas file is read from the archive of the newest revision, the innermost all-digit folder of
    its path (edat.revision_of, as setup reads the install); two archives of one revision are refused."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        stock._archives.cache_clear()
        self.addCleanup(stock._archives.cache_clear)

    def dat(self, rel: str, *inner: str) -> str:
        path = os.path.join(self.tmp.name, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        edat.write_edat(path, [(name, rel.encode()) for name in inner])
        return path

    def test_the_newest_revision_wins(self):
        page, other = "PC/Atlas/UnitIcons-NATO/a.tgv", "PC/Atlas/UnitIcons-PACT/b.tgv"
        self.dat("100/ZZ_9.dat", page, other)
        newest = self.dat("100/200/ZZ_1.dat", page)
        self.dat("100/200/Other/ZZ_2.dat", "PC/Elsewhere/c.tgv")
        found = stock._archives(self.tmp.name)
        self.assertEqual(set(found), {page, other})
        self.assertEqual(found[page][0], newest)
        self.assertEqual(edat.read_entry(*found[other]), b"100/ZZ_9.dat")

    def test_one_revision_twice_is_refused(self):
        self.dat("100/ZZ_1.dat", "PC/Atlas/UnitIcons-NATO/a.tgv")
        self.dat("100/ZZ_2.dat", "PC/Atlas/UnitIcons-NATO/a.tgv")
        with self.assertRaisesRegex(ValueError, "revision 100 has it in both"):
            stock._archives(self.tmp.name)


class Symbols(unittest.TestCase):
    def test_every_symbol_is_drawn_for_both_sides(self):
        table = symbols.table()
        self.assertEqual(set(table["frames"]), {"player", "enemy"})
        for key, icon in table["icons"].items():
            for side in table["frames"]:
                with self.subTest(symbol=key, side=side):
                    ElementTree.fromstring(f"<g>{table['frames'][side]}{icon[side]}</g>")
        used = [symbol for _, symbol in (*symbols.KINDS.values(), symbols.DRONE, symbols.BUILDING)]
        self.assertEqual(set(used), set(table["icons"]))


class Routes(unittest.TestCase):
    def setUp(self):
        def listed(q, limit, lang, **wanted):
            if wanted["nation"] == "Atlantis":
                raise ValueError("no nation Atlantis")
            return [{"q": q, "limit": limit, "lang": lang, **wanted}]
        fake = SimpleNamespace(units=listed, unit_facets=lambda q, lang, **wanted: {"q": q, "lang": lang, **wanted}, unit=lambda u, lang: {"id": {"A": "A"}[u], "name": lang},
                               unit_picture=lambda u: {"A": b"png"}[u], cuts=lambda m, layout: {("M", None): [[0, 0, 1, 1]], ("M", "L"): [[0, 0, 2, 2]]}[m, layout])
        app = FastAPI()
        app.include_router(routes_stock.routes(fake))
        self.http = TestClient(app)

    def test_answers(self):
        self.assertEqual(self.http.get("/api/units/A?lang=SC").json(), {"id": "A", "name": "SC"})
        image = self.http.get("/api/units/A/image")
        self.assertEqual((image.content, image.headers["content-type"]), (b"png", "image/png"))
        self.assertEqual(self.http.get("/api/maps/M/cuts").json(), {"boxes": [[0, 0, 1, 1]]})
        self.assertEqual(self.http.get("/api/maps/M/cuts?layout=").json(), {"boxes": [[0, 0, 1, 1]]})
        self.assertEqual(self.http.get("/api/maps/M/cuts?layout=L").json(), {"boxes": [[0, 0, 2, 2]]})
        self.assertEqual(self.http.get("/api/symbols").json(), symbols.table())

    def test_the_list_and_its_facets(self):
        wanted = {"side": "NATO", "nation": None, "division": "D", "category": "tanks"}
        ask = "q=a&lang=FR&side=NATO&division=D&category=tanks"
        self.assertEqual(self.http.get(f"/api/units?limit=3&{ask}").json(), [{"q": "a", "limit": 3, "lang": "FR", **wanted}])
        self.assertEqual(self.http.get(f"/api/units/facets?{ask}").json(), {"q": "a", "lang": "FR", **wanted})
        self.assertEqual(self.http.get("/api/units?nation=Atlantis").status_code, 422)

    def test_unknown(self):
        for path in ("units/B", "units/B/image", "maps/N/cuts"):
            with self.subTest(path=path):
                self.assertEqual(self.http.get(f"/api/{path}").status_code, 404)


if __name__ == "__main__":
    unittest.main()
