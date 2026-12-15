proc ::GeomClean::ValidateGapCycle {ids} {
    set epsilon [Get geometry_precision 0.000001]
    if {![string is double -strict $epsilon] || $epsilon <= 0} {error "Invalid boundary precision"}
    set vertices {}; set endpoints {}
    foreach id $ids {
        set points [hm_getcoordinatesofpointsonline $id {0.0 1.0}]
        if {[llength $points] != 2} {error "Cannot verify endpoints for gap line $id"}
        set keys {}
        foreach point $points {
            if {[llength $point] != 3} {error "Invalid endpoint for gap line $id"}
            set values {}
            foreach value $point {
                if {[Number $value] eq "null"} {error "Invalid coordinate for gap line $id"}
                lappend values [expr {round($value / $epsilon)}]
            }
            set key [join $values :]
            lappend keys $key; dict lappend vertices $key $id
        }
        dict set endpoints $id $keys
    }
    foreach attached [dict values $vertices] {
        if {[llength $attached] != 2} {error "Gap lines do not form a complete independent cycle"}
    }
    set visited {}; set pending [list [lindex $ids 0]]
    while {[llength $pending]} {
        set id [lindex $pending 0]; set pending [lrange $pending 1 end]
        if {[dict exists $visited $id]} {continue}
        dict set visited $id 1
        foreach vertex [dict get $endpoints $id] {set pending [concat $pending [dict get $vertices $vertex]]}
    }
    if {[dict size $visited] != [llength $ids]} {error "Multiple disconnected gap cycles must use separate requests"}
}
proc ::GeomClean::GapLineEndpoints {id} {
    set epsilon [Get geometry_precision 0.000001]
    set points [hm_getcoordinatesofpointsonline $id {0.0 1.0}]
    if {[llength $points] != 2} {error "Cannot verify endpoints for gap line $id"}
    set keys {}
    foreach point $points {
        if {[llength $point] != 3} {error "Invalid endpoint for gap line $id"}
        set values {}
        foreach value $point {
            if {[Number $value] eq "null"} {error "Invalid coordinate for gap line $id"}
            lappend values [expr {round($value / $epsilon)}]
        }
        lappend keys [join $values :]
    }
    return $keys
}
proc ::GeomClean::RuledBoundaryPair {ids} {
    # A missing rectangular face leaves the two long opposite arcs; ruling
    # between them rebuilds the exact thin band instead of a spline over the
    # whole loop. Prefer the longest non-adjacent pair for other ring shapes.
    if {[llength $ids] == 2} {return $ids}
    set rows {}
    foreach id $ids {
        set length [hm_linelength $id]
        if {[Number $length] eq "null"} {error "Cannot measure gap line $id"}
        lappend rows [list $id $length [GapLineEndpoints $id]]
    }
    set rows [lsort -real -decreasing -index 1 $rows]
    set count [llength $rows]
    for {set i 0} {$i < $count} {incr i} {
        for {set j [expr {$i+1}]} {$j < $count} {incr j} {
            set first [lindex $rows $i 2]; set second [lindex $rows $j 2]
            if {[lsearch -exact $first [lindex $second 0]] < 0 && [lsearch -exact $first [lindex $second 1]] < 0} {
                return [list [lindex $rows $i 0] [lindex $rows $j 0]]
            }
        }
    }
    return [list [lindex $rows 0 0] [lindex $rows 1 0]]
}
proc ::GeomClean::PatchGapRuled {component ids} {
    set tolerance [Get stitch_tolerance 0.01]
    if {![string is double -strict $tolerance] || $tolerance <= 0} {error "Invalid stitch tolerance"}
    set pair [RuledBoundaryPair $ids]
    Select lines $ids
    *currentcollector components [hm_getvalue comps id=$component dataname=name]
    *surfacemode 4
    set old [Ids surfs]
    *createlist lines 1 {*}$pair
    *surfacecreateruled 1 1 0 2 1 0 1
    set added [Difference [Ids surfs] $old]
    if {![llength $added]} {error "Ruled gap patch returned without creating a surface"}
    foreach id $added {
        if {[hm_getvalue surfs id=$id dataname=collector.id] != $component} {error "Patched surface was assigned to another component"}
    }
    *createmark surfs 1 "by collector" $component
    if {[catch {*selfstitchcombine 1 3 $tolerance $tolerance} message]} {
        error "Gap stitch failed: $message"
    }
    return $added
}
proc ::GeomClean::ApplyRepairPlan {} {
    set deletion [Get delete_surface_ids]; set patches [Get gap_groups]
    if {[llength $deletion] && [llength $patches]} {error "Delete and patch must use separate model versions; rescan after deletion"}
    set before [GlobalCounts]; set created {}; set details {}
    if {[llength $deletion]} {
        Select surfs $deletion
        foreach id $deletion {
            if {[llength [hm_getsolidsfromsurface $id]]} {error "Deletion surface $id belongs to a solid"}
        }
        *deletemark surfs 1
        foreach id $deletion {if {[lsearch -exact [Ids surfs] $id] >= 0} {error "Surface $id was not deleted"}}
    }
    # Validate every gap before editing any geometry.
    foreach group $patches {
        set component [dict get $group component_id]; set ids [dict get $group line_ids]
        if {![llength $ids]} {error "Empty gap boundary"}
        Select comps [list $component]; Select lines $ids
        foreach id $ids {
            if {[hm_getlinetype $id] != 1} {error "Gap line $id is not a geometric free edge"}
            set owners [hm_getsurfacesfromedge $id]
            if {![llength $owners]} {error "Gap line $id has no surface owner"}
            foreach surface $owners {
                if {[hm_getvalue surfs id=$surface dataname=collector.id] != $component || [llength [hm_getsolidsfromsurface $surface]]} {
                    error "Gap line $id is outside the selected unowned surface component $component"
                }
            }
        }
        ValidateGapCycle $ids
    }
    set method [Get patch_method surfacecreateruled_selfstitch]
    foreach group $patches {
        set component [dict get $group component_id]; set ids [dict get $group line_ids]
        if {$method eq "surfacecreateruled_selfstitch"} {
            set added [PatchGapRuled $component $ids]
        } elseif {$method eq "surfacesplineonlinesloop_67"} {
            *currentcollector components [hm_getvalue comps id=$component dataname=name]
            *surfacemode 4
            set old [Ids surfs]; Select lines $ids
            *surfacesplineonlinesloop 1 1 0 67
            set added [Difference [Ids surfs] $old]
            if {![llength $added]} {error "Gap patch returned without creating a surface"}
            foreach id $added {
                if {[hm_getvalue surfs id=$id dataname=collector.id] != $component} {error "Patched surface was assigned to another component"}
            }
        } else {
            error "Unsupported patch_method: $method"
        }
        set created [concat $created $added]
        lappend details [Object [list component_id $component line_ids [Numbers $ids] created_surface_ids [Numbers $added] method [String $method]]]
    }
    set after [GlobalCounts]
    foreach key {solids nodes elems} {if {[dict get $after $key] != [dict get $before $key]} {error "Surface cleanup unexpectedly changed $key"}}
    if {[dict get $after surfs] != [dict get $before surfs]-[llength $deletion]+[llength $created]} {error "Unexpected surface count after cleanup"}
    return [Object [list deleted_surface_ids [Numbers $deletion] created_surface_ids [Numbers $created] patches [Array $details] summary [Summary]]]
}
proc ::GeomClean::CreateSolids {} {
    set groups [Require surface_groups]; set before [Ids solids]; set created {}
    foreach group $groups {
        set ids [dict get $group surface_ids]; set component [dict get $group component_id]
        if {![llength $ids]} {error "Empty solid surface group"}
        Select comps [list $component]; Select surfs $ids
        foreach id $ids {
            if {[hm_getvalue surfs id=$id dataname=collector.id] != $component || [llength [hm_getsolidsfromsurface $id]]} {
                error "Solid candidate contains foreign or already owned surface $id"
            }
        }
        Select surfs $ids
        set closed 0
        foreach bound [hm_getsolidboundsforsurfaces mark=1 exclude_solids=1] {
            if {[lsort -unique -integer $bound] eq [lsort -unique -integer $ids]} {set closed 1}
        }
        if {!$closed} {error "Solid candidate is not an independently validated native closed surface group"}
    }
    foreach group $groups {
        set component [dict get $group component_id]
        *currentcollector components [hm_getvalue comps id=$component dataname=name]
        set old [Ids solids]; Select surfs [dict get $group surface_ids]
        *solids_create_from_surfaces 1 4 -1 2
        set added [Difference [Ids solids] $old]
        if {![llength $added]} {error "Closed surface group did not create a solid"}
        foreach id $added {
            if {[hm_getvalue solids id=$id dataname=collector.id] != $component || [hm_getvolumeofsolid solids $id] <= 0} {
                error "Created solid $id is invalid or belongs to another component"
            }
        }
        set created [concat $created $added]
    }
    return [Object [list created_solid_ids [Numbers $created] previous_solid_ids [Numbers $before] summary [Summary]]]
}
