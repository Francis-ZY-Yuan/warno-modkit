"""Tests for what the app reads of the game: with stock data where it is there, and without it."""
from __future__ import annotations

import os
import struct
import unittest
from unittest import mock
from xml.etree import ElementTree

from fastapi import FastAPI
from fastapi.testclient import TestClient

from modkit.core import paths
from modkit.ops.maps import GEISA
from modkit.studio import routes_stock, stock, symbols

PICTURE = paths.skip_unless_extracted(*GEISA.picture("Minimap").split("/"))
DETAILS = paths.skip_unless_extracted(*GEISA.details.split("/"))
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

    def test_maps_have_their_size_and_no_ring(self):
        self.assertIn({"id": "Geisa", "size": [768, 1024], "playable": []}, stock.maps())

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
        self.assertEqual(stock.units("M1A1HA_Abrams_US")[0], {"id": "M1A1HA_Abrams_US", "label": "M1A1HA Abrams US"})
        self.assertEqual(stock.units("no such unit at all"), [])
        self.assertEqual(len(stock.units()), 50)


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


    def test_the_route(self):
        app = FastAPI()
        app.include_router(routes_stock.routes(stock))
        self.assertEqual(TestClient(app).get("/api/symbols").json(), symbols.table())


if __name__ == "__main__":
    unittest.main()
