"""Owned local processes, durable diagnostics, and tagged native checkpoints."""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import psutil
import shutil
import subprocess
import time

from .util import atomic_json, hidden_process, process_identity, short_path, terminate_owned

NATIVE = Path(__file__).with_name("native")
REPORTS = Path(__file__).with_name("reports")


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for data in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(data)
    return h.hexdigest()


def code_digest():
    root = Path(__file__).parent
    h = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix in {".py", ".ps1", ".mjs", ".pptx"}:
            h.update(path.relative_to(root).as_posix().encode()); h.update(path.read_bytes())
    return h.hexdigest()


def native_environment():
    """Keep the toolkit Python 3 environment out of Abaqus Python 2."""
    environment = os.environ.copy()
    environment.pop('PYTHONPATH', None)
    environment.pop('PYTHONHOME', None)
    environment['PYTHONNOUSERSITE'] = '1'
    environment['PYTHONDONTWRITEBYTECODE'] = '1'
    return environment


class ExecutionError(RuntimeError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class ProcessRunner:
    def __init__(self, directory, cancelled=lambda: False):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.cancelled = cancelled
        self.sequence = 0

    def run(self, command, timeout, cwd=None, environment=None):
        if self.cancelled():
            raise ExecutionError('CANCELLED', 'Cancelled before process launch')
        self.sequence += 1
        folder = self.directory / ("process_%03d" % self.sequence)
        folder.mkdir()
        with (folder / "stdout.log").open("wb") as log:
            proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                    cwd=cwd or self.directory, env=environment, **hidden_process())
            identity = process_identity(proc.pid)
            if not identity:
                proc.kill(); proc.wait(timeout=20)
                raise ExecutionError("PROCESS_IDENTITY_UNAVAILABLE", "Process identity was not recorded; no output acceptance")
            started = time.monotonic()
            children = {}
            def record_children():
                try:
                    parent = psutil.Process(proc.pid)
                    descendants = parent.children(recursive=True)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    return
                for child in descendants:
                    child_identity = process_identity(child.pid)
                    if child_identity:
                        children[child.pid] = child_identity
            def stop_tracked_children():
                for pid, child_identity in list(children.items()):
                    terminate_owned(pid, child_identity)
                    children.pop(pid, None)
            try:
                atomic_json(folder / "process.json", {"pid": proc.pid, "identity": identity, "children": []})
                while proc.poll() is None:
                    record_children()
                    code = "CANCELLED" if self.cancelled() else "TIMEOUT" if time.monotonic() - started > timeout else None
                    if code:
                        terminate_owned(proc.pid, identity)
                        proc.wait(timeout=20)
                        stop_tracked_children()
                        raise ExecutionError(code, "Owned process stopped; see its private diagnostic log")
                    time.sleep(0.05)
                record_children()
                atomic_json(folder / "process.json", {"pid": proc.pid, "identity": identity,
                              "children": [{"pid": pid, "identity": child_identity} for pid, child_identity in children.items()]})
            except BaseException as exc:
                try:
                    if proc.poll() is None:
                        terminate_owned(proc.pid, identity); proc.wait(timeout=20)
                    stop_tracked_children()
                except Exception as cleanup:
                    raise ExecutionError("PROCESS_CLEANUP_FAILED", str(cleanup)) from exc
                raise
            deadline = time.monotonic() + 60
            while children and time.monotonic() < deadline:
                if self.cancelled():
                    try:
                        stop_tracked_children()
                    except Exception as cleanup:
                        raise ExecutionError("PROCESS_CLEANUP_FAILED", str(cleanup)) from cleanup
                    raise ExecutionError("CANCELLED", "Cancelled while waiting for owned native child processes")
                for pid, child_identity in list(children.items()):
                    if process_identity(pid) != child_identity:
                        children.pop(pid, None)
                if children:
                    time.sleep(0.05)
            if children:
                try:
                    stop_tracked_children()
                except Exception as cleanup:
                    raise ExecutionError("PROCESS_CLEANUP_FAILED", str(cleanup)) from cleanup
                raise ExecutionError("PROCESS_CLEANUP_FAILED", "Owned native child processes did not exit after SMALauncher")
        if self.cancelled():
            raise ExecutionError("CANCELLED", "Cancelled before accepting output")
        return subprocess.CompletedProcess(command, proc.returncode, "", "")


def validate_numerical(value, parameters):
    from .native.diagnostics import require_odb_validation
    try:
        require_odb_validation(value.get('odb_validation'))
    except ValueError as exc:
        raise ExecutionError('ODB_VALIDATION_FAILED', str(exc)) from exc
    summary = value.get('summary')
    history = value.get('history_data')
    required = ('stiffness', 'signed_stiffness', 'r_squared', 'fit_time_start', 'fit_time_end')
    if (not isinstance(summary, dict) or not isinstance(history, (list, tuple)) or not history
        or any(type(summary.get(key)) not in (int, float) or not math.isfinite(summary[key]) for key in required)):
        raise ExecutionError('NUMERICAL_VALIDATION_FAILED', 'Native numerical values are incomplete or non-finite')
    if any(not isinstance(row, (list, tuple)) or len(row)!=5 or any(type(number) not in (int, float) or not math.isfinite(number) for number in row[:4]) for row in history):
        raise ExecutionError('NUMERICAL_VALIDATION_FAILED', 'Native history values are incomplete or non-finite')
    optional_peaks = ('cracking_limit_force_n', 'cracking_peak_time', 'cracking_peak_displacement_mm')
    if any(summary.get(key) is not None and (type(summary[key]) not in (int, float) or not math.isfinite(summary[key])) for key in optional_peaks):
        raise ExecutionError('NUMERICAL_VALIDATION_FAILED', 'Native peak values are incomplete or non-finite')
    if not math.isfinite(summary.get('cutoff_frequency_hz', 0)) or not math.isfinite(summary.get('intercept', 0)):
        raise ExecutionError('NUMERICAL_VALIDATION_FAILED', 'Native numerical values are incomplete or non-finite')
    if summary.get('fit_start_force_n') != parameters['fit_start_force_n'] or summary.get('fit_end_force_n') != parameters['fit_end_force_n']:
        raise ExecutionError('NUMERICAL_VALIDATION_FAILED', 'Native fit parameters differ from the confirmed plan')


class NativeExecutor:
    def __init__(self, config, directory, cancelled=lambda: False):
        self.config = config
        self.directory = Path(directory)
        self.cancelled = cancelled

    def execute(self, action, input_path, source_sha, parameters, selection, folder, job_id):
        self.config.native_ready()
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        resources = folder / "resources"
        shutil.copytree(NATIVE, resources, ignore=shutil.ignore_patterns("__pycache__"))
        algorithm_sha = digest(resources / "legacy_post.py")
        result_path, numeric_path = folder / "result.json", folder / "numeric.json"
        request = {"action": action, "job_id": job_id, "input_path": str(short_path(input_path)),
                   "input_sha256": source_sha, "algorithm_sha256": algorithm_sha,
                   "parameters": parameters, "selection": selection, "output_dir": str(short_path(folder)),
                   "result_path": str(short_path(result_path)), "numeric_path": str(short_path(numeric_path))}
        request_path = folder / "request.json"
        atomic_json(request_path, request)
        bridge_path = short_path(resources / "bridge.py")
        wrapper_path = resources / "run.py"
        wrapper_path.write_text(
            "# -*- coding: mbcs -*-\n"
            "__file__ = %r\n"
            "with open(__file__, 'rb') as _stiffness_stream:\n"
            "    _stiffness_code = compile(_stiffness_stream.read(), __file__, 'exec', 0, True)\n"
            "eval(_stiffness_code, globals())\n" % (str(bridge_path),),
            encoding="mbcs" if os.name == "nt" else "utf-8",
        )
        runner = ProcessRunner(folder / "diagnostics", self.cancelled)
        failure = None
        try:
            result = runner.run([self.config.abaqus_executable, "cae", "noGUI=" + str(short_path(wrapper_path)),
                                 "--", str(short_path(folder) / "request.json")], self.config.timeout_seconds,
                                cwd=short_path(folder), environment=native_environment())
        except ExecutionError as exc:
            if action != 'analysis' or exc.code not in {'CANCELLED', 'TIMEOUT', 'PROCESS_CLEANUP_FAILED'}:
                raise
            failure = exc
        receipts = []
        invalid = None
        for path in ((numeric_path, result_path) if failure else (result_path, numeric_path)):
            try:
                value = json.loads(path.read_text(encoding="utf-8-sig"))
                tagged = (isinstance(value, dict) and value.get("job_id") == job_id
                          and value.get("input_sha256") == source_sha and value.get("algorithm_sha256") == algorithm_sha)
                if tagged and value.get("success") is True:
                    if action == 'analysis':
                        validate_numerical(value, parameters)
                    receipts.append(value)
                elif tagged and value.get('error_code') == 'ODB_VALIDATION_FAILED':
                    invalid = ExecutionError('ODB_VALIDATION_FAILED', value.get('error', 'ODB solver validation failed'))
                elif tagged:
                    trace = str(value.get('traceback', '')).strip().splitlines()
                    detail = str(value.get('error', 'Native bridge failed'))
                    if trace:
                        detail += ': ' + ' | '.join(trace[-8:])
                    invalid = ExecutionError(str(value.get('error_code', 'NATIVE_FAILED')), detail)
            except ExecutionError as exc:
                invalid = exc
            except (OSError, ValueError, KeyError, TypeError):
                pass
        def _native_diagnostic_summary():
            diagnostics = []
            for path in (folder / "abaqus.rpy", folder / "diagnostics" / "process_001" / "stdout.log"):
                if path.is_file():
                    text = path.read_text(encoding="mbcs" if os.name == "nt" else "utf-8", errors="replace")
                    markers = [line for line in text.splitlines() if line.startswith("#*") or "Error" in line or "Traceback" in line]
                    if markers:
                        diagnostics.append(path.name + ": " + " | ".join(markers[-12:]))
            return "; ".join(diagnostics)

        if not receipts:
            if failure:
                raise failure
            if invalid:
                raise invalid
            detail = _native_diagnostic_summary()
            raise ExecutionError("NATIVE_RECEIPT_FAILED", "No valid tagged native result; diagnostics retained" + ((": " + detail) if detail else ""))
        value = receipts[0]
        if failure:
            value['summary'].update(animation_status='failed', animation_error=str(failure),
                                    animation_file='', reverse_animation_file='')
            # Carry only validated data; the worker checkpoints it before propagating the error.
            failure.numerical_result = value
            raise failure
        if action == "inspect" and result.returncode:
            raise ExecutionError("INSPECTION_FAILED", "Abaqus inspection exited abnormally")
        if action == "analysis" and (result.returncode or not result_path.is_file()):
            detail = _native_diagnostic_summary()
            message = "Native process/checkpoint incomplete; numerical checkpoint retained"
            if result.returncode:
                message += "; SMALauncher return code=%s" % result.returncode
            if detail:
                message += "; " + detail
            value["summary"].update(animation_status="failed", animation_error=message)
        return value
