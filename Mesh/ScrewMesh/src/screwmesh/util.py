"""Filesystem and owned-process helpers, with no harness dependencies."""
from __future__ import annotations

import json
import os
import subprocess
import time
import uuid
from contextlib import contextmanager
from pathlib import Path


def atomic_json(path, value):
    path = Path(path)
    temporary = path.with_name(path.name + f".{os.getpid()}.tmp")
    try:
        with temporary.open("x", encoding="utf-8") as stream:
            stream.write(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2))
            stream.flush()
            os.fsync(stream.fileno())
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


class NativeOwnershipError(RuntimeError):
    code = "PROCESS_CLEANUP_FAILED"


@contextmanager
def kill_on_close_job():
    if os.name != "nt":
        yield None
        return
    import ctypes
    from ctypes import wintypes
    try:
        class SA(ctypes.Structure):
            _fields_ = [("nLength", wintypes.DWORD), ("descriptor", wintypes.LPVOID), ("inherit", wintypes.BOOL)]
        class Limits(ctypes.Structure):
            _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", wintypes.DWORD),
                        ("min_ws", ctypes.c_size_t), ("max_ws", ctypes.c_size_t), ("active", wintypes.DWORD),
                        ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]
        class IO(ctypes.Structure):
            _fields_ = [(name, ctypes.c_uint64) for name in ("read_ops", "write_ops", "other_ops", "read_bytes", "write_bytes", "other_bytes")]
        class Info(ctypes.Structure):
            _fields_ = [("basic", Limits), ("io", IO), ("process_memory", ctypes.c_size_t),
                        ("job_memory", ctypes.c_size_t), ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.argtypes = [ctypes.POINTER(SA), wintypes.LPCWSTR]
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel.IsProcessInJob.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle.restype = wintypes.BOOL
        handle = kernel.CreateJobObjectW(None, None)
        if not handle:
            raise OSError(ctypes.get_last_error(), "CreateJobObjectW failed")
        try:
            limits = Info()
            limits.basic.flags = 0x2000
            if not kernel.SetInformationJobObject(handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                raise OSError(ctypes.get_last_error(), "JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE unavailable")
            yield kernel, handle
        finally:
            kernel.CloseHandle(handle)
    except (OSError, AttributeError, ImportError) as exc:
        raise NativeOwnershipError(f"Windows native tree ownership unavailable; launch refused: {exc}") from exc


def _assign_native_job(job, process):
    if job is None:
        return
    import ctypes
    from ctypes import wintypes
    kernel, handle = job
    process_handle = int(process._handle)
    if not kernel.AssignProcessToJobObject(handle, process_handle):
        raise OSError(ctypes.get_last_error(), "AssignProcessToJobObject failed")
    inside = wintypes.BOOL()
    if not kernel.IsProcessInJob(process_handle, handle, ctypes.byref(inside)) or not inside.value:
        raise OSError("Native process is not in the owned Job Object")


def _resume_native(process):
    import ctypes
    from ctypes import wintypes
    if os.name != "nt":
        return
    try:
        resume = ctypes.WinDLL("ntdll").NtResumeProcess
        resume.argtypes = [wintypes.HANDLE]
        resume.restype = ctypes.c_long
        if resume(wintypes.HANDLE(int(process._handle))):
            raise OSError("NtResumeProcess failed")
    except (OSError, AttributeError) as exc:
        raise NativeOwnershipError(f"Native process resume failed; launch refused: {exc}") from exc


def _identity_value(pid, reader):
    try:
        value = reader(pid)
        return str(value) if value else None
    except (OSError, ValueError, TypeError):
        return None


@contextmanager
def launch_native(manifest, command, identity_reader=None, **options):
    identity_reader = identity_reader or process_identity
    manifest = Path(manifest)
    token = uuid.uuid4().hex
    worker_pid = os.getpid()
    worker_identity = _identity_value(worker_pid, identity_reader)
    record = {"state": "launching", "token": token, "worker_pid": worker_pid,
              "worker_identity": worker_identity, "command": list(command)}
    with kill_on_close_job() as job:
        atomic_json(manifest, record)
        process, identity = None, None
        execution_started = False
        try:
            if os.name == "nt":
                options["creationflags"] = options.get("creationflags", 0) | 0x00000004
            process = subprocess.Popen(command, **options)
            _assign_native_job(job, process)
            identity = _identity_value(process.pid, identity_reader)
            atomic_json(manifest, {**record, "state": "running", "pid": process.pid,
                                   "identity": identity, "job_object": os.name == "nt"})
            if not identity:
                raise NativeOwnershipError("Native process identity could not be recorded; cleanup_required")
            _resume_native(process)
            execution_started = True
            yield process, identity
        except BaseException as exc:
            if process is not None:
                try:
                    if identity:
                        try:
                            terminate_owned(process.pid, identity)
                        except (OSError, RuntimeError, subprocess.TimeoutExpired):
                            pass
                    if process.poll() is None:
                        process.kill()
                    process.wait(timeout=20)
                except (OSError, RuntimeError, subprocess.TimeoutExpired) as cleanup:
                    raise NativeOwnershipError(
                        f"Native launch failed and tree cleanup unconfirmed; cleanup_required: {exc}; {cleanup}") from exc
            failed = {**record, "state": "failed", "error": str(exc)}
            if process is not None:
                failed.update(pid=process.pid, identity=identity, job_object=os.name == "nt")
            try:
                atomic_json(manifest, failed)
            except (OSError, ValueError, TypeError) as manifest_error:
                raise NativeOwnershipError(
                    f"Native launch cleanup confirmed but failure manifest could not be recorded; cleanup_required: {exc}; {manifest_error}") from exc
            if execution_started or isinstance(exc, NativeOwnershipError):
                raise
            raise NativeOwnershipError(f"Native launch failed; cleanup_required: {exc}") from exc


def read_process_record(path):
    try:
        record = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise NativeOwnershipError(f"Malformed native process manifest; cleanup_required: {path}: {exc}") from exc
    if not isinstance(record, dict):
        raise NativeOwnershipError(f"Malformed native process manifest; cleanup_required: {path}")
    return record


def recover_process_record(path):
    record = read_process_record(path)
    state = record.get("state")
    if state == "launching":
        raise NativeOwnershipError(f"Native launch intent has no confirmed identity; cleanup_required/manual intervention: {path}")
    pid, identity = record.get("pid"), record.get("identity", record.get("birth"))
    if state in {"failed", "aborted"}:
        if type(pid) is not int or pid <= 0:
            return
        current = process_identity(pid)
        if current is None or (identity and current != str(identity)):
            return
        if not identity:
            raise NativeOwnershipError(
                f"Failed native process manifest has a live process without identity; cleanup_required/manual intervention: {path}")
    elif type(pid) is not int or pid <= 0 or not identity:
        raise NativeOwnershipError(f"Native process identity is missing; cleanup_required/manual intervention: {path}")
    terminate_owned(pid, str(identity))
    if process_identity(pid) == str(identity):
        raise NativeOwnershipError(f"Owned native process is still alive; cleanup_required: {path}")


def terminate_owned(pid, identity):
    if not identity:
        raise NativeOwnershipError("Process identity missing; cleanup_required/manual intervention")
    if process_identity(pid) != identity:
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
