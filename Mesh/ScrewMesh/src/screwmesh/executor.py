"""Isolated HyperMesh processes and durable native receipts."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from .core import MeshError, digest, validate_external_script_hashes
from .util import hidden_process, launch_native, process_identity, recover_process_record, short_path, tcl_literal, terminate_owned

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
        try:
            recover_process_record(manifest)
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
            raise NativeError("PROCESS_CLEANUP_FAILED", str(exc)) from exc


class Executor:
    def __init__(self, config, directory, cancelled=lambda: False):
        self.config = config
        self.directory = Path(directory)
        self.cancelled = cancelled

    def expected_external_script_hashes(self):
        request_path = self.directory / "request.json"
        if not request_path.is_file():
            raise NativeError("STRUCTURE_SCRIPT_CHANGED", "Structure Tet request is missing its external runtime fingerprint")
        try:
            request = json.loads(request_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise NativeError("STRUCTURE_SCRIPT_CHANGED", "Could not read the external runtime fingerprint") from exc
        plan = request.get("plan") if isinstance(request, dict) else None
        if not isinstance(plan, dict):
            raise NativeError("STRUCTURE_SCRIPT_CHANGED", "Structure Tet request is missing its plan")
        expected = plan.get("external_runtime_sha256")
        if not isinstance(expected, dict):
            raise NativeError("STRUCTURE_SCRIPT_CHANGED", "Structure Tet plan is missing its external script fingerprint")
        return expected

    def validate_external_scripts(self, expected, runtime=None):
        try:
            validate_external_script_hashes(self.config.dump() if runtime is None else runtime, expected)
        except MeshError as exc:
            raise NativeError("STRUCTURE_SCRIPT_CHANGED", str(exc)) from exc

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
                          "::ScrewBridge::dispatch " + tcl_arguments + "\n", encoding="ascii")
        report.unlink(missing_ok=True)
        exe = Path(self.config.hypermesh_path)
        if operation == "run_structure_tet":
            expected = self.expected_external_script_hashes()
            self.validate_external_scripts(expected)
            cleaner_name = "inpclean.bat" if Path(self.config.inpclean_script).suffix.lower() == ".bat" else "inpclean.py"
            self.validate_external_scripts(expected, {
                "meshopt_script": str(folder / "exchange" / "meshopt_sold.py"),
                "inpclean_script": str(folder / "exchange" / cleaner_name),
            })
        with (folder / "native.log").open("wb") as log:
            with launch_native(folder / "native-process.json",
                    [str(exe), "-tcl", str(short_path(script))], identity_reader=process_identity,
                    cwd=short_path(folder), stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                    env=native_environment(exe, short_path(folder)), **hidden_process()) as (proc, identity):
                started = time.monotonic()
                while proc.poll() is None:
                    reason = "CANCELLED" if self.cancelled() else "NATIVE_TIMEOUT" if time.monotonic() - started > self.config.timeout_seconds else None
                    if reason:
                        terminate_owned(proc.pid, identity)
                        proc.wait(timeout=20)
                        raise NativeError(reason, "Native execution cancelled or timed out; output not published")
                    time.sleep(0.05)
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
            with launch_native(folder / "native-process.json",
                    [str(exe), "-tcl", str(short_path(script))], identity_reader=process_identity,
                    cwd=short_path(folder), stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                    env=native_environment(exe, short_path(folder)), **hidden_process()) as (proc, identity):
                started = time.monotonic()
                while proc.poll() is None:
                    if self.cancelled() or time.monotonic() - started > self.config.timeout_seconds:
                        raise NativeError("CANCELLED" if self.cancelled() else "NATIVE_TIMEOUT", "Validation cancelled or timed out")
                    time.sleep(0.05)
        if proc.returncode or not report.is_file():
            raise NativeError("STRUCTURE_TET_VALIDATION_FAILED", "Independent structure Tet validation failed; output not published")
        return json.loads(report.read_text(encoding="utf-8-sig"))


    def execute_structure_tet(self, source, values, folder):
        """Prepare external resources, then invoke the original Tcl ScrewMesh procedure."""
        self.config.simlab_preflight()
        expected = self.expected_external_script_hashes()
        self.validate_external_scripts(expected)
        folder = Path(folder)
        output = Path(values["output_path"])
        if not output.parent.is_dir():
            raise NativeError("OUTPUT_PARENT_MISSING", "Structure Tet output parent does not exist")
        exchange = folder / "exchange"
        exchange.mkdir(parents=True, exist_ok=False)
        optimizer = Path(self.config.meshopt_script)
        if optimizer.suffix.lower() != ".py":
            raise NativeError("STRUCTURE_SCRIPT_TYPE", "Original ScrewMesh requires meshopt_sold.py")
        copied = exchange / "meshopt_sold.py"
        shutil.copy2(optimizer, copied)
        copied_hash = digest(copied)
        if copied_hash != digest(optimizer):
            raise NativeError("STRUCTURE_SCRIPT_CHANGED", "Mesh optimizer changed while preparing the original workflow")
        if copied_hash != expected["meshopt_script"]:
            raise NativeError("STRUCTURE_SCRIPT_CHANGED", "Mesh optimizer changed since plan; create a new plan")
        cleaner = Path(self.config.inpclean_script)
        batch = exchange / "inpclean.bat"
        if cleaner.suffix.lower() == ".bat":
            shutil.copy2(cleaner, batch)
            copied_hash = digest(batch)
            if copied_hash != digest(cleaner):
                raise NativeError("STRUCTURE_SCRIPT_CHANGED", "Input cleanup batch changed while preparing the original workflow")
            if copied_hash != expected["inpclean_script"]:
                raise NativeError("STRUCTURE_SCRIPT_CHANGED", "Input cleanup script changed since plan; create a new plan")
        elif cleaner.suffix.lower() == ".py":
            copied_cleaner = exchange / "inpclean.py"
            shutil.copy2(cleaner, copied_cleaner)
            copied_hash = digest(copied_cleaner)
            if copied_hash != digest(cleaner):
                raise NativeError("STRUCTURE_SCRIPT_CHANGED", "Input cleanup script changed while preparing the original workflow")
            if copied_hash != expected["inpclean_script"]:
                raise NativeError("STRUCTURE_SCRIPT_CHANGED", "Input cleanup script changed since plan; create a new plan")
            launcher = str(short_path(self.config.simlab_path))
            clean_script = str(short_path(copied_cleaner))
            inp = str(short_path(exchange / "temp.inp"))
            batch.write_text(f'@echo off\n"{launcher}" -auto "{clean_script}" "{inp}" "{inp}" -nographics\n', encoding="ascii")
        else:
            raise NativeError("STRUCTURE_SCRIPT_TYPE", "Input cleanup resource must be the original .bat or a compatible .py script")
        self.validate_external_scripts(expected)
        prepared = {**values, "native_extra": ["\n".join(values.get("component_names") or []),
                    str(short_path(exchange)), str(short_path(self.config.simlab_path))]}
        return self.execute("run_structure_tet", source, prepared, folder)


def publish_model(source, destination, **options):
    from .publication import publish_mesh
    return publish_mesh(source, destination, **options)
