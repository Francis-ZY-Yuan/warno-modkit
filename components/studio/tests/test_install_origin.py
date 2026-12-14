"""Install takes only a mod folder that this studio built and gated, in its own build folder. The trial's file says
nothing about which folder that is: it is in the Operation's folder, which others can write. The installer is a stand-in
in every test here: nothing is installed, into the game's folders or anywhere else."""
import json
import os
import shutil
import types
from unittest import mock

from fastapi.testclient import TestClient

from modkit.studio import compile as compiler
from modkit.studio import pipeline, workspace
from modkit.studio.server import create_app
from test_code_package import junction
from test_pipeline import Loop, write_mod

UP = ".."     # the part of the hostile names below that climbs out of a folder


class InstallOriginTest(Loop):
    def setUp(self):
        super().setUp()
        installer = mock.patch.object(pipeline, "install_mod", return_value={"ok": True, "log": [], "folder": "X"})
        self.installer = installer.start()
        self.addCleanup(installer.stop)
        self.out = self.tmp / "build" / "studio" / self.made["id"]
        self.elsewhere = self.tmp / "elsewhere" / "AnyMod"
        write_mod(self.elsewhere, pack=b"not built here")

    def trial_file(self):
        return workspace.op_dir(self.made["id"]) / "trials" / "1.json"

    def forge(self, mod_folder, fingerprint=None):
        """The trial's file, as anything that writes the Operation's folder could write it."""
        trial = json.loads(self.trial_file().read_text(encoding="utf-8"))
        trial["sheet"]["mod_folder"] = mod_folder
        trial["steps"]["build"]["fingerprint"] = fingerprint or pipeline.fingerprint(self.elsewhere)
        self.trial_file().write_text(json.dumps(trial), encoding="utf-8")

    def refused_install(self):
        answer = self.post("install")
        self.assertEqual(answer.status_code, 409, answer.text)
        self.installer.assert_not_called()
        return answer.json()["error"]

    def test_a_trial_written_by_hand_is_not_installed(self):
        self.ok(self.post("build"))
        self.trial_file().write_text("{}", encoding="utf-8")
        for name in (str(self.elsewhere), f"{UP}/{UP}/{UP}/elsewhere/AnyMod", UP, "AnyMod"):
            with self.subTest(name):
                trial = {"format": 1, "n": 1, "started": "2026-01-01T00:00:00+00:00", "head": None, "game_build": "999",
                         "verified": False, "code": None, "sheet": {"mod_folder": name, "title": "T", "lines": []},
                         "steps": {"build": {"status": "ok", "at": "2026-01-01T00:00:00+00:00", "checks": [], "log": [],
                                             "files": [], "fingerprint": pipeline.fingerprint(self.elsewhere),
                                             "forces": None}, "install": None, "debrief": None, "diagnose": None}}
                if name == "AnyMod":        # a folder of the right shape in the build folder, that no build made
                    shutil.copytree(self.elsewhere, self.out / "AnyMod", dirs_exist_ok=True)
                self.trial_file().write_text(json.dumps(trial), encoding="utf-8")
                self.refused_install()

    def test_the_trial_s_file_does_not_name_what_is_installed(self):
        self.ok(self.post("build"))
        for name in (str(self.elsewhere), f"{UP}/{UP}/{UP}/elsewhere/AnyMod", "AnyMod"):
            with self.subTest(name):
                self.forge(name)
                self.refused_install()
        # The trial's own fingerprint, under another name: still the folder that was built is the one installed.
        self.forge("AnyMod", pipeline.fingerprint(self.out / self.mod))
        self.ok(self.post("install"))
        self.assertEqual(self.installer.call_args.args[0], self.out / self.mod)

    def test_a_link_in_place_of_the_built_folder(self):
        self.ok(self.post("build"))
        copy = self.tmp / "elsewhere" / self.mod
        shutil.copytree(self.out / self.mod, copy)
        shutil.rmtree(self.out / self.mod)
        junction(self.out / self.mod, copy)
        self.assertEqual(pipeline.fingerprint(self.out / self.mod), pipeline.fingerprint(copy))
        self.assertIn("link", self.refused_install())
        os.rmdir(self.out / self.mod)

    def test_a_build_from_before_the_studio_started(self):
        self.ok(self.post("build"))
        self.http = TestClient(create_app(compile=types.SimpleNamespace(check=lambda doc: self.checks,
                                                                        build=self.compile)),
                               base_url="http://127.0.0.1")
        self.assertIn("build again", self.refused_install())
        self.ok(self.post("build"))
        self.ok(self.post("install"))
        self.installer.assert_called_once()

    def test_a_failed_build_takes_back_the_last_good_one(self):
        self.ok(self.post("build"))
        self.checks = [compiler.Check("name", False, "wrong")]
        self.ok(self.post("build"))
        self.refused_install()

    def test_a_name_that_is_not_a_folder_s_is_never_built(self):
        self.edit({"op": "replace", "path": "/identity/mod_folder", "value": f"{UP}/{UP}/elsewhere/AnyMod"})
        step = self.ok(self.post("build"))["trial"]["steps"]["build"]
        self.assertEqual(step["status"], "failed")
        self.assertIn("not a mod folder's name", step["log"][-1]["message"])

    def test_diagnose_reads_no_folder_a_trial_names(self):
        self.ok(self.post("build"))
        self.ok(self.post("debrief", {"reached_menu": "no"}))
        trial = json.loads(self.trial_file().read_text(encoding="utf-8"))
        trial["sheet"]["mod_folder"] = str(self.elsewhere)
        self.trial_file().write_text(json.dumps(trial), encoding="utf-8")
        with mock.patch.object(pipeline, "collect") as collect:
            self.assertEqual(self.post("diagnose", {}).status_code, 409)
            collect.assert_not_called()
