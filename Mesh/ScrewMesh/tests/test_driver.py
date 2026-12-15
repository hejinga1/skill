import json
from pathlib import Path

import pytest

from screwmesh.executor import BUNDLED_CORE, DRIVER


def interpreter():
    tkinter = pytest.importorskip("tkinter")
    return tkinter.Tcl()


def test_driver_and_core_parse_without_hypermesh():
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(DRIVER))
    for name in ("dispatch", "run", "validate", "inspect"):
        assert tcl.eval(f"llength [info commands ::ScrewBridge::{name}]") == "1"
    tcl.call("source", "-encoding", "utf-8", str(BUNDLED_CORE))
    for name in ("hexBolt", "extractBolts", "GenScrewHex", "GenScrewAndHole"):
        assert tcl.eval(f"llength [info commands ::Screwmesh::{name}]") == "1"
    text = Path(BUNDLED_CORE).read_text(encoding="utf-8")
    assert "tk_getSaveFile" not in text and "createmarkpanel" not in text
    assert "proc ::Screwmesh::ScrewMesh" not in text


def test_inspect_reports_bolt_count_with_stubbed_cae():
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(DRIVER))
    tcl.call("source", "-encoding", "utf-8", str(BUNDLED_CORE))
    tcl.eval('''
        proc ::ScrewBridge::ids {type} {return [expr {$type eq "comps" ? {1} : {}}]}
        proc ::ScrewBridge::componentIds {type id} {
            if {$type eq "solids"} {return {10}}
            return {}
        }
        proc ::Screwmesh::extractBolts {name} {return {{a} {b}}}
        proc ::*createmark {args} {}
        proc ::hm_getboundingbox {args} {return {0 0 0 2 3 4}}
        proc ::hm_getvalue {args} {return "SCREW_A"}
    ''')
    payload = json.loads(tcl.eval("::ScrewBridge::inspect {}"))
    row = payload["components"][0]
    assert row["name"] == "SCREW_A" and row["bolt_count"] == 2
    assert row["eligible_screw"] is True


def test_run_writes_baseline_and_validate_reports_acceptance(tmp_path):
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(DRIVER))
    tcl.call("source", "-encoding", "utf-8", str(BUNDLED_CORE))
    baseline = tmp_path / "baseline.tcldict"
    output = tmp_path / "out.hm"
    tcl.eval('''
        set ::hexed 0
        proc ::ScrewBridge::checkRecords {records} {return}
        proc ::ScrewBridge::checkAdditions {initial final allowed} {return}
        proc ::ScrewBridge::qualityScrews {elements bbox params} {return 1}
        proc ::ScrewBridge::snapshot {} {return [dict create comps {} solids {}]}
        proc ::ScrewBridge::findComponent {name} {return 1}
        proc ::ScrewBridge::componentIds {type id} {return [expr {$type eq "elems" && $::hexed ? {500} : {}}]}
        proc ::Screwmesh::extractBolts {name} {return {{a} {b}}}
        proc ::Screwmesh::GenScrewHex {compList {targetSize ""} {headLayers 2}} {set ::hexed 1; return 2}
        proc ::*createmark {args} {}
        proc ::hm_entityinfo {args} {return 1}
        proc ::hm_getboundingbox {args} {return {0 0 0 2 3 4}}
        proc ::*writefile {path flag} {set f [open $path w]; puts $f "saved"; close $f}
    ''')
    params = "mesh_size 0.5 mesh_min_size 0.025 jacobian 0.7 head_layers 2"
    out = str(output).replace("\\", "/")
    base = str(baseline).replace("\\", "/")
    receipt = json.loads(tcl.eval("::ScrewBridge::run {%s} {SCREW_A} {%s} {%s} {} {}" % (out, params, base)))
    assert receipt["screw_components"] == 1 and receipt["bolts"] == 2 and receipt["hex_elements"] == 1
    assert baseline.is_file() and output.is_file()
    assert tcl.eval("dict get [::ScrewBridge::loadDict {%s}] total_hex" % base) == "500"
    result = json.loads(tcl.eval("::ScrewBridge::validate {SCREW_A} {%s} {%s} {}" % (params, base)))
    assert result["success"] is True and result["hex_elements"] == 1
    assert result["components"][0]["component"] == "SCREW_A"
    assert result["components"][0]["bolts"] == 2