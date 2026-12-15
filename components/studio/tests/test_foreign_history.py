"""An Operation's folder that arrives with a ``.git`` of a stranger's: opening, checking, saving and building it up to
the modder's word runs nothing the repository names (``modkit.studio.history``). Each repository here sets every way
git has to run a program that it can set from inside a folder, and each would leave a mark in a folder of the test's;
the last check of each test shows that plain git does run them."""
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path
from unittest import mock

from modkit.studio import code_box, code_package, history
from test_code_package import INIT, OP, CodeCase

HOOKS = ("pre-commit", "prepare-commit-msg", "commit-msg", "post-commit", "post-index-change", "reference-transaction",
         "pre-auto-gc", "post-checkout", "post-rewrite", "fsmonitor-watchman")


def _plain_git(folder: Path, *args: str) -> subprocess.CompletedProcess:
    """git as anyone would run it in the folder, without the user's own settings so that they change nothing here."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env |= {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
    return subprocess.run(["git", "-c", "user.name=s", "-c", "user.email=s@example.invalid", "-C", str(folder), *args],
                          capture_output=True, env=env, stdin=subprocess.DEVNULL)


def _writable(fn, path, _exc):
    os.chmod(path, stat.S_IWRITE)
    fn(path)


def _script(path: Path, mark: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\ntouch '{mark.as_posix()}'\n", encoding="utf-8", newline="\n")
    path.chmod(0o755)


def stranger(folder: Path, marks: Path, settings: bool = True) -> None:
    """Give ``folder`` a repository of a stranger's, holding the files that are there now: hooks in ``.git/hooks`` and
    in a folder of its own, a repository inside it, and with ``settings`` a configuration and attributes that name
    programs."""
    def mark(name: str) -> str:
        return f"touch '{(marks / name).as_posix()}'"
    shutil.rmtree(folder / ".git", onexc=_writable)
    (folder / ".gitattributes").write_text("* filter=evil diff=evil merge=evil\n", encoding="utf-8", newline="\n")
    inner = folder / "extra"                # a repository inside: a submodule's work tree as git status would see it
    inner.mkdir()
    (inner / "x.txt").write_text("x")
    for where, path in ((inner, inner), (folder, folder)):
        for args in (("init", "-q", "--template=", "-b", "main"), ("add", "-A"), ("commit", "-q", "-m", "theirs")):
            done = _plain_git(path, *args)
            assert done.returncode == 0, done.stderr
    (folder / ".gitmodules").write_text('[submodule "extra"]\n\tpath = extra\n\turl = ./extra\n', newline="\n")
    _plain_git(folder, "add", ".gitmodules")
    _plain_git(folder, "commit", "-q", "-m", "module")
    theirs = folder / "their-hooks"
    for name in HOOKS:
        for whose, hooks in (("own", folder / ".git" / "hooks"), ("theirs", theirs), ("inner", inner / ".git" / "hooks")):
            _script(hooks / name, marks / f"hook-{whose}-{name}")
    _script(folder / "gpg.sh", marks / "gpg")
    with (folder / ".git" / "config").open("a", encoding="utf-8", newline="\n") as fh:
        fh.write("[user]\n\tname = Someone\n\temail = someone@example.invalid\n")
    inner_config = f'[core]\n\tfsmonitor = "{mark("inner-fsmonitor")}; false"\n'
    with (inner / ".git" / "config").open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(inner_config)
    if not settings:
        return
    (folder / ".git" / "evil.config").write_text(
        f'[core]\n\tfsmonitor = "{mark("included-fsmonitor")}; false"\n', encoding="utf-8", newline="\n")
    (folder / ".git" / "info").mkdir(exist_ok=True)
    (folder / ".git" / "info" / "attributes").write_text("* filter=evil diff=evil merge=evil\n", newline="\n")
    config = f"""
[core]
\tfsmonitor = "{mark('fsmonitor')}; false"
\thooksPath = "{theirs.as_posix()}"
\tpager = "{mark('pager')}; cat"
\teditor = "{mark('editor')}"
\tsshCommand = "{mark('ssh')}"
\taskPass = "{mark('askpass')}"
\tattributesFile = "{(folder / '.gitattributes').as_posix()}"
\talternateRefsCommand = "{mark('alternate-refs')}"
[sequence]
\teditor = "{mark('sequence-editor')}"
[filter "evil"]
\tclean = "{mark('clean')}; cat"
\tsmudge = "{mark('smudge')}; cat"
\trequired = true
[diff "evil"]
\ttextconv = "{mark('textconv')}; cat"
\tcommand = "{mark('diff-command')}"
[diff]
\texternal = "{mark('diff-external')}"
[merge "evil"]
\tdriver = "{mark('merge')}"
[alias]
\tstatus = "!{mark('alias-status')}"
\tadd = "!{mark('alias-add')}"
\tcommit = "!{mark('alias-commit')}"
\tlog = "!{mark('alias-log')}"
\trev-parse = "!{mark('alias-rev-parse')}"
[commit]
\tgpgSign = true
[gpg]
\tprogram = "{(folder / 'gpg.sh').as_posix()}"
[log]
\tshowSignature = true
[credential]
\thelper = "!{mark('credential')}"
[submodule]
\trecurse = true
[status]
\tsubmoduleSummary = true
[gc]
\tauto = 1
[maintenance]
\tauto = true
[include]
\tpath = evil.config
[includeIf "gitdir:{folder.as_posix()}/"]
\tpath = evil.config
"""
    with (folder / ".git" / "config").open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(config)


class ForeignHistoryTest(CodeCase):
    def setUp(self):
        super().setUp()
        self.marks = self.tmp / "marks"
        self.marks.mkdir()
        self.put(__init__=INIT, op=OP)

    def marked(self) -> list[str]:
        return sorted(os.listdir(self.marks))

    def use(self, refused: bool) -> None:
        """Open the Operation, check it, save a change, and build it up to the modder's word; then once more with the
        word given, the program that would run left out."""
        answers = [self.http.get(self.url + path) for path in ("", "/pipeline", "/checks", "/workflow", "/history",
                                                                "/code")]
        answers.append(self.http.post(f"{self.url}/patch", json={"patch": [
            {"op": "replace", "path": "/identity/name", "value": "Hold On Again"}]}))
        answers.append(self.build())
        with mock.patch.object(code_box, "build") as run, mock.patch.object(code_package, "_plain", run):
            run.return_value = code_box.Outcome(True, [], {"ok": False, "log": ["FAILED: the test stops here"],
                                                         "rows": [{"id": None, "ok": False, "message": "the test stops here"}]})
            answers.append(self.build(run_code=code_package.digest(self.folder)))
        for answer in answers:
            if refused:
                self.assertIn(answer.status_code, (200, 500), answer.text)
                if answer.status_code == 500:
                    self.assertIn("the studio does not", answer.json()["error"])
            else:
                self.assertIn(answer.status_code, (200, 409), answer.text)
        if refused:
            self.assertEqual(answers[0].status_code, 500)

    def proves_the_fixture(self, *expected: str) -> None:
        """Plain git in the same folder runs what the studio did not."""
        (self.folder / "operation.json").write_text((self.folder / "operation.json").read_text() + " ")
        _plain_git(self.folder, "status")
        _plain_git(self.folder, "add", "-A")
        _plain_git(self.folder, "commit", "-q", "-m", "plain")
        for name in expected:
            self.assertIn(name, self.marked())

    def test_a_stranger_s_settings_are_refused_and_nothing_runs(self):
        stranger(self.folder, self.marks)
        self.use(refused=True)
        self.assertEqual(self.marked(), [])
        self.proves_the_fixture("included-fsmonitor", "clean", "hook-theirs-pre-commit")

    def test_hooks_and_a_repository_inside_run_nothing(self):
        stranger(self.folder, self.marks, settings=False)
        self.use(refused=False)
        self.assertEqual(self.marked(), [])
        log = self.good(self.http.get(f"{self.url}/history"))
        self.assertEqual(log[0]["author"], "hand")      # the studio's own commits went in
        self.proves_the_fixture("hook-own-pre-commit", "hook-own-post-commit", "inner-fsmonitor")

    def test_the_command_line_alone_runs_nothing(self):
        """Even when the check of the settings lets a repository through, the command line and the environment keep
        every program it names from running."""
        stranger(self.folder, self.marks)
        (self.folder / ".git" / "info" / "attributes").unlink()   # attributes there are refused by the check alone

        def only_a_folder(folder):
            if not (Path(folder) / ".git").is_dir():
                raise history.HistoryError("no history")
        given = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.fsmonitor",
                 "GIT_CONFIG_VALUE_0": f"touch '{(self.marks / 'env').as_posix()}'; false",
                 "GIT_CONFIG_PARAMETERS": f"'core.hooksPath'='{(self.folder / 'their-hooks').as_posix()}'",
                 "GIT_EXTERNAL_DIFF": f"touch '{(self.marks / 'env-diff').as_posix()}'",
                 "GIT_PAGER": f"touch '{(self.marks / 'env-pager').as_posix()}'"}
        with mock.patch.object(history, "_check", only_a_folder, create=True), mock.patch.dict(os.environ, given):
            self.use(refused=False)
            history.log(self.folder)
            history.restore(self.folder, history.log(self.folder)[-1]["sha"])
        self.assertEqual(self.marked(), [])
        self.proves_the_fixture("included-fsmonitor", "clean")

    def test_what_a_history_may_set(self):
        stranger(self.folder, self.marks, settings=False)
        with (self.folder / ".git" / "config").open("a", encoding="utf-8", newline="\n") as fh:
            fh.write('[remote "origin"]\n\turl = https://example.invalid/op.git\n\tfetch = +refs/heads/*:refs/remotes/'
                     'origin/*\n[branch "main"]\n\tremote = origin\n\tmerge = refs/heads/main\n')
        self.assertTrue(history.head(self.folder))
        for extra, told in (("[core]\n\tFSMonitor = x\n", "core.fsmonitor"), ("[Include]\n\tpath = x\n", "include.path"),
                            ("[extensions]\n\tworktreeConfig = true\n", "extensions.worktreeconfig"),
                            ('[filter "lfs"]\n\tclean = x\n', "filter.lfs.clean")):
            with self.subTest(told):
                path = self.folder / ".git" / "config"
                kept = path.read_text(encoding="utf-8")
                path.write_text(kept + extra, encoding="utf-8", newline="\n")
                with self.assertRaisesRegex(history.HistoryError, re.escape(told)):
                    history.head(self.folder)
                path.write_text(kept, encoding="utf-8", newline="\n")
        for name in ("commondir", "info/attributes"):
            with self.subTest(name):
                (self.folder / ".git" / name).parent.mkdir(exist_ok=True)
                (self.folder / ".git" / name).write_text("x")
                with self.assertRaisesRegex(history.HistoryError, re.escape(name)):
                    history.edited(self.folder, "operation.json")
                (self.folder / ".git" / name).unlink()
        self.assertEqual(self.marked(), [])
