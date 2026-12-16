"""Tests for modkit.ops.operation.trials: the report's outcome, a trial's file, and the knowledge record a reported play
drafts, read back through the knowledge corpus as warno-record-finding's check reads it."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from modkit.core.knowledge import corpus as kcorpus
from modkit.ops import build as ops_build
from modkit.ops.operation import doc as opdoc
from modkit.ops.operation import folder, trials

DRIVE = "C" + ":"   # put together, so that the repository's own check sees no local path here
ADDRESS = hex(2**46 + 0x1234)


def report(**changes) -> dict:
    said = {"reached_menu": "yes", "loaded": "yes", "played_to_end": "yes", "lines": [], "error_text": "", "text": ""}
    return trials.Debrief.model_validate(said | changes).model_dump() | {"outcome": None, "at": "2026-12-14T10:00:00+00:00"}


def trial(debrief=None, diagnose=None, n=2) -> dict:
    debrief = debrief and debrief | {"outcome": trials.outcome(debrief)}
    sheet = {"lines": [{"id": "menu", "title": "The menu"}, {"id": "intro", "title": "The first dialog"},
                       {"id": "end-win", "title": "The win"}]}
    return {"format": 1, "n": n, "started": "2026-12-13T09:00:00+00:00", "head": "abcdef0123456789", "game_build": "999",
            "verified": False, "sheet": sheet,
            "steps": {"build": {"status": "ok", "at": "2026-12-13T09:00:00+00:00", "fingerprint": "f" * 40},
                      "debrief": debrief, "diagnose": diagnose}}


class OutcomeTest(unittest.TestCase):
    def test_one_word_for_a_report(self):
        cases = [({"reached_menu": "no"}, "menu"), ({"loaded": "no"}, "load"), ({"played_to_end": "no"}, "stopped"),
                 ({"error_text": "Oops"}, "trouble"), ({"lines": [{"id": "a", "seen": "wrong"}]}, "trouble"),
                 ({}, "clean"), ({"played_to_end": "unknown"}, "unclear")]
        for changes, word in cases:
            self.assertEqual(trials.outcome(report(**changes)), word, changes)


class FileTest(unittest.TestCase):
    def test_written_whole_and_read_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(trials.numbers(Path(tmp)), [])
            for n in (2, 10, 1):
                trials.write(Path(tmp), trial(n=n))
            (Path(tmp) / trials.FOLDER / "draft.json").write_text("{}", encoding="utf-8")
            self.assertEqual(trials.numbers(Path(tmp)), [1, 2, 10])
            self.assertEqual(trials.read(Path(tmp), 10), trial(n=10))
            self.assertEqual(list((Path(tmp) / trials.FOLDER).glob("*.tmp")), [])
            with self.assertRaises(FileNotFoundError):
                trials.read(Path(tmp), 3)

    def test_plain_cuts_paths_and_addresses(self):
        said = trials.plain({"a": [rf"at {DRIVE}\Users\someone\x.ndf and {ADDRESS}", 3]})
        self.assertEqual(said, {"a": ["at <path> and <address>", 3]})


class RecordTest(unittest.TestCase):
    def setUp(self):
        self.doc = opdoc.new("Hold On", "Geisa")

    def loaded(self, text: str):
        """The draft, saved where a project keeps its trials, read as the knowledge check reads it."""
        with tempfile.TemporaryDirectory() as tmp:
            record_id = text.split("\n")[1].removeprefix("id: ")
            path = Path(tmp) / trials.RECORDS / "trials" / f"{record_id}.md"
            path.parent.mkdir(parents=True)
            path.write_text(text, encoding="utf-8")
            corpus = kcorpus.load([kcorpus.project_root(Path(tmp))])
        self.assertEqual(corpus.issues, [])
        self.assertEqual(list(corpus.trials), [record_id])
        return corpus.trials[record_id]

    def test_a_clean_play(self):
        played = report(lines=[{"id": "menu", "seen": "seen"}, {"id": "end-win", "seen": "seen"}], text="All good.")
        text = trials.record_draft(trial(played), self.doc, "hold-on")
        record = self.loaded(text)
        self.assertEqual((record.id, record.kind, record.outcome), ("2026-12-14-hold-on-trial2", "play", "pass"))
        self.assertEqual((record.build, record.game_version, record.mechanisms, record.symptom),
                         ("f" * trials.BUILD_CHARS, "999", (), ""))
        self.assertEqual(record.result, "Played to its end as the play sheet said")
        self.assertIn(trials.FILL_MECHANISMS, text)
        self.assertIn("not verified", text)
        self.assertIn("2 seen", text)
        self.assertIn("The modder: All good.", text)

    def test_the_name_is_said_once(self):
        played = report(lines=[{"id": "menu", "seen": "seen"}])
        self.assertIn("Trial 2 of the Operation Hold On (mod folder", trials.record_draft(trial(played), self.doc))
        named = opdoc.new("Operation Twin Strike", "Geisa")
        self.assertIn("Trial 2 of Operation Twin Strike (mod folder", trials.record_draft(trial(played), named))

    def test_a_failed_load_keeps_the_error_box_word_for_word(self):
        box = 'Fatal error: Property "X" must be defined\n(TSomeClass) # not a comment'
        text = trials.record_draft(trial(report(loaded="no", error_text=box)), self.doc, "Hold On!")
        record = self.loaded(text)
        self.assertEqual((record.kind, record.outcome, record.symptom), ("launch", "fail", box))
        self.assertTrue(record.id.endswith("-hold-on-trial2"))

    def test_the_diagnosis_names_the_mechanisms(self):
        diagnose = {"status": "ok", "findings": [
            {"id": "error-text", "ok": False, "records": ["crash-box-hides-the-error", "some-lesson"]},
            {"id": "crash", "ok": True, "records": ["txn-tag-config-hash"]}],
            "records": [{"id": "crash-box-hides-the-error", "kind": "mechanism"},
                        {"id": "txn-tag-config-hash", "kind": "mechanism"}, {"id": "some-lesson", "kind": "lesson"}]}
        played = report(lines=[{"id": "intro", "seen": "not_seen"}, {"id": "end-win", "seen": "wrong"}])
        text = trials.record_draft(trial(played, diagnose), self.doc)
        self.assertIn("mechanisms: [crash-box-hides-the-error]\n", text)
        self.assertNotIn(trials.FILL_MECHANISMS, text)
        self.assertIn("# The diagnosis also matched: txn-tag-config-hash, some-lesson", text)
        self.assertIn("not seen: The first dialog; wrong: The win.", text)
        self.assertIn("outcome: mixed", text)

    def test_no_local_path_and_no_report(self):
        played = report(error_text=rf"cannot open {DRIVE}\Users\someone\Saved Games\x.ndf", text=f"see {DRIVE}/stuff")
        text = trials.record_draft(trial(played), self.doc)
        self.assertNotIn("someone", text)
        self.assertNotIn("stuff", text)
        self.loaded(text)
        with self.assertRaises(ValueError):
            trials.record_draft(trial(None), self.doc)


class CommandTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.op = Path(tmp.name).resolve() / "hold-on"
        self.op.mkdir()
        (self.op / folder.DOC).write_text(json.dumps(opdoc.to_json(opdoc.new("Hold On", "Geisa"))), encoding="utf-8")

    def run_(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                mock.patch.object(sys, "path", list(sys.path)), mock.patch.object(ops_build, "_utf8_streams"):
            code = folder.main(["record", str(self.op), *argv])
        return code, out.getvalue(), err.getvalue()

    def test_record_prints_the_draft(self):
        code, _, err = self.run_()
        self.assertEqual(code, 1)
        self.assertIn("no trial", err)
        trials.write(self.op, trial(report(), n=1))
        trials.write(self.op, trial(None, n=2))
        code, out, _ = self.run_()
        self.assertEqual(code, 0)
        self.assertIn("id: 2026-12-14-hold-on-trial1\n", out)
        self.assertEqual(self.run_("1")[1], out)
        code, _, err = self.run_("2")
        self.assertEqual(code, 1)
        self.assertIn("has no report yet", err)
        self.assertEqual(self.run_("7")[0], 1)


if __name__ == "__main__":
    unittest.main()
