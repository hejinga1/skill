"""Public API native probe on a newly generated thin-solid fixture."""
import argparse
import json
import subprocess
import time
import uuid
from pathlib import Path

from pingbigaimesh.api import API
from pingbigaimesh.runtime import Config, atomic_json, native_environment, process_options, tcl_literal


def wait(api, reply, expect_success=True):
    if not reply.get("success") or reply.get("status") != "queued":
        raise RuntimeError(reply)
    job_id = reply["job_id"]; deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        status = api.call("pingbigaimesh_job_status", {"job_id": job_id})
        if status.get("status") in {"completed", "failed", "cancelled", "interrupted"}:
            result = api.call("pingbigaimesh_job_result", {"job_id": job_id})["result"]
            if expect_success and not result.get("success"):
                raise RuntimeError(json.dumps({"result": result, "logs": api.call("pingbigaimesh_job_log", {"job_id": job_id})}, ensure_ascii=False))
            return result
        time.sleep(0.2)
    api.call("pingbigaimesh_cancel_job", {"job_id": job_id})
    raise TimeoutError("Native verification deadline")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hypermesh-path", required=True)
    parser.add_argument("--workspace", required=True)
    args = parser.parse_args()
    parent = Path(args.workspace).resolve()
    if not parent.is_dir():
        raise SystemExit("Verification parent must exist")
    folder = parent / ("pingbigaimesh-native-" + uuid.uuid4().hex[:10]); folder.mkdir()
    host = Path(args.hypermesh_path).resolve()
    cfg = Config(str(folder), str(folder / "config.toml"), str(folder / "runtime"), str(host), 300, 300)
    model, script = folder / "fixture.hm", folder / "fixture.tcl"
    old_model = folder / "old-solder.hm"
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
puts FIXTURE_CREATED
'''
    script.write_text("set ::fixture " + tcl_literal(str(model)) + "\nset ::old_fixture " + tcl_literal(str(old_model)) + "\nif {[catch {\n" + body +
                      "\n} msg opts]} {puts $msg; puts [dict get $opts -errorinfo]}\n*quit 1\n", encoding="ascii")
    done = subprocess.run([str(host), "-tcl", str(script)], cwd=folder, env=native_environment(host, folder), capture_output=True, timeout=180, **process_options())
    (folder / "fixture.log").write_bytes(done.stdout + done.stderr)
    if not model.is_file():
        raise RuntimeError(f"Fixture failed: {folder / 'fixture.log'}")
    api = API.__new__(API); api.config = cfg
    records = {}
    def run(label, stage, source, output, side="FRONT", **extra):
        planned = api.call("pingbigaimesh_plan", {"input_path": str(source), "output_path": str(output),
                           "component_names": ["SHIELD"], "stage": stage, "side": side, **extra})
        if not planned.get("success"):
            raise RuntimeError(planned)
        result = wait(api, api.call("pingbigaimesh_run", {"plan": planned["plan"], "confirmed": True}))
        records[label] = result
        atomic_json(folder / "native-verification.json", {"software": str(host), "fixture": str(model), "results": records})
        return Path(result["output_path"])
    records["inspect"] = wait(api, api.call("pingbigaimesh_inspect", {"input_path": str(model)}))
    full = run("auto_front", "auto", model, folder / "front.hm")
    run("auto_back", "auto", model, folder / "back.hm", "BACK")
    source = run("surface", "surface", model, folder / "source.hm")
    run("volume", "volume", source, folder / "volume.hm")
    records["check"] = wait(api, api.call("pingbigaimesh_check", {"input_path": str(full)}))
    run("replace_solder", "auto", old_model, folder / "replaced.hm", replace_solder=True)
    planned = api.call("pingbigaimesh_plan", {"input_path": str(model), "output_path": str(folder / "retry.hm"), "component_names": ["SHIELD"]})
    queued = api.call("pingbigaimesh_run", {"plan": planned["plan"], "confirmed": True})
    assert api.call("pingbigaimesh_cancel_job", {"job_id": queued["job_id"]})["cancel_requested"]
    cancelled = wait(api, queued, expect_success=False)
    assert cancelled["status"] == "cancelled" and not (folder / "retry.hm").exists()
    records["cancel"] = cancelled
    records["retry"] = wait(api, api.call("pingbigaimesh_retry_job", {"job_id": queued["job_id"], "confirmed": True}))
    atomic_json(folder / "native-verification.json", {"software": str(host), "fixture": str(model), "results": records})
    print(json.dumps({"verified": True, "record": str(folder / "native-verification.json"), "stages": list(records)}))


if __name__ == "__main__":
    main()
