# Structural records and screw Hex8 acceptance.
# Sourcing defines procedures only; no CAE operation runs on the source model.
namespace eval ::ScrewBridge {}

proc ::ScrewBridge::quote {text} {
    set result "\""
    foreach char [split $text ""] {
        scan $char %c code
        switch -- $char {
            "\"" {append result "\\\""}
            "\\" {append result "\\\\"}
            default {
                if {$code < 32} {append result [format {\u%04x} $code]} else {append result $char}
            }
        }
    }
    return "$result\""
}
proc ::ScrewBridge::writeJson {path json} {
    set f [open "$path.tmp" w]
    fconfigure $f -encoding utf-8 -translation lf
    puts $f $json
    close $f
    file rename -force "$path.tmp" $path
}
proc ::ScrewBridge::saveDict {path data} {
    set f [open $path w]; fconfigure $f -encoding utf-8 -translation lf
    puts $f $data; close $f
}
proc ::ScrewBridge::loadDict {path} {
    set f [open $path r]; fconfigure $f -encoding utf-8
    set data [read $f]; close $f
    dict size $data
    return $data
}
proc ::ScrewBridge::ids {type} {return [lsort -unique -integer [hm_entitylist $type id all]]}
proc ::ScrewBridge::componentIds {type id} {
    *createmark $type 1 "by component id" $id
    return [lsort -unique -integer [hm_getmark $type 1]]
}
proc ::ScrewBridge::findComponent {name} {
    *createmark comps 1 "by name only" $name
    set matches [hm_getmark comps 1]
    if {[llength $matches] != 1} {error "component missing or ambiguous: $name"}
    return [lindex $matches 0]
}
proc ::ScrewBridge::canonical {type} {
    switch -- [string tolower $type] {
        component - components - comps {return comps}
        element - elements - elems {return elems}
        surface - surfaces - surfs {return surfs}
        material - materials - mats {return mats}
        property - properties - props {return props}
        assembly - assemblies - assems {return assems}
        node - nodes {return nodes}
        line - lines {return lines}
        point - points {return points}
        solid - solids {return solids}
        default {return [string tolower $type]}
    }
}
proc ::ScrewBridge::refs {type id} {
    set result {}
    foreach other [lsort [hm_getreferencedentities $type $id 7 2 0 0 -byid]] {
        dict set result [canonical $other] [lsort -unique -integer [hm_getmark $other 2]]
    }
    return $result
}
proc ::ScrewBridge::bounds {type id} {
    *createmark $type 1 "by id only" $id
    return [hm_getboundingbox $type 1 2 0 0]
}
proc ::ScrewBridge::record {type id} {
    if {![hm_entityinfo exist $type $id -byid]} {error "missing original entity $type/$id"}
    switch -- $type {
        nodes {
            set data {}
            foreach axis {x y z} {lappend data [hm_getvalue nodes id=$id dataname=$axis]}
            return $data
        }
        elems {return [list [hm_getvalue elems id=$id dataname=collector] [hm_getvalue elems id=$id dataname=config] [hm_getvalue elems id=$id dataname=nodes]]}
        comps {
            set geometry {}
            foreach kind {solids surfs lines points} {dict set geometry $kind [componentIds $kind $id]}
            set direct {}
            foreach other [lsort [hm_getreferencedentities comps $id 6 2 0 0 -byid]] {
                dict set direct [canonical $other] [lsort -unique -integer [hm_getmark $other 2]]
            }
            return [list [hm_getvalue comps id=$id dataname=name] $geometry $direct]
        }
        solids {return [concat [bounds solids $id] [hm_getvolumeofsolid solids $id]]}
        surfs - lines - points {return [bounds $type $id]}
        default {return [refs $type $id]}
    }
}
proc ::ScrewBridge::snapshot {} {
    set records {}
    set types {comps solids surfs lines points elems nodes}
    foreach type [hm_getexistingentitytypes] {lappend types [canonical $type]}
    foreach type [lsort -unique $types] {
        set items {}
        foreach id [ids $type] {dict set items $id [record $type $id]}
        dict set records $type $items
    }
    return $records
}
proc ::ScrewBridge::numericEqual {left right} {
    if {[llength $left] != [llength $right]} {return 0}
    foreach a $left b $right {
        if {![string is double -strict $a] || ![string is double -strict $b] ||
            abs($a-$b) > max(1e-7,abs($b)*1e-7)} {return 0}
    }
    return 1
}
proc ::ScrewBridge::checkRecords {records} {
    dict for {type items} $records {
        dict for {id expected} $items {
            set current [record $type $id]
            set equal [expr {$current eq $expected}]
            if {$type in {nodes solids surfs lines points}} {set equal [numericEqual $current $expected]}
            if {!$equal} {error "original entity changed: $type/$id"}
        }
    }
}
proc ::ScrewBridge::checkAdditions {initial final allowedList {allowedEntities {}}} {
    set allowedElems {}
    foreach eid $allowedList {dict set allowedElems $eid 1}
    set allowedNodes {}
    foreach eid $allowedList {
        foreach node [hm_getvalue elems id=$eid dataname=nodes] {dict set allowedNodes $node 1}
    }
    dict for {type items} $final {
        set original {}
        if {[dict exists $initial $type]} {set original [dict get $initial $type]}
        foreach id [dict keys $items] {
            if {[dict exists $original $id]} {continue}
            if {$type eq "elems" && [dict exists $allowedElems $id]} {continue}
            if {$type eq "nodes" && [dict exists $allowedNodes $id]} {continue}
            if {[dict exists $allowedEntities $type $id] && [dict get $allowedEntities $type $id] eq [dict get $items $id]} {continue}
            error "unexpected new entity $type/$id"
        }
    }
}

proc ::ScrewBridge::badJacobians {elements threshold} {
    *createmark elems 1 {*}$elements
    set bad {}
    foreach {eid jac} [hm_getelemcheckvalues 1 3 jacobian] {
        if {![string is double -strict $jac] || $jac != $jac || abs($jac)==Inf || $jac<$threshold} {
            lappend bad $eid
        }
    }
    return $bad
}
proc ::ScrewBridge::bboxClose {actual expected} {
    if {[llength $actual] < 6 || [llength $expected] < 6} {return 0}
    for {set i 0} {$i < 6} {incr i} {
        set a [lindex $actual $i]; set b [lindex $expected $i]
        if {abs($a-$b) > max(1e-5, abs($b)*1e-4)} {return 0}
    }
    return 1
}

proc ::ScrewBridge::validateStructureTet {baseline} {
    set expected [loadDict $baseline]
    checkRecords [dict get $expected initial]
    set allElements {}
    set rows {}
    dict for {name record} [dict get $expected structures] {
        set cid [findComponent $name]
        if {$cid != [dict get $record component_id]} {error "structure component id changed after reload: $name"}
        set actual [componentIds elems $cid]
        if {[lsort -integer $actual] ne [lsort -integer [dict get $record elements]]} {
            error "structure component element set changed after reload: $name"
        }
        set count [qualityStructureTet [dict get $record elements] [dict get $expected params]]
        lappend allElements {*}[dict get $record elements]
        lappend rows "\{\"component\":[quote $name],\"elements\":$count\}"
    }
    set final [snapshot]
    if {[dict exists $expected final]} {checkRecords [dict get $expected final]}
    set allowedEntities {}
    if {[dict exists $expected allowed_entities]} {set allowedEntities [dict get $expected allowed_entities]}
    checkAdditions [dict get $expected initial] $final $allElements $allowedEntities
    return "\{\"success\":true,\"quality_passed\":true,\"structure_passed\":true,\"preservation_passed\":true,\"reload_passed\":true,\"elements\":[llength $allElements],\"components\":\[[join $rows ,]\]\}"
}

proc ::ScrewBridge::qualityStructureTet {elements params} {
    if {![llength $elements]} {error "no structure Tet elements recorded"}
    set bad [badJacobians $elements [dict get $params jacobian]]
    if {[llength $bad]} {error "Jacobian acceptance failed: [lindex $bad 0]"}
    set configs {}
    set connectivity {}
    foreach eid $elements {
        set config [hm_getvalue elems id=$eid dataname=config]
        if {$config ni {204 304}} {error "expected Tet4 config 204 or Tet10 config 304: $eid"}
        dict incr configs $config
        set nodes [hm_getvalue elems id=$eid dataname=nodes]
        set expectedNodes [expr {$config == 204 ? 4 : 10}]
        if {[llength $nodes] != $expectedNodes || [llength [lsort -unique -integer $nodes]] != $expectedNodes} {
            error "degenerate structure Tet: $eid"
        }
        set key [lsort -integer $nodes]
        if {[dict exists $connectivity $key]} {error "duplicate structure Tet: $eid"}
        dict set connectivity $key 1
        set vol [hm_getvalue elems id=$eid dataname=volume]
        if {![string is double -strict $vol] || $vol != $vol || abs($vol)==Inf || $vol<=0} {error "non-positive Tet volume: $eid"}
    }
    return [llength $elements]
}

# One independent-reload pass over a component's screw Hex8 set.
proc ::ScrewBridge::qualityScrews {elements expectedBbox params} {
    if {![llength $elements]} {error "no screw hex elements recorded"}
    set bad [badJacobians $elements [dict get $params jacobian]]
    if {[llength $bad]} {error "Jacobian acceptance failed: [lindex $bad 0]"}
    set connectivity {}
    set faces {}
    set faceOrder {}
    foreach eid $elements {
        if {[hm_getvalue elems id=$eid dataname=config] != 208} {error "expected Hex8 config 208: $eid"}
        set nodes [hm_getvalue elems id=$eid dataname=nodes]
        if {[llength $nodes]!=8 || [llength [lsort -unique -integer $nodes]]!=8} {error "degenerate Hex8: $eid"}
        set key [lsort -integer $nodes]
        if {[dict exists $connectivity $key]} {error "duplicate Hex8: $eid"}
        dict set connectivity $key 1
        set vol [hm_getvalue elems id=$eid dataname=volume]
        if {![string is double -strict $vol] || $vol != $vol || abs($vol)==Inf || $vol<=0} {error "non-positive element volume: $eid"}
        foreach indexes {{0 1 2 3} {4 5 6 7} {0 1 5 4} {1 2 6 5} {2 3 7 6} {3 0 4 7}} {
            set face {}
            foreach index $indexes {lappend face [lindex $nodes $index]}
            set fkey [lsort -integer $face]
            dict set faceOrder $fkey $face
            dict incr faces $fkey
        }
    }
    set boundary 0; set boundaryEdges {}
    dict for {face uses} $faces {
        if {$uses > 2} {error "non-manifold solid face"}
        if {$uses == 1} {
            incr boundary
            set ordered [dict get $faceOrder $face]
            for {set i 0} {$i < 4} {incr i} {
                set edge [lsort -integer [list [lindex $ordered $i] [lindex $ordered [expr {($i+1)%4}]]]]
                dict incr boundaryEdges $edge
            }
        }
    }
    if {$boundary == 0} {error "empty exterior solid boundary"}
    dict for {edge uses} $boundaryEdges {
        if {$uses != 2} {error "open or non-manifold exterior boundary edge"}
    }
    *createmark elems 1 {*}$elements
    set actualBbox [hm_getboundingbox elems 1 2 0 0]
    if {![bboxClose $actualBbox $expectedBbox]} {error "screw bbox differs from the recorded baseline"}
    return [llength $elements]
}

proc ::ScrewBridge::difference {a b} {
    set out {}
    foreach x $a {if {[lsearch -exact $b $x] < 0} {lappend out $x}}
    return $out
}
proc ::ScrewBridge::uniqueComponentName {base} {
    set candidate $base
    set suffix 0
    while {1} {
        set existing ""
        if {![catch {set existing [hm_getvalue comps name=$candidate dataname=id]}] &&
            [string is integer -strict $existing] && $existing > 0} {
            incr suffix
            set candidate "${base}_$suffix"
        } else {
            return $candidate
        }
    }
}
proc ::ScrewBridge::structureBaseline {namesText params} {
    set names {}
    foreach line [split [string map [list "\r\n" "\n" "\r" "\n"] $namesText] "\n"] {
        set name [string trim $line]
        if {$name ne ""} {lappend names $name}
    }
    set records {}
    foreach name $names {
        set cid [findComponent $name]
        if {[llength [componentIds elems $cid]]} {error "structure component already contains elements: $name"}
        dict set records $name [dict create component_id $cid]
    }
    set initial [snapshot]
    return [dict create initial $initial structures $records params [dict create {*}$params] \
        requested $names holnum [dict get $params holnum]]
}
proc ::ScrewBridge::exportStructureTet {output namesText params} {
    set values [dict create {*}$params]
    if {![dict exists $values holnum]} {error "holnum is required for structure_tet"}
    *createstringarray 3 "pars: post_cln fix_comp_bdr tet_clps='[dict get $values collapse],1.000000,0'" \
        "tet: 355 1.3 -1 0 0.8 0 0" "2d: 1 0 1 [dict get $values mesh_size] [dict get $values mesh_min_size] [dict get $values holnum] 1"
    set baseline [structureBaseline $namesText $params]
    set structures [dict get $baseline structures]
    foreach name [dict keys $structures] {
        *createmark solids 1 "by collector name" $name
        *tetmesh solids 1 1 elements 0 -1 1 3
    }
    hm_answernext yes
    set template [hm_info -appinfo SPECIFIEDPATH TEMPLATES_DIR]
    *createstringarray 2 "HMMATCOMMENTS_XML" "EXPORTIDS_SKIP"
    set targetIds {}
    foreach name [dict keys $structures] {lappend targetIds [dict get $structures $name component_id]}
    set exportCode [catch {
        *allsuppressoutput 1
        *createmark comps 1 {*}$targetIds
        *marksuppressoutput comps 1 0
        *feoutputwithdata "$template/feoutput/abaqus/explicit" $output 0 0 2 1 2
    } exportError exportOptions]
    *allsuppressoutput 0
    if {$exportCode} {return -options $exportOptions $exportError}
    if {![file exists $output] || [file size $output] == 0} {error "structure Tet export was not written"}
    return 1
}
proc ::ScrewBridge::importStructureTet {input output namesText params baselinePath} {
    set before [structureBaseline $namesText $params]
    *createstringarray 8 "Abaqus " "Explicit " "LOADCOLS_DISPLAY_SKIP " "SYSTCOLS_DISPLAY_SKIP " \
        "PRIMITIVES_DISPLAY_SKIP " "CROSSSECTION_DISPLAY_SKIP " "CONTACTSURF_DISPLAY_SKIP " "IMPORT_MATERIAL_METADATA "
    *displayimporterrors 0
    *feinputwithdata2 "\#abaqus\\abaqus" $input 0 0 0 0 0 1 8 1 0
    *displayimporterrors 1
    set records {}
    set allElements {}
    set initialComps [dict get [dict get $before initial] comps]
    set importedComps [difference [ids comps] [dict keys $initialComps]]
    dict for {name expected} [dict get $before structures] {
        set cid [dict get $expected component_id]
        set actual [componentIds elems $cid]
        if {![llength $actual]} {
            set matches {}
            foreach imported $importedComps {
                set importedName [hm_getvalue comps id=$imported dataname=name]
                if {$importedName eq $name} {lappend matches $imported}
            }
            if {[llength $matches] == 1} {
                set imported [lindex $matches 0]
                set marked [componentIds elems $imported]
                if {[llength $marked]} {
                    set tempName [uniqueComponentName "__ScrewMesh_IMPORT_$imported"]
                    *setvalue comps id=$imported name=$tempName
                    *createmark elems 1 {*}$marked
                    *movemark elems 1 $name
                    set actual [componentIds elems $cid]
                }
            } elseif {[dict size [dict get $before structures]] == 1} {
                set candidates {}
                foreach candidate $importedComps {
                    if {[llength [componentIds elems $candidate]]} {lappend candidates $candidate}
                }
                if {[llength $candidates] == 1} {
                    set imported [lindex $candidates 0]
                    set marked [componentIds elems $imported]
                    set tempName [uniqueComponentName "__ScrewMesh_IMPORT_$imported"]
                    *setvalue comps id=$imported name=$tempName
                    *createmark elems 1 {*}$marked
                    *movemark elems 1 $name
                    set actual [componentIds elems $cid]
                }
            }
        }
        if {![llength $actual]} {error "optimized input produced no elements for structure component: $name"}
        dict set records $name [dict create component_id $cid elements [lsort -integer $actual]]
        lappend allElements {*}$actual
    }
    if {[llength $importedComps]} {
        set leftovers {}
        foreach imported $importedComps {lappend leftovers {*}[componentIds elems $imported]}
        if {[llength $leftovers]} {error "optimized input left unassigned elements in imported components"}
        *deleteelementsmode 0
        *createmark comps 1 {*}$importedComps
        *deletemark comps 1
        *deleteelementsmode 3
    }
    set final [snapshot]
    checkRecords [dict get $before initial]
    checkAdditions [dict get $before initial] $final $allElements
    saveDict $baselinePath \
        [dict create initial [dict get $before initial] structures $records params [dict get $before params] total_elements $allElements]
    hm_answernext yes
    *writefile $output 1
    if {![file exists $output] || [file size $output] == 0} {error "optimized structure model was not saved"}
    return "\{\"success\":true,\"saved\":true,\"structure_components\":[dict size $records],\"elements\":[llength $allElements]\}"
}
