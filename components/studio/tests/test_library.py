"""Tests for modkit.studio.library: what an agent can read of the toolkit, and what it cannot."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from modkit.studio import library, workflow

ROOT = Path(__file__).parents[3]


class LibraryTest(unittest.TestCase):
    def test_every_file_reads_to_its_end(self):
        listed = library.listing()
        self.assertEqual([r["file"] for r in listed], list(library.shelves()))
        self.assertEqual([r for r in listed if r.get("missing")], [])
        for name in library.shelves():
            with self.subTest(name):
                line, parts = 1, 0
                while line:
                    got = library.read(name, from_line=line)
                    self.assertLessEqual(len(got["text"]), library.PAGE)
                    line, parts = got["next_line"], parts + 1
                self.assertGreaterEqual(got["lines"], 1)

    def test_every_skill_of_every_component_is_there(self):
        """The skills Claude Code follows are the ones served: each SKILL.md and reference of the checkout."""
        names = set(library.shelves())
        for skill in ROOT.glob("components/*/skills/*/SKILL.md"):
            self.assertIn(f"skill/{skill.parent.name}/SKILL.md", names)
            for ref in (skill.parent / "references").glob("*.md"):
                self.assertIn(f"skill/{skill.parent.name}/references/{ref.name}", names)
        about = {r["file"]: r["about"] for r in library.listing()}
        self.assertTrue(about["skill/warno-gates/SKILL.md"].startswith("Use before a WARNO build"))
        self.assertIn("name: warno-new-operation", library.read("skill/warno-new-operation/SKILL.md")["text"])
        for wanted in (*workflow.BEFORE, *(s for names in workflow.SKILLS.values() for s in names)):
            self.assertIn(f"skill/{wanted}/SKILL.md", names)

    def test_the_examples_are_walked_whole(self):
        """Every worked example, Open Door's too, with its README, docs, package and toml, wherever its package is."""
        names = set(library.shelves())
        for folder in (ROOT / "components" / "ops" / "examples").iterdir():
            self.assertIn(f"example/{folder.name}/README.md", names)
            packages = [p.parent for p in folder.rglob("__init__.py") if "__pycache__" not in p.parts]
            self.assertTrue(packages, folder)
            for f in [f for pkg in packages for f in pkg.glob("*.py")] + list(folder.rglob("*.toml")):
                self.assertIn(f"example/{folder.name}/{f.relative_to(folder).as_posix()}", names)
            for f in (folder / "docs").glob("*.md"):
                self.assertIn(f"example/{folder.name}/docs/{f.name}", names)
        self.assertFalse([n for n in names if n.startswith("example/") and n.endswith("/build.py")])
        self.assertFalse([n for n in names if n.endswith(".html")])

    def test_an_example_in_the_operation_folder_shape(self):
        """An example as the Studio makes one: operation.json, its package under code/, docs, README, build.py."""
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "twin-strike"
            files = {"README.md": "# Twin Strike\n", "build.py": '"""Build it."""\n', "operation.json": "{}\n",
                     "docs/design.md": "# Design\n", "docs/authoring-page.html": "<p></p>\n",
                     "code/twinstrike/__init__.py": "", "code/twinstrike/op.py": '"""The operation."""\n',
                     "code/twinstrike/strings.toml": "[en]\n", "code/twinstrike/__pycache__/op.cpython-314.pyc": ""}
            for rel, text in files.items():
                (folder / rel).parent.mkdir(parents=True, exist_ok=True)
                (folder / rel).write_text(text, encoding="utf-8")
            got = library._example(folder)
        self.assertEqual(sorted(got), [f"example/twin-strike/{n}" for n in (
            "README.md", "code/twinstrike/__init__.py", "code/twinstrike/op.py", "code/twinstrike/strings.toml",
            "docs/design.md", "operation.json")])
        self.assertEqual(got["example/twin-strike/operation.json"][1], "its operation document")
        self.assertEqual(got["example/twin-strike/code/twinstrike/op.py"][1], "The operation.")

    def test_a_missing_shelf_is_listed_as_missing(self):
        for cached in (library.shelves, library._text):
            cached.cache_clear()
            self.addCleanup(cached.cache_clear)
        gone = Path(tempfile.gettempdir()) / "no-such-folder" / "bricks.py"
        with mock.patch.dict(library.MODULES, {"ops/bricks.py": (gone, "the single script nodes")}), \
                mock.patch.object(library.components, "installed_components", return_value={}):
            listed = {r["file"]: r for r in library.listing()}
            self.assertTrue(listed["ops/bricks.py"]["missing"])
            self.assertTrue(listed["skill/warno-ship/SKILL.md"]["missing"])
            self.assertTrue(listed["example/"]["missing"])
            self.assertIn("warno-setup", listed["skill/warno-ship/SKILL.md"]["about"])
            with self.assertRaisesRegex(library.LibraryError, "missing"):
                library.read("skill/warno-ship/SKILL.md")
            self.assertEqual(library.search("reask_loop")[0]["file"], "ops/mission.py")

    def test_a_module_is_an_outline_and_define_gives_the_source(self):
        text = library.read("ops/mission.py")["text"]
        self.assertIn("def script_frame(", text)
        self.assertNotIn("return Node", text)
        self.assertTrue(library.read("ops/mission.py", "wave")["text"].startswith("def wave("))
        self.assertIn("class Wave(NamedTuple)", library.read("ops/mission.py", "Wave")["text"])
        self.assertIn("class OpDoc(", library.read("ops/operation/doc.py")["text"])

    def test_search_puts_the_definition_first(self):
        self.assertEqual({k: v for k, v in library.search("reask_loop")[0].items() if k != "text"},
                         {"file": "ops/mission.py", "in": "reask_loop"})

    def test_a_record(self):
        self.assertGreater(len(library.record("[[dialog-reask-loop]]")["text"]), 200)
        for bad in (lambda: library.record("nope"), lambda: library.read("nope.md"), lambda: library.read("ops/gates.py", "nope"),
                    lambda: library.read("ops/graph.py", from_line=99999), lambda: library.search(" "),
                    lambda: library.read("skill/warno-gates/SKILL.md", "x"), lambda: library.read("README.md"),
                    lambda: library.read(".." + "/README.md"), lambda: library.read("skill/" + ".." + "/" + ".." + "/README.md")):
            self.assertRaises(library.LibraryError, bad)


@unittest.skipUnless(os.environ.get("MODKIT_PLAIN_INSTALL"), "MODKIT_PLAIN_INSTALL names the python of a venv with "
                     "core, ops and studio installed from their folders, not editable")
class PlainInstallTest(unittest.TestCase):
    def test_a_plain_install_has_every_shelf(self):
        code = ("from modkit.studio import library; rows = library.listing(); "
                "print(len(rows)); print([r['file'] for r in rows if r.get('missing')])")
        out = subprocess.run([os.environ["MODKIT_PLAIN_INSTALL"], "-I", "-c", code], capture_output=True, text=True,
                             check=True, cwd=tempfile.gettempdir()).stdout.splitlines()
        self.assertEqual((int(out[0]), out[1]), (len(library.shelves()), "[]"))


if __name__ == "__main__":
    unittest.main()
