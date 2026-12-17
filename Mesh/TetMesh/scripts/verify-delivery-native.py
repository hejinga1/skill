"""Opt-in native STP/HM, default-auto-optimize and terminal-cleanup acceptance."""
import argparse
import json
import runpy
import subprocess
import tempfile
import time
from pathlib import Path

from tet_mesh_opt.api import API
from tet_mesh_opt.config import Config
from tet_mesh_opt.executor import native_environment, recover_native
from tet_mesh_opt.util import digest, hex_literal, hidden_process


def verify(hypermesh, simlab, workspace):
    hypermesh, simlab = Path(hypermesh), Path(simlab)
    assert hypermesh.name.lower() == "hmbatch.exe", "GUI launcher is not allowed"
    with tempfile.TemporaryDirectory(prefix="tet-native-", dir=workspace) as folder:
        root = Path(folder)
        hm_dir, stp_dir = root / "hm", root / "stp"
        hm_dir.mkdir(); stp_dir.mkdir()
        model, stp = hm_dir / "fixture.hm", stp_dir / "fixture.stp"
        with tempfile.TemporaryDirectory(prefix="seed-", dir=root) as seed:
            script = Path(seed) / "fixture.tcl"
            text = "set target " + hex_literal(model.as_posix()) + "\n"
            text += '''if {[catch {
*templatefileset [file join [hm_info -appinfo SPECIFIEDPATH TEMPLATES_DIR] feoutput abaqus explicit]
*createentity comps name=cube
*currentcollector components cube
*solidblock 0 0 0 3 0 0 0 2 0 0 0 1
hm_answernext yes
*writefile $target 1
} error options]} {puts $error; puts [dict get $options -errorinfo]}
*quit 1
'''
            script.write_text(text, encoding="ascii")
            done = subprocess.run([str(hypermesh), "-tcl", str(script)], cwd=seed,
                env=native_environment(hypermesh, Path(seed), str(simlab)), capture_output=True, timeout=120, **hidden_process())
            if done.returncode or not model.is_file():
                raise RuntimeError((done.stdout + done.stderr).decode("gbk", errors="replace")[-6000:])
        make_box = runpy.run_path(str(Path(__file__).with_name("make-verification-model.py")))["make_box"]
        make_box(stp)
        original, original_bytes, stp_sha = digest(model), model.read_bytes(), digest(stp)
        api = API(root)
        api.config = Config(**{**api.config.dump(), "hypermesh_path": str(hypermesh), "simlab_path": str(simlab),
                              "timeout_seconds": 240, "simlab_timeout_seconds": 90, "cancel_grace_seconds": 15})
        records = {}

        def run(label, tool, values, cancel=False):
            submitted = api.call(tool, values)
            if submitted.get("status") != "queued":
                raise RuntimeError(json.dumps(submitted, ensure_ascii=True))
            job_id = submitted["job_id"]
            directory = Path(api.store.get(job_id)["request"]["job_directory"])
            deadline = time.monotonic() + 360
            cancelled = False
            while time.monotonic() < deadline:
                status = api.call("tet_mesh_job_status", {"job_id": job_id})
                if cancel and not cancelled and list(directory.glob("*/native-process.json")):
                    api.call("tet_mesh_cancel_job", {"job_id": job_id})
                    cancelled = True
                if status.get("status") in {"completed", "partial", "failed", "interrupted", "cancelled"}:
                    result = api.call("tet_mesh_job_result", {"job_id": job_id})["result"]
                    records[label] = {key: result.get(key) for key in ("status", "validation_passed", "generation_status",
                        "optimization_status", "intermediate_files", "returned_files", "error_code", "error")}
                    records[label]["directory_removed"] = not directory.exists()
                    print(json.dumps({label: records[label]}, ensure_ascii=True), flush=True)
                    assert result["intermediate_files"] == "cleaned" and not directory.exists(), result
                    assert len(result["returned_files"]) <= 1 and not list(root.rglob(".tet-mesh-*.tmp")), result
                    return result
                time.sleep(0.2)
            api.call("tet_mesh_cancel_job", {"job_id": job_id})
            recover_native(directory)
            api.call("tet_mesh_job_result", {"job_id": job_id})
            raise TimeoutError("Native delivery acceptance deadline; owned processes recovered")

        inspected = run("inspect_hm", "tet_mesh_inspect", {"input_model_path": str(model)})
        assert inspected["success"] and digest(model) == original, inspected
        generated = run("generate_hm_default", "tet_mesh_generate", {"input_model_path": str(model),
            "component_ids": [1], "expected_model_sha256": original})
        assert generated["success"] and generated["optimization_status"] == "success", generated
        assert generated["returned_files"] == [str(model)] and digest(model) != original
        assert list(hm_dir.iterdir()) == [model]
        checked = run("check_hm", "tet_mesh_check", {"input_model_path": str(model),
            "component_ids": generated["native"]["effective_components"]})
        assert checked["success"], checked
        inspected_stp = run("inspect_stp", "tet_mesh_inspect", {"input_model_path": str(stp)})
        assert inspected_stp["success"] and list(stp_dir.iterdir()) == [stp], inspected_stp
        generated_stp = run("generate_stp_default", "tet_mesh_generate", {"input_model_path": str(stp),
            "component_ids": [1], "expected_model_sha256": stp_sha})
        output = stp_dir / "fixture-mesh.hm"
        assert generated_stp["success"] and generated_stp["optimization_status"] == "success", generated_stp
        assert generated_stp["returned_files"] == [str(output)] and digest(stp) == stp_sha
        assert set(stp_dir.iterdir()) == {stp, output}
        checked_stp = run("check_stp_mesh", "tet_mesh_check", {"input_model_path": str(output),
            "component_ids": generated_stp["native"]["effective_components"]})
        assert checked_stp["success"], checked_stp
        for extension, content in (("hm", original_bytes), ("stp", stp.read_bytes())):
            parent = root / ("failure-" + extension); parent.mkdir()
            bad = parent / ("selection." + extension); bad.write_bytes(content)
            failed = run("native_failure_" + extension, "tet_mesh_generate", {"input_model_path": str(bad), "component_ids": [999]})
            assert not failed["success"], failed
            assert bad.read_bytes() == content and list(parent.iterdir()) == [bad]
            assert failed["returned_files"] == ([str(bad)] if extension == "hm" else [])
        cancel_dir = root / "cancel"; cancel_dir.mkdir()
        cancelled_hm = cancel_dir / "fixture.hm"; cancelled_hm.write_bytes(original_bytes)
        cancelled = run("running_cancel", "tet_mesh_generate", {"input_model_path": str(cancelled_hm), "component_ids": [1]}, cancel=True)
        assert cancelled["status"] == "cancelled" and cancelled_hm.read_bytes() == original_bytes, cancelled
        assert list(cancel_dir.iterdir()) == [cancelled_hm]
        return {"verified": True, "cases": records, "hm_in_place": True, "stp_source_unchanged": True,
                "default_auto_optimize": True, "fixtures_removed_on_exit": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--hypermesh-path", required=True)
    parser.add_argument("--simlab-path", required=True)
    parser.add_argument("--workspace", required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.hypermesh_path, args.simlab_path, args.workspace), ensure_ascii=True))
