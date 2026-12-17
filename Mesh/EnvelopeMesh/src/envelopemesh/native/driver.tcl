# Headless bridge. Sourcing only defines procedures, never opens a model or runs a mesh step.
namespace eval ::EnvelopeBridge {
    variable scriptDir [file dirname [file normalize [info script]]]
}
source -encoding utf-8 [file join $::EnvelopeBridge::scriptDir validation.tcl]

proc ::EnvelopeBridge::progress {path stage} {
    if {$path ne ""} {writeJson $path "\{\"stage\":[quote $stage]\}"}
}
proc ::EnvelopeBridge::componentsFromArg {text} {
    set names {}
    foreach line [split [string map [list "\r\n" "\n" "\r" "\n"] $text] "\n"] {
        set line [string trim $line]
        if {$line ne ""} {lappend names $line}
    }
    return $names
}
proc ::EnvelopeBridge::idsFromArg {text} {
    set ids {}
    foreach item [split [string map [list ";" "," "\n" "," " " ","] $text] ","] {
        set item [string trim $item]
        if {$item ne "" && [string is integer -strict $item]} {lappend ids $item}
    }
    return $ids
}
proc ::EnvelopeBridge::listDiff {a b} {
    set out {}
    foreach x $a {if {[lsearch -exact $b $x] < 0} {lappend out $x}}
    return $out
}
proc ::EnvelopeBridge::ensureCore {} {
    if {[llength [info commands ::Envelope::MakeBlockMesh]]} {return}
    source -encoding utf-8 [file join $::EnvelopeBridge::scriptDir envelope_core.tcl]
}
proc ::EnvelopeBridge::applyParams {params} {
    set values [dict create {*}$params]
    set ::Envelope::meshSize 0.5
    set ::Envelope::meshMinSize 0.025
    set ::Envelope::jacobian 0.7
    set ::Envelope::minLayers 2
    set ::Envelope::orientation auto
    set ::Envelope::angle 0.0
    set ::Envelope::adaptOblique 1
    foreach {key variable} {mesh_size meshSize mesh_min_size meshMinSize jacobian jacobian min_layers minLayers orientation orientation angle angle adapt_oblique adaptOblique} {
        if {[dict exists $values $key]} {set ::Envelope::$variable [dict get $values $key]}
    }
    return $values
}
proc ::EnvelopeBridge::checkReservedComponents {} {
    foreach id [ids comps] {
        set name [hm_getvalue comps id=$id dataname=name]
        if {[string match _envTmp* $name]} {error "reserved scratch component already exists: $name"}
    }
}
proc ::EnvelopeBridge::compBbox {name} {
    *createmark comps 1 $name
    return [hm_getboundingbox comps 1 2 0 0]
}
proc ::EnvelopeBridge::solidBbox {sid} {
    *createmark solids 1 $sid
    return [hm_getboundingbox solids 1 1 0 0]
}
proc ::EnvelopeBridge::collectTargets {mode components solidIds} {
    checkReservedComponents
    set targets {}
    set compIds {}
    if {$mode eq "components"} {
        if {![llength $components]} {error "components mode requires at least one component name"}
        foreach name $components {
            set cid [findComponent $name]
            set bbox [compBbox $name]
            lappend targets [dict create kind component component $name component_id $cid target_id "" bbox $bbox]
            dict set compIds $name $cid
        }
    } elseif {$mode eq "solids"} {
        if {![llength $solidIds]} {error "solids mode requires at least one solid id"}
        foreach sid $solidIds {
            if {![hm_entityinfo exist solids $sid -byid]} {error "solid not found: $sid"}
            set cid [hm_getvalue solids id=$sid dataname=collector]
            if {$cid eq ""} {error "solid has no collector: $sid"}
            set name [hm_getvalue comps id=$cid dataname=name]
            set bbox [solidBbox $sid]
            lappend targets [dict create kind solid component $name component_id $cid target_id $sid bbox $bbox]
            dict set compIds $name $cid
        }
    } else {
        error "mode must be components or solids"
    }
    foreach name [dict keys $compIds] {
        set cid [dict get $compIds $name]
        if {[llength [componentIds elems $cid]]} {error "target component already contains elements: $name"}
    }
    return [list $targets $compIds]
}
proc ::EnvelopeBridge::inspect {componentsText solidIdsText} {
    ensureCore
    set wanted [componentsFromArg $componentsText]
    set solidWanted [idsFromArg $solidIdsText]
    set compRows {}
    set solidsRows {}
    set rows {}
    foreach id [ids comps] {
        set name [hm_getvalue comps id=$id dataname=name]
        if {[llength $wanted] && [lsearch -exact $wanted $name] < 0} {continue}
        set solids [componentIds solids $id]
        set elements [componentIds elems $id]
        set bbox [compBbox $name]
        set hasGeom 0
        foreach kind {solids surfs lines points} {if {[llength [componentIds $kind $id]]} {set hasGeom 1; break}}
        set eligible [expr {$hasGeom && [llength $elements] == 0 && ![string match _envTmp* $name]}]
        lappend rows "\{\"id\":$id,\"name\":[quote $name],\"solid_count\":[llength $solids],\"element_count\":[llength $elements],\"bbox\":\[[join $bbox ,]\],\"eligible\":[expr {$eligible ? {true} : {false}}]\}"
    }
    foreach sid [ids solids] {
        if {[llength $solidWanted] && [lsearch -exact $solidWanted $sid] < 0} {continue}
        set cid [hm_getvalue solids id=$sid dataname=collector]
        set name ""
        set count 0
        if {$cid ne ""} {
            set name [hm_getvalue comps id=$cid dataname=name]
            set count [llength [componentIds elems $cid]]
        }
        set bbox [solidBbox $sid]
        set eligible [expr {$cid ne "" && $count == 0 && ![string match _envTmp* $name]}]
        lappend solidsRows "\{\"id\":$sid,\"collector\":[quote $name],\"collector_id\":[expr {$cid eq "" ? 0 : $cid}],\"bbox\":\[[join $bbox ,]\],\"eligible\":[expr {$eligible ? {true} : {false}}]\}"
    }
    return "\{\"success\":true,\"components\":\[[join $rows ,]\],\"solids\":\[[join $solidsRows ,]\],\"scope\":\"counts, names and bounding boxes only; not geometry or quality acceptance\"\}"
}
proc ::EnvelopeBridge::cleanupTargetFailure {before} {
    set newElems [listDiff [ids elems] [dict get $before elems]]
    if {[llength $newElems]} {*createmark elems 1 {*}$newElems; *deletemark elems 1}
    set newNodes [listDiff [ids nodes] [dict get $before nodes]]
    if {[llength $newNodes]} {
        *clearmark nodes 1; *clearmark nodes 2; *clearlist nodes 1; *clearlist nodes 2
        foreach n $newNodes {*nodeaddtempmark $n}
        *createmark nodes 1 {*}$newNodes; *nodemarkcleartempmark 1; *deletemark nodes 1
    }
    set newSolids [listDiff [ids solids] [dict get $before solids]]
    if {[llength $newSolids]} {*createmark solids 1 {*}$newSolids; *deletemark solids 1}
    set newComps [listDiff [ids comps] [dict get $before comps]]
    if {[llength $newComps]} {
        *deleteelementsmode 0
        *createmark comps 1 {*}$newComps; *deletemark comps 1
        *deleteelementsmode 3
    }
    foreach type {elems nodes solids comps} {
        if {[llength [listDiff [ids $type] [dict get $before $type]]]} {error "failed target cleanup incomplete: $type"}
    }
}
proc ::EnvelopeBridge::run {output componentsText params baseline progressPath modeText solidIdsText {allowPartialText 0}} {
    ensureCore
    if {![llength [info commands Message]]} {proc ::Message {text} {puts stderr $text}}
    set components [componentsFromArg $componentsText]
    set solidIds [idsFromArg $solidIdsText]
    set mode [expr {$modeText eq "" ? "components" : $modeText}]
    set allowPartial [expr {$allowPartialText eq "1"}]
    applyParams $params
    set ::Envelope::tempSeq 0
    lassign [collectTargets $mode $components $solidIds] targets compIds
    set initial [snapshot]
    set records {}
    set compSummary {}
    foreach name [dict keys $compIds] {dict set compSummary $name {}}
    set allHex {}
    set targetResults {}
    set succeeded 0
    set failed 0
    foreach target $targets {
        progress $progressPath envelope
        set kind [dict get $target kind]
        set name [dict get $target component]
        set cid [dict get $target component_id]
        set bbox [dict get $target bbox]
        set before [componentIds elems $cid]
        set beforeState [dict create elems [ids elems] nodes [ids nodes] solids [ids solids] comps [ids comps]]
        set code [catch {
            if {[::Envelope::UseOriented]} {
                if {$kind eq "solid"} {
                    set spec [::Envelope::SourceSpec solids [dict get $target target_id]]
                } else {
                    set spec [::Envelope::SourceSpec comps $cid]
                }
                set report [::Envelope::BuildOriented $spec]
                set recorded [lsort -integer [dict get $report elements]]
                set after [componentIds elems $cid]
                set mine [lsort -integer [listDiff $after $before]]
                if {$recorded ne $mine} {error "oriented envelope elements differ from target component contents for $kind $name"}
                set morient [dict create kind $kind component $name component_id $cid \
                    target_id [dict get $target target_id] bbox [dict get $report globalBounds] path oriented \
                    bounds [dict create angle [dict get $spec angle] origin [dict get $spec origin] \
                        dims [dict get $spec dims] divisions [dict get $report divisions] thin_axis [dict get $report bounds thinAxis]] \
                    elements $mine]
            } else {
                if {![::Envelope::MakeBlockMesh $bbox $name]} {error "envelope block mesh failed for $kind $name"}
                set after [componentIds elems $cid]
                set mine [lsort -integer [listDiff $after $before]]
                if {![llength $mine]} {error "envelope produced no elements for $kind $name"}
                set dx [expr {[lindex $bbox 3]-[lindex $bbox 0]}]
                set dy [expr {[lindex $bbox 4]-[lindex $bbox 1]}]
                set dz [expr {[lindex $bbox 5]-[lindex $bbox 2]}]
                set slab [lindex [::Envelope::CalcMeshSizes $dx $dy $dz] 3]
                set morient [dict create kind $kind component $name component_id $cid \
                    target_id [dict get $target target_id] bbox $bbox path axis slab_count $slab elements $mine]
            }
            if {$kind eq "solid"} {set key "solid:[dict get $target target_id]"} else {set key "comp:$name"}
            dict set records $key $morient
            dict lappend compSummary $name {*}$mine
            lappend allHex {*}$mine
            lappend targetResults [dict create target $key component $name status ok]
            incr succeeded
        } msg]
        if {$code} {
            incr failed
            lappend targetResults [dict create target [expr {$kind eq "solid" ? "solid:[dict get $target target_id]" : "comp:$name"}] \
                component $name status failed error $msg]
            if {!$allowPartial} {error $msg}
            if {[catch {cleanupTargetFailure $beforeState} cleanupError]} {
                error "target $name failed and cleanup failed: $msg; cleanup: $cleanupError"
            }
        }
    }
    if {!$succeeded} {error "no envelope targets succeeded"}
    foreach name [dict keys $compSummary] {
        dict set compSummary $name [lsort -unique -integer [dict get $compSummary $name]]
    }
    set partial [expr {$failed > 0}]
    set meshingStatus [expr {$partial ? "partial" : "passed"}]
    checkReservedComponents
    progress $progressPath write
    set final [snapshot]
    saveDict $baseline [dict create initial $initial targets $records components $compSummary \
        params [dict create {*}$params] mode $mode total_hex [lsort -integer $allHex] \
        partial $partial target_results $targetResults]
    *writefile $output 1
    if {![file exists $output] || [file size $output] == 0} {error "model was not saved"}
    set rows {}
    foreach name [dict keys $compSummary] {
        lappend rows "[quote $name]:[llength [dict get $compSummary $name]]"
    }
    set resultRows {}
    foreach row $targetResults {
        set errorText ""
        if {[dict exists $row error]} {set errorText [dict get $row error]}
        lappend resultRows "\{\"target\":[quote [dict get $row target]],\"component\":[quote [dict get $row component]],\"status\":[quote [dict get $row status]],\"error\":[quote $errorText]\}"
    }
    return "\{\"success\":true,\"saved\":true,\"meshing_status\":[quote $meshingStatus],\"partial\":[expr {$partial ? {true} : {false}}],\"mode\":[quote $mode],\"targets\":$succeeded,\"failed\":$failed,\"target_results\":\[[join $resultRows ,]\],\"hex_elements\":[llength $allHex],\"per_component\":\{[join $rows ,]\}\}"
}
proc ::EnvelopeBridge::validate {componentsText params baseline modeText solidIdsText} {
    set expected [loadDict $baseline]
    set params [dict get $expected params]
    checkRecords [dict get $expected initial]
    checkNoScratchComponents
    set allHex {}
    set rows {}
    dict for {key record} [dict get $expected targets] {
        if {[dict get $record kind] eq "solid"} {
            set sid [dict get $record target_id]
            if {![hm_entityinfo exist solids $sid -byid]} {error "original solid missing after reload: $sid"}
        }
        set cid [findComponent [dict get $record component]]
        if {$cid != [dict get $record component_id]} {error "target component id changed after reload"}
        if {[dict exists $record path] && [dict get $record path] eq "oriented"} {
            lassign [orientedBlock [dict get $record elements] [dict get $record bounds] $params] count ratio
            set angle [format %.6f [dict get $record bounds angle]]
        } else {
            lassign [qualityBlock [dict get $record elements] [dict get $record bbox] $params [dict get $record slab_count]] count ratio
            set angle 0.000000
        }
        lappend allHex {*}[dict get $record elements]
        lappend rows "\{\"target\":[quote $key],\"component\":[quote [dict get $record component]],\"hex_elements\":$count,\"volume_ratio\":[format %.6f $ratio],\"angle\":$angle\}"
    }
    foreach name [dict keys [dict get $expected components]] {
        set cid [findComponent $name]
        set actual [componentIds elems $cid]
        set wanted [dict get $expected components $name]
        if {[lsort -integer $actual] ne [lsort -integer $wanted]} {error "component element set changed: $name"}
    }
    set final [snapshot]
    if {[lsort [dict keys $final]] ne [lsort [dict keys [dict get $expected initial]]]} {error "entity types changed after reload"}
    checkAdditions [dict get $expected initial] $final $allHex
    return "\{\"success\":true,\"quality_passed\":true,\"structure_passed\":true,\"preservation_passed\":true,\"reload_passed\":true,\"partial\":[expr {[dict get $expected partial] ? {true} : {false}}],\"mode\":[quote [dict get $expected mode]],\"hex_elements\":[llength $allHex],\"targets\":\[[join $rows ,]\]\}"
}
proc ::EnvelopeBridge::dispatch {operation source components params report output baseline progressPath args} {
    set stage load
    if {[catch {
        if {![file exists $source]} {error "input missing"}
        hm_answernext yes
        *readfile $source
        progress $progressPath $stage
        set modeText [lindex $args 0]
        set solidIdsText [lindex $args 1]
        set allowPartialText [lindex $args 2]
        switch -- $operation {
            inspect {set result [inspect $components $solidIdsText]}
            run {set result [run $output $components $params $baseline $progressPath $modeText $solidIdsText $allowPartialText]}
            validate {set result [validate $components $params $baseline $modeText $solidIdsText]}
            default {error "unsupported operation"}
        }
    } err opts]} {
        writeJson $report "\{\"success\":false,\"stage\":[quote $stage],\"error\":[quote $err]\}"
        return -options $opts $err
    }
    writeJson $report $result
    return $result
}
