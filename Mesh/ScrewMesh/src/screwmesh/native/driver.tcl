# Headless bridge. Sourcing only defines procedures, never opens a model or runs a mesh step.
namespace eval ::ScrewBridge {
    variable scriptDir [file dirname [file normalize [info script]]]
}
source -encoding utf-8 [file join $::ScrewBridge::scriptDir validation.tcl]
source -encoding utf-8 [file join $::ScrewBridge::scriptDir source_adapter.tcl]

proc ::ScrewBridge::progress {path stage} {
    if {$path ne ""} {writeJson $path "\{\"stage\":[quote $stage]\}"}
}
proc ::ScrewBridge::componentsFromArg {text} {
    set names {}
    foreach line [split [string map [list "\r\n" "\n" "\r" "\n"] $text] "\n"] {
        set line [string trim $line]
        if {$line ne ""} {lappend names $line}
    }
    return $names
}
proc ::ScrewBridge::listDiff {a b} {
    set out {}
    foreach x $a {if {[lsearch -exact $b $x] < 0} {lappend out $x}}
    return $out
}
proc ::ScrewBridge::ensureCore {} {
    if {![llength [info commands ::Screwmesh::hexBolt]]} {
        source -encoding utf-8 [file join $::ScrewBridge::scriptDir screw_core.tcl]
    }
    if {![llength [info commands ::Screwmesh::ScrewMesh]]} {
        source -encoding utf-8 [file join $::ScrewBridge::scriptDir structure_tet.tcl]
    }
}
proc ::ScrewBridge::applyParams {params} {
    set values [dict create {*}$params]
    foreach {key variable} {mesh_size meshSize mesh_min_size meshMinSize collapse collapse holnum holnum} {
        if {[dict exists $values $key]} {set ::Screwmesh::$variable [dict get $values $key]}
    }
    return $values
}
proc ::ScrewBridge::preflight {screws structures} {
    if {![llength $screws]} {error "no screw components"}
    foreach name [lsort -unique $screws] {
        set cid [findComponent $name]
        if {[llength [componentIds elems $cid]]} {error "screw component already contains elements: $name"}
    }
    foreach name [lsort -unique $structures] {
        set cid [findComponent $name]
        if {[llength [componentIds elems $cid]]} {error "structure component already contains elements: $name"}
    }
    foreach name $screws {
        if {[lsearch -exact $structures $name] >= 0} {error "screw and structure components overlap: $name"}
    }
    return 1
}
proc ::ScrewBridge::inspect {componentsText} {
    ensureCore
    set wanted [componentsFromArg $componentsText]
    if {[llength $wanted]} {
        foreach name $wanted {findComponent $name}
    }
    set rows {}
    foreach id [ids comps] {
        set name [hm_getvalue comps id=$id dataname=name]
        if {[llength $wanted] && [lsearch -exact $wanted $name] < 0} {continue}
        set solids [componentIds solids $id]
        set elements [componentIds elems $id]
        set hasGeom 0
        foreach kind {solids surfs lines points} {if {[llength [componentIds $kind $id]]} {set hasGeom 1; break}}
        set boltCount 0
        if {$hasGeom} {catch {set boltCount [llength [::Screwmesh::extractBolts $name]]}}
        *createmark comps 1 $name
        set bbox [hm_getboundingbox comps 1 2 0 0]
        set screwEligible [expr {$boltCount > 0 && [llength $elements] == 0}]
        set structureEligible [expr {$hasGeom && [llength $elements] == 0}]
        lappend rows "\{\"id\":$id,\"name\":[quote $name],\"solid_count\":[llength $solids],\"element_count\":[llength $elements],\"bolt_count\":$boltCount,\"bbox\":\[[join $bbox ,]\],\"eligible_screw\":[expr {$screwEligible ? {true} : {false}}],\"eligible_structure\":[expr {$structureEligible ? {true} : {false}}]\}"
    }
    if {[llength $wanted] && ![llength $rows]} {error "no matching components"}
    return "\{\"success\":true,\"components\":\[[join $rows ,]\],\"scope\":\"counts, names and detected bolts only; not geometry or quality acceptance\"\}"
}
proc ::ScrewBridge::run {output componentsText params baseline progressPath structuresText} {
    ensureCore
    if {![llength [info commands Message]]} {proc ::Message {text} {puts stderr $text}}
    set screws [componentsFromArg $componentsText]
    set structures [componentsFromArg $structuresText]
    applyParams $params
    set values [dict create {*}$params]
    set headLayers [expr {[dict exists $values head_layers] ? [dict get $values head_layers] : 1}]
    preflight $screws $structures
    set initial [snapshot]
    set records {}
    set allHex {}
    set beforeByName {}
    set boltsByName {}
    foreach name $screws {
        set cid [findComponent $name]
        set bolts [::Screwmesh::extractBolts $name]
        if {![llength $bolts]} {error "no bolts detected in component: $name"}
        dict set beforeByName $name [componentIds elems $cid]
        dict set boltsByName $name $bolts
    }
    set ::Screwmesh::selectScewCompList $screws
    set ::Screwmesh::selectCompList $structures
    progress $progressPath screws
    set code [catch {set count [::Screwmesh::GenScrewAndHole $screws $structures $::Screwmesh::meshSize $headLayers]} err]
    if {$code} {error "screw meshing failed: $err"}
    if {$count <= 0} {error "screw meshing produced no bolts"}
    foreach name $screws {
        set cid [findComponent $name]
        set after [componentIds elems $cid]
        set mine [lsort -integer [listDiff $after [dict get $beforeByName $name]]]
        if {![llength $mine]} {error "screw meshing produced no elements for $name"}
        *createmark elems 1 {*}$mine
        set bbox [hm_getboundingbox elems 1 2 0 0]
        dict set records $name [dict create component_id $cid bolt_count [llength [dict get $boltsByName $name]] elements $mine bbox $bbox]
        lappend allHex {*}$mine
    }
    progress $progressPath write
    set final [snapshot]
    saveDict $baseline [dict create initial $initial screws $records \
        structure_names $structures params [dict create {*}$params] \
        total_hex [lsort -integer $allHex]]
    *writefile $output 1
    if {![file exists $output] || [file size $output] == 0} {error "model was not saved"}
    set totalBolts 0
    set rows {}
    dict for {name record} $records {
        incr totalBolts [dict get $record bolt_count]
        lappend rows "[quote $name]:\{\"bolts\":[dict get $record bolt_count],\"elements\":[llength [dict get $record elements]]\}"
    }
    return "\{\"success\":true,\"saved\":true,\"meshing_status\":\"passed\",\"screw_components\":[llength $screws],\"bolts\":$totalBolts,\"hex_elements\":[llength $allHex],\"per_component\":\{[join $rows ,]\}\}"
}
proc ::ScrewBridge::validate {componentsText params baseline structuresText} {
    set expected [loadDict $baseline]
    set params [dict get $expected params]
    checkRecords [dict get $expected initial]
    set allHex {}
    set rows {}
    dict for {name record} [dict get $expected screws] {
        set cid [findComponent $name]
        if {$cid != [dict get $record component_id]} {error "screw component id changed after reload: $name"}
        set actual [componentIds elems $cid]
        set wanted [dict get $record elements]
        if {[lsort -integer $actual] ne [lsort -integer $wanted]} {error "screw component element set changed: $name"}
        set count [qualityScrews $wanted [dict get $record bbox] $params]
        lappend allHex {*}$wanted
        lappend rows "\{\"component\":[quote $name],\"bolts\":[dict get $record bolt_count],\"hex_elements\":$count\}"
    }
    foreach name [dict get $expected structure_names] {findComponent $name}
    set final [snapshot]
    if {[lsort [dict keys $final]] ne [lsort [dict keys [dict get $expected initial]]]} {error "entity types changed after reload"}
    checkAdditions [dict get $expected initial] $final $allHex
    return "\{\"success\":true,\"quality_passed\":true,\"structure_passed\":true,\"preservation_passed\":true,\"reload_passed\":true,\"hex_elements\":[llength $allHex],\"components\":\[[join $rows ,]\]\}"
}
proc ::ScrewBridge::dispatch {operation source components params report output baseline progressPath args} {
    set stage load
    if {[catch {
        if {![file exists $source]} {error "input missing"}
        hm_answernext yes
        *readfile $source
        progress $progressPath $stage
        set structuresText [lindex $args 0]
        switch -- $operation {
            inspect {set result [inspect $components]}
            run {set result [run $output $components $params $baseline $progressPath $structuresText]}
            run_structure_tet {set result [runOriginalStructureTet $output $components $params $baseline [lindex $args 1] [lindex $args 2]]}
            validate {set result [validate $components $params $baseline $structuresText]}
            default {error "unsupported operation"}
        }
    } err opts]} {
        writeJson $report "\{\"success\":false,\"stage\":[quote $stage],\"error\":[quote $err]\}"
        return -options $opts $err
    }
    writeJson $report $result
    return $result
}
