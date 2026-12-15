"""Tests for modkit.ops.operation.texts: gate 1's rules for texts, over a proposal's files and over the document."""
import unittest
from unittest import mock

from modkit.core import paths
from modkit.ops import gates, strings
from modkit.ops.operation import compile as compiler
from modkit.ops.operation import doc as opdoc, texts as text_check

NAMES = compiler.DICTIONARIES


def change(text, path="code/op/strings.toml"):
    return {"path": path, "before": None, "text": text}


class TestFiles(unittest.TestCase):
    def setUp(self):
        for patcher in (mock.patch.object(text_check, "setup_problem", return_value=None),
                        mock.patch.object(text_check.paths, "extracted_root", return_value="x"),
                        mock.patch.object(text_check, "_chars", side_effect=lambda _root, _lang: frozenset("é"))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def check(self, *changes):
        return text_check.in_files(changes, NAMES)

    def test_a_character_and_a_long_token(self):
        found = self.check(change('["Scripting/Dialog".op_way_too_long]\nUS = "Hold"\n["Scripting/Dialog".op_a]\nUS = "café → hill"\n'))
        self.assertEqual([c["ok"] for c in found], [False, False])
        self.assertIn("'op_way_too_long' is not a localisation token", found[0]["message"])
        self.assertIn("→ (U+2192)", found[1]["message"])
        self.assertTrue(all(c["message"].startswith("code/op/strings.toml: ") for c in found))

    def test_a_table_that_passes_and_files_that_are_none(self):
        self.assertEqual([c["ok"] for c in self.check(change('[SCENARIO_DEFINITION.op_name]\nUS = "Hold"\n'))], [True])
        self.assertEqual(self.check(change("[tuning]\nwaves = 3\n"), change("x = '→'\n", "code/op/op.py"), change(None)), [])

    def test_a_table_that_does_not_read_names_no_folder(self):
        found = self.check(change('[SCENARIO_DEFINITION.op_name]\nUS = 3\n'), change("[SCENARIO_DEFINITION.op_name\n"))
        self.assertEqual(len(found), 2)
        self.assertNotIn("table.toml", str(found))


@paths.skip_unless_extracted()
class TestAgainstTheGate(unittest.TestCase):
    def test_the_same_words_as_gate_one(self):
        doc = opdoc.new("Hold On", "Geisa")
        doc.implementation.kind, doc.implementation.package = "code", "op"
        doc.texts["Scripting/Dialog"]["ho_x"] = {"US": "To the \U0001f3e0 in %1 min", "SC": "\U0001f3e0"}
        advice = [c for c in compiler.check_design(doc) if c.id == "design-texts"]
        self.assertEqual({c.where for c in advice}, {"/texts/Scripting~1Dialog/ho_x"})
        table = {name: {t: strings.Texts.model_validate(x) for t, x in rows.items()} for name, rows in doc.texts.items()}
        with self.assertRaises(strings.StringError) as raised:
            gates.check_strings("x", table, list(NAMES), (), compiler.stock_dictionaries)
        self.assertEqual(sorted(c.message for c in advice), sorted(x.strip() for x in str(raised.exception).splitlines()[1:]))


if __name__ == "__main__":
    unittest.main()
