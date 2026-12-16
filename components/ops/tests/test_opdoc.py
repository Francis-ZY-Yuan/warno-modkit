"""Tests for the operation document: new, load and save, and its patches."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from modkit.ops import maps
from modkit.ops.operation import doc as opdoc
from modkit.ops.operation.doc import PatchError


class File(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "op" / "operation.json"

    def test_round_trip_and_layout(self):
        doc = opdoc.new("Hold the Neck", "Geisa")
        doc.texts[opdoc.DIALOG_DICT]["ht_intro"]["SC"] = "坚守"
        opdoc.save(doc, self.path)
        raw = self.path.read_bytes()
        self.assertEqual(opdoc.load(self.path), doc)
        self.assertNotIn(b"\r", raw)
        self.assertTrue(raw.startswith(b'{\n  "format": 1,\n  "identity"'))
        self.assertIn("坚守", raw.decode("utf-8"))
        self.assertIn('"at": [\n        384,\n', raw.decode("utf-8"))     # whole numbers stay whole
        opdoc.save(opdoc.load(self.path), self.path)
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual([p.name for p in self.path.parent.iterdir()], ["operation.json"])

    def test_the_designs_example_loads(self):
        doc = opdoc.OpDoc.model_validate({
            "format": 1,
            "identity": {"name": "My Operation", "scenario": "challenge_MyOperation", "mod_folder": "MyOperation",
                         "prefix": "mo"},
            "map": {"stock": "Geisa", "cut": None},
            "points": [{"id": "NECK_MID", "at": [412, 530], "label": "Neck mid"}],
            "zones": [{"id": "PL_BLUE", "kind": "command", "side": "player", "ring": [[1, 2], [3, 4], [5, 6]],
                       "points": 1}],
            "forces": {"player": [{"unit": "M1A1HA_Abrams_US", "count": 1, "transport": None, "spawn": "NECK_MID",
                                   "xp": 0}], "enemy": []},
            "deck": [{"unit": "M1A1HA_Abrams_US", "count": 2, "transport": None, "xp": 0}],
            "flow": {"recipe": "hold", "params": {"hold_at": "NECK_MID", "hold_s": 600},
                     "beats": [{"id": "wave1", "kind": "wave", "at_s": 240, "label": "Wave 1", "params": {}}]},
            "texts": {"Scripting/Dialog": {"mo_intro": {"US": "Hold the neck."}}}})
        self.assertEqual(doc.points[0].at, (412, 530))

    def test_a_file_that_is_no_document_is_a_value_error(self):
        self.path.parent.mkdir()
        for text in ("{", "{}", json.dumps({**opdoc.to_json(opdoc.new("x", "Geisa")), "format": 2})):
            self.path.write_text(text, encoding="utf-8")
            with self.subTest(text=text[:10]), self.assertRaises(ValueError):
                opdoc.load(self.path)


class New(unittest.TestCase):
    def test_identity_from_the_name(self):
        for name, folder, prefix in (("Hold the Neck", "HoldTheNeck", "ht"), ("Anvil", "Anvil", "an"),
                                     ("2nd Try", "Op2ndTry", "op"), ("开门", "Operation", "op")):
            with self.subTest(name=name):
                i = opdoc.new(name, "Geisa").identity
                self.assertEqual((i.name, i.scenario, i.mod_folder, i.prefix),
                                 (name, f"challenge_{folder}", folder, prefix))

    def test_unknown_map(self):
        with self.assertRaisesRegex(ValueError, "Atlantis.*Geisa"):
            opdoc.new("x", "Atlantis")

    def test_a_new_document_names_the_newest_layout(self):
        """Twin Cities' whole map for a new document; a document without map.layout keeps the map's first, the small
        layout every document before it played on."""
        self.assertEqual(opdoc.new("x", "TwinCities").map.layout, "_3x3_TwinCities_10vs10_CONQ")
        self.assertIs(opdoc.stock_map(opdoc.new("x", "TwinCities").map), maps.TWIN_CITIES_10VS10)
        self.assertEqual(opdoc.new("x", "Geisa").map.layout, maps.GEISA.layout)
        old = opdoc.MapRef.model_validate({"stock": "TwinCities", "cut": None})
        self.assertIsNone(old.layout)
        self.assertIs(opdoc.stock_map(old), maps.TWIN_CITIES)
        self.assertEqual(opdoc.stock_maps(), {"Geisa": maps.GEISA, "TwinCities": maps.TWIN_CITIES})
        with self.assertRaisesRegex(KeyError, "unknown layout 'Atlantis' of the map TwinCities"):
            opdoc.stock_map(opdoc.MapRef(stock="TwinCities", layout="Atlantis"))
        with self.assertRaisesRegex(KeyError, "unknown map 'Atlantis'"):
            opdoc.stock_map(opdoc.MapRef(stock="Atlantis"))


class Patch(unittest.TestCase):
    def setUp(self):
        self.doc = opdoc.new("Hold the Neck", "Geisa")

    def test_add_replace_remove(self):
        point = {"id": "B", "at": [1.5, 2]}
        doc = opdoc.apply_patch(self.doc, [
            {"op": "add", "path": "/points/0", "value": point},
            {"op": "add", "path": "/points/-", "value": {**point, "id": "C"}},
            {"op": "replace", "path": "/points/1/at/0", "value": 7},
            {"op": "remove", "path": "/points/2"},
            {"op": "add", "path": "/texts/Scripting~1Dialog/ht_more", "value": {"US": "a"}}])
        self.assertEqual([(p.id, p.at) for p in doc.points], [("B", (1.5, 2)), ("HOLD", (7, 512))])
        self.assertEqual(doc.texts["Scripting/Dialog"]["ht_more"], {"US": "a"})
        self.assertEqual(self.doc, opdoc.new("Hold the Neck", "Geisa"))          # the given document is left alone

    def test_the_patch_is_not_shared_with_the_document(self):
        patch = [{"op": "add", "path": "/flow/params/extra", "value": [1]},
                 {"op": "add", "path": "/flow/params/extra/-", "value": 2}]
        self.assertEqual(opdoc.apply_patch(self.doc, patch).flow.params["extra"], [1, 2])
        self.assertEqual(patch[0]["value"], [1])

    def test_bad_patches(self):
        cases = {
            "not a list": {"op": "add"},
            "not an operation": ["add"],
            "unsupported": [{"op": "move", "from": "/deck", "path": "/zones"}],
            "no value": [{"op": "add", "path": "/deck/-"}],
            "no path": [{"op": "remove"}],
            "not a pointer": [{"op": "remove", "path": "deck"}],
            "bad escape": [{"op": "remove", "path": "/texts/a~2"}],
            "missing key": [{"op": "replace", "path": "/identity/nope", "value": 1}],
            "missing parent": [{"op": "add", "path": "/nope/x", "value": 1}],
            "index past the end": [{"op": "replace", "path": "/points/1", "value": {}}],
            "add past the end": [{"op": "add", "path": "/points/2", "value": {}}],
            "leading zero": [{"op": "remove", "path": "/points/00"}],
            "negative": [{"op": "remove", "path": "/points/-1"}],
            "dash": [{"op": "remove", "path": "/points/-"}],
            "into a number": [{"op": "add", "path": "/format/x", "value": 1}],
            "whole document": [{"op": "remove", "path": ""}],
            "unknown field": [{"op": "add", "path": "/points/0/colour", "value": "red"}],
            "wrong type": [{"op": "replace", "path": "/points/0/at", "value": "here"}],
            "required field": [{"op": "remove", "path": "/identity/name"}],
            "other format": [{"op": "replace", "path": "/format", "value": 2}],
        }
        for name, patch in cases.items():
            with self.subTest(patch=name), self.assertRaises(PatchError):
                opdoc.apply_patch(self.doc, patch)

    def test_an_invalid_result_names_the_field(self):
        with self.assertRaisesRegex(PatchError, "/points/0/at"):
            opdoc.apply_patch(self.doc, [{"op": "replace", "path": "/points/0/at", "value": "here"}])


if __name__ == "__main__":
    unittest.main()
