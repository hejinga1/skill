# Headless bridge. Sourcing only defines procedures, never opens a model or runs a mesh step.
namespace eval ::FPCMeshBridge {
    variable scriptDir [file dirname [file normalize [info script]]]
}
source -encoding utf-8 [file join $::FPCMeshBridge::scriptDir validation.tcl]

proc ::FPCMeshBridge::progress {path stage} {
    if {$path ne ""} {writeJson $path "\{\"stage\":[quote $stage]\}"}
}
proc ::FPCMeshBridge::componentsFromArg {text} {
    set names {}
    foreach line [split [string map [list "\r\n" "\n" "\r" "\n"] $text] "\n"] {
        set line [string trim $line]
        if {$line ne ""} {lappend names $line}
    }
    return $names
}
proc ::FPCMeshBridge::ensureCore {} {
    if {[llength [info commands ::FPCmesh::SolidMesh]]} {return}
    source -encoding utf-8 [file join $::FPCMeshBridge::scriptDir fpc_core.tcl]
}
proc ::FPCMeshBridge::applyParams {params} {
    set values [dict create {*}$params]
    foreach {key variable} {
        mesh_size meshSize mesh_min_size meshMinSize jacobian jacobian
        angle_quad_max angleQuadMax angle_quad_min angleQuadMin
        angle_tria_max angleTriaMax angle_tria_min angleTriaMin
        thick_layers thickLayers
    } {
        if {[dict exists $values $key]} {set ::FPCmesh::$variable [dict get $values $key]}
    }
    return $values
}
proc ::FPCMeshBridge::checkReservedComponents {} {
    foreach name {tempfpc tempfpcsolid} {
        *createmark comps 1 "by name only" $name
        if {[llength [hm_getmark comps 1]]} {error "reserved scratch component already exists: $name"}
    }
    foreach id [ids comps] {
        set name [hm_getvalue comps id=$id dataname=name]
        if {[string match FPC_FAILED_* $name]} {error "failed-work component already exists: $name"}
    }
}
proc ::FPCMeshBridge::preflight {components} {
    if {![llength $components]} {error "no target components"}
    if {[llength [lsort -unique $components]] != [llength $components]} {error "duplicate target component"}
    foreach name $components {
        set id [findComponent $name]
        set solids [componentIds solids $id]
        if {![llength $solids]} {error "component has no solids: $name"}
        if {[llength [componentIds elems $id]]} {error "component already contains elements: $name"}
    }
    checkReservedComponents
    return 1
}
proc ::FPCMeshBridge::inspect {componentsText} {
    ensureCore
    set wanted [componentsFromArg $componentsText]
    if {[llength $wanted]} {
        foreach name $wanted {
            findComponent $name
        }
    }
    set scratch {}
    foreach name {tempfpc tempfpcsolid} {
        *createmark comps 1 "by name only" $name
        if {[llength [hm_getmark comps 1]]} {lappend scratch $name}
    }
    foreach id [ids comps] {
        set name [hm_getvalue comps id=$id dataname=name]
        if {[string match FPC_FAILED_* $name]} {lappend scratch $name}
    }
    set rows {}
    foreach id [ids comps] {
        set name [hm_getvalue comps id=$id dataname=name]
        if {[llength $wanted] && [lsearch -exact $wanted $name] < 0} {continue}
        set solids [componentIds solids $id]
        set elements [componentIds elems $id]
        set thicknessRows {}
        set thinCount 0
        foreach sid $solids {
            set thickness ""
            if {![catch {::FPCmesh::SolidThickness $sid} thickness] && $thickness ne ""} {
                incr thinCount
                lappend thicknessRows "\{\"id\":$sid,\"thickness\":$thickness\}"
            }
        }
        set reasons {}
        if {![llength $solids]} {lappend reasons no_solids}
        if {[llength $elements]} {lappend reasons has_elements}
        if {$thinCount == 0} {lappend reasons thin_wall_not_detected}
        if {[llength $scratch]} {lappend reasons scratch_component_exists}
        set eligible [expr {[llength $solids] > 0 && [llength $elements] == 0 && $thinCount > 0 && ![llength $scratch]}]
        set reasonJson {}
        foreach r $reasons {lappend reasonJson [quote $r]}
        lappend rows "\{\"id\":$id,\"name\":[quote $name],\"solid_count\":[llength $solids],\"element_count\":[llength $elements],\"thin_wall_solids\":\[[join $thicknessRows ,]\],\"eligible\":[expr {$eligible ? {true} : {false}}],\"reasons\":\[[join $reasonJson ,]\]\}"
    }
    if {[llength $wanted] && ![llength $rows]} {error "no matching components"}
    return "\{\"success\":true,\"components\":\[[join $rows ,]\],\"scope\":\"counts, names and thin-wall query only; not geometry or quality acceptance\"\}"
}

proc ::FPCMeshBridge::arcRecord {arc} {
    return [dict create center [dict get $arc center] radius [dict get $arc radius] \
        normal [dict get $arc normal] u [dict get $arc u] v [dict get $arc v] \
        sweep [dict get $arc sweep] length [dict get $arc length] \
        closed [dict get $arc closed] tolerance [dict get $arc tolerance] \
        required [dict get $arc required]]
}

proc ::FPCMeshBridge::run {output componentsText params baseline progressPath} {
    ensureCore
    if {![llength [info commands Message]]} {proc ::Message {text} {puts stderr $text}}
    set components [componentsFromArg $componentsText]
    ::FPCmesh::InitVars 1
    # Batch mode: suppress interactive Message dialogs; warnings are collected in issues.
    set ::FPCmesh::quiet 1
    set ::FPCmesh::verbose 0
    applyParams $params
    ::FPCmesh::ValidateParams
    # Store the effective (possibly clamped) parameters, not the requested ones.
    set values [dict create \
        mesh_size $::FPCmesh::meshSize mesh_min_size $::FPCmesh::meshMinSize \
        jacobian $::FPCmesh::jacobian angle_quad_max $::FPCmesh::angleQuadMax \
        angle_quad_min $::FPCmesh::angleQuadMin angle_tria_max $::FPCmesh::angleTriaMax \
        angle_tria_min $::FPCmesh::angleTriaMin thick_layers $::FPCmesh::thickLayers]
    preflight $components
    set ::FPCmesh::selectCompList $components

    set solidList {}
    set solidComp {}
    set compIds {}
    foreach name $components {
        set cid [findComponent $name]
        dict set compIds $name $cid
        foreach sid [componentIds solids $cid] {lappend solidList $sid; dict set solidComp $sid $name}
    }

    set initial [snapshot]
    set records {}
    set quality {}
    set allHex {}
    set compSummary {}
    foreach name $components {dict set compSummary $name {}}

    set ::FPCmesh::issues {}
    foreach solid $solidList {
        progress $progressPath clean
        set rc [catch {
            if {![::FPCmesh::GeomCleanSolids [list $solid]]} {error "geometry clean produced no source surfaces"}
            if {![info exists ::FPCmesh::geomTopSurfs($solid)] || [llength $::FPCmesh::geomTopSurfs($solid)] == 0} {
                error "no source surfaces after geometry clean"
            }
            progress $progressPath hardpoints
            ::FPCmesh::AddHardPoints
            progress $progressPath surface
            if {![::FPCmesh::SurfMesh]} {error "surface meshing did not complete"}
            progress $progressPath solids
            if {![::FPCmesh::SolidMesh]} {error "solid meshing did not complete"}
            if {[llength $::FPCmesh::failedSolids]} {error "solid reported a meshing failure"}
            if {![info exists ::FPCmesh::geomHexes($solid)] || ![llength $::FPCmesh::geomHexes($solid)]} {
                error "no hex elements were created"
            }
        } err opts]
        if {$rc} {error "solid $solid: $err"}

        set mine [lsort -integer $::FPCmesh::geomHexes($solid)]
        set compName [dict get $solidComp $solid]
        set cid [dict get $compIds $compName]
        set arcs {}
        if {[info exists ::FPCmesh::geomCircleArcs($solid)]} {
            foreach arc $::FPCmesh::geomCircleArcs($solid) {lappend arcs [arcRecord $arc]}
        }
        set ratio ""
        if {[info exists ::FPCmesh::geomQuality($solid)]} {set ratio [lindex $::FPCmesh::geomQuality($solid) 1]}
        dict set records $solid [dict create component $compName component_id $cid \
            thickness $::FPCmesh::geomThickness($solid) volume $::FPCmesh::geomVolume($solid) \
            hexes $mine surface_count [llength $::FPCmesh::geomTopSurfs($solid)] \
            arcs $arcs volume_ratio $ratio]
        dict lappend compSummary $compName {*}$mine
        lappend allHex {*}$mine
    }
    foreach name [dict keys $compSummary] {
        dict set compSummary $name [lsort -unique -integer [dict get $compSummary $name]]
    }

    checkReservedComponents
    progress $progressPath write
    set final [snapshot]
    saveDict $baseline [dict create initial $initial solids $records components $compSummary \
        component_ids $compIds params $values total_hex [lsort -integer $allHex] \
        solid_count [llength $solidList]]
    *writefile $output 1
    if {![file exists $output] || [file size $output] == 0} {error "model was not saved"}

    set rows {}
    foreach name $components {
        lappend rows "[quote $name]:[llength [dict get $compSummary $name]]"
    }
    return "\{\"success\":true,\"saved\":true,\"meshing_status\":\"passed\",\"solid_count\":[llength $solidList],\"hex_elements\":[llength $allHex],\"per_component\":\{[join $rows ,]\}\}"
}

proc ::FPCMeshBridge::validate {componentsText params baseline} {
    set expected [loadDict $baseline]
    set params [dict get $expected params]
    set components [componentsFromArg $componentsText]
    if {[llength [dict get $expected component_ids]] == 0} {error "baseline has no target components"}
    if {[llength $components] && [lsort $components] ne [lsort [dict keys [dict get $expected component_ids]]]} {
        error "requested components differ from the frozen baseline"
    }
    set initial [dict get $expected initial]
    checkRecords $initial
    checkNoScratchComponents

    set allHex {}
    set rows {}
    dict for {solid record} [dict get $expected solids] {
        if {![hm_entityinfo exist solids $solid -byid]} {error "original solid missing after reload: $solid"}
        lassign [qualitySolid $solid $record $params] count ratio
        lappend allHex {*}[dict get $record hexes]
        lappend rows "\{\"solid_id\":$solid,\"component\":[quote [dict get $record component]],\"hex_elements\":$count,\"volume_ratio\":[format %.6f $ratio]\}"
    }
    foreach name [dict keys [dict get $expected component_ids]] {
        set id [findComponent $name]
        if {$id != [dict get $expected component_ids $name]} {error "component id changed after reload: $name"}
        set actual [componentIds elems $id]
        set wanted [dict get $expected components $name]
        if {[lsort -integer $actual] ne [lsort -integer $wanted]} {error "component element set changed: $name"}
    }
    set final [snapshot]
    if {[lsort [dict keys $final]] ne [lsort [dict keys $initial]]} {error "entity types changed after reload"}
    checkAdditions $initial $final $allHex
    return "\{\"success\":true,\"quality_passed\":true,\"arc_passed\":true,\"structure_passed\":true,\"preservation_passed\":true,\"reload_passed\":true,\"solid_count\":[dict get $expected solid_count],\"hex_elements\":[llength $allHex],\"solids\":\[[join $rows ,]\]\}"
}

proc ::FPCMeshBridge::dispatch {operation source components params report output baseline progressPath} {
    set stage load
    if {[catch {
        if {![file exists $source]} {error "input missing"}
        hm_answernext yes
        *readfile $source
        progress $progressPath $stage
        switch -- $operation {
            inspect {set result [inspect $components]}
            run {set result [run $output $components $params $baseline $progressPath]}
            validate {set result [validate $components $params $baseline]}
            default {error "unsupported operation"}
        }
    } err opts]} {
        writeJson $report "\{\"success\":false,\"stage\":[quote $stage],\"error\":[quote $err]\}"
        return -options $opts $err
    }
    writeJson $report $result
    return $result
}
