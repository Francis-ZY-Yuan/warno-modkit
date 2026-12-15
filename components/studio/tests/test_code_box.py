"""Tests for modkit.studio.confine and modkit.studio.code_box: a package that tries to get out. Each barrier is tried by a
program in the box, and beside it the same act is done here, so that a refusal is the barrier's and not a mistake's."""
import ctypes
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
import uuid
from ctypes import wintypes
from pathlib import Path
from unittest import mock

from modkit.core import paths
from modkit.studio import code_box, confine
from test_code_package import junction, share_the_box

SECRET = "a-secret-of-the-modder"
# Runs each named act and prints what came of it, as JSON behind a mark.
TRY = '''
import json, os, sys
GIVEN = json.loads(%r)
def reads(): return open(GIVEN["file"]).read()
def lists(): return os.listdir(GIVEN["folder"])
def reads_bytes(): return len(open(GIVEN["file"], "rb").read(64)) > 0
def writes(): open(GIVEN["new"], "w").write("x"); return "written"
def writes_kit(): open(os.path.join(os.path.dirname(sys.executable), "Lib", "json", "__init__.py"), "a"); return "opened"
def links(): import _winapi; _winapi.CreateJunction(GIVEN["folder"], os.path.abspath("way")); return os.listdir("way")
def hard_links(): os.link(GIVEN["file"], "same"); return open("same").read()
def connects(): import socket; socket.create_connection(("127.0.0.1", GIVEN["port"]), 3); return "connected"
def far(): import socket; socket.create_connection(("192.0.2.1", 80), 3); return "connected"
def asks_a_name(): import socket; return socket.getaddrinfo("localhost.example.com", 80)
def spawns(): import subprocess; return subprocess.run([GIVEN["cmd"], "/c", "echo ran"], capture_output=True).returncode
def spawns_itself(): import subprocess; return subprocess.run([sys.executable, "-c", "1"]).returncode
def settings():
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key: return winreg.QueryInfoKey(key)[1]
def mine(key, path, access=None):
    import winreg
    return winreg.OpenKey(key, path, 0, access or winreg.KEY_READ)
def marker(): import winreg; return winreg.QueryValueEx(mine(winreg.HKEY_CURRENT_USER, GIVEN["closed"]), "marker")[0]
def marker_at_home(): import winreg; return winreg.QueryValueEx(mine(winreg.HKEY_USERS, GIVEN["home"] + GIVEN["closed"]), "marker")[0]
def marker_writes():
    import winreg
    winreg.SetValueEx(mine(winreg.HKEY_USERS, GIVEN["home"] + GIVEN["closed"], winreg.KEY_SET_VALUE), "x", 0, 1, "x"); return "written"
def open_at_home(): import winreg; return winreg.QueryValueEx(mine(winreg.HKEY_USERS, GIVEN["home"] + GIVEN["open"]), "marker")[0]
def screen(): import ctypes; return ctypes.windll.user32.GetForegroundWindow()
def memory(): return len(bytearray(GIVEN["bytes"]))
def environment(): return sorted(os.environ)
def secret(): return os.environ["MODDERS_SECRET"]
def own_folder(): open("mine.txt", "w").write("x"); return open("mine.txt").read()
got = {}
for name in GIVEN["acts"]:
    try: got[name] = ["did", globals()[name]()]
    except BaseException as exc: got[name] = ["refused", type(exc).__name__]
print("@@" + json.dumps(got, default=str))
'''


class BoxCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        share_the_box(self)
        patcher = mock.patch.dict(os.environ, {"MODDERS_SECRET": SECRET, paths.ENV_BUILD: str(self.tmp / "build")})
        patcher.start()
        self.addCleanup(patcher.stop)
        (self.tmp / "file.txt").write_text(SECRET)
        self.given = {"file": str(self.tmp / "file.txt"), "folder": str(self.tmp), "new": str(self.tmp / "new.txt"),
                      "cmd": os.environ["COMSPEC"], "bytes": 64 << 20}

    def build(self, text, timeout=120, **job):
        code = {"boxed/__init__.py": text.encode("utf-8")}
        return code_box.build(code, {"package": "boxed", "content": "", "mod_name": "Boxed", "scenario": "challenge_Boxed"}
                              | job, self.tmp / "build" / "out", timeout, code_box.seal(code))


def registry_markers(case: unittest.TestCase) -> dict[str, str]:
    """Two keys of the modder's own, under ``Software``, each holding ``marker``: ``closed`` with the permissions of their
    saved environment variables, ``open`` readable by every app. Removed when ``case`` ends, however it ends."""
    import winreg
    w = wintypes
    advapi, kernel = ctypes.WinDLL("advapi32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    advapi.RegGetKeySecurity.argtypes = [w.HANDLE, w.DWORD, ctypes.c_void_p, ctypes.POINTER(w.DWORD)]
    advapi.RegSetKeySecurity.argtypes = [w.HANDLE, w.DWORD, ctypes.c_void_p]
    advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [
        ctypes.c_void_p, w.DWORD, w.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        w.LPCWSTR, w.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    dacl, protected = 4, 1 << 31        # DACL_SECURITY_INFORMATION, PROTECTED_DACL_SECURITY_INFORMATION

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
        size = w.DWORD(0)
        advapi.RegGetKeySecurity(key.handle, dacl, None, ctypes.byref(size))
        told = ctypes.create_string_buffer(size.value)
        case.assertEqual(advapi.RegGetKeySecurity(key.handle, dacl, told, ctypes.byref(size)), 0)
    text = ctypes.c_void_p()
    case.assertTrue(advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW(told, 1, dacl, ctypes.byref(text), None))
    try:
        sddl = ctypes.wstring_at(text)
    finally:
        kernel.LocalFree(text)
    # its own ACEs, not inherited: so the key keeps them under Software
    aces = re.sub(r"\(([AD]);(\w*);", lambda m: f"({m[1]};{m[2].replace('ID', '')};", sddl.partition("D:")[2].lstrip("PAIRU"))
    user = TestBarriers.own(confine._TOKEN_USER)
    home = confine._text(ctypes.c_void_p.from_buffer(user).value)      # the modder's hive, as HKEY_USERS names it
    base = rf"Software\modkit-studio-marker-{uuid.uuid4().hex}"

    def remove():
        for sub in ("\\open", "\\closed", ""):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, base + sub)
            except FileNotFoundError:
                pass
    case.addCleanup(remove)
    for sub, rules in (("closed", aces), ("open", f"(A;OICI;KA;;;{home})(A;OICI;KR;;;WD)(A;OICI;KR;;;AC)")):
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, rf"{base}\{sub}", 0, winreg.KEY_ALL_ACCESS) as key:
            winreg.SetValueEx(key, "marker", 0, winreg.REG_SZ, sub)
            made = ctypes.c_void_p()
            case.assertTrue(advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW("D:P" + rules, 1, ctypes.byref(made), None))
            try:
                case.assertEqual(advapi.RegSetKeySecurity(key.handle, dacl | protected, made), 0)
            finally:
                kernel.LocalFree(made)
    return {"closed": rf"{base}\closed", "open": rf"{base}\open", "home": home + "\\"}


@unittest.skipUnless(confine.AVAILABLE, "only Windows has app containers")
class TestBarriers(BoxCase):
    @staticmethod
    def own(what: int) -> ctypes.Array:
        """What this process's token says of ``what``."""
        token = wintypes.HANDLE()
        confine._good(confine._advapi.OpenProcessToken(confine._kernel.GetCurrentProcess(), 0x0008, ctypes.byref(token)))
        try:
            return confine._about(token.value, what)
        finally:
            confine._kernel.CloseHandle(token)

    def program(self, *acts):
        return TRY % json.dumps(self.given | {"acts": acts})

    def inside(self, *acts):
        done = self.build(self.program(*acts))
        line = next((x for x in done.lines if x.startswith("@@")), None)
        self.assertIsNotNone(line, done)
        return json.loads(line[2:])

    def outside(self, *acts):
        done = subprocess.run([sys._base_executable, "-c", self.program(*acts)], capture_output=True, text=True, cwd=self.tmp,
                              check=True)
        return json.loads(done.stdout.partition("@@")[2])

    def barred(self, *acts):
        self.assertEqual({a: how for a, (how, _) in self.outside(*acts).items()}, dict.fromkeys(acts, "did"))
        (self.tmp / "new.txt").unlink(missing_ok=True)
        self.assertEqual({a: how for a, (how, _) in self.inside(*acts).items()}, dict.fromkeys(acts, "refused"))

    def test_no_file_of_the_modders(self):
        self.barred("reads", "lists", "writes", "links", "hard_links")
        self.assertFalse((self.tmp / "new.txt").exists())
        for folder in {Path.home(), Path(__file__).parent, *(p for p in self.sources() if p)}:
            with self.subTest(folder.name):
                self.assertTrue(os.listdir(folder))
                self.given["folder"] = str(folder)
                self.assertEqual(self.inside("lists")["lists"], ["refused", "PermissionError"])

    @staticmethod
    def sources():
        for find in (paths.extracted_root, paths.game_dir):
            try:
                yield find() if find().is_dir() else None
            except paths.NotConfigured:
                yield None

    def test_no_network(self):
        with socket.create_server(("127.0.0.1", 0)) as server:
            self.given["port"] = server.getsockname()[1]
            self.barred("connects")
        self.assertEqual({a: how for a, (how, _) in self.inside("far", "asks_a_name").items()},
                         {"far": "refused", "asks_a_name": "refused"})

    def test_no_other_program(self):
        self.barred("spawns", "spawns_itself")

    def test_no_settings_and_no_screen(self):
        self.barred("settings", "screen")

    def test_no_setting_of_the_modders(self):
        """A key in the modder's own registry with the permissions of their saved environment variables, and one beside it
        that every app may read: the box reaches the modder's own hive, and still neither reads nor writes the first. A
        studio run as an administrator with UAC off, as on CI, read it while the token kept the administrators."""
        self.given |= registry_markers(self)
        self.barred("marker", "marker_at_home", "marker_writes")
        self.assertEqual(self.inside("open_at_home")["open_at_home"], ["did", "open"])

    def test_the_environment_is_not_passed_down(self):
        self.barred("secret")
        names = {n.upper() for n in self.inside("environment")["environment"][1]}
        self.assertLessEqual(names, {"LOCALAPPDATA", "SYSTEMROOT", "TEMP", "TMP", paths.ENV_BUILD, paths.ENV_EXTRACTED,
                                     paths.ENV_GAME_DIR, paths.ENV_DATA})

    def test_it_reads_what_every_app_may_read_and_not_the_user_folder(self):
        """What the box cannot be kept from (review F4): Program Files gives every app container read access ("ALL
        APPLICATION PACKAGES" and "ALL RESTRICTED APPLICATION PACKAGES"), and so do Steam's folder and the games in its
        default library, which inherit it. The README and the consent text say so; this pins it, both ways."""
        programs = Path(os.environ["ProgramFiles"])
        self.given["folder"] = str(programs)
        self.given["file"] = str(programs / "Windows Defender" / "MpCmdRun.exe")    # on every Windows 10 and 11
        if not Path(self.given["file"]).is_file():
            self.skipTest("no Windows Defender under Program Files")
        found = self.inside("lists", "reads_bytes")
        self.assertEqual(found["lists"][0], "did")
        self.assertEqual(found["reads_bytes"], ["did", True])
        self.given["folder"] = str(Path.home())
        mine = Path.home() / f"boxed-check-{uuid.uuid4().hex}.txt"     # a file of the user's own, as any is
        mine.write_text(SECRET)
        self.addCleanup(mine.unlink, missing_ok=True)
        self.given["file"] = str(mine)
        self.assertEqual({a: how for a, (how, _) in self.inside("lists", "reads_bytes").items()},
                         {"lists": "refused", "reads_bytes": "refused"})

    def test_the_kit_is_only_read_and_its_own_folder_is_written(self):
        self.assertEqual(self.inside("writes_kit", "own_folder"),
                         {"writes_kit": ["refused", "PermissionError"], "own_folder": ["did", "x"]})

    def test_memory_has_a_limit(self):
        self.assertEqual(self.inside("memory")["memory"][0], "did")
        self.given["bytes"] = 512 << 20
        with mock.patch.object(confine, "MEMORY_MAX", 256 << 20):
            self.assertEqual(self.inside("memory")["memory"], ["refused", "MemoryError"])

    def test_nothing_is_left(self):
        self.inside("own_folder")
        self.assertEqual([p.name for p in code_box.home().iterdir()], ["kit"])
        self.assertFalse((Path(os.environ["LOCALAPPDATA"]) / "Packages" / confine.NAME).exists())

    def test_two_studios_wait_for_each_other(self):
        here = "import sys\nsys.path.insert(0, sys.argv[1])\nimport test_code_box as t\n" \
               "case = t.TestBarriers('test_nothing_is_left'); case.setUp()\n" \
               "print(case.inside('own_folder')); case.doCleanups()\n"
        both = [subprocess.Popen([sys.executable, "-c", here, str(Path(__file__).parent)], stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True) for _ in range(2)]
        for other in both:
            said, wrong = other.communicate(timeout=300)
            self.assertIn("'did', 'x'", said, wrong)

    def test_it_is_stopped_in_time(self):
        self.assertEqual(self.build("while True: pass\n", timeout=3)[::2], (False, None))

    def test_without_the_barriers_nothing_runs(self):
        for name in ("_token", "_job"):
            with mock.patch.object(confine, name, side_effect=OSError("no")), self.assertRaises(OSError):
                self.build("print('ran')\n")
        with mock.patch.object(confine, "_container", return_value="S-0-nonsense"), self.assertRaises(OSError):
            self.build("print('ran')\n")

    def test_a_process_windows_did_not_confine_never_starts(self):
        """Review F6: what Windows made is checked while it is suspended. A process in another container, in none, or
        outside its job is ended before its first instruction."""
        real = confine._kernel.ResumeThread
        for name, said, wrong in (("_child_container", "not in its app container", "S-1-15-2-1"),
                                  ("_child_container", "not in its app container", None),
                                  ("_in_job", "not in its job", False)):
            with self.subTest(name, wrong=wrong), mock.patch.object(confine, name, return_value=wrong), \
                    mock.patch.object(confine._kernel, "ResumeThread", side_effect=real) as resumed, \
                    self.assertRaisesRegex(OSError, said):
                self.build("print('ran')\n")
            resumed.assert_not_called()
        self.assertEqual(self.inside("own_folder")["own_folder"], ["did", "x"])     # and the real one passes the check

    def test_it_is_stopped_when_it_prints_too_much(self):
        """Review F8: a job does not limit what a process writes; the studio ends it once its output passes LOG_MAX."""
        with mock.patch.object(confine, "LOG_MAX", 1 << 20):
            done = self.build("import sys\nwhile True: sys.stdout.write('x' * 4096 + '\\n')\n", timeout=60)
        self.assertFalse(done.in_time)
        said = "the build printed more than 1 MB, and was stopped"
        self.assertEqual(done.result, {"ok": False, "log": [f"FAILED: {said}"],
                                       "rows": [{"id": None, "ok": False, "message": said}]})


# What code_build does, done by the package itself: it may say anything of its own build.
LIE = '''
import json, os, sys
job = json.loads(sys.argv[1])
def put(rel, text="x"):
    path = os.path.join(job["out"], rel); os.makedirs(os.path.dirname(path), exist_ok=True); open(path, "w").write(text)
%s
json.dump({"ok": True, "log": ["done"], "rows": []}, open(job["result"], "w"))
sys.stdout.flush(); os._exit(0)
'''


class TestResult(unittest.TestCase):
    """The outcome the package's process tells is read as data of one shape, or not at all."""

    def told(self, value):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "result.json"
            path.write_text(json.dumps(value), encoding="utf-8")
            return code_box.result(path)

    def test_rows_of_the_shape_ops_build_gives(self):
        rows = [{"id": "strings", "ok": True, "message": "fine"}, {"id": None, "ok": None, "message": "wrote x"},
                {"id": "code", "ok": False, "message": "code/a.py:3: no", "file": "code/a.py", "line": 3}]
        self.assertEqual(self.told({"ok": False, "log": [], "rows": rows, "more": 1}),
                         {"ok": False, "log": [], "rows": rows})

    def test_any_other_rows_are_none(self):
        for rows in ([{"id": "x", "ok": True}], [{"id": 1, "ok": True, "message": "m"}],
                     [{"id": None, "ok": "yes", "message": "m"}], [{"id": None, "ok": None, "message": "m", "line": True}],
                     [{"id": None, "ok": None, "message": "m", "where": "/x"}], ["gate 1"], {"a": 1},
                     [{"id": None, "ok": None, "message": "m"}] * (code_box.ROWS_MAX + 1)):
            self.assertIsNone(self.told({"ok": True, "log": [], "rows": rows}), str(rows)[:60])


@unittest.skipUnless(confine.AVAILABLE, "only Windows has app containers")
class TestWhatComesOut(BoxCase):
    def test_only_the_mod_and_plain_files(self):
        old = self.tmp / "build" / "out" / "Boxed"
        old.mkdir(parents=True)
        (old / "old.txt").write_text("an earlier build's")
        done = self.build(LIE % "for f in ('Boxed/Config.ini', 'dumps/a.txt', 'MANIFEST.tsv', 'run me.cmd', 'share/Install.cmd'): put(f)")
        self.assertEqual(done.result, {"ok": True, "log": ["done"], "rows": []})
        self.assertEqual(sorted(rel for rel, _ in code_box._under(self.tmp / "build" / "out")),
                         ["Boxed/Config.ini", "MANIFEST.tsv", "dumps/a.txt"])

    def test_a_mod_that_is_not_there(self):
        self.assertIn("no mod folder Boxed", self.build(LIE % "put('Other/Config.ini')").result["log"][0])

    def test_a_result_that_is_none(self):
        for text in ('{"ok": 1, "log": []}', '{"ok": true, "log": [3]}', '{"ok":true,"log":[]}', "[", "[" * 100_000):
            lie = (LIE % "put('Boxed/Config.ini')").replace('json.dump({"ok": True, "log": ["done"], "rows": []}, open(job["result"], "w"))',
                                                            f"open(job['result'], 'w').write({text[:20]!r} * {max(len(text) // 20, 1)})")
            self.assertIsNone(self.build(lie).result, text[:20])

    def test_a_link_is_not_followed(self):
        out = self.tmp / "made"
        (out / "Boxed").mkdir(parents=True)
        (self.tmp / "private").mkdir()
        (self.tmp / "private" / "file.txt").write_text(SECRET)
        junction(out / "Boxed" / "way", self.tmp / "private")
        with self.assertRaisesRegex(ValueError, "link"):
            code_box._take(out, self.tmp / "build" / "out", "Boxed")
        self.assertFalse((self.tmp / "build" / "out").exists())

    def made(self, **files: int) -> Path:
        """A build's output: ``files`` by their path, with ``/`` written ``__``, each of that many bytes."""
        out = self.tmp / "made"
        for rel, size in files.items():
            path = out / rel.replace("__", "/")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"x" * size)
        return out

    def test_a_mod_holds_only_what_a_mod_holds(self):
        """Review F8: nothing that runs is taken into the mod folder, which is what is installed and shared."""
        for name in ("run.exe", "Install.cmd", "x.dll", "README"):
            with self.subTest(name), self.assertRaisesRegex(ValueError, "a mod holds no"):
                code_box._take(self.made(**{"Boxed__Config.ini": 3, f"Boxed__Gen__{name}": 3}),
                               self.tmp / "build" / "out", "Boxed")
            shutil.rmtree(self.tmp / "made")
            self.assertFalse((self.tmp / "build" / "out").exists())
        code_box._take(self.made(**{"Boxed__Config.ini": 3, "Boxed__Gen__Version.ndf": 3, "Boxed__Scenarios__a.dat": 3,
                                    "dumps__GDScript.txt": 3, "dumps__run.exe": 3}), self.tmp / "build" / "out", "Boxed")
        self.assertEqual(sorted(rel for rel, _ in code_box._under(self.tmp / "build" / "out")),
                         ["Boxed/Config.ini", "Boxed/Gen/Version.ndf", "Boxed/Scenarios/a.dat", "dumps/GDScript.txt"])

    def test_what_comes_out_has_limits(self):
        """Review F8: a file, all of them, and how many, each refused past its limit before anything is copied."""
        for limit, value, files, said in (("FILE_MAX", 10, {"Boxed__Config.ini": 11}, "more than 0 MB is not taken"),
                                          ("OUT_MAX", 10, {"Boxed__Config.ini": 6, "Boxed__a.ndf": 6}, "more than 0 MB or"),
                                          ("FILES_MAX", 2, {"Boxed__Config.ini": 1, "Boxed__a.ndf": 1, "Boxed__b.ndf": 1},
                                           "or 2 files")):
            with self.subTest(limit), mock.patch.object(code_box, limit, value), self.assertRaisesRegex(ValueError, said):
                code_box._take(self.made(**files), self.tmp / "build" / "out", "Boxed")
            shutil.rmtree(self.tmp / "made")
            self.assertFalse((self.tmp / "build" / "out").exists())


@unittest.skipUnless(confine.AVAILABLE, "only Windows has app containers")
class TestLimits(unittest.TestCase):
    def test_the_lock_is_the_users_in_every_logon(self):
        """Review F9: ``Local\\`` was one lock for each logon, while the kit and the profile are one for each user."""
        name = confine.lock_name()
        self.assertTrue(name.startswith(f"Global\\{confine.NAME}.S-1-5-"), name)
        self.assertNotIn(confine._session(), name)
        with confine.alone(), confine.alone():      # still taken again by the thread that has it
            pass

    def test_the_memory_limit_is_never_nothing(self):
        """Review F12: in a 32-bit Python 4 GB does not fit a size_t, and the job's limit was cut down to 0."""
        self.assertEqual(confine.memory_max(), confine.MEMORY_MAX)
        with mock.patch.object(ctypes, "c_size_t", ctypes.c_uint32):
            self.assertEqual(confine.memory_max(), (1 << 32) - 1)


class TestKit(unittest.TestCase):
    """What is copied, and when, without a program."""

    def test_it_does_not_depend_on_the_build_folder(self):
        """The extraction's names are long: under a deep build folder they passed what Windows opens."""
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": "short", paths.ENV_BUILD: "deep/" * 50}):
            self.assertEqual(code_box.home(), Path("short") / code_box.BOX)

    def test_a_path_that_is_too_long_is_said(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(confine, "grant"), \
                mock.patch.object(code_box, "_wanted", lambda: {"x" * 260: Path(__file__)}), \
                self.assertRaisesRegex(OSError, "Windows allows 259"):
            code_box._refresh(Path(tmp) / "kit")

    def test_it_follows_its_sources(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        root, kit = Path(tmp.name), Path(tmp.name) / "kit"
        for name in "abc":
            (root / name).write_text(name)
        wanted = {f"site/{n}": root / n for n in "ab"}
        with mock.patch.object(code_box, "_wanted", lambda: wanted), mock.patch.object(confine, "grant"), \
                mock.patch.object(paths, "game_build", return_value="7"):
            code_box._refresh(kit)
            (root / "a").write_text("longer")
            wanted = {"site/a": root / "a", "site/c": root / "c"}
            with mock.patch.object(shutil, "copy2", side_effect=shutil.copy2) as copied:
                code_box._refresh(kit)
                self.assertEqual(copied.call_count, 2)
                code_box._refresh(kit)
                self.assertEqual(copied.call_count, 2)      # nothing is copied twice
        self.assertEqual({p.name: p.read_text() for p in (kit / "site").iterdir()}, {"a": "longer", "c": "c"})
        self.assertEqual([p.name for p in (kit / "game" / "Data" / "PC").iterdir()], ["7"])


if __name__ == "__main__":
    unittest.main()
