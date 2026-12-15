"""Create disposable native fixtures and verify public PCB workflows end to end."""
import argparse
import json
import subprocess
import time
import uuid
from pathlib import Path

from pcbmesh.api import API
from pcbmesh.runtime import Config, RESOURCES, atomic_json, native_environment, process_options, tcl_literal


def wait(api, reply, expect_success=True):
    if not reply.get("success") or reply.get("status") != "queued":
        raise RuntimeError(reply)
    job_id = reply["job_id"]
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        status = api.call("pcbmesh_job_status", {"job_id": job_id})
        if status.get("status") in {"completed", "failed", "cancelled", "interrupted"}:
            result = api.call("pcbmesh_job_result", {"job_id": job_id})["result"]
            if expect_success and not result.get("success"):
                raise RuntimeError(json.dumps({"result": result, "status": status, "directory": api.store.get(job_id)["request"]["directory"],
                    "logs": api.call("pcbmesh_job_log", {"job_id": job_id})}, ensure_ascii=False))
            return result
        time.sleep(0.2)
    api.call("pcbmesh_cancel_job", {"job_id": job_id})
    raise TimeoutError("Native verification deadline")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hypermesh-path", required=True)
    parser.add_argument("--workspace", required=True, help="Existing disposable verification parent")
    args = parser.parse_args()
    parent = Path(args.workspace).resolve()
    if not parent.is_dir():
        raise SystemExit("Verification parent must exist")
    folder = parent / ("pcbmesh-native-" + uuid.uuid4().hex[:10]); folder.mkdir()
    host = Path(args.hypermesh_path).resolve()
    cfg = Config(str(folder), str(folder / "config.toml"), str(folder / "runtime"), str(host), 300, 300)
    model = folder / "fixture.hm"
    script = folder / "fixture.tcl"
    body = r'''
*templatefileset [file join [hm_info -appinfo SPECIFIEDPATH TEMPLATES_DIR] feoutput abaqus explicit]
*createentity comps name=PCB-R-PCB343
*currentcollector components PCB-R-PCB343
*solidblock 0 0 0 4 0 0 0 3 0 0 0 0.3
set centers {}
foreach z {0.3 0} {
  foreach x {1.4 2.0 2.6} {
    foreach y {1.3 1.7} {
        *createnode $x $y $z 0 0 0
        set id [hm_latestentityid nodes]; lappend centers $id
        *createlist nodes 1 $id; *createvector 1 0 0 1
        *createcirclefromcenterradius 1 1 0.12 360 0
    }
  }
}
*createmark nodes 1 {*}$centers; *makepreservednodes 1
*createentity comps name=U1-R-CHIP
*currentcollector components U1-R-CHIP
*solidblock 1 1 0.3 2 0 0 0 1 0 0 0 0.6
*createentity comps name=U2-I-CHIP
*currentcollector components U2-I-CHIP
*solidblock 1 1 -0.6 2 0 0 0 1 0 0 0 0.6
hm_answernext yes; *writefile $::fixture 1
puts FIXTURE_CREATED
'''
    script.write_text("set ::fixture " + tcl_literal(str(model)) + "\nif {[catch {\n" + body +
                      "\n} msg opts]} {puts $msg; puts [dict get $opts -errorinfo]}\n*quit 1\n", encoding="ascii")
    done = subprocess.run([str(host), "-tcl", str(script)], cwd=folder, env=native_environment(host, folder), capture_output=True, timeout=180, **process_options())
    (folder / "fixture.log").write_bytes(done.stdout + done.stderr)
    if not model.is_file():
        raise RuntimeError(f"Fixture failed: {folder / 'fixture.log'}")
    api = API.__new__(API); api.config = cfg
    rows = [{"component_name": "U1-R-CHIP", "direction": "TOP", "solder_height": 0.2, "solder_layers": 4}]
    records = {}
    def run(stage, source, output, label=None, **extra):
        planned = api.call("pcbmesh_plan", {"input_path": str(source), "output_path": str(output),
                           "pcb_component_name": "PCB-R-PCB343", "chips": rows, "stage": stage, **extra})
        if not planned.get("success"):
            raise RuntimeError(planned)
        result = wait(api, api.call("pcbmesh_run", {"plan": planned["plan"], "confirmed": True}))
        records[label or stage] = result
        atomic_json(folder / "native-verification.json", {"software": str(host), "fixture": str(model), "results": records})
        return Path(result["output_path"])
    def variant(source, destination, commands):
        path = destination.with_suffix(".tcl")
        text = "source -encoding utf-8 " + tcl_literal(str(RESOURCES / "driver.tcl")) + "\n::PCBMesh::Configure\n"
        text += "*readfile " + tcl_literal(str(source)) + " 0\n" + commands
        text += "\nhm_answernext yes; *writefile " + tcl_literal(str(destination)) + " 1\n"
        path.write_text("if {[catch {\n" + text + "} msg opts]} {puts $msg; puts [dict get $opts -errorinfo]}\n*quit 1\n", encoding="ascii")
        completed = subprocess.run([str(host), "-tcl", str(path)], cwd=folder, env=native_environment(host, folder),
                                   capture_output=True, timeout=180, **process_options())
        destination.with_suffix(".log").write_bytes(completed.stdout + completed.stderr)
        if not destination.is_file():
            raise RuntimeError(f"Variant fixture failed: {destination.with_suffix('.log')}")
        return destination
    records["inspect"] = wait(api, api.call("pcbmesh_inspect", {"input_path": str(model)}))
    full = run("all", model, folder / "all.hm")
    records["check"] = wait(api, api.call("pcbmesh_check", {"input_path": str(full)}))
    chips = run("chips", model, folder / "chips.hm")
    run("chips", full, folder / "reused.hm", label="reuse_existing_chip", reuse_chip_mesh=True)
    assert records["reuse_existing_chip"]["native"]["operations"][0]["body"] == "reused"
    run("all", full, folder / "replaced.hm", label="replace_existing_pcb", reuse_chip_mesh=True, replace_pcb_mesh=True)
    missing = variant(chips, folder / "missing-film.hm", r'''
foreach name {U1-M-CHIP-COAT U1-F0-HIS} {
    if {[::MeshBridge::Exists sets $name]} {
        set id [hm_getvalue sets name=$name dataname=id]
        *createmark sets 1 $id; *deletemark sets 1
    }
}
*createmark comps 1 [::MeshBridge::FindComp U1-M-CHIP]; *deletemark comps 1
''')
    run("chips", missing, folder / "restored-film.hm", label="film_from_existing_body", reuse_chip_mesh=True)
    assert records["film_from_existing_body"]["native"]["operations"][0]["film"] == "created"
    extra = variant(chips, folder / "extra-material.hm", r'''
foreach name {U1-SOLDER-R-SAC387 U10-SOLDER-R-SAC305} {
    *createentity comps name=$name; *currentcollector components $name
    set ns {}
    foreach p {{5 0 0} {6 0 0} {6 1 0} {5 1 0} {5 0 1} {6 0 1} {6 1 1} {5 1 1}} {
        *createnode {*}$p 0 0 0; lappend ns [hm_latestentityid nodes]
    }
    *createlist nodes 1 {*}$ns; *createelement 208 1 1 0
}
''')
    cleaned = run("delete_chip_mesh", extra, folder / "kept-collectors.hm", label="cleanup_all_materials")
    run("chips", cleaned, folder / "regenerated.hm", label="regenerate_retained_collectors")
    boardInfo = next(c for c in records["inspect"]["inspection"]["components"] if c["name"] == "PCB-R-PCB343")
    moved = variant(model, folder / "pad-collector.hm", "*createentity comps name=PAD_CURVES\n*createmark lines 1 " +
                    " ".join(str(i) for i in boardInfo["free_line_ids"]) + "\n*movemark lines 1 PAD_CURVES\n")
    run("chips", moved, folder / "external-pads.hm", label="additional_pad_collector", pad_component_names=["PAD_CURVES"])
    foreign = variant(full, folder / "foreign-reference.hm", r'''
set id [lindex [::MeshBridge::CompIds elems [::MeshBridge::FindComp PCB-R-PCB343]] 0]
*createentity sets cardimage=ELSET includeid=0 name=USER_PROTECTED
set setId [hm_getvalue sets name=USER_PROTECTED dataname=id]
*setvalue sets id=$setId [format {ids={elems %s}} $id]
''')
    planned = api.call("pcbmesh_plan", {"input_path": str(foreign), "output_path": str(folder / "blocked.hm"),
        "pcb_component_name": "PCB-R-PCB343", "chips": rows, "stage": "all", "reuse_chip_mesh": True, "replace_pcb_mesh": True})
    blocked = wait(api, api.call("pcbmesh_run", {"plan": planned["plan"], "confirmed": True}), expect_success=False)
    assert not blocked["success"] and not (folder / "blocked.hm").exists()
    records["foreign_reference_refused"] = blocked
    run("board", chips, folder / "board-only.hm", label="board_from_chips")
    run("chips", model, folder / "bottom.hm", label="chips_bottom", chips=[
        {"component_name": "U2-I-CHIP", "direction": "BOTTOM", "solder_height": 0.2, "solder_layers": 4}])
    split = run("split", chips, folder / "split.hm")
    surface = run("surface", split, folder / "surface.hm")
    run("volume", surface, folder / "volume.hm")
    run("delete_chip_mesh", full, folder / "clean.hm")
    board = next(c for c in records["inspect"]["inspection"]["components"] if c["name"] == "PCB-R-PCB343")
    run("delete_silkscreen", model, folder / "lines-clean.hm", chips=[], line_ids=[board["free_line_ids"][0]])
    atomic_json(folder / "native-verification.json", {"software": str(host), "fixture": str(model), "results": records})
    print(json.dumps({"verified": True, "record": str(folder / "native-verification.json"), "stages": list(records)}))


if __name__ == "__main__":
    main()
