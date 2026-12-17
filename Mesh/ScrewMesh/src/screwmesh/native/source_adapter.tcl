# Protocol, save and acceptance boundary around the unmodified legacy ScrewMesh procedure.
proc ::ScrewBridge::runOriginalStructureTet {output componentsText params baseline legacyFolder simlabPath} {
    ensureCore
    set names [componentsFromArg $componentsText]
    if {![llength $names]} {error "no structure components"}
    applyParams $params
    set ::Screwmesh::template [hm_info -appinfo SPECIFIEDPATH TEMPLATES_DIR]
    set ::Screwmesh::simpath $simlabPath
    foreach file {meshopt_sold.py inpclean.bat} {
        if {![file isfile [file join $legacyFolder $file]]} {error "missing original structure workflow resource: $file"}
    }
    foreach name $names {
        if {[llength [componentIds elems [findComponent $name]]]} {error "structure component already contains elements: $name"}
    }
    set initial [snapshot]
    set code [catch {
        set records {}
        set allElements {}
        set nativeReturns {}
        foreach name $names {
            set before [ids elems]
            set returned [::Screwmesh::ScrewMesh $name $legacyFolder]
            if {[llength $returned] != 2} {error "original ScrewMesh returned no mesh statistics: $name"}
            set added [listDiff [ids elems] $before]
            if {![llength $added]} {error "original ScrewMesh generated no structure elements: $name"}
            qualityStructureTet $added [dict create {*}$params]
            lappend allElements {*}$added
            foreach eid $added {
                set cid [hm_getvalue elems id=$eid dataname=collector]
                set outputName [hm_getvalue comps id=$cid dataname=name]
                if {[dict exists $initial comps $cid] && $outputName ni $names} {error "original import assigned new mesh to an unselected component: $outputName"}
                if {[findComponent $outputName] != $cid} {error "original imported component is ambiguous: $outputName"}
                dict set records $outputName [dict create component_id $cid elements [componentIds elems $cid] source_component $name]
            }
            lappend nativeReturns [format {{\"source_component\":%s,\"tria3\":%d,\"maximum_length\":%s}} [quote $name] [lindex $returned 0] [lindex $returned 1]]
        }
        checkRecords $initial
        set final [snapshot]
        set allowedEntities {}
        dict for {type items} $final {
            if {$type in {nodes elems}} {continue}
            dict for {id value} $items {
                if {![dict exists $initial $type $id]} {dict set allowedEntities $type $id $value}
            }
        }
        checkAdditions $initial $final $allElements $allowedEntities
        saveDict $baseline [dict create initial $initial final $final structures $records \
            params [dict create {*}$params] total_elements [lsort -integer -unique $allElements] allowed_entities $allowedEntities]
        hm_answernext yes
        *writefile $output 1
        if {![file isfile $output] || [file size $output] == 0} {error "original structure workflow did not save an HM"}
    } err opts]
    if {$code} {
        if {[catch {restore $initial} rollbackErr rollbackOpts]} {
            dict append opts -errorinfo "\nSTRUCTURE_TET_ROLLBACK_FAILED: $rollbackErr"
            if {[dict exists $rollbackOpts -errorinfo]} {dict append opts -errorinfo "\n[dict get $rollbackOpts -errorinfo]"}
        }
        return -options $opts $err
    }
    return "\{\"success\":true,\"saved\":true,\"meshing_status\":\"passed\",\"stage\":\"structure_tet\",\"source_entrypoint\":\"ScrewMesh\",\"native_returns\":\[[join $nativeReturns ,]\]\}"
}
