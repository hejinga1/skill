"""Offline Tcl acceptance logic with only CAE queries replaced."""
import json

import pytest

from screwmesh.core import digest
from screwmesh.executor import BUNDLED_CORE, DRIVER, RESOURCES


def interpreter():
    tkinter = pytest.importorskip("tkinter")
    return tkinter.Tcl()


def hex_fixture():
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(RESOURCES / "validation.tcl"))
    tcl.eval('''
        set ::elements {1}
        set ::config 208
        set ::jacobian 0.9
        set ::volumes {1.0}
        set ::points {{0 0 0} {1 0 0} {1 1 0} {0 1 0} {0 0 1} {1 0 1} {1 1 1} {0 1 1}}
        set ::nodes(1) {1 2 3 4 5 6 7 8}
        set ::nodes(2) {1 2 3 4 5 6 7 8}
        proc ::*createmark {args} {}
        proc ::hm_getboundingbox {args} {return {0 0 0 1 1 1}}
        proc ::hm_getelemcheckvalues {args} {
            set result {}
            foreach id $::elements {lappend result $id $::jacobian}
            return $result
        }
        proc ::hm_getvalue {args} {
            if {[lindex $args 0] eq "nodes"} {
                foreach item $args {
                    if {[string match "id=*" $item]} {return [lindex $::points [expr {[string range $item 3 end]-1}]]}
                }
            }
            set id 0; set field ""
            foreach item $args {
                if {[string match "id=*" $item]} {set id [string range $item 3 end]}
                if {[string match "dataname=*" $item]} {set field [string range $item 9 end]}
            }
            switch -- $field {
                config {return $::config}
                nodes {return $::nodes($id)}
                volume {return [lindex $::volumes [expr {$id-1}]]}
            }
            return ""
        }
        set ::params {jacobian 0.7 mesh_min_size 0.05}
    ''')
    return tcl


def call_quality(tcl):
    return tcl.eval("::ScrewBridge::qualityScrews $::elements {0 0 0 1 1 1} $::params")


def test_core_hash_and_headless_dispatch_load():
    expected = json.loads((RESOURCES / "provenance.json").read_text())["algorithm_sha256"]
    assert digest(BUNDLED_CORE) == expected
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(DRIVER))
    assert tcl.eval("llength [info commands ::ScrewBridge::dispatch]") == "1"
    tcl.call("source", "-encoding", "utf-8", str(BUNDLED_CORE))
    assert tcl.eval("llength [info commands ::Screwmesh::hexBolt]") == "1"


def test_hex8_quality_passes():
    assert call_quality(hex_fixture()) == "1"


@pytest.mark.parametrize("mutation,reason", [
    ("set ::elements {1 2}", "duplicate"),
    ("set ::jacobian 0.2", "Jacobian"),
    ("set ::config 204", "Hex8"),
    ("set ::volumes {0 1.0}", "volume"),
    ("set ::elements {}", "no screw"),
])
def test_invalid_mesh_rejected(mutation, reason):
    tcl = hex_fixture()
    tcl.eval(mutation)
    assert tcl.eval("catch {::ScrewBridge::qualityScrews $::elements {0 0 0 1 1 1} $::params} message") == "1"
    assert reason in tcl.eval("set message")


def test_bbox_mismatch_rejected():
    tcl = hex_fixture()
    assert tcl.eval("catch {::ScrewBridge::qualityScrews $::elements {0 0 0 2 1 1} $::params} message") == "1"
    assert "bbox" in tcl.eval("set message")


def test_report_quote_escapes_all_json_controls():
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(RESOURCES / "validation.tcl"))
    text = 'a\t"\\\n\x01中文'
    encoded = tcl.call("::ScrewBridge::quote", text)
    assert json.loads(encoded) == text


def test_new_entities_outside_allowed_hexes_are_rejected():
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(RESOURCES / "validation.tcl"))
    tcl.eval('''
        proc ::hm_getvalue {args} {return {1 2 3 4 5 6 7 8}}
        set initial [dict create elems {} nodes {} comps {}]
        set final [dict create elems [dict create 1 {} 2 {}] nodes {} comps {}]
    ''')
    assert tcl.eval("catch {::ScrewBridge::checkAdditions $initial $final {1}} message") == "1"
    assert "unexpected new entity elems/2" in tcl.eval("set message")


def test_structure_tet_export_suppresses_non_target_components(tmp_path):
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(RESOURCES / "validation.tcl"))
    output = tmp_path / "structure.inp"
    tcl.eval('''
        set ::suppressCalls {}
        set ::markedComps {}
        set ::unsuppress {}
        proc ::ScrewBridge::structureBaseline {namesText params} {
            return [dict create initial {} structures [dict create A [dict create component_id 1] B [dict create component_id 2]] params [dict create {*}$params]]
        }
        proc ::*createstringarray {args} {return}
        proc ::*createmark {kind mark args} {
            if {$kind eq "comps"} {set ::markedComps $args}
        }
        proc ::*tetmesh {args} {return}
        proc ::hm_answernext {value} {return}
        proc ::hm_info {args} {return "template"}
        proc ::*allsuppressoutput {value} {lappend ::suppressCalls $value}
        proc ::*marksuppressoutput {args} {set ::unsuppress $args}
        proc ::*feoutputwithdata {template path args} {
            set f [open $path w]; puts $f "inp"; close $f
        }
    ''')
    tcl.eval("::ScrewBridge::exportStructureTet {%s} {A\nB} {collapse 0.1 mesh_size 0.5 mesh_min_size 0.05 holnum 8}" % str(output).replace("\\", "/"))
    assert tcl.eval("set ::suppressCalls") == "1 0"
    assert tcl.eval("set ::markedComps") == "1 2"
    assert tcl.eval("set ::unsuppress") == "comps 1 0"
    assert output.is_file()


def tet_fixture():
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(RESOURCES / "validation.tcl"))
    tcl.eval('''
        set ::elements {1 2}
        set ::nodes(1) {1 2 3 4}
        set ::nodes(2) {1 2 3 5}
        proc ::*createmark {args} {}
        proc ::hm_getelemcheckvalues {args} {return {1 0.9 2 0.9}}
        proc ::hm_getvalue {args} {
            set id 0; set field ""
            foreach item $args {
                if {[string match "id=*" $item]} {set id [string range $item 3 end]}
                if {[string match "dataname=*" $item]} {set field [string range $item 9 end]}
            }
            switch -- $field {
                config {return 204}
                nodes {return $::nodes($id)}
                volume {return 1.0}
            }
            return ""
        }
        set ::params {jacobian 0.7}
    ''')
    return tcl


def test_structure_tet_quality_accepts_valid_tet4():
    assert tet_fixture().eval("::ScrewBridge::qualityStructureTet $::elements $::params") == "2"


def test_structure_tet_quality_rejects_duplicate_connectivity():
    tcl = tet_fixture()
    tcl.eval("set ::nodes(2) {1 2 3 4}")
    assert tcl.eval("catch {::ScrewBridge::qualityStructureTet $::elements $::params} message") == "1"
    assert "duplicate structure Tet" in tcl.eval("set message")


@pytest.mark.parametrize("imported_name", ["PLATE", "abaqus"])
def test_structure_tet_import_remaps_and_removes_imported_component(tmp_path, imported_name):
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(RESOURCES / "validation.tcl"))
    output = tmp_path / "out.hm"
    baseline = tmp_path / "baseline.tcldict"
    tcl.setvar("imported_name", imported_name)
    tcl.eval('''
        set ::comps {1 2}
        set ::names(1) PLATE
        set ::names(2) $::imported_name
        set ::elems(1) {}
        set ::elems(2) {500}
        set ::marked {}
        proc ::ScrewBridge::structureBaseline {namesText params} {
            return [dict create initial [dict create comps [dict create 1 {}]] \
                structures [dict create PLATE [dict create component_id 1]] params [dict create {*}$params]]
        }
        proc ::ScrewBridge::ids {type} {return $::comps}
        proc ::ScrewBridge::componentIds {type id} {return $::elems($id)}
        proc ::ScrewBridge::snapshot {} {return [dict create comps [dict create 1 {}] elems [dict create 500 {}] nodes {}]}
        proc ::ScrewBridge::checkRecords {records} {return}
        proc ::ScrewBridge::checkAdditions {initial final allowed} {return}
        proc ::hm_getvalue {args} {
            set id 0
            foreach item $args {
                if {[string match "id=*" $item]} {set id [string range $item 3 end]}
            }
            return $::names($id)
        }
        proc ::*createstringarray {args} {return}
        proc ::*displayimporterrors {args} {return}
        proc ::*feinputwithdata2 {args} {return}
        proc ::*setvalue {args} {
            set id 0; set name ""
            foreach item $args {
                if {[string match "id=*" $item]} {set id [string range $item 3 end]}
                if {[string match "name=*" $item]} {set name [string range $item 5 end]}
            }
            set ::names($id) $name
        }
        proc ::*createmark {kind mark args} {
            if {$kind eq "elems"} {set ::marked $args}
            if {$kind eq "comps"} {set ::markedComps $args}
        }
        proc ::*movemark {kind mark target} {
            set ::elems(1) $::marked
            set ::elems(2) {}
        }
        proc ::*deleteelementsmode {value} {return}
        proc ::*deletemark {kind mark} {
            set keep {}
            foreach id $::comps {
                if {$id ni $::markedComps} {lappend keep $id}
            }
            set ::comps $keep
        }
        proc ::hm_answernext {value} {return}
        proc ::*writefile {path flag} {
            set f [open $path w]; puts $f "saved"; close $f
        }
    ''')
    receipt = tcl.eval("::ScrewBridge::importStructureTet {input.inp} {%s} {PLATE} {holnum 8} {%s}" %
                       (str(output).replace("\\", "/"), str(baseline).replace("\\", "/")))
    assert '"success":true' in receipt
    assert tcl.eval("set ::comps") == "1"
    assert tcl.eval("set ::elems(1)") == "500"
    assert tcl.eval("dict get [::ScrewBridge::loadDict {%s}] structures PLATE elements" % str(baseline).replace("\\", "/")) == "500"