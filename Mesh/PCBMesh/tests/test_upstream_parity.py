"""PCB.tcl feature parity: retained collectors, reuse and targeted set updates."""
import json

import pytest

from pcbmesh import core, contracts, runtime


def interpreter():
    t = pytest.importorskip("tkinter").Tcl()
    t.call("source", "-encoding", "utf-8", str(runtime.RESOURCES / "driver.tcl"))
    return t


@pytest.mark.parametrize("options", [
    {"reuse_chip_mesh": 1}, {"replace_pcb_mesh": "yes"},
    {"stage": "surface", "replace_pcb_mesh": True},
    {"stage": "board", "reuse_chip_mesh": True},
    {"pad_component_names": ["PADS", "PADS"]},
])
def test_invalid_reuse_and_replacement_plans(tmp_path, options):
    source = tmp_path / "input.hm"; source.write_bytes(b"offline")
    rows = [{"component_name": "U1-R-CHIP", "direction": "TOP", "solder_height": .2, "solder_layers": 4}]
    with pytest.raises(core.MeshError):
        core.make_plan(source, tmp_path / "out.hm", "PCB", rows, **options)


def test_flag_defaults_and_fingerprint(tmp_path):
    values = contracts.validate("pcbmesh_plan", {"input_path": "input.hm", "output_path": "out.hm", "pcb_component_name": "PCB"})
    assert values["reuse_chip_mesh"] is False and values["replace_pcb_mesh"] is False
    assert values["pad_component_names"] == []
    source = tmp_path / "input.hm"; source.write_bytes(b"offline")
    rows = [{"component_name": "U1-R-CHIP", "direction": "TOP", "solder_height": .2, "solder_layers": 4}]
    plan = core.make_plan(source, tmp_path / "out.hm", "PCB", rows, reuse_chip_mesh=True, replace_pcb_mesh=True, pad_component_names=["PADS"])
    assert core.validate_plan(plan, True) == plan
    assert core.native_values(plan)["pad_components"] == ["PADS"]
    plan["reuse_chip_mesh"] = False
    with pytest.raises(core.MeshError, match="modified"):
        core.validate_plan(plan, True)


def test_cleanup_all_solder_materials_keeps_collectors_and_other_chip():
    t = interpreter()
    t.eval('''
        set ::names {1 U1-R-CHIP 2 U1-M-CHIP 3 U1-SOLDER-R-SAC305 4 U1-SOLDER-R-SAC387 5 U10-SOLDER-R-SAC305}
        set ::elements {100 1 200 2 300 3 400 4 500 5}; set ::marked {}
        proc ::MeshBridge::FindComp {name} {return 1}
        proc ::MeshBridge::Exists {type name} {return 0}
        proc ::MeshBridge::Ids {type} {if {$type eq "comps"} {return [dict keys $::names]}; return [dict keys $::elements]}
        proc ::MeshBridge::CompIds {type comp} {set ids {}; dict for {e c} $::elements {if {$c==$comp} {lappend ids $e}}; return $ids}
        proc ::hm_getvalue {type selection field} {
            set id [string range $selection 3 end]
            if {$type eq "comps"} {return [dict get $::names $id]}
            return [list [expr {$id/10}]]
        }
        proc ::hm_entityinfo {args} {return 1}
        proc ::*createmark {type mark args} {set ::marked $args}
        proc ::*deletemark {type mark} {if {$type ne "elems"} {error COLLECTOR_DELETED}; foreach e $::marked {dict unset ::elements $e}}
        set ::result [::PCBMesh::DeleteChipMesh {{TOP U1-R-CHIP auto .2 4}}]
    ''')
    assert t.eval("dict keys $::elements") == "500"
    assert t.eval("dict get $::result removed elems") == "100 200 300 400"
    assert t.eval("dict size $::names") == "5"
    assert t.eval("dict exists $::result removed comps") == "0"


def test_empty_output_collector_is_reused_without_changing_attributes():
    t = interpreter()
    t.eval('''
        proc ::MeshBridge::Exists {args} {return 1}
        proc ::MeshBridge::FindComp {args} {return 42}
        proc ::MeshBridge::CompIds {args} {return {}}
        proc ::MeshBridge::NewComp {args} {error UNEXPECTED_CREATE}
        proc ::*currentcollector {args} {set ::collector $args}
    ''')
    assert int(t.call("::PCBMesh::OutputComp", "U1-SOLDER-R-SAC305")) == 42


def test_existing_named_coat_updates_members_but_keeps_id():
    t = interpreter()
    t.eval('''
        proc ::MeshBridge::Exists {args} {return 1}
        proc ::MeshBridge::Refs {args} {return {elems 1}}
        proc ::hm_getvalue {args} {return 9}
        proc ::*setvalue {args} {set ::payload [lindex $args end]}
        set ::id [::PCBMesh::NamedSet COAT {2 3} 0 1]
    ''')
    assert int(t.getvar("::id")) == 9
    assert t.getvar("::payload") == "ids={elems 2 3}"
    assert t.eval("dict get $::PCBMesh::ChangedSets sets") == "9"
    assert t.eval("dict keys [dict get [::MeshBridge::ChangedBaseline {sets {9 old 99 foreign}} {sets 9}] sets]") == "99"


def test_reuse_path_never_remeshes_existing_chip_or_solder():
    t = interpreter()
    t.eval('''
        set ::MeshBridge::Request {reuse_chip_mesh 1 params {solder_material SAC305 jacobian .7}}
        proc ::MeshBridge::Exists {args} {return 1}
        proc ::MeshBridge::FindComp {name} {switch $name {U1-R-CHIP {return 1} U1-SOLDER-R-SAC305 {return 2} default {return 3}}}
        proc ::MeshBridge::CompIds {type id} {return [list [expr {$id*10}]]}
        proc ::MeshBridge::Quality {args} {return 1}
        proc ::MeshBridge::Progress {args} {}
        proc ::PCBMesh::CheckFilm {args} {}
        proc ::PCBMesh::NamedSet {name args} {if {[string match *COAT $name]} {return 4}; return 5}
        proc ::PCBMesh::Pads {args} {error REMESH_ATTEMPTED}
        proc ::PCBMesh::Offset {args} {error OFFSET_ATTEMPTED}
        set ::result [::PCBMesh::ChipAndSolder 7 {TOP U1-R-CHIP auto .2 4}]
    ''')
    action = json.loads(t.call("::MeshBridge::OperationJson", t.getvar("::result")))[0]
    assert action == {"chip": "U1-R-CHIP", "solder": "reused", "body": "reused", "film": "reused"}


def test_dangling_foreign_reference_is_rejected():
    t = interpreter()
    t.eval('''proc ::hm_getreferencedentities {args} {return elems}; proc ::hm_getmark {args} {return 99}; proc ::hm_entityinfo {args} {return 0}''')
    assert t.eval("catch {::MeshBridge::Refs sets 1} message") == "1"
    assert "Dangling reference" in t.getvar("message")
