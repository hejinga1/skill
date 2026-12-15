namespace eval ::Envelope {
    variable ::Envelope::meshSize 0.5
    variable ::Envelope::meshMinSize 0.025
    variable ::Envelope::jacobian 0.7
    variable ::Envelope::minLayers 2
    variable ::Envelope::selectEnvCompList {}
    variable ::Envelope::selectEnvEntityList {}
    variable ::Envelope::tempSeq 0
}

proc ::Envelope::SelectComp {} {
    *clearmark comps 1
    *createmarkpanel comps 1 "请选择部件"
    set compList [hm_getmark comps 1]
    if {[llength $compList]==0} {
        Message "选择的部件为空,请重新选择"
        return
    }
    set compNameList [list]
    foreach compItem $compList {
        set compName [hm_entityinfo name comps $compItem -byid]
        lappend compNameList $compName
    }
    return $compNameList
}

proc ::Envelope::SelectEntity {} {
    *clearmark solids 1
    *createmarkpanel solids 1 "请选择实体"
    set solidIdList [hm_getmark solids 1]
    if {[llength $solidIdList]==0} {
        Message "选择的实体为空,请重新选择"
        return
    }
    return $solidIdList
}

proc ::Envelope::Savehm {} {
  set saveinfo [hm_info currentfile]
  if {[llength $saveinfo]==0} {
    set filename [tk_getSaveFile -defaultextension ".hm" -filetypes {{"Text Files" {.hm}} {"All Files" {*.*}}} -initialdir [pwd] -initialfile "filename.hm"]
    if {$filename != ""} { *writefile "$filename" 1 }
  } else {
    hm_answernext yes
    *writefile $saveinfo 1
  }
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
proc ::Envelope::MakeBlockMesh {bb targetComp} {
    set minx [lindex $bb 0]; set miny [lindex $bb 1]; set minz [lindex $bb 2]
    set maxx [lindex $bb 3]; set maxy [lindex $bb 4]; set maxz [lindex $bb 5]
    set dx [expr {$maxx - $minx}]
    set dy [expr {$maxy - $miny}]
    set dz [expr {$maxz - $minz}]

    lassign [::Envelope::CalcMeshSizes $dx $dy $dz] ok sourceSize thinAxis nSlabs
    if {!$ok} { return 0 }

    set org   [list $minx $miny $minz]
    set dims  [list $dx $dy $dz]
    set slabT [expr {[lindex $dims $thinAxis] / double($nSlabs)}]
    # 切片方向的边长换成单片厚度，另两个方向保持不变
    set sdims [lreplace $dims $thinAxis $thinAxis $slabT]
    lassign $sdims sx sy sz

    set tempName [::Envelope::NewTempCompName]
    *createentity comps includeid=0 name=$tempName
    *currentcollector components $tempName

    for {set k 0} {$k < $nSlabs} {incr k} {
        set base [expr {[lindex $org $thinAxis] + $k * $slabT}]
        lassign [lreplace $org $thinAxis $thinAxis $base] ox oy oz
        *solidblock $ox $oy $oz  $sx 0 0  0 $sy 0  0 0 $sz
    }

    *createmark solids 1 "by comp" $tempName
    set solidIds [hm_getmark solids 1]

    # 逐片划分：多片一起 solidmap 时它们互不连通，扫掠方向判定容易出岔
    foreach sid $solidIds {
        *solidmap_begin 0
        *solidmap_prepare_usrdataptr "SOURCE" 4
        *solidmap_prepare_usrdataptr "DEST" 4
        *solidmap_prepare_usrdataptr "ALONG" 32
        *createmark solids 1 $sid
        *solid_prepare_entitylst solids 0
        *solidmap_set_source_size $sourceSize
        *solidmap_end 8832 $::Envelope::meshSize 0 0
    }

    # 片与片的界面上是两套重复节点，不缝合就是一堆互不相连的薄板
    # 容差取「单片厚」和「面内尺寸」的较小者的十分之一：厚片会按 meshSize
    # 自然细分，此时最小单元边长约为面内尺寸，取 min 两者都不会被压扁
    if {$nSlabs > 1} {
        set eqTol [expr {$slabT / 10.0}]
        set inTol [expr {$sourceSize / 10.0}]
        if {$inTol < $eqTol} { set eqTol $inTol }
        *createmark elems 1 "by comp" $tempName
        set allElems [hm_getmark elems 1]
        if {[llength $allElems] > 0} {
            *createmark elems 1 {*}$allElems
            catch {*equivalence elems 1 $eqTol 1 0 0}
        }
    }

    *createmark elements 1 "by comp" $tempName
    *movemark elements 1 $targetComp

    *createmark components 1 $tempName
    *deletemark components 1
    return 1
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

# ── GUI 框架 ──────────────────────────────────────────────

proc CreateUserPanel {panelName} {
    catch {hm_exitpanel}
    catch {destroy .panelEmbeddedBetween}

    set f .panelEmbeddedBetween
    frame $f
    set bottomSubFrame [frame $f.bottom]
    pack $bottomSubFrame -side bottom -expand 1 -fill x -anchor se

    button $bottomSubFrame.cancelButton -text "返回" -font [list "微软雅黑" 8] -command hm_exitpanel -width 10
    button $bottomSubFrame.saveFile -text "保存hm文件" -width 15 -command {::Envelope::Savehm}

    pack $bottomSubFrame.cancelButton -side right -anchor e -padx 3 -pady 1
    pack $bottomSubFrame.saveFile -side right -anchor e -padx 3 -pady 3
    hm_framework addpanel $f $panelName
    hm_framework drawpanel $f
    return $f
}

proc DropProcessEnvelope {} {
    set f [CreateUserPanel envelope]

    set leftSubFrame [frame $f.left]
    pack $leftSubFrame -side left -anchor nw -ipady 100

    set paramFrame [labelframe $leftSubFrame.paramFrame -text "包络参数配置" -font [list "微软雅黑" 8]]
    grid $paramFrame -row 0 -column 0 -padx 10 -pady 1 -ipady 2 -sticky nw

    set meshSizeLabel [label $paramFrame.meshSizeLabel -text "网格尺寸:" -font [list "微软雅黑" 8]]
    set meshSizeEntry [entry $paramFrame.meshSizeEntry -textvariable ::Envelope::meshSize -width 8]

    set meshMinSizeLabel [label $paramFrame.meshMinSizeLabel -text "最小单元尺寸:" -font [list "微软雅黑" 8]]
    set meshMinSizeEntry [entry $paramFrame.meshMinSizeEntry -textvariable ::Envelope::meshMinSize -width 8]

    set meshJacobianLabel [label $paramFrame.meshJacobianLabel -text "雅可比:" -font [list "微软雅黑" 8]]
    set meshJacobianEntry [entry $paramFrame.meshJacobianEntry -textvariable ::Envelope::jacobian -width 8]

    set minLayersLabel [label $paramFrame.minLayersLabel -text "最薄方向最少层数:" -font [list "微软雅黑" 8]]
    set minLayersEntry [entry $paramFrame.minLayersEntry -textvariable ::Envelope::minLayers -width 8]

    grid $meshSizeLabel -row 0 -column 1 -padx 2 -pady 2 -sticky w
    grid $meshSizeEntry -row 0 -column 2 -padx 2 -pady 2 -sticky w
    grid $meshMinSizeLabel -row 1 -column 1 -padx 2 -pady 2 -sticky w
    grid $meshMinSizeEntry -row 1 -column 2 -padx 2 -pady 2 -sticky w
    grid $meshJacobianLabel -row 2 -column 1 -padx 2 -pady 2 -sticky w
    grid $meshJacobianEntry -row 2 -column 2 -padx 2 -pady 2 -sticky w
    grid $minLayersLabel -row 3 -column 1 -padx 2 -pady 2 -sticky w
    grid $minLayersEntry -row 3 -column 2 -padx 2 -pady 2 -sticky w

    set envelopeFrame [labelframe $leftSubFrame.envelopeFrame -text "包络六面体网格" -font [list "微软雅黑" 8]]
    grid $envelopeFrame -row 0 -column 1 -padx 10 -pady 1 -ipady 2 -sticky nw

    set selectEnvComp [button $envelopeFrame.selectCompopt -text "挑选包络组件" -font [list "微软雅黑" 8] -width 15 \
        -command {set ::Envelope::selectEnvCompList [::Envelope::SelectComp]}]
    set selectEnvEntity [button $envelopeFrame.selectEntity -text "挑选包络体实体" -font [list "微软雅黑" 8] -width 15 \
        -command {set ::Envelope::selectEnvEntityList [::Envelope::SelectEntity]}]
    set envMeshButton [button $envelopeFrame.envMeshButton -text "包络六面体网格生成" -font [list "微软雅黑" 8] -width 15 \
    -command {
        set hasComp [expr {[llength $::Envelope::selectEnvCompList] > 0}]
        set hasEntity [expr {[llength $::Envelope::selectEnvEntityList] > 0}]
        if {$hasComp && $hasEntity} {
            set ::Envelope::selectEnvCompList {}
            set ::Envelope::selectEnvEntityList {}
            Message "请只选择一种方式：\n  1. 挑选包络组件（整个组件包络）\n  2. 挑选包络体实体（选中具体实体包络）\n\n已清空选择，请重新挑选"
            return
        }
        if {!$hasComp && !$hasEntity} {
            Message "请先选择包络组件或包络体实体"
            return
        }

        # 校验通过后才屏蔽消息，并保证任何出口都恢复
        hm_answernext yes
        *setoption block_messages=1
        set start_time0 [clock seconds]
        if {$hasComp} {
            set errCode [catch {::Envelope::GenCompEnvelopeHex $::Envelope::selectEnvCompList} errMsg]
        } else {
            set errCode [catch {::Envelope::GenSolidEnvelopeHex $::Envelope::selectEnvEntityList} errMsg]
        }
        set end_time0 [clock seconds]
        *setoption block_messages=0
        set ::Envelope::selectEnvCompList {}
        set ::Envelope::selectEnvEntityList {}

        if {$errCode} {
            Message "包络六面体网格生成失败: $errMsg"
        } else {
            set elapsed_time [expr {$end_time0 - $start_time0}]
            Message "包络六面体网格生成完成，耗时: $elapsed_time 秒"
        }
    }]
    grid $selectEnvComp -row 0 -column 0 -padx 5 -pady 1 -sticky w
    grid $selectEnvEntity -row 1 -column 0 -padx 5 -pady 1 -sticky w
    grid $envMeshButton -row 2 -column 0 -padx 5 -pady 1 -sticky w
}

if {![info exists ::Envelope::Embedded] || !$::Envelope::Embedded} {
    DropProcessEnvelope
}
