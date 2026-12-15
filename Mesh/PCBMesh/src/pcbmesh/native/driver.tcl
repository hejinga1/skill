# Packaged native driver; no external PluginResourcePack or Tk is required.
set __mesh_dir [file dirname [file normalize [info script]]]
source -encoding utf-8 [file join $__mesh_dir common.tcl]
source -encoding utf-8 [file join $__mesh_dir pcb_core.tcl]
set ::MeshBridge::Domain ::PCBMesh
unset __mesh_dir
