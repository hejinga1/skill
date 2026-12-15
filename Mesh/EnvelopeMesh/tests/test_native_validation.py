"""Offline Tcl acceptance logic with only CAE queries replaced."""
import json

import pytest

from envelopemesh.core import digest
from envelopemesh.executor import BUNDLED_CORE, DRIVER, RESOURCES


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
        set ::params {thick_layers 1 jacobian 0.7 mesh_min_size 0.05}
    ''')
    return tcl


def call_quality(tcl):
    return tcl.eval("::EnvelopeBridge::qualityBlock $::elements {0 0 0 1 1 1} $::params")


def test_core_hash_and_headless_dispatch_load():
    expected = json.loads((RESOURCES / "provenance.json").read_text())["algorithm_sha256"]
    assert digest(BUNDLED_CORE) == expected
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(DRIVER))
    assert tcl.eval("llength [info commands ::EnvelopeBridge::dispatch]") == "1"
    tcl.call("source", "-encoding", "utf-8", str(BUNDLED_CORE))
    assert tcl.eval("llength [info commands ::Envelope::MakeBlockMesh]") == "1"


def test_hex8_quality_passes():
    assert call_quality(hex_fixture()) == "1 1.0"


@pytest.mark.parametrize("mutation,reason", [
    ("set ::elements {1 2}", "duplicate"),
    ("set ::jacobian 0.2", "Jacobian"),
    ("set ::config 204", "Hex8"),
    ("set ::volumes {0 1.0}", "volume"),
    ("set ::elements {}", "no envelope"),
])
def test_invalid_mesh_rejected(mutation, reason):
    tcl = hex_fixture()
    tcl.eval(mutation)
    assert tcl.eval("catch {::EnvelopeBridge::qualityBlock $::elements {0 0 0 1 1 1} $::params} message") == "1"
    assert reason in tcl.eval("set message")


def test_bbox_or_volume_mismatch_rejected():
    tcl = hex_fixture()
    assert tcl.eval("catch {::EnvelopeBridge::qualityBlock $::elements {0 0 0 2 1 1} $::params} message") == "1"
    assert "bbox" in tcl.eval("set message")
    tcl = hex_fixture()
    tcl.eval("set ::volumes {0.5}")
    assert tcl.eval("catch {::EnvelopeBridge::qualityBlock $::elements {0 0 0 1 1 1} $::params} message") == "1"
    assert "volume ratio" in tcl.eval("set message")


def test_report_quote_escapes_all_json_controls():
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(RESOURCES / "validation.tcl"))
    text = 'a\t"\\\n\x01中文'
    encoded = tcl.call("::EnvelopeBridge::quote", text)
    assert json.loads(encoded) == text


def test_new_entities_outside_allowed_hexes_are_rejected():
    tcl = interpreter()
    tcl.call("source", "-encoding", "utf-8", str(RESOURCES / "validation.tcl"))
    tcl.eval('''
        proc ::hm_getvalue {args} {return {1 2 3 4 5 6 7 8}}
        set initial [dict create elems {} nodes {} comps {}]
        set final [dict create elems [dict create 1 {} 2 {}] nodes {} comps {}]
    ''')
    assert tcl.eval("catch {::EnvelopeBridge::checkAdditions $initial $final {1}} message") == "1"
    assert "unexpected new entity elems/2" in tcl.eval("set message")