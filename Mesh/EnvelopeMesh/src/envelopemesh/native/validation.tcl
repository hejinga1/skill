# Structural records and envelope Hex8 acceptance.
# Sourcing defines procedures only; no CAE operation runs on the source model.
namespace eval ::EnvelopeBridge {}

proc ::EnvelopeBridge::quote {text} {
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
proc ::EnvelopeBridge::writeJson {path json} {
    set f [open "$path.tmp" w]
    fconfigure $f -encoding utf-8 -translation lf
    puts $f $json
    close $f
    file rename -force "$path.tmp" $path
}
proc ::EnvelopeBridge::saveDict {path data} {
    set f [open $path w]; fconfigure $f -encoding utf-8 -translation lf
    puts $f $data; close $f
}
proc ::EnvelopeBridge::loadDict {path} {
    set f [open $path r]; fconfigure $f -encoding utf-8
    set data [read $f]; close $f
    dict size $data
    return $data
}
proc ::EnvelopeBridge::ids {type} {return [lsort -unique -integer [hm_entitylist $type id all]]}
proc ::EnvelopeBridge::componentIds {type id} {
    *createmark $type 1 "by component id" $id
    return [lsort -unique -integer [hm_getmark $type 1]]
}
proc ::EnvelopeBridge::findComponent {name} {
    *createmark comps 1 "by name only" $name
    set matches [hm_getmark comps 1]
    if {[llength $matches] != 1} {error "component missing or ambiguous: $name"}
    return [lindex $matches 0]
}
proc ::EnvelopeBridge::canonical {type} {
    switch -- $type {
        components {return comps}
        elements {return elems}
        surfaces {return surfs}
        materials {return mats}
        properties {return props}
        assemblies {return assems}
        default {return $type}
    }
}
proc ::EnvelopeBridge::refs {type id} {
    set result {}
    foreach other [lsort [hm_getreferencedentities $type $id 7 2 0 0 -byid]] {
        dict set result [canonical $other] [lsort -unique -integer [hm_getmark $other 2]]
    }
    return $result
}
proc ::EnvelopeBridge::bounds {type id} {
    *createmark $type 1 "by id only" $id
    return [hm_getboundingbox $type 1 2 0 0]
}
proc ::EnvelopeBridge::record {type id} {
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
proc ::EnvelopeBridge::snapshot {} {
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
proc ::EnvelopeBridge::numericEqual {left right} {
    if {[llength $left] != [llength $right]} {return 0}
    foreach a $left b $right {
        if {![string is double -strict $a] || ![string is double -strict $b] ||
            abs($a-$b) > max(1e-7,abs($b)*1e-7)} {return 0}
    }
    return 1
}
proc ::EnvelopeBridge::checkRecords {records} {
    dict for {type items} $records {
        dict for {id expected} $items {
            set current [record $type $id]
            set equal [expr {$current eq $expected}]
            if {$type in {nodes solids surfs lines points}} {set equal [numericEqual $current $expected]}
            if {!$equal} {error "original entity changed: $type/$id"}
        }
    }
}
proc ::EnvelopeBridge::checkNoScratchComponents {} {
    foreach id [ids comps] {
        set name [hm_getvalue comps id=$id dataname=name]
        if {[string match _envTmp* $name]} {error "scratch component left behind: $name"}
    }
}
proc ::EnvelopeBridge::checkAdditions {initial final allowedList} {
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
            error "unexpected new entity $type/$id"
        }
    }
}

proc ::EnvelopeBridge::nodePoint {nid} {
    return [hm_getvalue nodes id=$nid dataname=coordinates]
}
proc ::EnvelopeBridge::badJacobians {elements threshold} {
    *createmark elems 1 {*}$elements
    set bad {}
    foreach {eid jac} [hm_getelemcheckvalues 1 3 jacobian] {
        if {![string is double -strict $jac] || $jac != $jac || abs($jac)==Inf || $jac<$threshold} {
            lappend bad $eid
        }
    }
    return $bad
}
proc ::EnvelopeBridge::bboxClose {actual expected} {
    if {[llength $actual] < 6 || [llength $expected] < 6} {return 0}
    for {set i 0} {$i < 6} {incr i} {
        set a [lindex $actual $i]; set b [lindex $expected $i]
        if {abs($a-$b) > max(1e-6, abs($b)*1e-4)} {return 0}
    }
    return 1
}

# One independent-reload pass over one target's envelope Hex8 set.
proc ::EnvelopeBridge::qualityBlock {elements expectedBbox params} {
    if {![llength $elements]} {error "no envelope hex elements recorded"}
    set bad [badJacobians $elements [dict get $params jacobian]]
    if {[llength $bad]} {error "Jacobian acceptance failed: [lindex $bad 0]"}
    set connectivity {}
    set faces {}
    set faceOrder {}
    set volume 0.0
    foreach eid $elements {
        if {[hm_getvalue elems id=$eid dataname=config] != 208} {error "expected Hex8 config 208: $eid"}
        set nodes [hm_getvalue elems id=$eid dataname=nodes]
        if {[llength $nodes]!=8 || [llength [lsort -unique -integer $nodes]]!=8} {error "degenerate Hex8: $eid"}
        set key [lsort -integer $nodes]
        if {[dict exists $connectivity $key]} {error "duplicate Hex8: $eid"}
        dict set connectivity $key 1
        set vol [hm_getvalue elems id=$eid dataname=volume]
        if {![string is double -strict $vol] || $vol != $vol || abs($vol)==Inf || $vol<=0} {error "non-positive element volume: $eid"}
        set volume [expr {$volume+$vol}]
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
    if {![bboxClose $actualBbox $expectedBbox]} {error "envelope bbox differs from the recorded target bbox"}
    lassign $expectedBbox x0 y0 z0 x1 y1 z1
    set boxVolume [expr {($x1-$x0)*($y1-$y0)*($z1-$z0)}]
    if {$boxVolume <= 0} {error "recorded target bbox is degenerate"}
    set ratio [expr {$volume/$boxVolume}]
    if {abs($ratio-1) > 0.01} {error [format "envelope mesh/bbox volume ratio %.4f is outside 1%%" $ratio]}
    return [list [llength $elements] $ratio]
}
