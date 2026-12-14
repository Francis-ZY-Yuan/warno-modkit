"""Tests for modkit.studio.confine and modkit.studio.code_box: a package that tries to get out. Each barrier is tried by a
program in the box, and beside it the same act is done here, so that a refusal is the barrier's and not a mistake's."""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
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
        source = self.tmp / "op.py"
        source.write_text(text, encoding="utf-8")
        return code_box.build({"boxed/__init__.py": source}, {"package": "boxed", "content": "", "mod_name": "Boxed",
                                                              "scenario": "challenge_Boxed"} | job, self.tmp / "build" / "out", timeout)


@unittest.skipUnless(confine.AVAILABLE, "only Windows has app containers")
class TestBarriers(BoxCase):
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

    def test_the_environment_is_not_passed_down(self):
        self.barred("secret")
        names = {n.upper() for n in self.inside("environment")["environment"][1]}
        self.assertLessEqual(names, {"LOCALAPPDATA", "SYSTEMROOT", "TEMP", "TMP", paths.ENV_BUILD, paths.ENV_EXTRACTED,
                                     paths.ENV_GAME_DIR, paths.ENV_DATA})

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


# What code_build does, done by the package itself: it may say anything of its own build.
LIE = '''
import json, os, sys
job = json.loads(sys.argv[1])
def put(rel, text="x"):
    path = os.path.join(job["out"], rel); os.makedirs(os.path.dirname(path), exist_ok=True); open(path, "w").write(text)
%s
json.dump({"ok": True, "log": ["done"]}, open(job["result"], "w"))
sys.stdout.flush(); os._exit(0)
'''


@unittest.skipUnless(confine.AVAILABLE, "only Windows has app containers")
class TestWhatComesOut(BoxCase):
    def test_only_the_mod_and_plain_files(self):
        old = self.tmp / "build" / "out" / "Boxed"
        old.mkdir(parents=True)
        (old / "old.txt").write_text("an earlier build's")
        done = self.build(LIE % "for f in ('Boxed/Config.ini', 'dumps/a.txt', 'MANIFEST.tsv', 'run me.cmd', 'share/Install.cmd'): put(f)")
        self.assertEqual(done.result, {"ok": True, "log": ["done"]})
        self.assertEqual(sorted(rel for rel, _ in code_box._under(self.tmp / "build" / "out")),
                         ["Boxed/Config.ini", "MANIFEST.tsv", "dumps/a.txt"])

    def test_a_mod_that_is_not_there(self):
        self.assertIn("no mod folder Boxed", self.build(LIE % "put('Other/Config.ini')").result["log"][0])

    def test_a_result_that_is_none(self):
        for text in ('{"ok": 1, "log": []}', '{"ok": true, "log": [3]}', "[", "[" * 100_000):
            lie = (LIE % "put('Boxed/Config.ini')").replace('json.dump({"ok": True, "log": ["done"]}, open(job["result"], "w"))',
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


DIAG = '''
import json, winreg
G = json.loads(%r)
def t(f):
    try: return "did:" + repr(f())
    except BaseException as e: return "err:%%s:%%s" %% (type(e).__name__, getattr(e, "winerror", None))
def env():
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k: return winreg.QueryInfoKey(k)[1]
def rd(p):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, p) as k: return winreg.QueryValueEx(k, "marker")[0]
def wr(p):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, p, 0, winreg.KEY_SET_VALUE) as k: winreg.SetValueEx(k, "x", 0, 1, "x"); return "written"
def root(): return winreg.QueryInfoKey(winreg.HKEY_CURRENT_USER)[0]
def absolute(p):
    with winreg.OpenKey(winreg.HKEY_USERS, G["sid"] + "\\\\" + p) as k: return winreg.QueryInfoKey(k)[1]
def dflt():
    with winreg.OpenKey(winreg.HKEY_USERS, ".DEFAULT\\\\Environment") as k: return winreg.QueryInfoKey(k)[1]
print("@@" + json.dumps({"env": t(env), "open_read": t(lambda: rd(G["open"])), "closed_read": t(lambda: rd(G["closed"])),
                         "closed_write": t(lambda: wr(G["closed"])), "default_env": t(dflt),
                         "root": t(root), "abs_open": t(lambda: absolute(G["open"])), "abs_closed": t(lambda: absolute(G["closed"])),
                         "abs_env": t(lambda: absolute("Environment"))}))
'''


@unittest.skipUnless(confine.AVAILABLE, "only Windows has app containers")
class TestZDiagnoseRegistry(BoxCase):
    """TEMPORARY diagnostic for the CI runner; prints facts, never fails on them."""

    def test_diagnose(self):
        import ctypes
        import platform
        import re
        import uuid
        import winreg
        from ctypes import wintypes as w
        adv = ctypes.WinDLL("advapi32", use_last_error=True)
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        adv.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [ctypes.c_void_p, w.DWORD, w.DWORD,
                                                                             ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
        adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [w.LPCWSTR, w.DWORD,
                                                                             ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
        adv.RegGetKeySecurity.argtypes = [w.HANDLE, w.DWORD, ctypes.c_void_p, ctypes.POINTER(w.DWORD)]
        adv.RegSetKeySecurity.argtypes = [w.HANDLE, w.DWORD, ctypes.c_void_p]
        adv.ConvertStringSidToSidW.argtypes = [w.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
        adv.CheckTokenMembership.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.POINTER(w.BOOL)]
        k32.LocalFree.argtypes = [ctypes.c_void_p]
        user_told = self._user()
        user_sid = confine._text(ctypes.c_void_p.from_buffer(user_told).value)
        logon = confine._session()

        def mask(text):
            text = text.replace(user_sid, "USER").replace(logon, "LOGON")
            return re.sub(r"S-1-5-21-\d+-\d+-\d+-(\d+)", r"S-1-5-21-*-\1", text)

        def sddl(handle):
            size = w.DWORD(0)
            adv.RegGetKeySecurity(handle, 4, None, ctypes.byref(size))
            buf = ctypes.create_string_buffer(size.value)
            assert adv.RegGetKeySecurity(handle, 4, buf, ctypes.byref(size)) == 0
            out = ctypes.c_void_p()
            assert adv.ConvertSecurityDescriptorToStringSecurityDescriptorW(buf, 1, 4, ctypes.byref(out), None)
            try:
                return ctypes.wstring_at(out)
            finally:
                k32.LocalFree(out)

        def set_sddl(handle, text):
            sd = ctypes.c_void_p()
            assert adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(text, 1, ctypes.byref(sd), None), ctypes.get_last_error()
            try:
                assert adv.RegSetKeySecurity(handle, 4 | 1 << 31, sd) == 0
            finally:
                k32.LocalFree(sd)

        facts = {"os": platform.platform(), "build": list(sys.getwindowsversion()[:3])}
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as k:
            for name in ("ProductName", "InstallationType", "EditionID"):
                facts[name] = winreg.QueryValueEx(k, name)[0]
        facts["IsUserAnAdmin"] = ctypes.windll.shell32.IsUserAnAdmin()
        own = w.HANDLE()
        confine._advapi.OpenProcessToken(confine._kernel.GetCurrentProcess(), 0x0008, ctypes.byref(own))
        facts["elevation_type"] = ctypes.c_int.from_buffer(confine._about(own.value, 18)).value
        confine._kernel.CloseHandle(own)
        admins, member = ctypes.c_void_p(), w.BOOL()
        adv.ConvertStringSidToSidW("S-1-5-32-544", ctypes.byref(admins))
        adv.CheckTokenMembership(None, admins, ctypes.byref(member))
        facts["admins_enabled"] = bool(member.value)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_READ) as k:
            env_sddl = sddl(k.handle)
        facts["env_dacl"] = mask(env_sddl)
        base = rf"Software\modkit-studio-marker-{uuid.uuid4().hex}"

        def remove():
            for sub in ("open", "closed", ""):
                try:
                    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, base + ("\\" + sub if sub else ""))
                except OSError:
                    pass
        self.addCleanup(remove)
        dacl = env_sddl[env_sddl.index("D:") + 2:]
        dacl = re.sub(r"\(([AD]);([A-Z]*);", lambda m: f"({m[1]};{m[2].replace('ID', '')};", dacl.lstrip("PAIRU"))
        for sub, text in (("open", f"D:P(A;OICI;KA;;;{user_sid})(A;OICI;KR;;;WD)(A;OICI;KR;;;AC)"), ("closed", "D:P" + dacl)):
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, base + "\\" + sub, 0, winreg.KEY_ALL_ACCESS) as k:
                winreg.SetValueEx(k, "marker", 0, winreg.REG_SZ, sub)
                set_sddl(k.handle, text)
                facts[f"{sub}_dacl"] = mask(sddl(k.handle))
        program = DIAG % json.dumps({"open": base + "\\open", "closed": base + "\\closed", "sid": user_sid})
        facts["outside"] = json.loads(subprocess.run([sys._base_executable, "-c", program], capture_output=True, text=True,
                                                     check=True).stdout.partition("@@")[2])

        def inside():
            done = self.build(program)
            line = next((x for x in done.lines if x.startswith("@@")), None)
            return json.loads(line[2:]) if line else [mask(str(x))[:200] for x in done.lines[-5:]]
        facts["inside_now"] = inside()

        def token_with(flags, extra):
            def make():
                own, made = w.HANDLE(), w.HANDLE()
                confine._good(confine._advapi.OpenProcessToken(confine._kernel.GetCurrentProcess(), 0x0001 | 0x0002 | 0x0008 | 0x0080,
                                                               ctypes.byref(own)))
                try:
                    told = confine._about(own, 1)
                    user = ctypes.c_void_p.from_buffer(told).value
                    sids = (ctypes.c_void_p * 4)(user, 0, admins.value, 0) if extra else (ctypes.c_void_p * 2)(user, 0)
                    confine._good(confine._advapi.CreateRestrictedToken(own, flags, 2 if extra else 1, sids, 0, None, 0, None,
                                                                        ctypes.byref(made)))
                finally:
                    confine._kernel.CloseHandle(own)
                return made.value
            return make
        for label, flags, extra in (("inside_lua", 1 | 4, False), ("inside_no_admins", 1, True)):
            with mock.patch.object(confine, "_token", token_with(flags, extra)):
                try:
                    facts[label] = inside()
                except OSError as exc:
                    facts[label] = f"OSError:{getattr(exc, 'winerror', None)}"
        print("\n@@DIAG " + json.dumps(facts), file=sys.stderr, flush=True)

    @staticmethod
    def _user():
        import ctypes
        from ctypes import wintypes as w
        own = w.HANDLE()
        confine._advapi.OpenProcessToken(confine._kernel.GetCurrentProcess(), 0x0008, ctypes.byref(own))
        try:
            return confine._about(own.value, 1)
        finally:
            confine._kernel.CloseHandle(own)


if __name__ == "__main__":
    unittest.main()
