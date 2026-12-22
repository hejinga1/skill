"""Adapter to the bundled threebar-assistant; no raw shell or Tcl endpoint."""
import json
from pathlib import Path
from .safety import require, safe_path, sha


def record_result(store, operation, **kwargs):
    from .safety import canonical
    result = store.finish(operation["id"], **kwargs)
    report_dir = safe_path(store.root, store.root / "reports" / operation["case_id"] / operation["id"])
    try:
        report_dir.mkdir(parents=True, mode=0o700)
        (report_dir / "receipt.json").write_text(canonical(result), encoding="utf-8")
    except OSError:
        return {**result, "report_warning": "receipt-file-unavailable-operation-status-preserved"}
    # Only fixed native diagnostic names tied to this operation can be exported.
    def collect(value):
        if not isinstance(value, dict):
            return
        for key, child in value.items():
            if key.endswith("diagnostics_dir") and isinstance(child, str):
                directory = safe_path(store.root / "diagnostics", Path(child))
                for name in ("native.log", "stdout.log", "outcome.json"):
                    source = safe_path(directory, directory / name)
                    if source.is_file() and source.stat().st_size <= 16 * 1024 * 1024:
                        target = report_dir / (directory.name + "-" + name)
                        if not target.exists():
                            target.write_bytes(source.read_bytes())
            elif isinstance(child, dict):
                collect(child)
    try:
        collect(kwargs.get("result"))
    except Exception:
        result["report_warning"] = "diagnostic-copy-incomplete-check-cloud-state"
    return result


def run_once(store, backend):
    operation = store.claim()
    if operation is None:
        return {"state": "idle"}
    try:
        payload = json.loads(operation["payload"])
        plan, action = payload["plan"], operation["action"]
        case_dir = store.case_dir(operation["case_id"])
        require(Path(plan["output_dir"]).absolute() == case_dir, "invalid-output-root")
        safe_path(store.root, plan["input_path"])
        with store.db() as db:
            saved = db.execute("SELECT * FROM case_plan WHERE id=?", (operation["case_id"],)).fetchone()
            model = db.execute("SELECT * FROM model WHERE id=?", (saved["model_id"],)).fetchone()
        require(Path(plan["input_path"]).absolute() == store.model_path(model["id"], model["name"]), "invalid-model-path")
        require(plan["source_sha256"] == model["sha256"] and sha(plan["input_path"]) == model["sha256"], "model-changed-after-upload")
        require(json.loads(saved["plan"]) == plan and not saved["blocked"], "case-plan-changed")
        if action == "inspect":
            result = backend.inspect(plan)
        elif action == "classify":
            result = backend.classify_step(plan, confirmed=True, **payload["selection"])
        elif action == "execute":
            result = backend.execute(plan, confirmed=True)
            if result.get("status") != "passed" or result.get("check_passed") is not True:
                return record_result(store, operation, result=result, error="backend-validation-failed")
            require(Path(result.get("hm_path", "")).is_file(), "missing-hm-result")
            expected_dirs = set(plan["parameters"].get("export_directions", ["FRONT", "BACK"]))
            outputs = [Path(result["hm_path"])] + [Path(p) for p in result.get("inp_files", [])]
            require(len(outputs) == 1 + len(expected_dirs) and len(set(outputs)) == 1 + len(expected_dirs),
                    "expected-hm-and-planned-inp")
            require(outputs[0].suffix.lower() == ".hm", "invalid-hm-result")
            directions = {d for path in outputs[1:] for d in ("FRONT", "BACK") if "_" + d + "_" in path.stem.upper()}
            require(directions == expected_dirs, "missing-inp-direction")
            for path in outputs:
                safe_path(case_dir, path)
                require(path.is_file() and path.stat().st_size > 0, "missing-artifact")
            require(sha(outputs[0]) == result.get("hm_sha256"), "hm-checksum-mismatch")
            for path in outputs[1:]:
                require(path.suffix.lower() == ".inp" and sha(path) == result.get("inp_sha256", {}).get(str(path)), "inp-checksum-mismatch")
        else:
            raise ValueError("unsupported action")
        return record_result(store, operation, result=result,
                            updated_plan=result if action != "execute" else None)
    except Exception as error:
        # An unconfirmed native cleanup blocks ALL subsequent cases, not just this one.
        cleanup = bool(getattr(error, "cleanup_required", False))
        diagnostics = getattr(error, "diagnostics_dir", None)
        return record_result(store, operation, result={"diagnostics_dir": str(diagnostics)} if diagnostics else None,
                            error="native-cleanup-unconfirmed" if cleanup else "backend-operation-failed-check-cloud-logs",
                            cleanup_required=cleanup)


def artifact_path(store, case_id, name):
    from .safety import uid
    uid(case_id)
    require(isinstance(name, str) and len(name) <= 200 and "\\" not in name, "invalid-artifact-name")
    if name.startswith("reports/"):
        root = safe_path(store.root, store.root / "reports" / case_id)
        return safe_path(root, root / name[len("reports/"):])
    root = store.case_dir(case_id)
    return safe_path(root, root / name)


def artifact_manifest(store, case_id):
    rows = []
    for prefix, root in (("", store.case_dir(case_id)), ("reports/", store.root / "reports" / case_id)):
        safe_path(store.root, root)
        if root.is_dir():
            for path in sorted(root.rglob("*")):
                safe_path(root, path)
                if path.is_file() and path.suffix.lower() in (".hm", ".inp", ".json", ".log", ".txt"):
                    relative = prefix + path.relative_to(root).as_posix()
                    rows.append({"name": relative, "size": path.stat().st_size, "sha256": sha(path)})
                    require(len(rows) <= 300, "artifact-count-limit")
    return {"case_id": case_id, "artifacts": rows, "solver_ready": False}
