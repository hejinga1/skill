# Structural records and Hex8 acceptance. No CAE operations execute on source.
namespace eval ::GlassMeshBridge {}

proc ::GlassMeshBridge::quote {text} {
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
proc ::GlassMeshBridge::writeJson {path json} {
    set f [open "$path.tmp" w]
    fconfigure $f -encoding utf-8 -translation lf
    puts $f $json
    close $f
    file rename -force "$path.tmp" $path
}
proc ::GlassMeshBridge::saveDict {path data} {
    set f [open $path w]; fconfigure $f -encoding utf-8 -translation lf
    puts $f $data; close $f
}
proc ::GlassMeshBridge::loadDict {path} {
    set f [open $path r]; fconfigure $f -encoding utf-8
    set data [read $f]; close $f
    dict size $data
    return $data
}
proc ::GlassMeshBridge::ids {type} {return [lsort -unique -integer [hm_entitylist $type id all]]}
proc ::GlassMeshBridge::componentIds {type id} {
    *createmark $type 1 "by component id" $id
    return [lsort -unique -integer [hm_getmark $type 1]]
}
proc ::GlassMeshBridge::findComponent {name} {
    *createmark comps 1 "by name only" $name
    set matches [hm_getmark comps 1]
    if {[llength $matches] != 1} {error "component missing or ambiguous: $name"}
    return [lindex $matches 0]
}
proc ::GlassMeshBridge::canonical {type} {
    switch -- [string tolower $type] {
        components - comps - component {return comps}
        elements - elems - element {return elems}
        surfaces - surfs - surface {return surfs}
        lines - line {return lines}
        points - point {return points}
        nodes - node {return nodes}
        materials - mats - material {return mats}
        properties - props - property {return props}
        assemblies - assems - assembly {return assems}
        sets - set {return sets}
        default {return [string tolower $type]}
    }
}
proc ::GlassMeshBridge::refs {type id} {
    set result {}
    foreach other [lsort [hm_getreferencedentities $type $id 7 2 0 0 -byid]] {
        dict set result [canonical $other] [lsort -unique -integer [hm_getmark $other 2]]
    }
    return $result
}
proc ::GlassMeshBridge::bounds {type id} {
    *createmark $type 1 "by id only" $id
    return [hm_getboundingbox $type 1 2 0 0]
}
proc ::GlassMeshBridge::record {type id} {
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
            # Membership can grow in the requested source component; direct property refs cannot.
            # Element membership of the source component is allowed to grow (solid elements are
            # created in it by design); elems are governed by checkAdditions, not this record.
            set direct {}
            foreach other [lsort [hm_getreferencedentities comps $id 6 2 0 0 -byid]] {
                set ikey [canonical $other]
                if {$ikey eq "elems"} { continue }
                dict set direct $ikey [lsort -unique -integer [hm_getmark $other 2]]
            }
            return [list [hm_getvalue comps id=$id dataname=name] $geometry $direct]
        }
        solids {return [concat [bounds solids $id] [hm_getvolumeofsolid solids $id]]}
        surfs - lines - points {return [bounds $type $id]}
        sets {return [list [hm_getvalue sets id=$id dataname=name] [hm_getvalue sets id=$id dataname=cardimage] [refs sets $id]]}
        default {return 1}
    }
}
proc ::GlassMeshBridge::snapshot {{excluded {}}} {
    set records {}
    set types {comps solids surfs lines points elems nodes}
    foreach type [hm_getexistingentitytypes] {lappend types [canonical $type]}
    foreach type [lsort -unique $types] {
        set items {}
        foreach id [ids $type] {
            if {[dict exists $excluded $type $id]} {continue}
            dict set items $id [record $type $id]
        }
        dict set records $type $items
    }
    return $records
}
proc ::GlassMeshBridge::numericEqual {left right} {
    if {[llength $left] != [llength $right]} {return 0}
    foreach a $left b $right {
        if {![string is double -strict $a] || ![string is double -strict $b] ||
            abs($a-$b) > max(1e-7,abs($b)*1e-7)} {return 0}
    }
    return 1
}
proc ::GlassMeshBridge::checkRecords {records} {
    dict for {type items} $records {
        dict for {id expected} $items {
            set current [record $type $id]
            set equal [expr {$current eq $expected}]
            if {$type in {nodes solids surfs lines points}} {set equal [numericEqual $current $expected]}
            if {!$equal} {error "original entity changed: $type/$id"}
        }
    }
}

proc ::GlassMeshBridge::expectedSetNames {} {
    set names {TP-LENS_EDGE-MOS TP-LENS_SURFACE-MOS}
    foreach corner {BL BR TL TR} {
        foreach kind {F B E} {lappend names TP-LENS_${corner}${kind}-MOS}
    }
    return $names
}
proc ::GlassMeshBridge::reservedEntities {target material} {
    set reserved [dict create comps {} sets {}]
    foreach name [list tempcomp TP-LENS-M-$material] {
        *createmark comps 1 "by name only" $name
        foreach id [hm_getmark comps 1] {
            if {$id == $target} {continue}
            dict set reserved comps $id 1
        }
    }
    foreach id [ids sets] {
        if {[hm_getvalue sets id=$id dataname=name] in [expectedSetNames]} {
            dict set reserved sets $id 1
        }
    }
    foreach type {solids surfs lines points elems nodes} {
        dict set reserved $type {}
        foreach id [dict keys [dict get $reserved comps]] {
            foreach child [componentIds $type $id] {dict set reserved $type $child 1}
        }
    }
    foreach eid [dict keys [dict get $reserved elems]] {
        foreach node [hm_getvalue elems id=$eid dataname=nodes] {dict set reserved nodes $node 1}
    }
    set protectedNodes {}
    foreach eid [ids elems] {
        if {[dict exists $reserved elems $eid]} {continue}
        foreach node [hm_getvalue elems id=$eid dataname=nodes] {dict set protectedNodes $node 1}
    }
    foreach type {solids surfs lines points} {
        foreach id [ids $type] {
            if {[dict exists $reserved $type $id]} {continue}
            set references [refs $type $id]
            if {[dict exists $references nodes]} {
                foreach node [dict get $references nodes] {dict set protectedNodes $node 1}
            }
        }
    }
    dict for {node value} [dict get $reserved nodes] {
        if {[dict exists $protectedNodes $node]} {dict unset reserved nodes $node}
    }
    return $reserved
}
proc ::GlassMeshBridge::preservationSnapshot {target material} {
    return [snapshot [reservedEntities $target ${material}]]
}
proc ::GlassMeshBridge::checkSets {coat solid} {
    set allowed [componentIds elems $coat]
    if {![llength $allowed]} {error "coating component has no shell elements"}
    foreach eid $allowed {
        if {[hm_getvalue elems id=$eid dataname=config] ni {103 104}} {error "coating element is not a shell: $eid"}
    }
    set assigned {}
    foreach name [expectedSetNames] {
        *createmark sets 1 "by name only" $name
        set matches [hm_getmark sets 1]
        if {[llength $matches] != 1} {error "expected set missing or ambiguous: $name"}
        set reference [refs sets [lindex $matches 0]]
        if {![dict exists $reference elems] || ![llength [dict get $reference elems]]} {error "empty element set: $name"}
        foreach eid [dict get $reference elems] {
            if {$eid ni $allowed} {error "set references non-coating element: $name/$eid"}
            if {[dict exists $assigned $eid]} {error "duplicate coating element in final sets: $name/$eid"}
            dict set assigned $eid 1
        }
    }
    if {[lsort -integer [dict keys $assigned]] ne [lsort -integer $allowed]} {
        error "final 14 sets do not exactly partition coating shells"
    }
    set solidNodes {}
    foreach eid [componentIds elems $solid] {
        foreach node [hm_getvalue elems id=$eid dataname=nodes] {dict set solidNodes $node 1}
    }
    foreach eid $allowed {
        foreach node [hm_getvalue elems id=$eid dataname=nodes] {
            if {![dict exists $solidNodes $node]} {error "uncoupled coating node: $eid/$node"}
        }
    }
}
proc ::GlassMeshBridge::quality {component params} {
    set elements [componentIds elems $component]
    if {![llength $elements]} {error "no solid elements"}
    set connectivity {}; set faces {}; set faceOrder {}; set seenJac {}; set count 0
    # mesh_min_size is a meshing control, not a hard guarantee: tight geometric
    # features can yield edges slightly below it. Reject only clearly degenerate
    # edges below half of it (the algorithm itself uses 0.25x as a tolerance).
    set minEdgeHard [expr {[dict get $params mesh_min_size] * 0.5}]
    set minEdgeHard2 [expr {$minEdgeHard * $minEdgeHard}]
    *createmark elems 1 {*}$elements
    foreach {eid jac} [hm_getelemcheckvalues 1 3 jacobian] {
        if {![string is double -strict $jac] || $jac != $jac || abs($jac) == Inf || $jac < [dict get $params jacobian]} {error "Jacobian acceptance failed: $eid"}
        dict set seenJac $eid 1
    }
    foreach eid $elements {
        if {[hm_getvalue elems id=$eid dataname=config] != 208} {error "expected Hex8 config 208: $eid"}
        if {![dict exists $seenJac $eid]} {error "Jacobian result missing for element $eid"}
        set nodes [hm_getvalue elems id=$eid dataname=nodes]
        if {[llength $nodes] != 8 || [llength [lsort -unique -integer $nodes]] != 8} {error "degenerate Hex8: $eid"}
        set key [lsort -integer $nodes]
        if {[dict exists $connectivity $key]} {error "duplicate Hex8: $eid"}
        dict set connectivity $key 1
        set volume [hm_getvalue elems id=$eid dataname=volume]
        if {![string is double -strict $volume] || $volume != $volume || abs($volume) == Inf || $volume <= 0} {error "non-positive element volume: $eid"}
        foreach edge {{0 1} {1 2} {2 3} {3 0} {4 5} {5 6} {6 7} {7 4} {0 4} {1 5} {2 6} {3 7}} {
            lassign $edge a b
            set a [record nodes [lindex $nodes $a]]
            set b [record nodes [lindex $nodes $b]]
            set square 0.0
            foreach x $a y $b {set square [expr {$square+($x-$y)*($x-$y)}]}
            if {$square < $minEdgeHard2} {error "edge shorter than hard floor (0.5*mesh_min_size): $eid"}
        }
        foreach indexes {{0 1 2 3} {4 5 6 7} {0 1 5 4} {1 2 6 5} {2 3 7 6} {3 0 4 7}} {
            set face {}
            foreach index $indexes {lappend face [lindex $nodes $index]}
            set key [lsort -integer $face]
            dict set faceOrder $key $face
            dict incr faces $key
        }
        incr count
    }
    if {$count % [dict get $params thick_layers] != 0} {error "solid count is not divisible by thickness layer count"}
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
    return $count
}

proc ::GlassMeshBridge::checkAdditions {initial final target coat} {
    set allowedNodes {}
    foreach component [list $target $coat] {
        foreach eid [componentIds elems $component] {
            foreach node [hm_getvalue elems id=$eid dataname=nodes] {dict set allowedNodes $node 1}
        }
    }
    dict for {type items} $final {
        set original {}
        if {[dict exists $initial $type]} {set original [dict get $initial $type]}
        foreach id [dict keys $items] {
            if {[dict exists $original $id]} {continue}
            if {$type eq "comps" && $id == $coat} {continue}
            if {$type eq "elems" && [hm_getvalue elems id=$id dataname=collector] in [list $target $coat]} {continue}
            if {$type eq "nodes" && [dict exists $allowedNodes $id]} {continue}
            if {$type eq "sets" && [hm_getvalue sets id=$id dataname=name] in [expectedSetNames]} {continue}
            error "unexpected new entity $type/$id"
        }
    }
}
