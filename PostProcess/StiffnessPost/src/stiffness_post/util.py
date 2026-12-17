"""Filesystem and owned-process helpers, with no harness dependencies."""
from __future__ import annotations

import json
import os
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
import psutil


def atomic_json(path, value):
    path = Path(path)
    temporary = path.with_name(path.name + f".{os.getpid()}.tmp")
    try:
        temporary.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def hidden_process(detached=False):
    if os.name != "nt":
        return {"start_new_session": True}
    flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    if detached:
        flags |= subprocess.DETACHED_PROCESS
        flags &= ~subprocess.CREATE_NO_WINDOW
    return {"creationflags": flags}


def process_identity(pid):
    if not pid:
        return None
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
        kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return None
        try:
            status = wintypes.DWORD()
            stamps = [wintypes.FILETIME() for _ in range(4)]
            if not kernel.GetExitCodeProcess(handle, ctypes.byref(status)) or status.value != 259:
                return None
            if not kernel.GetProcessTimes(handle, *(ctypes.byref(x) for x in stamps)):
                return None
            return str((stamps[0].dwHighDateTime << 32) | stamps[0].dwLowDateTime)
        finally:
            kernel.CloseHandle(handle)
    try:
        text = Path(f"/proc/{pid}/stat").read_text()
        fields = text[text.rfind(")") + 2:].split()
        return None if fields[0] == "Z" else fields[19]
    except (OSError, IndexError):
        return None


def worker_exited(job, identity_lookup=None, lease_expired=None):
    """A missing process identity is not proof of exit while its PID still exists."""
    from .store import startup_expired
    pid = job.get('owner_pid', 0)
    if not pid:
        return bool((lease_expired or startup_expired)(job))
    identity = (identity_lookup or process_identity)(pid)
    if identity is None:
        return not psutil.pid_exists(pid)
    return identity != job.get('owner_identity')


def terminate_owned(pid, identity):
    if not identity or process_identity(pid) != identity:
        return
    if os.name == "nt":
        done = subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                              capture_output=True, timeout=20, **hidden_process())
        if done.returncode and process_identity(pid) == identity:
            raise RuntimeError("Owned native process termination failed")
    else:
        import signal
        try:
            os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    deadline = time.monotonic() + 20
    while process_identity(pid) == identity and time.monotonic() < deadline:
        time.sleep(0.05)
    if process_identity(pid) == identity:
        raise RuntimeError("Owned native process exit could not be confirmed")


@contextmanager
def file_lock(path, timeout, cancelled=lambda: False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        if stream.seek(0, os.SEEK_END) == 0:
            stream.write(b"0")
            stream.flush()
        started = time.monotonic()
        acquired = False
        try:
            while not acquired:
                if cancelled():
                    raise InterruptedError("Cancelled while waiting for native lock")
                stream.seek(0)
                try:
                    if os.name == "nt":
                        import msvcrt
                        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
                except OSError:
                    if time.monotonic() - started >= timeout:
                        raise TimeoutError("Native lock timed out")
                    time.sleep(0.05)
            yield
        finally:
            if acquired:
                stream.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(stream, fcntl.LOCK_UN)


@contextmanager
def job_lock(runtime, identifier, timeout):
    """Serialize one job's cleanup outside the disposable job workspace."""
    if (not isinstance(identifier, str) or len(identifier) != 24
            or any(char not in '0123456789abcdef' for char in identifier)):
        raise ValueError('Invalid job lock identifier')
    with file_lock(Path(runtime)/'locks'/(identifier+'.lock'), timeout):
        yield


def short_path(value):
    path = Path(value)
    if os.name != "nt":
        return path
    import ctypes
    existing = path if path.exists() else path.parent
    buffer = ctypes.create_unicode_buffer(32768)
    size = ctypes.windll.kernel32.GetShortPathNameW(str(existing), buffer, len(buffer))
    if not size or size >= len(buffer):
        return path
    return Path(buffer.value) if path.exists() else Path(buffer.value) / path.name


def tcl_literal(value):
    # HM2020 ships a Tcl that supports only "binary format/scan" (no 8.6 "binary decode").
    return "[encoding convertfrom utf-8 [binary format H* {" + str(value).encode("utf-8").hex() + "}]]"
