"""Offline Tcl acceptance logic with only CAE queries replaced."""
import json
from pathlib import Path

import pytest

from glassmesh.executor import BUNDLED_CORE, DRIVER, RESOURCES
from glassmesh.core import digest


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
        set ::volume 1.0
        set ::points {{0 0 0} {1 0 0} {1 1 0} {0 1 0} {0 0 1} {1 0 1} {1 1 1} {0 1 1}}
        proc ::GlassMeshBridge::componentIds {type id} {return $::elements}
        proc ::*createmark {args} {}
        proc ::hm_getelemcheckvalues {args} {
            set result {}
            foreach id $::elements {lappend result $id $::jacobian}
            return $result
        }
        proc ::hm_getvalue {type selector field} {
            switch -- $field {
                dataname=config {return $::config}
                dataname=nodes {return {1 2 3 4 5 6 7 8}}
                dataname=volume {return $::volume}
            }
        }
        proc ::GlassMeshBridge::record {type id} {return [lindex $::points [expr {$id-1}]]}
        set ::params {mesh_min_size 0.025 jacobian 0.7 thick_layers 1}
    ''')
    return tcl


def test_core_hash_and_headless_dispatch_load():
    provenance = json.loads((RESOURCES / "provenance.json").read_text())
    expected = provenance["algorithm_sha256"]
    assert digest(BUNDLED_CORE) == expected
    assert provenance["native_end_to_end_verified"] is False
    assert "secondary 9-to-17 split" in provenance["upstream_features_included"]
    assert "corner Mapping replacement and final audit" in provenance["upstream_features_included"]
    assert "secondary 9-to-17 split" not in provenance["upstream_features_not_exposed"]
    assert "corner Mapping replacement" not in provenance["upstream_features_not_exposed"]
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(DRIVER))
    assert tcl.eval("llength [info commands ::GlassMeshBridge::dispatch]") == "1"
    tcl.call("source", "-encoding", "utf-8", str(BUNDLED_CORE))
    assert tcl.eval("llength [info commands ::Glassmesh::meshGlassSolids]") == "1"


def test_hex8_quality_passes():
    assert hex_fixture().eval("::GlassMeshBridge::quality 1 $::params") == "1"


@pytest.mark.parametrize("mutation,reason", [
    ("set ::elements {1 2}", "duplicate"),
    ("set ::jacobian 0.2", "Jacobian"),
    ("set ::config 204", "Hex8"),
    ("set ::volume 0", "volume"),
    ("dict set ::params thick_layers 4", "layer"),
    ("set ::elements {}", "no solid"),
])
def test_invalid_mesh_rejected(mutation, reason):
    tcl = hex_fixture()
    tcl.eval(mutation)
    assert tcl.eval("catch {::GlassMeshBridge::quality 1 $::params} message") == "1"
    assert reason in tcl.eval("set message")


def test_report_quote_escapes_all_json_controls():
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(RESOURCES / "validation.tcl"))
    text = 'a\t"\\\n\x01中文'
    encoded = tcl.call("::GlassMeshBridge::quote", text)
    assert json.loads(encoded) == text


def test_preflight_refuses_reserved_names_before_algorithm():
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(DRIVER))
    tcl.eval('''
        proc ::GlassMeshBridge::findComponent {name} {return 1}
        proc ::GlassMeshBridge::componentIds {type id} {return [expr {$type eq "solids" ? 1 : ""}]}
        proc ::*createmark {args} {}
        proc ::hm_getmark {args} {return 7}
    ''')
    assert tcl.eval('catch {::GlassMeshBridge::preflight TP-LENS-R-CG5 {material CG5}} message') == "1"
    assert "reserved component" in tcl.eval("set message")


def set_fixture():
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(RESOURCES / "validation.tcl"))
    tcl.eval('''
        set ::coat_elems {1 2 3 4 5 6 7 8 9 10 11 12 13 14}
        set ::solid_elems {99}
        set ::solid_nodes {1 2 3 4 5 6 7 8 9 10 11 12 13 14}
        for {set i 1} {$i <= 14} {incr i} {set ::coat_nodes($i) [list $i]}
        array set ::set_name_to_id {}
        array set ::set_id_to_name {}
        array set ::set_members {}
        set ::set_names [::GlassMeshBridge::expectedSetNames]
        set ::set_index 0
        foreach name $::set_names {
            incr ::set_index
            set ::set_name_to_id($name) $::set_index
            set ::set_id_to_name($::set_index) $name
            set ::set_members($::set_index) [list $::set_index]
        }
        proc ::GlassMeshBridge::componentIds {type id} {
            if {$type ne "elems"} {error "unexpected type $type"}
            return [expr {$id == 99 ? $::solid_elems : $::coat_elems}]
        }
        proc ::*createmark {type mark args} {
            if {$type eq "sets"} {set ::current_set $::set_name_to_id([lindex $args end])}
        }
        proc ::hm_getmark {type mark} {return [list $::current_set]}
        proc ::GlassMeshBridge::refs {type id} {
            return [dict create elems $::set_members($id)]
        }
        proc ::hm_getvalue {type selector field} {
            if {$type eq "elems" && $field eq "dataname=config"} {return 104}
            if {$type eq "elems" && $field eq "dataname=nodes"} {
                set id [lindex [split $selector =] 1]
                return [expr {[info exists ::coat_nodes($id)] ? $::coat_nodes($id) : $::solid_nodes}]
            }
            error "unexpected hm_getvalue $type $selector $field"
        }
    ''')
    return tcl


def test_final_sets_must_exactly_partition_and_couple():
    tcl = set_fixture()
    assert tcl.eval("::GlassMeshBridge::checkSets 98 99") == ""


def test_final_sets_reject_duplicate_members():
    tcl = set_fixture()
    tcl.eval('set ::set_members(2) {1 2}')
    assert tcl.eval('catch {::GlassMeshBridge::checkSets 98 99} message') == "1"
    assert "duplicate coating element" in tcl.eval("set message")


def test_final_sets_reject_missing_coating_members():
    tcl = set_fixture()
    tcl.eval('lappend ::coat_elems 15')
    assert tcl.eval('catch {::GlassMeshBridge::checkSets 98 99} message') == "1"
    assert "exactly partition" in tcl.eval("set message")


def test_final_sets_reject_uncoupled_coating_nodes():
    tcl = set_fixture()
    tcl.eval('set ::coat_nodes(2) {99}')
    assert tcl.eval('catch {::GlassMeshBridge::checkSets 98 99} message') == "1"
    assert "uncoupled coating node" in tcl.eval("set message")
