# 跨工况预设组件清理。仅由组件模块的交互检查调用；不加载任何工况界面。
# 三个流程均按用户要求仅定位删除对象，不作共享判断。
namespace eval ::PresetComponentCleanup {
    if {![info exists Busy]} {variable Busy 0}
}
proc ::PresetComponentCleanup::ForeignNames {workflow} {
    set rods {LoadRod SupportRod Support1 Support2 tempRod}
    switch -- $workflow {
        drop {return [concat {Ball Backblock} $rods]}
        ball {return $rods}
        rod {return {Ball Ground Backblock}}
        default {error "未知流程：$workflow"}
    }
}
proc ::PresetComponentCleanup::ForeignSteps {workflow} {
    switch -- $workflow {
        drop {return {Ball-DROP ThreeRodLoad}}
        ball {return {ThreeRodLoad DROP}}
        rod {return {Ball-DROP DROP}}
        default {error "未知流程：$workflow"}
    }
}
proc ::PresetComponentCleanup::PresetProperties {workflow} {
    # 各流程自己维护的预设属性名，取自老脚本的清理名单 BallDrop.tcl:731-746 / Drop.tcl:435-450。
    switch -- $workflow {
        ball {return {Ball Ground ref-Ground Backblock ref-Backblock}}
        drop {return {Ground}}
        rod {return {LoadRod SupportRod RIGID-LoadRod RIGID-SupportRod}}
        default {error "未知流程：$workflow"}
    }
}
proc ::PresetComponentCleanup::PresetMaterials {workflow} {
    # 跌落侧不创建 mats Ground（DropWizard/case_geometry.tcl 只建属性），所以它的自有材料为空。
    switch -- $workflow {
        ball {return {Ball Backblock Ground}}
        drop {return {}}
        rod {return {LoadRod SupportRod}}
        default {error "未知流程：$workflow"}
    }
}
proc ::PresetComponentCleanup::PresetNames {workflow type} {
    if {$type eq "props"} {return [PresetProperties $workflow]}
    return [PresetMaterials $workflow]
}
proc ::PresetComponentCleanup::ForeignPresets {workflow type} {
    # 三套名单的并集减去本流程自有的部分；同名共有的对象由 OwnCard 按卡片判断。
    set all {}
    foreach flow {ball drop rod} {lappend all {*}[PresetNames $flow $type]}
    set own [PresetNames $workflow $type]
    set result {}
    foreach name [lsort -unique $all] {if {$name ni $own} {lappend result $name}}
    return $result
}
proc ::PresetComponentCleanup::OwnCard {workflow name} {
    # 落球与跌落都维护 props Ground 但预设卡片相反；卡片不符说明这是另一流程留下的对象。
    # 按用户决定：删掉由本流程重建，不就地改卡片。
    if {$name ne "Ground"} {return {}}
    switch -- $workflow {
        ball {return SOLIDSECTION}
        drop {return RIGID_BODY}
        default {return {}}
    }
}
proc ::PresetComponentCleanup::DetectPresets {workflow} {
    set result {}
    foreach type {props mats} {
        set foreign [ForeignPresets $workflow $type]
        foreach id [Ids $type all] {
            set key [list $type $id]
            set name [Read $key name]
            if {$name in $foreign} {dict set result $key $name; continue}
            if {$type ne "props"} {continue}
            set card [OwnCard $workflow $name]
            if {$card ne {} && [Read $key cardimage] ne $card} {dict set result $key $name}
        }
    }
    return $result
}
proc ::PresetComponentCleanup::Label {type} {
    switch -- $type {
        comps {return 组件}
        props {return 属性}
        mats {return 材料}
        default {return $type}
    }
}
proc ::PresetComponentCleanup::Type {type} {
    switch -- $type {
        comp - component - components {return comps}
        prop - property - properties {return props}
        mat - material - materials {return mats}
        element - elements - elem {return elems}
        loadcollector - loadcollectors {return loadcols}
        load - loadstep - loadcol - outputblock - group - set - node - curve {return ${type}s}
        default {return $type}
    }
}
proc ::PresetComponentCleanup::Read {key field} {
    lassign $key type id
    if {[catch {hm_getvalue $type id=$id dataname=$field} value]} {
        error "$type ID=$id 无法读取参数 $field：$value"
    }
    return $value
}
proc ::PresetComponentCleanup::Refs {key reverse} {
    lassign $key type id
    set command hm_getreferencedentities
    if {$reverse} {set command hm_getcrossreferencedentities}
    if {[catch {
        set result {}
        # 在下一次引用查询前保存所有 mark 2，避免嵌套读取覆盖。
        foreach kind [$command $type $id 7 2 0 0 -byid] {
            foreach ref [hm_getmark $kind 2] {
                if {![string is integer -strict $ref] || $ref <= 0} {error "无效引用 ID：$ref"}
                lappend result [list [Type $kind] $ref]
            }
        }
    } message]} {error "$type ID=$id 无法读取参数：引用关系（reverse=$reverse）；$message"}
    return [lsort -unique $result]
}
proc ::PresetComponentCleanup::Detect {workflow} {
    set names [ForeignNames $workflow]; set result {}
    foreach id [Ids comps all] {
        set name [Read [list comps $id] name]
        # 与内建组件规则一致，严格区分大小写，不把普通 ball 当作 Ball。
        if {$name in $names} {dict set result $id $name}
    }
    return $result
}
proc ::PresetComponentCleanup::Ids {type args} {
    if {[catch {*createmark $type 1 {*}$args; hm_getmark $type 1} ids]} {
        error "$type 无法读取实体列表（$args）：$ids"
    }
    return $ids
}
proc ::PresetComponentCleanup::Eligible {key workflow} {
    lassign $key type id
    switch -- $type {
        props - mats - sets - loads - loadcols - outputblocks - curves {return 1}
        groups {return [expr {[Read $key cardimage] eq "TIE"}]}
        loadsteps {return [expr {[Read $key name] in [ForeignSteps $workflow]}]}
        default {return 0}
    }
}
proc ::PresetComponentCleanup::Plan {workflow targets {presets {}}} {
    set candidates {}; set required {}; set queue {}; set graph {}; set protected {}
    dict for {id name} $targets {
        set key [list comps $id]
        if {[Read $key name] ne $name || $name ni [ForeignNames $workflow]} {
            error "组件 ID=$id 已变化，请重新检查。"
        }
        dict set candidates $key 1; dict set required $key 1; lappend queue $key
        # 组件与所属网格显式纳入计划；节点可共享，故不强制删除节点。
        foreach type {elems nodes} {
            foreach member [Ids $type {by comp} $id] {
                set child [list $type $member]
                if {![dict exists $candidates $child]} {dict set candidates $child 1; lappend queue $child}
                if {$type eq "elems"} {dict set required $child 1}
            }
        }
    }
    dict for {key name} $presets {
        if {[Read $key name] ne $name} {error "[Label [lindex $key 0]] ID=[lindex $key 1] 已变化，请重新检查。"}
        if {![dict exists $candidates $key]} {dict set candidates $key 1; lappend queue $key}
        dict set required $key 1
    }
    for {set i 0} {$i < [llength $queue]} {incr i} {
        set key [lindex $queue $i]; set type [lindex $key 0]
        set forward [Refs $key 0]; set reverse [Refs $key 1]
        set identity {}
        if {$type ni {elems nodes loads}} {set identity [Read $key name]}
        dict set graph $key [list $identity $forward $reverse]
        # 只沿所有权方向寻找关联对象。材料/曲线等依赖的其他使用者不纳入删除。
        if {$type ni {mats curves}} {
            foreach ref $reverse {
                if {[dict exists $candidates $ref] || ![Eligible $ref $workflow]} {continue}
                dict set candidates $ref 1; lappend queue $ref
            }
        }
        foreach ref $forward {
            set refType [lindex $ref 0]
            # 不沿 Tie/集合向外扩展到别的组件或网格。刚体参考节点可作为专属依赖。
            set dependency [expr {$refType in {props mats curves sets} || ($type in {props sets} && $refType eq "nodes")}]
            if {$type eq "loadcols" && $refType eq "loads"} {set dependency 1}
            if {!$dependency || [dict exists $candidates $ref]} {continue}
            dict set candidates $ref 1; lappend queue $ref
        }
    }
    # 混合集合/Tie/载荷属于共享关联，不擅自删掉或修改其中一部分。
    dict for {key row} $graph {
        set type [lindex $key 0]
        foreach ref [lindex $row 1] {
            set refType [lindex $ref 0]
            if {$type in {sets groups loads loadcols outputblocks props} && $refType in {comps elems nodes sets loads loadcols groups} && ![dict exists $candidates $ref]} {
                dict set protected $key "同时引用保留对象 $ref"
            }
            # 未支持的几何/其他所有权关系不能猜测其级联删除行为。
            if {$type in {comps elems nodes} && $refType ni {comps elems nodes props mats includefiles}} {
                dict set protected $key "存在未支持的关联 $ref"
            }
        }
    }
    set changed 1
    while {$changed} {
        set changed 0
        dict for {key row} $graph {
            if {[dict exists $protected $key]} {continue}
            # 集合、连接、刚体等引用了共享端点时，自身也必须保留。
            # 元素可删除而共享节点保留，普通属性可删除而共享材料保留。
            if {[lindex $key 0] in {sets groups loads loadcols outputblocks props}} {
                foreach ref [lindex $row 1] {
                    if {[lindex $ref 0] in {comps elems nodes sets loads loadcols groups} && [dict exists $protected $ref]} {
                        dict set protected $key "同时引用共享对象 $ref"; set changed 1; break
                    }
                }
            }
            if {[dict exists $protected $key]} {continue}
            foreach ref [lindex $row 2] {
                if {![dict exists $candidates $ref] || [dict exists $protected $ref]} {
                    dict set protected $key "被保留对象 $ref 引用"; set changed 1; break
                }
            }
        }
    }
    set conflicts {}
    dict for {key value} $required {
        if {[dict exists $protected $key]} {lappend conflicts "$key：[dict get $protected $key]"}
    }
    if {[llength $conflicts]} {error "不能安全删除其他工况组件，本次未删除任何对象。请先处理共享关联：\n[Summary $conflicts]"}
    set remove {}
    foreach key $queue {if {![dict exists $protected $key]} {lappend remove $key}}
    return [dict create workflow $workflow targets $targets presets $presets graph $graph remove $remove protected $protected]
}
proc ::PresetComponentCleanup::Summary {items} {
    set text [join [lrange $items 0 9] \n]
    if {[llength $items] > 10} {append text "\n……（另有 [expr {[llength $items]-10}] 项）"}
    return $text
}
proc ::PresetComponentCleanup::DeletionList {workflow targets {presets {}}} {
    # 直接按 ID 定位待删对象：外来组件 + 预设属性/材料 + 引用图上的定义对象。
    # 不收集、不删除节点/单元——删除组件时 HM 自动级联掉其网格；节点可共享，一律不碰。
    set selected {}; set queue {}; set forward {}; set incoming {}
    dict for {id name} $targets {
        set key [list comps $id]
        if {[Read $key name] ne $name || $name ni [ForeignNames $workflow]} {error "组件 ID=$id 已变化，请重新检查。"}
        dict set selected $key 1; lappend queue $key
        dict set forward $key [Refs $key 0]
    }
    # 预设属性/材料按名字（或同名反卡片）直接起种：它们挂在共享的 Ground 组件上，
    # 沿组件的引用图走不到，必须单独种进队列。
    dict for {key name} $presets {
        if {[Read $key name] ne $name} {error "[Label [lindex $key 0]] ID=[lindex $key 1] 已变化，请重新检查。"}
        if {![dict exists $selected $key]} {dict set selected $key 1; lappend queue $key}
    }
    # 按定义对象一次读取正向引用，在内存中建立索引，查找其是否关联目标组件/网格。
    # 不调用 hm_getcrossreferencedentities；调用数量不随目标网格数量逐个增长。
    foreach type {props mats sets loads loadcols outputblocks curves groups loadsteps} {
        foreach id [Ids $type all] {
            set key [list $type $id]
            if {![Eligible $key $workflow]} {continue}
            set refs {}
            if {$type ni {mats curves}} {set refs [Refs $key 0]}
            dict set forward $key $refs
            foreach ref $refs {dict lappend incoming $ref $key}
        }
    }
    for {set i 0} {$i < [llength $queue]} {incr i} {
        set key [lindex $queue $i]; set type [lindex $key 0]; set related {}
        # 不把同一材料/曲线的其他使用者自动纳入清理。
        if {$type ni {mats curves} && [dict exists $incoming $key]} {set related [dict get $incoming $key]}
        if {[dict exists $forward $key]} {
            foreach ref [dict get $forward $key] {
                set kind [lindex $ref 0]
                if {$kind in {props mats curves sets} || ($type eq "loadcols" && $kind eq "loads")} {
                    if {[dict exists $forward $ref]} {lappend related $ref}
                }
            }
        }
        foreach ref $related {
            if {![dict exists $selected $ref]} {dict set selected $ref 1; lappend queue $ref}
        }
    }
    return [dict create workflow $workflow mode direct targets $targets presets $presets remove $queue protected {} graph {}]
}
proc ::PresetComponentCleanup::DropDeletionList {targets} {
    # 兼容先前 Drop 的调用入口，三个流程实际使用同一个实现。
    return [DeletionList drop $targets]
}
proc ::PresetComponentCleanup::Execute {plan} {
    set presets {}
    if {[dict exists $plan presets]} {set presets [dict get $plan presets]}
    if {[dict exists $plan mode] && [dict get $plan mode] eq "direct"} {
        # 只复核用户确认的对象身份，不再执行任何关联安全检查。
        dict for {id name} [dict get $plan targets] {
            if {[Read [list comps $id] name] ne $name} {error "组件 ID=$id 已变化，请重新检查。"}
        }
        dict for {key name} $presets {
            if {[Read $key name] ne $name} {error "[Label [lindex $key 0]] ID=[lindex $key 1] 已变化，请重新检查。"}
        }
    } else {
        # 兼容旧计划；三个流程的交互入口均不再生成这种计划。
        set fresh [Plan [dict get $plan workflow] [dict get $plan targets] $presets]
        if {$fresh ne $plan} {error "对象或引用关系已变化，本次未删除，请重新检查。"}
    }
    set removed 0
    set code [catch {
        # 删引用者 → 集合 → 组件(连带网格) → 专属属性/材料/曲线；不单独删节点/单元。
        foreach type {loadsteps outputblocks groups loads loadcols sets comps props mats curves} {
            set wanted {}
            foreach key [dict get $plan remove] {
                if {[lindex $key 0] eq $type} {dict set wanted [lindex $key 1] 1}
            }
            if {![dict size $wanted]} {continue}
            set ids {}
            foreach id [Ids $type all] {if {[dict exists $wanted $id]} {lappend ids $id}}
            # HM 可能随父实体删除从属对象，因此只删除当前仍存在的候选 ID。
            for {set i 0} {$i < [llength $ids]} {incr i 1000} {
                set chunk [lrange $ids $i [expr {$i+999}]]
                if {[catch {
                    *createmark $type 1 {*}$chunk
                    *deletemark $type 1
                } failure]} {error "$type 删除命令失败（ID：[join [lrange $chunk 0 9] {、}]）：$failure；失败批次可能已部分生效，请检查模型。"}
                incr removed [llength $chunk]
            }
        }
        set remaining {}
        foreach type {comps props mats curves sets loads loadcols groups loadsteps outputblocks} {
            set wanted {}
            foreach key [dict get $plan remove] {if {[lindex $key 0] eq $type} {dict set wanted [lindex $key 1] 1}}
            if {![dict size $wanted]} {continue}
            foreach id [Ids $type all] {if {[dict exists $wanted $id]} {lappend remaining "$type ID=$id"}}
        }
        if {[llength $remaining]} {error "以下对象仍存在：\n[Summary $remaining]"}
        # 删除后复核共享依赖，不能仅凭原生命令没有报错就报告成功。
        dict for {key reason} [dict get $plan protected] {
            set before [dict get $plan graph $key]
            if {[lindex $key 0] ni {elems nodes loads} && [Read $key name] ne [lindex $before 0]} {
                error "共享对象 $key 身份发生变化，请检查模型。"
            }
            if {[Refs $key 0] ne [lindex $before 1]} {error "共享对象 $key 的引用发生变化，请检查模型。"}
        }
    } message options]
    if {$code} {return -options $options "清理中止（已执行删除 $removed 个对象）：$message"}
    return $removed
}
proc ::PresetComponentCleanup::WipeCaseLayer {} {
    # 名字无关地清空「案例层」：全部分析步/输出块/载荷/载荷集 + 非连接组，及其专属集合。
    # 保留：连接组（TIE/General_CONTACT/SURFACE_INTERACTION，COHESIVE 即 SURFACE_INTERACTION）
    #       及被它/组件/属性/材料正向引用的集合（连接主从面、材料/截面区域集合，如 MID-PLASTIC-*）。
    # 一律用正向引用判定保护，不依赖反向交叉引用——后者会漏报截面→elset，正是先前误删/误报的根源。
    set connectionCards {TIE General_CONTACT SURFACE_INTERACTION}
    # 1. 连接组保留；其余 groups（质量缩放、别的工况遗留组）归入案例层待删。
    set connGroups {}; set caseObjects {}
    foreach id [Ids groups all] {
        if {[Read [list groups $id] cardimage] in $connectionCards} {
            lappend connGroups [list groups $id]
        } else {
            lappend caseObjects [list groups $id]
        }
    }
    # 2. 全部分析步/输出块/载荷集/载荷都是案例层（网住 OUT_COHESIVE、ALL_* 等非标准名遗留项）。
    foreach type {loadsteps outputblocks loadcols loads} {
        foreach id [Ids $type all] {lappend caseObjects [list $type $id]}
    }
    # 3. 受保护集合：存活对象（连接组 + 全部 comps/props/mats）正向引用到的 sets。
    set protectedSets {}
    set survivors $connGroups
    foreach type {comps props mats} {
        foreach id [Ids $type all] {lappend survivors [list $type $id]}
    }
    foreach key $survivors {
        foreach ref [Refs $key 0] {
            if {[lindex $ref 0] eq "sets"} {dict set protectedSets $ref 1}
        }
    }
    # 4. 待删集合 = 案例对象正向引用到的 sets − 受保护集合。
    set setsToDelete {}
    foreach key $caseObjects {
        foreach ref [Refs $key 0] {
            if {[lindex $ref 0] eq "sets" && ![dict exists $protectedSets $ref]} {
                dict set setsToDelete $ref 1
            }
        }
    }
    # 5. 删除：引用者先于被引用集合；分批，只删仍存在的 ID（父对象删除可能级联）。
    set remove [concat $caseObjects [dict keys $setsToDelete]]
    set removed 0
    foreach type {loadsteps outputblocks groups loadcols loads sets} {
        set wanted {}
        foreach key $remove {if {[lindex $key 0] eq $type} {dict set wanted [lindex $key 1] 1}}
        if {![dict size $wanted]} {continue}
        set ids {}
        foreach id [Ids $type all] {if {[dict exists $wanted $id]} {lappend ids $id}}
        for {set i 0} {$i < [llength $ids]} {incr i 1000} {
            set chunk [lrange $ids $i [expr {$i+999}]]
            if {![llength $chunk]} {continue}
            if {[catch {
                *createmark $type 1 {*}$chunk
                *deletemark $type 1
            } failure]} {error "案例层清空失败：$type 删除命令出错（ID：[join [lrange $chunk 0 9] {、}]）：$failure；失败批次可能已部分生效，请检查模型。"}
            incr removed [llength $chunk]
        }
    }
    return $removed
}
proc ::PresetComponentCleanup::Confirm {workflow parent statusCommand refreshCommand} {
    variable Busy
    if {$Busy} {return 0}
    set Busy 1; set touched 0; set saved {}; set cursor {}; set failed 0
    set code [catch {
        set targets [Detect $workflow]
        set presets [DetectPresets $workflow]
        set total [expr {[dict size $targets]+[dict size $presets]}]
        if {$total} {
            set lines {}
            dict for {id name} $targets {lappend lines "组件 $name（ID=$id）"}
            dict for {key name} $presets {lappend lines "[Label [lindex $key 0]] $name（ID=[lindex $key 1]）"}
            set note "是否删除这些对象及其关联对象？不再检查关联对象是否共享；删除可能影响使用这些对象的其他组件，请先保存模型副本。"
            set answer [tk_messageBox -parent $parent -icon question -type yesno -default no \
                -title "发现其他工况的预设对象" -message "发现 $total 个其他工况预设对象：\n[Summary $lines]\n\n$note\n选择否则保留并继续名称检查。"]
            if {$answer eq "yes"} {
                if {[winfo exists $parent]} {
                    set saved [wm attributes [winfo toplevel $parent] -disabled]; set cursor [$parent cget -cursor]
                    wm attributes [winfo toplevel $parent] -disabled 1; $parent configure -cursor watch
                }
                set label "正在定位其他工况预设待删对象中"
                uplevel #0 [linsert $statusCommand end $label]
                update idletasks
                set plan [DeletionList $workflow $targets $presets]
                uplevel #0 [linsert $statusCommand end "正在清理其他工况预设对象中"]
                update idletasks
                set touched 1
                Execute $plan
            }
        }
    } message]
    if {$saved ne {} && [winfo exists $parent]} {
        catch {wm attributes [winfo toplevel $parent] -disabled $saved}; catch {$parent configure -cursor $cursor}
    }
    if {$touched} {
        if {[catch {uplevel #0 $refreshCommand} refreshError]} {set code 1; append message "\n刷新组件失败：$refreshError"}
    }
    set Busy 0
    if {$code} {
        uplevel #0 [linsert $statusCommand end "其他工况组件清理未完成"]
        tk_messageBox -parent $parent -icon warning -type ok -title "组件清理未完成" -message $message
        set failed 1
    }
    if {[winfo exists $parent]} {catch {raise $parent}; catch {focus -force $parent}}
    return [expr {!$failed}]
}
