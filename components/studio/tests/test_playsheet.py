"""Tests for modkit.studio.playsheet: the lines a document gives, their order, and the page."""
import unittest

from modkit.studio import opdoc
from modkit.studio.playsheet import play_sheet, sheet_markdown

TRIAL = {"n": 3, "game_build": "999", "verified": False}


def document(*beats, **more):
    doc = opdoc.to_json(opdoc.new("Hold On", "Geisa"))
    doc["flow"]["beats"] = list(beats)
    return doc | more


def beat(id_, at_s, kind="wave", **params):
    return {"id": id_, "kind": kind, "at_s": at_s, "label": "", "params": params}


class PlaySheetTest(unittest.TestCase):
    def test_a_new_document(self):
        sheet = play_sheet(document())
        self.assertEqual([line["id"] for line in sheet["lines"]],
                         ["menu", "intro", "forces-player", "objective", "end-win", "end-loss"])
        lines = {line["id"]: line for line in sheet["lines"]}
        self.assertIn("Hold On", lines["menu"]["watch"])
        self.assertIn("Hold the position", lines["intro"]["watch"])
        self.assertIn("Hold here", lines["forces-player"]["watch"])
        self.assertIn("10:00", lines["objective"]["watch"])
        self.assertEqual(lines["end-win"]["at_s"], 600)
        self.assertEqual(sheet["mod_folder"], "HoldOn")

    def test_beats_are_in_the_order_they_happen(self):
        units = [{"unit": "SomeTank", "count": 2, "transport": None}]
        doc = document(beat("late", 300, units=units, spawn="HOLD", side="ally"),
                       beat("early", 60, kind="hint", text="ho_warn"),
                       beat("new", 90, kind="something_new"))
        doc["texts"]["Scripting/Localization"]["ho_warn"] = {"US": "Look north."}
        lines = [line for line in play_sheet(doc)["lines"] if line["group"] == "beat"]
        self.assertEqual([(line["id"], line["where"]) for line in lines],
                         [("beat-early", "/flow/beats/1"), ("beat-new", "/flow/beats/2"),
                          ("beat-late", "/flow/beats/0")])
        self.assertEqual(lines[0]["watch"], "A hint reads “Look north.”.")
        self.assertIn("something_new", lines[1]["watch"])
        self.assertIn("Friendly units appear at Hold here: 2× SomeTank. They drive to Hold here.", lines[2]["watch"])
        self.assertIn("6:00", lines[2]["readings"][0])

    def test_a_deck_adds_the_deployment_phase(self):
        sheet = play_sheet(document(deck=[{"unit": "SomeTank", "count": 4, "transport": None}]))
        self.assertEqual(sheet["clock"], "Launch battle")
        self.assertIn("deployment", [line["id"] for line in sheet["lines"]])
        self.assertIn("4× SomeTank", sheet["lines"][2]["watch"])

    def test_an_unknown_recipe_still_gets_an_ending(self):
        doc = document()
        doc["flow"] = {"recipe": "other", "params": {}, "beats": []}
        self.assertEqual(play_sheet(doc)["lines"][-1]["id"], "end")

    def test_the_page(self):
        page = sheet_markdown(play_sheet(document()), TRIAL)
        self.assertIn("# Hold On: play sheet, trial 3", page)
        self.assertIn("999, which the kit has not been verified on", page)
        self.assertIn("**Victory (10:00).**", page)
        self.assertLess(page.index("Does it load"), page.index("How it ends"))


if __name__ == "__main__":
    unittest.main()
