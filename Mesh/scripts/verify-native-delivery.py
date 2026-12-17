"""Opt-in disposable fixture checks for three domain mesh packages, not production models."""
import argparse
import importlib
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = {
    "EnvelopeMesh": ("envelopemesh", "ENV_A", "4 0 0 0 3 0 0 0 2"),
    "FPCMesh": ("fpcmesh", "FPC_A", "4 0 0 0 3 0 0 0 0.2"),
    "ScrewMesh": ("screwmesh", "SCREW_A", None),
}
for project in CASES:
    sys.path.insert(0, str(ROOT / project / "src"))
from envelopemesh.executor import native_environment
from envelopemesh.util import hidden_process, tcl_literal


def verify(hypermesh, workspace, projects=None):
    hypermesh = Path(hypermesh)
    records = {}
    with tempfile.TemporaryDirectory(prefix="domain-native-", dir=workspace) as folder:
        for project, (package, name, block) in CASES.items():
            if projects is not None and project not in projects:
                continue
            home = Path(folder) / project
            home.mkdir()
            source, script = home / "input.hm", home / "fixture.tcl"
            body = '*templatefileset [file join [hm_info -appinfo SPECIFIEDPATH TEMPLATES_DIR] feoutput abaqus explicit]\n'
            body += '*createentity comps name=' + name + '\n*currentcollector components ' + name + '\n'
            if block:
                body += '*solidblock 0 0 0 ' + block + '\n'
            else:
                body += '''foreach circle {{0 0.6} {3 0.6} {3 1.4} {4 1.4}} {
    lassign $circle z radius
    *createnode 0 0 $z 0 0 0
    set center [hm_latestentityid nodes]
    *createlist nodes 1 $center
    *createvector 1 0 0 1
    *createcirclefromcenterradius 1 1 $radius 360 0
    set edge [hm_latestentityid lines]
    *createmark lines 1 $edge
    *surfacesplineonlinesloop 1 0 0 1
}
'''
            body += 'hm_answernext yes\n*writefile ' + tcl_literal(source.as_posix()) + ' 1\n'
            script.write_text('if {[catch {\n' + body + '} msg opts]} {puts $msg; puts [dict get $opts -errorinfo]}\n*quit 1\n', encoding="ascii")
            done = subprocess.run([str(hypermesh), "-tcl", str(script)], cwd=home,
                env=native_environment(hypermesh, home), capture_output=True, timeout=120, **hidden_process())
            if not source.is_file():
                records[project] = {"verified": False, "fixture_error": (done.stdout + done.stderr).decode("gbk", errors="replace")[-4000:]}
                print(json.dumps({project: records[project]}, ensure_ascii=True), flush=True)
                continue
            api = importlib.import_module(package + ".api").API(home)
            api.config = type(api.config)(**{**api.config.dump(), "hypermesh_path": str(hypermesh), "timeout_seconds": 180})
            digest = importlib.import_module(package + ".core").digest
            original = digest(source)

            def wait(submitted):
                if submitted.get("status") != "queued":
                    return submitted
                job_id = submitted["job_id"]
                directory = Path(api.store.get(job_id)["request"]["job_directory"])
                deadline = time.monotonic() + 240
                while time.monotonic() < deadline:
                    state = api.call(package + "_job_status", {"job_id": job_id})
                    if state.get("status") in {"completed", "partial", "failed", "cancelled", "interrupted"}:
                        result = api.call(package + "_job_result", {"job_id": job_id})["result"]
                        assert result["intermediate_files"] == "cleaned" and not directory.exists(), result
                        return result
                    time.sleep(0.2)
                api.call(package + "_cancel_job", {"job_id": job_id})
                importlib.import_module(package + ".executor").recover_native(directory)
                raise TimeoutError("Native acceptance deadline; owned processes recovered")

            inspect_args = {"input_path": str(source), "component_names": [name]}
            inspected = wait(api.call(package + "_inspect", inspect_args))
            values = {"input_path": str(source), "output_path": str(home / "mesh.hm")}
            target = "screw_component_names" if project == "ScrewMesh" else "component_names"
            values[target] = [name]
            planned = api.call(package + "_plan", values)
            result = wait(api.call(package + "_run", {"plan": planned.get("plan", {}), "confirmed": True}))
            if not result.get("success"):
                assert result.get("fallback_path") == str(source) and result.get("fallback_sha256") == original, result
            assert digest(source) == original
            records[project] = {"verified": result.get("success") is True and result.get("validation_passed") is True,
                "inspection_passed": inspected.get("success"), "status": result.get("status"),
                "validation_passed": result.get("validation_passed"), "intermediate_files": result.get("intermediate_files"),
                "source_unchanged": True, "error_code": result.get("error_code"), "error": result.get("error")}
            print(json.dumps({project: records[project]}, ensure_ascii=True), flush=True)
    return {"verified": all(record.get("verified") for record in records.values()),
            "projects": records, "fixtures_removed": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--hypermesh-path", required=True)
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--projects", choices=list(CASES), nargs="+")
    args = parser.parse_args()
    result = verify(args.hypermesh_path, args.workspace, args.projects)
    print(json.dumps(result, ensure_ascii=True))
    raise SystemExit(not result["verified"])
