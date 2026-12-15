"""Tests for modkit.ops.units: the unit database's ids and what it says of each unit, on a synthetic archive."""
from __future__ import annotations

import os
import tempfile
import unittest
import zipfile
from unittest import mock

from modkit.core.gates import CheckError
from modkit.ops import gates, units

UNITS = """\
export Descriptor_Unit_Cmd_A is TEntityDescriptor
(
    ModulesDescriptors = [
        TTagsModuleDescriptor( Coalition = ECoalition/TWargameCoalition/NATO ),
        TStrategicDataModuleDescriptor( UnitAttackValue = 0 ETypeStrategicDetailedCount/Armor ),
        TCommanderModuleDescriptor(),
        TUnitUIModuleDescriptor
        (
            NameToken = 'ABCDEFGHIJ'
            ButtonTexture = 'Texture_Button_Unit_Cmd_A'
            UnitRole = 'tank'
            MotherCountry = 'US'
        ),
        TProductionModuleDescriptor( FactoryType = Factory/Tanks ProductionRessourcesNeeded = MAP [ ( $/GFX/Resources/Resource_CommandPoints, 120 ) ] ),
    ]
)
export Descriptor_Unit_Drone_B is TEntityDescriptor
(
    ModulesDescriptors = [
        TTagsModuleDescriptor( Coalition = ECoalition/TWargameCoalition/PACT ),
        TTransporterModuleDescriptor(),
        TUnitUIModuleDescriptor( UnitRole = 'uav' ),
    ]
)
Template_Thing is TThing
(
)
"""
BUILDINGS = "export Descriptor_Unit_FOB_X is TEntityDescriptor\n(\n)\n"
BANK = ('("Texture_Button_Unit_Cmd_A", MAP [( ~/ComponentState/Normal, TUIResourceTexture( FileName = '
        '"GameData:/Assets/2D/Interface/UseOutGame/Division/Units/Cmd_A.png" ) )]),\n')


class Units(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.zip = os.path.join(self.tmp.name, "base.zip")
        with zipfile.ZipFile(self.zip, "w") as z:
            z.writestr(units.UNIT_DATABASE[0], UNITS)
            z.writestr(units.UNIT_DATABASE[1], BUILDINGS)
            z.writestr(units.BUTTON_TEXTURES, BANK)
        for cached in (units._unit_ids, units._unit_facts, units._commander_units, units.database_text):
            cached.cache_clear()
            self.addCleanup(cached.cache_clear)

    def test_ids_are_bare_and_sorted(self):
        with self.assertRaisesRegex(CheckError, "only 3 unit descriptors found"):    # unit_database's own check
            units.unit_ids(self.zip)
        real = units.unit_database
        with mock.patch.object(units, "unit_database", lambda archive: real(archive, minimum=3)):
            self.assertEqual(units.unit_ids(self.zip), ("Cmd_A", "Drone_B", "FOB_X"))

    def test_facts(self):
        facts = units.unit_facts(self.zip)
        self.assertEqual(set(facts), {"Cmd_A", "Drone_B", "FOB_X"})
        self.assertEqual(facts["Cmd_A"], units.UnitFacts(
            "NATO", "Armor", "tank", "ABCDEFGHIJ", "GameData:/Assets/2D/Interface/UseOutGame/Division/Units/Cmd_A.png",
            "US", "Tanks", 120, True, False))
        self.assertEqual(facts["Drone_B"], units.UnitFacts("PACT", "", "uav", "", "", "", "", None, False, True))
        self.assertEqual(facts["FOB_X"], units.UnitFacts("", "", "", "", "", "", "", None, False, False))

    def test_the_commander_test_is_one(self):
        """The gates' commander set and the facts' flag are the same test."""
        commanders = gates.commander_units(self.zip)
        self.assertEqual(commanders, {units.UNIT_PREFIX + "Descriptor_Unit_Cmd_A"})
        self.assertEqual({units.UNIT_PREFIX + "Descriptor_Unit_" + u for u, f in units.unit_facts(self.zip).items()
                          if f.command}, commanders)

    def test_the_gates_read_through_units(self):
        self.assertIs(gates.unit_database, units.unit_database)
        self.assertIs(gates.commander_units, units.commander_units)
        self.assertEqual(gates.unit_database(self.zip, minimum=3), {units.UNIT_PREFIX + "Descriptor_Unit_" + u
                                                                    for u in ("Cmd_A", "Drone_B", "FOB_X")})


if __name__ == "__main__":
    unittest.main()
