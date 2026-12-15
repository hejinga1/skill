# Ordered single-surface tria -> quad -> optimization; circular arcs need >=3 interior hard points.
namespace eval ::FPCmesh {

    variable ::FPCmesh::elemTypeQuad 4
    variable ::FPCmesh::elemTypeMixed 2
    variable ::FPCmesh::featureMode 7
    variable ::FPCmesh::quiet 0
    variable ::FPCmesh::verbose 0
    variable ::FPCmesh::issues {}
    variable ::FPCmesh::requestedSolids {}
    variable ::FPCmesh::failedSolids {}
    variable ::FPCmesh::varDefaults {
        meshSize       0.5
        meshMinSize    0.05
        jacobian       0.7
        angleQuadMax   135
        angleQuadMin   45
        angleTriaMax   120
        angleTriaMin   20
        thickLayers    1
        selectCompList {}
        geomSolids     {}
        sourcePlan     {}
        sourceQueue    {}
        workSourceQueue {}
        batchSurfaceStatus {}
    }
    variable ::FPCmesh::arrDefaults {
        geomThickness geomTopSurfs geomInnerLines geomElems geomHardPts geomHexes geomVolume geomQuality geomCircleArcs geomSurfaceElems geomSurfaceStatus
    }

    proc ::FPCmesh::InitVars {{force 0}} {
        foreach {nm dflt} $::FPCmesh::varDefaults {
            if {$force || ![info exists ::FPCmesh::$nm]} { set ::FPCmesh::$nm $dflt }
        }
        foreach nm $::FPCmesh::arrDefaults {
            if {$force || ![array exists ::FPCmesh::$nm]} {
                array unset ::FPCmesh::$nm
                array set ::FPCmesh::$nm {}
            }
        }
    }
    ::FPCmesh::InitVars
}


proc ::FPCmesh::Notify {msg} {
    if {$::FPCmesh::quiet} {
        ::FPCmesh::Log "note: [string map [list \n " "] $msg]"
        return
    }
    Message [::FPCmesh::TakeIssues $msg]
}


proc ::FPCmesh::Log {msg} {
    if {$::FPCmesh::verbose} { puts $msg }
}


proc ::FPCmesh::Warn {msg} {
    lappend ::FPCmesh::issues $msg
    if {$::FPCmesh::verbose} { puts $msg }
}

proc ::FPCmesh::TakeIssues {msg} {
    set n [llength $::FPCmesh::issues]
    if {$n == 0} { return $msg }
    append msg "\n\n有 $n 条需要注意："
    foreach item [lrange $::FPCmesh::issues 0 7] {
        append msg "\n· [string trim $item]"
    }
    if {$n > 8} {
        append msg "\n（只列了前 8 条；要看全部就 set ::FPCmesh::verbose 1 再重跑一遍，命令窗口里有）"
    }
    set ::FPCmesh::issues {}
    return $msg
}

proc ::FPCmesh::StatusBegin {{msg "正在划分网格中"}} {
    if {$::FPCmesh::quiet} { return }
    catch {*setoption block_messages=1}
    catch {hm_usermessage $msg}
    catch {update idletasks}
}

proc ::FPCmesh::StatusEnd {{msg ""}} {
    if {$::FPCmesh::quiet} { return }
    catch {*setoption block_messages=0}
    if {$msg ne ""} { catch {hm_usermessage $msg} }
    catch {update idletasks}
}


proc ::FPCmesh::RunStep {label body} {
    set ::FPCmesh::issues {}
    ::FPCmesh::StatusBegin
    set code [catch {uplevel #0 $body} res opts]
    ::FPCmesh::StatusEnd [expr {$code ? "$label 中断" : "$label 完成"}]
    if {$code} { return -options $opts $res }
    return $res
}


proc ::FPCmesh::ClearAll {} {
    ::FPCmesh::InitVars 1
    set ::FPCmesh::quiet 0
    set ::FPCmesh::issues {}
    ::FPCmesh::Log "note: 所有变量已恢复默认值（模型未改动）"
    Message "所有变量已清除"
}

proc CreateUserPanel {panelName} {
    catch {hm_exitpanel}
    catch {destroy .panelEmbeddedBetween}

    set f .panelEmbeddedBetween
    frame $f
    set bottomSubFrame [frame $f.bottom]
    pack $bottomSubFrame -side bottom -expand 1 -fill x -anchor se

    button $bottomSubFrame.cancelButton -text "返回" -font [list "微软雅黑" 8] -command hm_exitpanel -width 10
    button $bottomSubFrame.saveFile -text "保存hm文件" -width 15 -command {::FPCmesh::Savehm}
    button $bottomSubFrame.clearVars -text "清除所有变量" -width 15 -command {::FPCmesh::ClearAll}

    pack $bottomSubFrame.cancelButton -side right -anchor e -padx 3 -pady 1
    pack $bottomSubFrame.saveFile -side right -anchor e -padx 3 -pady 3
    pack $bottomSubFrame.clearVars -side right -anchor e -padx 3 -pady 3
    hm_framework addpanel $f $panelName
    hm_framework drawpanel $f
    return $f
}

proc ::FPCmesh::Savehm {} {
  set saveinfo [hm_info currentfile]
  if {[llength $saveinfo]==0} {
    set filename [tk_getSaveFile -defaultextension ".hm" -filetypes {{"Text Files" {.hm}} {"All Files" {*.*}}} -initialdir [pwd] -initialfile "filename.hm"]
    if {$filename != ""} { *writefile "$filename" 1 }
  } else {
    hm_answernext yes
    *writefile $saveinfo 1
  }
}

proc ::FPCmesh::SelectComp {} {
    *clearmark comps 1
    *createmarkpanel comps 1 "请选择部件"
    set compList [hm_getmark comps 1]
    if {[llength $compList]==0} {
        Message "选择的部件为空,请重新选择"
        return
    } else {
        set compNameList [list]
        foreach compItem $compList {
            set compName [hm_entityinfo name comps $compItem -byid]
            lappend compNameList $compName
        }
    }
    return $compNameList
}

# 从一批面里找上表面：取质心 Z 最高的面做种子，再用 "by face" 拿到整张逻辑面。
# HyperMesh 按特征角把相切相连的面归成一个 face，侧面与上表面成 90 度，不会被并进来。
# 结果跟 $surfList 求交：挡掉 "by face" 从相切共面的邻近几何（包括 tempfpc 里的备份副本）带出来的面
proc ::FPCmesh::TopFaceOfSurfs {surfList} {
	if {[llength $surfList] == 0} { return {} }

	set maxZ -1e300
	set topSeed {}
	foreach sid $surfList {
		*createmark surfaces 1 $sid
		set sbbox [hm_getboundingbox surfaces 1 0 0 0]
		set cz [expr {([lindex $sbbox 2] + [lindex $sbbox 5]) / 2.0}]
		if {$cz > $maxZ} {
			set maxZ $cz
			set topSeed $sid
		}
	}

	*clearmark surfs 1
	*createmark surfs 1 $topSeed
	*appendmark surfs 1 "by face"
	set faceSurfs [hm_getmark surfs 1]
	*clearmark surfs 1

	array set inList {}
	foreach sid $surfList { set inList($sid) 1 }
	set topSurfs {}
	foreach sid $faceSurfs {
		if {[info exists inList($sid)]} { lappend topSurfs $sid }
	}
	return $topSurfs
}

# 按 solid 找上表面。只能在 solid 还在的时候调；
# 几何清理那条路子已经把 solid 删了，直接调 TopFaceOfSurfs
proc ::FPCmesh::findTopSurfs {solidid} {
	*createmark surfaces 1 "by solids" $solidid
	set allSurfIds [hm_getmark surfaces 1]
	if {[llength $allSurfIds] == 0} {
		::FPCmesh::Warn "  skip: solid $solidid 没有面"
		return {}
	}

	set topSurfs [::FPCmesh::TopFaceOfSurfs $allSurfIds]
	if {[llength $topSurfs] == 0} {
		::FPCmesh::Warn "  skip: solid $solidid 上表面识别失败（「by face」没返回本 solid 内的面）"
	}
	return $topSurfs
}

# 取薄壁体料厚。hm_getgeometricthinsolidinfo 返回 {厚度 solidid} 对，形如 {1.25 1} {2.5 3}。
proc ::FPCmesh::SolidThickness {solidid} {
	*createmark solids 1 $solidid
	if {[catch {hm_getgeometricthinsolidinfo solids 1} details]} {
		::FPCmesh::Warn "  skip: solid $solidid 薄壁厚度识别失败: $details"
		return ""
	}
	foreach pair $details {
		lassign $pair thick sid
		if {$sid == $solidid} { return $thick }
	}
	return ""
}

proc ::FPCmesh::SurfaceBounds {sid} {
    *createmark surfs 2 $sid
    if {![catch {hm_getboundingbox surfs 2 0 0 0} bounds]} { return $bounds }
    set lines {}
    foreach loop [hm_getsurfaceedges $sid] { lappend lines {*}$loop }
    if {[llength $lines] == 0} { error "面 $sid 没有有效边界" }
    *createmark lines 2 {*}$lines
    set rc [catch {hm_getboundingbox lines 2 0 0 0} bounds options]
    *clearmark lines 2
    if {$rc} { return -options $options $bounds }
    return $bounds
}

# 在实体仍存在时取薄壁主/从面组,不按全局Z最高的窄侧面作为种子。
# 选择面积×料厚最接近实体体积的一组,避免各个折弯面只选到局部片面。
proc ::FPCmesh::ThinSourceSurfaces {solidid thickness} {
    *createmark solids 1 $solidid
    set details [hm_getgeometricthinsolidinfo solids 1 mode=advanced]
    set volume [hm_getvolumeofsolid solids $solidid]
    set best {}; set bestError 1e300; set bestZ -1e300
    foreach item $details {
        lassign $item estimate sid master slave side
        if {$sid != $solidid} { continue }
        foreach group [list $master $slave] {
            if {[llength $group] == 0} { continue }
            set area 0.0; set weightedZ 0.0
            foreach surf $group {
                set a [hm_getareaofsurface surfs $surf]
                set bounds [::FPCmesh::SurfaceBounds $surf]
                set area [expr {$area+$a}]
                set weightedZ [expr {$weightedZ+$a*([lindex $bounds 2]+[lindex $bounds 5])/2.0}]
            }
            if {$area <= 0 || $volume <= 0} { continue }
            set error [expr {abs($area*$thickness/$volume-1)}]
            set z [expr {$weightedZ/$area}]
            if {$error < $bestError-1e-6 || (abs($error-$bestError)<=1e-6 && $z>$bestZ)} {
                set best $group; set bestError $error; set bestZ $z
            }
        }
    }
    if {[llength $best] == 0} { error "实体 $solidid 未识别到薄壁主/从面组" }
    if {$bestError > 0.05} {
        error "实体 $solidid 主/从面面积×料厚与实体体积偏差[format %.2f [expr {$bestError*100}]]%,不按局部源面继续"
    }
    ::FPCmesh::Log "  主/从面组选择: [llength $best]张,面积×厚度体积误差[format %.3f [expr {$bestError*100}]]%"
    return $best
}

proc ::FPCmesh::ListDiff {a b} {
	set out {}
	foreach x $a {
		if {[lsearch -exact $b $x] < 0} { lappend out $x }
	}
	return $out
}

proc ::FPCmesh::ListCommon {a b} {
	array unset inB
	foreach x $b { set inB($x) 1 }
	set out {}
	array unset seen
	foreach x $a {
		if {[info exists inB($x)] && ![info exists seen($x)]} {
			set seen($x) 1
			lappend out $x
		}
	}
	return $out
}

# 一条边是否是直线段：弦长和曲线长相等就是直线
proc ::FPCmesh::IsLineStraight {line} {
	lassign [hm_getlinestartpoint $line] sx sy sz
	lassign [hm_getlineendpoint $line]   ex ey ez
	set chord [expr {sqrt(($ex-$sx)**2 + ($ey-$sy)**2 + ($ez-$sz)**2)}]
	return [expr {abs($chord - [hm_linelength $line]) < 0.001 ? 1 : 0}]
}

proc ::FPCmesh::ArcVectorSub {a b} {
    set out {}
    foreach x $a y $b { lappend out [expr {$x-$y}] }
    return $out
}

proc ::FPCmesh::ArcVectorDot {a b} {
    set out 0.0
    foreach x $a y $b { set out [expr {$out+$x*$y}] }
    return $out
}

proc ::FPCmesh::ArcVectorCross {a b} {
    lassign $a ax ay az
    lassign $b bx by bz
    return [list [expr {$ay*$bz-$az*$by}] [expr {$az*$bx-$ax*$bz}] [expr {$ax*$by-$ay*$bx}]]
}

proc ::FPCmesh::ArcVectorScale {a scale} {
    set out {}
    foreach x $a { lappend out [expr {$x*$scale}] }
    return $out
}

proc ::FPCmesh::SourceBoundaryLines {surfaces} {
    set lines {}
    foreach sid $surfaces {
        foreach loop [hm_getsurfaceedges $sid] { lappend lines {*}$loop }
    }
    return [lsort -unique -integer $lines]
}

# 33点检验空间共面/等半径/连续圆心角及实际弧长,不把椭圆、样条、直线
# 仅因弧长大于弦长就当作圆弧。允许圆弧以NURBS形式导入;精度不足不下结论。
# 返回原圆弧描述。加硬点会换线ID,描述必须在加点之前保存。
proc ::FPCmesh::CircularArcInfo {line} {
    set parameters {}
    for {set i 0} {$i<=32} {incr i} { lappend parameters [expr {$i/32.0}] }
    if {[catch {hm_getcoordinatesofpointsonline $line $parameters} points]
        || [llength $points]!=33} { return {} }
    set p0 [lindex $points 0]
    set maxDistance 0.0; set pa {}
    foreach p $points {
        set delta [::FPCmesh::ArcVectorSub $p $p0]
        set d2 [::FPCmesh::ArcVectorDot $delta $delta]
        if {$d2>$maxDistance} { set maxDistance $d2; set pa $delta }
    }
    if {$maxDistance<1e-16} { return {} }
    set scale [expr {sqrt($maxDistance)}]
    set bestCross 0.0; set pb {}; set cross {}
    foreach p $points {
        set delta [::FPCmesh::ArcVectorSub $p $p0]
        set n [::FPCmesh::ArcVectorCross $pa $delta]
        set n2 [::FPCmesh::ArcVectorDot $n $n]
        if {$n2>$bestCross} { set bestCross $n2; set pb $delta; set cross $n }
    }
    # 排除近直线/极浅曲率;以几何尺度归一,避免固定0.001误判短圆弧。
    if {$bestCross<1e-12*$maxDistance*$maxDistance} { return {} }
    set a2 [::FPCmesh::ArcVectorDot $pa $pa]
    set b2 [::FPCmesh::ArcVectorDot $pb $pb]
    set ca [::FPCmesh::ArcVectorScale [::FPCmesh::ArcVectorCross $pb $cross] $a2]
    set cb [::FPCmesh::ArcVectorScale [::FPCmesh::ArcVectorCross $cross $pa] $b2]
    set offset {}
    foreach a $ca b $cb { lappend offset [expr {($a+$b)/(2.0*$bestCross)}] }
    set center {}
    foreach x $p0 y $offset { lappend center [expr {$x+$y}] }
    set radius [expr {sqrt([::FPCmesh::ArcVectorDot $offset $offset])}]
    if {$radius<=1e-8} { return {} }
    set normal [::FPCmesh::ArcVectorScale $cross [expr {1.0/sqrt($bestCross)}]]
    set u [::FPCmesh::ArcVectorScale [::FPCmesh::ArcVectorSub $p0 $center] [expr {1.0/$radius}]]
    set v [::FPCmesh::ArcVectorCross $normal $u]
    set tolerance [expr {max(1e-8, $scale*1e-5)}]
    set angleTolerance [expr {max(1e-7,$tolerance/$radius)}]
    set previous 0.0; set sweep 0.0; set direction 0; set pi [expr {acos(-1)}]
    foreach point [lrange $points 1 end] {
        set delta [::FPCmesh::ArcVectorSub $point $center]
        set dist [expr {sqrt([::FPCmesh::ArcVectorDot $delta $delta])}]
        if {abs($dist-$radius)>$tolerance
            || abs([::FPCmesh::ArcVectorDot $delta $normal])>$tolerance} { return {} }
        set angle [expr {atan2([::FPCmesh::ArcVectorDot $delta $v], [::FPCmesh::ArcVectorDot $delta $u])}]
        set step [expr {$angle-$previous}]
        if {$step>$pi} { set step [expr {$step-2*$pi}] }
        if {$step<-$pi} { set step [expr {$step+2*$pi}] }
        if {abs($step)>$angleTolerance} {
            set sign [expr {$step>0 ? 1 : -1}]
            if {$direction!=0 && $direction!=$sign} { return {} }
            set direction $sign
        }
        set sweep [expr {$sweep+$step}]
        set previous $angle
    }
    if {abs($sweep)<1e-5 || abs($sweep)>2*$pi+$angleTolerance} { return {} }
    set length [hm_linelength $line]
    if {abs($length-$radius*abs($sweep))>max($tolerance*5,$length*1e-4)} { return {} }
    set closed [expr {abs(abs($sweep)-2*$pi)<1e-4}]
    return [dict create line $line center $center radius $radius normal $normal u $u v $v \
        sweep $sweep length $length closed $closed tolerance $tolerance minimumHardPoints 3 required 4]
}

# 原圆弧上的点归一位置[0,1],供识别换号后的子边及网格节点使用。
proc ::FPCmesh::ArcPointFraction {arc point} {
    set delta [::FPCmesh::ArcVectorSub $point [dict get $arc center]]
    set radius [dict get $arc radius]
    set tol [dict get $arc tolerance]
    if {abs([::FPCmesh::ArcVectorDot $delta [dict get $arc normal]])>$tol
        || abs(sqrt([::FPCmesh::ArcVectorDot $delta $delta])-$radius)>$tol} { return "" }
    set angle [expr {atan2([::FPCmesh::ArcVectorDot $delta [dict get $arc v]],
                          [::FPCmesh::ArcVectorDot $delta [dict get $arc u]])}]
    set sweep [dict get $arc sweep]
    if {$sweep<0} { set angle [expr {-$angle}] }
    set pi [expr {acos(-1)}]
    set eps [expr {max(1e-7,$tol/$radius)}]
    if {$angle<-$eps} { set angle [expr {$angle+2*$pi}] }
    if {$angle<0} { set angle 0.0 }
    if {$angle>abs($sweep)+$eps} { return "" }
    return [expr {min(1.0,$angle/abs($sweep))}]
}

proc ::FPCmesh::ArcChildLines {arc surfaces} {
    if {[dict exists $arc children] && [dict get $arc surfaces] eq $surfaces} {
        set cached [dict get $arc children]
        set valid [expr {[llength $cached]>0}]
        foreach line $cached {
            if {![hm_entityinfo exist lines $line]} { set valid 0; break }
        }
        if {$valid} { return $cached }
    }
    set children {}
    foreach line [::FPCmesh::SourceBoundaryLines $surfaces] {
        set params {0.0 0.25 0.5 0.75 1.0}
        set points [hm_getcoordinatesofpointsonline $line $params]
        set matches 1
        foreach point $points {
            if {[::FPCmesh::ArcPointFraction $arc $point] eq ""} { set matches 0; break }
        }
        if {$matches} { lappend children $line }
    }
    return $children
}

# 加硬点会拆几何边。按原圆弧内的子边端点位置去重计数,不把原弧两端
# 或重复几何边算作新增硬点;整圆的起始点同样不计入三个内部硬点。
proc ::FPCmesh::ArcHardPointCount {arc surfaces} {
    set fractions {}
    set eps [expr {max(1e-7,[dict get $arc tolerance]/[dict get $arc length])}]
    foreach line [::FPCmesh::ArcChildLines $arc $surfaces] {
        foreach point [list [hm_getlinestartpoint $line] [hm_getlineendpoint $line]] {
            set f [::FPCmesh::ArcPointFraction $arc $point]
            if {$f ne "" && $f>$eps && $f<1.0-$eps} { lappend fractions $f }
        }
    }
    set count 0; set previous -1.0
    foreach f [lsort -real $fractions] {
        if {$f-$previous>$eps} { incr count; set previous $f }
    }
    return $count
}

# 统计真正位于原圆弧上的网格边,不把弦中点或邻面内部节点当作弧上细分。
proc ::FPCmesh::CircularArcMeshSegments {arc surfaces edges} {
    set lines [::FPCmesh::ArcChildLines $arc $surfaces]
    if {[llength $lines]==0} { return 0 }
    set geometry [concat lines $lines]
    set vertices {}
    foreach line $lines {
        *createmark points 2 "by lines" $line
        lappend vertices {*}[hm_getmark points 2]
        foreach pid [hm_getverticesfromedge $line] { if {$pid>0} { lappend vertices $pid } }
    }
    if {[llength $vertices]} { lappend geometry points {*}[lsort -unique -integer $vertices] }
    set ordered {}
    foreach nid [hm_getgeometrynodes $geometry] {
        if {![dict exists $edges nodes $nid]} { continue }
        set fraction [::FPCmesh::ArcPointFraction $arc [hm_getvalue nodes id=$nid dataname=coordinates]]
        if {$fraction ne ""} { lappend ordered [list $fraction $nid] }
    }
    set ordered [lsort -real -index 0 $ordered]
    set count 0
    for {set i 1} {$i<[llength $ordered]} {incr i} {
        set key [lsort -integer [list [lindex $ordered [expr {$i-1}] 1] [lindex $ordered $i 1]]]
        if {[dict exists $edges $key]} { incr count }
    }
    if {[dict get $arc closed] && [llength $ordered]>2} {
        set key [lsort -integer [list [lindex $ordered 0 1] [lindex $ordered end 1]]]
        if {[dict exists $edges $key]} { incr count }
    }
    return $count
}

proc ::FPCmesh::CircularArcMeshEdges {elems} {
    set edges {}
    foreach eid $elems {
        set cfg [hm_getvalue elems id=$eid dataname=config]
        if {$cfg!=103 && $cfg!=104} { continue }
        set ns [hm_getvalue elems id=$eid dataname=nodes]
        set count [llength $ns]
        for {set i 0} {$i<$count} {incr i} {
            set a [lindex $ns $i]; set b [lindex $ns [expr {($i+1)%$count}]]
            if {$a==$b} { continue }
            set key [lsort -integer [list $a $b]]
            dict set edges $key 1
            dict set edges nodes $a 1
            dict set edges nodes $b 1
        }
    }
    return $edges
}

proc ::FPCmesh::CheckCircularArcs {solidid elems {surface ""}} {
    set failed {}
    if {![info exists ::FPCmesh::geomCircleArcs($solidid)]} { return $failed }
    if {[llength $::FPCmesh::geomCircleArcs($solidid)]==0} { return $failed }
    set edges [::FPCmesh::CircularArcMeshEdges $elems]
    set surfaces $::FPCmesh::geomTopSurfs($solidid)
    if {$surface ne ""} { set surfaces [list $surface] }
    foreach arc $::FPCmesh::geomCircleArcs($solidid) {
        if {$surface ne "" && [llength [::FPCmesh::ArcChildLines $arc $surfaces]]==0} { continue }
        set count [::FPCmesh::CircularArcMeshSegments $arc $surfaces $edges]
        if {$count<max(4,[dict get $arc required])
            || [::FPCmesh::ArcHardPointCount $arc $surfaces]<3} {
            lappend failed [list $arc $count]
        }
    }
    return $failed
}

# 加点后的曲线ID与第一次描述不同,更新子线缓存并检查每条原圆弧的实际分段。
proc ::FPCmesh::CacheCircularArcChildren {solidid} {
    set updated {}
    foreach arc $::FPCmesh::geomCircleArcs($solidid) {
        dict set arc minimumHardPoints 3
        dict set arc required [expr {max(4,[dict get $arc required])}]
        dict unset arc children
        dict set arc children [::FPCmesh::ArcChildLines $arc $::FPCmesh::geomTopSurfs($solidid)]
        dict set arc surfaces $::FPCmesh::geomTopSurfs($solidid)
        lappend updated $arc
    }
    set ::FPCmesh::geomCircleArcs($solidid) $updated
}

# 极短圆弧的中点会被全局几何/节点容差合并。只在本次加点/划分中缩小
# 容差,结束(含异常)后恢复用户原设置;网格最小长度验收门槛保持不变。
proc ::FPCmesh::WithCircularArcTolerance {body} {
    set cleanup [hm_getoption cleanup_tolerance]
    set node [hm_getoption node_tolerance]
    set local $cleanup
    foreach sid $::FPCmesh::geomSolids {
        if {![info exists ::FPCmesh::geomCircleArcs($sid)]} { continue }
        foreach arc $::FPCmesh::geomCircleArcs($sid) {
            set local [expr {min($local,max(1e-7,[dict get $arc length]/max(4,[dict get $arc required])/100.0))}]
        }
    }
    set rc [catch {
        if {$local<$cleanup} {
            *setoption cleanup_tolerance=$local
            set localNode [expr {min($node,$local/10.0)}]
            *setoption node_tolerance=$localNode
        }
        uplevel 1 $body
    } result options]
    *setoption node_tolerance=$node
    *setoption cleanup_tolerance=$cleanup
    if {$rc} { return -options $options $result }
    return $result
}

proc ::FPCmesh::EnsureCircularArcMesh {solidid exclude {surface ""}} {
    if {![info exists ::FPCmesh::geomCircleArcs($solidid)]} { return }
    if {$surface eq ""} {
        foreach sid $::FPCmesh::geomTopSurfs($solidid) {
            ::FPCmesh::EnsureCircularArcMesh $solidid $exclude $sid
        }
        return
    }
    for {set attempt 0} {$attempt<2} {incr attempt} {
        set elems [::FPCmesh::ListDiff [::FPCmesh::SurfaceElems $surface] $exclude]
        set failures [::FPCmesh::CheckCircularArcs $solidid $elems $surface]
        if {[llength $failures]==0} { return }
        if {$attempt==1} {
            set msg "solid $solidid 面$surface 仍有[llength $failures]条圆弧未满足3个硬点/4段网格约束"
            ::FPCmesh::Warn $msg
            error $msg
        }
        # 所有几何硬点在首次划分前已设置。只重划当前面读取原约束,
        # 不在优化期间拆公共边,避免要求已完成的邻面重新插入节点。
        ::FPCmesh::Warn "面$surface 圆弧硬点/网格约束未满足,仅重划当前面恢复已有几何约束"
        ::FPCmesh::RemeshSourceSurface $surface $::FPCmesh::elemTypeQuad
    }
}


proc ::FPCmesh::ValidateParams {} {
	foreach {var lo hi dflt} {
		meshSize      0.001 1000.0 0.5
		meshMinSize   0.001 1000.0 0.05
		jacobian      0.010 0.999  0.7
		angleQuadMax  91.0  179.0  135
		angleQuadMin  1.0   89.0   45
		angleTriaMax  61.0  179.0  120
		angleTriaMin  1.0   59.0   20
		thickLayers   1.0   100.0  1
	} {
		set v [set ::FPCmesh::$var]
		if {![string is double -strict $v] || $v < $lo || $v > $hi} {
			::FPCmesh::Warn "note: $var = \"$v\" 越界（合法范围 $lo ~ $hi），已退回默认值 $dflt"
			set ::FPCmesh::$var $dflt
		}
	}
	
	if {![string is integer -strict $::FPCmesh::thickLayers]} {
		::FPCmesh::Warn "note: 厚度方向层数必须是整数，已退回 1"
		set ::FPCmesh::thickLayers 1
	}

	if {$::FPCmesh::meshMinSize >= $::FPCmesh::meshSize} {
		set ::FPCmesh::meshMinSize [expr {$::FPCmesh::meshSize * 0.1}]
		::FPCmesh::Warn "note: 最小单元尺寸不小于网格尺寸，已改为 $::FPCmesh::meshMinSize"
	}
}

proc ::FPCmesh::CritCols {ideal gate dir c2 c3 c5} {

	set span [expr {abs($gate) > 1.0e-9 ? abs($gate) : 1.0}]
	if {$dir * ($gate - $ideal) <= 0} {
		set ideal [expr {$gate - $dir * $span * 0.5}]
	}
	set d [expr {$gate - $ideal}]
	set worst [expr {$ideal + $c5 * $d}]
	# 三角形最小角门槛正好取 20 时 worst 算出来是 0（60-1.5*40），0 和负数都不能进表
	if {$worst <= 0} { set worst [expr {$span * 0.5}] }
	return [list $ideal [expr {$ideal + $c2 * $d}] [expr {$ideal + $c3 * $d}] $gate $worst]
}

proc ::FPCmesh::SetQualityCriteria {} {
	::FPCmesh::ValidateParams

	set tc2 [expr {1.0 / 3.0}]
	set tc3 [expr {13.0 / 15.0}]
	set cLen  [::FPCmesh::CritCols $::FPCmesh::meshSize $::FPCmesh::meshMinSize -1 0.10 0.75 1.10]
	set cQMax [::FPCmesh::CritCols 90.0 $::FPCmesh::angleQuadMax  1 0.40 0.88 1.40]
	set cQMin [::FPCmesh::CritCols 90.0 $::FPCmesh::angleQuadMin -1 0.40 0.88 1.40]
	set cTMax [::FPCmesh::CritCols 60.0 $::FPCmesh::angleTriaMax  1 $tc2 $tc3 1.50]
	set cTMin [::FPCmesh::CritCols 60.0 $::FPCmesh::angleTriaMin -1 $tc2 $tc3 1.50]
	set cJac  [::FPCmesh::CritCols  1.0 $::FPCmesh::jacobian     -1 0.25 0.75 1.75]

	*createstringarray 16 " 0 penalty value              0.00    0.00    0.80    1.00   10.00" \
  [format "  1 min length        1 1.0%8.4f%8.4f%8.4f%8.4f%8.4f    1   59    0" {*}$cLen] \
  "  2 max length        0 1.0   0.250   4.200  10.130  20.000  39.750    1   39    1" \
  "  3 aspect ratio      0 1.0   1.000   2.000   4.400   5.000  10.000    1   41    2" \
  "  4 warpage           0 1.0   0.000   5.000  13.000  15.000  30.000    1   56    3" \
  [format "  5 max angle quad    1 1.0%8.3f%8.3f%8.3f%8.3f%8.3f    1   28    4" {*}$cQMax] \
  [format "  6 min angle quad    1 1.0%8.3f%8.3f%8.3f%8.3f%8.3f    1   61    5" {*}$cQMin] \
  [format "  7 max angle tria    1 1.0%8.3f%8.3f%8.3f%8.3f%8.3f    1   19    6" {*}$cTMax] \
  [format "  8 min angle tria    1 1.0%8.3f%8.3f%8.3f%8.3f%8.3f    1   22    7" {*}$cTMin] \
  "  9 skew              0 1.0   0.000  10.000  34.000  40.000  70.000    1   46    8" \
  [format " 10 jacobian          1 1.0%8.3f%8.3f%8.3f%8.3f%8.3f    0   57    9" {*}$cJac] \
  " 11 chordal dev       0 1.0   0.000   0.300   0.800   1.000   2.000    1   29   10" \
  " 12 taper             0 1.0   0.000   0.200   0.500   0.600   0.900    1   53   11" \
  " 13 % of trias        0 1.0   0.000   6.000  10.000  15.000  20.000    0    0   -1" \
  " 14 QI color legend            32      32       7       6       3           3   12" \
  "   Global_solver 1"
	*setqualitycriteria 1 16 0

	::FPCmesh::Log "note: 质量准则 fail 列已对齐验收门槛（ideal good warn fail worst）："
	foreach {nm c} [list 最小长度 $cLen 四边形最大角 $cQMax 四边形最小角 $cQMin \
		三角形最大角 $cTMax 三角形最小角 $cTMin 雅可比 $cJac] {
		set txt ""
		foreach v $c { append txt [format " %10.4f" $v] }
		::FPCmesh::Log "        $nm$txt"
	}
}

proc ::FPCmesh::BadJac {elems} {
	if {[llength $elems] == 0} { return {} }
	*createmark elements 1 {*}$elems
	*createmark elements 2
	*elementtestjacobian elements 1 $::FPCmesh::jacobian 2 2 0 "  2D Jacobian  "
	return [hm_getmark elements 2]
}

proc ::FPCmesh::meshTopSurfs {surfList solidid Fpccomp} {
    if {[llength $surfList] == 0} {
        Message "没有可划分的面"
        return
    }
    # 保留旧入口签名,统一使用完整源面识别及逐面流程。
    return [expr {[::FPCmesh::AutoSteps [list $solidid]] eq ""}]
}

# ---------------- 手动网格划分：分步入口 ----------------

proc ::FPCmesh::FindInnerLines {surfList} {
	if {[llength $surfList] < 2} { return {} }

	array set inSet {}
	foreach sid $surfList { set inSet($sid) 1 }

	# hm_getsurfaceedges 返回的是「环」的列表，逐环遍历，带内环(孔)的面也不漏
	set cand {}
	foreach sid $surfList {
		foreach loop [hm_getsurfaceedges $sid] {
			lappend cand {*}$loop
		}
	}

	set inner {}
	foreach line [lsort -unique -integer $cand] {
		set adjSurfs [hm_getsurfacesfromedge $line]
		# 只看两面共边：1 个是自由边，3 个以上是非流形，都不算面-面连接线
		if {[llength $adjSurfs] != 2} { continue }
		lassign $adjSurfs s1 s2
		if {$s1 == $s2} { continue }
		if {[info exists inSet($s1)] && [info exists inSet($s2)]} {
			lappend inner [list $line $s1 $s2]
		}
	}
	return $inner
}

# 几何清理：原组件全程不动。每个 solid 复制一份到临时组件 tempfpc，
proc ::FPCmesh::GeomClean {} {
	*clearmark solids 1
	*createmarkpanel solids 1 "请选择需要几何清理的FPC实体"
	set solidList [hm_getmark solids 1]
	*clearmark solids 1
	if {[llength $solidList] == 0} {
		::FPCmesh::Notify "未选择实体，请重新选择"
		return 0
	}

	return [::FPCmesh::RunStep "几何清理" [list ::FPCmesh::GeomCleanSolids $solidList]]
}

# 几何清理的干活部分：实体列表由外面给，不弹选择框。
# 「FPC网格生成」一键流程直接调它，实体是从选中的组件里现取的
proc ::FPCmesh::GeomCleanSolids {solidList} {
	if {[llength $solidList] == 0} {
		::FPCmesh::Notify "未选择实体，请重新选择"
		return 0
	}

	array unset ::FPCmesh::geomThickness
	array unset ::FPCmesh::geomTopSurfs
	array unset ::FPCmesh::geomInnerLines
	array unset ::FPCmesh::geomElems
	array unset ::FPCmesh::geomHardPts
	array unset ::FPCmesh::geomCircleArcs
	array unset ::FPCmesh::geomSurfaceElems
	array unset ::FPCmesh::geomSurfaceStatus
	set ::FPCmesh::workSourceQueue {}
	set ::FPCmesh::geomSolids {}
	set ::FPCmesh::requestedSolids $solidList
	set ::FPCmesh::failedSolids {}
	array unset ::FPCmesh::geomVolume
	array unset ::FPCmesh::geomQuality

	if {[catch {hm_getvalue comps name="tempfpc" dataname=id}]} {
		*createentity comps includeid=0 name=tempfpc
	} else {
		*createmark solids 1 "by comp" "tempfpc"
		if {[llength [hm_getmark solids 1]] > 0} { *deletesolidswithelems 1 1 1 }
		*createmark surfaces 1 "by comp" "tempfpc"
		if {[llength [hm_getmark surfaces 1]] > 0} { *deletemark surfaces 1 }
		::FPCmesh::Log "note: 已清空 tempfpc 里上一轮的残留几何"
	}

	foreach solidid $solidList {
		::FPCmesh::Log "==== solid $solidid ===="

		# 1) 料厚从原实体取，原实体全程不动
		set thickness [::FPCmesh::SolidThickness $solidid]
		if {$thickness eq ""} {
			::FPCmesh::Warn "  skip: solid $solidid 未识别为薄壁体，取不到料厚，已跳过"
			lappend ::FPCmesh::failedSolids $solidid
			continue
		}
		::FPCmesh::Log "  料厚 $thickness"

		# 2) 复制一份进 tempfpc。用前后差集认出新副本，
		#    同一轮里 tempfpc 已经有其他 solid 也不会认错
		*createmark solids 1 "by comp" "tempfpc"
		set solidsBefore [hm_getmark solids 1]
		*createmark solids 1 $solidid
		*copymark solids 1 "tempfpc"
		*createmark solids 1 "by comp" "tempfpc"
		set newSolids [::FPCmesh::ListDiff [hm_getmark solids 1] $solidsBefore]
		if {[llength $newSolids] != 1} {
			::FPCmesh::Warn "  skip: solid $solidid 复制到 tempfpc 后认不出唯一的新实体，拿到 [llength $newSolids] 个，已跳过"
			continue
		}
		set tempSolid [lindex $newSolids 0]
		::FPCmesh::Log "  tempfpc 里的副本 solid $tempSolid"

		# 3) 面的 id 必须在删实体之前拿：solid 一删，"by solids" 就查不到了
		*createmark surfaces 1 "by solids" $tempSolid
		set allSurfs [hm_getmark surfaces 1]

		# 4) 先从完整副本实体识别源面,删除实体后薄壁识别已无法查询。
		if {[catch {::FPCmesh::ThinSourceSurfaces $tempSolid $thickness} topSurfs]} {
			::FPCmesh::Warn "  skip: solid $solidid 源面组识别失败: $topSurfs"
			lappend ::FPCmesh::failedSolids $solidid
			continue
		}
		set ::FPCmesh::geomVolume($solidid) [hm_getvolumeofsolid solids $solidid]
		# 只删副本的实体，留下它的面
		*createmark solids 1 $tempSolid
		*deletesolidswithelems 1 1 1

		# 5) topSurfs来自实体主/从面组,不再调用全局Z最高面扩展。
		if {[llength $topSurfs] == 0} {
			::FPCmesh::Warn "  skip: solid $solidid 上表面识别失败，已跳过"
			continue
		}

		# 6) 副本只留上表面，侧面和下表面全删。只删这个副本自己的面，
		#    不用 "by comp"：同一轮里前面几个 solid 已经留在 tempfpc 的上表面不能被牽连
		set dropSurfs [::FPCmesh::ListDiff $allSurfs $topSurfs]
		if {[llength $dropSurfs] > 0} {
			*createmark surfaces 1 {*}$dropSurfs
			*deletemark surfaces 1
			::FPCmesh::Log "  已删除副本的非上表面 [llength $dropSurfs] 个"
		}

		# 7) 在剩下的上表面里找内部连接线
		set innerLines [::FPCmesh::FindInnerLines $topSurfs]

		set ::FPCmesh::geomThickness($solidid)  $thickness
		set ::FPCmesh::geomTopSurfs($solidid)   $topSurfs
		set ::FPCmesh::geomInnerLines($solidid) $innerLines
		set circleArcs {}
		foreach line [::FPCmesh::SourceBoundaryLines $topSurfs] {
			set arc [::FPCmesh::CircularArcInfo $line]
			if {[dict size $arc]} { lappend circleArcs $arc }
		}
		set ::FPCmesh::geomCircleArcs($solidid) $circleArcs
		lappend ::FPCmesh::geomSolids $solidid

		::FPCmesh::Log "  上表面 [llength $topSurfs] 个: $topSurfs"
		::FPCmesh::Log "  内部连接线 [llength $innerLines] 条"
		foreach item $innerLines {
			lassign $item line s1 s2
			::FPCmesh::Log [format "    line %-8s surf %-6s %-6s len=%-9.4g %s" \
				$line $s1 $s2 [hm_linelength $line] \
				[expr {[::FPCmesh::IsLineStraight $line] ? "直线" : "曲线"}]]
		}
	}

	set nOk [llength $::FPCmesh::geomSolids]
	::FPCmesh::Log "==== 汇总: 完成 $nOk / [llength $solidList] 个 solid ===="
	::FPCmesh::Notify "几何清理完成 $nOk / [llength $solidList] 个实体"
	return [expr {$nOk > 0 ? 1 : 0}]
}

# 增加硬点：连接线保留尺寸规则,所有圆弧至少三个内部硬点、四段网格。
# 硬点把网格节点钉在连接线上，两侧面的网格在这条线上就对齐了。
# 必须在面网格划分之前做：*defaultremeshsurf 是划分时才读硬点的
proc ::FPCmesh::AddHardPoints {} {
    return [::FPCmesh::WithCircularArcTolerance {::FPCmesh::AddHardPointsWork}]
}

proc ::FPCmesh::AddHardPointsWork {} {
	if {[llength $::FPCmesh::geomSolids] == 0} {
		::FPCmesh::Notify "还没做几何清理，请先点「几何清理」"
		return 0
	}
	if {![::FPCmesh::WorkCompReady]} { return 0 }
	if {$::FPCmesh::meshSize <= 0} {
		::FPCmesh::Notify "网格尺寸必须大于 0"
		return 0
	}

	set nOk 0
	foreach solidid $::FPCmesh::geomSolids {
		::FPCmesh::Log "==== solid $solidid ===="

		# 几何加点会拆边换ID;同一清理工作区不重复加点,防止子圆弧不断细分。
		if {[info exists ::FPCmesh::geomHardPts($solidid)]} {
			set satisfied 1; set arcs {}
			foreach arc $::FPCmesh::geomCircleArcs($solidid) {
				dict set arc minimumHardPoints 3
				dict set arc required [expr {max(4,[dict get $arc required])}]
				if {[::FPCmesh::ArcHardPointCount $arc $::FPCmesh::geomTopSurfs($solidid)]<3} { set satisfied 0 }
				lappend arcs $arc
			}
			set ::FPCmesh::geomCircleArcs($solidid) $arcs
			if {$satisfied} {
				::FPCmesh::Log "  solid $solidid 已满足硬点约束,跳过重复操作"
				incr nOk
				continue
			}
			::FPCmesh::Log "  solid $solidid 只补足旧圆弧硬点,不重复处理已拆分的连接线"
		}

		set innerLines {}
		if {![info exists ::FPCmesh::geomHardPts($solidid)]} { set innerLines $::FPCmesh::geomInnerLines($solidid) }

		set total 0
		set nLine 0
		array set circularIds {}
		foreach arc $::FPCmesh::geomCircleArcs($solidid) { set circularIds([dict get $arc line]) 1 }
		foreach item $innerLines {
			set line [lindex $item 0]
			set len [hm_linelength $line]
			# 向下取整。除法有浮点误差（2.4 / 0.8 会算成 2.9999999996），
			# 加个 1e-9 兜一下，免得整数商被砍掉一个点
			set num [expr {int(floor($len / $::FPCmesh::meshSize + 1e-9))}]
			# 此时原线尚未拆分,内部连接圆弧至少增加三个等弧长硬点。
			if {[info exists circularIds($line)]} { set num [expr {max(3,$num)}] }
			if {$num <= 0} {
				::FPCmesh::Log [format "    line %-8s len=%-9.4g 不加点" $line $len]
				continue
			}
			*createmark lines 1 $line
			if {[catch {*edgesmarkaddpoints 1 $num} err]} {
				*clearmark lines 1
				::FPCmesh::Warn [format "    warn: solid %s line %s len=%-9.4g 加点失败: %s" $solidid $line $len $err]
				continue
			}
			*clearmark lines 1
			incr total $num
			incr nLine
			::FPCmesh::Log [format "    line %-8s len=%-9.4g 加 %d 点" $line $len $num]
		}
		array unset circularIds
		# 外轮廓/孔边也必须处理;内部线加点已拆出的子圆弧不再各自重复加密。
		foreach arc $::FPCmesh::geomCircleArcs($solidid) {
			set children [::FPCmesh::ArcChildLines $arc $::FPCmesh::geomTopSurfs($solidid)]
			set target [expr {max(4,[dict get $arc required],int(ceil([dict get $arc length]/$::FPCmesh::meshSize-1e-9)))}]
			set hardPoints [::FPCmesh::ArcHardPointCount $arc $::FPCmesh::geomTopSurfs($solidid)]
			set remaining [expr {max($target-[llength $children],3-$hardPoints)}]
			if {$remaining<=0} { continue }
			if {[llength $children]==0} { error "圆弧[dict get $arc line]加点后未找到对应子边" }
			# 优先细分最长子边,保持圆弧密度均匀;一条未分段圆弧只需调用一次。
			set longest [lindex $children 0]; set maxLength 0.0
			foreach child $children {
				set length [hm_linelength $child]
				if {$length>$maxLength} { set longest $child; set maxLength $length }
			}
			*createmark lines 1 $longest
			*edgesmarkaddpoints 1 $remaining
			*clearmark lines 1
			incr total $remaining
			incr nLine
			::FPCmesh::Log "  圆弧[dict get $arc line]: 补$remaining 个硬点,至少$target 段"
		}
		::FPCmesh::CacheCircularArcChildren $solidid
		foreach arc $::FPCmesh::geomCircleArcs($solidid) {
			set count [::FPCmesh::ArcHardPointCount $arc $::FPCmesh::geomTopSurfs($solidid)]
			if {$count<3} { error "圆弧[dict get $arc line]只有$count 个内部硬点,至少需要3个" }
		}

		if {[info exists ::FPCmesh::geomHardPts($solidid)]} {
			incr ::FPCmesh::geomHardPts($solidid) $total
		} else {
			set ::FPCmesh::geomHardPts($solidid) $total
		}
		incr nOk
		::FPCmesh::Log "  [llength $innerLines] 条线，$nLine 条加了点，本次共 $total 个硬点"
	}

	::FPCmesh::Log "==== 汇总: 硬点完成 $nOk / [llength $::FPCmesh::geomSolids] 个 solid ===="
	::FPCmesh::Notify "增加硬点完成 $nOk / [llength $::FPCmesh::geomSolids] 个实体"
	return [expr {$nOk > 0 ? 1 : 0}]
}

# compName 里除 exclude 之外的单元。重划会换 id，所以每次重新取，不缓存
proc ::FPCmesh::CompElemsExcept {compName exclude} {
	*createmark elements 1 "by comp" $compName
	set all [hm_getmark elements 1]
	*clearmark elements 1
	return [::FPCmesh::ListDiff $all $exclude]
}

# 删掉一个临时组件，连里面剩下的单元和几何一起。组件本来就不在就什么都不做，返回 0。
# 单元先单独删：组件一删里面的东西都跟着走，先删单元是为了在命令窗口留个数，
#   而且删 2D 单元不会动节点，搬走的体单元照样挂在那些节点上
# 删的可能正是当前 collector，树里有先例（本文件 336 / 397 行那一对），能删
proc ::FPCmesh::DropComp {name} {
	if {[catch {hm_getvalue comps name="$name" dataname=id}]} { return 0 }
	set left [::FPCmesh::CompElemsExcept $name {}]
	if {[llength $left] > 0} {
		*createmark elements 1 {*}$left
		*deletemark elements 1
		::FPCmesh::Log "  $name 里剩的 [llength $left] 个单元已删掉"
	}
	*createmark components 1 $name
	*deletemark components 1
	::FPCmesh::Log "  临时组件 $name 已删掉"
	return 1
}

# 工作区还在不在。「体网格生成」把所有实体都做成之后会把 tempfpc 连几何副本一起删掉，
# 之后再点前面几步，得从「几何清理」重来（那一步会重新复制一份几何进去）
proc ::FPCmesh::WorkCompReady {} {
	if {![catch {hm_getvalue comps name="tempfpc" dataname=id}]} { return 1 }
	::FPCmesh::Notify "工作区 tempfpc 已经清理掉了（体网格生成完会连几何副本一起删）\n请重新点「几何清理」"
	return 0
}

# 网格质量检查，三项：雅可比 / 最小单元长度 / 角度。
# 返回 6 个单元列表：{雅可比不合格} {长度过短}
#   {四边形最大角超限} {四边形最小角超限} {三角形最大角超限} {三角形最小角超限}
# 门槛：jacobian(面板「雅可比」) / meshMinSize(面板「最小单元尺寸」) /
#   四边形 angleQuadMax,Min(135,45) / 三角形 angleTriaMax,Min(120,20)
# *elementtestinterangle 的参数：value 后面那个 0=四边形 1=三角形，再往后是 out mark，
#   第 6 个 0=最大角 1=最小角。四边形两行参 PCB.tcl 的 TestMeshQuality，三角形两行由用户给出
# 长度用 hm_getelemcheckelems：dim=2 配 length 判据参 Tetmesh.tcl:2156，
#   below 方向参 Tetmesh.tcl:2870；两者拼起来这个写法树里没有一模一样的先例
# 质量准则表（SetQualityCriteria）的 fail 列已经由下面这几个门槛现算，
#   优化目标和验收标准恒等，不会出现「优化器认为够了、验收还是不过」而白跑 20 轮
proc ::FPCmesh::TestQuality {elems} {
	if {[llength $elems] == 0} { return [list {} {} {} {} {} {}] }

	*createmark elements 1 {*}$elems
	*createmark elements 2
	*elementtestjacobian elements 1 $::FPCmesh::jacobian 2 2 0 "  2D Jacobian  "
	set badJac [hm_getmark elements 2]

	# 最小单元长度。hm_getelemcheckelems 直接返回不合格的单元，不用 out mark
	*createmark elements 1 {*}$elems
	set badLen [hm_getelemcheckelems 1 2 length below $::FPCmesh::meshMinSize]

	*createmark elements 1 {*}$elems
	*createmark elements 2
	*elementtestinterangle elements 1 $::FPCmesh::angleQuadMax 0 2 0 2 0 "  2D Quad Max Angle  "
	set badQuadMax [hm_getmark elements 2]

	*createmark elements 1 {*}$elems
	*createmark elements 2
	*elementtestinterangle elements 1 $::FPCmesh::angleQuadMin 0 2 1 2 0 "  2D Quad Min Angle  "
	set badQuadMin [hm_getmark elements 2]

	*createmark elements 1 {*}$elems
	*createmark elements 2
	*elementtestinterangle elements 1 $::FPCmesh::angleTriaMax 1 2 0 2 0 "  2D Tria Max Angle  "
	set badTriaMax [hm_getmark elements 2]

	*createmark elements 1 {*}$elems
	*createmark elements 2
	*elementtestinterangle elements 1 $::FPCmesh::angleTriaMin 1 2 1 2 0 "  2D Tria Min Angle  "
	set badTriaMin [hm_getmark elements 2]

	return [list $badJac $badLen $badQuadMax $badQuadMin $badTriaMax $badTriaMin]
}

# 贴在几何面 sid 上的 2D 单元。房内先例：Glassmesh.tcl:2415 ::Glassmesh::elemsOnSurf
# 用 mark 2 取完就清，不占 mark 1（修复区一直在 mark 1 上）
proc ::FPCmesh::ElemsOnSurf {sid} {
	if {[catch {*createmark elements 2 "by surface" $sid} err]} {
		::FPCmesh::Warn "      note: 面 $sid 取单元失败（$err），当作没单元"
		return {}
	}
	set out [hm_getmark elements 2]
	*clearmark elements 2
	return $out
}

# 各项检查的并集，按 elems 的顺序去重，顺序稳定
proc ::FPCmesh::BadUnion {elems det} {
	array unset inBad
	foreach lst $det {
		foreach id $lst { set inBad($id) 1 }
	}
	set out {}
	foreach id $elems {
		if {[info exists inBad($id)]} { lappend out $id }
	}
	return $out
}

# 每面单独记账。几何关联可补回人工重划单元,但其他源面已记账单元永不纳入。
# 重划后失去几何关联的单元通过当前面的生成差集继续归属,没有全工作区兜底批次。
proc ::FPCmesh::SurfaceElems {surface} {
    set live [::FPCmesh::CompElemsExcept tempfpc {}]
    set recorded {}
    if {[info exists ::FPCmesh::geomSurfaceElems($surface)]} {
        set recorded $::FPCmesh::geomSurfaceElems($surface)
    }
    set foreign {}
    foreach sid [array names ::FPCmesh::geomSurfaceElems] {
        if {$sid!=$surface} { lappend foreign {*}$::FPCmesh::geomSurfaceElems($sid) }
    }
    set candidates [lsort -unique -integer [concat $recorded [::FPCmesh::ElemsOnSurf $surface]]]
    set candidates [::FPCmesh::ListDiff [::FPCmesh::ListCommon $candidates $live] $foreign]
    set out {}
    foreach eid $candidates {
        set cfg [hm_getvalue elems id=$eid dataname=config]
        if {$cfg==103 || $cfg==104} { lappend out $eid }
    }
    return $out
}

proc ::FPCmesh::RecordSurfaceRemesh {surface before old} {
    set after [::FPCmesh::CompElemsExcept tempfpc {}]
    set protected [::FPCmesh::ListDiff $before $old]
    if {[llength [::FPCmesh::ListDiff $protected $after]]} {
        error "面$surface 重划修改了其他源面的单元,停止当前面处理"
    }
    set owned [concat [::FPCmesh::ListCommon $old $after] [::FPCmesh::ListDiff $after $before]]
    set ::FPCmesh::geomSurfaceElems($surface) [lsort -unique -integer $owned]
}

proc ::FPCmesh::SurfaceElementTypes {elems} {
    set trias 0; set quads 0; set other 0
    foreach eid $elems {
        switch [hm_getvalue elems id=$eid dataname=config] {
            103 { incr trias }
            104 { incr quads }
            default { incr other }
        }
    }
    return [list $trias $quads $other]
}

proc ::FPCmesh::RemeshSourceSurface {surface elemType} {
    set before [::FPCmesh::CompElemsExcept tempfpc {}]
    set old [::FPCmesh::SurfaceElems $surface]
    *currentcollector components tempfpc
    *createmark surfaces 1 $surface
    # previous_settings=2保留公共边连接,不用会扩选邻面的模式3。
    set rc [catch {
        *defaultremeshsurf 1 $::FPCmesh::meshSize $elemType $elemType 2 0 1 1 1 0 0 0 0
    } result options]
    ::FPCmesh::RecordSurfaceRemesh $surface $before $old
    if {$rc} { return -options $options $result }
    return [::FPCmesh::SurfaceElems $surface]
}

# 白名单必须在种子和每一轮邻接搜索时应用,不能先穿过邻面再最后过滤。
proc ::FPCmesh::ExpandSurfacePatch {seeds allowed} {
    array set inAllowed {}
    foreach id $allowed { set inAllowed($id) 1 }
    set patch [::FPCmesh::ListCommon $seeds $allowed]
    if {[llength $patch]==0} { return {} }
    array set inPatch {}
    foreach id $patch { set inPatch($id) 1 }
    set rings 0; set rejected 0
    for {set ring 0} {$ring<5} {incr ring} {
        *createmark elements 1 {*}$patch
        *findmark elements 1 1 0 elements 0 2
        set newIds {}
        foreach id [hm_getmark elements 2] {
            if {![info exists inAllowed($id)]} { incr rejected; continue }
            if {![info exists inPatch($id)]} { set inPatch($id) 1; lappend newIds $id }
        }
        incr rings
        if {[llength $newIds]==0} { break }
        lappend patch {*}$newIds
    }
    ::FPCmesh::Log "PATCH_EXPAND rings=$rings allowed=[llength $allowed] rejected=$rejected patch=[llength $patch]"
    return $patch
}

# 一批修复区：以 seeds 为种子沿共节点逐圈外拓 5 圈，然后重划这一批。
# 外拓只在 allowed 白名单里进行：既挡掉别的 solid（重划会把人家已经记进 geomElems
# 的单元换成新 id，前面那个 solid 的账就废了），也挡掉隔壁几何面 —— AddHardPoints
# 特意让相邻面在公共边上节点对齐，那排节点一被重划换掉，硬点就白加了。
# 逐面流程指定纯四边形;surface用于重划后的单元归属更新。
# 返回实际重划的修复区单元列表。
# 调用前必须已经 SetQualityCriteria（*optimized_elements_remesh2 要读准则），
# 且目标单元必须处于显示状态（*findmark 只搜显示中的实体）
proc ::FPCmesh::RemeshPatch {seeds allowed {elemType ""} {surface ""}} {
	if {$elemType eq ""} { set elemType $::FPCmesh::elemTypeQuad }
	set before [::FPCmesh::CompElemsExcept tempfpc {}]
	set patch [::FPCmesh::ExpandSurfacePatch $seeds $allowed]
	if {[llength $patch]==0} { return {} }
	# mark 1 必须在这儿现建：HyperMesh 用完一个 mark 就把它清了，上面每调一次
	# *findmark 都会把 mark 1 用掉。外拓提前收敛时走的是 break，循环末尾那次
	# createmark 不执行 —— 那样喂给重划的就是个空 mark，报错正好是「0 0」
	*createmark elements 1 {*}$patch
	# 弯角特征要保住：重划前把特征边模式切到 featureMode（7 = 用关联面的边）。
	# 壳单元本来就是从几何面划出来的、带着面关联，修复区又已经过滤到单张面上，
	# 所以只有那张面的边和折弯处会被钉住，面内部不会凭角度乱加约束。
	# 这是全局状态：重划成没成都得还原（PCB.tcl 1449-1452 也是用完还原成 0），
	# 不然留给后面的脚本，而且下一轮就不知道自己拿到的是哪个模式
	*setusefeatures $::FPCmesh::featureMode
	set rc [catch {
		*optimized_elements_remesh2 1 "dummy" $::FPCmesh::meshSize $elemType 30 30 1 0 0
	} err opts]
	*setusefeatures 0
	if {$surface ne ""} { ::FPCmesh::RecordSurfaceRemesh $surface $before $allowed }
	if {$rc} { return -options $opts $err }
	return $patch
}


proc ::FPCmesh::FixMeshQuality {compName exclude {surfList {}} {elemType ""}} {
    if {[llength $surfList]!=1} { error "质量优化必须指定唯一当前源面" }
    if {$elemType eq ""} { set elemType $::FPCmesh::elemTypeQuad }
    set surface [lindex $surfList 0]
    for {set iter 0} {$iter<=20} {incr iter} {
        set allowed [::FPCmesh::ListDiff [::FPCmesh::SurfaceElems $surface] $exclude]
        if {[llength $allowed]==0} { error "面$surface 优化过程中丢失网格" }
        set det [::FPCmesh::TestQuality $allowed]
        set bad [::FPCmesh::BadUnion $allowed $det]
        if {[llength $bad]==0 || $iter==20} { return $bad }
        ::FPCmesh::Log "SURFACE_OPTIMIZE surface=$surface iteration=[expr {$iter+1}] bad=[llength $bad]"
        ::FPCmesh::RemeshPatch $bad $allowed $elemType $surface
    }
}

# 单张源面一次完成三个阶段,不能在所有面初划后再统一优化。
proc ::FPCmesh::MeshOneSourceSurface {solid surface} {
    set ::FPCmesh::geomSurfaceStatus($surface) [dict create state running stage tria trias 0 quads 0 bad 0]
    ::FPCmesh::Log "SURFACE_BEGIN solid=$solid surface=$surface"
    set trias [::FPCmesh::RemeshSourceSurface $surface 0]
    lassign [::FPCmesh::SurfaceElementTypes $trias] nt nq no
    dict set ::FPCmesh::geomSurfaceStatus($surface) trias $nt
    if {$nt==0 || $nq || $no} { error "面$surface 三角形初划未生成完整三角形网格" }
    ::FPCmesh::Log "SURFACE_TRIA solid=$solid surface=$surface elements=$nt"

    dict set ::FPCmesh::geomSurfaceStatus($surface) stage quad
    set quads [::FPCmesh::RemeshSourceSurface $surface $::FPCmesh::elemTypeQuad]
    lassign [::FPCmesh::SurfaceElementTypes $quads] nt nq no
    dict set ::FPCmesh::geomSurfaceStatus($surface) quads $nq
    if {$nq==0 || $nt || $no} { error "面$surface 四边形重划未完成: quad=$nq tria=$nt other=$no" }
    ::FPCmesh::Log "SURFACE_QUAD solid=$solid surface=$surface elements=$nq"
    ::FPCmesh::EnsureCircularArcMesh $solid {} $surface

    dict set ::FPCmesh::geomSurfaceStatus($surface) stage optimize
    ::FPCmesh::FixMeshQuality tempfpc {} [list $surface] $::FPCmesh::elemTypeQuad
    ::FPCmesh::EnsureCircularArcMesh $solid {} $surface
    set elems [::FPCmesh::SurfaceElems $surface]
    lassign [::FPCmesh::SurfaceElementTypes $elems] nt nq no
    if {$nq==0 || $nt || $no} { error "面$surface 优化结果不是完整纯四边形网格" }
    set bad [::FPCmesh::BadUnion $elems [::FPCmesh::TestQuality $elems]]
    set state [expr {[llength $bad] ? "quality_failed" : "complete"}]
    set ::FPCmesh::geomSurfaceStatus($surface) [dict replace $::FPCmesh::geomSurfaceStatus($surface) \
        state $state stage finished quads $nq bad [llength $bad]]
    if {[llength $bad]} { ::FPCmesh::Warn "面$surface 四边形优化后仍有[llength $bad]个质量不合格单元" }
    ::FPCmesh::Log "SURFACE_END solid=$solid surface=$surface state=$state quads=$nq bad=[llength $bad]"
    return $elems
}

# 源面队列先建立完成,按实体顺序和源面ID升序逐面 tria -> quad -> optimize。
# 单元仍在tempfpc,实体所有面处理后聚合geomElems,再统一按厚度拉伸。
proc ::FPCmesh::SurfMesh {} {
    return [::FPCmesh::WithCircularArcTolerance {::FPCmesh::SurfMeshWork}]
}

proc ::FPCmesh::SurfMeshWork {} {
	if {[llength $::FPCmesh::geomSolids] == 0} {
		::FPCmesh::Notify "几何清理未进行，请先进行「几何清理」"
		return 0
	}
	if {![::FPCmesh::WorkCompReady]} { return 0 }
	# 手动跳过「增加硬点」也不能漏掉圆弧约束。
	foreach solidid $::FPCmesh::geomSolids {
		if {![info exists ::FPCmesh::geomHardPts($solidid)]} {
			::FPCmesh::AddHardPoints
			break
		}
	}

	::FPCmesh::SetQualityCriteria

	*createmark elements 1 "by comp" "tempfpc"
	if {[llength [hm_getmark elements 1]] > 0} {
		*deletemark elements 1
		::FPCmesh::Log "note: 已清空 tempfpc 里上一轮的单元"
	} else {
		*clearmark elements 1
	}
	*currentcollector components "tempfpc"

	# 修复区外扩靠 *findmark，而 *findmark 只搜显示中的实体，先把显示隔离到 tempfpc
	*createmark components 2 "tempfpc"
	*isolateonlyentitybymark 2 1 2

    array unset ::FPCmesh::geomElems
    array unset ::FPCmesh::geomSurfaceElems
    array unset ::FPCmesh::geomSurfaceStatus
    set queue {}
    foreach solid $::FPCmesh::geomSolids {
        foreach surface [lsort -unique -integer $::FPCmesh::geomTopSurfs($solid)] {
            lappend queue [list $solid $surface]
            set ::FPCmesh::geomSurfaceElems($surface) {}
        }
    }
    set ::FPCmesh::workSourceQueue $queue
    ::FPCmesh::Log "SOURCE_QUEUE faces=[llength $queue] queue={$queue}"
    set failed {}; set nOk 0; set nBad 0
    foreach item $queue {
        lassign $item solid surface
        set rc [catch {::FPCmesh::MeshOneSourceSurface $solid $surface} result options]
        if {$rc} {
            dict set ::FPCmesh::geomSurfaceStatus($surface) state error
            dict set ::FPCmesh::geomSurfaceStatus($surface) error $result
            ::FPCmesh::Warn "SURFACE_END solid=$solid surface=$surface state=error error=$result"
            lappend failed $solid
        } else {
            incr nOk
            if {[dict get $::FPCmesh::geomSurfaceStatus($surface) bad]>0} { incr nBad }
        }
    }
    foreach solid $::FPCmesh::geomSolids {
        set elems {}
        foreach surface $::FPCmesh::geomTopSurfs($solid) { lappend elems {*}[::FPCmesh::SurfaceElems $surface] }
        set ::FPCmesh::geomElems($solid) [lsort -unique -integer $elems]
    }
    lappend ::FPCmesh::failedSolids {*}[lsort -unique -integer $failed]
    ::FPCmesh::Notify "逐面划分完成 $nOk / [llength $queue] 个源面,其中$nBad 个质量未通过"
    return [expr {$nOk>0 && [llength $failed]==0}]
}

proc ::FPCmesh::ShellsOfSolid {solidid} {
	if {![info exists ::FPCmesh::geomTopSurfs($solidid)]} { return {} }
    set owned {}
    foreach surface $::FPCmesh::geomTopSurfs($solidid) { lappend owned {*}[::FPCmesh::SurfaceElems $surface] }
    return [lsort -unique -integer $owned]
}

# 优化后的法向优先使用逐面记账归属,几何关联丢失时也能找回正确源面。
proc ::FPCmesh::RecordedSurfaceOwner {faces} {
	set owner {}
	foreach surface $faces {
		foreach eid [::FPCmesh::SurfaceElems $surface] { dict set owner $eid $surface }
	}
	return $owner
}

proc ::FPCmesh::AlignSourceNormals {solidid elems} {
    set faces $::FPCmesh::geomTopSurfs($solidid)
    array set owner [::FPCmesh::RecordedSurfaceOwner $faces]
    foreach eid $elems {
        set nodes [hm_getvalue elems id=$eid dataname=nodes]
        set xyz {0.0 0.0 0.0}
        foreach nid $nodes {
            set point [hm_getvalue nodes id=$nid dataname=coordinates]
            for {set axis 0} {$axis<3} {incr axis} {
                lset xyz $axis [expr {[lindex $xyz $axis]+[lindex $point $axis]/double([llength $nodes])}]
            }
        }
        set bestNormal {}; set nearest 1e300
        set candidates $faces
        if {[info exists owner($eid)]} { set candidates [list $owner($eid)] }
        foreach sid $candidates {
            set info [hm_getsurfacenormalatcoordinate $sid {*}$xyz]
            set d 0.0
            for {set axis 0} {$axis<3} {incr axis} { set d [expr {$d+([lindex $info $axis]-[lindex $xyz $axis])**2}] }
            if {$d<$nearest} { set nearest $d; set bestNormal [lrange $info 3 5] }
        }
        set normal [hm_getelementnormal $eid vertex 1]
        set dot 0.0
        foreach a $normal b $bestNormal { set dot [expr {$dot+$a*$b}] }
        if {$dot<0} { *element2Dshiftnodes $eid 2 0 0 0 0 }
    }
}

proc ::FPCmesh::BuildSourcePlan {solidList} {
    set plan {}; set queue {}
    foreach solid $solidList {
        set rc [catch {
            set thickness [::FPCmesh::SolidThickness $solid]
            if {$thickness eq ""} { error "实体$solid 无法识别薄壁料厚" }
            set faces [lsort -unique -integer [::FPCmesh::ThinSourceSurfaces $solid $thickness]]
            dict set plan $solid [dict create state ready thickness $thickness surfaces $faces]
            foreach face $faces { lappend queue [list $solid $face] }
        } result options]
        if {$rc} {
            dict set plan $solid [dict create state error error $result]
            ::FPCmesh::Warn "SOURCE_PLAN solid=$solid state=error error=$result"
        } else { ::FPCmesh::Log "SOURCE_PLAN solid=$solid faces={$faces}" }
    }
    set ::FPCmesh::sourcePlan $plan
    set ::FPCmesh::sourceQueue $queue
    ::FPCmesh::Log "SOURCE_PLAN_DONE solids=[llength $solidList] faces=[llength $queue]"
    return $plan
}

proc ::FPCmesh::SolidMesh {} {
	if {[llength $::FPCmesh::geomSolids] == 0} {
		::FPCmesh::Notify "还没做几何清理，请先点「几何清理」"
		return 0
	}
	if {![::FPCmesh::WorkCompReady]} { return 0 }
	::FPCmesh::ValidateParams

	# 老版本把体单元中转到 tempfpcsolid，现在体单元直接归原实体所在的组件，
	# 这个组件不要了。上一轮留在里面的体单元跟着组件一起删掉
	::FPCmesh::DropComp "tempfpcsolid"
	*currentcollector components "tempfpc"

	# 上一轮生成的体单元在下面按 solid 一个个清（geomHexes 的记账），不整批清 ——
	# 这一轮跳过的 solid，它上一轮的体单元和记账都原样留着，不白删人家的成果
	set nOk 0
	set allHex {}
	array set byComp {}
	foreach solidid $::FPCmesh::geomSolids {
		::FPCmesh::Log "==== solid $solidid ===="
		if {![info exists ::FPCmesh::geomThickness($solidid)]} {
			::FPCmesh::Warn "  skip: solid $solidid 没有料厚"
			continue
		}
		# 源壳单元按逐面记账及现存几何关联聚合,不纳入其他源面。
		set src [::FPCmesh::ShellsOfSolid $solidid]
		if {[llength $src] == 0} {
			::FPCmesh::Warn "  skip: solid $solidid 上表面上没有单元，先点「面网格划分」"
			continue
		}
        set complete 1
        foreach surface $::FPCmesh::geomTopSurfs($solidid) {
            set own [::FPCmesh::SurfaceElems $surface]
            lassign [::FPCmesh::SurfaceElementTypes $own] nt nq no
            if {$nq==0 || $nt || $no} { set complete 0; break }
        }
        if {!$complete} {
            ::FPCmesh::Warn "  skip: solid $solidid 有源面未完成纯四边形划分,不按局部源面拉伸"
            lappend ::FPCmesh::failedSolids $solidid
            continue
        }
		if {[llength [::FPCmesh::CheckCircularArcs $solidid $src]]} {
			::FPCmesh::Warn "  skip: solid $solidid 圆弧网格未满足最少段数,请重划面网格"
			continue
		}
		set thickness $::FPCmesh::geomThickness($solidid)

		# 体单元要放回原实体所在的组件，先问清楚是哪个。拉伸之前问：hm_getvalue 有
		# 可能把 mark 冲掉，而且不知道往哪儿放就不该动手拉。查不到就跳过这个实体 ——
		# 名字空着照样能 movemark，单元就不知道落哪儿去了
		if {[catch {hm_getvalue solids id=$solidid dataname=collector} compId]
		 || [catch {hm_getvalue comps id=$compId dataname=name} tgtComp]
		 || $tgtComp eq ""} {
			::FPCmesh::Warn "  skip: 查不到原实体 $solidid 在哪个组件（实体还在不在？），已跳过"
			continue
		}
		::FPCmesh::Log "  体单元将放回组件 $tgtComp"

		# 上一轮给这个 solid 生成的体单元清掉，不然原组件里攒两份。只删记账里
		# 还在目标组件里的那些 —— 人工删过之后，那些 id 可能已经让别的单元占了。
		# 记账当场划掉：万一下面拉伸失败，账上也不会留着一批已经删掉的单元
		if {[info exists ::FPCmesh::geomHexes($solidid)]} {
			set stale [::FPCmesh::ListCommon $::FPCmesh::geomHexes($solidid) \
				[::FPCmesh::CompElemsExcept $tgtComp {}]]
			if {[llength $stale] > 0} {
				*createmark elements 1 {*}$stale
				*deletemark elements 1
				::FPCmesh::Log "  上一轮留在 $tgtComp 里的 [llength $stale] 个体单元已清掉"
			}
			unset ::FPCmesh::geomHexes($solidid)
		}

		# 拉伸前 tempfpc 里已有的单元（源壳单元 + 前面几个 solid 的体单元），本轮不能算进来
		set done [::FPCmesh::CompElemsExcept "tempfpc" {}]

        set code [catch {
			::FPCmesh::AlignSourceNormals $solidid $src
			*createmark elements 1 {*}$src
			*elemoffset 1 $::FPCmesh::thickLayers 0 0 -0 0 0 $thickness 10 1 0
		} err opts]
		if {$code} {
			set partial [::FPCmesh::CompElemsExcept "tempfpc" $done]
			if {[llength $partial]} { *createmark elems 1 {*}$partial; *deletemark elems 1 }
			::FPCmesh::Warn "  fail: solid $solidid 拉伸失败: $err"
			lappend ::FPCmesh::failedSolids $solidid
			continue
		}

		set mine [::FPCmesh::CompElemsExcept "tempfpc" $done]
		if {[llength $mine] == 0} {
			::FPCmesh::Warn "  fail: solid $solidid 拉伸没生成单元（源单元 [llength $src] 个，料厚 $thickness）"
			lappend ::FPCmesh::failedSolids $solidid
			continue
		}
		# 一个 2D 单元拉 N 层应该出 N 个体单元。对不上不当失败处理，
		# 但要打出来：这是唯一能看出 *elemoffset 有没有按预期干活的地方
		set want [expr {[llength $src] * $::FPCmesh::thickLayers}]
		if {[llength $mine] != $want} {
			::FPCmesh::Warn [format "  warn: solid %s 新增 %d 个单元，按 源 %d 个 x %d 层 算应该是 %d 个" \
				$solidid [llength $mine] [llength $src] $::FPCmesh::thickLayers $want]
			lappend ::FPCmesh::failedSolids $solidid
			*createmark elems 1 {*}$mine
			*deletemark elems 1
			continue
		}
		*createmark elems 1 {*}$mine
		set badJac [hm_getelemcheckelems 1 3 jacobian below $::FPCmesh::jacobian]
		*createmark elems 1 {*}$mine
		set volume [lindex [hm_getmass elems 1] 1]
		set ratio [expr {$volume/$::FPCmesh::geomVolume($solidid)}]
		set ::FPCmesh::geomQuality($solidid) [list [llength $badJac] $ratio]
		if {[llength $badJac]} { ::FPCmesh::Warn "  warn: solid $solidid 有[llength $badJac]个体单元Jacobian<$::FPCmesh::jacobian" }
		if {abs($ratio-1)>0.02} { ::FPCmesh::Warn "  warn: solid $solidid 网格/几何体积比[format %.3f $ratio],未通过2%完整性检查" }

		set ::FPCmesh::geomHexes($solidid) $mine
		lappend allHex {*}$mine
		lappend byComp($tgtComp) {*}$mine
		incr nOk
		::FPCmesh::Log [format "  完成，料厚 %.6g 向下拉伸 %d 层，新增 %d 个体单元" \
			$thickness $::FPCmesh::thickLayers [llength $mine]]
	}

	# 体单元按组件分开挪：每个 solid 的体单元回它原实体所在的那个组件
	foreach comp [lsort [array names byComp]] {
		*createmark elements 1 {*}$byComp($comp)
		*movemark elements 1 $comp
		::FPCmesh::Log "  [llength $byComp($comp)] 个体单元已放回组件 $comp"
	}

	# 工作区连里面的 2D 脚手架单元、几何副本一起删掉。全做成了才删 ——
	# 有没做成的就留着现场，人工在 tempfpc 里改完还能接着点「体网格生成」
	set nAll [llength $::FPCmesh::geomSolids]
	if {$nOk == $nAll && [llength $::FPCmesh::failedSolids] == 0} {
		::FPCmesh::DropComp "tempfpc"
	} elseif {$nOk > 0} {
		::FPCmesh::Warn "  warn: 有 [expr {$nAll - $nOk}] 个实体没做成，工作区 tempfpc 留着没删"
	}

	::FPCmesh::Log "==== 汇总: 体网格完成 $nOk / [llength $::FPCmesh::geomSolids] 个 solid，共 [llength $allHex] 个体单元 ===="
	if {$nOk == 0} {
		::FPCmesh::Notify "体网格一个都没生成"
		return 0
	}
	if {$nOk == $nAll} {
		::FPCmesh::Notify "体网格生成完成 $nOk / $nAll 个实体，共 [llength $allHex] 个体单元\n体单元已放回原实体所在的组件，临时组件已删除"
	} else {
		::FPCmesh::Notify "体网格生成完成 $nOk / $nAll 个实体，共 [llength $allHex] 个体单元，已放回原实体所在的组件\n有 [expr {$nAll - $nOk}] 个实体没做成，工作区 tempfpc 留着没删"
	}
	return 1
}

# ---------------- 一键流程：手动那四步串起来跑 ----------------
# 哪一步没成就停在那儿，返回停住的步骤名；全过返回空。
# 状态都留着，可以接着用手动按钮从停住那步继续。
# 硬点那步的返回值不当条件：返回 0 有可能只是「这批面本来就没有内部连接线」，
#   不是错，不能拦住后面的步骤
proc ::FPCmesh::AutoSteps {solidList} {
    # 先识别原模型全部源面形成队列,工作副本按实体准备,避免重叠几何交叉。
    set ::FPCmesh::issues {}
    set plan [::FPCmesh::BuildSourcePlan $solidList]
    set failed {}; set cleaned {}; set allIssues $::FPCmesh::issues; set allQuality {}; set allSurfaceStatus {}
    foreach solid $solidList {
        set ::FPCmesh::issues {}
        if {[dict get $plan $solid state] eq "error"} {
            lappend failed $solid
            ::FPCmesh::Warn "  fail: solid $solid 源面识别未完成: [dict get $plan $solid error]"
            lappend allIssues {*}$::FPCmesh::issues
            continue
        }
        set rc [catch {
            if {![::FPCmesh::GeomCleanSolids [list $solid]]} { error "几何清理" }
            if {[llength $::FPCmesh::geomTopSurfs($solid)]!=[llength [dict get $plan $solid surfaces]]} {
                error "工作副本源面数量与预识别队列不符"
            }
            lappend cleaned $solid
            ::FPCmesh::AddHardPoints
            if {![::FPCmesh::SurfMesh]} { error "面网格划分" }
            if {![::FPCmesh::SolidMesh]} { error "体网格生成" }
        } msg opts]
        if {$rc || [llength $::FPCmesh::failedSolids]} {
            lappend failed $solid
            ::FPCmesh::Warn "  fail: solid $solid 自动划分未完成: $msg"
            *createmark comps 1 all
            set diagnosticName "FPC_FAILED_$solid"
            if {[catch {hm_getvalue comps name=$diagnosticName dataname=id}]
                && ![catch {hm_getvalue comps name=tempfpc dataname=id} workId]} {
                *setvalue comps id=$workId name=$diagnosticName
                ::FPCmesh::Warn "  note: solid $solid 失败工作区保留到 $diagnosticName"
            }
        }
        lappend allIssues {*}$::FPCmesh::issues
        foreach surface [array names ::FPCmesh::geomSurfaceStatus] {
            dict set allSurfaceStatus [list $solid $surface] $::FPCmesh::geomSurfaceStatus($surface)
        }
        if {[info exists ::FPCmesh::geomQuality($solid)]} { dict set allQuality $solid $::FPCmesh::geomQuality($solid) }
    }
    set ::FPCmesh::requestedSolids $solidList
    set ::FPCmesh::failedSolids [lsort -unique -integer $failed]
    set ::FPCmesh::issues $allIssues
    set ::FPCmesh::batchCleanedSolids $cleaned
    set ::FPCmesh::batchSurfaceStatus $allSurfaceStatus
    array unset ::FPCmesh::geomQuality
    array set ::FPCmesh::geomQuality $allQuality
    if {[llength $failed]} { return "部分实体失败" }
    return ""
}

# FPC网格生成：实体从「挑选FPC组件」选中的组件里现取，不弹选择框。
# 四步之间的弹窗关掉（quiet），只在最后弹一次；四步攒下的异常也一起摆进那个弹框
proc ::FPCmesh::AutoFlow {} {
	if {[llength $::FPCmesh::selectCompList] == 0} {
		Message "选择的FPC部件为空,请重新选择"
		return 0
	}
	::FPCmesh::ValidateParams

	set solidList {}
	foreach comp $::FPCmesh::selectCompList {
		*createmark solids 1 "by comp" $comp
		set got [hm_getmark solids 1]
		*clearmark solids 1
		if {[llength $got] == 0} {
			::FPCmesh::Warn "note: 组件 $comp 里没有实体，跳过"
			continue
		}
		lappend solidList {*}$got
	}
	if {[llength $solidList] == 0} {
		Message "选中的组件里没有实体"
		return 0
	}
	::FPCmesh::Log "==== FPC网格生成：[llength $::FPCmesh::selectCompList] 个组件，[llength $solidList] 个实体 ===="

	set t0 [clock seconds]
	set ::FPCmesh::issues {}
	::FPCmesh::StatusBegin
	set ::FPCmesh::quiet 1
	set code [catch {::FPCmesh::AutoSteps $solidList} res]
	set ::FPCmesh::quiet 0
	if {$code} {
		::FPCmesh::StatusEnd "FPC网格生成中断"
		return -code error $res
	}

	set secs [expr {[clock seconds] - $t0}]
	if {$res ne ""} {
		::FPCmesh::Log "==== FPC网格生成停在「$res」，耗时 $secs 秒 ===="
		::FPCmesh::StatusEnd "FPC网格生成没走完"
		Message [::FPCmesh::TakeIssues "FPC网格生成没走完，停在「$res」"]
		return 0
	}
	::FPCmesh::Log "==== FPC网格生成完成，耗时 $secs 秒 ===="
	::FPCmesh::StatusEnd "FPC网格生成完成"
	Message [::FPCmesh::TakeIssues "FPC网格生成完成\n耗时：$secs 秒"]
	return 1
}

proc ::FPCmesh::AutoButton {} {
	hm_answernext yes
	*setoption block_messages=1
	set saveinfo [hm_info currentfile]
	if {[llength $saveinfo] == 0} {
		Message "请保存文件"
		set filename [tk_getSaveFile -defaultextension ".hm" \
			-filetypes {{"Text Files" {.hm}} {"All Files" {*.*}}} \
			-initialdir [pwd] -initialfile "filename.hm"]
		if {$filename != ""} { *writefile "$filename" 1 }
		*setoption block_messages=0
		return 0
	}
	hm_answernext yes
	*writefile $saveinfo 1

	set code [catch {::FPCmesh::AutoFlow} res]
	
	*createmark components 2 {*}$::FPCmesh::selectCompList
	*isolateonlyentitybymark 2 1 2
	
	*setoption block_messages=0
	if {$code} { return -code error $res }
	if {$res} { set ::FPCmesh::selectCompList {} }
	return $res
}

proc DropProcessFPCmesh {} {
    set f [CreateUserPanel tetoptmesh]

    set leftSubFrame [frame $f.left]
    pack $leftSubFrame -side left -anchor nw -ipady 100

    set paramFrame [labelframe $leftSubFrame.paramFrame -text "FPC参数配置" -font [list "微软雅黑" 8]]
    grid $paramFrame -row 0 -column 0 -padx 10 -pady 1 -ipady 2 -sticky nw

    set meshSizeLabel [label $paramFrame.meshSizeLabel -text "网格尺寸:" -font [list "微软雅黑" 8]]
    set meshSizeEntry [entry $paramFrame.meshSizeEntry -textvariable ::FPCmesh::meshSize -width 8]

    set meshMinSizeLabel [label $paramFrame.meshMinSizeLabel -text "最小单元尺寸:" -font [list "微软雅黑" 8]]
    set meshMinSizeEntry [entry $paramFrame.meshMinSizeEntry -textvariable ::FPCmesh::meshMinSize -width 8]

    set thickLayersLabel [label $paramFrame.thickLayersLabel -text "厚度方向层数:" -font [list "微软雅黑" 8]]
    set thickLayersEntry [entry $paramFrame.thickLayersEntry -textvariable ::FPCmesh::thickLayers -width 8]

    set jacobianLabel [label $paramFrame.jacobianLabel -text "雅可比:" -font [list "微软雅黑" 8]]
    set jacobianEntry [entry $paramFrame.jacobianEntry -textvariable ::FPCmesh::jacobian -width 8]

    grid $meshSizeLabel -row 0 -column 1 -padx 2 -pady 2 -sticky w
    grid $meshSizeEntry -row 0 -column 2 -padx 2 -pady 2 -sticky w
    grid $meshMinSizeLabel -row 1 -column 1 -padx 2 -pady 2 -sticky w
    grid $meshMinSizeEntry -row 1 -column 2 -padx 2 -pady 2 -sticky w
    grid $thickLayersLabel -row 2 -column 1 -padx 2 -pady 2 -sticky w
    grid $thickLayersEntry -row 2 -column 2 -padx 2 -pady 2 -sticky w
    grid $jacobianLabel -row 3 -column 1 -padx 2 -pady 2 -sticky w
    grid $jacobianEntry -row 3 -column 2 -padx 2 -pady 2 -sticky w

    set fpcFrame [labelframe $leftSubFrame.fpcFrame -text "FPC选择" -font [list "微软雅黑" 8]]
    grid $fpcFrame -row 0 -column 1 -padx 10 -pady 1 -ipady 2 -sticky nw
    set selectComp [button $fpcFrame.selectComp -text "挑选FPC组件" -font [list "微软雅黑" 8] -width 15 -command {set ::FPCmesh::selectCompList [::FPCmesh::SelectComp]}]
    grid $selectComp -row 0 -column 0 -padx 5 -pady 1 -sticky w

    set fpcmeshFrame [labelframe $leftSubFrame.fpcmeshFrame -text "FPC网格划分" -font [list "微软雅黑" 8]]
    grid $fpcmeshFrame -row 0 -column 2 -padx 10 -pady 1 -ipady 2 -sticky nw
    set fpcMeshButton [button $fpcmeshFrame.fpcMeshButton -text "FPC网格生成" -font [list "微软雅黑" 8] -width 15 \
    -command {::FPCmesh::AutoButton}]
    grid $selectComp -row 0 -column 0 -padx 5 -pady 1 -sticky w
    grid $fpcMeshButton -row 1 -column 0 -padx 5 -pady 1 -sticky w

    set manualFrame [labelframe $leftSubFrame.manualFrame -text "手动网格划分" -font [list "微软雅黑" 8]]
    grid $manualFrame -row 0 -column 3 -padx 10 -pady 1 -ipady 2 -sticky nw

    set geomCleanButton [button $manualFrame.geomCleanButton -text "几何清理" -font [list "微软雅黑" 8] -width 15 \
        -command {::FPCmesh::GeomClean}]
    set addHardPointButton [button $manualFrame.addHardPointButton -text "增加硬点" -font [list "微软雅黑" 8] -width 15 \
        -command {::FPCmesh::RunStep "增加硬点" {::FPCmesh::AddHardPoints}}]
    set surfMeshButton [button $manualFrame.surfMeshButton -text "面网格划分" -font [list "微软雅黑" 8] -width 15 \
        -command {::FPCmesh::RunStep "面网格划分" {::FPCmesh::SurfMesh}}]
    set solidMeshButton [button $manualFrame.solidMeshButton -text "体网格生成" -font [list "微软雅黑" 8] -width 15 \
        -command {::FPCmesh::RunStep "体网格生成" {::FPCmesh::SolidMesh}}]

    grid $geomCleanButton    -row 0 -column 0 -padx 5 -pady 1 -sticky w
    grid $addHardPointButton -row 1 -column 0 -padx 5 -pady 1 -sticky w
    grid $surfMeshButton     -row 2 -column 0 -padx 5 -pady 1 -sticky w
    grid $solidMeshButton    -row 3 -column 0 -padx 5 -pady 1 -sticky w
}

if {![info exists ::FPCmesh::Embedded] || !$::FPCmesh::Embedded} {
    DropProcessFPCmesh
}
