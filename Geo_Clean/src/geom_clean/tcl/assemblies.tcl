proc ::GeomClean::AssemblySnapshot {} {
    set result {}
    foreach id [Ids assems] {
        # HM 2020 exposes Assembly children as data-name references, not as
        # reference_flag=1 collected objects. Include all native references.
        set references [References assems $id]
        set components {}; set children {}
        if {[dict exists $references comps]} {set components [dict get $references comps]}
        if {[dict exists $references assems]} {set children [dict get $references assems]}
        dict set result $id [dict create id $id name [hm_getvalue assems id=$id dataname=name] component_ids $components child_assembly_ids $children]
    }
    return $result
}
proc ::GeomClean::AssembliesJson {snapshot} {
    set rows {}
    foreach {id row} $snapshot {
        lappend rows [Object [list id $id name [String [dict get $row name]] component_ids [Numbers [dict get $row component_ids]] child_assembly_ids [Numbers [dict get $row child_assembly_ids]]]]
    }
    return [Array $rows]
}
proc ::GeomClean::AssemblyMemberships {snapshot} {
    set result {}
    foreach {id row} $snapshot {
        foreach component [dict get $row component_ids] {dict lappend result $component $id}
    }
    return $result
}
proc ::GeomClean::AssemblyComponents {snapshot id {ancestors {}}} {
    if {[lsearch -exact $ancestors $id] >= 0} {error "Cyclic assembly hierarchy at $id"}
    if {![dict exists $snapshot $id]} {error "Missing Assembly $id"}
    set row [dict get $snapshot $id]
    set ids [dict get $row component_ids]
    foreach child [dict get $row child_assembly_ids] {
        set ids [concat $ids [AssemblyComponents $snapshot $child [concat $ancestors [list $id]]]]
    }
    return [lsort -unique -integer $ids]
}
proc ::GeomClean::ClassifyComponents {} {
    set summary [Summary]; set snapshot [AssemblySnapshot]; set before [GlobalCounts]; set checks {}
    foreach {id row} $snapshot {
        set components [AssemblyComponents $snapshot $id]
        set expected {}
        foreach entity {solids surfs elems} {
            set ids {}
            foreach component $components {set ids [concat $ids [ComponentIds $entity $component]]}
            dict set expected $entity [lsort -unique -integer $ids]
        }
        # The isolate command considers marks of ALL entity types. Remove any
        # old reference-query selections on mark 2 before marking this Assembly.
        foreach entity [ExistingTypes] {*clearmark $entity 2}
        *createmark assemblies 2 "by id only" $id
        if {[hm_getmark assemblies 2] ne [list $id]} {error "Assembly selection failed for $id"}
        *createstringarray 2 "elements_on" "geometry_on"
        *isolateonlyentitybymark 2 1 2
        set visible {}
        foreach entity {solids surfs elems} {
            *createmark $entity 1 displayed
            set ids [lsort -unique -integer [hm_getmark $entity 1]]
            dict set visible $entity $ids
            if {$ids ne [dict get $expected $entity]} {
                error "Assembly $id isolation disagrees with native $entity ownership: expected {[dict get $expected $entity]}, visible {$ids}"
            }
        }
        lappend checks [Object [list assembly_id $id name [String [dict get $row name]] status [String passed] \
            descendant_component_ids [Numbers $components] expected_entities [ReferencesJson $expected] visible_entities [ReferencesJson $visible] \
            method [String isolateonlyentitybymark] parameters [Strings {elements_on geometry_on}]]]
    }
    if {[GlobalCounts] ne $before} {error "Assembly inspection changed model entity counts"}
    # This operation is read-only and runs in its own native process. Its display
    # isolation is never written into the organized/final HM.
    if {[Get output_path] ne ""} {error "Assembly classification must not save isolated display state"}
    return [Object [list summary $summary assembly_checks [Array $checks] status [String passed]]]
}
