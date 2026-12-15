from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from .codec import hex_literal, write_request
from .config import Config
from .paths import atomic_copy, fingerprint


BOOTSTRAP_MARKER = "GEOM_CLEAN_BOOTSTRAP_START"


def file_contains_marker(path: Path, marker: str) -> bool:
    """Scan a log in bounded chunks, including markers split across chunks."""
    needle = marker.encode("utf-8")
    overlap = max(0, len(needle) - 1)
    tail = b""
    with path.open("rb") as stream:
        while chunk := stream.read(64 * 1024):
            data = tail + chunk
            if needle in data:
                return True
            tail = data[-overlap:] if overlap else b""
    return False


def transient_startup_failure(returncode: int | None, bootstrap_seen: bool, report_exists: bool) -> bool:
    """True only when hmbatch exited before executing the TCL bootstrap.

    A real native/TCL failure logs the marker (the script ran) or writes a
    report; only a banner-only nonzero exit is retried.
    """
    return not report_exists and returncode != 0 and not bootstrap_seen


def hidden_process() -> dict:
    if os.name != "nt":
        return {"start_new_session": True}
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    return {"startupinfo": info, "creationflags": subprocess.CREATE_NO_WINDOW}


def terminate(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, **hidden_process())
    else:
        import signal
        os.killpg(process.pid, signal.SIGKILL)
    process.wait(timeout=10)


def hmbatch_environment(exe: Path, scratch: Path) -> dict:
    env = os.environ.copy()
    desktop = next((p for p in exe.parents if p.name.lower() == "hwdesktop"), exe.parent)
    env["ALTAIR_HOME"] = str(desktop)
    env["HW_ROOTDIR"] = str(desktop)
    bins = [desktop / "hm/bin/win64", desktop / "hw/bin/win64"]
    env["PATH"] = os.pathsep.join(str(p) for p in bins if p.is_dir()) + os.pathsep + env.get("PATH", "")
    for library in sorted((desktop / "hw/tcl").glob("tcl*/win64/lib/tcl*")):
        if library.is_dir():
            env["TCL_LIBRARY"] = str(library)
            break
    for key in ("TMP", "TEMP", "TMPDIR"):
        env[key] = str(scratch)
    return env


class HyperMeshError(RuntimeError):
    def __init__(self, operation: str, message: str, detail: dict | None = None):
        super().__init__(f"{operation}: {message}")
        self.operation = operation
        self.detail = detail or {}


class HyperMeshExecutor:
    def __init__(self, config: Config):
        self.config = config
        self._lock = threading.Lock()

    @property
    def resources_directory(self) -> Path:
        return Path(__file__).parent / "tcl"

    @staticmethod
    def check_cancelled(operation: str) -> None:
        cancel_file = os.environ.get("GEOM_CLEAN_CANCEL_FILE")
        if cancel_file and Path(cancel_file).exists():
            raise HyperMeshError(operation, "Operation cancelled", {"cancelled": True})

    @contextmanager
    def batch_directory(self, root: Path, operation: str):
        temporary = tempfile.TemporaryDirectory(prefix="batch_", dir=root)
        failure = None
        try:
            yield temporary.name
        except BaseException as error:
            failure = error
            raise
        finally:
            # Windows may keep a just-terminated native DLL mapped briefly.
            # Retry only this executor-created staging directory, never a model
            # source directory, and preserve the original error if cleanup fails.
            deadline = time.monotonic() + 5
            while True:
                try:
                    temporary.cleanup()
                    break
                except OSError as error:
                    if time.monotonic() >= deadline:
                        details = dict(getattr(failure, "detail", {}))
                        details.update(cleanup_failed=True, original_error=str(failure) if failure else None)
                        raise HyperMeshError(operation, f"Cannot clean native staging {temporary.name}: {error}", details) from failure
                    time.sleep(0.2)

    @contextmanager
    def native_lock(self, root: Path):
        lock = root / "native.lock"
        deadline = time.monotonic() + self.config.lock_timeout_seconds
        while not self._lock.acquire(timeout=0.1):
            self.check_cancelled("queue")
            if time.monotonic() >= deadline:
                raise HyperMeshError("queue", "Native lock timeout")
        try:
            # OS locks are released on process death; an abandoned directory lock
            # would otherwise block every MCP after a crash.
            stream = lock.open("a+b")
            acquired = False
            if stream.seek(0, os.SEEK_END) == 0:
                stream.write(b"0")
                stream.flush()
            while True:
                self.check_cancelled("queue")
                try:
                    stream.seek(0)
                    if os.name == "nt":
                        import msvcrt
                        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise HyperMeshError("queue", "Native lock timeout; another operation may still be running")
                    time.sleep(0.1)
            yield
        finally:
            if "stream" in locals():
                try:
                    if acquired:
                        stream.seek(0)
                        if os.name == "nt":
                            import msvcrt
                            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                        else:
                            import fcntl
                            fcntl.flock(stream, fcntl.LOCK_UN)
                finally:
                    stream.close()
            self._lock.release()

    def execute(self, operation: str, model_path: str | Path | None = None,
                arguments: dict | None = None, output_path: str | Path | None = None,
                expected_sha256: str | None = None) -> dict:
        exe = self.config.executable()
        self.check_cancelled(operation)
        source = Path(model_path).expanduser().resolve(strict=True) if model_path else None
        if source and (not source.is_file() or not source.stat().st_size):
            raise ValueError("Model file is empty or unavailable")
        source_sha256 = fingerprint(source) if source else None
        if expected_sha256 and source_sha256 != expected_sha256:
            raise HyperMeshError(operation, "Model version does not match this operation's IDs")
        destination = Path(output_path).expanduser().absolute() if output_path else None
        if destination and destination.is_symlink():
            raise ValueError("output_path must not be a symbolic link")
        if destination and destination.suffix.lower() != ".hm":
            raise ValueError("output_path must end in .hm")
        root = self.config.scratch_root()
        with self.native_lock(root), self.batch_directory(root, operation) as name:
            folder = Path(name)
            staged = None
            if source:
                staged = folder / ("input" + source.suffix.lower())
                shutil.copy2(source, staged)
                if fingerprint(staged) != source_sha256:
                    raise HyperMeshError(operation, "Input changed during staging")
            resources = folder / "tcl"
            shutil.copytree(self.resources_directory, resources)
            request = folder / "request.hex"
            report = folder / "report.json"
            output = folder / "output.hm"
            write_request(request, {**(arguments or {}), "operation": operation,
                                   "model_path": str(staged) if staged else "",
                                   "output_path": str(output) if destination else ""})
            bootstrap = folder / "run.tcl"
            bootstrap.write_text(f"puts \"{BOOTSTRAP_MARKER}\"\n" +
                "namespace eval ::GeomClean {}\n" +
                f"set ::GeomClean::InputPath {hex_literal(request)}\n" +
                f"set ::GeomClean::ReportPath {hex_literal(report)}\n" +
                f"source -encoding utf-8 {hex_literal(resources / 'driver.tcl')}\n", encoding="ascii")
            attempt = 0
            while True:
                report.unlink(missing_ok=True)
                output.unlink(missing_ok=True)
                started = time.monotonic()
                with (folder / "native.log").open("wb") as log:
                    process = subprocess.Popen([str(exe), "-tcl", str(bootstrap)], cwd=folder,
                        env=hmbatch_environment(exe, folder), stdin=subprocess.DEVNULL,
                        stdout=log, stderr=subprocess.STDOUT, **hidden_process())
                    try:
                        deadline = started + self.config.timeout_seconds
                        while process.poll() is None:
                            self.check_cancelled(operation)
                            if time.monotonic() >= deadline:
                                raise HyperMeshError(operation, "HyperMesh timed out", {"timeout": True})
                            time.sleep(0.1)
                    except BaseException:
                        terminate(process)
                        raise
                self.check_cancelled(operation)
                log_path = folder / "native.log"
                text = log_path.read_text(encoding="utf-8", errors="replace")[-6000:]
                if not report.is_file():
                    bootstrap_seen = file_contains_marker(log_path, BOOTSTRAP_MARKER)
                    if transient_startup_failure(process.returncode, bootstrap_seen, False) and attempt < self.config.native_retries:
                        attempt += 1
                        time.sleep(min(attempt, 3))
                        continue
                    raise HyperMeshError(operation, "No structured native result",
                        {"log": text, "returncode": process.returncode, "retries": attempt})
                break
            result = json.loads(report.read_text(encoding="utf-8-sig"))
            if process.returncode or not result.get("success"):
                raise HyperMeshError(operation, result.get("error") or "Native process failed", {**result, "log": text})
            result["duration_seconds"] = round(time.monotonic() - started, 3)
            result["native_retries"] = attempt
            if source and fingerprint(source) != source_sha256:
                raise HyperMeshError(operation, "Input changed during native execution")
            if destination:
                if not result.get("saved") or not output.is_file() or not output.stat().st_size:
                    raise HyperMeshError(operation, "Operation did not save an output model", {"log": text})
                atomic_copy(output, destination)
                result["model_path"] = str(destination)
                result["model_sha256"] = fingerprint(destination)
            elif source:
                result["model_path"] = str(source)
                result["model_sha256"] = source_sha256
            return result
