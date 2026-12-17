from __future__ import annotations

import argparse
import json
import os
import shutil
import threading
from pathlib import Path

from .config import Config
from .contracts import envelope
from .delivery import apply_delivery_contract, cleanup_job, save_trusted_model, finish_terminal_job, delivery_plan, recover_completed_result, write_final_publication, clear_final_publication
from .executor import Executor, NativeError, code_digest, publish_model, recover_native
from .store import Store, TERMINAL, startup_lease_expired
from .util import atomic_json, digest, file_lock, process_identity


ACTIVE = ("running", "queued", "interrupted")


def _recovery_candidate(job) -> bool:
    result = job.get("result") or {}
    if result.get("cleanup_required"):
        # Pending process cleanup must be retried whatever the recorded status,
        # including failed: a failed job can still own live native processes.
        return True
    if job["status"] not in ACTIVE:
        return False
    if job["owner_pid"]:
        return process_identity(job["owner_pid"]) != job["owner_identity"]
    # No owner recorded yet: only an expired startup lease means the worker never came up.
    return startup_lease_expired(job)


def prune_job(directory: Path, keep=()):
    """Remove execution artifacts after a job finishes, retaining the receipt."""
    if not directory.is_dir():
        return
    keep = set(keep)
    for entry in directory.iterdir():
        if entry.name in keep:
            continue
        if entry.is_dir():
            shutil.rmtree(entry, ignore_errors=True)
        else:
            try:
                entry.unlink()
            except OSError:
                pass


def reap_orphans(store: Store, current: str):
    with store.connection() as conn:
        ids = [row[0] for row in conn.execute(
            "SELECT id FROM jobs WHERE id!=? AND status IN ('running','queued','interrupted','failed','partial','cancelled')", (current,))]
    for job_id in ids:
        job = store.get(job_id)
        if not _recovery_candidate(job):
            continue
        directory = Path(job["request"]["job_directory"])
        recover_native(directory)
        plan = delivery_plan(job["request"])
        result = job.get("result")
        if not isinstance(result, dict) or result.get("status") == "interrupted":
            result = recover_completed_result(job_id, plan, directory) or result
        if not isinstance(result, dict):
            result = envelope(success=False, status="interrupted", job_id=job_id,
                error_code="WORKER_INTERRUPTED", error="Recovered processes of a dead worker; retry requires matching input and code.")
        result = apply_delivery_contract(result, plan, allow_validated_partial=True, job_directory=directory)
        result.update(cleanup_required=True, intermediate_files="cleanup_required")
        store.finish(job_id, result)
        if "delivery_error" in result:
            continue
        try:
            cleanup_job(directory)
        except OSError as exc:
            result.update(cleanup_required=True, error_code="CLEANUP_FAILED",
                          error=f"Failed to delete intermediate files: {exc}", intermediate_files="cleanup_required")
            store.finish(job_id, result)
        else:
            result.update(cleanup_required=False, intermediate_files="cleaned")
            store.finish(job_id, result)


def execute_job(store, job):
    request = job["request"]
    config = Config(**job["config"])
    job_id = job["id"]
    directory = Path(request["job_directory"])
    params = request["parameters"]
    if code_digest() != request["code_sha256"]:
        raise NativeError("CODE_VERSION_CHANGED", "Code changed after submission; frozen job cannot execute another algorithm version")
    if digest(request["frozen_input"]) != request["input_sha256"]:
        raise NativeError("FROZEN_MODEL_CHANGED", "Frozen input SHA-256 changed")
    def cancelled():
        return bool(store.get(job_id)["cancel"])
    with file_lock(Path(config.runtime_directory) / "native.lock", config.lock_timeout_seconds, cancelled):
        reap_orphans(store, job_id)
        # Re-check under the lock: a job queued behind another must never execute
        # native resources that were upgraded while it waited for the lock.
        if code_digest() != request["code_sha256"]:
            raise NativeError("CODE_VERSION_CHANGED", "Code changed after submission; frozen job cannot execute another algorithm version")
        if cancelled():
            raise NativeError("CANCELLED", "Job cancelled before native execution")
        baseline = directory / "baseline.tcldict"
        expectations = directory / "expectations.tcldict"
        # Keep native scratch paths short: SimLab startup is sensitive to deep harness paths.
        native_dir = directory / "n"
        working = native_dir / "working.hm"
        source = Path(request["frozen_input"])
        resume_dir = ""
        if request.get("resume"):
            resume = request["resume"]
            if digest(resume["working_model"]) != resume["working_sha256"] or digest(Path(resume["task_directory"]) / "result.tcldict") != resume["task_sha256"]:
                raise NativeError("CHECKPOINT_CHANGED", "Retry checkpoint changed")
            source = directory / "resume_input.hm"
            shutil.copy2(resume["working_model"], source)
            resume_dir = str(directory / "resume")
            shutil.copytree(resume["task_directory"], resume_dir)
            if not resume.get("baseline_sha256") or digest(resume["baseline"]) != resume["baseline_sha256"]:
                raise NativeError("CHECKPOINT_CHANGED", "Original reference baseline changed")
            shutil.copy2(resume["baseline"], baseline)
        values = {**params, "component_ids": request["arguments"].get("component_ids"),
            "working_path": str(working), "baseline_path": str(baseline),
            "expectations_output": str(expectations), "resume_directory": resume_dir,
            "inherited_candidates": (request.get("resume") or {}).get("candidate_ids", [])}
        executor = Executor(config, directory, cancelled)
        native = executor.execute(job["operation"], source, values, native_dir)
        receipt = envelope(job_id=job_id, operation=job["operation"], status=native.get("status", "failed"),
            success=False, input_model_path=request["input_model_path"], input_sha256=request["input_sha256"],
            code_sha256=request["code_sha256"], parameters=params,
            generation_status=native.get("generation_status", "not_requested"),
            optimization_status=native.get("optimization_status", "not_requested"), validation_status="not_run",
            native=native, artifacts={"job_directory": str(directory), "baseline": str(baseline),
                "native_log": str(native_dir / "native.log")},
            output_scope="validated_candidate_mesh" if native.get("optimization") else "selected_components",
            solver_ready=False, reference_scope="original references preserved; candidate component attributes/Assembly cloned; element/node-based references are not remapped")
        if working.is_file():
            receipt["artifacts"].update(working_model=str(working), working_sha256=digest(working))
        if not native.get("saved") or not working.is_file() or not baseline.is_file():
            receipt.update(status="failed", error_code="NATIVE_STAGE_FAILED", error=native.get("error", "No saved checkpoint"))
            return receipt
        if native.get("cleanup_required") or native.get("error_code") == "NEWTETMESH CLEANUP_FAILED":
            # Native cleanup failed: the working tree may be inconsistent, so acceptance
            # must not run and the job stays pending cleanup for recovery.
            receipt.update(status="failed", error_code="PROCESS_CLEANUP_FAILED",
                error=native.get("error") or "Native process cleanup failed; acceptance was not run",
                cleanup_required=True)
            return receipt
        baseline_sha = digest(baseline)
        working_sha = digest(working)
        # A second native process reloads exactly the saved bytes, even for partial jobs.
        validate_values = {**params, "component_ids": native.get("effective_components") or request["arguments"].get("component_ids"),
            "baseline_path": str(baseline), "allowed_candidates": native.get("candidate_ids", []),
            "expectations_path": str(expectations), "working_path": "", "expectations_output": ""}
        if job["operation"] in {"inspect", "preview_corners"}:
            # Structural reload only for geometry inspection/preview; no tetra-quality claim.
            validate_values["skip_quality"] = True
        validation = executor.execute("validate", working, validate_values, directory / "v")
        if digest(baseline) != baseline_sha or digest(working) != working_sha or digest(request["frozen_input"]) != request["input_sha256"]:
            raise NativeError("ACCEPTANCE_MODEL_CHANGED", "Frozen/checkpoint/baseline changed during independent reload")
        passed = all(validation.get(key) is True for key in ("success", "reload_passed", "preservation_passed", "quality_passed"))
        receipt["validation"] = validation
        receipt["validation_status"] = "passed" if passed else "failed"
        receipt["validation_passed"] = passed
        receipt["artifacts"].update(validation_log=validation["log_path"], baseline_sha256=baseline_sha)
        if digest(request["input_model_path"]) != request["input_sha256"]:
            receipt.update(status="failed", error_code="SOURCE_MODEL_CHANGED", error="Original model changed while job was executing")
            return receipt
        if cancelled():
            raise NativeError("CANCELLED", "Cancelled before output publication")
        snapshot = None
        if passed and job["operation"] in {"generate", "optimize"}:
            snapshot = save_trusted_model(directory, working, job["operation"], validation,
                                          expected_sha256=working_sha)
        requested_stages_passed = receipt["generation_status"] in {"success", "not_requested"} and receipt["optimization_status"] in {"success", "not_requested"}
        receipt["success"] = passed and native.get("success") is True and requested_stages_passed
        receipt["status"] = "completed" if receipt["success"] else ("partial" if passed else "failed")
        if not receipt["success"]:
            receipt.update(error_code="MESH_ACCEPTANCE_FAILED", error=native.get("error") or validation.get("error") or "One or more requested stages/quality checks failed")
        if passed and request["output_hm_path"]:
            output = Path(request["output_hm_path"])
            accepted = directory / snapshot["path"] if snapshot else working
            expected_mesh_sha = snapshot["sha256"] if snapshot else working_sha
            marked = receipt["success"]
            if marked:
                write_final_publication(job_id, output, expected_mesh_sha, directory)
            try:
                output_sha = publish_model(accepted, output, in_place=bool(request.get("in_place_hm")),
                    expected_input_sha256=request["input_sha256"], expected_mesh_sha256=expected_mesh_sha,
                    job_directory=directory, cancelled=cancelled)
            except BaseException:
                if marked:
                    clear_final_publication(directory)
                raise
            receipt.update(output_hm_path=str(output), output_sha256=output_sha)
            if request.get("in_place_hm"):
                receipt.update(input_sha256_before=request["input_sha256"], input_sha256_after=output_sha,
                               input_modified=output_sha != request["input_sha256"])
            receipt["artifacts"]["output_model"] = str(output)
        if job["operation"] == "inspect":
            receipt["model_path"] = receipt.get("output_hm_path", request["input_model_path"])
            receipt["model_sha256"] = receipt.get("output_sha256", request["input_sha256"])
        return receipt


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", required=True)
    parser.add_argument("--job-id", required=True)
    args = parser.parse_args()
    store = Store(args.runtime)
    job = store.get(args.job_id)
    if not store.claim(job["id"], os.getpid(), process_identity(os.getpid())):
        return
    done = threading.Event()
    def heartbeat():
        while not done.wait(1):
            store.heartbeat(job["id"])
    thread = threading.Thread(target=heartbeat, daemon=True)
    thread.start()
    try:
        result = execute_job(store, job)
    except BaseException as exc:
        code = getattr(exc, "code", "JOB_FAILED")
        if isinstance(exc, InterruptedError):
            code = "CANCELLED"
        result = envelope(success=False, status="cancelled" if code == "CANCELLED" else "failed",
            job_id=job["id"], operation=job["operation"], input_sha256=job["request"]["input_sha256"],
            generation_status="not_completed", optimization_status="not_completed", validation_status="not_run",
            error_code=code, error=str(exc), details=getattr(exc, "details", {}),
            cleanup_required=(code == "PROCESS_CLEANUP_FAILED"), artifacts={"job_directory": job["request"]["job_directory"]})
        print(f"{code}: {exc}", flush=True)
    finally:
        done.set()
        thread.join(timeout=3)
    plan = delivery_plan(job["request"])
    result = apply_delivery_contract(result, plan, allow_validated_partial=True, job_directory=job["request"]["job_directory"])
    directory = Path(job["request"]["job_directory"])
    atomic_json(directory / "result.json", result)
    finish_terminal_job(store, {**job, "status": result["status"], "result": result}, plan, directory)


if __name__ == "__main__":
    main()
