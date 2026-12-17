# Headless envelope core extracted from envelope.tcl. GUI panel, Savehm and
# pickers are excluded. Both upstream meshing paths are retained:
#   adaptOblique=0 or orientation=axis -> axis-aligned block/solidmap slabs
#   otherwise (upstream default)       -> rotated XY bounds + structured Hex8 grid
# Each path keeps explicit failure cleanup, collector restoration and acceptance.
namespace eval ::Envelope {
    variable ::Envelope::meshSize 0.5
    variable ::Envelope::meshMinSize 0.025
    variable ::Envelope::jacobian 0.7
    variable ::Envelope::minLayers 2
    variable ::Envelope::orientation auto
    variable ::Envelope::angle 0.0
    variable ::Envelope::adaptOblique 1
    variable ::Envelope::selectEnvCompList {}
    variable ::Envelope::selectEnvEntityList {}
    variable ::Envelope::tempSeq 0
}




# ── 包络网格核心 ──────────────────────────────────────────
#
# 最薄方向保证层数的做法（切片 + 缝合）：
#   solidmap 的 along（扫掠）方向由 HyperMesh 自己判定，实测会选包围盒的长边，
#   所以 *solidmap_end 的 size 参数控制不到最薄方向 —— 最薄方向落在源面上，
#   只由 *solidmap_set_source_size 决定，边长小于源面尺寸时必然只出 1 层。
#
#   因此不再指望各向异性尺寸，也不去预判 HyperMesh 把一条边分成几段（它是
#   四舍五入而非向上取整，靠尺寸比值卡阈值必然出错）：无条件沿最薄方向把
#   包围盒切成 minLayers 个薄片，每片单独 solidmap。每片至少出 1 层，
#   所以总层数恒 >= minLayers，与取整方式和 along 方向的判定都无关。
#   最后 *equivalence 缝合片间的重复节点。
#
#   厚件不受影响：每片仍按 meshSize 自然细分，总层数与不切片时基本一致；
#   面内尺寸保持 meshSize，不会像整体缩小 meshSize 那样让单元数爆炸。

proc ::Envelope::NewTempCompName {} {
    incr ::Envelope::tempSeq
    return "_envTmp$::Envelope::tempSeq"
}

# 由包围盒三边长算出面内尺寸、最薄方向和切片数
# 返回 {ok sourceSize thinAxis nSlabs}；包围盒退化（某向为 0）时 ok=0
proc ::Envelope::CalcMeshSizes {dx dy dz} {
    set tol 1e-9
    set dims [list $dx $dy $dz]

    foreach d $dims {
        if {$d <= $tol} { return [list 0 0 0 0] }
    }

    set minLayer $::Envelope::minLayers
    if {![string is integer -strict $minLayer] || $minLayer < 1} { set minLayer 1 }

    # 最薄方向 = 包围盒三边中最短的那个
    set thinAxis 0
    for {set i 1} {$i < 3} {incr i} {
        if {[lindex $dims $i] < [lindex $dims $thinAxis]} { set thinAxis $i }
    }

    # 面内尺寸：另两个方向同样保证不少于 minLayer 层
    # （取 边长/minLayer 是整除，不依赖取整方式）
    set sourceSize $::Envelope::meshSize
    foreach i {0 1 2} {
        if {$i == $thinAxis} { continue }
        set lim [expr {[lindex $dims $i] / double($minLayer)}]
        if {$lim < $sourceSize} { set sourceSize $lim }
    }

    # 无条件切 minLayer 片，不判断"自然层数够不够"
    return [list 1 $sourceSize $thinAxis $minLayer]
}

# 依据包围盒沿最薄方向切片建块体、逐片生成六面体网格、缝合后移入目标组件
proc ::Envelope::AllIds {type} {
    switch -- $type {
        comps {return [lsort -integer -unique [hm_entitylist comps id all]]}
        solids {return [lsort -integer -unique [hm_entitylist solids id all]]}
        elems {return [lsort -integer -unique [hm_entitylist elems id all]]}
        nodes {return [lsort -integer -unique [hm_entitylist nodes id all]]}
        default {error "unsupported entity type: $type"}
    }
}
proc ::Envelope::Difference {a b} {
    set result {}
    foreach value $a {if {$value ni $b} {lappend result $value}}
    return $result
}
proc ::Envelope::CleanupNewEntities {before} {
    set errors {}
    foreach type {elems solids comps nodes} {
        set new [::Envelope::Difference [::Envelope::AllIds $type] [dict get $before $type]]
        if {![llength $new]} {continue}
        set code [catch {
            *clearmark $type 1
            *clearmark $type 2
            *createmark $type 1 {*}$new
            *deletemark $type 1
        } message]
        if {$code} {lappend errors "$type: $message"}
    }
    foreach type {elems solids comps nodes} {
        if {[llength [::Envelope::Difference [::Envelope::AllIds $type] [dict get $before $type]]]} {
            lappend errors "$type残留"
        }
    }
    if {[llength $errors]} {error "包络失败清理不完整：[join $errors {；}]"}
}
proc ::Envelope::ValidateConfig {} {
    foreach {name value} [list meshSize $::Envelope::meshSize meshMinSize $::Envelope::meshMinSize jacobian $::Envelope::jacobian] {
        if {![string is double -strict $value] || $value != $value || abs($value)==Inf || $value<=0} {
            error "$name 必须是有限正数"
        }
    }
    if {$::Envelope::meshMinSize >= $::Envelope::meshSize} {error "meshMinSize 必须小于 meshSize"}
    if {$::Envelope::jacobian > 1} {error "jacobian 必须在 (0,1] 内"}
    if {![string is integer -strict $::Envelope::minLayers] || $::Envelope::minLayers < 1 || $::Envelope::minLayers > 1000} {
        error "minLayers 必须是 1 到 1000 之间的整数"
    }
    if {$::Envelope::orientation ni {axis auto angle}} {
        error "orientation必须是axis、auto或angle"
    }
    if {$::Envelope::orientation eq "angle"} {
        if {![string is double -strict $::Envelope::angle] ||
            [catch {expr {abs($::Envelope::angle) < Inf}} finite] || !$finite} {
            error "angle必须是有限数"
        }
    }
    if {![string is boolean -strict $::Envelope::adaptOblique]} {
        error "adaptOblique必须是0或1"
    }
}

# 是否走原脚本的定向（斜器件）包络路径：adaptOblique=0 或 orientation=axis 时走轴对齐路径
proc ::Envelope::UseOriented {} {
    return [expr {$::Envelope::adaptOblique && $::Envelope::orientation ne "axis"}]
}

# 依据包围盒沿最薄方向切片建块体、逐片生成六面体网格、缝合后移入目标组件
proc ::Envelope::MakeBlockMesh {bb targetComp} {
    ::Envelope::ValidateConfig
    if {[llength $bb] != 6} {error "包围盒数据无效：$bb"}
    if {![hm_entityinfo exist comps $targetComp -byname]} {error "目标组件不存在：$targetComp"}
    lassign $bb minx miny minz maxx maxy maxz
    set dx [expr {$maxx - $minx}]
    set dy [expr {$maxy - $miny}]
    set dz [expr {$maxz - $minz}]
    lassign [::Envelope::CalcMeshSizes $dx $dy $dz] ok sourceSize thinAxis nSlabs
    if {!$ok} {error "包围盒退化，无法生成六面体网格"}

    set before [dict create]
    foreach type {comps solids elems nodes} {dict set before $type [::Envelope::AllIds $type]}
    set currentComp [hm_info currentcomponent]
    if {$currentComp eq "" || ![hm_entityinfo exist comps $currentComp -byname]} {set currentComp $targetComp}
    set tempName [::Envelope::NewTempCompName]
    set meshElems {}
    set code [catch {
        *createentity comps includeid=0 name=$tempName
        *currentcollector components $tempName
        set org [list $minx $miny $minz]
        set dims [list $dx $dy $dz]
        set slabT [expr {[lindex $dims $thinAxis] / double($nSlabs)}]
        set sdims [lreplace $dims $thinAxis $thinAxis $slabT]
        lassign $sdims sx sy sz
        for {set k 0} {$k < $nSlabs} {incr k} {
            set oldSolids [::Envelope::AllIds solids]
            set base [expr {[lindex $org $thinAxis] + $k * $slabT}]
            lassign [lreplace $org $thinAxis $thinAxis $base] ox oy oz
            *solidblock $ox $oy $oz $sx 0 0 0 $sy 0 0 0 $sz
            set newSolids [::Envelope::Difference [::Envelope::AllIds solids] $oldSolids]
            if {[llength $newSolids] != 1} {error "切片$k建体数量不是1"}
            set sid [lindex $newSolids 0]
            set oldElems [::Envelope::AllIds elems]
            *solidmap_begin 0
            *solidmap_prepare_usrdataptr "SOURCE" 4
            *solidmap_prepare_usrdataptr "DEST" 4
            *solidmap_prepare_usrdataptr "ALONG" 32
            *createmark solids 1 $sid
            *solid_prepare_entitylst solids 0
            *solidmap_set_source_size $sourceSize
            *solidmap_end 8832 $::Envelope::meshSize 0 0
            set newElems [::Envelope::Difference [::Envelope::AllIds elems] $oldElems]
            if {![llength $newElems]} {error "切片$k未生成单元"}
            lappend meshElems {*}$newElems
        }
        if {![llength $meshElems]} {error "包络未生成单元"}
        if {$nSlabs > 1} {
            set eqTol [expr {min($slabT, $sourceSize) / 10.0}]
            *createmark elems 1 {*}$meshElems
            *equivalence elems 1 $eqTol 1 0 0
        }
        set targetId [hm_getvalue comps name=$targetComp dataname=id]
        *createmark elems 1 {*}$meshElems
        *movemark elems 1 $targetComp
        foreach eid $meshElems {
            if {[hm_getvalue elems id=$eid dataname=collector] != $targetId} {error "单元$eid移入目标组件失败"}
        }
        *createmark lines 1 "by comp" $tempName
        if {[hm_marklength lines 1] > 0} {*deletemark lines 1}
        *createmark comps 1 $tempName
        *deletemark comps 1
    } message options]
    if {$code} {
        set cleanupCode [catch {::Envelope::CleanupNewEntities $before} cleanupMessage]
        if {$cleanupCode} {append message "\n$cleanupMessage"}
    }
    set restoreCode [catch {*currentcollector components $currentComp} restoreMessage]
    if {$code} {return -options $options $message}
    if {$restoreCode} {error "包络网格已生成，但恢复原当前组件失败：$restoreMessage"}
    return [llength $meshElems]
}

# ── 组件模式：遍历组件 → 包围盒 → solidblock → solidmap ──

proc ::Envelope::GenCompEnvelopeHex {compList} {
    foreach comp $compList {
        *createmark comps 1 $comp
        set bb [hm_getboundingbox comps 1 2 0 0]
        ::Envelope::MakeBlockMesh $bb $comp
    }
}

proc ::Envelope::GenSolidEnvelopeHex {solidIdList} {
    foreach solidid $solidIdList {
        set comp_id [hm_getvalue solids id=$solidid dataname=collector]
        set comp [hm_getvalue comps id=$comp_id dataname=name]

        *createmark solids 1 $solidid
        set bb [hm_getboundingbox solids 1 1 0 0]
        ::Envelope::MakeBlockMesh $bb $comp
    }
}

# ── 定向包络核心（严格移植自 envelope.tcl）──────────────────

proc ::Envelope::XYZ {type id} {
    set r {}
    foreach c {x y z} {lappend r [hm_getvalue $type id=$id dataname=$c]}
    return $r
}

proc ::Envelope::Nodes {elems} {
    set d {}
    foreach e $elems {
        foreach n [hm_getvalue elems id=$e dataname=nodes] {dict set d $n 1}
    }
    return [dict keys $d]
}

proc ::Envelope::Cross {o a b} {
    expr {([lindex $a 0]-[lindex $o 0])*([lindex $b 1]-[lindex $o 1])-
           ([lindex $a 1]-[lindex $o 1])*([lindex $b 0]-[lindex $o 0])}
}

proc ::Envelope::Compare {a b} {
    foreach i {0 1} {
        if {[lindex $a $i] < [lindex $b $i]} {return -1}
        if {[lindex $a $i] > [lindex $b $i]} {return 1}
    }
    return 0
}

proc ::Envelope::Hull {cloud} {
    set pts {}
    foreach p $cloud {lappend pts [lrange $p 0 1]}
    set pts [lsort -unique -command ::Envelope::Compare $pts]
    set lo {}; set hi {}
    foreach p $pts {
        while {[llength $lo] >= 2 && [Cross [lindex $lo end-1] [lindex $lo end] $p] <= 0} {
            set lo [lrange $lo 0 end-1]
        }
        lappend lo $p
    }
    foreach p [lreverse $pts] {
        while {[llength $hi] >= 2 && [Cross [lindex $hi end-1] [lindex $hi end] $p] <= 0} {
            set hi [lrange $hi 0 end-1]
        }
        lappend hi $p
    }
    concat [lrange $lo 0 end-1] [lrange $hi 0 end-1]
}

proc ::Envelope::AtAngle {cloud degrees} {
    set t [expr {$degrees*acos(-1)/180.}]
    set c [expr {cos($t)}]; set s [expr {sin($t)}]
    set low {Inf Inf Inf}; set high {-Inf -Inf -Inf}
    foreach p $cloud {
        lassign $p x y z
        set q [list [expr {$c*$x+$s*$y}] [expr {-$s*$x+$c*$y}] $z]
        foreach i {0 1 2} {
            set v [lindex $q $i]
            if {$v < [lindex $low $i]} {lset low $i $v}
            if {$v > [lindex $high $i]} {lset high $i $v}
        }
    }
    set dims {}
    foreach i {0 1 2} {lappend dims [expr {[lindex $high $i]-[lindex $low $i]}]}
    dict create angle $degrees origin $low dims $dims area [expr {[lindex $dims 0]*[lindex $dims 1]}]
}

proc ::Envelope::Bounds {cloud {override auto}} {
    if {[llength $cloud] < 4} {error "包络点不足"}
    foreach p $cloud {
        if {[llength $p] != 3} {error "坐标必须是XYZ"}
        foreach v $p {
            if {![string is double -strict $v] ||
                [catch {expr {abs($v) < Inf}} finite] || !$finite} {
                error "坐标非有限数"
            }
        }
    }
    if {$override eq "auto"} {
        set hull [Hull $cloud]
        if {[llength $hull] < 3} {error "XY凸包退化"}
        set best {}; set n [llength $hull]
        for {set i 0} {$i < $n} {incr i} {
            lassign [lindex $hull $i] x y
            lassign [lindex $hull [expr {($i+1)%$n}]] u v
            set a [expr {atan2($v-$y,$u-$x)*180./acos(-1)}]
            set a [expr {$a-90.*floor(($a+45.)/90.)}]
            set r [AtAngle $cloud $a]
            set area [dict get $r area]
            if {$best eq "" || $area < [dict get $best area]-1e-10*max(1.,$area) ||
                (abs($area-[dict get $best area]) <= 1e-10*max(1.,$area) &&
                 abs($a) < abs([dict get $best angle])-1e-10)} {
                set best $r
            }
        }
    } else {
        if {![string is double -strict $override] ||
            [catch {expr {abs($override) < Inf}} finite] || !$finite} {
            error "手动角度必须是有限数或auto"
        }
        set best [AtAngle $cloud $override]
    }
    foreach d [dict get $best dims] {
        if {$d <= 1e-9} {error "包络退化：三向尺寸必须大于1e-9"}
    }
    return $best
}

proc ::Envelope::SolidCloud {ids} {
    set edges {}; set vertices {}; set cloud {}
    foreach sid $ids {
        foreach surf [hm_getsurfacesfromsolid $sid] {
            foreach loop [hm_getsurfaceedges $surf] {
                foreach edge $loop {
                    dict set edges $edge 1
                    foreach p [hm_getverticesfromedge $edge] {dict set vertices $p 1}
                }
            }
        }
    }
    foreach p [dict keys $vertices] {lappend cloud [XYZ points $p]}
    set params {}
    for {set k 0} {$k <= 128} {incr k} {lappend params [expr {$k/128.}]}
    foreach e [dict keys $edges] {
        foreach p [hm_getcoordinatesofpointsonline $e $params] {lappend cloud $p}
    }
    return $cloud
}

proc ::Envelope::SourceSpec {type id} {
    if {$type eq "solids"} {
        set cloud [SolidCloud [list $id]]
        set target [hm_getvalue solids id=$id dataname=collector]
        *createmark solids 1 $id
        set bb [hm_getboundingbox solids 1 1 0 0]
    } else {
        set target $id; set cloud {}
        *createmark solids 1 "by comp id" $id
        set solids [hm_getmark solids 1]
        if {[llength $solids]} {set cloud [SolidCloud $solids]}
        *createmark elems 1 "by comp id" $id
        foreach n [Nodes [hm_getmark elems 1]] {lappend cloud [XYZ nodes $n]}
        *createmark nodes 1 "by comp id" $id
        foreach n [hm_getmark nodes 1] {lappend cloud [XYZ nodes $n]}
        *createmark comps 1 $id
        set bb [hm_getboundingbox comps 1 3 0 0]
    }
    if {!$::Envelope::adaptOblique || $::Envelope::orientation eq "axis"} {
        set origin [lrange $bb 0 2]
        set max [lrange $bb 3 5]
        set dims {}
        foreach i {0 1 2} {lappend dims [expr {[lindex $max $i]-[lindex $origin $i]}]}
        foreach d $dims {if {$d <= 1e-9} {error "原生包络退化"}}
        set r [dict create angle 0.0 origin $origin dims $dims area [expr {[lindex $dims 0]*[lindex $dims 1]}]]
        set sampling "native axis-aligned bounding box"
    } else {
        set override auto
        if {$::Envelope::orientation eq "angle"} {set override $::Envelope::angle}
        set r [Bounds $cloud $override]
        set o [dict get $r origin]
        lset o 2 [lindex $bb 2]
        dict set r origin $o
        set d [dict get $r dims]
        lset d 2 [expr {[lindex $bb 5]-[lindex $bb 2]}]
        dict set r dims $d
        foreach v $d {if {$v <= 1e-9} {error "原生包络退化"}}
        set sampling "CAD vertices + 129 samples/edge; XY curved extrema not certified; native global Z"
    }
    dict set r target $target
    dict set r source [list $type $id]
    dict set r sampling $sampling
    return $r
}

proc ::Envelope::GlobalBounds {r} {
    set a [expr {[dict get $r angle]*acos(-1)/180.}]
    set c [expr {cos($a)}]; set s [expr {sin($a)}]
    set o [dict get $r origin]; set d [dict get $r dims]
    set low {Inf Inf Inf}; set high {-Inf -Inf -Inf}
    foreach x [list [lindex $o 0] [expr {[lindex $o 0]+[lindex $d 0]}]] {
        foreach y [list [lindex $o 1] [expr {[lindex $o 1]+[lindex $d 1]}]] {
            set p [list [expr {$c*$x-$s*$y}] [expr {$s*$x+$c*$y}] [lindex $o 2]]
            foreach i {0 1 2} {
                if {[lindex $p $i] < [lindex $low $i]} {lset low $i [lindex $p $i]}
                if {[lindex $p $i] > [lindex $high $i]} {lset high $i [lindex $p $i]}
            }
        }
    }
    lset low 2 [lindex $o 2]
    lset high 2 [expr {[lindex $o 2]+[lindex $d 2]}]
    return [concat $low $high]
}

proc ::Envelope::CheckJacobian {elems} {
    variable jacobian
    if {![llength $elems]} {error "未生成单元"}
    *createmark elems 1 {*}$elems
    set values [hm_getelemcheckvalues 1 3 jacobian]
    if {[llength $values] != 2*[llength $elems]} {error "Jacobian查询不完整"}
    set expected {}
    foreach e $elems {dict set expected $e 1}
    set minimum 1.; set checked {}
    foreach {e value} $values {
        if {![dict exists $expected $e] || [dict exists $checked $e]} {error "Jacobian ID不匹配"}
        dict set checked $e 1
        if {![string is double -strict $value] ||
            [catch {expr {abs($value) < Inf}} finite] || !$finite || $value < $jacobian} {
            error "单元$e Jacobian=$value无效或低于$jacobian"
        }
        set minimum [expr {min($minimum,$value)}]
    }
    return $minimum
}

proc ::Envelope::InspectSingle {elems r divisions} {
    variable minLayers
    if {![llength $elems]} {error "未生成单元"}
    lassign $divisions nx ny nz
    set expected [expr {$nx*$ny*$nz}]
    if {[llength $elems] != $expected} {error "结构化单元数量不符"}
    set nodeSet {}; set faceOwners {}; set configCount {}
    foreach e $elems {
        set config [hm_getvalue elems id=$e dataname=config]
        dict incr configCount $config
        set en [hm_getvalue elems id=$e dataname=nodes]
        if {$config != 208 || [llength $en] != 8 || [llength [lsort -unique $en]] != 8} {
            error "非完整hex8单元$e config=$config"
        }
        foreach n $en {dict set nodeSet $n 1}
        foreach f {{0 1 2 3} {4 5 6 7} {0 1 5 4} {1 2 6 5} {2 3 7 6} {3 0 4 7}} {
            set face {}
            foreach i $f {lappend face [lindex $en $i]}
            dict lappend faceOwners [lsort -integer $face] $e
        }
    }
    set nodes [dict keys $nodeSet]
    set expectedNodes [expr {($nx+1)*($ny+1)*($nz+1)}]
    if {[llength $nodes] != $expectedNodes} {error "结构化节点数量不符"}
    set dims [dict get $r dims]
    set tol [expr {max(1e-9,[lindex $dims 2]*1e-9)}]
    set angle [dict get $r angle]
    set a [expr {$angle*acos(-1)/180.}]
    set c [expr {cos($a)}]; set s [expr {sin($a)}]
    foreach axis {0 1 2} {
        set count [lindex $divisions $axis]
        set vals {}
        foreach n $nodes {
            lassign [XYZ nodes $n] x y z
            set local [list [expr {$c*$x+$s*$y}] [expr {-$s*$x+$c*$y}] $z]
            lappend vals [lindex $local $axis]
        }
        set unique {}
        foreach v [lsort -real $vals] {
            if {![llength $unique] || abs($v-[lindex $unique end]) > $tol} {lappend unique $v}
        }
        if {[llength $unique] != $count+1} {
            error "方向$axis层数不符：[llength $unique]-1，期望$count"
        }
    }
    set adj {}
    dict for {face owners} $faceOwners {
        if {[llength $owners] > 2} {error "非流形面$face owners=$owners"}
        if {[llength $owners] == 2} {
            lassign $owners a b
            dict lappend adj $a $b; dict lappend adj $b $a
        }
    }
    set seen {}; set queue [list [lindex $elems 0]]
    while {[llength $queue]} {
        set e [lindex $queue end]
        set queue [lrange $queue 0 end-1]
        if {[dict exists $seen $e]} {continue}
        dict set seen $e 1
        if {[dict exists $adj $e]} {set queue [concat $queue [dict get $adj $e]]}
    }
    if {[dict size $seen] != [llength $elems]} {error "生成网格不连通"}
    set minimum [CheckJacobian $elems]
    set thin [dict get $r thinAxis]
    set layers [lindex $divisions $thin]
    if {$layers < $minLayers} {error "层数$layers不足$minLayers"}
    return [dict create count [llength $elems] nodes [llength $nodes] configs $configCount \
                      layers $layers divisions $divisions jacobianMin $minimum \
                      connected 1 slabCounts {}]
}

proc ::Envelope::BuildOriented {r} {
    variable meshSize; variable minLayers
    ValidateConfig
    set dims [dict get $r dims]
    set thin 0
    foreach i {1 2} {
        if {[lindex $dims $i] < [lindex $dims $thin]} {set thin $i}
    }
    dict set r thinAxis $thin

    set divisions {}
    foreach d $dims {
        set n [expr {int(ceil($d/double($meshSize)))}]
        if {$n < $minLayers} {set n $minLayers}
        if {$n < 1} {set n 1}
        lappend divisions $n
    }
    lassign $divisions nx ny nz

    set targetId [dict get $r target]
    if {![hm_entityinfo exist comps $targetId -byid]} {error "目标组件不存在：$targetId"}
    set target [hm_getvalue comps id=$targetId dataname=name]
    set current [hm_info currentcomponent]
    if {$current eq "" || ![hm_entityinfo exist comps $current -byname]} {set current $target}

    set org [dict get $r origin]
    set angle [dict get $r angle]
    set a [expr {$angle*acos(-1)/180.}]
    set c [expr {cos($a)}]; set s [expr {sin($a)}]
    set elems {}; set result {}
    set code [catch {
        *currentcollector components $target
        set nodeMap {}
        for {set k 0} {$k <= $nz} {incr k} {
            set lz [expr {[lindex $org 2]+[lindex $dims 2]*$k/double($nz)}]
            for {set j 0} {$j <= $ny} {incr j} {
                set ly [expr {[lindex $org 1]+[lindex $dims 1]*$j/double($ny)}]
                for {set i 0} {$i <= $nx} {incr i} {
                    set lx [expr {[lindex $org 0]+[lindex $dims 0]*$i/double($nx)}]
                    set gx [expr {$c*$lx-$s*$ly}]
                    set gy [expr {$s*$lx+$c*$ly}]
                    *createnode $gx $gy $lz 0 0 0
                    dict set nodeMap [list $i $j $k] [hm_latestentityid nodes]
                }
            }
        }
        for {set k 0} {$k < $nz} {incr k} {
            for {set j 0} {$j < $ny} {incr j} {
                for {set i 0} {$i < $nx} {incr i} {
                    set ns [list \
                        [dict get $nodeMap [list $i $j $k]] \
                        [dict get $nodeMap [list [expr {$i+1}] $j $k]] \
                        [dict get $nodeMap [list [expr {$i+1}] [expr {$j+1}] $k]] \
                        [dict get $nodeMap [list $i [expr {$j+1}] $k]] \
                        [dict get $nodeMap [list $i $j [expr {$k+1}]]] \
                        [dict get $nodeMap [list [expr {$i+1}] $j [expr {$k+1}]]] \
                        [dict get $nodeMap [list [expr {$i+1}] [expr {$j+1}] [expr {$k+1}]]] \
                        [dict get $nodeMap [list $i [expr {$j+1}] [expr {$k+1}]]]]
                    *createlist nodes 1 {*}$ns
                    *createelement 208 1 1 0
                    lappend elems [hm_latestentityid elems]
                }
            }
        }
        *nodecleartempmark
        set report [InspectSingle $elems $r $divisions]
        dict set report globalBounds [GlobalBounds $r]
        dict set report status ok
        dict set report target [lindex [dict get $r source] 1]
        dict set report component $target
        dict set report bounds $r
        dict set report elements $elems
        set result $report
    } message options]
    set restoreCode [catch {*currentcollector components $current} restoreMessage]
    if {$code} {return -options $options $message}
    if {$restoreCode} {error "包络网格已生成，但恢复原当前组件失败：$restoreMessage"}
    return $result
}

