# Headless bridge. Sourcing only defines procedures, never opens a model.
namespace eval ::GlassMeshBridge {
    variable scriptDir [file dirname [file normalize [info script]]]
}
source -encoding utf-8 [file join $::GlassMeshBridge::scriptDir validation.tcl]

proc ::GlassMeshBridge::progress {path stage} {
    if {$path ne ""} {writeJson $path "\{\"stage\":[quote $stage]\}"}
}
proc ::GlassMeshBridge::ensureSetTemplate {} {
    # The upstream core reads this legacy file beside the job resources. Resolve
    # the installed template here so a clean wheel needs no machine-specific ini.
    set config [file join [file dirname $::GlassMeshBridge::scriptDir] hypermesh.ini]
    if {[file exists $config]} {return}
    set root [hm_info -appinfo SPECIFIEDPATH TEMPLATES_DIR]
    set template [file join $root feoutput abaqus explicit]
    if {![file isfile $template]} {error "HyperMesh Abaqus explicit template unavailable: $template"}
    set f [open $config w]
    fconfigure $f -encoding utf-8 -translation lf
    puts $f $template
    close $f
}
proc ::GlassMeshBridge::inspect {component} {
    set rows {}
    foreach id [ids comps] {
        set name [hm_getvalue comps id=$id dataname=name]
        if {$component ne "" && $name ne $component} {continue}
        set solids [llength [componentIds solids $id]]
        set elements [llength [componentIds elems $id]]
        set eligible [expr {$solids == 1 && $elements == 0}]
        lappend rows "\{\"id\":$id,\"name\":[quote $name],\"solid_count\":$solids,\"element_count\":$elements,\"eligible\":[expr {$eligible ? {true} : {false}}]\}"
    }
    if {$component ne "" && ![llength $rows]} {error "component not found: $component"}
    return "\{\"success\":true,\"components\":\[[join $rows ,]\],\"scope\":\"counts and names only; not geometry/quality acceptance\"\}"
}
proc ::GlassMeshBridge::preflight {component params} {
    set id [findComponent $component]
    set name [hm_getvalue comps id=$id dataname=name]
    set normalized [::Glassmesh::normalizeGlassCompName $id $name]
    set ::Glassmesh::selectCompList [list $normalized]
    return $id
}
proc ::GlassMeshBridge::run {output component params baseline progressPath} {
    ::GlassMeshBridge::ensureSetTemplate
    source -encoding utf-8 [file join $::GlassMeshBridge::scriptDir Glassmesh_core.tcl]
    if {![llength [info commands Message]]} {proc ::Message {text} {puts stderr $text}}
    foreach {key variable} {mesh_size meshSize mesh_min_size meshMinSize jacobian jacobian
                           corner_size cornerSize corner_arc_factor cornerArcFactor thick_layers thickLayers
                           skip_meshed_faces skipMeshedFaces material material} {
        set ::Glassmesh::$variable [dict get $params $key]
    }
    set id [preflight $component $params]
    set initial [preservationSnapshot $id [dict get $params material]]
    hm_answernext yes
    *writefile $output 1
    if {![file exists $output] || [file size $output] == 0} {error "pre-mesh model was not saved"}
    ::GlassMeshBridge::progress $progressPath mesh
    hm_answernext yes
    ::Glassmesh::withPerfOptions {
        ::Glassmesh::generateGlassMesh
    }
    checkRecords $initial
    set count [quality $id $params]
    set coat [findComponent "TP-LENS-M-[dict get $params material]"]
    checkSets $coat $id
    set final [snapshot]
    checkAdditions $initial $final $id $coat
    saveDict $baseline [dict create initial $initial final $final solid_count $count component_id $id coat_id $coat]
    *writefile $output 1
    if {![file exists $output] || [file size $output] == 0} {error "model was not saved"}
    return "\{\"success\":true,\"saved\":true,\"meshing_status\":\"passed\",\"solid_elements\":$count,\"element_type\":\"Hex8\"\}"
}
proc ::GlassMeshBridge::validate {component params baseline} {
    set expected [loadDict $baseline]
    checkRecords [dict get $expected initial]
    checkRecords [dict get $expected final]
    set final [snapshot]
    dict for {type records} [dict get $expected final] {
        if {[dict keys [dict get $final $type]] ne [dict keys $records]} {error "entity IDs changed after independent reload: $type"}
    }
    if {[lsort [dict keys $final]] ne [lsort [dict keys [dict get $expected final]]]} {error "entity types changed after independent reload"}
    set id [dict get $expected component_id]
    if {![hm_entityinfo exist comps $id -byid]} {error "component missing after reload"}
    set count [quality $id $params]
    if {$count != [dict get $expected solid_count]} {error "solid count changed after reload"}
    checkSets [dict get $expected coat_id] $id
    return "\{\"success\":true,\"quality_passed\":true,\"structure_passed\":true,\"preservation_passed\":true,\"reload_passed\":true,\"solid_elements\":$count\}"
}
proc ::GlassMeshBridge::dispatch {operation source component params report output baseline progressPath} {
    set stage load
    if {[catch {
        if {![file exists $source]} {error "input missing"}
        hm_answernext yes
        *readfile $source
        set stage $operation
        progress $progressPath $stage
        switch -- $operation {
            inspect {set result [inspect $component]}
            run {set result [run $output $component $params $baseline $progressPath]}
            validate {set result [validate $component $params $baseline]}
            default {error "unsupported operation"}
        }
    } err opts]} {
        writeJson $report "\{\"success\":false,\"stage\":[quote $stage],\"error\":[quote $err]\}"
        return -options $opts $err
    }
    writeJson $report $result
    return $result
}
