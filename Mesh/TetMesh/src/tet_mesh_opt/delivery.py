"""Single-HM delivery, independently accepted snapshots and owned cleanup."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from pathlib import Path

from .publication import cleanup_publication_files, publish_mesh

_SENSITIVE_KEYS = {
    "artifacts", "job_directory", "frozen_input", "diagnostic_model", "native_log",
    "validation_log", "log_path", "native_task_directory", "working_model", "baseline",
    "baseline_path", "working_path", "output_model", "native_directory", "task_directory",
    "script_path", "report_path", "progress_path", "cancel_file", "expectations_path",
    "expectations_output", "input_snapshot", "checkpoint", "checkpoints", "logs",
}
_ACCEPTANCE = ("success", "reload_passed", "preservation_passed", "quality_passed")
_FINAL_PUBLICATION = "final-publication.json"


def _final_publication_path(job_directory):
    return Path(job_directory) / _FINAL_PUBLICATION if job_directory is not None else None


def write_final_publication(job_id, output_path, expected_sha256, job_directory):
    root = Path(job_directory)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Final publication requires an owned job directory")
    marker = _final_publication_path(root)
    temporary = root / (uuid.uuid4().hex + ".json.tmp")
    record = {"job_id": job_id, "output_path": str(output_path),
              "sha256": expected_sha256, "expected_sha256": expected_sha256, "kind": "completed"}
    try:
        with temporary.open("x", encoding="utf-8") as stream:
            json.dump(record, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, marker)
    finally:
        temporary.unlink(missing_ok=True)


def clear_final_publication(job_directory):
    if job_directory is None:
        return
    root = Path(job_directory)
    if not root.is_symlink():
        _final_publication_path(root).unlink(missing_ok=True)


def _final_publication_matches(job_id, output, expected_sha256, job_directory):
    if job_directory is None or Path(job_directory).is_symlink():
        return False
    marker = _final_publication_path(job_directory)
    try:
        if marker.is_symlink():
            return False
        record = json.loads(marker.read_text(encoding="utf-8"))
        if not isinstance(record, dict) or record.get("kind") != "completed" or record.get("job_id") != job_id:
            return False
        hashes = [record[key] for key in ("sha256", "expected_sha256") if key in record]
        outputs = [record[key] for key in ("output_path", "planned_output_path") if key in record]
        return bool(hashes and outputs and all(value == expected_sha256 for value in hashes)
                    and all(Path(value) == Path(output) for value in outputs))
    except (OSError, ValueError, TypeError):
        return False


def sha256(path: str | Path) -> str:
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def scrub(value):
    if isinstance(value, dict):
        return {key: scrub(item) for key, item in value.items() if key not in _SENSITIVE_KEYS}
    if isinstance(value, list):
        return [scrub(item) for item in value]
    return value


def save_trusted_model(directory, source, stage, validation, *, expected_sha256):
    """Call only after an independent reload has accepted this exact HM."""
    if any(validation.get(key) is not True for key in _ACCEPTANCE):
        raise ValueError("Only independently reload/quality/preservation-accepted HMs may be snapshotted")
    if not isinstance(expected_sha256, str) or not expected_sha256:
        raise ValueError("Accepted HM requires the independently validated SHA-256")
    root, source = Path(directory).resolve(), Path(source).resolve()
    if not source.is_relative_to(root) or source.suffix.lower() != ".hm" or not source.is_file() or not source.stat().st_size:
        raise ValueError("Accepted model must be a nonempty HM inside the owned job")
    if not isinstance(stage, str) or not stage.strip():
        raise ValueError("Accepted stage must be named")
    if sha256(source) != expected_sha256:
        raise ValueError("Accepted HM does not match the independently validated bytes")
    folder = root / "trusted"
    if folder.is_symlink():
        raise ValueError("Trusted snapshot directory must not be a symlink")
    folder.mkdir(exist_ok=True)
    manifest = root / "trusted.json"
    records = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else []
    if not isinstance(records, list):
        raise ValueError("Invalid trusted snapshot manifest")
    snapshot = folder / (uuid.uuid4().hex + ".hm")
    temporary = root / (uuid.uuid4().hex + ".json.tmp")
    committed = False
    try:
        expected = expected_sha256
        with source.open("rb") as model, snapshot.open("xb") as target:
            shutil.copyfileobj(model, target)
            target.flush()
            os.fsync(target.fileno())
        if sha256(snapshot) != expected or sha256(source) != expected:
            raise ValueError("Accepted HM changed while snapshotting")
        record = {"path": snapshot.relative_to(root).as_posix(), "stage": stage,
                  "sha256": expected, "validation": {key: True for key in _ACCEPTANCE}}
        with temporary.open("x", encoding="utf-8") as stream:
            json.dump([*records, record], stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, manifest)
        committed = True
        return record
    finally:
        temporary.unlink(missing_ok=True)
        if not committed:
            snapshot.unlink(missing_ok=True)


def _latest_trusted_model(directory):
    if directory is None:
        return None
    root = Path(directory).resolve()
    try:
        records = json.loads((root / "trusted.json").read_text(encoding="utf-8"))
        if not isinstance(records, list):
            return None
        for record in reversed(records):
            if not isinstance(record, dict) or any((record.get("validation") or {}).get(key) is not True for key in _ACCEPTANCE):
                continue
            model = root / record["path"]
            if model.is_symlink() or not model.resolve().is_relative_to(root / "trusted"):
                continue
            if model.is_file() and model.stat().st_size and sha256(model) == record["sha256"]:
                return model, record["sha256"], record["stage"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return None


def recover_completed_result(job_id, plan, job_directory):
    trusted = _latest_trusted_model(job_directory)
    output_value = (plan or {}).get("output_path") or (plan or {}).get("output_hm_path")
    if trusted is None or not output_value:
        return None
    output = Path(output_value)
    if not _final_publication_matches(job_id, output, trusted[1], job_directory):
        return None
    try:
        if (output.suffix.lower() != ".hm" or output.is_symlink() or not output.is_file()
                or not output.stat().st_size or sha256(output) != trusted[1]):
            return None
    except OSError:
        return None
    result = {
        "job_id": job_id,
        "success": True,
        "status": "completed",
        "validation_status": "passed",
        "validation_passed": True,
        "output_path": str(output),
        "output_sha256": trusted[1],
        "solver_ready": False,
        "recovered": True,
        "recovery_note": "Recovered completed delivery from a byte-valid trusted snapshot and matching published HM after worker interruption.",
    }
    for key in ("input_sha256", "code_sha256"):
        if plan.get(key) is not None:
            result[key] = plan[key]
    return result


def delivery_plan(request):
    return {"input_path": request["input_model_path"], "input_sha256": request["input_sha256"],
            "code_sha256": request.get("code_sha256"), "output_path": request.get("output_hm_path"), "in_place_hm": request.get("in_place_hm", False),
            "input_format": request.get("input_format", Path(request["input_model_path"]).suffix.lower()),
            "frozen_input": request.get("frozen_input")}


def _publish_snapshot(source, destination, expected, *, plan=None, job_directory=None):
    destination = Path(destination)
    if plan and (plan.get("in_place_hm") or plan.get("input_format") in {".stp", ".step"}):
        publish_mesh(source, destination, in_place=bool(plan.get("in_place_hm")),
                     expected_input_sha256=plan.get("input_sha256"), expected_mesh_sha256=expected,
                     job_directory=job_directory)
        return destination
    if not destination.parent.is_dir():
        raise OSError("Fallback output parent directory does not exist")
    if destination.exists() or destination.is_symlink():
        if not destination.is_symlink() and destination.is_file() and sha256(destination) == expected:
            return destination
        destination = destination.with_name(destination.stem + "-fallback-" + uuid.uuid4().hex[:12] + ".hm")
    temporary = destination.with_name(destination.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with Path(source).open("rb") as model, temporary.open("xb") as target:
            shutil.copyfileobj(model, target)
            target.flush()
            os.fsync(target.fileno())
        if sha256(temporary) != expected:
            raise OSError("Fallback HM changed before publication")
        if os.name == "nt":
            os.rename(temporary, destination)
        else:
            os.link(temporary, destination)
        return destination
    finally:
        temporary.unlink(missing_ok=True)


def apply_delivery_contract(result, plan, *, allow_validated_partial=False, job_directory=None):
    """Deliver the latest accepted stage, or the byte-verified original input."""
    result = scrub(result)
    result.pop("delivery_error", None)
    source = Path(plan["input_path"])
    expected_output = plan.get("output_path") or plan.get("output_hm_path")
    output_value = result.get("output_path") or result.get("output_hm_path")
    completed = result.get("status") == "completed" and result.get("success") is True
    cancelled = result.get("status") == "cancelled"
    if not completed:
        clear_final_publication(job_directory)
    valid_output = bool(output_value and Path(output_value).suffix.lower() == ".hm" and
                        not Path(output_value).is_symlink() and Path(output_value).is_file() and Path(output_value).stat().st_size)
    actual_output_sha = sha256(output_value) if completed and expected_output and valid_output else None
    trusted = _latest_trusted_model(job_directory) if completed and expected_output and valid_output else None
    reported_output_sha = result.get("output_sha256")
    trusted_output_sha = trusted[1] if trusted is not None else None
    hash_verified = bool(
        actual_output_sha is not None
        and (reported_output_sha is not None or trusted_output_sha is not None)
        and (reported_output_sha is None or reported_output_sha == actual_output_sha)
        and (trusted_output_sha is None or trusted_output_sha == actual_output_sha)
        and (reported_output_sha is None or trusted_output_sha is None or reported_output_sha == trusted_output_sha)
    )
    mesh_acceptance_failed = bool(
        expected_output and result.get("operation") != "inspect"
        and (result.get("validation_status") != "passed" or result.get("validation_passed") is not True)
    )
    if completed and expected_output and (not valid_output or Path(output_value) != Path(expected_output)
                                          or mesh_acceptance_failed or not hash_verified):
        completed = False
        clear_final_publication(job_directory)
        result.update(status="failed", success=False, error_code="DELIVERY_VALIDATION_FAILED",
                      error="Completed mesh has no independently accepted final HM", failure_stage="delivery")
    if completed:
        if not expected_output or not output_value:
            clear_final_publication(job_directory)
        if output_value:
            result["output_sha256"] = actual_output_sha or sha256(output_value)
        returned = output_value
        if not returned and result.get("operation") == "check" and source.suffix.lower() == ".hm":
            returned = str(source)
        result["returned_files"] = [returned] if returned else []
        if plan.get("in_place_hm") and returned:
            result.update(input_sha256_before=plan.get("input_sha256"), input_sha256_after=sha256(source),
                          input_modified=sha256(source) != plan.get("input_sha256"))
        result["intermediate_files"] = "cleanup_required" if result.get("cleanup_required") else result.get("intermediate_files", "cleanup_pending")
        return result

    trusted = None if cancelled else _latest_trusted_model(job_directory)
    delivered = False
    if not cancelled and trusted is None and result.get("fallback_available") is True and result.get("fallback_source") in {"accepted_stage", "validated_partial", "frozen_input"}:
        previous = Path(result.get("fallback_path") or "")
        if previous.is_file() and not previous.is_symlink() and sha256(previous) == result.get("fallback_sha256"):
            trusted = previous, result["fallback_sha256"], result.get("fallback_stage", "accepted_stage")
            delivered = True
    if not cancelled and trusted is None and allow_validated_partial and result.get("status") == "partial" and valid_output and result.get("validation_passed") is True:
        actual = sha256(output_value)
        if result.get("output_sha256", actual) == actual and (not expected_output or Path(output_value) == Path(expected_output)):
            trusted = Path(output_value), actual, "validated_partial"
    if not cancelled:
        for key in ("output_path", "output_hm_path"):
            output = result.pop(key, None)
            if output and expected_output and Path(output) == Path(expected_output) and Path(output) != source and Path(output).is_file() and not Path(output).is_symlink():
                actual = sha256(output)
                if result.get("output_sha256") == actual and (trusted is None or actual != trusted[1]):
                    candidate = Path(output).resolve()
                    if job_directory is not None and candidate.is_relative_to(Path(job_directory).resolve()):
                        Path(output).unlink()
    else:
        result.pop("output_path", None)
        result.pop("output_hm_path", None)
    result.pop("output_sha256", None)
    result.setdefault("failure_stage", result.get("stage") or result.get("operation") or "execution")
    if result.get("status") not in {"failed", "cancelled", "interrupted", "partial"}:
        result["status"] = "failed"
    result.update(success=False, fallback=True)
    if trusted is None and source.suffix.lower() != ".hm":
        result.update(fallback_path=None, fallback_sha256=None, fallback_available=False,
                      returned_files=[], no_accepted_mesh=True)
        result["intermediate_files"] = "cleanup_required" if result.get("cleanup_required") else result.get("intermediate_files", "cleanup_pending")
        return result
    try:
        expected_input = plan.get("input_sha256")
        if cancelled:
            if source.suffix.lower() == ".hm" and source.is_file() and (not expected_input or sha256(source) == expected_input):
                returned, model_sha, stage, origin = source, sha256(source), "input", "input"
            else:
                result.update(fallback_path=None, fallback_sha256=None, fallback_available=False,
                              no_accepted_mesh=True, returned_files=[])
                result["intermediate_files"] = "cleanup_required" if result.get("cleanup_required") else result.get("intermediate_files", "cleanup_pending")
                return result
        elif trusted:
            model, model_sha, stage = trusted
            destination = expected_output or source.with_name(source.stem + "-fallback-" + uuid.uuid4().hex[:12] + ".hm")
            returned = model if delivered else _publish_snapshot(model, destination, model_sha, plan=plan, job_directory=job_directory)
            origin = result["fallback_source"] if delivered else ("validated_partial" if stage == "validated_partial" else "accepted_stage")
        elif source.is_file() and (not expected_input or sha256(source) == expected_input):
            returned, model_sha, stage, origin = source, sha256(source), "input", "input"
        else:
            frozen_value = plan.get("frozen_input")
            frozen = Path(frozen_value) if frozen_value else (Path(job_directory) / "input.hm" if job_directory is not None else None)
            if frozen is None or not frozen.is_file() or sha256(frozen) != expected_input:
                raise OSError("Original input is missing/changed and no byte-verified fallback is available")
            returned = _publish_snapshot(frozen, expected_output or source.with_name(source.stem + "-fallback.hm"), expected_input,
                                         plan=plan, job_directory=job_directory)
            model_sha, stage, origin = expected_input, "input", "frozen_input"
        result.update(fallback_path=str(returned), fallback_sha256=model_sha, fallback_stage=stage,
                      fallback_source=origin, fallback_available=True, returned_files=[str(returned)])
        if plan.get("in_place_hm"):
            result.update(input_sha256_before=expected_input, input_sha256_after=model_sha,
                          input_modified=model_sha != expected_input)
    except (OSError, ValueError) as exc:
        result.update(status="failed", failure_stage="delivery", delivery_error=str(exc),
                      fallback_path=None, fallback_sha256=None, fallback_available=False, returned_files=[], cleanup_required=True)
        if source.suffix.lower() == ".hm" and source.is_file() and sha256(source) == plan.get("input_sha256"):
            result.update(fallback_path=str(source), fallback_sha256=sha256(source), fallback_source="input",
                          fallback_stage="input", fallback_available=True, returned_files=[str(source)])
    result["intermediate_files"] = "cleanup_required" if result.get("cleanup_required") else result.get("intermediate_files", "cleanup_pending")
    return result


def cleanup_job(directory):
    path = Path(directory)
    if path.is_symlink():
        raise OSError("Refusing to clean a symlinked job directory")
    if path.exists():
        cleanup_publication_files(path)
        shutil.rmtree(path)


def finish_terminal_job(store, job, plan, directory):
    from subprocess import TimeoutExpired
    from .executor import recover_native
    from .util import file_lock

    runtime = Path(getattr(store, "root", Path(directory).parent.parent))
    timeout = (job.get("config") or {}).get("lock_timeout_seconds", 1800)
    with file_lock(runtime / "native.lock", timeout):
        stored = store.get(job["id"])
        stored_result = stored.get("result") or {}
        if not Path(directory).exists() and stored_result.get("intermediate_files") == "cleaned":
            if stored_result.get("cleanup_required"):
                stored_result = {**stored_result, "cleanup_required": False}
                store.finish(job["id"], stored_result)
            return stored_result
        incoming = dict(job.get("result") or {})
        # File-cleanup state is not proof that native processes have exited.
        try:
            recover_native(directory)
        except (OSError, RuntimeError, ValueError, TimeoutExpired) as exc:
            result = {"status": job["status"], **incoming, "success": False,
                      "cleanup_required": True,
                      "intermediate_files": "cleanup_required",
                      "error_code": "PROCESS_CLEANUP_FAILED", "error": str(exc)}
            if result["status"] in {"completed", "partial"}:
                result["status"] = "failed"
            store.finish(job["id"], result)
            return result
        if "delivery_error" in incoming or incoming.get("error_code") in {"PROCESS_CLEANUP_FAILED", "WORKER_INTERRUPTED"}:
            incoming["cleanup_required"] = False
        result = apply_delivery_contract({"status": job["status"], **incoming}, plan,
                                         job_directory=directory)
        cleanup_blocked = "delivery_error" in result or (bool(result.get("cleanup_required")) and incoming.get("intermediate_files") != "cleanup_required")
        if cleanup_blocked:
            result.update(cleanup_required=True,
                          intermediate_files="cleanup_required" if "delivery_error" in result else incoming.get("intermediate_files", "cleanup_pending"))
            store.finish(job["id"], result)
            return result
        result.update(cleanup_required=True, intermediate_files="cleanup_required")
        store.finish(job["id"], result)
        try:
            cleanup_job(directory)
        except OSError as exc:
            cleanup_status = "cancelled" if (incoming.get("status") or job["status"]) == "cancelled" else "failed"
            cleanup_result = {**result, "status": cleanup_status, "success": False, "failure_stage": "cleanup",
                              "error_code": "CLEANUP_FAILED", "error": f"Failed to delete intermediate files: {exc}",
                              "cleanup_required": True, "intermediate_files": "cleanup_required"}
            accepted_output = result.get("output_path") or result.get("output_hm_path")
            if accepted_output and result.get("output_sha256"):
                cleanup_result.update(fallback_available=True, fallback_path=accepted_output,
                                      fallback_sha256=result["output_sha256"], fallback_source="accepted_stage",
                                      fallback_stage=result.get("fallback_stage") or result.get("stage") or "accepted_stage")
            try:
                result = apply_delivery_contract(cleanup_result, plan, job_directory=directory)
            except (OSError, ValueError):
                result = cleanup_result
            result.update(status=cleanup_status, success=False, failure_stage="cleanup", error_code="CLEANUP_FAILED",
                          error=f"Failed to delete intermediate files: {exc}", cleanup_required=True,
                          intermediate_files="cleanup_required")
            store.finish(job["id"], result)
        else:
            result.update(intermediate_files="cleaned", cleanup_required=False)
            store.finish(job["id"], result)
        return result
