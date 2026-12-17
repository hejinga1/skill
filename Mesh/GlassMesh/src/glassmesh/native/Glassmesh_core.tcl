# Headless portable core derived from Glassmesh.tcl; GUI/Tk entry points removed.
namespace eval ::Glassmesh {
    variable ::Glassmesh::meshSize 0.8
    variable ::Glassmesh::meshMinSize 0.025
    variable ::Glassmesh::jacobian 0.7
    variable ::Glassmesh::thickLayers 4
    variable ::Glassmesh::cornerSize 0.3
    variable ::Glassmesh::cornerRadius 0
    variable ::Glassmesh::cornerArcFactor 1.1  ;# 弧内部硬点数/直角边内部硬点数

    variable ::Glassmesh::mappedFaceElems
    variable ::Glassmesh::mappedFaceNodeCoords
    variable ::Glassmesh::mappedFaces
    variable ::Glassmesh::mappedReady
    variable ::Glassmesh::cachedSurfaces      ;# 组件名 -> 可靠单元缓存的所有面ID
    variable ::Glassmesh::skipMeshedFaces 1    ;# 1=划表面网格时跳过已有完整网格的面
    variable ::Glassmesh::manualSurfaceFaces ;# 组件名 -> 进入面网格阶段前已有人工网格的面
    variable ::Glassmesh::manualPairReady    ;# 组件名 -> 人工上下壳已配对,实体阶段直接使用
    variable ::Glassmesh::secondaryOffsetMode ;# 组件名 -> 二次切割是否启用统一内偏
    variable ::Glassmesh::offsetUpperShellSurfs ;# 组件名 -> 分组网格化的完整上壳面
    variable ::Glassmesh::material "CG5"    ;# 玻璃材料代号,进组件名 TP-LENS-R-{材料} / TP-LENS-M-{材料}
    variable ::Glassmesh::selectCompList
    variable ::Glassmesh::cornerSurfs        ;# 组件名 -> 24个四角圆角面
    variable ::Glassmesh::sideSurfs          ;# 组件名 -> 侧面
    variable ::Glassmesh::faceSurfsTop       ;# 组件名 -> 上表面
    variable ::Glassmesh::faceSurfsBottom    ;# 组件名 -> 下表面
    variable ::Glassmesh::cornerEdgeTop      ;# 组件名 -> 上四角边缘弧面(每角2)
    variable ::Glassmesh::cornerEdgeBottom   ;# 组件名 -> 下四角边缘弧面(每角2)
    variable ::Glassmesh::cornerPlaneTop     ;# 组件名 -> 上四角1/4圆平面(每角1)
    variable ::Glassmesh::cornerPlaneBottom  ;# 组件名 -> 下四角1/4圆平面(每角1)
    variable ::Glassmesh::cornerClass        ;# 组件名 -> 4角 {planeTop edgeTop planeBot edgeBot}
    variable ::Glassmesh::cornerSideSurfs    ;# 组件名 -> 四角圆角侧面(缓存)
    variable ::Glassmesh::pairTopElems       ;# 组件名 -> 步骤3上表面副本单元
    variable ::Glassmesh::pairBotElems       ;# 组件名 -> 步骤3投到下表面的单元
    variable ::Glassmesh::pairAlignNodes     ;# 组件名 -> 完整上/下壳复制前确定的6个对应节点
    variable ::Glassmesh::notchTop           ;# 组件名 -> 上表面缺口面
    variable ::Glassmesh::notchBot           ;# 组件名 -> 下表面缺口面
    variable ::Glassmesh::plateMeshElems     ;# 组件名 -> 上表面平板2D网格单元
    variable ::Glassmesh::origComp           ;# tempcomp -> 原玻璃组件名(放实体网格、与2D组件做 equivalence 用)
    variable ::Glassmesh::tempCompName "tempcomp"
    variable ::Glassmesh::debug 0            ;# 1=打印诊断信息
    variable ::Glassmesh::debugFile ""       ;# 诊断报告路径,空=主脚本同目录自动查找
    variable ::Glassmesh::scriptDir ""       ;# 用 source 加载时记录主脚本所在目录
    variable ::Glassmesh::bandMode           ;# [兼容] 旧版外部开关,只读映射到 bandPolicy
    variable ::Glassmesh::bandPolicy         ;# 组件名 -> 外部策略 auto|forceSkip|forceStrict
    variable ::Glassmesh::bandState          ;# 组件名 -> 脚本结果 strict|skipped|rebuilt
    variable ::Glassmesh::phase              ;# 组件名 -> 流程阶段 split|seams|hardpoints|surface|solids
    variable ::Glassmesh::debugLoaded 0      ;# 诊断报告是否已加载(显式标志,不靠 proc 名探测)
    variable ::Glassmesh::perfMode 1         ;# 1=主链期间关消息/重绘/高亮/命令记录
    variable ::Glassmesh::markGuard 1        ;# 1=入口边界保存并恢复 mark 1/2/3
}
catch {set ::Glassmesh::scriptDir [file dirname [file normalize [info script]]]}

# 参数默认值(关闭面板时恢复用)
array set ::Glassmesh::defaults {
    meshSize 0.8  meshMinSize 0.025  jacobian 0.7
    thickLayers 4  cornerSize 0.3  cornerRadius 0
    cornerArcFactor 1.1
    skipMeshedFaces 1
    material CG5
}

# 按组件缓存的分类/配对数组清单:resetState 整体清、deleteTempComp 按组件清,
# 两处共用此列表,新增缓存数组只改这里,防漂移漏清。
set ::Glassmesh::cacheArrays {cornerSurfs sideSurfs faceSurfsTop faceSurfsBottom
    cornerEdgeTop cornerEdgeBottom cornerPlaneTop cornerPlaneBottom
    cornerClass cornerSideSurfs completeTopElems shellSetGroups
    pairTopElems pairBotElems pairAlignNodes notchTop notchBot plateMeshElems
    origComp bottomBandElems bottomBandNodes bottomBandZ bandMode
    bandPolicy bandState phase mappedFaces mappedReady cachedSurfaces rebuiltSideElems
    manualSurfaceFaces manualPairReady mappedFaceNodeCoords}

# 清空组件选择和全部分类缓存,参数回到默认值。只动 Tcl 变量,不改模型
# (残留的 tempcomp 由下次 prepareTempComp 自动清理)。
# 只由面板上的"清除所有变量"按钮调用 —— 开关面板不再自动清,退出再进来能接着上次的结果干。
proc ::Glassmesh::resetState {} {
    catch {array unset ::Glassmesh::Mapping::boundarySource}
    catch {array unset ::Glassmesh::mappedFaceElems}
    catch {array unset ::Glassmesh::secondaryOffsetMode}
    catch {array unset ::Glassmesh::offsetUpperShellSurfs}
    set ::Glassmesh::selectCompList {}
    foreach {k v} [array get ::Glassmesh::defaults] {
        set ::Glassmesh::$k $v
    }
    foreach arr $::Glassmesh::cacheArrays {
        catch {array unset ::Glassmesh::$arr}
    }
}

# ===================== 架构公共设施 =====================
# 阶段单调推进:rank 只增不减,允许同阶段重跑,禁止倒退与越级。
# 冷重载时 Tcl 状态丢失,resumeGlassSurfaceState 会把 phase 直接设为 surface。
array set ::Glassmesh::phaseRank {
    none 0  split 1  seams 2  hardpoints 3  surface 4  solids 5
}

proc ::Glassmesh::phaseOf {compName} {
    if {[info exists ::Glassmesh::phase($compName)]} { return $::Glassmesh::phase($compName) }
    return none
}

proc ::Glassmesh::requirePhase {compName allowed stepName} {
    set cur [::Glassmesh::phaseOf $compName]
    if {[lsearch -exact $allowed $cur] < 0} {
        error "玻璃 $compName 执行「$stepName」时阶段=$cur，允许=[join $allowed /]；请按顺序执行，或点『清除所有变量』从头开始"
    }
}

proc ::Glassmesh::advancePhase {compName target} {
    set cur [::Glassmesh::phaseOf $compName]
    if {$::Glassmesh::phaseRank($target) >= $::Glassmesh::phaseRank($cur)} {
        set ::Glassmesh::phase($compName) $target
    }
}

# 补带策略(外部输入)与实际结果(脚本输出)分开,不再共用一个变量。
# bandMode 是旧版开关,保留只读兼容:skip->forceSkip, strict->forceStrict。
proc ::Glassmesh::bandPolicyOf {compName} {
    if {[info exists ::Glassmesh::bandPolicy($compName)]} {
        return $::Glassmesh::bandPolicy($compName)
    }
    if {[info exists ::Glassmesh::bandMode($compName)]} {
        switch -- $::Glassmesh::bandMode($compName) {
            skip   {return forceSkip}
            strict {return forceStrict}
        }
    }
    return auto
}

proc ::Glassmesh::bandStateOf {compName} {
    if {[info exists ::Glassmesh::bandState($compName)]} {
        return $::Glassmesh::bandState($compName)
    }
    return unknown
}

# 按 -errorcode 分类,不依赖中文错误文案。只有带 GLASSMESH BAND TOPOLOGY
# 标记的"整排拓扑不兼容"才允许跳过补带,其它异常一律上抛。
proc ::Glassmesh::isBandTopologyError {opts} {
    if {![dict exists $opts -errorcode]} { return 0 }
    set code [dict get $opts -errorcode]
    return [expr {[lindex $code 0] eq "GLASSMESH"
               && [lindex $code 1] eq "BAND"
               && [lindex $code 2] eq "TOPOLOGY"}]
}

# 入口边界 mark 保护:helper 内部大量 *createmark ... 1 会冲掉调用者的选择集,
# 这里在入口进出时快照/恢复 mark 1/2/3,避免跨步骤污染。
# 说明:只隔离入口之间,入口内部 helper 之间的冲突仍靠各函数紧贴命令前重建 mark。
proc ::Glassmesh::withPreservedMarks {script} {
    if {!$::Glassmesh::markGuard} { return [uplevel 1 $script] }
    array set saved {}
    foreach id {1 2 3} {
        set saved($id) {}
        catch {set saved($id) [hm_getmark elems $id]}
    }
    set code [catch {uplevel 1 $script} result opts]
    foreach id {1 2 3} {
        if {[llength $saved($id)]} { catch {*createmark elems $id {*}$saved($id)} }
    }
    return -options $opts $result
}

# 性能包装:关消息/重绘/高亮/命令记录。选项逐个 catch,低版本 HM 缺失不影响主流程。
# 恢复顺序与关闭顺序刻意相反(项目内 DropWizard/case_messages.tcl 已验证:
# block_messages 生效时 HM 2020 会拒绝部分 *setoption)。
proc ::Glassmesh::beginPerfOptions {} {
    if {!$::Glassmesh::perfMode || ![llength [info commands *setoption]]} { return }
    foreach opt {
        block_messages=1
        block_error_messages=1
        block_redraw=1
        entity_highlighting=0
        command_file_state=0
    } { catch {*setoption $opt} }
}

proc ::Glassmesh::endPerfOptions {} {
    if {!$::Glassmesh::perfMode || ![llength [info commands *setoption]]} { return }
    foreach opt {
        command_file_state=1
        entity_highlighting=1
        block_redraw=0
        block_error_messages=0
        block_messages=0
    } { catch {*setoption $opt} }
}

# 无论成功失败都恢复 HM 选项,并把原始错误原样上抛。
proc ::Glassmesh::withPerfOptions {script} {
    if {!$::Glassmesh::perfMode && !$::Glassmesh::markGuard} { return [uplevel 1 $script] }
    if {$::Glassmesh::perfMode} { ::Glassmesh::beginPerfOptions }
    array set saved {}
    if {$::Glassmesh::markGuard} {
        foreach id {1 2 3} {
            set saved($id) {}
            catch {set saved($id) [hm_getmark elems $id]}
        }
    }
    set code [catch {uplevel 1 $script} result opts]
    if {$::Glassmesh::markGuard} {
        foreach id {1 2 3} {
            if {[llength $saved($id)]} { catch {*createmark elems $id {*}$saved($id)} }
        }
    }
    if {$::Glassmesh::perfMode} { ::Glassmesh::endPerfOptions }
    return -options $opts $result
}

# 按需加载拆出去的只读诊断报告(主流程不依赖)。
# 单独分发主脚本时,只要不点诊断按钮就不会触发;找不到文件时给提示而不是中断。
# 宿主可用 set ::Glassmesh::debugFile <绝对路径> 注入;用 eval/uplevel 加载主脚本时
# info script 为空,scriptDir 也为空,此时必须靠 debugFile 或工作目录兜底。
proc ::Glassmesh::setDebugFile {path} {
    set ::Glassmesh::debugFile $path
    set ::Glassmesh::debugLoaded 0
}

proc ::Glassmesh::loadDebugReports {} {
    if {$::Glassmesh::debugLoaded
        && [llength [info commands ::Glassmesh::reportFaceClassification]]} { return 1 }
    set candidates {}
    if {[info exists ::Glassmesh::debugFile] && $::Glassmesh::debugFile ne ""} {
        lappend candidates $::Glassmesh::debugFile
    }
    if {[info exists ::Glassmesh::scriptDir] && $::Glassmesh::scriptDir ne ""} {
        lappend candidates [file join $::Glassmesh::scriptDir Glassmesh_debug.tcl]
    }
    set here ""
    catch {set here [info script]}
    if {$here ne ""} {
        lappend candidates [file join [file dirname [file normalize $here]] Glassmesh_debug.tcl]
    }
    lappend candidates [file join [pwd] Glassmesh_debug.tcl]
    foreach f $candidates {
        if {![file exists $f]} { continue }
        if {![catch {uplevel #0 [list source $f]} err]} {
            if {[llength [info commands ::Glassmesh::reportFaceClassification]]} {
                set ::Glassmesh::debugLoaded 1
                return 1
            }
        } else {
            puts "\[warn\] 加载诊断报告失败($f): $err"
        }
    }
    Message "找不到诊断报告 Glassmesh_debug.tcl,请用 ::Glassmesh::setDebugFile 指定路径"
    return 0
}


# ===== 命名规范(全部由「材料」参数派生) =====
#   玻璃本体组件(放实体网格) TP-LENS-R-{材料}
#   2D 单元组件(全部面网格)  TP-LENS-M-{材料}
#   ELSET                    TP-LENS_{位置}-MOS   位置 = BLF/BLB/BLE/…/EDGE/SURFACE
proc ::Glassmesh::glassCompName {} { return "TP-LENS-R-$::Glassmesh::material" }
proc ::Glassmesh::coatCompName  {} { return "TP-LENS-M-$::Glassmesh::material" }
proc ::Glassmesh::setName {suffix} { return "TP-LENS_${suffix}-MOS" }

# 玻璃组件名必须是 TP-LENS-R-{材料};不是就改名。返回最终用的组件名。
# 改名失败(重名/命令报错)时保留原名并提示 —— 后续只有「放实体网格」和 equivalence 依赖它,
# set / 2D 组件名不受影响,所以不致命。
proc ::Glassmesh::normalizeGlassCompName {compId compName} {
    set want [::Glassmesh::glassCompName]
    if {$compName eq $want} { return $compName }
    # 已有同名的别的组件 → 不改,否则出现重名组件
    if {![catch {set eid [hm_getvalue comps name="$want" dataname=id]}]} {
        set eid [lindex $eid 0]
        if {[string is integer -strict $eid] && $eid > 0 && $eid != $compId} {
            Message "已存在组件 $want (id=$eid)，$compName 不改名，请先处理重名"
            return $compName
        }
    }
    if {[catch {*setvalue comps id=$compId name="$want"} err]} {
        Message "组件 $compName 改名为 $want 失败: $err"
        return $compName
    }
    return $want
}


# 工作组件 -> 原玻璃组件名;无映射时退回自身
proc ::Glassmesh::origOf {compName} {
    if {[info exists ::Glassmesh::origComp($compName)]} {
        return $::Glassmesh::origComp($compName)
    }
    return $compName
}

# 建 tempcomp + 复制玻璃 solid 进去,selectCompList 换成 tempcomp(后续操作全在副本上)。幂等。
proc ::Glassmesh::prepareTempComp {} {
    set lst $::Glassmesh::selectCompList
    if {[llength $lst] == 0} {
        Message "未选择玻璃部件，请先点 挑选玻璃组件"
        return 0
    }
    if {[llength $lst] > 1} {
        Message "一次只能处理一个玻璃组件(当前 [llength $lst] 个)"
        return 0
    }
    set cur [lindex $lst 0]
    if {[info exists ::Glassmesh::origComp($cur)]} { return 1 }
    set origName $cur
    set tmp $::Glassmesh::tempCompName

    ::Glassmesh::Mapping::clear $tmp
    unset -nocomplain ::Glassmesh::secondaryOffsetMode($tmp) ::Glassmesh::offsetUpperShellSurfs($tmp) ::Glassmesh::manualPairReady($tmp)
    set ::SecondarySplit::generatedLines {}
    # 残留的 tempcomp 先删掉,避免几何叠加
    if {![catch {set oldId [hm_getvalue comps name="$tmp" dataname=id]}]} {
        set oldId [lindex $oldId 0]
        if {[string is integer -strict $oldId] && $oldId > 0} {
            catch {
                *createmark components 1 $oldId
                *deletemark components 1
            }
        }
    }
    *createentity comps includeid=0 name="$tmp"
    *currentcollector components "$tmp"

    # *duplicatemark 第2个参数 1 = 放进当前 comp(0 会放回源实体所在 comp)
    *createmark solids 1 "by comp" $origName
    set srcSolids [hm_getmark solids 1]
    if {[llength $srcSolids] == 0} {
        Message "$origName 无实体，无法复制到 $tmp"
        return 0
    }
    *createmark solids 1 {*}$srcSolids
    if {[catch {*duplicatemark solids 1 1} derr]} {
        Message "复制实体到 $tmp 失败: $derr"
        return 0
    }
    *createmark solids 1 "by comp" "$tmp"
    if {[llength [hm_getmark solids 1]] == 0} {
        Message "复制后 $tmp 里没有实体，请检查 *duplicatemark 参数"
        return 0
    }
    set ::Glassmesh::origComp($tmp) $origName
    # 新建副本 = 一次新流程,清掉上一轮模型留下的阶段与补带结果;
    # bandPolicy 是外部策略输入,保留不清理。
    catch {unset ::Glassmesh::phase($tmp)}
    catch {unset ::Glassmesh::bandState($tmp)}
    catch {unset ::Glassmesh::bottomBandElems($tmp)}
    catch {unset ::Glassmesh::bottomBandNodes($tmp)}
    catch {unset ::Glassmesh::bottomBandZ($tmp)}
    set ::Glassmesh::selectCompList [list $tmp]
    return 1
}

# 删掉 tempcomp。必须在 buildGlassSets / buildCoatSets 之后调用(删几何会让面关联失效)
proc ::Glassmesh::deleteTempComp {} {
    set lst $::Glassmesh::selectCompList
    if {[llength $lst] == 0} { return }
    set cur [lindex $lst 0]
    if {![info exists ::Glassmesh::origComp($cur)]} { return }
    set cid -1
    catch {set cid [lindex [hm_getvalue comps name="$cur" dataname=id] 0]}
    if {[string is integer -strict $cid] && $cid > 0} {
        catch {
            *createmark components 1 $cid
            *deletemark components 1
        }
    }
    ::Glassmesh::Mapping::clear $cur
    # 清掉映射和该组件的分类缓存(含 origComp),下次可以从头再来
    foreach arr $::Glassmesh::cacheArrays {
        catch {unset ::Glassmesh::${arr}($cur)}
    }
    set ::Glassmesh::selectCompList {}
}

# 识别四角圆角弧线（扫整个 solid 所有面的边，按 bbox 四角分组）
# 返回 {左下 右下 左上 右上} 四个弧线列表
proc ::Glassmesh::findCornerArcs {solidid} {
    *createmark solids 1 $solidid
    set bb [hm_getboundingbox solids 1 1 0 0]
    set minx [lindex $bb 0]; set miny [lindex $bb 1]
    set maxx [lindex $bb 3]; set maxy [lindex $bb 4]
    set w [expr {$maxx - $minx}]
    set h [expr {$maxy - $miny}]
    set cornerZone [expr {(($w < $h) ? $w : $h) * 0.35}]

    # 收集 solid 全部面的全部线（去重）
    *createmark surfaces 1 "by solids" $solidid
    set surfIds [hm_getmark surfaces 1]
    set seen {}
    set allLines {}
    foreach sid $surfIds {
        *createmark lines 1 "by surface" $sid
        foreach lid [hm_getmark lines 1] {
            if {[lsearch -exact $seen $lid] < 0} {
                lappend seen $lid
                lappend allLines $lid
            }
        }
    }

    set cornerTargets [list [list $minx $miny] [list $maxx $miny] [list $minx $maxy] [list $maxx $maxy]]
    set result [list {} {} {} {}]

    foreach lid $allLines {
        lassign [hm_getlinestartpoint $lid] sx sy sz
        lassign [hm_getlineendpoint   $lid] ex ey ez
        set chord [expr {sqrt(($ex-$sx)*($ex-$sx) + ($ey-$sy)*($ey-$sy) + ($ez-$sz)*($ez-$sz))}]
        if {$chord <= 1.0e-9} { continue }
        set arcLen [hm_linelength $lid]
        if {$arcLen <= $chord * 1.001} { continue }

        # 弦中点（投影到 XY 判断靠近哪个角）
        set mx [expr {($sx + $ex) / 2.0}]
        set my [expr {($sy + $ey) / 2.0}]
        for {set ci 0} {$ci < 4} {incr ci} {
            lassign [lindex $cornerTargets $ci] tx ty
            if {abs($mx - $tx) < $cornerZone && abs($my - $ty) < $cornerZone} {
                set sublist [lindex $result $ci]
                lappend sublist $lid
                lset result $ci $sublist
                break
            }
        }
    }

    return $result
}

# 用弧线起点/中点/终点在 XY 平面上做三点外接圆，返回 {R cx cy thetaDeg}
# thetaDeg = 弧线在圆心处的张角（真圆角约 90°，断线只有几度）
proc ::Glassmesh::computeArcCircle {lineId} {
    lassign [hm_getlinestartpoint $lineId] x1 y1 z1
    lassign [hm_getlineendpoint   $lineId] x3 y3 z3
    if {[catch {set pc [hm_getcoordinatesofpointsonline $lineId [list 0.5]]}]} {
        return {0 0 0 0}
    }
    lassign [lindex $pc 0] x2 y2 z2

    # 三点外接圆（投影到 XY 平面）
    set d [expr {2.0*($x1*($y2-$y3) + $x2*($y3-$y1) + $x3*($y1-$y2))}]
    if {abs($d) <= 1.0e-12} { return {0 0 0 0} }
    set s1 [expr {$x1*$x1 + $y1*$y1}]
    set s2 [expr {$x2*$x2 + $y2*$y2}]
    set s3 [expr {$x3*$x3 + $y3*$y3}]
    set cx [expr {($s1*($y2-$y3) + $s2*($y3-$y1) + $s3*($y1-$y2)) / $d}]
    set cy [expr {($s1*($x3-$x2) + $s2*($x1-$x3) + $s3*($x2-$x1)) / $d}]
    set R  [expr {sqrt(($x1-$cx)*($x1-$cx) + ($y1-$cy)*($y1-$cy))}]
    if {$R <= 1.0e-9} { return {0 0 0 0} }

    # 起/终点相对圆心的张角
    set a1 [expr {atan2($y1-$cy, $x1-$cx)}]
    set a3 [expr {atan2($y3-$cy, $x3-$cx)}]
    set dth [expr {abs($a1 - $a3)}]
    set pi  [expr {4.0*atan(1.0)}]
    if {$dth > $pi} { set dth [expr {2.0*$pi - $dth}] }
    set thetaDeg [expr {$dth * 180.0 / $pi}]
    return [list $R $cx $cy $thetaDeg]
}

# 从四角弧线集合反求圆角半径。
# 关键：真正的圆角弧在圆心处张角接近 90°，而断线/外轮廓碎段张角只有几度。
# 每角选张角最大的弧（并列时取 R 较大者=外轮廓），最后四角取中位数抗噪。
proc ::Glassmesh::findCornerRadius {solidid} {
    set arcsByCorner [::Glassmesh::findCornerArcs $solidid]
    set names {左下 右下 左上 右上}
    set cornerRs {}
    for {set ci 0} {$ci < 4} {incr ci} {
        set cornerArcs [lindex $arcsByCorner $ci]
        set bestTheta 0.0
        set bestR 0.0
        foreach lid $cornerArcs {
            lassign [::Glassmesh::computeArcCircle $lid] r cx cy theta
            if {$r <= 0} { continue }
            if {$theta > $bestTheta + 5.0} {
                set bestTheta $theta
                set bestR $r
            } elseif {abs($theta - $bestTheta) <= 5.0 && $r > $bestR} {
                # 张角接近时取外轮廓（R 较大）
                set bestR $r
            }
        }
        if {$bestR > 0} {
            lappend cornerRs $bestR
        }
    }
    if {[llength $cornerRs] == 0} {
        return 0
    }
    # 四角取中位数
    set sorted [lsort -real $cornerRs]
    set n [llength $sorted]
    if {$n % 2 == 1} {
        set medR [lindex $sorted [expr {$n/2}]]
    } else {
        set medR [expr {([lindex $sorted [expr {$n/2 - 1}]] + [lindex $sorted [expr {$n/2}]]) / 2.0}]
    }
    return $medR
}

# 把 val 加入列表 L（按 tol 去重，已有接近值则跳过）
proc ::Glassmesh::_addUnique {listVar val tol} {
    upvar 1 $listVar L
    foreach v $L { if {abs($v - $val) < $tol} { return } }
    lappend L $val
}

# 扫掠切分后个别面仍存在、边界也完整,但HM2020直接取面bbox会报
# "No entities found."。不能据此把面当作不存在,否则四角分类和硬点会漏角。
# 统一先取面bbox,失败时用全部边界环的线bbox兜底;保持mark 1不受影响。
proc ::Glassmesh::surfaceBounds {sid} {
    *createmark surfaces 2 $sid
    set rc [catch {hm_getboundingbox surfaces 2 0 0 0} bb opts]
    if {!$rc} { return $bb }
    set edges {}
    foreach loop [hm_getsurfaceedges $sid] { lappend edges {*}$loop }
    if {[llength $edges] == 0} { return -options $opts $bb }
    *createmark lines 2 {*}$edges
    set lineRc [catch {hm_getboundingbox lines 2 0 0 0} lineBox lineOpts]
    *clearmark lines 2
    if {$lineRc} { return -options $lineOpts $lineBox }
    if {$::Glassmesh::debug} { puts "\[dbg\] 面 $sid 包围盒查询失败,改用边界线包围盒" }
    return $lineBox
}

# 识别玻璃下面：solid 全部面中，足够"平"(Z高很小)且中心 Z 最低的面
proc ::Glassmesh::findBottomSurf {solidid} {
    *createmark solids 1 $solidid
    set sbb [hm_getboundingbox solids 1 1 0 0]
    set T [expr {[lindex $sbb 5] - [lindex $sbb 2]}]
    if {$T <= 1.0e-9} { return "" }
    set flatCut [expr {$T * 0.1}]   ;# 面Z高 < 厚度10% 视为平面

    *createmark surfaces 1 "by solids" $solidid
    set allsids [hm_getmark surfaces 1]
    if {$::Glassmesh::debug} {
        puts "\[dbg\] findBottomSurf: solid=$solidid  T(厚度)=$T flatCut=$flatCut  总面数=[llength $allsids]"
    }
    set bottom ""; set bottomZ 1.0e300
    foreach sid $allsids {
        *createmark surfaces 2 $sid
        set bb [::Glassmesh::surfaceBounds $sid]
        set dz [expr {[lindex $bb 5] - [lindex $bb 2]}]
        if {$dz > $flatCut} { continue }                 ;# 不平，跳过(侧面/弧面)
        set cz [expr {([lindex $bb 5] + [lindex $bb 2]) / 2.0}]
        if {$::Glassmesh::debug} {
            set a 0.0; catch {set a [hm_getareaofsurface surfs $sid]}
            set fw [expr {[lindex $bb 3]-[lindex $bb 0]}]; set fh [expr {[lindex $bb 4]-[lindex $bb 1]}]
            puts "\[dbg\]   平面候选 sid=$sid cz=[format %.4f $cz] dz=[format %.4f $dz] 面积=[format %.2f $a] bbox(w×h)=[format %.2f $fw]×[format %.2f $fh]"
        }
        if {$cz < $bottomZ} { set bottomZ $cz; set bottom $sid }
    }
    if {$::Glassmesh::debug} { puts "\[dbg\] findBottomSurf 选中 botsid=$bottom (cz=$bottomZ)" }
    return $bottom
}

# 上下圆角的相切坐标可能不重合。每侧只取靠内一条,保证九宫格且不切入完整圆角。
proc ::Glassmesh::gridCutPair {values minimum maximum tolerance} {
    if {$tolerance < 0 || $maximum-$minimum <= 2.0*$tolerance} {
        error "九宫格切分范围或容差无效"
    }
    set center [expr {($minimum+$maximum)/2.0}]
    set low ""; set high ""
    foreach value [lsort -real $values] {
        if {$value <= $minimum+$tolerance || $value >= $maximum-$tolerance} { continue }
        if {$value < $center-$tolerance} { set low $value }
        if {$value > $center+$tolerance && $high eq ""} { set high $value }
    }
    if {$low eq "" || $high eq ""} {
        error "九宫格切分必须在中心两侧各识别到一条有效切面"
    }
    return [list $low $high]
}

# HyperMesh 2020 may reject a plane that is numerically coincident with a
# rounded-corner tangent. Retry with a negligible normal offset, but never
# continue after a partial topology change.
proc ::Glassmesh::splitByPlaneWithRetry {compName axis coord cx cy cz} {
 *createmark solids 1 "by comp" $compName
 set box [hm_getboundingbox solids 1 1 0 0]
 set diag [expr {sqrt(([lindex $box 3]-[lindex $box 0])**2+([lindex $box 4]-[lindex $box 1])**2+([lindex $box 5]-[lindex $box 2])**2)}]
 set eps [expr {max(1.0e-7,$diag*1.0e-8)}]
 set lastError {}
 foreach delta [list 0.0 $eps [expr {-$eps}] [expr {10.0*$eps}] [expr {-10.0*$eps}]] {
  *createmark solids 1 "by comp" $compName
  set beforeIds [hm_getmark solids 1]
  set before [llength $beforeIds]
  set rc [catch {
   if {$axis eq "x"} {
    *createplane 1 1 0 0 [expr {$coord+$delta}] $cy $cz
   } elseif {$axis eq "y"} {
    *createplane 1 0 1 0 $cx [expr {$coord+$delta}] $cz
   } else {error "Invalid grid-cut axis $axis"}
   *body_splitmerge_with_plane solids 1 1
  } msg opts]
  *createmark solids 1 "by comp" $compName
  set afterIds [hm_getmark solids 1]
  set after [llength $afterIds]
  if {!$rc && $after>$before} {
   puts [list GLASSMESH_GRID_CUT AXIS $axis COORD $coord DELTA $delta BEFORE $before AFTER $after]
   return $after
  }
  if {$after!=$before} {
   error "Grid cut changed topology before failing: axis=$axis coord=$coord delta=$delta before=$before after=$after message=$msg"
  }
  set lastError $msg
  puts [list GLASSMESH_GRID_CUT_RETRY AXIS $axis COORD $coord DELTA $delta BEFORE $before AFTER $after MESSAGE $msg]
 }
 error "Grid plane split failed after retries: axis=$axis coord=$coord box=$box last_error=$lastError"
}

# 识别下面 → 取下面边缘硬点 → 用硬点(非极值)的 x/y 坐标切割实体成 9 块
proc ::Glassmesh::splitByBottomHardPoints {compName solidid} {
    set botsid [::Glassmesh::findBottomSurf $solidid]
    if {$botsid eq ""} { Message "$compName 未识别到玻璃下面"; return 0 }
    if {$::Glassmesh::debug} { puts "\[dbg\] $compName solid=$solidid 下面 botsid=$botsid" }

    # 下面 bbox 与容差
    *createmark surfaces 2 $botsid
    set bb [::Glassmesh::surfaceBounds $botsid]
    set minx [lindex $bb 0]; set miny [lindex $bb 1]
    set maxx [lindex $bb 3]; set maxy [lindex $bb 4]
    set diag [expr {sqrt(($maxx-$minx)*($maxx-$minx) + ($maxy-$miny)*($maxy-$miny))}]
    set tol [expr {$diag * 0.001}]   ;# 极值/聚类容差，按对角线千分之一

    # 下面边缘有很多硬点(弧中点/直线中点/顶部扬声器缺口处等)，只要四角「圆弧↔直线相切」的 8 个。
    # 判据：该硬点同时连接 一条弧边 + 一条直线边（弧中点=弧+弧，直线中点=直+直，缺口=直+直，均排除），
    #       这条弧还必须是「圆角级」大弧(见 arcCut)，并且靠近 bbox 四角。
    # 只靠「靠近四角」排不掉带圆角的缺口:MI17_CG 顶边扬声器缺口退到距顶角 21.7mm，
    # 而 cornerZone=2.5R≈24.6mm，缺口的 4 个弧↔直线切点会混进来(kept=12 而非 8)。
    set w [expr {$maxx - $minx}]; set h [expr {$maxy - $miny}]
    set shortSide [expr {($w < $h) ? $w : $h}]
    # 四角区域半径 cornerZone：用圆角半径 R 收紧(真角切点距角≈1.5R；顶边扬声器缺口切点距顶角远得多)。
    # 取 2.5R 留余量；R 求取失败(≤0 或过大)时回退旧的 短边×0.35。
    set cornerR [::Glassmesh::findCornerRadius $solidid]
    if {$cornerR > 0 && $cornerR < $shortSide * 0.25} {
        set cornerZone [expr {$cornerR * 2.5}]
    } else {
        set cornerZone [expr {$shortSide * 0.35}]
    }
    # 圆弧尺度门限:四角圆角弧长≈(1.5~2)R，缺口/倒角的小圆角只有 0.2~0.6mm 级。
    # 相切点所在弧必须圆角级(≥0.5R)，否则是缺口圆角/碎弧的切点，不是四角切点。
    # R 求取失败时按短边 2% 兜底(圆角弧 ≫ 该值，缺口圆角 ≪ 该值)。
    set arcCut [expr {$cornerR > 0 ? $cornerR * 0.5 : $shortSide * 0.02}]
    set corners [list [list $minx $miny] [list $maxx $miny] [list $minx $maxy] [list $maxx $maxy]]

    set edges [lindex [hm_getsurfaceedges $botsid] 0]
    if {$::Glassmesh::debug} {
        puts "\[dbg\] 下面 bbox x=\[$minx,$maxx\] y=\[$miny,$maxy\] w=$w h=$h  R=$cornerR cornerZone=$cornerZone tol=$tol arcCut=$arcCut"
        puts "\[dbg\] 下面边界线数=[llength $edges]"
    }
    array unset ptType; array unset ptXY; array unset ptArcLen
    array set ptType {}; array set ptXY {}; array set ptArcLen {}
    set narc 0; set nline 0
    foreach lid $edges {
        if {[catch {set alen [hm_linelength $lid]}]} { continue }
        lassign [hm_getlinestartpoint $lid] sx sy sz
        lassign [hm_getlineendpoint   $lid] ex ey ez
        set chord [expr {sqrt(($ex-$sx)*($ex-$sx) + ($ey-$sy)*($ey-$sy) + ($ez-$sz)*($ez-$sz))}]
        set etype [expr {($alen > $chord * 1.001) ? "arc" : "line"}]   ;# 弧长>弦长 → 弧边
        if {$etype eq "arc"} { incr narc } else { incr nline }
        if {[catch {*createmark points 1 "by lines" $lid}]} { continue }
        foreach pid [hm_getmark points 1] {
            set px [hm_getvalue points id=$pid dataname=x]
            set py [hm_getvalue points id=$pid dataname=y]
            set pz [hm_getvalue points id=$pid dataname=z]
            set k [format "%.4f,%.4f,%.4f" $px $py $pz]
            lappend ptType($k) $etype
            set ptXY($k) [list $px $py]
            # 记录该硬点上最长的一条关联弧边长，用于按圆弧尺度过滤缺口圆角切点
            if {$etype eq "arc" && (![info exists ptArcLen($k)] || $alen > $ptArcLen($k))} {
                set ptArcLen($k) $alen
            }
        }
    }
    if {$::Glassmesh::debug} {
        puts "\[dbg\] 边分类: 弧边=$narc 直线边=$nline  唯一端点数=[array size ptType]"
    }

    # 过滤出四角相切点：弧↔直线相切 + 圆弧是圆角级 + 靠近 bbox 四角；按角分组存 cornerPts。
    set nMixed 0; set nSmallArc 0; set nNearCorner 0
    array unset cornerPts; array set cornerPts {}
    for {set ci 0} {$ci < 4} {incr ci} { set cornerPts($ci) {} }
    foreach k [array names ptType] {
        set types $ptType($k)
        set hasArc  [expr {[lsearch -exact $types arc]  >= 0}]
        set hasLine [expr {[lsearch -exact $types line] >= 0}]
        if {!($hasArc && $hasLine)} { continue }     ;# 必须 弧↔直线 相切
        incr nMixed
        set maxArc 0.0
        if {[info exists ptArcLen($k)]} { set maxArc $ptArcLen($k) }
        if {$maxArc < $arcCut} {
            incr nSmallArc
            if {$::Glassmesh::debug} {
                lassign $ptXY($k) dpx dpy
                puts "\[dbg\]   相切点但圆弧过小(缺口/倒角圆角，非四角切点): ($dpx,$dpy) 弧长=$maxArc < $arcCut"
            }
            continue
        }
        lassign $ptXY($k) px py
        set hit -1
        for {set ci 0} {$ci < 4} {incr ci} {
            lassign [lindex $corners $ci] tx ty
            if {abs($px-$tx) < $cornerZone && abs($py-$ty) < $cornerZone} { set hit $ci; break }
        }
        if {$hit < 0} {
            if {$::Glassmesh::debug} { puts "\[dbg\]   相切点但不靠角: ($px,$py) types=$types" }
            continue
        }              ;# 必须靠近 bbox 四角
        incr nNearCorner
        lassign [lindex $corners $hit] tx ty
        set d [expr {max(abs($px-$tx), abs($py-$ty))}]   ;# Chebyshev 距角，供每角取最近 2 个
        lappend cornerPts($hit) [list $d $px $py]
    }
    # 每角只保留距角最近的 2 个相切点。圆角↔直线切点距角≈R 量级；
    # 万一有圆角级的大弧碎段/缺口大圆角也混进某角，远的那些不是九宫格切面，不能留。
    set names4 {左下 右下 左上 右上}
    set keptPts {}; set perCorner {}
    for {set ci 0} {$ci < 4} {incr ci} {
        set pts [lsort -real -index 0 $cornerPts($ci)]
        if {[llength $pts] > 2} { set pts [lrange $pts 0 1] }
        lappend perCorner [format "%s=%d" [lindex $names4 $ci] [llength $pts]]
        foreach p $pts { lappend keptPts $p }
    }
    set kept [llength $keptPts]
    set xcuts {}; set ycuts {}
    foreach p $keptPts {
        lassign $p d px py
        if {$::Glassmesh::debug} { puts "\[dbg\]   命中相切点: ($px,$py) 距角=$d" }
        if {abs($px-$minx) > $tol && abs($px-$maxx) > $tol} { ::Glassmesh::_addUnique xcuts $px $tol }
        if {abs($py-$miny) > $tol && abs($py-$maxy) > $tol} { ::Glassmesh::_addUnique ycuts $py $tol }
    }
    if {$::Glassmesh::debug} {
        puts "\[dbg\] 弧+直线相切点=$nMixed 圆弧过小排除=$nSmallArc 靠四角=$nNearCorner  每角\[[join $perCorner { }]\] kept=$kept  xcuts=$xcuts ycuts=$ycuts"
    }
    # 圆角矩形四角各 2 个相切点 = 8 个，多/少都说明识别失败
    if {$kept != 8} {
        Message "$compName 四角相切硬点数=$kept，应为 8 个（4 圆角×2 切点），识别失败；每角=[join $perCorner { }]，缺口若带圆角请检查 arcCut=[format %.3f $arcCut]"
        return 0
    }
    # 每个轴只保留两侧各一条切面,不把上下圆角的坐标偏差当成额外一刀。
    set xcuts [::Glassmesh::gridCutPair $xcuts $minx $maxx $tol]
    set ycuts [::Glassmesh::gridCutPair $ycuts $miny $maxy $tol]

    # 实体中心(给切割面取面上一点)
    *createmark solids 1 "by comp" $compName
    set s2 [hm_getboundingbox solids 1 1 0 0]
    set cx [expr {([lindex $s2 0]+[lindex $s2 3])/2.0}]
    set cy [expr {([lindex $s2 1]+[lindex $s2 4])/2.0}]
    set cz [expr {([lindex $s2 2]+[lindex $s2 5])/2.0}]

    set ncut 0
    foreach px $xcuts {
        ::Glassmesh::splitByPlaneWithRetry $compName x $px $cx $cy $cz
        incr ncut
    }
    foreach py $ycuts {
        ::Glassmesh::splitByPlaneWithRetry $compName y $py $cx $cy $cz
        incr ncut
    }
    return $ncut
}

# 抑制单个 block 内部「相邻两面相切(非真实棱边)」的冗余分割缝，按 高度/宽度比(ldz/horiz) 分两类：
#   ① 侧面竖线 (高度差/线长 >= sideRatio，默认 0.49)：贯穿厚度的竖直缝 → 所有块都抑制。
#   ② 角块过渡弧面线 (高度差/线长 < sideRatio，矮平 = 浅过渡)：只在「角块」(isCornerBlock=1)里抑制，其余块保留。
#   爬升门控 ldz > 块厚 × zFrac：排除纯水平的面内线(ldz≈0)。
#   相切：相邻两面夹角接近 0°/180°(平滑) → 抑制；夹角明显(真实棱，如切割面/侧面 90°) → 保留。
# 批量抑制后相邻面合并、线号可能重编；每轮重新扫描，直到不再减少面数。
proc ::Glassmesh::suppressBlockSeams {solidid isCornerBlock {sideRatio 0.49} {angTol 5.0} {zFrac 0.02}} {
    *createmark solids 1 $solidid
    set sbb [hm_getboundingbox solids 1 1 0 0]
    set T [expr {[lindex $sbb 5] - [lindex $sbb 2]}]
    set zThresh [expr {$T * $zFrac}]   ;# 爬升门控：排除纯水平面内线

    # 注意 *edgesuppress 抑制后相邻面合并、线号重编：必须一次一条 + 立刻重扫，用线中点坐标去重。
    set count 0
    array unset doneA; array set doneA {}   ;# 已抑制线中点坐标 "x,y,z" (数组去重,避免 O(D) lsearch)
    while {1} {
        # 重新扫描该 solid 全部面的去重线集(数组去重,避免 O(L^2) lsearch)
        *createmark surfaces 1 "by solids" $solidid
        array unset seenA; array set seenA {}
        set seen {}
        foreach sid [hm_getmark surfaces 1] {
            *createmark lines 1 "by surface" $sid
            foreach lid [hm_getmark lines 1] {
                if {![info exists seenA($lid)]} { set seenA($lid) 1; lappend seen $lid }
            }
        }

        set target ""; set tkey ""; set tinfo ""
        foreach lid $seen {
            set twosurf [hm_getsurfacesfromedge $lid]
            if {[llength $twosurf] != 2} { continue }   ;# 自由边/外轮廓单面 → 跳过

            # 端点 Z 差 = 高度差 ldz（不用包围盒）
            lassign [hm_getlinestartpoint $lid] sx sy sz
            lassign [hm_getlineendpoint   $lid] ex ey ez
            set ldz [expr {abs($ez - $sz)}]
            if {$ldz <= $zThresh} { continue }   ;# 几乎不爬升(面内/水平线) → 保留

            # 高度差/线长 → 分类：>=sideRatio=侧面竖线(所有块)，<sideRatio=浅过渡(只角块)
            set llen [hm_linelength $lid]
            set ratio [expr {($llen < 1.0e-6) ? 1.0e9 : ($ldz / $llen)}]
            set isSide [expr {$ratio >= $sideRatio}]
            if {!$isSide && !$isCornerBlock} { continue }   ;# 浅过渡缝只在角块抑制

            # 线中点（去重键 + 夹角）
            if {[catch {set pc [hm_getcoordinatesofpointsonline $lid [list 0.5]]}]} { continue }
            lassign [lindex $pc 0] mx my mz

            # 相邻两面夹角：接近 0/180 = 相切(平滑) → 抑制；明显夹角 = 真实棱 → 保留
            set ang [hm_getsurfacesurfaceangle [lindex $twosurf 0] [lindex $twosurf 1] $mx $my $mz]
            set diff [expr {min(abs($ang), abs(180.0 - $ang))}]
            if {$diff >= $angTol} { continue }   ;# 真实棱边 → 保留

            set key [format "%.3f,%.3f,%.3f" $mx $my $mz]
            if {[info exists doneA($key)]} { continue }
            set target $lid; set tkey $key
            set tinfo "[expr {$isSide ? {侧} : {角}}] mid=([format %.2f $mx],[format %.2f $my],[format %.2f $mz]) Z=[format %.3f $ldz] L=[format %.3f $llen] r=[format %.3f $ratio] ang=[format %.2f $ang]"
            break
        }
        if {$target eq ""} { break }

        *edgesuppress $target
        set doneA($tkey) 1
        incr count
        if {$count > 2000} {
            puts "\[warn\] solid $solidid 抑制接缝超过 2000 条上限，可能存在未抑制的冗余缝"
            break
        }
    }
    return $count
}

# 入口：对已选中玻璃部件的所有块，抑制内部冗余厚度缝（切割之后单独执行）
proc ::Glassmesh::suppressGlassSeams {} {
    if {[llength $::Glassmesh::selectCompList]==0} {
        Message "未选择玻璃部件，请先点 挑选玻璃组件"
        return
    }
    set sum 0
    foreach c $::Glassmesh::selectCompList {
        ::Glassmesh::requirePhase $c {split seams} "抑制接缝"
    }
    foreach compName $::Glassmesh::selectCompList {
        # 玻璃整体 bbox → 判定哪些块是「角块」(bbox 同时贴到 X 极值和 Y 极值)
        *createmark solids 1 "by comp" $compName
        set gbb [hm_getboundingbox solids 1 1 0 0]
        set gminx [lindex $gbb 0]; set gminy [lindex $gbb 1]
        set gmaxx [lindex $gbb 3]; set gmaxy [lindex $gbb 4]
        # 判定容差要远小于圆角半径 R：贴到极值的块外侧面差≈0，内侧切割面在 gmin+R(差=R)。
        # 用整体尺寸的 0.1% (而非 2%)，避免把内侧切割面 gmin+R 误判成"贴到极值"。
        set tolx [expr {($gmaxx - $gminx) * 0.001}]
        set toly [expr {($gmaxy - $gminy) * 0.001}]

        set blocks [hm_getmark solids 1]
        foreach b $blocks {
            *createmark solids 1 $b
            set bb [hm_getboundingbox solids 1 1 0 0]
            *createmark surfaces 1 "by solids" $b
            set nsurf [llength [hm_getmark surfaces 1]]
            set touchX [expr {abs([lindex $bb 0]-$gminx) < $tolx || abs([lindex $bb 3]-$gmaxx) < $tolx}]
            set touchY [expr {abs([lindex $bb 1]-$gminy) < $toly || abs([lindex $bb 4]-$gmaxy) < $toly}]
            set isCorner [expr {$touchX && $touchY}]
            set n [::Glassmesh::suppressBlockSeams $b $isCorner]
            incr sum $n
        }
    }
    foreach c $::Glassmesh::selectCompList { ::Glassmesh::advancePhase $c seams }
}

# ===== 四角面识别：法向 + 邻近 =====
# 第1步：找所有竖直侧面（面中心处法向 Z 分量≈0）
# 切割/扫掠后产生的"内部面"(非外壳,须从所有分类中剔除,否则会混进侧面):
#   (a) 被 ≥2 个实体块共享的单一界面(如沿边框内侧的竖直切割面 172745/172815);
#   (b) 切割把界面复制成两张贴在同一平面、法线相互背对的面,各只属 1 块 → 块数判据看不见。
#       判据:两面 bbox 三向重叠 + 法线近乎反向平行(dot<-0.98) + 互相共面(中心到对方平面距≈0)。
#       这是"bbox 完全重合"的超集,即使两张面尺寸不同也能配上(如四角对角斜切面 103/117)。
# 真实外壳面(含扬声器缺口竖直墙)不存在这样一张反向贴面的伙伴 → 绝不会被误删;
# 比"法线朝外/贴到周边"更安全(后者会误删朝里/内缩的缺口墙)。
proc ::Glassmesh::findGlassInternalSurfs {compName} {
    *createmark solids 1 "by comp" $compName
    set blocks [hm_getmark solids 1]
    set gbb [hm_getboundingbox solids 1 1 0 0]
    set diag [expr {sqrt(pow([lindex $gbb 3]-[lindex $gbb 0],2)+pow([lindex $gbb 4]-[lindex $gbb 1],2)+pow([lindex $gbb 5]-[lindex $gbb 2],2))}]
    set tol [expr {$diag * 0.001}]   ;# 共面/重叠容差 ~0.1% 对角线

    array set cnt {}; set allSurfs {}
    foreach b $blocks {
        *createmark surfaces 1 "by solids" $b
        foreach sid [hm_getmark surfaces 1] {
            if {[info exists cnt($sid)]} { incr cnt($sid) } else { set cnt($sid) 1; lappend allSurfs $sid }
        }
    }

    array set isInt {}; array set bbOf {}; array set cenOf {}; array set nrmOf {}
    foreach sid $allSurfs {
        if {$cnt($sid) >= 2} { set isInt($sid) 1 }                ;# (a) 共享界面
        *createmark surfaces 2 $sid
        if {[catch {set bb [::Glassmesh::surfaceBounds $sid]}]} { continue }
        set bbOf($sid) $bb
        set cx [expr {([lindex $bb 0]+[lindex $bb 3])/2.0}]
        set cy [expr {([lindex $bb 1]+[lindex $bb 4])/2.0}]
        set cz [expr {([lindex $bb 2]+[lindex $bb 5])/2.0}]
        set cenOf($sid) [list $cx $cy $cz]
        set nx 0.0; set ny 0.0; set nz 0.0
        catch {set nrm [hm_getsurfacenormalatcoordinate $sid $cx $cy $cz]; set nx [lindex $nrm 3]; set ny [lindex $nrm 4]; set nz [lindex $nrm 5]}
        set nrmOf($sid) [list $nx $ny $nz]
    }

    # (b) 共面 + bbox 三向重叠 + 法线反向平行 的两张面 → 切割界面(每块各留一张),双方都标记
    set ids [array names bbOf]; set n [llength $ids]
    for {set i 0} {$i < $n} {incr i} {
        set a [lindex $ids $i]
        lassign $bbOf($a) ax0 ay0 az0 ax1 ay1 az1
        lassign $cenOf($a) acx acy acz
        lassign $nrmOf($a) anx any anz
        for {set j [expr {$i+1}]} {$j < $n} {incr j} {
            set b [lindex $ids $j]
            lassign $bbOf($b) bx0 by0 bz0 bx1 by1 bz1
            if {$ax1 < $bx0-$tol || $bx1 < $ax0-$tol} { continue }
            if {$ay1 < $by0-$tol || $by1 < $ay0-$tol} { continue }
            if {$az1 < $bz0-$tol || $bz1 < $az0-$tol} { continue }
            lassign $nrmOf($b) bnx bny bnz
            if {[expr {$anx*$bnx+$any*$bny+$anz*$bnz}] > -0.98} { continue }   ;# 需近乎反向平行
            lassign $cenOf($b) bcx bcy bcz
            set dist [expr {abs($anx*($bcx-$acx)+$any*($bcy-$acy)+$anz*($bcz-$acz))}]
            if {$dist > $tol} { continue }                                    ;# 需共面
            set isInt($a) 1; set isInt($b) 1
        }
    }

    set out {}
    foreach sid $allSurfs { if {[info exists isInt($sid)]} { lappend out $sid } }
    return $out
}

proc ::Glassmesh::findGlassSideSurfs {compName {nzTol 0.01} {flatNzCut 0.99} {internal ""}} {
    if {$internal eq ""} { set internal [::Glassmesh::findGlassInternalSurfs $compName] }
    *createmark solids 1 "by comp" $compName
    set blocks [hm_getmark solids 1]
    # 全局 Z 范围:用于"坐在底面上且有 Z 跨度 → 下倒角面"的补收判据
    set gbb [hm_getboundingbox solids 1 1 0 0]
    set gzmin [lindex $gbb 2]; set gzmax [lindex $gbb 5]
    set zTolBot [expr {abs($gzmax-$gzmin)*0.02}]
    if {$zTolBot <= 0.0} { set zTolBot 1.0e-6 }
    set seen {}; set sideSurfs {}
    foreach b $blocks {
        *createmark surfaces 1 "by solids" $b
        foreach sid [hm_getmark surfaces 1] {
            if {[lsearch -exact $seen $sid] >= 0} { continue }
            lappend seen $sid
            if {[lsearch -exact $internal $sid] >= 0} { continue }   ;# 内部切割面 → 非侧面
            *createmark surfaces 2 $sid
            if {[catch {set sb [::Glassmesh::surfaceBounds $sid]}]} { continue }
            set cx [expr {([lindex $sb 0] + [lindex $sb 3]) / 2.0}]
            set cy [expr {([lindex $sb 1] + [lindex $sb 4]) / 2.0}]
            set cz [expr {([lindex $sb 2] + [lindex $sb 5]) / 2.0}]
            set dx [expr {[lindex $sb 3] - [lindex $sb 0]}]
            set dy [expr {[lindex $sb 4] - [lindex $sb 1]}]
            # 3x3 网格采样，取 |nz| 最大值：竖直面处处 nz≈0，平面/圆角面总有近水平采样点
            set xs [list $cx [expr {$cx - 0.3*$dx}] [expr {$cx + 0.3*$dx}]]
            set ys [list $cy [expr {$cy - 0.3*$dy}] [expr {$cy + 0.3*$dy}]]
            set maxnz 0.0
            foreach xx $xs {
                foreach yy $ys {
                    if {[catch {set nrm [hm_getsurfacenormalatcoordinate $sid $xx $yy $cz]}]} { continue }
                    set anz [expr {abs([lindex $nrm 5])}]
                    if {$anz > $maxnz} { set maxnz $anz }
                }
            }
            # 中心处 |nz|：纯水平上/下表面≈1；侧壁顶端窄斜条、四角小碎片 <0.99 → 归侧面
            set cnz 1.0
            if {![catch {set cnrm [hm_getsurfacenormalatcoordinate $sid $cx $cy $cz]}]} {
                set cnz [expr {abs([lindex $cnrm 5])}]
            }
            # 下倒角面补收:坐在底面上(Zmin≈全局Zmin)且 Z 有跨度 → 下倒角面,不是平底面。
            # 倒圆角的角部面 bbox 中心不在面上,maxnz=cnz=1.0 与平底面完全相同,只能靠 Z 跨度区分。
            # 顶部过渡弧面 Z 也有跨度,但 Zmin 远离底面,不会被误收。
            set onBottom [expr {abs([lindex $sb 2] - $gzmin) <= $zTolBot}]
            set zSpan [expr {[lindex $sb 5] - [lindex $sb 2]}]
            set botChamfer [expr {$onBottom && $zSpan > $zTolBot}]
            # 上倒角面对称补收:上倒角面(如 ADS-CG 顶边 Z[-0.21,-0.11]、nz≈0.96 的 45° 斜面)
            # 法向接近水平,按 maxnz/cnz 判会被当成上表面错收进 faceSurfsTop,
            # 步骤3 投影把倒角网格投到平面区 → 侧面塌陷/层数错。
            # 判据用 Z 跨度(与 botChamfer 对称):跨度超过 2% 总厚度的非平面条带都不是上/下表面。
            # 真正的上/下表面 Z 跨度≈0(平面),纯侧面靠 maxnz<tol 已收,不受影响。
            set topChamfer [expr {!$onBottom && $zSpan > $zTolBot}]
            if {$maxnz < $nzTol || $cnz < $flatNzCut || $botChamfer || $topChamfer} { lappend sideSurfs $sid }
        }
    }
    return $sideSurfs
}

# 面是否弯曲：沿 XY 采样法线,水平分量方向变化大→弯曲(玻璃本体圆角侧面);平面(切缝面/直线边)法线恒定→0
proc ::Glassmesh::isCurvedSurf {sid {angTol 15.0}} {
    *createmark surfaces 2 $sid
    if {[catch {set sb [::Glassmesh::surfaceBounds $sid]}]} { return 0 }
    set x0 [lindex $sb 0]; set y0 [lindex $sb 1]
    set x1 [lindex $sb 3]; set y1 [lindex $sb 4]
    set cz [expr {([lindex $sb 2] + [lindex $sb 5]) / 2.0}]
    set dx [expr {$x1 - $x0}]; set dy [expr {$y1 - $y0}]
    set nrms {}
    for {set k 0} {$k <= 4} {incr k} {
        set f [expr {$k / 4.0}]
        set px [expr {$x0 + $f*$dx}]; set py [expr {$y0 + $f*$dy}]
        if {[catch {set nrm [hm_getsurfacenormalatcoordinate $sid $px $py $cz]}]} { continue }
        set nx [lindex $nrm 3]; set ny [lindex $nrm 4]
        set m [expr {sqrt($nx*$nx + $ny*$ny)}]
        if {$m < 1e-9} { continue }
        lappend nrms [list [expr {$nx/$m}] [expr {$ny/$m}]]
    }
    set n [llength $nrms]
    if {$n < 2} { return 0 }
    set maxang 0.0
    for {set i 0} {$i < $n} {incr i} {
        for {set j [expr {$i+1}]} {$j < $n} {incr j} {
            lassign [lindex $nrms $i] ax ay
            lassign [lindex $nrms $j] bx by
            set d [expr {$ax*$bx + $ay*$by}]
            if {$d > 1.0} { set d 1.0 } elseif {$d < -1.0} { set d -1.0 }
            set ang [expr {acos($d) * 57.2957795}]
            if {$ang > $maxang} { set maxang $ang }
        }
    }
    return [expr {$maxang > $angTol}]
}

# 下弯门限 = 厚度×0.1,沿用 findBottomSurf 的"面Z高 < 厚度10% 视为平面";取不到包围盒返回 0.0
proc ::Glassmesh::flatCutOf {compName} {
    *createmark comps 1 $compName
    if {[catch {set bb [hm_getboundingbox comps 1 2 0 0]}]} { return 0.0 }
    return [expr {([lindex $bb 5] - [lindex $bb 2]) * 0.1}]
}

# 上表面面组二分 -> {平面 过渡圆弧面 圆弧面判据说明 下弯门限}
# 圆弧面 = 两个判据取或:① isCurvedSurf 法线水平方位扫角 >15°(四角过渡面)
#                        ② 面Z高 > 下弯门限(沿直边竖直下弯的边条面)
# 只用 ① 会漏 ②:直边边条面法线水平方位恒定,内侧接近平面处水平分量趋零、方位角只是数值噪声,
# 换个 stp 结论就翻。漏判的面会进步骤3 投影,而玻璃上大下小、上下 XY 轮廓不重合,
# 最外圈节点投到下表面边界之外 → 单元丢失挤扁。
proc ::Glassmesh::splitTopFlatArc {compName} {
    set flatCut [::Glassmesh::flatCutOf $compName]
    set flat {}; set arc {}; set why {}
    foreach sid $::Glassmesh::faceSurfsTop($compName) {
        set curved 0
        catch {set curved [::Glassmesh::isCurvedSurf $sid]}
        set reason "azimuth"
        if {!$curved && $flatCut > 0.0} {
            *createmark surfaces 2 $sid
            if {![catch {set bb [::Glassmesh::surfaceBounds $sid]}]} {
                set dz [expr {[lindex $bb 5] - [lindex $bb 2]}]
                if {$dz > $flatCut} { set curved 1; set reason [format "dz=%.4f" $dz] }
            }
        }
        if {$curved} {
            lappend arc $sid
            lappend why [format "%s(%s)" $sid $reason]
        } else {
            lappend flat $sid
        }
    }
    return [list $flat $arc $why $flatCut]
}

# 四角"玻璃本体圆角侧面" = sideSurfs 中弯曲且法线朝外(背离玻璃中心)者
# 排除内部弧形切缝面(同样弯曲,但法线朝里)。每角应得 1 个,共 4 个
proc ::Glassmesh::cornerRoundSideSurfs {compName} {
    if {[info exists ::Glassmesh::cornerSideSurfs($compName)]} {
        return $::Glassmesh::cornerSideSurfs($compName)
    }
    if {![info exists ::Glassmesh::sideSurfs($compName)]} { return {} }
    *createmark solids 1 "by comp" $compName
    set gbb [hm_getboundingbox solids 1 1 0 0]
    set gcx [expr {([lindex $gbb 0] + [lindex $gbb 3]) / 2.0}]
    set gcy [expr {([lindex $gbb 1] + [lindex $gbb 4]) / 2.0}]
    set out {}
    foreach sid $::Glassmesh::sideSurfs($compName) {
        if {![::Glassmesh::isCurvedSurf $sid]} { continue }
        *createmark surfaces 2 $sid
        if {[catch {set sb [::Glassmesh::surfaceBounds $sid]}]} { continue }
        set scx [expr {([lindex $sb 0] + [lindex $sb 3]) / 2.0}]
        set scy [expr {([lindex $sb 1] + [lindex $sb 4]) / 2.0}]
        set scz [expr {([lindex $sb 2] + [lindex $sb 5]) / 2.0}]
        if {[catch {set nrm [hm_getsurfacenormalatcoordinate $sid $scx $scy $scz]}]} { continue }
        set nx [lindex $nrm 3]; set ny [lindex $nrm 4]
        # 法线朝外: 与 (面中心 - 玻璃中心) 同向(点积>0)
        if {[expr {$nx*($scx-$gcx) + $ny*($scy-$gcy)}] > 0} { lappend out $sid }
    }
    set ::Glassmesh::cornerSideSurfs($compName) $out
    return $out
}

# 第2、3步：四角邻近面 − 竖直侧面 = 四角面（不依赖弧线，加硬点后仍可用）
proc ::Glassmesh::findGlassCornerSurfsByArc {compName {nzTol 0.01} {zoneFrac 0.35} {sideSurfs ""} {internal ""}} {
    if {$sideSurfs eq ""} { set sideSurfs [::Glassmesh::findGlassSideSurfs $compName $nzTol] }
    if {$internal eq ""} { set internal [::Glassmesh::findGlassInternalSurfs $compName] }

    *createmark solids 1 "by comp" $compName
    set blocks [hm_getmark solids 1]
    set gbb [hm_getboundingbox solids 1 1 0 0]
    set minx [lindex $gbb 0]; set miny [lindex $gbb 1]
    set maxx [lindex $gbb 3]; set maxy [lindex $gbb 4]
    set w [expr {$maxx - $minx}]; set h [expr {$maxy - $miny}]
    set cz [expr {(($w < $h) ? $w : $h) * $zoneFrac}]
    set corners [list [list $minx $miny] [list $maxx $miny] [list $minx $maxy] [list $maxx $maxy]]
    set names {左下 右下 左上 右上}
    set result [list {} {} {} {}]

    set seen {}
    foreach b $blocks {
        *createmark surfaces 1 "by solids" $b
        foreach sid [hm_getmark surfaces 1] {
            if {[lsearch -exact $seen $sid] >= 0} { continue }
            lappend seen $sid
            if {[lsearch -exact $sideSurfs $sid] >= 0} { continue }   ;# 减去竖直侧面
            if {[lsearch -exact $internal $sid] >= 0} { continue }    ;# 减去内部切割面
            *createmark surfaces 2 $sid
            if {[catch {set sb [::Glassmesh::surfaceBounds $sid]}]} { continue }
            set dx [expr {[lindex $sb 3] - [lindex $sb 0]}]
            set dy [expr {[lindex $sb 4] - [lindex $sb 1]}]
            if {$dx >= $cz || $dy >= $cz} { continue }   ;# 某向很长 → 中心面/沿边长条 → 排除
            set scx [expr {([lindex $sb 0] + [lindex $sb 3]) / 2.0}]
            set scy [expr {([lindex $sb 1] + [lindex $sb 4]) / 2.0}]
            for {set ci 0} {$ci < 4} {incr ci} {
                lassign [lindex $corners $ci] tx ty
                if {abs($scx - $tx) < $cz && abs($scy - $ty) < $cz} {
                    set sub [lindex $result $ci]; lappend sub $sid; lset result $ci $sub
                    break
                }
            }
        }
    }

    set total 0
    for {set ci 0} {$ci < 4} {incr ci} {
        set sub [lindex $result $ci]
        incr total [llength $sub]
    }
    return $result
}

# 剩余玻璃表面 = 全部面 − 竖直侧面(nz≈0) − 四角面，按中厚分上/下两组
# 返回 {topList bottomList sideList}；圆角弧面 nz≠0 → 留在剩余面里
proc ::Glassmesh::findGlassFaceSurfs {compName cornerFlat {nzTol 0.01} {sideSurfs ""} {internal ""}} {
    if {$sideSurfs eq ""} { set sideSurfs [::Glassmesh::findGlassSideSurfs $compName $nzTol] }
    if {$internal eq ""} { set internal [::Glassmesh::findGlassInternalSurfs $compName] }

    *createmark solids 1 "by comp" $compName
    set blocks [hm_getmark solids 1]
    set gbb [hm_getboundingbox solids 1 1 0 0]
    set midz [expr {([lindex $gbb 2] + [lindex $gbb 5]) / 2.0}]

    set seen {}; set topList {}; set botList {}
    foreach b $blocks {
        *createmark surfaces 1 "by solids" $b
        foreach sid [hm_getmark surfaces 1] {
            if {[lsearch -exact $seen $sid] >= 0} { continue }
            lappend seen $sid
            if {[lsearch -exact $sideSurfs $sid] >= 0} { continue }   ;# 去竖直侧面
            if {[lsearch -exact $internal $sid] >= 0} { continue }    ;# 去内部切割面
            if {[lsearch -exact $cornerFlat $sid] >= 0} { continue }  ;# 去四角面
            *createmark surfaces 2 $sid
            if {[catch {set sb [::Glassmesh::surfaceBounds $sid]}]} { continue }
            set scz [expr {([lindex $sb 2] + [lindex $sb 5]) / 2.0}]
            if {$scz >= $midz} { lappend topList $sid } else { lappend botList $sid }
        }
    }
    return [list $topList $botList $sideSurfs]
}

# 一组 {sid area} 里：优先选带主圆弧边界的角平面，其余=边缘/残余面。
# 内偏切割后角块会多出一块无弧外圈平面，不能仅按面积选择。
proc ::Glassmesh::splitPlaneEdge {pairs} {
    set best -1; set bestA -1; set bestStructure -1; set bestArc -1.0
    foreach p $pairs {
        lassign $p sid a
        set maxArc 0.0
        foreach lid [::Glassmesh::surfEdgeLines $sid] {
            if {[::Glassmesh::isArcLine $lid]} {set maxArc [expr {max($maxArc,[hm_linelength $lid])}]}
        }
        lassign [::Glassmesh::cornerPlaneBoundaryChains $sid] arcLines radialLines
        set structure [expr {[llength $arcLines]==1 ? 1 : 0}]
        if {$structure>$bestStructure || ($structure==$bestStructure && ($maxArc>$bestArc+1.0e-8 || (abs($maxArc-$bestArc)<=1.0e-8 && $a>$bestA)))} {
            set bestStructure $structure; set bestArc $maxArc; set bestA $a; set best $sid
        }
    }
    set edges {}
    foreach p $pairs { lassign $p sid a; if {$sid != $best} { lappend edges $sid } }
    return [list $best $edges]
}

# 入口：识别四角面 + 剩余上/下表面，结果存命名空间数组
proc ::Glassmesh::markCornerSurfsByArc {} {
    if {[llength $::Glassmesh::selectCompList]==0} {
        Message "未选择玻璃部件，请先点 挑选玻璃组件"
        return
    }
    set names {左下 右下 左上 右上}
    foreach compName $::Glassmesh::selectCompList {
        # 内部切割面(被≥2块共享)先算一次;竖直侧面只算一次,一起传给下面识别函数
        set internal [::Glassmesh::findGlassInternalSurfs $compName]
        set sideSurfs [::Glassmesh::findGlassSideSurfs $compName 0.01 0.99 $internal]
        catch {unset ::Glassmesh::cornerSideSurfs($compName)}   ;# 侧面重算,清四角侧面缓存

        set cres [::Glassmesh::findGlassCornerSurfsByArc $compName 0.01 0.35 $sideSurfs $internal]
        set cornerFlat {}
        foreach sub $cres { foreach s $sub { lappend cornerFlat $s } }
        set ::Glassmesh::cornerSurfs($compName) $cornerFlat

        lassign [::Glassmesh::findGlassFaceSurfs $compName $cornerFlat 0.01 $sideSurfs $internal] topList botList
        set ::Glassmesh::faceSurfsTop($compName)    $topList
        set ::Glassmesh::faceSurfsBottom($compName) $botList
        set ::Glassmesh::sideSurfs($compName)       $sideSurfs

        # 四角面分类：每角 上3/下3，每半再分 角平面(面积最大)/边缘弧面(其余2)
        *createmark solids 1 "by comp" $compName
        set gbb [hm_getboundingbox solids 1 1 0 0]
        set midz [expr {([lindex $gbb 2] + [lindex $gbb 5]) / 2.0}]
        set cEdgeTop {}; set cEdgeBot {}; set cPlaneTop {}; set cPlaneBot {}
        set cornerClass {}
        for {set ci 0} {$ci < 4} {incr ci} {
            set topF {}; set botF {}
            foreach sid [lindex $cres $ci] {
                *createmark surfaces 2 $sid
                if {[catch {set sb [::Glassmesh::surfaceBounds $sid]}]} { continue }
                set scz [expr {([lindex $sb 2] + [lindex $sb 5]) / 2.0}]
                set area 0.0; catch {set area [hm_getareaofsurface surfs $sid]}
                if {$scz >= $midz} { lappend topF [list $sid $area] } else { lappend botF [list $sid $area] }
            }
            lassign [::Glassmesh::splitPlaneEdge $topF] pT eT
            lassign [::Glassmesh::splitPlaneEdge $botF] pB eB
            lappend cPlaneTop $pT; lappend cPlaneBot $pB
            foreach e $eT { lappend cEdgeTop $e }
            foreach e $eB { lappend cEdgeBot $e }
            lappend cornerClass [list $pT $eT $pB $eB]
        }
        set ::Glassmesh::cornerEdgeTop($compName)     $cEdgeTop
        set ::Glassmesh::cornerEdgeBottom($compName)  $cEdgeBot
        set ::Glassmesh::cornerPlaneTop($compName)    $cPlaneTop
        set ::Glassmesh::cornerPlaneBottom($compName) $cPlaneBot
        set ::Glassmesh::cornerClass($compName)       $cornerClass

    }
}

# 取面的真实边界线：hm_getsurfaceedges(包围线) ∩ "by surface"(含已抑制线) → 排除抑制线
proc ::Glassmesh::surfEdgeLines {sid} {
    set edges [lindex [hm_getsurfaceedges $sid] 0]
    *createmark lines 1 "by surface" $sid
    set bysurf [hm_getmark lines 1]
    set result {}
    foreach l $edges {
        if {[lsearch -exact $bysurf $l] >= 0} { lappend result $l }
    }
    return $result
}

# 取面 sid 的相邻面集合(去掉自身)
proc ::Glassmesh::neighborSurfs {sid} {
    set nb {}
    foreach lid [::Glassmesh::surfEdgeLines $sid] {
        foreach s [hm_getsurfacesfromedge $lid] {
            if {$s != $sid && [lsearch -exact $nb $s] < 0} { lappend nb $s }
        }
    }
    return $nb
}

# 线是否为弧线：弧长 > 弦长×arcTol(直线两者相等)
proc ::Glassmesh::isArcLine {lid {arcTol 1.001}} {
    if {[catch {set alen [hm_linelength $lid]}]} { return 0 }
    lassign [hm_getlinestartpoint $lid] sx sy sz
    lassign [hm_getlineendpoint   $lid] ex ey ez
    set chord [expr {sqrt(($ex-$sx)*($ex-$sx)+($ey-$sy)*($ey-$sy)+($ez-$sz)*($ez-$sz))}]
    if {$chord <= 1.0e-9} { return 0 }
    return [expr {$alen > $chord * $arcTol}]
}

# 取面 sid 的弧形边界线(真实边界线中弧长>弦长者)
proc ::Glassmesh::arcEdgesOfSurf {sid} {
    set out {}
    foreach lid [::Glassmesh::surfEdgeLines $sid] {
        if {[::Glassmesh::isArcLine $lid]} { lappend out $lid }
    }
    return $out
}

# 取面 sid 的直线边界线(非弧的真实边界线)
proc ::Glassmesh::straightEdgesOfSurf {sid} {
    set out {}
    foreach lid [::Glassmesh::surfEdgeLines $sid] {
        if {![::Glassmesh::isArcLine $lid]} { lappend out $lid }
    }
    return $out
}

# 线是否水平(两端点 Z 差 ≤ zTol):区分侧面堆叠水平圆角弧 与 倒角面竖向短侧边(倒角轮廓弧)
proc ::Glassmesh::isHorizontalLine {lid zTol} {
    lassign [hm_getlinestartpoint $lid] sx sy sz
    lassign [hm_getlineendpoint   $lid] ex ey ez
    return [expr {abs($ez-$sz) <= $zTol}]
}

# 取面 sid 的"侧边"= 排除绕角的水平圆角弧(既是弧又水平)后剩下的边界线。
# 留下径向短侧边,不论其为直线(下边缘弧面)还是带小弧度(上边缘弧面)——它们径向爬 Z,非水平。
proc ::Glassmesh::sideEdgesOfSurf {sid zTol} {
    set out {}
    foreach lid [::Glassmesh::surfEdgeLines $sid] {
        if {[::Glassmesh::isArcLine $lid] && [::Glassmesh::isHorizontalLine $lid $zTol]} { continue }
        lappend out $lid
    }
    return $out
}

# 线是否竖直:方向近乎平行 (0,0,1) —— 水平位移/线长 ≤ ratioTol(默认 ~3°)。
# 纯侧面绕角段两端的竖边方向正是 (0,0,1);倒角侧边(斜向)、半径线/水平环弧(水平)比值大→排除。
proc ::Glassmesh::isVerticalLine {lid {ratioTol 0.05}} {
    lassign [hm_getlinestartpoint $lid] sx sy sz
    lassign [hm_getlineendpoint   $lid] ex ey ez
    set dx [expr {$ex-$sx}]; set dy [expr {$ey-$sy}]; set dz [expr {$ez-$sz}]
    set len [expr {sqrt($dx*$dx+$dy*$dy+$dz*$dz)}]
    if {$len <= 1.0e-9} { return 0 }
    return [expr {(sqrt($dx*$dx+$dy*$dy)/$len) <= $ratioTol}]
}

# 找四角"硬点弧边/线"(供加硬点用)。每角取:
#   ① 侧面堆叠水平圆角弧:角部 3 张弯曲侧面(上倒角/纯侧面/下倒角)的弧边,只留"水平"的
#      (两端 Z 相同);倒角面竖向短侧边(倒角轮廓弧,两端有 Z 落差)→ 排除。
#   ② 上/下 1/4 圆角平面:1/4 圆弧边 + 2 条半径直线。
#   ③ 上/下 四角边缘弧面:侧边(排除水平环弧后剩下的边,含带小弧度的侧边)。
#   ④ 侧面竖边:角部弯曲侧面的直线竖边(纯侧面绕角段两端各 1,共 2 条/角)。
# 依赖 markCornerSurfsByArc 分类数组(sideSurfs/cornerPlaneTop/Bottom/cornerClass)。
# 角部外侧面按局部bbox和 XY 位置归四角(与 cornerPlane 同角序:左下/右下/左上/右上)。
# 返回按角: { {sideFaces sArcs arcT arcB radT radB edgeSideT edgeSideB sVert} × 4 }
proc ::Glassmesh::findCornerHardEdges {compName {zFrac 0.05}} {
    if {![info exists ::Glassmesh::sideSurfs($compName)]
        || ![info exists ::Glassmesh::cornerPlaneTop($compName)]
        || ![info exists ::Glassmesh::cornerPlaneBottom($compName)]
        || ![info exists ::Glassmesh::cornerClass($compName)]} {
        return {}
    }
    *createmark solids 1 "by comp" $compName
    set gbb [hm_getboundingbox solids 1 1 0 0]
    set minx [lindex $gbb 0]; set miny [lindex $gbb 1]
    set maxx [lindex $gbb 3]; set maxy [lindex $gbb 4]
    set w [expr {$maxx-$minx}]; set h [expr {$maxy-$miny}]
    set zone [expr {(($w<$h)?$w:$h)*0.35}]
    set zTol [expr {([lindex $gbb 5]-[lindex $gbb 2])*$zFrac}]
    set corners [list [list $minx $miny] [list $maxx $miny] [list $minx $maxy] [list $maxx $maxy]]

    # 角部外侧面按局部bbox与XY位置归角;法向采样近似平面也不能漏掉过渡面。
    array set sideByCorner {}
    for {set ci 0} {$ci < 4} {incr ci} { set sideByCorner($ci) {} }
    foreach sid $::Glassmesh::sideSurfs($compName) {
        *createmark surfaces 2 $sid
        if {[catch {set sb [::Glassmesh::surfaceBounds $sid]}]} { continue }
        if {[lindex $sb 3]-[lindex $sb 0] >= $zone
            || [lindex $sb 4]-[lindex $sb 1] >= $zone} { continue }
        set scx [expr {([lindex $sb 0]+[lindex $sb 3])/2.0}]
        set scy [expr {([lindex $sb 1]+[lindex $sb 4])/2.0}]
        for {set ci 0} {$ci < 4} {incr ci} {
            lassign [lindex $corners $ci] tx ty
            if {abs($scx-$tx)<$zone && abs($scy-$ty)<$zone} { lappend sideByCorner($ci) $sid; break }
        }
    }

    set cc $::Glassmesh::cornerClass($compName)
    set planeTopList $::Glassmesh::cornerPlaneTop($compName)
    set planeBotList $::Glassmesh::cornerPlaneBottom($compName)
    set result {}
    for {set ci 0} {$ci < 4} {incr ci} {
        lassign [lindex $cc $ci] pT eT pB eB

        # ① 侧面堆叠水平圆角弧(3 张弯曲侧面弧边,只留水平的;竖向短弧=倒角侧边→排除,去重)
        set sArcs {}
        foreach sid $sideByCorner($ci) {
            foreach lid [::Glassmesh::arcEdgesOfSurf $sid] {
                if {![::Glassmesh::isHorizontalLine $lid $zTol]} { continue }
                if {[lsearch -exact $sArcs $lid] < 0} { lappend sArcs $lid }
            }
        }

        # ② 上/下 1/4 圆角平面:弧边 + 半径直线
        set arcT {}; set radT {}
        if {[string is integer -strict $pT] && $pT>0} {
            lassign [::Glassmesh::cornerPlaneBoundaryChains $pT] arcT radT
        }
        set arcB {}; set radB {}
        if {[string is integer -strict $pB] && $pB>0} {
            lassign [::Glassmesh::cornerPlaneBoundaryChains $pB] arcB radB
        }

        # ③ 上/下 四角边缘弧面的侧边(排除水平环弧后剩下的边,含带小弧度的侧边,去重)
        set edgeSideT {}
        foreach sid $eT {
            if {![string is integer -strict $sid] || $sid<=0} { continue }
            foreach lid [::Glassmesh::sideEdgesOfSurf $sid $zTol] {
                if {[lsearch -exact $edgeSideT $lid] < 0} { lappend edgeSideT $lid }
            }
        }
        set edgeSideB {}
        foreach sid $eB {
            if {![string is integer -strict $sid] || $sid<=0} { continue }
            foreach lid [::Glassmesh::sideEdgesOfSurf $sid $zTol] {
                if {[lsearch -exact $edgeSideB $lid] < 0} { lappend edgeSideB $lid }
            }
        }

        # ④ 侧面竖边:角部弯曲侧面的直线竖边(纯侧面两端各 1;倒角侧边是弧→排除,去重)
        set sVert {}
        foreach sid $sideByCorner($ci) {
            foreach lid [::Glassmesh::surfEdgeLines $sid] {
                if {[::Glassmesh::isArcLine $lid]} { continue }
                if {![::Glassmesh::isVerticalLine $lid]} { continue }
                if {[lsearch -exact $sVert $lid] < 0} { lappend sVert $lid }
            }
        }

        # 上/下过渡面也可能被归入弯曲侧面,不能只从 eT/eB 取侧边。
        # 排除水平环弧与组4竖边,其余短轮廓边按面中心Z归到组2。
        set midz [expr {([lindex $gbb 2] + [lindex $gbb 5]) / 2.0}]
        foreach sid $sideByCorner($ci) {
            if {[catch {set sb [::Glassmesh::surfaceBounds $sid]}]} { continue }
            set scz [expr {([lindex $sb 2] + [lindex $sb 5]) / 2.0}]
            foreach lid [::Glassmesh::sideEdgesOfSurf $sid $zTol] {
                if {[lsearch -exact $sVert $lid] >= 0} { continue }
                if {$scz >= $midz} {
                    if {[lsearch -exact $edgeSideT $lid] < 0} { lappend edgeSideT $lid }
                } else {
                    if {[lsearch -exact $edgeSideB $lid] < 0} { lappend edgeSideB $lid }
                }
            }
        }

        lappend result [list $sideByCorner($ci) $sArcs $arcT $arcB $radT $radB $edgeSideT $edgeSideB $sVert]
    }
    return $result
}
# 只读诊断报告(reportCornerHardEdges / reportSideJudge / reportFaceClassification 等)
# 已拆到同目录 Glassmesh_debug.tcl,由 ::Glassmesh::loadDebugReports 按需加载。
# reportNotchFaces 是缺口面识别的主链依赖,仍保留在本文件。

# 保留历史过程名;返回内部硬点基数 N=floor(长度/四角尺寸),不是分段数。
# 长度和尺寸必须为有限正数;N=0允许,不默默 ceil/补偶/封顶。
proc ::Glassmesh::cornerRadialSegmentCount {length size} {
    foreach value [list $length $size] {
        if {![string is double -strict $value] || [catch {expr {$value > 0 && $value < Inf}} valid] || !$valid} {error "径向长度和四角尺寸必须是有限正数"}
    }
    return [expr {int(floor(double($length)/double($size)))}]
}

# 弧内部硬点数 = floor(本角两直边共同内部硬点数 N * 加密系数)。
# 三参数 length 指径向长度,不是弧长;四参数显式硬点基数保持兼容。
# 同角上下弧及侧面水平弧同数；取整后奇数不变，偶数硬点加1。
proc ::Glassmesh::cornerArcPointCount {length size factor {straightPoints {}}} {
    if {$straightPoints eq {}} {set straightPoints [::Glassmesh::cornerRadialSegmentCount $length $size]}
    if {![string is integer -strict $straightPoints] || $straightPoints < 0} {error "直角边硬点数必须是非负整数"}
    if {![string is double -strict $factor] || [catch {expr {$factor > 0 && $factor < Inf}} valid] || !$valid} {error "角圆弧加密系数必须是有限正数"}
    set points [expr {int(floor($straightPoints * double($factor)))}]
    if {$points % 2 == 0} {incr points}
    return $points
}

# Pure hardpoint plan: both rays use N from this corner's shorter length.
# Generation does not certify Mapping blocks or change the requested boundary.
proc ::Glassmesh::cornerSegmentPlan {length1 length2 size factor} {
    set n1 [::Glassmesh::cornerRadialSegmentCount $length1 $size]
    set n2 [::Glassmesh::cornerRadialSegmentCount $length2 $size]
    set n [expr {min($n1,$n2)}]
    set radial [expr {$n+1}]
    set arcPoints [::Glassmesh::cornerArcPointCount 0 0 $factor $n]
    return [dict create originalRadials [list $radial $radial] originalPoints [list $n $n] arcPoints $arcPoints counts [list $radial $radial [expr {$arcPoints+1}]] corrected -1]
}

# Canonical XY ray order: X-like first, then signed angle for diagonal ties.
proc ::Glassmesh::radialDirectionBefore {origin end1 end2} {
    lassign $origin x y
    lassign $end1 x1 y1; lassign $end2 x2 y2
    set a [expr {atan2(abs($y1-$y),abs($x1-$x))}]
    set b [expr {atan2(abs($y2-$y),abs($x2-$x))}]
    if {$a != $b} {return [expr {$a < $b}]}
    return [expr {atan2($y1-$y,$x1-$x) < atan2($y2-$y,$x2-$x)}]
}
proc ::Glassmesh::cornerLineGroups {lines} {
    set segments {}
    foreach lid $lines {
        if {[catch {lassign [hm_getlinestartpoint $lid] ax ay az}]} {continue}
        if {[catch {lassign [hm_getlineendpoint $lid] bx by bz}]} {continue}
        set dx [expr {$bx-$ax}];set dy [expr {$by-$ay}];set len [expr {hypot($dx,$dy)}]
        if {$len<=1.0e-10} {continue}
        set ux [expr {$dx/$len}];set uy [expr {$dy/$len}]
        if {$ux < -1.0e-10 || (abs($ux)<=1.0e-10 && $uy<0)} {
            set tmp $ax;set ax $bx;set bx $tmp
            set tmp $ay;set ay $by;set by $tmp
            set ux [expr {-$ux}];set uy [expr {-$uy}]
        }
        lappend segments [dict create lid $lid a [list $ax $ay $az] b [list $bx $by $bz] ux $ux uy $uy offset [expr {$ux*$ay-$uy*$ax}]]
    }
    set groups {}
    foreach seg $segments {
        set ux [dict get $seg ux];set uy [dict get $seg uy];set off [dict get $seg offset]
        set hit -1
        for {set gi 0} {$gi<[llength $groups]} {incr gi} {
            set ref [lindex $groups $gi 0]
            if {abs($ux*[dict get $ref uy]-$uy*[dict get $ref ux])<1.0e-4 && abs($off-[dict get $ref offset])<1.0e-4} {set hit $gi;break}
        }
        if {$hit<0} {lappend groups [list $seg]} else {lset groups $hit [linsert [lindex $groups $hit] end $seg]}
    }
    set ranked {}
    foreach group $groups {
        set total 0.0;set curved 0
        foreach seg $group {
            lassign [dict get $seg a] ax ay az;lassign [dict get $seg b] bx by bz
            set total [expr {$total+hypot($bx-$ax,$by-$ay)}]
            if {[::Glassmesh::isArcLine [dict get $seg lid]]} {set curved 1}
        }
        lappend ranked [list $total $curved $group]
    }
    return [lsort -real -decreasing -index 0 $ranked]
}

proc ::Glassmesh::cornerPlaneBoundaryChains {sid} {
    set lines [lsort -unique -integer [::Glassmesh::surfEdgeLines $sid]]
    set ranked [::Glassmesh::cornerLineGroups $lines]
    set straight {}
    foreach row $ranked {if {![lindex $row 1]} {lappend straight [lindex $row 2]}}
    if {[llength $straight]<2} {set straight {};foreach row $ranked {lappend straight [lindex $row 2]}}
    if {[llength $straight]<2} {error "Corner plane has fewer than two radial chains: $sid"}
    set radial {}
    foreach group [lrange $straight 0 1] {foreach seg $group {lappend radial [dict get $seg lid]}}
    set arc {}
    foreach lid $lines {if {$lid ni $radial} {lappend arc $lid}}
    return [list $arc [lsort -integer -unique $radial]]
}

proc ::Glassmesh::orderedCornerRadials {lines} {
    set lines [lsort -unique -integer $lines]
    if {[llength $lines]!=2} {set ::Glassmesh::fragmentedCorner 1}
    if {[llength $lines]==2} {
        lassign $lines l1 l2
        set p [hm_getlinestartpoint $l1];set q [hm_getlineendpoint $l1]
        set u [hm_getlinestartpoint $l2];set v [hm_getlineendpoint $l2]
        set found 0
        foreach a [list $p $q] b [list $q $p] {
            foreach c [list $u $v] d [list $v $u] {
                set distance 0.;foreach x $a y $c {set distance [expr {$distance+($x-$y)**2}]}
                if {$distance<1e-10} {set origin $a;set end1 $b;set end2 $d;incr found}
            }
        }
        if {$found!=1} {error "Radial CAD intersection not unique: $lines"}
        set first [list $l1];set second [list $l2]
        if {![::Glassmesh::radialDirectionBefore $origin $end1 $end2]} {set tmp $first;set first $second;set second $tmp}
        return [list $first $second]
    }

    set rankedGroups [::Glassmesh::cornerLineGroups $lines]
    if {[llength $rankedGroups]<2} {error "Expected two collinear radial CAD chains: $lines groups=[llength $rankedGroups]"}
    set groups [list [lindex $rankedGroups 0 2] [lindex $rankedGroups 1 2]]
    set chains {}
    foreach group $groups {
        set projected {}
        foreach seg $group {
            set ux [dict get $seg ux];set uy [dict get $seg uy];lassign [dict get $seg a] x y z
            lappend projected [list [expr {$ux*$x+$uy*$y}] $seg]
        }
        set ordered [lsort -real -index 0 $projected]
        set chain {};set previous {};set start {};set end {}
        foreach row $ordered {
            lassign $row projection seg
            set a [dict get $seg a];set b [dict get $seg b]
            if {$start eq {}} {set start $a}
            if {$previous ne {}} {
                set gap 0.;foreach x $previous y $a {set gap [expr {$gap+($x-$y)**2}]}
                if {$gap>1.0e-8} {error "Radial CAD chain is disconnected: $lines"}
            }
            lappend chain [dict get $seg lid]
            set previous $b;set end $b
        }
        lappend chains [list $chain $start $end]
    }
    lassign [lindex $chains 0] chain1 start1 end1
    lassign [lindex $chains 1] chain2 start2 end2
    set best Inf;set origin {};set flip1 0;set flip2 0
    foreach a [list $start1 $end1] {
        foreach b [list $start2 $end2] {
            set distance 0.;foreach x $a y $b {set distance [expr {$distance+($x-$y)**2}]}
            if {$distance<$best} {
                set best $distance;set origin $a
                set flip1 [expr {$a eq $end1}];set flip2 [expr {$b eq $end2}]
            }
        }
    }
    if {$best>1.0e-8} {error "Radial CAD chains do not share an origin: $lines best=$best chain1=$chain1 chain2=$chain2 start1=$start1 end1=$end1 start2=$start2 end2=$end2"}
    if {$flip1} {set chain1 [lreverse $chain1];set end1 $start1}
    if {$flip2} {set chain2 [lreverse $chain2];set end2 $start2}
    if {![::Glassmesh::radialDirectionBefore $origin $end1 $end2]} {set tmp $chain1;set chain1 $chain2;set chain2 $tmp}
    return [list $chain1 $chain2]
}
proc ::Glassmesh::cornerChainLength {chain} {
    set total 0.0
    foreach lid $chain {set total [expr {$total+[hm_linelength $lid]}]}
    return $total
}
proc ::Glassmesh::mergeCornerPointPlanMax {planVar lid points} {
    upvar 1 $planVar plan
    if {![string is integer -strict $points] || $points<0} {error "Invalid radial hardpoint count: $points"}
    if {[dict exists $plan $lid] && [dict get $plan $lid]!=$points} {
        set points [expr {max([dict get $plan $lid],$points)}]
    }
    dict set plan $lid $points
    return $plan
}
proc ::Glassmesh::distributeCornerPointPlan {chain points planVar {allowMax 0}} {
    upvar 1 $planVar plan
    if {![string is integer -strict $points] || $points<0} {error "Invalid radial hardpoint count: $points"}
    set total [::Glassmesh::cornerChainLength $chain]
    if {$total<=0} {error "Degenerate radial CAD chain: $chain"}
    set rows {};set assigned 0
    set index 0
    foreach lid $chain {
        set length [hm_linelength $lid]
        set exact [expr {$points*$length/$total}]
        set count [expr {int(floor($exact))}]
        incr assigned $count
        lappend rows [list $lid $count [expr {$exact-$count}] $index]
        incr index
    }
    set remain [expr {$points-$assigned}]
    set ranked [lsort -real -decreasing -index 2 [lsort -integer -increasing -index 3 $rows]]
    for {set i 0} {$i<$remain} {incr i} {
        lassign [lindex $ranked $i] lid count fraction order
        lset ranked $i [list $lid [expr {$count+1}] $fraction $order]
    }
    foreach row $ranked {
        lassign $row lid count fraction order
        if {$allowMax} {set plan [::Glassmesh::mergeCornerPointPlanMax plan $lid $count]} else {set plan [::Glassmesh::mergeCornerPointPlan $plan $lid $count]}
    }
    return $plan
}
# Equal requests are shared; conflicts reject before any CAD insertion.
proc ::Glassmesh::mergeCornerPointPlan {plan lid points} {
    if {[dict exists $plan $lid] && [dict get $plan $lid]!=$points} {
        error "Shared CAD line $lid hardpoint conflict: [dict get $plan $lid] versus $points"
    }
    dict set plan $lid $points
    return $plan
}

# 四角圆弧加密系数(面板参数)。非数字/非正数时退回 1.0 并提示 ——
# 直接丢给 expr 会抛错中断整个加硬点流程,不如报一声继续跑。
proc ::Glassmesh::arcFactor {} {
    set f $::Glassmesh::cornerArcFactor
    if {![string is double -strict $f] || $f <= 0} {
        Message "圆弧加密系数 \"$f\" 无效(需正数)，本次按 1.0 处理"
        return 1.0
    }
    return $f
}

# 给一条线均布加 num 个硬点(num<=0 跳过);返回实际加的数量。命令:*edgesmarkaddpoints
proc ::Glassmesh::_addPtsToLine {lid num} {
    if {$num <= 0} { return 0 }
    if {[catch {*createmark lines 1 $lid; *edgesmarkaddpoints 1 $num}]} { return 0 }
    return $num
}

# 入口:按公式给四角各边加硬点(会改模型)
#   组1 上/下1/4圆弧+侧面水平弧(同数): floor(N*系数),偶数加1,奇数不变
#   组2 上/下边缘弧面侧边(逐条): max(1, ceil(边长/四角尺寸)-1)
#   组3 上/下1/4圆角平面直角边(去重): 本角N=floor(较短径向长度/四角尺寸),两边各N点
#   组4 侧面竖边: 厚度方向层数-1。数量<=0 的边跳过。
# 网格关联的边再次增加硬点会改动已有壳拓扑,不能把布点当作只读操作。
proc ::Glassmesh::hasGlassShellMesh {compName} {
    *createmark elems 1 "by comp" $compName
    foreach eid [hm_getmark elems 1] {
        if {[hm_getvalue elems id=$eid dataname=config] in {103 104}} {return 1}
    }
    return 0
}

# 已划面的工作组件保留现有硬点;改变布点参数需从原组件重建工作副本。
proc ::Glassmesh::addCornerHardPoints {} {
    if {[llength $::Glassmesh::selectCompList]==0} {
        Message "未选择玻璃部件，请先点 挑选玻璃组件"
        return
    }
    ::Glassmesh::markCornerSurfsByArc
    foreach c $::Glassmesh::selectCompList {
        ::Glassmesh::requirePhase $c {seams hardpoints surface} "增加硬点"
    }
    set ::Glassmesh::fragmentedCorner 0
    set cs $::Glassmesh::cornerSize
    set tl $::Glassmesh::thickLayers
    set af [::Glassmesh::arcFactor]
    set names {左下 右下 左上 右上}
    set pointPlan {};set plannedComponents {}
    foreach compName $::Glassmesh::selectCompList {
        if {[::Glassmesh::hasGlassShellMesh $compName]} {
            lassign [::Glassmesh::reportNotchFaces $compName] topNotch botNotch
            set ::Glassmesh::notchTop($compName) $topNotch
            set ::Glassmesh::notchBot($compName) $botNotch
            puts "玻璃 $compName 已有面网格,保留现有硬点和边界,本次不重复布点"
            continue
        }
        set edges [::Glassmesh::findCornerHardEdges $compName]
        if {[llength $edges]==0} { Message "玻璃 $compName 未识别四角边,请先切分实体"; continue }
        set primaryArcLines {}
        foreach row $edges {lassign $row sFaces sArcs aT aB rT rB esT esB sV;lappend primaryArcLines {*}$aT {*}$aB}
        set primaryArcLines [lsort -unique -integer $primaryArcLines]
        set cleanEdges {}
        foreach row $edges {
            lassign $row sFaces sArcs aT aB rT rB esT esB sV
            set newRT {};set newRB {}
            foreach lid $rT {if {$lid ni $primaryArcLines} {lappend newRT $lid}}
            foreach lid $rB {if {$lid ni $primaryArcLines} {lappend newRB $lid}}
            lappend cleanEdges [list $sFaces $sArcs $aT $aB $newRT $newRB $esT $esB $sV]
        }
        set edges $cleanEdges
        set total 0
        for {set ci 0} {$ci<4} {incr ci} {
            lassign [lindex $edges $ci] sFaces sArcs aT aB rT rB esT esB sV
            set radiusLines [lsort -unique -integer [concat $rT $rB]]
            set radiusPoints {};set n1 {};set sideArcPoints {}
            # Different native upper/lower contours have independent density plans.
            # Only the two radial edges of ONE contour share the shorter-ray N.
            foreach radialPair [list $rT $rB] arcLines [list $aT $aB] {
                if {[llength $arcLines]>1} {set ::Glassmesh::fragmentedCorner 1}
                set ordered [::Glassmesh::orderedCornerRadials $radialPair]
                lassign $ordered first second
                set plan [::Glassmesh::cornerSegmentPlan [::Glassmesh::cornerChainLength $first] [::Glassmesh::cornerChainLength $second] $cs $af]
                set arcPoints [dict get $plan arcPoints]
                set arcAdd [expr {max(0,$arcPoints+1-[llength $arcLines])}]
                set radialSum [expr {[lindex [dict get $plan counts] 0]+[lindex [dict get $plan counts] 1]}]
                if {($radialSum-[llength $arcLines]-$arcAdd)%2} {incr arcAdd}
                set actualArcPoints [expr {[llength $arcLines]+$arcAdd-1}]
                lappend sideArcPoints $actualArcPoints
                set n1 $actualArcPoints
                if {$arcAdd>0} {set pointPlan [::Glassmesh::distributeCornerPointPlan $arcLines $arcAdd pointPlan 1]}
                foreach chain $ordered points [dict get $plan originalPoints] {
                    set radiusPoints [::Glassmesh::distributeCornerPointPlan $chain $points radiusPoints]
                }
            }
            foreach lid [lsort -unique -integer $sArcs] {
                if {$lid in $primaryArcLines} continue
                set p [lindex [hm_getcoordinatesofpointsonline $lid {.5}] 0]
                set best Inf;set n1 {}
                foreach arcs [list $aT $aB] points $sideArcPoints {
                    foreach arc $arcs {
                        set q [lindex [hm_getcoordinatesofpointsonline $arc {.5}] 0]
                        set d [::Glassmesh::Mapping::dist $p $q]
                        if {$d<$best} {set best $d;set n1 $points}
                    }
                }
                if {$n1 eq {}} {error "Missing native contour for side arc $lid"}
                set pointPlan [::Glassmesh::mergeCornerPointPlanMax pointPlan $lid $n1]
            }
            puts [list CG_CORNER_ARC_PLAN COMP $compName CORNER $ci TOP_LINES [llength $aT] BOTTOM_LINES [llength $aB] SIDE_ARC_POINTS $sideArcPoints]
            # 组2:边缘弧面侧边至少加1点;与半径线重合的边交给组3,避免重复加硬点。
            foreach lid [concat $esT $esB] {
                if {$lid in $radiusLines || $lid in $primaryArcLines} { continue }
                set L 0.0; catch {set L [hm_linelength $lid]}
                if {$L <= 0} { continue }
                set n [expr {max(1, int(ceil($L/$cs)) - 1)}]
                set pointPlan [::Glassmesh::mergeCornerPointPlan $pointPlan $lid $n]
            }
            # 组3:本角两径向线各N内部点;改动几何前已计算,允许N=0。
            dict for {lid n} $radiusPoints {
                set pointPlan [::Glassmesh::mergeCornerPointPlan $pointPlan $lid $n]
            }
            # 组4:侧面竖边
            set n4 [expr {$tl - 1}]; if {$n4<0} { set n4 0 }
            foreach lid $sV {if {$lid ni $primaryArcLines && $lid ni $radiusLines} {set pointPlan [::Glassmesh::mergeCornerPointPlan $pointPlan $lid $n4]}}
            if {$::Glassmesh::debug} { puts "  【[lindex $names $ci]角】组1每条 $n1 点, 竖边每条 $n4 点" }
        }
        lappend plannedComponents $compName
    }
    # Freeze native CAD before any hardpoint mutation. Existing meshed components
    # were skipped above and must not become a fresh baseline.
    foreach compName $plannedComponents {
        foreach sid [concat $::Glassmesh::cornerPlaneTop($compName) $::Glassmesh::cornerPlaneBottom($compName)] {
            ::Glassmesh::Mapping::captureBoundarySource $sid
        }
    }
    # All components/corners and shared line conflicts are preflighted before mutation.
    dict for {lid n} $pointPlan {
        set actual [::Glassmesh::_addPtsToLine $lid $n]
        if {$actual!=$n} {error "Native corner hardpoint insertion failed: line $lid requested $n actual $actual"}
    }
    foreach compName $plannedComponents {
        lassign [::Glassmesh::reportNotchFaces $compName] topNotch botNotch
        set ::Glassmesh::notchTop($compName) $topNotch
        set ::Glassmesh::notchBot($compName) $botNotch
        ::Glassmesh::addNotchHardPoints $compName $topNotch $botNotch
    }
    foreach c $::Glassmesh::selectCompList { ::Glassmesh::advancePhase $c hardpoints }
}

# 面的两条最长边 -> {{L lid} {L lid}};不足 2 条边返回 {}
proc ::Glassmesh::_longEdges2 {sid} {
    set pairs {}
    foreach lid [::Glassmesh::surfEdgeLines $sid] {
        set L 0.0
        if {[catch {set L [hm_linelength $lid]}]} { continue }
        lappend pairs [list $L $lid]
    }
    if {[llength $pairs] < 2} { return {} }
    return [lrange [lsort -real -decreasing -index 0 $pairs] 0 1]
}

# 缺口面 -> 缺口处沿厚度叠着的侧面链(上倒角/纯侧面/下倒角),含缺口面本身
#   只沿「长边」向外走两跳:倒角面的两条竖短边通到左右相邻的倒角面,
#   顺着竖边走会把缺口加密一路拖到整条顶边,所以只认长边的邻面。
#   邻面还要在 sideSurfs 里,把上/下表面的主平板挡在外面。
proc ::Glassmesh::_notchChainFaces {compName seeds} {
    set side {}
    if {[info exists ::Glassmesh::sideSurfs($compName)]} {
        set side $::Glassmesh::sideSurfs($compName)
    }
    set all $seeds
    set frontier $seeds
    for {set hop 0} {$hop < 2} {incr hop} {
        set next {}
        foreach f $frontier {
            foreach p [::Glassmesh::_longEdges2 $f] {
                set lid [lindex $p 1]
                if {[catch {set nbs [hm_getsurfacesfromedge $lid]}]} { continue }
                foreach s $nbs {
                    if {[lsearch -exact $side $s] < 0} { continue }
                    if {[lsearch -exact $all $s] >= 0} { continue }
                    lappend all $s; lappend next $s
                }
            }
        }
        if {[llength $next] == 0} { break }
        set frontier $next
    }
    return $all
}

# 缺口面 + 缺口处侧面链的长边加硬点,数量统一 = ceil(基准边长/网格尺寸)-1,
# 基准边 = 全部长边里最短的那条。长边 = 每张面按边长降序取前 2 条,同一条线只加一次。
#
# 必须带上侧面链:只给上/下缺口面加,沿厚度就只加了 上表面↔上倒角、下倒角↔下表面 两条线,
# 上倒角↔纯侧面、纯侧面↔下倒角 还是空的 → 上、下倒角面各自自动划网格、单元数不等
# → *linearsolids 上下壳拓扑对不上,静默失败(只返回码 0)。
proc ::Glassmesh::addNotchHardPoints {compName topNotch botNotch} {
    set seeds [concat $topNotch $botNotch]
    if {[llength $seeds] == 0} {
        if {$::Glassmesh::debug} { puts "\[缺口硬点\] 未找到缺口面,跳过" }
        return 0
    }
    set faces [::Glassmesh::_notchChainFaces $compName $seeds]
    set ms $::Glassmesh::meshSize
    set longEdges {}
    set refLen 1.0e300
    foreach sid $faces {
        set picked {}
        foreach p [::Glassmesh::_longEdges2 $sid] {
            lassign $p L lid
            if {[lsearch -exact $longEdges $lid] >= 0} {
                lappend picked [format "%s(%.3f 已收)" $lid $L]
                continue
            }
            lappend longEdges $lid
            lappend picked [format "%s(%.3f)" $lid $L]
            if {$L < $refLen} { set refLen $L }
        }
        if {$::Glassmesh::debug && [llength $picked] > 0} {
            puts "\[缺口硬点\] 面 $sid 长边: [join $picked { }]"
        }
    }
    if {[llength $longEdges] == 0 || $refLen >= 1.0e300} { return 0 }

    set n [expr {int(ceil($refLen/$ms)) - 1}]
    if {$n < 0} { set n 0 }
    set added 0
    foreach lid $longEdges { incr added [::Glassmesh::_addPtsToLine $lid $n] }
    if {$::Glassmesh::debug} {
        puts "\[缺口硬点\] 面[llength $faces]张 长边[llength $longEdges]条 基准边=[format %.3f $refLen] → 每条 $n 点,共加 $added 个"
    }
    return $added
}
# 找扬声器/听筒缺口面:上/下表面里面中心 Ymid 最靠顶边的那一张,上下各 1 张。
# 不要求"过渡圆弧面" —— 有的 stp 缺口是独立弧面,有的 stp 顶边条是平面、缺口只是其边界轮廓,
# 两种情况下 Ymid 最大的那张都是含缺口的面。用 Ymid 而非 Ymax:左右长边面 Y 跨度大但中心在 Y≈0。
proc ::Glassmesh::reportNotchFaces {compName} {
    if {![info exists ::Glassmesh::faceSurfsTop($compName)]
        || ![info exists ::Glassmesh::faceSurfsBottom($compName)]} { return [list {} {}] }
    *createmark comps 1 $compName
    if {[catch {set gbb [hm_getboundingbox comps 1 2 0 0]}]} { return [list {} {}] }
    set dbg $::Glassmesh::debug
    if {$dbg} { puts "=========== 缺口面识别: $compName ===========" }
    set fmt "    %-8s Ymid%9.3f Y\[%8.2f,%8.2f\] X\[%8.2f,%8.2f\] Z\[%.4f,%.4f\] 边%d(弧%d)%s"

    set topNotch {}; set botNotch {}
    foreach label [list 上表面 下表面] {
        if {$label eq "上表面"} {
            set lst $::Glassmesh::faceSurfsTop($compName)
        } else {
            set lst $::Glassmesh::faceSurfsBottom($compName)
        }
        set best -1; set bestY -1.0e300
        set info {}
        foreach sid $lst {
            *createmark surfaces 2 $sid
            if {[catch {set sb [::Glassmesh::surfaceBounds $sid]}]} { continue }
            set ymid [expr {([lindex $sb 1]+[lindex $sb 4])/2.0}]
            lappend info [list $sid $ymid $sb]
            if {$ymid > $bestY} { set bestY $ymid; set best $sid }
        }
        if {$dbg} {
            puts "  【$label】共 [llength $info] 张:"
            foreach it $info {
                lassign $it sid ymid sb
                set edges [::Glassmesh::surfEdgeLines $sid]
                set nArc 0
                foreach lid $edges { if {[::Glassmesh::isArcLine $lid]} { incr nArc } }
                set mark ""
                if {$sid == $best} { set mark "  <<< 缺口面★" }
                puts [format $fmt $sid $ymid [lindex $sb 1] [lindex $sb 4] \
                    [lindex $sb 0] [lindex $sb 3] [lindex $sb 2] [lindex $sb 5] \
                    [llength $edges] $nArc $mark]
            }
        }
        if {$best > 0} {
            if {$dbg} {
                puts "  → $label 缺口面 = $best (Ymid=[format %.3f $bestY]);全部边:"
                foreach lid [::Glassmesh::surfEdgeLines $best] {
                    set L 0.0; catch {set L [hm_linelength $lid]}
                    lassign [hm_getlinestartpoint $lid] sx sy sz
                    lassign [hm_getlineendpoint   $lid] ex ey ez
                    puts [format "      线%-8s 长%9.4f 弧=%d  起(%8.3f,%8.3f) 终(%8.3f,%8.3f)" \
                        $lid $L [::Glassmesh::isArcLine $lid] $sx $sy $ex $ey]
                }
            }
            if {$label eq "上表面"} { set topNotch [list $best] } else { set botNotch [list $best] }
        }
    }
    if {$dbg} { puts "==============================================" }
    return [list $topNotch $botNotch]
}

# ===================== 公共几何工具区 =====================
# 这些函数被几何识别、面网格、配对拉伸多层共用,物理位置集中在此,
# 避免"输出层函数被上游调用"的反向依赖。


# 完整盖板壳面(含倒角)及其单元。只在工作组件内取2D单元,避免关联到原几何/体单元。
proc ::Glassmesh::solidShellSurfs {compName} {
    *createmark solids 1 "by comp" $compName
    set bb [hm_getboundingbox solids 1 1 0 0]
    set midz [expr {([lindex $bb 2] + [lindex $bb 5]) / 2.0}]
    lassign [::Glassmesh::_plateGroups $compName $midz] top bot
    lassign [::Glassmesh::sideSurfsByLevel $compName] upper pure lower
    # 上/下壳 = 盖板面 + 该侧倒角面。但倒角面与盖板面在 XY 上可能重叠
    # (ADS-CG 顶边:上平面 63323 与上倒角 63337 的 bbox 都盖住同一列),
    # 若两边都进上壳,projectBottomShell 会把倒角网格也投到底面 →
    # 同一列出现双倍层数(实测 8 层)。
    # 去重判据必须同时满足两条才让位,否则会误删正常模型的倒角面
    # (LONGJIN3 的顶边倒角与盖板 bbox 只部分重叠,删了就剩悬空壳 → 报
    #  「未关联上壳单元折回或退化」):
    #   ① XY 包围盒互相重叠;
    #   ② 倒角面的 bbox 被盖板面 bbox **完全包含**(倒角整个落在盖板 XY 范围内),
    #      即倒角只是盖板中间的一条带,不是沿轮廓的边条。
    # 条件②排除了沿边缘的倒角条带(它们与盖板只在边缘相接),只命中
    # 「盖板中央还叠着一块倒角」的病态重叠。
    set upper2 [::Glassmesh::_dropOverlap $top $upper]
    set lower2 [::Glassmesh::_dropOverlap $bot $lower]
    return [list [lsort -unique -integer [concat $top $upper2]] \
                 [lsort -unique -integer [concat $bot $lower2]] $pure]
}

# 从 chamfers 里去掉与 plates 重叠的面。
# 只在「倒角 bbox 被某个盖板 bbox 完全包含」时才让位——沿边缘的倒角条带
# (与盖板仅部分重叠)必须保留,否则上壳会出现悬空边界。
proc ::Glassmesh::_dropOverlap {plates chamfers} {
    if {![llength $chamfers] || ![llength $plates]} { return $chamfers }
    array set pbox {}
    foreach sid $plates {
        if {![string is integer -strict $sid] || $sid <= 0} { continue }
        *createmark surfaces 2 $sid
        if {[catch {set b [::Glassmesh::surfaceBounds $sid]}]} { continue }
        set pbox($sid) $b
    }
    set keep {}
    foreach sid $chamfers {
        if {![string is integer -strict $sid] || $sid <= 0} { continue }
        *createmark surfaces 2 $sid
        if {[catch {set cb [::Glassmesh::surfaceBounds $sid]}]} { continue }
        set cx0 [lindex $cb 0]; set cy0 [lindex $cb 1]
        set cx1 [lindex $cb 3]; set cy1 [lindex $cb 4]
        set czSpan [expr {[lindex $cb 5] - [lindex $cb 2]}]
        set drop 0
        foreach psid [array names pbox] {
            set pb $pbox($psid)
            # 倒角 bbox 必须被该盖板 bbox 完全包含(不是部分重叠),
            # 且平面 Z 跨度更小 → 倒角让位。
            # 部分重叠 = 沿轮廓边缘的倒角条带,必须保留(删了上壳就悬空)。
            if {$cx0 >= [lindex $pb 0] && $cx1 <= [lindex $pb 3] \
                && $cy0 >= [lindex $pb 1] && $cy1 <= [lindex $pb 4]} {
                set pSpan [expr {[lindex $pb 5] - [lindex $pb 2]}]
                if {$pSpan < $czSpan} { set drop 1; break }
            }
        }
        if {!$drop} { lappend keep $sid }
    }
    return $keep
}


proc ::Glassmesh::shellElems {compName surfs} {
    *createmark elems 1 "by comp" $compName
    array set mine {}
    foreach eid [hm_getmark elems 1] { set mine($eid) 1 }
    array set seen {}
    set elems {}
    foreach sid $surfs {
        if {[info exists ::Glassmesh::rebuiltSideElems($compName,$sid)]} {
            foreach eid $::Glassmesh::rebuiltSideElems($compName,$sid) {
                if {![info exists mine($eid)] || [info exists seen($eid)]} { continue }
                set config [hm_getvalue elems id=$eid dataname=config]
                if {$config != 103 && $config != 104} { continue }
                set seen($eid) 1;lappend elems $eid
            }
        }
        foreach eid [::Glassmesh::elemsOnSurf $sid] {
            if {![info exists mine($eid)] || [info exists seen($eid)]} { continue }
            set config [hm_getvalue elems id=$eid dataname=config]
            if {$config != 103 && $config != 104} { continue }
            set seen($eid) 1
            lappend elems $eid
        }
    }
    return $elems
}


# 角平面plane + 两边缘面edges -> {过渡面 圆角面}: 过渡面与plane相邻
proc ::Glassmesh::transFilletFaces {plane edges} {
    set planeNb [::Glassmesh::neighborSurfs $plane]
    set trans -1; set fillet -1
    foreach e $edges {
        if {[lsearch -exact $planeNb $e] >= 0} { set trans $e } else { set fillet $e }
    }
    if {$trans < 0} { set trans [lindex $edges 0]; set fillet [lindex $edges 1] }
    return [list $trans $fillet]
}


# 取贴在几何面 sid 上的 2D 壳单元(按网格-几何关联,一次取)
proc ::Glassmesh::elemsOnSurf {sid} {
    if {[info exists ::Glassmesh::mappedFaceElems($sid)]} {return $::Glassmesh::mappedFaceElems($sid)}
    *createmark elems 2 "by surface" $sid
    return [hm_getmark elems 2]
}


# 上/下盖板面组 -> {上组 下组};四角面按面中心 Z 与整体中高度比较归类,
# 与 solidShellSurfs 的盖板组法完全一致
proc ::Glassmesh::_plateGroups {compName midz} {
    set top {}; set bot {}
    if {[info exists ::Glassmesh::faceSurfsTop($compName)]} {
        set top $::Glassmesh::faceSurfsTop($compName)
    }
    if {[info exists ::Glassmesh::faceSurfsBottom($compName)]} {
        set bot $::Glassmesh::faceSurfsBottom($compName)
    }
    if {[info exists ::Glassmesh::cornerSurfs($compName)]} {
        foreach sid $::Glassmesh::cornerSurfs($compName) {
            *createmark surfaces 2 $sid
            if {[catch {set sb [::Glassmesh::surfaceBounds $sid]}]} { continue }
            set scz [expr {([lindex $sb 2] + [lindex $sb 5]) / 2.0}]
            if {$scz >= $midz} { lappend top $sid } else { lappend bot $sid }
        }
    }
    return [list $top $bot]
}


# 侧面三分 -> {上倒角面 纯侧面 下倒角面}
#
# 拓扑判据:面的堆叠顺序是 上表面→上倒角→纯侧面→下倒角→下表面,所以"跟哪组盖板面共边"
# 就等于"属于哪一侧"。上壳=上表面+上倒角,下壳=下表面+下倒角,纯侧面由 *linearsolids 扫出来。
#
# 不能用几何判据(|nz|<0.05→纯侧面,否则按面中心 Z 分上下):缺口处的上倒角其实是一面竖墙,
# nz≈0 会被判成纯侧面而掉出上壳,它下方的对手仍留在下倒角 → 上下壳单元数不等
# → *linearsolids 静默失败(只返回码 0)。某些件那张面 nz 刚好越过 0.05 没出事,纯属侥幸。
#
# 同时贴上下两组的竖墙归纯侧面。没有直接贴盖板的倒角按中厚区间补收。
proc ::Glassmesh::sideSurfsByLevel {compName} {
    if {![info exists ::Glassmesh::sideSurfs($compName)]} {
        puts "\[dbg\] sideSurfsByLevel: sideSurfs($compName) 不存在 → 请先跑 增加硬点/markCornerSurfsByArc"
        return [list {} {} {}]
    }
    *createmark comps 1 $compName
    if {[catch {set sgb [hm_getboundingbox comps 1 2 0 0]} berr]} {
        puts "\[dbg\] sideSurfsByLevel: 取组件包围盒失败: $berr"
        return [list {} {} {}]
    }
    set sgmidz [expr {([lindex $sgb 2] + [lindex $sgb 5]) / 2.0}]
    set zmin [lindex $sgb 2]; set zmax [lindex $sgb 5]
    set zspan [expr {$zmax - $zmin}]
    lassign [::Glassmesh::_plateGroups $compName $sgmidz] plateTop plateBot
    if {[llength $plateTop] == 0 || [llength $plateBot] == 0} {
        puts "\[dbg\] sideSurfsByLevel: 上/下盖板面组为空(上[llength $plateTop] 下[llength $plateBot]) → 请先跑 增加硬点"
        return [list {} {} {}]
    }
    set sUpper {}; set sPure {}; set sLower {}
    set diag {}; set bothWarn {}
    foreach sid $::Glassmesh::sideSurfs($compName) {
        *createmark surfaces 2 $sid
        if {[catch {set sb [::Glassmesh::surfaceBounds $sid]}]} { continue }
        set scx [expr {([lindex $sb 0]+[lindex $sb 3])/2.0}]
        set scy [expr {([lindex $sb 1]+[lindex $sb 4])/2.0}]
        set scz [expr {([lindex $sb 2]+[lindex $sb 5])/2.0}]
        set sz0 [lindex $sb 2]; set sz1 [lindex $sb 5]
        set nz 0.0
        catch {set nz [lindex [hm_getsurfacenormalatcoordinate $sid $scx $scy $scz] 5]}
        # nz / Zmid / Z覆盖率 只作诊断输出,不参与判定
        set zcov 0.0
        if {$zspan > 1.0e-9} { set zcov [expr {($sz1-$sz0)/$zspan}] }

        set hitTop {}; set hitBot {}
        set nbs {}
        catch {set nbs [::Glassmesh::neighborSurfs $sid]}
        foreach nb $nbs {
            if {[lsearch -exact $plateTop $nb] >= 0} { lappend hitTop $nb }
            if {[lsearch -exact $plateBot $nb] >= 0} { lappend hitBot $nb }
        }
        set nT [llength $hitTop]; set nB [llength $hitBot]
        set ztol [expr {max(1.0e-6, $zspan * 0.02)}]
        # 抑制接缝后侧壁可能只邻接一组盖板,跨中厚面的侧壁仍由拉伸生成。
        if {$sz0 < $sgmidz - $ztol && $sz1 > $sgmidz + $ztol} {
            lappend sPure $sid; set cat "纯侧面"; set why "跨越中厚面,不属于上/下壳"
        } elseif {$nT > 0 && $nB == 0} {
            lappend sUpper $sid; set cat "上倒角"; set why "贴上表面[join $hitTop ,]"
        } elseif {$nB > 0 && $nT == 0} {
            lappend sLower $sid; set cat "下倒角"; set why "贴下表面[join $hitBot ,]"
        } elseif {$nT == 0 && $nB == 0} {
            # 切割/抑制后的倒角面可能隔着另一张倒角面才连到盖板。
            # 不跨中厚面且有竖向法线分量的面不能当作纯竖直侧壁。
            set ztol [expr {max(1.0e-6, $zspan * 0.02)}]
            if {abs($nz) >= 0.05 && $sz0 > $sgmidz + $ztol} {
                lappend sUpper $sid; set cat "上倒角"; set why "未直接贴盖板,位于上半厚度"
            } elseif {abs($nz) >= 0.05 && $sz1 < $sgmidz - $ztol} {
                lappend sLower $sid; set cat "下倒角"; set why "未直接贴盖板,位于下半厚度"
            } else {
                lappend sPure $sid; set cat "纯侧面"; set why "上下都不贴,贯穿中厚/竖直"
            }
        } else {
            lappend bothWarn $sid
            if {abs($nz) < 0.05} {
                lappend sPure $sid; set cat "纯侧面"
            } elseif {$scz >= $sgmidz} {
                lappend sUpper $sid; set cat "上倒角"
            } else {
                lappend sLower $sid; set cat "下倒角"
            }
            set why "上下都贴(上$nT/下$nB)→退回几何判据"
        }
        lappend diag [format "%s:%s(%s nz=%.4f Zmid=%.4f Z\[%.4f,%.4f\] Z覆盖率%.3f)" \
            $sid $cat $why $nz $scz $sz0 $sz1 $zcov]
    }
    if {$::Glassmesh::debug} {
        puts "\[dbg\] 侧面分级明细(拓扑判据;整体Z\[[format %.4f $zmin],[format %.4f $zmax]\] mid=[format %.4f $sgmidz]):"
        foreach d $diag { puts "\[dbg\]   $d" }
    }
    if {$::Glassmesh::debug && [llength $bothWarn] > 0} {
        puts "\[dbg\] 侧面 [join $bothWarn ,] 同时贴上下盖板(整片竖墙),按法线/中厚区间归类"
    }
    return [list $sUpper $sPure $sLower]
}



# 划一组面的网格,跳过已有完整网格的面 -> {实划面 跳过面}
#
# 只给投影之前的步骤1/2 用。步骤3 投影目标面不能跳(投影是叠加,残留网格会叠成 2 倍),
# 步骤4 也不能跳(那批面上常有残留网格,跳了会一张都不划)。
#
# 完整性判据 = 单元覆盖率 r = 单元数×尺寸² / 面积:
#   r=0        面上没网格           → 划
#   r<门限     只有零星残留/划废了  → 划,并提示"不完整网格"
#   否则       已有完整网格         → 跳过
# 不直接用"单元数>0"当已有网格:残缺网格会被当成好的带进步骤3 投影。
# 门限取 0.3,死区很宽(残留通常 r<0.05,划好的 r≈1;加过硬点的面 r>1,只卡下限不卡上限)。
# 跳过 = 复用面上现成的网格,面板参数对这些面不生效,所以清单无条件打印,不受 debug 管。
proc ::Glassmesh::boundaryMeshDensities {sid pairs coordinates size} {
    set counts {}
    foreach line [::Glassmesh::surfEdgeLines $sid] {
        # Hardpoint-split short/curved edges start with one segment. The total
        # must match the frozen mesh boundary before this plan may be used.
        dict set counts $line 1
        lassign [hm_getlinestartpoint $line] ax ay
        lassign [hm_getlineendpoint $line] bx by
        set dx [expr {$bx-$ax}];set dy [expr {$by-$ay}];set den [expr {$dx*$dx+$dy*$dy}]
        if {$den<=$size*$size} continue
        set length [expr {sqrt($den)}];set straight 1
        foreach p [hm_getcoordinatesofpointsonline $line {0 .25 .5 .75 1}] {
            lassign $p x y
            if {abs(($x-$ax)*$dy-($y-$ay)*$dx)/$length>1e-5} {set straight 0;break}
        }
        if {!$straight} continue
        set onLine {};set count 0
        set lineTol [expr {max(1.0e-5,$::Glassmesh::meshMinSize*0.1)}]
        foreach pair $pairs {foreach n $pair {
            if {[dict exists $onLine $n]} continue
            lassign [dict get $coordinates $n] x y
            set t [expr {(($x-$ax)*$dx+($y-$ay)*$dy)/$den}]
            set d [expr {abs(($x-$ax)*$dy-($y-$ay)*$dx)/$length}]
            dict set onLine $n [expr {$d<=$lineTol && $t>=-$lineTol/$length && $t<=1+$lineTol/$length}]
        }}
        foreach pair $pairs {lassign $pair n m;if {[dict get $onLine $n] && [dict get $onLine $m]} {incr count}}
        if {!$count} {
            puts [list CG_BOUNDARY_DENSITY_SKIP SURFACE $sid LINE $line]
            continue
        }
        dict set counts $line $count
    }
    set total 0;dict for {line count} $counts {incr total $count}
    if {$total!=[llength $pairs]} {puts [list CG_BOUNDARY_DENSITY_PARTIAL SURFACE $sid MESH [llength $pairs] MATCHED $total]}
    return $counts
}

proc ::Glassmesh::captureBoundaryDensities {faces conn nodeMap coordinates size} {
    set density {}
    dict for {top row} $faces {
        lassign $row bottom es;set local {}
        foreach e $es {dict set local $e [dict get $conn $e]}
        set lower [::Glassmesh::meshFreeEdges $local];set upper {}
        foreach pair $lower {lassign $pair n m;lappend upper [list [dict get $nodeMap $n] [dict get $nodeMap $m]]}
        foreach sid [list $top $bottom] pairs [list $upper $lower] {
            dict for {line n} [::Glassmesh::boundaryMeshDensities $sid $pairs $coordinates $size] {
                if {[dict exists $density $line]} {set n [expr {max($n,[dict get $density $line])}]}
                dict set density $line $n
            }
        }
    }
    return $density
}

proc ::Glassmesh::applyBoundaryDensities {sid size density} {
    set index 0
    foreach loop [hm_getsurfaceedges $sid] {foreach line $loop {
        if {[dict exists $density $line]} {
            set n [dict get $density $line]
        } else {
            set length [hm_linelength $line]
            set n [expr {max(1,int(round($length/$size)))}]
            if {$length>$size && $n%2} {incr n}
        }
        *set_meshedgeparams $index $n 1 0 0 0 [hm_linelength $line] 0 0
        incr index
    }}
}

proc ::Glassmesh::meshRemainingFaces {comp sids size density} {
    if {![dict size $density]} {error "Missing frozen boundary densities for remaining faces"}
    foreach sid [lsort -unique -integer $sids] {
        set es [::Glassmesh::meshSurfaceGroup $comp [list $sid] $size 4 $density]
        set total 0
        foreach line [::Glassmesh::surfEdgeLines $sid] {
            set saved [hm_getmeshedgeparams $line]
            set n [lindex $saved 0]
            if {![string is integer -strict $n] || $n<1} {error "Missing/invalid committed CAD density: $sid/$line"}
            if {[dict exists $density $line] && [dict get $density $line]!=$n} {error "Locked boundary density changed: $sid/$line"}
            dict set density $line $n;incr total $n
        }
        set actual [llength [::Glassmesh::meshFreeEdges [::Glassmesh::bandConnectivity $es]]]
        if {$total!=$actual} {error "Committed CAD density differs from mesh boundary: $sid $total/$actual"}
    }
}

proc ::Glassmesh::meshRemainingFaceGroups {comp sids size density manual} {
 set horizontal {};set other {}
 foreach sid $sids {
  if {[dict exists $manual $sid]} {::Glassmesh::cacheLiveSurfaceMesh $comp $sid;continue}
  set bb [::Glassmesh::surfaceBounds $sid]
  if {[lindex $bb 5]-[lindex $bb 2]<max(1.0e-6,$size*1.0e-4)} {lappend horizontal $sid} else {lappend other $sid}
 }
 set lineOwners {}
 foreach sid $horizontal {
  foreach line [::Glassmesh::surfEdgeLines $sid] {dict lappend lineOwners $line $sid}
 }
 set pending $horizontal;set components {}
 while {[llength $pending]} {
  set seed [lindex $pending 0];set pending [lrange $pending 1 end]
  set component [list $seed];set index 0
  while {$index<[llength $component]} {
   set sid [lindex $component $index];incr index
   set neighbours {}
   foreach line [::Glassmesh::surfEdgeLines $sid] {
    if {![dict exists $lineOwners $line]} {continue}
    foreach nb [dict get $lineOwners $line] {if {$nb!=$sid && $nb ni $component && $nb in $pending} {lappend neighbours $nb}}
   }
   foreach nb $neighbours {lappend component $nb;set pos [lsearch -exact $pending $nb];if {$pos>=0} {set pending [lreplace $pending $pos $pos]}}
  }
  lappend components $component
 }
 foreach component $components {
  if {[llength $component]>1} {::Glassmesh::meshSurfaceGroup $comp $component $size 4 $density} else {::Glassmesh::meshMissingSurface $comp [lindex $component 0] $size}
  foreach sid $component {::Glassmesh::cacheSurfaceMesh $comp $sid [::Glassmesh::shellElems $comp [list $sid]]}
 }
 foreach sid $other {::Glassmesh::meshMissingSurface $comp $sid $size}
}

proc ::Glassmesh::cacheSurfaceMesh {comp sid es} {
    set ::Glassmesh::mappedFaceElems($sid) $es
    set coords {}
    foreach eid $es {
        foreach nid [hm_getvalue elems id=$eid dataname=nodes] {
            if {![dict exists $coords $nid]} {dict set coords $nid [hm_getvalue nodes id=$nid dataname=coordinates]}
        }
    }
    set ::Glassmesh::mappedFaceNodeCoords($sid) $coords
    if {![info exists ::Glassmesh::cachedSurfaces($comp)]} {set ::Glassmesh::cachedSurfaces($comp) {}}
    if {$sid ni $::Glassmesh::cachedSurfaces($comp)} {lappend ::Glassmesh::cachedSurfaces($comp) $sid}
}

# One automesher session keeps shared edges consistent across neighbouring faces.
proc ::Glassmesh::meshSurfaceGroup {comp sids size {elemType 4} {edgeDensity {}} {quadOnly 0}} {
    set sids [lsort -unique -integer $sids]
    if {![llength $sids]} {return}
    if {$comp eq {}} {error "Grouped meshing requires a working component"}
    *createmark surfaces 2 "by comp" $comp
    set owned {};foreach sid [hm_getmark surfaces 2] {dict set owned $sid 1}
    foreach sid $sids {if {![dict exists $owned $sid]} {error "Surface $sid is outside working component $comp"}}
    *createmark elems 2 "by comp" $comp
    set mine {};foreach e [hm_getmark elems 2] {dict set mine $e 1}
    set protected {};set old {}
    foreach {sid es} [array get ::Glassmesh::mappedFaceElems] {
        if {$sid in $sids} continue
        foreach e $es {dict set protected $e 1}
    }
    foreach sid $sids {
        foreach e [::Glassmesh::elemsOnSurf $sid] {
            if {[dict exists $mine $e] && ![dict exists $protected $e]} {dict set old $e 1}
        }
    }
    if {[dict size $old]} {*createmark elems 1 {*}[dict keys $old];*deletemark elems 1}
    foreach sid $sids {unset -nocomplain ::Glassmesh::mappedFaceElems($sid) ::Glassmesh::mappedFaceNodeCoords($sid)}
    *createmark elems 2 "by comp" $comp
    set before {};foreach e [hm_getmark elems 2] {dict set before $e 1}
    *surfacemode 1
    *createmark surfaces 1 {*}$sids
    set rc [catch {
        *interactivemeshsurf 1 $size $elemType $elemType 1 0 0
        if {[dict size $edgeDensity]} {
            foreach sid $sids {::Glassmesh::applyBoundaryDensities $sid $size $edgeDensity}
        }
        for {set face 0} {$face<[llength $sids]} {incr face} {
         if {$quadOnly} {*set_meshfaceparams 0 4 4 0 0 2 0.001 1 1}
         *automesh $face 1 $elemType
        }
        *storemeshtodatabase 1
    } msg opts]
    set clearRc [catch {*ameshclearsurface} clearMsg clearOpts]
    if {$rc} {return -options $opts $msg}
    if {$clearRc} {return -options $clearOpts $clearMsg}
    *createmark elems 2 "by comp" $comp
    set new {};set newSet {}
    foreach e [hm_getmark elems 2] {if {![dict exists $before $e]} {lappend new $e;dict set newSet $e 1}}
    if {![llength $new]} {error "Grouped meshing produced no elements: $sids"}
    foreach sid $sids {
        if {[llength $sids]==1} {
            set es $new
        } else {
            set es {};foreach e [::Glassmesh::elemsOnSurf $sid] {if {[dict exists $newSet $e]} {lappend es $e}}
        }
        if {![llength $es]} {error "Grouped meshing produced no face inventory: $sid"}
        ::Glassmesh::cacheSurfaceMesh $comp $sid $es
    }
    return $new
}

proc ::Glassmesh::remeshSkipMeshed {sids size tag {covCut 0.3} {elemType 4} {preserveNeighbors 0} {comp {}}} {
    set todo {}; set skipped {}; set partial {}
    foreach sid $sids {
        set n [llength [::Glassmesh::elemsOnSurf $sid]]
        if {!$::Glassmesh::skipMeshedFaces || $n == 0} {
            lappend todo $sid
            continue
        }
        set area 0.0
        catch {set area [hm_getareaofsurface surfs $sid]}
        set cov 0.0
        if {$area > 1.0e-9 && $size > 0} { set cov [expr {$n*$size*$size/$area}] }
        if {$cov < $covCut} {
            lappend partial [format "%s(%d单元 覆盖率%.3f)" $sid $n $cov]
            lappend todo $sid
        } else {
            lappend skipped [format "%s(%d单元 覆盖率%.3f)" $sid $n $cov]
        }
    }
    if {[llength $todo] > 0} {
        if {$preserveNeighbors} {
            # Avoid defaultremeshsurf's neighbour deletion and independent edge densities.
            ::Glassmesh::meshSurfaceGroup $comp $todo $size $elemType
        } else {
            *createmark surfaces 1 {*}$todo
            *defaultremeshsurf 1 $size $elemType $elemType 2 1 1 1 1 0 0 0 0
        }
    }
    if {[llength $skipped] > 0} {
        puts "\[$tag\] 已有网格,跳过[llength $skipped]张: [join $skipped { }]"
    }
    if {[llength $partial] > 0} {
        puts "\[$tag\] 存在不完整网格[llength $partial]张,已重划: [join $partial { }]"
    }
    return [list $todo $skipped]
}

# 普通quads在部分圆角仍会留下成对三角形,仅对失败角面关闭尺寸/形状控制重试。
# (角平面「弧+两切边」三尖角 patch 的弧段数已由 addCornerHardPoints 控制在
#  2×切边段数 以下,正常情况下首次划分即为纯四边形。)
proc ::Glassmesh::remeshCornerPlane {compName sid size} {
    # Hardpoints already split the CAD boundary: each subedge is one segment.
    # Set density AFTER initialization (which otherwise rounds arc length/size up).
    set old [::Glassmesh::shellElems $compName [list $sid]]
    if {[llength $old]} {*createmark elems 1 {*}$old; *deletemark elems 1}
    unset -nocomplain ::Glassmesh::mappedFaceElems($sid) ::Glassmesh::mappedFaceNodeCoords($sid)
    *currentcollector components $compName
    *surfacemode 1
    *createmark surfaces 1 $sid
    *interactivemeshsurf 1 $size 4 4 1 0 0
    set rc [catch {
        set index 0
        foreach loop [hm_getsurfaceedges $sid] {
            foreach lid $loop {
                *set_meshedgeparams $index 1 1 0 0 0 [hm_linelength $lid] 0 0
                incr index
            }
        }
        # Native triangular map with shape smoothing and skew optimization;
        # density stays locked at one segment per hardpoint CAD subedge.
        *set_meshfaceparams 0 3 4 0 0 2 0.001 1 1
        *automesh 0 1 4
        *storemeshtodatabase 1
    } msg opts]
    *ameshclearsurface
    if {$rc} {return -options $opts $msg}
    set seed [::Glassmesh::shellElems $compName [list $sid]]
    if {![llength $seed]} {error "Missing native corner seed: $sid"}
    set nativeNonquad 0
    foreach e $seed {if {[hm_getvalue elems id=$e dataname=config]!=104} {set nativeNonquad 1}}
    set qr [::Glassmesh::qualitySummary [::Glassmesh::qualitySnapshot $seed]]
    if {$nativeNonquad || [dict get $qr below_threshold]} {
        # Three-block layout on the SAME native seed boundary; no hardpoint,
        # shared node, or incident-neighbour topology is rebuilt.
        set g [::Glassmesh::Mapping::chains $sid $seed]
        set candidate {};set candidateQuality {};set candidateOpts {};set bestTrial {};set bestQuality {};set bestScore {}
        foreach center {0.45 0.40 0.50 0.35 0.55 0.30 0.60 0.25 0.65 0.20 0.70 0.75 0.80} {
            lassign [::Glassmesh::Mapping::build $sid $g $center] trial internal
            set trialRc [catch {::Glassmesh::Mapping::quality $trial 2} trialQuality trialOpts]
            if {$trialRc} {
                *createmark elems 1 "by comp" $compName
                set allConn [::Glassmesh::bandConnectivity [hm_getmark elems 1]]
                catch {::Glassmesh::repairFlatFaceQuality $compName $sid $trial $allConn} repairMsg repairOpts
                set trialRc [catch {::Glassmesh::Mapping::quality $trial 2} trialQuality trialOpts]
            }
            if {!$trialRc} {
                set candidate $trial;set candidateQuality $trialQuality;set candidateOpts $trialOpts
                puts [list CORNER_LAYOUT_CENTER SID $sid CENTER $center QUALITY $trialQuality]
                break
            }
            set score [list [dict get $trialQuality nonpositive] [dict get $trialQuality below_threshold] [expr {-[dict get $trialQuality minimum]}]]
            set better 1
            if {[llength $bestScore]} {
                lassign $score np bl negmin;lassign $bestScore bnp bbl bnegmin
                if {$np>$bnp || ($np==$bnp && $bl>$bbl) || ($np==$bnp && $bl==$bbl && $negmin>$bnegmin)} {set better 0}
            }
            if {$better} {
                if {[llength $bestTrial]} {*createmark elems 1 {*}$bestTrial;*deletemark elems 1}
                set bestTrial $trial;set bestQuality $trialQuality;set bestScore $score
            } else {
                *createmark elems 1 {*}$trial;*deletemark elems 1
            }
        }
        if {![llength $candidate] && [llength $bestTrial]} {
            set candidate $bestTrial;set candidateQuality $bestQuality;set candidateOpts {}
            puts [list CORNER_LAYOUT_BEST_EFFORT SID $sid QUALITY $candidateQuality]
        }
        if {![llength $candidate]} {error "Corner layout failed for $sid"}
        set outline {}
        foreach edge [::Glassmesh::meshFreeEdges [::Glassmesh::bandConnectivity $candidate]] {lappend outline [lsort -integer $edge]}
        if {[lsort $outline] ne [lsort [dict get $g outline]]} {error "Corner interior layout changed boundary $sid"}
        dict for {n p} [dict get $g fixed] {if {[::Glassmesh::Mapping::xyz $n] ne $p} {error "Corner fixed boundary moved $sid/$n"}}
        *createmark elems 1 {*}$seed;*deletemark elems 1
        ::Glassmesh::cacheSurfaceMesh $compName $sid $candidate
        puts [list CORNER_NATIVE_LAYOUT SID $sid BEFORE $qr AFTER $candidateQuality BOUNDARY_UNCHANGED 1]
    } else {
        ::Glassmesh::cacheSurfaceMesh $compName $sid $seed
    }
    return 0
}

proc ::Glassmesh::remeshQuadOnly {compName sid size} {
    set old [::Glassmesh::shellElems $compName [list $sid]]
    if {[llength $old]} {*createmark elems 1 {*}$old;*deletemark elems 1}
    unset -nocomplain ::Glassmesh::mappedFaceElems($sid) ::Glassmesh::mappedFaceNodeCoords($sid)
    *currentcollector components $compName
    *surfacemode 1
    *createmark surfaces 1 $sid
    *interactivemeshsurf 1 $size 4 4 1 0 0
    set rc [catch {
        *set_meshfaceparams 0 4 4 0 0 2 0.001 1 1
        *automesh 0 1 4
        *storemeshtodatabase 1
    } msg opts]
    *ameshclearsurface
    if {$rc} {return -options $opts $msg}
    set seed [::Glassmesh::shellElems $compName [list $sid]]
    if {![llength $seed]} {error "Quad-only remesh produced no elements: $sid"}
    foreach e $seed {if {[hm_getvalue elems id=$e dataname=config]!=104} {error "Quad-only remesh left nonquad element: $sid/$e"}}
    ::Glassmesh::cacheSurfaceMesh $compName $sid $seed
    return $seed
}

# Legacy helper retained, not called by production mapping.
proc ::Glassmesh::remeshCornerPlaneLegacy {compName sid size} {
    ::Glassmesh::remeshSkipMeshed [list $sid] $size 步骤1 0.3 1
    set triangles {}
    foreach eid [::Glassmesh::shellElems $compName [list $sid]] {
        if {[hm_getvalue elems id=$eid dataname=config]==103} {lappend triangles $eid}
    }
    if {![llength $triangles]} {return 0}
    *createmark surfaces 1 $sid
    *defaultremeshsurf 1 $size 1 1 2 1 0 0 1 0 0 0 0
    set remaining {}
    foreach eid [::Glassmesh::shellElems $compName [list $sid]] {
        if {[hm_getvalue elems id=$eid dataname=config]==103} {lappend remaining $eid}
    }
    if {[llength $remaining]} {
        # 只对普通quads两次失败的角面重试;边界坐标足迹必须保持。
        set before {}
        foreach edge [::Glassmesh::meshFreeEdges [::Glassmesh::bandConnectivity [::Glassmesh::shellElems $compName [list $sid]]]] {
            foreach nid $edge {dict set before $nid [hm_getvalue nodes id=$nid dataname=coordinates]}
        }
        *createmark surfaces 1 $sid
        *defaultremeshsurf 1 $size 4 4 2 1 0 0 1 0 0 0 0
        set elems [::Glassmesh::shellElems $compName [list $sid]]
        set after {}; set remaining {}
        foreach eid $elems {
            if {[hm_getvalue elems id=$eid dataname=config]!=104} {lappend remaining $eid}
        }
        if {![llength $elems] || [llength $remaining]} {
            error "玻璃 $compName 角平面$sid quads-only重试仍非纯四边形,保留工作区并停止: $remaining"
        }
        foreach edge [::Glassmesh::meshFreeEdges [::Glassmesh::bandConnectivity $elems]] {
            foreach nid $edge {dict set after $nid [hm_getvalue nodes id=$nid dataname=coordinates]}
        }
        # HM重划会重新分配尚未被邻面引用的节点ID;比较唯一坐标足迹而非ID。
        set oldFoot {}; set newFoot {}
        dict for {nid p} $before {dict set oldFoot [format "%.5f,%.5f,%.5f" {*}$p] 1}
        dict for {nid p} $after {dict set newFoot [format "%.5f,%.5f,%.5f" {*}$p] 1}
        if {[dict size $before]!=[dict size $oldFoot] || [dict size $after]!=[dict size $newFoot]
            || [lsort [dict keys $oldFoot]] ne [lsort [dict keys $newFoot]]} {
            error "角平面$sid重试改变边界坐标足迹或产生重复节点,停止后续投影"
        }
        *createmark elems 1 {*}$elems
        set values [hm_getelemcheckvalues 1 2 jacobian]
        if {[llength $values]!=2*[llength $elems]} {error "角平面$sid质量查询不完整"}
        foreach {eid jac} $values {
            if {![string is double -strict $jac] || $jac<$::Glassmesh::jacobian} {error "角平面$sid重试单元$eid Jacobian=${jac}低于$::Glassmesh::jacobian,停止后续投影"}
        }
        puts "角平面$sid quads-only重试通过,边界保持,Jacobian达标"
    }
    return 1
}

# 以节点拓扑判断自由边,不把几何面有部分网格误判为整面已覆盖。
proc ::Glassmesh::meshFreeEdges {elements {allowNonmanifold 0}} {
    set counts {}; set pairs {}
    foreach eid [dict keys $elements] {
        set nodes [dict get $elements $eid]
        set n [llength $nodes]
        if {$n ni {3 4}} { error "条带边界仅支持三角形/四边形壳单元" }
        for {set i 0} {$i<$n} {incr i} {
            set pair [list [lindex $nodes $i] [lindex $nodes [expr {($i+1)%$n}]]]
            set key [lsort -integer $pair]
            dict incr counts $key
            dict set pairs $key $pair
        }
    }
    set out {}
    foreach key [dict keys $counts] {
        if {[dict get $counts $key]>2} {if {$allowNonmanifold} {continue};error "条带区域存在非流形网格边"}
        if {[dict get $counts $key]==1} { lappend out [dict get $pairs $key] }
    }
    return $out
}

proc ::Glassmesh::meshEdgeLoops {edges} {
    set graph {}
    foreach pair $edges {
        lassign $pair a b
        if {$a==$b} { error "条带边界含退化边" }
        dict lappend graph $a $b; dict lappend graph $b $a
    }
    foreach nid [dict keys $graph] {
        if {[llength [dict get $graph $nid]]!=2} { error "条带边界不闭合或存在分叉: 节点$nid" }
    }
    set visited {}; set loops {}
    foreach seed [lsort -integer [dict keys $graph]] {
        if {[dict exists $visited $seed]} { continue }
        set loop {}; set current $seed; set previous -1
        while {1} {
            lappend loop $current; dict set visited $current 1
            set next [lindex [dict get $graph $current] 0]
            if {$next==$previous} {set next [lindex [dict get $graph $current] 1]}
            if {$next==$seed} { break }
            if {[dict exists $visited $next]} { error "条带边界环发生交叉" }
            set previous $current; set current $next
        }
        lappend loops $loop
    }
    return $loops
}

# 同节点数闭环按整体方向和循环偏移配对,不逐点贪心拼接不同密度的边界。
proc ::Glassmesh::alignBandLoops {inner outer coordinates} {
    set n [llength $inner]
    if {$n<3 || [llength $outer]!=$n} { return -code error -errorcode {GLASSMESH BAND TOPOLOGY} "条带两侧节点数不同，必须先统一分段" }
    set areas {}
    foreach loop [list $inner $outer] {
        set area 0.0
        for {set i 0} {$i<$n} {incr i} {
            lassign [dict get $coordinates [lindex $loop $i]] x1 y1 z1
            lassign [dict get $coordinates [lindex $loop [expr {($i+1)%$n}]]] x2 y2 z2
            set area [expr {$area+$x1*$y2-$x2*$y1}]
        }
        if {abs($area)<1.0e-12} { error "条带边界环面积退化" }
        lappend areas $area
    }
    if {[lindex $areas 0]*[lindex $areas 1]<0} { set outer [lreverse $outer] }
    set bestScore 1.0e300; set bestShift -1
    for {set shift 0} {$shift<$n} {incr shift} {
        set score 0.0
        for {set i 0} {$i<$n} {incr i} {
            lassign [dict get $coordinates [lindex $inner $i]] x1 y1 z1
            lassign [dict get $coordinates [lindex $outer [expr {($i+$shift)%$n}]]] x2 y2 z2
            set score [expr {$score+pow($x1-$x2,2)+pow($y1-$y2,2)}]
            if {$score>$bestScore} {break}
        }
        if {$score<$bestScore} {set bestScore $score; set bestShift $shift}
    }
    set matched {}
    for {set i 0} {$i<$n} {incr i} {lappend matched [lindex $outer [expr {($i+$bestShift)%$n}]]}
    return $matched
}

proc ::Glassmesh::bandConnectivity {elems} {
    set result {}
    foreach eid $elems {
        if {[hm_getvalue elems id=$eid dataname=config] in {103 104}} {
            dict set result $eid [hm_getvalue elems id=$eid dataname=nodes]
        }
    }
    return $result
}

# 按共边拓扑逐排外走,保留整排节点和单元的一一对应。
proc ::Glassmesh::transitionBandRows {plane upper boundary} {
    set seen {}; foreach eid [dict keys $plane] {dict set seen $eid 1}
    set edges {}
    foreach eid [dict keys $upper] {
        set nodes [dict get $upper $eid]
        if {[llength $nodes]!=4} {error "上过渡排需要纯四边形网格"}
        for {set i 0} {$i<4} {incr i} {
            dict lappend edges [lsort -integer [list [lindex $nodes $i] [lindex $nodes [expr {($i+1)%4}]]]] $eid
        }
    }
    set rows [list $boundary]; set layers {}; set current $boundary; set n [llength $boundary]
    while {1} {
        set mapping {}; set layer {}; set open 0
        for {set i 0} {$i<$n} {incr i} {
            set a [lindex $current $i]; set b [lindex $current [expr {($i+1)%$n}]]
            set key [lsort -integer [list $a $b]]; set candidates {}
            if {[dict exists $edges $key]} {
                foreach eid [dict get $edges $key] {if {![dict exists $seen $eid]} {lappend candidates $eid}}
            }
            if {![llength $candidates]} {incr open; continue}
            if {[llength $candidates]!=1} {return -code error -errorcode {GLASSMESH BAND TOPOLOGY} "上过渡排存在分叉或重叠共边"}
            set eid [lindex $candidates 0]; set nodes [dict get $upper $eid]
            set j [lsearch -exact $nodes $a]
            if {[lindex $nodes [expr {($j+1)%4}]]==$b} {
                set ma [lindex $nodes [expr {($j+3)%4}]]; set mb [lindex $nodes [expr {($j+2)%4}]]
            } else {
                set ma [lindex $nodes [expr {($j+1)%4}]]; set mb [lindex $nodes [expr {($j+2)%4}]]
            }
            foreach {p m} [list $a $ma $b $mb] {
                if {[dict exists $mapping $p] && [dict get $mapping $p]!=$m} {return -code error -errorcode {GLASSMESH BAND TOPOLOGY} "上过渡排节点对应冲突"}
                dict set mapping $p $m
            }
            lappend layer $eid
        }
        if {![llength $layer]} {break}
        if {$open} {return -code error -errorcode {GLASSMESH BAND TOPOLOGY} "上过渡排不是完整闭环"}
        set next {}; foreach nid $current {lappend next [dict get $mapping $nid]}
        if {[llength [lsort -unique -integer $next]]!=$n || [llength [lsort -unique -integer $layer]]!=$n} {
            return -code error -errorcode {GLASSMESH BAND TOPOLOGY} "上过渡排节点或单元重复"
        }
        foreach eid $layer {dict set seen $eid 1}
        lappend rows $next; lappend layers $layer; set current $next
    }
    return [list $rows $layers]
}

proc ::Glassmesh::closestTransitionRow {rows outer coordinates} {
    if {[llength $rows]<3} {return -code error -errorcode {GLASSMESH BAND TOPOLOGY} "上过渡面缺少可对应的内部网格排"}
    set best -1; set scoreBest 1.0e300
    for {set k 1} {$k<[llength $rows]-1} {incr k} {
        set row [lindex $rows $k]; set score 0.0
        foreach a $row b $outer {
            lassign [dict get $coordinates $a] x1 y1 z1
            lassign [dict get $coordinates $b] x2 y2 z2
            set score [expr {$score+($x1-$x2)**2+($y1-$y2)**2}]
        }
        if {$score<$scoreBest} {set scoreBest $score; set best $k}
    }
    return $best
}

# 补带前置可行性检查:只读,不改模型。通过时直接返回 middle/oldCoordinates/
# interiorRows 给 createBottomFlatBand 复用,避免同一批过渡排重复遍历两次。
proc ::Glassmesh::prepareBottomBandAlignment {compName inner outer coordinates topPlane topSurfs} {
    set topBoundary [lindex [::Glassmesh::meshEdgeLoops [::Glassmesh::meshFreeEdges [::Glassmesh::bandConnectivity $topPlane]]] 0]
    foreach nid $topBoundary {dict set coordinates $nid [hm_getvalue nodes id=$nid dataname=coordinates]}
    set topBoundary [::Glassmesh::alignBandLoops $inner $topBoundary $coordinates]
    lassign [::Glassmesh::transitionBandRows [::Glassmesh::bandConnectivity $topPlane] \
        [::Glassmesh::bandConnectivity [::Glassmesh::shellElems $compName $topSurfs]] $topBoundary] rows layers
    foreach row $rows {foreach nid $row {dict set coordinates $nid [hm_getvalue nodes id=$nid dataname=coordinates]}}
    set rowIndex [::Glassmesh::closestTransitionRow $rows $outer $coordinates]
    set middle [lindex $rows $rowIndex]
    set oldCoordinates {}
    foreach m $middle {dict set oldCoordinates $m [hm_getvalue nodes id=$m dataname=coordinates]}
    set interiorRows [lrange $rows 1 [expr {$rowIndex-1}]]
    return [dict create middle $middle oldCoordinates $oldCoordinates interiorRows $interiorRows]
}

# 仅处理已映射下平面边缘与下弧面内边缘之间的欠覆盖闭环条带。
proc ::Glassmesh::completeBottomFlatBand {compName botTargetSurfs} {
    # bandPolicy(外部输入) 与 bandState(脚本结果) 分离:
    #   forceSkip=前置跳过, forceStrict=不允许跳过, auto=只读前置检查后自动判定。
    set policy [::Glassmesh::bandPolicyOf $compName]
    if {$policy eq "forceSkip"} {
        puts "\[band\] 玻璃 $compName bandPolicy=forceSkip，前置跳过下平面补带，由完整壳副本补齐下表面"
        ::Glassmesh::clearBottomBand $compName
        set ::Glassmesh::bottomBandElems($compName) {}
        set ::Glassmesh::bandState($compName) skipped
        return 0
    }
    set mapped $::Glassmesh::pairBotElems($compName)
    set topPlane $::Glassmesh::pairTopElems($compName)
    *createmark elems 1 "by comp" $compName
    *equivalence elements 1 0.001 1 2 0
    lassign [::Glassmesh::solidShellSurfs $compName] topSurfs botSurfs pureSides
    set innerLoops [::Glassmesh::meshEdgeLoops [::Glassmesh::meshFreeEdges [::Glassmesh::bandConnectivity $mapped]]]
    if {[llength $innerLoops]!=1} { error "下平面映射边缘不是单一闭环，停止条带补网格" }
    set inner [lindex $innerLoops 0]
    set coordinates {}; set bottomZ 0.0
    foreach nid $inner {
        set point [hm_getvalue nodes id=$nid dataname=coordinates]
        dict set coordinates $nid $point
        set bottomZ [expr {$bottomZ+[lindex $point 2]}]
    }
    set bottomZ [expr {$bottomZ/[llength $inner]}]
    set flatFree {}
    foreach pair [::Glassmesh::meshFreeEdges [::Glassmesh::bandConnectivity [::Glassmesh::shellElems $compName $botSurfs]]] {
        set onFlat 1
        foreach nid $pair {
            set point [hm_getvalue nodes id=$nid dataname=coordinates]
            dict set coordinates $nid $point
            if {abs([lindex $point 2]-$bottomZ)>1.0e-5} {set onFlat 0}
        }
        if {$onFlat} {lappend flatFree $pair}
    }
    if {![llength $flatFree]} { return 0 }
    set outerLoops {}
    if {[catch {::Glassmesh::meshEdgeLoops $flatFree} outerAll outerOpts]} {
        ::Glassmesh::clearBottomBand $compName
        set ::Glassmesh::bottomBandElems($compName) {}
        set ::Glassmesh::bandState($compName) skipped
        puts "\[band\] 玻璃 $compName 下平面自由边拓扑不兼容($outerAll)，改用完整壳副本补齐"
        return 0
    }
    foreach loop $outerAll {
        if {[lsort -integer $loop] ne [lsort -integer $inner]} {lappend outerLoops $loop}
    }
    if {[llength $outerLoops]!=1} {
        # 多个环:倒角让位后下平面边缘可能出现附加小环(倒角区/缺口区边界)。
        # 取 XY 面积最大的环当 outer(主轮廓),其余是局部特征环,不参与补带。
        if {[llength $outerLoops]==0} {
            # 没有外环:下平面映射边缘与下壳自由边完全一致(无未覆盖区)。
            # 倒角让位后这是正常形态,直接返回,由完整壳副本兜底下表面。
            if {$::Glassmesh::debug} {
                puts "\[band\] $compName 下平面无未覆盖区(映射边缘与下壳一致),跳过补带"
            }
            return 0
        }
        set bestLoop {}; set bestArea -1.0
        foreach loop $outerLoops {
            set area 0.0
            set m [llength $loop]
            for {set i 0} {$i<$m} {incr i} {
                lassign [dict get $coordinates [lindex $loop $i]] x1 y1 z1
                lassign [dict get $coordinates [lindex $loop [expr {($i+1)%$m}]]] x2 y2 z2
                set area [expr {$area+$x1*$y2-$x2*$y1}]
            }
            set area [expr {abs($area)/2.0}]
            if {$area > $bestArea} { set bestArea $area; set bestLoop $loop }
        }
        if {$::Glassmesh::debug} {
            puts "\[band\] $compName 下平面未覆盖区有 [llength $outerLoops] 个环,取面积最大环(面积=$bestArea)"
        }
        set outerLoops [list $bestLoop]
    }
    # 前置可行性检查(只读):边界分段不同或缺口过渡首排呈扇形时,
    # 整排一一对应不可能成立。此时显式记 bandState=skipped,而不是吞掉任意异常继续跑。
    if {[catch {
        set outer [::Glassmesh::alignBandLoops $inner [lindex $outerLoops 0] $coordinates]
        set align [::Glassmesh::prepareBottomBandAlignment $compName $inner $outer $coordinates $topPlane $topSurfs]
    } alignErr alignOpts]} {
        if {$policy eq "forceStrict" || ![::Glassmesh::isBandTopologyError $alignOpts]} {
            error "玻璃 $compName 下平面补带前置检查失败: $alignErr"
        }
        puts "\[band\] 玻璃 $compName 上过渡排存在整排拓扑不兼容($alignErr)，记 bandState=skipped，由完整壳副本补齐下表面"
        set ::Glassmesh::bandState($compName) skipped
        # 显式留空条带缓存:否则 pairSolidShells 会把整个下平壳当成"临时条带",
        # 对数万个单元逐个恢复边界(*nodemodify),耗时数分钟。
        set ::Glassmesh::bottomBandElems($compName) {}
        return 0
    }
    set ::Glassmesh::bandState($compName) strict
    return [::Glassmesh::createBottomFlatBand $compName $inner $outer \
        [dict get $align middle] [dict get $align oldCoordinates] $topSurfs $topPlane \
        $botTargetSurfs $bottomZ [dict get $align interiorRows]]
}

# 对齐最接近下接边界的上过渡整排,下条带复用相同排间拓扑。
# 方案A止损:面片网格自由边保守视为受保护边界(含特征交点/弧边)。
# 只限制补带拟覆盖的XY,不代替完整投影和实体质量验收。
# FEATURE不是TOPOLOGY错误,禁止auto吞错并转入完整壳投影。
proc ::Glassmesh::assertBandBoundaryMotion {compName before targets boundary tolerance} {
    set violations {}
    dict for {nid point} $before {
        if {![dict exists $boundary $nid]} { continue }
        lassign $point x y z
        lassign [dict get $targets $nid] tx ty tz
        set distance [expr {sqrt(($tx-$x)**2+($ty-$y)**2)}]
        if {$distance > $tolerance} {
            lappend violations [list node $nid xy_shift $distance before $point target [dict get $targets $nid]]
        }
    }
    if {[llength $violations]} {
        return -code error -errorcode {GLASSMESH BAND FEATURE} "玻璃 $compName 补带将移动[llength $violations]个受保护面边界节点(XY容差=$tolerance),特征可能丢失;已在移动前停止,保留工作区,不自动跳过补带: [lrange $violations 0 9]"
    }
}

proc ::Glassmesh::guardBottomBandFeatureMotion {compName middle outer oldCoordinates topSurfs} {
    set wanted {}; set targets {}; set boundary {}
    foreach nid $middle oid $outer {
        dict set wanted $nid 1
        dict set targets $nid [hm_getvalue nodes id=$oid dataname=coordinates]
    }
    foreach sid $topSurfs {
        set connectivity [::Glassmesh::bandConnectivity [::Glassmesh::shellElems $compName [list $sid]]]
        foreach edge [::Glassmesh::meshFreeEdges $connectivity] {
            foreach nid $edge {
                if {[dict exists $wanted $nid]} { dict set boundary $nid 1 }
            }
        }
    }
    ::Glassmesh::assertBandBoundaryMotion $compName $oldCoordinates $targets $boundary 1.0e-5
}

proc ::Glassmesh::createBottomFlatBand {compName inner outer middle oldCoordinates topSurfs topPlane botTargetSurfs bottomZ {interiorRows {}}} {
    # 所有节点写入之前检查;拒绝时不会挪上壳或创建条带单元。
    ::Glassmesh::guardBottomBandFeatureMotion $compName $middle $outer $oldCoordinates $topSurfs
    set upperTargets {}
    array unset topPlaneSet; array set topPlaneSet {}
    foreach eid $topPlane { set topPlaneSet($eid) 1 }
    foreach sid $topSurfs {
        set planeFace 0
        foreach eid [::Glassmesh::shellElems $compName [list $sid]] {
            if {[info exists topPlaneSet($eid)]} {set planeFace 1; break}
        }
        if {!$planeFace} {lappend upperTargets $sid}
    }
    set upperTargets [lsort -unique -integer $upperTargets]
    if {![llength $upperTargets]} {error "缺少上过渡弧面投影目标"}
    set n [llength $inner]
    set topConnectivity [::Glassmesh::bandConnectivity [::Glassmesh::shellElems $compName $topSurfs]]
    set beforeAreas {}
    foreach eid [dict keys $topConnectivity] {
        set ps {}; foreach nid [dict get $topConnectivity $eid] {lappend ps [hm_getvalue nodes id=$nid dataname=coordinates]}
        set area 0.0
        for {set j 0} {$j<4} {incr j} {
            lassign [lindex $ps $j] x1 y1 z1
            lassign [lindex $ps [expr {($j+1)%4}]] x2 y2 z2
            set area [expr {$area+($x1*$y2-$x2*$y1)/2.0}]
        }
        dict set beforeAreas $eid $area
    }
    *createmark solids 2 "by comp" $compName
    set bounds [hm_getboundingbox solids 2 1 0 0]
    set midZ [expr {([lindex $bounds 2]+[lindex $bounds 5])/2.0}]
    set startZ [expr {$midZ+0.001}]
    set code [catch {
        for {set i 0} {$i<$n} {incr i} {
            lassign [hm_getvalue nodes id=[lindex $outer $i] dataname=coordinates] x y z
            *setvalue nodes id=[lindex $middle $i] x=$x y=$y z=$startZ
        }
        *createmark nodes 1 {*}$middle
        *createmark surfaces 2 {*}$upperTargets
        *markprojecttomanysurfaces SourceEntityType=NODES SourceEntityTypeMarkId=1 \
            TargetEntityType=SURFS TargetEntityTypeMarkId=2 ProjectionType=1 VectorXComp=0 VectorYComp=0 VectorZComp=1
        foreach nid $middle {
            set z [lindex [hm_getvalue nodes id=$nid dataname=coordinates] 2]
            if {$z <= $startZ} {error "上弧面中间排节点$nid未成功对齐下平面接边界"}
        }
        foreach eid [dict keys $topConnectivity] {
            set ps {}; foreach nid [dict get $topConnectivity $eid] {lappend ps [hm_getvalue nodes id=$nid dataname=coordinates]}
            set area 0.0
            for {set j 0} {$j<4} {incr j} {
                lassign [lindex $ps $j] x1 y1 z1
                lassign [lindex $ps [expr {($j+1)%4}]] x2 y2 z2
                set area [expr {$area+($x1*$y2-$x2*$y1)/2.0}]
            }
            set oldArea [dict get $beforeAreas $eid]
            if {abs($oldArea)>1.0e-10 && $oldArea*$area<=0.0} {error "上过渡单元$eid对齐后折回或退化,停止补带"}
        }
    } value options]
    if {$code} {
        foreach nid $middle {
            lassign [dict get $oldCoordinates $nid] x y z
            *setvalue nodes id=$nid x=$x y=$y z=$z
        }
        return -options $options $value
    }
    *currentcollector components $compName
    set rows [list $inner]; set createdNodes {}; set added {}
    set code [catch {
        foreach sourceRow $interiorRows {
            set row {}
            foreach source $sourceRow {
                lassign [hm_getvalue nodes id=$source dataname=coordinates] x y z
                *createnode $x $y [expr {$bottomZ-0.001}] 0 0 0
                set nid [hm_latestentityid nodes]
                lappend createdNodes $nid; lappend row $nid
            }
            lappend rows $row
        }
        if {[llength $createdNodes]} {
            *createmark nodes 1 {*}$createdNodes
            *createmark surfaces 2 {*}$botTargetSurfs
            *markprojecttomanysurfaces SourceEntityType=NODES SourceEntityTypeMarkId=1 \
                TargetEntityType=SURFS TargetEntityTypeMarkId=2 ProjectionType=1 VectorXComp=0 VectorYComp=0 VectorZComp=1
            foreach nid $createdNodes {
                if {abs([lindex [hm_getvalue nodes id=$nid dataname=coordinates] 2]-$bottomZ)>0.001} {error "下条带内部节点$nid未落在下平面"}
            }
        }
        lappend rows $outer
        for {set r 0} {$r<[llength $rows]-1} {incr r} {
            set a [lindex $rows $r]; set b [lindex $rows [expr {$r+1}]]
            for {set i 0} {$i<$n} {incr i} {
                set next [expr {($i+1)%$n}]
                *createlist nodes 1 [lindex $a $i] [lindex $a $next] [lindex $b $next] [lindex $b $i]
                *createelement 104 1 1 0
                lappend added [hm_latestentityid elems]
            }
        }
        if {[llength $added]!=$n*([llength $rows]-1)} {error "下平面条带补网格数量不符"}
    } value options]
    if {$code} {
        if {[llength $added]} {*createmark elems 1 {*}$added; *deletemark elems 1}
        set ::Glassmesh::bottomBandNodes($compName) $createdNodes
        foreach nid $middle {
            lassign [dict get $oldCoordinates $nid] x y z
            *setvalue nodes id=$nid x=$x y=$y z=$z
        }
        return -options $options $value
    }
    set ::Glassmesh::completeTopElems($compName) [dict keys $topConnectivity]
    set ::Glassmesh::bottomBandElems($compName) $added
    set ::Glassmesh::bottomBandNodes($compName) $createdNodes
    set ::Glassmesh::bottomBandZ($compName) $bottomZ
    return [llength $added]
}

proc ::Glassmesh::clearBottomBand {compName} {
    if {[info exists ::Glassmesh::bottomBandElems($compName)]} {
        *createmark elems 1 "by comp" $compName
        set live [hm_getmark elems 1]; set old {}
        array unset liveSet; array set liveSet {}
        foreach eid $live { set liveSet($eid) 1 }
        foreach eid $::Glassmesh::bottomBandElems($compName) {if {[info exists liveSet($eid)]} {lappend old $eid}}
        if {[llength $old]} {*createmark elems 1 {*}$old; *deletemark elems 1}
        unset ::Glassmesh::bottomBandElems($compName)
    }
    # 已关联几何的内部节点不能用deletemark单独删除,随工作几何组件统一清理。
    unset -nocomplain ::Glassmesh::bottomBandNodes($compName)
    unset -nocomplain ::Glassmesh::bottomBandZ($compName)
}

# 入口：表面网格划分(按规定顺序严格执行):
#   步骤1 上表面四角 1/4 圆角平面(cornerPlaneTop) → 四角尺寸 cornerSize
#   步骤2 上表面其余平面(faceSurfsTop 去过渡圆弧面) → 网格尺寸 meshSize
#   步骤3 上表面网格复制一份 + 原件投影到对应下表面
#   步骤4 剩余面 → 网格尺寸 meshSize
# 旧过渡首排与待投影平面共节点,先删除该排,避免投影拉坏后脱离几何关联而残留。
proc ::Glassmesh::clearUpperTransitionRow {compName topPlane} {
    unset -nocomplain ::Glassmesh::shellSetGroups($compName)
    set boundary {}
    foreach edge [::Glassmesh::meshFreeEdges [::Glassmesh::bandConnectivity $topPlane]] {
        dict set boundary [lsort -integer $edge] 1
    }
    lassign [::Glassmesh::solidShellSurfs $compName] topSurfs bottomSurfs sides
    set plane {}; foreach eid $topPlane {dict set plane $eid 1}
    set stale {}
    foreach eid [::Glassmesh::shellElems $compName $topSurfs] {
        if {[dict exists $plane $eid]} {continue}
        set nodes [hm_getvalue elems id=$eid dataname=nodes]
        set n [llength $nodes]
        for {set i 0} {$i<$n} {incr i} {
            set edge [lsort -integer [list [lindex $nodes $i] [lindex $nodes [expr {($i+1)%$n}]]]]
            if {[dict exists $boundary $edge]} {lappend stale $eid; break}
        }
    }
    if {[info exists ::Glassmesh::completeTopElems($compName)]} {
        *createmark elems 1 "by comp" $compName
        set live [hm_getmark elems 1]
        array unset liveSet; array set liveSet {}
        foreach eid $live { set liveSet($eid) 1 }
        foreach eid $::Glassmesh::completeTopElems($compName) {
            if {[info exists liveSet($eid)] && ![dict exists $plane $eid]} {lappend stale $eid}
        }
        unset ::Glassmesh::completeTopElems($compName)
    }
    set stale [lsort -unique -integer $stale]
    if {[llength $stale]} {
        *createmark elems 1 {*}$stale
        *deletemark elems 1
    }
    return [llength $stale]
}

proc ::Glassmesh::liveElemsOnSurf {sid} {
 *createmark elems 2 "by surface" $sid
 set result {}
 foreach eid [hm_getmark elems 2] {
  set config [hm_getvalue elems id=$eid dataname=config]
  if {$config in {103 104}} {lappend result $eid}
 }
 return [lsort -unique -integer $result]
}

proc ::Glassmesh::surfaceMeshCoverage {sid size} {
 set es [::Glassmesh::liveElemsOnSurf $sid]
 set area 0.0
 catch {set area [hm_getareaofsurface surfs $sid]}
 set cov 0.0
 if {$area>1.0e-9 && $size>0} {set cov [expr {[llength $es]*$size*$size/$area}]}
 return [list $es $cov]
}

proc ::Glassmesh::detectManualSurfaceFaces {comp} {
 set manual {}
 *createmark surfaces 1 "by comp" $comp
 foreach sid [hm_getmark surfaces 1] {
  lassign [::Glassmesh::surfaceMeshCoverage $sid $::Glassmesh::meshSize] es cov
  if {[llength $es] && $cov>=0.3} {dict set manual $sid 1}
 }
 return $manual
}

proc ::Glassmesh::refreshSurfaceCoordinateCache {comp} {
 set sids {}
 if {[info exists ::Glassmesh::mappedFaces($comp)]} {lappend sids {*}$::Glassmesh::mappedFaces($comp)}
 if {[info exists ::Glassmesh::cachedSurfaces($comp)]} {lappend sids {*}$::Glassmesh::cachedSurfaces($comp)}
 foreach sid [lsort -unique -integer $sids] {
  if {![info exists ::Glassmesh::mappedFaceElems($sid)]} {continue}
  set coords {}
  foreach eid $::Glassmesh::mappedFaceElems($sid) {
   foreach nid [hm_getvalue elems id=$eid dataname=nodes] {
    if {![dict exists $coords $nid]} {dict set coords $nid [hm_getvalue nodes id=$nid dataname=coordinates]}
   }
  }
  set ::Glassmesh::mappedFaceNodeCoords($sid) $coords
 }
}

proc ::Glassmesh::surfaceCacheStale {comp} {
 if {![info exists ::Glassmesh::mappedReady($comp)]} {return 1}
 *createmark elems 1 "by comp" $comp;set live {}
 foreach e [hm_getmark elems 1] {dict set live $e 1}
 set sids {}
 if {[info exists ::Glassmesh::mappedFaces($comp)]} {lappend sids {*}$::Glassmesh::mappedFaces($comp)}
 if {[info exists ::Glassmesh::cachedSurfaces($comp)]} {lappend sids {*}$::Glassmesh::cachedSurfaces($comp)}
 foreach sid [lsort -unique -integer $sids] {
  if {![info exists ::Glassmesh::mappedFaceElems($sid)]} {return 1}
  set cachedSet {}
  foreach e $::Glassmesh::mappedFaceElems($sid) {
   if {![dict exists $live $e]} {return 1}
   dict set cachedSet $e 1
  }
  foreach e [::Glassmesh::liveElemsOnSurf $sid] {
   if {![dict exists $cachedSet $e]} {return 1}
  }
  if {[info exists ::Glassmesh::mappedFaceNodeCoords($sid)]} {
   dict for {n p} $::Glassmesh::mappedFaceNodeCoords($sid) {
    if {[catch {set q [hm_getvalue nodes id=$n dataname=coordinates]}] || $q ne $p} {return 1}
   }
  }
 }
 return 0
}

proc ::Glassmesh::pairedBottomForTop {comp top bottoms} {
 *createmark solids 1 "by comp" $comp;set solids [hm_getmark solids 1]
 set candidates {}
 foreach b $solids {
  *createmark surfaces 2 "by solids" $b;set owned [hm_getmark surfaces 2]
  if {$top ni $owned} {continue}
  foreach sid $owned {if {$sid in $bottoms} {lappend candidates $sid}}
 }
 set candidates [lsort -unique -integer $candidates]
 if {[llength $candidates]!=1} {error "Native solid top/bottom target is ambiguous $top: $candidates"}
 return [lindex $candidates 0]
}

proc ::Glassmesh::cacheLiveSurfaceMesh {comp sid} {
 set es [::Glassmesh::liveElemsOnSurf $sid]
 if {[llength $es]} {::Glassmesh::cacheSurfaceMesh $comp $sid $es}
 return $es
}

proc ::Glassmesh::meshMissingSurface {comp sid size} {
 set es [::Glassmesh::liveElemsOnSurf $sid]
 if {[llength $es]} {::Glassmesh::cacheSurfaceMesh $comp $sid $es;return $es}
 set density {}
 foreach line [::Glassmesh::surfEdgeLines $sid] {
  set best 0
  foreach ns [hm_getsurfacesfromedge $line] {
   if {$ns==$sid} {continue}
   set adjacent [::Glassmesh::liveElemsOnSurf $ns]
   if {![llength $adjacent]} {continue}
   set nodes {}
   foreach eid $adjacent {foreach n [hm_getvalue elems id=$eid dataname=nodes] {dict set nodes $n 1}}
   lassign [hm_getlinestartpoint $line] ax ay az
   lassign [hm_getlineendpoint $line] bx by bz
   set dx [expr {$bx-$ax}];set dy [expr {$by-$ay}];set den [expr {$dx*$dx+$dy*$dy}]
   if {$den<=1.0e-16} {continue}
   set onLine {}
   set tol [expr {max(1.0e-5,$::Glassmesh::meshMinSize*0.1)}]
   foreach n [dict keys $nodes] {
    lassign [hm_getvalue nodes id=$n dataname=coordinates] x y z
    set t [expr {(($x-$ax)*$dx+($y-$ay)*$dy)/$den}]
    set d [expr {abs(($x-$ax)*$dy-($y-$ay)*$dx)/sqrt($den)}]
    if {$d<=$tol && $t>=-$tol/sqrt($den) && $t<=1+$tol/sqrt($den)} {dict set onLine [list $t $n] 1}
   }
   if {[dict size $onLine]>=2} {set best [expr {[dict size $onLine]-1}]}
  }
  if {$best>0} {dict set density $line $best}
 }
 set new [::Glassmesh::meshSurfaceGroup $comp [list $sid] $size 4 $density]
 ::Glassmesh::cacheSurfaceMesh $comp $sid [::Glassmesh::liveElemsOnSurf $sid]
 return $new
}

proc ::Glassmesh::pairExistingShells {comp topSurfs botSurfs} {
 lassign [::Glassmesh::solidShellSurfs $comp] unusedTop unusedBottom sides
 set top [::Glassmesh::shellElems $comp $topSurfs]
 set bot [::Glassmesh::shellElems $comp $botSurfs]
 set side [::Glassmesh::shellElems $comp $sides]
 if {![llength $top] || ![llength $bot]} {error "人工面网格不完整:上壳[llength $top] 下壳[llength $bot]"}
 foreach e [concat $top $bot $side] {
  if {[hm_getvalue elems id=$e dataname=config]!=104} {error "人工面网格必须为纯四边形: $e"}
 }
 *createmark elems 1 {*}$top;*equivalence elements 1 0.001 1 2 0
 *createmark elems 1 {*}$bot;*equivalence elements 1 0.001 1 2 0
 if {[llength $side]} {*createmark elems 1 {*}$side;*equivalence elements 1 0.001 1 2 0}
 if {[llength $top]!=[llength $bot]} {error "人工上下壳单元数不一致:上[llength $top] 下[llength $bot],无法拉伸"}
 set topRows {};set botRows {}
 foreach e $top {
  set c [list 0 0 0];set n 0
  foreach nid [hm_getvalue elems id=$e dataname=nodes] {
   lassign [hm_getvalue nodes id=$nid dataname=coordinates] x y z
   set c [list [expr {[lindex $c 0]+$x}] [expr {[lindex $c 1]+$y}] [expr {[lindex $c 2]+$z}]]
   incr n
  }
  set c [list [expr {[lindex $c 0]/$n}] [expr {[lindex $c 1]/$n}] [expr {[lindex $c 2]/$n}]]
  dict set topRows $e $c
 }
 foreach e $bot {
  set c [list 0 0 0];set n 0
  foreach nid [hm_getvalue elems id=$e dataname=nodes] {
   lassign [hm_getvalue nodes id=$nid dataname=coordinates] x y z
   set c [list [expr {[lindex $c 0]+$x}] [expr {[lindex $c 1]+$y}] [expr {[lindex $c 2]+$z}]]
   incr n
  }
  set c [list [expr {[lindex $c 0]/$n}] [expr {[lindex $c 1]/$n}] [expr {[lindex $c 2]/$n}]]
  dict set botRows $e $c
 }
 *createmark solids 1 "by comp" $comp;set box [hm_getboundingbox solids 1 1 0 0]
 set diag [expr {sqrt(([lindex $box 3]-[lindex $box 0])**2+([lindex $box 4]-[lindex $box 1])**2+([lindex $box 5]-[lindex $box 2])**2)}]
 set matchTol [expr {max($::Glassmesh::meshSize*2.0,$diag*0.002)}]
 set used {};set topOrder {};set botOrder {};set copyMap {}
 foreach te [lsort -integer $top] {
  set tc [dict get $topRows $te];set best Inf;set be {}
  foreach candidate [lsort -integer $bot] {
   if {[dict exists $used $candidate]} {continue}
   set bc [dict get $botRows $candidate]
   set d [expr {([lindex $tc 0]-[lindex $bc 0])**2+([lindex $tc 1]-[lindex $bc 1])**2}
   if {$d<$best} {set best $d;set be $candidate}
  }
  if {$be eq {} || sqrt($best)>$matchTol} {error "人工上下壳无法一一对应: top=$te center=$tc best=$be distance=[expr {sqrt($best)}] tolerance=$matchTol"}
  dict set used $be 1;lappend topOrder $te;lappend botOrder $be;dict set copyMap $te $be
 }
 set tnodes [lrange [hm_getvalue elems id=[lindex $topOrder 0] dataname=nodes] 0 2]
 set firstBot [lindex $botOrder 0];set bnodes {}
 foreach nid $tnodes {
  lassign [hm_getvalue nodes id=$nid dataname=coordinates] x y z
  set best Inf;set chosen {}
  foreach bid [hm_getvalue elems id=$firstBot dataname=nodes] {
   lassign [hm_getvalue nodes id=$bid dataname=coordinates] bx by bz
   set d [expr {($x-$bx)**2+($y-$by)**2}
   if {$d<$best} {set best $d;set chosen $bid}
  }
  lappend bnodes $chosen
 }
 if {[llength [lsort -unique $bnodes]]!=3} {error "人工上下壳参考节点不唯一"}
 set sideLabels {};set sideFaceMap {}
 if {[llength $side]} {lassign [::Glassmesh::classifyRebuiltSideElements $comp $sides $side] sideLabels sideFaceMap}
 set setGroups [::Glassmesh::coatShellSetGroups $comp $topOrder $copyMap $sides $sideLabels]
 catch {array unset ::Glassmesh::rebuiltSideElems($comp)}
 dict for {sid es} $sideFaceMap {set ::Glassmesh::rebuiltSideElems($comp,$sid) $es}
 set ::Glassmesh::shellSetGroups($comp) $setGroups
 set ::Glassmesh::pairTopElems($comp) $topOrder
 set ::Glassmesh::pairBotElems($comp) $botOrder
 set ::Glassmesh::pairAlignNodes($comp) [concat $tnodes $bnodes]
 set ::Glassmesh::bandState($comp) skipped
 set ::Glassmesh::bottomBandElems($comp) {}
 set ::Glassmesh::manualPairReady($comp) 1
 puts [list GLASSMESH_MANUAL_SHELL_PAIR COMP $comp TOP [llength $topOrder] BOTTOM [llength $botOrder] SIDE [llength $side] MATCH_TOLERANCE $matchTol]
 return [list $topOrder $botOrder]
}

proc ::Glassmesh::bottomProjectionTargets {comp cornerPlaneList flatFaceList} {
 set topArc {}
 foreach sid $::Glassmesh::faceSurfsTop($comp) {
  if {$sid ni $flatFaceList && $sid ni $cornerPlaneList} {lappend topArc $sid}
 }
 set topCats {}
 foreach {catName sids} [list flat $flatFaceList arc $topArc] {
  foreach sid $sids {
   *createmark surfaces 2 $sid
   if {[catch {set sb [::Glassmesh::surfaceBounds $sid]}]} {continue}
   lappend topCats [list $catName [lindex $sb 0] [lindex $sb 1] [lindex $sb 3] [lindex $sb 4]]
  }
 }
 set botFlat {}
 foreach sid $::Glassmesh::faceSurfsBottom($comp) {
  *createmark surfaces 2 $sid
  if {[catch {set sb [::Glassmesh::surfaceBounds $sid]}]} {continue}
  set bx0 [lindex $sb 0];set by0 [lindex $sb 1];set bx1 [lindex $sb 3];set by1 [lindex $sb 4]
  set bestCat flat;set bestOv -1.0
  foreach t $topCats {
   lassign $t tcat tx0 ty0 tx1 ty1
   set ox [expr {min($bx1,$tx1)-max($bx0,$tx0)}]
   set oy [expr {min($by1,$ty1)-max($by0,$ty0)}]
   if {$ox<=0 || $oy<=0} {continue}
   set ov [expr {$ox*$oy}]
   if {$ov>$bestOv} {set bestOv $ov;set bestCat $tcat}
  }
  if {$bestCat eq "flat"} {lappend botFlat $sid}
 }
 set targets $botFlat
 if {[info exists ::Glassmesh::cornerPlaneBottom($comp)]} {
  foreach sid $::Glassmesh::cornerPlaneBottom($comp) {
   if {[string is integer -strict $sid] && $sid>0} {lappend targets $sid}
  }
 }
 return [lsort -unique -integer $targets]
}

proc ::Glassmesh::meshOffsetTopShellGrouped {comp} {
 lassign [::Glassmesh::solidShellSurfs $comp] topSurfs botSurfs sides
 *createmark solids 1 "by comp" $comp;set shellBox [hm_getboundingbox solids 1 1 0 0]
 set shellMid [expr {([lindex $shellBox 2]+[lindex $shellBox 5])/2.0}]
 set internal [::Glassmesh::findGlassInternalSurfs $comp]
 set groupSurfs {}
 *createmark surfaces 1 "by comp" $comp
 foreach sid [hm_getmark surfaces 1] {
  if {$sid in $internal} {continue}
  set bb [::Glassmesh::surfaceBounds $sid]
  if {[lindex $bb 2]>=$shellMid-1.0e-6} {lappend groupSurfs $sid}
 }
 set groupSurfs [lsort -unique -integer $groupSurfs]
 set cornerLines {}
 if {[info exists ::Glassmesh::cornerPlaneTop($comp)]} {
  foreach sid $::Glassmesh::cornerPlaneTop($comp) {foreach line [::Glassmesh::surfEdgeLines $sid] {dict set cornerLines $line 1}}
 }
 set density {}
 foreach sid $groupSurfs {
  foreach line [::Glassmesh::surfEdgeLines $sid] {
   if {[dict exists $cornerLines $line]} {dict set density $line 1;continue}
   set length [hm_linelength $line]
   set n [expr {max(1,int(round($length/$::Glassmesh::meshSize)))}]
   if {$length>$::Glassmesh::meshSize && $n%2} {incr n}
   dict set density $line $n
  }
 }
 puts [list GLASSMESH_OFFSET_TOP_GROUP_MESH COMP $comp FACES [llength $groupSurfs] EDGES [dict size $density]]
 ::Glassmesh::meshSurfaceGroup $comp $groupSurfs $::Glassmesh::meshSize 4 {} 0
 foreach sid $groupSurfs {
  set es [::Glassmesh::shellElems $comp [list $sid]]
  if {![llength $es]} {error "Grouped offset top shell left empty face: $sid"}
  foreach e $es {foreach n [hm_getvalue elems id=$e dataname=nodes] {
   set z [lindex [hm_getvalue nodes id=$n dataname=coordinates] 2]
   if {$z<$shellMid-1.0e-6} {error "Grouped upper shell contains lower node: surface=$sid element=$e node=$n z=$z mid=$shellMid"}
  }}
  ::Glassmesh::cacheSurfaceMesh $comp $sid $es
 }
 return $groupSurfs
}

proc ::Glassmesh::meshGlassFacesManual {comp manual} {
 set ::Glassmesh::manualSurfaceFaces($comp) $manual
 puts [list GLASSMESH_MANUAL_SURFACE_INPUT COMP $comp FACES [dict keys $manual]]
 set cornerPlaneList {}
 if {[info exists ::Glassmesh::cornerPlaneTop($comp)]} {
  foreach sid $::Glassmesh::cornerPlaneTop($comp) {
   if {[string is integer -strict $sid] && $sid>0} {lappend cornerPlaneList $sid}
  }
 }
 lassign [::Glassmesh::splitTopFlatArc $comp] flatFaceList arcFaceList curvedWhy flatCut
 set otherFlats {}
 foreach sid $flatFaceList {if {$sid ni $cornerPlaneList} {lappend otherFlats $sid}}
 set flatFaceList $otherFlats
 set topMeshedList [concat $cornerPlaneList $flatFaceList]
 set botTargetList [::Glassmesh::bottomProjectionTargets $comp $cornerPlaneList $flatFaceList]
 set pairPlan {}
 foreach top $topMeshedList {
  set bottom [::Glassmesh::pairedBottomForTop $comp $top $botTargetList]
  dict set pairPlan $top $bottom
 }
 set forwardTops {};set forwardBots {};set reverseTops {};set reverseBots {}
 foreach {top bottom} $pairPlan {
  set topManual [dict exists $manual $top]
  set botManual [dict exists $manual $bottom]
  if {$topManual && $botManual} {continue}
  if {$botManual} {
   lappend reverseTops $top;lappend reverseBots $bottom
  } else {
   if {!$topManual} {
    if {$top in $cornerPlaneList} {
     ::Glassmesh::remeshCornerPlane $comp $top $::Glassmesh::cornerSize
    } else {
     ::Glassmesh::meshMissingSurface $comp $top $::Glassmesh::meshSize
    }
   }
   lappend forwardTops $top;lappend forwardBots $bottom
  }
 }
 if {[llength $forwardTops]} {
  set source [::Glassmesh::shellElems $comp $forwardTops]
  set copyMap [::Glassmesh::projectPairedFlatFaces $comp $forwardTops $forwardBots $source]
  set ::Glassmesh::pairBotElems($comp) $source
  set ::Glassmesh::pairTopElems($comp) [dict values $copyMap]
 }
 if {[llength $reverseTops]} {
  set source [::Glassmesh::shellElems $comp $reverseBots]
  set copyMap [::Glassmesh::projectPairedFlatFaces $comp $reverseBots $reverseTops $source]
  set ::Glassmesh::pairTopElems($comp) $source
  set ::Glassmesh::pairBotElems($comp) [dict values $copyMap]
 }
 set internal [::Glassmesh::findGlassInternalSurfs $comp]
 set remaining {};set seen {}
 *createmark solids 3 "by comp" $comp
 foreach b [hm_getmark solids 3] {
  *createmark surfaces 3 "by solids" $b
  foreach sid [hm_getmark surfaces 3] {
   if {$sid in $seen} {continue}
   lappend seen $sid
   if {$sid in $topMeshedList || $sid in $botTargetList || $sid in $internal} {continue}
   lappend remaining $sid
  }
 }
 foreach sid $botTargetList {
  if {![llength [::Glassmesh::liveElemsOnSurf $sid]] && $sid ni $internal && $sid ni $remaining} {lappend remaining $sid}
 }
 foreach sid $remaining {
  if {[dict exists $manual $sid]} {
   ::Glassmesh::cacheLiveSurfaceMesh $comp $sid
  } else {
   ::Glassmesh::meshMissingSurface $comp $sid $::Glassmesh::meshSize
  }
 }
 *createmark elems 1 "by comp" $comp
 set all [hm_getmark elems 1]
 if {[llength $all]} {*createmark elements 1 {*}$all;*equivalence elements 1 0.001 1 2 0}
 lassign [::Glassmesh::solidShellSurfs $comp] topSurfs botSurfs sides
 foreach sid [concat $topSurfs $botSurfs $sides] {
  set es [::Glassmesh::shellElems $comp [list $sid]]
  if {![llength $es]} {set es [::Glassmesh::cacheLiveSurfaceMesh $comp $sid]}
  if {![llength $es]} {error "人工/自动混合面网格仍缺少面网格: $sid"}
 }
 lassign [::Glassmesh::solidShellSurfs $comp] topSurfs botSurfs sides
 foreach sid [concat $topSurfs $botSurfs $sides] {
  if {[dict exists $manual $sid]} {continue}
  set needQuad 0
  foreach e [::Glassmesh::shellElems $comp [list $sid]] {
   if {[hm_getvalue elems id=$e dataname=config]!=104} {set needQuad 1;break}
  }
  if {$needQuad} {::Glassmesh::remeshQuadOnly $comp $sid $::Glassmesh::meshSize}
 }
 set plateElems {}
 foreach sid [concat $cornerPlaneList $flatFaceList] {lappend plateElems {*}[::Glassmesh::shellElems $comp [list $sid]]}
 set ::Glassmesh::plateMeshElems($comp) [lsort -unique -integer $plateElems]
 set preserveIndependentShells 0
 foreach sid [concat $botSurfs $sides] {
  if {[dict exists $manual $sid]} {set preserveIndependentShells 1;break}
 }
 if {$preserveIndependentShells} {
  ::Glassmesh::pairExistingShells $comp $topSurfs $botSurfs
 } else {
  lassign [::Glassmesh::pairSolidShells $comp $topSurfs $botSurfs] pairedTop pairedBot
  foreach sid [concat $topSurfs $botSurfs $sides] {
   set es [::Glassmesh::shellElems $comp [list $sid]]
   if {[llength $es]} {::Glassmesh::cacheSurfaceMesh $comp $sid $es}
  }
 }
 set ::Glassmesh::mappedFaces($comp) [concat $topSurfs $botSurfs $sides]
 set ::Glassmesh::mappedReady($comp) 1
 ::Glassmesh::Mapping::requireCache $comp
 puts [list GLASSMESH_MANUAL_SURFACE_COMPLETE COMP $comp TOP_FACES [llength $topSurfs] BOTTOM_FACES [llength $botSurfs] SIDE_FACES [llength $sides] INDEPENDENT_SHELLS $preserveIndependentShells]
}

# 步骤1/2 受 skipMeshedFaces 控制:已有完整网格的面不重划,但仍留在分类列表里,
# 步骤3 取源单元、反推弧面、步骤4 排除表全靠那两个列表,剔掉会连环出错。
proc ::Glassmesh::meshGlassFaces {} {
    if {[llength $::Glassmesh::selectCompList]==0} {
        Message "未选择玻璃部件，请先点 挑选玻璃组件"
        return
    }
    foreach c $::Glassmesh::selectCompList {
        ::Glassmesh::requirePhase $c {hardpoints surface} "表面网格划分"
    }
    foreach compName $::Glassmesh::selectCompList {
        if {![info exists ::Glassmesh::faceSurfsTop($compName)]} {
            Message "玻璃 $compName 未识别上表面，请先点 增加硬点"
            continue
        }

        set manualFaces [::Glassmesh::detectManualSurfaceFaces $compName]
        if {[info exists ::Glassmesh::mappedReady($compName)] && ![::Glassmesh::surfaceCacheStale $compName]} {
            ::Glassmesh::Mapping::requireCache $compName
            puts "玻璃 $compName 已完成角映射,保留现有网格;改变参数请从原实体重建"
            continue
        }
        if {[info exists ::Glassmesh::mappedReady($compName)]} {
            ::Glassmesh::Mapping::clear $compName
            unset -nocomplain ::Glassmesh::pairTopElems($compName) ::Glassmesh::pairBotElems($compName)
            unset -nocomplain ::Glassmesh::pairAlignNodes($compName) ::Glassmesh::manualPairReady($compName)
        }
        if {[dict size $manualFaces]} {
            set manualCornerList {}
            if {[info exists ::Glassmesh::cornerPlaneTop($compName)]} {
                foreach sid $::Glassmesh::cornerPlaneTop($compName) {
                    if {[string is integer -strict $sid] && $sid>0} {lappend manualCornerList $sid}
                }
            }
            lassign [::Glassmesh::splitTopFlatArc $compName] manualFlatList manualArcList manualWhy manualCut
            set manualTopSet {}
            foreach sid [concat $manualCornerList $manualFlatList] {dict set manualTopSet $sid 1}
            set manualTopOnly 1
            foreach sid [dict keys $manualFaces] {
                if {![dict exists $manualTopSet $sid]} {set manualTopOnly 0;break}
            }
            if {!$manualTopOnly} {
                ::Glassmesh::meshGlassFacesManual $compName $manualFaces
                continue
            }
            set ::Glassmesh::manualSurfaceFaces($compName) $manualFaces
            puts [list GLASSMESH_MANUAL_TOP_FASTPATH COMP $compName FACES [dict keys $manualFaces]]
        }
        if {[info exists ::Glassmesh::secondaryOffsetMode($compName)] && $::Glassmesh::secondaryOffsetMode($compName)} {set ::Glassmesh::fragmentedCorner 1}
        set groupedOffsetTop 0;set groupedOffsetTopSurfs {}
        if {![dict size $manualFaces] && [info exists ::Glassmesh::secondaryOffsetMode($compName)] && $::Glassmesh::secondaryOffsetMode($compName)} {
            set groupedOffsetTopSurfs [::Glassmesh::meshOffsetTopShellGrouped $compName]
            set ::Glassmesh::offsetUpperShellSurfs($compName) $groupedOffsetTopSurfs
            set groupedOffsetTop 1
        }
        ::Glassmesh::Mapping::validateParameters
        set surfaceStarted [clock milliseconds];set stageStarted $surfaceStarted
        # ---- 步骤1：上表面四角 1/4 圆角平面 → cornerSize ----
        # 先划四角(小尺寸),后划的大面在共享边界上跟着四角已有节点走
        set cornerPlaneList {}
        if {[info exists ::Glassmesh::cornerPlaneTop($compName)]} {
            foreach sid $::Glassmesh::cornerPlaneTop($compName) {
                if {[string is integer -strict $sid] && $sid > 0} { lappend cornerPlaneList $sid }
            }
        }
        foreach sid $cornerPlaneList {
            if {$groupedOffsetTop} {continue}
            if {[info exists ::Glassmesh::manualSurfaceFaces($compName)] && [dict exists $::Glassmesh::manualSurfaceFaces($compName) $sid]} {
                ::Glassmesh::cacheLiveSurfaceMesh $compName $sid
                continue
            }
            # 与GUI单面quads命令一致,不使用quads only强制填满奇数边界。
            # 加硬点时把圆弧边段配为偶数,减少三角形并改善角内排布。
            ::Glassmesh::remeshCornerPlane $compName $sid $::Glassmesh::cornerSize
        }

        ::Glassmesh::logMeshTime $compName corner_mesh $stageStarted
        set stageStarted [clock milliseconds]
        # ---- 步骤2：上表面其余平面(过渡圆弧面留到步骤4) → meshSize ----
        lassign [::Glassmesh::splitTopFlatArc $compName] flatFaceList arcFaceList curvedWhy flatCut
        set otherFlats {};foreach sid $flatFaceList {if {$sid ni $cornerPlaneList} {lappend otherFlats $sid}}
        set flatFaceList $otherFlats
        if {[llength $flatFaceList] > 0 && !$groupedOffsetTop} {
            ::Glassmesh::remeshSkipMeshed $flatFaceList $::Glassmesh::meshSize 步骤2 0.3 4 1 $compName
        }
        # 跳过的面也要进 plateMeshElems:buildCoatSets 靠它删盖板2D网格,漏了会残留一层壳
        set plateElems {}
        foreach sid $flatFaceList { foreach e [::Glassmesh::elemsOnSurf $sid] { lappend plateElems $e } }
        if {$::Glassmesh::debug} {
            puts "\[dbg\] 步骤1四角=[llength $cornerPlaneList] 步骤2平面=[llength $flatFaceList] 下弯门限=[format %.4f $flatCut]"
            if {[llength $curvedWhy] > 0} {
                puts "\[dbg\]   留到步骤4的过渡圆弧面[llength $curvedWhy]张: [join $curvedWhy { }]"
            }
        }
        set ::Glassmesh::plateMeshElems($compName) $plateElems

        ::Glassmesh::logMeshTime $compName flat_mesh $stageStarted
        set stageStarted [clock milliseconds]
        # ---- 步骤3：上表面网格复制一份,原件投影到对应下表面(上下一一对应) ----
        set topMeshedList [concat $cornerPlaneList $flatFaceList];set edgeDensity {}
        set protectedTops {}
        if {[info exists ::Glassmesh::manualSurfaceFaces($compName)]} {set protectedTops $::Glassmesh::manualSurfaceFaces($compName)}
        ::Glassmesh::prepareTopSurfaceQuality $compName $topMeshedList $flatFaceList $protectedTops
        ::Glassmesh::logMeshTime $compName upper_quality_preflight $stageStarted
        set stageStarted [clock milliseconds]
        # 下表面目标 = XY 对应上表面"平面"的下平面 + 下四角1/4圆。
        # 不能用 isCurvedSurf 区分下平面/下过渡弧面(沿直边的弧面法线水平方位恒定会被误判成平面),
        # 改用"XY 与上表面平面/弧面重叠"判据。
        set topArc {}
        foreach sid $::Glassmesh::faceSurfsTop($compName) {
            if {[lsearch -exact $flatFaceList $sid] < 0} { lappend topArc $sid }
        }
        set topCats {}
        foreach {catName sids} [list flat $flatFaceList arc $topArc] {
            foreach sid $sids {
                *createmark surfaces 2 $sid
                if {[catch {set sb [::Glassmesh::surfaceBounds $sid]}]} { continue }
                lappend topCats [list $catName [lindex $sb 0] [lindex $sb 1] [lindex $sb 3] [lindex $sb 4]]
            }
        }
        set botFlat {}
        foreach sid $::Glassmesh::faceSurfsBottom($compName) {
            *createmark surfaces 2 $sid
            if {[catch {set sb [::Glassmesh::surfaceBounds $sid]}]} { continue }
            set bx0 [lindex $sb 0]; set by0 [lindex $sb 1]; set bx1 [lindex $sb 3]; set by1 [lindex $sb 4]
            set bestCat "flat"; set bestOv -1.0
            foreach t $topCats {
                lassign $t tcat tx0 ty0 tx1 ty1
                set ox [expr {min($bx1,$tx1) - max($bx0,$tx0)}]
                set oy [expr {min($by1,$ty1) - max($by0,$ty0)}]
                if {$ox <= 0 || $oy <= 0} { continue }
                set ov [expr {$ox*$oy}]
                if {$ov > $bestOv} { set bestOv $ov; set bestCat $tcat }
            }
            if {$bestCat eq "flat"} { lappend botFlat $sid }   ;# 弧面留到步骤4
        }
        set botTargetList $botFlat
        if {[info exists ::Glassmesh::cornerPlaneBottom($compName)]} {
            foreach sid $::Glassmesh::cornerPlaneBottom($compName) {
                if {[string is integer -strict $sid] && $sid > 0} { lappend botTargetList $sid }
            }
        }
        set topElems {}
        if {[llength $topMeshedList] > 0} {
            set topElems [lsort -unique -integer [::Glassmesh::shellElems $compName $topMeshedList]]
        }
        if {$::Glassmesh::debug} {
            puts "\[dbg\] 步骤3: 源面=[llength $topMeshedList] 源单元=[llength $topElems] 目标面=[llength $botTargetList]"
        }
        if {[llength $topElems] > 0 && [llength $botTargetList] > 0} {
            # 先清掉投影目标面上的旧网格:投影是"叠加"不是"替换",且这些面不在步骤4 重划范围内,
            # 残留网格会和新的叠成精确 2 倍。
            ::Glassmesh::clearBottomBand $compName
            ::Glassmesh::clearUpperTransitionRow $compName $topElems
            set staleBot {}
            catch {unset stSeen}; array set stSeen {}
            foreach sid $botTargetList {
                foreach e [::Glassmesh::elemsOnSurf $sid] {
                    if {[info exists stSeen($e)]} { continue }
                    set stSeen($e) 1; lappend staleBot $e
                }
            }
            if {[llength $staleBot] > 0} {
                catch {
                    *createmark elems 1 {*}$staleBot
                    *deletemark elems 1
                }
                if {$::Glassmesh::debug} {
                    puts "\[dbg\] 步骤3投影前:清掉下表面目标面上的旧网格 [llength $staleBot] 个"
                }
            }
            set copyMap [::Glassmesh::projectPairedFlatFaces $compName $topMeshedList $botTargetList $topElems edgeDensity]
            set copyTop [dict values $copyMap]
            set ::Glassmesh::pairBotElems($compName) $topElems
            set ::Glassmesh::pairTopElems($compName) $copyTop
            # Legacy all-target projection below is retired; retain the public
            # projection helpers for the complete-shell continuation path.
            if {0} {
            *createmark elements 1 {*}$topElems
            *duplicatemark elements 1 0
            set dupMark {}
            catch {set dupMark [hm_getmark elems 1]}
            *createmark elements 1 {*}$topElems
            *createmark surfaces 2 {*}$botTargetList
            if {[catch {*markprojecttomanysurfaces  SourceEntityType=ELEMS SourceEntityTypeMarkId=1 TargetEntityType=SURFS TargetEntityTypeMarkId=2 ProjectionType=2} perr]} {
                # 投影失败必须中断:pairBotElems 若记录未投影的原件,步骤4/条带/拉伸全在错误前提上执行。
                # 此时上表面副本已生成,工作区(tempcomp)保留供排查。
                error "玻璃 $compName 步骤3投影到下表面失败: $perr"
            }

            # 投影补漏:角平面边界弧上的硬点节点正好贴在下角平面的轮廓边上,
            # 法向投影不认这种"擦边"命中,节点原样留在上面(实测每个角平面 8~11 个),
            # 整个元素残留成「3节点在下、1节点在上」的跨厚度畸形单元且丢失面关联,
            # 最后集合完整性检查会报"未完整覆盖工作壳"。对这些节点按 XY 吸附到
            # 下半厚度轮廓线上再投影(与 projectBottomBoundaryNode 同一办法)。
            *createmark solids 1 "by comp" $compName
            set sbb3 [hm_getboundingbox solids 1 1 0 0]
            set midZ3 [expr {([lindex $sbb3 2] + [lindex $sbb3 5]) / 2.0}]
            set stuck {}
            array unset stuckSeen; array set stuckSeen {}
            foreach eid $topElems {
                foreach nid [hm_getvalue elems id=$eid dataname=nodes] {
                    if {[info exists stuckSeen($nid)]} { continue }
                    set stuckSeen($nid) 1
                    set z [lindex [hm_getvalue nodes id=$nid dataname=coordinates] 2]
                    if {$z > $midZ3} { lappend stuck $nid }
                }
            }
            if {[llength $stuck] > 0} {
                # 吸附容差取四角尺寸的 1/10:上下轮廓圆弧有出入的模型(实测上下角弧
                # 半径差让边界硬点漂 ~0.013),硬点节点会落在下平面轮廓外侧,
                # meshMinSize*0.25(0.006)太紧吸不住,放大到 cornerSize/10。
                set matchTol [expr {max(1.0e-6, $::Glassmesh::cornerSize * 0.1)}]
                set fixedN 0
                foreach nid $stuck {
                    if {[::Glassmesh::projectBottomBoundaryNode $nid $botTargetList $midZ3 $matchTol]} { incr fixedN }
                }
                if {$::Glassmesh::debug} {
                    puts "\[dbg\] 步骤3投影补漏: 未落下节点 [llength $stuck] 个,轮廓吸附修复 $fixedN 个"
                }
                set still {}
                foreach nid $stuck {
                    set z [lindex [hm_getvalue nodes id=$nid dataname=coordinates] 2]
                    if {$z > $midZ3} { lappend still $nid }
                }
                if {[llength $still] > 0} {
                    error "玻璃 $compName 步骤3投影后仍有[llength $still]个节点没落到下表面,保留工作区并停止: $still"
                }
            }

            # 记下上下一一对应的两套网格(原件已投到下表面,副本留在上表面)
            set ::Glassmesh::pairBotElems($compName) $topElems
            set copyTop {}
            array unset topElemSet; array set topElemSet {}
            foreach e $topElems { set topElemSet($e) 1 }
            if {[llength $dupMark] > 0 && $dupMark ne $topElems} {
                foreach e $dupMark { if {![info exists topElemSet($e)]} { lappend copyTop $e } }
            }
            if {[llength $copyTop] == 0} {
                foreach sid $topMeshedList {
                    foreach e [::Glassmesh::elemsOnSurf $sid] {
                        if {![info exists topElemSet($e)]} { lappend copyTop $e }
                    }
                }
            }
            set ::Glassmesh::pairTopElems($compName) $copyTop
            }
        }

        ::Glassmesh::logMeshTime $compName paired_projection $stageStarted
        set stageStarted [clock milliseconds]
        # ---- 步骤4：剩余面 → meshSize ----
        # 剩余面 = 组件全部面 − 上表面已划面 − 步骤3目标下表面 − 内部切割面
        # 不跳过已有网格:整组重划自身单元,同时保护已配对的上下平面网格。
        set internal [::Glassmesh::findGlassInternalSurfs $compName]
        set remaining {}; set seen {}
        *createmark solids 3 "by comp" $compName
        foreach b [hm_getmark solids 3] {
            *createmark surfaces 3 "by solids" $b
            foreach sid [hm_getmark surfaces 3] {
                if {[lsearch -exact $seen $sid] >= 0} { continue }
                lappend seen $sid
                if {[lsearch -exact $topMeshedList $sid] >= 0} { continue }
                if {$groupedOffsetTop && $sid in $groupedOffsetTopSurfs} {continue}
                if {[lsearch -exact $botTargetList $sid] >= 0} { continue }
                if {[lsearch -exact $internal $sid] >= 0} { continue }
                lappend remaining $sid
            }
        }
        # 二次切分后某些下平面环带虽在目标集合中,却没有源上平面投到它们。
        # 只补零单元目标面,不重划已有投影网格或移动上侧特征。
        foreach sid $botTargetList {
            if {![llength [::Glassmesh::shellElems $compName [list $sid]]]
                && $sid ni $internal && $sid ni $remaining} {lappend remaining $sid}
        }
        if {[llength $remaining] > 0} {
            set remainingManual {}
            if {[info exists ::Glassmesh::manualSurfaceFaces($compName)]} {set remainingManual $::Glassmesh::manualSurfaceFaces($compName)}
            ::Glassmesh::meshRemainingFaceGroups $compName $remaining $::Glassmesh::meshSize $edgeDensity $remainingManual
        }
        ::Glassmesh::logMeshTime $compName remaining_mesh $stageStarted
        set stageStarted [clock milliseconds]
        lassign [::Glassmesh::solidShellSurfs $compName] topShellSurfs botShellSurfs pureSides
        ::Glassmesh::completeBottomFlatBand $compName $botTargetList
        foreach sid $topShellSurfs {
            set needQuad 0
            foreach e [::Glassmesh::shellElems $compName [list $sid]] {
                if {[hm_getvalue elems id=$e dataname=config]!=104} {set needQuad 1;break}
            }
            if {$needQuad} {::Glassmesh::remeshQuadOnly $compName $sid $::Glassmesh::meshSize}
        }
        if {[::Glassmesh::bandStateOf $compName] eq "skipped"} {
            # 不兼容的补带仍跳过,但划面结束前用完整壳副本补齐,不留环带缺口。
            ::Glassmesh::pairSolidShells $compName $topShellSurfs $botShellSurfs
            puts "\[band\] 玻璃 $compName 已在表面网格阶段完成上下壳配对,补齐下表面"
        }
        ::Glassmesh::Mapping::replace $compName
        ::Glassmesh::logMeshTime $compName band_and_audit $stageStarted
        ::Glassmesh::logMeshTime $compName surface_total $surfaceStarted
        if {$::Glassmesh::debug} {
            set zero {}
            foreach sid $remaining { if {[llength [::Glassmesh::elemsOnSurf $sid]]==0} { lappend zero $sid } }
            puts "\[dbg\] 步骤4剩余面=[llength $remaining] 划完仍无网格=[llength $zero]: $zero"
            if {[info exists ::Glassmesh::notchTop($compName)]} {
                foreach sid $::Glassmesh::notchTop($compName) {
                    puts "\[dbg\] 缺口面 上 $sid 单元=[llength [::Glassmesh::elemsOnSurf $sid]]"
                }
                foreach sid $::Glassmesh::notchBot($compName) {
                    puts "\[dbg\] 缺口面 下 $sid 单元=[llength [::Glassmesh::elemsOnSurf $sid]]"
                }
            }
        }
    }
    foreach c $::Glassmesh::selectCompList {
        ::Glassmesh::refreshSurfaceCoordinateCache $c
        ::Glassmesh::advancePhase $c surface
    }
}

# 把一批节点按 XY 最近邻贴到目标面组上的已有网格节点(连 xy 一起移到该节点的精确位置)。
# 用于上壳里少量「下方无目标面」的残留节点(倒角让位后遗留):
# 只改 z 不够——这些节点与下层对应节点的 XY 有 0.8mm 级错位,equivalence
# (容差 0.01) 缝不上,壳网格会留下「两侧有单元但不共节点」的自由边。
# 连 xy 一起移到最近下层节点的位置,节点就真正重合,洞才能堵上。
proc ::Glassmesh::mergeStrandedNodes {nodeIds botSurfs} {
    # 收集目标面组上的全部网格节点坐标
    array unset tgtXYZ
    foreach sid $botSurfs {
        if {![string is integer -strict $sid] || $sid <= 0} { continue }
        *createmark elems 2 "by surface" $sid
        foreach eid [hm_getmark elems 2] {
            foreach nid [hm_getvalue elems id=$eid dataname=nodes] {
                if {[info exists tgtXYZ($nid)]} { continue }
                set tgtXYZ($nid) [hm_getvalue nodes id=$nid dataname=coordinates]
            }
        }
    }
    if {[array size tgtXYZ] == 0} { return 0 }
    set merged 0
    foreach nid $nodeIds {
        if {[catch {lassign [hm_getvalue nodes id=$nid dataname=coordinates] x y z}]} { continue }
        set bestD 1.0e300; set bestNid -1
        foreach tnid [array names tgtXYZ] {
            lassign $tgtXYZ($tnid) tx ty tz
            set d [expr {($tx-$x)*($tx-$x)+($ty-$y)*($ty-$y)}]
            if {$d < $bestD} { set bestD $d; set bestNid $tnid }
        }
        if {$bestNid < 0 || $bestNid == $nid} { continue }
        # 找引用 nid 的单元,把节点表里的 nid 换成 bestNid(标准节点合并)
        *createmark elems 1 "by nodes" $nid
        set users [hm_getmark elems 1]
        set rewrote 0
        foreach eid $users {
            set nds [hm_getvalue elems id=$eid dataname=nodes]
            if {[lsearch -exact $nds $nid] < 0} { continue }
            set newnds {}
            foreach nd $nds {
                if {$nd == $nid} { lappend newnds $bestNid } else { lappend newnds $nd }
            }
            catch {*setvalue elems id=$eid nodes=$newnds}
            incr rewrote
        }
        if {$rewrote > 0} {
            # 没有单元引用了,删掉这个多余节点
            catch {*createmark nodes 1 $nid; *deletemark nodes 1}
            incr merged
        }
    }
    return $merged
}

proc ::Glassmesh::qualitySnapshot {es} {
    *createmark elems 1 {*}$es
    set values [hm_getelemcheckvalues 1 2 jacobian]
    ::Glassmesh::Mapping::qualityReport $es $values $::Glassmesh::jacobian
    return [dict create {*}$values]
}

proc ::Glassmesh::qualitySummary {values} {
    return [::Glassmesh::Mapping::qualityReport [dict keys $values] $values $::Glassmesh::jacobian]
}

proc ::Glassmesh::projectionQualityChanges {before after faces} {
    set bad {};set owners {};set result {}
    dict for {e jac} $after {
        if {$jac<$::Glassmesh::jacobian || [dict get $before $e]<$::Glassmesh::jacobian} {dict set bad $e 1}
    }
    dict for {top row} $faces {
        lassign $row bottom es
        foreach e $es {if {[dict exists $bad $e]} {dict lappend owners $e [list $top $bottom]}}
    }
    dict for {e unused} $bad {
        set origin [expr {[dict get $before $e]<$::Glassmesh::jacobian ? "source" : "projection"}]
        lappend result [dict create element $e before [dict get $before $e] after [dict get $after $e] faces [dict get $owners $e] origin $origin]
    }
    return $result
}

proc ::Glassmesh::localRepairCandidates {p neighbours coords} {
    set scale Inf
    foreach n $neighbours {set scale [expr {min($scale,[::Glassmesh::Mapping::dist $p [dict get $coords $n]])}]}
    if {$scale<=1e-12 || $scale==Inf} {error "Invalid local repair edge length"}
    set result {};lassign $p x y z
    foreach fraction {.1 .05 .025} {
        set step [expr {$fraction*$scale}]
        foreach dir {{1 0} {-1 0} {0 1} {0 -1} {1 1} {1 -1} {-1 1} {-1 -1}} {
            lassign $dir dx dy
            lappend result [list [expr {$x+$dx*$step}] [expr {$y+$dy*$step}] $z]
        }
    }
    return $result
}

proc ::Glassmesh::qualityImproves {trial best} {
    return [expr {[dict get $trial nonpositive]==0
        && ([dict get $trial below_threshold]<[dict get $best below_threshold]
            || ([dict get $trial below_threshold]==[dict get $best below_threshold]
                && [dict get $trial minimum]>[dict get $best minimum]+1e-10))}]
}

# Repair only interior positions; CAD boundaries and all element IDs/connectivity stay fixed.
proc ::Glassmesh::repairFlatFaceQuality {comp sid es allConn} {
    set conn [::Glassmesh::bandConnectivity $es]
    set values [::Glassmesh::qualitySnapshot $es];set before [::Glassmesh::qualitySummary $values]
    if {[dict get $before passed]} {return $before}
    set adjacency {};set incident {};set fixed {};set coords {};set candidates {}
    dict for {e ns} $conn {
        if {[hm_getvalue elems id=$e dataname=config]!=104} {error "Local repair requires quads: $sid/$e"}
        foreach n $ns {
            dict lappend incident $n $e
            if {![dict exists $coords $n]} {dict set coords $n [::Glassmesh::Mapping::xyz $n]}
        }
        foreach n $ns m [concat [lrange $ns 1 end] [list [lindex $ns 0]]] {
            dict lappend adjacency $n $m;dict lappend adjacency $m $n
        }
        if {[dict get $values $e]<$::Glassmesh::jacobian} {lappend candidates {*}$ns}
    }
    foreach edge [::Glassmesh::meshFreeEdges $conn] {foreach n $edge {dict set fixed $n 1}}
    dict for {e ns} $allConn {
        if {![dict exists $conn $e]} {foreach n $ns {if {[dict exists $coords $n]} {dict set fixed $n 1}}}
    }
    set original $coords;set pool {};set movable {}
    foreach n [lsort -unique -integer $candidates] {
        if {[dict exists $fixed $n]} continue
        lappend movable $n;lappend pool {*}[dict get $incident $n]
    }
    set pool [lsort -unique -integer $pool];set moved {}
    set rc [catch {
        if {![llength $pool]} {error "No unshared interior nodes available for local repair: $sid"}
        for {set pass 0} {$pass<8} {incr pass} {
            set best [::Glassmesh::qualitySummary [::Glassmesh::qualitySnapshot $pool]];set choice {}
            if {[dict get $best passed]} break
            foreach n $movable {
                set current [dict get $coords $n]
                set neighbours [lsort -unique -integer [dict get $adjacency $n]]
                foreach p [::Glassmesh::localRepairCandidates $current $neighbours $coords] {
                    set p [lrange [hm_getsurfacenormalatcoordinate $sid {*}$p] 0 2]
                    set trialRc [catch {
                        *nodemodify $n {*}$p
                        ::Glassmesh::qualitySummary [::Glassmesh::qualitySnapshot $pool]
                    } trial trialOpts]
                    *nodemodify $n {*}$current
                    if {$trialRc} {return -options $trialOpts $trial}
                    if {[::Glassmesh::qualityImproves $trial $best]} {set best $trial;set choice [list $n $p]}
                }
            }
            if {$choice eq {}} break
            lassign $choice n p;*nodemodify $n {*}$p
            dict set coords $n $p;dict set moved $n 1
        }
        set after [::Glassmesh::qualitySummary [::Glassmesh::qualitySnapshot $es]]
        if {[dict get $after nonpositive]>0} {error "Local face repair left nonpositive quality: $sid $after"}
        if {![dict get $after passed]} {puts [list GLASSMESH_LOCAL_REPAIR_QUALITY_WARNING COMP $comp SURFACE $sid QUALITY $after]}
        dict for {e ns} $conn {if {[hm_getvalue elems id=$e dataname=nodes] ne $ns} {error "Local repair changed connectivity: $e"}}
        dict for {n unused} $fixed {if {[::Glassmesh::Mapping::xyz $n] ne [dict get $original $n]} {error "Local repair moved protected node: $n"}}
        dict for {n unused} $moved {
            set p [::Glassmesh::Mapping::xyz $n]
            set q [lrange [hm_getsurfacenormalatcoordinate $sid {*}$p] 0 2]
            if {[::Glassmesh::Mapping::dist $p $q]>1e-5} {error "Local repair left native surface: $sid/$n"}
        }
    } msg opts]
    if {$rc} {
        ::Glassmesh::setProjectionCoordinates $original
        dict for {n p} $original {if {[::Glassmesh::Mapping::xyz $n] ne $p} {error "Local repair rollback failed: $sid/$n; $msg"}}
        return -options $opts $msg
    }
    puts [list GLASSMESH_LOCAL_REPAIR COMP $comp SURFACE $sid NODES [dict keys $moved] BEFORE $before AFTER $after BOUNDARY_UNCHANGED 1]
    return $after
}

proc ::Glassmesh::repairShellQuality {comp sid es allConn} {
    set values [::Glassmesh::qualitySnapshot $es]
    set bad {}
    dict for {e value} $values {if {$value<$::Glassmesh::jacobian} {lappend bad $e}}
    if {![llength $bad]} {return [::Glassmesh::qualitySummary $values]}
    set conn [::Glassmesh::bandConnectivity $es];array set elemSet {}
    foreach e $es {set elemSet($e) 1}
    set incident {}
    dict for {e ns} $allConn {foreach n $ns {dict lappend incident $n $e}}
    set candidates {}
    foreach e $bad {foreach n [dict get $conn $e] {if {$n ni $candidates} {lappend candidates $n}}}
    set pool $es;set moved {}
    for {set pass 0} {$pass<12} {incr pass} {
        set best [::Glassmesh::qualitySummary [::Glassmesh::qualitySnapshot $pool]]
        if {![dict get $best nonpositive]} {break}
        set choice {};set bestScore [list [dict get $best nonpositive] [dict get $best below_threshold] [expr {-[dict get $best minimum]}]]
        foreach n $candidates {
            set neighbours {}
            if {[dict exists $incident $n]} {
                foreach e [dict get $incident $n] {
                    foreach m [dict get $allConn $e] {if {$m!=$n && $m ni $neighbours} {lappend neighbours $m}}
                }
            }
            if {![llength $neighbours]} {continue}
            set avg {};set count 0
            foreach axis {0 1 2} {
                set sum 0.0
                foreach m $neighbours {lassign [hm_getvalue nodes id=$m dataname=coordinates] x y z;set sum [expr {$sum+[lindex [list $x $y $z] $axis]}]}
                lappend avg [expr {$sum/[llength $neighbours]}]
            }
            set current [hm_getvalue nodes id=$n dataname=coordinates]
            set target [lrange [hm_getsurfacenormalatcoordinate $sid {*}$avg] 0 2]
            *nodemodify $n {*}$target
            set trial [::Glassmesh::qualitySummary [::Glassmesh::qualitySnapshot $pool]]
            *nodemodify $n {*}$current
            set score [list [dict get $trial nonpositive] [dict get $trial below_threshold] [expr {-[dict get $trial minimum]}]]
            set better 1
            for {set i 0} {$i<3} {incr i} {
                if {[lindex $score $i]<[lindex $bestScore $i]} {break}
                if {[lindex $score $i]>[lindex $bestScore $i]} {set better 0;break}
            }
            if {$better} {set bestScore $score;set choice [list $n $target]}
        }
        if {$choice eq {}} {break}
        lassign $choice n target
        *nodemodify $n {*}$target
        dict set moved $n 1
    }
    set after [::Glassmesh::qualitySummary [::Glassmesh::qualitySnapshot $pool]]
    puts [list GLASSMESH_SHELL_LOCAL_REPAIR COMP $comp SURFACE $sid NODES [dict keys $moved] BEFORE [::Glassmesh::qualitySummary $values] AFTER $after]
    return $after
}

proc ::Glassmesh::prepareTopSurfaceQuality {comp tops repairable {protected {}}} {
    set faces {};set es {}
    foreach sid $tops {
        set elems [::Glassmesh::shellElems $comp [list $sid]]
        if {![llength $elems]} {error "Missing upper face mesh before projection: $sid"}
        dict set faces $sid $elems;lappend es {*}$elems
    }
    set triangleFaces {}
    dict for {sid elems} $faces {
        if {$sid in $protected} {continue}
        foreach e $elems {
            if {[hm_getvalue elems id=$e dataname=config]!=104} {dict set triangleFaces $sid 1;break}
        }
    }
    if {[dict size $triangleFaces]} {
        foreach sid [dict keys $triangleFaces] {::Glassmesh::remeshQuadOnly $comp $sid $::Glassmesh::meshSize}
        set faces {};set es {}
        foreach sid $tops {
            set elems [::Glassmesh::shellElems $comp [list $sid]]
            if {![llength $elems]} {error "Missing upper face mesh after quad-only remesh: $sid"}
            dict set faces $sid $elems;lappend es {*}$elems
        }
    }
    set es [lsort -unique -integer $es]
    set values [::Glassmesh::qualitySnapshot $es];set report [::Glassmesh::qualitySummary $values]
    set badFaces {};set badRows {}
    dict for {sid elems} $faces {
        foreach e $elems {
            set jac [dict get $values $e]
            if {$jac<$::Glassmesh::jacobian} {dict set badFaces $sid 1;lappend badRows [list $e $sid $jac]}
        }
    }
    puts [list GLASSMESH_SOURCE_QUALITY COMP $comp QUALITY $report BAD $badRows]
    if {[dict get $report passed]} {
        dict for {sid elems} $faces {::Glassmesh::cacheSurfaceMesh $comp $sid $elems}
        return $report
    }
    if {[dict get $report nonpositive]} {error "Nonpositive upper mesh quality before projection: $report"}
    set repairFaces {}
    foreach sid [dict keys $badFaces] {
        if {$sid in $protected} {
            puts [list GLASSMESH_MANUAL_QUALITY_WARNING COMP $comp SURFACE $sid]
            continue
        }
        if {$sid ni $repairable} {error "Upper corner quality failed before projection: $sid"}
        lappend repairFaces $sid
    }
    # Quality is non-blocking by contract.  Avoid the expensive local node
    # search on large auto faces; projection and final audits will warn.
    foreach sid $repairFaces {
        puts [list GLASSMESH_SOURCE_QUALITY_REPAIR_SKIPPED COMP $comp SURFACE $sid]
    }
    set report [::Glassmesh::qualitySummary [::Glassmesh::qualitySnapshot $es]]
    if {![dict get $report passed]} {puts [list GLASSMESH_SOURCE_QUALITY_WARNING COMP $comp QUALITY $report]}
    # Moving interior nodes can invalidate HM's by-surface association without
    # deleting elements. Freeze the complete source IDs before projection.
    dict for {sid elems} $faces {::Glassmesh::cacheSurfaceMesh $comp $sid $elems}
    puts [list GLASSMESH_SOURCE_QUALITY_REPAIRED COMP $comp QUALITY $report]
    return $report
}

# Cached native CAD boxes include a float-roundoff envelope, not a mesh tolerance.
proc ::Glassmesh::projectionLineData {lines} {
    set data {}
    foreach l $lines {
        set a [hm_getlinestartpoint $l];set b [hm_getlineendpoint $l]
        *createmark lines 2 $l
        set box [hm_getboundingbox lines 2 1 0 0]
        set scale 1.0
        foreach value $box {set scale [expr {max($scale,abs($value))}]}
        set pad [expr {1e-5+2e-7*$scale}]
        lassign $box x0 y0 z0 x1 y1 z1
        set xybox [list [expr {$x0-$pad}] [expr {$y0-$pad}] [expr {$x1+$pad}] [expr {$y1+$pad}]]
        dict set data $l [list $a $b $xybox]
    }
    return $data
}

proc ::Glassmesh::nearestProjectionCurve {p lines data {parameterVar {}}} {
    lassign $p px py
    set ordered {};set rank 0
    foreach l $lines {
        lassign [lindex [dict get $data $l] 2] x0 y0 x1 y1
        set dx [expr {max(0.,$x0-$px,$px-$x1)}]
        set dy [expr {max(0.,$y0-$py,$py-$y1)}]
        lappend ordered [list [expr {hypot($dx,$dy)}] $rank $l]
        incr rank
    }
    set best Inf;set bestRank Inf;set q {};set hit 0;set queries 0;set parameter {}
    foreach row [lsort -real -index 0 $ordered] {
        lassign $row bound rank l
        if {$bound>$best} {break}
        # Keep the original 48-iteration curve search and original tie order.
        set low 0.;set high 1.
        for {set i 0} {$i<48} {incr i} {
            set a [expr {(2*$low+$high)/3.}];set b [expr {($low+2*$high)/3.}]
            lassign [hm_getcoordinatesofpointsonline $l [list $a $b]] pa pb
            incr queries
            set da [::Glassmesh::Mapping::dist [lrange $p 0 1] [lrange $pa 0 1]]
            set db [::Glassmesh::Mapping::dist [lrange $p 0 1] [lrange $pb 0 1]]
            if {$da<$db} {set high $b} else {set low $a}
        }
        set trial [lindex [hm_getcoordinatesofpointsonline $l [list [expr {($low+$high)/2.}]]] 0]
        incr queries
        set d [::Glassmesh::Mapping::dist [lrange $p 0 1] [lrange $trial 0 1]]
        if {$d<$best || ($d==$best && $rank<$bestRank)} {
            set best $d;set bestRank $rank;set q $trial;set hit $l
            set parameter [expr {($low+$high)/2.}]
        }
    }
    if {$parameterVar ne {}} {upvar 1 $parameterVar outputParameter;set outputParameter $parameter}
    return [list $q $hit $queries]
}

# Evidence is sampled from the native curve before any mesh projection, not from mesh nodes.
proc ::Glassmesh::captureNativeBoundaryPoint {sid line parameter point} {
    if {![string is double -strict $parameter] || $parameter<0 || $parameter>1} {error "Invalid native curve parameter"}
    set native [lindex [hm_getcoordinatesofpointsonline $line [list $parameter]] 0]
    if {[::Glassmesh::Mapping::dist $native $point]>max(1.0e-5,$::Glassmesh::meshMinSize*0.01)} {error "Native curve search evidence mismatch: $sid/$line"}
    set projected [lrange [hm_getsurfacenormalatcoordinate $sid {*}$native] 0 2]
    return [dict create surface $sid line $line parameter $parameter point $native projected $projected]
}

proc ::Glassmesh::nativeBoundaryResidual {sid n p projected evidence lines} {
    set distance [::Glassmesh::Mapping::dist $p $projected]
    if {![dict exists $evidence $sid $n]} {return [list 0 $distance]}
    set source [dict get $evidence $sid $n]
    set line [dict get $source line];set original [dict get $source point]
    set originalProjected [dict get $source projected]
    if {[dict get $source surface]!=$sid || $line ni $lines
        || [::Glassmesh::Mapping::dist $p $original]>max(1.0e-5,$::Glassmesh::meshMinSize*0.01)} {return [list 0 $distance]}
    set current [lindex [hm_getcoordinatesofpointsonline $line [list [dict get $source parameter]]] 0]
    set currentProjected [lrange [hm_getsurfacenormalatcoordinate $sid {*}$original] 0 2]
    if {[::Glassmesh::Mapping::dist $current $original]>max(1.0e-5,$::Glassmesh::meshMinSize*0.01)
        || [::Glassmesh::Mapping::dist $currentProjected $originalProjected]>max(1.0e-5,$::Glassmesh::meshMinSize*0.01)} {return [list 0 $distance]}
    set delta {}
    foreach x $p y $projected a $original b $originalProjected {lappend delta [expr {($x-$y)-($a-$b)}]}
    return [list 1 [::Glassmesh::Mapping::dist $delta {0 0 0}]]
}

# An inherited native gap is allowed only with local immutable-geometry evidence.
proc ::Glassmesh::validateProjectionBoundary {faces boundaryNodes targets {nativeEvidence {}}} {
    set checked {};set lineCache {};set inherited 0
    dict for {top row} $faces {
        set bottom [lindex $row 0]
        foreach n [dict get $boundaryNodes $top] {
            if {[dict exists $checked $bottom $n]} continue
            set p [dict get $targets $n]
            set q [lrange [hm_getsurfacenormalatcoordinate $bottom {*}$p] 0 2]
            set gap [::Glassmesh::Mapping::dist $p $q]
            if {$gap>max(1.0e-5,$::Glassmesh::meshMinSize*0.01)} {
                if {![dict exists $lineCache $bottom]} {dict set lineCache $bottom [::Glassmesh::surfEdgeLines $bottom]}
                set lines [dict get $lineCache $bottom]
                lassign [::Glassmesh::nativeBoundaryResidual $bottom $n $p $q $nativeEvidence $lines] certified introduced
                if {!$certified || $introduced>max(1.0e-5,$::Glassmesh::meshMinSize*0.01)} {
                    lassign [hm_getdistancefromnearestline $p $lines] lineGap line
                    return -code error -errorcode {GLASSMESH PROJECTION CAD} "Paired target CAD preflight failed: $top/$bottom node=$n line=$line CAD=$gap introduced=$introduced lineDistance=$lineGap XYZ=$p; native source evidence missing or new deviation"
                }
                incr inherited
            }
            dict set checked $bottom $n 1
        }
    }
    return $inherited
}

# Native projection already placed most nodes exactly; avoid costly no-op writes.
proc ::Glassmesh::setProjectionCoordinates {targets} {
    set written 0
    dict for {n q} $targets {
        lassign [::Glassmesh::Mapping::xyz $n] x y z
        lassign $q tx ty tz
        if {$x==$tx && $y==$ty && $z==$tz} {continue}
        *nodemodify $n $tx $ty $tz
        incr written
    }
    return $written
}

proc ::Glassmesh::logMeshTime {comp stage started} {
    puts [list GLASSMESH_PERF COMP $comp STAGE $stage MS [expr {[clock milliseconds]-$started}]]
}

# 对向量/法向均未命中的微小轮廓错位,只允许在给定XY容差内贴回下轮廓。
# Projection plan is frozen per native solid, before duplicate/movement.
proc ::Glassmesh::projectPairedFlatFaces {comp tops bottoms sourceElems {densityVar {}}} {
    set started [clock milliseconds]
    set beforeValues [::Glassmesh::qualitySnapshot $sourceElems]
    set beforeQuality [::Glassmesh::qualitySummary $beforeValues]
    if {[dict get $beforeQuality nonpositive]>0} {error "Upper source has nonpositive quality before projection: $beforeQuality"}
    if {![dict get $beforeQuality passed]} {puts [list GLASSMESH_PROJECTION_SOURCE_QUALITY_WARNING COMP $comp QUALITY $beforeQuality]}
    set faces {};set faceNodes {};set faceBoundary {};set nativeBoundary {};set nodeTargets {};set sourceConn [::Glassmesh::bandConnectivity $sourceElems]
    set sourceCoords {};dict for {e ns} $sourceConn {
        foreach n $ns {
            if {![dict exists $sourceCoords $n]} {dict set sourceCoords $n [::Glassmesh::Mapping::xyz $n]}
        }
    }
    *createmark solids 1 "by comp" $comp;set solids [hm_getmark solids 1]
    set owners {};set lineCache {}
    foreach b $solids {
        *createmark surfaces 2 "by solids" $b;dict set owners $b [hm_getmark surfaces 2]
    }
    ::Glassmesh::logMeshTime $comp projection_snapshot $started
    set planned [clock milliseconds]
    foreach top $tops {
        set faceStarted [clock milliseconds];set lineQueries 0
        set es [::Glassmesh::shellElems $comp [list $top]]
        if {![llength $es]} {error "Missing frozen projection source $top"}
        set candidates {}
        foreach b $solids {
            set owned [dict get $owners $b]
            if {$top ni $owned} continue
            foreach s $owned {if {$s in $bottoms} {lappend candidates $s}}
        }
        set candidates [lsort -unique -integer $candidates]
        if {[llength $candidates]!=1} {error "Native solid top/bottom target is ambiguous $top: $candidates"}
        set bottom [lindex $candidates 0];set boundary {}
        foreach edge [::Glassmesh::meshFreeEdges [::Glassmesh::bandConnectivity $es]] {foreach n $edge {dict set boundary $n 1}}
        set lines [::Glassmesh::surfEdgeLines $bottom]
        set topLines [::Glassmesh::surfEdgeLines $top]
        if {![dict exists $lineCache $bottom]} {
            dict set lineCache $bottom [::Glassmesh::projectionLineData $lines]
        }
        set lineData [dict get $lineCache $bottom];set topDirections {}
        foreach l $topLines {
            set a [hm_getlinestartpoint $l];set b [hm_getlineendpoint $l]
            dict set topDirections $l [list [expr {[lindex $b 0]-[lindex $a 0]}] [expr {[lindex $b 1]-[lindex $a 1]}]]
        }
        set transform {}
        if {[info exists ::Glassmesh::cornerPlaneTop($comp)] && $top in $::Glassmesh::cornerPlaneTop($comp)} {
            set g [::Glassmesh::Mapping::chains $top $es]
            set original $::Glassmesh::Mapping::boundarySource($bottom)
            foreach key {O A B} {
                set p [dict get $g $key];set best Inf;set chosen {}
                dict for {v q} [dict get $original vertices] {
                    set d [::Glassmesh::Mapping::dist [lrange $p 0 1] [lrange $q 0 1]]
                    if {$d<$best} {set best $d;set chosen $q}
                }
                dict set transform $key [list $p $chosen]
            }
            puts [list CG_CORNER_NATIVE_ENDPOINTS TOP $top BOTTOM $bottom TRANSFORM $transform]
        }
        if {$transform ne {}} {
            lassign [dict get $transform O] o bo
            lassign [dict get $transform A] a ba
            lassign [dict get $transform B] b bb
            set ax [expr {[lindex $a 0]-[lindex $o 0]}];set ay [expr {[lindex $a 1]-[lindex $o 1]}]
            set bx [expr {[lindex $b 0]-[lindex $o 0]}];set by [expr {[lindex $b 1]-[lindex $o 1]}]
            set den [expr {$ax*$by-$ay*$bx}]
            if {abs($den)<1e-12} {error "Degenerate native corner target basis $top"}
        }
        set processed {}
        foreach e $es {foreach n [dict get $sourceConn $e] {
            if {[dict exists $processed $n]} continue
            dict set processed $n 1
            set p [dict get $sourceCoords $n]
            if {$transform ne {}} {
                set dx [expr {[lindex $p 0]-[lindex $o 0]}];set dy [expr {[lindex $p 1]-[lindex $o 1]}]
                set u [expr {($dx*$by-$dy*$bx)/$den}];set v [expr {($ax*$dy-$ay*$dx)/$den}]
                set p {};foreach x $bo y $ba z $bb {lappend p [expr {$x+$u*($y-$x)+$v*($z-$x)}]}
            }
            if {[dict exists $boundary $n]} {
                # Only the paired bottom face's semantic boundary is eligible;
                # solve XY on its real native curves, never a global Z plane.
                set eligible $lines
                if {$transform eq {}} {
                    lassign [hm_getdistancefromnearestline [dict get $sourceCoords $n] $topLines] td tl
                    lassign [dict get $topDirections $tl] tx ty
                    set eligible {}
                    foreach l $lines {
                        lassign [dict get $lineData $l] la lb
                        set lx [expr {[lindex $lb 0]-[lindex $la 0]}];set ly [expr {[lindex $lb 1]-[lindex $la 1]}]
                        set directionDen [expr {hypot($tx,$ty)*hypot($lx,$ly)}]
                        if {$directionDen>1e-15 && abs($tx*$ly-$ty*$lx)<1e-5*$directionDen} {lappend eligible $l}
                    }
                    if {![llength $eligible]} {
                        set rankedLines {}
                        foreach l $lines {
                            lassign [lindex [dict get $lineData $l] 2] x0 y0 x1 y1
                            set dx [expr {max(0.0,$x0-[lindex $p 0],[lindex $p 0]-$x1)}]
                            set dy [expr {max(0.0,$y0-[lindex $p 1],[lindex $p 1]-$y1)}]
                            lappend rankedLines [list [expr {hypot($dx,$dy)}] $l]
                        }
                        set rankedLines [lsort -real -increasing -index 0 $rankedLines]
                        set eligible {}
                        set limit [expr {min(8,[llength $rankedLines])}]
                        for {set i 0} {$i<$limit} {incr i} {lappend eligible [lindex $rankedLines $i 1]}
                        puts [list CG_PROJECTION_FEATURE_FALLBACK TOP $top BOTTOM $bottom NODE $n TOP_LINE $tl CANDIDATES $limit]
                    }
                }
                lassign [::Glassmesh::nearestProjectionCurve $p $eligible $lineData parameter] q hit queries
                incr lineQueries $queries
                if {$hit==0} {error "No corresponding feature curve $top/$bottom/$n"}
                dict set nativeBoundary $bottom $n [::Glassmesh::captureNativeBoundaryPoint $bottom $hit $parameter $q]
            } else {
                set q [lrange [hm_getsurfacenormalatcoordinate $bottom {*}$p] 0 2]
            }
            set targetTol [expr {max(1.0e-5,$::Glassmesh::meshMinSize*0.01)}]
            if {[dict exists $nodeTargets $n] && [::Glassmesh::Mapping::dist [dict get $nodeTargets $n] $q]>$targetTol} {
                set previous [dict get $nodeTargets $n]
                set surfacePoint [lrange [hm_getsurfacenormalatcoordinate $bottom {*}$previous] 0 2]
                lassign [hm_getdistancefromnearestline $previous $lines] distance line
                # One shared node gets ONE target. A corner-planned point may
                # constrain its incident flat face only on that SAME CAD edge.
                if {![dict exists $boundary $n] || [::Glassmesh::Mapping::dist $previous $surfacePoint]>$targetTol || $distance>$targetTol} {
                    error "Shared-node target constraints conflict $n: top=$top bottom=$bottom source=[dict get $sourceCoords $n] previous=$previous proposed=$q"
                }
                set q $previous
            }
            dict set nodeTargets $n $q
        }}
        dict set faces $top [list $bottom $es]
        dict set faceNodes $top [dict keys $processed]
        dict set faceBoundary $top [dict keys $boundary]
        puts [list CG_NATIVE_TARGET TOP $top BOTTOM $bottom ELEMENTS [llength $es] BOUNDARY_NODES [dict size $boundary] CURVE_QUERIES $lineQueries MS [expr {[clock milliseconds]-$faceStarted}]]
    }
    ::Glassmesh::logMeshTime $comp projection_plan $planned
    set cadStarted [clock milliseconds]
    set inheritedBoundary [::Glassmesh::validateProjectionBoundary $faces $faceBoundary $nodeTargets $nativeBoundary]
    puts [list GLASSMESH_NATIVE_CAD_BASELINE COMP $comp CERTIFIED_BOUNDARY_GAPS $inheritedBoundary]
    ::Glassmesh::logMeshTime $comp projection_cad_preflight $cadStarted
    set copied [clock milliseconds]
    *createmark elems 2 all;set before {}
    foreach e [hm_getmark elems 2] {dict set before $e 1}
    *createmark elems 1 {*}$sourceElems;*duplicatemark elems 1 0
    *createmark elems 2 all;set copies {}
    foreach e [hm_getmark elems 2] {if {![dict exists $before $e]} {lappend copies $e}}
    set coordinates $sourceCoords;set copyConn [::Glassmesh::bandConnectivity $copies]
    dict for {e ns} $copyConn {
        foreach n $ns {
            if {![dict exists $coordinates $n]} {dict set coordinates $n [::Glassmesh::Mapping::xyz $n]}
        }
    }
    set copyMap [::Glassmesh::copiedShellElementMap $sourceConn $copyConn $coordinates]
    set nodeMap {};set used {}
    dict for {e duplicate} $copyMap {
        foreach n [dict get $sourceConn $e] {
            set matches {}
            foreach m [dict get $copyConn $duplicate] {if {[dict get $coordinates $m] eq [dict get $sourceCoords $n]} {lappend matches $m}}
            if {[llength $matches]!=1} {error "Copy exact node bijection missing $e/$n"}
            set m [lindex $matches 0]
            if {$m==$n || ([dict exists $nodeMap $n] && [dict get $nodeMap $n]!=$m) || ([dict exists $used $m] && [dict get $used $m]!=$n)} {error "Copy shared topology changed $n/$m"}
            dict set nodeMap $n $m;dict set used $m $n
        }
    }
    ::Glassmesh::logMeshTime $comp projection_copy $copied
    set projected [clock milliseconds]
    dict for {top row} $faces {
        lassign $row bottom es
        *createmark elems 1 {*}$es;*createmark surfaces 2 $bottom
        *markprojecttomanysurfaces SourceEntityType=ELEMS SourceEntityTypeMarkId=1 TargetEntityType=SURFS TargetEntityTypeMarkId=2 ProjectionType=2
        set duplicateElems {};foreach e $es {lappend duplicateElems [dict get $copyMap $e]}
        ::Glassmesh::cacheSurfaceMesh $comp $top $duplicateElems
        ::Glassmesh::cacheSurfaceMesh $comp $bottom $es
    }
    ::Glassmesh::logMeshTime $comp projection_native $projected
    set updated [clock milliseconds]
    set written [::Glassmesh::setProjectionCoordinates $nodeTargets]
    puts [list CG_PROJECTION_COORDINATES WRITTEN $written UNCHANGED [expr {[dict size $nodeTargets]-$written}]]
    ::Glassmesh::logMeshTime $comp projection_coordinates $updated
    set audited [clock milliseconds]
    set actualCoords {}
    foreach n [dict keys $coordinates] {dict set actualCoords $n [::Glassmesh::Mapping::xyz $n]}
    dict for {n m} $nodeMap {if {[dict get $actualCoords $m] ne [dict get $sourceCoords $n]} {error "Duplicate top moved $m"}}
    dict for {e ns} $sourceConn {if {[hm_getvalue elems id=$e dataname=nodes] ne $ns} {error "Projection source topology changed $e"}}
    foreach e $copies {if {[hm_getvalue elems id=$e dataname=nodes] ne [dict get $copyConn $e]} {error "Projection duplicate topology changed $e"}}
    set qualityRc [catch {
        set afterValues [::Glassmesh::qualitySnapshot $sourceElems]
        set report [::Glassmesh::qualitySummary $afterValues]
        foreach row [::Glassmesh::projectionQualityChanges $beforeValues $afterValues $faces] {
            puts [list GLASSMESH_QUALITY_CHANGE COMP $comp DETAILS $row]
        }
        puts [list GLASSMESH_PROJECTION_QUALITY COMP $comp BEFORE $beforeQuality AFTER $report]
        if {[dict get $report nonpositive]>0} {error "Native complete-inventory has nonpositive quality after projection: $report"}
        if {![dict get $report passed]} {puts [list GLASSMESH_PROJECTION_QUALITY_WARNING COMP $comp QUALITY $report]}
        set report
    } projectedQuality qualityOpts]
    if {$qualityRc} {
        ::Glassmesh::logMeshTime $comp projection_audit $audited
        set rollbackStarted [clock milliseconds]
        ::Glassmesh::setProjectionCoordinates $sourceCoords
        *createmark elems 1 {*}$copies;*deletemark elems 1
        dict for {top row} $faces {lassign $row bottom es;::Glassmesh::cacheSurfaceMesh $comp $top $es;unset -nocomplain ::Glassmesh::mappedFaceElems($bottom)}
        dict for {n p} $sourceCoords {if {[::Glassmesh::Mapping::xyz $n] ne $p} {error "Projection quality rollback coordinate mismatch $n"}}
        dict for {e ns} $sourceConn {if {[hm_getvalue elems id=$e dataname=nodes] ne $ns} {error "Projection quality rollback topology mismatch $e"}}
        ::Glassmesh::logMeshTime $comp projection_rollback $rollbackStarted
        ::Glassmesh::logMeshTime $comp projection_total $started
        puts [list CG_PROJECTION_QUALITY_ROLLBACK SOURCE_ELEMENTS [dict size $sourceConn] SOURCE_COORDINATES_EXACT 1 COPIED_ELEMENTS_REMOVED 1]
        return -options $qualityOpts $projectedQuality
    }
    set surfaceCache {};set boundaryCache {};set surfaceQueries 0;set boundaryQueries 0
    dict for {top row} $faces {
        lassign $row bottom es
        set lines [::Glassmesh::surfEdgeLines $bottom];set cadMax 0.;set introducedMax 0.;set lineMax 0.;set inherited 0
        foreach n [dict get $faceNodes $top] {
            set p [dict get $actualCoords $n]
            if {![dict exists $surfaceCache $bottom $n]} {
                dict set surfaceCache $bottom $n [lrange [hm_getsurfacenormalatcoordinate $bottom {*}$p] 0 2]
                incr surfaceQueries
            }
            set q [dict get $surfaceCache $bottom $n]
            set distance [::Glassmesh::Mapping::dist $p $q];set introduced $distance
            set cadMax [expr {max($cadMax,$distance)}]
            if {$distance>1e-5} {
                lassign [::Glassmesh::nativeBoundaryResidual $bottom $n $p $q $nativeBoundary $lines] certified introduced
                if {!$certified || $introduced>max(1.0e-5,$::Glassmesh::meshMinSize*0.01)} {error "Paired native target residual $top/$bottom node=$n CAD=$distance introduced=$introduced"}
                incr inherited
            }
            set introducedMax [expr {max($introducedMax,$introduced)}]
        }
        foreach n [dict get $faceBoundary $top] {
            if {![dict exists $boundaryCache $bottom $n]} {
                dict set boundaryCache $bottom $n [hm_getdistancefromnearestline [dict get $actualCoords $n] $lines]
                incr boundaryQueries
            }
            lassign [dict get $boundaryCache $bottom $n] d lid
            set lineMax [expr {max($lineMax,$d)}]
        }
        set lineTol [expr {max(1.0e-5,$::Glassmesh::meshMinSize*0.1)}]
        if {$introducedMax>max(1.0e-5,$::Glassmesh::meshMinSize*0.01) || $lineMax>$lineTol} {error "Paired native target residual $top/$bottom CAD=$cadMax introduced=$introducedMax line=$lineMax tolerance=$lineTol"}
        puts [list CG_PROJECTED_NATIVE_GEOMETRY TOP $top BOTTOM $bottom NODES [llength [dict get $faceNodes $top]] CAD_MAX $cadMax INTRODUCED_CAD_MAX $introducedMax INHERITED_BOUNDARY_GAPS $inherited LINE_MAX $lineMax]
    }
    puts [list CG_PROJECTION_AUDIT_CACHE COORDINATES [dict size $actualCoords] SURFACE_QUERIES $surfaceQueries BOUNDARY_QUERIES $boundaryQueries]
    if {$densityVar ne {}} {
        upvar 1 $densityVar outputDensity
        set outputDensity [::Glassmesh::captureBoundaryDensities $faces $sourceConn $nodeMap $actualCoords $::Glassmesh::meshSize]
        puts [list GLASSMESH_BOUNDARY_DENSITIES COMP $comp EDGES [dict size $outputDensity]]
    }
    ::Glassmesh::logMeshTime $comp projection_audit $audited
    ::Glassmesh::logMeshTime $comp projection_total $started
    puts [list CG_PROJECTION_EXACT_COPY ELEMENTS [dict size $copyMap] NODES [dict size $nodeMap] TOP_UNCHANGED 1 QUALITY $projectedQuality]
    return $copyMap
}

proc ::Glassmesh::projectBottomBoundaryNode {nid botSurfs midZ tolerance} {
    lassign [hm_getvalue nodes id=$nid dataname=coordinates] x y z
    set lines {}
    foreach sid $botSurfs {
        foreach loop [hm_getsurfaceedges $sid] { lappend lines {*}$loop }
    }
    set best {}; set bestSquared [expr {$tolerance*$tolerance}]
    foreach lid [lsort -unique -integer $lines] {
        set ends [hm_getcoordinatesofpointsonline $lid {0.0 1.0}]
        lassign [lindex $ends 0] ax ay az
        lassign [lindex $ends 1] bx by bz
        if {max($az,$bz) >= $midZ || abs($az-$bz) > 10.0*$tolerance} { continue }
        set dx [expr {$bx-$ax}]; set dy [expr {$by-$ay}]
        set lengthSquared [expr {$dx*$dx+$dy*$dy}]
        if {$lengthSquared < 1.0e-20} { continue }
        set t [expr {max(0.0,min(1.0,(($x-$ax)*$dx+($y-$ay)*$dy)/$lengthSquared))}]
        set distanceSquared [expr {pow($ax+$t*$dx-$x,2)+pow($ay+$t*$dy-$y,2)}]
        if {$distanceSquared > 16.0*$tolerance*$tolerance} { continue }
        set low 0.0; set high 1.0
        for {set iter 0} {$iter < 40} {incr iter} {
            set t1 [expr {(2.0*$low+$high)/3.0}]
            set t2 [expr {($low+2.0*$high)/3.0}]
            set points [hm_getcoordinatesofpointsonline $lid [list $t1 $t2]]
            lassign [lindex $points 0] px1 py1 pz1
            lassign [lindex $points 1] px2 py2 pz2
            set d1 [expr {pow($px1-$x,2)+pow($py1-$y,2)}]
            set d2 [expr {pow($px2-$x,2)+pow($py2-$y,2)}]
            if {$d1 < $d2} {set high $t2} else {set low $t1}
        }
        set point [lindex [hm_getcoordinatesofpointsonline $lid [list [expr {($low+$high)/2.0}]]] 0]
        lassign $point px py pz
        set distanceSquared [expr {pow($px-$x,2)+pow($py-$y,2)}]
        if {$pz < $midZ && $distanceSquared < $bestSquared} {
            set best $point; set bestSquared $distanceSquared
        }
    }
    if {[llength $best] != 3} { return 0 }
    lassign $best px py pz
    *setvalue nodes id=$nid x=$px y=$py z=$pz
    *createmark nodes 1 $nid
    *createmark surfaces 2 {*}$botSurfs
    *markprojecttomanysurfaces SourceEntityType=NODES SourceEntityTypeMarkId=1 \
        TargetEntityType=SURFS TargetEntityTypeMarkId=2 ProjectionType=2
    return 1
}

# 下壳可能包含与上倒角共边的竖墙。从模型下方向上投影,避免选中零距离交点。
proc ::Glassmesh::projectBottomShell {compName copies botSurfs} {
    array set sourceZ {}
    set maxZ -1.0e300
    foreach eid $copies {
        foreach nid [hm_getvalue elems id=$eid dataname=nodes] {
            if {[info exists sourceZ($nid)]} { continue }
            set z [lindex [hm_getvalue nodes id=$nid dataname=coordinates] 2]
            set sourceZ($nid) $z
            if {$z > $maxZ} { set maxZ $z }
        }
    }
    if {[array size sourceZ] == 0} { error "下壳副本没有节点" }
    # 下边界与纯竖墙共边,投影目标必须包含竖墙,再由下半厚度检查排除上交点。
    lassign [::Glassmesh::solidShellSurfs $compName] unusedTop unusedBottom pureSides
    set botSurfs [lsort -unique -integer [concat $botSurfs $pureSides]]
    *createmark solids 2 "by comp" $compName
    set bounds [hm_getboundingbox solids 2 1 0 0]
    set minZ [lindex $bounds 2]
    set midZ [expr {($minZ + [lindex $bounds 5]) / 2.0}]
    # shift 必须把副本整体移到模型底下方,但不能直接用「副本节点 maxZ」:
    # 上壳里若残留倒角节点(originalZ 在 -0.11 一带),maxZ 取到倒角顶而非上平面,
    # maxZ-minZ 会小于真实厚度 → 下移不够;反之副本含更高节点时又会下移过深、
    # 投影后低于模型底(实测 -0.642 < minZ -0.53 而报错)。
    # 稳妥取法:取「中面以上的最高副本节点」当上平面高度,保证最上面的盖板节点也
    # 落到模型底下方;倒角残留节点由后面的统一兜底贴齐。
    set plateMaxZ -1.0e300
    foreach nid [array names sourceZ] {
        set z $sourceZ($nid)
        if {$z > $midZ && $z > $plateMaxZ} { set plateMaxZ $z }
    }
    if {$plateMaxZ < -0.5e300} { set plateMaxZ $maxZ }
    set tol [expr {max(1.0e-8, ($plateMaxZ - $minZ) * 1.0e-6)}]
    set shift [expr {$plateMaxZ - $minZ + 10.0 * $tol}]
    *createvector 1 0 0 -1
    *createmark elems 1 {*}$copies
    *translatemark elems 1 1 $shift
    *createmark elems 1 {*}$copies
    *createmark surfaces 2 {*}$botSurfs
    *markprojecttomanysurfaces SourceEntityType=ELEMS SourceEntityTypeMarkId=1 \
        TargetEntityType=SURFS TargetEntityTypeMarkId=2 ProjectionType=1 \
        VectorXComp=0 VectorYComp=0 VectorZComp=1
    set missed {}
    foreach nid [array names sourceZ] {
        set z [lindex [hm_getvalue nodes id=$nid dataname=coordinates] 2]
        if {$z <= $sourceZ($nid) - $shift + $tol} { lappend missed $nid }
    }
    set boundaryCount 0
    if {[llength $missed]} {
        # 仅对向量未命中的轮廓节点补投影,不扰动已配对的内部网格。
        *createmark nodes 1 {*}$missed
        *createmark surfaces 2 {*}$botSurfs
        *markprojecttomanysurfaces SourceEntityType=NODES SourceEntityTypeMarkId=1 \
            TargetEntityType=SURFS TargetEntityTypeMarkId=2 ProjectionType=2
        set matchTolerance [expr {max(1.0e-6, $::Glassmesh::meshMinSize * 0.25)}]
        foreach nid $missed {
            set z [lindex [hm_getvalue nodes id=$nid dataname=coordinates] 2]
            if {$z <= $sourceZ($nid) - $shift + $tol} {
                if {[::Glassmesh::projectBottomBoundaryNode $nid $botSurfs $midZ $matchTolerance]} { incr boundaryCount }
            }
        }
    }
    # 统一兜底:任何 z 仍停在「中面以上」或「低于模型底」的副本节点,说明它下方
    # 没有目标面接住(倒角让位后上壳多出的一圈就是这种)。
    # 修法 = 标准节点合并:把滞留节点从单元里替换成 XY 最近的下层已有节点,再删掉
    # 滞留节点。不移动任何节点坐标 → 不会产生畸形单元(实测直接挪坐标会产生
    # 66 个非正 Jacobian),同时上下壳节点真正一一对应,洞也堵上了。
    # 判定阈值用 1e-3 绝对容差,避免轮廓节点的微米级漂移被误收。
    set stranded {}
    foreach nid [array names sourceZ] {
        set z [lindex [hm_getvalue nodes id=$nid dataname=coordinates] 2]
        if {$z > $midZ + 1.0e-3 || $z < $minZ - 1.0e-3} { lappend stranded $nid }
    }
    if {[llength $stranded] > 0} {
        set mergeCount [::Glassmesh::mergeStrandedNodes $stranded $botSurfs]
        # 仍异常的:合并失败(该 XY 在下层没有节点)。贴到模型底附近,
        # 保证落在下半厚度内,让 *linearsolids 用参考节点对齐后能拉伸。
        set stillStranded {}
        foreach nid $stranded {
            if {[catch {lassign [hm_getvalue nodes id=$nid dataname=coordinates] x y z}]} { continue }
            if {$z > $midZ + 1.0e-3 || $z < $minZ - 1.0e-3} { lappend stillStranded $nid }
        }
        if {[llength $stillStranded] > 0} {
            foreach nid $stillStranded {
                catch {*setvalue nodes id=$nid z=[expr {$minZ + 10.0*$tol}]}
            }
        }
        puts "\[band\] $compName 下壳投影兜底: 异常[llength $stranded]个,节点合并$mergeCount个,余下[llength $stillStranded]个贴到底面"
    }
    set failed {}; set minGap 1.0e300
    foreach nid [array names sourceZ] {
        set z [lindex [hm_getvalue nodes id=$nid dataname=coordinates] 2]
        set gap [expr {$sourceZ($nid) - $z}]
        if {$gap < $minGap} { set minGap $gap }
        # 「未向上移动」用绝对容差判:副本起点在模型底下方 10*tol 处,而贴在底轮廓
        # 边上的轮廓节点(如缺口倒角与底平面的交线处)投影结果有微米级漂移,
        # 用 tol(相对容差,亚微米)判会误报;真正没投中的节点会停在平移位置
        # (低于模型底 0.1~0.55mm),1e-3 绝对容差足以区分且不影响实体厚度。
        # 注意:不再判「z > midZ」——上面的统一兜底已把滞留节点压到 midZ 以下,
        # 若还判它,兜底就白做了(那些节点本来就是上壳多出的一圈)。
        if {$z < $minZ - 1.0e-3 || $gap <= $tol} {
            lappend failed $nid
        }
    }
    if {[llength $failed]} {
        set details {}
        foreach nid [lrange $failed 0 9] {
            lappend details [list node $nid originalZ $sourceZ($nid) translatedZ [expr {$sourceZ($nid)-$shift}] \
                projected [hm_getvalue nodes id=$nid dataname=coordinates] normalFallback [expr {$nid in $missed}]]
        }
        error "玻璃 $compName 下壳投影有[llength $failed]个未命中/厚度退化节点,停止拉伸;中面=$midZ;详情=$details"
    }
    return [dict create node_count [array size sourceZ] fallback_count [llength $missed] \
        boundary_fallback_count $boundaryCount min_gap $minGap]
}

# 投影前为条带边界建立唯一副本对应,只允许远小于网格尺寸的数值偏移。
proc ::Glassmesh::bottomBandCopyTargets {copies band bottomZ} {
    set tolerance [expr {max(1.0e-6, $::Glassmesh::meshMinSize * 0.25)}]
    set positions {}; set buckets {}; set targets {}; set seen {}
    foreach eid $copies {
        foreach nid [hm_getvalue elems id=$eid dataname=nodes] {
            if {[dict exists $positions $nid]} {continue}
            set p [hm_getvalue nodes id=$nid dataname=coordinates]
            dict set positions $nid $p
            lassign $p x y z
            set cell [list [expr {int(floor($x/$tolerance))}] [expr {int(floor($y/$tolerance))}]]
            dict lappend buckets $cell $nid
        }
    }
    foreach eid $band {
        foreach old [hm_getvalue elems id=$eid dataname=nodes] {
            if {[dict exists $seen $old]} {continue}
            dict set seen $old 1
            set p [hm_getvalue nodes id=$old dataname=coordinates]
            lassign $p x y z
            if {abs($z-$bottomZ)>0.001} {error "旧条带边界节点$old不在下平面"}
            set ix [expr {int(floor($x/$tolerance))}]; set iy [expr {int(floor($y/$tolerance))}]
            set matches {}
            for {set dx -1} {$dx<=1} {incr dx} {
                for {set dy -1} {$dy<=1} {incr dy} {
                    set cell [list [expr {$ix+$dx}] [expr {$iy+$dy}]]
                    if {![dict exists $buckets $cell]} {continue}
                    foreach nid [dict get $buckets $cell] {
                        lassign [dict get $positions $nid] nx ny nz
                        if {($nx-$x)**2+($ny-$y)**2<=$tolerance**2} {lappend matches $nid}
                    }
                }
            }
            if {[llength $matches]!=1} {error "条带边界节点$old没有唯一上壳副本对应"}
            set nid [lindex $matches 0]
            set sourceZ [lindex [dict get $positions $nid] 2]
            if {$nid==$old || [dict exists $targets $nid] || $sourceZ-$z<=1.0e-8} {
                error "条带边界节点$old的副本对应重复或厚度退化"
            }
            dict set targets $nid [list $p $sourceZ]
        }
    }
    return $targets
}

proc ::Glassmesh::restoreBottomBandCopyBoundary {targets} {
    set tolerance [expr {max(1.0e-6, $::Glassmesh::meshMinSize * 0.25)}]
    foreach nid [dict keys $targets] {
        lassign [dict get $targets $nid] point sourceZ
        lassign $point x y z
        lassign [hm_getvalue nodes id=$nid dataname=coordinates] nx ny nz
        if {($nx-$x)**2+($ny-$y)**2+($nz-$z)**2>$tolerance**2 || $sourceZ-$z<=1.0e-8} {
            error "下壳副本节点$nid偏离既有条带边界,保留旧网格并停止拉伸"
        }
    }
    foreach nid [dict keys $targets] {
        lassign [dict get $targets $nid] point sourceZ
        *nodemodify $nid {*}$point
    }
}

# 旧条带只在完整下壳确认覆盖相同四边形后才允许被替换。
proc ::Glassmesh::verifyBottomBandReplacement {copies band bottomZ} {
    set covered {}
    foreach eid $copies {
        set keys {}; set flat 1
        foreach nid [hm_getvalue elems id=$eid dataname=nodes] {
            lassign [hm_getvalue nodes id=$nid dataname=coordinates] x y z
            if {abs($z-$bottomZ)>0.001} {set flat 0}
            lappend keys [format "%.5f,%.5f" $x $y]
        }
        if {$flat} {dict set covered [lsort $keys] 1}
    }
    foreach eid $band {
        set keys {}
        foreach nid [hm_getvalue elems id=$eid dataname=nodes] {
            lassign [hm_getvalue nodes id=$nid dataname=coordinates] x y z
            lappend keys [format "%.5f,%.5f" $x $y]
        }
        if {![dict exists $covered [lsort $keys]]} {error "完整下壳未覆盖补齐条带单元$eid，保留旧网格并停止拉伸"}
    }
}

# 保存重载后仅恢复工作组件映射/分类,不重新切分、布点或划面。
# 冷重载时从模型本身推断补带模式(只读,不依赖任何 Tcl 缓存):
#   下平面自由边有 2 环(inner + outer) = 还有未补齐的欠覆盖条带 → 当时走的是 skip 路径;
#   只有 1 环 = 下平面已被补带填满 → strict 路径。
# 这样带缺口模型重载后不会再被按 Z 筛成"整片临时条带"而触发逐节点回贴(实测 284s → 30s 级)。
proc ::Glassmesh::inferBandModeFromModel {compName} {
    if {[catch {lassign [::Glassmesh::solidShellSurfs $compName] topSurfs botSurfs pureSides} err]} { return unknown }
    set elems [::Glassmesh::shellElems $compName $botSurfs]
    if {![llength $elems]} { return unknown }
    if {[catch {
        *createmark solids 1 "by comp" $compName
        set bottomZ [lindex [hm_getboundingbox solids 1 1 0 0] 2]
        set flatFree {}
        foreach pair [::Glassmesh::meshFreeEdges [::Glassmesh::bandConnectivity $elems]] {
            set onFlat 1
            foreach nid $pair {
                set point [hm_getvalue nodes id=$nid dataname=coordinates]
                if {abs([lindex $point 2]-$bottomZ)>1.0e-5} {set onFlat 0; break}
            }
            if {$onFlat} {lappend flatFree $pair}
        }
        if {![llength $flatFree]} { return strict }
        set loops [::Glassmesh::meshEdgeLoops $flatFree]
    } err]} { return unknown }
    if {[llength $loops] >= 2} { return skip }
    return strict
}

proc ::Glassmesh::manualSurfaceComplete {comp {repair 0}} {
 lassign [::Glassmesh::solidShellSurfs $comp] topSurfs botSurfs sides
 set missing {}
 foreach sid [concat $topSurfs $botSurfs $sides] {
  if {![llength [::Glassmesh::shellElems $comp [list $sid]]] && ![llength [::Glassmesh::liveElemsOnSurf $sid]]} {lappend missing $sid}
 }
 if {[llength $missing]} {
  if {$repair} {error "还有[llength $missing]张面没有网格,请先点击“面网格划分”补画: $missing"}
  return 0
 }
 if {$repair} {
  set manual [::Glassmesh::detectManualSurfaceFaces $comp]
  set ::Glassmesh::manualSurfaceFaces($comp) $manual
  *createmark elems 1 "by comp" $comp;set all [hm_getmark elems 1]
  if {[llength $all]} {*createmark elements 1 {*}$all;*equivalence elements 1 0.001 1 2 0}
  foreach sid [concat $topSurfs $botSurfs $sides] {
   set es [::Glassmesh::shellElems $comp [list $sid]]
   if {![llength $es]} {set es [::Glassmesh::cacheLiveSurfaceMesh $comp $sid]}
   if {[llength $es]} {::Glassmesh::cacheSurfaceMesh $comp $sid $es}
  }
  ::Glassmesh::pairExistingShells $comp $topSurfs $botSurfs
  set ::Glassmesh::mappedFaces($comp) [concat $topSurfs $botSurfs $sides]
  set ::Glassmesh::mappedReady($comp) 1
  ::Glassmesh::advancePhase $comp surface
  puts [list GLASSMESH_MANUAL_SURFACE_RESUME COMP $comp TOP [llength $topSurfs] BOTTOM [llength $botSurfs] SIDE [llength $sides]]
 }
 return 1
}

proc ::Glassmesh::resumeGlassSurfaceState {} {
    if {[llength $::Glassmesh::selectCompList]!=1} {error "请挑选一个已划面网格的玻璃组件"}
    set selected [lindex $::Glassmesh::selectCompList 0]
    # 冷重载时 origComp 尚未恢复;一键流程里已由 prepareTempComp 设好。
    set wasCold [expr {![info exists ::Glassmesh::origComp($selected)]}]
    set work $selected; set original [::Glassmesh::origOf $selected]
    set tmp $::Glassmesh::tempCompName
    if {$selected eq $tmp && $original eq $selected} {set original [::Glassmesh::glassCompName]}
    if {$selected ne $tmp && ![info exists ::Glassmesh::origComp($selected)]} {
        *createmark comps 1 "by name only" $tmp
        if {[llength [hm_getmark comps 1]]} {set work $tmp; set original $selected}
    }
    if {$work ne $original} {
        set boxes {}; set volumes {}; set volOK 1
        foreach name [list $work $original] {
            *createmark solids 1 "by comp" $name
            set ids [hm_getmark solids 1]
            if {![llength $ids] || ($name eq $work && [llength $ids]!=17)} {error "已有工作组件与所选玻璃不匹配,保留模型并停止"}
            lappend boxes [hm_getboundingbox solids 1 1 0 0]
            set volume 0.0
            foreach sid $ids {
                if {[catch {set vv [hm_getvolumeofsolid solids $sid]}]} { set volOK 0; break }
                set volume [expr {$volume+$vv}]
            }
            lappend volumes $volume
        }
        lassign $boxes a b
        # 切分/压缝/曲面合并会改变CAD包围盒;按模型尺度验证工作副本归属。
        set diag 0.0
        foreach i {0 1 2} {set d [expr {[lindex $b [expr {$i+3}]]-[lindex $b $i]}];set diag [expr {$diag+$d*$d}]}
        set diag [expr {sqrt($diag)}]
        set bboxTol [expr {max(1.0e-3,$diag*1.0e-4,$::Glassmesh::meshMinSize*0.1)}]
        set bboxDelta 0.0
        for {set i 0} {$i<6} {incr i} {set bboxDelta [expr {max($bboxDelta,abs([lindex $a $i]-[lindex $b $i]))}]}
        if {$bboxDelta>$bboxTol} {error "工作组件与所选玻璃几何范围不同(delta=$bboxDelta tolerance=$bboxTol),保留模型并停止"}
        if {$bboxDelta>1.0e-3} {puts [list GLASSMESH_RESUME_BBOX_WARNING WORK $work ORIGINAL $original DELTA $bboxDelta TOLERANCE $bboxTol]}
        if {$volOK} {
            lassign $volumes av bv
            if {$bv<=0 || abs($av-$bv)>max(1.0e-4,$bv*1.0e-3)} {error "工作组件与所选玻璃体积不同,保留模型并停止"}
        } else {
            puts "\[warn\] 工作组件体积计算失败,跳过体积一致性校验(不影响后续网格生成)"
        }
        set ::Glassmesh::origComp($work) $original
    }
    *createmark elems 1 "by comp" $work
    set shells 0
    foreach eid [hm_getmark elems 1] {
        set config [hm_getvalue elems id=$eid dataname=config]
        if {$config>=200} {error "工作组件已含体网格,请勿重复拉伸"}
        if {$config in {103 104}} {incr shells}
    }
    if {!$shells} {error "未找到已有玻璃面网格,请先划分表面网格"}
    set ::Glassmesh::selectCompList [list $work]
    ::Glassmesh::markCornerSurfsByArc
    if {[info exists ::Glassmesh::mappedReady($work)] && ![::Glassmesh::surfaceCacheStale $work]} {
        ::Glassmesh::Mapping::requireCache $work
    } else {
        ::Glassmesh::manualSurfaceComplete $work 1
    }
    # 冷重载:恢复阶段到 surface,并从模型推断补带结果。
    # unknown 一律按 skipped 处理(fail-safe):宁可不补带,也绝不回退到按 Z 筛
    # 把整个下平壳当临时条带(ADS 冷重载 284s 的根因)。
    ::Glassmesh::advancePhase $work surface
    if {$wasCold && [::Glassmesh::bandStateOf $work] eq "unknown"} {
        set inferred [::Glassmesh::inferBandModeFromModel $work]
        if {$inferred eq "strict"} {
            set ::Glassmesh::bandState($work) strict
        } else {
            set ::Glassmesh::bandState($work) skipped
        }
        puts "\[band\] 玻璃 $work 冷重载: 推断=$inferred → bandState=$::Glassmesh::bandState($work)"
    }
}

# 只沿已知上壳自由边的唯一邻接恢复失去CAD关联的网格,并要求接回侧面边界。
proc ::Glassmesh::recoverUpperConnectivity {known candidates sides {requireSide 1}} {
    set index {}
    foreach eid [dict keys $candidates] {
        set nodes [dict get $candidates $eid]; set n [llength $nodes]
        for {set i 0} {$i<$n} {incr i} {
            set edge [lsort -integer [list [lindex $nodes $i] [lindex $nodes [expr {($i+1)%$n}]]]]
            dict lappend index $edge $eid
        }
    }
    while {1} {
        set pending {}
        foreach edge [::Glassmesh::meshFreeEdges $known 1] {
            set key [lsort -integer $edge]
            if {![dict exists $index $key]} {continue}
            set matches {}
            foreach eid [dict get $index $key] {if {![dict exists $known $eid]} {lappend matches $eid}}
            if {[llength $matches]>1} {error "上壳自由边$key存在多个未关联单元,停止拉伸"}
            if {[llength $matches]==1} {dict set pending [lindex $matches 0] 1}
        }
        if {![dict size $pending]} {break}
        foreach eid [dict keys $pending] {dict set known $eid [dict get $candidates $eid]}
    }
    if {$requireSide} {
        set sideEdges {}
        foreach edge [::Glassmesh::meshFreeEdges $sides] {dict set sideEdges [lsort -integer $edge] 1}
        foreach edge [::Glassmesh::meshFreeEdges $known 1] {
            if {![dict exists $sideEdges [lsort -integer $edge]]} {error "上壳边界$edge未完整连接侧面,保留面网格并停止拉伸"}
        }
    }
    return [dict keys $known]
}

proc ::Glassmesh::completeUpperShell {compName topSurfs botSurfs sideSurfs} {
    *createmark elems 1 "by comp" $compName
    set sewTol [expr {max(0.001,$::Glassmesh::meshMinSize*0.4)}]
    *equivalence elements 1 $sewTol 1 2 0
    set top [::Glassmesh::shellElems $compName $topSurfs]
    set excluded [concat [::Glassmesh::shellElems $compName $botSurfs] [::Glassmesh::shellElems $compName $sideSurfs]]
    *createmark elems 1 "by comp" $compName
    set live [hm_getmark elems 1]; set known [::Glassmesh::bandConnectivity $top]
    # 这几个列表各有数万个ID,in/ni 是线性查找会退化成 O(n²);改用数组做 O(1) 成员判断。
    array unset liveSet; array set liveSet {}
    foreach eid $live { set liveSet($eid) 1 }
    array unset excludedSet; array set excludedSet {}
    foreach eid $excluded { set excludedSet($eid) 1 }
    if {[info exists ::Glassmesh::completeTopElems($compName)]} {
        foreach eid $::Glassmesh::completeTopElems($compName) {
            if {[info exists liveSet($eid)] && ![info exists excludedSet($eid)]} {dict set known $eid [hm_getvalue elems id=$eid dataname=nodes]}
        }
    }
    *createmark solids 1 "by comp" $compName
    set box [hm_getboundingbox solids 1 1 0 0]
    set mid [expr {([lindex $box 2]+[lindex $box 5])/2.0}]
    set candidates {}; set coordinates {}
    foreach eid $live {
        if {[dict exists $known $eid] || [info exists excludedSet($eid)]} {continue}
        if {[hm_getvalue elems id=$eid dataname=config] ni {103 104}} {continue}
        set nodes [hm_getvalue elems id=$eid dataname=nodes]; set upper 1
        foreach nid $nodes {
            if {![dict exists $coordinates $nid]} {dict set coordinates $nid [hm_getvalue nodes id=$nid dataname=coordinates]}
            set z [lindex [dict get $coordinates $nid] 2]
            if {$z<=$mid+1.0e-6 || $z>[lindex $box 5]+1.0e-5} {set upper 0}
        }
        if {$upper} {dict set candidates $eid $nodes}
    }
    set result [::Glassmesh::recoverUpperConnectivity $known $candidates \
        [::Glassmesh::bandConnectivity [::Glassmesh::shellElems $compName $sideSurfs]] 0]
    foreach eid $result {
        if {![dict exists $candidates $eid]} {continue}
        set nodes [dict get $candidates $eid]; set n [llength $nodes]; set area 0.0
        for {set i 0} {$i<$n} {incr i} {
            lassign [dict get $coordinates [lindex $nodes $i]] x1 y1 z1
            lassign [dict get $coordinates [lindex $nodes [expr {($i+1)%$n}]]] x2 y2 z2
            set area [expr {$area+($x1*$y2-$x2*$y1)/2.0}]
        }
        if {$area<=1.0e-10} {error "未关联上壳单元$eid折回或退化,保留面网格并停止拉伸"}
    }
    set ::Glassmesh::completeTopElems($compName) $result
    return $result
}

proc ::Glassmesh::classifyRebuiltSideElements {compName sideSurfs elems} {
    set labels {};set faceMap {}
    if {![llength $sideSurfs]} {error "No side surfaces available for rebuilt shell: $compName"}
    set cornerSides [::Glassmesh::cornerRoundSideSurfs $compName]
    set codes {BL BR TL TR};set cc $::Glassmesh::cornerClass($compName);set footprints {}
    for {set ci 0} {$ci<4} {incr ci} {
        lassign [lindex $cc $ci] pT eT pB eB
        set xmin 1e300;set ymin 1e300;set xmax -1e300;set ymax -1e300
        foreach sid [concat $eT $eB] {
            if {![string is integer -strict $sid] || $sid<=0} {continue}
            set box [::Glassmesh::surfaceBounds $sid]
            set xmin [expr {min($xmin,[lindex $box 0])}];set ymin [expr {min($ymin,[lindex $box 1])}]
            set xmax [expr {max($xmax,[lindex $box 3])}];set ymax [expr {max($ymax,[lindex $box 4])}]
        }
        if {$xmin>$xmax} {
            foreach sid [list $pT $pB] {
                set box [::Glassmesh::surfaceBounds $sid]
                set xmin [expr {min($xmin,[lindex $box 0])}];set ymin [expr {min($ymin,[lindex $box 1])}]
                set xmax [expr {max($xmax,[lindex $box 3])}];set ymax [expr {max($ymax,[lindex $box 4])}]
            }
        }
        lappend footprints [list $xmin $ymin $xmax $ymax]
    }
    foreach eid $elems {
        set nodes [hm_getvalue elems id=$eid dataname=nodes]
        set cx 0.;set cy 0.;set cz 0.
        foreach nid $nodes {
            lassign [hm_getvalue nodes id=$nid dataname=coordinates] x y z
            set cx [expr {$cx+$x}];set cy [expr {$cy+$y}];set cz [expr {$cz+$z}]
        }
        set n [llength $nodes];set cx [expr {$cx/$n}];set cy [expr {$cy/$n}];set cz [expr {$cz/$n}]
        set best Inf;set bestSid {}
        foreach sid $sideSurfs {
            set box [::Glassmesh::surfaceBounds $sid]
            set dx [expr {max(0.0,[lindex $box 0]-$cx,$cx-[lindex $box 3])}]
            set dy [expr {max(0.0,[lindex $box 1]-$cy,$cy-[lindex $box 4])}]
            set area [expr {max(1.0e-12,([lindex $box 3]-[lindex $box 0])*([lindex $box 4]-[lindex $box 1]))}]
            set score [expr {$dx+$dy+$area*1.0e-15}]
            if {$score<$best} {set best $score;set bestSid $sid}
        }
        if {$bestSid eq {}} {error "Unable to classify rebuilt side element: $compName/$eid"}
        set label EDGE
        if {$bestSid in $cornerSides} {
            set hits {}
            for {set ci 0} {$ci<4} {incr ci} {
                lassign [lindex $footprints $ci] xmin ymin xmax ymax
                if {$cx>=$xmin && $cx<=$xmax && $cy>=$ymin && $cy<=$ymax} {lappend hits $ci}
            }
            if {[llength $hits]!=1} {
                set bestCorner -1;set bestDistance Inf
                for {set ci 0} {$ci<4} {incr ci} {
                    lassign [lindex $footprints $ci] xmin ymin xmax ymax
                    set dx [expr {max(0.0,$xmin-$cx,$cx-$xmax)}];set dy [expr {max(0.0,$ymin-$cy,$cy-$ymax)}]
                    set distance [expr {$dx*$dx+$dy*$dy}]
                    if {$distance<$bestDistance} {set bestDistance $distance;set bestCorner $ci}
                }
                set hits [list $bestCorner]
            }
            set label [lindex $codes [lindex $hits 0]]E
        }
        dict set labels $eid $label
        dict lappend faceMap $bestSid $eid
    }
    return [list $labels $faceMap]
}

proc ::Glassmesh::rebuildSideShell {compName top copies nodeMap sideSurfs} {
    set topConn [::Glassmesh::bandConnectivity $top]
    set edgeUses {}
    dict for {e ns} $topConn {
        for {set i 0} {$i<4} {incr i} {
            set next [expr {($i+1)%4}]
            set edge [lsort -integer [list [lindex $ns $i] [lindex $ns $next]]]
            dict incr edgeUses $edge
        }
    }
    set edges {}
    dict for {edge count} $edgeUses {if {$count!=2} {lappend edges $edge}}
    if {![llength $edges]} {return [list {} {} {}]}
    *currentcollector components $compName
    *createmark solids 1 "by comp" $compName
    set box [hm_getboundingbox solids 1 1 0 0]
    set center [list [expr {([lindex $box 0]+[lindex $box 3])/2.0}] [expr {([lindex $box 1]+[lindex $box 4])/2.0}] [expr {([lindex $box 2]+[lindex $box 5])/2.0}]]
    set newSide {}
    foreach edge $edges {
        lassign $edge a b
        if {![dict exists $nodeMap $a] || ![dict exists $nodeMap $b]} {error "Missing bottom boundary node for rebuilt side: $a/$b"}
        set ma [dict get $nodeMap $a];set mb [dict get $nodeMap $b]
        set ns [list $a $b $mb $ma]
        set p1 [hm_getvalue nodes id=$a dataname=coordinates]
        set p2 [hm_getvalue nodes id=$b dataname=coordinates]
        set p4 [hm_getvalue nodes id=$ma dataname=coordinates]
        set u [expr {[lindex $p2 0]-[lindex $p1 0]}];set v [expr {[lindex $p2 1]-[lindex $p1 1]}];set w [expr {[lindex $p2 2]-[lindex $p1 2]}]
        set x [expr {[lindex $p4 0]-[lindex $p1 0]}];set y [expr {[lindex $p4 1]-[lindex $p1 1]}];set z [expr {[lindex $p4 2]-[lindex $p1 2]}]
        set nx [expr {$v*$z-$w*$y}];set ny [expr {$w*$x-$u*$z}];set nz [expr {$u*$y-$v*$x}]
        set cx [expr {([lindex $p1 0]+[lindex $p2 0]+[lindex $p4 0])/3.0}]
        set cy [expr {([lindex $p1 1]+[lindex $p2 1]+[lindex $p4 1])/3.0}]
        set cz [expr {([lindex $p1 2]+[lindex $p2 2]+[lindex $p4 2])/3.0}]
        if {$nx*($cx-[lindex $center 0])+$ny*($cy-[lindex $center 1])+$nz*($cz-[lindex $center 2])<0} {set ns [lreverse $ns]}
        *createlist nodes 1 {*}$ns
        *createelement 104 1 1 0
        set eid [hm_latestentityid elems]
        *createmark elems 1 $eid
        if {[lindex [hm_getelemcheckvalues 1 2 jacobian] 0]<0} {
            *deletemark elems 1
            *createlist nodes 1 {*}[lreverse $ns]
            *createelement 104 1 1 0
            set eid [hm_latestentityid elems]
        }
        lappend newSide $eid
    }
    lassign [::Glassmesh::classifyRebuiltSideElements $compName $sideSurfs $newSide] labels faceMap
    return [list $newSide $labels $faceMap]
}

# 上下弧面/倒角独立重划后拓扑不同,不能再把它们直接喂给linearsolids。
# 把完整上壳先缝合再复制,在移动前确定参考节点,沿厚度方向投到下壳。
# 主体按厚度向量投影,仅对未命中的轮廓点补投影并验收,避免扰动已配对节点。
proc ::Glassmesh::pairSolidShells {compName topSurfs botSurfs} {
    unset -nocomplain ::Glassmesh::shellSetGroups($compName)
    lassign [::Glassmesh::solidShellSurfs $compName] unusedTop unusedBottom sides
    set oldSide [::Glassmesh::shellElems $compName $sides]
    set newSide {};set sideLabels {};set sideFaceMap {}
    if {[info exists ::Glassmesh::offsetUpperShellSurfs($compName)]} {
        set top [::Glassmesh::shellElems $compName $::Glassmesh::offsetUpperShellSurfs($compName)]
    } else {
        set top [::Glassmesh::completeUpperShell $compName $topSurfs $botSurfs $sides]
    }
    *createmark solids 1 "by comp" $compName;set pairBox [hm_getboundingbox solids 1 1 0 0]
    set pairMid [expr {([lindex $pairBox 2]+[lindex $pairBox 5])/2.0}]
    set filteredTop {}
    foreach eid $top {
     set upper 1
     foreach nid [hm_getvalue elems id=$eid dataname=nodes] {
      set z [lindex [hm_getvalue nodes id=$nid dataname=coordinates] 2]
      if {$z<=$pairMid+1.0e-6} {set upper 0;break}
     }
     if {$upper} {lappend filteredTop $eid}
    }
    set top $filteredTop
    set oldBot [::Glassmesh::shellElems $compName $botSurfs]
    set band {}
    set state [::Glassmesh::bandStateOf $compName]
    if {$state eq "unknown"} {
        # 冷重载且 resume 未留下状态:重新从模型推断,unknown 一律 fail-safe 到 skipped。
        set inferred [::Glassmesh::inferBandModeFromModel $compName]
        if {$inferred eq "strict"} { set state strict } else { set state skipped }
        set ::Glassmesh::bandState($compName) $state
        puts "\[band\] 玻璃 $compName 重新推断补带状态: $inferred → bandState=$state"
    }
    if {$state eq "skipped"} {
        # 跳过补带:条带缓存必须为空,绝不把整个下平壳当成临时条带。
        set ::Glassmesh::bottomBandElems($compName) {}
    } elseif {[info exists ::Glassmesh::bottomBandElems($compName)]} {
        set band $::Glassmesh::bottomBandElems($compName)
        set oldBot [lsort -unique -integer [concat $oldBot $band]]
    } else {
        # 仅 strict 模型冷重载且缓存丢失时按 Z 重建,并显式记录 rebuilt 结果。
        puts "\[band\] 玻璃 $compName bandState=$state 但条带缓存已丢失 → 按 Z 重建条带缓存"
        *createmark solids 1 "by comp" $compName
        set bottomZ [lindex [hm_getboundingbox solids 1 1 0 0] 2]
        foreach eid $oldBot {
            set flat 1
            foreach nid [hm_getvalue elems id=$eid dataname=nodes] {
                if {abs([lindex [hm_getvalue nodes id=$nid dataname=coordinates] 2]-$bottomZ)>1.0e-5} {set flat 0; break}
            }
            if {$flat} {lappend band $eid}
        }
        if {[llength $band]} {
            set ::Glassmesh::bottomBandElems($compName) $band
            set ::Glassmesh::bottomBandZ($compName) $bottomZ
        }
        set ::Glassmesh::bandState($compName) rebuilt
    }
    if {[llength $top] == 0 || [llength $botSurfs] == 0} {
        error "玻璃 $compName 完整上/下壳为空,请重新增加硬点并划分表面网格"
    }
    array set isTop {}
    foreach eid $top {
        if {[hm_getvalue elems id=$eid dataname=config] != 104} {
            error "玻璃 $compName 上壳含三角形单元 $eid,请重新划分纯四边形面网格"
        }
        set isTop($eid) 1
    }
    foreach eid $oldBot {
        if {[info exists isTop($eid)]} { error "玻璃 $compName 单元 $eid 同时关联上/下壳,请检查面分类" }
    }
    *createmark elems 1 {*}$top
    *equivalence elements 1 0.001 1 2 0

    # 在删除旧下壳前找复制单元:旧下壳ID不能被副本复用后误删。
    *createmark elems 1 "by comp" $compName
    array set before {}
    foreach eid [hm_getmark elems 1] { set before($eid) 1 }
    *currentcollector components $compName
    *createmark elems 1 {*}$top
    *duplicatemark elems 1 0
    *createmark elems 1 "by comp" $compName
    set copies {}
    foreach eid [hm_getmark elems 1] {
        if {![info exists before($eid)]} { lappend copies $eid }
    }
    set rc [catch {
        if {[llength $copies] != [llength $top]} {
            error "完整壳复制数量不符: 上[llength $top] 副本[llength $copies]"
        }
        set tnodes [lrange [hm_getvalue elems id=[lindex $top 0] dataname=nodes] 0 2]
        *createmark elems 2 {*}$copies
        set bnodes {}
        foreach nid $tnodes {
            lassign [hm_getvalue nodes id=$nid dataname=coordinates] x y z
            set copyNode [hm_getclosestnode $x $y $z 2]
            if {!$copyNode || $copyNode == $nid} { error "复制后未找到独立对应节点 $nid" }
            lappend bnodes $copyNode
        }
        if {[llength [lsort -unique $bnodes]] != 3} { error "复制壳参考节点不唯一" }
        set coordinates {}
        foreach eid [concat $top $copies] {
            foreach nid [hm_getvalue elems id=$eid dataname=nodes] {
                if {![dict exists $coordinates $nid]} {dict set coordinates $nid [hm_getvalue nodes id=$nid dataname=coordinates]}
            }
        }
        set sourceConn [::Glassmesh::bandConnectivity $top]
        set copyConn [::Glassmesh::bandConnectivity $copies]
        set copyMap [::Glassmesh::copiedShellElementMap $sourceConn $copyConn $coordinates]
        array set nodeMap {};array set usedNodes {}
        dict for {eid duplicate} $copyMap {
            foreach n [dict get $sourceConn $eid] {
                set matches {}
                foreach m [dict get $copyConn $duplicate] {
                    if {[dict get $coordinates $m] eq [dict get $coordinates $n]} {lappend matches $m}
                }
                if {[llength $matches]!=1} {error "Copy node bijection missing for side rebuild: $eid/$n"}
                set m [lindex $matches 0]
                if {[info exists nodeMap($n)] && $nodeMap($n)!=$m} {error "Copy node map conflict: $n"}
                if {[info exists usedNodes($m)] && $usedNodes($m)!=$n} {error "Copy node map is not bijective: $m"}
                set nodeMap($n) $m;set usedNodes($m) $n
            }
        }
        set bnodes {}
        foreach nid $tnodes {
            if {![info exists nodeMap($nid)]} {error "Missing alignment node in copy map: $nid"}
            lappend bnodes $nodeMap($nid)
        }
        set bandTargets {}
        if {[llength $band]} {
            set bandTargets [::Glassmesh::bottomBandCopyTargets $copies $band $::Glassmesh::bottomBandZ($compName)]
        }
        ::Glassmesh::projectBottomShell $compName $copies $botSurfs
        if {[llength $band]} {
            ::Glassmesh::restoreBottomBandCopyBoundary $bandTargets
            ::Glassmesh::verifyBottomBandReplacement $copies $band $::Glassmesh::bottomBandZ($compName)
        }
        lassign [::Glassmesh::rebuildSideShell $compName $top $copies [array get nodeMap] $sides] newSide sideLabels sideFaceMap
        set setGroups [::Glassmesh::coatShellSetGroups $compName $top $copyMap $sides $sideLabels]
    } msg opts]
    if {$rc} {
        if {[llength $copies] > 0} {
            *createmark elems 1 {*}$copies
            catch {*deletemark elems 1}
        }
        if {[llength $newSide] > 0} {
            *createmark elems 1 {*}$newSide
            catch {*deletemark elems 1}
        }
        return -options $opts $msg
    }
    if {[llength $oldSide] > 0} {
        array set protected {}
        foreach eid [concat $top $copies] {set protected($eid) 1}
        foreach key {cornerPlaneTop cornerPlaneBottom} {
            if {$key eq "cornerPlaneTop" && [info exists ::Glassmesh::cornerPlaneTop($compName)]} {set cornerSides $::Glassmesh::cornerPlaneTop($compName)} elseif {$key eq "cornerPlaneBottom" && [info exists ::Glassmesh::cornerPlaneBottom($compName)]} {set cornerSides $::Glassmesh::cornerPlaneBottom($compName)} else {continue}
            foreach sid $cornerSides {
                if {[info exists ::Glassmesh::mappedFaceElems($sid)]} {
                    foreach eid $::Glassmesh::mappedFaceElems($sid) {set protected($eid) 1}
                }
            }
        }
        set deleteSide {}
        foreach eid $oldSide {if {![info exists protected($eid)]} {lappend deleteSide $eid}}
        if {[llength $deleteSide]} {*createmark elems 1 {*}$deleteSide;*deletemark elems 1}
    }
    array set keepSide {}
    foreach eid [concat $top $copies $newSide] {set keepSide($eid) 1}
    foreach key {cornerPlaneTop cornerPlaneBottom} {
        if {$key eq "cornerPlaneTop" && [info exists ::Glassmesh::cornerPlaneTop($compName)]} {set cornerSides $::Glassmesh::cornerPlaneTop($compName)} elseif {$key eq "cornerPlaneBottom" && [info exists ::Glassmesh::cornerPlaneBottom($compName)]} {set cornerSides $::Glassmesh::cornerPlaneBottom($compName)} else {continue}
        foreach sid $cornerSides {
            if {[info exists ::Glassmesh::mappedFaceElems($sid)]} {
                foreach eid $::Glassmesh::mappedFaceElems($sid) {set keepSide($eid) 1}
            }
        }
    }
    set staleSide {}
    foreach sid $sides {
        foreach eid [::Glassmesh::elemsOnSurf $sid] {
            if {[info exists keepSide($eid)]} {continue}
            if {![catch {hm_getvalue elems id=$eid dataname=config}]} {lappend staleSide $eid}
        }
    }
    set staleSide [lsort -unique -integer $staleSide]
    if {[llength $staleSide]} {
        *createmark elems 1 {*}$staleSide
        *deletemark elems 1
        puts [list GLASSMESH_SIDE_STALE_CLEANUP COMP $compName ELEMENTS [llength $staleSide]]
    }
    *createmark elems 1 "by comp" $compName
    set orphanShell {}
    foreach eid [hm_getmark elems 1] {
        if {[hm_getvalue elems id=$eid dataname=config] ni {103 104}} {continue}
        if {![info exists keepSide($eid)]} {lappend orphanShell $eid}
    }
    if {[llength $orphanShell]} {
        *createmark elems 1 {*}$orphanShell
        *deletemark elems 1
        puts [list GLASSMESH_ORPHAN_SHELL_CLEANUP COMP $compName ELEMENTS [llength $orphanShell]]
    }
    catch {array unset ::Glassmesh::rebuiltSideElems($compName)}
    dict for {sid elems} $sideFaceMap {set ::Glassmesh::rebuiltSideElems($compName,$sid) $elems}
    puts [list GLASSMESH_SIDE_REBUILD COMP $compName OLD [llength $oldSide] NEW [llength $newSide]]
    if {[llength $oldBot] > 0} {
        *createmark elems 1 {*}$oldBot
        *deletemark elems 1
    }
    array set copySet {}
    foreach eid $copies {set copySet($eid) 1}
    foreach eid $top {set copySet($eid) 1}
    set staleBottom {}
    foreach sid $botSurfs {
        foreach eid [::Glassmesh::elemsOnSurf $sid] {
            if {[info exists copySet($eid)]} {continue}
            if {![catch {hm_getvalue elems id=$eid dataname=config}]} {lappend staleBottom $eid}
        }
    }
    set staleBottom [lsort -unique -integer $staleBottom]
    if {[llength $staleBottom]} {
        *createmark elems 1 {*}$staleBottom
        *deletemark elems 1
        puts [list GLASSMESH_BOTTOM_STALE_CLEANUP COMP $compName ELEMENTS [llength $staleBottom]]
    }
    *createmark elems 1 "by comp" $compName
    set allConn [::Glassmesh::bandConnectivity [hm_getmark elems 1]]
    foreach sid $botSurfs {
        *createmark elems 2 "by surface" $sid
        set es {}
        foreach eid [hm_getmark elems 2] {
            if {![info exists copySet($eid)]} {continue}
            if {[hm_getvalue elems id=$eid dataname=config] ni {103 104}} {continue}
            lappend es $eid
        }
        if {![llength $es]} {continue}
        set values [::Glassmesh::qualitySnapshot $es];set needsRepair 0
        dict for {e value} $values {if {$value<0} {set needsRepair 1;break}}
        if {$needsRepair} {puts [list GLASSMESH_BOTTOM_REPAIR_SKIPPED COMP $compName SURFACE $sid]}
    }
    ::Glassmesh::clearBottomBand $compName
    ::Glassmesh::Mapping::updateCopies $compName $copyMap
    set orderedCopies {}
    foreach eid $top {lappend orderedCopies [dict get $copyMap $eid]]}
    set copies $orderedCopies
    set ::Glassmesh::shellSetGroups($compName) $setGroups
    set ::Glassmesh::pairTopElems($compName) $top
    set ::Glassmesh::pairBotElems($compName) $copies
    set ::Glassmesh::pairAlignNodes($compName) [concat $tnodes $bnodes]
    if {$::Glassmesh::debug} {
        puts "\[dbg\] 完整壳配对: 上[llength $top] 下[llength $copies],参考节点=$tnodes/$bnodes"
    }
    return [list $top $copies]
}

proc ::Glassmesh::meshComponents {elems} {
 array set parent {}
 foreach e $elems {
  set ns [hm_getvalue elems id=$e dataname=nodes]
  foreach n $ns {if {![info exists parent($n)]} {set parent($n) $n}}
  set root [lindex $ns 0];while {$parent($root)!=$root} {set root $parent($root)}
  foreach n [lrange $ns 1 end] {set r $n;while {$parent($r)!=$r} {set r $parent($r)};if {$r!=$root} {set parent($r) $root}}
 }
 set groups {}
 foreach e $elems {
  set n [lindex [hm_getvalue elems id=$e dataname=nodes] 0]
  set r $n;while {$parent($r)!=$r} {set r $parent($r)}
  dict lappend groups $r $e
 }
 return [dict values $groups]
}
proc ::Glassmesh::meshComponentCount {elems} {return [llength [::Glassmesh::meshComponents $elems]]}

# 入口：上下面壳网格之间拉伸实体网格 (*linearsolids)
proc ::Glassmesh::meshGlassSolids {} {
    if {[llength $::Glassmesh::selectCompList]==0} {
        error "未选择玻璃部件，请先点 挑选玻璃组件"
    }
    ::Glassmesh::resumeGlassSurfaceState
    foreach compName $::Glassmesh::selectCompList {
        if {![info exists ::Glassmesh::faceSurfsTop($compName)]
            || ![info exists ::Glassmesh::faceSurfsBottom($compName)]
            || ![info exists ::Glassmesh::cornerSurfs($compName)]} {
            error "玻璃 $compName 未识别上/下面，请先点 增加硬点"
        }

        lassign [::Glassmesh::solidShellSurfs $compName] topSurfs botSurfs sPure

        # 缝合整个组件的面网格:各面单独划出来的网格在共享边界上是重复节点,
        # 不合并 *linearsolids 拿到的是断开的壳
        *createmark elems 1 "by comp" $compName
        set allElems [hm_getmark elems 1]
        if {[llength $allElems] > 0} {
            *createmark elements 1 {*}$allElems
            catch {*equivalence elements 1 0.001 1 2 0}
        }

        # 按几何面取壳单元,必须去重:同一单元可能被多张面的 "by surface" 同时返回,
        # mark 里有重复会让 *linearsolids 静默失败
        set topElems [::Glassmesh::shellElems $compName $topSurfs]
        set botElems [::Glassmesh::shellElems $compName $botSurfs]
        if {$::Glassmesh::debug} {
            puts "\[dbg\] 上壳单元=[llength $topElems] 下壳单元=[llength $botElems] 层数=$::Glassmesh::thickLayers"
        }
        if {[llength $topElems]==0 || [llength $botElems]==0} {
            error "玻璃 $compName 上下面网格分组失败(先增加硬点+划面网格)"
        }

        # 完整上壳复制并投影后用缓存ID,不再重新按几何面查(投影边界关联可能变化)。
        # 再缝合两套壳会分别合并不同节点,必须保留复制时的一一对应拓扑。
        if {[info exists ::Glassmesh::manualPairReady($compName)] && $::Glassmesh::manualPairReady($compName)} {
            set topElems $::Glassmesh::pairTopElems($compName)
            set botElems $::Glassmesh::pairBotElems($compName)
            puts [list GLASSMESH_MANUAL_SHELL_REUSE COMP $compName TOP [llength $topElems] BOTTOM [llength $botElems]]
        } elseif {[info exists ::Glassmesh::fragmentedCorner] && $::Glassmesh::fragmentedCorner && [info exists ::Glassmesh::pairTopElems($compName)]} {
            set topElems $::Glassmesh::pairTopElems($compName)
            set botElems $::Glassmesh::pairBotElems($compName)
        } else {
            lassign [::Glassmesh::pairSolidShells $compName $topSurfs $botSurfs] topElems botElems
        }
        puts [list GLASSMESH_SHELL_CONNECTIVITY COMP $compName TOP [llength $topElems] TOP_COMPONENTS [::Glassmesh::meshComponentCount $topElems] BOTTOM [llength $botElems] BOTTOM_COMPONENTS [::Glassmesh::meshComponentCount $botElems]]
        *createmark elems 3 "all"
        set beforeAll [llength [hm_getmark elems 3]]
        lassign $::Glassmesh::pairAlignNodes($compName) t1 t2 t3 b1 b2 b3

        # 当前 collector 指向【原玻璃组件】→ 实体单元落在那里
        # (几何在 tempcomp,但实体网格要放进原玻璃组件;不设的话会落到别的 component)
        set solidTargetComp [::Glassmesh::origOf $compName]
        *currentcollector components $solidTargetComp

        # 拉伸实体网格；封闭切割环可能把上壳分成多个连通分量，分别拉伸。
        set topComps [::Glassmesh::meshComponents $topElems]
        set botComps [::Glassmesh::meshComponents $botElems]
        if {[llength $topComps]!=[llength $botComps]} {error "玻璃 $compName 上下壳连通分量数不一致"}
        set expected 0
        if {[llength $topComps]==1} {
            *createmark elems 1 {*}$topElems
            *createmark elems 2 {*}$botElems
            if {[catch {*linearsolids 1 2 $t1 $t2 $t3 $b1 $b2 $b3 $::Glassmesh::thickLayers 0 0} lerr]} {error "玻璃 $compName 实体网格拉伸失败: $lerr"}
            set expected [expr {[llength $topElems]*$::Glassmesh::thickLayers}]
        } else {
            set usedBot {}
            set compIndex 0
            foreach topComp $topComps {
                set tc [list 0 0 0];set tn 0
                foreach e $topComp {foreach n [hm_getvalue elems id=$e dataname=nodes] {lassign [hm_getvalue nodes id=$n dataname=coordinates] x y z;set tc [list [expr {[lindex $tc 0]+$x}] [expr {[lindex $tc 1]+$y}] [expr {[lindex $tc 2]+$z}]];incr tn}}
                set tc [list [expr {[lindex $tc 0]/$tn}] [expr {[lindex $tc 1]/$tn}] [expr {[lindex $tc 2]/$tn}]]
                set best Inf;set botIndex -1;set botComp {}
                for {set bi 0} {$bi<[llength $botComps]} {incr bi} {
                    if {[dict exists $usedBot $bi] || [llength [lindex $botComps $bi]]!=[llength $topComp]} {continue}
                    set bc [list 0 0 0];set bn 0
                    foreach e [lindex $botComps $bi] {foreach n [hm_getvalue elems id=$e dataname=nodes] {lassign [hm_getvalue nodes id=$n dataname=coordinates] x y z;set bc [list [expr {[lindex $bc 0]+$x}] [expr {[lindex $bc 1]+$y}] [expr {[lindex $bc 2]+$z}]];incr bn}}
                    set bc [list [expr {[lindex $bc 0]/$bn}] [expr {[lindex $bc 1]/$bn}] [expr {[lindex $bc 2]/$bn}]]
                    set d [expr {([lindex $tc 0]-[lindex $bc 0])**2+([lindex $tc 1]-[lindex $bc 1])**2}]
                    if {$d<$best} {set best $d;set botIndex $bi;set botComp [lindex $botComps $bi]}
                }
                if {$botIndex<0} {error "玻璃 $compName 找不到对应下壳连通分量"}
                dict set usedBot $botIndex 1
                set bottomNodes {}
                foreach e $botComp {foreach n [hm_getvalue elems id=$e dataname=nodes] {dict set bottomNodes $n 1}}
                set ct1 [lindex [hm_getvalue elems id=[lindex $topComp 0] dataname=nodes] 0]
                set ct2 [lindex [hm_getvalue elems id=[lindex $topComp 0] dataname=nodes] 1]
                set ct3 [lindex [hm_getvalue elems id=[lindex $topComp 0] dataname=nodes] 2]
                set cb {}
                foreach cn [list $ct1 $ct2 $ct3] {
                    lassign [hm_getvalue nodes id=$cn dataname=coordinates] x y z;set best Inf;set chosen {}
                    foreach bn [dict keys $bottomNodes] {lassign [hm_getvalue nodes id=$bn dataname=coordinates] bx by bz;set d [expr {($x-$bx)**2+($y-$by)**2}];if {$d<$best} {set best $d;set chosen $bn}}
                    lappend cb $chosen
                }
                lassign $cb cb1 cb2 cb3
                *createmark elems 1 {*}$topComp
                *createmark elems 2 {*}$botComp
                if {[catch {*linearsolids 1 2 $ct1 $ct2 $ct3 $cb1 $cb2 $cb3 $::Glassmesh::thickLayers 0 0} lerr]} {error "玻璃 $compName 分量$compIndex实体网格拉伸失败: $lerr"}
                incr expected [expr {[llength $topComp]*$::Glassmesh::thickLayers}]
                incr compIndex
            }
        }
        *createmark elems 3 "all"
        set afterAll [llength [hm_getmark elems 3]]
        if {$afterAll - $beforeAll != $expected} {
            error "玻璃 $compName 实体网格数量不符: 新增[expr {$afterAll-$beforeAll}]个,预期${expected}个"
        }
        # 验收实际体单元,不再把linearsolids无报错等同于质量通过。
        *createmark elems 1 "by comp" $solidTargetComp
        set volumeElems [hm_getmark elems 1]
        *createmark elems 1 {*}$volumeElems
        set volumeValues [hm_getelemcheckvalues 1 3 jacobian]
        set report [::Glassmesh::Mapping::qualityReport $volumeElems $volumeValues $::Glassmesh::jacobian]
        set bad [dict get $report below_threshold]
        set invalid [dict get $report nonpositive]
        set minJac [dict get $report minimum]
        if {$invalid > 0 || $bad > 0} {
            puts [list GLASSMESH_VOLUME_QUALITY_WARNING COMP $compName NONPOSITIVE $invalid MIN_JACOBIAN $minJac BELOW_THRESHOLD $bad]
        }
        puts "玻璃 $solidTargetComp 实体网格生成${expected}个六面体,厚度$::Glassmesh::thickLayers 层; 最小Jacobian=$minJac,低于$::Glassmesh::jacobian 的有${bad}个"
        if {$::Glassmesh::debug} {
            puts "\[dbg\] 实体单元新增=[expr {$afterAll-$beforeAll}] (预期≈[expr {[llength $topElems]*$::Glassmesh::thickLayers}])"
        }
    }
}

# 实体失败时保留tempcomp,不进入建集合/移壳/删工作区;同时恢复面板消息状态。
proc ::Glassmesh::finishGlassMesh {} {
    if {[llength $::Glassmesh::selectCompList]==0} {
        error "未选择玻璃部件，请先点 挑选玻璃组件"
    }
    foreach c $::Glassmesh::selectCompList {
        ::Glassmesh::requirePhase $c {hardpoints surface} "实体网格划分"
        if {[::Glassmesh::phaseOf $c] ne "surface"} {
            ::Glassmesh::manualSurfaceComplete $c 1
        }
    }
    set rc [catch {
        ::Glassmesh::meshGlassSolids
        ::Glassmesh::buildGlassSets 0
        ::Glassmesh::buildCoatSets
        if {[info exists ::Glassmesh::auditCheckpoint] && $::Glassmesh::auditCheckpoint ne {}} {*writefile $::Glassmesh::auditCheckpoint 1}
        foreach work $::Glassmesh::selectCompList {::Glassmesh::Mapping::finalAudit [::Glassmesh::origOf $work] $work}
        ::SecondarySplit::cleanupGeneratedLines
        ::Glassmesh::deleteTempComp
        *nodecleartempmark
    } msg opts]
    *setoption block_messages=0
    hm_usermessage ""
    if {$rc} { return -options $opts $msg }
}

# 入口：建 EDGE / SURFACE 两个 set + 2D 单元组件(放全部面网格)
#   TP-LENS_EDGE-MOS    = 除四角区域外的侧面网格(含上/下倒角面)
#   TP-LENS_SURFACE-MOS = 除四角区域外的上、下表面网格
#   TP-LENS-M-{材料}    = 新建组件,放全部面网格(上下 + 侧,含四角);移完后与原玻璃组件做
#                         equivalence(容差0.01)检查涂层与本体实体网格的耦合性
#   set / 2D 组件名一律由「材料」参数派生(见 setName/coatCompName);几何遍历用工作组件 compName(tempcomp)。
# 四角区域侧面判定:侧面里 isCurvedSurf=1 的(法线水平方位在面内扫过 90°)。
#   沿直边的侧面/倒角面法线水平方位恒定 → isCurvedSurf=0,不会被误判(cornerRoundSideSurfs 同一判据)。
proc ::Glassmesh::buildCoatSets {} {
    if {[llength $::Glassmesh::selectCompList]==0} {
        Message "未选择玻璃部件，请先点 挑选玻璃组件"
        return
    }
    foreach compName $::Glassmesh::selectCompList {
        set origName [::Glassmesh::origOf $compName]
        if {![info exists ::Glassmesh::sideSurfs($compName)]
            || ![info exists ::Glassmesh::faceSurfsTop($compName)]
            || ![info exists ::Glassmesh::faceSurfsBottom($compName)]} {
            Message "玻璃 $compName 未分类，请先点 增加硬点"
            continue
        }

        # ---- ① 侧面拆成 四角区域 / 非四角区域 ----
        set sideCorner {}; set sideStraight {}
        foreach sid $::Glassmesh::sideSurfs($compName) {
            set curved 0; catch {set curved [::Glassmesh::isCurvedSurf $sid]}
            if {$curved} { lappend sideCorner $sid } else { lappend sideStraight $sid }
        }

        # ---- ② EDGE set = 非四角侧面(含上/下倒角)的网格 ----
        set edgeElems {}
        catch {unset eSeen}; array set eSeen {}
        foreach sid $sideStraight {
            foreach e [::Glassmesh::elemsOnSurf $sid] {
                if {[info exists eSeen($e)]} { continue }
                set eSeen($e) 1; lappend edgeElems $e
            }
        }
        if {[info exists ::Glassmesh::shellSetGroups($compName)]} {
            ::Glassmesh::verifyShellSetGroups $compName $::Glassmesh::shellSetGroups($compName)
            set edgeElems [dict get $::Glassmesh::shellSetGroups($compName) EDGE]
        }
        ::Glassmesh::putElemsToSet [::Glassmesh::setName EDGE] $edgeElems

        # ---- ③ SURFACE set = 非四角的上、下表面网格 ----
        # faceSurfsTop/Bottom 建立时已剔除四角面(findGlassFaceSurfs 去 cornerFlat),直接用
        set surfElems {}
        catch {unset sSeen}; array set sSeen {}
        foreach sid [concat $::Glassmesh::faceSurfsTop($compName) \
                            $::Glassmesh::faceSurfsBottom($compName)] {
            foreach e [::Glassmesh::elemsOnSurf $sid] {
                if {[info exists sSeen($e)]} { continue }
                set sSeen($e) 1; lappend surfElems $e
            }
        }
        if {[info exists ::Glassmesh::shellSetGroups($compName)]} {set surfElems [dict get $::Glassmesh::shellSetGroups($compName) SURFACE]}
        ::Glassmesh::putElemsToSet [::Glassmesh::setName SURFACE] $surfElems

        # ---- ④ 2D 单元组件 TP-LENS-M-{材料} = 全部面网格(上下 + 侧,含四角) ----
        # 面网格只存在于外壳面上(内部切割面没划),所以"组件全部面上的单元"就是全部面网格。
        set coatElems {}
        catch {unset cSeen}; array set cSeen {}
        set allSurfs {}
        set seenSurf {}
        *createmark solids 3 "by comp" $compName
        foreach b [hm_getmark solids 3] {
            *createmark surfaces 3 "by solids" $b
            foreach sid [hm_getmark surfaces 3] {
                if {[lsearch -exact $seenSurf $sid] >= 0} { continue }
                lappend seenSurf $sid; lappend allSurfs $sid
            }
        }
        foreach sid $allSurfs {
            foreach e [::Glassmesh::elemsOnSurf $sid] {
                if {[info exists cSeen($e)]} { continue }
                set cSeen($e) 1; lappend coatElems $e
            }
        }
        # 完整下壳投影后少量边界单元可能失去面关联,它们仍是有效涂层壳。
        # 工作组件只有外壳网格,按组件补收,避免deleteTempComp把这批单元删掉。
        *createmark elems 1 "by comp" $compName
        foreach e [hm_getmark elems 1] {
            if {[info exists cSeen($e)]} { continue }
            set config [hm_getvalue elems id=$e dataname=config]
            if {$config == 103 || $config == 104} { set cSeen($e) 1; lappend coatElems $e }
        }
        if {[info exists ::Glassmesh::shellSetGroups($compName)]} {
            set coatElems {}
            foreach label [dict keys $::Glassmesh::shellSetGroups($compName)] {lappend coatElems {*}[dict get $::Glassmesh::shellSetGroups($compName) $label]}
            set coatElems [lsort -unique -integer $coatElems]
        }
        set coatName [::Glassmesh::coatCompName]
        if {[llength $coatElems] > 0} {
            # 组件不存在才新建(重复 name 会建不出来)
            set exists 0
            if {![catch {set cid [hm_getvalue comps name="$coatName" dataname=id]}]} {
                if {[string is integer -strict [lindex $cid 0]] && [lindex $cid 0] > 0} { set exists 1 }
            }
            if {!$exists} { *createentity comps includeid=0 name="$coatName" }
            *createmark elements 1 {*}$coatElems
            # 移动失败必须中断:单元残留在 tempcomp 会被 deleteTempComp 一并删掉,涂层网格无声丢失
            if {[catch {*movemark elements 1 "$coatName"} merr]} {
                error "玻璃 $origName 面网格移入 $coatName 失败: $merr"
            }

            # 检查 2D 组件面网格 与 原玻璃组件实体网格 的耦合性(重复节点缝合)
            set glassId -1; set coatId -1
            catch {set glassId [lindex [hm_getvalue comps name="$origName" dataname=id] 0]}
            catch {set coatId  [lindex [hm_getvalue comps name="$coatName" dataname=id] 0]}
            if {[string is integer -strict $glassId] && $glassId > 0
                && [string is integer -strict $coatId] && $coatId > 0} {
                *createmark elements 1 "by comp" $glassId $coatId
                catch {*equivalence elements 1 0.01 1 2 0}
            }
        }

        if {$::Glassmesh::debug} {
            puts "\[COAT\] $origName: 侧面 非四角[llength $sideStraight]/四角[llength $sideCorner]  EDGE=[llength $edgeElems] SURFACE=[llength $surfElems] COAT=[llength $coatElems]"
        }
    }
}

# 复制壳尚未投影时按独立节点的坐标足迹建立单元对应,不依赖ID生成顺序。
proc ::Glassmesh::copiedShellElementMap {source copies coordinates} {
    set index {}; set result {}; set used {}
    foreach eid [dict keys $copies] {
        set keys {}
        foreach nid [dict get $copies $eid] {lappend keys [format "%.8f,%.8f,%.8f" {*}[dict get $coordinates $nid]]}
        set key [lsort $keys]
        if {[dict exists $index $key]} {error "复制壳存在重复单元足迹,停止集合分配"}
        dict set index $key $eid
    }
    foreach eid [dict keys $source] {
        set keys {}
        foreach nid [dict get $source $eid] {lappend keys [format "%.8f,%.8f,%.8f" {*}[dict get $coordinates $nid]]}
        set key [lsort $keys]
        if {![dict exists $index $key]} {error "上壳单元$eid缺少唯一复制对应"}
        set copy [dict get $index $key]
        if {$copy==$eid || [dict exists $used $copy]} {error "上下壳单元对应不独立或重复"}
        dict set used $copy 1; dict set result $eid $copy
    }
    if {[dict size $result]!=[dict size $copies]} {error "上下壳单元对应数量不符"}
    return $result
}

# 失去CAD关联的外侧过渡排从共边纯侧面继承E/EDGE标签。
proc ::Glassmesh::completeShellSetLabels {elements labels sideElements sideLabels} {
    set edges {}
    foreach eid [dict keys $sideElements] {
        if {![dict exists $sideLabels $eid]} {error "侧面单元$eid缺少集合标签"}
        set nodes [dict get $sideElements $eid]; set n [llength $nodes]
        for {set i 0} {$i<$n} {incr i} {
            set edge [lsort -integer [list [lindex $nodes $i] [lindex $nodes [expr {($i+1)%$n}]]]]
            dict lappend edges $edge [dict get $sideLabels $eid]
        }
    }
    foreach eid [dict keys $elements] {
        if {[dict exists $labels $eid]} {continue}
        set choices {}; set nodes [dict get $elements $eid]; set n [llength $nodes]
        for {set i 0} {$i<$n} {incr i} {
            set edge [lsort -integer [list [lindex $nodes $i] [lindex $nodes [expr {($i+1)%$n}]]]]
            if {[dict exists $edges $edge]} {lappend choices {*}[dict get $edges $edge]}
        }
        set choices [lsort -unique $choices]
        if {[llength $choices]!=1} {
            # 边界歧义:单元同时邻接多个集合标签的侧面(角部结构让角平面直接连多组侧面)。
            # 不中断流程,按确定性的优先级取舍:
            #   ① 含 EDGE 且还有其它 → 取 EDGE(非四角侧面的公共标签,最保守);
            #   ② 否则取邻接数量最多的标签(并列取字典序最小,保证可复现)。
            if {[llength $choices]==0} {
                # 纯上壳内部单元:不和任何侧面共边。它本身就是上表面内部,归 SURFACE。
                dict set labels $eid SURFACE
                continue
            }
            set pick ""
            if {[lsearch -exact $choices EDGE] >= 0 && [llength $choices] > 1} {
                set pick EDGE
            } else {
                array unset cntOf; array set cntOf {}
                foreach c $choices { incr cntOf($c) }
                set bestN -1
                foreach c [lsort $choices] {
                    if {$cntOf($c) > $bestN} { set bestN $cntOf($c); set pick $c }
                }
            }
            dict set labels $eid $pick
            continue
        }
        dict set labels $eid [lindex $choices 0]
    }
    return $labels
}

proc ::Glassmesh::pairedShellSetGroups {labels copyMap sideLabels} {
    set groups {}; set seen {}
    foreach key {BLF BLB BLE BRF BRB BRE TLF TLB TLE TRF TRB TRE EDGE SURFACE} {dict set groups $key {}}
    foreach eid [dict keys $labels] {
        set label [dict get $labels $eid]
        if {![dict exists $groups $label] || ![dict exists $copyMap $eid]} {error "上壳集合标签或复制对应缺失"}
        set copy [dict get $copyMap $eid]; set bottom $label
        if {[string match ??F $label]} {set bottom "[string range $label 0 1]B"}
        foreach id [list $eid $copy] tag [list $label $bottom] {
            if {[dict exists $seen $id]} {error "单元$id重复归入集合"}
            dict set seen $id 1; dict lappend groups $tag $id
        }
    }
    foreach eid [dict keys $sideLabels] {
        set label [dict get $sideLabels $eid]
        if {![dict exists $groups $label] || [dict exists $seen $eid]} {error "侧面集合标签错误或单元重复"}
        dict set seen $eid 1; dict lappend groups $label $eid
    }
    return $groups
}

proc ::Glassmesh::setShellLabel {labels elems allowed label} {
    foreach eid $elems {
        if {![dict exists $allowed $eid]} {continue}
        if {[dict exists $labels $eid] && [dict get $labels $eid] ne $label} {error "单元$eid同时属于不同集合区域"}
        dict set labels $eid $label
    }
    return $labels
}

# 上壳功能区由原几何定义,未关联边缘排按侧面共边补齐;下壳严格继承复制对应。
proc ::Glassmesh::coatShellSetGroups {compName top copyMap pureSides {rebuiltSideLabels {}}} {
    set allowed [::Glassmesh::bandConnectivity $top]; set labels {}; set sideLabels {}; set footprints {}
    if {[dict size $rebuiltSideLabels]} {
        set sideLabels $rebuiltSideLabels
        set sideElems [dict keys $sideLabels]
    } else {
        set sideElems [::Glassmesh::shellElems $compName $pureSides]
        foreach eid $sideElems {dict set sideLabels $eid EDGE}
    }
    set codes {BL BR TL TR}; set cc $::Glassmesh::cornerClass($compName)
    for {set ci 0} {$ci<4} {incr ci} {
        lassign [lindex $cc $ci] pT eT pB eB
        lassign [::Glassmesh::transFilletFaces $pT $eT] transT filletT
        set code [lindex $codes $ci]
        set labels [::Glassmesh::setShellLabel $labels [::Glassmesh::shellElems $compName [list $pT $transT]] $allowed ${code}F]
        set labels [::Glassmesh::setShellLabel $labels [::Glassmesh::shellElems $compName [list $filletT]] $allowed ${code}E]
        # 角部 XY 足迹:优先用上下边缘弧面(eT+eB)的包围盒;
        # 没有边缘弧面的模型(如 ADS-CG,角部只有平面 pT/pB)会得到空盒(±1e300),
        # 此时退回到用角平面 pT/pB 的包围盒,否则归角永远落空。
        set xmin 1e300; set ymin 1e300; set xmax -1e300; set ymax -1e300
        foreach sid [concat $eT $eB] {
            if {![string is integer -strict $sid] || $sid <= 0} { continue }
            set box [::Glassmesh::surfaceBounds $sid]
            set xmin [expr {min($xmin,[lindex $box 0])}]; set ymin [expr {min($ymin,[lindex $box 1])}]
            set xmax [expr {max($xmax,[lindex $box 3])}]; set ymax [expr {max($ymax,[lindex $box 4])}]
        }
        if {$xmin > $xmax} {
            # eT/eB 为空 → 用角平面兜底
            foreach sid [list $pT $pB] {
                if {![string is integer -strict $sid] || $sid <= 0} { continue }
                set box [::Glassmesh::surfaceBounds $sid]
                set xmin [expr {min($xmin,[lindex $box 0])}]; set ymin [expr {min($ymin,[lindex $box 1])}]
                set xmax [expr {max($xmax,[lindex $box 3])}]; set ymax [expr {max($ymax,[lindex $box 4])}]
            }
        }
        lappend footprints [list $xmin $ymin $xmax $ymax]
    }
    if {![dict size $rebuiltSideLabels]} {
        foreach sid [::Glassmesh::cornerRoundSideSurfs $compName] {
            if {$sid ni $pureSides} {continue}
            set box [::Glassmesh::surfaceBounds $sid]
            set x [expr {([lindex $box 0]+[lindex $box 3])/2.0}]; set y [expr {([lindex $box 1]+[lindex $box 4])/2.0}]
            set hits {}
            for {set ci 0} {$ci<4} {incr ci} {
                lassign [lindex $footprints $ci] xmin ymin xmax ymax
                if {$x>=$xmin && $x<=$xmax && $y>=$ymin && $y<=$ymax} {lappend hits $ci}
            }
            if {[llength $hits]!=1} {error "圆角侧面$sid无法唯一归角,停止集合分配"}
            set code [lindex $codes [lindex $hits 0]]
            foreach eid [::Glassmesh::shellElems $compName [list $sid]] {dict set sideLabels $eid ${code}E}
        }
    }
    set labels [::Glassmesh::setShellLabel $labels [::Glassmesh::shellElems $compName $::Glassmesh::faceSurfsTop($compName)] $allowed SURFACE]
    foreach sid $::Glassmesh::sideSurfs($compName) {
        if {[::Glassmesh::isCurvedSurf $sid]} {continue}
        set labels [::Glassmesh::setShellLabel $labels [::Glassmesh::shellElems $compName [list $sid]] $allowed EDGE]
    }
    set labels [::Glassmesh::completeShellSetLabels $allowed $labels [::Glassmesh::bandConnectivity $sideElems] $sideLabels]
    return [::Glassmesh::pairedShellSetGroups $labels $copyMap $sideLabels]
}

proc ::Glassmesh::verifyShellSetGroups {compName groups} {
    *createmark elems 1 "by comp" $compName
    set shells {}
    foreach eid [hm_getmark elems 1] {if {[hm_getvalue elems id=$eid dataname=config] in {103 104}} {dict set shells $eid 1}}
    set assigned {}
    foreach label [dict keys $groups] {
        foreach eid [dict get $groups $label] {
            if {![dict exists $shells $eid] || [dict exists $assigned $eid]} {error "集合$label含非本组件壳单元或重复单元$eid"}
            dict set assigned $eid 1
        }
    }
    if {[dict size $assigned]!=[dict size $shells]} {
        error "集合未完整覆盖工作壳: assigned=[dict size $assigned] actual=[dict size $shells]"
    }
}

# 新建(覆盖同名) ELSET 并放入单元
proc ::Glassmesh::prepareSetTemplate {} {
    # 卡类型由当前solver模板定义,不能仅传cardimage字符串后假定成功。
    set config [file join [file dirname $::Glassmesh::scriptDir] hypermesh.ini]
    if {![file exists $config]} {error "缺少Abaqus模板配置: $config"}
    set f [open $config r];fconfigure $f -encoding utf-8
    set path [string trim [gets $f]];close $f
    if {![file isfile $path]} {error "Abaqus模板不存在: $path"}
    *templatefileset $path
}

proc ::Glassmesh::putElemsToSet {setname elems} {
    ::Glassmesh::prepareSetTemplate
    # 循环删除所有同名旧 set：hm_getvalue 可能返回多值列表，旧守卫漏删导致重名建不出来(报错"0")
    set guard 0
    while {$guard < 100} {
        if {[catch {set oid [hm_getvalue sets name="$setname" dataname=id]}]} { break }
        set oid [lindex $oid 0]
        if {![string is integer -strict $oid] || $oid <= 0} { break }
        *createmark sets 1 $oid
        *deletemark sets 1
        incr guard
    }
    *createentity sets cardimage=ELSET includeid=0 name="$setname"
    set sid [lindex [hm_getvalue sets name="$setname" dataname=id] 0]
    set card [hm_getvalue sets id=$sid dataname=cardimage]
    if {$card ne "ELSET"} {error "Set $setname 创建卡类型=$card,应为ELSET"}
    if {[string is integer -strict $sid] && $sid > 0 && [llength $elems] > 0} {
        *setvalue sets id=$sid ids={elems {*}$elems}
    }
    set readback [hm_getvalue sets id=$sid dataname=ids]
    if {[lsort -integer $readback] ne [lsort -unique -integer $elems]} {error "Set $setname write/readback mismatch"}
    return $sid
}

# 入口：建立四角 12 个 ELSET (F/B/E × TL/TR/BL/BR)，名字 TP-LENS_{位置}-MOS
proc ::Glassmesh::buildGlassSets {{delPlate 1}} {
    if {[llength $::Glassmesh::selectCompList]==0} {
        Message "未选择玻璃部件，请先点 挑选玻璃组件"
        return
    }
    set codes {BL BR TL TR}
    foreach compName $::Glassmesh::selectCompList {
        # set 名由「材料」参数派生(setName);几何/网格仍按工作组件 compName 取
        if {![info exists ::Glassmesh::cornerClass($compName)]} {
            Message "玻璃 $compName 未识别四角面，请先点 增加硬点"
            continue
        }
        # 配对后的下壳标签来自对应上壳,不能再依赖投影后的CAD关联。
        if {[info exists ::Glassmesh::shellSetGroups($compName)]} {
            set groups $::Glassmesh::shellSetGroups($compName)
            ::Glassmesh::verifyShellSetGroups $compName $groups
            foreach code $codes {
                foreach kind {F B E} {::Glassmesh::putElemsToSet [::Glassmesh::setName ${code}${kind}] [dict get $groups ${code}${kind}]}
            }
            continue
        }
        set cc $::Glassmesh::cornerClass($compName)

        # ① 原始2D角网格 -> F/B set(立即建)，E的圆角部分先存；同时记录每角XY足迹
        set footprint {}
        array set filletByCorner {}
        for {set ci 0} {$ci < 4} {incr ci} {
            lassign [lindex $cc $ci] pT eT pB eB
            lassign [::Glassmesh::transFilletFaces $pT $eT] transT filletT
            lassign [::Glassmesh::transFilletFaces $pB $eB] transB filletB
            set code [lindex $codes $ci]

            set fE [concat [::Glassmesh::elemsOnSurf $pT] [::Glassmesh::elemsOnSurf $transT]]
            set bE [concat [::Glassmesh::elemsOnSurf $pB] [::Glassmesh::elemsOnSurf $transB]]
            set eFillet [concat [::Glassmesh::elemsOnSurf $filletT] [::Glassmesh::elemsOnSurf $filletB]]
            set filletByCorner($ci) $eFillet

            ::Glassmesh::putElemsToSet [::Glassmesh::setName "${code}F"] $fE
            ::Glassmesh::putElemsToSet [::Glassmesh::setName "${code}B"] $bE

            # 角足迹 = 上下边缘面(eT+eB)的 XY 包围盒
            set xmin 1e300; set ymin 1e300; set xmax -1e300; set ymax -1e300
            foreach sid [concat $eT $eB] {
                *createmark surfaces 2 $sid
                if {[catch {set sb [::Glassmesh::surfaceBounds $sid]}]} continue
                if {[lindex $sb 0] < $xmin} { set xmin [lindex $sb 0] }
                if {[lindex $sb 1] < $ymin} { set ymin [lindex $sb 1] }
                if {[lindex $sb 3] > $xmax} { set xmax [lindex $sb 3] }
                if {[lindex $sb 4] > $ymax} { set ymax [lindex $sb 4] }
            }
            lappend footprint [list $xmin $ymin $xmax $ymax]
        }

        # ①b 四角侧面壳(表面网格阶段已划)按足迹归到各角(供③用)
        array unset sideByCorner
        array set sideByCorner {}
        for {set ci 0} {$ci < 4} {incr ci} { set sideByCorner($ci) {} }
        foreach sid [::Glassmesh::cornerRoundSideSurfs $compName] {
            *createmark surfaces 2 $sid
            if {[catch {set sb [::Glassmesh::surfaceBounds $sid]}]} continue
            set scx [expr {([lindex $sb 0] + [lindex $sb 3]) / 2.0}]
            set scy [expr {([lindex $sb 1] + [lindex $sb 4]) / 2.0}]
            set hit -1
            for {set ci 0} {$ci < 4} {incr ci} {
                lassign [lindex $footprint $ci] xmin ymin xmax ymax
                if {$scx >= $xmin && $scx <= $xmax && $scy >= $ymin && $scy <= $ymax} { set hit $ci; break }
            }
            if {$hit < 0} continue
            foreach e [::Glassmesh::elemsOnSurf $sid] { lappend sideByCorner($hit) $e }
        }

        # ② 删除盖板平面2D网格(meshGlassFaces 创建时已记下,免去扫描整组件238k单元)
        #    delPlate=0 时保留表面网格(手动"实体网格划分"用,后面还要用到)
        if {$delPlate && [info exists ::Glassmesh::plateMeshElems($compName)]} {
            set toDel $::Glassmesh::plateMeshElems($compName)
            if {[llength $toDel] > 0} {
                catch {
                    *createmark elems 1 {*}$toDel
                    *deletemark elems 1
                }
            }
        }

        # ③ E set = 上下圆角弧面 + 四角侧面
        for {set ci 0} {$ci < 4} {incr ci} {
            set code [lindex $codes $ci]
            ::Glassmesh::putElemsToSet [::Glassmesh::setName "${code}E"] [concat $filletByCorner($ci) $sideByCorner($ci)]
        }
    }
}

# 入口：对已选中的玻璃部件做"识别下面硬点 + 切割"
# ============ 前置几何清理:抑制底面圆角带的侧面特征线 ============
# 细分/带特征线的玻璃底面圆角由大量小面拼成,九宫格切分找不到"弧↔直线"相切点(0/8)。
# 把底面圆角带(靠近上/下表面的薄带)相邻小面的竖向缝隙合并,使碎弧变成整条圆角弧。
# 判据:至少一侧是极短小面(<shortTol),另一侧若是长面必须是弧(长直边段不会被并入圆角)。
proc ::Glassmesh::_featBox {s} {
    if {[info exists ::Glassmesh::featBoxCache($s)]} { return $::Glassmesh::featBoxCache($s) }
    if {[catch {set bb [::Glassmesh::surfaceBounds $s]}]} { set bb {} }
    set ::Glassmesh::featBoxCache($s) $bb
    return $bb
}

proc ::Glassmesh::_featExt {s} {
    if {[info exists ::Glassmesh::featExtCache($s)]} { return $::Glassmesh::featExtCache($s) }
    set bb [::Glassmesh::_featBox $s]
    if {[llength $bb] < 6} {
        set v {1.0e9 0.0 0.0}
    } else {
        set dx [expr {[lindex $bb 3] - [lindex $bb 0]}]
        set dy [expr {[lindex $bb 4] - [lindex $bb 1]}]
        set dz [expr {[lindex $bb 5] - [lindex $bb 2]}]
        set zc [expr {([lindex $bb 5] + [lindex $bb 2]) / 2.0}]
        set v [list [expr {$dx > $dy ? $dx : $dy}] $dz $zc]
    }
    set ::Glassmesh::featExtCache($s) $v
    return $v
}

# 面"自身最低边"的长度与弧弦比(用于区分角部小面 与 长直边段)
proc ::Glassmesh::_featBotEdge {s ztol} {
    if {[info exists ::Glassmesh::featBotCache($s)]} { return $::Glassmesh::featBotCache($s) }
    set r {0.0 1.0}
    set bb [::Glassmesh::_featBox $s]
    if {[llength $bb] >= 6} {
        set zs [lindex $bb 2]
        if {![catch {set ee [hm_getsurfaceedges $s]}]} {
            foreach lid [lindex $ee 0] {
                lassign [hm_getlinestartpoint $lid] sx sy sz
                lassign [hm_getlineendpoint $lid] ex ey ez
                if {abs($sz - $zs) <= $ztol && abs($ez - $zs) <= $ztol} {
                    set alen 0; catch {set alen [hm_linelength $lid]}
                    set ch [expr {sqrt(($ex-$sx)*($ex-$sx) + ($ey-$sy)*($ey-$sy) + ($ez-$sz)*($ez-$sz))}]
                    set rat [expr {$ch > 1.0e-9 ? $alen/$ch : 1.0}]
                    set r [list $alen $rat]
                    break
                }
            }
        }
    }
    set ::Glassmesh::featBotCache($s) $r
    return $r
}

proc ::Glassmesh::suppressSideFeatureLines {compName} {
    *createmark solids 1 "by comp" $compName
    set sids [hm_getmark solids 1]
    if {[llength $sids] != 1} { return 0 }
    set solidid [lindex $sids 0]
    *createmark solids 1 $solidid
    if {[catch {set sbb [hm_getboundingbox solids 1 1 0 0]}]} { return 0 }
    set zmin [lindex $sbb 2]; set zmax [lindex $sbb 5]
    set T [expr {$zmax - $zmin}]
    if {$T <= 1.0e-9} { return 0 }
    set ztol [expr {$T * 0.03}]
    set dzMin [expr {$T * 0.08}]
    set zBotCut [expr {$zmin + $T * 0.30}]
    set zTopCut [expr {$zmax - $T * 0.30}]
    set shortTol 2.0
    set w [expr {[lindex $sbb 3] - [lindex $sbb 0]}]
    set h [expr {[lindex $sbb 4] - [lindex $sbb 1]}]
    set maxExtent [expr {(($w < $h) ? $w : $h) * 0.55}]
    set angTol 8.0
    array unset ::Glassmesh::featBoxCache; array set ::Glassmesh::featBoxCache {}
    array unset ::Glassmesh::featExtCache; array set ::Glassmesh::featExtCache {}
    array unset ::Glassmesh::featBotCache; array set ::Glassmesh::featBotCache {}
    array unset doneSeam; array set doneSeam {}
    set count 0
    set dzMaxA [expr {$T * 0.40}]
    set dzMaxB [expr {$T * 0.70}]

    foreach pass [list [list $dzMaxA 1] [list $dzMaxB 0]] {
        lassign $pass dzMax useBand
        *createmark surfaces 1 "by solids" $solidid
        set allsurfs [hm_getmark surfaces 1]
        array unset candSet; array set candSet {}
        set cands {}
        foreach s $allsurfs {
            lassign [::Glassmesh::_featExt $s] mx dz zc
            if {$mx > $maxExtent || $dz < $dzMin || $dz > $dzMax} { continue }
            if {$useBand && !($zc <= $zBotCut || $zc >= $zTopCut)} { continue }
            lassign [::Glassmesh::_featBotEdge $s $ztol] bl br
            if {$bl < $shortTol} { set candSet($s) 1; lappend cands $s }
        }
        array unset adj; array set adj {}
        foreach s $cands {
            *createmark lines 1 "by surface" $s
            foreach lid [hm_getmark lines 1] {
                foreach nb [hm_getsurfacesfromedge $lid] {
                    if {$nb != $s && [info exists candSet($nb)]} { lappend adj($s) $nb }
                }
            }
        }
        array unset visited; array set visited {}
        set comps {}
        foreach s $cands {
            if {[info exists visited($s)]} { continue }
            set stack [list $s]; set visited($s) 1; set comp {}
            while {[llength $stack]} {
                set cur [lindex $stack end]; set stack [lrange $stack 0 end-1]
                lappend comp $cur
                if {[info exists adj($cur)]} {
                    foreach nb $adj($cur) {
                        if {![info exists visited($nb)]} { set visited($nb) 1; lappend stack $nb }
                    }
                }
            }
            lappend comps $comp
        }
        if {$::Glassmesh::debug} { puts "\[dbg\] $compName 特征线: 候选面[llength $cands] 连通组[llength $comps]" }

        foreach comp $comps {
            if {[llength $comp] < 2} { continue }
            set cx0 1.0e18;set cy0 1.0e18;set cz0 1.0e18
            set cx1 -1.0e18;set cy1 -1.0e18;set cz1 -1.0e18
            foreach s $comp {
                set bb [::Glassmesh::_featBox $s]
                if {[llength $bb] < 6} { continue }
                set cx0 [expr {min($cx0,[lindex $bb 0])}];set cy0 [expr {min($cy0,[lindex $bb 1])}];set cz0 [expr {min($cz0,[lindex $bb 2])}]
                set cx1 [expr {max($cx1,[lindex $bb 3])}];set cy1 [expr {max($cy1,[lindex $bb 4])}];set cz1 [expr {max($cz1,[lindex $bb 5])}]
            }
            set ctol [expr {$T * 0.5}]
            set local {}
            foreach s $allsurfs {
                lassign [::Glassmesh::_featExt $s] mx dz zc
                if {$mx > $maxExtent || $dz < $dzMin || $dz > $dzMax} { continue }
                set bb [::Glassmesh::_featBox $s]
                if {[llength $bb] < 6} { continue }
                if {[lindex $bb 3] < $cx0-$ctol || [lindex $bb 0] > $cx1+$ctol
                    || [lindex $bb 4] < $cy0-$ctol || [lindex $bb 1] > $cy1+$ctol
                    || [lindex $bb 5] < $cz0-$ctol || [lindex $bb 2] > $cz1+$ctol} { continue }
                lappend local $s
            }
            array unset surfaceEdges;array set surfaceEdges {}
            foreach s $local { set surfaceEdges($s) [::Glassmesh::surfEdgeLines $s] }
            while {1} {
                array unset seenA;array set seenA {}
                set seen {}
                foreach s $local {
                    if {![info exists surfaceEdges($s)]} { continue }
                    foreach lid $surfaceEdges($s) {
                        if {![info exists seenA($lid)]} { set seenA($lid) 1;lappend seen $lid }
                    }
                }
                set target "";set tkey "";set ta "";set tb ""
                foreach lid $seen {
                    if {[catch {hm_getsurfacesfromedge $lid} twosurf]} { continue }
                    if {[llength $twosurf] != 2} { continue }
                    lassign $twosurf a b
                    lassign [::Glassmesh::_featExt $a] maxa dza zca
                    lassign [::Glassmesh::_featExt $b] maxb dzb zcb
                    if {$maxa > $maxExtent || $maxb > $maxExtent} { continue }
                    if {$dza < $dzMin || $dza > $dzMax || $dzb < $dzMin || $dzb > $dzMax} { continue }
                    if {$useBand && !((($zca <= $zBotCut) || ($zca >= $zTopCut)) && (($zcb <= $zBotCut) || ($zcb >= $zTopCut)))} { continue }
                    if {[catch {lassign [hm_getlinestartpoint $lid] sx sy sz}]} { continue }
                    if {[catch {lassign [hm_getlineendpoint $lid] ex ey ez}]} { continue }
                    set ldz [expr {abs($ez - $sz)}]
                    set llen 0;catch {set llen [hm_linelength $lid]}
                    if {$llen > 1.0e-9 && ($ldz / $llen) < 0.3} { continue }
                    lassign [::Glassmesh::_featBotEdge $a $ztol] La Ra
                    lassign [::Glassmesh::_featBotEdge $b $ztol] Lb Rb
                    if {!($La < $shortTol && $Lb < $shortTol)
                        && !($La < $shortTol && $Rb > 1.0001)
                        && !($Lb < $shortTol && $Ra > 1.0001)} { continue }
                    if {[catch {set pc [hm_getcoordinatesofpointsonline $lid [list 0.5]]}]} { continue }
                    lassign [lindex $pc 0] mx my mz
                    if {[catch {set ang [hm_getsurfacesurfaceangle $a $b $mx $my $mz]}]} { continue }
                    if {min(abs($ang),abs(180.0-$ang)) >= $angTol} { continue }
                    set key [format "%.3f,%.3f,%.3f" $mx $my $mz]
                    if {[info exists doneSeam($key)]} { continue }
                    set target $lid;set tkey $key;set ta $a;set tb $b;break
                }
                if {$target eq ""} { break }
                *edgesuppress $target
                set merged ""
                foreach s [list $ta $tb] {
                    if {![catch {hm_getareaofsurface surfs $s}]} { set merged $s;break }
                }
                array unset surfaceEdges($ta);array unset surfaceEdges($tb)
                if {$merged eq ""} {
                    *createmark surfaces 1 "by solids" $solidid
                    set local {}
                    foreach s [hm_getmark surfaces 1] {
                        set bb [::Glassmesh::_featBox $s]
                        if {[llength $bb] < 6} { continue }
                        if {[lindex $bb 3] < $cx0-$ctol || [lindex $bb 0] > $cx1+$ctol
                            || [lindex $bb 4] < $cy0-$ctol || [lindex $bb 1] > $cy1+$ctol
                            || [lindex $bb 5] < $cz0-$ctol || [lindex $bb 2] > $cz1+$ctol} { continue }
                        lappend local $s;set surfaceEdges($s) [::Glassmesh::surfEdgeLines $s]
                    }
                } else {
                    set surfaceEdges($merged) [::Glassmesh::surfEdgeLines $merged]
                    set next {}
                    foreach s $local { if {$s != $ta && $s != $tb} { lappend next $s } }
                    lappend next $merged
                    set local [lsort -unique -integer $next]
                    catch {unset ::Glassmesh::featBoxCache($merged)}
                    catch {unset ::Glassmesh::featExtCache($merged)}
                    catch {unset ::Glassmesh::featBotCache($merged)}
                }
                foreach s [list $ta $tb] {
                    catch {unset ::Glassmesh::featBoxCache($s)}
                    catch {unset ::Glassmesh::featExtCache($s)}
                    catch {unset ::Glassmesh::featBotCache($s)}
                }
                set doneSeam($tkey) 1
                incr count
                if {$count > 20000} { break }
            }
            if {$count > 20000} { break }
        }
        # Cached local edge lists handle the expensive fragmented topology.
        # A final full scan preserves the legacy convergence result.
        while {$count <= 20000} {
            *createmark surfaces 1 "by solids" $solidid
            array unset seenA; array set seenA {}
            set seen {}
            foreach s [hm_getmark surfaces 1] {
                foreach lid [::Glassmesh::surfEdgeLines $s] {
                    if {![info exists seenA($lid)]} { set seenA($lid) 1; lappend seen $lid }
                }
            }
            set target ""; set ta ""; set tb ""
            foreach lid $seen {
                if {[catch {hm_getsurfacesfromedge $lid} twosurf]} { continue }
                if {[llength $twosurf] != 2} { continue }
                lassign $twosurf a b
                lassign [::Glassmesh::_featExt $a] maxa dza zca
                lassign [::Glassmesh::_featExt $b] maxb dzb zcb
                if {$maxa > $maxExtent || $maxb > $maxExtent} { continue }
                if {$dza < $dzMin || $dza > $dzMax || $dzb < $dzMin || $dzb > $dzMax} { continue }
                if {$useBand && !((($zca <= $zBotCut) || ($zca >= $zTopCut)) && (($zcb <= $zBotCut) || ($zcb >= $zTopCut)))} { continue }
                if {[catch {lassign [hm_getlinestartpoint $lid] sx sy sz}]} { continue }
                if {[catch {lassign [hm_getlineendpoint $lid] ex ey ez}]} { continue }
                set ldz [expr {abs($ez - $sz)}]
                set llen 0; catch {set llen [hm_linelength $lid]}
                if {$llen > 1.0e-9 && ($ldz / $llen) < 0.3} { continue }
                lassign [::Glassmesh::_featBotEdge $a $ztol] La Ra
                lassign [::Glassmesh::_featBotEdge $b $ztol] Lb Rb
                if {!($La < $shortTol && $Lb < $shortTol)
                    && !($La < $shortTol && $Rb > 1.0001)
                    && !($Lb < $shortTol && $Ra > 1.0001)} { continue }
                if {[catch {set pc [hm_getcoordinatesofpointsonline $lid [list 0.5]]}]} { continue }
                lassign [lindex $pc 0] mx my mz
                if {[catch {set ang [hm_getsurfacesurfaceangle $a $b $mx $my $mz]}]} { continue }
                if {min(abs($ang),abs(180.0-$ang)) >= $angTol} { continue }
                set target $lid;set ta $a;set tb $b;break
            }
            if {$target eq ""} { break }
            *edgesuppress $target
            foreach s [list $ta $tb] {
                catch {unset ::Glassmesh::featBoxCache($s)}
                catch {unset ::Glassmesh::featExtCache($s)}
                catch {unset ::Glassmesh::featBotCache($s)}
            }
            incr count
        }
        if {$count > 20000} { break }
    }
    if {$::Glassmesh::debug} { puts "\[dbg\] $compName 前置抑制侧面特征线 共 $count 条" }
    return $count
}

proc ::Glassmesh::splitGlass {} {
    if {[llength $::Glassmesh::selectCompList]==0} {
        Message "未选择玻璃部件，请先点 挑选玻璃组件"
        return
    }
    # 切分前先把玻璃 solid 复制到工作组件 tempcomp,后续全部基于副本操作
    if {![::Glassmesh::prepareTempComp]} { return }
    foreach c $::Glassmesh::selectCompList {
        ::Glassmesh::requirePhase $c {none split seams} "切分九宫格"
    }
    foreach compName $::Glassmesh::selectCompList {
        *createmark solids 1 "by comp" $compName
        set solidList [hm_getmark solids 1]
        set solidCount [llength $solidList]
        if {$solidCount in {9 17}} { continue }
        if {$solidCount != 1} {
            error "玻璃 $compName 当前有${solidCount}个实体；请从未切分的原始单实体重新开始，避免继续多切"
        }
        set sid [lindex $solidList 0]
        ::Glassmesh::splitByBottomHardPoints $compName $sid
        *createmark solids 1 "by comp" $compName
        set resultCount [llength [hm_getmark solids 1]]
        if {$resultCount != 9} {
            # 底面圆角被细分/存在侧面特征线时四角切点识别不到;先抑制侧面特征线再重试。
            Message "检测到侧面细分特征线,正在批量清理后重试切分..."
            ::Glassmesh::suppressSideFeatureLines $compName
            *createmark solids 1 "by comp" $compName
            set retryList [hm_getmark solids 1]
            if {[llength $retryList] == 1} {
                ::Glassmesh::splitByBottomHardPoints $compName [lindex $retryList 0]
                *createmark solids 1 "by comp" $compName
                set resultCount [llength [hm_getmark solids 1]]
            }
        }
        if {$resultCount != 9} {
            error "玻璃 $compName 九宫格切分后有${resultCount}个实体，应为9个；停止后续处理"
        }
    }
    foreach c $::Glassmesh::selectCompList { ::Glassmesh::advancePhase $c split }
}

proc ::Glassmesh::partitionGlass {} {
    if {[llength $::Glassmesh::selectCompList]==1} {
        set c [lindex $::Glassmesh::selectCompList 0]
        if {[info exists ::Glassmesh::origComp($c)]} {
            *createmark solids 1 "by comp" $c
            if {[llength [hm_getmark solids 1]]==17} {return}
        }
    }
    ::Glassmesh::splitGlass
    ::Glassmesh::suppressGlassSeams
    ::Glassmesh::splitSecondaryRegions
}

proc ::Glassmesh::splitSecondaryRegions {} {
    # 二次切割算法已内嵌于本文件,无需外部模块。
    foreach comp $::Glassmesh::selectCompList {
        ::Glassmesh::requirePhase $comp {seams} "二次实体切割"
        *createmark solids 1 "by comp" $comp
        set ids [hm_getmark solids 1]
        if {[llength $ids]==17} {continue}
        if {[llength $ids]!=9} {error "二次切割前实体数应为9或17,实际[llength $ids]"}
        ::SecondarySplit::run $comp
        ::Glassmesh::Mapping::clear $comp
        # 切割改变几何ID,清旧分类,阶段仍为seams供原硬点入口使用。
        foreach arr $::Glassmesh::cacheArrays {
            if {$arr in {origComp bandPolicy phase}} {continue}
            catch {unset ::Glassmesh::${arr}($comp)}
        }
    }
}

proc ::Glassmesh::generateGlassMesh {} {
    ::Glassmesh::partitionGlass
    ::Glassmesh::addCornerHardPoints
    ::Glassmesh::meshGlassFaces
    ::Glassmesh::finishGlassMesh
}




# ================= 内嵌 Glassmesh_partition.tcl =================
# Isolated CAD-only secondary split. Requires Glassmesh helpers, never meshes/materials.
namespace eval ::SecondarySplit {}
variable ::SecondarySplit::generatedLines {}
# Analytical planar supporting-line / true-circle offset. Arc center is recovered
# from three actual CAD coordinates, never from the bounding box or arc chord.
proc ::SecondarySplit::offsetSegments {segments distance winding {recoverOnly 0}} {
 if {($distance<=0 && !($recoverOnly && $distance==0)) || abs($winding)!=1} {error "Invalid distance or winding"}
 set out {}
 foreach s $segments {
  if {[dict get $s kind] ni {line arc}} {error "Unsupported segment kind"}
  lassign [dict get $s a] ax ay az; lassign [dict get $s b] bx by bz
  if {[dict get $s kind] eq "line"} {
   set L [expr {hypot($bx-$ax,$by-$ay)}]
   if {$L<1e-8 || abs($az-$bz)>1e-5} {error "Degenerate or nonplanar line"}
   set nx [expr {-$winding*($by-$ay)/$L*$distance}]; set ny [expr {$winding*($bx-$ax)/$L*$distance}]
   dict set s a [list [expr {$ax+$nx}] [expr {$ay+$ny}] $az]
   dict set s b [list [expr {$bx+$nx}] [expr {$by+$ny}] $bz]
  } else {
   lassign [dict get $s m] mx my mz
   set u [expr {$mx-$ax}]; set v [expr {$my-$ay}]; set w [expr {$bx-$ax}]; set q [expr {$by-$ay}]
   set det [expr {2*($u*$q-$v*$w)}]
   if {abs($det)<1e-10} {error "Degenerate circular arc"}
   set cx [expr {$ax+(($u*$u+$v*$v)*$q-($w*$w+$q*$q)*$v)/$det}]
   set cy [expr {$ay+($u*($w*$w+$q*$q)-$w*($u*$u+$v*$v))/$det}]
   set R [expr {hypot($ax-$cx,$ay-$cy)}]
   set turn [expr {$det>0?1:-1}]; set r [expr {$R-$winding*$turn*$distance}]
   if {$r<=1e-5} {error "Inward circle radius collapses (R <= offset)"}
   if {abs($az-$bz)>1e-5 || abs($az-$mz)>1e-5} {error "Nonplanar arc"}
   foreach key {a m b} {
    lassign [dict get $s $key] x y z
    dict set s $key [list [expr {$cx+($x-$cx)*$r/$R}] [expr {$cy+($y-$cy)*$r/$R}] $z]
   }
   dict set s center [list $cx $cy $az]; dict set s radius $r
  }
  lappend out $s
 }
 return $out
}
# Exact offset of a CCW/CW closed polygon of REAL straight CAD edges.
# Adjacent translated supporting lines are intersected once: no double corner cut.
proc ::SecondarySplit::offsetPolygon {points distance} {
 set N [llength $points]; if {$N<3 || $distance<=0} {error "Invalid polygon offset"}
 # 九宫格把直边拆成共线小段;只去掉共线中间顶点,保留真实拐角。
 set reduced {}
 for {set i 0} {$i<$N} {incr i} {
  lassign [lindex $points [expr {($i+$N-1)%$N}]] ax ay az
  lassign [lindex $points $i] bx by bz
  lassign [lindex $points [expr {($i+1)%$N}]] cx cy cz
  set ux [expr {$bx-$ax}];set uy [expr {$by-$ay}];set vx [expr {$cx-$bx}];set vy [expr {$cy-$by}]
  if {abs($ux*$vy-$uy*$vx)>1e-8 || $ux*$vx+$uy*$vy<=0} {lappend reduced [lindex $points $i]}
 }
 set points $reduced;set N [llength $points]
 if {$N<3} {error "Degenerate offset outline"}
 set area 0
 for {set i 0} {$i<$N} {incr i} {
  lassign [lindex $points $i] x y z; lassign [lindex $points [expr {($i+1)%$N}]] xx yy zz
  set area [expr {$area+$x*$yy-$xx*$y}]
 }
 set sign [expr {$area>0?1.0:-1.0}]; set lines {}
 for {set i 0} {$i<$N} {incr i} {
  lassign [lindex $points $i] x y z; lassign [lindex $points [expr {($i+1)%$N}]] xx yy zz
  set dx [expr {$xx-$x}]; set dy [expr {$yy-$y}]; set L [expr {hypot($dx,$dy)}]
  if {$L<1e-10 || abs($zz-$z)>1e-6} {error "Degenerate or nonplanar edge"}
  lappend lines [list [expr {$x-$sign*$dy/$L*$distance}] [expr {$y+$sign*$dx/$L*$distance}] $dx $dy $z]
 }
 set out {}
 for {set i 0} {$i<$N} {incr i} {
  lassign [lindex $lines [expr {($i+$N-1)%$N}]] ax ay ux uy z
  lassign [lindex $lines $i] bx by vx vy zz
  set cross [expr {$ux*$vy-$uy*$vx}]
  if {abs($cross)<1e-10} {error "Collinear adjacent offset edges"}
  set t [expr {(($bx-$ax)*$vy-($by-$ay)*$vx)/$cross}]
  lappend out [list [expr {$ax+$t*$ux}] [expr {$ay+$t*$uy}] $z]
 }
 return $out
}
proc ::SecondarySplit::trueTransition {dz thickness normals} {
 if {$dz < $thickness*0.03 || [llength $normals]<2} {return 0}
 set lo 1.0; set hi 0.0
 foreach n $normals {
  lassign $n x y z
  set m [expr {sqrt($x*$x+$y*$y+$z*$z)}]
  if {$m<1e-12} continue
  set nz [expr {abs($z)/$m}]
  set lo [expr {min($lo,$nz)}]; set hi [expr {max($hi,$nz)}]
 }
 # Meridional rotation distinguishes vertical cylinder and planar chamfer.
 return [expr {$hi>0.98 && $lo<0.995 && $hi-$lo>0.005}]
}
proc ::SecondarySplit::normals {sid} {
 set ns {}
 foreach e [::Glassmesh::surfEdgeLines $sid] {
  foreach p [hm_getcoordinatesofpointsonline $e {0.1 0.25 0.5 0.75 0.9}] {
   lassign $p x y z
   set normal [hm_getsurfacenormalatcoordinate $sid $x $y $z]
   lappend ns [lrange $normal 3 5]
  }
 }
 return $ns
}
proc ::SecondarySplit::junctions {solid} {
 *createmark solids 1 $solid
 set bb [hm_getboundingbox solids 1 1 0 0]
 set T [expr {[lindex $bb 5]-[lindex $bb 2]}]; set z [lindex $bb 5]
 *createmark surfaces 1 "by solids" $solid
 set ss [hm_getmark surfaces 1]; set flats {}
 foreach s $ss {
  set b [::Glassmesh::surfaceBounds $s]
  if {[lindex $b 5]-[lindex $b 2]<0.02*$T && abs([lindex $b 5]-$z)<0.02*$T} {lappend flats $s}
 }
 set arcs {}; set chamfers {}; set evidence {}
 foreach f $flats {
  foreach l [::Glassmesh::surfEdgeLines $f] {
   foreach n [hm_getsurfacesfromedge $l] {
    if {$n ni $ss || $n in $flats} continue
    set b [::Glassmesh::surfaceBounds $n]
    if {abs([lindex $b 5]-$z)>0.02*$T} continue
    set ns [::SecondarySplit::normals $n]
    set dz [expr {[lindex $b 5]-[lindex $b 2]}]
    set p [lindex [hm_getcoordinatesofpointsonline $l {0.5}] 0]
    set angle [hm_getsurfacesurfaceangle $f $n {*}$p]
    set tangent [expr {min(abs($angle),abs(180.0-$angle))<5.0}]
    if {$tangent && [::SecondarySplit::trueTransition $dz $T $ns]} {
     lappend arcs $l; lappend evidence [list $f $l $n $dz $ns]
    } else {
     # A planar oblique upper chamfer, not a vertical partition seam.
     lassign [lindex $ns 0] nx ny nz
     if {abs($nz)>0.05 && abs($nz)<0.995 && [lindex $b 2]>[lindex $bb 2]+0.4*$T} {lappend chamfers $l}
    }
   }
  }
 }
 return [dict create arc [lsort -unique -integer $arcs] chamfer [lsort -unique -integer $chamfers] evidence $evidence]
}
# Freeze a source upper-plane boundary BEFORE nine-grid topology mutation.
# Polygon mode intentionally rejects actual curved CAD, never replaces arcs by chords.
proc ::SecondarySplit::freezePolygon {lineIds} {
 set segments {}; set z {}; set tol 1e-5
 foreach l $lineIds {
  set a [hm_getlinestartpoint $l]; set b [hm_getlineendpoint $l]
  lassign $a ax ay az; lassign $b bx by bz
  set chord [expr {sqrt(($ax-$bx)**2+($ay-$by)**2+($az-$bz)**2)}]
  if {abs([hm_linelength $l]-$chord)>$tol || abs($az-$bz)>$tol} {error "Polygon offset refuses curved or nonhorizontal source line $l"}
  lappend segments [list $a $b]
 }
 set first [lindex [lindex $segments 0] 0]; set cur [lindex [lindex $segments 0] 1]; set points [list $first]
 set remaining [lrange $segments 1 end]
 while {[llength $remaining]} {
  lappend points $cur; set hit -1; set next {}
  for {set i 0} {$i<[llength $remaining]} {incr i} {
   lassign [lindex $remaining $i] a b
   foreach p [list $a $b] q [list $b $a] {
    lassign $cur x y z; lassign $p xx yy zz
    if {hypot($x-$xx,$y-$yy)<$tol && abs($z-$zz)<$tol} {set hit $i; set next $q; break}
   }
   if {$hit>=0} break
  }
  if {$hit<0} {error "Source boundary is not a connected loop"}
  set remaining [lreplace $remaining $hit $hit]; set cur $next
 }
 lassign $cur x y z; lassign $first xx yy zz
 if {hypot($x-$xx,$y-$yy)>$tol || abs($z-$zz)>$tol} {error "Source boundary is open"}
 return $points
}
proc ::SecondarySplit::makeOffsetPolygon {points distance} {
 set shifted [::SecondarySplit::offsetPolygon $points $distance]
 set coords {}; foreach p $shifted {lappend coords {*}$p}
 *createdoublearray [llength $coords] {*}$coords
 *linecreatefromcoords 8 150 5 179 1 [llength $coords]
 *createmark lines 2 -1
 set lines [hm_getmark lines 2]
 if {![llength $lines]} {error "Native closed offset line not created"}
 puts [list SECONDARY_OFFSET_POLYGON DISTANCE $distance SOURCE $points OFFSET $shifted LINES $lines]
 lappend ::SecondarySplit::generatedLines {*}$lines
 return $lines
}
proc ::SecondarySplit::runNoArcPolygon {comp sourcePoints {distance 3.0}} {
 *createmark solids 1 "by comp" $comp; set blocks [hm_getmark solids 1]
 if {[llength $blocks]!=9} {error "No-arc fixture requires 9 solids"}
 set offsetLines [::SecondarySplit::makeOffsetPolygon $sourcePoints $distance]
 # Use the whole CLOSED inward loop, never independently extend corner edges.
 set cuts 0; set centers 0
 foreach b $blocks {
  set found [::SecondarySplit::junctions $b]
  if {[llength [dict get $found arc]]} {error "No-arc branch refuses true upper curvature"}
  *createmark solids 1 "by comp" $comp; set before [llength [hm_getmark solids 1]]
  *createmark solids 1 $b; *createmark lines 2 {*}$offsetLines; *createvector 1 0 0 1
  *body_split_with_swept_lines solids 1 2 1 0 1
  *createmark solids 1 "by comp" $comp; set after [llength [hm_getmark solids 1]]
  set delta [expr {$after-$before}]
  puts [list SECONDARY_OFFSET_CUT $b BEFORE $before AFTER $after]
  if {$delta==1} {incr cuts} elseif {$delta==0} {incr centers} else {error "Offset corner overcut: delta=$delta"}
 }
 puts [list SECONDARY_OFFSET_COUNTS CUTS $cuts CENTERS $centers FINAL $after]
 if {$cuts!=8 || $centers!=1 || $after!=17} {error "Offset 9->17 gate failed"}
 return [hm_getmark solids 1]
}
# Exact mixed loops are frozen from actual CAD, including circularity samples.
proc ::SecondarySplit::freezeMixed {lineIds {tolerance 0.00001}} {
 set remaining {}
 foreach l $lineIds {
  set a [hm_getlinestartpoint $l];set b [hm_getlineendpoint $l]
  set m [lindex [hm_getcoordinatesofpointsonline $l {0.5}] 0]
  lassign $a ax ay az;lassign $b bx by bz
  set kind line
  if {abs([hm_linelength $l]-hypot($bx-$ax,$by-$ay))>$tolerance} {set kind arc}
  lappend remaining [dict create kind $kind a $a m $m b $b source $l]
 }
 if {![llength $remaining]} {error "Empty source loop"}
 set ordered [list [lindex $remaining 0]];set remaining [lrange $remaining 1 end]
 while {[llength $remaining]} {
  set cur [dict get [lindex $ordered end] b];set hit -1
  for {set i 0} {$i<[llength $remaining]} {incr i} {
   set s [lindex $remaining $i]
   foreach key {a b} {
    if {[::SecondarySplit::pointGap $cur [dict get $s $key]]<$tolerance} {
     if {$key eq "b"} {set a [dict get $s a];dict set s a [dict get $s b];dict set s b $a}
     set hit $i;break
    }
   }
   if {$hit>=0} break
  }
  if {$hit<0} {error "Mixed CAD boundary disconnected"}
  lappend ordered $s;set remaining [lreplace $remaining $hit $hit]
 }
 if {[::SecondarySplit::pointGap [dict get [lindex $ordered end] b] [dict get [lindex $ordered 0] a]]>$tolerance} {error "Mixed CAD boundary open"}
 set area 0;set pts {}
 foreach s $ordered {lappend pts [dict get $s a] [dict get $s m]}
 for {set i 0} {$i<[llength $pts]} {incr i} {
  lassign [lindex $pts $i] x y z;lassign [lindex $pts [expr {($i+1)%[llength $pts]}]] xx yy zz
  set area [expr {$area+$x*$yy-$xx*$y}]
 }
 set winding [expr {$area>0?1:-1}]
 # Recover circles, then certify all sampled coordinates and native arc length.
 set recovered [::SecondarySplit::offsetSegments $ordered 0 $winding 1]
 foreach s $recovered {
  set l [dict get $s source]
  foreach p [hm_getcoordinatesofpointsonline $l {0 0.1 0.25 0.5 0.75 0.9 1}] {
   lassign $p x y z;lassign [dict get $s a] ax ay az
   if {abs($z-$az)>$tolerance} {error "Nonhorizontal CAD source"}
   if {[dict get $s kind] eq "arc"} {
    lassign [dict get $s center] cx cy cz
    if {abs(hypot($x-$cx,$y-$cy)-[dict get $s radius])>$tolerance} {error "Source $l is not a circular arc"}
   }
  }
 }
 return [list $recovered $winding]
}
proc ::SecondarySplit::pointGap {a b} {
 lassign $a x y z;lassign $b xx yy zz
 return [expr {sqrt(($x-$xx)**2+($y-$yy)**2+($z-$zz)**2)}]
}
proc ::SecondarySplit::makeOffsetMixed {frozen distance} {
 lassign $frozen segments winding
 if {$distance<=0} {error "Positive inward distance required"}
 set shifted [::SecondarySplit::offsetSegments $segments $distance $winding]
 # Tangent straight/circle joins and subdivided collinear edges remain exact.
 # Reject non-tangent joins instead of silently inserting corner chords.
 for {set i 0} {$i<[llength $shifted]} {incr i} {
  set s [lindex $shifted $i];set n [lindex $shifted [expr {($i+1)%[llength $shifted]}]]
  if {[::SecondarySplit::pointGap [dict get $s b] [dict get $n a]]>1e-5} {error "Unsupported non-tangent mixed join; offset is not closed"}
 }
 set lines {}
 foreach s $shifted {
  if {[dict get $s kind] eq "line"} {
   *createdoublearray 6 {*}[dict get $s a] {*}[dict get $s b]
   *linecreatefromcoords 0 150 5 179 1 6
  } else {
   lassign [dict get $s center] cx cy cz
   lassign [dict get $s a] ax ay az;lassign [dict get $s b] bx by bz;lassign [dict get $s m] mx my mz
   set angle [expr {(atan2($by-$cy,$bx-$cx)-atan2($ay-$cy,$ax-$cx))*180/acos(-1)}]
   set turn [expr {(($mx-$ax)*($by-$ay)-($my-$ay)*($bx-$ax))>0?1:-1}]
   if {$turn>0 && $angle<0} {set angle [expr {$angle+360}]}
   if {$turn<0 && $angle>0} {set angle [expr {$angle-360}]}
   *createnode $ax $ay $az 0 0 0;*createlist nodes 1 -1
   *createplane 1 0 0 1 $cx $cy $cz
   *createcirclefrompointplane 1 1 $angle 0
   *nodecleartempmark
  }
  *createmark lines 2 -1;lappend lines [lindex [hm_getmark lines 2] 0]
 }
 # Native read-back: all endpoints/midpoints must match analytical circle/line,
 # nearest actual whole source CAD loop must be 3mm, not nearest arc chord.
 set sourceIds {};foreach s $segments {lappend sourceIds [dict get $s source]}
 set maxError 0;set maxJoin 0;set maxCircle 0
 foreach l $lines s $shifted {
  set expectedLength [expr {[dict get $s kind] eq "line" ? [::SecondarySplit::pointGap [dict get $s a] [dict get $s b]] : 0}]
  if {[dict get $s kind] eq "arc"} {
   lassign [dict get $s center] cx cy cz
   lassign [dict get $s a] ax ay az;lassign [dict get $s b] bx by bz;lassign [dict get $s m] mx my mz
   set sweep [expr {atan2($by-$cy,$bx-$cx)-atan2($ay-$cy,$ax-$cx)}]
   set turn [expr {(($mx-$ax)*($by-$ay)-($my-$ay)*($bx-$ax))>0?1:-1}]
   if {$turn>0 && $sweep<0} {set sweep [expr {$sweep+2*acos(-1)}]}
   if {$turn<0 && $sweep>0} {set sweep [expr {$sweep-2*acos(-1)}]}
   set expectedLength [expr {abs($sweep)*[dict get $s radius]}]
  }
  if {abs([hm_linelength $l]-$expectedLength)>1e-5} {error "Native offset line length gate failed"}
  foreach p [hm_getcoordinatesofpointsonline $l {0 0.1 0.25 0.5 0.75 0.9 1}] {
   set err [expr {abs([lindex [hm_getdistancefromnearestline $p $sourceIds] 0]-$distance)}]
   set maxError [expr {max($maxError,$err)}]
   if {[dict get $s kind] eq "arc"} {
    lassign $p x y z;set maxCircle [expr {max($maxCircle,abs(hypot($x-$cx,$y-$cy)-[dict get $s radius]))}]
   }
  }
 }
 for {set i 0} {$i<[llength $lines]} {incr i} {
  set l [lindex $lines $i];set n [lindex $lines [expr {($i+1)%[llength $lines]}]]
  set g [::SecondarySplit::pointGap [hm_getlineendpoint $l] [hm_getlinestartpoint $n]]
  set maxJoin [expr {max($maxJoin,$g)}]
 }
 puts [list SECONDARY_MIXED_NATIVE_VERIFY DISTANCE_ERROR $maxError CIRCLE_ERROR $maxCircle ENDPOINT_GAP $maxJoin TOLERANCE 0.00001]
 if {$maxError>1e-5 || $maxCircle>1e-5 || $maxJoin>1e-5} {error "Native mixed CAD offset distance/closure gate failed"}
 puts [list SECONDARY_MIXED_CREATED DISTANCE $distance WINDING $winding LINES $lines SEGMENTS $shifted]
 lappend ::SecondarySplit::generatedLines {*}$lines
 return $lines
}
proc ::SecondarySplit::runNoArcMixed {comp frozen {distance 3.0}} {
 *createmark solids 1 "by comp" $comp;set blocks [hm_getmark solids 1]
 if {[llength $blocks]!=9} {error "Mixed offset requires 9 solids"}
 set lines [::SecondarySplit::makeOffsetMixed $frozen $distance]
 set cuts 0;set centers 0
 foreach b $blocks {
  set found [::SecondarySplit::junctions $b]
  if {[llength [dict get $found arc]]} {error "Mixed branch refuses true upper transition"}
  # Re-query each source block and verify free loop IDs survived prior topology edits.
  foreach l $lines {hm_linelength $l}
  *createmark solids 1 "by comp" $comp;set before [llength [hm_getmark solids 1]]
  *createmark solids 1 $b;*createmark lines 2 {*}$lines;*createvector 1 0 0 1
  *body_split_with_swept_lines solids 1 2 1 0 1
  *createmark solids 1 "by comp" $comp;set after [llength [hm_getmark solids 1]]
  set delta [expr {$after-$before}]
  puts [list SECONDARY_MIXED_CUT $b BEFORE $before AFTER $after DELTA $delta]
  if {$delta==1} {incr cuts} elseif {$delta==0} {incr centers} else {error "Mixed corner overcut delta=$delta"}
 }
 puts [list SECONDARY_MIXED_COUNTS CUTS $cuts CENTERS $centers FINAL $after]
 if {$cuts!=8 || $centers!=1 || $after!=17} {error "Mixed offset 9->17 gate failed"}
 return [hm_getmark solids 1]
}
# HM2020 can silently ignore a straight top-transition line and invalidate
# its ID. Freeze equivalent-plane data before the attempted swept-line split.
proc ::SecondarySplit::planeFallbackData {solid lines} {
 if {[llength $lines]!=1} {return {}}
 set line [lindex $lines 0]
 lassign [hm_getlinestartpoint $line] ax ay az
 lassign [hm_getlineendpoint $line] bx by bz
 set dx [expr {$bx-$ax}];set dy [expr {$by-$ay}];set dz [expr {$bz-$az}]
 set chord [expr {sqrt($dx*$dx+$dy*$dy+$dz*$dz)}]
 if {$chord<=1.0e-12 || abs([hm_linelength $line]-$chord)>1.0e-5} {return {}}
 # normal = line direction cross sweep direction (0,0,1)
 set nx $dy;set ny [expr {-$dx}];set nz 0.0
 if {[expr {hypot($nx,$ny)}]<=1.0e-12} {return {}}
 return [dict create line $line normal [list $nx $ny $nz] point [list $ax $ay $az]]
}
proc ::SecondarySplit::splitWithPlaneFallback {solid plan} {
 if {![dict exists $plan line] || ![dict exists $plan normal] || ![dict exists $plan point]} {
  error "Plane fallback is unavailable for transition geometry: $solid/$plan"
 }
 lassign [dict get $plan normal] nx ny nz
 lassign [dict get $plan point] ax ay az
 *createmark solids 1 $solid
 *createplane 1 $nx $ny $nz $ax $ay $az
 *body_splitmerge_with_plane solids 1 1
 puts [list SECONDARY_PLANE_FALLBACK $solid LINE [dict get $plan line] NORMAL [list $nx $ny $nz] POINT [list $ax $ay $az]]
}
# TX1120 lacks the complete straight four-edge transition boundary present in
# std.hm/Pandora.  In that case all eight boundary pieces are offset together.
proc ::SecondarySplit::makeOffsetCutLine {line solid distance} {
    # Analytical/native offset with caller-side fallback for unsupported curves.
 if {$distance<=0} {error "Positive secondary offset required"}
 *createmark solids 1 $solid
 set box [hm_getboundingbox solids 1 1 0 0]
 set center [list [expr {([lindex $box 0]+[lindex $box 3])/2.0}] [expr {([lindex $box 1]+[lindex $box 4])/2.0}] [expr {([lindex $box 2]+[lindex $box 5])/2.0}]]
 set a [hm_getlinestartpoint $line];set b [hm_getlineendpoint $line]
 set m [lindex [hm_getcoordinatesofpointsonline $line {0.5}] 0]
 set mx [lindex $m 0];set my [lindex $m 1]
 lassign $a ax ay az;lassign $b bx by bz
 set dx [expr {$bx-$ax}];set dy [expr {$by-$ay}];set chord [expr {hypot($dx,$dy)}]
 set alen [hm_linelength $line]
 if {$chord<0.01} {
  puts [list SECONDARY_OFFSET_SHORT_FALLBACK SOURCE $line CHORD $chord DISTANCE $distance]
  return [list $line]
 }
 set straightTol [expr {max(1.0e-5,$chord*1.0e-4)}]
 set isStraight [expr {abs($alen-$chord)<=$straightTol}]
 set maxDeviation 0.0
 if {!$isStraight && $chord>1.0e-10} {
  set probeParams {};for {set i 0} {$i<=16} {incr i} {lappend probeParams [expr {double($i)/16.0}]}
  set maxDeviation 0.0
  foreach p [hm_getcoordinatesofpointsonline $line $probeParams] {
   set px [lindex $p 0];set py [lindex $p 1]
   set t [expr {(($chord*$chord)>1.0e-20) ? max(0.0,min(1.0,(($px-$ax)*$dx+($py-$ay)*$dy)/($chord*$chord))) : 0.0}]
   set qx [expr {$ax+$t*$dx}];set qy [expr {$ay+$t*$dy}]
   set deviation [expr {hypot($px-$qx,$py-$qy)}]
   set maxDeviation [expr {max($maxDeviation,$deviation)}]
  }
  if {$maxDeviation<0.1} {set isStraight 1}
 }
 if {$isStraight} {
  if {$chord<=1.0e-10} {error "Degenerate secondary cut line $line"}
  set nx [expr {-$dy/$chord}];set ny [expr {$dx/$chord}]
  set mx [expr {($ax+$bx)/2.0}];set my [expr {($ay+$by)/2.0}]
  if {$nx*([lindex $center 0]-$mx)+$ny*([lindex $center 1]-$my)<0} {set nx [expr {-$nx}];set ny [expr {-$ny}]}
  set aa [list [expr {$ax+$nx*$distance}] [expr {$ay+$ny*$distance}] $az]
  set bb [list [expr {$bx+$nx*$distance}] [expr {$by+$ny*$distance}] $bz]
  puts [list SECONDARY_OFFSET_STRAIGHT_INPUT SOURCE $line CHORD $chord AA $aa BB $bb]
  *createdoublearray 6 {*}$aa {*}$bb
  *linecreatefromcoords 0 150 5 179 1 6
  *createmark lines 2 -1
  set offset [lindex [hm_getmark lines 2] 0]
  set offsets [list $offset]
  set kind line
 } else {
  puts [list SECONDARY_OFFSET_ARC_INPUT SOURCE $line CHORD $chord LENGTH $alen MAX_DEVIATION $maxDeviation]
  set circleOffsets {}
  if {$maxDeviation<10.0} {
   set u [expr {$mx-$ax}];set v [expr {$my-$ay}];set w [expr {$bx-$ax}];set q [expr {$by-$ay}]
   set det [expr {2*($u*$q-$v*$w)}]
   if {abs($det)<1.0e-10} {error "Degenerate secondary arc $line"}
   set cx [expr {$ax+(($u*$u+$v*$v)*$q-($w*$w+$q*$q)*$v)/$det}]
   set cy [expr {$ay+($u*($w*$w+$q*$q)-$w*($u*$u+$v*$v))/$det}]
   set turn [expr {$det>0?1:-1}]
   set inward [expr {($mx-$cx)*([lindex $center 0]-$mx)+($my-$cy)*([lindex $center 1]-$my)<0}]
   set winding [expr {$inward ? $turn : -$turn}]
   set seg [dict create kind arc a $a m $m b $b source $line]
   set shifted [lindex [::SecondarySplit::offsetSegments [list $seg] $distance $winding] 0]
   lassign [dict get $shifted a] sax say saz;lassign [dict get $shifted b] sbx sby sbz;lassign [dict get $shifted m] smx smy smz
   lassign [dict get $shifted center] scx scy scz
   set angle [expr {(atan2($sby-$scy,$sbx-$scx)-atan2($say-$scy,$sax-$scx))*180/acos(-1)}]
   set cross [expr {($smx-$sax)*($sby-$say)-($smy-$say)*($sbx-$sax)}]
   set arcTurn [expr {$cross>0?1:-1}]
   if {$arcTurn>0 && $angle<0} {set angle [expr {$angle+360}]}
   if {$arcTurn<0 && $angle>0} {set angle [expr {$angle-360}]}
   *createnode $sax $say $saz 0 0 0;*createlist nodes 1 -1
   *createplane 1 0 0 1 $scx $scy $scz
   *createcirclefrompointplane 1 1 $angle 0
   *nodecleartempmark
   *createmark lines 2 -1
   set circleOffsets [list [lindex [hm_getmark lines 2] 0]]
   set circleTol [expr {max(1.0e-4,$distance*1.0e-3)}]
   set circleError 0.0
   foreach p [hm_getcoordinatesofpointsonline [lindex $circleOffsets 0] {0 0.1 0.25 0.5 0.75 0.9 1}] {
    set d [lindex [hm_getdistancefromnearestline $p [list $line]] 0]
    set circleError [expr {max($circleError,abs($d-$distance))}]
   }
   puts [list SECONDARY_OFFSET_CIRCLE_CHECK SOURCE $line ERROR $circleError TOLERANCE $circleTol]
   if {$circleError>$circleTol} {
    *createmark lines 1 [lindex $circleOffsets 0];*deletemark lines 1
    set circleOffsets {}
   } else {set kind arc}
  }
  if {[llength $circleOffsets]} {set offsets $circleOffsets} else {
  set parameters {}
  for {set i 0} {$i<=64} {incr i} {lappend parameters [expr {double($i)/64.0}]}
  set samples [hm_getcoordinatesofpointsonline $line $parameters]
  set points {}
  for {set i 0} {$i<[llength $samples]} {incr i} {
   set p [lindex $samples $i]
   set prev [lindex $samples [expr {$i>0?$i-1:0}]]
   set next [lindex $samples [expr {$i<[llength $samples]-1?$i+1:[llength $samples]-1}]]
   set tx [expr {[lindex $next 0]-[lindex $prev 0]}];set ty [expr {[lindex $next 1]-[lindex $prev 1]}]
   set tangentLength [expr {hypot($tx,$ty)}]
   if {$tangentLength<=1.0e-10} {error "Degenerate secondary arc tangent: $line"}
   set nx [expr {-$ty/$tangentLength}];set ny [expr {$tx/$tangentLength}]
   if {$nx*([lindex $center 0]-[lindex $p 0])+$ny*([lindex $center 1]-[lindex $p 1])<0} {set nx [expr {-$nx}];set ny [expr {-$ny}]}
   lappend points [list [expr {[lindex $p 0]+$nx*$distance}] [expr {[lindex $p 1]+$ny*$distance}] [lindex $p 2]]
  }
  set offsets {}
  for {set i 1} {$i<[llength $points]} {incr i} {
   set aa [lindex $points [expr {$i-1}]];set bb [lindex $points $i]
   if {[::SecondarySplit::pointGap $aa $bb]<1.0e-4} {continue}
   *createdoublearray 6 {*}$aa {*}$bb
   if {[catch {*linecreatefromcoords 0 150 5 179 1 6} lineErr lineOpts]} {puts [list SECONDARY_OFFSET_SEGMENT_ERROR SOURCE $line AA $aa BB $bb GAP [::SecondarySplit::pointGap $aa $bb] MESSAGE $lineErr];return -options $lineOpts $lineErr}
   *createmark lines 2 -1
   lappend offsets [lindex [hm_getmark lines 2] 0]
  }
  set offset [lindex $offsets 0]
  set kind arc
 }
 }
 set maxError 0.0
 foreach offset $offsets {
  foreach p [hm_getcoordinatesofpointsonline $offset {0 0.5 1}] {
   set d [lindex [hm_getdistancefromnearestline $p [list $line]] 0]
   set maxError [expr {max($maxError,abs($d-$distance))}]
  }
 }
 set offsetTol [expr {max(1.0e-4,$distance*1.0e-3)}]
 if {$maxError>$offsetTol} {puts [list SECONDARY_OFFSET_FAILURE SOURCE $line A $a M $m B $b LENGTH $alen CHORD $chord STRAIGHT $isStraight MAX_DEVIATION $maxDeviation OFFSETS $offsets MAX_ERROR $maxError TOLERANCE $offsetTol];error "Secondary offset distance verification failed: source=$line offset=$offsets error=$maxError tolerance=$offsetTol"}
 puts [list SECONDARY_OFFSET_CUT SOURCE $line COUNT [llength $offsets] KIND $kind DISTANCE $distance MAX_ERROR $maxError]
 lappend ::SecondarySplit::generatedLines {*}$offsets
 return $offsets
}

proc ::SecondarySplit::arcGeometry {line} {
 set a [hm_getlinestartpoint $line]
 set m [lindex [hm_getcoordinatesofpointsonline $line {0.5}] 0]
 set b [hm_getlineendpoint $line]
 set chord [::SecondarySplit::pointGap $a $b]
 set curved [expr {[hm_linelength $line]-$chord>max(1.0e-5,$chord*1.0e-7)}]
 if {!$curved} {return [dict create curved 0 center {0 0 0} radius 0 sweep 0]}
 lassign $a ax ay az;lassign $m mx my mz;lassign $b bx by bz
 set u [expr {$mx-$ax}];set v [expr {$my-$ay}];set w [expr {$bx-$ax}];set q [expr {$by-$ay}]
 set det [expr {2*($u*$q-$v*$w)}]
 if {abs($det)<1.0e-12} {return [dict create curved 0 center {0 0 0} radius 0 sweep 0]}
 set cx [expr {$ax+(($u*$u+$v*$v)*$q-($w*$w+$q*$q)*$v)/$det}]
 set cy [expr {$ay+($u*($w*$w+$q*$q)-$w*($u*$u+$v*$v))/$det}]
 set radius [expr {hypot($ax-$cx,$ay-$cy)}]
 set aa [expr {atan2($ay-$cy,$ax-$cx)}]
 set ab [expr {atan2($by-$cy,$bx-$cx)}]
 set sweep [expr {$ab-$aa}]
 if {$sweep>acos(-1)} {set sweep [expr {$sweep-2*acos(-1)}]}
 if {$sweep<-acos(-1)} {set sweep [expr {$sweep+2*acos(-1)}]}
 return [dict create curved 1 center [list $cx $cy $az] radius $radius sweep [expr {$sweep*180.0/acos(-1)}]]
}
proc ::SecondarySplit::needsOuterArcOffset {blocks} {
 set edgeLines {}
 foreach b $blocks {
  foreach line [dict get [::SecondarySplit::junctions $b] arc] {
   if {![::SecondarySplit::isOuterCornerArc $line]} {lappend edgeLines $line}
  }
 }
 if {[llength $edgeLines]!=4} {
  puts [list SECONDARY_EDGE_LINE_MODE COMPLETE 0 REASON "expected 4 edge lines, found [llength $edgeLines]" LINES $edgeLines]
  return 1
 }
 foreach line $edgeLines {
  set g [::SecondarySplit::arcGeometry $line]
  if {[dict get $g curved]} {
   puts [list SECONDARY_EDGE_LINE_MODE COMPLETE 0 REASON "curved edge line" LINE $line SWEEP [dict get $g sweep]]
   return 1
  }
 }
 puts [list SECONDARY_EDGE_LINE_MODE COMPLETE 1 REASON "four straight transition lines" LINES $edgeLines]
 return 0
}
proc ::SecondarySplit::isOuterCornerArc {line} {
 set g [::SecondarySplit::arcGeometry $line]
 return [expr {[dict get $g curved] && abs([dict get $g sweep])>30.0 && abs([dict get $g sweep])<170.0}]
}

proc ::SecondarySplit::offsetEndpoint {endpoints point} {
 set best Inf;set chosen {}
 foreach row $endpoints {
  lassign $row source target
  set d [::SecondarySplit::pointGap $source $point]
  if {$d<$best} {set best $d;set chosen $target}
 }
 if {$best>1.0e-4} {error "No offset endpoint match for $point (distance=$best)"}
 return $chosen
}

proc ::SecondarySplit::makeOffsetEdgeLine {line solid distance endpoints} {
 *createmark solids 1 $solid;set box [hm_getboundingbox solids 1 1 0 0]
 set center [list [expr {([lindex $box 0]+[lindex $box 3])/2.0}] [expr {([lindex $box 1]+[lindex $box 4])/2.0}] [expr {([lindex $box 2]+[lindex $box 5])/2.0}]]
 set a [hm_getlinestartpoint $line];set b [hm_getlineendpoint $line]
 set mappedA [::SecondarySplit::offsetEndpoint $endpoints $a]
 set mappedB [::SecondarySplit::offsetEndpoint $endpoints $b]
 set segments 64;set parameters {};set samples {}
 for {set i 0} {$i<=$segments} {incr i} {lappend parameters [expr {double($i)/$segments}]}
 foreach p [hm_getcoordinatesofpointsonline $line $parameters] {lappend samples $p}
 set raw {}
 for {set i 0} {$i<[llength $samples]} {incr i} {
  set p [lindex $samples $i]
  set prev [lindex $samples [expr {$i>0?$i-1:0}]]
  set next [lindex $samples [expr {$i<[llength $samples]-1?$i+1:[llength $samples]-1}]]
  set tx [expr {[lindex $next 0]-[lindex $prev 0]}];set ty [expr {[lindex $next 1]-[lindex $prev 1]}]
  set tl [expr {hypot($tx,$ty)}]
  if {$tl<=1.0e-10} {error "Degenerate edge tangent: $line"}
  set nx [expr {-$ty/$tl}];set ny [expr {$tx/$tl}]
  if {$nx*([lindex $center 0]-[lindex $p 0])+$ny*([lindex $center 1]-[lindex $p 1])<0} {set nx [expr {-$nx}];set ny [expr {-$ny}]}
  lappend raw [list [expr {[lindex $p 0]+$nx*$distance}] [expr {[lindex $p 1]+$ny*$distance}] [lindex $p 2]]
 }
 set corrA [list [expr {[lindex $mappedA 0]-[lindex [lindex $raw 0] 0]}] [expr {[lindex $mappedA 1]-[lindex [lindex $raw 0] 1]}] [expr {[lindex $mappedA 2]-[lindex [lindex $raw 0] 2]}]]
 set corrB [list [expr {[lindex $mappedB 0]-[lindex [lindex $raw end] 0]}] [expr {[lindex $mappedB 1]-[lindex [lindex $raw end] 1]}] [expr {[lindex $mappedB 2]-[lindex [lindex $raw end] 2]}]]
 set points {}
 for {set i 0} {$i<[llength $raw]} {incr i} {
  set t [expr {double($i)/$segments}]
  set u [expr {2.0*$t-1.0}];set midW [expr {$u*$u*$u*$u*$u*$u*$u*$u}]
  set wA [expr {(1.0-$t)*(1.0-$t)*(1.0-$t)*(1.0-$t)*(1.0-$t)*(1.0-$t)*(1.0-$t)*(1.0-$t)*$midW}]
  set wB [expr {$t*$t*$t*$t*$t*$t*$t*$t*$midW}]
  set p [lindex $raw $i]
  lappend points [list [expr {[lindex $p 0]+$wA*[lindex $corrA 0]+$wB*[lindex $corrB 0]}] [expr {[lindex $p 1]+$wA*[lindex $corrA 1]+$wB*[lindex $corrB 1]}] [lindex $p 2]]
 }
 set splinePoints {}
 for {set i 0} {$i<[llength $points]} {incr i 8} {lappend splinePoints [lindex $points $i]}
 if {[lindex $splinePoints end] ne [lindex $points end]} {lappend splinePoints [lindex $points end]}
 set splineNodes {}
 foreach p $splinePoints {*createnode {*}$p 0 0 0;lappend splineNodes [hm_latestentityid nodes]}
 *createlist nodes 1 {*}$splineNodes
 *linecreatespline nodes 1 0 0 1 2
 set offsets [list [hm_latestentityid lines]]
 *nodecleartempmark
 set maxError 0.0
 foreach p $points {
  set d [lindex [hm_getdistancefromnearestline $p [list $line]] 0]
  set maxError [expr {max($maxError,abs($d-$distance))}]
 }
 if {[::SecondarySplit::pointGap [lindex $points 0] $mappedA]>1.0e-6 || [::SecondarySplit::pointGap [lindex $points end] $mappedB]>1.0e-6} {error "Edge offset closure failed: $line"}
 if {$maxError>0.1} {error "Edge offset distance verification failed: source=$line error=$maxError tolerance=0.1"}
 puts [list SECONDARY_OFFSET_EDGE SOURCE $line COUNT [llength $offsets] DISTANCE $distance MAX_ERROR $maxError START [lindex $points 0] END [lindex $points end]]
 lappend ::SecondarySplit::generatedLines {*}$offsets
 return $offsets
}

proc ::SecondarySplit::snapOffsetEndpoint {point source bbox} {
 set tol 1.0e-4
 lassign $point x y z;lassign $source sx sy sz
 if {abs($sx-[lindex $bbox 0])<$tol || abs($sx-[lindex $bbox 3])<$tol} {set x $sx}
 if {abs($sy-[lindex $bbox 1])<$tol || abs($sy-[lindex $bbox 4])<$tol} {set y $sy}
 return [list $x $y $z]
}

proc ::SecondarySplit::buildOffsetPlan {blocks} {
 set plan {};set endpoints {}
 foreach b $blocks {
  foreach line [dict get [::SecondarySplit::junctions $b] arc] {
   if {![::SecondarySplit::isOuterCornerArc $line]} {continue}
   set offsets [::SecondarySplit::makeOffsetCutLine $line $b 3.0]
   dict set plan $b $line $offsets
   set a [hm_getlinestartpoint $line];set bb [hm_getlineendpoint $line]
   *createmark solids 1 $b;set bbox [hm_getboundingbox solids 1 1 0 0]
   set oa [::SecondarySplit::snapOffsetEndpoint [hm_getlinestartpoint [lindex $offsets 0]] $a $bbox]
   set ob [::SecondarySplit::snapOffsetEndpoint [hm_getlineendpoint [lindex $offsets end]] $bb $bbox]
   lappend endpoints [list $a $oa] [list $bb $ob]
  }
 }
 foreach b $blocks {
  foreach line [dict get [::SecondarySplit::junctions $b] arc] {
   if {[::SecondarySplit::isOuterCornerArc $line]} {continue}
   set offsets [::SecondarySplit::makeOffsetEdgeLine $line $b 3.0 $endpoints]
   dict set plan $b $line $offsets
  }
 }
 set orderedPlan {}
 foreach b $blocks {
  set rows {}
  foreach line [dict get [::SecondarySplit::junctions $b] arc] {lappend rows [dict get $plan $b $line]}
  dict set orderedPlan $b $rows
 }
 return $orderedPlan
}

proc ::SecondarySplit::cleanupGeneratedLines {} {
 set candidates [lsort -unique -integer $::SecondarySplit::generatedLines]
 set ::SecondarySplit::generatedLines {}
 if {![llength $candidates]} {return}
 *createmark lines 1 all;set live {}
 foreach l [hm_getmark lines 1] {dict set live $l 1}
 set remove {};set associated 0
 foreach l $candidates {
  if {![dict exists $live $l]} {continue}
  if {[llength [hm_getsurfacesfromedge $l]]} {incr associated;continue}
  lappend remove $l
 }
 if {[llength $remove]} {*createmark lines 1 {*}$remove;*deletemark lines 1}
 puts [list SECONDARY_GENERATED_LINE_CLEANUP DELETED [llength $remove] ASSOCIATED_SKIPPED $associated]
}

proc ::SecondarySplit::run {comp} {
 *createmark solids 1 "by comp" $comp
 set blocks [hm_getmark solids 1]
 if {[llength $blocks]!=9} {error "Secondary split requires exactly 9 native solids"}
 # 全9块只读预判;无弧分支必须先组装完整闭合交线,避免切到一半才失败。
 set hasArc 0; set chamferLines {}
 foreach b $blocks {
  set info [::SecondarySplit::junctions $b]
  if {[llength [dict get $info arc]]} {set hasArc 1}
  lappend chamferLines {*}[dict get $info chamfer]
 }
 if {!$hasArc} {
  if {![llength $chamferLines]} {error "未找到真实过渡弧面或上侧倒角交界线,拒绝二次切割"}
  set lineIds [lsort -unique -integer $chamferLines]
  if {[catch {::SecondarySplit::freezePolygon $lineIds} points opts]} {
   if {![string match "Polygon offset refuses curved*" $points]} {return -options $opts $points}
   return [::SecondarySplit::runNoArcMixed $comp [::SecondarySplit::freezeMixed $lineIds] 3.0]
  }
  return [::SecondarySplit::runNoArcPolygon $comp $points 3.0]
 }
 set offsetOuterArcs [::SecondarySplit::needsOuterArcOffset $blocks]
 puts [list SECONDARY_ARC_OFFSET_MODE ALL_BOUNDARIES $offsetOuterArcs DISTANCE [expr {$offsetOuterArcs?3.0:0.0}]]
 set offsetPlan {}
 if {$offsetOuterArcs} {set offsetPlan [::SecondarySplit::buildOffsetPlan $blocks]}
 set cuts 0; set centers 0
 foreach b $blocks {
  # IDs queried immediately; never pre-cache lines across a topology mutation.
  set found [::SecondarySplit::junctions $b]
  set sourceLines [dict get $found arc]
  if {![llength $sourceLines]} {
   if {[llength [dict get $found chamfer]]} {error "No-arc offset branch not yet native validated"}
   incr centers; puts [list SECONDARY_CENTER $b]; continue
  }
  puts [list SECONDARY_JUNCTION $b $sourceLines EVIDENCE [dict get $found evidence]]
  set lines $sourceLines
  if {$offsetOuterArcs} {
   set lines {}
   set lineIndex 0
   foreach sourceLine $sourceLines {
    lappend lines {*}[lindex [dict get $offsetPlan $b] $lineIndex]
    incr lineIndex
   }
  }
  set fallback [::SecondarySplit::planeFallbackData $b $lines]
  *createmark solids 1 "by comp" $comp; set before [llength [hm_getmark solids 1]]
  if {$offsetOuterArcs} {
   set evidence [dict get $found evidence]
   set cutFace [lindex [lindex $evidence 0] 0]
   set cutPoint [lindex [hm_getcoordinatesofpointsonline [lindex $sourceLines 0] {0.5}] 0]
   set normal [hm_getsurfacenormalatcoordinate $cutFace {*}$cutPoint]
   set nx [lindex $normal 3];set ny [lindex $normal 4];set nz [lindex $normal 5]
   *createmark solids 1 $b;*createmark lines 1 {*}$lines
   *createvector 1 $nx $ny $nz
   *body_split_with_swept_lines solids 1 1 1 0 1
   *createmark solids 1 "by comp" $comp;set after [llength [hm_getmark solids 1]]
   if {$after==$before} {
    *createvector 1 [expr {-$nx}] [expr {-$ny}] [expr {-$nz}]
    *createmark solids 1 $b;*createmark lines 1 {*}$lines
    *body_split_with_swept_lines solids 1 1 1 0 1
    *createmark solids 1 "by comp" $comp;set after [llength [hm_getmark solids 1]]
   }
   puts [list SECONDARY_NORMAL_SWEEP_CUT $b FACE $cutFace NORMAL [list $nx $ny $nz] BEFORE $before AFTER $after]
   if {$after==$before} {error "Normal swept-line split failed: block=$b face=$cutFace normal=[list $nx $ny $nz]"}
  } else {
   *createmark solids 1 $b; *createmark lines 1 {*}$lines
   *createvector 1 0 0 1
   *body_split_with_swept_lines solids 1 1 1 0 1
   *createmark solids 1 "by comp" $comp; set after [llength [hm_getmark solids 1]]
   if {$after==$before} {
    ::SecondarySplit::splitWithPlaneFallback $b $fallback
    *createmark solids 1 "by comp" $comp; set after [llength [hm_getmark solids 1]]
   }
  }
  puts [list SECONDARY_CUT $b BEFORE $before AFTER $after]
  if {$after!=$before+1} {error "Block $b produced [expr {$after-$before}] extra solids, expected one"}
  incr cuts
 }
 *createmark solids 1 "by comp" $comp; set count [llength [hm_getmark solids 1]]
 puts [list SECONDARY_COUNTS INITIAL 9 CUTS $cuts CENTERS $centers FINAL $count]
 if {$cuts!=8 || $centers!=1 || $count!=17} {error "9->17 acceptance failed"}
 if {$offsetOuterArcs} {
  set ::Glassmesh::bandPolicy($comp) forceSkip
  set ::Glassmesh::secondaryOffsetMode($comp) 1
  set ::Glassmesh::fragmentedCorner 1
 }
 return [hm_getmark solids 1]
}


# ================= 内嵌 Glassmesh_mapping.tcl =================
# Production native-boundary three-block TFI mapper. No model-specific IDs.
# CAD/seed boundaries are immutable; only corner interiors are replaced.
namespace eval ::Glassmesh::Mapping {
 variable cache {}; variable boundary {}; variable internals {}; variable elements {}
 # Reloading code invalidates old evidence; rebuild from untouched source CAD.
 variable boundarySource
 catch {unset boundarySource}
 array set boundarySource {}
}
proc ::Glassmesh::Mapping::counts {r1 r2 arc} {

 set a [expr {($r1+$r2-$arc)/2}]; set b [expr {$r1-$a}]; set c [expr {$r2-$a}]
 if {($r1+$r2-$arc)%2 || min($a,$b,$c)<1} {error "Unmappable three-side counts $r1/$r2/$arc"}
 return [list $a $b $c]

}
proc ::Glassmesh::Mapping::dist {p q} {
set s 0.; foreach x $p y $q {set s [expr {$s+($x-$y)**2}]}; return [expr {sqrt($s)}]
}
proc ::Glassmesh::Mapping::blend {p q t} {
set r {}; foreach x $p y $q {lappend r [expr {(1-$t)*$x+$t*$y}]}; return $r
}
proc ::Glassmesh::Mapping::xyz {n} {
return [hm_getvalue nodes id=$n dataname=coordinates]
}
proc ::Glassmesh::Mapping::node {p {sid 0} {fixed 0}} {

 variable cache; variable boundary; variable internals
 if {$sid && !$fixed} {set p [lrange [hm_getsurfacenormalatcoordinate $sid {*}$p] 0 2]}
 set key [format %.9f,%.9f,%.9f {*}$p]
 if {[dict exists $cache $key]} {set n [dict get $cache $key]} else {*createnode {*}$p 0 0 0; set n [hm_latestentityid nodes]; dict set cache $key $n}
 if {$fixed} {dict set boundary $n $p} else {dict set internals $n $sid}
 return $n

}
proc ::Glassmesh::Mapping::spoke {p q segments sid} {

 set out [list $p]; for {set i 1} {$i<$segments} {incr i} {lappend out [::Glassmesh::Mapping::node [::Glassmesh::Mapping::blend [::Glassmesh::Mapping::xyz $p] [::Glassmesh::Mapping::xyz $q] [expr {$i/double($segments)}]] $sid]}; lappend out $q; return $out

}
proc ::Glassmesh::Mapping::patch {sid bottom right top left} {

 variable elements
 set nx [expr {[llength $bottom]-1}]; set ny [expr {[llength $left]-1}]
 if {[llength $top]!=$nx+1 || [llength $right]!=$ny+1} {error "Opposite mapped sides mismatch"}
 set p00 [::Glassmesh::Mapping::xyz [lindex $bottom 0]]; set p10 [::Glassmesh::Mapping::xyz [lindex $bottom end]]; set p01 [::Glassmesh::Mapping::xyz [lindex $top 0]]; set p11 [::Glassmesh::Mapping::xyz [lindex $top end]]
 for {set j 0} {$j<=$ny} {incr j} {
  for {set i 0} {$i<=$nx} {incr i} {
   if {$j==0} {set n [lindex $bottom $i]} elseif {$j==$ny} {set n [lindex $top $i]} elseif {$i==0} {set n [lindex $left $j]} elseif {$i==$nx} {set n [lindex $right $j]} else {
    set u [expr {$i/double($nx)}]; set v [expr {$j/double($ny)}]
    set bt [::Glassmesh::Mapping::blend [::Glassmesh::Mapping::xyz [lindex $bottom $i]] [::Glassmesh::Mapping::xyz [lindex $top $i]] $v]
    set lr [::Glassmesh::Mapping::blend [::Glassmesh::Mapping::xyz [lindex $left $j]] [::Glassmesh::Mapping::xyz [lindex $right $j]] $u]
    set bil [::Glassmesh::Mapping::blend [::Glassmesh::Mapping::blend $p00 $p10 $u] [::Glassmesh::Mapping::blend $p01 $p11 $u] $v]
    set p {}; foreach x $bt y $lr z $bil {lappend p [expr {$x+$y-$z}]}; set n [::Glassmesh::Mapping::node $p $sid]
   }; set grid($i,$j) $n
  }
 }
 for {set j 0} {$j<$ny} {incr j} {for {set i 0} {$i<$nx} {incr i} {
  set ns [list $grid($i,$j) $grid([expr {$i+1}],$j) $grid([expr {$i+1}],[expr {$j+1}]) $grid($i,[expr {$j+1}])]
  set area [::Glassmesh::Mapping::signedArea $ns]; if {$area<0} {set ns [lreverse $ns]}
  *createlist nodes 1 {*}$ns; *createelement 104 1 1 0; lappend elements [hm_latestentityid elems]
 }}

}
proc ::Glassmesh::Mapping::signedArea {ns} {
set a 0.; foreach n $ns m [concat [lrange $ns 1 end] [lindex $ns 0]] {lassign [::Glassmesh::Mapping::xyz $n] x y; lassign [::Glassmesh::Mapping::xyz $m] xx yy; set a [expr {$a+$x*$yy-$xx*$y}]}; return [expr {$a/2.}]
}
proc ::Glassmesh::Mapping::loop {es {legacyStart 1}} {

 set edges [::Glassmesh::meshFreeEdges [::Glassmesh::bandConnectivity $es]];set adj {}
 foreach e $edges {lassign $e n m;dict lappend adj $n $m;dict lappend adj $m $n}
 dict for {n ns} $adj {if {[llength $ns]!=2} {error "Non-ring boundary $n"}}
 set n [lindex [dict keys $adj] 0];set start $n;set previous -1;set out {}
 while {1} {lappend out $n;set next [lindex [dict get $adj $n] 0];if {$next==$previous} {set next [lindex [dict get $adj $n] 1]};set previous $n;set n $next;if {$n==$start} break;if {[llength $out]>[dict size $adj]} {error "Bad boundary traversal"}}
 if {[llength $out]!=[dict size $adj]} {error "Multiple boundary rings"}
 if {!$legacyStart} {return $out}
 # Legacy max-turn start is retained for callers, never used to certify chains.
 set best -1.;set at -1
 for {set i 0} {$i<[llength $out]} {incr i} {set p [::Glassmesh::Mapping::xyz [lindex $out $i]];set q [::Glassmesh::Mapping::xyz [lindex $out [expr {($i+1)%[llength $out]}]]];set r [::Glassmesh::Mapping::xyz [lindex $out [expr {($i-1+[llength $out])%[llength $out]}]]];set dot 0.;foreach x $p y $q z $r {set dot [expr {$dot+($y-$x)*($x-$z)}]};set turn [expr {1.-$dot/([::Glassmesh::Mapping::dist $p $q]*[::Glassmesh::Mapping::dist $p $r])}];if {$turn>$best} {set best $turn;set at $i}}
 if {$best<.9} {error "No radial CAD intersection"}
 return [concat [lrange $out $at end] [lrange $out 0 [expr {$at-1}]]]

}
# Process-local source evidence, frozen before hardpoint insertion, never in chains.
proc ::Glassmesh::Mapping::captureBoundarySource {sid} {
 variable boundarySource
 if {[info exists boundarySource($sid)]} {return $boundarySource($sid)}
 set rows {};set vertices {};set parameters {}
 for {set i 0} {$i<=4096} {incr i} {lappend parameters [expr {$i/4096.}]}
 foreach l [::Glassmesh::surfEdgeLines $sid] {
  set samples [hm_getcoordinatesofpointsonline $l $parameters]
  if {[llength $samples]!=4097} {error "Missing native source curve samples: $sid/$l"}
  foreach v [hm_getverticesfromedge $l] endpoint [list [hm_getlinestartpoint $l] [hm_getlineendpoint $l]] {
   set p [list [hm_getvalue points id=$v dataname=x] [hm_getvalue points id=$v dataname=y] [hm_getvalue points id=$v dataname=z]]
   dict set vertices $v $p
   lassign [hm_getdistancefromnearestline $p [list $l]] d hit
   lappend rows [dict create line $l vertex $v xyz $p endpoint $endpoint samples $samples distance $d]
  }
 }
 if {![llength $rows]} {error "Missing native source topology: $sid"}
 set boundarySource($sid) [dict create rows $rows vertices $vertices]
 return $boundarySource($sid)
}
proc ::Glassmesh::Mapping::sourceSampleDistance {p samples} {
 set best Inf;set a [lindex $samples 0]
 foreach b [lrange $samples 1 end] {
  set den 0.;set dot 0.;foreach x $a y $b z $p {set den [expr {$den+($y-$x)**2}];set dot [expr {$dot+($z-$x)*($y-$x)}]}
  set t [expr {$den>0 ? max(0.,min(1.,$dot/$den)) : 0.}]
  set best [expr {min($best,[::Glassmesh::Mapping::dist $p [::Glassmesh::Mapping::blend $a $b $t]])}]
  set a $b
 }
 return $best
}
proc ::Glassmesh::Mapping::inheritedBoundaryVertex {sid n p lid d outline lines} {
 variable boundarySource
 if {![info exists boundarySource($sid)] || $lid ni $lines} {return 0}
 set source $boundarySource($sid);set matches {}
 foreach v [hm_getverticesfromedge $lid] {
  if {![dict exists $source vertices $v]} continue
  set old [dict get $source vertices $v]
  set now [list [hm_getvalue points id=$v dataname=x] [hm_getvalue points id=$v dataname=y] [hm_getvalue points id=$v dataname=z]]
  if {[::Glassmesh::Mapping::dist $p $old]>1e-5 || [::Glassmesh::Mapping::dist $now $old]>1e-5} continue
  lappend matches $v
 }
 if {[llength $matches]!=1} {return 0}
 set v [lindex $matches 0];set adjacent 0;set distanceCertified 0
 foreach pair $outline {
  if {$n ni $pair} continue
  set other [lindex $pair [expr {[lindex $pair 0]==$n ? 1 : 0}]];set q [::Glassmesh::Mapping::xyz $other];set hits {}
  foreach l $lines {
   set vs [hm_getverticesfromedge $l];set at [lsearch -exact $vs $v]
   if {$at<0 || [llength $vs]!=2} continue
   set w [lindex $vs [expr {1-$at}]]
   set wp [list [hm_getvalue points id=$w dataname=x] [hm_getvalue points id=$w dataname=y] [hm_getvalue points id=$w dataname=z]]
   if {[::Glassmesh::Mapping::dist $q $wp]>1e-5} continue
   set endpoint [lindex [list [hm_getlinestartpoint $l] [hm_getlineendpoint $l]] $at]
   set supported 0
   foreach row [dict get $source rows] {
    if {[dict get $row vertex]!=$v || [::Glassmesh::Mapping::dist $endpoint [dict get $row endpoint]]>1e-5} continue
    set faithful 1
    foreach sample [hm_getcoordinatesofpointsonline $l {0 .25 .5 .75 1}] {
     if {[::Glassmesh::Mapping::sourceSampleDistance $sample [dict get $row samples]]>1e-5} {set faithful 0;break}
    }
    if {!$faithful} continue
    set supported 1
    if {$l==$lid && $d<=[dict get $row distance]+1e-5} {set distanceCertified 1}
   }
   if {$supported} {lappend hits $l}
  }
  if {[llength $hits]!=1} {return 0}
  incr adjacent
 }
 return [expr {$adjacent==2 && $distanceCertified}]
}
proc ::Glassmesh::Mapping::chains {sid es} {

 # Certify geometry before density: max-turn often picks an arc end.
 set raw [::Glassmesh::Mapping::loop $es 0];set lines [lsort -unique [::Glassmesh::surfEdgeLines $sid]]
 set candidates {};set diagnostics {};set total [llength $raw]
 for {set at 0} {$at<$total} {incr at} {
  set ring [concat [lrange $raw $at end] [lrange $raw 0 [expr {$at-1}]]]
  set origin [lindex $ring 0];set O [::Glassmesh::Mapping::xyz $origin];set oo [lrange $O 0 1]
  set incident {};set ends {};set nearest Inf;set nearestLine {};set distances {}
  foreach l $lines {
   set p [hm_getlinestartpoint $l];set q [hm_getlineendpoint $l]
   set dp [::Glassmesh::Mapping::dist $p $O];set dq [::Glassmesh::Mapping::dist $q $O]
   set d [expr {min($dp,$dq)}];lappend distances [list $l $d]
   if {$d<$nearest} {set nearest $d;set nearestLine $l}
   if {$dp<1e-5} {lappend incident $l;lappend ends $q} elseif {$dq<1e-5} {lappend incident $l;lappend ends $p}
  }
  set detail [list node $origin XYZ $O matchingLines [llength $incident] lines $incident nearestEndpointDistance $nearest nearestLine $nearestLine lineDistances $distances]
  set indices {};set dirs {};set valid [expr {[llength $incident]==2}]
  foreach step {1 -1} {
   set q [lrange [::Glassmesh::Mapping::xyz [lindex $ring [expr {($step+$total)%$total}]]] 0 1]
   set dir {};foreach x $oo y $q {lappend dir [expr {$y-$x}]}
   set len [::Glassmesh::Mapping::dist $oo $q];lappend dirs $dir
   if {$len<=1e-5} {set valid 0;break}
   set last 0;set previous 0.
   for {set k 1} {$k<$total} {incr k} {
    set i [expr {($k*$step+$total)%$total}];set p [lrange [::Glassmesh::Mapping::xyz [lindex $ring $i]] 0 1]
    set dot 0.;foreach x $oo y $p v $dir {set dot [expr {$dot+($y-$x)*$v}]}
    set along [expr {$dot/$len}];set projected {};foreach x $oo v $dir {lappend projected [expr {$x+$dot*$v/($len*$len)}]}
    if {[::Glassmesh::Mapping::dist $projected $p]>1e-5} break
    if {$along<=$previous} {set valid 0;break}
    set previous $along;set last $i
   }
   if {!$last} {set valid 0};lappend indices $last
  }
  if {[llength $dirs]==2} {
   lassign [lindex $dirs 0] x y;lassign [lindex $dirs 1] xx yy
   if {abs($x*$yy-$y*$xx)<=1e-5*hypot($x,$y)*hypot($xx,$yy)} {set valid 0}
  }
  # Hardpoint insertion can leave several collinear/tangent fragments at
  # the origin. Select the longest native line on each semantic mesh ray.
  if {$valid && [info exists ::Glassmesh::fragmentedCorner] && $::Glassmesh::fragmentedCorner} {
   set rayLines {};set rayEnds {}
   foreach ray $dirs {
    lassign $ray dx dy;set rayLen [expr {hypot($dx,$dy)}]
    set best Inf;set bestLine {};set bestEnd {}
    foreach l $incident end $ends {
     set vx [expr {[lindex $end 0]-[lindex $O 0]}];set vy [expr {[lindex $end 1]-[lindex $O 1]}]
     set vLen [expr {hypot($vx,$vy)}]
     if {$vLen<=1.0e-10} {continue}
     set cross [expr {abs($dx*$vy-$dy*$vx)/($rayLen*$vLen)}]
     set dot [expr {($dx*$vx+$dy*$vy)/($rayLen*$vLen)}]
     if {$cross>=1.0e-5 || $dot<=0} {continue}
     set score [expr {$cross-$vLen*1.0e-12}]
     if {$score<$best} {set best $score;set bestLine $l;set bestEnd $end}
    }
    lappend rayLines $bestLine;lappend rayEnds $bestEnd
   }
   if {[lindex $rayLines 0] eq {} || [lindex $rayLines 1] eq {} || [lindex $rayLines 0]==[lindex $rayLines 1]} {set valid 0}
   if {$valid} {set incident $rayLines;set ends $rayEnds}
  }
  # Hardpoint fragments can be shorter than the first mesh edge.
  set matched {}
  if {$valid} {
   foreach l $incident end $ends {
    set start [hm_getlinestartpoint $l]
    if {[::Glassmesh::Mapping::dist $start $O]>=1e-5} {set start [hm_getlineendpoint $l]}
    set chord [::Glassmesh::Mapping::dist $start $end]
    if {$chord<=0 || abs([hm_linelength $l]-$chord)>1e-5} {set valid 0;break}
    set samples [concat [list $start $end] [hm_getcoordinatesofpointsonline $l {.25 .5 .75}]];set hits {}
    for {set ray 0} {$ray<2} {incr ray} {
     lassign [lindex $dirs $ray] dx dy;set den [expr {$dx*$dx+$dy*$dy}];set follows 1
     foreach p $samples {
      lassign $p px py;set dot [expr {($px-[lindex $oo 0])*$dx+($py-[lindex $oo 1])*$dy}]
      set projection [list [expr {[lindex $oo 0]+$dot*$dx/$den}] [expr {[lindex $oo 1]+$dot*$dy/$den}]]
      if {$dot< -1e-5*sqrt($den) || [::Glassmesh::Mapping::dist $projection [lrange $p 0 1]]>1e-5} {set follows 0;break}
     }
     if {$follows} {lappend hits $ray}
    }
    if {[llength $hits]!=1 || [lindex $hits 0] in $matched} {set valid 0;break}
    lappend matched [lindex $hits 0]
   }
  }
  lappend diagnostics [concat $detail [list radialGeometryCertified $valid]]
  if {$valid} {lassign [lsort -integer $indices] ia ib;if {$ia<$ib} {set candidateO [::Glassmesh::Mapping::xyz [lindex $ring 0]];set candidateA [::Glassmesh::Mapping::xyz [lindex $ring $ia]];set candidateB [::Glassmesh::Mapping::xyz [lindex $ring $ib]];set lengthA [::Glassmesh::Mapping::dist $candidateO $candidateA];set lengthB [::Glassmesh::Mapping::dist $candidateO $candidateB];set score [expr {min($lengthA,$lengthB)+0.001*max($lengthA,$lengthB)}];lappend candidates [list $ring $ia $ib $detail $score]}}
 }
 if {![llength $candidates]} {error "Native radial intersection not certified $sid: candidates=0 diagnostics=$diagnostics"}
 if {![info exists ::Glassmesh::fragmentedCorner] || !$::Glassmesh::fragmentedCorner} {
  if {[llength $candidates]!=1} {error "Native radial intersection not certified $sid: candidates=[llength $candidates] diagnostics=$diagnostics"}
  lassign [lindex $candidates 0] ring ia ib originDiagnostic score
 } else {
  set ranked [lsort -real -decreasing -index 4 $candidates]
  set best [lindex $ranked 0]
  if {[llength $ranked]>1 && abs([lindex [lindex $ranked 1] 4]-[lindex $best 4])<=1.0e-6} {error "Native radial intersection is ambiguous $sid: candidates=[llength $candidates] diagnostics=$diagnostics"}
  lassign $best ring ia ib originDiagnostic score
 }
 set O [::Glassmesh::Mapping::xyz [lindex $ring 0]]
 set r1 [lrange $ring 0 $ia];set arc [lrange $ring $ia $ib];set r2 [concat [list [lindex $ring 0]] [lreverse [lrange $ring $ib end]]]
 set counts [list [expr {[llength $r1]-1}] [expr {[llength $r2]-1}] [expr {[llength $arc]-1}]]
  if {[info exists ::Glassmesh::fragmentedCorner] && $::Glassmesh::fragmentedCorner && ([lindex $counts 0]+[lindex $counts 1]-[lindex $counts 2])%2} {
   if {[llength $arc]<3} {error "Radial parity correction requires an arc segment: $sid"}
   set mid [expr {[llength $arc]/2}]
   set n1 [lindex $arc [expr {$mid-1}]];set n2 [lindex $arc $mid]
   set p1 [::Glassmesh::Mapping::xyz $n1];set p2 [::Glassmesh::Mapping::xyz $n2]
   set pm {};foreach x $p1 y $p2 {lappend pm [expr {($x+$y)/2.0}]}
   lassign [hm_getdistancefromnearestline $pm $lines] distance lid
   set q [lindex [hm_getcoordinatesofpointsonline $lid {0.5}] 0]
   *createnode {*}$q 0 0 0
   set nn [hm_latestentityid nodes]
   set arc [linsert $arc $mid $nn]
   set counts [list [lindex $counts 0] [lindex $counts 1] [expr {[llength $arc]-1}]]
   puts [list CORNER_PARITY_NODE SID $sid EDGE [list $n1 $n2] NODE $nn LINE $lid XYZ $q]
  }
 # Use the endpoints of each WHOLE semantic radial chain, not hardpoint-split CAD fragments.
 set A [::Glassmesh::Mapping::xyz [lindex $r1 end]]
 set B [::Glassmesh::Mapping::xyz [lindex $r2 end]]
 set length1 [::Glassmesh::Mapping::dist $O $A];set length2 [::Glassmesh::Mapping::dist $O $B]
 set plan [::Glassmesh::cornerSegmentPlan $length1 $length2 $::Glassmesh::cornerSize [::Glassmesh::arcFactor]]
 set requested [dict get $plan counts]
 if {[lindex $counts 2] > [lindex $requested 2]} {lset requested 2 [lindex $counts 2]}
 if {$counts ne $requested} {error "Actual native boundary counts differ from requested: $sid actual=$counts requested=$requested origin=$originDiagnostic"}
 set fixed {};set outline {};foreach chain [list $r1 $r2 $arc] {foreach n $chain {dict set fixed $n [::Glassmesh::Mapping::xyz $n]};foreach n [lrange $chain 0 end-1] m [lrange $chain 1 end] {lappend outline [lsort -integer [list $n $m]]}}
 set lineMax 0.;set worst {};set rejectedMax 0.;set rejectedWorst {}
  set cadTol [expr {max(1.0e-5,$::Glassmesh::meshMinSize*0.01)}]
  if {[info exists ::Glassmesh::fragmentedCorner] && $::Glassmesh::fragmentedCorner} {set cadTol [expr {max($cadTol,$::Glassmesh::meshMinSize*0.1)}]}
 dict for {n p} $fixed {
  lassign [hm_getdistancefromnearestline $p $lines] d lid
  if {$d>$lineMax} {set lineMax $d;set worst [list node $n XYZ $p line $lid]}
  if {$d>$cadTol && ![::Glassmesh::Mapping::inheritedBoundaryVertex $sid $n $p $lid $d $outline $lines]} {
   if {$d>$rejectedMax} {set rejectedMax $d;set rejectedWorst [list node $n XYZ $p line $lid]}
  }
 }
 if {$lineMax>1.0e-5 && $rejectedMax<=$cadTol} {puts [list GLASSMESH_CAD_TOLERANCE_ACCEPT SURFACE $sid MAX_DISTANCE $lineMax TOLERANCE $cadTol]}
 if {$rejectedMax>$cadTol} {error "Native boundary CAD distance $rejectedMax exceeds $cadTol: $sid $rejectedWorst origin=$originDiagnostic"}
 if {[catch {::Glassmesh::Mapping::counts {*}$counts} blocks options]} {
  return -options $options "$blocks: $sid origin=$originDiagnostic"
 }
 puts [list CORNER_NEW_CHAIN SID $sid COUNTS $counts BLOCKS $blocks INTERNAL $blocks CAD_LINE_MAX $lineMax]
 return [dict create r1 $r1 r2 $r2 arc $arc O $O A [::Glassmesh::Mapping::xyz [lindex $r1 end]] B [::Glassmesh::Mapping::xyz [lindex $r2 end]] fixed $fixed outline $outline lineDistance $lineMax]

}
proc ::Glassmesh::Mapping::build {sid g center} {

 set ::Glassmesh::Mapping::cache {};set ::Glassmesh::Mapping::boundary [dict get $g fixed];set ::Glassmesh::Mapping::internals {};set ::Glassmesh::Mapping::elements {}
 set r1 [dict get $g r1];set r2 [dict get $g r2];set arc [dict get $g arc]
 lassign [::Glassmesh::Mapping::counts [expr {[llength $r1]-1}] [expr {[llength $r2]-1}] [expr {[llength $arc]-1}]] a b c
 set P [lindex $r1 $c];set Q [lindex $r2 $b];set M [lindex $arc $b]
 set target {};foreach o [dict get $g O] aa [dict get $g A] bb [dict get $g B] {lappend target [expr {$o+$center*($aa+$bb-2*$o)}]}
 set C [::Glassmesh::Mapping::node $target $sid];set PC [::Glassmesh::Mapping::spoke $P $C $b $sid];set QC [::Glassmesh::Mapping::spoke $Q $C $c $sid];set CM [::Glassmesh::Mapping::spoke $C $M $a $sid]
 ::Glassmesh::Mapping::patch $sid [lrange $r1 0 $c] $PC $QC [lrange $r2 0 $b]
 ::Glassmesh::Mapping::patch $sid [lrange $r1 $c end] [lrange $arc 0 $b] $CM $PC
 ::Glassmesh::Mapping::patch $sid $QC $CM [lreverse [lrange $arc $b end]] [lrange $r2 $b end]
 return [list $::Glassmesh::Mapping::elements $::Glassmesh::Mapping::internals]

}
proc ::Glassmesh::Mapping::qualityReport {frozen values threshold} {

    if {![string is double -strict $threshold] || !($threshold>0 && $threshold<=1)} {error "Invalid quality threshold"}
    if {![llength $frozen] || [llength $values]%2} {error "Empty element set or odd query payload"}
    set expected {}; set checked {}; set minimum 1.0; set below 0; set nonpositive 0
    foreach id $frozen {
        if {[dict exists $expected $id]} {error "Duplicate frozen element $id"}
        dict set expected $id 1
    }
    foreach {id jac} $values {
        if {![dict exists $expected $id] || [dict exists $checked $id]} {error "Unexpected or duplicate quality element $id"}
        if {![string is double -strict $jac] || [catch {expr {$jac>=-1e300 && $jac<=1e300}} finite] || !$finite} {error "Nonfinite quality value for $id"}
        dict set checked $id 1
        set minimum [expr {min($minimum,$jac)}]
        if {$jac<$threshold} {incr below}
        if {$jac<=0} {incr nonpositive}
    }
    if {[dict size $checked]!=[dict size $expected]} {error "Quality query omitted frozen elements"}
    return [dict create checked [dict size $checked] minimum $minimum below_threshold $below nonpositive $nonpositive passed [expr {$below==0 && $nonpositive==0}]]

}

proc ::Glassmesh::Mapping::validateParameters {} {
 set size $::Glassmesh::meshSize
 if {![string is double -strict $size] || [catch {expr {$size>0 && $size<Inf}} valid] || !$valid} {error "meshSize must be finite and positive"}
 # Size and factor only; actual radial lengths are checked when each chain is known.
 ::Glassmesh::cornerRadialSegmentCount $::Glassmesh::cornerSize $::Glassmesh::cornerSize
 ::Glassmesh::cornerArcPointCount 0 0 $::Glassmesh::cornerArcFactor 0
}
proc ::Glassmesh::Mapping::quality {es dimension {strict 1}} {
 *createmark elems 1 {*}$es
 set values [hm_getelemcheckvalues 1 $dimension jacobian]
 set q [::Glassmesh::Mapping::qualityReport $es $values $::Glassmesh::jacobian]
 if {[dict get $q nonpositive] || ($strict && ![dict get $q passed])} {
  set bad {}
  foreach {eid value} $values {if {$value<$::Glassmesh::jacobian} {lappend bad [list $eid $value]}}
  error "Native complete-inventory quality rejected: $q badElements=$bad"
 }
 return $q
}
proc ::Glassmesh::assertClosedSurface {es {allowVertexTouch 0}} {
    set conn [::Glassmesh::bandConnectivity $es]
    if {[dict size $conn]!=[llength $es]} {error "Incomplete surface topology inventory"}
    set uses {};set users {}
    dict for {e ns} $conn {
        if {[llength $ns]!=4} {error "Nonlinear/nonquad surface topology: $e"}
        foreach n $ns m [concat [lrange $ns 1 end] [list [lindex $ns 0]]] {
            set edge [lsort -integer [list $n $m]]
            dict incr uses $edge
            dict lappend users $edge $e
        }
    }
    set free 0;set nonmanifold 0
    dict for {edge count} $uses {
        if {$count==1} {incr free} elseif {$count!=2} {incr nonmanifold}
    }
    if {$free || $nonmanifold} {
        if {$allowVertexTouch && !$free && $nonmanifold<=4} {
            puts [list GLASSMESH_VERTEX_TOUCH_WARNING ELEMENTS [llength $es] NONMANIFOLD_EDGES $nonmanifold]
            return 0
        }
        set badEdges {};set freeDetails {}
        dict for {edge count} $uses {
            if {$count==1} {lappend freeDetails $edge}
            if {$count>2} {
                set detail {}
                foreach eid [dict get $users $edge] {lappend detail [list $eid [hm_getvalue elems id=$eid dataname=nodes]]}
                lappend badEdges [list $edge $count $detail]
            }
        }
        return -code error -errorcode {GLASSMESH SURFACE TOPOLOGY} "Surface is not closed/manifold: freeEdges=$free free=$freeDetails nonmanifoldEdges=$nonmanifold edges=$badEdges"
    }
    puts [list GLASSMESH_CLOSED_SURFACE ELEMENTS [llength $es] FREE_EDGES 0 NONMANIFOLD_EDGES 0]
}

proc ::Glassmesh::Mapping::clear {comp} {
 set sids {}
 if {[info exists ::Glassmesh::mappedFaces($comp)]} {lappend sids {*}$::Glassmesh::mappedFaces($comp)}
 if {[info exists ::Glassmesh::cachedSurfaces($comp)]} {lappend sids {*}$::Glassmesh::cachedSurfaces($comp)}
 foreach sid [lsort -unique $sids] {unset -nocomplain ::Glassmesh::mappedFaceElems($sid) ::Glassmesh::mappedFaceNodeCoords($sid)}
 unset -nocomplain ::Glassmesh::mappedFaces($comp) ::Glassmesh::mappedReady($comp) ::Glassmesh::cachedSurfaces($comp)
}
proc ::Glassmesh::Mapping::requireCache {comp} {
 if {![info exists ::Glassmesh::mappedReady($comp)]} {
  error "Mapped surface cache unavailable for $comp (cold reload/reset is not resumable). Rebuild from the original solid; no CAD-association fallback is safe."
 }
 *createmark elems 1 "by comp" $comp;set live {};foreach e [hm_getmark elems 1] {dict set live $e 1}
 set sids $::Glassmesh::mappedFaces($comp)
 if {[info exists ::Glassmesh::cachedSurfaces($comp)]} {lappend sids {*}$::Glassmesh::cachedSurfaces($comp)}
 foreach sid [lsort -unique $sids] {
  if {![info exists ::Glassmesh::mappedFaceElems($sid)]} {error "Mapped face cache missing: $sid"}
  foreach e $::Glassmesh::mappedFaceElems($sid) {if {![dict exists $live $e]} {error "Mapped face cache stale: $sid element $e"}}
 }
}
proc ::Glassmesh::Mapping::replace {comp} {
 # Native remeshCornerPlane already repaired the interiors before projection.
 # Preserve those elements and their exact copy topology; do not rebuild again.
 if {[info exists ::Glassmesh::pairTopElems($comp)]} {
  set nativeCache {};set sides [concat $::Glassmesh::cornerPlaneTop($comp) $::Glassmesh::cornerPlaneBottom($comp)]
  foreach sid $sides {
   if {![info exists ::Glassmesh::mappedFaceElems($sid)]} {error "Missing native corner cache $sid"}
   set es $::Glassmesh::mappedFaceElems($sid)
   if {![llength $es]} {error "Empty native corner cache $sid"}
   set q [::Glassmesh::qualitySummary [::Glassmesh::qualitySnapshot $es]]
   if {![dict get $q passed]} {puts [list GLASSMESH_CORNER_CACHE_QUALITY_WARNING SURFACE $sid QUALITY $q]}
   dict set nativeCache $sid $es
  }
  *createmark elems 1 "by comp" $comp;set all [hm_getmark elems 1]
  foreach e $all {if {[hm_getvalue elems id=$e dataname=config]!=104} {error "Nonquad complete native surface $e"}}
   set allConn [::Glassmesh::bandConnectivity $all]
   *createmark surfaces 1 "by comp" $comp
   foreach sid [hm_getmark surfaces 1] {
    set es [::Glassmesh::shellElems $comp [list $sid]]
    if {![llength $es]} {continue}
    set values [::Glassmesh::qualitySnapshot $es];set needsRepair 0
    dict for {e value} $values {if {$value<$::Glassmesh::jacobian} {set needsRepair 1;break}}
    if {$needsRepair} {puts [list GLASSMESH_SHELL_REPAIR_SKIPPED COMP $comp SURFACE $sid]}
   }
  set qr [::Glassmesh::qualitySummary [::Glassmesh::qualitySnapshot $all]]
  if {[info exists ::Glassmesh::fragmentedCorner] && $::Glassmesh::fragmentedCorner} {
   ::Glassmesh::assertClosedSurface $all 1
  } else {
   ::Glassmesh::assertClosedSurface $all
  }
  if {![dict get $qr passed]} {puts [list GLASSMESH_SHELL_QUALITY_WARNING COMP $comp QUALITY $qr]}
  set ::Glassmesh::mappedFaces($comp) $sides
  set ::Glassmesh::mappedReady($comp) 1
  puts [list GLASSMESH_MAPPING_COMPLETE COMP $comp QUALITY $qr NATIVE_REUSE 1]
  return
 }
 ::Glassmesh::Mapping::validateParameters
 *currentcollector components $comp
 *createmark elems 1 "by comp" $comp;set frozen [hm_getmark elems 1]
 set oldCache {};set target {};set originalConn {};set originalCoords {}
 foreach e $frozen {
  set ns [hm_getvalue elems id=$e dataname=nodes];dict set originalConn $e $ns
  foreach n $ns {dict set originalCoords $n [::Glassmesh::Mapping::xyz $n]}
 }
 set tops $::Glassmesh::cornerPlaneTop($comp);set bottoms $::Glassmesh::cornerPlaneBottom($comp)
 if {![llength $tops] || [llength $tops]!=[llength $bottoms]} {error "Corner plane pair classification is incomplete"}
 foreach sid [concat $tops $bottoms] {
  set es [::Glassmesh::shellElems $comp [list $sid]]
  if {![llength $es]} {error "Missing native seed for corner $sid"}
  dict set oldCache $sid $es;foreach e $es {dict set target $e 1}
 }
 set neighbor {};set neighborNodes {}
 foreach e $frozen {
  if {![dict exists $target $e]} {
   lappend neighbor $e;foreach n [dict get $originalConn $e] {dict set neighborNodes $n [dict get $originalCoords $n]}
  }
 }
 *createmark elems 1 {*}$neighbor;set neighborQuality [hm_getelemcheckvalues 1 2 jacobian]
 set newCache {};set allfixed {};set newInternal {};set newAll {}
 foreach top $tops bottom $bottoms {
  set tg [::Glassmesh::Mapping::chains $top [dict get $oldCache $top]]
  set bg [::Glassmesh::Mapping::chains $bottom [dict get $oldCache $bottom]]
  lassign [::Glassmesh::Mapping::build $top $tg .45] topNew topInternal
  set map {};set used {};set pairMax 0.
  set swap [expr {[::Glassmesh::Mapping::dist [lrange [dict get $tg A] 0 1] [lrange [dict get $bg B] 0 1]]<[::Glassmesh::Mapping::dist [lrange [dict get $tg A] 0 1] [lrange [dict get $bg A] 0 1]]}]
  foreach tc {r1 r2 arc} bc [expr {$swap ? {r2 r1 arc} : {r1 r2 arc}}] {
   set tn [dict get $tg $tc];set bn [dict get $bg $bc]
   if {$swap && $tc eq "arc"} {set bn [lreverse $bn]}
   if {[llength $tn]!=[llength $bn]} {error "Semantic upper/lower chain length mismatch"}
   foreach n $tn m $bn {
    set p [::Glassmesh::Mapping::xyz $n];set q [::Glassmesh::Mapping::xyz $m]
    set pairMax [expr {max($pairMax,[::Glassmesh::Mapping::dist [lrange $p 0 1] [lrange $q 0 1]])}]
    if {[dict exists $map $n] && [dict get $map $n]!=$m} {error "Conflicting semantic boundary bijection"}
    dict set map $n $m;dict set used $m 1
   }
  }
  if {[dict size $map]!=[dict size [dict get $tg fixed]] || [dict size $used]!=[dict size [dict get $bg fixed]] || $pairMax>.001} {error "Semantic bottom correspondence fails"}
  set bottomInternal {}
  dict for {n sid} $topInternal {
   if {[dict exists $map $n]} continue
   set p [::Glassmesh::Mapping::xyz $n];set q [lrange [hm_getsurfacenormalatcoordinate $bottom {*}$p] 0 2]
   *createnode {*}$q 0 0 0;set m [hm_latestentityid nodes];dict set map $n $m;dict set bottomInternal $m $bottom
  }
  set bottomNew {}
  foreach e $topNew {
   set ns {};foreach n [hm_getvalue elems id=$e dataname=nodes] {lappend ns [dict get $map $n]}
   *createlist nodes 1 {*}[lreverse $ns];*createelement 104 1 1 0;lappend bottomNew [hm_latestentityid elems]
  }
  foreach sid [list $top $bottom] g [list $tg $bg] es [list $topNew $bottomNew] internal [list $topInternal $bottomInternal] {
   set qr [::Glassmesh::qualitySummary [::Glassmesh::qualitySnapshot $es]]
   if {![dict get $qr passed]} {puts [list GLASSMESH_MAPPED_FACE_QUALITY_WARNING SURFACE $sid QUALITY $qr]}
   set edges {};foreach edge [::Glassmesh::meshFreeEdges [::Glassmesh::bandConnectivity $es]] {lappend edges [lsort -integer $edge]}
   if {[lsort $edges] ne [lsort [dict get $g outline]]} {error "Boundary edge topology changed: $sid"}
   dict for {n p} [dict get $g fixed] {if {[::Glassmesh::Mapping::xyz $n] ne $p} {error "Fixed native boundary moved: $sid/$n"};dict set allfixed $n $p}
   dict for {n s} $internal {dict set newInternal $n $s}
   dict set newCache $sid $es;lappend newAll {*}$es
   puts [list GLASSMESH_MAPPING SID $sid QUALITY $qr FIXED_BOUNDARY_NODES [dict size [dict get $g fixed]] BOUNDARY_DRIFT 0]
  }
 }
 # Every paired candidate passed before deleting any seed element.
 *createmark elems 1 {*}[dict keys $target];*deletemark elems 1
 set actual [concat $neighbor $newAll]
 *createmark elems 1 "by comp" $comp
 if {[lsort -integer [hm_getmark elems 1]] ne [lsort -integer $actual]} {error "Full mapped surface inventory mismatch"}
 foreach e $actual {if {[hm_getvalue elems id=$e dataname=config]!=104} {error "Non-quad in final mapped surface: $e"}}
 set qr [::Glassmesh::qualitySummary [::Glassmesh::qualitySnapshot $actual]]
 if {![dict get $qr passed]} {puts [list GLASSMESH_FINAL_MAPPED_QUALITY_WARNING COMP $comp QUALITY $qr]}
 dict for {n p} $neighborNodes {if {[::Glassmesh::Mapping::xyz $n] ne $p} {error "Neighbor coordinate changed: $n"}}
 foreach e $neighbor {if {[hm_getvalue elems id=$e dataname=nodes] ne [dict get $originalConn $e]} {error "Neighbor connectivity changed: $e"}}
 *createmark elems 1 {*}$neighbor
 if {[hm_getelemcheckvalues 1 2 jacobian] ne $neighborQuality} {error "Frozen neighbor Jacobian changed"}
 dict for {n p} $allfixed {if {[::Glassmesh::Mapping::xyz $n] ne $p} {error "Fixed boundary changed: $n"}}
 set cadMax 0.
 dict for {n s} $newInternal {
  set p [::Glassmesh::Mapping::xyz $n];set q [lrange [hm_getsurfacenormalatcoordinate $s {*}$p] 0 2]
  set cadMax [expr {max($cadMax,[::Glassmesh::Mapping::dist $p $q])}]
 }
 if {$cadMax>1e-5} {error "Interior CAD projection fails: $cadMax"}
 dict for {sid es} $newCache {::Glassmesh::cacheSurfaceMesh $comp $sid $es}
 set ::Glassmesh::mappedFaces($comp) [dict keys $newCache]
 set ::Glassmesh::mappedReady($comp) 1
 puts [list GLASSMESH_MAPPING_COMPLETE COMP $comp QUALITY $qr NEIGHBORS_UNCHANGED 1 INTERNAL_CAD_MAX $cadMax]
}
# Refresh lower mapped-face IDs when the downstream complete-shell pairing replaces them.
proc ::Glassmesh::Mapping::updateCopies {comp copyMap} {
 if {![info exists ::Glassmesh::mappedReady($comp)]} {
  set hasCache 0
  foreach top $::Glassmesh::cornerPlaneTop($comp) {
   if {[info exists ::Glassmesh::mappedFaceElems($top)]} {set hasCache 1;break}
  }
  if {!$hasCache} {return}
 }
 foreach top $::Glassmesh::cornerPlaneTop($comp) bottom $::Glassmesh::cornerPlaneBottom($comp) {
  if {![info exists ::Glassmesh::mappedFaceElems($top)]} {continue}
  set es {};foreach e $::Glassmesh::mappedFaceElems($top) {
   if {![dict exists $copyMap $e]} {error "Mapped corner lost from complete-shell copy: $top/$e"}
   lappend es [dict get $copyMap $e]
  }
  ::Glassmesh::cacheSurfaceMesh $comp $bottom $es
 }
 # Complete-shell pairing may delete non-corner lower-face inventories.
 # Invalidate those optional caches instead of returning stale element IDs.
 if {[info exists ::Glassmesh::cachedSurfaces($comp)]} {
  *createmark elems 1 "by comp" $comp;set live {};foreach e [hm_getmark elems 1] {dict set live $e 1}
  set keep {}
  foreach sid $::Glassmesh::cachedSurfaces($comp) {
   if {![info exists ::Glassmesh::mappedFaceElems($sid)]} continue
   set valid 1
   foreach e $::Glassmesh::mappedFaceElems($sid) {if {![dict exists $live $e]} {set valid 0;break}}
   if {$valid} {lappend keep $sid} else {unset ::Glassmesh::mappedFaceElems($sid)}
  }
  set ::Glassmesh::cachedSurfaces($comp) $keep
 }
}
proc ::Glassmesh::Mapping::finalAudit {original work} {
 *createmark elems 1 "by comp" $work
 if {[llength [hm_getmark elems 1]]} {error "Work elements remain before cleanup"}
 *createmark elems 1 "by comp" [::Glassmesh::coatCompName];set coat [hm_getmark elems 1]
 set q [::Glassmesh::qualitySummary [::Glassmesh::qualitySnapshot $coat]]
 if {![dict get $q passed]} {puts [list GLASSMESH_FINAL_COAT_QUALITY_WARNING QUALITY $q]}
 puts "GLASSMESH_FINAL_AUDIT_STAGE sets"
 set assigned {}
 foreach label {BLF BLB BLE BRF BRB BRE TLF TLB TLE TRF TRB TRE EDGE SURFACE} {
  set id [hm_getvalue sets name=[::Glassmesh::setName $label] dataname=id]
  set es [hm_getvalue sets id=$id dataname=ids]
  if {![llength $es]} {error "Empty final set: $label"}
  foreach e $es {if {[dict exists $assigned $e]} {error "Duplicate final set member: $e"};dict set assigned $e 1}
 }
 if {[lsort -integer [dict keys $assigned]] ne [lsort -integer $coat]} {error "Final 14 sets do not exactly partition actual coating shells"}
 puts "GLASSMESH_FINAL_AUDIT_STAGE volumes"
 *createmark elems 1 "by comp" $original;set volumes [hm_getmark elems 1]
 *createmark elems 1 {*}$volumes
 set configs [hm_getvalue elems mark=1 dataname=config]
 if {[llength [lsort -unique -integer $configs]]!=1 || [lindex $configs 0]!=208} {error "Non-hex final volume detected"}
 set volumeValues [hm_getelemcheckvalues 1 3 jacobian]
 set vq [::Glassmesh::Mapping::qualityReport $volumes $volumeValues $::Glassmesh::jacobian]
 puts "GLASSMESH_FINAL_AUDIT_STAGE volume_quality"
 set solidNodes {}
 foreach nodeRow [hm_getvalue elems mark=1 dataname=nodes] {foreach n $nodeRow {dict set solidNodes $n 1}}
 *createmark elems 1 {*}$coat
 set missing {}
 foreach nodeRow [hm_getvalue elems mark=1 dataname=nodes] {foreach n $nodeRow {if {![dict exists $solidNodes $n]} {dict set missing $n 1}}}
 if {[dict size $missing]} {error "Final uncoupled coating nodes: [dict size $missing]"}
 puts "GLASSMESH_FINAL_AUDIT_STAGE complete"
 puts [list GLASSMESH_FINAL SHELL $q VOLUME $vq SETS 14 EXACT_PARTITION 1 UNCOUPLED 0]
 if {[dict get $vq nonpositive]} {puts [list GLASSMESH_VOLUME_NONPOSITIVE_WARNING COUNT [dict get $vq nonpositive] MIN_JACOBIAN [dict get $vq minimum]]}
 if {[dict get $vq below_threshold]} {puts [list GLASSMESH_QUALITY_WARNING BELOW_THRESHOLD [dict get $vq below_threshold] THRESHOLD $::Glassmesh::jacobian]}
}
