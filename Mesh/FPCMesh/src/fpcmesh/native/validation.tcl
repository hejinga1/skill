# Structural records, Hex8 acceptance and circular-arc coverage.
# Sourcing defines procedures only; no CAE operation runs on the source model.
namespace eval ::FPCMeshBridge {}

proc ::FPCMeshBridge::quote {text} {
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
proc ::FPCMeshBridge::writeJson {path json} {
    set f [open "$path.tmp" w]
    fconfigure $f -encoding utf-8 -translation lf
    puts $f $json
    close $f
    file rename -force "$path.tmp" $path
}
proc ::FPCMeshBridge::saveDict {path data} {
    set f [open $path w]; fconfigure $f -encoding utf-8 -translation lf
    puts $f $data; close $f
}
proc ::FPCMeshBridge::loadDict {path} {
    set f [open $path r]; fconfigure $f -encoding utf-8
    set data [read $f]; close $f
    dict size $data
    return $data
}
proc ::FPCMeshBridge::ids {type} {return [lsort -unique -integer [hm_entitylist $type id all]]}
proc ::FPCMeshBridge::componentIds {type id} {
    *createmark $type 1 "by component id" $id
    return [lsort -unique -integer [hm_getmark $type 1]]
}
proc ::FPCMeshBridge::findComponent {name} {
    *createmark comps 1 "by name only" $name
    set matches [hm_getmark comps 1]
    if {[llength $matches] != 1} {error "component missing or ambiguous: $name"}
    return [lindex $matches 0]
}
proc ::FPCMeshBridge::canonical {type} {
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
proc ::FPCMeshBridge::refs {type id} {
    set result {}
    foreach other [lsort [hm_getreferencedentities $type $id 7 2 0 0 -byid]] {
        dict set result [canonical $other] [lsort -unique -integer [hm_getmark $other 2]]
    }
    return $result
}
proc ::FPCMeshBridge::bounds {type id} {
    *createmark $type 1 "by id only" $id
    return [hm_getboundingbox $type 1 2 0 0]
}
proc ::FPCMeshBridge::record {type id} {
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
            # Existing geometry membership (not element membership) must not drift.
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
proc ::FPCMeshBridge::snapshot {} {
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
proc ::FPCMeshBridge::numericEqual {left right} {
    if {[llength $left] != [llength $right]} {return 0}
    foreach a $left b $right {
        if {![string is double -strict $a] || ![string is double -strict $b] ||
            abs($a-$b) > max(1e-7,abs($b)*1e-7)} {return 0}
    }
    return 1
}
proc ::FPCMeshBridge::checkRecords {records} {
    dict for {type items} $records {
        dict for {id expected} $items {
            set current [record $type $id]
            set equal [expr {$current eq $expected}]
            if {$type in {nodes solids surfs lines points}} {set equal [numericEqual $current $expected]}
            if {!$equal} {error "original entity changed: $type/$id"}
        }
    }
}

# ---- numeric helpers -------------------------------------------------------
proc ::FPCMeshBridge::sub {a b} {
    set out {}
    foreach x $a y $b {lappend out [expr {$x-$y}]}
    return $out
}
proc ::FPCMeshBridge::dot {a b} {
    set out 0.0
    foreach x $a y $b {set out [expr {$out+$x*$y}]}
    return $out
}
proc ::FPCMeshBridge::cross {a b} {
    lassign $a ax ay az
    lassign $b bx by bz
    return [list [expr {$ay*$bz-$az*$by}] [expr {$az*$bx-$ax*$bz}] [expr {$ax*$by-$ay*$bx}]]
}
proc ::FPCMeshBridge::scale {a factor} {
    set out {}
    foreach x $a {lappend out [expr {$x*$factor}]}
    return $out
}
proc ::FPCMeshBridge::nodePoint {nid} {
    return [hm_getvalue nodes id=$nid dataname=coordinates]
}

# Normalized position of a point on the recorded circular arc, or "" when off arc.
proc ::FPCMeshBridge::arcFraction {arc point} {
    set center [dict get $arc center]
    set radius [dict get $arc radius]
    set tol [dict get $arc tolerance]
    set delta [sub $point $center]
    if {abs([dot $delta [dict get $arc normal]])>$tol
        || abs(sqrt([dot $delta $delta])-$radius)>$tol} {return ""}
    set angle [expr {atan2([dot $delta [dict get $arc v]], [dot $delta [dict get $arc u]])}]
    set sweep [dict get $arc sweep]
    if {$sweep<0} {set angle [expr {-$angle}]}
    set pi [expr {acos(-1)}]
    set eps [expr {max(1e-7,$tol/$radius)}]
    if {$angle<-$eps} {set angle [expr {$angle+2*$pi}]}
    if {$angle<0} {set angle 0.0}
    if {$angle>abs($sweep)+$eps} {return ""}
    return [expr {min(1.0,$angle/abs($sweep))}]
}

# Distinct arc stations covered by the solid's hex nodes, plus interior count.
proc ::FPCMeshBridge::arcCoverage {arc nodes} {
    set fractions {}
    set tol [dict get $arc tolerance]
    set length [dict get $arc length]
    set eps [expr {max(1e-7,$tol/max($length,1e-12))}]
    foreach nid $nodes {
        set f [arcFraction $arc [nodePoint $nid]]
        if {$f ne ""} {lappend fractions $f}
    }
    set fractions [lsort -real $fractions]
    set total 0; set interior 0; set previous -1.0
    foreach f $fractions {
        if {$f-$previous>$eps} {
            incr total
            if {$f>$eps && $f<1.0-$eps} {incr interior}
            set previous $f
        }
    }
    return [list $total $interior]
}

# ---- acceptance ------------------------------------------------------------
proc ::FPCMeshBridge::badJacobians {elements threshold} {
    if {![llength $elements]} {return {}}
    *createmark elems 1 {*}$elements
    set bad {}
    foreach {eid jac} [hm_getelemcheckvalues 1 3 jacobian] {
        if {![string is double -strict $jac] || $jac != $jac || abs($jac)==Inf || $jac<$threshold} {
            lappend bad $eid
        }
    }
    return $bad
}

# One independent-reload pass over a solid's Hex8 set.
proc ::FPCMeshBridge::qualitySolid {solidId record params} {
    set elements [dict get $record hexes]
    if {![llength $elements]} {error "no hex elements recorded for solid $solidId"}
    if {[llength $elements] % [dict get $params thick_layers] != 0} {
        error "solid $solidId hex count is not divisible by thick_layers"
    }
    set bad [badJacobians $elements [dict get $params jacobian]]
    if {[llength $bad]} {error "solid $solidId Jacobian acceptance failed: [lindex $bad 0]"}
    set connectivity {}
    set faces {}
    set faceOrder {}
    set meshMin [dict get $params mesh_min_size]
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
        foreach edge {{0 1} {1 2} {2 3} {3 0} {4 5} {5 6} {6 7} {7 4} {0 4} {1 5} {2 6} {3 7}} {
            lassign $edge a b
            set pa [nodePoint [lindex $nodes $a]]; set pb [nodePoint [lindex $nodes $b]]
            set square 0.0
            foreach x $pa y $pb {set square [expr {$square+($x-$y)*($x-$y)}]}
            if {$square < $meshMin*$meshMin * 1.0e-6} {error "degenerate edge in element: $eid"}
        }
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
        if {$uses > 2} {error "non-manifold solid face in solid $solidId"}
        if {$uses == 1} {
            incr boundary
            set ordered [dict get $faceOrder $face]
            for {set i 0} {$i < 4} {incr i} {
                set edge [lsort -integer [list [lindex $ordered $i] [lindex $ordered [expr {($i+1)%4}]]]]
                dict incr boundaryEdges $edge
            }
        }
    }
    if {$boundary == 0} {error "empty exterior solid boundary in solid $solidId"}
    dict for {edge uses} $boundaryEdges {
        if {$uses != 2} {error "open or non-manifold exterior boundary edge in solid $solidId"}
    }
    set expected [dict get $record volume]
    if {$expected <= 0} {error "recorded solid volume is invalid: $solidId"}
    set ratio [expr {$volume/$expected}]
    if {abs($ratio-1) > 0.02} {
        error [format "solid %s mesh/geometry volume ratio %.4f is outside 2%%" $solidId $ratio]
    }
    set nodes {}
    foreach eid $elements {foreach nid [hm_getvalue elems id=$eid dataname=nodes] {lappend nodes $nid}}
    set nodes [lsort -unique -integer $nodes]
    foreach arc [dict get $record arcs] {
        lassign [arcCoverage $arc $nodes] total interior
        set closed [dict get $arc closed]
        set required [dict get $arc required]
        set needNodes [expr {$closed ? $required : $required+1}]
        if {$interior < 3 || $total < $needNodes} {
            error "solid $solidId circular arc coverage failed: stations=$total interior=$interior required=$needNodes"
        }
    }
    return [list [llength $elements] $ratio]
}

proc ::FPCMeshBridge::checkNoScratchComponents {} {
    *createmark comps 1 "by name only" tempfpc
    set work [hm_getmark comps 1]
    *createmark comps 1 "by name only" tempfpcsolid
    set legacy [hm_getmark comps 1]
    if {[llength $work] || [llength $legacy]} {error "scratch component left behind"}
    foreach id [ids comps] {
        set name [hm_getvalue comps id=$id dataname=name]
        if {[string match FPC_FAILED_* $name]} {error "failed-work component left behind: $name"}
    }
}

proc ::FPCMeshBridge::checkAdditions {initial final allowedList} {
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
