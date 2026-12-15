# Headless adaptation of SolidMixedMesh.tcl. Native basic thickness, mixed
# source mesh, one-layer inward offset, BACK planar correction and solder.
namespace eval ::ShieldMesh {namespace path ::MeshBridge}
proc ::ShieldMesh::P {key} {return [dict get [Get params] $key]}
proc ::ShieldMesh::Thickness {solid} {
    *createmark solids 1 $solid
    foreach row [hm_getgeometricthinsolidinfo solids 1] {
        lassign $row value id
        if {$id==$solid && [llength $row]==2 && [Finite $value] && $value>0} {return $value}
    }
    error "No finite native basic thickness for Solid $solid"
}
proc ::ShieldMesh::Plan {solid} {
    set thickness [Thickness $solid]
    *createmark solids 1 $solid
    set candidates [hm_getgeometricthinsolidinfo solids 1 mode=advanced]
    if {[llength $candidates]!=1} {error "Thin-solid source groups are ambiguous: $solid"}
    lassign [lindex $candidates 0] estimate id master slave along
    if {$id!=$solid || ![llength $master] || ![llength $slave] || ![llength $along]} {error "Incomplete thin-solid source groups"}
    set keep {}
    foreach f $along {
        set b [BBox surfs [list $f]]; set p {}
        foreach i {0 1 2} {lappend p [expr {([lindex $b $i]+[lindex $b [expr {$i+3}]])/2.0}]}
        set q [hm_getsurfacenormalatcoordinate $f {*}$p]
        if {abs([lindex $b 5]-[lindex $b 2])<1e-6 && [lindex $q 5]>0.99} {lappend master $f} elseif {abs([lindex $b 5]-[lindex $b 2])<1e-6 && [lindex $q 5]<-0.99} {lappend slave $f} else {lappend keep $f}
    }
    set a [BBox surfs $master]; set b [BBox surfs $slave]
    set za [expr {([lindex $a 2]+[lindex $a 5])/2.0}]; set zb [expr {([lindex $b 2]+[lindex $b 5])/2.0}]
    if {abs($za-$zb)<1e-6} {error "FRONT/BACK cannot be distinguished along global Z"}
    if {$za>$zb} {set front $master; set back $slave} else {set front $slave; set back $master}
    if {[Get side] eq "FRONT"} {set source $front; set dest $back} else {set source $back; set dest $front}
    set owner [hm_getvalue solids id=$solid dataname=collector]
    return [dict create solid $solid component $owner name [hm_getvalue comps id=$owner dataname=name] source $source dest $dest along $keep thickness $thickness]
}
proc ::ShieldMesh::Solids {} {
    set result [Get solids]
    foreach name [Get components] {lappend result {*}[CompIds solids [FindComp $name]]}
    set result [lsort -integer -unique $result]
    if {![llength $result]} {error "Selected components contain no solids"}
    foreach id $result {if {![hm_entityinfo exist solids $id -byid]} {error "Solid missing: $id"}}
    return $result
}
proc ::ShieldMesh::Closest {faces p} {
    set best 1e300; set answer {}; set owner 0
    foreach s $faces {
        set q [hm_getsurfacenormalatcoordinate $s {*}$p]
        if {[llength $q]!=6} {error "Incomplete native CAD normal"}
        set d2 0; foreach x $p y [lrange $q 0 2] {set d2 [expr {$d2+($x-$y)**2}]}
        if {$d2<$best} {set best $d2; set answer $q; set owner $s}
    }
    return [list [expr {sqrt($best)}] $answer $owner]
}
proc ::ShieldMesh::Source {plan} {
    set owner [dict get $plan component]; set faces [dict get $plan source]
    if {[Get stage] eq "volume"} {
        set ids {}; set own [CompIds elems $owner]
        foreach face $faces {
            *createmark elems 1 "by surface" $face
            set count 0
            foreach e [hm_getmark elems 1] {
                if {$e in $own && [hm_getvalue elems id=$e dataname=config] in {103 104}} {lappend ids $e; incr count}
            }
            if {!$count} {error "Volume stage requires complete saved source mesh on every selected source face"}
        }
        set ids [lsort -integer -unique $ids]
    } else {
        *currentcollector components [dict get $plan name]
        set before [Ids elems]
        *createmark surfs 1 {*}$faces; *defaultremeshsurf 1 [P mesh_size] 2 2 2 0 1 1 1 0 0 0 0
        set ids [Diff [Ids elems] $before]
        set repair [MergeCloseSourceNodes $plan $ids]
        set ids [dict get $repair ids]
    }
    return $ids
}
proc ::ShieldMesh::PolygonVector {nodes points} {
    set out {0.0 0.0 0.0}
    set a [dict get $points [lindex $nodes 0]]
    for {set i 1} {$i<[llength $nodes]-1} {incr i} {
        set b [dict get $points [lindex $nodes $i]]; set c [dict get $points [lindex $nodes $i+1]]]
        set u {}; set v {}
        foreach x $a y $b {lappend u [expr {$y-$x}]}
        foreach x $a y $c {lappend v [expr {$y-$x}]}
        for {set j 0} {$j<3} {incr j} {
            lset out $j [expr {[lindex $out $j]+0.5*([lindex $u [expr {($j+1)%3}]]*[lindex $v [expr {($j+2)%3}]]-[lindex $u [expr {($j+2)%3}]]*[lindex $v [expr {($j+1)%3}]])}]
        }
    }
    return $out
}
proc ::ShieldMesh::MeshTopology {elements} {
    set edges {}; set signatures {}
    dict for {e ns} $elements {
        set sig [lsort -integer $ns]
        if {[dict exists $signatures $sig]} {return [dict create valid 0 reason duplicate]}
        dict set signatures $sig 1
        for {set i 0} {$i<[llength $ns]} {incr i} {dict incr edges [lsort -integer [list [lindex $ns $i] [lindex $ns [expr {($i+1)%[llength $ns]}]]]]}
    }
    set boundary {}
    dict for {edge count} $edges {
        if {$count>2} {return [dict create valid 0 reason nonmanifold]}
        if {$count==1} {lappend boundary $edge}
    }
    return [dict create valid 1 boundary [lsort $boundary]]
}
proc ::ShieldMesh::ContractionProposal {elements points keep drop} {
    set proposed {}; set changed {}; set deleted {}; set originalVector {0 0 0}; set newVector {0 0 0}
    dict for {e old} $elements {
        set next {}
        foreach node $old {
            if {$node==$drop} {set node $keep}
            if {![llength $next] || [lindex $next end]!=$node} {lappend next $node}
        }
        if {[llength $next]>1 && [lindex $next 0]==[lindex $next end]} {set next [lrange $next 0 end-1]}
        if {[llength [lsort -integer -unique $next]]!=[llength $next]} {return [dict create valid 0 reason nonadjacentCollapse]}
        if {$next ne $old} {
            lappend changed $e
            set before [PolygonVector $old $points]
            foreach i {0 1 2} {lset originalVector $i [expr {[lindex $originalVector $i]+[lindex $before $i]}]}
            if {[llength $next]<3} {lappend deleted $e; continue}
            set after [PolygonVector $next $points]; set dot 0.0; set square 0.0
            foreach a $before b $after {set dot [expr {$dot+$a*$b}]; set square [expr {$square+$a*$a}]}
            if {$square<1e-24 || $dot<=0.2*$square} {return [dict create valid 0 reason inversion]}
            foreach i {0 1 2} {lset newVector $i [expr {[lindex $newVector $i]+[lindex $after $i]}]}
        }
        dict set proposed $e $next
    }
    set oldTopo [MeshTopology $elements]; set newTopo [MeshTopology $proposed]
    if {![dict get $oldTopo valid] || ![dict get $newTopo valid]} {return [dict create valid 0 reason topology]}
    if {[dict get $oldTopo boundary] ne [dict get $newTopo boundary]} {return [dict create valid 0 reason boundaryChanged]}
    set error2 0; set scale 0
    foreach a $originalVector b $newVector {set error2 [expr {$error2+($a-$b)**2}]; set scale [expr {$scale+$a*$a}]}
    if {$error2>1e-8*max($scale,1e-24)} {return [dict create valid 0 reason areaChanged]}
    return [dict create valid 1 elements $proposed changed $changed deleted $deleted]
}
proc ::ShieldMesh::MergeCloseSourceNodes {plan ids} {
    set tolerance [P mesh_min_size]
    set own {}; set elements {}; set points {}; set edges {}; set protected {}
    foreach e $ids {
        dict set own $e 1; set ns [hm_getvalue elems id=$e dataname=nodes]; dict set elements $e $ns
        foreach n $ns {if {![dict exists $points $n]} {dict set points $n [Record nodes $n]}}
        for {set i 0} {$i<[llength $ns]} {incr i} {dict incr edges [lsort -integer [list [lindex $ns $i] [lindex $ns [expr {($i+1)%[llength $ns]}]]]]}
    }
    dict for {edge count} $edges {if {$count!=2} {foreach n $edge {dict set protected $n 1}}}
    set lines {}
    foreach s [dict get $plan source] {foreach loop [hm_getsurfaceedges $s] {lappend lines {*}$loop}}
    if {[llength $lines]} {foreach n [hm_getgeometrynodes [concat $lines [lsort -integer -unique $lines]]] {dict set protected $n 1}}
    foreach e [Ids elems] {
        if {[dict exists $own $e]} {continue}
        foreach n [hm_getvalue elems id=$e dataname=nodes] {if {[dict exists $points $n]} {dict set protected $n 1}}
    }
    set surfaceNodes {}
    foreach s [dict get $plan source] {
        *createmark elems 1 "by surface" $s
        foreach e [hm_getmark elems 1] {
            if {![dict exists $own $e]} {continue}
            foreach n [dict get $elements $e] {dict set surfaceNodes $n $s 1}
        }
    }
    set cells {}; set removed {}; set merged 0; set skipped 0; set candidates 0
    foreach n [lsort -integer [dict keys $points]] {
        if {[dict exists $protected $n]} {continue}
        set p [dict get $points $n]; set cell {}
        foreach x $p {lappend cell [expr {int(floor($x/$tolerance))}]}
        set nearby {}; lassign $cell ix iy iz
        foreach dx {-1 0 1} {foreach dy {-1 0 1} {foreach dz {-1 0 1} {
            set key [list [expr {$ix+$dx}] [expr {$iy+$dy}] [expr {$iz+$dz}]]
            if {[dict exists $cells $key]} {lappend nearby {*}[dict get $cells $key]}
        }}}
        set combined 0
        foreach keep [lsort -integer -unique $nearby] {
            if {[dict exists $removed $keep]} {continue}
            set q [dict get $points $keep]; set distance 0.0
            foreach a $p b $q {set distance [expr {$distance+($a-$b)**2}]}
            if {$distance >= $tolerance*$tolerance} {continue}
            incr candidates; set sharedSurface 0
            if {[dict exists $surfaceNodes $n] && [dict exists $surfaceNodes $keep]} {
                foreach s [dict keys [dict get $surfaceNodes $n]] {if {[dict exists [dict get $surfaceNodes $keep] $s]} {set sharedSurface 1; break}}
            }
            if {!$sharedSurface} {incr skipped; continue}
            set proposal [ContractionProposal $elements $points $keep $n]
            if {![dict get $proposal valid]} {incr skipped; continue}
            set proposed [dict get $proposal elements]; set changed [dict get $proposal changed]
            set before [Ids elems]; set created {}; set mapped {}
            set code [catch {
                foreach e $changed {
                    if {![dict exists $proposed $e]} {continue}
                    set ns [dict get $proposed $e]; set comp [hm_getvalue elems id=$e dataname=collector]
                    *currentcollector components [hm_getvalue comps id=$comp dataname=name]
                    set type [hm_getvalue elems id=$e dataname=type]
                    if {[llength $ns] != [llength [dict get $elements $e]]} {set type 1}
                    *createlist nodes 1 {*}$ns; *createelement [expr {100+[llength $ns]}] $type 1 0
                    set added [Diff [Ids elems] [concat $before $created]]
                    if {[llength $added]!=1} {error "Local reconstruction did not create one replacement element"}
                    set newId [lindex $added 0]; lappend created $newId; dict set mapped $e $newId
                }
            } msg opts]
            if {$code} {
                set added [Diff [Ids elems] $before]
                if {[llength $added]} {*createmark elems 1 {*}$added; *deletemark elems 1}
                return -options $opts $msg
            }
            *createmark elems 1 {*}$changed; *deletemark elems 1
            set nextElements {}
            dict for {e ns} $proposed {if {[dict exists $mapped $e]} {dict set nextElements [dict get $mapped $e] $ns} else {dict set nextElements $e $ns}}
            set elements $nextElements; set ids [lsort -integer [dict keys $elements]]
            set actual {}; foreach e $ids {dict set actual $e [hm_getvalue elems id=$e dataname=nodes]}
            if {[dict get [MeshTopology $actual] boundary] ne [dict get [MeshTopology $proposed] boundary]} {error "Source boundary changed after node contraction"}
            dict set removed $n $keep; incr merged; set combined 1; break
        }
        if {!$combined} {dict lappend cells $cell $n}
    }
    if {[dict size $removed]} {
        *clearmark nodes 1; *clearmark nodes 2
        *createmark nodes 1 {*}[dict keys $removed]; *nodemarkcleartempmark 1
    }
    return [dict create ids $ids merged $merged skipped $skipped candidates $candidates]
}
proc ::ShieldMesh::Center {nodes coords} {
    set center {0 0 0}
    foreach n $nodes {foreach i {0 1 2} {lset center $i [expr {[lindex $center $i]+[lindex [dict get $coords $n] $i]/double([llength $nodes])}]}}
    return $center
}
# Restrict correction to the verified planar BACK upper cap. This is the
# upstream local plane-intersection repair, not the retired CAD-ray sweep.
proc ::ShieldMesh::RepairBackPlanes {plan bodyBySource coords connectivity thickness} {
    if {[Get side] ne "BACK"} {return}
    set constraints {}; set nodeMap {}; set incidents {}; set owners {}
    set targetZ [lindex [BBox surfs [dict get $plan dest]] 5]
    dict for {e v} $bodyBySource {
        set ns [hm_getvalue elems id=$v dataname=nodes]; set half [expr {[llength $ns]/2}]
        for {set j 0} {$j<$half} {incr j} {
            set a [lindex $ns $j]; set b [lindex $ns [expr {$j+$half}]]
            if {[dict exists $nodeMap $a] && [dict get $nodeMap $a]!=$b} {error "Native offset shared-node mismatch"}
            dict set nodeMap $a $b; dict lappend incidents $a $e
        }
        set src [dict get $connectivity $e]; set center [Center $src $coords]
        lassign [Closest [dict get $plan source] $center] sd sq sf
        set normal [lrange $sq 3 5]; set valid [expr {$sd<0.001 && abs([lindex $normal 2])>0.99999999}]
        foreach a $src {
            set p [dict get $coords $a]; set q [hm_getsurfacenormalatcoordinate $sf {*}$p]; set d 0; set dot 0
            foreach x $p y [lrange $sq 0 2] z $normal {set d [expr {$d+($x-$y)*$z}]}
            foreach x $normal y [lrange $q 3 5] {set dot [expr {$dot+$x*$y}]}
            if {abs($d)>1e-6 || $dot<0.99999999} {set valid 0}
        }
        if {!$valid} {continue}
        set predicted {}; foreach x $center y $normal {lappend predicted [expr {$x-$thickness*$y}]}
        lassign [Closest [dict get $plan dest] $predicted] td tq tf
        set tn [lrange $tq 3 5]; set dot 0; foreach x $normal y $tn {set dot [expr {$dot+$x*$y}]}
        if {$td>0.01 || abs($dot)<0.99999999 || abs([lindex $tq 2]-$targetZ)>1e-6} {continue}
        set plane 0; foreach x [lrange $tq 0 2] y $tn {set plane [expr {$plane+$x*$y}]}
        foreach a $src {
            set p {}; foreach x [dict get $coords $a] y $normal {lappend p [expr {$x-$thickness*$y}]}
            set q [hm_getsurfacenormalatcoordinate $tf {*}$p]; set dot 0; set d 0
            foreach x [lrange $q 0 2] y $tn {set d [expr {$d+$x*$y}]}
            foreach x [lrange $q 3 5] y $tn {set dot [expr {$dot+$x*$y}]}
            if {abs($d-$plane)>1e-6 || $dot<0.99999999} {set valid 0}
        }
        if {$valid} {foreach a $src {dict lappend constraints $a [list $tn $plane $tf]; dict lappend owners $a $e}}
    }
    set targets {}
    dict for {a rows} $constraints {
        set b [dict get $nodeMap $a]; set original [Record nodes $b]; set p $original
        if {[llength [dict get $incidents $a]]==[llength [dict get $owners $a]]} {lset p 0 [lindex [dict get $coords $a] 0]; lset p 1 [lindex [dict get $coords $a] 1]}
        set basis {}; set values {}
        foreach row $rows {
            lassign $row n h tf; set r $n; set value $h
            foreach u $basis k $values {
                set dot 0; foreach x $r y $u {set dot [expr {$dot+$x*$y}]}
                foreach i {0 1 2} {lset r $i [expr {[lindex $r $i]-$dot*[lindex $u $i]}]}
                set value [expr {$value-$dot*$k}]
            }
            set mag 0; foreach x $r {set mag [expr {$mag+$x*$x}]}; set mag [expr {sqrt($mag)}]
            if {$mag<1e-8} {if {abs($value)>1e-6} {error "Incompatible shared target planes"}; continue}
            set u {}; foreach x $r {lappend u [expr {$x/$mag}]}; lappend basis $u; lappend values [expr {$value/$mag}]
        }
        foreach u $basis k $values {
            set dot 0; foreach x $p y $u {set dot [expr {$dot+$x*$y}]}
            foreach i {0 1 2} {lset p $i [expr {[lindex $p $i]+($k-$dot)*[lindex $u $i]}]}
        }
        foreach row $rows {
            lassign $row n h tf; set q [hm_getsurfacenormalatcoordinate $tf {*}$p]; set d2 0
            foreach x $p y [lrange $q 0 2] {set d2 [expr {$d2+($x-$y)**2}]}
            if {$d2>1e-12} {
                set candidate [lrange $q 0 2]; set compatible 1
                foreach other $rows {lassign $other on oh of; set value 0; foreach x $candidate y $on {set value [expr {$value+$x*$y}]}; if {abs($value-$oh)>1e-6} {set compatible 0}}
                if {$compatible} {set p $candidate}
            }
        }
        foreach row $rows {
            lassign $row n h tf; set q [hm_getsurfacenormalatcoordinate $tf {*}$p]; set d2 0
            foreach x $p y [lrange $q 0 2] {set d2 [expr {$d2+($x-$y)**2}]}
            if {$d2>1e-6} {error "Corrected target outside paired trimmed CAD"}
        }
        set d2 0; foreach x $p y $original {set d2 [expr {$d2+($x-$y)**2}]}
        if {$d2>9*$thickness*$thickness} {error "Excessive plane correction"}
        dict set targets $b $p
    }
    dict for {n p} $targets {*nodemodify $n {*}$p}
}
proc ::ShieldMesh::Body {plan source} {
    set before [Ids elems]; set coords {}; set connectivity {}; set outward {}; set signatures {}
    set faceByElement {}
    foreach face [dict get $plan source] {
        *createmark elems 1 "by surface" $face
        foreach e [hm_getmark elems 1] {if {$e in $source} {dict set faceByElement $e $face}}
    }
    foreach e $source {
        set ns [hm_getvalue elems id=$e dataname=nodes]; dict set connectivity $e $ns
        foreach n $ns {dict set coords $n [Record nodes $n]}
    }
    foreach e $source {
        set ns [dict get $connectivity $e]; set center [Center $ns $coords]
        # A curved surface's chord centroid need not lie on CAD. Use its native
        # association for the normal, as the upstream inward-offset algorithm does.
        if {[dict exists $faceByElement $e]} {
            set q [hm_getsurfacenormalatcoordinate [dict get $faceByElement $e] {*}$center]
        } else {lassign [Closest [dict get $plan source] $center] distance q face}
        set normal [lrange $q 3 5]; dict set outward $e $normal
        set dot 0; foreach a [hm_getelementnormal $e vertex 1] b $normal {set dot [expr {$dot+$a*$b}]}
        if {abs($dot)<1e-8} {error "Source/CAD normal ambiguous"}
        if {$dot<0} {*createmark elems 1 $e; *normalsreverse elems 1 0}
        dict set signatures [lsort -integer $ns] $e
    }
    set thickness [dict get $plan thickness]
    *currentcollector components [dict get $plan name]
    *createmark elems 1 {*}$source
    *elemoffset 1 1 0 0 0 0 0 $thickness 0 1 0
    set volume [Diff [Ids elems] $before]
    if {[llength $volume]!=[llength $source]} {error "Body must contain exactly one volume layer per source shell"}
    set mapping {}; set normals {}
    foreach v $volume {
        set ns [hm_getvalue elems id=$v dataname=nodes]; set half [expr {[llength $ns]/2}]
        set sig [lsort -integer [lrange $ns 0 [expr {$half-1}]]]
        if {![dict exists $signatures $sig]} {error "Native source cap correspondence lost"}
        set e [dict get $signatures $sig]
        if {[dict exists $mapping $e]} {error "Source shell offset twice"}
        dict set mapping $e $v; dict set normals $v [dict get $outward $e]
    }
    RepairBackPlanes $plan $mapping $coords $connectivity $thickness
    foreach n [dict keys $coords] {if {![EqualNumbers [Record nodes $n] [dict get $coords $n]]} {error "Native offset moved a source node"}}
    Quality $volume {206 208} [P jacobian] 1
    set live [Diff $source [Diff $source [Ids elems]]]
    if {[llength $live]} {*createmark elems 1 {*}$live; *deletemark elems 1}
    dict set plan body $volume; dict set plan normals $normals
    return $plan
}
proc ::ShieldMesh::SolderName {plan} {return "[dict get $plan name]-CJ-R-SAC305"}
proc ::ShieldMesh::BottomFaces {shells z} {
    set seeds {}
    foreach e $shells {
        set valid 1
        foreach n [hm_getvalue elems id=$e dataname=nodes] {if {abs([lindex [Record nodes $n] 2]-$z)>0.001} {set valid 0; break}}
        if {$valid && abs([lindex [hm_getelementnormal $e vertex 1] 2])>0.999} {lappend seeds $e}
    }
    if {![llength $seeds]} {return {}}
    *createmark elems 1 {*}$seeds; *appendmark elems 1 "by face"
    set expanded [hm_getmark elems 1]; set result {}
    foreach e $shells {
        if {$e ni $expanded} {continue}
        if {abs([lindex [hm_getelementnormal $e vertex 1] 2])<0.999} {error "Bottom-face expansion included a side wall"}
        lappend result $e
    }
    return $result
}
proc ::ShieldMesh::Solder {plans} {
    set body {}; set ownership {}; set ownerBodies {}; set groups {}; set old {}
    dict for {solid plan} $plans {
        set volume [dict get $plan body]; lappend body {*}$volume
        dict lappend ownerBodies [dict get $plan name] {*}$volume
        foreach e $volume {
            set ns [hm_getvalue elems id=$e dataname=nodes]
            foreach pattern [Faces [hm_getvalue elems id=$e dataname=config]] {
                set f {}; foreach i $pattern {lappend f [lindex $ns $i]}
                dict set ownership [lsort -integer $f] $solid 1
            }
        }
    }
    set beforeComps [Ids comps]; set before [Ids elems]; set shells [ExtractFaces $body]; set bySolid {}
    foreach e $shells {
        set sig [lsort -integer [hm_getvalue elems id=$e dataname=nodes]]
        if {![dict exists $ownership $sig] || [dict size [dict get $ownership $sig]]!=1} {error "Exterior face does not belong to one requested solid"}
        dict lappend bySolid [lindex [dict keys [dict get $ownership $sig]] 0] $e
    }
    set planes {}; dict for {name elems} $ownerBodies {dict set planes $name [lindex [BBox elems $elems] [expr {[Get side] eq "FRONT" ? 2 : 5}]]}
    set kept {}; set counts {}
    dict for {solid plan} $plans {
        set faces {}; if {[dict exists $bySolid $solid]} {set faces [BottomFaces [dict get $bySolid $solid] [dict get $planes [dict get $plan name]]]}
        dict incr counts [dict get $plan name] [llength $faces]
        dict lappend groups [SolderName $plan] {*}$faces; lappend kept {*}$faces
    }
    dict for {name count} $counts {if {!$count} {error "No horizontal solder face at the owner's actual extreme Z: $name"}}
    set remove [Diff $shells $kept]
    if {[llength $remove]} {*createmark elems 1 {*}$remove; *deletemark elems 1}
    set resultGroups {}; set couplings {}; set direction [expr {[Get side] eq "FRONT" ? -1 : 1}]; set height [P solder_height]
    dict for {name faces} $groups {
        if {![llength $faces]} {continue}
        if {[Exists comps $name]} {
            if {![Get replace_solder]} {error "Solder component already exists: $name"}
            set comp [FindComp $name]
            foreach t {solids surfs lines points} {if {[llength [CompIds $t $comp]]} {error "Existing solder target contains geometry"}}
            lappend old {*}[CompIds elems $comp]
        } else {set comp [NewComp $name]}
        *currentcollector components $name
        set sourceSignatures {}; set coordinates {}
        foreach face $faces {
            set ns [hm_getvalue elems id=$face dataname=nodes]
            dict set sourceSignatures [lsort -integer $ns] 1
            foreach n $ns {dict set coordinates $n [Record nodes $n]}
            set normal [hm_getelementnormal $face vertex 1]
            if {[lindex $normal 2]*$direction<0} {*createmark elems 1 $face; *normalsreverse elems 1 0}
        }
        set before [Ids elems]; *createmark elems 1 {*}$faces
        *elemoffset 1 1 0 0 0 0 0 $height 0 0 0
        set volume [Diff [Ids elems] $before]
        if {[llength $volume]!=[llength $faces]} {error "Solder must have one volume layer per bottom face"}
        *createmark elems 1 {*}$volume; *movemark elems 1 $name
        set nodeMap {}; set seen {}
        foreach e $volume {
            set ns [hm_getvalue elems id=$e dataname=nodes]; set half [expr {[llength $ns]/2}]
            set sig [lsort -integer [lrange $ns 0 [expr {$half-1}]]]
            if {![dict exists $sourceSignatures $sig] || [dict exists $seen $sig]} {error "Solder does not reuse the completed body nodes"}
            dict set seen $sig 1
            for {set i 0} {$i<$half} {incr i} {
                set a [lindex $ns $i]; set b [lindex $ns [expr {$i+$half}]]
                if {[dict exists $nodeMap $a] && [dict get $nodeMap $a]!=$b} {error "Adjacent solder cells lost shared layer nodes"}
                dict set nodeMap $a $b
            }
        }
        foreach n [dict keys $coordinates] {if {![EqualNumbers [Record nodes $n] [dict get $coordinates $n]]} {error "Solder offset moved a completed body node"}}
        Quality $volume {206 208} [P jacobian]
        lappend resultGroups [Group $volume {206 208}]
        lappend couplings [dict create nodes $nodeMap direction $direction height $height]
    }
    set live [Diff $kept [Diff $kept [Ids elems]]]
    if {[llength $live]} {*createmark elems 1 {*}$live; *deletemark elems 1}
    DropEmptyFaces $beforeComps
    return [dict create groups $resultGroups couplings $couplings old $old]
}
proc ::ShieldMesh::Run {} {
    set plans {}; set owners {}
    foreach solid [Solids] {
        set plan [Plan $solid]; dict set plans $solid $plan; dict set owners [dict get $plan component] 1
        set solder [SolderName $plan]
        if {[Get stage] ne "surface" && [Exists comps $solder] && ![Get replace_solder]} {error "Solder target exists: $solder"}
    }
    foreach comp [dict keys $owners] {
        set current [CompIds elems $comp]
        if {[Get stage] ne "volume" && [llength $current]} {error "Shield component already contains mesh"}
        if {[Get stage] eq "volume"} {foreach e $current {if {[hm_getvalue elems id=$e dataname=config] ni {103 104}} {error "Volume stage only consumes saved source shells"}}}
    }
    set result [dict create groups {} scope [Get stage] bodies {} couplings {} removed {}]
    dict for {solid plan} $plans {
        Progress surface
        set code [catch {set source [Source $plan]} msg opts]
        if {$code} {
            if {![Get allow_surface_pending 0]} {return -options $opts $msg}
            set source [CompIds elems [dict get $plan component]]
            if {![llength $source]} {return -options $opts $msg}
            dict set result pending 1
            dict set result pending_error $msg
            dict lappend result groups [Group $source {103 104}]
            dict set result scope shield_surface_pending
            return $result
        }
        Quality $source {103 104} [P jacobian] 0 [P mesh_min_size]
        if {[Get stage] eq "surface"} {dict lappend result groups [Group $source {103 104}]} else {
            Progress body; set plan [Body $plan $source]; dict set plans $solid $plan
            dict lappend result groups [Group [dict get $plan body] {206 208} 1]
            dict lappend result bodies $plan
            if {[Get stage] eq "volume"} {
                set removed [dict get $result removed]
                dict lappend removed elems {*}$source
                dict set result removed $removed
            }
        }
    }
    if {[Get stage] ne "surface"} {
        Progress solder; set solder [Solder $plans]
        dict lappend result groups {*}[dict get $solder groups]; dict set result couplings [dict get $solder couplings]
        CheckExtra $result
        set old [lsort -integer -unique [dict get $solder old]]
        if {[llength $old]} {
            set oldNodes {}; foreach e $old {lappend oldNodes {*}[hm_getvalue elems id=$e dataname=nodes]}
            *createmark elems 1 {*}$old; *deletemark elems 1
            foreach e $old {if {[hm_entityinfo exist elems $e -byid]} {error "Old solder replacement incomplete"}}
            set removed [dict get $result removed]
            dict lappend removed elems {*}$old
            set gone {}; foreach n [lsort -integer -unique $oldNodes] {if {![hm_entityinfo exist nodes $n -byid]} {lappend gone $n}}
            dict lappend removed nodes {*}$gone
            dict set result removed $removed
        }
    }
    return $result
}
proc ::ShieldMesh::CheckExtra {result} {
    foreach plan [dict get $result bodies] {
        set thickness [dict get $plan thickness]
        dict for {e normal} [dict get $plan normals] {
            set ns [hm_getvalue elems id=$e dataname=nodes]; set half [expr {[llength $ns]/2}]; set delta {0 0 0}
            for {set i 0} {$i<$half} {incr i} {
                set a [Record nodes [lindex $ns $i]]; set b [Record nodes [lindex $ns [expr {$i+$half}]]]
                set d2 0
                foreach j {0 1 2} {set d [expr {[lindex $b $j]-[lindex $a $j]}]; set d2 [expr {$d2+$d*$d}]; lset delta $j [expr {[lindex $delta $j]+$d/double($half)}]}
                if {$d2<0.25*$thickness*$thickness || $d2>9*$thickness*$thickness} {error "Body layer path outside native thickness range"}
            }
            set dot 0; foreach a $delta b $normal {set dot [expr {$dot+$a*$b}]}
            if {$dot>=-1e-6} {error "Body offset did not enter the source solid"}
        }
    }
    foreach coupling [dict get $result couplings] {
        set direction [dict get $coupling direction]; set height [dict get $coupling height]
        dict for {a b} [dict get $coupling nodes] {
            set p [Record nodes $a]; set q [Record nodes $b]
            set dz [expr {[lindex $q 2]-[lindex $p 2]}]; set xy [expr {hypot([lindex $q 0]-[lindex $p 0],[lindex $q 1]-[lindex $p 1])}]
            if {$dz*$direction<=0 || abs($dz-$direction*$height)>0.001*$height+1e-8 || $xy>0.045*$height+1e-8} {error "Solder direction/height/interface acceptance failed"}
        }
    }
}
proc ::ShieldMesh::Inspect {} {
    set wanted [Get components]; set rows {}; set found {}
    foreach comp [Ids comps] {
        set name [hm_getvalue comps id=$comp dataname=name]
        if {[llength $wanted] && $name ni $wanted} {continue}
        lappend found $name; set solids {}
        foreach id [CompIds solids $comp] {
            if {[catch {Plan $id} plan]} {lappend solids [format {{"id":%d,"eligible":false,"reason":%s}} $id [Quote $plan]]} else {
                lappend solids [format {{"id":%d,"eligible":true,"thickness":%.17g,"source_faces":[%s],"destination_faces":[%s]}} $id [dict get $plan thickness] [join [dict get $plan source] ,] [join [dict get $plan dest] ,]]
            }
        }
        lappend rows [format {{"id":%d,"name":%s,"element_count":%d,"solids":[%s]}} $comp [Quote $name] [llength [CompIds elems $comp]] [join $solids ,]]
    }
    if {[llength [Diff $wanted $found]]} {error "Requested inspection component missing"}
    return [format {{"success":true,"components":[%s],"scope":"native basic thickness and global-Z face groups"}} [join $rows ,]]
}
