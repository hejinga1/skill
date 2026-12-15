if {![info exists ::__TIE_MANAGE_UTF8_RELOADED__] && [info script] ne ""} {
    set ::__TIE_MANAGE_UTF8_RELOADED__ 1
    set __tie_manage_rc [catch {source -encoding utf-8 [info script]} __tie_manage_msg __tie_manage_opts]
    unset -nocomplain ::__TIE_MANAGE_UTF8_RELOADED__
    if {$__tie_manage_rc} { return -options $__tie_manage_opts $__tie_manage_msg }
    unset -nocomplain __tie_manage_rc __tie_manage_msg __tie_manage_opts
    return
}
encoding system utf-8

namespace eval ::AutoTie {
    variable autotolerance 0.03
    variable manualtolerance 0.03
    variable SelectedMasterComp ""
    variable SelectedSlaveComp ""
    variable AllTieInfo {}
    variable searchKey ""
    variable lastClickRow -1
    variable listFrame ""
    variable contentFrame ""
    variable selectedCompList {}
}

proc ::AutoTie::FocusMainWindow {} {
    if {![winfo exists .tie]} { return }
    catch {wm deiconify .tie}
    catch {raise .tie}
    catch {focus -force .tie}
}

proc ::AutoTie::MessageBox {args} {
    if {[winfo exists .tie] && [lsearch -exact $args -parent] < 0} {
        set args [linsert $args 0 -parent .tie]
    }
    set result [tk_messageBox {*}$args]
    ::AutoTie::FocusMainWindow
    return $result
}

proc ::AutoTie::IsValidTolerance {value} {
    set value [string trim $value]
    if {![string is double -strict $value]} { return 0 }
    if {[regexp -nocase {^(?:nan|[+-]?inf(?:inity)?)$} $value]} { return 0 }
    if {[catch {expr {double($value) >= 0.0}} valid]} { return 0 }
    return $valid
}

proc ::AutoTie::ValidateTolerance {value} {
    if {![::AutoTie::IsValidTolerance $value]} {
        ::AutoTie::MessageBox -icon warning -message "\u8bf7\u8f93\u5165\u5927\u4e8e\u7b49\u4e8e0\u7684\u6570\u5b57\u5bb9\u5dee\u503c"
        return 0
    }
    return 1
}

proc ::AutoTie::ResetState {} {
    set ::AutoTie::autotolerance 0.03
    set ::AutoTie::manualtolerance 0.03
    set ::AutoTie::SelectedMasterComp ""
    set ::AutoTie::SelectedSlaveComp ""
    set ::AutoTie::AllTieInfo {}
    set ::AutoTie::searchKey ""
    set ::AutoTie::lastClickRow -1
    set ::AutoTie::listFrame ""
    set ::AutoTie::contentFrame ""
    set ::AutoTie::selectedCompList {}
    catch {array unset ::AutoTie::rowSelected}
    foreach name [info vars ::AutoTie::data_*] {
        unset -nocomplain $name
    }
    foreach name [info vars ::AutoTie::tol_temp_*] {
        unset -nocomplain $name
    }
}

proc ::AutoTie::ClosePanel {} {
    catch {destroy .tie}
    ::AutoTie::ResetState
}

proc ::AutoTie::CreateUserPanel {} {
    catch {destroy .tie}
    ::AutoTie::ResetState
    toplevel .tie
    wm geometry .tie "1200x900"
    wm title .tie "Tie管理器"
    wm resizable .tie 1 1
    wm protocol .tie WM_DELETE_WINDOW ::AutoTie::ClosePanel
    grid rowconfigure .tie 0 -weight 1
    grid columnconfigure .tie 0 -weight 1
    return .tie
}

proc ::AutoTie::WithBlockedMessages {script} {
    set code [catch {
        *setoption block_messages=1
        uplevel 1 $script
    } result options]
    catch {*setoption block_messages=0}
    if {$code} {
        return -options $options $result
    }
    return $result
}

proc ::AutoTie::toggleRow {frame row} {
    variable rowSelected
    set currentlySelected 0
    if {[info exists rowSelected($row)]} {
        set currentlySelected $rowSelected($row)
    }
    set rowSelected($row) [expr {!$currentlySelected}]
    set bg [expr {$row%2 ? "#f8f8f8" : "white"}]
    if {$rowSelected($row)} { set bg "#b0e0ff" }
    foreach w [grid slaves $frame -row $row] {
        if {[winfo class $w] in {Label Entry}} {
            $w configure -bg $bg
            catch {$w configure -readonlybackground $bg}
        }
    }
}

proc ::AutoTie::handleRowClick {frame row state} {
    variable lastClickRow
    set shiftPressed [expr {($state & 1) != 0}]
    if {![info exists lastClickRow] || $lastClickRow < 0 || !$shiftPressed} {
        ::AutoTie::toggleRow $frame $row
        set lastClickRow $row
    } else {
        ::AutoTie::selectRange $frame $lastClickRow $row
    }
}

proc ::AutoTie::selectRange {frame row1 row2} {
    variable rowSelected
    array unset rowSelected
    set min [expr {$row1 < $row2 ? $row1 : $row2}]
    set max [expr {$row1 < $row2 ? $row2 : $row1}]
    for {set r $min} {$r <= $max} {incr r} {
        set rowSelected($r) 1
    }
    ::AutoTie::refreshRowColors $frame
}

proc ::AutoTie::refreshRowColors {frame} {
    variable rowSelected
    variable contentFrame
    set row 0
    while {1} {
        set lbl "$contentFrame.entry$row,1"
        if {![winfo exists $lbl]} break
        set selected 0
        if {[info exists rowSelected($row)]} {
            set selected $rowSelected($row)
        }
        set bg [expr {$row%2 ? "#f8f8f8" : "white"}]
        if {$selected} { set bg "#b0e0ff" }
        foreach w [grid slaves $frame -row $row] {
            if {[winfo class $w] in {Label Entry}} {
                $w configure -bg $bg
                catch {$w configure -readonlybackground $bg}
            }
        }
        incr row
    }
}

proc ::AutoTie::getSelected {} {
    variable rowSelected
    variable contentFrame
    set res {}
    set row 0
    while {1} {
        set e "$contentFrame.entry$row,1"
        if {![winfo exists $e]} break
        if {[info exists rowSelected($row)] && $rowSelected($row)} {
            lappend res [$e get]
        }
        incr row
    }
    return $res
}

proc ::AutoTie::updateTolerance {row tieName} {
    variable contentFrame
    set entry "$contentFrame.entry$row,5"
    if {![winfo exists $entry]} return
    set newTol [$entry get]
    if {![::AutoTie::ValidateTolerance $newTol]} { return }
    *createmark groups 1 $tieName
    set gid [hm_getmark groups 1]
    if {$gid != 0} {
        *setvalue groups id=$gid STATUS=2 146=$newTol
    }
}
proc ::AutoTie::SwapMasterSlave {names} {
    *createmark sets 1 all
    set allSetIdList [hm_getmark sets 1]
    *createmark comps 1 all
    set allCompIdList [hm_getmark comps 1]
    foreach name $names {
        *createmark groups 1 $name
        set gid [hm_getmark groups 1]
        if {$gid != 0} {
            set status [hm_getvalue group id=$gid dataname=3062]
            if { $status == 0 } {
                set group_masterSetId [hm_getvalue group id=$gid dataname=masterentityids]
                set group_slaverSetId [hm_getvalue group id=$gid dataname=slaveentityids]
                if { $group_masterSetId in $allSetIdList && $group_slaverSetId in $allSetIdList } {
                    set masterType [hm_getvalue sets id=$group_masterSetId dataname=cardimage]
                    set slaveType [hm_getvalue sets id=$group_slaverSetId dataname=cardimage]
                    if {$masterType == "SURFACE_ELEMENT" && $slaveType == "SURFACE_ELEMENT"} {
                        *setvalue groups id=$gid masterentityids={sets $group_slaverSetId}
                        *setvalue groups id=$gid slaveentityids={sets $group_masterSetId}
                    }
                }
            } elseif { $status == 1 } {
                set group_masterSetId [hm_getvalue group id=$gid dataname=masterentityids]
                set group_slaverSetId [hm_getvalue group id=$gid dataname=slaveentityids]
                if { $group_masterSetId in $allCompIdList && $group_slaverSetId in $allCompIdList } {
                    set group_masterName [hm_getvalue comps id=$group_masterSetId dataname=name]
                    set group_slaverName [hm_getvalue comps id=$group_slaverSetId dataname=name]
                    *setvalue groups id=$gid masterentityids={comps $group_slaverSetId}
                    *setvalue groups id=$gid slaveentityids={comps $group_masterSetId}
                    *setvalue groups id=$gid name="M:$group_slaverName-S:$group_masterName"
                }
            }
        }
    }
}

proc ::AutoTie::getAllTieIds {} {
    *createmark groups 1 "all"
    set ids [hm_getmark groups 1]
    set res {}
    foreach id $ids {
        if {[hm_getvalue groups id=$id dataname=cardimage] eq "TIE"} { lappend res $id }
    }
    return $res
}

proc ::AutoTie::emptyTieIds {} {
    set res {}
    foreach id [::AutoTie::getAllTieIds] {
        set mid [hm_getvalue group id=$id dataname=masterentityids]
        set sid [hm_getvalue group id=$id dataname=slaveentityids]
        if {$mid eq "" || $sid eq ""} { lappend res $id }
    }
    return $res
}

proc ::AutoTie::manualSelectComp {} {
    *clearmark comps 1
    *createmarkpanel comps 1 "请选择组件"
    set ids [hm_getmark comps 1]

    if {[winfo exists .tie]} {
        wm deiconify .tie
        raise .tie
        focus .tie
    }

    if {[llength $ids] == 0} {
        ::AutoTie::MessageBox -message "请选择组件"
        return ""
    }

    set nameList [list]
    foreach id $ids {
        lappend nameList [hm_entityinfo name comps $id -byid]
    }

    if {[llength $nameList] == 1} {
        return [lindex $nameList 0]
    } else {
        return $nameList
    }
}

proc ::AutoTie::autoSelectComps {} {
    *clearmark comps 1
    *createmarkpanel comps 1 "请选择组件（至少两个）"
    set ids [hm_getmark comps 1]
    if {[winfo exists .tie]} {
        wm deiconify .tie
        raise .tie
        focus .tie
    }
    if {[llength $ids] < 2} {
        ::AutoTie::MessageBox -message "请至少选择两个组件"
        return {}
    }
    return $ids
}

proc ::AutoTie::TieSegment {masterName slaveName} {
    if {$masterName eq "" || $slaveName eq ""} {
        ::AutoTie::MessageBox -message "\u8bf7\u5206\u522b\u9009\u62e9\u4e00\u4e2a\u4e3b\u9762\u7ec4\u4ef6\u548c\u4e00\u4e2a\u4ece\u9762\u7ec4\u4ef6"
        return {}
    }

    set masterId ""
    set slaveId ""
    if {[catch {set masterId [hm_getvalue comps name=$masterName dataname=id]}] ||
        $masterId eq "" || [llength $masterId] != 1 ||
        [catch {set slaveId [hm_getvalue comps name=$slaveName dataname=id]}] ||
        $slaveId eq "" || [llength $slaveId] != 1} {
        ::AutoTie::MessageBox -message "\u4e3b\u9762\u548c\u4ece\u9762\u5404\u53ea\u80fd\u9009\u62e9\u4e00\u4e2a\u6709\u6548\u7ec4\u4ef6"
        return {}
    }
    if {$masterId eq $slaveId} {
        ::AutoTie::MessageBox -message "\u4e3b\u9762\u548c\u4ece\u9762\u4e0d\u80fd\u9009\u62e9\u540c\u4e00\u7ec4\u4ef6"
        return {}
    }
    if {[llength [::AutoTie::findExistingTieIds $masterName $slaveName]] > 0} {
        ::AutoTie::MessageBox -message "\u5df2\u5b58\u5728\u76f8\u540cTie\uff0c\u5df2\u8df3\u8fc7"
        return {}
    }

    set complist [list $masterId $slaveId]
    set beforeTieIds [::AutoTie::getAllTieIds]
    hm_usermessage "Tie(segment)\u751f\u6210\u4e2d"
    *createmark components 2 {*}$complist
    *detectandcreateface2facecontacts components 2 $::AutoTie::manualtolerance 30 0 1 0 1 0 0 0 0 0 0 0 0 1 0 0 0

    set newTieIds {}
    set unresolvedTieIds {}
    set expectedMasterSetName "CSurf_$masterName"
    set expectedSlaveSetName "CSurf_$slaveName"
    foreach Tieid [::AutoTie::getAllTieIds] {
        if {[lsearch -exact $beforeTieIds $Tieid] != -1} { continue }
        lappend newTieIds $Tieid
        *setvalue groups id=$Tieid STATUS=2 329=2
        *setvalue groups id=$Tieid STATUS=2 146=$::AutoTie::manualtolerance
        *setvalue groups id=$Tieid STATUS=2 321=1
        *setvalue groups id=$Tieid STATUS=2 322="NO"
        *setvalue groups id=$Tieid STATUS=2 2744=1
        *setvalue groups id=$Tieid STATUS=2 2745="SURFACE TO SURFACE"
        *setvalue groups id=$Tieid name="M:$masterName-S:$slaveName"

        set currentMasterSetId [hm_getvalue group id=$Tieid dataname=masterentityids]
        set currentSlaveSetId [hm_getvalue group id=$Tieid dataname=slaveentityids]
        if {$currentMasterSetId eq "" || $currentSlaveSetId eq "" ||
            [catch {set currentMasterSetName [hm_getvalue set_segment id=$currentMasterSetId dataname=name]}] ||
            [catch {set currentSlaveSetName [hm_getvalue set_segment id=$currentSlaveSetId dataname=name]}]} {
            lappend unresolvedTieIds $Tieid
            continue
        }

        if {$currentMasterSetName eq $expectedMasterSetName &&
            $currentSlaveSetName eq $expectedSlaveSetName} {
            set targetMasterSetId $currentMasterSetId
            set targetSlaveSetId $currentSlaveSetId
        } elseif {$currentMasterSetName eq $expectedSlaveSetName &&
                  $currentSlaveSetName eq $expectedMasterSetName} {
            set targetMasterSetId $currentSlaveSetId
            set targetSlaveSetId $currentMasterSetId
        } else {
            lappend unresolvedTieIds $Tieid
            continue
        }
        *setvalue groups id=$Tieid masterentityids={sets $targetMasterSetId}
        *setvalue groups id=$Tieid slaveentityids={sets $targetSlaveSetId}
    }
    hm_usermessage "Tie(segment)\u751f\u6210\u5b8c\u6210"
    if {[llength $unresolvedTieIds] > 0} {
        ::AutoTie::MessageBox -icon warning -message "\u4ee5\u4e0b\u65b0Tie\u65e0\u6cd5\u6839\u636eCSurf_\u7ec4\u4ef6\u540d\u786e\u5b9a\u4e3b\u4ece\u9762\uff0c\u672a\u4fee\u6539\u5176\u4e3b\u4eceset\uff1a[join $unresolvedTieIds {, }]"
    }
    return $newTieIds
}

proc ::AutoTie::RunTieSegment {} {
    if {![::AutoTie::ValidateTolerance $::AutoTie::manualtolerance]} { return }
    set newTieIds [::AutoTie::WithBlockedMessages {
        set createdTieIds [::AutoTie::TieSegment $::AutoTie::SelectedMasterComp $::AutoTie::SelectedSlaveComp]
        if {[llength $createdTieIds] > 0} { ::AutoTie::refreshList }
        set createdTieIds
    }]
    if {[llength $newTieIds] > 0} {
        set ::AutoTie::SelectedMasterComp ""
        set ::AutoTie::SelectedSlaveComp ""
    }
    ::AutoTie::FocusMainWindow
}

proc ::AutoTie::getListData {ids {updateCache 1}} {
    if {[llength $ids] == 0} {
        if {$updateCache} {
            set ::AutoTie::AllTieInfo {}
        }
        return {}
    }
    set data {}
    foreach id $ids {
        set tie [hm_getvalue group id=$id dataname=name]
        set mid [hm_getvalue group id=$id dataname=masterentityids]
        set sid [hm_getvalue group id=$id dataname=slaveentityids]
        set status [hm_getvalue group id=$id dataname=3062]
        if {$mid ne ""} {
            if { $status == 1 } {
                if { [catch {set master [hm_getvalue component id=$mid dataname=name]}] } {
                    set master "未知类型"
                }
            } elseif { $status == 0 } {
                if { [catch {set master [hm_getvalue sets id=$mid dataname=name]}] } {
                    set master "未知类型"
                }
            } else {
                set master "未知类型"
            }
        } else {
            set master "未设置"
        }
        if {$sid ne ""} {
            if { $status == 1 } {
                if { [catch {set slave [hm_getvalue component id=$sid dataname=name]}] } {
                    set slave "未知类型"
                }
            } elseif { $status == 0 } {
                if { [catch {set slave [hm_getvalue sets id=$sid dataname=name]}] } {
                    set slave "未知类型"
                }
            } else {
                set slave "未知类型"
            }
        } else {
            set slave "未设置"
        }
        set type [hm_getvalue group id=$id dataname=cardimage]
        set tol  [hm_getvalue group id=$id dataname=146]
        lappend data [list $tie $master $slave $type $tol]
    }
    if {$updateCache} {
        set ::AutoTie::AllTieInfo $data
    }
    return $data
}

proc ::AutoTie::clearList {} {
    variable rowSelected
    variable lastClickRow -1
    variable listFrame
    variable contentFrame
    if {$contentFrame ne "" && [winfo exists $contentFrame]} {
        destroy $contentFrame
    }
    set contentFrame [frame $listFrame.canvas.content]
    $listFrame.canvas create window 0 0 -anchor nw -window $contentFrame -tags content
    catch {array unset rowSelected}
}

proc ::AutoTie::normalizeTieComponentName {name} {
    if {[string first "CSurf_" $name] == 0} {
        return [string range $name 6 end]
    }
    return $name
}

proc ::AutoTie::resolveTieComponentName {surfaceName} {
    set candidate [::AutoTie::normalizeTieComponentName $surfaceName]
    if {$candidate eq ""} { return "" }

    # 优先保留组件本身合法的“_数字”结尾；只有完整名称不存在时，
    # 才剥离 HyperMesh 为重名 CSurf 自动追加的 _1、_2... 后缀。
    set current $candidate
    while {$current ne ""} {
        set compIds {}
        if {![catch {set compIds [hm_getvalue comps name=$current dataname=id]}] &&
            [llength $compIds] == 1} {
            return $current
        }
        if {![regexp {^(.*)_[0-9]+$} $current -> baseName] ||
            $baseName eq "" || $baseName eq $current} {
            break
        }
        set current $baseName
    }
    return ""
}

proc ::AutoTie::getTieComponentPairFromName {tieName} {
    if {[string first "M:" $tieName] != 0} { return {} }
    set separatorIndex [string first "-S:" $tieName 2]
    if {$separatorIndex < 0} { return {} }

    set masterName [::AutoTie::resolveTieComponentName \
        [string range $tieName 2 [expr {$separatorIndex - 1}]]]
    set slaveName [::AutoTie::resolveTieComponentName \
        [string range $tieName [expr {$separatorIndex + 3}] end]]
    if {$masterName eq "" || $slaveName eq ""} { return {} }
    return [list $masterName $slaveName]
}

proc ::AutoTie::getTieComponentPair {Tieid} {
    if {[catch {set status [hm_getvalue group id=$Tieid dataname=3062]}] ||
        [catch {set masterId [hm_getvalue group id=$Tieid dataname=masterentityids]}] ||
        [catch {set slaveId [hm_getvalue group id=$Tieid dataname=slaveentityids]}] ||
        $masterId eq "" || $slaveId eq ""} {
        return {}
    }

    switch -- $status {
        0 {
            # 保留表面型 Tie 的既有名称映射；调用方另行预检表面集合。
            if {![catch {set tieName [hm_getvalue group id=$Tieid dataname=name]}]} {
                set pair [::AutoTie::getTieComponentPairFromName $tieName]
                if {[llength $pair] == 2} { return $pair }
            }
            if {[catch {set masterName [hm_getvalue set_segment id=$masterId dataname=name]}] ||
                [catch {set slaveName [hm_getvalue set_segment id=$slaveId dataname=name]}]} {
                return {}
            }
            set masterName [::AutoTie::resolveTieComponentName $masterName]
            set slaveName [::AutoTie::resolveTieComponentName $slaveName]
        }
        1 {
            # Component Tie 以数据库主从引用为准，旧名称不得参与查重/删除。
            # 引用读取失败时不能回退到名称，否则可能误删另一条有效连接。
            if {[llength $masterId] != 1 || [llength $slaveId] != 1} { return {} }
            if {[catch {set masterName [hm_getvalue comps id=$masterId dataname=name]}] ||
                [catch {set slaveName [hm_getvalue comps id=$slaveId dataname=name]}]} {
                return {}
            }
        }
        default {
            return {}
        }
    }

    if {$masterName eq "" || $slaveName eq "" ||
        [catch {set masterCompId [hm_getvalue comps name=$masterName dataname=id]}] ||
        [catch {set slaveCompId [hm_getvalue comps name=$slaveName dataname=id]}] ||
        [llength $masterCompId] != 1 || [llength $slaveCompId] != 1} {
        return {}
    }
    return [list $masterName $slaveName]
}

proc ::AutoTie::getTiePairKey {masterName slaveName} {
    set masterName [::AutoTie::normalizeTieComponentName $masterName]
    set slaveName [::AutoTie::normalizeTieComponentName $slaveName]
    if {$masterName eq "" || $slaveName eq ""} { return {} }
    return [lsort -dictionary [list $masterName $slaveName]]
}

proc ::AutoTie::findExistingTieIds {masterName slaveName {excludeIds {}}} {
    set targetKey [::AutoTie::getTiePairKey $masterName $slaveName]
    if {[llength $targetKey] != 2} { return {} }

    set matchingIds {}
    foreach Tieid [::AutoTie::getAllTieIds] {
        if {[lsearch -exact $excludeIds $Tieid] != -1} { continue }
        set pair [::AutoTie::getTieComponentPair $Tieid]
        if {[llength $pair] != 2} { continue }
        if {[::AutoTie::getTiePairKey {*}$pair] eq $targetKey} {
            lappend matchingIds $Tieid
        }
    }
    return $matchingIds
}

proc ::AutoTie::deleteUnreferencedSegmentSets {candidateSetIds} {
    if {[llength $candidateSetIds] == 0} { return }

    set orphanSetIds {}
    foreach setId [lsort -unique $candidateSetIds] {
        if {[catch {
            set setName [hm_getvalue sets id=$setId dataname=name]
            set cardImage [hm_getvalue sets id=$setId dataname=cardimage]
            if {[string first "CSurf_" $setName] == 0 && $cardImage eq "SURFACE_ELEMENT"} {
                # 官方接口：7=收集关系、数据字段和模板属性引用；返回引用方实体类型。
                set references [hm_getcrossreferencedentities sets $setId 7 2 0 0 -byid]
                if {[llength $references] == 0} { lappend orphanSetIds $setId }
            }
        } message]} {
            error "集合 ID=$setId 无法读取引用/属性，未删除本批候选集合：$message"
        }
    }
    # 所有候选项预检结束后才删除，读取失败时保留整批集合。
    if {[llength $orphanSetIds] > 0} {
        *createmark sets 1 {*}$orphanSetIds
        *deletemark sets 1
    }
}

proc ::AutoTie::ConvertSurfaceTiesToComponents {} {
    set allTieIds [::AutoTie::getAllTieIds]
    set orderedTieIds {}

    # 组件型 Tie 优先保留；随后转换表面型 Tie。
    # 同一组件对只保留第一条，主从顺序相反也视为重复。
    foreach targetStatus {1 0} {
        foreach Tieid $allTieIds {
            if {![catch {set status [hm_getvalue group id=$Tieid dataname=3062]}] &&
                $status eq $targetStatus} {
                lappend orderedTieIds $Tieid
            }
        }
    }

    set pairOwners [dict create]
    set convertedTieIds {}
    set duplicateTieIds {}
    set candidateSetIds {}
    set unresolvedTieIds {}
    set conversions {}

    foreach Tieid $orderedTieIds {
        if {[catch {set status [hm_getvalue group id=$Tieid dataname=3062]}] ||
            [catch {set masterEntityId [hm_getvalue group id=$Tieid dataname=masterentityids]}] ||
            [catch {set slaveEntityId [hm_getvalue group id=$Tieid dataname=slaveentityids]}]} {
            continue
        }

        if {$status eq "0"} {
            if {$masterEntityId ne ""} { lappend candidateSetIds $masterEntityId }
            if {$slaveEntityId ne ""} { lappend candidateSetIds $slaveEntityId }
        }

        set pair [::AutoTie::getTieComponentPair $Tieid]
        if {[llength $pair] != 2} {
            if {$status eq "0"} { lappend unresolvedTieIds $Tieid }
            continue
        }
        foreach {masterName slaveName} $pair break

        set masterCompId {}
        set slaveCompId {}
        if {[catch {set masterCompId [hm_getvalue comps name=$masterName dataname=id]}] ||
            [catch {set slaveCompId [hm_getvalue comps name=$slaveName dataname=id]}] ||
            [llength $masterCompId] != 1 || [llength $slaveCompId] != 1 ||
            $masterCompId eq $slaveCompId} {
            if {$status eq "0"} { lappend unresolvedTieIds $Tieid }
            continue
        }

        set pairKey [::AutoTie::getTiePairKey $masterName $slaveName]
        if {[dict exists $pairOwners $pairKey]} {
            lappend duplicateTieIds $Tieid
            continue
        }
        dict set pairOwners $pairKey $Tieid

        if {$status eq "0"} {
            lappend conversions [list $Tieid $masterCompId $slaveCompId "M:$masterName-S:$slaveName"]
        }
    }

    # 整批规划后先检查所有目标名称，再修改类型、主从引用或删除重复对象。
    # groups 共用名称空间：非 TIE、未解析和待删除的 group 也可能占用目标名。
    if {[llength $conversions]} {
        if {[catch {
            *createmark groups 1 all
            set groupIds [hm_getmark groups 1]
        } message options]} {
            return -options $options "Tie 转换前无法读取 groups 列表，未执行本批转换/清理：$message"
        }
        set nameOwners [dict create]
        foreach gid $groupIds {
            if {[catch {hm_getvalue groups id=$gid dataname=name} name options]} {
                return -options $options "group ID=$gid 无法读取参数 name，未执行本批 Tie 转换/清理：$name"
            }
            dict lappend nameOwners $name $gid
        }
        foreach conversion $conversions {
            foreach {Tieid masterCompId slaveCompId targetName} $conversion break
            if {[dict exists $nameOwners $targetName]} {
                foreach owner [dict get $nameOwners $targetName] {
                    if {$owner ne $Tieid} {
                        error "Tie ID=$Tieid 转换目标名称 '$targetName' 已被 group ID=$owner 占用；未执行本批转换/清理，请先处理重名后重试。"
                    }
                }
            }
            # 同时预留本批目标名，防止两条计划转换产生相同名称。
            dict set nameOwners $targetName [list $Tieid]
        }
    }

    foreach conversion $conversions {
        foreach {Tieid masterCompId slaveCompId targetName} $conversion break
        *startnotehistorystate {Modified Surface from Components of group}
        set convertCode [catch {
            *setvalue groups id=$Tieid STATUS=2 3062=1
            *setvalue groups id=$Tieid masterentityids={comps $masterCompId}
            *setvalue groups id=$Tieid slaveentityids={comps $slaveCompId}
            *setvalue groups id=$Tieid name="$targetName"
        } convertResult convertOptions]
        catch {*endnotehistorystate {Modified Surface from Components of group}}
        if {$convertCode} {
            return -options $convertOptions $convertResult
        }
        lappend convertedTieIds $Tieid
    }

    if {[llength $duplicateTieIds] > 0} {
        *createmark groups 1 {*}$duplicateTieIds
        *deletemark groups 1
    }

    # 转换后的组件型 Tie 不再引用自动生成的 CSurf_* 表面集合；
    # 重复 Tie 删除后，其表面集合也一并在这里清理。
    ::AutoTie::deleteUnreferencedSegmentSets $candidateSetIds

    return [dict create \
        converted $convertedTieIds \
        duplicates $duplicateTieIds \
        unresolved $unresolvedTieIds]
}

proc ::AutoTie::TieAutomatic {complist} {
    if {[llength $complist] < 2} {
        ::AutoTie::MessageBox -message "请选择至少两个组件"
        return {}
    }

    set beforeTieIds [::AutoTie::getAllTieIds]

    *clearmarkall 1 2
    *createmark components 2 {*}$complist
    *detectandcreateface2facecontacts components 2 $::AutoTie::autotolerance 30 0 1 0 1 0 0 0 0 0 0 0 0 1 0 0 0

    set detectedTieIds {}
    foreach Tieid [::AutoTie::getAllTieIds] {
        if {[lsearch -exact $beforeTieIds $Tieid] != -1} { continue }
        lappend detectedTieIds $Tieid

        *setvalue groups id=$Tieid STATUS=2 329=2
        *setvalue groups id=$Tieid STATUS=2 146=$::AutoTie::autotolerance
        *setvalue groups id=$Tieid STATUS=2 321=1
        *setvalue groups id=$Tieid STATUS=2 322="NO"
        *setvalue groups id=$Tieid STATUS=2 2744=1
        *setvalue groups id=$Tieid STATUS=2 2745="SURFACE TO SURFACE"
    }

    set cleanupResult [::AutoTie::ConvertSurfaceTiesToComponents]
    set unresolvedTieIds [dict get $cleanupResult unresolved]

    if {[llength $unresolvedTieIds] > 0} {
        ::AutoTie::MessageBox -icon warning \
            -message "以下表面型 Tie 无法映射到唯一组件，未转换且保留其主从集合：[join $unresolvedTieIds {, }]"
    }

    set liveTieIds [::AutoTie::getAllTieIds]
    set newTieIds {}
    foreach Tieid $detectedTieIds {
        if {[lsearch -exact $liveTieIds $Tieid] != -1} {
            lappend newTieIds $Tieid
        }
    }
    return $newTieIds
}

proc ::AutoTie::AutoTieComponents {complist} {
    if {[llength $complist] < 2} {
        ::AutoTie::MessageBox -message "请选择至少两个组件"
        return 0
    }
    if {![::AutoTie::ValidateTolerance $::AutoTie::autotolerance]} {
        return 0
    }
    ::AutoTie::WithBlockedMessages {
        hm_usermessage "自动Tie生成中"
        ::AutoTie::TieAutomatic $complist
        if {[winfo exists .tie]} {
            ::AutoTie::refreshList
        }
        ::AutoTie::MessageBox -message "自动Tie创建完成"
        hm_usermessage "自动Tie生成完成"
    }
    return 1
}

proc ::AutoTie::TieSelect {masterName slaverName} {
    if {$masterName eq "" || $slaverName eq ""} {
        ::AutoTie::MessageBox -message "请先选择主从组件"
        return
    }
    if {$masterName eq $slaverName} {
        ::AutoTie::MessageBox -message "请选择不同的主从组件"
        return
    }
	
    if {[llength [::AutoTie::findExistingTieIds $masterName $slaverName]] > 0} {
        ::AutoTie::MessageBox -message "已存在相同Tie，已跳过"
        return
    } else {
        *clearmarkall 1
        *clearmarkall 2
        *createentity groups cardimage=TIE includeid=0 name="M:$masterName-S:$slaverName"
        *createmark groups 1 "M:$masterName-S:$slaverName"
        set gid [hm_getmark groups 1]
        if {$gid == 0} return
        *splitcontactfromcontactgroup 1
        *setvalue groups id=$gid STATUS=2 3062=1
        set mid [hm_getvalue comps name=$masterName dataname=id]
        set sid [hm_getvalue comps name=$slaverName dataname=id]
        *setvalue groups id=$gid masterentityids={comps $mid} slaveentityids={comps $sid} STATUS=2 329=2 146=$::AutoTie::manualtolerance
        *setvalue groups id=$gid STATUS=2 321=1
        *setvalue groups id=$gid STATUS=2 322="NO"
        *setvalue groups id=$gid STATUS=2 2744=1
        *setvalue groups id=$gid STATUS=2 2745="SURFACE TO SURFACE"
    }
}

proc ::AutoTie::removeDuplicates {} {
    set ids [::AutoTie::getAllTieIds]
    if {[llength $ids] < 2} {
        ::AutoTie::MessageBox -message "没有发现重复的Tie连接"
        return
    }

    set pairDict [dict create]
    foreach gid $ids {
        set pair [::AutoTie::getTieComponentPair $gid]
        if {[llength $pair] != 2} { continue }
        set key [::AutoTie::getTiePairKey {*}$pair]
        dict lappend pairDict $key $gid
    }

    set dupGroupCount 0
    set delTieCount 0
    dict for {key gids} $pairDict {
        if {[llength $gids] > 1} {
            incr dupGroupCount
            incr delTieCount [expr {[llength $gids] - 1}]
        }
    }
    if {$dupGroupCount == 0} {
        ::AutoTie::MessageBox -message "没有发现重复的Tie连接"
        return
    }

    set deleteTieIds {}
    set candidateSetIds {}
    dict for {key gids} $pairDict {
        foreach gid [lrange $gids 1 end] {
            lappend deleteTieIds $gid
            if {![catch {set status [hm_getvalue group id=$gid dataname=3062]}] && $status eq "0"} {
                foreach field {masterentityids slaveentityids} {
                    if {![catch {set setId [hm_getvalue group id=$gid dataname=$field]}] && $setId ne ""} {
                        lappend candidateSetIds $setId
                    }
                }
            }
        }
    }

    *createmark groups 1 {*}$deleteTieIds
    *deletemark groups 1
    ::AutoTie::deleteUnreferencedSegmentSets $candidateSetIds
    ::AutoTie::MessageBox -message "已删除 $delTieCount 个重复Tie（涉及 $dupGroupCount 组重复主从对）"
}

proc ::AutoTie::deleteEmptyTies {} {
    set ids [::AutoTie::emptyTieIds]
    if {[llength $ids] == 0} {
        ::AutoTie::MessageBox -message "没有发现空Tie"
        return
    }
    *createmark groups 1 {*}$ids
    *deletemark groups 1
    ::AutoTie::MessageBox -message "已删除 [llength $ids] 个空Tie"
    ::AutoTie::refreshList
}

proc ::AutoTie::deleteSelected {} {
    set sel [::AutoTie::getSelected]
    if {[llength $sel] == 0} {
        ::AutoTie::MessageBox -message "请先选中要删除的Tie"
        return 0
    }
    set selectedGids {}
    set candidateSetIds {}
    # 先完整读取本批选择，读取失败不能边读边删。
    if {[catch {
        foreach name $sel {
            *createmark groups 1 $name
            set ids [hm_getmark groups 1]
            if {[llength $ids] != 1} { error "无法唯一确定 Tie：$name" }
            set gid [lindex $ids 0]
            if {[hm_getvalue groups id=$gid dataname=cardimage] ne "TIE"} {
                error "$name (ID=$gid) 不是 TIE，未执行删除"
            }
            set status [hm_getvalue groups id=$gid dataname=3062]
            if {$status ne "0" && $status ne "1"} { error "Tie ID=$gid 的表面类型无效：$status" }
            if {$status eq "0"} {
                foreach field {masterentityids slaveentityids} {
                    set setId [hm_getvalue groups id=$gid dataname=$field]
                    if {$setId eq "" || $setId eq "0"} { continue }
                    if {![string is integer -strict $setId] || $setId < 0} {
                        error "Tie ID=$gid 参数 $field 引用无效：$setId"
                    }
                    lappend candidateSetIds $setId
                }
            }
            lappend selectedGids $gid
        }
    } message]} {
        ::AutoTie::MessageBox -icon warning -message "无法读取待删除 Tie 信息，本批未删除：$message"
        return 0
    }
    if {[catch {
        *createmark groups 1 {*}[lsort -unique $selectedGids]
        *deletemark groups 1
    } message]} {
        ::AutoTie::MessageBox -icon warning -message "删除 Tie 失败，未继续清理集合：$message"
        ::AutoTie::refreshList
        return 0
    }
    # 删除 Tie 后再查询剩余引用；与自动转换/去重使用同一安全清理函数。
    if {[catch {::AutoTie::deleteUnreferencedSegmentSets $candidateSetIds} message]} {
        ::AutoTie::refreshList
        ::AutoTie::MessageBox -icon warning -message "选中的 Tie 已删除，但表面集合清理未完成：$message"
        return 0
    }
    ::AutoTie::refreshList
    return 1
}

proc ::AutoTie::searchTie {} {
    variable AllTieInfo
    variable searchKey
    if {$searchKey eq ""} {
        ::AutoTie::refreshList
        return
    }
    set filtered {}
    foreach row $AllTieInfo {
        set tieName [lindex $row 0]
        set master [lindex $row 1]
        set slave [lindex $row 2]
        set tol [lindex $row 4]
        if {[string match *$searchKey* $tieName] || [string match *$searchKey* $master] || [string match *$searchKey* $slave] || [string match *$searchKey* $tol]} {
            lappend filtered $row
        }
    }
    ::AutoTie::ViewList $filtered
}

proc ::AutoTie::sortAndDisplay {col} {
    variable AllTieInfo
    if {[llength $AllTieInfo] == 0} return
    set idx [expr {$col - 1}]
    set sorted [lsort -index $idx -dictionary $AllTieInfo]
    ::AutoTie::ViewList $sorted
}

proc ::AutoTie::renderList {data} {
    variable rowSelected
    variable listFrame
    variable contentFrame
    set columnCount 6
    set weights {1 5 3 3 1 1}
    set w [winfo width $listFrame.canvas]
    if {$w > 0} {
        $listFrame.canvas itemconfig content -width $w
        $contentFrame configure -width $w
    }
    for {set i 0} {$i < $columnCount} {incr i} {
        grid columnconfigure $contentFrame $i -weight [lindex $weights $i] -uniform tieTable
    }
    set row 0
    set rowIdx 0
    foreach item $data {
        set tieName [lindex $item 0]
        set tolValue [lindex $item 4]

        # 序号列 (只读 Entry)
        set c0 $contentFrame.entry$row,0
        entry $c0 -textvariable ::AutoTie::data_${row}_0 -state readonly -relief solid -bd 1 -justify center \
            -font {"微软雅黑" 9} -readonlybackground white
        set ::AutoTie::data_${row}_0 [incr rowIdx]
        grid $c0 -row $row -column 0 -sticky nsew -padx 2 -pady 1
        bind $c0 <Button-1> [list ::AutoTie::handleRowClick $contentFrame $row %s]

        # 数据列 1~4 (只读 Entry)
        for {set col 1} {$col < 5} {incr col} {
            set val [lindex $item [expr {$col-1}]]
            set e $contentFrame.entry$row,$col
            entry $e -textvariable ::AutoTie::data_${row}_${col} -state readonly -relief solid -bd 1 \
                -font {"微软雅黑" 9} -justify left -readonlybackground white
            set ::AutoTie::data_${row}_${col} $val
            grid $e -row $row -column $col -sticky nsew -padx 2 -pady 1
            bind $e <Button-1> [list ::AutoTie::handleRowClick $contentFrame $row %s]
        }

        # 容差列 (可编辑 Entry)
        set entry $contentFrame.entry$row,5
        entry $entry -textvariable ::AutoTie::tol_temp_${row} -state normal -relief solid -bd 1 \
            -font {"微软雅黑" 9} -justify center
        set ::AutoTie::tol_temp_${row} $tolValue
        grid $entry -row $row -column 5 -sticky nsew -padx 2 -pady 1
        bind $entry <Double-1> {
            %W configure -state normal
            %W selection range 0 end
            focus %W
        }
        bind $entry <Return> [list ::AutoTie::updateTolerance $row $tieName]

        # 背景色初始化
        set selected 0
        if {[info exists rowSelected($row)]} {
            set selected $rowSelected($row)
        }
        set bgColor [expr {$row%2 ? "#f8f8f8" : "white"}]
        if {$selected} { set bgColor "#b0e0ff" }
        for {set col 0} {$col < 6} {incr col} {
            set w $contentFrame.entry$row,$col
            $w configure -bg $bgColor -readonlybackground $bgColor
        }

        grid rowconfigure $contentFrame $row -weight 0 -minsize 28
        incr row
    }
    if {$row == 0} {
        label $contentFrame.empty -text "当前无Tie数据" -font {"微软雅黑" 10 bold} -fg "#666666"
        grid $contentFrame.empty -row 0 -column 0 -columnspan $columnCount -sticky nsew -padx 10 -pady 20
        grid rowconfigure $contentFrame 0 -weight 0 -minsize 60
    }
    update idletasks
    $listFrame.canvas configure -scrollregion [$listFrame.canvas bbox all]
}

proc ::AutoTie::bindScrollToCanvas {w canvas} {
    foreach child [winfo children $w] {
        ::AutoTie::bindScrollToCanvas $child $canvas
    }
    bind $w <MouseWheel>   [list ::AutoTie::onMouseWheel $canvas %D]
    bind $w <Button-4>     [list ::AutoTie::onMouseWheel $canvas 120]
    bind $w <Button-5>     [list ::AutoTie::onMouseWheel $canvas -120]
}

proc ::AutoTie::refreshList {} {
    variable listFrame
    variable contentFrame
    ::AutoTie::clearList
    ::AutoTie::renderList [::AutoTie::getListData [::AutoTie::getAllTieIds]]
    ::AutoTie::bindScrollToCanvas $contentFrame $listFrame.canvas
}

proc ::AutoTie::ViewList {data} {
    variable listFrame
    variable contentFrame
    ::AutoTie::clearList
    ::AutoTie::renderList $data
    ::AutoTie::bindScrollToCanvas $contentFrame $listFrame.canvas
}

proc ::AutoTie::onMouseWheel {canvas delta} {
    set units [expr {int(-$delta / 40)}]
    $canvas yview scroll $units units
}

proc ::AutoTie::TieManage {} {
    set f [::AutoTie::CreateUserPanel]
    set main [frame $f.main]
    grid $main -row 0 -column 0 -sticky nsew -padx 5 -pady 5
    grid rowconfigure $main 0 -weight 1
    grid rowconfigure $main 1 -weight 0
    grid columnconfigure $main 0 -weight 1

    set up [frame $main.upper]
    grid $up -row 0 -column 0 -sticky nsew -padx 5 -pady 5
    grid rowconfigure $up 0 -weight 1
    grid columnconfigure $up 0 -weight 1

    set prop [labelframe $up.tiePropertyView -text "Tie属性查看" -font {"微软雅黑" 9 bold}]
    grid $prop -row 0 -column 0 -sticky nsew -padx 10 -pady 5
    grid rowconfigure $prop 0 -weight 0
    grid rowconfigure $prop 1 -weight 0
    grid rowconfigure $prop 2 -weight 1
    grid columnconfigure $prop 0 -weight 1

    set searchFrame [frame $prop.search]
    grid $searchFrame -row 0 -column 0 -sticky ew -padx 5 -pady 3
    label $searchFrame.lbl -text "搜索:" -font {"微软雅黑" 9}
    entry $searchFrame.entry -textvariable ::AutoTie::searchKey -width 20 -font {"微软雅黑" 9}
    button $searchFrame.btn -text "搜索" -font {"微软雅黑" 9} -command ::AutoTie::searchTie
    bind $searchFrame.entry <Return> ::AutoTie::searchTie
    pack $searchFrame.lbl -side left -padx 5
    pack $searchFrame.entry -side left -padx 5
    pack $searchFrame.btn -side left -padx 5

    set header [frame $prop.header]
    grid $header -row 1 -column 0 -sticky nsew -padx 5 -pady 3
    set titles {"序号" "Tie名称" "Master组件" "Slave组件" "连接关系" "容差"}
    set weights {1 5 3 3 1 1}
    for {set i 0} {$i < [llength $titles]} {incr i} {
        label $header.l$i -text [lindex $titles $i] -font {"微软雅黑" 9 bold} -relief solid -bd 1 -bg #e8e8e8 -padx 8 -pady 3
        grid $header.l$i -row 0 -column $i -sticky nsew -padx 2 -pady 1
        grid columnconfigure $header $i -weight [lindex $weights $i] -uniform tieTable
    }
    bind $header.l1 <Double-1> {::AutoTie::sortAndDisplay 1}
    bind $header.l2 <Double-1> {::AutoTie::sortAndDisplay 2}
    bind $header.l3 <Double-1> {::AutoTie::sortAndDisplay 3}

    set list [frame $prop.list]
    grid $list -row 2 -column 0 -sticky nsew -padx 5 -pady 2
    grid rowconfigure $list 0 -weight 1
    grid columnconfigure $list 0 -weight 1

    canvas $list.canvas -bg white -highlightthickness 0
    scrollbar $list.yscroll -orient vertical -command "$list.canvas yview"
    $list.canvas configure -yscrollcommand "$list.yscroll set"

    bind $list.canvas <MouseWheel>   [list ::AutoTie::onMouseWheel $list.canvas %D]
    bind $list.canvas <Button-4>     [list ::AutoTie::onMouseWheel $list.canvas 120]
    bind $list.canvas <Button-5>     [list ::AutoTie::onMouseWheel $list.canvas -120]
    bind $list.canvas <Enter>        {focus %W}

    grid $list.canvas -row 0 -column 0 -sticky nsew
    grid $list.yscroll -row 0 -column 1 -sticky ns
    grid rowconfigure $list 0 -weight 1
    grid columnconfigure $list 0 -weight 1

    set ::AutoTie::listFrame $list
    set ::AutoTie::contentFrame [frame $list.canvas.content]
    $list.canvas create window 0 0 -anchor nw -window $::AutoTie::contentFrame -tags content
    bind $list.canvas <Configure> {
        set nw [winfo width %W]
        %W itemconfig content -width $nw
        if {[winfo exists $::AutoTie::contentFrame]} {
            $::AutoTie::contentFrame configure -width $nw
            update idletasks
            %W configure -scrollregion [%W bbox all]
        }
    }

    set ctrl [frame $main.controls]
    grid $ctrl -row 1 -column 0 -sticky nsew -padx 5 -pady 5
    grid rowconfigure $ctrl 0 -weight 0 -minsize 110
    grid rowconfigure $ctrl 1 -weight 0 -minsize 140
    grid rowconfigure $ctrl 2 -weight 0 -minsize 110
    grid columnconfigure $ctrl 0 -weight 1

    set f1 [labelframe $ctrl.f1 -text "Tie属性修改" -font {"微软雅黑" 9 bold}]
    grid $f1 -row 0 -column 0 -padx 10 -pady 8 -ipady 8 -sticky nsew
    grid rowconfigure $f1 2 -weight 0

    button $f1.changeTieMS -text "交换主从面" -width 14 -font {"微软雅黑" 9} -command {
        set s [::AutoTie::getSelected]
        if {[llength $s]} {
            ::AutoTie::SwapMasterSlave $s
            ::AutoTie::refreshList
            ::AutoTie::MessageBox -message "交换完成"
        } else {
            ::AutoTie::MessageBox -message "请选择Tie"
        }
        if {[winfo exists .tie]} {
            wm deiconify .tie
            raise .tie
            focus .tie
        }
    }
    grid $f1.changeTieMS -row 0 -column 0 -padx 8 -pady 5
    button $f1.repetTie -text "重复TIE检查并删除" -width 18 -font {"微软雅黑" 9} -command {
        ::AutoTie::removeDuplicates
        ::AutoTie::refreshList
        if {[winfo exists .tie]} {
            wm deiconify .tie
            raise .tie
            focus .tie
        }
    }
    grid $f1.repetTie -row 1 -column 0 -padx 8 -pady 5
    button $f1.checkTie -text "空Tie检查" -width 18 -font {"微软雅黑" 9} -command {
        ::AutoTie::ViewList [::AutoTie::getListData [::AutoTie::emptyTieIds] 0]
    }
    grid $f1.checkTie -row 0 -column 1 -padx 8 -pady 5
    button $f1.deleteEmptyTie -text "空Tie检查并删除" -width 18 -font {"微软雅黑" 9} -command {
        ::AutoTie::deleteEmptyTies
        if {[winfo exists .tie]} {
            wm deiconify .tie
            raise .tie
            focus .tie
        }
    }
    grid $f1.deleteEmptyTie -row 1 -column 1 -padx 8 -pady 5
    button $f1.viewalltie -text "显示所有Tie" -width 14 -font {"微软雅黑" 9} -command { ::AutoTie::refreshList }
    grid $f1.viewalltie -row 0 -column 2 -padx 8 -pady 5
    button $f1.deletetie -text "删除选中的Tie" -width 14 -font {"微软雅黑" 9} -command { ::AutoTie::deleteSelected }
    grid $f1.deletetie -row 0 -column 3 -padx 8 -pady 5

    button $f1.showRelated -text "显示选中Tie相关组件" -width 18 -font {"微软雅黑" 9} -command {
        set s [::AutoTie::getSelected]
        if {[llength $s] == 0} {
            ::AutoTie::MessageBox -message "请先选中Tie"
        } else {
            *createmark groups 1 {*}$s
            *isolateonlyentitybymark 1 1 2
            set s {}
        }
        if {[winfo exists .tie]} {
            wm deiconify .tie
            raise .tie
            focus .tie
        }
    }
    grid $f1.showRelated -row 1 -column 2 -padx 8 -pady 5

    set f2 [labelframe $ctrl.f2 -text "手动Tie工具" -font {"微软雅黑" 9 bold}]
    grid $f2 -row 1 -column 0 -padx 10 -pady 8 -ipady 8 -sticky nsew
    button $f2.master -text "选择主面组件" -width 12 -font {"微软雅黑" 9} -command { set ::AutoTie::SelectedMasterComp [::AutoTie::manualSelectComp] }
    grid $f2.master -row 0 -column 1 -padx 10 -pady 5
    label $f2.mlbl -textvariable ::AutoTie::SelectedMasterComp -width 15 -fg red -font {"微软雅黑" 9}
    grid $f2.mlbl -row 1 -column 1 -padx 10 -pady 5
    button $f2.slave -text "选择从面组件" -width 12 -font {"微软雅黑" 9} -command { set ::AutoTie::SelectedSlaveComp [::AutoTie::manualSelectComp] }
    grid $f2.slave -row 0 -column 2 -padx 10 -pady 5
    label $f2.slbl -textvariable ::AutoTie::SelectedSlaveComp -width 15 -fg red -font {"微软雅黑" 9}
    grid $f2.slbl -row 1 -column 2 -padx 10 -pady 5
    label $f2.tol_lbl -text "手动Tie容差:" -font {"微软雅黑" 9}
    entry $f2.tol -textvariable ::AutoTie::manualtolerance -width 14 -font {"微软雅黑" 9}
    grid $f2.tol_lbl -row 0 -column 4 -padx 8 -pady 5
    grid $f2.tol -row 0 -column 5 -padx 8 -pady 5
    button $f2.tie -text "Tie连接" -width 15 -font {"微软雅黑" 9} -command {
        if {![::AutoTie::ValidateTolerance $::AutoTie::manualtolerance]} { return }
        hm_usermessage "创建Tie连接"
        ::AutoTie::WithBlockedMessages {
        if { [llength $::AutoTie::SelectedMasterComp] == 1 && [llength $::AutoTie::SelectedSlaveComp] >= 1} {
            foreach SlaveComp $::AutoTie::SelectedSlaveComp {
                ::AutoTie::TieSelect $::AutoTie::SelectedMasterComp $SlaveComp
            }
            ::AutoTie::refreshList
        } elseif { [llength $::AutoTie::SelectedMasterComp] >= 1 && [llength $::AutoTie::SelectedSlaveComp] == 1} {
            foreach MasterComp $::AutoTie::SelectedMasterComp {
                ::AutoTie::TieSelect $MasterComp $::AutoTie::SelectedSlaveComp
            }
            ::AutoTie::refreshList
        } else {
            ::AutoTie::MessageBox -message "正确选择主从面数量"
        }
        }
        set ::AutoTie::SelectedMasterComp ""
        set ::AutoTie::SelectedSlaveComp ""
        if {[winfo exists .tie]} {
            wm deiconify .tie
            raise .tie
            focus .tie
        }
    }
    grid $f2.tie -row 0 -column 6 -padx 10 -pady 5
    button $f2.segmentTie -text "Tie\u8fde\u63a5(segment)" -width 15 -font [list "\u5fae\u8f6f\u96c5\u9ed1" 9] -command ::AutoTie::RunTieSegment
    grid $f2.segmentTie -row 1 -column 6 -padx 10 -pady 5

    set f3 [labelframe $ctrl.f3 -text "自动Tie工具" -font {"微软雅黑" 9 bold}]
    grid $f3 -row 2 -column 0 -padx 10 -pady 8 -ipady 8 -sticky nsew
    label $f3.tol_lbl -text "自动Tie容差:" -font {"微软雅黑" 9}
    entry $f3.tol -textvariable ::AutoTie::autotolerance -width 14 -font {"微软雅黑" 9}
    grid $f3.tol_lbl -row 0 -column 0 -padx 10 -pady 8
    grid $f3.tol -row 0 -column 1 -padx 10 -pady 8
    set ::AutoTie::selectedCompList {}
    button $f3.pick -text "挑选组件" -width 15 -font {"微软雅黑" 9} -command { set ::AutoTie::selectedCompList [::AutoTie::autoSelectComps] }
    button $f3.auto -text "自动Tie连接" -width 15 -font {"微软雅黑" 9} -command {
        if {[llength $::AutoTie::selectedCompList] < 2} { ::AutoTie::MessageBox -message "请先挑选组件"; return }
        if {[::AutoTie::AutoTieComponents $::AutoTie::selectedCompList]} {
            set ::AutoTie::selectedCompList {}
        }
        if {[winfo exists .tie]} {
            wm deiconify .tie
            raise .tie
            focus .tie
        }
    }
    grid $f3.pick -row 0 -column 2 -padx 10 -pady 8
    grid $f3.auto -row 0 -column 3 -padx 10 -pady 8

    ::AutoTie::refreshList
    return $f
}

if {![info exists ::AutoTie::Embedded] || !$::AutoTie::Embedded} {
    ::AutoTie::TieManage
}
