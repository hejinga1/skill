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
    if {![file isdirectory $template]} {error "HyperMesh Abaqus explicit template unavailable: $template"}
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
        set eligible [expr {$solids == 1 && $elements == 0 && [string match TP-LENS-R-* $name]}]
        lappend rows "\{\"id\":$id,\"name\":[quote $name],\"solid_count\":$solids,\"element_count\":$elements,\"eligible\":[expr {$eligible ? {true} : {false}}]\}"
    }
    if {$component ne "" && ![llength $rows]} {error "component not found: $component"}
    return "\{\"success\":true,\"components\":\[[join $rows ,]\],\"scope\":\"counts and names only; not geometry/quality acceptance\"\}"
}
proc ::GlassMeshBridge::preflight {component params} {
    set id [findComponent $component]
    if {$component ne "TP-LENS-R-[dict get $params material]"} {
        error "algorithm requires exact TP-LENS-R-material component name; no implicit rename"
    }
    if {[llength [componentIds solids $id]] != 1 || [llength [componentIds elems $id]] != 0} {
        error "requires a single uncut, unmeshed glass solid"
    }
    foreach name [list tempcomp "TP-LENS-M-[dict get $params material]"] {
        *createmark comps 1 "by name only" $name
        if {[llength [hm_getmark comps 1]]} {error "reserved component already exists: $name"}
    }
    foreach name [expectedSetNames] {
        *createmark sets 1 "by name only" $name
        if {[llength [hm_getmark sets 1]]} {error "reserved output set already exists: $name"}
    }
    return $id
}
proc ::GlassMeshBridge::run {output component params baseline progressPath} {
    ::GlassMeshBridge::ensureSetTemplate
    source -encoding utf-8 [file join $::GlassMeshBridge::scriptDir Glassmesh_core.tcl]
    if {![llength [info commands Message]]} {proc ::Message {text} {puts stderr $text}}
    set id [preflight $component $params]
    set initial [snapshot]
    foreach {key variable} {mesh_size meshSize mesh_min_size meshMinSize jacobian jacobian
                           corner_size cornerSize corner_arc_factor cornerArcFactor thick_layers thickLayers
                           skip_meshed_faces skipMeshedFaces material material} {
        set ::Glassmesh::$variable [dict get $params $key]
    }
    set ::Glassmesh::selectCompList [list $component]
    ::Glassmesh::withPerfOptions {
        foreach {stage procedure} {split splitGlass seams suppressGlassSeams secondary_split splitSecondaryRegions
                                   hardpoints addCornerHardPoints surface meshGlassFaces solids finishGlassMesh} {
            ::GlassMeshBridge::progress $progressPath $stage
            ::Glassmesh::withPreservedMarks { ::Glassmesh::$procedure }
        }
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
    set id [findComponent $component]
    if {$id != [dict get $expected component_id]} {error "component ID changed after reload"}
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
