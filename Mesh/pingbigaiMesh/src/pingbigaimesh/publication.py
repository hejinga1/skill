"""Atomic single-HM publication, in-place commit and owned temporary cleanup."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import uuid
from contextlib import suppress
from pathlib import Path


def sha256(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def _register(directory, token, temporary, destination, mesh_sha, original_sha):
    if directory is None:
        return None
    record = Path(directory) / ("publish-" + token + ".json")
    data = {"owner": "pingbigaimesh", "token": token, "path": str(temporary),
            "destination": str(destination), "mesh_sha256": mesh_sha, "input_sha256": original_sha}
    created = False
    try:
        with record.open("x", encoding="utf-8") as stream:
            created = True
            json.dump(data, stream)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        if created:
            with suppress(OSError):
                record.unlink(missing_ok=True)
        raise
    return record


def cleanup_publication_files(directory):
    directory = Path(directory)
    if not directory.exists():
        return
    for manifest in directory.glob("publish-*.json"):
        if manifest.is_symlink():
            raise OSError("Refusing a symlinked publication record")
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not {"path", "destination", "token"} <= data.keys():
                raise ValueError("Missing publication ownership fields")
        except (ValueError, TypeError) as exc:
            raise OSError("Invalid mesh publication ownership record") from exc
        token = data.get("token", "")
        if data.get("owner") != "pingbigaimesh" or not re.fullmatch(r"[a-f0-9]{32}", token):
            raise OSError("Invalid mesh publication ownership record")
        temporary, destination = Path(data["path"]), Path(data["destination"])
        if (manifest.name != "publish-" + token + ".json" or
            temporary.name != ".pingbigaimesh-" + token + ".tmp" or
            temporary.parent.resolve() != destination.parent.resolve() or
            destination.suffix.lower() != ".hm" or temporary.is_symlink()):
            raise OSError("Refusing to delete an unowned publication file")
        temporary.unlink(missing_ok=True)
        manifest.unlink()


def publish_mesh(source, destination, *, in_place=False, expected_input_sha256=None,
                 expected_mesh_sha256=None, job_directory=None, cancelled=lambda: False):
    """Publish one accepted HM, optionally replacing the byte-verified input."""
    source, destination = Path(source), Path(destination)
    if source.suffix.lower() != ".hm" or not source.is_file() or not source.stat().st_size:
        raise ValueError("Accepted source must be a nonempty HM")
    if destination.suffix.lower() != ".hm" or not destination.parent.is_dir() or destination.is_symlink():
        raise ValueError("Mesh destination must be a regular HM path in an existing directory")
    if cancelled():
        raise InterruptedError("Cancelled before mesh publication")
    mesh_sha = sha256(source)
    if expected_mesh_sha256 and mesh_sha != expected_mesh_sha256:
        raise ValueError("Accepted mesh changed before publication")
    if in_place:
        if not expected_input_sha256 or not destination.is_file():
            raise ValueError("In-place publication requires the existing input HM and its SHA-256")
        current = sha256(destination)
        if current == mesh_sha:
            return mesh_sha
        if current != expected_input_sha256:
            raise ValueError("Input HM changed; refusing in-place overwrite")
    elif destination.exists():
        raise FileExistsError(f"Refusing to overwrite existing output: {destination}")
    token = uuid.uuid4().hex
    temporary = destination.parent / (".pingbigaimesh-" + token + ".tmp")
    manifest = _register(job_directory, token, temporary, destination, mesh_sha, expected_input_sha256)
    created = False
    try:
        with temporary.open("xb") as target, source.open("rb") as model:
            created = True
            shutil.copyfileobj(model, target)
            target.flush()
            os.fsync(target.fileno())
        if sha256(temporary) != mesh_sha or sha256(source) != mesh_sha:
            raise ValueError("Accepted mesh changed while publishing")
        if cancelled():
            raise InterruptedError("Cancelled before mesh commit")
        if in_place:
            if sha256(destination) != expected_input_sha256:
                raise ValueError("Input HM changed before commit; overwrite refused")
            os.replace(temporary, destination)
        elif os.name == "nt":
            os.rename(temporary, destination)
        else:
            os.link(temporary, destination)
        return mesh_sha
    finally:
        temporary_removed = not created
        if created:
            try:
                temporary.unlink(missing_ok=True)
                temporary_removed = True
            except OSError:
                pass
        if manifest is not None and temporary_removed:
            with suppress(OSError):
                manifest.unlink(missing_ok=True)


def model_input(path, error=ValueError):
    source = Path(path).expanduser().resolve(strict=True)
    if not source.is_file() or source.suffix.lower() not in {".hm", ".stp", ".step"} or not source.stat().st_size:
        raise error("input_path must be a nonempty HM or STP/STEP file")
    return source


def model_output(source, requested=None, error=ValueError):
    if source.suffix.lower() == ".hm":
        if requested is not None and Path(requested).expanduser().resolve() != source:
            raise error("HM input is committed in place; output_path must be omitted or equal to the input")
        return source
    destination = source.with_name(source.stem + "-mesh.hm")
    if requested is not None:
        candidate = Path(requested).expanduser().resolve()
        if candidate.name != destination.name:
            raise error("STP output must be named <input stem>-mesh.hm")
        destination = candidate
    if not destination.parent.is_dir() or destination.exists() or destination.is_symlink():
        raise error("STP output must be a new HM in an existing directory")
    return destination


def input_contract(source):
    return {"input_format": source.suffix.lower(), "in_place_hm": source.suffix.lower() == ".hm"}


def model_delivery(result, plan, directory=None, allow_partial=False):
    from .delivery import _latest_trusted_model, scrub, clear_final_publication
    result = scrub(result)
    result.pop("delivery_error", None)
    if not (result.get("success") is True and result.get("status") == "completed"):
        clear_final_publication(directory)
    source = Path(plan["input_path"])
    destination = plan.get("output_path") or plan.get("output_hm_path")
    output = result.get("output_path") or result.get("output_hm_path")
    valid = bool(output and Path(output).suffix.lower() == ".hm" and Path(output).is_file() and
                 not Path(output).is_symlink() and Path(output).stat().st_size)
    if valid and result.get("output_sha256"):
        valid = sha256(output) == result["output_sha256"]
    acceptance_failed = bool(destination and result.get("operation") != "inspect" and
        (result.get("validation_status") != "passed" or result.get("validation_passed") is not True))
    if result.get("success") is True and result.get("status") == "completed":
        if destination and (not valid or output != destination or acceptance_failed):
            result.update(success=False, status="failed", error_code="DELIVERY_VALIDATION_FAILED")
        else:
            result["returned_files"] = [output] if output else []
            if output:
                result["output_sha256"] = sha256(output)
            if plan.get("in_place_hm") and output:
                result.update(input_sha256_before=plan.get("input_sha256"), input_sha256_after=sha256(source),
                              input_modified=sha256(source) != plan.get("input_sha256"))
            return result
    cancelled = result.get("status") == "cancelled"
    trusted = None if cancelled else _latest_trusted_model(directory)
    delivered = False
    previous = result.get("fallback_path")
    if not cancelled and trusted is None and result.get("fallback_available") and previous and Path(previous).is_file():
        if result.get("fallback_source") in {"accepted_stage", "validated_partial"} and sha256(previous) == result.get("fallback_sha256"):
            trusted = Path(previous), result["fallback_sha256"], result.get("fallback_stage", "accepted_stage")
            delivered = True
    if not cancelled and trusted is None and allow_partial and valid and result.get("validation_passed") is True:
        trusted = Path(output), sha256(output), "validated_partial"
    for key in ("output_path", "output_hm_path"):
        value = result.pop(key, None)
        if value and value == destination and Path(value) != source and Path(value).is_file():
            if result.get("output_sha256") == sha256(value) and (trusted is None or sha256(value) != trusted[1]):
                candidate = Path(value).resolve()
                if directory is not None and candidate.is_relative_to(Path(directory).resolve()):
                    Path(value).unlink()
    result.pop("output_sha256", None)
    result.update(success=False, fallback=True, returned_files=[])
    result.setdefault("failure_stage", result.get("stage") or "execution")
    if result.get("status") not in {"failed", "partial", "cancelled", "interrupted"}:
        result["status"] = "failed"
    try:
        if trusted:
            model, expected, stage = trusted
            returned = Path(previous) if delivered else Path(destination or source)
            if not delivered:
                publish_mesh(model, returned, in_place=bool(plan.get("in_place_hm")),
                             expected_input_sha256=plan.get("input_sha256"), expected_mesh_sha256=expected,
                             job_directory=directory)
            origin = "validated_partial" if stage == "validated_partial" else "accepted_stage"
        elif source.suffix.lower() == ".hm" and source.is_file() and sha256(source) == plan.get("input_sha256"):
            returned, expected, stage, origin = source, sha256(source), "input", "input"
        else:
            result.update(fallback_available=False, fallback_path=None, fallback_sha256=None,
                          no_accepted_mesh=True, returned_files=[])
            result["intermediate_files"] = "cleanup_required" if result.get("cleanup_required") else result.get("intermediate_files", "cleanup_pending")
            return result
        result.update(fallback_available=True, fallback_path=str(returned), fallback_sha256=expected,
                      fallback_stage=stage, fallback_source=origin, returned_files=[str(returned)])
    except (OSError, ValueError) as exc:
        result.update(status="failed", failure_stage="delivery", delivery_error=str(exc),
                      fallback_available=False, fallback_path=None, fallback_sha256=None, cleanup_required=True)
        if source.suffix.lower() == ".hm" and source.is_file() and sha256(source) == plan.get("input_sha256"):
            result.update(fallback_available=True, fallback_path=str(source), fallback_sha256=sha256(source),
                          fallback_source="input", fallback_stage="input", returned_files=[str(source)])
    result["intermediate_files"] = "cleanup_required" if result.get("cleanup_required") else result.get("intermediate_files", "cleanup_pending")
    return result
