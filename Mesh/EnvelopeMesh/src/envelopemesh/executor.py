"""Isolated HyperMesh processes and durable native receipts."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from .core import MeshError, digest
from .util import atomic_json, hidden_process, process_identity, short_path, tcl_literal, terminate_owned

RESOURCES = Path(__file__).with_name("native")
BUNDLED_CORE = RESOURCES / "envelope_core.tcl"
DRIVER = RESOURCES / "driver.tcl"


class NativeError(RuntimeError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def code_digest():
    root = Path(__file__).parent
    value = hashlib.sha256()
    for path in sorted([*root.glob("*.py"), *RESOURCES.glob("*.tcl"), *RESOURCES.glob("*.json")]):
        value.update(path.relative_to(root).as_posix().encode())
        value.update(path.read_bytes())
    return value.hexdigest()


def assets_digest(root):
    value = hashlib.sha256()
    for path in sorted(Path(root).glob("*")):
        if path.is_file():
            value.update(path.name.encode())
            value.update(path.read_bytes())
    return value.hexdigest()


def native_environment(exe, scratch):
    env = os.environ.copy()
    desktop = next((p for p in exe.parents if p.name.lower() == "hwdesktop"), None)
    if desktop:
        env.update(ALTAIR_HOME=str(desktop), HW_ROOTDIR=str(desktop))
        bins = [desktop / "hm/bin/win64", desktop / "hw/bin/win64"]
        env["PATH"] = os.pathsep.join([*(str(p) for p in bins if p.is_dir()), env.get("PATH", "")])
        libraries = sorted((desktop / "hw/tcl").glob("tcl*/win64/lib/tcl*"))
        if libraries:
            env["TCL_LIBRARY"] = str(libraries[0])
    env.update(TMP=str(scratch), TEMP=str(scratch), TMPDIR=str(scratch))
    return env


def recover_native(directory):
    for manifest in Path(directory).glob("*/native-process.json"):
        record = json.loads(manifest.read_text(encoding="utf-8"))
        try:
            if not record.get("identity") and process_identity(record["pid"]) is not None:
                raise RuntimeError("Native process identity was not recorded; manual cleanup required")
            terminate_owned(record["pid"], record.get("identity"))
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
            raise NativeError("PROCESS_CLEANUP_FAILED", str(exc)) from exc


class Executor:
    def __init__(self, config, directory, cancelled=lambda: False):
        self.config = config
        self.directory = Path(directory)
        self.cancelled = cancelled

    def execute(self, operation, source, values, folder):
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        resources = self.directory / "resources"
        if not resources.exists():
            shutil.copytree(RESOURCES, resources)
        if assets_digest(resources) != assets_digest(RESOURCES):
            raise NativeError("CODE_VERSION_CHANGED", "Copied native assets differ from packaged assets")
        report = folder / "report.json"
        script = folder / "bootstrap.tcl"
        parameters = values.get("parameters", {})
        params = " ".join(f"{k} {'1' if v is True else '0' if v is False else v}" for k, v in parameters.items())
        components = "\n".join(values.get("component_names") or [])
        path_like = [str(short_path(source)), str(short_path(report)),
                     str(short_path(values.get("output_path") or folder / "unused.hm")),
                     str(short_path(values.get("baseline_path") or folder / "baseline.tcldict")),
                     str(short_path(self.directory / "progress.json"))]
        extra = [str(x) for x in (values.get("native_extra") or [])]
        if len(extra) == 2:
            extra.append("1" if values.get("allow_partial") else "0")
        arguments = [operation, path_like[0], components, params, *path_like[1:], *extra]
        tcl_arguments = " ".join(tcl_literal(x.replace("\\", "/") if i in (0, 1, 4, 5, 6, 7) else x)
                                 for i, x in enumerate(arguments))
        script.write_text("source -encoding utf-8 " + tcl_literal(str(short_path(resources / "driver.tcl")).replace("\\", "/")) + "\n" +
                          "::EnvelopeMeshBridge::dispatch " + tcl_arguments + "\n", encoding="ascii")
        report.unlink(missing_ok=True)
        exe = Path(self.config.hypermesh_path)
        with (folder / "native.log").open("wb") as log:
            proc = subprocess.Popen([str(exe), "-tcl", str(short_path(script))], cwd=short_path(folder),
                                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                    env=native_environment(exe, short_path(folder)), **hidden_process())
            identity = process_identity(proc.pid)
            try:
                atomic_json(folder / "native-process.json", {"pid": proc.pid, "identity": identity})
                if not identity:
                    proc.kill()
                    proc.wait(timeout=20)
                    raise NativeError("PROCESS_IDENTITY_UNAVAILABLE", "Native process identity could not be recorded")
                started = time.monotonic()
                while proc.poll() is None:
                    reason = "CANCELLED" if self.cancelled() else "NATIVE_TIMEOUT" if time.monotonic() - started > self.config.timeout_seconds else None
                    if reason:
                        terminate_owned(proc.pid, identity)
                        proc.wait(timeout=20)
                        raise NativeError(reason, "Native execution cancelled or timed out; output not published")
                    time.sleep(0.05)
            except BaseException as exc:
                try:
                    if proc.poll() is None:
                        terminate_owned(proc.pid, identity)
                        proc.wait(timeout=20)
                except (RuntimeError, OSError, subprocess.TimeoutExpired) as cleanup:
                    raise NativeError("PROCESS_CLEANUP_FAILED", str(cleanup)) from exc
                raise
        if self.cancelled():
            raise NativeError("CANCELLED", "Cancelled before acceptance")
        if not report.is_file():
            raise NativeError("NATIVE_RECEIPT_MISSING", "HyperMesh returned no structured receipt; see native.log")
        try:
            result = json.loads(report.read_text(encoding="utf-8-sig"))
        except (ValueError, OSError) as exc:
            raise NativeError("NATIVE_RECEIPT_INVALID", str(exc)) from exc
        if not isinstance(result, dict) or proc.returncode or result.get("success") is not True:
            raise NativeError("NATIVE_STAGE_FAILED", str(result.get("error", "Native process failed")) if isinstance(result, dict) else "Invalid native receipt")
        return result


def publish_model(source, destination):
    destination = Path(destination)
    if not destination.parent.is_dir():
        raise MeshError("Output parent directory no longer exists")
    temporary = destination.with_name(destination.name + f".{os.getpid()}.tmp")
    created = False
    try:
        with temporary.open("xb") as output:
            created = True
            with Path(source).open("rb") as model:
                shutil.copyfileobj(model, output)
            output.flush()
            os.fsync(output.fileno())
        if os.name == "nt":
            os.rename(temporary, destination)
        else:
            os.link(temporary, destination)
            temporary.unlink()
    finally:
        if created:
            temporary.unlink(missing_ok=True)
    return digest(destination)
