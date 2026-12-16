"""What a build runs of an Operation's code is byte for byte what the modder agreed to: read once, under the Operation's
lock, committed, and checked again in the folder the program runs from, the moment before it starts. Nothing written to
``code/`` after that is run, a link or a file with another name outside is not read, and nothing beside ``code/`` can be
imported."""
import os
import shutil
import unittest
from unittest import mock

from modkit.studio import code_box, code_package, confine, history
from test_code_package import INIT, OP, CodeCase, junction

ANOTHER = "def content():\n    raise ValueError('not what you agreed to')\n"


class AgreedCodeTest(CodeCase):
    def setUp(self):
        super().setUp()
        self.outside = self.tmp / "outside"
        self.outside.mkdir()
        (self.outside / "secret.py").write_text("SECRET = 1\n")

    def fresh(self):
        shutil.rmtree(self.folder / "code", ignore_errors=True)
        self.put(__init__=INIT, op=OP)

    def run_box(self, meanwhile):
        """Build with the modder's word for the code as it is now, while ``meanwhile`` changes it during the checks (whose
        lock is not held): what the program was given, the digest it was given, and the state after."""
        agreed, snapshot = self.state()["code"]["digest"], code_package.snapshot(self.folder)
        studio, seen = self.http.app.state.studio, {}
        real = studio.checks

        def checks(doc):
            meanwhile()
            return real(doc)

        def box(code, job, out, timeout, mark=None):
            seen["code"], seen["agreed"] = dict(code), mark
            return code_box.Outcome(True, [], {"ok": False, "log": ["FAILED: stopped here"],
                                                         "rows": [{"id": None, "ok": False, "message": "stopped here"}]})
        with mock.patch.object(studio, "checks", checks), mock.patch.object(code_box, "build", box), \
                mock.patch.object(code_package, "_plain", box):
            state = self.good(self.build(run_code=agreed))
        return agreed, snapshot, seen, state

    def test_what_changes_after_the_word_is_not_what_runs(self):
        mission = self.folder / "code" / "mission"

        def swap():     # a whole new file in its place, as an editor saves one
            (mission / "new").write_text(ANOTHER, encoding="utf-8")
            os.replace(mission / "new", mission / "op.py")
        for name, meanwhile in (
                ("changed", lambda: (mission / "op.py").write_text(ANOTHER, encoding="utf-8")),
                ("added", lambda: (mission / "more.py").write_text(ANOTHER, encoding="utf-8")),
                ("removed", lambda: (mission / "op.py").unlink()),
                ("swapped", swap),
                ("a link", lambda: junction(mission / "more", self.outside))):
            with self.subTest(name):
                self.fresh()
                agreed, snapshot, seen, state = self.run_box(meanwhile)
                self.assertEqual(seen.get("code"), snapshot)
                self.assertEqual(code_box.seal(seen["code"]), agreed)
                self.assertEqual(seen["agreed"], agreed)
                self.assertEqual(state["trial"]["code"], agreed)
                self.assertTrue(state["changed"])       # the files there now are not the trial's
                if (mission / "more").is_junction():
                    os.rmdir(mission / "more")

    def test_what_the_commit_does_not_hold_is_not_built(self):
        self.fresh()
        agreed = self.state()["code"]["digest"]
        real, done = history.commit, []

        def commit(folder, *args, **kw):    # the file changes between the reading and the commit
            if not done:
                done.append(1)
                (folder / "code" / "mission" / "op.py").write_text(ANOTHER, encoding="utf-8")
            return real(folder, *args, **kw)
        with mock.patch.object(history, "commit", commit), \
                mock.patch.object(code_package, "_plain") as box, mock.patch.object(code_box, "build", box):
            state = self.good(self.build(run_code=agreed))
            box.assert_not_called()
        self.assertIn("changed while the build started", self.failed(state)[0]["message"])

    def test_the_copy_that_would_run_is_read_again(self):
        code = {"mission/__init__.py": INIT.encode(), "mission/op.py": OP.encode()}
        agreed = code_box.seal(code)
        self.put(__init__=INIT, op=OP)
        self.assertEqual(agreed, code_package.digest(self.folder))
        for name, plant in (("a file more", lambda there: (there / "mission").mkdir() or
                             (there / "mission" / "x.py").write_text("x = 1\n")),
                            ("a link", lambda there: junction(there / "mission", self.outside))):
            with self.subTest(name):
                there = self.tmp / f"there-{name}"
                there.mkdir()
                plant(there)
                with self.assertRaises(code_box.NotAgreed):
                    code_box.lay(code, there, agreed)
        there = self.tmp / "there"
        there.mkdir()
        with self.assertRaises(code_box.NotAgreed):
            code_box.lay(code, there, code_box.seal({**code, "mission/op.py": b"other"}))
        self.assertEqual(list(there.iterdir()), [])
        code_box.lay(code, there, agreed)
        self.assertEqual((there / "mission" / "op.py").read_bytes(), OP.encode())

    def test_a_digest_that_is_not_the_code_runs_nothing(self):
        self.fresh()
        doc = self.http.app.state.studio.load(self.id)[0]
        code = code_package.snapshot(self.folder)
        for available, starts in ((False, (code_package.subprocess, "run")), (True, (confine, "run"))):
            if available and not confine.AVAILABLE:
                continue
            with self.subTest(confined=available), mock.patch.object(confine, "AVAILABLE", available), \
                    mock.patch.object(*starts) as started:
                done = code_package.run(code, code_box.seal({}), doc, self.tmp / "out")
                self.assertFalse(done.ok)
                self.assertIn("not the code you agreed to", "\n".join(done.log))
                started.assert_not_called()

    def test_a_hard_link_is_refused(self):
        self.fresh()
        os.link(self.outside / "secret.py", self.folder / "code" / "mission" / "secret.py")
        self.assertIn("hard link", self.state()["code"]["problem"])
        with mock.patch.object(code_package, "_plain") as box, mock.patch.object(code_box, "build", box):
            self.assertIn("hard link", self.failed(self.good(self.build()))[0]["message"])
            box.assert_not_called()

    def test_a_symbolic_link_is_refused(self):
        self.fresh()
        try:
            (self.folder / "code" / "mission" / "secret.py").symlink_to(self.outside / "secret.py")
        except OSError:
            self.skipTest("this account may not make symbolic links")
        self.assertIn("is a link", self.state()["code"]["problem"])

    @unittest.skipUnless(confine.AVAILABLE, "only Windows has app containers")
    def test_nothing_beside_the_code_can_be_imported(self):
        self.put(__init__="import secret\nimport beside\nCONTENTS = {}\n")
        (self.folder / "beside.py").write_text("x = 1\n")
        shutil.copy(self.outside / "secret.py", self.folder.parent / "secret.py")
        told = "\n".join(r["message"] for r in self.failed(self.agreed()))
        self.assertIn("No module named 'secret'", told)


if __name__ == "__main__":
    unittest.main()
