set __mesh_dir [file dirname [file normalize [info script]]]
source -encoding utf-8 [file join $__mesh_dir common.tcl]
source -encoding utf-8 [file join $__mesh_dir mixed_core.tcl]
set ::MeshBridge::Domain ::ShieldMesh
unset __mesh_dir
