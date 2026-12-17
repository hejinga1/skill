# Tcl 8.5, HyperMesh 2020. Vendored to keep this project independently portable.
namespace eval ::MeshBridge {variable Created {}; variable Domain}
namespace eval ::hm::browser {}
if {![llength [info commands ::hm::browser::RestoreBrowserSelections]]} {
    proc ::hm::browser::RestoreBrowserSelections {args} {}
}
proc ::MeshBridge::Get {key {default {}}} {
    variable Request
    if {[dict exists $Request $key]} {return [dict get $Request $key]}
    return $default
}
proc ::MeshBridge::Quote {text} {
    set out "\""
    foreach c [split $text ""] {
        scan $c %c n
        switch -- $c {
            "\"" {append out {\"}}
            "\\" {append out {\\}}
            default {if {$n<32} {append out [format {\u%04x} $n]} else {append out $c}}
        }
    }
    return "$out\""
}
proc ::MeshBridge::Write {path text} {
    set f [open "$path.tmp" w]; fconfigure $f -encoding utf-8 -translation lf
    puts $f $text; close $f; file rename -force "$path.tmp" $path
}
proc ::MeshBridge::Read {path} {
    set f [open $path r]; fconfigure $f -encoding utf-8
    set text [read $f]; close $f; dict size $text; return $text
}
proc ::MeshBridge::Progress {stage} {Write [Get progress] [format {{"stage":%s}} [Quote $stage]]}
proc ::MeshBridge::Canonical {type} {
    switch -- [string tolower $type] {
        component - components - comps {return comps}
        element - elements - elems {return elems}
        surface - surfaces - surfs {return surfs}
        material - materials - mats {return mats}
        property - properties - props {return props}
        assembly - assemblies - assems {return assems}
        set - sets {return sets}
        node - nodes {return nodes}
        point - points {return points}
        line - lines {return lines}
        default {return [string tolower $type]}
    }
}
proc ::MeshBridge::Ids {type} {
    set live {}
    foreach id [hm_entitylist $type id all] {if {[hm_entityinfo exist $type $id -byid]} {lappend live $id}}
    return [lsort -integer -unique $live]
}
proc ::MeshBridge::Diff {a b} {
    set seen {}; foreach i $b {dict set seen $i 1}; set out {}
    foreach i $a {if {![dict exists $seen $i]} {lappend out $i}}
    return $out
}
proc ::MeshBridge::CompIds {type id} {
    *createmark $type 1 "by component id" $id
    return [lsort -integer -unique [hm_getmark $type 1]]
}
proc ::MeshBridge::FindComp {name} {
    *createmark comps 1 "by name only" $name
    set ids [hm_getmark comps 1]
    if {[llength $ids]!=1} {error "Component missing or ambiguous: $name"}
    return [lindex $ids 0]
}
proc ::MeshBridge::Exists {type name} {
    *createmark $type 1 "by name only" $name
    return [expr {[llength [hm_getmark $type 1]]>0}]
}
proc ::MeshBridge::NewComp {name} {
    variable Created
    if {[Exists comps $name]} {error "Output component already exists: $name"}
    *createentity comps includeid=0 name=$name
    set id [FindComp $name]; dict lappend Created comps $id
    *currentcollector components $name
    return $id
}
proc ::MeshBridge::NewSet {name ids {surface 0}} {
    variable Created
    if {![llength $ids] || [Exists sets $name]} {error "Set empty or already exists: $name"}
    set contactBefore {}; if {$surface} {set contactBefore [Ids contactsurfs]}
    if {$surface} {set card SURFACE_ELEMENT} else {set card ELSET}
    *createentity sets cardimage=$card includeid=0 name=$name
    set id [hm_getvalue sets name=$name dataname=id]
    if {$surface} {*createmark elems 1 {*}$ids; *segmentsetaddshells $name 1 0} else {*setvalue sets id=$id [format {ids={elems %s}} [join $ids " "]]}
    dict lappend Created sets $id
    if {$surface} {
        foreach contact [Diff [Ids contactsurfs] $contactBefore] {
            if {[hm_getvalue contactsurfs id=$contact dataname=name] ne $name} {error "Unexpected native surface object"}
            dict lappend Created contactsurfs $contact
        }
    }
    return $id
}
proc ::MeshBridge::BBox {type ids} {
    if {![llength $ids]} {error "No $type for bounding box"}
    *createmark $type 1 "by id only" {*}$ids
    return [hm_getboundingbox $type 1 2 0 0]
}
proc ::MeshBridge::Refs {type id {mode 7}} {
    set out {}
    foreach kind [lsort [hm_getreferencedentities $type $id $mode 2 0 0 -byid]] {
        set canonical [Canonical $kind]
        if {$type eq "comps" && $canonical eq "elems"} {continue}
        dict set out $canonical [lsort -integer -unique [hm_getmark $kind 2]]
    }
    return $out
}
proc ::MeshBridge::Record {type id} {
    if {![hm_entityinfo exist $type $id -byid]} {error "Entity missing: $type/$id"}
    switch -- $type {
        nodes {return [hm_getvalue nodes id=$id dataname=coordinates]}
        elems {return [list [hm_getvalue elems id=$id dataname=collector] [hm_getvalue elems id=$id dataname=config] [hm_getvalue elems id=$id dataname=nodes]]}
        comps {
            set geometry {}; foreach k {solids surfs lines points} {dict set geometry $k [CompIds $k $id]}
            return [list [hm_getvalue comps id=$id dataname=name] $geometry [Refs comps $id 6]]
        }
        solids {return [concat [BBox solids [list $id]] [hm_getvolumeofsolid solids $id]]}
        surfs - lines - points {return [BBox $type [list $id]]}
        default {return [Refs $type $id]}
    }
}
proc ::MeshBridge::Snapshot {} {
    set types {comps solids surfs lines points elems nodes}; set result {}
    foreach t [hm_getexistingentitytypes] {lappend types [Canonical $t]}
    foreach type [lsort -unique $types] {
        set rows {}
        foreach id [Ids $type] {
            set row [Record $type $id]
            # HyperMesh creates an empty default subsystem on STEP save/reload.
            # It has no user references and is not a model-content change.
            if {$type eq "subsystems" && ![dict size $row]} {continue}
            dict set rows $id $row
        }
        dict set result $type $rows
    }
    return $result
}
proc ::MeshBridge::Finite {value} {return [expr {[string is double -strict $value] && ![catch {expr {abs($value)<Inf}} ok] && $ok}]}
proc ::MeshBridge::EqualNumbers {a b} {
    if {[llength $a]!=[llength $b]} {return 0}
    foreach x $a y $b {if {![Finite $x] || ![Finite $y] || abs($x-$y)>max(1e-7,abs($y)*1e-7)} {return 0}}
    return 1
}
proc ::MeshBridge::PreservedBaseline {snapshot removed} {
    dict for {type ids} $removed {
        foreach id $ids {if {[dict exists $snapshot $type $id]} {dict unset snapshot $type $id}}
    }
    if {[dict exists $snapshot comps]} {
        dict for {id row} [dict get $snapshot comps] {
            set geom [lindex $row 1]
            foreach type {solids surfs lines points} {
                if {[dict exists $removed $type]} {dict set geom $type [Diff [dict get $geom $type] [dict get $removed $type]]}
            }
            lset row 1 $geom; dict set snapshot comps $id $row
        }
    }
    foreach type {modules assems} {
        if {[dict exists $snapshot $type]} {
            dict for {id row} [dict get $snapshot $type] {
                dict for {kind ids} $removed {
                    if {[dict exists $row $kind]} {
                        set remaining [Diff [dict get $row $kind] $ids]
                        if {[llength $remaining]} {dict set row $kind $remaining} else {dict unset row $kind}
                    }
                }
                dict set snapshot $type $id $row
            }
        }
    }
    return $snapshot
}
proc ::MeshBridge::CheckRecords {snapshot {allowed {}}} {
    dict for {type rows} $snapshot {
        dict for {id expected} $rows {
            set current [Record $type $id]
            if {$type in {modules assems}} {
                dict for {kind ids} $allowed {
                    if {![dict exists $current $kind]} {continue}
                    set original {}; if {[dict exists $expected $kind]} {set original [dict get $expected $kind]}
                    set currentIds [Diff [dict get $current $kind] [Diff $ids $original]]
                    if {[dict exists $expected $kind] || [llength $currentIds]} {dict set current $kind $currentIds} else {dict unset current $kind}
                }
            }
            set equal [expr {$current eq $expected}]
            if {$type in {nodes solids surfs lines points}} {set equal [EqualNumbers $current $expected]}
            if {!$equal} {error "Original entity/reference changed: $type/$id expected={$expected} actual={$current}"}
        }
    }
}
proc ::MeshBridge::CleanNodes {before} {
    set added [Diff [Ids nodes] $before]; set used {}
    foreach e [Ids elems] {foreach n [hm_getvalue elems id=$e dataname=nodes] {dict set used $n 1}}
    set unused {}; foreach n $added {if {![dict exists $used $n]} {lappend unused $n}}
    *clearmark nodes 1; *clearmark nodes 2; *clearlist nodes 1; *clearlist nodes 2
    if {[llength $unused]} {
        foreach n $unused {*nodeaddtempmark $n}
        *createmark nodes 1 {*}$unused; *deletemark nodes 1
        if {[llength [Diff $unused [Diff $unused [Ids nodes]]]]} {error "Unused node cleanup failed"}
    }
}
proc ::MeshBridge::CheckAdditions {initial final result} {
    variable Created
    set allowed $Created; set nodes {}; set elems {}
    foreach group [dict get $result groups] {
        foreach e [dict get $group ids] {
            dict set elems $e 1
            foreach n [hm_getvalue elems id=$e dataname=nodes] {dict set nodes $n 1}
        }
    }
    dict set allowed elems [dict keys $elems]; dict set allowed nodes [dict keys $nodes]
    if {[dict exists $result geometry]} {dict for {type ids} [dict get $result geometry] {dict set allowed $type $ids}}
    dict for {type rows} $final {
        set old {}; if {[dict exists $initial $type]} {set old [dict get $initial $type]}
        foreach id [dict keys $rows] {
            if {[dict exists $old $id]} {continue}
            if {![dict exists $allowed $type] || $id ni [dict get $allowed $type]} {error "Unexpected new entity: $type/$id"}
        }
    }
}
proc ::MeshBridge::Jacobians {ids dimension threshold} {
    if {![llength $ids]} {error "Empty quality inventory"}
    *createmark elems 1 {*}$ids
    set values [hm_getelemcheckvalues 1 $dimension jacobian]
    if {[llength $values]!=2*[llength $ids]} {error "Incomplete Jacobian query"}
    set checked {}; set minimum 1.0
    foreach {id jac} $values {
        if {$id ni $ids || [dict exists $checked $id] || ![Finite $jac] || $jac<$threshold} {error "Invalid/failed Jacobian: $id/$jac"}
        dict set checked $id 1; set minimum [expr {min($minimum,$jac)}]
    }
    return $minimum
}
proc ::MeshBridge::Faces {config} {
    if {$config==208} {return {{0 1 2 3} {4 5 6 7} {0 1 5 4} {1 2 6 5} {2 3 7 6} {3 0 4 7}}}
    if {$config==206} {return {{0 1 2} {3 4 5} {0 1 4 3} {1 2 5 4} {2 0 3 5}}}
    error "Unsupported solid config $config"
}
proc ::MeshBridge::Quality {ids configs threshold {connected 0} {minimum 0.000001}} {
    if {![llength $ids] || [llength [lsort -unique $ids]]!=[llength $ids]} {error "Empty/duplicate quality inventory"}
    set dimension [expr {[lindex $configs 0]<200 ? 2 : 3}]
    set jac [Jacobians $ids $dimension $threshold]
    set connections {}; set faces {}; set faceOrder {}; set surfaceEdges {}; set volume 0.0; set types {}
    foreach e $ids {
        set config [hm_getvalue elems id=$e dataname=config]
        if {$config ni $configs} {error "Unexpected element config $e/$config"}
        dict incr types $config
        set ns [hm_getvalue elems id=$e dataname=nodes]; set size [expr {$config%100}]
        if {[llength $ns]!=$size || [llength [lsort -unique $ns]]!=$size} {error "Degenerate element $e"}
        set sig [lsort -integer $ns]
        if {[dict exists $connections $sig]} {error "Duplicate connectivity $e"}; dict set connections $sig 1
        set points {}; foreach n $ns {set p [Record nodes $n]; foreach x $p {if {![Finite $x]} {error "Nonfinite node $n"}}; dict set points $n $p}
        for {set i 0} {$i<$size} {incr i} {
            for {set j [expr {$i+1}]} {$j<$size} {incr j} {
                set d 0.0; foreach a [dict get $points [lindex $ns $i]] b [dict get $points [lindex $ns $j]] {set d [expr {$d+($a-$b)**2}]}
                if {$d<=1e-12} {error "Coincident element nodes $e"}
            }
        }
        if {$dimension==3} {
            set v [hm_getvalue elems id=$e dataname=volume]
            if {![Finite $v] || $v<=0} {error "Non-positive volume $e"}; set volume [expr {$volume+$v}]
            foreach pattern [Faces $config] {
                set f {}; foreach i $pattern {lappend f [lindex $ns $i]}
                set key [lsort -integer $f]; dict lappend faces $key $e; dict set faceOrder $key $f
            }
        } else {
            for {set i 0} {$i<$size} {incr i} {
                set a [lindex $ns $i]; set b [lindex $ns [expr {($i+1)%$size}]]
                set d 0; foreach x [dict get $points $a] y [dict get $points $b] {set d [expr {$d+($x-$y)**2}]}
                if {$d<$minimum*$minimum} {error "Surface edge below minimum $e"}
                dict incr surfaceEdges [lsort -integer [list $a $b]]
            }
        }
    }
    if {$dimension==3} {
        set boundary {}; set adjacency {}; set exterior 0
        dict for {key owners} $faces {
            if {[llength $owners]>2} {error "Nonmanifold solid face"}
            if {[llength $owners]==2} {lassign $owners a b; dict lappend adjacency $a $b; dict lappend adjacency $b $a} else {
                incr exterior; set f [dict get $faceOrder $key]
                for {set i 0} {$i<[llength $f]} {incr i} {dict incr boundary [lsort -integer [list [lindex $f $i] [lindex $f [expr {($i+1)%[llength $f]}]]]]}
            }
        }
        if {!$exterior} {error "Empty exterior volume boundary"}
        dict for {edge count} $boundary {if {$count!=2} {error "Open/nonmanifold volume boundary"}}
        if {$connected} {
            set seen {}; set queue [list [lindex $ids 0]]
            while {[llength $queue]} {set e [lindex $queue end]; set queue [lrange $queue 0 end-1]; if {[dict exists $seen $e]} {continue}; dict set seen $e 1; if {[dict exists $adjacency $e]} {lappend queue {*}[dict get $adjacency $e]}}
            if {[dict size $seen]!=[llength $ids]} {error "Unconnected volume mesh"}
        }
    } else {dict for {edge count} $surfaceEdges {if {$count>2} {error "Nonmanifold surface edge"}}}
    return [dict create count [llength $ids] jacobian_min $jac volume $volume types $types]
}
proc ::MeshBridge::Group {ids configs {connected 0}} {return [dict create ids $ids configs $configs connected $connected]}
proc ::MeshBridge::CheckGroups {result} {
    set params [Get params]; set threshold [dict get $params jacobian]
    set minimum 0.000001
    if {[dict exists $params minimum_size]} {set minimum [dict get $params minimum_size]}
    if {[dict exists $params mesh_min_size]} {set minimum [dict get $params mesh_min_size]}
    foreach group [dict get $result groups] {Quality [dict get $group ids] [dict get $group configs] $threshold [dict get $group connected] $minimum}
    if {[dict exists $result sets]} {
        dict for {id ids} [dict get $result sets] {
            set actual [Refs sets $id]
            if {![dict exists $actual elems] || [lsort -integer [dict get $actual elems]] ne [lsort -integer $ids]} {error "Output set references differ: $id expected={$ids} actual={$actual}"}
        }
    }
}
proc ::MeshBridge::ExtractFaces {elements} {
    set protected 0; set saved "__MeshBridge_faces_saved"
    if {[Exists comps ^faces]} {
        set protected [FindComp ^faces]
        while {[Exists comps $saved]} {append saved _}
        *setvalue comps id=$protected name=$saved
    }
    set before [Ids elems]
    set code [catch {*createmark elems 1 {*}$elements; *findfaces elems 1; set added [Diff [Ids elems] $before]} msg opts]
    if {$protected && !$code && [llength $added]} {
        set generated [hm_getvalue elems id=[lindex $added 0] dataname=collector]
        set newName __MeshBridge_faces_new
        while {[Exists comps $newName]} {append newName _}
        *setvalue comps id=$generated name=$newName
    }
    if {$protected} {*setvalue comps id=$protected name=^faces}
    if {$code} {return -options $opts $msg}
    if {![llength $added]} {error "Find Faces created no exterior shells"}
    return $added
}
proc ::MeshBridge::DropEmptyFaces {beforeComps} {
    foreach c [Diff [Ids comps] $beforeComps] {
        set name [hm_getvalue comps id=$c dataname=name]
        if {($name eq "^faces" || [string match __MeshBridge_faces_new* $name]) && ![llength [CompIds elems $c]]} {*createmark comps 1 $c; *deletemark comps 1}
    }
}
proc ::MeshBridge::RunWithTolerance {} {
    variable Domain
    set node [hm_getoption node_tolerance]; set cleanup [hm_getoption cleanup_tolerance]
    set minimum 1.0
    dict for {key value} [Get params] {
        if {[string match *size $key]} {set minimum [expr {min($minimum,$value)}]}
    }
    set code [catch {
        *setoption cleanup_tolerance=[expr {min($cleanup,$minimum/10.0)}]
        *setoption node_tolerance=[expr {min($node,$minimum/100.0)}]
        ${Domain}::Run
    } result options]
    *setoption node_tolerance=$node; *setoption cleanup_tolerance=$cleanup
    if {$code} {return -options $options $result}
    return $result
}
proc ::MeshBridge::LoadModel {path} {
    hm_answernext yes
    if {[string tolower [file extension $path]] eq ".hm"} {
        *readfile $path 0
    } else {
        *setgeomrefinelevel 1
        set options [list "AttributesAsMetadata=on" "BodyIDAsMetadata=off" "CleanupTol=-0.01" \
            "ColorsAsMetadata=off" "CreationType=TreeOfComponents" "DensityAsMetadata=off" \
            "DoNotMergeEdges=off" "FullNameAsMetadata=off" "ImportBlanked=off" \
            "ImportCoordinateSystems=on" "ImportForVisualizationOnly=off" \
            "ImportFreeCurves=on" "ImportFreePoints=on" "LayerAsMetadata=off" \
            "LegacyHierarchyAsMetadata=off" "MID=MaterialId" "MaterialName=Material" \
            "MeshFlag=MeshFlag" "OriginalIdAsMetadata=on" "PID=PID" "PartNumber=PartNumber" \
            "Revision=Revision" "ScaleFactor=1.0" "SkipCreationOfSolid=off" "SplitComponents=Body" \
            "StitchingAcrossBodies=on" "TagsAsMetadata=on" "TargetUnits=CAD units" "ThicknessName=Thickness" "UID=UID"]
        set code [catch {*geomimport auto_detect $path {*}$options} text opts]
        set endCode [catch {*end_batch_import} endText endOpts]
        if {$code} {return -options $opts $text}
        if {$endCode} {return -options $endOpts $endText}
    }
}
proc ::MeshBridge::Dispatch {} {
    variable Domain; variable Created; set Created {}; set stage load
    set code [catch {
        if {[llength [info commands ${Domain}::Configure]]} {${Domain}::Configure}
        LoadModel [Get input]
        set stage [Get operation]; Progress $stage
        if {$stage eq "inspect"} {set json [${Domain}::Inspect]} elseif {$stage eq "check"} {
            set checked 0; set wanted [Get components]
            foreach c [Ids comps] {
                set name [hm_getvalue comps id=$c dataname=name]
                if {[llength $wanted] && $name ni $wanted} {continue}
                set shells {}; set solids {}
                foreach e [CompIds elems $c] {if {[hm_getvalue elems id=$e dataname=config]<200} {lappend shells $e} else {lappend solids $e}}
                if {[llength $shells]} {Quality $shells {103 104} [dict get [Get params] jacobian]; incr checked}
                if {[llength $solids]} {Quality $solids {206 208} [dict get [Get params] jacobian]; incr checked}
            }
            if {!$checked} {error "No supported mesh selected"}
            set json [format {{"success":true,"quality_passed":true,"checked_groups":%d}} $checked]
        } elseif {$stage eq "run"} {
            set initial [Snapshot]; set nodesBefore [Ids nodes]
            set result [RunWithTolerance]
            CleanNodes $nodesBefore
            set removed {}; if {[dict exists $result removed]} {set removed [dict get $result removed]}
            set preserved [PreservedBaseline $initial $removed]
            CheckRecords $preserved $Created
            set pending [expr {[dict exists $result pending] && [dict get $result pending]}]
            if {!$pending} {CheckGroups $result; ${Domain}::CheckExtra $result}
            set final [Snapshot]; CheckAdditions $initial $final $result
            Write [Get baseline] [dict create schema 1 initial $preserved final $final result $result allowed_new $Created pending $pending]
            hm_answernext yes; *writefile [Get output] 1
            if {![file isfile [Get output]] || ![file size [Get output]]} {error "Model not saved"}
            set meshingStatus passed; set qualityPassed true
            if {$pending} {set meshingStatus surface_pending; set qualityPassed false}
            set json [format {{"success":true,"saved":true,"meshing_status":%s,"quality_passed":%s,"pending":%s,"stage":%s,"scope":%s}} [Quote $meshingStatus] [expr {$qualityPassed ? {true} : {false}}] [expr {$pending ? {true} : {false}}] [Quote [Get stage]] [Quote [dict get $result scope]]]
        } elseif {$stage eq "validate"} {
            set baseline [Read [Get baseline]]
            if {[dict get $baseline schema]!=1} {error "Unsupported baseline"}
            CheckRecords [dict get $baseline initial] [dict get $baseline allowed_new]; CheckRecords [dict get $baseline final]
            set final [Snapshot]
            set expectedTypes [dict keys [dict get $baseline final]]
            set actualTypes [dict keys $final]
            set allTypes [lsort -unique [concat $expectedTypes $actualTypes]]
            foreach type $allTypes {
                set expectedRows {}
                set actualRows {}
                if {[dict exists $baseline final $type]} {set expectedRows [dict get $baseline final $type]}
                if {[dict exists $final $type]} {set actualRows [dict get $final $type]}
                if {[lsort -integer [dict keys $expectedRows]] ne [lsort -integer [dict keys $actualRows]]} {
                    error "Entity inventory changed on reload: $type expected=\[dict keys $expectedRows\] actual=\[dict keys $actualRows\]"
                }
            }
            set pending [expr {[dict exists $baseline pending] && [dict get $baseline pending]}]
            if {!$pending} {CheckGroups [dict get $baseline result]; ${Domain}::CheckExtra [dict get $baseline result]}
            set qualityPassed [expr {!$pending}]
            set json [format {{"success":true,"quality_passed":%s,"preservation_passed":true,"reload_passed":true,"pending":%s}} [expr {$qualityPassed ? {true} : {false}}] [expr {$pending ? {true} : {false}}]]
        } else {error "Unsupported operation"}
    } message options]
    if {$code} {
        if {$stage eq "run"} {catch {hm_answernext yes; *writefile [Get output] 1}}
        Write [Get report] [format {{"success":false,"stage":%s,"error":%s}} [Quote $stage] [Quote $message]]
        return -options $options $message
    }
    Write [Get report] $json
}
