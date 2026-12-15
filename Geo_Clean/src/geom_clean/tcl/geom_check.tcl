proc ::GeomClean::SurfaceArea {id} {
    foreach entity {surfs surfaces} {
        if {![catch {hm_getareaofsurface $entity $id} value] && [Number $value] ne "null"} {return $value}
    }
    return null
}
proc ::GeomClean::GeometrySnapshot {} {
    variable Errors; set Errors {}
    set originalCounts [GlobalCounts]
    set surfaceRows {}; set lineRows {}; set solidRows {}; set edgeOwners {}; set free {}; set nonmanifold {}
    set lineIds [Ids lines]
    set primaryError ""
    if {[catch {*createmark lines 1 "by topology" free; set primary [hm_getmark lines 1]} primaryError]} {set primary {}}
    set types {}
    foreach id $lineIds {
        if {[catch {hm_getlinetype $id} type]} {lappend Errors "Cannot query topology for line $id"; continue}
        dict set types $id $type
        if {$type == 1} {lappend free $id}
        if {$type == 3} {lappend nonmanifold $id}
    }
    set method "createmark_by_topology_free"
    if {[lsort -unique -integer $primary] ne [lsort -unique -integer $free]} {set method "hm_getlinetype_1_version_adapter"}
    foreach id [Ids surfs] {
        set loops {}; set allEdges {}
        if {[catch {hm_getsurfaceedges $id} nativeLoops]} {
            lappend Errors "Cannot query boundary loops for surface $id"
        } else {
            foreach loop $nativeLoops {
                set valid {}
                foreach line $loop {
                    if {![string is integer -strict $line]} {error "Unexpected surface-edge result for surface $id"}
                    lappend valid $line; lappend allEdges $line
                    dict lappend edgeOwners $line $id
                }
                lappend loops [Numbers $valid]
            }
        }
        set owners {}
        if {[catch {hm_getsolidsfromsurface $id} owners]} {lappend Errors "Cannot query solid ownership of surface $id"; set owners {}}
        set component [hm_getvalue surfs id=$id dataname=collector.id]
        lappend surfaceRows [Object [list id $id component_id $component solid_ids [Numbers $owners] \
            loops [Array $loops] edges [Numbers [lsort -unique -integer $allEdges]] area [SurfaceArea $id] bbox [Bounds surfs $id]]]
    }
    foreach id $lineIds {
        set owners {}
        if {[dict exists $edgeOwners $id]} {set owners [lsort -unique -integer [dict get $edgeOwners $id]]}
        if {![catch {hm_getsurfacesfromedge $id} queried]} {set owners [lsort -unique -integer $queried]}
        set samples {}; set endpoints {}
        if {![catch {hm_getcoordinatesofpointsonline $id {0.0 0.5 1.0}} points]} {
            foreach point $points {lappend samples [Numbers $point]}
            if {[llength $points] == 3} {set endpoints [list [lindex $samples 0] [lindex $samples 2]]}
        }
        set type null; if {[dict exists $types $id]} {set type [dict get $types $id]}
        set length null
        if {[catch {hm_linelength $id} value] || [Number $value] eq "null" || $value <= 0} {
            lappend Errors "Native line $id is invalid, degenerate, or has no measurable positive length"
        } else {set length [Number $value]}
        lappend lineRows [Object [list id $id type $type length $length surface_ids [Numbers $owners] samples [Array $samples] endpoints [Array $endpoints] bbox [Bounds lines $id]]]
    }
    foreach id [Ids solids] {
        set surfaces {}; set volume null; set closed false
        if {[catch {hm_getsurfacesfromsolid $id bounding} surfaces]} {lappend Errors "Cannot query solid $id surfaces"}
        if {![catch {hm_getvolumeofsolid solids $id} value]} {set volume [Number $value]}
        if {[llength $surfaces]} {
            Select surfs $surfaces
            if {[catch {hm_getsolidboundsforsurfaces mark=1 exclude_solids=0} bounds]} {
                lappend Errors "Cannot validate closed bounds for solid $id"
            } else {
                # A valid solid may expose an outer shell plus internal closed
                # face sets; the closed-bound query returns them as separate
                # groups. Coverage of all solid surfaces, not one exact group,
                # is the correct closed test.
                set covered {}
                foreach group $bounds {set covered [concat $covered $group]}
                if {[llength $covered] && [lsort -unique -integer $covered] eq [lsort -unique -integer $surfaces]} {set closed true}
            }
        }
        lappend solidRows [Object [list id $id component_id [hm_getvalue solids id=$id dataname=collector.id] \
            surface_ids [Numbers $surfaces] volume $volume closed $closed bbox [Bounds solids $id]]]
    }
    set closedGroups {}
    *createmark surfs 1 all
    if {[catch {hm_getsolidboundsforsurfaces mark=1 exclude_solids=1} bounds]} {
        lappend Errors "Cannot inspect closed unowned surface bounds"
    } else {foreach group $bounds {lappend closedGroups [Numbers $group]}}
    set pairs {}; set epsilon [Get geometry_precision 0.000001]
    foreach component [Ids comps] {
        set ids [ComponentIds surfs $component]
        if {[llength $ids] < 2} {continue}
        Select surfs $ids
        if {[catch {*surfacemark_duplicate_check 1 1 4 0 1 $epsilon} message]} {
            lappend Errors "Native duplicate-surface comparison unavailable: $message"; continue
        }
        set secondary [hm_getmark surfs 1]; set primary [Difference $ids $secondary]
        foreach copy $secondary {
            foreach main $primary {
                Select surfs [list $main]
                *createmark surfs 2 "by id only" $copy
                if {[catch {*surfacemark_duplicate_check 1 2 10 0 1 $epsilon} message]} {
                    lappend Errors "Cannot compare duplicate surfaces $main/$copy: $message"; break
                }
                if {[llength [hm_getmark surfs 1]] && [llength [hm_getmark surfs 2]]} {
                    lappend pairs [Numbers [list $main $copy]]; break
                }
            }
        }
    }
    # Check intersections within each connected surface object. Separate valid
    # CAD bodies may have design contact; they are not automatically debris.
    set pending [Ids surfs]; set intersections {}
    while {[llength $pending]} {
        set group {}; set queue [list [lindex $pending 0]]
        while {[llength $queue]} {
            set id [lindex $queue 0]; set queue [lrange $queue 1 end]
            if {[lsearch -exact $group $id] >= 0} {continue}
            lappend group $id
            foreach owners [dict values $edgeOwners] {
                if {[lsearch -exact $owners $id] >= 0} {set queue [concat $queue $owners]}
            }
        }
        set pending [Difference $pending $group]
        set code [catch {
            hm_collisioninit 0 $epsilon
            Select surfs $group
            hm_collisionentitycreate surfs 1 0 0 0 0 0 0 0 0
            hm_collisioncheck 0 0 1 0 0 0 0
            set hits [hm_getmark surfs 1]
        } message]
        catch {hm_collisionend}
        if {$code} {lappend Errors "Native connected-object intersection check unavailable: $message"} \
        elseif {[llength $hits]} {lappend intersections [Numbers $hits]}
    }
    if {[GlobalCounts] ne $originalCounts} {error "Geometry inspection changed model entity counts"}
    return [Object [list summary [Summary] surfaces [Array $surfaceRows] lines [Array $lineRows] solids [Array $solidRows] \
        freeEdgeIds [Numbers $free] freeEdgeCount [llength $free] hasFreeEdge [Bool [expr {[llength $free] > 0}]] \
        duplicate_surface_pairs [Array $pairs] intersection_surface_groups [Array $intersections] \
        nonmanifold_line_ids [Numbers $nonmanifold] closed_surface_groups [Array $closedGroups] selection_method [String $method] errors [Strings $Errors]]]
}
