namespace eval ::TetMeshOpt {
    variable CandidateSources {}; variable CandidateIds {}; variable CandidateMetrics {}; variable CandidateExpectations {}
}
proc ::TetMeshOpt::CanonicalType {type} {
    switch -- [string tolower $type] {
        components {return comps}
        elements {return elems}
        surfaces {return surfs}
        materials {return mats}
        properties {return props}
        assemblies {return assems}
        default {return [string tolower $type]}
    }
}
proc ::TetMeshOpt::Ids {type} {return [lsort -unique -integer [hm_entitylist $type id all]]}
proc ::TetMeshOpt::Refs {type id {flags 6}} {
    set types [hm_getreferencedentities $type $id $flags 2 0 0 -byid]
    set result {}
    foreach other [lsort $types] {
        dict set result [CanonicalType $other] [lsort -unique -integer [hm_getmark $other 2]]
    }
    return $result
}
proc ::TetMeshOpt::ComponentIds {type id} {
    *createmark $type 1 "by component id" $id
    return [lsort -unique -integer [hm_getmark $type 1]]
}
proc ::TetMeshOpt::Bounds {type id} {
    if {$type eq "comps" && ![llength [ComponentIds solids $id]] &&
        ![llength [ComponentIds surfs $id]] && [llength [ComponentIds elems $id]]} {
        return [MeshBounds $id]
    }
    *createmark $type 1 "by id only" $id
    if {[catch {hm_getboundingbox $type 1 2 0 0} result]} {return {}}
    return $result
}
proc ::TetMeshOpt::MeshBounds {id} {
    set nodes {}; set box {Inf Inf Inf -Inf -Inf -Inf}
    foreach eid [ComponentIds elems $id] {
        foreach node [hm_getvalue elems id=$eid dataname=nodes] {dict set nodes $node 1}
    }
    if {![dict size $nodes]} {return {}}
    foreach node [dict keys $nodes] {
        set axis 0
        foreach name {x y z} {
            set v [hm_getvalue nodes id=$node dataname=$name]
            lset box $axis [expr {min([lindex $box $axis],$v)}]
            set high [expr {$axis+3}]
            lset box $high [expr {max([lindex $box $high],$v)}]
            incr axis
        }
    }
    return $box
}
proc ::TetMeshOpt::Record {type id} {
    if {![hm_entityinfo exist $type $id -byid]} {error "原模型的 $type/$id 已不存在"}
    switch -- $type {
        nodes {
            set result {}
            foreach axis {x y z} {lappend result [format %.17g [hm_getvalue nodes id=$id dataname=$axis]]}
            return $result
        }
        elems {
            return [list [hm_getvalue elems id=$id dataname=collector] \
                [hm_getvalue elems id=$id dataname=config] [hm_getvalue elems id=$id dataname=nodes]]
        }
        comps {
            set geometry {}
            foreach entity {solids surfs lines points} {dict set geometry $entity [ComponentIds $entity $id]}
            return [list name [hm_getvalue comps id=$id dataname=name] geometry $geometry refs [Refs comps $id]]
        }
        solids {return [list [Bounds solids $id] [hm_getvolumeofsolid solids $id]]}
        surfs - lines - points {return [Bounds $type $id]}
        default {return [Refs $type $id 7]}
    }
}
proc ::TetMeshOpt::Snapshot {} {
    set types {}
    foreach type [hm_getexistingentitytypes] {lappend types [CanonicalType $type]}
    set records {}; set counts {}
    foreach type [lsort -unique [concat {comps solids surfs lines points elems nodes} $types]] {
        set ids [Ids $type]; set items {}
        foreach id $ids {dict set items $id [Record $type $id]}
        dict set records $type $items
        if {$type ni {comps elems nodes}} {dict set counts $type [llength $ids]}
    }
    return [dict create records $records protected_counts $counts]
}
proc ::TetMeshOpt::CheckPreserved {baseline candidates} {
    set errors {}
    dict for {type items} [dict get $baseline records] {
        dict for {id expected} $items {
            if {[catch {Record $type $id} current]} {lappend errors $current; continue}
            if {$type in {assems modules} && [dict exists $current comps]} {
                set original {}
                foreach component [dict get $current comps] {if {$component ni $candidates} {lappend original $component}}
                if {[llength $original]} {dict set current comps $original} else {dict unset current comps}
            }
            set equal [expr {$current eq $expected}]
            if {$type in {nodes surfs lines points}} {set equal [NumericEqual $current $expected]}
            if {$type eq "solids"} {
                set equal [expr {[NumericEqual [lindex $current 0] [lindex $expected 0]] &&
                    [NumericEqual [lindex $current 1] [lindex $expected 1]]}]
            }
            if {!$equal} {lappend errors "原模型的 $type/$id 数据或引用改变"}
        }
    }
    dict for {type expected} [dict get $baseline protected_counts] {
        if {[llength [Ids $type]] != $expected} {lappend errors "原模型的 $type 数量改变"}
    }
    return $errors
}
proc ::TetMeshOpt::NumericEqual {left right} {
    if {[llength $left] != [llength $right]} {return 0}
    foreach a $left b $right {
        if {![string is double -strict $a] || ![string is double -strict $b]} {return 0}
        if {abs($a-$b)>max(1e-7,abs($b)*1e-7)} {return 0}
    }
    return 1
}
proc ::TetMeshOpt::CreateCandidate {source name} {
    set before [Ids comps]
    *createentitysameas comps $source
    set created {}; foreach id [Ids comps] {if {$id ni $before} {lappend created $id}}
    if {[llength $created] != 1} {error "候选组件创建未产生一个唯一组件"}
    set id [lindex $created 0]
    # Register ownership before any later operation can fail.
    dict set ::NewTetmeshOpt::OwnedComponents $id [hm_getvalue comps id=$id dataname=name]
    *setvalue comps id=$id name=$name
    dict set ::NewTetmeshOpt::OwnedComponents $id $name
    if {[Refs comps $source] ne [Refs comps $id]} {error "候选组件未保留原组件的属性/材料引用"}
    set types [hm_getcrossreferencedentities comps $source 7 2 0 0 -byid]
    foreach type $types {
        if {[CanonicalType $type] ne "assems"} {continue}
        set parents [hm_getmark $type 2]
        foreach assembly $parents {
            *createmark comps 1 $id
            *assemblyaddmark $assembly comps 1
        }
    }
    lappend ::TetMeshOpt::CandidateIds $id
    return $id
}
proc ::TetMeshOpt::ComponentsJson {} {
    set rows {}
    foreach id [Ids comps] {
        set counts {}
        foreach type {solids surfs elems} {lappend counts $type [llength [ComponentIds $type $id]]}
        lappend rows [Object [list id $id name [String [hm_getvalue comps id=$id dataname=name]] \
            counts [Object $counts] bbox [Numbers [Bounds comps $id]] refs [String [Refs comps $id]]]]
    }
    return [Array $rows]
}
proc ::TetMeshOpt::SelectedComponents {{needGeometry 0}} {
    set ids [Get component_ids]
    if {$ids eq ""} {
        set ids [Ids comps]
        if {[Get operation] eq "check"} {
            set meshed {}; foreach id $ids {if {[llength [ComponentIds elems $id]]} {lappend meshed $id}}
            set ids $meshed
        }
    }
    set result {}
    foreach id $ids {
        if {![string is integer -strict $id] || ![hm_entityinfo exist comps $id -byid]} {error "组件 ID 不存在：$id"}
        if {$needGeometry && ![llength [ComponentIds solids $id]]} {error "组件 $id 不含 solid"}
        lappend result $id
    }
    if {![llength $result]} {error "模型没有可选择的组件"}
    return [lsort -unique -integer $result]
}
proc ::TetMeshOpt::Quality {id {expectedVolume ""} {expectedBounds {}}} {
    set ids [ComponentIds elems $id]
    set badType 0; set badVolume 0; set badHeight 0; set badEdge 0; set badCollapse 0
    set maxEdge 0.0; set minHeight 0.0; set minEdge 0.0; set minCollapse 0.0; set volume 0.0
    set faces {}; set nodeSeen {}; set connections {}; set duplicateElements 0
    foreach eid $ids {
        ::NewTetmesh::CheckCancelled
        set nodes [hm_getvalue elems id=$eid dataname=nodes]
        if {[hm_getvalue elems id=$eid dataname=config] != 204 || [llength $nodes] != 4} {incr badType; continue}
        # Identical node connectivity means a duplicated element, not a closed
        # interior face pair; such a mesh has no valid volume boundary.
        set connection [join [lsort -integer $nodes] ,]
        if {[dict exists $connections $connection]} {incr duplicateElements}
        dict set connections $connection 1
        set height [hm_getvalue elems id=$eid dataname=shortestaltitude]
        set edge [hm_getvalue elems id=$eid dataname=shortestside]
        set area [hm_getvalue elems id=$eid dataname=largestfacearea]
        set v [hm_getvalue elems id=$eid dataname=volume]
        set collapse [expr {$area>0 ? $height/sqrt($area)/1.2408064788027995 : 0.0}]
        if {$v <= 0} {incr badVolume}
        set volume [expr {$volume+abs($v)}]
        if {$height < [Get minimum_size]} {incr badHeight}
        if {$edge < [Get minimum_size]} {incr badEdge}
        if {$collapse < [Get minimum_collapse]} {incr badCollapse}
        if {$minHeight == 0 || $height < $minHeight} {set minHeight $height}
        if {$minEdge == 0 || $edge < $minEdge} {set minEdge $edge}
        if {$minCollapse == 0 || $collapse < $minCollapse} {set minCollapse $collapse}
        set coords {}
        foreach node $nodes {
            dict set nodeSeen $node 1
            lappend coords [list [hm_getvalue nodes id=$node dataname=x] \
                [hm_getvalue nodes id=$node dataname=y] [hm_getvalue nodes id=$node dataname=z]]
        }
        for {set a 0} {$a < 4} {incr a} {
            for {set b [expr {$a+1}]} {$b < 4} {incr b} {
                set d 0.0
                for {set axis 0} {$axis < 3} {incr axis} {
                    set delta [expr {[lindex $coords $a $axis]-[lindex $coords $b $axis]}]
                    set d [expr {$d+$delta*$delta}]
                }
                set maxEdge [expr {max($maxEdge,sqrt($d))}]
            }
        }
        foreach indices {{0 1 2} {0 1 3} {0 2 3} {1 2 3}} {
            set face {}; foreach index $indices {lappend face [lindex $nodes $index]}
            dict incr faces [join [lsort -integer $face] ,]
        }
    }
    set nonmanifoldFaces 0; set boundaryEdges {}
    dict for {face uses} $faces {
        if {$uses > 2} {incr nonmanifoldFaces}
        if {$uses != 1} {continue}
        set n [split $face ,]
        foreach pair {{0 1} {0 2} {1 2}} {
            dict incr boundaryEdges "[lindex $n [lindex $pair 0]],[lindex $n [lindex $pair 1]]"
        }
    }
    set freeEdges 0; set nonmanifoldEdges 0
    dict for {edge uses} $boundaryEdges {
        if {$uses == 1} {incr freeEdges} elseif {$uses > 2} {incr nonmanifoldEdges}
    }
    set badJacobian 0
    if {[llength $ids] && !$badType} {
        *createmark elems 1 {*}$ids
        set badJacobian [llength [hm_getelemcheckelems 1 3 jacobian below [Get jacobian]]]
    }
    set box [MeshBounds $id]; set volumeError 0.0; set boundsError 0.0
    if {$expectedVolume ne "" && $expectedVolume > 0} {
        set volumeError [expr {abs($volume-$expectedVolume)/$expectedVolume}]
    }
    if {[llength $expectedBounds] == 6 && [llength $box] == 6} {
        for {set i 0} {$i < 6} {incr i} {
            set boundsError [expr {max($boundsError,abs([lindex $box $i]-[lindex $expectedBounds $i]))}]
        }
    }
    set passed [expr {[llength $ids]>0 && !$badType && !$badVolume && !$badHeight && !$badEdge &&
        !$badCollapse && !$badJacobian && !$freeEdges && !$nonmanifoldEdges && !$nonmanifoldFaces &&
        !$duplicateElements &&
        $maxEdge <= [Get maximum_size] && $volumeError <= [Get volume_tolerance] &&
        $boundsError <= max(0.001,[Get element_size]*0.1)}]
    return [dict create passed $passed component_id $id element_count [llength $ids] node_count [dict size $nodeSeen] \
        invalid_type $badType invalid_volume $badVolume height_failures $badHeight edge_failures $badEdge \
        collapse_failures $badCollapse jacobian_failures $badJacobian free_boundary_edges $freeEdges \
        nonmanifold_boundary_edges $nonmanifoldEdges nonmanifold_faces $nonmanifoldFaces \
        duplicate_elements $duplicateElements \
        min_height $minHeight min_edge $minEdge min_collapse $minCollapse max_edge $maxEdge \
        volume $volume volume_relative_error $volumeError bbox_error $boundsError]
}
proc ::TetMeshOpt::MeshVolume {id} {
    set result 0.0
    foreach eid [ComponentIds elems $id] {
        if {[hm_getvalue elems id=$eid dataname=config] ni {204 210}} {error "已有网格优化只接受 Tet4/Tet10"}
        set result [expr {$result+abs([hm_getvalue elems id=$eid dataname=volume])}]
    }
    if {$result <= 0} {error "原组件 $id 的网格没有有效体积"}
    return $result
}
proc ::TetMeshOpt::ExpectedGeometry {id} {
    set solids [ComponentIds solids $id]
    if {![llength $solids]} {return [list [MeshVolume $id] [Bounds comps $id]]}
    set volume 0.0
    foreach solid $solids {set volume [expr {$volume+[hm_getvolumeofsolid solids $solid]}]}
    *createmark solids 1 {*}$solids
    return [list $volume [hm_getboundingbox solids 1 1 0 0]]
}
proc ::TetMeshOpt::ValidateCandidate {source output} {
    set sourceId [hm_getvalue comps name=$source dataname=id]
    set outputId [hm_getvalue comps name=$output dataname=id]
    lassign [ExpectedGeometry $sourceId] volume box
    dict set ::TetMeshOpt::CandidateExpectations $outputId [list $volume $box]
    set quality [Quality $outputId $volume $box]
    dict set ::TetMeshOpt::CandidateMetrics $outputId $quality
    if {![dict get $quality passed]} {error "候选网格质量/体积/闭合性未通过：$quality"}
}
proc ::TetMeshOpt::CheckCandidateGeometry {source output} {
    set sourceId [hm_getvalue comps name=$source dataname=id]
    set outputId [hm_getvalue comps name=$output dataname=id]
    lassign [ExpectedGeometry $sourceId] expected box
    set volume [MeshVolume $outputId]
    if {abs($volume-$expected)>$expected*[Get volume_tolerance]} {
        error "优化导出体积/单位不一致，停止原生修复：source=$expected candidate=$volume"
    }
    set current [Bounds comps $outputId]
    if {[llength $box] != 6 || [llength $current] != 6} {error "无法验证优化候选的几何范围"}
    foreach a $current b $box {
        if {abs($a-$b)>max(0.001,[Get element_size]*0.1)} {error "优化候选范围改变，停止原生修复"}
    }
}
