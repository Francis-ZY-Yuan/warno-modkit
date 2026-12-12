"""Tests for modkit.studio.workspace, with a stand-in document module."""
import json
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from modkit.core import paths
from modkit.studio import history, workspace

DOCS = types.SimpleNamespace(
    new=lambda name, map_id: {"identity": {"name": name}, "map": {"stock": map_id}},
    save=lambda doc, path: Path(path).write_text(json.dumps(doc), encoding="utf-8"))


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.env({workspace.ENV_HOME: str(self.tmp / "ops")})

    def env(self, values):
        patcher = mock.patch.dict(os.environ, values)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_root(self):
        self.assertEqual(workspace.root(), self.tmp / "ops")
        self.env({workspace.ENV_HOME: "", paths.ENV_BUILD: str(self.tmp / "build")})
        self.assertEqual(workspace.root(), self.tmp / "studio")

    def test_root_is_never_inside_a_checkout(self):
        checkout = self.tmp / "kit"
        checkout.mkdir()
        (checkout / workspace.CHECKOUT_MARK).write_text("")
        self.env({workspace.ENV_HOME: "", paths.ENV_BUILD: str(checkout / "build")})
        self.assertEqual(workspace.root(), self.tmp / "warno-studio")
        self.env({workspace.ENV_HOME: str(checkout / "ops")})
        with self.assertRaises(workspace.WorkspaceError):
            workspace.root()

    def test_create_and_list(self):
        self.assertEqual(workspace.list_ops(), [])
        ids = [workspace.create(name, "SomeMap", DOCS) for name in ("My Öp: One!", "my op one", "Con", "作战")]
        self.assertEqual(ids, ["my-op-one", "my-op-one-2", "op-con", "operation"])
        (workspace.root() / "not-an-op").mkdir()
        self.assertEqual({o["id"]: o["name"] for o in workspace.list_ops()},
                         dict(zip(ids, ("My Öp: One!", "my op one", "Con", "作战"))))
        log = history.log(workspace.op_dir("my-op-one"))
        self.assertEqual([(e["message"], e["author"]) for e in log], [("Create My Öp: One!", "hand")])

    def test_a_failed_create_leaves_nothing(self):
        with mock.patch.object(history, "commit", side_effect=history.HistoryError("no")):
            with self.assertRaises(history.HistoryError):
                workspace.create("Op", "SomeMap", DOCS)
        self.assertEqual(list(workspace.root().iterdir()), [])

    def test_a_broken_document_is_still_listed(self):
        op_id = workspace.create("Op", "SomeMap", DOCS)
        workspace.doc_path(op_id).write_text("{")
        self.assertEqual(workspace.list_ops(), [{"id": "op", "name": "op"}])

    def test_op_dir_refuses_unknown_and_unsafe_ids(self):
        (self.tmp / workspace.DOC_NAME).write_text("{}")
        for op_id in ("missing", "..", os.path.join("..", "ops"), "", "a/b", "C:"):
            with self.assertRaises(workspace.UnknownOp):
                workspace.op_dir(op_id)


if __name__ == "__main__":
    unittest.main()
