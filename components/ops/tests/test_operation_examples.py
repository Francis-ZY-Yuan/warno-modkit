"""Tests for modkit.ops.operation.examples: the worked examples are Operation folders, listed and copied whole."""
import unittest
from unittest import mock

from modkit.ops.operation import doc as opdoc, examples


class ExamplesTest(unittest.TestCase):
    def test_each_example_with_a_document_is_listed(self):
        listed = {e["id"]: e for e in examples.listed()}
        self.assertEqual(set(listed), {"open-door", "twin-strike"})    # the probes are no Operation
        self.assertEqual({k: listed["twin-strike"][k] for k in ("name", "map", "package")},
                         {"name": "Operation Twin Strike", "map": "TwinCities", "package": "twinstrike"})
        for row in listed.values():
            self.assertTrue(0 < len(row["summary"]) <= examples.SUMMARY_MAX, row)
            self.assertNotIn("{", row["summary"])

    def test_a_copy_holds_the_document_and_the_code_and_nothing_a_run_left(self):
        doc, files = examples.files("twin-strike")
        self.assertEqual(doc.implementation.package, "twinstrike")
        self.assertEqual(files["operation.json"], (examples.folder() / "twin-strike" / "operation.json").read_bytes())
        self.assertIn("code/twinstrike/op.py", files)
        self.assertTrue(all(rel == "operation.json" or rel.startswith("code/twinstrike/") for rel in files), list(files))
        self.assertFalse([rel for rel in files if "__pycache__" in rel or rel.endswith(".pyc")])
        self.assertEqual(opdoc.load(examples.folder() / "twin-strike" / "operation.json"), doc)

    def test_only_an_example_is_given(self):
        for wrong in ("probes", "..", "twin-strike/..", "Twin-Strike", "", "nothing"):
            with self.subTest(wrong=wrong), self.assertRaises(examples.ExampleError):
                examples.files(wrong)

    def test_none_without_the_component_installed_from_a_folder(self):
        with mock.patch.object(examples, "installed_components", return_value={}):
            self.assertIsNone(examples.folder())
            self.assertEqual(examples.listed(), [])
            with self.assertRaises(examples.ExampleError):
                examples.files("twin-strike")

    def test_a_summary_is_plain_and_short(self):
        self.assertEqual(examples.summary("One. **Two** {sov:you}. " + "x" * 300 + "."), "One. Two you.")
        self.assertEqual(examples.summary("y" * 300), "y" * 300)     # the first sentence in any case


if __name__ == "__main__":
    unittest.main()
