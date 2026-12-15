"""Tests for modkit.ops.operation.built: the forces of a mod, from a script and a level made here and from a real build."""
import tempfile
import unittest
from pathlib import Path

from modkit.ops.bricks import unit_path
from modkit.ops.graph import Imp, Node, Str, build_graph, encode, i32, u32
from modkit.ops.leveldesign import LdItem, leveldesign_graph
from modkit.ops.operation import built


def script():
    us = Node("TGDVariableCamp", [("AllianceStyle", i32(3))], export="$/GDScript/Root/us")
    sov = Node("TGDVariableCamp", [("Alliance", u32(1))], export="$/GDScript/Root/sov")
    group = Node("TGDVariableGroup", export="$/GDScript/OP/Variables/op_wave")
    many = Node("TGDVariableInteger", [("Value", i32(4))])

    def create(camp, unit, n, *group):
        return Node("TGDDescriptorCreateUnitOnPosition", [("Camp", camp), *(("Group", g) for g in group), ("NbUnit", n),
                                                          ("TypeUnit", Imp(unit_path(unit)))])
    deck = Node("TDeckDescriptor", [("DeckPackList", [Node("TDeckPackDescriptor", [
        ("UnitDescriptor", Imp(unit_path("Rifles_US"))), ("TransporterDescriptor", Imp(unit_path("M113A3_US"))),
        ("Number", i32(6))])]), ("DeckIdentifier", Str("OP_Player"))], export="$/GDScript/OP/Deck")
    root = Node("TGDRoot", [("CampList", [us, sov]), ("Actions", [
        Node("TGDDescriptorSetDeck", [("Camp", us), ("DeckIdentifier", Str("OP_Player"))]),
        Node("TGDDescriptorSetDeck", [("Camp", sov), ("DeckIdentifier", Str("STOCK"))]),
        create(sov, "T80B_SOV", i32(3), group), create(sov, "T80B_SOV", many, group), create(sov, "BMP_2_SOV", i32(2)),
        Node("TGDDescriptorAddUnitToDeck", [("Camp", us), ("NbUnitsToAdd", i32(2)), ("TypeUnit", Imp(unit_path("M1A1_Abrams_US")))])])])
    return encode(build_graph([root], [us, sov, group, deck]), "script")


def level():
    items = [LdItem("Camp_0", f"OP_North0{n}", 0.0, 0.0, "Spawn", unit="M1A1_Abrams_US", camp=0, disable_auto_spawn=n == 2)
             for n in range(3)]
    items.append(LdItem("Camp_1", "OP_Guard00", 0.0, 0.0, "Spawn", unit="T80B_SOV", camp=1))
    roots = leveldesign_graph(items, "challenge_X", "x")
    return encode(build_graph(roots, []), "level")


class TestForces(unittest.TestCase):
    def test_what_the_files_say(self):
        found = built.read_forces(script(), level())
        self.assertEqual(found["player"]["decks"], [{"name": "OP_Player", "own": True, "cards": [
            {"unit": "Rifles_US", "transport": "M113A3_US", "xp": 0, "count": 6}]}])
        self.assertEqual(found["enemy"]["decks"], [{"name": "STOCK", "own": False, "cards": []}])

        def rows(side):
            return [(g["name"], g["when"], [(u["unit"], u["count"]) for u in g["units"]]) for g in found[side]["groups"]]
        self.assertEqual(rows("player"), [
            ("OP_North", built.STANDS, [("M1A1_Abrams_US", 2)]), ("OP_North", built.HIDDEN, [("M1A1_Abrams_US", 1)]),
            ("Deck", built.CARDS, [("M1A1_Abrams_US", 2)])])
        self.assertEqual(rows("enemy"), [
            ("OP_Guard", built.STANDS, [("T80B_SOV", 1)]), ("op_wave", built.ARRIVES, [("T80B_SOV", 7)]),
            ("Others", built.ARRIVES, [("BMP_2_SOV", 2)])])
        self.assertEqual(built.in_a_line(found), "player 5 units and 1 deck card, enemy 10 units")

    def test_the_authoring_pages_order_of_battle(self):
        page = built.oob(built.read_forces(script(), level()), {"player": "blue", "enemy": "red"}.get, str.lower)
        self.assertEqual([(s["title"], s["style"]) for s in page], [("Player", "blue"), ("Enemy", "red")])
        self.assertEqual(page[0]["groups"][0]["units"], [[6, "rifles_us in m113a3_us", "Rifles_US"]])

    def test_a_folder_that_does_not_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "Scenarios").mkdir()
            (Path(tmp) / "Scenarios" / "challenge_X_Definition.dat").write_bytes(b"not a pack")
            self.assertIsNone(built.forces(Path(tmp), "challenge_X"))


if __name__ == "__main__":
    unittest.main()
