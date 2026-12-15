"""Portable contracts and real Tcl mixed-mesh acceptance, with CAE seams mocked."""
import asyncio
import importlib.util
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from pingbigaimesh.api import API
from pingbigaimesh import contracts, core, runtime
from pingbigaimesh.plugin import register


def plan(tmp_path, **extra):
    source = tmp_path / "source.hm"
    if not source.exists(): source.write_bytes(b"offline HM placeholder")
    return core.make_plan(source, tmp_path / "out.hm", component_names=["SHIELD"], **extra)


def test_readonly_plan_and_optional_defaults(tmp_path):
    p = plan(tmp_path)
    assert core.validate_plan(p, True) == p
    assert p["thickness_layers"] == p["solder_layers"] == 1
    assert not (tmp_path / ".runtime").exists()
    assert contracts.validate("pingbigaimesh_inspect", {"input_path": "input.hm"})["component_names"] == []
    assert len(API(tmp_path).tools()) == 11


@pytest.mark.parametrize("params", [{"mesh_size": 0}, {"mesh_min_size": 1}, {"jacobian": float("nan")}, {"solder_height": True}, {"thickness_layers": 2}])
def test_invalid_parameters(params):
    with pytest.raises(core.MeshError): core.parameters(params)


@pytest.mark.parametrize("ids", [[True], [0], [1,1], [1.2], "1"])
def test_invalid_solid_ids(ids):
    with pytest.raises(core.MeshError): core.solid_ids(ids)


def test_selector_and_stage_constraints(tmp_path):
    p = plan(tmp_path)
    with pytest.raises(core.MeshError):
        core.make_plan(p["input_path"], tmp_path / "other.hm", component_names=["SHIELD"], solid_ids=[1])
    with pytest.raises(core.MeshError): plan(tmp_path, side="TOP")
    with pytest.raises(core.MeshError): plan(tmp_path, stage="surface", replace_solder=True)
    p["side"] = "BACK"
    with pytest.raises(core.MeshError, match="modified"): core.validate_plan(p, True)


def job(tmp_path):
    p = plan(tmp_path); cfg = runtime.Config.load(tmp_path)
    directory = tmp_path / "job"; directory.mkdir()
    frozen = directory / "input.hm"; frozen.write_bytes(Path(p["input_path"]).read_bytes())
    store = runtime.Store(cfg.runtime_directory)
    store.create("a"*24, "run", {"plan": p, "frozen_input": str(frozen), "directory": str(directory)}, cfg.dump())
    return store, store.get("a"*24)


def test_publication_requires_independent_reload(tmp_path):
    store, item = job(tmp_path); calls = []
    def execute(config, directory, operation, source, p, cancelled):
        calls.append(operation)
        if operation == "run":
            (directory / "working.hm").write_bytes(b"candidate")
            (directory / "baseline.tcldict").write_text("baseline")
            return {"success": True, "saved": True, "meshing_status": "passed"}
        return {"success": True, "quality_passed": True, "preservation_passed": True, "reload_passed": True}
    result = runtime.execute_job(store, item, execute)
    assert calls == ["run", "validate"] and result["validation_passed"]
    assert Path(result["output_path"]).read_bytes() == b"candidate"
    assert Path(item["request"]["plan"]["input_path"]).read_bytes() == b"offline HM placeholder"


def test_surface_pending_plan_and_publication(tmp_path):
    p = plan(tmp_path, stage="surface", allow_surface_pending=True)
    assert p["allow_surface_pending"] is True
    assert core.validate_plan(p, True) == p
    with pytest.raises(core.MeshError):
        plan(tmp_path, stage="auto", allow_surface_pending=True)
    cfg = runtime.Config.load(tmp_path)
    directory = tmp_path / "job"; directory.mkdir()
    frozen = directory / "input.hm"; frozen.write_bytes(b"offline HM placeholder")
    store = runtime.Store(cfg.runtime_directory)
    store.create("b"*24, "run", {"plan": p, "frozen_input": str(frozen), "directory": str(directory)}, cfg.dump())
    item = store.get("b"*24)
    calls = []
    def execute(config, directory, operation, source, plan, cancelled):
        calls.append(operation)
        if operation == "run":
            (directory / "working.hm").write_bytes(b"pending surface")
            (directory / "baseline.tcldict").write_text("baseline")
            return {"success": True, "saved": True, "meshing_status": "surface_pending", "pending": True}
        return {"success": True, "quality_passed": False, "preservation_passed": True, "reload_passed": True}
    result = runtime.execute_job(store, item, execute)
    assert result["status"] == "partial" and result["resume_stage"] == "volume"
    assert result["validation_passed"] is False
    assert Path(result["output_path"]).read_bytes() == b"pending surface"
    assert calls == ["run", "validate"]


def test_existing_output_and_cancellation(tmp_path):
    p = plan(tmp_path)
    Path(p["output_path"]).write_bytes(b"user data")
    with pytest.raises(FileExistsError): runtime.publish_model(p["input_path"], p["output_path"])
    assert Path(p["output_path"]).read_bytes() == b"user data"
    Path(p["output_path"]).unlink()
    store, item = job(tmp_path)
    assert store.cancel(item["id"]) and not store.claim(item["id"])
    with pytest.raises(runtime.NativeError): runtime.execute_job(store, item, lambda *a: pytest.fail("native called"))


def test_result_retention_and_confirmed_retry(tmp_path):
    store, item = job(tmp_path)
    store.finish(item["id"], {"status": "failed", "success": False, "job_id": item["id"]})
    api = API(tmp_path)
    first = api.call("pingbigaimesh_job_result", {"job_id": item["id"]})
    assert first == api.call("pingbigaimesh_job_result", {"job_id": item["id"]})
    assert not api.call("pingbigaimesh_retry_job", {"job_id": item["id"]})["success"]
    with patch.object(runtime.Config, "preflight", lambda self, override=None: self), patch.object(runtime.subprocess, "Popen") as spawn:
        spawn.return_value.pid = 0
        result = api.call("pingbigaimesh_retry_job", {"job_id": item["id"], "confirmed": True})
    assert result["status"] == "queued" and api.store.get(result["job_id"])["retry_of"] == item["id"]


def tcl():
    tkinter = pytest.importorskip("tkinter")
    t = tkinter.Tcl(); t.call("source", "-encoding", "utf-8", str(runtime.RESOURCES / "driver.tcl"))
    return t


def fixture():
    t = tcl()
    t.eval('''
        set ::jac {1 0.9}; set ::config 208; set ::volume 1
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


@pytest.mark.parametrize("jac", [[], [1,.9,1,.9], [2,.9], [1,.2], [1,"NaN"]])
def test_bad_quality_receipts_rejected(jac):
    t = fixture(); t.setvar("::jac", tuple(jac))
    assert t.eval("catch {::MeshBridge::Quality {1} {206 208} 0.7} message") == "1"


def test_hex_and_wedge_topology():
    t = fixture()
    assert t.eval("dict get [::MeshBridge::Quality {1} {206 208} 0.7 1] count") == "1"
    t.eval('''set ::config 206; set ::points {{0 0 0} {1 0 0} {0 1 0} {0 0 1} {1 0 1} {0 1 1}};
              rename ::hm_getvalue ::old_value; proc ::hm_getvalue {type selector field} {if {$type eq "elems" && $field eq "dataname=nodes"} {return {1 2 3 4 5 6}}; return [::old_value $type $selector $field]}''')
    assert t.eval("dict get [::MeshBridge::Quality {1} {206 208} 0.7 1] count") == "1"


def test_solder_direction_and_shared_node_path():
    t = fixture()
    t.eval('''set ::points {{0 0 0} {0 0 -0.05}};
              set ::result [dict create bodies {} couplings [list [dict create nodes {1 2} direction -1 height 0.05]]]''')
    assert t.eval("catch {::ShieldMesh::CheckExtra $::result} message") == "0"
    t.eval("set ::points {{0 0 0} {0 0 0.05}}")
    assert t.eval("catch {::ShieldMesh::CheckExtra $::result} message") == "1"
    assert not t.eval("info commands tk_getSaveFile")


def test_plugin_and_json_cli(tmp_path, capsys):
    class Context:
        def __init__(self): self.tools = {}
        def register_tool(self, **t): self.tools[t["name"]] = t
    ctx = Context(); assert len(register(ctx, home=tmp_path)) == 11
    assert json.loads(ctx.tools["pingbigaimesh_runtime_info"]["handler"]({}))["success"]
    for tool in contracts.TOOLS: assert ctx.tools[tool["name"]]["schema"]["parameters"] == tool["inputSchema"]
    from pingbigaimesh.cli import main
    assert main(["--home", str(tmp_path), "tools"]) == 0
    assert len(json.loads(capsys.readouterr().out)["tools"]) == 11


def test_mcp_stdio(tmp_path):
    pytest.importorskip("mcp")
    spec = importlib.util.spec_from_file_location("shield_verify", Path(__file__).parents[1] / "scripts/verify-mcp.py")
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    source = tmp_path / "input.hm"; source.write_bytes(b"offline")
    assert asyncio.run(module.verify(tmp_path, source, tmp_path / "out.hm"))["tools"] == 11


def test_volume_stage_records_nested_removed_elements():
    t = tcl()
    t.eval('''
        set ::MeshBridge::Request {stage volume replace_solder 0 params {jacobian .7 mesh_min_size .05}}
        proc ::ShieldMesh::Solids {} {return 1}
        proc ::ShieldMesh::Plan {id} {return {component 1 name SHIELD}}
        proc ::MeshBridge::Exists {args} {return 0}
        proc ::MeshBridge::CompIds {args} {return {}}
        proc ::MeshBridge::Progress {args} {}
        proc ::ShieldMesh::Source {args} {return {100 101}}
        proc ::MeshBridge::Quality {args} {return 1}
        proc ::ShieldMesh::Body {plan source} {dict set plan body {200 201}; return $plan}
        proc ::ShieldMesh::Solder {args} {return {groups {} couplings {} old {}}}
        proc ::ShieldMesh::CheckExtra {args} {}
        set ::result [::ShieldMesh::Run]
    ''')
    assert t.eval("dict get $::result removed elems") == "100 101"


def test_live_inventory_filters_deleted_owned_node_ghosts():
    t = tcl()
    t.eval('''proc ::hm_entitylist {args} {return {1 2}};
              proc ::hm_entityinfo {type kind id args} {expr {$id==2}}''')
    assert t.eval("::MeshBridge::Ids nodes") == "2"


def test_module_only_allows_declared_owned_members():
    t = tcl()
    t.eval('''proc ::MeshBridge::Record {args} {return {comps {1 3} titles 1}};
              set ::baseline {modules {2 {comps 1 titles 1}}}''')
    assert t.eval("catch {::MeshBridge::CheckRecords $::baseline {comps 3}}") == "0"
    assert t.eval("catch {::MeshBridge::CheckRecords $::baseline {comps 4}}") == "1"
