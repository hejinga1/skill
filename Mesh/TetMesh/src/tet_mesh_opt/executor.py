from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from .config import Config
from .util import atomic_json, digest, hex_literal, hidden_process, process_identity, short_path, terminate_owned, write_request

RESOURCES = Path(__file__).resolve().parent / "native"


def code_digest():
    import hashlib
    root = Path(__file__).resolve().parent
    value = hashlib.sha256()
    for path in sorted([*root.glob("*.py"), *RESOURCES.glob("*.tcl"), *RESOURCES.glob("*.json"), *RESOURCES.glob("*.vbs")]):
        value.update(path.relative_to(root).as_posix().encode())
        value.update(path.read_bytes())
    return value.hexdigest()


def native_assets_digest(root: Path | None = None) -> str:
    """Digest of the copyable native assets only, by file name and bytes."""
    import hashlib
    value = hashlib.sha256()
    for path in sorted((root or RESOURCES).glob("*")):
        if path.is_file() and path.suffix.lower() in {".tcl", ".json", ".vbs"}:
            value.update(path.name.encode())
            value.update(path.read_bytes())
    return value.hexdigest()


def native_environment(exe: Path, directory: Path, simlab: str) -> dict:
    env = os.environ.copy()
    desktop = next((p for p in exe.parents if p.name.lower() == "hwdesktop"), exe.parent)
    env.update(ALTAIR_HOME=str(desktop), HW_ROOTDIR=str(desktop),
        TMP=str(directory), TEMP=str(directory), TMPDIR=str(directory), TET_MESH_OPT_SIMLAB_PATH=simlab or "")
    bins = [desktop / "hm/bin/win64", desktop / "hw/bin/win64"]
    env["PATH"] = os.pathsep.join(str(p) for p in bins if p.is_dir()) + os.pathsep + env.get("PATH", "")
    for path in sorted((desktop / "hw/tcl").glob("tcl*/win64/lib/tcl*")):
        if path.is_dir():
            env["TCL_LIBRARY"] = str(path)
            break
    return env


class NativeError(RuntimeError):
    def __init__(self, code, message, details=None):
        super().__init__(message)
        self.code = code
        self.details = details or {}


def stop_monitors(directory: Path, timeout=110):
    pending = []
    for launch in directory.rglob("runner_processes.log"):
        status = launch.parent / "runner_status.txt"
        if status.is_file() and status.read_text(encoding="utf-8-sig", errors="replace").strip().startswith("STOPPED"):
            continue
        (launch.parent / "runner_stop.txt").write_text("stop\n", encoding="utf-8")
        text = launch.read_text(encoding="utf-8-sig", errors="replace")
        root = re.search(r"^root=(\d+)", text, re.MULTILINE)
        owned = re.findall(r"owned=(\d+).*?birth=(\d+)", text)
        # A forcibly closed client can kill the monitor before it writes STOPPED.
        # Confirm recorded process births, not process names, before recovering it.
        alive = [(int(pid), str(int(birth) - 504911232000000000)) for pid, birth in owned
            if process_identity(int(pid)) == str(int(birth) - 504911232000000000)]
        if root and process_identity(int(root.group(1))) is None:
            # The monitor died before it could consume the stop file, so a STOPPED
            # line will never appear; terminate its recorded tree directly.
            for pid, identity in alive:
                terminate_owned(pid, identity)
            if any(process_identity(pid) == identity for pid, identity in alive):
                pending.append(status)
                continue
            status.write_text("STOPPED\nRecovered: monitor exited; recorded owned processes terminated\n", encoding="utf-8")
            continue
        pending.append(status)
    deadline = time.monotonic() + timeout
    while pending and time.monotonic() < deadline:
        pending = [p for p in pending if not p.is_file() or not p.read_text(encoding="utf-8-sig", errors="replace").strip().startswith("STOPPED")]
        if pending:
            time.sleep(0.2)
    if pending:
        raise NativeError("PROCESS_CLEANUP_FAILED", "SimLab owned process cleanup is not confirmed", {"pending_monitors": [str(p) for p in pending]})


def recover_native(directory: Path):
    flag = directory / "cancel.flag"
    flag.write_text("cancel\n", encoding="utf-8")
    # Terminate recorded owned processes by PID + birth before waiting on monitors,
    # so a dead monitor can no longer strand a live child past the timeout.
    manifests = sorted(directory.glob("*/native-process.json"))
    for manifest in manifests:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        terminate_owned(data["pid"], data.get("identity"))
    stop_monitors(directory)
    for manifest in manifests:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        if process_identity(data["pid"]) == data.get("identity"):
            raise NativeError("PROCESS_CLEANUP_FAILED", "Owned HyperMesh process is still alive")


class Executor:
    def __init__(self, config: Config, job_directory: Path, cancelled):
        self.config = config
        self.job_directory = job_directory
        self.cancelled = cancelled

    def execute(self, operation: str, model_path: Path, values: dict, directory: Path):
        directory.mkdir(parents=True, exist_ok=True)
        resources = self.job_directory / "r"
        if not resources.exists():
            shutil.copytree(RESOURCES, resources)
        elif native_assets_digest(resources) != native_assets_digest():
            # A job directory reused across a code upgrade must not execute
            # assets that differ from the ones packaged with this code.
            raise NativeError("CODE_VERSION_CHANGED", "Copied native assets no longer match the packaged code")
        request = directory / "request.hex"
        report = directory / "report.json"
        bootstrap = directory / "run.tcl"
        arguments = {**values, "operation": operation, "model_path": str(model_path),
            "cancel_file": str(self.job_directory / "cancel.flag"),
            "progress_path": str(self.job_directory / "progress.json")}
        for key in ("model_path", "working_path", "baseline_path", "expectations_output", "expectations_path",
            "resume_directory", "simlab_path", "progress_path", "cancel_file"):
            if arguments.get(key):
                arguments[key] = str(short_path(arguments[key]))
        write_request(request, arguments)
        bootstrap.write_text("namespace eval ::TetMeshOpt {}\n" +
            f"set ::TetMeshOpt::InputPath {hex_literal(short_path(request))}\n" +
            f"set ::TetMeshOpt::ReportPath {hex_literal(short_path(report))}\n" +
            f"source -encoding utf-8 {hex_literal(short_path(resources / 'driver.tcl'))}\n", encoding="ascii")
        exe = Path(values["hypermesh_path"])
        started = time.monotonic()
        with (directory / "native.log").open("wb") as log:
            process = subprocess.Popen([str(exe), "-tcl", str(short_path(bootstrap))], cwd=short_path(directory),
                env=native_environment(exe, short_path(directory), values.get("simlab_path", "")),
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, **hidden_process())
            identity = process_identity(process.pid)
            atomic_json(directory / "native-process.json", {"pid": process.pid, "identity": identity})
            interrupted = None
            try:
                while process.poll() is None:
                    reason = "CANCELLED" if self.cancelled() else (
                        "NATIVE_TIMEOUT" if time.monotonic() - started > self.config.timeout_seconds else None)
                    if reason and interrupted is None:
                        interrupted = (reason, time.monotonic())
                        (self.job_directory / "cancel.flag").write_text(reason, encoding="utf-8")
                    if interrupted and time.monotonic() - interrupted[1] > self.config.cancel_grace_seconds:
                        stop_monitors(self.job_directory, self.config.cancel_grace_seconds)
                        terminate_owned(process.pid, identity)
                        process.wait(timeout=20)
                    time.sleep(0.1)
            except BaseException:
                try:
                    stop_monitors(self.job_directory, self.config.cancel_grace_seconds)
                finally:
                    terminate_owned(process.pid, identity)
                    process.wait(timeout=20)
                raise
        if interrupted:
            stop_monitors(self.job_directory, self.config.cancel_grace_seconds)
            raise NativeError(interrupted[0], "Native job cancelled" if interrupted[0] == "CANCELLED" else "Native job timed out", {"native_directory": str(directory)})
        if self.cancelled():
            stop_monitors(self.job_directory, self.config.cancel_grace_seconds)
            raise NativeError("CANCELLED", "Job cancelled before acceptance")
        if process.returncode or not report.is_file():
            stop_monitors(self.job_directory, self.config.cancel_grace_seconds)
        if not report.is_file():
            raise NativeError("NATIVE_RECEIPT_MISSING", "HyperMesh did not write a structured receipt", {
                "returncode": process.returncode, "log": (directory / "native.log").read_text(encoding="utf-8", errors="replace")[-6000:]})
        try:
            result = json.loads(report.read_text(encoding="utf-8-sig"))
        except (ValueError, OSError) as exc:
            raise NativeError("NATIVE_RECEIPT_INVALID", str(exc)) from exc
        if process.returncode:
            raise NativeError("NATIVE_EXIT_FAILED", f"HyperMesh exit code {process.returncode}", result)
        result["elapsed_seconds"] = round(time.monotonic() - started, 3)
        result["log_path"] = str(directory / "native.log")
        return result


def publish_model(source: Path, destination: Path):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_dir():
        raise IsADirectoryError(f"Output path is a directory: {destination}")
    temporary = destination.with_name(destination.name + f".{os.getpid()}.tmp")
    try:
        with temporary.open("wb") as target, source.open("rb") as stream:
            shutil.copyfileobj(stream, target)
            target.flush()
            os.fsync(target.fileno())
        # Atomic same-directory replace; overwrites a previous failed output.
        os.replace(temporary, destination)
    finally:
        if temporary.exists():
            temporary.unlink()
    return digest(destination)
