proc ::GeomClean::ComponentIds {entity component} {
    *createmark $entity 1 "by component id" $component
    return [lsort -unique -integer [hm_getmark $entity 1]]
}
proc ::GeomClean::EntityType {entity} {
    switch -- [string tolower $entity] {
        components {return comps}
        surfaces {return surfs}
        elements {return elems}
        materials {return mats}
        properties {return props}
        assemblies {return assems}
        default {return [string tolower $entity]}
    }
}
proc ::GeomClean::ExistingTypes {} {
    set types {}; foreach entity [hm_getexistingentitytypes] {lappend types [EntityType $entity]}
    return [lsort -unique $types]
}
proc ::GeomClean::GlobalCounts {} {
    set result {}
    foreach entity [lsort -unique [concat {comps solids surfs lines points elems nodes} [ExistingTypes]]] {
        dict set result $entity [llength [Ids $entity]]
    }
    return $result
}
proc ::GeomClean::References {entity id {flags 7} {reverse 0}} {
    set command hm_getreferencedentities
    if {$reverse} {set command hm_getcrossreferencedentities}
    set types [$command $entity $id $flags 2 0 0 -byid]
    set result {}
    foreach type [lsort $types] {dict set result [EntityType $type] [lsort -unique -integer [hm_getmark $type 2]]}
    return $result
}
proc ::GeomClean::ReferencesJson {references} {
    set fields {}; foreach {entity ids} $references {lappend fields $entity [CompactIdsJson $ids]}
    return [Object $fields]
}
proc ::GeomClean::ReferenceSnapshot {} {
    set snapshot {}
    foreach entity [ExistingTypes] {
        if {$entity in {comps components solids surfs surfaces lines points nodes elems elements}} {continue}
        foreach id [Ids $entity] {dict set snapshot "$entity:$id" [References $entity $id]}
    }
    return $snapshot
}
proc ::GeomClean::ReferenceSnapshotJson {snapshot} {
    set fields {}; foreach {entity references} $snapshot {lappend fields $entity [ReferencesJson $references]}
    return [Object $fields]
}
proc ::GeomClean::CountObject {counts} {return [Object $counts]}
proc ::GeomClean::Components {{memberships {}}} {
    set rows {}
    foreach component [Ids comps] {
        set counts {}; set entries {}
        foreach entity {solids surfs lines points elems nodes} {
            set ids [ComponentIds $entity $component]
            lappend counts $entity [llength $ids]
            lappend entries $entity [CompactIdsJson $ids]
        }
        set props null
        foreach data {property.id propertyid} {
            if {![catch {hm_getvalue comps id=$component dataname=$data} value] && [string is integer -strict $value]} {set props $value; break}
        }
        set assemblyIds {}; if {[dict exists $memberships $component]} {set assemblyIds [dict get $memberships $component]}
        lappend rows [Object [list id $component name [String [hm_getvalue comps id=$component dataname=name]] assembly_ids [Numbers $assemblyIds] \
            counts [Object $counts] entities [Object $entries] bbox [Bounds comps $component] property_id $props \
            collected_entities [ReferencesJson [References comps $component 1]] references [ReferencesJson [References comps $component 6]]]]
    }
    return [Array $rows]
}
proc ::GeomClean::Summary {} {
    set assemblies [AssemblySnapshot]
    return [Object [list version [String [Version]] counts [CountObject [GlobalCounts]] components [Components [AssemblyMemberships $assemblies]] \
        assemblies [AssembliesJson $assemblies] native_assembly_listing [Strings [hm_assemlist / 1 1 %]] \
        reference_snapshot [ReferenceSnapshotJson [ReferenceSnapshot]] capabilities [Capabilities]]]
}
proc ::GeomClean::ComponentByName {name} {
    set found {}
    foreach id [Ids comps] {if {[hm_getvalue comps id=$id dataname=name] eq $name} {lappend found $id}}
    if {[llength $found] > 1} {error "Ambiguous component name: $name"}
    return $found
}
proc ::GeomClean::ComponentIsEmpty {id} {
    foreach {entity ids} [References comps $id 1] {
        if {[llength $ids]} {return 0}
    }
    foreach entity {solids surfs lines points elems nodes} {
        if {[llength [ComponentIds $entity $id]]} {return 0}
    }
    return 1
}
proc ::GeomClean::OrganizeComponents {} {
    set groups [Get groups]
    set verifyAssembly [Get verify_assembly 1]
    set before [GlobalCounts]; set mappings {}; set claimed {}; set replacements {}
    set referenceBefore [ReferenceSnapshot]
    set memberships [AssemblyMemberships [AssemblySnapshot]]
    # Resolve the entire selection before changing collectors.
    foreach group $groups {
        set scope [dict get $group assembly_ids]
        foreach id [dict get $group source_ids] {
            if {[dict exists $claimed $id]} {error "Component appears in multiple merge groups: $id"}
            dict set claimed $id 1
            Select comps [list $id]
            if {$verifyAssembly} {
                set actual {}; if {[dict exists $memberships $id]} {set actual [dict get $memberships $id]}
                if {[lsort -unique -integer $actual] ne [lsort -unique -integer $scope]} {error "Component $id Assembly scope does not match the checked classification"}
            }
        }
    }
    foreach group $groups {
        set name [dict get $group target_name]
        set target [ComponentByName $name]
        if {![llength $target]} {
            set old [Ids comps]
            # HM 2020 clones attributes/data names but not the collected geometry.
            # The optional entityname argument is only available from HM 2022.
            *createentitysameas comps [lindex [dict get $group source_ids] 0]
            set target [Difference [Ids comps] $old]
            if {[llength $target] != 1} {error "Component creation did not produce one collector"}
            *setvalue comps id=[lindex $target 0] name=$name
        }
        set target [lindex $target 0]; set removed {}; set sourceRecords {}
        if {$verifyAssembly && [dict exists $memberships $target] && [lsort -unique -integer [dict get $memberships $target]] ne [lsort -unique -integer [dict get $group assembly_ids]]} {
            error "Target component $target belongs to another Assembly scope"
        }
        foreach source [dict get $group source_ids] {
            set sourceScope {}
            if {[dict exists $memberships $source]} {set sourceScope [dict get $memberships $source]}
            lappend sourceRecords [Object [list id $source name [String [hm_getvalue comps id=$source dataname=name]] \
                assembly_ids [Numbers $sourceScope] references [ReferencesJson [References comps $source 6]] collected_entities [ReferencesJson [References comps $source 1]]]]
            if {$source == $target} {continue}
            set sourceRefs [References comps $source 6]
            set targetRefs [References comps $target 6]
            # Component-based solver references cannot silently become the target
            # defaults. An unsupported heterogeneous assignment aborts this native
            # transaction, leaving the preceding saved HM intact.
            if {$sourceRefs ne $targetRefs} {
                error "Cannot preserve heterogeneous component data/attribute references for $source -> $target"
            }
            set incoming [References comps $source 7 1]
            # Native solid/element movement carries its children. Query remaining
            # source content after each move so descendants are not moved twice.
            foreach entity {solids surfs lines points elems nodes} {
                set ids [ComponentIds $entity $source]
                if {![llength $ids]} {continue}
                Select $entity $ids
                *movemark $entity 1 $name
            }
            # Discover and move additional native collected types rather than
            # deleting a collector that still contains connectors/other objects.
            foreach {entity ids} [References comps $source 1] {
                if {![llength $ids]} {continue}
                Select $entity $ids; *movemark $entity 1 $name
            }
            if {[dict size [References comps $source 1]]} {error "Source component $source still contains collected objects"}
            foreach {entity ids} $incoming {
                if {$entity in {assems assemblies}} {
                    foreach assembly $ids {Select comps [list $target]; *assemblyaddmark $assembly comps 1}
                } elseif {$entity == "sets"} {
                    foreach setId $ids {
                        set references [References sets $setId]
                        foreach compType {comps components} {
                            if {![dict exists $references $compType]} {continue}
                            set contents [dict get $references $compType]; set updated {}
                            foreach id $contents {lappend updated [expr {$id == $source ? $target : $id}]}
                            *setvalue sets id=$setId ids=[list $compType {*}[lsort -unique -integer $updated]]
                        }
                    }
                }
            }
            Select comps [list $source]
            *deletemark comps 1
            if {[lsearch -exact [Ids comps] $source] >= 0} {error "Empty component $source was not deleted"}
            lappend removed $source
            dict set replacements $source $target
        }
        Select comps [list $target]
        *metadatamarkstring comps 1 [Get provenance_key geom_clean_source_components] [Array $sourceRecords]
        lappend mappings [Object [list target_id $target target_name [String $name] source_ids [Numbers [dict get $group source_ids]] removed_ids [Numbers $removed]]]
    }
    set after [GlobalCounts]
    foreach {entity count} $before {
        if {$entity in {comps components}} {continue}
        if {![dict exists $after $entity] || $count != [dict get $after $entity]} {error "Name merging changed the number of $entity"}
    }
    set referenceAfter [ReferenceSnapshot]
    foreach {key references} $referenceBefore {
        foreach compType {comps components} {
            if {![dict exists $references $compType]} {continue}
            set updated {}
            foreach id [dict get $references $compType] {
                if {[dict exists $replacements $id]} {set id [dict get $replacements $id]}
                lappend updated $id
            }
            dict set references $compType [lsort -unique -integer $updated]
        }
        if {![dict exists $referenceAfter $key] || [dict get $referenceAfter $key] ne $references} {
            set actual {}; if {[dict exists $referenceAfter $key]} {set actual [dict get $referenceAfter $key]}
            error "Component merge did not preserve native collected/data/attribute references for $key: expected {$references}, actual {$actual}"
        }
    }
    # Name merging empties the source collectors, and the import may already
    # contain collectors with no collected objects. Drop them after the merge
    # and after reference preservation has been verified.
    set deletedEmpty {}
    foreach component [Ids comps] {
        if {[ComponentIsEmpty $component]} {
            Select comps [list $component]
            *deletemark comps 1
            if {[lsearch -exact [Ids comps] $component] >= 0} {error "Empty component $component was not deleted"}
            lappend deletedEmpty $component
        }
    }
    return [Object [list mappings [Array $mappings] deleted_empty_component_ids [Numbers $deletedEmpty] \
        before [CountObject $before] after [CountObject $after] summary [Summary]]]
}
