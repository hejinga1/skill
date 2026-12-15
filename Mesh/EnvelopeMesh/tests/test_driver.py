import json
from pathlib import Path

import pytest

from envelopemesh.executor import BUNDLED_CORE, DRIVER


def interpreter():
    tkinter = pytest.importorskip("tkinter")
    return tkinter.Tcl()


def test_driver_and_core_parse_without_hypermesh():
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(DRIVER))
    for name in ("dispatch", "run", "validate", "inspect"):
        assert tcl.eval(f"llength [info commands ::EnvelopeBridge::{name}]") == "1"
    tcl.call("source", "-encoding", "utf-8", str(BUNDLED_CORE))
    assert tcl.eval("llength [info commands ::Envelope::MakeBlockMesh]") == "1"
    text = Path(BUNDLED_CORE).read_text(encoding="utf-8")
    assert "tk_getSaveFile" not in text and "createmarkpanel" not in text


def test_inspect_reports_bbox_and_eligibility_with_stubbed_cae():
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(DRIVER))
    tcl.call("source", "-encoding", "utf-8", str(BUNDLED_CORE))
    tcl.eval('''
        proc ::EnvelopeBridge::ids {type} {return [expr {$type eq "comps" ? {1} : {}}]}
        proc ::EnvelopeBridge::componentIds {type id} {
            if {$type eq "solids"} {return {10}}
            return {}
        }
        proc ::*createmark {args} {}
        proc ::hm_getboundingbox {args} {return {0 0 0 2 3 4}}
        proc ::hm_getvalue {args} {return "ENV_A"}
        proc ::hm_getmark {args} {return {}}
    ''')
    payload = json.loads(tcl.eval("::EnvelopeBridge::inspect {} {}"))
    row = payload["components"][0]
    assert row["name"] == "ENV_A" and row["eligible"] is True
    assert row["bbox"] == [0, 0, 0, 2, 3, 4]


def test_run_writes_baseline_and_validate_reports_acceptance(tmp_path):
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(DRIVER))
    tcl.call("source", "-encoding", "utf-8", str(BUNDLED_CORE))
    baseline = tmp_path / "baseline.tcldict"
    output = tmp_path / "out.hm"
    tcl.eval('''
        set ::hexed 0
        proc ::EnvelopeBridge::checkReservedComponents {} {return}
        proc ::EnvelopeBridge::checkRecords {records} {return}
        proc ::EnvelopeBridge::checkNoScratchComponents {} {return}
        proc ::EnvelopeBridge::checkAdditions {initial final allowed} {return}
        proc ::EnvelopeBridge::qualityBlock {elements bbox params} {return {1 1.0}}
        proc ::EnvelopeBridge::snapshot {} {return [dict create comps {} solids {}]}
        proc ::EnvelopeBridge::ids {type} {return {}}
        proc ::EnvelopeBridge::findComponent {name} {return 1}
        proc ::EnvelopeBridge::componentIds {type id} {return [expr {$type eq "elems" && $::hexed ? {500} : {}}]}
        proc ::Envelope::MakeBlockMesh {bbox targetComp} {set ::hexed 1; return 1}
        proc ::*createmark {args} {}
        proc ::hm_entityinfo {args} {return 1}
        proc ::hm_getboundingbox {args} {return {0 0 0 2 3 4}}
        proc ::*writefile {path flag} {set f [open $path w]; puts $f "saved"; close $f}
    ''')
    params = "mesh_size 0.5 mesh_min_size 0.025 jacobian 0.7 min_layers 2"
    out = str(output).replace("\\", "/")
    base = str(baseline).replace("\\", "/")
    receipt = json.loads(tcl.eval("::EnvelopeBridge::run {%s} {ENV_A} {%s} {%s} {} components {}" % (out, params, base)))
    assert receipt["targets"] == 1 and receipt["hex_elements"] == 1 and receipt["mode"] == "components"
    assert baseline.is_file() and output.is_file()
    assert tcl.eval("dict get [::EnvelopeBridge::loadDict {%s}] total_hex" % base) == "500"
    result = json.loads(tcl.eval("::EnvelopeBridge::validate {ENV_A} {%s} {%s} {} {}" % (params, base)))
    assert result["success"] is True and result["hex_elements"] == 1
    assert result["targets"][0]["component"] == "ENV_A"


def test_partial_run_reports_failed_target_and_keeps_success(tmp_path):
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(DRIVER))
    tcl.call("source", "-encoding", "utf-8", str(BUNDLED_CORE))
    baseline = tmp_path / "partial.tcldict"
    output = tmp_path / "partial.hm"
    tcl.eval('''
        set ::hexed 0
        proc ::EnvelopeBridge::checkReservedComponents {} {return}
        proc ::EnvelopeBridge::checkRecords {records} {return}
        proc ::EnvelopeBridge::checkNoScratchComponents {} {return}
        proc ::EnvelopeBridge::checkAdditions {initial final allowed} {return}
        proc ::EnvelopeBridge::qualityBlock {elements bbox params} {return {1 1.0}}
        proc ::EnvelopeBridge::snapshot {} {return [dict create comps {} solids {}]}
        proc ::EnvelopeBridge::ids {type} {return {}}
        proc ::EnvelopeBridge::componentIds {type id} {return [expr {$type eq "elems" && $id == 1 && $::hexed ? {500} : {}}]}
        proc ::EnvelopeBridge::findComponent {name} {return [expr {$name eq "ENV_A" ? 1 : 2}]}
        proc ::EnvelopeBridge::collectTargets {mode components solidIds} {
            set a [dict create kind component component ENV_A component_id 1 target_id {} bbox {0 0 0 2 3 4}]
            set b [dict create kind component component ENV_B component_id 2 target_id {} bbox {0 0 0 2 3 4}]
            return [list [list $a $b] [dict create ENV_A 1 ENV_B 2]]
        }
        proc ::Envelope::MakeBlockMesh {bbox targetComp} {
            if {$targetComp eq "ENV_B"} {error SIMULATED_FAILURE}
            set ::hexed 1
            return 1
        }
        proc ::EnvelopeBridge::cleanupTargetFailure {before} {return}
        proc ::*createmark {args} {}
        proc ::hm_entityinfo {args} {return 1}
        proc ::hm_getboundingbox {args} {return {0 0 0 2 3 4}}
        proc ::*writefile {path flag} {set f [open $path w]; puts $f "saved"; close $f}
    ''')
    params = "mesh_size 0.5 mesh_min_size 0.025 jacobian 0.7 min_layers 2"
    out = str(output).replace("\\", "/")
    base = str(baseline).replace("\\", "/")
    receipt = json.loads(tcl.eval("::EnvelopeBridge::run {%s} {ENV_A ENV_B} {%s} {%s} {} components {} 1" % (out, params, base)))
    assert receipt["partial"] is True and receipt["targets"] == 1 and receipt["failed"] == 1
    assert receipt["target_results"][0]["status"] == "ok"
    assert receipt["target_results"][1]["status"] == "failed"
    assert "SIMULATED_FAILURE" in receipt["target_results"][1]["error"]
    validated = json.loads(tcl.eval("::EnvelopeBridge::validate {ENV_A} {%s} {%s} {} {}" % (params, base)))
    assert validated["partial"] is True and validated["hex_elements"] == 1