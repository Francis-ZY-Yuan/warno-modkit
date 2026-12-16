"""``python -m modkit.ops.operation <command> <folder>`` over an Operation folder made here. The commands that need no
stock data run everywhere; a whole build and the authoring page skip without an extraction."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from modkit.core import paths
from modkit.ops import build as ops_build
from modkit.ops.operation import compile as compiler
from modkit.ops.operation import doc as opdoc
from modkit.ops.operation import folder
from modkit.ops.operation.setup import setup_problem

ITEM = ('id = 3838528915\nmod_name = "HoldOn"\ntitle = "Hold On"\ndescription = "page.bbcode"\npreview = "main.jpg"\n'
        'gallery = []\nvars = []\n')


class FolderCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.op = self.tmp / "hold-on"
        self.op.mkdir()
        self.write(opdoc.to_json(opdoc.new("Hold On", "Geisa")))

    def write(self, data: dict) -> None:
        (self.op / folder.DOC).write_text(json.dumps(data), encoding="utf-8")

    def run_(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                mock.patch.object(sys, "path", list(sys.path)), mock.patch.object(ops_build, "_utf8_streams"):
            code = folder.main([argv[0], str(self.op), *argv[1:]])
        return code, out.getvalue(), err.getvalue()


class CommandTest(FolderCase):
    def test_check_is_one_line_a_check_and_fails_on_a_failing_one(self):
        checks = [compiler.Check("name", True, "fine"), compiler.Check("design-phases", False, "say when", "/phases/0")]
        with mock.patch.object(compiler, "check", return_value=checks):
            self.assertEqual(self.run_("check"), (0, "ok name: fine\nadvice design-phases: say when (/phases/0)\n", ""))
        checks.append(compiler.Check("deck", False, "no deck"))
        with mock.patch.object(compiler, "check", return_value=checks):
            code, out, _ = self.run_("check")
        self.assertEqual((code, out.splitlines()[-1]), (1, "FAILED deck: no deck"))

    def test_a_recipe_builds_with_its_workshop_id(self):
        (self.op / "workshop").mkdir()
        (self.op / folder.ITEM).write_text(ITEM, encoding="utf-8")
        called = {}

        def build(doc, out_dir, mod_id=0):
            called.update(name=doc.identity.name, out=out_dir, mod_id=mod_id)
            return compiler.BuildResult(False, out_dir, ["gate 1 strings: fine", "FAILED: gate 2"])
        with mock.patch.object(compiler, "build", build), mock.patch.dict(os.environ, {paths.ENV_BUILD: str(self.tmp)}):
            code, out, _ = self.run_("build")
        self.assertEqual((code, out), (1, "gate 1 strings: fine\nFAILED: gate 2\n"))
        self.assertEqual(called, {"name": "Hold On", "out": str(self.tmp / "hold-on"), "mod_id": 3838528915})

    def code(self, mod_name: str = "HoldOn") -> str:
        package = f"op_{self.id().rsplit('.', 1)[1]}_{len(sys.modules)}"
        self.addCleanup(lambda: [sys.modules.pop(m) for m in list(sys.modules) if m.split(".")[0] == package])
        (self.op / "code" / package).mkdir(parents=True)
        (self.op / "code" / package / "__init__.py").write_text(
            "import types\nprint('the package ran')\n"
            f"CONTENTS = {{'op': lambda: types.SimpleNamespace(mod_name={mod_name!r}, scenario='challenge_HoldOn')}}\n"
            "def profile():\n    return 'the profile'\n", encoding="utf-8")
        data = opdoc.to_json(opdoc.new("Hold On", "Geisa"))
        data["implementation"] = {"kind": "code", "package": package, "content": "op"}
        self.write(data)
        return package

    def test_a_code_operation_runs_its_own_package_and_says_so(self):
        package, built = self.code(), []
        with mock.patch.object(ops_build, "build", lambda *args: built.append(args)), \
                mock.patch.object(sys, "dont_write_bytecode", True):
            code, out, err = self.run_("build", "--out", str(self.tmp / "out"))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.splitlines(), [folder.RUNS_YOUR_CODE.format(code=f"code/{package}"), "the package ran"])
        (profile, content, out_dir, rows), = built
        self.assertEqual((profile, content.mod_name, out_dir, rows), ("the profile", "HoldOn", str(self.tmp / "out"), []))

    def test_a_code_operation_of_another_mod_folder_fails(self):
        self.code(mod_name="Other")
        with mock.patch.object(ops_build, "build") as build, mock.patch.object(sys, "dont_write_bytecode", True):
            code, _, err = self.run_("build")
        build.assert_not_called()
        self.assertEqual(code, 1)
        self.assertIn("FAILED: the package's mod_name is 'Other', and the document's identity.mod_folder is 'HoldOn'",
                      err)

    def test_sheet(self):
        code, out, _ = self.run_("sheet", "--trial", "3")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("# Hold On: play sheet, trial 3\n"), out[:80])
        self.assertIn("## If it won't load", out)

    def test_a_folder_without_a_document(self):
        (self.op / folder.DOC).unlink()
        code, out, err = self.run_("check")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("is not an Operation's document", err)


@unittest.skipIf(setup_problem(), "no stock extraction and install configured (see the warno-setup skill)")
class StockTest(FolderCase):
    def test_build_check_and_page(self):
        with mock.patch.dict(os.environ, {paths.ENV_BUILD: str(self.tmp / "build")}):
            code, out, err = self.run_("build")
            self.assertEqual(code, 0, out + err)
            self.assertIn("gate 5 package: ", out)
            config = (self.tmp / "build" / "hold-on" / "HoldOn" / "Config.ini").read_text(encoding="utf-8")
            self.assertIn("ID = 0", config)
            code, out, err = self.run_("check")
            self.assertEqual(code, 0, out + err)
            code, out, err = self.run_("page", "--out", str(self.tmp / "page"))
            self.assertEqual((code, out), (0, f"wrote {self.tmp / 'page' / 'hold-on.html'}\n"), err)
        self.assertIn("<title>Hold On</title>", (self.tmp / "page" / "hold-on.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
