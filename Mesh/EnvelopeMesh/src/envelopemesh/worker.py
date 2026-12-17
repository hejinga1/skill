"""Persistent worker: freeze, serialize, execute, independently reload, publish."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .config import Config
from .contracts import envelope
from .core import digest
from .delivery import apply_delivery_contract, cleanup_job, save_trusted_model, finish_terminal_job, recover_completed_result, write_final_publication, clear_final_publication
from .executor import Executor, NativeError, code_digest, publish_model, recover_native
from .store import Store, startup_expired
from .util import atomic_json, file_lock, process_identity


def reap_orphans(store, current):
    for job in store.all():
        if job["id"] == current:
            continue
        pending = bool((job["result"] or {}).get("cleanup_required"))
        dead = bool(job["owner_pid"]) and process_identity(job["owner_pid"]) != job["owner_identity"]
        abandoned = not job["owner_pid"] and startup_expired(job)
        if not pending and not (job["status"] in {"queued", "running", "interrupted"} and (dead or abandoned)):
            continue
        directory = Path(job["request"]["job_directory"])
        recover_native(directory)
        result = job.get("result")
        if not isinstance(result, dict) or result.get("status") == "interrupted":
            result = recover_completed_result(job["id"], job["request"]["plan"], directory) or result
        if not isinstance(result, dict):
            result = envelope(success=False, status="interrupted", job_id=job["id"], error_code="WORKER_INTERRUPTED")
        result = apply_delivery_contract(result, job["request"]["plan"], job_directory=directory)
        result.update(cleanup_required=True, intermediate_files="cleanup_required")
        store.finish(job["id"], result)
        if "delivery_error" in result:
            continue
        try:
            cleanup_job(directory)
        except OSError as exc:
            result.update(cleanup_required=True, error_code="CLEANUP_FAILED",
                          error=f"Failed to delete intermediate files: {exc}", intermediate_files="cleanup_required")
            store.finish(job["id"], result)
        else:
            result.update(cleanup_required=False, intermediate_files="cleaned")
            store.finish(job["id"], result)


def execute_job(store, job, executor_factory=Executor):
    request = job["request"]
    plan = request["plan"]
    config = Config(**job["config"])
    directory = Path(request["job_directory"])
    frozen = Path(request["frozen_input"])
    def cancelled():
        return bool(store.get(job["id"])["cancel"])
    def check_frozen():
        if code_digest() != plan["code_sha256"]:
            raise NativeError("CODE_VERSION_CHANGED", "Code changed after submission; create a new confirmed plan")
        if digest(frozen) != plan["input_sha256"] or digest(plan["input_path"]) != plan["input_sha256"]:
            raise NativeError("INPUT_CHANGED", "Original or frozen input changed")
    check_frozen()
    with file_lock(Path(config.runtime_directory) / "native.lock", config.lock_timeout_seconds, cancelled):
        reap_orphans(store, job["id"])
        check_frozen()
        if cancelled():
            raise NativeError("CANCELLED", "Cancelled before native execution")
        executor = executor_factory(config, directory, cancelled)
        working = directory / "mesh" / "working.hm"
        baseline = directory / "baseline.tcldict"
        mode = plan.get("mode", "components")
        solid_ids = plan.get("solid_ids") or []
        values = {"component_names": plan.get("component_names") or [], "parameters": plan.get("parameters", {}),
                  "output_path": str(working), "baseline_path": str(baseline),
                  "native_extra": [mode, ",".join(str(value) for value in solid_ids)],
                  "allow_partial": plan.get("allow_partial", False)}
        native = executor.execute(job["operation"], frozen, values, directory / "mesh")
        if job["operation"] == "inspect":
            check_frozen()
            if cancelled():
                raise NativeError("CANCELLED", "Cancelled before inspection result")
            return envelope(success=True, status="completed", job_id=job["id"], operation="inspect",
                            model_path=plan["input_path"], model_sha256=plan["input_sha256"],
                            inspection=native, meshing_status="not_requested", validation_status="not_requested",
                            validation_passed=False, solver_ready=False)
        if native.get("saved") is not True or not working.is_file() or not working.stat().st_size or not baseline.is_file():
            raise NativeError("NATIVE_STAGE_FAILED", "Native meshing did not save a checkpoint and acceptance baseline")
        if native.get("cleanup_required"):
            raise NativeError("PROCESS_CLEANUP_FAILED", "Native cleanup did not pass")
        if native.get("meshing_status") not in {"passed", "partial"}:
            raise NativeError("NATIVE_STAGE_FAILED", "Meshing did not pass; no independent validation or publication")
        if native.get("meshing_status") == "partial" and plan.get("allow_partial") is not True:
            raise NativeError("NATIVE_STAGE_FAILED", "Unrequested partial output")
        check_frozen()
        if cancelled():
            raise NativeError("CANCELLED", "Cancelled before independent validation")
        working_sha, baseline_sha = digest(working), digest(baseline)
        validation = executor.execute("validate", working, values, directory / "validation")
        check_frozen()
        if digest(working) != working_sha or digest(baseline) != baseline_sha:
            raise NativeError("ACCEPTANCE_MODEL_CHANGED", "Checkpoint or baseline changed during independent reload")
        if cancelled():
            raise NativeError("CANCELLED", "Cancelled before publication")
        required = ("quality_passed", "structure_passed", "preservation_passed", "reload_passed")
        if validation.get("success") is not True or any(validation.get(key) is not True for key in required):
            return envelope(success=False, status="failed", job_id=job["id"], meshing_status="passed",
                            validation_status="failed", validation_passed=False, validation=validation, solver_ready=False)
        if native.get("meshing_status") == "partial":
            return apply_delivery_contract(envelope(success=False, status="partial", job_id=job["id"], meshing_status="partial",
                            validation_status="passed_for_successful_targets", validation_passed=True,
                            partial=True, input_sha256=plan["input_sha256"], code_sha256=plan["code_sha256"],
                            native=native, validation=validation, solver_ready=False,
                            error_code="PARTIAL_TARGETS_FAILED", error="One or more targets failed; returning the previous trusted HM"), plan)
        snapshot = save_trusted_model(directory, working, "mesh", validation, expected_sha256=working_sha)
        accepted = directory / snapshot["path"]
        if cancelled():
            raise NativeError("CANCELLED", "Cancelled before final publication")
        write_final_publication(job["id"], plan["output_path"], snapshot["sha256"], directory)
        try:
            output_sha = publish_model(accepted, plan["output_path"],
                expected_input_sha256=plan["input_sha256"], expected_mesh_sha256=snapshot["sha256"],
                job_directory=directory, cancelled=cancelled)
        except BaseException:
            clear_final_publication(directory)
            raise
        return envelope(success=True, status="completed", job_id=job["id"], meshing_status="passed",
                        validation_status="passed", validation_passed=True, solver_ready=False,
                        output_path=plan["output_path"], output_sha256=output_sha, input_sha256=plan["input_sha256"],
                        code_sha256=plan["code_sha256"], native=native, validation=validation,
                        reference_scope="non-target snapshot and existing references checked; no solver-ready claim")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", required=True)
    parser.add_argument("--job-id", required=True)
    args = parser.parse_args()
    store = Store(args.runtime)
    job = store.get(args.job_id)
    if not store.claim(job["id"], os.getpid(), process_identity(os.getpid())):
        return
    try:
        result = execute_job(store, job)
    except BaseException as exc:
        code = "CANCELLED" if isinstance(exc, InterruptedError) else getattr(exc, "code", "JOB_FAILED")
        result = envelope(success=False, status="cancelled" if code == "CANCELLED" else "failed", job_id=job["id"],
                          error_code=code, error=str(exc), meshing_status="not_completed", validation_status="not_passed",
                          validation_passed=False, solver_ready=False, cleanup_required=code == "PROCESS_CLEANUP_FAILED")
        print(f"{code}: {exc}", flush=True)
    result = apply_delivery_contract(result, job["request"]["plan"], job_directory=job["request"]["job_directory"])
    directory = Path(job["request"]["job_directory"])
    atomic_json(directory / "result.json", result)
    finish_terminal_job(store, {**job, "status": result["status"], "result": result},
                        job["request"]["plan"], directory)


if __name__ == "__main__":
    main()
