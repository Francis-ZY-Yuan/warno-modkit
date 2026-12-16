"""Tests for the compiler: the document's own checks, and, with stock data, the proof that a document equal to the
probes' `empty` op builds the same mod, byte for byte, and that decks, zones, waves and cuts pass the gates."""
from __future__ import annotations

import atexit
import dataclasses
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from modkit.core import gamebuild, packaging, paths
from modkit.core.components import installed_components
from modkit.ops import build as ops_build
from modkit.ops import gates, testing
from modkit.ops import profile as ops_profile
from modkit.ops.files import read_file
from modkit.ops.graph import decode, walk
from modkit.ops.maps import CUT_SHAPE_SOURCES, TWIN_CITIES, TWIN_CITIES_10VS10
from modkit.ops.profile import SURVIVORS
from modkit.ops.script import DEPLOY_INITIAL_PHASE
from modkit.ops.strings import load as load_strings
from modkit.ops.operation import compile as studio_compile
from modkit.ops.operation import doc as opdoc
from modkit.studio import stock

SCRIPT_DATA = paths.skip_unless_extracted("kreide_op", "challenge_Survivors_Definition")
GAME = paths.skip_unless_game_dir("Mods", "ModData", "base.zip")
OUT_ROOT = tempfile.mkdtemp(prefix="modkit-studio-tests-")
atexit.register(shutil.rmtree, OUT_ROOT, True)


def document(*patch: tuple[str, str, object], map_id: str = "Geisa") -> opdoc.OpDoc:
    """A new document with (op, path, value) rows applied."""
    return opdoc.apply_patch(opdoc.new("Hold the Neck", map_id),
                             [{"op": op, "path": path, "value": value} for op, path, value in patch])


def faults(doc: opdoc.OpDoc) -> set[tuple[str, str | None]]:
    """(check id, pointer) of every failed document check."""
    return {(c.id, c.where) for c in studio_compile.check_document(doc) if not c.ok}


def wave(**params: object) -> dict:
    return {"id": "w1", "kind": "wave", "at_s": 60, "label": "Wave", "params": params}


# A document made before map.layout: Twin Cities' small layout, which Twin Strike plays on.
OLD_LAYOUT = ("replace", "/map/layout", None)
DEPLOY = {"id": "DZ", "kind": "deploy", "side": "player", "ring": [[13, 250], [540, 250], [540, 780], [13, 780]]}


class Document(unittest.TestCase):
    def test_a_document_without_a_layout_builds_on_the_small_one(self):
        """Twin Strike's document, saved before map.layout, compiles to the profile it did: Twin Cities' small layout.
        Naming that layout changes nothing; naming the whole map moves the map's details and ground."""
        def profile(doc: opdoc.OpDoc) -> tuple:
            made = studio_compile.to_profile(doc)   # a gate and a cut's items are functions: by name, and by the cut
            return (dataclasses.replace(made, extra_gates=(), extra_items=()), [g.name for g in made.extra_gates],
                    [item.__self__ for item in made.extra_items])

        doc = opdoc.load(Path(__file__).parents[2] / "ops" / "examples" / "twin-strike" / "operation.json")
        self.assertIsNone(doc.map.layout)
        old, gates_, cut = profile(doc)
        self.assertEqual((old.map_details, old.ground_z, old.map_strings, old.map_trans),
                         (TWIN_CITIES.details, TWIN_CITIES.ground_z, {"_3x3_Railway": "_3x3_TwinCities"},
                          {"Railway": "TwinCities"}))
        self.assertEqual(gates_[-1], "grid")   # the cut's own gate
        doc.map.layout = TWIN_CITIES.layout
        self.assertEqual(profile(doc), (old, gates_, cut))
        doc.map.layout, doc.map.cut = TWIN_CITIES_10VS10.layout, None
        whole, _, _ = profile(doc)
        self.assertEqual((whole.map_details, whole.ground_z, whole.map_strings, whole.map_trans),
                         (TWIN_CITIES_10VS10.details, TWIN_CITIES_10VS10.ground_z, old.map_strings, old.map_trans))

    def test_a_new_document_passes_on_every_map(self):
        for map_id in opdoc.stock_maps():
            with self.subTest(map=map_id):
                checks = studio_compile.check_document(opdoc.new("Hold the Neck", map_id))
                self.assertEqual([c for c in checks if not c.ok], [])
                self.assertEqual(len({c.id for c in checks}), len(checks))

    def test_each_fault_is_found_where_it_is(self):
        box = [[10, 10], [20, 10], [20, 20]]
        cases = {
            "unknown spawn": ([("replace", "/forces/player/0/spawn", "NOWHERE")], "forces", "/forces/player/0/spawn"),
            "unknown hold_at": ([("replace", "/flow/params/hold_at", "NOWHERE")], "flow", "/flow/params/hold_at"),
            "no hold_s": ([("replace", "/flow/params", {"hold_at": "HOLD"})], "flow", "/flow/params/hold_s"),
            "empty ring": ([("add", "/zones/-", {"id": "Z", "kind": "command", "side": "enemy", "ring": []})],
                           "zones", "/zones/0/ring"),
            "flat ring": ([("add", "/zones/-", {"id": "Z", "kind": "command", "side": "enemy",
                                                "ring": [[1, 1], [2, 2], [3, 3]]})], "zones", "/zones/0/ring"),
            "ring off the map": ([("add", "/zones/-", {"id": "Z", "kind": "command", "side": "enemy",
                                                       "ring": [*box, [9999, 5]]})], "zones", "/zones/0/ring"),
            "point off the map": ([("replace", "/points/0/at", [-5, 10])], "points", "/points/0/at"),
            "point used twice": ([("add", "/points/-", {"id": "HOLD", "at": [1, 1]})], "points", "/points/1/id"),
            "item used twice": ([("add", "/points/-", {"id": "B", "at": [1, 1], "item": "HT_HOLD"})],
                                "items", "/points/1"),
            "bad scenario": ([("replace", "/identity/scenario", "MyOp")], "identity", "/identity/scenario"),
            "stock scenario": ([("replace", "/identity/scenario", "challenge_Survivors")],
                               "identity", "/identity/scenario"),
            "bad folder": ([("replace", "/identity/mod_folder", "a/b")], "identity", "/identity/mod_folder"),
            "unknown map": ([("replace", "/map/stock", "Atlantis")], "map", "/map/stock"),
            "cut off the map": ([("replace", "/map/cut", [0, 0, 5000, 10])], "map", "/map/cut"),
            "empty US text": ([("replace", "/texts/Scripting~1Dialog/ht_intro/US", " ")],
                              "texts", "/texts/Scripting~1Dialog/ht_intro/US"),
            "no US text": ([("replace", "/texts/Scripting~1Dialog/ht_intro", {"FR": "x"})],
                           "texts", "/texts/Scripting~1Dialog/ht_intro"),
            "unknown language": ([("add", "/texts/Scripting~1Dialog/ht_intro/XX", "x")],
                                 "texts", "/texts/Scripting~1Dialog/ht_intro/XX"),
            "deck, nowhere to deploy": ([("add", "/deck/-", {"unit": "Rifles_US"})], "deck", "/zones"),
            "deploy zone, no deck": ([("add", "/zones/-", DEPLOY)], "deck", "/deck"),
            "no player units": ([("replace", "/forces/player", [])], "forces", "/forces/player"),
            "zero units": ([("replace", "/forces/player/0/count", 0)], "forces", "/forces/player/0/count"),
            "unknown beat": ([("add", "/flow/beats/-", {"id": "b", "kind": "storm", "at_s": 1})],
                             "flow", "/flow/beats/0/kind"),
            "unknown route point": ([("add", "/flow/beats/-", wave(units=[{"unit": "T80BV_SOV"}], spawn="HOLD",
                                                                   route=["HOLD", "NOWHERE"]))],
                                    "flow", "/flow/beats/0/params/route/1"),
            "hint with no text": ([("add", "/flow/beats/-", {"id": "h", "kind": "hint", "at_s": 1,
                                                             "params": {"text": "ht_none"}})],
                                  "flow", "/flow/beats/0/params/text"),
        }
        for name, (patch, id_, where) in cases.items():
            with self.subTest(fault=name):
                self.assertIn((id_, where), faults(document(*patch)))

    def test_a_deck_lays_out_in_pages_and_platoons(self):
        cards = [{"unit": f"U{k}", "page": "Armour"} for k in range(4)]
        doc = document(("replace", "/deck", [*cards, {"unit": "V"}, {"unit": "U0", "count": 2, "page": "Armour"}]))
        layout = studio_compile._deck_layout(doc, 3)
        self.assertEqual({name: [[(c.unit, c.count) for c in p] for p in platoons] for name, platoons in layout.items()},
                         {"Armour": [[("U0", 3), ("U1", 1), ("U2", 1)], [("U3", 1)]], opdoc.DEFAULT_PAGE: [[("V", 1)]]})

    def test_deck_limits(self):
        """The game's group rules (here a Challenge's at build 212400) limit the pages and the cards on a page; without
        the stock data that gives them, the decks gate holds the deck instead."""
        too_many = ([{"unit": "U", "page": f"P{k}"} for k in range(6)], [{"unit": f"U{k}"} for k in range(19)])
        for rules, found in ((gates.DeckRules(pages=5, platoons=6, packs=3), True), (None, False)):
            with mock.patch.object(studio_compile, "group_rules", return_value=rules):
                for cards in too_many:
                    got = faults(document(("replace", "/deck", cards), ("add", "/zones/-", DEPLOY)))
                    self.assertEqual(("deck", "/deck") in got, found)

    def test_the_profile_carries_the_workshop_id(self):
        with mock.patch.dict(os.environ, {paths.ENV_BUILD: OUT_ROOT}):
            self.assertEqual(studio_compile.to_profile(document()).mod_id, 0)
            self.assertEqual(studio_compile.to_profile(document(), 3838528915).mod_id, 3838528915)

    def test_a_recipe_shares_the_examples_tables(self):
        self.assertIs(studio_compile.CAMP_ROWS, ops_profile.NATO_PLAYER_CAMP_ROWS)
        self.assertIs(opdoc.DICTIONARIES, ops_profile.SCENARIO_DICTIONARIES)
        with mock.patch.dict(os.environ, {paths.ENV_BUILD: OUT_ROOT}):
            made = studio_compile.to_profile(document(("replace", "/deck", [{"unit": "Rifles_US"}])))
        self.assertEqual((made.deck_swap, made.dictionary_lists), (ops_profile.NATO_PLAYER_DECK_SWAP,
                                                                   ops_profile.DECK_LISTS))
        self.assertEqual(made.dictionaries, (*ops_profile.SCENARIO_DICTIONARIES, *ops_profile.DECK_LISTS))
        self.assertEqual({k: v for k, v in made.shape_sources.items() if k != "GDScript"},
                         {k: v for k, v in {**ops_profile.CLONE_SHAPE_SOURCES, **CUT_SHAPE_SOURCES}.items()
                          if k != "GDScript"})

    def test_arrivals(self):
        """Bought units need a land and an air way in, each ending in a player deployment zone."""
        deck = ("replace", "/deck", [{"unit": "Rifles_US"}])
        land = {"id": "L", "kind": "land", "start": [5, 300], "end": [30, 300]}
        air = {**land, "id": "A", "kind": "air"}
        far = {**DEPLOY, "ring": [[200, 250], [540, 250], [540, 780], [200, 780]]}
        self.assertEqual(faults(document(deck, ("add", "/zones/-", DEPLOY))), set())
        self.assertEqual(faults(document(deck, ("add", "/zones/-", far))), {("arrivals", "/arrivals")})
        self.assertEqual(faults(document(deck, ("add", "/zones/-", DEPLOY), OLD_LAYOUT, map_id="TwinCities")),
                         {("arrivals", "/arrivals"), ("zones", "/zones/0/ring")})
        both = ("replace", "/arrivals", [land, air])
        self.assertEqual(faults(document(deck, both, ("add", "/zones/-", DEPLOY))), set())
        self.assertEqual(faults(document(deck, both, ("add", "/zones/-", far))),
                         {("arrivals", "/arrivals/0/end"), ("arrivals", "/arrivals/1/end")})
        self.assertEqual(faults(document(deck, ("replace", "/arrivals", [land]), ("add", "/zones/-", DEPLOY))),
                         {("arrivals", "/arrivals")})
        self.assertEqual(faults(document(both)), {("arrivals", "/arrivals")})

    def test_a_wave_without_params_is_a_fault_not_an_error(self):
        found = faults(document(("add", "/flow/beats/-", wave())))
        self.assertEqual(found, {("flow", "/flow/beats/0/params/units"), ("flow", "/flow/beats/0/params/spawn")})

    def test_a_missing_dictionary_names_its_tokens(self):
        doc = document(("remove", "/texts/Scripting~1Dialog", None))
        self.assertEqual(faults(doc), {("texts", "/texts")})

    def test_no_stock_data_is_one_setup_check(self):
        with mock.patch.object(studio_compile, "setup_problem", return_value="not set up"):
            checks = studio_compile.check(document())
            result = studio_compile.build(document(), os.path.join(OUT_ROOT, "none"))
        self.assertEqual([(c.id, c.message) for c in checks if not c.ok], [("setup", "not set up")])
        self.assertFalse(result.ok)
        self.assertEqual(result.log, ["FAILED: setup: not set up"])


def empty_document(empty, profile, points) -> opdoc.OpDoc:
    """The probes' `empty` op as a document, its texts read from the example."""
    texts = {name: {token: dict(t.items()) for token, t in tokens.items()}
             for name, tokens in load_strings(empty.TABLE).items()}
    return opdoc.OpDoc.model_validate({
        "identity": {"name": "empty", "scenario": profile.SCENARIO, "mod_folder": profile.MOD_NAME, "prefix": "od",
                     "namespace": profile.GUID_NAMESPACE, "menu_order": profile.MENU_ORDER},
        "map": {"stock": "Geisa"},
        "points": [{"id": id_, "at": points[id_], "item": item}
                   for id_, item in (("TOWN_NE", "OD_TownNE"), ("NECK_MID", "OD_NeckMid"))],
        "forces": {"player": [{"unit": "M1A1HA_Abrams_US", "spawn": "NECK_MID", "item": "OD_P_Abrams"}]},
        "flow": {"recipe": "hold", "params": {"hold_at": "NECK_MID", "hold_s": 600}},
        "texts": texts})


def tree(folder: str) -> dict[str, bytes]:
    root = Path(folder)
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@SCRIPT_DATA
@GAME
class Builds(unittest.TestCase):
    """With stock data. The gates are the installed build's: modkit.core.gamebuild says whether it is a verified one."""

    def setUp(self):
        patcher = mock.patch.dict(os.environ, {paths.ENV_BUILD: OUT_ROOT})
        patcher.start()
        self.addCleanup(patcher.stop)

    def assertPasses(self, doc: opdoc.OpDoc) -> None:
        self.assertEqual([c for c in studio_compile.check(doc) if not c.ok], [])

    def test_the_empty_probe_as_a_document_builds_the_same_mod(self):
        examples = installed_components()["ops"] / "examples" / "probes"
        if not examples.is_dir():
            self.skipTest("the installed ops component holds no examples")
        sys.path.insert(0, str(examples))
        self.addCleanup(sys.path.remove, str(examples))
        from probes import empty, profile
        from probes.geisa import POINTS
        want, got = os.path.join(OUT_ROOT, "want"), os.path.join(OUT_ROOT, "got")
        testing.quiet_build(profile.profile(), empty.content(), want)
        result = studio_compile.build(empty_document(empty, profile, POINTS), got)
        self.assertTrue(result.ok, "\n".join(result.log))
        for folder in (profile.MOD_NAME, "dumps"):
            ours, theirs = tree(os.path.join(got, folder)), tree(os.path.join(want, folder))
            self.assertTrue(theirs)
            self.assertEqual(sorted(ours), sorted(theirs))
            self.assertEqual([name for name in theirs if ours[name] != theirs[name]], [])

    def test_a_new_recipe_runs_every_gate_the_examples_run(self):
        """Open Door's and Twin Strike's extra gates, but the end funnel and the fire range: a new recipe on a whole map
        passes stock's AI grid rule (gates.grid_gate) and the no-template-name gate, on Geisa and on Twin Cities."""
        for map_id in ("Geisa", "TwinCities"):
            with self.subTest(map=map_id):
                doc = opdoc.new("Hold the Neck", map_id)
                profile, content = studio_compile.to_profile(doc), studio_compile.to_content(doc)
                self.assertEqual([g.name for g in profile.extra_gates],
                                 ["units", "no-template-name", "menu-order", "camera-looks", "zone-layout", "grid"])
                plan = ops_build.plan(profile, content)
                lines = ops_build.run_extra_gates(profile, plan.items, content)
                self.assertTrue(lines[1].startswith("no-template-name: ") and "without Survivors" in lines[1])
                self.assertRegex(lines[-1], r"^grid: [\d,]+ AI tiles")

    def test_the_deck_limits_are_the_games(self):
        self.assertEqual(studio_compile.group_rules(), gates.stock_decks().rules)

    def test_a_new_document_passes_the_gates_on_every_map(self):
        for map_id in opdoc.stock_maps():
            with self.subTest(map=map_id):
                self.assertPasses(opdoc.new("Hold the Neck", map_id))

    def test_waves_hints_zones_and_enemies_pass_the_gates(self):
        self.assertPasses(document(
            ("add", "/points/-", {"id": "ENTRY", "at": [756, 400]}),
            ("add", "/points/-", {"id": "MID", "at": [616, 488]}),
            ("add", "/forces/enemy/-", {"unit": "T80BV_SOV", "count": 5, "spawn": "MID", "xp": 2}),
            ("add", "/zones/-", {"id": "CZ", "kind": "command", "side": "player", "points": 2,
                                 "ring": [[90, 610], [190, 610], [200, 700], [90, 700]]}),
            ("add", "/texts/Scripting~1Localization/ht_w1", {"US": "Tanks from the east!"}),
            ("add", "/flow/beats/-", wave(units=[{"unit": "T80BV_SOV", "count": 3},
                                                 {"unit": "MotRifles_SOV", "count": 2, "transport": "BMP_2_SOV"}],
                                          spawn="ENTRY", route=["MID", "HOLD"], hint="ht_w1")),
            ("add", "/flow/beats/-", {**wave(units=[{"unit": "M1_Abrams_US"}], spawn="MID", side="ally"),
                                      "id": "w2"}),
            ("add", "/flow/beats/-", {"id": "h1", "kind": "hint", "at_s": 5, "params": {"text": "ht_w1"}})))

    def test_a_deck_builds_with_its_deployment_phase(self):
        """The player's camp gets the Operation's own deck, and the game starts in the deployment phase."""
        doc = document(
            ("add", "/zones/-", DEPLOY),
            ("add", "/zones/-", {"id": "CE", "kind": "command", "side": "enemy",
                                 "ring": [[600, 560], [690, 560], [690, 620], [600, 620]]}),
            ("add", "/points/-", {"id": "ENTRY", "at": [756, 400]}),
            ("add", "/zones/-", {"id": "CP", "kind": "command", "side": "player",
                                 "ring": [[90, 610], [190, 610], [190, 700], [90, 700]]}),
            ("add", "/deck/-", {"unit": "M1A1HA_Abrams_US", "count": 2, "xp": 1, "page": "Armour"}),
            ("add", "/deck/-", {"unit": "M1_Abrams_US", "count": 4, "page": "Armour"}),
            ("add", "/deck/-", {"unit": "M1A1HA_Abrams_US", "page": "Armour"}),
            ("add", "/deck/-", {"unit": "A10_Thunderbolt_II_ATGM_US", "page": "Armour"}),
            ("add", "/deck/-", {"unit": "Rifles_US", "count": 2, "transport": "M113A3_US"}),
            ("add", "/texts/Scripting~1Localization/ht_go", {"US": "Deploy, then launch the battle."}),
            ("add", "/flow/params/deploy_hint", "ht_go"),
            ("replace", "/forces/player", []),
            ("add", "/flow/beats/-", wave(units=[{"unit": "T80BV_SOV"}], spawn="ENTRY")))
        self.assertPasses(doc)
        result = studio_compile.build(doc, os.path.join(OUT_ROOT, "deck"), 3838528915)
        self.assertTrue(result.ok, "\n".join(result.log))
        config = Path(OUT_ROOT, "deck", doc.identity.mod_folder, "Config.ini").read_text(encoding="ascii")
        self.assertIn(packaging.ID_LINE.format(id=3838528915), config)
        self.assertEqual((result.game_build, doc.game_build), (gamebuild.installed_build(),) * 2)
        tpl, _, _ = decode(read_file(SURVIVORS.gdscript()))
        content = studio_compile.to_content(doc)
        roots, exports = content.script(tpl)
        (deck,) = testing.of(exports, "TDeckDescriptor")
        own = studio_compile._deck_id(doc)
        self.assertEqual(testing.prop(deck, "DeckIdentifier").text, own)
        decks = {testing.last(testing.prop(n, "Camp")): testing.prop(n, "DeckIdentifier").text
                 for n in testing.of(list(walk(roots)), "SetDeck")}
        self.assertEqual(decks["joueur"], own)
        (rules,) = testing.of(list(walk(roots)), "TacticalGameRules")
        self.assertEqual(testing.prop(rules, "InitialGamePhase").v, DEPLOY_INITIAL_PHASE)

    def test_every_map_is_cut_where_it_can_be(self):
        """Each layout's largest allowed cut passes the gates; a cut off the tiles is named with the nearest that does, of
        the document's layout."""
        for map_id, layouts in sorted(opdoc.LAYOUTS.items()):
            for on in layouts:
                with self.subTest(map=map_id, layout=on.layout):
                    x0, y0, x1, y1 = box = stock.cuts(map_id, on.layout)[0]
                    middle = ("replace", "/points/0/at", [(x0 + x1) / 2, (y0 + y1) / 2])
                    layout = ("replace", "/map/layout", on.layout)
                    self.assertPasses(document(("replace", "/map/cut", box), middle, layout, map_id=map_id))
                    (found,) = [c for c in studio_compile.check(document(
                        ("replace", "/map/cut", [x0 + 2, y0, x1, y1]), middle, layout, map_id=map_id),
                        unit_ids=stock.unit_ids, nearest_cut=stock.nearest_cut) if c.id == "cut"]
                    self.assertEqual((found.ok, found.where), (False, "/map/cut"))
                    self.assertIn(str(box), found.message)

    def test_a_deck_with_its_own_arrivals_on_a_cut_passes_the_gates(self):
        entries = [{"id": id_, "kind": kind, "start": [x, 160], "end": [x, 190]}
                   for id_, kind, x in (("L", "land", 60), ("A", "air", 120))]
        self.assertPasses(document(
            ("replace", "/map/cut", [0, 146, 216, 524]), ("replace", "/points/0/at", [108, 335]),
            ("add", "/zones/-", {**DEPLOY, "ring": [[20, 170], [200, 170], [200, 240], [20, 240]]}),
            ("replace", "/arrivals", entries), ("replace", "/deck", [{"unit": "M1A1HA_Abrams_US", "count": 4}]),
            OLD_LAYOUT, map_id="TwinCities"))

    def test_a_cut_of_a_map_passes_the_gates(self):
        self.assertPasses(document(("replace", "/map/cut", [0, 146, 216, 524]),
                                   ("replace", "/points/0/at", [108, 335]), OLD_LAYOUT, map_id="TwinCities"))

    def test_unknown_units_and_carriers_are_found_where_they_are(self):
        """In every place a document names units, the document's other faults notwithstanding (here, the deck's zone)."""
        doc = document(
            ("replace", "/forces/player/0/unit", "No_Such_Unit"),
            ("add", "/forces/enemy/-", {"unit": "No_Such_Unit", "spawn": "HOLD"}),
            ("replace", "/deck", [{"unit": "No_Such_Unit"}, {"unit": "Rifles_US", "transport": "No_Such_Unit"},
                                  {"unit": "Rifles_US", "transport": "M1A1HA_Abrams_US"},
                                  {"unit": "Rifles_US", "transport": "M113A3_US"}]),
            ("add", "/flow/beats/-", wave(spawn="HOLD", units=[
                {"unit": "T80BV_SOV"}, {"unit": "No_Such_Unit"},
                {"unit": "T80BV_SOV", "transport": "BMP_2_SOV"}])),
            ("add", "/flow/beats/-", {**wave(), "id": "w2"}))
        found = {(c.id, c.where) for c in studio_compile.check(doc) if c.id in ("unit-ids", "transports") and not c.ok}
        self.assertEqual(found, {("unit-ids", "/forces/player/0/unit"), ("unit-ids", "/forces/enemy/0/unit"),
                                 ("unit-ids", "/deck/0/unit"), ("unit-ids", "/deck/1/transport"),
                                 ("transports", "/deck/2/transport"),
                                 ("unit-ids", "/flow/beats/0/params/units/1/unit"),
                                 ("transports", "/flow/beats/0/params/units/2/transport")})

    def test_enemies_and_waves_reach_the_mod(self):
        """The enemy's starting units stand in its camp, and a wave's riflemen bring a carrier each."""
        doc = document(("add", "/forces/enemy/-", {"unit": "T80BV_SOV", "count": 5, "spawn": "HOLD"}),
                       ("add", "/flow/beats/-", wave(spawn="HOLD", units=[
                           {"unit": "MotRifles_SOV", "count": 2, "transport": "BMP_2_SOV"}])))
        content = studio_compile.to_content(doc)
        self.assertEqual([it.camp for it in content.items if it.unit == "T80BV_SOV"],
                         [studio_compile.CAMP_INDEX["enemy"]] * 5)
        roots, _ = content.script(decode(read_file(SURVIVORS.gdscript()))[0])
        made = testing.of(list(walk(roots)), "CreateUnitOnPosition")
        self.assertEqual([testing.prop(n, "NbUnit").v for n in made], [2, 2])
        self.assertEqual({testing.last(testing.prop(n, "Camp")) for n in made}, {studio_compile.SIDES["enemy"]})


if __name__ == "__main__":
    unittest.main()
