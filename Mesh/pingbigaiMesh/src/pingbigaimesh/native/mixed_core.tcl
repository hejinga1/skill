# Headless adapter for the byte-for-byte vendored SolidMixedMesh.tcl.
# Meshing, node merge, volume offset, solder and replacement algorithms remain
# in the original namespace; this file only translates the portable request.
namespace eval ::ShieldMesh {namespace path ::MeshBridge}

proc ::ShieldMesh::OriginalParams {} {
    set p [Get params]
    set names [Get components]
    set ids [Get solids]
    if {[llength $ids]} {
        set entityType solids
        set targetIds $ids
    } else {
        set entityType comps
        set targetIds $names
    }
    return [dict create entityType $entityType targetIds $targetIds \
        elementSize [dict get $p mesh_size] thicknessLayers 1 \
        solderHeight [dict get $p solder_height] side [Get side] \
        meshMinSize [dict get $p mesh_min_size] jacobian [dict get $p jacobian]]
}

proc ::ShieldMesh::Inspect {} {
    set params [OriginalParams]
    set solids [::SolidMixedMesh::ResolveSolids $params]
    set rows {}
    foreach solid $solids {
        if {[catch {::SolidMixedMesh::Plan $solid $params} plan]} {
            lappend rows [format {{"id":%d,"eligible":false,"reason":%s}} $solid [Quote $plan]]
        } else {
            lappend rows [format {{"id":%d,"eligible":true,"thickness":%.17g,"source_faces":[%s],"destination_faces":[%s]}} \
                $solid [dict get $plan actualThickness] [join [dict get $plan source] ,] [join [dict get $plan dest] ,]]
        }
    }
    return [format {{"success":true,"solids":[%s],"scope":"original SolidMixedMesh native basic thickness and global-Z face groups"}} [join $rows ,]]
}

proc ::ShieldMesh::PendingResult {message} {
    set result [dict create groups {} scope shield_surface_pending bodies {} couplings {} \
        removed {} pending 1 pending_error $message]
    if {[info exists ::SolidMixedMesh::work]} {
        dict for {solid plan} $::SolidMixedMesh::work {
            if {[dict exists $plan shells] && [llength [dict get $plan shells]]} {
                dict lappend result groups [Group [dict get $plan shells] {103 104}]
            }
        }
    }
    return $result
}

proc ::ShieldMesh::Run {} {
    set params [OriginalParams]
    set stage [Get stage]
    set beforeElems [Ids elems]
    set beforeNodes [Ids nodes]
    set beforeComps [Ids comps]
    set oldSolder {}
    set oldSolderNodes {}
    if {[Get replace_solder]} {
        foreach solid [::SolidMixedMesh::ResolveSolids $params] {
            set plan [::SolidMixedMesh::Plan $solid $params]
            set name "[dict get $plan component]-CJ-R-SAC305"
            if {[Exists comps $name]} {
                set comp [FindComp $name]
                foreach e [CompIds elems $comp] {
                    lappend oldSolder $e
                    lappend oldSolderNodes {*}[hm_getvalue elems id=$e dataname=nodes]
                }
            }
        }
    }
    set oldSolder [lsort -integer -unique $oldSolder]
    set oldSolderNodes [lsort -integer -unique $oldSolderNodes]
    unset -nocomplain ::SolidMixedMesh::work
    # The original transaction cannot restore a dirty, node-less database.
    # A native save is the only supported way to establish that clean baseline.
    if {[hm_info database_modified] && ![llength [::SolidMixedMesh::AllIds nodes]]} {
        hm_answernext yes
        *writefile preclean.hm 1
        if {[hm_info database_modified]} {error "Cannot establish a clean geometry baseline before the original transaction"}
    }
    set code [catch {
        if {$stage eq "surface" && [Get allow_surface_pending 0]} {
            ::SolidMixedMesh::GenerateCore $params $stage 1
        } else {
            ::SolidMixedMesh::Generate $params $stage
        }
    } plans options]
    if {$code} {
        if {$stage eq "surface" && [Get allow_surface_pending 0] &&
            [dict exists $options -errorcode] &&
            [dict get $options -errorcode] eq {SMM SOURCE_QUALITY}} {
            return [PendingResult $plans]
        }
        return -options $options $plans
    }
    set result [dict create groups {} scope $stage bodies {} couplings {} removed {}]
    set expectedRemoved {}
    dict for {solid plan} $plans {
        if {$stage eq "surface"} {
            dict lappend result groups [Group [dict get $plan shells] {103 104}]
        } else {
            dict lappend result groups [Group [dict get $plan volumeElements] {206 208} 1]
            if {[dict exists $plan solderElements] && [llength [dict get $plan solderElements]]} {
                dict lappend result groups [Group [dict get $plan solderElements] {206 208}]
            }
            dict lappend result bodies $plan
            if {![dict exists $plan adoptedSource] && [dict exists $plan shells]} {
                dict lappend expectedRemoved elems {*}[dict get $plan shells]
            }
        }
    }
    if {[llength $oldSolder]} {dict lappend expectedRemoved elems {*}$oldSolder}
    set removedElems [Diff $beforeElems [Ids elems]]
    set removedNodes [Diff $beforeNodes [Ids nodes]]
    set removedComps [Diff $beforeComps [Ids comps]]
    if {[llength $removedComps]} {error "Original algorithm removed an unexpected component: $removedComps"}
    if {[llength $removedElems]} {
        set allowed $expectedRemoved
        if {![dict exists $allowed elems]} {set allowed [dict create elems {}]}
        foreach e $removedElems {
            if {$e ni [dict get $allowed elems]} {error "Original algorithm removed an unexpected element: $e"}
        }
        dict set result removed elems $removedElems
    }
    if {[llength $removedNodes]} {
        foreach n $removedNodes {
            if {$n ni $oldSolderNodes} {error "Original algorithm removed an unexpected node: $n"}
        }
        dict set result removed nodes $removedNodes
    }
    dict for {solid plan} $plans {
        if {[dict exists $plan solderComponentId]} {
            dict lappend ::MeshBridge::Created comps [dict get $plan solderComponentId]
        }
    }
    return $result
}

proc ::ShieldMesh::CheckExtra {result} {
    foreach plan [dict get $result bodies] {
        if {![dict exists $plan volumeElements]} {continue}
        set ids [dict get $plan volumeElements]
        ::SolidMixedMesh::ValidateVolume $plan $ids
        if {[dict exists $plan bodyBySource]} {
            dict for {source volume} [dict get $plan bodyBySource] {
                set ns [hm_getvalue elems id=$volume dataname=nodes]
                set half [expr {[llength $ns]/2}]
                set center {0 0 0}
                for {set i 0} {$i < $half} {incr i} {
                    set p [Record nodes [lindex $ns $i]]
                    foreach j {0 1 2} {lset center $j [expr {[lindex $center $j]+[lindex $p $j]/double($half)}]}
                }
                set best 1e300; set normal {}
                foreach face [dict get $plan source] {
                    set q [hm_getsurfacenormalatcoordinate $face {*}$center]
                    set d2 0.0
                    foreach a $center b [lrange $q 0 2] {set d2 [expr {$d2+($a-$b)**2}]}
                    if {$d2 < $best} {set best $d2; set normal [lrange $q 3 5]}
                }
                if {![llength $normal]} {error "Cannot re-resolve source CAD normal for body element $volume"}
                set delta {0 0 0}
                for {set i 0} {$i < $half} {incr i} {
                    set a [Record nodes [lindex $ns $i]]
                    set b [Record nodes [lindex $ns [expr {$i+$half}]]]
                    foreach j {0 1 2} {lset delta $j [expr {[lindex $delta $j]+([lindex $b $j]-[lindex $a $j])/double($half)}]}
                }
                set dot 0.0
                foreach a $delta b $normal {set dot [expr {$dot+$a*$b}]}
                if {$dot >= -1e-6} {error "Body element $volume does not enter the source solid"}
            }
        }
    }
    foreach plan [dict get $result bodies] {
        if {![dict exists $plan solderElements] || ![llength [dict get $plan solderElements]]} {continue}
        set direction [expr {[dict get $plan params side] eq "FRONT" ? -1 : 1}]
        set height [dict get $plan params solderHeight]
        foreach e [dict get $plan solderElements] {
            set ns [hm_getvalue elems id=$e dataname=nodes]
            set half [expr {[llength $ns]/2}]
            for {set i 0} {$i < $half} {incr i} {
                set a [lindex $ns $i]; set b [lindex $ns [expr {$i+$half}]]
                set p [Record nodes $a]; set q [Record nodes $b]
                set dz [expr {[lindex $q 2]-[lindex $p 2]}]
                set xy [expr {hypot([lindex $q 0]-[lindex $p 0],[lindex $q 1]-[lindex $p 1])}]
                set d2 0.0
                foreach x $p y $q {set d2 [expr {$d2+($y-$x)**2}]}
                if {$dz*$direction <= 0 || $xy > 0.045*$height+1e-8 ||
                    abs($dz-$direction*$height) > 0.001*$height+1e-8 ||
                    abs(sqrt($d2)-$height) > 0.001*$height+1e-8} {
                    error "Solder direction/height/interface acceptance failed for element $e"
                }
            }
        }
    }
}
