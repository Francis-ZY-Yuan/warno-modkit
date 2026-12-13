"""Tests for modkit.studio.library: what an agent can read of the toolkit, and what it cannot."""
import unittest

from modkit.studio import library


class LibraryTest(unittest.TestCase):
    def test_every_file_reads_to_its_end(self):
        self.assertEqual([r["file"] for r in library.listing()], list(library.SHELVES))
        for name in library.SHELVES:
            with self.subTest(name):
                line, parts = 1, 0
                while line:
                    got = library.read(name, from_line=line)
                    self.assertLessEqual(len(got["text"]), library.PAGE)
                    line, parts = got["next_line"], parts + 1
                self.assertGreaterEqual(got["lines"], 1)

    def test_a_module_is_an_outline_and_define_gives_the_source(self):
        text = library.read("ops/mission.py")["text"]
        self.assertIn("def script_frame(", text)
        self.assertNotIn("return Node", text)
        self.assertTrue(library.read("ops/mission.py", "wave")["text"].startswith("def wave("))
        self.assertIn("class Wave(NamedTuple)", library.read("ops/mission.py", "Wave")["text"])

    def test_one_operations_tables_are_not_the_toolkits(self):
        for name in library.HIDDEN:
            for file in ("ops/maps.py", "ops/forces.py"):
                with self.assertRaises(library.LibraryError):
                    library.read(file, name)
        self.assertFalse([h for h in library.search("opener_battery") if h["file"].startswith("ops/")])
        self.assertFalse([n for n, (path, _) in library.SHELVES.items() if "open-door" in path.parts])

    def test_search_puts_the_definition_first(self):
        self.assertEqual({k: v for k, v in library.search("reask_loop")[0].items() if k != "text"},
                         {"file": "ops/mission.py", "in": "reask_loop"})

    def test_a_record(self):
        self.assertGreater(len(library.record("[[dialog-reask-loop]]")["text"]), 200)
        for bad in (lambda: library.record("nope"), lambda: library.read("nope.md"), lambda: library.read("ops/gates.py", "nope"),
                    lambda: library.read("ops/graph.py", from_line=99999), lambda: library.search(" ")):
            self.assertRaises(library.LibraryError, bad)


if __name__ == "__main__":
    unittest.main()
