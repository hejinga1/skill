"""Opt-in native acceptance on a verification model, never on a user production model."""
import argparse
import json
import sys
import time
from pathlib import Path

from tet_mesh_opt.api import API
from tet_mesh_opt.store import TERMINAL
from tet_mesh_opt.util import digest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture", required=True)
    parser.add_argument("--hypermesh-path", required=True)
    parser.add_argument("--simlab-path", required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    api = API(root)
    records = {}
    report = root / ".runtime/verification/native-verification.json"
    def save():
        report.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    def wait(name, submitted):
        if not submitted.get("success"):
            raise RuntimeError(submitted)
        print(f"{name}: queued {submitted['job_id']}", flush=True)
        deadline = time.monotonic() + 300
        while True:
            response = api.call("tet_mesh_job_result", {"job_id": submitted["job_id"]})
            if response["status"] in TERMINAL:
                result = response.get("result") or response
                records[name] = result
                save()
                print(f"{name}: {result['status']}", flush=True)
                return result
            if time.monotonic() > deadline:
                api.call("tet_mesh_cancel_job", {"job_id": submitted["job_id"]})
                raise TimeoutError(name)
            time.sleep(0.5)
    def run(name, tool, values):
        result = wait(name, api.call(tool, values))
        if not result.get("success") or result.get("validation_status") != "passed":
            raise RuntimeError(f"{name} failed: {result.get('error')} (see {report})")
        return result
    readonly = {"hypermesh_path": args.hypermesh_path}
    meshing = {**readonly, "simlab_path": args.simlab_path, "simlab_timeout_seconds": 90}
    source = str(Path(args.fixture).resolve())
    original_sha = digest(source)
    missing = api.call("tet_mesh_generate", {**readonly, "input_model_path": source, "component_ids": [1]})
    assert missing["status"] == "needs_configuration" and missing["error_code"] == "SIMLAB_PATH_NOT_CONFIGURED", missing
    records["missing_simlab"] = missing
    inspected = run("inspect", "tet_mesh_inspect", {**readonly, "input_model_path": source})
    assert len(inspected["native"]["components"]) == 2
    generated = run("generate_auto_optimize", "tet_mesh_generate", {**meshing,
        "input_model_path": source, "component_ids": [1], "expected_model_sha256": original_sha})
    assert generated["generation_status"] == "success" and generated["optimization_status"] == "success"
    mapping = generated["native"]["optimization"][0]
    assert mapping["output_name"] == "opt_cube_1", mapping
    assert generated["native"]["preservation_passed"] and not generated["solver_ready"]
    run("quality_check", "tet_mesh_check", {**readonly, "input_model_path": generated["output_hm_path"],
        "component_ids": generated["native"]["effective_components"], "expected_model_sha256": generated["output_sha256"]})
    optimized = run("standalone_optimize", "tet_mesh_optimize", {**meshing,
        "input_model_path": generated["output_hm_path"], "component_ids": [1], "expected_model_sha256": generated["output_sha256"]})
    assert optimized["native"]["optimization"][0]["output_name"] == "opt_cube_2"
    run("corner_preview", "tet_mesh_preview_corners", {**readonly, "input_model_path": source, "component_ids": [1]})
    run("corner_generate", "tet_mesh_generate", {**meshing, "input_model_path": source,
        "component_ids": [1], "refine_corners": True, "auto_optimize": False})
    cancelled = api.call("tet_mesh_generate", {**meshing, "input_model_path": source, "component_ids": [1]})
    job_dir = Path(api.store.get(cancelled["job_id"])["request"]["job_directory"])
    deadline = time.monotonic() + 10
    while not (job_dir / "n/native-process.json").exists() and time.monotonic() < deadline:
        time.sleep(0.1)
    api.call("tet_mesh_cancel_job", {"job_id": cancelled["job_id"]})
    result = wait("native_cancel", cancelled)
    assert result["status"] == "cancelled", result
    assert digest(source) == original_sha
    records["source_unchanged"] = True
    save()
    print(json.dumps({"native_cases": list(records), "report": str(report)}, ensure_ascii=False))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
