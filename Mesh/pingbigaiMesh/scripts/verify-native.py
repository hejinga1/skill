"""Public API native acceptance on disposable thin-solid fixtures."""
import argparse
import atexit
import hashlib
import json
import shutil
import subprocess
import time
import uuid
from pathlib import Path

from pingbigaimesh.api import API
from pingbigaimesh.runtime import Config, atomic_json, native_environment, process_options, tcl_literal


def sha256(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def wait(api, reply, expect_success=True):
    if not reply.get("success") or reply.get("status") != "queued":
        raise RuntimeError(reply)
    job_id = reply["job_id"]
    deadline = time.monotonic() + 900
    while time.monotonic() < deadline:
        status = api.call("pingbigaimesh_job_status", {"job_id": job_id})
        if status.get("status") in {"completed", "failed", "cancelled", "interrupted", "partial"}:
            result = api.call("pingbigaimesh_job_result", {"job_id": job_id})["result"]
            if expect_success and not result.get("success"):
                raise RuntimeError(json.dumps({"result": result, "logs": api.call("pingbigaimesh_job_log", {"job_id": job_id})}, ensure_ascii=False))
            return result
        time.sleep(0.2)
    api.call("pingbigaimesh_cancel_job", {"job_id": job_id})
    raise TimeoutError("Native verification deadline")


def assert_single_result(result, expected):
    assert result["returned_files"] == [str(expected)], result.get("returned_files")
    assert expected.is_file() and expected.stat().st_size
    assert not list(expected.parent.glob("*-fallback-*.hm"))
    return sha256(expected)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hypermesh-path", required=True)
    parser.add_argument("--workspace", required=True)
    args = parser.parse_args()
    parent = Path(args.workspace).resolve()
    if not parent.is_dir():
        raise SystemExit("Verification parent must exist")
    folder = parent / ("pingbigaimesh-native-" + uuid.uuid4().hex[:10])
    folder.mkdir()
    atexit.register(lambda: shutil.rmtree(folder, ignore_errors=True))
    host = Path(args.hypermesh_path).resolve()
    if host.name.lower() != "hmbatch.exe":
        raise SystemExit("Only hmbatch.exe is allowed")
    cfg = Config(str(folder), str(folder / "config.toml"), str(folder / "runtime"), str(host), 900, 900)
    model, old_model = folder / "fixture.hm", folder / "old-solder.hm"
    step = folder / "fixture.stp"
    script = folder / "fixture.tcl"
    body = r'''
*createentity comps name=SHIELD
*currentcollector components SHIELD
*solidblock 0 0 0 4 0 0 0 3 0 0 0 0.2
hm_answernext yes; *writefile $::fixture 1
*createentity comps name=SHIELD-CJ-R-SAC305
*currentcollector components SHIELD-CJ-R-SAC305
set oldNodes {}
foreach p {{0.2 0.2 -0.1} {0.5 0.2 -0.1} {0.5 0.5 -0.1} {0.2 0.5 -0.1} {0.2 0.2 -0.05} {0.5 0.2 -0.05} {0.5 0.5 -0.05} {0.2 0.5 -0.05}} {
    *createnode {*}$p 0 0 0; lappend oldNodes [hm_latestentityid nodes]
}
*createlist nodes 1 {*}$oldNodes; *createelement 208 1 1 0
hm_answernext yes; *writefile $::old_fixture 1
*createmark comps 1 "by name" SHIELD
*isolateonlyentity comps 1
*geomexport "step_ct" $::step_fixture "AssemblyMode=Parts" "Export=Displayed" "GeometryMode=Standard" "LayerMode=None" "NameFromRepresentation=off" "OptimizeForCAD=on" "SourceUnits=MMKS (mm kg N s)" "TargetUnits=Millimeters" "TopologyMode=Solid/Shell" "Version=AP214" "WriteMetaDataAsName=TAG" "WriteNameFrom=Metadata"
puts FIXTURE_CREATED
'''
    script.write_text("set ::fixture " + tcl_literal(str(model)) + "\nset ::old_fixture " + tcl_literal(str(old_model)) +
                      "\nset ::step_fixture " + tcl_literal(str(step)) + "\nif {[catch {\n" + body +
                      "\n} msg opts]} {puts $msg; puts [dict get $opts -errorinfo]; exit 1}\n*quit 1\n", encoding="ascii")
    done = subprocess.run([str(host), "-tcl", str(script)], cwd=folder, env=native_environment(host, folder),
                          capture_output=True, timeout=300, **process_options())
    (folder / "fixture.log").write_bytes(done.stdout + done.stderr)
    if done.returncode or not model.is_file() or not old_model.is_file() or not step.is_file():
        raise RuntimeError(f"Fixture failed: {folder / 'fixture.log'}")
    api = API.__new__(API)
    api.config = cfg
    records = {}

    def plan(source, stage="auto", side="FRONT", selector=None, **extra):
        arguments = {"input_path": str(source), "stage": stage, "side": side, **extra}
        arguments.update(selector or {"component_names": ["SHIELD"]})
        reply = api.call("pingbigaimesh_plan", arguments)
        if not reply.get("success"):
            raise RuntimeError(reply)
        return reply["plan"]

    def run(label, source, stage="auto", side="FRONT", selector=None, **extra):
        planned = plan(source, stage, side, selector, **extra)
        result = wait(api, api.call("pingbigaimesh_run", {"plan": planned, "confirmed": True}))
        records[label] = result
        atomic_json(folder / "native-verification.json", {"software": str(host), "results": records})
        return Path(result["output_path"]), result

    records["inspect_stp"] = wait(api, api.call("pingbigaimesh_inspect", {"input_path": str(step), "component_names": ["Model"]}))
    step_output, step_result = run("step_auto", step, selector={"solid_ids": [1]})
    assert step_output == folder / "fixture-mesh.hm"
    assert_single_result(step_result, step_output)
    records["check_step"] = wait(api, api.call("pingbigaimesh_check", {"input_path": str(step_output)}))

    hm_source = folder / "hm-input.hm"
    shutil.copy2(model, hm_source)
    original_sha = sha256(hm_source)
    hm_output, hm_result = run("hm_in_place", hm_source)
    assert hm_output == hm_source and sha256(hm_source) != original_sha
    assert hm_result["input_sha256_before"] == original_sha
    assert hm_result["input_sha256_after"] == sha256(hm_source)
    assert_single_result(hm_result, hm_source)

    front_source = folder / "front-input.hm"
    back_source = folder / "back-input.hm"
    shutil.copy2(model, front_source)
    shutil.copy2(model, back_source)
    run("auto_front", front_source)
    run("auto_back", back_source, side="BACK")

    surface_source = folder / "surface-input.hm"
    shutil.copy2(model, surface_source)
    surface_output, _ = run("surface", surface_source, stage="surface")
    volume_output, _ = run("volume", surface_output, stage="volume")
    assert surface_output == surface_source and volume_output == surface_source

    replace_source = folder / "replace-input.hm"
    shutil.copy2(old_model, replace_source)
    run("replace_solder", replace_source, replace_solder=True)

    retry_source = folder / "retry-input.hm"
    shutil.copy2(model, retry_source)
    retry_sha = sha256(retry_source)
    planned = plan(retry_source)
    queued = api.call("pingbigaimesh_run", {"plan": planned, "confirmed": True})
    assert api.call("pingbigaimesh_cancel_job", {"job_id": queued["job_id"]})["cancel_requested"]
    cancelled = wait(api, queued, expect_success=False)
    assert cancelled["status"] == "cancelled" and sha256(retry_source) == retry_sha
    records["cancel"] = cancelled
    retried = wait(api, api.call("pingbigaimesh_retry_job", {"job_id": queued["job_id"], "confirmed": True}))
    assert retried["status"] == "completed" and sha256(retry_source) != retry_sha
    records["retry"] = retried

    runtime_files = [path for path in (folder / "runtime").rglob("*") if path.is_file()] if (folder / "runtime").exists() else []
    assert runtime_files == [], runtime_files
    atomic_json(folder / "native-verification.json", {"software": str(host), "verified": True, "results": records,
                                                       "runtime_files_after_terminal": runtime_files})
    print(json.dumps({"verified": True, "stages": list(records), "results": records,
                      "runtime_files_after_terminal": runtime_files}, ensure_ascii=False))


if __name__ == "__main__":
    main()
