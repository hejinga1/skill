# Headless adaptation of PCB.tcl: pad recognition, body/film, PCB sweep and sets.
# Every public operation acts on the worker's frozen HM copy.
namespace eval ::PCBMesh {namespace path ::MeshBridge; variable OwnedFaces {}; variable WorkId 0; variable ChangedSets {}}
proc ::PCBMesh::Configure {} {
    set template [file join [hm_info -appinfo SPECIFIEDPATH TEMPLATES_DIR] feoutput abaqus explicit]
    if {![file isfile $template]} {error "HyperMesh Abaqus explicit template unavailable"}
    *templatefileset $template
}
proc ::PCBMesh::P {key} {return [dict get [Get params] $key]}
proc ::PCBMesh::Base {name} {
    if {![regexp {^(.*?)-(R|I)-(.+)$} $name -> base kind material] || $base eq ""} {error "Invalid chip name: $name"}
    return $base
}
proc ::PCBMesh::Film {name} {
    if {[regexp {^(.*?)-(R|I)-(.+)$} $name -> base kind material]} {return "$base-M-$material"}
    return "$name-M-PCB343"
}
proc ::PCBMesh::Solder {name} {return "[Base $name]-SOLDER-R-[P solder_material]"}
proc ::PCBMesh::OutputComp {name {replace 0}} {
    if {![Exists comps $name]} {return [NewComp $name]}
    set id [FindComp $name]
    foreach type {solids surfs lines points} {
        if {[llength [CompIds $type $id]]} {error "Output collector contains geometry: $name"}
    }
    if {!$replace && [llength [CompIds elems $id]]} {error "Output collector already contains mesh: $name"}
    *currentcollector components $name
    return $id
}
proc ::PCBMesh::NamedSet {name ids {surface 0} {update 0}} {
    variable ChangedSets
    if {![Exists sets $name]} {return [NewSet $name $ids $surface]}
    set id [hm_getvalue sets name=$name dataname=id]
    set current [Refs sets $id]; set members {}
    if {[dict exists $current elems]} {set members [dict get $current elems]}
    if {[lsort -integer $members] eq [lsort -integer $ids]} {return $id}
    if {!$update} {error "Existing named set does not match the requested film: $name"}
    if {$surface && [llength $members]} {error "Existing chip surface contains different faces; clean its mesh/sets before regeneration: $name"}
    dict lappend ChangedSets sets $id
    if {$surface} {
        if {[Exists contactsurfs $name]} {dict lappend ChangedSets contactsurfs [hm_getvalue contactsurfs name=$name dataname=id]}
        set before [Ids contactsurfs]
        *createmark elems 1 {*}$ids; *segmentsetaddshells $name 1 0
        foreach contact [Diff [Ids contactsurfs] $before] {
            if {[hm_getvalue contactsurfs id=$contact dataname=name] ne $name} {error "Unexpected surface object during set update"}
            dict lappend ::MeshBridge::Created contactsurfs $contact
        }
    } else {
        *setvalue sets id=$id cardimage=ELSET
        *setvalue sets id=$id [format {ids={elems %s}} [join $ids " "]]
    }
    return $id
}
proc ::PCBMesh::RemovedMesh {ids} {
    set candidates {}
    foreach e $ids {lappend candidates {*}[hm_getvalue elems id=$e dataname=nodes]}
    DeleteElements $ids
    set gone {}
    foreach n [lsort -integer -unique $candidates] {if {![hm_entityinfo exist nodes $n -byid]} {lappend gone $n}}
    foreach e $ids {if {[hm_entityinfo exist elems $e -byid]} {error "Old mesh deletion incomplete"}}
    return [dict create elems $ids nodes $gone]
}
proc ::PCBMesh::FilmFromBody {body component direction} {
    set before [Ids comps]; set faces [ExtractFaces $body]
    set box [BBox elems $body]
    set kept [PlaneShells $faces [lindex $box [expr {$direction eq "TOP" ? 5 : 2}]]]
    if {![llength $kept]} {error "No exterior chip film faces"}
    *createmark elems 1 {*}$kept; *movemark elems 1 [hm_getvalue comps id=$component dataname=name]
    DeleteElements [Diff $faces $kept]; DropEmptyFaces $before
    Orient $kept [expr {$direction eq "TOP" ? 1 : -1}]
    return $kept
}
proc ::PCBMesh::CheckFilm {film body direction} {
    set allowed {}; foreach e $body {foreach n [hm_getvalue elems id=$e dataname=nodes] {dict set allowed $n 1}}
    set box [BBox elems $body]; set plane [lindex $box [expr {$direction eq "TOP" ? 5 : 2}]]
    if {[lsort -integer [PlaneShells $film $plane]] ne [lsort -integer $film]} {error "Chip film is not on its exterior plane"}
    foreach e $film {
        if {[lindex [hm_getelementnormal $e vertex 1] 2]*($direction eq "TOP" ? 1 : -1)<0.999} {error "Chip film normal does not match its side"}
        foreach n [hm_getvalue elems id=$e dataname=nodes] {if {![dict exists $allowed $n]} {error "Chip film does not reuse body nodes"}}
    }
}
proc ::PCBMesh::Geometry {component} {
    variable OwnedFaces; variable WorkId
    set data {}; foreach t {solids surfs lines points} {dict set data $t [CompIds $t $component]}
    # Collector marks omit some derived CAD edges/fixed points. Attribute them
    # through the work surfaces' topology rather than allowing unrelated geometry.
    set lines [dict get $data lines]; set points [dict get $data points]
    foreach surface [dict get $data surfs] {
        foreach loop [hm_getsurfaceedges $surface] {foreach line $loop {lappend lines [expr {abs($line)}]}}
    }
    set lines [lsort -integer -unique $lines]
    foreach line $lines {lappend points {*}[hm_getverticesfromedge $line]}
    dict set data lines $lines; dict set data points [lsort -integer -unique $points]
    if {$component==$WorkId} {dict set data faces $OwnedFaces}
    return $data
}
proc ::PCBMesh::PlanarSurfaces {component z} {
    set out {}
    foreach s [CompIds surfs $component] {
        set b [BBox surfs [list $s]]
        if {abs([lindex $b 5]-[lindex $b 2])<0.001 && abs([lindex $b 2]-$z)<0.001} {lappend out $s}
    }
    if {![llength $out]} {error "No horizontal source surface at Z=$z"}
    return $out
}
proc ::PCBMesh::Orient {ids sign} {
    set reverse {}
    foreach e $ids {
        set normal [hm_getelementnormal $e vertex 1]
        if {[llength $normal]!=3 || ![Finite [lindex $normal 2]] || abs([lindex $normal 2])<0.999} {error "Non-horizontal source shell $e"}
        if {[lindex $normal 2]*$sign<0} {lappend reverse $e}
    }
    foreach e $reverse {*element2Dshiftnodes $e 2 0 0 0 0}
}
proc ::PCBMesh::Shape {points length} {
    if {[llength $points]<8 || ![Finite $length] || $length<=0} {return other}
    set low [lindex $points 0]; set high $low
    foreach p $points {foreach i {0 1 2} {lset low $i [expr {min([lindex $low $i],[lindex $p $i])}]; lset high $i [expr {max([lindex $high $i],[lindex $p $i])}]}}
    set w [expr {[lindex $high 0]-[lindex $low 0]}]; set h [expr {[lindex $high 1]-[lindex $low 1]}]
    set eps [expr {max(1e-8,hypot($w,$h)*0.001)}]
    if {$w<$eps || $h<$eps || [lindex $high 2]-[lindex $low 2]>$eps} {return other}
    set rect 1
    foreach p $points {
        lassign $p x y
        if {min(abs($x-[lindex $low 0]),abs($x-[lindex $high 0]),abs($y-[lindex $low 1]),abs($y-[lindex $high 1]))>$eps} {set rect 0; break}
    }
    if {$rect && abs($length-2*($w+$h))<=$eps+2*($w+$h)*0.001} {return rect}
    if {abs($w-$h)>$eps} {return other}
    set cx [expr {([lindex $low 0]+[lindex $high 0])/2.0}]; set cy [expr {([lindex $low 1]+[lindex $high 1])/2.0}]; set r [expr {$w/2.0}]
    foreach p $points {if {abs(hypot([lindex $p 0]-$cx,[lindex $p 1]-$cy)-$r)>max(1e-8,$r*0.02)} {return other}}
    if {abs($length-acos(-1)*$w)>$r*0.02+acos(-1)*$w*0.02} {return other}
    return circle
}
proc ::PCBMesh::Overlap {a b} {
    lassign [dict get $a bbox] ax ay az au av aw
    lassign [dict get $b bbox] bx by bz bu bv bw
    if {[dict get $a shape] eq "circle" && [dict get $b shape] eq "circle"} {
        return [expr {hypot(($ax+$au-$bx-$bu)/2.0,($ay+$av-$by-$bv)/2.0)<($au-$ax+$bu-$bx)/2.0-1e-8}]
    }
    return [expr {min($au,$bu)-max($ax,$bx)>1e-8 && min($av,$bv)-max($ay,$by)>1e-8}]
}
proc ::PCBMesh::FilterPads {records} {
    set rects {}; set circles {}; set areas {}
    dict for {id r} $records {
        if {[dict get $r shape] eq "rect"} {lappend rects $id} else {lappend circles $id; lappend areas [dict get $r area]}
    }
    set keepRect [expr {[llength $rects]>[llength $circles]}]
    if {!$keepRect && [llength $rects] && [llength $circles]} {
        set minArea 1e300; foreach id $rects {set minArea [expr {min($minArea,[dict get $records $id area])}]}
        set areas [lsort -real $areas]; set n [llength $areas]; set middle [lindex $areas [expr {$n/2}]]
        if {$n%2==0} {set middle [expr {($middle+[lindex $areas [expr {$n/2-1}]])/2.0}]}
        if {$minArea>$middle} {set keepRect 1}
    }
    set ids [expr {$keepRect ? $rects : $circles}]; set removed {}
    foreach a $ids {
        if {[dict exists $removed $a]} {continue}
        foreach b $ids {
            if {$a==$b || [dict exists $removed $b]} {continue}
            if {[Overlap [dict get $records $a] [dict get $records $b]]} {
                if {[dict get $records $a area]<[dict get $records $b area]} {dict set removed $a 1; break} else {dict set removed $b 1}
            }
        }
    }
    set ids [Diff $ids [dict keys $removed]]
    if {!$keepRect && [llength $ids]} {
        set best {}; set count 0
        foreach id $ids {
            set cluster {}; set length [dict get $records $id length]
            foreach other $ids {if {abs([dict get $records $other length]-$length)<0.05} {lappend cluster $other}}
            if {[llength $cluster]>$count} {set count [llength $cluster]; set best $cluster}
        }
        if {$count>=0.8*[llength $ids]} {set ids $best}
    }
    return $ids
}
proc ::PCBMesh::Pads {board row} {
    lassign $row direction chip package height layers
    set chipBox [BBox comps [list [FindComp $chip]]]; set boardBox [BBox comps [list $board]]
    set z [lindex $boardBox [expr {$direction eq "TOP" ? 5 : 2}]]
    set params {}; for {set i 0} {$i<=100} {incr i} {lappend params [expr {$i/100.0}]}
    set records {}
    set lines [CompIds lines $board]
    foreach name [Get pad_components] {lappend lines {*}[CompIds lines [FindComp $name]]}
    foreach line [lsort -integer -unique $lines] {
        set b [BBox lines [list $line]]
        if {abs([lindex $b 2]-$z)>0.01 || abs([lindex $b 5]-$z)>0.01 ||
            [lindex $b 0]<[lindex $chipBox 0]+0.05 || [lindex $b 1]<[lindex $chipBox 1]+0.05 ||
            [lindex $b 3]>[lindex $chipBox 3]-0.05 || [lindex $b 4]>[lindex $chipBox 4]-0.05} {continue}
        set points [hm_getcoordinatesofpointsonline $line $params]
        if {![EqualNumbers [lindex $points 0] [lindex $points end]]} {continue}
        set length [hm_linelength $line]; set shape [Shape $points $length]
        if {$shape ni {rect circle}} {continue}
        set w [expr {[lindex $b 3]-[lindex $b 0]}]; set h [expr {[lindex $b 4]-[lindex $b 1]}]
        set area [expr {$shape eq "rect" ? $w*$h : acos(-1)*pow(($w+$h)/4.0,2)}]
        dict set records $line [dict create bbox $b length $length shape $shape area $area]
    }
    set kept [FilterPads $records]
    if {![llength $kept]} {error "No closed rectangular/circular PCB pads detected for $chip"}
    return $kept
}
proc ::PCBMesh::Offset {shells component height layers direction} {
    set before [Ids elems]
    *currentcollector components [hm_getvalue comps id=$component dataname=name]
    *createmark elems 1 {*}$shells
    *elemoffset 1 $layers 0 0 0 0 0 $height 0 $direction 0
    set created [Diff [Ids elems] $before]
    if {[llength $created]!=[llength $shells]*$layers} {error "Offset layer/element count mismatch"}
    *createmark elems 1 {*}$created; *movemark elems 1 [hm_getvalue comps id=$component dataname=name]
    foreach e $created {if {[hm_getvalue elems id=$e dataname=config] ni {206 208}} {error "Offset created an unsupported solid"}}
    return $created
}
proc ::PCBMesh::DeleteElements {ids} {
    set live [Diff $ids [Diff $ids [Ids elems]]]
    if {[llength $live]} {*createmark elems 1 {*}$live; *deletemark elems 1}
}
proc ::PCBMesh::SetCriteria {size} {
    set good [expr {$size*0.92}]; set warn [expr {$size*0.4}]
    set fail [expr {$size*0.2}]; set worst [expr {$size*0.12}]
    set jac [P jacobian]; set jgood [expr {1-(1-$jac)*0.2}]; set jwarn [expr {1-(1-$jac)*0.6}]; set jworst [expr {$jac*0.5}]
    *createstringarray 16 " 0 penalty value              0.00    0.00    0.80    1.00   10.00" \
        "  1 min length        1 1.0   $size $good $warn $fail $worst    1   59    0" \
        "  2 max length        0 1.0   $size   4.200  10.130  20.000  39.750    1   39    1" \
        "  3 aspect ratio      0 1.0   1.000   2.000   4.400   5.000  10.000    1   41    2" \
        "  4 warpage           0 1.0   0.000   5.000  13.000  15.000  30.000    1   56    3" \
        "  5 max angle quad    1 1.0  90.000 108.000 129.600 135.000 153.000    1   28    4" \
        "  6 min angle quad    1 1.0  90.000  72.000  50.400  45.000  27.000    1   61    5" \
        "  7 max angle tria    0 1.0  60.000  80.000 112.000 120.000 150.000    1   19    6" \
        "  8 min angle tria    0 1.0  60.000  50.000  34.000  30.000  15.000    1   22    7" \
        "  9 skew              0 1.0   0.000  10.000  34.000  40.000  70.000    1   46    8" \
        " 10 jacobian          1 1.0   1.000 $jgood $jwarn $jac $jworst    0   57    9" \
        " 11 chordal dev       0 1.0   0.000   0.300   0.800   1.000   2.000    1   29   10" \
        " 12 taper             0 1.0   0.000   0.200   0.500   0.600   0.900    1   53   11" \
        " 13 % of trias        0 1.0   0.000   6.000  10.000  15.000  20.000    0    0   -1" \
        " 14 QI color legend            32      32       7       6       3           3   12" "   Global_solver 1"
    *setqualitycriteria 1 16 0
}
proc ::PCBMesh::ImproveSurface {ids component size configs} {
    if {![catch {Quality $ids $configs [P jacobian] 0 [P minimum_size]}]} {return $ids}
    SetCriteria $size
    set type [expr {$configs eq "104" ? 4 : 2}]
    *setusefeatures 3
    set code [catch {
        for {set round 0} {$round<20} {incr round} {
            if {![catch {Quality $ids $configs [P jacobian] 0 [P minimum_size]}]} {break}
            *createmark elems 1 {*}$ids
            *optimized_elements_remesh2 1 "dummy" $size $type 30 30 1 0 [lindex {0 1 3} [expr {$round%3}]]
            set ids [CompIds elems $component]
        }
        Quality $ids $configs [P jacobian] 0 [P minimum_size]
    } message options]
    *setusefeatures 0
    if {$code} {return -options $options $message}
    return $ids
}
proc ::PCBMesh::Quad {nodes} {
    *createlist nodes 1 {*}$nodes; *createelement 104 1 1 0
    return [hm_latestentityid elems]
}
# A square-core O-grid avoids the low-Jacobian singular fan produced by a
# coarse free quad mesh on small round BGA pads. Outer nodes stay on the circle.
proc ::PCBMesh::CircleGridCandidate {box fraction} {
    lassign $box x0 y0 z x1 y1 z1
    set cx [expr {($x0+$x1)/2.0}]; set cy [expr {($y0+$y1)/2.0}]
    set radius [expr {($x1-$x0+$y1-$y0)/4.0}]; set a [expr {$fraction*$radius}]
    set n [expr {max(4,int(ceil(2*$radius/[P solder_size])))}]
    if {$n%2} {incr n}
    set grid {}; set elems {}; set coords {}
    for {set j 0} {$j<=$n} {incr j} {
        for {set i 0} {$i<=$n} {incr i} {
            set x [expr {-$a+2*$a*$i/double($n)}]; set y [expr {-$a+2*$a*$j/double($n)}]
            *createnode [expr {$cx+$x}] [expr {$cy+$y}] $z 0 0 0
            set id [hm_latestentityid nodes]; dict set grid [list $i $j] $id; dict set coords $id [list $x $y]
        }
    }
    for {set j 0} {$j<$n} {incr j} {
        for {set i 0} {$i<$n} {incr i} {
            lappend elems [Quad [list [dict get $grid [list $i $j]] [dict get $grid [list [expr {$i+1}] $j]] \
                [dict get $grid [list [expr {$i+1}] [expr {$j+1}]]] [dict get $grid [list $i [expr {$j+1}]]]]]
        }
    }
    set ring {}
    for {set i 0} {$i<$n} {incr i} {lappend ring [dict get $grid [list $i 0]]}
    for {set j 0} {$j<$n} {incr j} {lappend ring [dict get $grid [list $n $j]]}
    for {set i $n} {$i>0} {incr i -1} {lappend ring [dict get $grid [list $i $n]]}
    for {set j $n} {$j>0} {incr j -1} {lappend ring [dict get $grid [list 0 $j]]}
    set original $ring; set rings [expr {max(6,int(ceil(($radius-$a)/[P solder_size])))}]
    for {set layer 1} {$layer<=$rings} {incr layer} {
        set next {}; set t [expr {$layer/double($rings)}]
        foreach id $original {
            lassign [dict get $coords $id] x y; set scale [expr {$radius/hypot($x,$y)}]
            *createnode [expr {$cx+$x*(1+$t*($scale-1))}] [expr {$cy+$y*(1+$t*($scale-1))}] $z 0 0 0
            lappend next [hm_latestentityid nodes]
        }
        for {set i 0} {$i<[llength $ring]} {incr i} {
            set j [expr {($i+1)%[llength $ring]}]
            lappend elems [Quad [list [lindex $ring $i] [lindex $next $i] [lindex $next $j] [lindex $ring $j]]]
        }
        set ring $next
    }
    return $elems
}
proc ::PCBMesh::CircleGrid {line} {
    set box [BBox lines [list $line]]
    foreach fraction {0.3 0.25 0.35 0.2 0.4 0.45 0.5 0.55} {
        set before [Ids nodes]; set elems [CircleGridCandidate $box $fraction]
        if {![catch {Quality $elems {104} [P jacobian] 0 [P minimum_size]} reason]} {return $elems}
        puts "PCB_CIRCLE_GRID_RETRY fraction=$fraction reason=$reason"
        DeleteElements $elems; CleanNodes $before
    }
    error "Circular pad O-grid cannot meet the requested quality floor"
}
proc ::PCBMesh::ChipAndSolder {board row} {
    lassign $row direction chip package height layers
    set reuse [Get reuse_chip_mesh 0]; set solderState created; set bodyState created; set filmState created
    set solderElems {}
    if {[Exists comps [Solder $chip]]} {
        set solder [FindComp [Solder $chip]]; set solderElems [CompIds elems $solder]
        if {[llength $solderElems]} {
            if {!$reuse} {error "Solder already has mesh: $chip"}
            Quality $solderElems {208} [P jacobian]; set solderState reused
        }
    }
    if {![llength $solderElems]} {
    Progress pads
    set pads [Pads $board $row]; set solder [OutputComp [Solder $chip]]
    # Build pad surfaces from owned copies so spline construction/deletion cannot
    # consume the PCB's original free curves or move them to the solder collector.
    *createmark lines 1 {*}$pads; *copymark lines 1 [Solder $chip]
    set copies [CompIds lines $solder]
    if {[llength $copies]!=[llength $pads]} {error "Pad curve copy count mismatch"}
    *createmark lines 1 {*}$copies; *createplane 1 1 0 0 0 0 0; *splinesurface lines 1 1 1 64
    set surfaces [CompIds surfs $solder]
    if {![llength $surfaces]} {error "Pad surface construction failed"}
    Progress pads_mesh
    set before [Ids elems]
    set samples {}; for {set i 0} {$i<=100} {incr i} {lappend samples [expr {$i/100.0}]}
    set circular 1
    foreach line $copies {if {[Shape [hm_getcoordinatesofpointsonline $line $samples] [hm_linelength $line]] ne "circle"} {set circular 0; break}}
    if {$circular} {
        foreach line $copies {CircleGrid $line}
    } else {*createmark surfs 1 {*}$surfaces; *defaultremeshsurf 1 [P solder_size] 4 4 2 0 1 1 1 0 0 0 0}
    set seeds [ImproveSurface [Diff [Ids elems] $before] $solder [P solder_size] {104}]
    # Keep source winding +Z and use the native direction bit for BOTTOM.
    # Negative-winding unassociated quads can crash HM2020's offset backend.
    Orient $seeds 1
    Progress pads_offset
    set solderElems [Offset $seeds $solder $height $layers [expr {$direction eq "TOP" ? 0 : 1}]]
    DeleteElements $seeds
    *deleteelementsmode 0; *createmark surfs 1 {*}$surfaces; *deletemark surfs 1; *deleteelementsmode 3
    *deleteelementsmode 0
    foreach type {lines points} {
        set own [CompIds $type $solder]
        if {[llength $own]} {*createmark $type 1 {*}$own; *deletemark $type 1}
    }
    *deleteelementsmode 3
    }
    Progress chip_body
    set cid [FindComp $chip]
    set body [CompIds elems $cid]
    set film 0; set shells {}
    if {[Exists comps [Film $chip]]} {set film [FindComp [Film $chip]]; set shells [CompIds elems $film]}
    if {[llength $body]} {
        if {!$reuse} {error "Chip already has mesh: $chip"}
        Quality $body {206 208} [P jacobian] 1; set bodyState reused
        if {[llength $shells]} {
            Quality $shells {103 104} [P jacobian]; CheckFilm $shells $body $direction; set filmState reused
        } else {
            set film [OutputComp [Film $chip]]; set shells [FilmFromBody $body $film $direction]
        }
    } else {
    if {[llength $shells]} {error "Chip film exists without its body; clean this chip before meshing"}
    set box [BBox comps [list $cid]]; set bodyHeight [expr {[lindex $box 5]-[lindex $box 2]-$height}]
    if {$bodyHeight<=1e-6} {error "Solder height consumes chip thickness: $chip"}
    set z [lindex $box [expr {$direction eq "TOP" ? 5 : 2}]]
    set source [PlanarSurfaces $cid $z]; set film [OutputComp [Film $chip]]; set before [Ids elems]
    *createmark surfs 1 {*}$source; *defaultremeshsurf 1 [P chip_size] 1 1 2 0 1 1 1 0 0 0 0
    set shells [ImproveSurface [Diff [Ids elems] $before] $film [P chip_size] {103 104}]
    Orient $shells [expr {$direction eq "TOP" ? 1 : -1}]
    set body [Offset $shells $cid $bodyHeight [P chip_layers] 1]
    }
    set update [expr {$filmState ne "reused"}]
    set sets {}; dict set sets [NamedSet "[Film $chip]-COAT" $shells 0 $update] $shells
    dict set sets [NamedSet "[Base $chip]-F0-HIS" $shells 1 $update] $shells
    return [dict create groups [list [Group $solderElems {208}] [Group $shells {103 104}] [Group $body {206 208} 1]] sets $sets \
        placements [list [list $solderElems $direction $height solder $chip] [list $body $direction $height body $chip]] \
        actions [list [dict create chip $chip solder $solderState body $bodyState film $filmState]]]
}
proc ::PCBMesh::PrepareWork {board rows} {
    variable OwnedFaces; variable WorkId
    set OwnedFaces {}; set beforeFaces [Ids faces]
    set name "__PCBMesh_WORK_$board"
    if {[Exists comps $name]} {
        if {[Get stage] ni {surface volume}} {error "PCB work component already exists: $name"}
        set WorkId [FindComp $name]
        set owned {}
        foreach face [Ids faces] {
            set owner [hm_getvalue faces id=$face dataname=collector]
            if {$owner == $WorkId} {lappend owned $face}
        }
        if {![llength $owned]} {error "Existing PCB work component has no recoverable owned faces; provide the original split HM"}
        set OwnedFaces [lsort -integer -unique $owned]
        return $WorkId
    }
    if {[Get stage] eq "volume"} {error "Volume stage requires the saved surface-stage HM"}
    set solids [CompIds solids $board]
    if {![llength $solids]} {error "PCB component contains no solid"}
    set work [NewComp $name]; set WorkId $work
    *createmark solids 1 {*}$solids; *copymark solids 1 $name
    set footprints {}
    foreach row $rows {
        set solder [FindComp [Solder [lindex $row 1]]]; set elems [CompIds elems $solder]
        if {![llength $elems]} {error "PCB splitting requires solder mesh"}
        lassign [BBox elems $elems] x0 y0 z0 x1 y1 z1
        set key [list $x0 $y0 $x1 $y1]
        if {[dict exists $footprints $key]} {continue}
        dict set footprints $key 1
        set before [Ids lines]; *currentcollector components $name
        *linecreatestraight [expr {$x0-0.05}] [expr {$y0-0.05}] $z0 [expr {$x1+0.05}] [expr {$y0-0.05}] $z0
        *linecreatestraight [expr {$x1+0.05}] [expr {$y0-0.05}] $z0 [expr {$x1+0.05}] [expr {$y1+0.05}] $z0
        *linecreatestraight [expr {$x1+0.05}] [expr {$y1+0.05}] $z0 [expr {$x0-0.05}] [expr {$y1+0.05}] $z0
        *linecreatestraight [expr {$x0-0.05}] [expr {$y1+0.05}] $z0 [expr {$x0-0.05}] [expr {$y0-0.05}] $z0
        set cuts [Diff [Ids lines] $before]
        *createmark lines 1 {*}$cuts; *createmark solids 1 {*}[CompIds solids $work]; *createvector 1 0 0 1
        *body_split_with_swept_lines solids 1 1 1 0 3
        *createmark lines 1 {*}$cuts; *deletemark lines 1
    }
    if {[llength [CompIds solids $work]]<2} {error "PCB split did not create pad-region partitions"}
    set OwnedFaces [Diff [Ids faces] $beforeFaces]
    return $work
}
proc ::PCBMesh::Surface {work} {
    if {[llength [CompIds elems $work]]} {error "PCB work already contains surface mesh"}
    set box [BBox comps [list $work]]; set faces [PlanarSurfaces $work [lindex $box 5]]
    set main 0; set area 0
    foreach s $faces {set a [hm_getareaofsurface surfs $s]; if {$a>$area} {set area $a; set main $s}}
    set others [Diff $faces [list $main]]
    *currentcollector components [hm_getvalue comps id=$work dataname=name]
    if {[llength $others]} {*createmark surfs 1 {*}$others; *defaultremeshsurf 1 [P pcb_size] 4 4 0 0 1 1 1 0 0 0 0}
    *createmark surfs 1 $main; *defaultremeshsurf 1 [P pcb_size] 0 0 0 0 1 1 1 0 0 0 0
    set size [P pcb_size]
    SetCriteria $size
    *setusefeatures 3
    set code [catch {
        for {set round 0} {$round<20} {incr round} {
            *createmark elems 1 "by surface" $main
            if {![llength [hm_getmark elems 1]]} {error "Main PCB region lost mesh association"}
            *optimized_elements_remesh2 1 "dummy" $size 4 30 30 1 0 [lindex {0 1 3} [expr {$round%3}]]
            set all [CompIds elems $work]
            if {![catch {Quality $all {104} [P jacobian] 0 [P minimum_size]}]} {break}
        }
    } msg opts]
    *setusefeatures 0
    if {$code} {return -options $opts $msg}
    set all [CompIds elems $work]
    *createmark elems 1 {*}$all; *equivalence elems 1 0.000001 1 0 0
    set all [CompIds elems $work]; Orient $all 1
    return $all
}
proc ::PCBMesh::PlaneShells {ids z} {
    set kept {}
    foreach e $ids {
        set valid 1
        foreach n [hm_getvalue elems id=$e dataname=nodes] {if {abs([lindex [Record nodes $n] 2]-$z)>0.001} {set valid 0; break}}
        if {$valid && abs([lindex [hm_getelementnormal $e vertex 1] 2])>0.999} {lappend kept $e}
    }
    return $kept
}
proc ::PCBMesh::BoardVolume {board work rows} {
    set old [CompIds elems $board]
    if {[llength $old] && ![Get replace_pcb_mesh 0]} {error "PCB replacement was not requested"}
    set oldFilm {}; set filmName [Film [Get board]]
    if {[Exists comps $filmName]} {set oldFilm [CompIds elems [FindComp $filmName]]}
    if {[llength $oldFilm] && ![Get replace_pcb_mesh 0]} {error "PCB film replacement was not requested"}
    set source [CompIds elems $work]; Quality $source {104} [P jacobian]; Orient $source 1
    set box [BBox comps [list $board]]; set height [expr {[lindex $box 5]-[lindex $box 2]}]
    if {$height<=1e-6} {error "Degenerate PCB thickness"}
    set volume [Offset $source $board $height [P pcb_layers] 1]
    DeleteElements $source
    set beforeComps [Ids comps]; set faces [ExtractFaces $volume]
    set kept [concat [PlaneShells $faces [lindex $box 2]] [PlaneShells $faces [lindex $box 5]]]
    if {![llength $kept]} {error "No PCB top/bottom film faces"}
    set film [OutputComp $filmName [Get replace_pcb_mesh 0]]
    *createmark elems 1 {*}$kept; *movemark elems 1 [Film [Get board]]
    DeleteElements [Diff $faces $kept]; DropEmptyFaces $beforeComps
    set sets {}; dict set sets [NamedSet "$filmName-COAT" $kept 0 [Get replace_pcb_mesh 0]] $kept
    foreach row $rows {
        lassign $row direction chip
        set solder [FindComp [Solder $chip]]; lassign [BBox elems [CompIds elems $solder]] x0 y0 z0 x1 y1 z1
        set plane [lindex $box [expr {$direction eq "TOP" ? 5 : 2}]]; set region {}
        foreach e [PlaneShells $kept $plane] {
            foreach n [hm_getvalue elems id=$e dataname=nodes] {
                lassign [Record nodes $n] x y z
                if {$x>=$x0-0.001 && $x<=$x1+0.001 && $y>=$y0-0.001 && $y<=$y1+0.001} {lappend region $e; break}
            }
        }
        if {![llength $region]} {error "PCB film has no solder-contact region: $chip"}
        dict set sets [NamedSet "[Base $chip]-MO" $region 0 [Get replace_pcb_mesh 0]] $region
    }
    Quality $volume {208} [P jacobian] 1; Quality $kept {103 104} [P jacobian]
    set consumed [RemovedMesh [lsort -integer -unique [concat $old $oldFilm]]]
    set removed [Geometry $work]; dict set removed comps [list $work]; dict set removed elems $source
    dict lappend removed elems {*}[dict get $consumed elems]
    dict set removed nodes [dict get $consumed nodes]
    set beforeFaces [Ids faces]
    *deleteelementsmode 0; *createmark comps 1 $work; *deletemark comps 1; *deleteelementsmode 3
    dict set removed faces [Diff $beforeFaces [Ids faces]]
    return [dict create groups [list [Group $volume {208} 1] [Group $kept {103 104}]] sets $sets removed $removed pcb_volume $volume \
        actions [list [dict create pcb [Get board] replaced_elements [llength $old] replaced_film_elements [llength $oldFilm]]]]
}
proc ::PCBMesh::DeleteChipMesh {rows} {
    set removed {}; set candidates {}; set elements {}; set sets {}; set contacts {}
    # Freeze the whole batch before deleting anything: native deletion may clear
    # unused nodes immediately, so collecting the next component afterwards can
    # miss nodes that belonged to the requested cleanup batch.
    foreach row $rows {
        set chip [lindex $row 1]; set body [FindComp $chip]
        lappend elements {*}[CompIds elems $body]
        foreach name [list "[Film $chip]-COAT" "[Base $chip]-F0-HIS" "[Base $chip]-MO"] {
            if {[Exists sets $name]} {
                lappend sets [hm_getvalue sets name=$name dataname=id]
                if {[Exists contactsurfs $name]} {lappend contacts [hm_getvalue contactsurfs name=$name dataname=id]}
            }
        }
        set prefix "[Base $chip]-SOLDER-R-"
        foreach id [Ids comps] {
            set name [hm_getvalue comps id=$id dataname=name]
            if {$name eq [Film $chip] || [string first $prefix $name]==0} {
                lappend elements {*}[CompIds elems $id]
            }
        }
    }
    set elements [lsort -integer -unique $elements]
    foreach e $elements {lappend candidates {*}[hm_getvalue elems id=$e dataname=nodes]}
    if {[llength $sets]} {*createmark sets 1 {*}$sets; *deletemark sets 1}
    DeleteElements $elements
    set gone {}
    foreach n [lsort -integer -unique $candidates] {if {![hm_entityinfo exist nodes $n -byid]} {lappend gone $n}}
    set removed [dict create elems $elements sets $sets contactsurfs $contacts nodes $gone]
    return [dict create groups {} removed $removed scope chip_mesh_cleanup actions [list [dict create cleanup_elements [llength $elements] retained_collectors true]]]
}
proc ::PCBMesh::DeleteSilkscreen {} {
    set lines [Get lines]; set points {}
    if {![llength $lines]} {error "Explicit line IDs required"}
    foreach line $lines {
        if {![hm_entityinfo exist lines $line -byid] || [llength [hm_getsurfacesfromedge $line]]} {error "Silkscreen cleanup only accepts existing free lines"}
        lappend points {*}[hm_getverticesfromedge $line]
    }
    *createmark lines 1 {*}$lines; *deletemark lines 1
    foreach line $lines {if {[hm_entityinfo exist lines $line -byid]} {error "Line deletion incomplete"}}
    set removed [dict create lines $lines points [Diff $points [Ids points]]]
    return [dict create groups {} removed $removed scope explicit_silkscreen_cleanup]
}
proc ::PCBMesh::ContinueWork {board work rows} {
    if {![Exists comps $work]} {error "continue requires the saved surface-stage work component"}
    set workId [FindComp $work]
    set shells [CompIds elems $workId]
    if {![llength $shells]} {error "continue requires saved surface mesh"}
    foreach e $shells {if {[hm_getvalue elems id=$e dataname=config]!=104} {error "continue requires Quad4 surface mesh"}}
    Progress pcb_volume
    set part [BoardVolume $board $workId $rows]
    return [dict create groups [dict get $part groups] sets [dict get $part sets] \
        actions [dict get $part actions] removed [dict get $part removed] pcb_volume [dict get $part pcb_volume] \
        scope pcb_continue]
}
proc ::PCBMesh::CleanupWork {} {
    set boardName [Get board]; set prefix "__PCBMesh_WORK_"; set targets {}
    foreach id [Ids comps] {
        set name [hm_getvalue comps id=$id dataname=name]
        if {[string match "${prefix}*" $name]} {lappend targets $id}
    }
    if {![llength $targets]} {
        return [dict create groups {} removed {} scope pcb_cleanup_work \
            actions [list [dict create cleanup_work_components 0 retained_collectors true]]]
    }
    set removed [dict create comps $targets elems {} solids {} surfs {} lines {} points {} nodes {}]
    set elementIds {}; set nodeCandidates {}
    foreach id $targets {
        foreach type {elems solids surfs lines points} {
            set ids [CompIds $type $id]
            if {[llength $ids]} {dict lappend removed $type {*}$ids}
        }
        foreach e [CompIds elems $id] {
            lappend elementIds $e
            foreach n [hm_getvalue elems id=$e dataname=nodes] {dict set nodeCandidates $n 1}
        }
    }
    set elementIds [lsort -integer -unique $elementIds]
    if {[llength $elementIds]} {DeleteElements $elementIds}
    *deleteelementsmode 0
    foreach id $targets {*createmark comps 1 $id; *deletemark comps 1}
    *deleteelementsmode 3
    foreach id $targets {if {[hm_entityinfo exist comps $id -byid]} {error "PCB work component cleanup incomplete: $id"}}
    set used {}
    foreach e [Ids elems] {foreach n [hm_getvalue elems id=$e dataname=nodes] {dict set used $n 1}}
    set removeNodes {}
    foreach n [dict keys $nodeCandidates] {if {![dict exists $used $n]} {lappend removeNodes $n}}
    if {[llength $removeNodes]} {
        *clearmark nodes 1; *clearmark nodes 2; *clearlist nodes 1; *clearlist nodes 2
        foreach n $removeNodes {*nodeaddtempmark $n}
        *createmark nodes 1 {*}$removeNodes; *nodemarkcleartempmark 1; *deletemark nodes 1
    }
    dict set removed nodes $removeNodes
    return [dict create groups {} removed $removed scope pcb_cleanup_work \
        actions [list [dict create cleanup_work_components [llength $targets] retained_collectors true]]]
}
proc ::PCBMesh::Run {} {
    variable ChangedSets; set ChangedSets {}
    set board [FindComp [Get board]]; set boardName [hm_getvalue comps id=$board dataname=name]
    set rows [Get chips]; set stage [Get stage]
    if {$stage eq "delete_silkscreen"} {return [DeleteSilkscreen]}
    if {$stage eq "delete_chip_mesh"} {return [DeleteChipMesh $rows]}
    if {$stage eq "cleanup_work"} {return [CleanupWork]}
    if {$stage eq "continue"} {
        set workName "__PCBMesh_WORK_$boardName"
        return [ContinueWork $board $workName $rows]
    }
    if {$stage in {all board volume} && [llength [CompIds elems $board]] && ![Get replace_pcb_mesh 0]} {error "PCB already contains mesh; use replace_pcb_mesh for this plan"}
    set result [dict create groups {} sets {} placements {} actions {} scope $stage]
    if {$stage in {all chips}} {
        foreach row $rows {
            set chip [lindex $row 1]
            set part [ChipAndSolder $board $row]
            dict lappend result actions {*}[dict get $part actions]
            dict lappend result groups {*}[dict get $part groups]
            dict lappend result placements {*}[dict get $part placements]
            dict set result sets [dict merge [dict get $result sets] [dict get $part sets]]
        }
    }
    if {$stage in {all board split surface volume}} {
        Progress pcb_split; set work [PrepareWork $board $rows]
        if {$stage eq "surface"} {
            Progress pcb_surface
            set code [catch {set shells [Surface $work]} msg opts]
            if {$code} {
                if {![Get allow_face_pending 0]} {return -options $opts $msg}
                set shells [CompIds elems $work]
                if {![llength $shells]} {return -options $opts $msg}
                dict set result pending 1
                dict set result pending_error $msg
                dict set result geometry [Geometry $work]
                dict lappend result groups [Group $shells {104}]
                dict set result scope pcb_surface_pending
                dict set result changed $ChangedSets
                return $result
            }
            Quality $shells {104} [P jacobian] 0 [P minimum_size]
        } elseif {$stage ne "split" && $stage ne "volume"} {Progress pcb_surface; set shells [Surface $work]}
        if {$stage in {split surface}} {
            dict set result geometry [Geometry $work]
            if {$stage eq "surface"} {dict lappend result groups [Group $shells {104}]}
            dict set result scope "pcb_$stage"
        } else {
            Progress pcb_volume; set part [BoardVolume $board $work $rows]
            dict lappend result actions {*}[dict get $part actions]
            dict lappend result groups {*}[dict get $part groups]
            dict set result sets [dict merge [dict get $result sets] [dict get $part sets]]
            dict set result removed [dict get $part removed]; dict set result pcb_volume [dict get $part pcb_volume]
        }
    }
    dict set result changed $ChangedSets
    return $result
}
proc ::PCBMesh::CheckExtra {result} {
    if {[dict exists $result placements]} {
        set boardBox [BBox comps [list [FindComp [Get board]]]]
        foreach placement [dict get $result placements] {
            lassign $placement elems direction height kind chip; set b [BBox elems $elems]
            set plane [lindex $boardBox [expr {$direction eq "TOP" ? 5 : 2}]]
            if {$kind eq "solder"} {
                set a [lindex $b [expr {$direction eq "TOP" ? 2 : 5}]]; set z [lindex $b [expr {$direction eq "TOP" ? 5 : 2}]]
                if {abs($a-$plane)>0.001 || abs(abs($z-$plane)-$height)>0.001} {error "Solder placement/height mismatch"}
            } else {
                set near [lindex $b [expr {$direction eq "TOP" ? 2 : 5}]]
                if {abs($near-$plane-($direction eq "TOP" ? $height : -$height))>0.001} {error "Chip body/solder interface mismatch"}
                if {$chip ne ""} {
                    set cid [FindComp $chip]
                    if {[llength [CompIds solids $cid]] || [llength [CompIds surfs $cid]]} {
                        set geometry [BBox comps [list $cid]]
                        set sideIndex [expr {$direction eq "TOP" ? 5 : 2}]
                        if {abs([lindex $b $sideIndex]-[lindex $geometry $sideIndex])>0.001} {error "Chip body exterior does not match its geometry"}
                    }
                }
            }
        }
    }
    if {[dict exists $result pcb_volume]} {
        set board [FindComp [Get board]]; set expected 0.0
        foreach s [CompIds solids $board] {set expected [expr {$expected+[hm_getvolumeofsolid solids $s]}]}
        set actual 0.0; foreach e [dict get $result pcb_volume] {set actual [expr {$actual+[hm_getvalue elems id=$e dataname=volume]}]}
        if {$expected<=0 || abs($actual/$expected-1)>0.02} {error "PCB mesh/CAD volume differs by more than 2 percent"}
        set expectedBox [BBox comps [list $board]]; set actualBox [BBox elems [dict get $result pcb_volume]]
        foreach a $actualBox b $expectedBox {if {abs($a-$b)>0.001} {error "PCB mesh/CAD bounding box mismatch"}}
    }
}
proc ::PCBMesh::Inspect {} {
    set wanted [Get components]; set rows {}; set found {}
    foreach id [Ids comps] {
        set name [hm_getvalue comps id=$id dataname=name]
        if {[llength $wanted] && $name ni $wanted} {continue}
        lappend found $name
        set solids [CompIds solids $id]; set elems [CompIds elems $id]; set lines [CompIds lines $id]
        set chip [expr {[regexp {^.+-(R|I)-.+$} $name] && ![string match *-SOLDER-R-* $name]}]
        set free {}; foreach line $lines {if {![llength [hm_getsurfacesfromedge $line]]} {lappend free $line}}
        set bounds null
        if {[llength $solids] || [llength [CompIds surfs $id]] || [llength $lines]} {set bounds "\[[join [BBox comps [list $id]] ,]\]"}
        lappend rows [format {{"id":%d,"name":%s,"solid_count":%d,"element_count":%d,"line_count":%d,"free_line_ids":[%s],"bbox":%s,"chip_name_valid":%s}} $id [Quote $name] [llength $solids] [llength $elems] [llength $lines] [join $free ,] $bounds [expr {$chip ? "true" : "false"}]]
    }
    if {[llength [Diff $wanted $found]]} {error "Requested inspection component missing"}
    return [format {{"success":true,"components":[%s],"scope":"counts and naming; pad geometry checked during run"}} [join $rows ,]]
}
