"""Tests for modkit.studio.mapview and the tool over it."""
import os
import tempfile
import unittest
from pathlib import Path

import httpx
from mcp.types import ImageContent

import test_mcp_server
from modkit.core import tgv
from modkit.studio import mapview


def picture(width, height):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "x.png")
        tgv.write_png(path, width, height, b"\x20\x40\x60" * (width * height), channels=3)
        return Path(path).read_bytes()


class MapViewTest(test_mcp_server.McpCase):
    def test_a_part_is_enlarged_and_its_grid_named(self):
        data, about = mapview.view(picture(80, 160), (40, 80), (10, 20, 30, 60),
                                   [("Z", mapview.PLAYER, [(12, 22), (28, 22), (28, 40)])], {"P": (mapview.POINT, (20, 50))})
        self.assertEqual(about, {"box": [10, 20, 30, 60], "pixels_per_unit": 12, "grid": 10})
        self.assertEqual(mapview._read_png(data)[:2], (240, 480))
        self.assertRaises(ValueError, mapview.view, picture(8, 8), (40, 80), (50, 0, 60, 10))

    def test_the_tool(self):
        doc = {"map": {"stock": "M"}, "zones": [{"id": "z", "label": "", "side": "enemy", "ring": [[1, 1], [9, 1], [9, 9]]}],
               "points": [{"id": "p", "at": [5, 5]}]}
        maps = [{"id": "M", "size": [40, 80], "playable": []}]
        png = httpx.Response(200, content=picture(40, 80))
        server = self.fake({"doc": doc}, maps, png, {"doc": doc}, maps, httpx.Response(200, content=picture(40, 80)))
        got = test_mcp_server.ask(server, lambda c: c.call_tool("view_map", {"op": "a"}))
        self.assertFalse(got.is_error, got.content)
        self.assertIsInstance(got.content[0], ImageContent)
        self.assertIn("x 0 to 40, y 0 to 80", got.content[1].text)
        self.assertEqual(self.sent[2][1], "/api/maps/M/picture?kind=Minimap")
        self.assertIn("must lie on the map", self.error(server, "view_map", op="a", box=[90, 0, 99, 9]))


if __name__ == "__main__":
    unittest.main()
