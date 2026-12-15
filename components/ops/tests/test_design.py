"""Tests for the design layer of a document (modkit.ops.operation.design) and its authoring page (modkit.ops.operation.page)."""
import copy
import json
import unittest
from pathlib import Path

from modkit.core import paths
from modkit.ops import storyboard
from modkit.ops.operation import compile as compiler
from modkit.ops.operation import page as design_page, doc as opdoc
from modkit.ops.operation.design import ADVICE

TWIN_STRIKE = Path(__file__).parents[2] / "ops" / "examples" / "twin-strike"


def twin_strike_spec() -> dict:
    """Twin Strike's storyboard spec, as its operation.json makes it."""
    return design_page.to_storyboard(opdoc.load(TWIN_STRIKE / "operation.json"))

PHASE = {"id": "1", "name": "Assault", "ends_when": "The village falls", "deadline": "20 min: lost"}
ENDINGS = [{"id": "w", "kind": "win", "grade": "Victory"}, {"id": "l", "kind": "loss", "grade": "Defeat"}]


def add(doc, **fields):
    return opdoc.apply_patch(doc, [{"op": "add", "path": f"/{k}", "value": v} for k, v in fields.items()])


def advice(doc):
    return {(c.id, c.where) for c in compiler.check_design(doc) if not c.ok}


class DocumentTest(unittest.TestCase):
    def setUp(self):
        self.doc = opdoc.new("My Op", "Geisa")

    def test_an_older_document_loads_with_an_empty_design(self):
        data = opdoc.to_json(self.doc)
        for field in ("brief", "phases", "start_phase", "objectives", "endings", "difficulty", "economy", "styles",
                      "marks", "page", "implementation"):
            del data[field]
        self.assertEqual(opdoc.OpDoc.model_validate(data), self.doc)
        self.assertEqual(self.doc.implementation.kind, "recipe")

    def test_two_documents_share_no_styles(self):
        self.doc.styles["extra"] = "#000000"
        self.assertNotIn("extra", opdoc.new("Other", "Geisa").styles)

    def test_mark_kinds_are_the_storyboards(self):
        for kind in storyboard.MARKS:
            add(self.doc, marks=[{"id": "a", "kind": kind, "at": [1, 1]}])     # unfinished, and still a document
        with self.assertRaises(opdoc.PatchError):
            add(self.doc, marks=[{"id": "a", "kind": "blob", "at": [1, 1]}])


class AdviceTest(unittest.TestCase):
    def setUp(self):
        self.doc = add(opdoc.new("My Op", "Geisa"), phases=[PHASE], endings=ENDINGS)

    def test_nothing_to_say(self):
        self.assertEqual(advice(opdoc.new("My Op", "Geisa")), set())
        self.assertEqual(advice(self.doc), set())

    def test_phases(self):
        doc = add(self.doc, phases=[PHASE, {"id": "1", "name": "Hold"}], start_phase="9")
        self.assertEqual(advice(doc), {("design-phases", w) for w in (
            "/phases/1/id", "/phases/1/ends_when", "/phases/1/deadline", "/start_phase")})

    def test_objectives(self):
        doc = add(self.doc, objectives=[{"id": "P1", "phases": ["1", "7"]}])
        self.assertEqual(advice(doc), {("design-objectives", "/objectives/0/phases/1")})

    def test_endings(self):
        self.assertEqual(advice(add(self.doc, endings=ENDINGS[:1])), {("design-endings", "/endings")})

    def test_marks(self):
        def found(**mark):
            return {where for _, where in advice(add(self.doc, marks=[{"id": "a", "at": [5, 5], **mark}]))}
        self.assertEqual(found(kind="units", unit="X", side="enemy", phases=["1"]), set())
        self.assertEqual(found(kind="units", unit="X"), {"/marks/0/side"})
        self.assertEqual(found(kind="units", phases=["2"]), {"/marks/0/phases/0"})
        self.assertEqual(found(kind="units", style="none"), {"/marks/0/style"})
        self.assertEqual(found(kind="arrow"), {"/marks/0/to"})
        self.assertEqual(found(kind="arrow", to=[9000, 5], via=[[-1, 5]]), {"/marks/0/to", "/marks/0/via/0"})
        self.assertEqual(found(kind="arc", to=[6, 6]), {"/marks/0/via"})
        self.assertEqual(found(kind="ring"), {"/marks/0/r"})
        self.assertEqual(found(kind="label"), {"/marks/0/text"})

    def test_the_cut_bounds_the_marks(self):
        doc = add(self.doc, marks=[{"id": "a", "kind": "units", "at": [5, 5]}])
        doc.map.cut = (10, 10, 100, 100)
        self.assertEqual(advice(doc), {("design-marks", "/marks/0/at")})

    def test_a_page_that_cannot_be_made_is_named(self):
        doc = add(self.doc, brief={"intent": "{nostyle:words}"})
        self.assertEqual(advice(doc), {(f"{ADVICE}page", None)})

    def test_advice_is_no_fault_of_the_document(self):
        doc = add(self.doc, phases=[{"id": "1"}])
        self.assertTrue(advice(doc))
        self.assertTrue(all(c.ok for c in compiler.check_document(doc)))

    def test_an_operation_written_as_code_is_not_held_to_the_recipe(self):
        doc = add(self.doc, implementation={"kind": "code", "package": "mission"}, flow={}, forces={})
        self.assertEqual([c.id for c in compiler.check_document(doc) if not c.ok], [])
        doc.implementation.package = ""
        self.assertEqual([c.id for c in compiler.check_document(doc) if not c.ok], ["implementation"])
        done = compiler.build(doc, "unused")
        self.assertFalse(done.ok)
        self.assertIn(compiler.CODE_ELSEWHERE, done.log[0])


class StoryboardTest(unittest.TestCase):
    def read(self, doc):
        return storyboard.Spec.read(design_page.to_storyboard(doc))

    def test_twin_strike_comes_back_whole(self):
        raw = twin_strike_spec()
        before = copy.deepcopy(raw)
        doc = design_page.from_storyboard(raw)
        self.assertEqual(raw, before)
        self.assertEqual((len(doc.phases), len(doc.marks)), (6, 24))
        self.assertEqual([o.id for o in doc.objectives], ["P1", "P2", "B1", "B2"])
        self.assertEqual([e.kind for e in doc.endings], ["win", "win", "win", "loss"])
        self.assertEqual(doc.map.stock, "TwinCities")
        self.assertEqual({z.side for z in doc.zones if z.kind == "deploy"}, {"player", "enemy"})
        saved = opdoc.OpDoc.model_validate(json.loads(json.dumps(opdoc.to_json(doc))))
        self.assertEqual(self.read(saved), storyboard.Spec.read(raw))

    def test_ends_when_and_deadline_come_back(self):
        doc = add(opdoc.new("My Op", "Geisa"), phases=[{**PHASE, "details": ["One."]}], endings=ENDINGS,
                  objectives=[{"id": "P1", "text": "Take it", "fails_when": "never"}])
        back = design_page.from_storyboard(design_page.to_storyboard(doc))
        self.assertEqual((back.phases, back.objectives), (doc.phases, doc.objectives))
        self.assertEqual([(e.kind, e.grade) for e in back.endings], [("win", "Victory"), ("loss", "Defeat")])

    def test_what_is_not_finished_is_left_out(self):
        doc = add(opdoc.new("My Op", "Geisa"), phases=[PHASE, PHASE], start_phase="9", marks=[
            {"id": "a", "kind": "arrow", "at": [5, 5]}, {"id": "b", "kind": "burst", "at": [5, 5], "phases": ["9"]},
            {"id": "c", "kind": "burst", "at": [5, 5], "phases": ["9", "1"]}])
        spec = self.read(doc)
        self.assertEqual(len(spec.phases), 1)
        self.assertEqual([m.phases for m in spec.marks], [["1"]])

    def test_the_design_fills_the_sections(self):
        doc = add(opdoc.new("My Op", "Geisa"), phases=[PHASE], endings=ENDINGS, brief={"goals": ["Loud"]},
                  economy={"text": "Scripted", "numbers": [{"name": "Start", "value": 3000}]},
                  difficulty=[{"name": "Hard", "text": "More"}],
                  marks=[{"id": "a", "kind": "units", "at": [5, 5], "unit": "T80BV_SOV", "side": "enemy", "count": 4}])
        spec = self.read(doc)
        self.assertEqual([s.heading for s in spec.sections],
                         ["Objectives and end", "Goals and risks", "Economy", "Difficulty", "Order of battle"])
        self.assertEqual([side.title for side in spec.sections[-1].oob], ["Player", "Enemy"])
        self.assertEqual(spec.sections[-1].oob[1].groups[0].units[0][:2], (4, "T80BV_SOV"))
        self.assertEqual(spec.marks[0].style, "enemy")

    def test_refused_storyboards(self):
        raw = twin_strike_spec()
        with self.assertRaisesRegex(ValueError, r"^\$\.map\.name"):
            design_page.from_storyboard({**raw, "map": {**raw["map"], "name": "_nowhere"}})
        with self.assertRaisesRegex(ValueError, r"^\$\.marks\[0\]\.kind"):
            design_page.from_storyboard({**raw, "marks": [{"kind": "blob"}]})
        with self.assertRaises(ValueError):
            design_page.from_storyboard([])


@paths.skip_unless_extracted("twincities_op", "SM_SU_3x3_TwinCities_03_Details", "out")
@paths.skip_unless_extracted("basemaps", "_3x3_TwinCities")
class PageTest(unittest.TestCase):
    def test_twin_strike_renders_whole(self):
        doc = design_page.from_storyboard(twin_strike_spec())
        page = design_page.authoring_page(doc)
        self.assertEqual(page.count('class="phase"'), 6)
        self.assertEqual(page.count('class="mark k-'), 24)
        self.assertEqual(page.count("data:image/png;base64,"), 2)
        self.assertNotIn('href="minimap.png"', page)

    def test_a_document_shows_only_its_own_zones(self):
        page = design_page.authoring_page(opdoc.new("My Op", "TwinCities"))
        self.assertNotIn('class="cz"', page)
        self.assertNotIn('class="dep ', page)


if __name__ == "__main__":
    unittest.main()
