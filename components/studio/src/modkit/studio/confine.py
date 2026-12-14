"""Run one program on Windows with next to nothing: the process an Operation's own code is built in.

Windows enforces all of it, from outside the program:

* an **AppContainer** without capabilities, the sandbox of Store apps. The program opens only the files and folders that
  name the container in their permissions (``grant``), or that name every app, as Windows' own and the installed programs
  do. The user's own files do not. It has no network, this computer's own addresses included.
* a **token without the user** in it, and with the rights of a standard user even when the studio runs as an
  administrator. A container may read some of the user's settings in the registry, their saved environment variables
  among them; those name the user and the administrators, who do not count here.
* a **job** of one process: it can start no other, it ends when the studio does, and its memory has a limit.
* no **window system**: no screen, keys, clipboard or window of another program.
* only the standard handles, and only the environment it is given.

Native code is no way round these: ``ctypes`` happens not to load in the box, but a ``.pyd`` the program writes into its
work folder loads and runs, with the same container, token, job and policy as the Python that loaded it. The barrier is
those, not the language.

``run`` raises ``OSError`` when any part cannot be set up, and then nothing has run.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path

AVAILABLE = sys.platform == "win32"
NAME = "modkit.studio.code-build"      # the container's: its SID is made from this, and is the same on every computer
MEMORY_MAX = 4 << 30

if AVAILABLE:
    import msvcrt
    from ctypes import wintypes as w

    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _userenv = ctypes.WinDLL("userenv", use_last_error=True)
    _advapi = ctypes.WinDLL("advapi32", use_last_error=True)

    class _Capabilities(ctypes.Structure):
        _fields_ = [("sid", ctypes.c_void_p), ("capabilities", ctypes.c_void_p), ("count", w.DWORD), ("reserved", w.DWORD)]

    class _Startup(ctypes.Structure):
        _fields_ = [("cb", w.DWORD), ("reserved", w.LPWSTR), ("desktop", w.LPWSTR), ("title", w.LPWSTR),
                    *((n, w.DWORD) for n in ("x", "y", "width", "height", "columns", "rows", "fill", "flags")),
                    ("show", w.WORD), ("extra", w.WORD), ("extra_bytes", ctypes.c_void_p),
                    ("stdin", w.HANDLE), ("stdout", w.HANDLE), ("stderr", w.HANDLE), ("attributes", ctypes.c_void_p)]

    class _Process(ctypes.Structure):
        _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]

    class _Limits(ctypes.Structure):        # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [("process_time", w.LARGE_INTEGER), ("job_time", w.LARGE_INTEGER), ("flags", w.DWORD),
                    ("set_min", ctypes.c_size_t), ("set_max", ctypes.c_size_t), ("processes", w.DWORD),
                    ("affinity", ctypes.c_size_t), ("priority", w.DWORD), ("scheduling", w.DWORD),
                    ("io", ctypes.c_ulonglong * 6), ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
                    ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]

    for lib, name, result, args in (
            (_userenv, "DeriveAppContainerSidFromAppContainerName", ctypes.c_long, (w.LPCWSTR, ctypes.POINTER(ctypes.c_void_p))),
            (_userenv, "CreateAppContainerProfile", ctypes.c_long,
             (w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, ctypes.c_void_p, w.DWORD, ctypes.POINTER(ctypes.c_void_p))),
            (_userenv, "DeleteAppContainerProfile", ctypes.c_long, (w.LPCWSTR,)),
            (_advapi, "ConvertSidToStringSidW", w.BOOL, (ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))),
            (_advapi, "OpenProcessToken", w.BOOL, (w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE))),
            (_advapi, "GetTokenInformation", w.BOOL,
             (w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD))),
            (_advapi, "SetTokenInformation", w.BOOL, (w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD)),
            (_advapi, "CreateRestrictedToken", w.BOOL,
             (w.HANDLE, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.c_void_p,
              ctypes.POINTER(w.HANDLE))),
            (_advapi, "FreeSid", ctypes.c_void_p, (ctypes.c_void_p,)),
            (_kernel, "LocalFree", ctypes.c_void_p, (ctypes.c_void_p,)),
            (_kernel, "CreateMutexW", w.HANDLE, (ctypes.c_void_p, w.BOOL, w.LPCWSTR)),
            (_kernel, "ReleaseMutex", w.BOOL, (w.HANDLE,)),
            (_kernel, "CreateJobObjectW", w.HANDLE, (ctypes.c_void_p, w.LPCWSTR)),
            (_kernel, "SetInformationJobObject", w.BOOL, (w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD)),
            (_kernel, "InitializeProcThreadAttributeList", w.BOOL,
             (ctypes.c_void_p, w.DWORD, w.DWORD, ctypes.POINTER(ctypes.c_size_t))),
            (_kernel, "UpdateProcThreadAttribute", w.BOOL,
             (ctypes.c_void_p, w.DWORD, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p)),
            (_kernel, "DeleteProcThreadAttributeList", None, (ctypes.c_void_p,)),
            (_kernel, "GetCurrentProcess", w.HANDLE, ()),
            (_advapi, "CreateProcessAsUserW", w.BOOL,
             (w.HANDLE, w.LPCWSTR, w.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, w.BOOL, w.DWORD, ctypes.c_void_p, w.LPCWSTR,
              ctypes.POINTER(_Startup), ctypes.POINTER(_Process))),
            (_kernel, "WaitForSingleObject", w.DWORD, (w.HANDLE, w.DWORD)),
            (_kernel, "GetExitCodeProcess", w.BOOL, (w.HANDLE, ctypes.POINTER(w.DWORD))),
            (_kernel, "TerminateJobObject", w.BOOL, (w.HANDLE, w.UINT)),
            (_kernel, "CloseHandle", w.BOOL, (w.HANDLE,))):
        function = getattr(lib, name)
        function.restype, function.argtypes = result, args

# PROC_THREAD_ATTRIBUTE_*, by the Windows SDK's numbers and the flag of an attribute that is given
_HANDLES, _MITIGATION, _SECURITY, _JOBS, _CHILDREN = (1 << 17 | n for n in (2, 7, 9, 13, 14))
_NO_WINDOWS = 1 << 28           # win32k system calls: always off
_HOW = 1 << 19 | 1 << 10 | 1 << 3    # extended startup info, Unicode environment, no console
_JOB_LIMITS, _JOB_UI = 9, 4
_KILL_ON_CLOSE, _ACTIVE, _MEMORY, _NO_FAULT_BOX = 0x2000, 0x8, 0x100, 0x400
_TIMEOUT, _THERE_ALREADY = 0x102, -2147024713
_FOREVER = _FAILED = (1 << 32) - 1
_TOKEN_USER, _TOKEN_LOGON = 1, 28
_NO_PRIVILEGES, _STANDARD_USER = 0x1, 0x4     # DISABLE_MAX_PRIVILEGE, LUA_TOKEN
_USERS = "S-1-5-32-545"



def _good(result: int) -> int:
    if not result:
        raise ctypes.WinError(ctypes.get_last_error())
    return result


def _sid() -> ctypes.c_void_p:
    sid = ctypes.c_void_p()
    if code := _userenv.DeriveAppContainerSidFromAppContainerName(NAME, ctypes.byref(sid)):
        raise OSError(f"Windows gives no app container ({code})")
    return sid


def _text(sid: ctypes.c_void_p | int) -> str:
    text = ctypes.c_void_p()
    _good(_advapi.ConvertSidToStringSidW(sid, ctypes.byref(text)))
    try:
        return ctypes.wstring_at(text)
    finally:
        _kernel.LocalFree(text)


def _container() -> str:
    """The container's SID, as ``S-1-15-2-...``."""
    sid = _sid()
    try:
        return _text(sid)
    finally:
        _advapi.FreeSid(sid)


def _session() -> str:
    """The SID of this logon: the user at this computer until they log off, and nobody else."""
    own = w.HANDLE()
    _good(_advapi.OpenProcessToken(_kernel.GetCurrentProcess(), 0x0008, ctypes.byref(own)))
    try:
        groups = _about(own, _TOKEN_LOGON)      # TOKEN_GROUPS: a count, then SID_AND_ATTRIBUTES, each a pointer first
        return _text(ctypes.c_void_p.from_buffer(groups, ctypes.sizeof(ctypes.c_void_p)).value)
    finally:
        _kernel.CloseHandle(own)


def windows() -> str:
    if not (folder := os.environ.get("SystemRoot")):
        raise OSError("the environment does not say where Windows is")
    return folder


@contextmanager
def alone() -> Iterator[None]:
    """One program at a time, whichever studio of this user's started it: two would share the container, so each other's
    files, and the first to end would take the profile away. A thread that has it may ask for it again."""
    mutex = _good(_kernel.CreateMutexW(None, False, f"Local\\{NAME}"))
    try:
        if _kernel.WaitForSingleObject(mutex, _FOREVER) == _FAILED:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            yield
        finally:
            _kernel.ReleaseMutex(mutex)
    finally:
        _kernel.CloseHandle(mutex)


@contextmanager
def _profile() -> Iterator[None]:
    """Windows runs a container only while the user has a profile of it: a folder of its own in the user's ``Packages``,
    and its name in the registry. It is there while the program runs, and no longer."""
    sid = ctypes.c_void_p()
    code = _userenv.CreateAppContainerProfile(NAME, NAME, "Builds an Operation's own code", None, 0, ctypes.byref(sid))
    if sid:
        _advapi.FreeSid(sid)
    if code and code != _THERE_ALREADY:
        raise OSError(f"Windows makes no app container ({code})")
    try:
        yield
    finally:
        _userenv.DeleteAppContainerProfile(NAME)


def grant(folder: Path, write: bool = False) -> None:
    """Let the container read ``folder`` and what will be made in it, or ``write`` there too. Only for a folder the studio
    made itself: this changes its permissions. Windows asks twice, for the container and for the token, which has only the
    groups: so this computer's users may read it too, and who is logged on here now write."""
    tool = Path(windows()) / "System32" / "icacls.exe"
    rights, who = ("M", _session()) if write else ("RX", _USERS)
    given = [arg for sid in (_container(), who) for arg in ("/grant", f"*{sid}:(OI)(CI)({rights})")]
    done = subprocess.run([str(tool), str(folder), *given], capture_output=True, stdin=subprocess.DEVNULL, check=False, timeout=60)
    if done.returncode:
        raise OSError(f"the permissions of the build's folder could not be set (icacls: {done.returncode})")


def _about(token: int, what: int) -> ctypes.Array:
    size = w.DWORD()
    _advapi.GetTokenInformation(token, what, None, 0, ctypes.byref(size))
    told = ctypes.create_string_buffer(size.value)
    _good(_advapi.GetTokenInformation(token, what, told, size, ctypes.byref(size)))
    return told


def _token() -> int:
    """This program's token without the user in it, and as UAC makes it for a standard user: the other groups stay, and
    the user and the administrators only count where a permission denies something. A container may read whatever names
    every app, and the user's own settings do, their saved environment variables among them; they name the user and the
    administrators too, so this closes them. Without the second, a studio run as an administrator with UAC off (or
    elevated) gave its container the user's settings: the administrators may read them."""
    own, made = w.HANDLE(), w.HANDLE()
    _good(_advapi.OpenProcessToken(_kernel.GetCurrentProcess(), 0x0001 | 0x0002 | 0x0008 | 0x0080, ctypes.byref(own)))
    try:
        user = _about(own, _TOKEN_USER)         # it starts with the one SID_AND_ATTRIBUTES that is asked for
        _good(_advapi.CreateRestrictedToken(own, _NO_PRIVILEGES | _STANDARD_USER, 1, user, 0, None, 0, None,
                                            ctypes.byref(made)))
    finally:
        _kernel.CloseHandle(own)
    return made.value


def _job() -> int:
    job = _good(_kernel.CreateJobObjectW(None, None))
    try:
        limits = _Limits(flags=_KILL_ON_CLOSE | _ACTIVE | _MEMORY | _NO_FAULT_BOX, processes=1, process_memory=MEMORY_MAX)
        _good(_kernel.SetInformationJobObject(job, _JOB_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)))
        screen = w.DWORD(0xFF)      # every JOB_OBJECT_UILIMIT_*
        _good(_kernel.SetInformationJobObject(job, _JOB_UI, ctypes.byref(screen), ctypes.sizeof(screen)))
    except BaseException:
        _kernel.CloseHandle(job)
        raise
    return job


def run(command: Sequence[str], folder: Path, env: Mapping[str, str], printed: Path, timeout_s: float) -> int | None:
    """Run ``command`` (its first part a full path) confined, in ``folder``, with the environment ``env`` and its output in
    the file ``printed``. Its exit code, or None when it was stopped after ``timeout_s``. One program at a time."""
    if not AVAILABLE:
        raise OSError("only Windows has app containers")
    with alone(), _profile():
        return _run(command, folder, env, printed, timeout_s)


def _run(command: Sequence[str], folder: Path, env: Mapping[str, str], printed: Path, timeout_s: float) -> int | None:
    env = {"LOCALAPPDATA": str(folder), **env}      # Windows puts the container's own folder here, and fails without one
    block = ctypes.create_unicode_buffer("".join(f"{k}={v}\0" for k, v in sorted(env.items(), key=lambda p: p[0].upper())) + "\0")
    line = ctypes.create_unicode_buffer(subprocess.list2cmdline(command))
    sid, process = _sid(), _Process()
    job = token = attributes = None
    try:
        job, token = _job(), _token()
        with open(printed, "wb") as log, open(os.devnull, "rb") as nothing:
            out, none = msvcrt.get_osfhandle(log.fileno()), msvcrt.get_osfhandle(nothing.fileno())
            for handle in (out, none):
                os.set_handle_inheritable(handle, True)
            security = _Capabilities(sid=sid)
            handles, jobs = (w.HANDLE * 2)(none, out), (w.HANDLE * 1)(job)
            given = ((_SECURITY, security), (_HANDLES, handles), (_JOBS, jobs), (_CHILDREN, w.DWORD(1)),
                     (_MITIGATION, ctypes.c_ulonglong(_NO_WINDOWS)))
            size = ctypes.c_size_t()
            _kernel.InitializeProcThreadAttributeList(None, len(given), 0, ctypes.byref(size))
            space = ctypes.create_string_buffer(size.value)
            _good(_kernel.InitializeProcThreadAttributeList(space, len(given), 0, ctypes.byref(size)))
            attributes = space
            for key, value in given:
                _good(_kernel.UpdateProcThreadAttribute(space, 0, key, ctypes.byref(value), ctypes.sizeof(value), None, None))
            start = _Startup(cb=ctypes.sizeof(_Startup), flags=0x100, stdin=none, stdout=out, stderr=out,
                             attributes=ctypes.cast(space, ctypes.c_void_p))
            _good(_advapi.CreateProcessAsUserW(token, command[0], line, None, None, True, _HOW, block, str(folder),
                                         ctypes.byref(start), ctypes.byref(process)))
        if _kernel.WaitForSingleObject(process.process, int(timeout_s * 1000)) == _TIMEOUT:
            _kernel.TerminateJobObject(job, 1)
            _kernel.WaitForSingleObject(process.process, 10_000)
            return None
        code = w.DWORD()
        _good(_kernel.GetExitCodeProcess(process.process, ctypes.byref(code)))
        return code.value
    finally:
        if attributes is not None:
            _kernel.DeleteProcThreadAttributeList(attributes)
        for handle in (process.thread, process.process, token, job):     # the job last: closing it ends whatever is in it
            if handle:
                _kernel.CloseHandle(handle)
        _advapi.FreeSid(sid)
