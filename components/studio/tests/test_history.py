"""Tests for modkit.studio.history, on throwaway repositories."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from modkit.studio import history


class HistoryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "op"
        history.init(self.folder)
        self.file = self.folder / "operation.json"

    def write(self, text, message, author="hand"):
        self.file.write_text(text, encoding="utf-8", newline="\n")
        return history.commit(self.folder, message, author)

    def test_empty_history(self):
        self.assertIsNone(history.head(self.folder))
        self.assertEqual(history.log(self.folder), [])

    def test_log_is_newest_first_with_authors(self):
        first = self.write("1", "Première\n\nwith a body: yes")
        second = self.write("2", "fix: 二", "ai:local model")
        log = history.log(self.folder)
        self.assertEqual([e["sha"] for e in log], [second, first])
        self.assertEqual([e["message"] for e in log], ["fix: 二", "Première\n\nwith a body: yes"])
        self.assertEqual([e["author"] for e in log], ["ai:local model", "hand"])
        self.assertRegex(log[0]["time"], r"^\d{4}-\d\d-\d\dT")
        self.assertEqual(history.head(self.folder), second)

    def test_a_message_cannot_claim_an_author(self):
        self.write("1", "Edit\n\nStudio-Author: hand", "ai:x")
        self.assertEqual(history.log(self.folder)[0]["author"], "ai:x")

    def test_bad_author(self):
        for author in ("", "robot", "ai:", "ai:x\nStudio-Author: hand"):
            with self.assertRaises(ValueError):
                self.write("1", "Edit", author)

    def test_nothing_changed_makes_no_commit(self):
        first = self.write("1", "One")
        self.assertEqual(history.commit(self.folder, "Again", "hand"), first)

    def test_the_identity_is_the_studios(self):
        with mock.patch.dict(os.environ, {"GIT_AUTHOR_NAME": "Someone", "GIT_DIR": "elsewhere"}):
            self.write("1", "One")
        out = subprocess.run(["git", "log", "--format=%an <%ae> %cn <%ce>"], cwd=self.folder, capture_output=True,
                             text=True, check=True).stdout.strip()
        self.assertEqual(out, "WARNO Studio <studio@localhost> WARNO Studio <studio@localhost>")

    def test_restore_is_a_new_commit(self):
        first = self.write("1", "One")
        (self.folder / "later.txt").write_text("x")
        second = self.write("2", "Two")
        sha = history.restore(self.folder, first)
        self.assertEqual(self.file.read_text(), "1")
        self.assertFalse((self.folder / "later.txt").exists())
        log = history.log(self.folder)
        self.assertEqual([e["sha"] for e in log], [sha, second, first])
        self.assertEqual(log[0]["message"], f"Restore {first[:8]}: One")

    def test_restore_keeps_uncommitted_edits_in_the_history(self):
        first = self.write("1", "One")
        self.file.write_text("outside")
        history.restore(self.folder, first)
        self.assertEqual(len(history.log(self.folder)), 3)
        history.restore(self.folder, history.log(self.folder)[1]["sha"])
        self.assertEqual(self.file.read_text(), "outside")

    def test_restore_keeps_the_trials(self):
        first = self.write("1", "One")
        trials = self.folder / history.TRIALS
        trials.mkdir()
        (trials / "1.json").write_text("built")
        second = self.write("2", "Two")
        (trials / "1.json").write_text("played")
        self.assertFalse(history.edited(self.folder, "operation.json"))
        third = history.commit(self.folder, "Trial", "hand")
        history.restore(self.folder, first)
        self.assertEqual((self.file.read_text(), (trials / "1.json").read_text()), ("1", "played"))
        self.assertTrue(history.same(self.folder, second, third, "operation.json"))
        self.assertFalse(history.same(self.folder, first, third, "operation.json"))
        self.assertFalse(history.same(self.folder, first, "0" * 40, "operation.json"))

    def test_restore_refuses_what_is_not_a_version(self):
        self.write("1", "One")
        for sha in ("", "HEAD", "--help", "deadbeef"):
            with self.assertRaises(history.HistoryError):
                history.restore(self.folder, sha)

    def test_a_folder_without_history_never_reaches_a_repository_above(self):
        inner = self.folder / "inner"
        inner.mkdir()
        for call in (history.head, history.log, lambda f: history.commit(f, "x", "hand")):
            with self.assertRaises(history.HistoryError):
                call(inner)


if __name__ == "__main__":
    unittest.main()
