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
BUNDLED_CORE = RESOURCES / "screw_core.tcl"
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
    for manifest in Path(directory).rglob("*process.json"):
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
        if operation == "validate_structure_tet":
            return self.validate_structure_tet(source, values, folder)
        if operation == "structure_tet":
            return self.execute_structure_tet(source, values, folder)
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
        arguments = [operation, path_like[0], components, params, *path_like[1:], *extra]
        tcl_arguments = " ".join(tcl_literal(x.replace("\\", "/") if i in (0, 1, 4, 5, 6, 7) else x)
                                 for i, x in enumerate(arguments))
        script.write_text("source -encoding utf-8 " + tcl_literal(str(short_path(resources / "driver.tcl")).replace("\\", "/")) + "\n" +
                          "::ScrewMeshBridge::dispatch " + tcl_arguments + "\n", encoding="ascii")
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


    def validate_structure_tet(self, source, values, folder):
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        resources = self.directory / "resources"
        if not resources.exists():
            shutil.copytree(RESOURCES, resources)
        if assets_digest(resources) != assets_digest(RESOURCES):
            raise NativeError("CODE_VERSION_CHANGED", "Copied native assets differ from packaged assets")
        baseline = Path(values["baseline_path"])
        report = folder / "report.json"
        script = folder / "validate.tcl"
        args = [str(short_path(source)).replace("\\", "/"), str(short_path(baseline)).replace("\\", "/")]
        script.write_text("namespace eval ::ScrewBridge {variable scriptDir " +
                          tcl_literal(str(short_path(resources)).replace("\\", "/")) + "}\n" +
                          "source -encoding utf-8 [file join $::ScrewBridge::scriptDir validation.tcl]\n" +
                          "hm_answernext yes\n*readfile " + tcl_literal(args[0]) + "\n" +
                          "set result [::ScrewBridge::validateStructureTet " + tcl_literal(args[1]) + "]\n" +
                          "::ScrewBridge::writeJson " + tcl_literal(str(short_path(report)).replace("\\", "/")) + " $result\n",
                          encoding="ascii")
        report.unlink(missing_ok=True)
        exe = Path(self.config.hypermesh_path)
        with (folder / "native.log").open("wb") as log:
            proc = subprocess.Popen([str(exe), "-tcl", str(short_path(script))], cwd=short_path(folder),
                                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                    env=native_environment(exe, short_path(folder)), **hidden_process())
            identity = process_identity(proc.pid)
            atomic_json(folder / "native-process.json", {"pid": proc.pid, "identity": identity})
            try:
                if not identity:
                    proc.kill()
                    proc.wait(timeout=20)
                    raise NativeError("PROCESS_IDENTITY_UNAVAILABLE", "Native process identity could not be recorded")
                started = time.monotonic()
                while proc.poll() is None:
                    if self.cancelled() or time.monotonic() - started > self.config.timeout_seconds:
                        raise NativeError("CANCELLED" if self.cancelled() else "NATIVE_TIMEOUT", "Validation cancelled or timed out")
                    time.sleep(0.05)
            except BaseException as exc:
                try:
                    if proc.poll() is None:
                        terminate_owned(proc.pid, identity)
                        proc.wait(timeout=20)
                except (RuntimeError, OSError, subprocess.TimeoutExpired) as cleanup:
                    raise NativeError("PROCESS_CLEANUP_FAILED", str(cleanup)) from exc
                raise
        if proc.returncode or not report.is_file():
            raise NativeError("STRUCTURE_TET_VALIDATION_FAILED", "Independent structure Tet validation failed; output not published")
        return json.loads(report.read_text(encoding="utf-8-sig"))


    def execute_structure_tet(self, source, values, folder):
        source = Path(source)
        output = Path(values["output_path"])
        folder = Path(folder)
        if not output.parent.is_dir():
            raise NativeError("OUTPUT_PARENT_MISSING", "Structure Tet output parent does not exist")
        exchange = folder / "exchange"
        exchange.mkdir(parents=True, exist_ok=False)
        inp = exchange / "temp.inp"
        clean = exchange / "temp.clean.inp"
        clean_final = exchange / "temp.final.inp"
        returncode = 0

        def run_hm(script, name):
            nonlocal returncode
            resources = self.directory / "resources"
            if not resources.exists():
                shutil.copytree(RESOURCES, resources)
            if assets_digest(resources) != assets_digest(RESOURCES):
                raise NativeError("CODE_VERSION_CHANGED", "Copied native assets differ from packaged assets")
            exe = Path(self.config.hypermesh_path)
            with (exchange / name).open("wb") as log:
                proc = subprocess.Popen([str(exe), "-tcl", str(short_path(script))], cwd=short_path(exchange),
                                        stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                        env=native_environment(exe, short_path(exchange)), **hidden_process())
                identity = process_identity(proc.pid)
                atomic_json(exchange / (name + ".process.json"), {"pid": proc.pid, "identity": identity})
                try:
                    if not identity:
                        proc.kill()
                        proc.wait(timeout=20)
                        raise NativeError("PROCESS_IDENTITY_UNAVAILABLE", "Native process identity could not be recorded")
                    started = time.monotonic()
                    while proc.poll() is None:
                        if self.cancelled():
                            raise NativeError("CANCELLED", "Structure Tet execution cancelled")
                        if time.monotonic() - started > self.config.timeout_seconds:
                            raise NativeError("NATIVE_TIMEOUT", "Structure Tet execution timed out")
                        time.sleep(0.05)
                except BaseException as exc:
                    try:
                        if proc.poll() is None:
                            terminate_owned(proc.pid, identity)
                            proc.wait(timeout=20)
                    except (RuntimeError, OSError, subprocess.TimeoutExpired) as cleanup:
                        raise NativeError("PROCESS_CLEANUP_FAILED", str(cleanup)) from exc
                    raise
            returncode = proc.returncode
            if returncode:
                raise NativeError("STRUCTURE_TET_NATIVE_FAILED", f"{name} exited with {returncode}; output not published")

        def run_simlab(script, name, arguments):
            exe = Path(self.config.simlab_path)
            command = [str(exe), "-auto", str(short_path(script)), *arguments, "-nographics"]
            atomic_json(exchange / (name + ".command.json"), {"command": command})
            with (exchange / name).open("wb") as log:
                proc = subprocess.Popen(command, cwd=short_path(exchange), stdin=subprocess.DEVNULL,
                                        stdout=log, stderr=subprocess.STDOUT,
                                        env=native_environment(exe, short_path(exchange)), **hidden_process())
                identity = process_identity(proc.pid)
                atomic_json(exchange / (name + ".process.json"), {"pid": proc.pid, "identity": identity})
                try:
                    if not identity:
                        proc.kill()
                        proc.wait(timeout=20)
                        raise NativeError("PROCESS_IDENTITY_UNAVAILABLE", "SimLab process identity could not be recorded")
                    started = time.monotonic()
                    while proc.poll() is None:
                        if self.cancelled():
                            raise NativeError("CANCELLED", "SimLab structure Tet execution cancelled")
                        if time.monotonic() - started > self.config.timeout_seconds:
                            raise NativeError("NATIVE_TIMEOUT", "SimLab structure Tet execution timed out")
                        time.sleep(0.05)
                except BaseException as exc:
                    try:
                        if proc.poll() is None:
                            terminate_owned(proc.pid, identity)
                            proc.wait(timeout=20)
                    except (RuntimeError, OSError, subprocess.TimeoutExpired) as cleanup:
                        raise NativeError("PROCESS_CLEANUP_FAILED", str(cleanup)) from exc
                    raise
            if proc.returncode:
                raise NativeError("SIMLAB_FAILED", f"SimLab exited with {proc.returncode}; output not published")

        try:
            export_script = exchange / "export.tcl"
            export_script.write_text(
                "hm_answernext yes\n*readfile " + tcl_literal(str(short_path(source)).replace("\\", "/")) + "\n" +
                "namespace eval ::ScrewBridge {variable scriptDir " + tcl_literal(str(short_path(self.directory / "resources")).replace("\\", "/")) + "}\n" +
                "source -encoding utf-8 [file join $::ScrewBridge::scriptDir validation.tcl]\n" +
                "::ScrewBridge::exportStructureTet " + tcl_literal(str(short_path(inp)).replace("\\", "/")) + " " +
                tcl_literal("\n".join(values.get("component_names") or [])) + " " +
                tcl_literal(" ".join(f"{k} {'1' if v is True else '0' if v is False else v}" for k, v in values.get("parameters", {}).items())) + "\n",
                encoding="ascii")
            run_hm(export_script, "export.log")
            if not inp.is_file() or not inp.stat().st_size:
                raise NativeError("STRUCTURE_TET_EXPORT_MISSING", "HyperMesh did not export a nonempty Abaqus input")
            run_simlab(Path(self.config.meshopt_script), "meshopt.log",
                       [str(short_path(inp)), str(short_path(clean)), str(values["parameters"]["collapse"]),
                        str(values["parameters"]["mesh_min_size"])])
            if not clean.is_file() or not clean.stat().st_size:
                raise NativeError("STRUCTURE_TET_OPTIMIZED_INPUT_MISSING", "Mesh optimizer produced no nonempty input")
            run_simlab(Path(self.config.inpclean_script), "inpclean.log", [str(short_path(clean)), str(short_path(clean_final))])
            if not clean_final.is_file() or not clean_final.stat().st_size:
                raise NativeError("STRUCTURE_TET_CLEAN_INPUT_MISSING", "Input cleanup produced no nonempty input")
            import_script = exchange / "import.tcl"
            import_script.write_text(
                "hm_answernext yes\n*readfile " + tcl_literal(str(short_path(source)).replace("\\", "/")) + "\n" +
                "namespace eval ::ScrewBridge {variable scriptDir " + tcl_literal(str(short_path(self.directory / "resources")).replace("\\", "/")) + "}\n" +
                "source -encoding utf-8 [file join $::ScrewBridge::scriptDir validation.tcl]\n" +
                "::ScrewBridge::importStructureTet " + tcl_literal(str(short_path(clean_final)).replace("\\", "/")) + " " +
                tcl_literal(str(short_path(output)).replace("\\", "/")) + " " +
                tcl_literal("\n".join(values.get("component_names") or [])) + " " +
                tcl_literal(" ".join(f"{k} {'1' if v is True else '0' if v is False else v}" for k, v in values.get("parameters", {}).items())) + " " +
                tcl_literal(str(short_path(values["baseline_path"])).replace("\\", "/")) + "\n",
                encoding="ascii")
            run_hm(import_script, "import.log")
            if not output.is_file() or not output.stat().st_size:
                raise NativeError("STRUCTURE_TET_OUTPUT_MISSING", "Optimized model was not imported and saved")
            if self.cancelled():
                raise NativeError("CANCELLED", "Cancelled before structure Tet acceptance")
            return {"success": True, "saved": True, "meshing_status": "passed", "stage": "structure_tet",
                    "simlab": {"meshopt_script": self.config.meshopt_script, "inpclean_script": self.config.inpclean_script},
                    "cleanup_required": False}
        finally:
            recover_native(folder)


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
