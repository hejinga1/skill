from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
import uuid
from contextlib import contextmanager
from pathlib import Path


def digest(path: str | Path) -> str:
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def atomic_json(path: Path, value) -> None:
    temporary = path.with_name(path.name + f".{os.getpid()}.tmp")
    try:
        with temporary.open("x", encoding="utf-8") as stream:
            stream.write(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def hidden_process(detached: bool = False) -> dict:
    if os.name != "nt":
        return {"start_new_session": True}
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    return {"startupinfo": info, "creationflags": flags}


def process_identity(pid: int) -> str | None:
    if not pid:
        return None
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return None
        try:
            exit_code = wintypes.DWORD()
            if not kernel.GetExitCodeProcess(handle, ctypes.byref(exit_code)) or exit_code.value != 259:
                return None
            values = [wintypes.FILETIME() for _ in range(4)]
            if not kernel.GetProcessTimes(handle, *(ctypes.byref(v) for v in values)):
                return None
            return str((values[0].dwHighDateTime << 32) | values[0].dwLowDateTime)
        finally:
            kernel.CloseHandle(handle)
    try:
        text = Path(f"/proc/{pid}/stat").read_text()
        return text[text.rfind(")") + 2:].split()[19]
    except (OSError, IndexError):
        return None


class NativeOwnershipError(RuntimeError):
    code = "PROCESS_CLEANUP_FAILED"


def _job_api():
    import ctypes
    from ctypes import wintypes

    class SecurityAttributes(ctypes.Structure):
        _fields_ = [("nLength", wintypes.DWORD), ("lpSecurityDescriptor", wintypes.LPVOID),
                    ("bInheritHandle", wintypes.BOOL)]

    class BasicLimitInformation(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong),
                    ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in
                    ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                     "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class ExtendedLimitInformation(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", BasicLimitInformation), ("IoInfo", IoCounters),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [ctypes.POINTER(SecurityAttributes), wintypes.LPCWSTR]
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int,
                                               ctypes.c_void_p, wintypes.DWORD]
    kernel.SetInformationJobObject.restype = wintypes.BOOL
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel.IsProcessInJob.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
    kernel.IsProcessInJob.restype = wintypes.BOOL
    kernel.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                                 wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    kernel.QueryInformationJobObject.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    return kernel, SecurityAttributes, ExtendedLimitInformation


@contextmanager
def kill_on_close_job():
    import ctypes
    if os.name != "nt":
        yield None
        return
    try:
        kernel, security, information = _job_api()
        attributes = security(ctypes_size(), None, False)
        handle = kernel.CreateJobObjectW(ctypes.byref(attributes), None)
        if not handle:
            raise OSError(ctypes.get_last_error(), "CreateJobObjectW failed")
        try:
            limits = information()
            limits.BasicLimitInformation.LimitFlags = 0x2000
            if not kernel.SetInformationJobObject(handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                raise OSError(ctypes.get_last_error(), "Could not enable JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE")
            yield kernel, handle
        finally:
            kernel.CloseHandle(handle)
    except (OSError, AttributeError, ImportError) as exc:
        raise NativeOwnershipError(f"Windows native tree ownership is unavailable; launch refused: {exc}") from exc


def ctypes_size():
    import ctypes
    from ctypes import wintypes
    return ctypes.sizeof(wintypes.DWORD) + ctypes.sizeof(ctypes.c_void_p) + ctypes.sizeof(wintypes.BOOL)


def _assign_native_job(job, process):
    import ctypes
    from ctypes import wintypes
    if job is None:
        return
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
        status = resume(wintypes.HANDLE(int(process._handle)))
        if status:
            raise OSError(status, "NtResumeProcess failed")
    except (OSError, AttributeError) as exc:
        raise NativeOwnershipError(f"Native process resume failed; launch refused: {exc}") from exc


def _identity_value(pid, reader):
    try:
        value = reader(pid)
        return str(value) if value else None
    except (OSError, ValueError, TypeError):
        return None


@contextmanager
def launch_native(manifest: Path, command, identity_reader=None, **options):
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
            running = {**record, "state": "running", "pid": process.pid, "identity": identity,
                       "job_object": os.name == "nt"}
            atomic_json(manifest, running)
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
                        f"Native launch failed and tree cleanup is unconfirmed; cleanup_required: {exc}; {cleanup}") from exc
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
        raise NativeOwnershipError(
            f"Native launch intent has no confirmed process identity; cleanup_required/manual intervention: {path}")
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


def terminate_owned(pid: int, identity: str | None) -> None:
    if not identity:
        raise NativeOwnershipError("Process identity missing; cleanup_required/manual intervention")
    if process_identity(pid) != identity:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
            stdin=subprocess.DEVNULL, capture_output=True, **hidden_process())
    else:
        import signal
        try:
            os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


@contextmanager
def file_lock(path: Path, timeout: float, cancelled=lambda: False):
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
                    raise InterruptedError("Job cancelled while waiting for native lock")
                try:
                    stream.seek(0)
                    if os.name == "nt":
                        import msvcrt
                        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
                except OSError:
                    if time.monotonic() - started >= timeout:
                        raise TimeoutError("Native executor lock timed out")
                    time.sleep(0.1)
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


def hex_literal(value) -> str:
    return f"[encoding convertfrom utf-8 [binary format H* {str(value).encode('utf-8').hex()}]]"


def short_path(value: str | Path) -> Path:
    """Use a Windows filesystem alias for CAE, without relocating user-visible data."""
    path = Path(value)
    if os.name != "nt":
        return path
    import ctypes
    existing = path if path.exists() else path.parent
    buffer = ctypes.create_unicode_buffer(32768)
    result = ctypes.windll.kernel32.GetShortPathNameW(str(existing), buffer, len(buffer))
    if not result or result >= len(buffer):
        return path
    shortened = Path(buffer.value)
    return shortened if path.exists() else shortened / path.name


def tcl_value(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, list):
        def word(item):
            text = str(item)
            return "".join("\\" + c if c in " \\{}[]$;\"\n\r\t" else c for c in text) or "{}"
        return " ".join(word(item) for item in value)
    return str(value)


def write_request(path: Path, values: dict) -> None:
    path.write_text("".join(f"{key}\t{tcl_value(value).encode('utf-8').hex()}\n"
        for key, value in values.items()), encoding="ascii")
