from pathlib import Path

import pytest

from fpcmesh.executor import BUNDLED_CORE, DRIVER


def interpreter():
    tkinter = pytest.importorskip("tkinter")
    return tkinter.Tcl()


def test_driver_loads_and_exposes_contract_without_hypermesh():
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(DRIVER))
    assert tcl.eval("llength [info commands ::FPCMeshBridge::dispatch]") == "1"
    assert tcl.eval("llength [info commands ::FPCMeshBridge::run]") == "1"
    assert tcl.eval("llength [info commands ::FPCMeshBridge::validate]") == "1"


def test_bundled_core_parses_without_gui():
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(BUNDLED_CORE))
    for name in ("GeomCleanSolids", "AddHardPoints", "SurfMesh", "SolidMesh", "AutoSteps"):
        assert tcl.eval(f"llength [info commands ::FPCmesh::{name}]") == "1"
    text = Path(BUNDLED_CORE).read_text(encoding="utf-8")
    assert "tk_getSaveFile" not in text
    assert "createmarkpanel" not in text
    assert "proc ::FPCmesh::GeomClean " not in text

def test_component_argument_and_parameter_application():
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(DRIVER))
    assert tcl.call("::FPCMeshBridge::componentsFromArg", " A\r\nB\n\n C ") == ("A", "B", "C")
    tcl.call("source", "-encoding", "utf-8", str(BUNDLED_CORE))
    tcl.call("::FPCMeshBridge::applyParams", "mesh_size 0.3 thick_layers 2 jacobian 0.6")
    assert tcl.eval("list $::FPCmesh::meshSize $::FPCmesh::thickLayers $::FPCmesh::jacobian") == "0.3 2 0.6"


def test_inspect_reports_counts_and_eligibility_with_stubbed_ca_e():
    import json
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(DRIVER))
    tcl.call("source", "-encoding", "utf-8", str(BUNDLED_CORE))
    tcl.eval('''
        proc ::FPCMeshBridge::ids {type} {return [expr {$type eq "comps" ? {1 2} : {}}]}
        proc ::FPCMeshBridge::componentIds {type id} {
            if {$type eq "solids"} {return [expr {$id == 1 ? {10} : {}}]}
            if {$type eq "elems"} {return [expr {$id == 2 ? {5} : {}}]}
            return {}
        }
        proc ::FPCmesh::SolidThickness {sid} {return 0.8}
        proc ::*createmark {args} {}
        proc ::hm_getmark {args} {return {}}
        proc ::hm_getvalue {args} {
            set id 0; set field ""
            foreach item $args {
                if {[string match "id=*" $item]} {set id [string range $item 3 end]}
                if {[string match "dataname=*" $item]} {set field [string range $item 9 end]}
            }
            if {$field eq "name"} {return [expr {$id == 1 ? "FPC_A" : "FPC_B"}]}
            return ""
        }
    ''')
    payload = json.loads(tcl.eval("::FPCMeshBridge::inspect {}"))
    first, second = payload["components"]
    assert first["name"] == "FPC_A" and first["eligible"] is True
    assert first["thin_wall_solids"] == [{"id": 10, "thickness": 0.8}]
    assert second["name"] == "FPC_B" and second["eligible"] is False
    assert "no_solids" in second["reasons"] and "has_elements" in second["reasons"]
def test_run_writes_baseline_and_validate_reports_acceptance(tmp_path):
    import json
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(DRIVER))
    tcl.call("source", "-encoding", "utf-8", str(BUNDLED_CORE))
    baseline = tmp_path / "baseline.tcldict"
    output = tmp_path / "out.hm"
    tcl.eval(f"""
        set ::hexed 0
        proc ::FPCMeshBridge::checkReservedComponents {{}} {{return}}
        proc ::FPCMeshBridge::checkRecords {{records}} {{return}}
        proc ::FPCMeshBridge::checkNoScratchComponents {{}} {{return}}
        proc ::FPCMeshBridge::checkAdditions {{initial final allowed}} {{return}}
        proc ::FPCMeshBridge::qualitySolid {{solid record params}} {{return {{1 1.0}}}}
        proc ::FPCMeshBridge::snapshot {{}} {{return [dict create comps {{}} solids {{}}]}}
        proc ::FPCMeshBridge::findComponent {{name}} {{if {{$name ne "FPC_A"}} {{error "missing"}}; return 1}}
        proc ::FPCMeshBridge::componentIds {{type id}} {{
            if {{$type eq "solids"}} {{return {{10}}}}
            if {{$type eq "elems"}} {{return [expr {{$::hexed ? {{500}} : {{}}}}]}}
            return {{}}
        }}
        proc ::FPCmesh::GeomCleanSolids {{solidList}} {{
            set sid [lindex $solidList 0]
            set ::FPCmesh::geomTopSurfs($sid) {{100}}
            set ::FPCmesh::geomThickness($sid) 0.8
            set ::FPCmesh::geomVolume($sid) 1.0
            set ::FPCmesh::geomCircleArcs($sid) {{}}
            return 1
        }}
        proc ::hm_entityinfo {{args}} {{return 1}}
        proc ::FPCmesh::AddHardPoints {{}} {{return 1}}
        proc ::FPCmesh::SurfMesh {{}} {{return 1}}
        proc ::FPCmesh::SolidMesh {{}} {{
            set ::hexed 1
            set ::FPCmesh::geomHexes(10) {{500}}
            set ::FPCmesh::geomQuality(10) {{0 1.0}}
            return 1
        }}
        proc ::*writefile {{path flag}} {{
            set f [open $path w]; puts $f "saved"; close $f
        }}
    """)
    params = "mesh_size 0.5 mesh_min_size 0.05 jacobian 0.7 angle_quad_max 135 angle_quad_min 45 angle_tria_max 120 angle_tria_min 20 thick_layers 1"
    out = str(output).replace("\\", "/")
    base = str(baseline).replace("\\", "/")
    receipt = json.loads(tcl.eval("::FPCMeshBridge::run {%s} {FPC_A} {%s} {%s} {}" % (out, params, base)))
    assert receipt["solid_count"] == 1 and receipt["hex_elements"] == 1
    assert baseline.is_file() and output.is_file()
    reloaded = tcl.eval("dict get [::FPCMeshBridge::loadDict {%s}] total_hex" % base)
    assert reloaded == "500"
    result = json.loads(tcl.eval("::FPCMeshBridge::validate {FPC_A} {%s} {%s}" % (params, base)))
    assert result["success"] is True and result["hex_elements"] == 1
    assert result["solids"][0]["component"] == "FPC_A"