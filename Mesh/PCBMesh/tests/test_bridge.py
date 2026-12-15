"""Offline contracts/lifecycle plus real Tcl logic with CAE queries replaced."""
import asyncio
import importlib.util
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from pcbmesh.api import API
from pcbmesh import contracts, core, runtime
from pcbmesh.plugin import register

ROWS = [{"component_name": "U1-R-CHIP", "direction": "TOP", "solder_height": 0.2, "solder_layers": 4}]


def plan(tmp_path, **extra):
    source = tmp_path / "source.hm"
    if not source.exists():
        source.write_bytes(b"offline HM placeholder")
    return core.make_plan(source, tmp_path / "out.hm", "PCB-R-PCB343", ROWS, **extra)


def test_read_only_plan_and_shared_schemas(tmp_path):
    api = API(tmp_path)
    p = plan(tmp_path)
    assert p["plan_id"] and p["geometry_preflight"] is False
    assert core.validate_plan(p, True) == p
    assert not (tmp_path / ".runtime").exists()
    assert len(api.tools()) == 11
    values = contracts.validate("pcbmesh_inspect", {"input_path": str(tmp_path / "source.hm")})
    assert values["component_names"] == []
    assert api.call("pcbmesh_runtime_info")["success"]


@pytest.mark.parametrize("change", [{"solder_height": float("nan")}, {"solder_layers": True}, {"direction": "BOT"}, {"unknown": 1}, {"component_name": "bad-name"}])
def test_invalid_chip_rows(change):
    with pytest.raises(core.MeshError):
        core.chip_rows([{**ROWS[0], **change}])


@pytest.mark.parametrize("params", [{"pcb_layers": True}, {"jacobian": float("inf")}, {"pcb_size": 0}, {"minimum_size": 1}, {"unknown": 1}])
def test_invalid_parameters(params):
    with pytest.raises(core.MeshError):
        core.parameters(params)


def test_cleanup_and_plan_tampering(tmp_path):
    p = plan(tmp_path)
    p["stage"] = "board"
    with pytest.raises(core.MeshError, match="modified"):
        core.validate_plan(p, True)
    source = tmp_path / "source.hm"
    cleanup = core.make_plan(source, tmp_path / "clean.hm", "PCB-R-PCB343", stage="delete_silkscreen", line_ids=[8])
    assert cleanup["chips"] == [] and cleanup["line_ids"] == [8]
    with pytest.raises(core.MeshError):
        core.make_plan(source, tmp_path / "other.hm", "PCB", ROWS, line_ids=[8])


def job(tmp_path):
    p = plan(tmp_path)
    cfg = runtime.Config.load(tmp_path)
    directory = tmp_path / "job"; directory.mkdir()
    frozen = directory / "input.hm"; frozen.write_bytes(Path(p["input_path"]).read_bytes())
    store = runtime.Store(cfg.runtime_directory)
    store.create("a" * 24, "run", {"plan": p, "frozen_input": str(frozen), "directory": str(directory)}, cfg.dump())
    return store, store.get("a" * 24)


def test_face_pending_plan_and_cleanup_stage(tmp_path):
    source = tmp_path / "source.hm"; source.write_bytes(b"offline HM placeholder")
    pending = core.make_plan(source, tmp_path / "pending.hm", "PCB-R-PCB343", ROWS,
                             stage="surface", allow_face_pending=True)
    assert pending["allow_face_pending"] is True
    assert core.validate_plan(pending, True) == pending
    cleanup = core.make_plan(source, tmp_path / "clean.hm", "PCB-R-PCB343", stage="cleanup_work")
    assert cleanup["chips"] == []
    with pytest.raises(core.MeshError):
        core.make_plan(source, tmp_path / "bad.hm", "PCB-R-PCB343", ROWS,
                       stage="board", allow_face_pending=True)


def test_reload_before_publication_and_failure_gate(tmp_path):
    store, item = job(tmp_path)
    calls = []
    def executor(config, directory, operation, source, p, cancelled):
        calls.append(operation)
        if operation == "run":
            (directory / "working.hm").write_bytes(b"validated candidate")
            (directory / "baseline.tcldict").write_text("baseline")
            return {"success": True, "saved": True, "meshing_status": "passed"}
        return {"success": True, "quality_passed": True, "preservation_passed": True, "reload_passed": False}
    with pytest.raises(runtime.NativeError, match="reload"):
        runtime.execute_job(store, item, executor)
    assert calls == ["run", "validate"] and not (tmp_path / "out.hm").exists()
    def accepted(*args):
        result = executor(*args)
        result["reload_passed"] = True
        return result
    result = runtime.execute_job(store, item, accepted)
    assert result["validation_passed"] and result["solver_ready"] is False
    assert Path(result["output_path"]).read_bytes() == b"validated candidate"


def test_face_pending_publication_requires_structural_reload(tmp_path):
    source = tmp_path / "source.hm"; source.write_bytes(b"offline HM placeholder")
    p = core.make_plan(source, tmp_path / "pending.hm", "PCB-R-PCB343", ROWS,
                       stage="surface", allow_face_pending=True)
    cfg = runtime.Config.load(tmp_path)
    directory = tmp_path / "job"; directory.mkdir()
    frozen = directory / "input.hm"; frozen.write_bytes(b"offline HM placeholder")
    store = runtime.Store(cfg.runtime_directory)
    store.create("b" * 24, "run", {"plan": p, "frozen_input": str(frozen), "directory": str(directory)}, cfg.dump())
    item = store.get("b" * 24)
    calls = []
    def executor(config, directory, operation, source, plan, cancelled):
        calls.append(operation)
        if operation == "run":
            (directory / "working.hm").write_bytes(b"pending surface")
            (directory / "baseline.tcldict").write_text("baseline")
            return {"success": True, "saved": True, "meshing_status": "face_pending", "pending": True}
        return {"success": True, "quality_passed": False, "preservation_passed": True, "reload_passed": True}
    result = runtime.execute_job(store, item, executor)
    assert result["status"] == "partial" and result["pending"] is True
    assert result["resume_stage"] == "continue" and result["validation_passed"] is False
    assert Path(result["output_path"]).read_bytes() == b"pending surface"
    assert calls == ["run", "validate"]


def test_results_are_repeatable_and_retry_state_survives(tmp_path):
    store, item = job(tmp_path)
    log = Path(item["request"]["directory"]) / "worker.log"; log.write_text("diagnostic")
    store.finish(item["id"], {"status": "failed", "success": False, "job_id": item["id"]})
    api = API(tmp_path)
    assert api.call("pcbmesh_job_result", {"job_id": item["id"]}) == api.call("pcbmesh_job_result", {"job_id": item["id"]})
    assert log.exists() and Path(item["request"]["frozen_input"]).exists()
    with patch.object(runtime.Config, "preflight", lambda self, override=None: self), patch.object(runtime.subprocess, "Popen") as spawn:
        spawn.return_value.pid = 0
        result = api.call("pcbmesh_retry_job", {"job_id": item["id"], "confirmed": True})
    assert result["status"] == "queued"
    assert api.store.get(result["job_id"])["retry_of"] == item["id"]


def test_cancel_claim_and_version_change(tmp_path):
    store, item = job(tmp_path)
    assert store.cancel(item["id"]) and not store.claim(item["id"])
    with pytest.raises(runtime.NativeError):
        runtime.execute_job(store, item, lambda *a: pytest.fail("native called"))
    with patch.object(runtime.subprocess, "Popen") as native:
        assert not API(tmp_path).call("pcbmesh_run", {"plan": item["request"]["plan"]})["success"]
        native.assert_not_called()


def tcl():
    tkinter = pytest.importorskip("tkinter")
    t = tkinter.Tcl()
    t.call("source", "-encoding", "utf-8", str(runtime.RESOURCES / "driver.tcl"))
    return t


def hex_fixture():
    t = tcl()
    t.eval('''
        set ::jac {1 0.9}; set ::volume 1; set ::config 208
        set ::points {{0 0 0} {1 0 0} {1 1 0} {0 1 0} {0 0 1} {1 0 1} {1 1 1} {0 1 1}}
        proc ::*createmark {args} {}
        proc ::hm_entityinfo {args} {return 1}
        proc ::hm_getelemcheckvalues {args} {return $::jac}
        proc ::hm_getvalue {type selector field} {
            set id [string range $selector 3 end]
            if {$type eq "nodes"} {return [lindex $::points [expr {$id-1}]]}
            switch -- $field {dataname=config {return $::config} dataname=nodes {return {1 2 3 4 5 6 7 8}} dataname=volume {return $::volume}}
        }
    ''')
    return t


@pytest.mark.parametrize("jac", [[], [1, 0.9, 1, 0.9], [2, 0.9], [1, 0.2], [1, "NaN"]])
def test_incomplete_or_wrong_jacobians_fail(jac):
    t = hex_fixture(); t.setvar("::jac", tuple(jac))
    assert t.eval("catch {::MeshBridge::Quality {1} {208} 0.7} message") == "1"


def test_geometry_quality_and_namespaced_load():
    t = hex_fixture()
    assert t.eval("dict get [::MeshBridge::Quality {1} {208} 0.7 1] count") == "1"
    assert t.call("::PCBMesh::Base", "U1-I-CHIP") == "U1"
    assert t.call("::PCBMesh::Film", "U1-I-CHIP") == "U1-M-CHIP"
    assert t.call("::PCBMesh::Shape", ((0,0,0),(1,0,0),(1,.5,0),(1,1,0),(.5,1,0),(0,1,0),(0,.5,0),(0,0,0)), 4) == "rect"
    assert not t.eval("info commands tk_getSaveFile")


def test_reference_change_is_not_masked():
    t = tcl()
    t.eval('''proc ::hm_entityinfo {args} {return 1}; proc ::hm_getreferencedentities {args} {return elements};
              set ::refs {1}; proc ::hm_getmark {args} {return $::refs}; set ::before [::MeshBridge::Record sets 9]; set ::refs {2}''')
    assert t.eval("catch {::MeshBridge::CheckRecords [dict create sets [dict create 9 $::before]]} message") == "1"


def test_module_only_accepts_owned_new_component_members():
    t = tcl()
    t.eval('''proc ::MeshBridge::Record {args} {return {comps {1 3} titles 1}}
              set ::baseline {modules {2 {comps 1 titles 1}}}''')
    assert t.eval("catch {::MeshBridge::CheckRecords $::baseline {comps 3}}") == "0"
    assert t.eval("catch {::MeshBridge::CheckRecords $::baseline {comps 4}}") == "1"


def test_native_tolerance_is_scoped_even_on_failure():
    t = tcl()
    t.eval('''set ::options {node_tolerance 0.1 cleanup_tolerance 0.01};
              set ::MeshBridge::Request {params {minimum_size 0.001}};
              proc ::hm_getoption {key} {dict get $::options $key};
              proc ::*setoption {text} {lassign [split $text =] key value; dict set ::options $key $value};
              proc ::PCBMesh::Run {} {set ::local [dict get $::options node_tolerance]; error SIMULATED};
              catch {::MeshBridge::RunWithTolerance}''')
    assert float(t.getvar("::local")) < .001
    assert t.eval("dict get $::options node_tolerance") == "0.1"


def test_elset_payload_is_flat_native_entity_list():
    t = tcl()
    t.eval('''proc ::MeshBridge::Exists {args} {return 0}; proc ::*createentity {args} {};
              proc ::hm_getvalue {args} {return 1}; proc ::*setvalue {args} {set ::payload [lindex $args end]};
              ::MeshBridge::NewSet COAT {10 20 30}''')
    assert t.getvar("::payload") == "ids={elems 10 20 30}"


def test_live_inventory_filters_native_deleted_node_ghosts():
    t = tcl()
    t.eval('''proc ::hm_entitylist {args} {return {1 2}};
              proc ::hm_entityinfo {type kind id args} {expr {$id==2}}''')
    assert t.eval("::MeshBridge::Ids nodes") == "2"


def test_work_geometry_edges_are_attributed_by_surface_topology():
    t = tcl()
    t.eval('''proc ::MeshBridge::CompIds {type id} {switch $type {solids {return 1} surfs {return 10} default {return {}}}};
              proc ::hm_getsurfaceedges {id} {return {{20 21}}};
              proc ::hm_getverticesfromedge {id} {expr {$id==20 ? {30 31} : {31 32}}};
              set ::PCBMesh::WorkId 1; set ::PCBMesh::OwnedFaces 40;
              set ::geometry [::PCBMesh::Geometry 1]''')
    assert t.eval("dict get $::geometry lines") == "20 21"
    assert t.eval("dict get $::geometry points") == "30 31 32"


def test_orientation_uses_database_node_order_without_gui_commands():
    t = tcl()
    t.eval('''set ::flips {}; proc ::hm_getelementnormal {args} {return {0 0 -1}};
              proc ::*element2Dshiftnodes {e args} {lappend ::flips $e};
              ::PCBMesh::Orient {7 8} 1''')
    assert t.eval("set ::flips") == "7 8"


def test_plugin_and_cli_share_contract(tmp_path, capsys):
    class Context:
        def __init__(self): self.tools = {}
        def register_tool(self, **tool): self.tools[tool["name"]] = tool
    ctx = Context(); assert len(register(ctx, home=tmp_path)) == 11
    for spec in contracts.TOOLS:
        assert ctx.tools[spec["name"]]["schema"]["parameters"] == spec["inputSchema"]
    assert json.loads(ctx.tools["pcbmesh_runtime_info"]["handler"]({}))["success"]
    from pcbmesh.cli import main
    assert main(["--home", str(tmp_path), "tools"]) == 0
    assert len(json.loads(capsys.readouterr().out)["tools"]) == 11


def test_mcp_stdio(tmp_path):
    pytest.importorskip("mcp")
    path = Path(__file__).parents[1] / "scripts/verify-mcp.py"
    spec = importlib.util.spec_from_file_location("pcb_verify", path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    source = tmp_path / "source.hm"; source.write_bytes(b"offline")
    assert asyncio.run(module.verify(tmp_path, source, tmp_path / "out.hm"))["tools"] == 11
