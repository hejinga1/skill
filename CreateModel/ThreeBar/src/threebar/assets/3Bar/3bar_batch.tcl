# hermes-sim 无界面驱动脚本（三杆弯）
#
# 由 hmbatch.exe 执行：
#     hmbatch.exe -tcl 3bar_batch.tcl
#
# 输入输出走环境变量，扁平 key=value 文本，一行一项；列表值用 \x1f 分隔。
# 这样 Tcl 8.5.9（HyperMesh 2020 自带，无 json 包）和 Python 都不需要额外解析器。
#
#   BATCH_SCRIPT_DIR  向导脚本目录（3bar_step1.tcl / 3bar.tcl / mat_pro.tcl 所在目录）
#   BATCH_INPUT       输入文件路径（不存在时读 BATCH_INPUT_TEXT）
#   BATCH_OUTPUT      输出文件路径
#   BATCH_LOG         日志文件路径
#
# 支持的 action：
#   inspect     读模型：组件清单、命名检查、网格状态、包围盒（只读，不保存）
#   build_case  在副本上完成 网格→材料→连接→工况，跑 7 项模型检查
#   export_inp  对副本导出 FRONT/BACK 两个 INP
#   import_step 导入 STEP 几何，按关键字把中框 solid 合并成统一组件后存 hm
#
# 复用策略：source 3bar_step1.tcl 拿到全部向导过程，建一组隐藏 ttk::treeview
# 充当向导各步骤的界面状态，然后把 tk_messageBox / tkwait / 文件对话框换成
# 非阻塞实现，最后按向导原有顺序调用。建模逻辑完全沿用原脚本，不重写。

# hmbatch 默认 encoding system 是 cp936(GBK)，本文件是 UTF-8。
# 用与 3bar_step1.tcl 相同的自重载技巧：先按 UTF-8 把自己重新 source 一遍，
# 否则文件里的中文串常量会被按 GBK 解码成乱码。
if {![info exists ::__BATCH_UTF8_RELOADED__] && [info script] ne ""} {
    set ::__BATCH_UTF8_RELOADED__ 1
    set __batch_prev_encoding [encoding system]
    set __batch_rc [catch {source -encoding utf-8 [info script]} __batch_msg]
    catch {encoding system $__batch_prev_encoding}
    unset -nocomplain ::__BATCH_UTF8_RELOADED__
    unset -nocomplain __batch_prev_encoding
    if {$__batch_rc} { error $__batch_msg }
    return
}

encoding system utf-8

# 必须在定义任何 tk_* 覆盖之前加载 Tk。
# 反过来的话（先 proc tk_messageBox 再 package require Tk）会让 Tk 初始化挂死——
# Tk 启动过程中可能调用 tk_messageBox，拿到非对话框的返回值就打断了初始化流程。
catch {package require Tk}

# ============================================================================
# 一、基础设施
# ============================================================================

namespace eval ::Batch {
    variable ScriptDir ""
    variable InputFile ""
    variable InputText ""
    variable OutputFile ""
    variable LogFile ""
    variable Input {}
    variable Output {}
    variable LogLines {}
    variable SEP "\x1f"
    variable TemplatePath ""
}

proc ::Batch::Log {level args} {
    variable LogLines
    set msg [join $args " "]
    set stamp [clock format [clock seconds] -format "%H:%M:%S"]
    lappend LogLines "\[$stamp\]\[$level\] $msg"
    catch {puts stderr "\[$stamp\]\[$level\] $msg"}
}

proc ::Batch::FlushLog {} {
    variable LogFile
    variable LogLines
    if {$LogFile eq ""} { return }
    if {[catch {
        set f [open $LogFile w]
        fconfigure $f -encoding utf-8
        foreach line $LogLines { puts $f $line }
        close $f
    } err]} {
        catch {puts stderr "写日志失败：$err"}
    }
}

# 值里的换行会破坏扁平格式，统一压成 " / "
proc ::Batch::Flatten {value} {
    return [string map [list \r\n " / " \n " / " \r " / "] [string trim $value]]
}

proc ::Batch::EncodeList {items} {
    return [join $items $::Batch::SEP]
}

proc ::Batch::ReadInput {} {
    variable InputFile
    variable InputText
    variable Input
    set raw ""
    if {$InputFile ne "" && [file exists $InputFile]} {
        if {[catch {
            set f [open $InputFile r]
            fconfigure $f -encoding utf-8
            set raw [read $f]
            close $f
        } err]} {
            error "读取输入文件失败：$err"
        }
    } elseif {$InputText ne ""} {
        set raw $InputText
    } else {
        error "没有输入：BATCH_INPUT 与 BATCH_INPUT_TEXT 均为空"
    }

    set Input [dict create]
    # 输入可能带 UTF-8 BOM（PowerShell Set-Content -Encoding UTF8 就会加），
    # 不剥掉会把第一个 key 污染成 "\ufeffaction"。
    set raw [string trimleft $raw \uFEFF]
    foreach line [split $raw "\n"] {
        set line [string trim $line]
        if {$line eq "" || [string index $line 0] eq "#"} { continue }
        set eq [string first "=" $line]
        if {$eq < 1} { continue }
        set key [string trim [string range $line 0 [expr {$eq - 1}]]]
        set val [string range $line [expr {$eq + 1}] end]
        dict set Input $key $val
    }
    ::Batch::Log INFO "输入项：[llength [dict keys $Input]]"
}

proc ::Batch::Get {key {default ""}} {
    variable Input
    if {[dict exists $Input $key]} {
        set v [string trim [dict get $Input $key]]
        if {$v eq ""} { return $default }
        return $v
    }
    return $default
}

proc ::Batch::GetList {key} {
    variable SEP
    set raw [::Batch::Get $key ""]
    if {$raw eq ""} { return {} }
    set items {}
    foreach item [split $raw $SEP] {
        set item [string trim $item]
        if {$item ne ""} { lappend items $item }
    }
    return $items
}

proc ::Batch::Set {key value} {
    variable Output
    dict set Output $key [::Batch::Flatten $value]
}

proc ::Batch::SetList {key items} {
    ::Batch::Set $key [::Batch::EncodeList $items]
}

proc ::Batch::WriteOutput {} {
    variable OutputFile
    variable Output
    if {$OutputFile eq ""} { return }
    if {[catch {
        set f [open $OutputFile w]
        fconfigure $f -encoding utf-8
        dict for {k v} $Output { puts $f "$k=$v" }
        close $f
    } err]} {
        catch {puts stderr "写输出失败：$err"}
    }
}

# ============================================================================
# 二、防卡死替换（必须在 source 向导之前装好）
# ============================================================================
# hmbatch 里没有人在场，任何模态框/tkwait 都会把进程挂到超时。
# 这里统一改成"记日志 + 返回默认答案"。

proc tk_messageBox {args} {
    array set opts {-icon info -title "" -message "" -type ok -default ok}
    array set opts $args
    ::Batch::Log NOTIFY "\[$opts(-icon)\] $opts(-title) | [::Batch::Flatten $opts(-message)]"
    switch -- $opts(-default) {
        yes    { return yes }
        no     { return no }
        cancel { return cancel }
        default { return $opts(-default) }
    }
}

proc tk_getSaveFile {args} {
    if {[dict exists $::Batch::Input save_path]} {
        return [dict get $::Batch::Input save_path]
    }
    return ""
}

proc tk_getOpenFile {args} {
    if {[dict exists $::Batch::Input open_path]} {
        return [dict get $::Batch::Input open_path]
    }
    return ""
}

# 兜底：任何残留的 tkwait 都不允许阻塞
if {[llength [info commands tkwait]] > 0} {
    rename tkwait ::Batch::__original_tkwait
}
proc tkwait {args} {
    ::Batch::Log WARN "tkwait 已被替换为非阻塞（参数：[lindex $args 0]）"
    return
}

# ============================================================================
# 三、加载向导
# ============================================================================

# 模板配置：3bar.tcl 被 EnsureThreeBarModuleLoaded source 时会自己读 hypermesh.ini，
# 那时 ::ThreeRodBend 命名空间才存在，所以这里只校验文件、不提前设命名空间变量。
proc ::Batch::ResolveTemplatePath {} {
    variable ScriptDir
    variable TemplatePath

    set ini [file join $ScriptDir hypermesh.ini]
    if {![file exists $ini]} {
        error "找不到导出模板配置：$ini"
    }
    set tpl ""
    if {[catch {
        set f [open $ini r]
        fconfigure $f -encoding utf-8
        set tpl [string trim [read $f]]
        close $f
    } err]} {
        ::Batch::Log WARN "读取 hypermesh.ini 失败：$err"
    }
    if {$tpl eq ""} {
        error "hypermesh.ini 内容为空：$ini"
    }
    if {![file exists $tpl]} {
        error "Abaqus 导出模板目录不存在：$tpl（来自 $ini）"
    }
    ::Batch::Log INFO "导出模板：$tpl"
    set TemplatePath $tpl
}

proc ::Batch::LoadWizard {} {
    variable ScriptDir

    if {![file isdirectory $ScriptDir]} {
        error "脚本目录不存在：$ScriptDir"
    }
    set step1 [file join $ScriptDir 3bar_step1.tcl]
    if {![file exists $step1]} {
        error "找不到向导主脚本：$step1"
    }

    # 向导自己用这个开关抑制 after 0 自动弹界面
    set ::THREERODSTEP1_NO_AUTOOPEN 1

    ::Batch::Log INFO "source 向导：$step1"
    if {[catch {source -encoding utf-8 $step1} err opts]} {
        return -options $opts "加载向导失败：$err"
    }

    # 确认关键过程都在
    foreach name {
        ::ThreeRodBendStep1::CreateCase
        ::ThreeRodBendStep1::UpdateCase
        ::ThreeRodBendStep1::ExportInp
        ::ThreeRodBendStep1::CheckModel
        ::ThreeRodBendStep1::RunMeshDivision
        ::ThreeRodBendStep1::RefreshMaterialProperties
        ::ThreeRodBendStep1::CreateConnections
        ::ThreeRodBendStep1::CreateCohesiveConnection
        ::ThreeRodBendStep1::GetComponentRows
        ::ThreeRodBendStep1::RefreshMeshList
        ::ThreeRodBendStep1::RefreshMaterialPropertyList
        ::ThreeRodBendStep1::RefreshConnectionList
    } {
        if {[llength [info commands $name]] == 0} {
            error "向导缺少过程：$name"
        }
    }
    ::Batch::Log INFO "向导加载完成"

    ::Batch::ResolveTemplatePath
}

# ============================================================================
# 四、source 之后的无界面化替换
# ============================================================================

proc ::Batch::NeutralizeWizardUi {} {
    # 导航/弹窗/焦点/窗口操作全部变空操作。
    # 注意必须在 LoadWizard 之后调用，否则会被向导的同名过程覆盖。
    proc ::ThreeRodBendStep1::RefreshNavigation {args} { return }
    proc ::ThreeRodBendStep1::RefreshCheckTable {args} { return }
    proc ::ThreeRodBendStep1::ShowCheckSuccessDialog {args} { return }
    proc ::ThreeRodBendStep1::ShowStep1CheckSuccessDialog {args} { return }
    proc ::ThreeRodBendStep1::ShowStep2CheckSuccessDialog {args} { return }
    proc ::ThreeRodBendStep1::ShowStep3CheckSuccessDialog {args} { return }
    proc ::ThreeRodBendStep1::FocusWizardWindow {args} { return }
    proc ::ThreeRodBendStep1::FocusRenamedComponent {args} { return }
    proc ::ThreeRodBendStep1::CenterWindow {args} { return }
    proc ::ThreeRodBendStep1::LockOperationUi {args} { return }
    proc ::ThreeRodBendStep1::UnlockOperationUi {args} { return }
    proc ::ThreeRodBendStep1::CloseWizard {args} { return }
    proc ::ThreeRodBendStep1::OpenMaterialManager {args} { return }
    proc ::ThreeRodBendStep1::OpenTieManager {args} { return }
    proc ::ThreeRodBendStep1::OpenMeshMethodPanel {args} { return }
    proc ::ThreeRodBendStep1::OpenRenameDialog {args} { return }

    # 未使用的属性/材料：批处理没人点弹窗。原版这里返回 yes 表示"忽略"，
    # 残留会一直留着导致 material 检查不过。改成 delete，让原版的
    # DeleteUnusedMaterialEntities 自动清理（它删前会重新查询引用状态，
    # 只删确认未使用的，且先删 props 再删 mats，安全）。
    proc ::ThreeRodBendStep1::ShowUnusedMaterialDialog {unused} {
        ::Batch::Log INFO "发现未使用的属性/材料，自动删除：[::Batch::Flatten [join [::ThreeRodBendStep1::UnusedMaterialEntityDetails $unused] {；}]]"
        return delete
    }

    ::Batch::Log INFO "向导界面调用已全部替换为非阻塞实现"
}

# ============================================================================
# 五、隐藏界面状态（treeview）
# ============================================================================
# 向导各步骤把状态存在这些表里，列定义与向导 BuildStep1/2/3/4/6 一致。

proc ::Batch::BuildTrees {} {
    foreach path {.batchTree1 .batchTree2 .batchTree3 .batchTree4 .batchTree8} {
        catch {destroy $path}
    }
    ttk::treeview .batchTree1 -columns {name participate mesh material status} -show headings
    ttk::treeview .batchTree2 -columns {name status meshEnabled method} -show headings
    ttk::treeview .batchTree3 -columns {name material elementType thickness} -show headings
    ttk::treeview .batchTree4 -columns {master slave relation tolerance} -show headings
    ttk::treeview .batchTree8 -columns {item status detail} -show headings
    set ::ThreeRodBendStep1::Step1Tree .batchTree1
    set ::ThreeRodBendStep1::Step2Tree .batchTree2
    set ::ThreeRodBendStep1::Step3Tree .batchTree3
    set ::ThreeRodBendStep1::Step4Tree .batchTree4
    set ::ThreeRodBendStep1::Step8Tree .batchTree8
    ::Batch::Log INFO "隐藏组件表已创建"
}

# 读模型里全部组件，填 Step1Tree。
# participating = 显式保留集合；excluded = 显式排除集合；都没给则全部参与。
proc ::Batch::PopulateComponentTree {} {
    set participating [::Batch::GetList participate]
    set excluded [dict create]
    foreach name [::Batch::GetList exclude] {
        dict set excluded [string tolower $name] 1
    }

    if {[catch {
        *createmark comps 1 all
        set compIds [hm_getmark comps 1]
    } err]} {
        error "读取组件列表失败：$err"
    }

    set names {}
    foreach compId $compIds {
        if {[catch {set nm [string trim [hm_getvalue comps id=$compId dataname=name]]}]} { continue }
        if {$nm ne ""} { lappend names $nm }
    }

    .batchTree1 delete [.batchTree1 children {}]
    set kept {}
    foreach compName [lsort -dictionary -unique $names] {
        if {[::ThreeRodBendStep1::IsBuiltInRodComponent $compName]} { continue }
        set mark "☑"
        if {[llength $participating] > 0} {
            set mark [expr {[lsearch -exact $participating $compName] >= 0 ? "☑" : "☐"}]
        }
        if {[dict exists $excluded [string tolower $compName]]} { set mark "☐" }
        lassign [::ThreeRodBendStep1::ParseComponentName $compName] __valid meshShort materialShort
        .batchTree1 insert {} end -values [list $compName $mark $meshShort $materialShort "待检查"]
        if {$mark eq "☑"} { lappend kept $compName }
    }
    set totalCount [llength $names]
    set keptCount [llength $kept]
    ::Batch::Log INFO "组件表：$totalCount 个模型组件，$keptCount 个参与计算"
    if {[llength $kept] == 0} { error "没有参与计算的组件" }

    # Step2Tree（网格表）也要填。原向导是用户点"下一步"时由 RefreshMeshList
    # 从 Step1Tree 派生的，而它依赖的 GetParticipatingComponentNames 判的是
    # "?" 而不是 "☑"，批处理里调它也派生不出东西，结果 RunMeshDivision
    # 读到空表直接返回"请先勾选需要划分网格的组件"，后面全部连锁失败。
    # 这里按 Step1 的勾选列直接同步，列定义与 3bar_step1.tcl:4305 一致。
    ::Batch::SyncMeshTreeFromStep1
    return $kept
}

# 按 Step1Tree 的勾选状态填 Step2Tree：[组件名, 状态, 网格勾选, 网格方法]
proc ::Batch::SyncMeshTreeFromStep1 {} {
    if {![winfo exists .batchTree1] || ![winfo exists .batchTree2]} { return }
    .batchTree2 delete [.batchTree2 children {}]
    set synced 0
    foreach item [.batchTree1 children {}] {
        lassign [.batchTree1 item $item -values] compName mark meshShort __matShort
        if {$mark ne "☑"} { continue }
        set method ""
        catch {set method [::ThreeRodBendStep1::GetDefaultMeshMethodForComponent $compName]}
        if {$method eq ""} { set method "复杂四面体" }
        .batchTree2 insert {} end -values [list $compName "待检查" "☑" $method]
        incr synced
    }
    ::Batch::Log INFO "网格表已同步：$synced 个参与组件"
}

# ThreeBar 只创建并划分三杆；其他参与组件必须由上游网格流程完成。
proc ::Batch::ValidateExternalMeshes {participating} {
    set missing {}
    foreach compName $participating {
        if {[::ThreeRodBendStep1::IsBuiltInRodComponent $compName]} { continue }
        if {[catch {
            lassign [::ThreeRodBendStep1::GetMeshElementTypes $compName] hasMesh meshStatus
        } message]} {
            lappend missing "$compName（无法读取网格状态：$message）"
            continue
        }
        if {!$hasMesh} {
            lappend missing "$compName（$meshStatus）"
        }
    }
    if {[llength $missing] > 0} {
        error "以下参与组件缺少网格；ThreeBar 不负责非三杆组件网格划分，请先由上游网格技能处理：\n[join $missing \n]"
    }
    return 1
}

# ============================================================================
# 六、参数写入向导命名空间
# ============================================================================

# 预加载三个懒加载模块。3bar.tcl 里才是真正的建模/导出实现，
# 不先加载的话后面每一步都会各自触发一次 source，错误也暴露得晚。
proc ::Batch::EnsureModules {} {
    foreach loader {EnsureTieModuleLoaded EnsureThreeBarModuleLoaded EnsureMaterialModuleLoaded} {
        if {[catch {::ThreeRodBendStep1::$loader} err]} {
            error "加载模块 $loader 失败：$err"
        }
    }
}

proc ::Batch::ApplyMaterialPaths {} {
    # mat_pro.tcl source 时会按脚本目录推导默认值；模块加载后再覆盖用户路径。
    set mapCsv [::Batch::Get material_mapping_csv ""]
    if {$mapCsv ne "" && [file exists $mapCsv]} {
        if {[catch {set ::matManager::materialdictepath $mapCsv} err]} {
            ::Batch::Log WARN "设定材料映射表路径失败：$err"
        }
    }
    set libDir [::Batch::Get material_library_dir ""]
    if {$libDir ne "" && [file isdirectory $libDir]} {
        if {[catch {set ::matManager::materialepath $libDir} err]} {
            ::Batch::Log WARN "设定材料库路径失败：$err"
        }
    }
}

# 导出的失败信息被向导内部 catch 吃掉堆栈（只剩一句 "bad window path name ..."），
# 这里包一层把 errorinfo 落到日志。必须在 3bar.tcl 加载后才能装。
# 注意用 interp alias 而不是 rename：rename 会把过程改到 ::Batch 命名空间，
# 过程里的 `variable Xxx` 就找不到 ::ThreeRodBend::Xxx 了。
proc ::Batch::InstrumentExport {} {
    if {[llength [info commands ::Batch::__orig_ExportAutomaticCases]] > 0} { return }
    if {[llength [info commands ::ThreeRodBend::ExportAutomaticCases]] == 0} { return }
    rename ::ThreeRodBend::ExportAutomaticCases ::Batch::__orig_ExportAutomaticCases
    proc ::Batch::__export_wrapper {calculateTime massScale} {
        set code [catch {
            ::Batch::__orig_ExportAutomaticCases $calculateTime $massScale
        } result opts]
        if {$code} {
            if {[dict exists $opts -errorinfo]} {
                ::Batch::Log ERROR "导出用例失败：$result"
                ::Batch::Log ERROR [dict get $opts -errorinfo]
            }
            return -options $opts $result
        }
        return $result
    }
    interp alias {} ::ThreeRodBend::ExportAutomaticCases {} ::Batch::__export_wrapper
    ::Batch::Log INFO "已安装导出错误追踪"
}

proc ::Batch::ApplyCaseParams {} {
    # ApplyCaseParams 会写 ::ThreeRodBend::MassFrequence；必须先创建该命名空间。
    ::Batch::EnsureModules
    ::Batch::ApplyMaterialPaths
    set ::ThreeRodBendStep1::RodMode [::Batch::Get rod_mode "跨距"]
    set ::ThreeRodBendStep1::RodDistance [::Batch::Get rod_distance "140"]
    set ::ThreeRodBendStep1::RodDiameter [::Batch::Get rod_diameter "6"]
    set ::ThreeRodBendStep1::LoadType [::Batch::Get load_type "加载位移"]
    set ::ThreeRodBendStep1::LoadValue [::Batch::Get load_value "8"]
    set ::ThreeRodBendStep1::CalculationTime [::Batch::Get calculation_time "10"]
    set ::ThreeRodBendStep1::MassScale [::Batch::Get mass_scale "1.6e-5"]
    set ::ThreeRodBend::MassFrequence [::Batch::Get mass_scaling_frequency "1"]
    set ::ThreeRodBend::CohesiveCriterion [::Batch::Get cohesive_criterion "QUADS"]
    set ::ThreeRodBend::CohesiveNormalStress [::Batch::Get cohesive_normal_stress "50"]
    set ::ThreeRodBend::CohesiveShearStress1 [::Batch::Get cohesive_shear_stress_1 "60"]
    set ::ThreeRodBend::CohesiveShearStress2 [::Batch::Get cohesive_shear_stress_2 "60"]
    set ::ThreeRodBend::CohesiveMixedMode [::Batch::Get cohesive_mixed_mode "BK"]
    set ::ThreeRodBend::CohesiveFractureEnergy [::Batch::Get cohesive_fracture_energy ""]
    set ::ThreeRodBend::CohesivePower [::Batch::Get cohesive_power "2.0"]
    set ::ThreeRodBend::CohesiveNormalFractureEnergy [::Batch::Get cohesive_normal_fracture_energy "0.1"]
    set ::ThreeRodBend::CohesiveShearFractureEnergy1 [::Batch::Get cohesive_shear_fracture_energy_1 "0.15"]
    set ::ThreeRodBend::CohesiveShearFractureEnergy2 [::Batch::Get cohesive_shear_fracture_energy_2 "0.15"]
    set cohesiveCfg [::ThreeRodBend::CohesiveConfig]
    set ::ThreeRodBend::PreserveExistingMaterials [expr {
        [string tolower [::Batch::Get preserve_existing_materials "false"]] in {true 1 yes}
    }]
    set outputStressStrain [expr {
        !([string tolower [::Batch::Get output_stress_strain "true"]] in {false 0 no})
    }]
    set ::ThreeRodBendStep1::OutputS $outputStressStrain
    set ::ThreeRodBendStep1::OutputU 1
    set ::ThreeRodBendStep1::OutputHistory 1
    set ::ThreeRodBendStep1::OutputMID 1
    set ::ThreeRodBendStep1::OutputCOHESIVE 1
    set ::ThreeRodBendStep1::OutputSInterval [::Batch::Get output_field_interval "0.1"]
    set ::ThreeRodBendStep1::OutputUInterval [::Batch::Get output_field_interval "0.1"]
    set ::ThreeRodBendStep1::OutputMIDInterval [::Batch::Get output_field_interval "0.1"]
    set ::ThreeRodBendStep1::OutputCOHESIVEInterval [::Batch::Get output_field_interval "0.1"]
    set ::ThreeRodBendStep1::OutputHistoryInterval [::Batch::Get output_history_interval "0.01"]
    set requestedDirs [::Batch::GetList export_directions]
    if {[llength $requestedDirs] > 0} {
        set ::ThreeRodBendStep1::ExportFront 0
        set ::ThreeRodBendStep1::ExportBack 0
        foreach dir $requestedDirs {
            set upper [string toupper [string trim $dir]]
            if {$upper eq "FRONT"} {
                set ::ThreeRodBendStep1::ExportFront 1
            } elseif {$upper eq "BACK"} {
                set ::ThreeRodBendStep1::ExportBack 1
            } else {
                error "未知导出方向：$dir（仅支持 FRONT / BACK）"
            }
        }
        if {!$::ThreeRodBendStep1::ExportFront && !$::ThreeRodBendStep1::ExportBack} {
            error "export_directions 至少需要指定一个有效方向（FRONT / BACK）"
        }
    } else {
        set ::ThreeRodBendStep1::ExportFront 1
        set ::ThreeRodBendStep1::ExportBack 1
    }
    set ::ThreeRodBendStep1::SubmitJob 0
    set ::ThreeRodBendStep1::ParamChangeOption 1

    set metal [::Batch::Get metal_component ""]
    set plastic [::Batch::Get plastic_component ""]
    if {$metal eq "" || $plastic eq ""} {
        error "必须提供 metal_component 和 plastic_component"
    }
    if {$metal eq $plastic} { error "金属中框与塑胶中框不能是同一个组件" }
    set ::ThreeRodBendStep1::MetalComponent $metal
    set ::ThreeRodBendStep1::PlasticComponent $plastic

    lassign [::ThreeRodBendStep1::ValidateMidComponentSelection] valid reason
    if {!$valid} { error $reason }

    set pairMasters [::Batch::GetList cohesive_pair_masters]
    set pairSlaves [::Batch::GetList cohesive_pair_slaves]
    if {[llength $pairMasters] > 0 || [llength $pairSlaves] > 0} {
        if {[llength $pairMasters] != [llength $pairSlaves] || [llength $pairMasters] == 0} {
            error "cohesive_pair_masters 与 cohesive_pair_slaves 数量不一致或为空"
        }
        set participatingNames {}
        foreach item [.batchTree1 children {}] {
            lassign [.batchTree1 item $item -values] nm mark
            if {$mark eq "☑"} { lappend participatingNames $nm }
        }
        set pairs {}
        set hasPrimary 0
        set primaryKey [lsort [list [string tolower $metal] [string tolower $plastic]]]
        foreach m $pairMasters s $pairSlaves {
            if {[::ThreeRodBendStep1::IsBuiltInRodComponent $m] ||
                [::ThreeRodBendStep1::IsBuiltInRodComponent $s]} {
                error "cohesive_pairs 不能包含内置杆组件：$m / $s"
            }
            if {[lsearch -exact $participatingNames $m] < 0 ||
                [lsearch -exact $participatingNames $s] < 0} {
                error "cohesive_pairs 组件不存在于参与计算列表：$m / $s"
            }
            if {[lsort [list [string tolower $m] [string tolower $s]]] eq $primaryKey} {
                set hasPrimary 1
            }
            lappend pairs [list $m $s]
        }
        if {!$hasPrimary} {
            error "cohesive_pairs 必须包含主金属/塑胶中框配对：$metal / $plastic"
        }
        set ::ThreeRodBend::CohesivePairs $pairs
        ::ThreeRodBend::GetCohesivePairs
    } else {
        set ::ThreeRodBend::CohesivePairs {}
    }

    ::Batch::Log INFO "工况参数：支撑=$::ThreeRodBendStep1::RodMode $::ThreeRodBendStep1::RodDistance mm，加载=$::ThreeRodBendStep1::LoadType $::ThreeRodBendStep1::LoadValue，杆径=$::ThreeRodBendStep1::RodDiameter mm，时长=$::ThreeRodBendStep1::CalculationTime ms，质量缩放=$::ThreeRodBendStep1::MassScale（频率=$::ThreeRodBend::MassFrequence）"
    set effectivePairs [::ThreeRodBend::GetCohesivePairs]
    set pairLabels {}
    foreach ep $effectivePairs {
        lappend pairLabels "[lindex $ep 0] <-> [lindex $ep 1]"
    }
    if {[dict get $cohesiveCfg mixed_mode] eq "NONE"} {
        ::Batch::Log INFO "COHESIVE 参数：准则=[dict get $cohesiveCfg criterion]（[dict get $cohesiveCfg normal_stress]/[dict get $cohesiveCfg shear_stress_1]/[dict get $cohesiveCfg shear_stress_2]），演化=ENERGY（断裂能=[dict get $cohesiveCfg fracture_energy]），配对=[join $pairLabels {；}]"
    } else {
        ::Batch::Log INFO "COHESIVE 参数：准则=[dict get $cohesiveCfg criterion]（[dict get $cohesiveCfg normal_stress]/[dict get $cohesiveCfg shear_stress_1]/[dict get $cohesiveCfg shear_stress_2]），演化=ENERGY/[dict get $cohesiveCfg mixed_mode]（POWER=[dict get $cohesiveCfg power]，G=[dict get $cohesiveCfg normal_fracture_energy]/[dict get $cohesiveCfg shear_fracture_energy_1]/[dict get $cohesiveCfg shear_fracture_energy_2]），配对=[join $pairLabels {；}]"
    }
}

# 统计当前会话里实际留存的组件，返回 [组件名列表, 明细列表]。
#
# 调用时机有讲究：必须在 *writefile 之前调用。实测 writefile 之后同一会话里
# `hm_getmark comps 1 all` 只返回 1 个组件，而用独立进程重读同一文件能正常
# 拿到全部——是 HyperMesh 写入后的会话状态问题，不是文件问题。
proc ::Batch::CollectFinalComponents {} {
    set names {}
    set details {}
    if {[catch {
        *clearmarkall 1
        *createmark comps 1 all
        set ids [hm_getmark comps 1]
        ::Batch::Log INFO "副本组件统计：hm_getmark 返回 [llength $ids] 个"
        foreach cid $ids {
            # hm_getvalue 可能返回带空格/多词的字符串，set 会当成列表，
            # 后面 "$nm(单元 $e)" 就会炸 "variable isn't array"。
            # 用 join 压成单词再 trim。
            set nm [string trim [join [hm_getvalue comps id=$cid dataname=name]]]
            if {$nm eq ""} { continue }
            set e 0
            catch {
                *clearmark elems 1
                *createmark elems 1 "by comp" $nm
                set e [hm_marklength elems 1]
            }
            lappend names $nm
            lappend details "$nm\(单元 $e\)"
        }
    } err]} {
        ::Batch::Log WARN "统计副本组件失败：$err"
    }
    return [list $names $details]
}

# 按前缀在现存组件里找改名后的那个。
# 组件名格式是 <前缀...>-<网格简称>-<材料简称>，改名通常只动最后一段，
# 所以取前两段（去掉材料段）做前缀匹配，要求只剩一个候选。
proc ::Batch::FindComponentByPrefix {wanted existing} {
    set parts [split $wanted "-"]
    if {[llength $parts] < 2} { return "" }
    # 前缀 = 去掉最后一段（材料段）
    set prefix [join [lrange $parts 0 end-1] "-"]
    if {$prefix eq ""} { return "" }
    set hits {}
    foreach name $existing {
        if {[string equal -length [expr {[string length $prefix] + 1}] \
                 "$prefix-" [string range "$name-" 0 [string length $prefix]]]} {
            lappend hits $name
        }
    }
    if {[llength $hits] == 1} { return [lindex $hits 0] }
    return ""
}


# 把旧组件名对应的 props / mats 实体改名为新组件名。
#
# 为什么需要：组件改名后 mat_pro.tcl 的 UpdateGiveMatandPro 发现新名字的 props
# 不存在，会 *createentity 新建一个（mat_pro.tcl:636-638），而组件的 propertyid
# 仍指向旧 props，模型检查随即报"propertyid 从属关系不一致"。
# 正确做法是把旧实体就地改名，让组件的引用继续有效。
proc ::Batch::RenameMaterialEntities {oldName newName} {
    if {$oldName eq $newName} { return }
    set renamed [list]
    foreach entity {props mats} {
        if {[catch {
            *createmark $entity 1 $oldName
            set ids [hm_getmark $entity 1]
        }]} { continue }
        foreach id $ids {
            if {$id eq "" || $id == 0} { continue }
            # 目标名已被占用时不能覆盖，跳过并记录
            if {![catch {set exist [hm_getvalue $entity name=$newName dataname=id]}] &&
                [llength $exist] == 1 && [lindex $exist 0] != 0 &&
                [lindex $exist 0] != $id} {
                ::Batch::Log WARN "$entity '$newName' 已被 ID=[lindex $exist 0] 占用，跳过 ID=$id 改名"
                continue
            }
            if {[catch {*setvalue $entity id=$id name=$newName} err]} {
                ::Batch::Log WARN "$entity ID=$id 改名失败：$err"
                continue
            }
            lappend renamed "$entity ID=$id"
        }
    }
    if {[llength $renamed] > 0} {
        ::Batch::Log INFO "已同步实体名：$oldName → $newName（[join $renamed {、}]）"
    } else {
        ::Batch::Log INFO "没有需要改名的 props/mats（旧名 $oldName 未找到对应实体）"
    }
}

proc ::Batch::OpenModel {path {readonly 0}} {
    if {![file exists $path]} { error "模型文件不存在：$path" }
    # 关键：*readfile 之前必须先 *templatefileset 注册 solver 卡片定义。
    # 无头会话默认不加载，此时 hm_getvalue dataname=cardimage 一律返回 <None>，
    # *setvalue 卡片属性（如 HOURGLASS 的 639）也会报 Invalid dataname。
    # 这一步让向导原有的卡片校验和卡片属性写入全部恢复正常。
    variable TemplatePath
    if {$TemplatePath ne ""} {
        if {[catch {*templatefileset $TemplatePath} err]} {
            ::Batch::Log WARN "templatefileset 失败：$err"
        } else {
            ::Batch::Log INFO "已注册 Abaqus Explicit 卡片定义：$TemplatePath"
        }
    }
    if {[catch {hm_setsolver abaqus} err]} {
        ::Batch::Log DEBUG "hm_setsolver：$err"
    }
    # 会话里可能已有未保存模型，*readfile 会弹“是否继续”的交互框，
    # 批处理下这是 FatalError。hm_answernext yes 让所有确认默认通过。
    catch {hm_answernext yes}
    ::Batch::Log INFO "打开模型：$path"
    set rc [catch {*readfile $path 0} err]
    if {$rc} {
        ::Batch::Log WARN "静默打开失败，重试：$err"
        if {[catch {*readfile $path} err2]} {
            error "打开模型失败：$err2"
        }
    }
}

# ============================================================================
# 七、action: inspect
# ============================================================================

proc ::Batch::ActionInspect {} {
    set hmPath [::Batch::Get hm_path ""]
    if {$hmPath eq ""} { error "缺少 hm_path" }
    ::Batch::OpenModel $hmPath

    if {[catch {::ThreeRodBendStep1::EnsureMaterialModuleLoaded} err]} {
        error "加载材料模块失败：$err"
    }
    ::Batch::ApplyMaterialPaths

    set matDict [dict create]
    if {[catch {set matDict [::matManager::readmatdict $::matManager::materialdictepath]}]} {
        ::Batch::Log WARN "读取材料映射表失败"
    }

    # 材料简称 → 材质分类（CSV 第 5 列），供 agent 区分金属/塑胶中框候选。
    # readmatdict 只取第 3/4 列，这里自己再扫一遍拿第 5 列。
    set catDict [dict create]
    set csvPath $::matManager::materialdictepath
    if {[file exists $csvPath]} {
        if {[catch {
            set f [open $csvPath r]
            fconfigure $f -encoding utf-8
            set first 1
            while {[gets $f line] != -1} {
                if {$first} {
                    set line [string trimleft $line \uFEFF]
                    set first 0
                }
                if {[string trim $line] eq ""} { continue }
                set cols [split [string trim $line] ","]
                if {[llength $cols] < 5} { continue }
                set short [string trim [lindex $cols 3]]
                set cat [string trim [lindex $cols 4]]
                if {$short ne "" && $cat ne ""} {
                    dict set catDict [string tolower $short] $cat
                }
            }
            close $f
        } err]} {
            ::Batch::Log WARN "读取材质分类失败：$err"
        }
    }

    if {[catch {
        *createmark comps 1 all
        set compIds [hm_getmark comps 1]
    } err]} {
        error "读取组件列表失败：$err"
    }

    set rows {}
    set invalid {}
    foreach compId $compIds {
        if {[catch {set nm [string trim [hm_getvalue comps id=$compId dataname=name]]}]} { continue }
        if {$nm eq ""} { continue }
        if {[::ThreeRodBendStep1::IsBuiltInRodComponent $nm]} { continue }

        lassign [::ThreeRodBendStep1::GetMeshElementTypes $nm] hasMesh meshState
        set elemCount 0
        if {$hasMesh} {
            catch {
                *createmark elems 1 "by comp" $nm
                set elemCount [hm_marklength elems 1]
                *clearmark elems 1
            }
        }

        set info [dict create]
        if {[catch {set info [::matManager::parseCompName $nm]} perr]} {
            set info [dict create ok 0 reason "命名解析失败：$perr" matkey "" key "" elemtype ""]
        }
        set ok [dict get $info ok]
        set reason [dict get $info reason]
        set matKey [dict get $info matkey]
        set fullName ""
        set category ""
        if {$matKey ne "" && [dict exists $matDict $matKey]} {
            set fullName [dict get $matDict $matKey]
        }
        if {$matKey ne "" && [dict exists $catDict $matKey]} {
            set category [dict get $catDict $matKey]
        }
        if {!$ok} { lappend invalid "$nm：$reason" }

        set solids [::Batch::StepSolidIds $nm]
        lappend rows [list \
            name $nm \
            solids [llength $solids] \
            solid_ids [::Batch::EncodeList $solids] \
            mesh_short [dict get $info key] \
            material_short $matKey \
            material_full $fullName \
            material_category $category \
            element_type [dict get $info elemtype] \
            has_mesh $hasMesh \
            element_count $elemCount \
            mesh_status $meshState \
            naming_ok $ok \
            naming_reason $reason]
    }

    # 模型包围盒（用于校验支撑距离）
    set bbox {}
    if {[catch {
        *createmark comps 1 all
        set bb [hm_getboundingbox comps 1 1 0 0]
        if {[llength $bb] == 6} { set bbox $bb }
    } err]} {
        ::Batch::Log WARN "读取包围盒失败：$err"
    }

    ::Batch::Set status ok
    ::Batch::Set model_name [file rootname [file tail [file normalize $hmPath]]]
    ::Batch::Set component_count [llength $rows]
    ::Batch::Set invalid_count [llength $invalid]
    ::Batch::SetList invalid_names $invalid
    if {[llength $bbox] == 6} {
        ::Batch::Set bbox [join $bbox $::Batch::SEP]
        ::Batch::Set y_length [expr {[lindex $bbox 4] - [lindex $bbox 1]}]
    }
    # 组件明细扁平化成 comp.<n>.<字段>
    set i 0
    foreach row $rows {
        dict for {k v} $row {
            ::Batch::Set "comp.$i.$k" $v
        }
        incr i
    }
    ::Batch::Log INFO "检查完成：[llength $rows] 个组件，[llength $invalid] 个命名不合格"
}

# ============================================================================
# 八、action: build_case
# ============================================================================

proc ::Batch::ActionBuildCase {} {
    set hmPath [::Batch::Get hm_path ""]
    if {$hmPath eq ""} { error "缺少 hm_path" }
    set updateOnly [expr {[string tolower [::Batch::Get update_only "false"]] in {true 1 yes}}]

    ::Batch::OpenModel $hmPath

    # 先建组件表：ValidateMidComponentSelection 要求中框组件能在表里找到
    set kept [::Batch::PopulateComponentTree]
    ::Batch::ApplyCaseParams
    ::Batch::InstrumentExport

    if {!$updateOnly} {
        # 非三杆组件必须由上游网格技能完成；本流程只创建并划分三杆。
        ::Batch::Log INFO "== 外部组件网格检查 =="
        if {[catch {::Batch::ValidateExternalMeshes $kept} err]} {
            error "外部组件网格检查失败：$err"
        }
    }

    # 塑胶中框改名（在副本上做）
    set renameTo [::Batch::Get rename_plastic_to ""]
    if {$renameTo ne ""} {
        set old $::ThreeRodBendStep1::PlasticComponent
        ::Batch::Log INFO "改名：$old → $renameTo"
        if {[catch {::ThreeRodBendStep1::SyncComponentName $old $renameTo} err]} {
            error "塑胶中框改名失败：$err"
        }
        set ::ThreeRodBendStep1::PlasticComponent $renameTo
        if {[llength $::ThreeRodBend::CohesivePairs] > 0} {
            set updatedPairs {}
            foreach pair $::ThreeRodBend::CohesivePairs {
                lassign $pair compA compB
                if {$compA eq $old} { set compA $renameTo }
                if {$compB eq $old} { set compB $renameTo }
                lappend updatedPairs [list $compA $compB]
            }
            set ::ThreeRodBend::CohesivePairs $updatedPairs
        }
        # 同步组件表里的行，否则后续检查仍按旧名找
        foreach item [.batchTree1 children {}] {
            set values [.batchTree1 item $item -values]
            if {[lindex $values 0] eq $old} {
                lset values 0 $renameTo
                .batchTree1 item $item -values $values
            }
        }
        ::ThreeRodBendStep1::RefreshMeshList
        lassign [::ThreeRodBendStep1::ValidateMidComponentSelection] valid reason
        if {!$valid} { error "改名后中框校验失败：$reason" }

        # props/mats 也要跟着改名。
        # SyncComponentName 只改 comps；mat_pro.tcl 的 UpdateGiveMatandPro 在
        # 新名字不存在时会新建一个 props（mat_pro.tcl:636-638），组件仍指向旧的，
        # 于是检查报 propertyid 从属关系不一致。所以这里显式同步旧实体。
        ::Batch::RenameMaterialEntities $old $renameTo
        if {$::ThreeRodBend::PreserveExistingMaterials} {
            if {[catch {::ThreeRodBendStep1::ValidateAndPreserveMaterials} err]} {
                error "改名后核验保留材料失败：$err"
            }
            ::Batch::Log INFO "改名后已同步 props/mats 并保留既有材料"
        } else {
            if {[catch {::ThreeRodBendStep1::RefreshMaterialProperties} err]} {
                error "改名后刷新材料属性失败：$err"
            }
            ::Batch::Log INFO "改名后已同步 props/mats 并刷新材料属性"
        }
    }

    # 默认模式下网格简称必须为 TM；人工明确启用 preserve_existing_materials 时尊重模型实际命名与材料。
    if {!$::ThreeRodBend::PreserveExistingMaterials} {
        set badMesh {}
        foreach item [.batchTree1 children {}] {
            lassign [.batchTree1 item $item -values] nm mark meshShort __mat
            if {$mark ne "☑"} { continue }
            if {![string equal -nocase $meshShort "TM"]} {
                lappend badMesh "$nm（网格简称 $meshShort）"
            }
        }
        if {[llength $badMesh] > 0} {
            error "以下参与组件的网格简称不是 TM：\n[join $badMesh \n]"
        }
    }

    # 副本路径
    set hmDir [file dirname [file normalize $hmPath]]
    set hmBase [file rootname [file tail [file normalize $hmPath]]]
    set copyPath [file join $hmDir "${hmBase}_3bar.hm"]
    dict set ::Batch::Input save_path $copyPath
    dict set ::Batch::Input open_path $copyPath
    set ::ThreeRodBendStep1::ExportDirectory $copyPath
    ::Batch::Log INFO "副本路径：$copyPath"

    set steps {}
    set meshSummary ""

    if {!$updateOnly} {
        set meshSummary "非三杆组件使用上游已有网格；三杆由本流程创建并划分"
        ::Batch::Log INFO $meshSummary
        lappend steps 外部网格检查

        # 第 3 步 材料属性
        if {$::ThreeRodBend::PreserveExistingMaterials} {
            ::Batch::Log INFO "== 材料属性（保留人工已有材料，不按映射表覆盖）=="
            if {[catch {::ThreeRodBendStep1::ValidateAndPreserveMaterials} err]} {
                error "保留已有材料检查失败：$err"
            }
        } else {
            ::Batch::Log INFO "== 材料属性 =="
            if {[catch {::ThreeRodBendStep1::RefreshMaterialProperties} err]} {
                error "刷新材料属性失败：$err"
            }
        }
        lappend steps 材料属性

        # 第 4 步 连接（自动 Tie + COHESIVE 通用接触）
        ::Batch::Log INFO "== 连接关系 =="
        if {[catch {::ThreeRodBendStep1::CreateConnections} err]} {
            error "自动 Tie 失败：$err"
        }
        if {[catch {set cohesiveOk [::ThreeRodBendStep1::CreateCohesiveConnection]} err]} {
            error "创建 COHESIVE 连接失败：$err"
        }
        if {!$cohesiveOk} {
            error "创建 COHESIVE 连接失败：$::ThreeRodBendStep1::StatusText"
        }
        lappend steps 连接关系

        # 第 5 步 工况（删未参与组件 → 清案例层 → 建杆/载荷/输出）
        ::Batch::Log INFO "== 建立工况 =="
        if {[catch {set caseOk [::ThreeRodBendStep1::CreateCase 0]} err]} {
            error "建立工况失败：$err"
        }
        if {!$caseOk} {
            set detail [string trim $::ThreeRodBendStep1::LastCreateCaseErrorInfo]
            if {$detail eq ""} { set detail $::ThreeRodBendStep1::StatusText }
            error "建立工况失败：$detail"
        }
        lappend steps 工况设置
    } else {
        ::Batch::Log INFO "== 更新工况（不重建三杆、不重划网格）=="
        if {[catch {::ThreeRodBendStep1::UpdateCase} err]} {
            error "更新工况失败：$err"
        }
        lappend steps 更新工况
    }

    # 第 5 步会删掉未勾选的组件，被删组件引用的 props/mats 到这一步才变成
    # "未使用"。原版向导只在第 3 步弹一次窗（那时残留还不存在），所以要在
    # 这里补一次清理，否则最终检查的 material 项会一直 FAIL。
    #
    # 必须循环：删掉 props 会让原本被它引用的 mats 也变成未使用（级联），
    # 单轮删除后会不断冒出新残留，最多 10 轮防止死循环。
    for {set round 0} {$round < 10} {incr round} {
        if {[catch {
            set leftover [::ThreeRodBendStep1::GetUnusedMaterialEntities]
            set details [::ThreeRodBendStep1::UnusedMaterialEntityDetails $leftover]
            if {[llength $details] == 0} { break }
            ::Batch::Log INFO "清理未使用实体（第 [expr {$round + 1}] 轮）：[join $details {；}]"
            ::ThreeRodBendStep1::DeleteUnusedMaterialEntities $leftover
        } err]} {
            # 清理失败不中断流程：最终检查会把残留报出来，让用户决定
            ::Batch::Log WARN "清理未使用实体失败：$err"
            break
        }
    }

    # 第 6 步 模型检查
    ::Batch::Log INFO "== 模型检查 =="
    set passed 0
    if {[catch {set passed [::ThreeRodBendStep1::CheckModel 0]} err]} {
        ::Batch::Log ERROR "模型检查执行失败：$err"
    }
    lappend steps 模型检查

    # 汇总 7 项检查结果
    array unset itemIssues
    if {[array exists ::ThreeRodBendStep1::ItemIssues]} {
        array set itemIssues [array get ::ThreeRodBendStep1::ItemIssues]
    }
    set checkSummary {}
    foreach key $::ThreeRodBendStep1::CheckItemKeys {
        if {[info exists itemIssues($key)]} {
            set flat {}
            foreach m $itemIssues($key) { lappend flat [::Batch::Flatten $m] }
            lappend checkSummary "$key=FAIL：[join $flat {；}]"
        } else {
            lappend checkSummary "$key=OK"
        }
    }
    foreach line $checkSummary { ::Batch::Log INFO "检查 $line" }

    # 统计副本里实际留存的组件。
    # 为什么必须输出：inspect 是在建模前读的，建完删掉一批组件后 agent 手里
    # 那份清单就过期了。曾经因此向用户汇报"副本里还有 5 个组件"，而实际早已
    # 删干净——拿旧数据描述新文件。所以这里直接给当前真实状态。
    #
    # 注意调用时机：必须在 *writefile 之前做。writefile 之后同一会话里
    # hm_getmark comps 1 all 只返回 1 个组件（HyperMesh 写入后的会话状态问题，
    # 独立进程重读同一文件则正常返回全部）。实测过，别挪到后面去。
    lassign [::Batch::CollectFinalComponents] finalComps finalDetail

    # 保存副本
    if {[catch {
        hm_answernext yes
        *writefile $copyPath 1
    } err]} {
        error "保存副本失败：$err"
    }
    if {![file exists $copyPath]} { error "副本未生成：$copyPath" }
    ::Batch::Log INFO "副本已保存"

    ::Batch::Set status ok
    ::Batch::Set copy_path $copyPath
    ::Batch::SetList steps_completed $steps
    ::Batch::Set check_passed [expr {$passed ? 1 : 0}]
    ::Batch::SetList check_details $checkSummary
    ::Batch::Set mesh_summary [::Batch::Flatten $meshSummary]
    if {[info exists ::ThreeRodBendStep1::LastUndeletedComponents] &&
        [llength $::ThreeRodBendStep1::LastUndeletedComponents] > 0} {
        ::Batch::SetList undeleted_components $::ThreeRodBendStep1::LastUndeletedComponents
    }
    ::Batch::SetList final_components $finalComps
    ::Batch::SetList final_component_details $finalDetail
    ::Batch::Log INFO "副本实际组件（[llength $finalComps] 个）：[join $finalComps {、}]"
}

# ============================================================================
# 九、action: export_inp
# ============================================================================

proc ::Batch::ActionExportInp {} {
    set copyPath [::Batch::Get copy_path ""]
    if {$copyPath eq ""} { error "缺少 copy_path" }

    ::Batch::OpenModel $copyPath

    # 副本里的组件名可能和 build 时不同（塑胶中框被改名成 ...PBT40GCOH）。
    # 调用方往往直接沿用旧名，这里按"取名前几段相同"自动纠偏，免得报
    # "组件不存在于当前组件列表"。
    set existing [list]
    if {[catch {
        *createmark comps 1 all
        set ids [hm_getmark comps 1]
    } err]} { error "读取组件列表失败：$err" }
    foreach cid $ids {
        if {[catch {set nm [string trim [hm_getvalue comps id=$cid dataname=name]]}]} { continue }
        if {$nm eq "" || [::ThreeRodBendStep1::IsBuiltInRodComponent $nm]} { continue }
        lappend existing $nm
    }

    # 组件表必须先建：ValidateMidComponentSelection 依赖它
    set participating [::Batch::GetList participate]
    if {[llength $participating] == 0} {
        set participating $existing
    } else {
        set fixed {}
        foreach want $participating {
            if {[lsearch -exact $existing $want] >= 0} {
                lappend fixed $want
            } else {
                set hit [::Batch::FindComponentByPrefix $want $existing]
                if {$hit ne ""} {
                    ::Batch::Log INFO "参与组件名纠偏：$want → $hit"
                    lappend fixed $hit
                } else {
                    lappend fixed $want
                }
            }
        }
        set participating $fixed
    }

    # 中框名同样纠偏
    foreach role {metal_component plastic_component} {
        set want [::Batch::Get $role ""]
        if {$want eq "" || [lsearch -exact $existing $want] >= 0} { continue }
        set hit [::Batch::FindComponentByPrefix $want $existing]
        if {$hit ne ""} {
            ::Batch::Log INFO "$role 纠偏：$want → $hit"
            dict set ::Batch::Input $role $hit
        }
    }
    foreach listKey {cohesive_pair_masters cohesive_pair_slaves} {
        set items [::Batch::GetList $listKey]
        if {[llength $items] == 0} { continue }
        set fixed {}
        foreach want $items {
            if {[lsearch -exact $existing $want] >= 0} {
                lappend fixed $want
            } else {
                set hit [::Batch::FindComponentByPrefix $want $existing]
                if {$hit ne ""} {
                    ::Batch::Log INFO "$listKey 纠偏：$want → $hit"
                    lappend fixed $hit
                } else {
                    lappend fixed $want
                }
            }
        }
        dict set ::Batch::Input $listKey [join $fixed $::Batch::SEP]
    }
    foreach pairKey {cohesive_pair_masters cohesive_pair_slaves} {
        set items [::Batch::GetList $pairKey]
        if {[llength $items] == 0} { continue }
        set fixedItems {}
        foreach want $items {
            if {[lsearch -exact $existing $want] >= 0} {
                lappend fixedItems $want
            } else {
                set hit [::Batch::FindComponentByPrefix $want $existing]
                if {$hit ne ""} {
                    ::Batch::Log INFO "$pairKey 纠偏：$want → $hit"
                    lappend fixedItems $hit
                } else {
                    lappend fixedItems $want
                }
            }
        }
        dict set ::Batch::Input $pairKey [join $fixedItems $::Batch::SEP]
    }

    dict set ::Batch::Input participate [join $participating $::Batch::SEP]
    ::Batch::PopulateComponentTree
    ::Batch::ApplyCaseParams
    ::Batch::InstrumentExport
    set ::ThreeRodBendStep1::ExportDirectory $copyPath
    dict set ::Batch::Input save_path $copyPath
    dict set ::Batch::Input open_path $copyPath

    ::Batch::Log INFO "== 导出 INP =="
    set exportErr ""
    set rc [catch {::ThreeRodBendStep1::ExportInp} err]
    if {$rc} { set exportErr $err }

    set files {}
    foreach f $::ThreeRodBendStep1::LastExportFiles {
        if {[file isfile $f] && [file size $f] > 0} { lappend files $f }
    }

    if {[llength $files] == 0} {
        # 导出被拦住时，把模型检查各项明细一并回报，agent 才能告诉用户改哪里。
        set detail {}
        if {![catch {::ThreeRodBendStep1::CheckModel 0}]} {
            foreach key $::ThreeRodBendStep1::CheckItemKeys {
                if {[info exists ::ThreeRodBendStep1::ItemIssues($key)]} {
                    set flat {}
                    foreach m $::ThreeRodBendStep1::ItemIssues($key) {
                        lappend flat [::Batch::Flatten $m]
                    }
                    lappend detail "$key=FAIL：[join $flat {；}]"
                } else {
                    lappend detail "$key=OK"
                }
            }
        }
        if {[llength $detail] > 0} {
            ::Batch::SetList check_details $detail
            foreach line $detail { ::Batch::Log INFO "检查 $line" }
        }
        error "INP 导出失败：$exportErr"
    }
    if {$rc} {
        ::Batch::Log WARN "部分方向导出失败：$exportErr"
    }

    set sizes {}
    foreach f $files {
        lappend sizes [expr {[file size $f] / 1024 / 1024}]
    }
    ::Batch::Set status ok
    ::Batch::SetList inp_files $files
    ::Batch::SetList inp_sizes_mb $sizes
    ::Batch::Set export_dir [file dirname [lindex $files 0]]
    if {$exportErr ne ""} { ::Batch::Set warning [::Batch::Flatten $exportErr] }
    ::Batch::Log INFO "导出完成：[llength $files] 个 INP，目录 [file dirname [lindex $files 0]]"
}

# ============================================================================
# 九、action: import_step
# ============================================================================
# 导入 STEP 几何，按关键字把中框 solid 归类并合并到统一组件，存成 hm。
#
# 关键命令（HyperMesh 2020 实测，用法参照 Altair 自带
# hm/scripts/midsurf_organize.tcl:1948）：
#   *geomimport "step_ct" <stp>            导入 STEP
#   *createmark solids 1 "by comp" n1 n2   一次收集多个组件的 solid（多个名字参数）
#   *createentity comps includeid=0 name=X 建新组件
#   *movemark solids 1 "X"                 把 mark 1 的 solid 移到组件 X（按名，不按 id）
#   *createmark comps 1 "X"; *deletemark comps 1   删空组件
#   *writefile <out.hm>                    落盘
#
# STEP 组件名从文件继承（如 04_PANDORA_MID_COVER_MET_1_1），不含材料信息，
# 所以这里只做"关键字分类"，最终归哪些组件必须由用户确认。

proc ::Batch::ClassifyStepComponent {name} {
    # 中框判据：名字含 MID；材质判据：MET→金属，PLA→塑胶。
    # 注意 MID 里含 "MID"，MET/PLA 互斥，不会误判。
    set up [string toupper $name]
    set hasMid [expr {[string first "MID" $up] >= 0}]
    set hasMet [expr {[string first "MET" $up] >= 0}]
    set hasPla [expr {[string first "PLA" $up] >= 0}]
    if {$hasMid && $hasMet} { return metal }
    if {$hasMid && $hasPla} { return plastic }
    if {$hasMet && !$hasPla} { return metal }
    if {$hasPla && !$hasMet} { return plastic }
    return other
}

proc ::Batch::ComponentExists {name} {
    set exists 0
    catch {set exists [expr {[hm_entityinfo exist comps $name -byname] != 0}]}
    return $exists
}

proc ::Batch::StepSolidIds {name} {
    if {![::Batch::ComponentExists $name]} {error "STEP component missing: $name"}
    *clearmark solids 1
    *createmark solids 1 "by comp" $name
    return [lsort -unique -integer [hm_getmark solids 1]]
}

proc ::Batch::ValidateStepSelection {metalName metalClass plasticName plasticClass compNames} {
    if {$metalName eq $plasticName || ![llength $metalClass] || ![llength $plasticClass]} {error "distinct nonempty STEP roles required"}
    set expected {}
    foreach target [list $metalName $plasticName] selected [list $metalClass $plasticClass] {
        if {[llength [lsort -unique $selected]] != [llength $selected]} {error "duplicate STEP selection"}
        if {$target in $compNames && $target ni $selected} {error "STEP target collides with unselected/opposite role: $target"}
        set ids {}
        foreach name $selected {
            if {$name ni $compNames} {error "selected STEP component missing: $name"}
            set part [::Batch::StepSolidIds $name]
            if {![llength $part]} {error "selected STEP component has no solids: $name"}
            set ids [concat $ids $part]
        }
        lappend expected [lsort -unique -integer $ids]
    }
    foreach name $metalClass {if {$name in $plasticClass} {error "STEP roles overlap"}}
    foreach id [lindex $expected 0] {if {$id in [lindex $expected 1]} {error "STEP solid roles overlap"}}
    return $expected
}

proc ::Batch::VerifyStepMerge {target expected} {
    set actual [::Batch::StepSolidIds $target]
    if {$actual ne $expected} {error "STEP merge solid membership/count differs: $target"}
    return [llength $actual]
}

proc ::Batch::MergeStepComps {targetName sourceNames} {
    # 把 sourceNames 里的 solid 全部并入 targetName（按需创建）。
    # 返回实际移动的 solid 数。
    if {[llength $sourceNames] == 0} { return 0 }
    if {![::Batch::ComponentExists $targetName]} {
        if {[catch {*createentity comps includeid=0 name=$targetName} err]} {
            error "创建组件 $targetName 失败：$err"
        }
        ::Batch::Log INFO "已创建组件 $targetName"
    }
    set moved 0
    foreach sn $sourceNames {
        catch {*clearmark solids 1}
        if {[catch {*createmark solids 1 "by comp" $sn} err]} {
            error "collecting STEP solids failed for $sn: $err"
        }
        set n [hm_marklength solids 1]
        if {$n == 0} {
            ::Batch::Log INFO "$sn 没有 solid，跳过"
            continue
        }
        # 官方语法：*movemark <实体类型> <mark号> <目标组件名>
        if {[catch {*movemark solids 1 "$targetName"} err]} {
            error "moving STEP solids failed for $sn to $targetName: $err"
        }
        incr moved $n
        ::Batch::Log INFO "已把 $sn 的 $n 个 solid 并入 $targetName"
    }
    return $moved
}

proc ::Batch::DeleteEmptyStepComps {names} {
    # 只删既无 solid 又无单元的组件，且删除失败只记日志不中断。
    set removed {}
    foreach sn $names {
        set nsolid 0
        set nelem 0
        catch {*clearmark solids 1; *createmark solids 1 "by comp" $sn; set nsolid [hm_marklength solids 1]}
        catch {*clearmark elems 1; *createmark elems 1 "by comp" $sn; set nelem [hm_marklength elems 1]}
        if {$nsolid > 0 || $nelem > 0} {
            ::Batch::Log INFO "$sn 仍有 solid=$nsolid 单元=$nelem，保留"
            continue
        }
        if {[catch {*createmark comps 1 $sn; *deletemark comps 1} err]} {
            ::Batch::Log WARN "删除空组件 $sn 失败：$err"
        } else {
            lappend removed $sn
        }
    }
    return $removed
}

proc ::Batch::ActionImportStep {} {
    set stp [::Batch::Get step_path ""]
    if {$stp eq ""} { error "缺少 step_path" }
    if {![file exists $stp]} { error "STEP 文件不存在：$stp" }

    set hmPath [::Batch::Get hm_path ""]
    if {$hmPath eq ""} { set hmPath "[file rootname $stp]_merged.hm" }

    # 组件名里嵌材料名：用户换材料时组件名跟着变，下游按名字认组件才不会错。
    set metalMat [string trim [::Batch::Get metal_material "AL6013"]]
    set plasticMat [string trim [::Batch::Get plastic_material "PBT40GCOH"]]
    if {$metalMat eq ""} { set metalMat "AL6013" }
    if {$plasticMat eq ""} { set plasticMat "PBT40GCOH" }
    set metalName [string trim [::Batch::Get metal_component_name ""]]
    if {$metalName eq ""} { set metalName "MID-METAL-TM-$metalMat" }
    set plasticName [string trim [::Batch::Get plastic_component_name ""]]
    if {$plasticName eq ""} { set plasticName "MID-PLASTIC-TM-$plasticMat" }

    # 模板注册必须在 geomimport 之前，理由同 OpenModel
    variable TemplatePath
    if {$TemplatePath ne ""} {
        if {[catch {*templatefileset $TemplatePath} err]} {
            ::Batch::Log WARN "templatefileset 失败：$err"
        } else {
            ::Batch::Log INFO "已注册 Abaqus Explicit 卡片模板"
        }
    }
    catch {hm_setsolver abaqus}
    catch {hm_answernext yes}

    ::Batch::Log INFO "导入 STEP：$stp"
    if {[catch {*geomimport "step_ct" $stp} err]} {
        error "STEP 导入失败：$err"
    }

    if {[catch {*createmark comps 1 all; set compIds [hm_getmark comps 1]} err]} {
        error "读取组件列表失败：$err"
    }

    set compNames {}
    set solidCounts {}
    set elemCounts {}
    set classes {}
    foreach cid $compIds {
        if {[catch {set nm [string trim [hm_getvalue comps id=$cid dataname=name]]}]} { continue }
        if {$nm eq ""} { continue }
        set ns 0
        set ne 0
        catch {*clearmark solids 1; *createmark solids 1 "by comp" $nm; set ns [hm_marklength solids 1]}
        catch {*clearmark elems 1; *createmark elems 1 "by comp" $nm; set ne [hm_marklength elems 1]}
        lappend compNames $nm
        lappend solidCounts $ns
        lappend elemCounts $ne
        lappend classes [::Batch::ClassifyStepComponent $nm]
    }
    ::Batch::Log INFO "STEP 含 [llength $compNames] 个组件"

    # 用户可显式指定归类，覆盖关键字判断
    set explicitMetal [::Batch::GetList metal_components]
    set explicitPlastic [::Batch::GetList plastic_components]
    set useExplicit [expr {[llength $explicitMetal] > 0 || [llength $explicitPlastic] > 0}]
    if {$useExplicit} {
        ::Batch::Log INFO "使用显式归类：金属=[join $explicitMetal {、}] 塑胶=[join $explicitPlastic {、}]"
    }

    set metalClass {}
    set plasticClass {}
    set otherClass {}
    for {set i 0} {$i < [llength $compNames]} {incr i} {
        set nm [lindex $compNames $i]
        set cls [lindex $classes $i]
        if {$useExplicit} {
            if {[lsearch -exact $explicitMetal $nm] >= 0} {
                set cls metal
            } elseif {[lsearch -exact $explicitPlastic $nm] >= 0} {
                set cls plastic
            } else {
                set cls other
            }
        }
        switch -- $cls {
            metal    { lappend metalClass $nm }
            plastic  { lappend plasticClass $nm }
            default  { lappend otherClass $nm }
        }
    }

    set doMerge [::Batch::Get merge 1]
    set metalMoved 0
    set plasticMoved 0
    set removed {}
    if {$doMerge} {
        lassign [::Batch::ValidateStepSelection $metalName $metalClass $plasticName $plasticClass $compNames] expectedMetal expectedPlastic
        # 目标组件不能同时是源，否则自我引用
        set metalSrc {}
        foreach s $metalClass { if {$s ne $metalName} { lappend metalSrc $s } }
        set plasticSrc {}
        foreach s $plasticClass { if {$s ne $plasticName} { lappend plasticSrc $s } }

        ::Batch::MergeStepComps $metalName $metalSrc
        ::Batch::MergeStepComps $plasticName $plasticSrc
        set metalMoved [::Batch::VerifyStepMerge $metalName $expectedMetal]
        set plasticMoved [::Batch::VerifyStepMerge $plasticName $expectedPlastic]
        ::Batch::Set merge_verified 1
        ::Batch::SetList metal_solid_ids $expectedMetal
        ::Batch::SetList plastic_solid_ids $expectedPlastic
        set removed [::Batch::DeleteEmptyStepComps [concat $metalSrc $plasticSrc]]
    } else {
        foreach s $metalClass {
            catch {*clearmark solids 1; *createmark solids 1 "by comp" $s; incr metalMoved [hm_marklength solids 1]}
        }
        foreach s $plasticClass {
            catch {*clearmark solids 1; *createmark solids 1 "by comp" $s; incr plasticMoved [hm_marklength solids 1]}
        }
        ::Batch::Log INFO "merge=0，只导入不合并"
    }

    set dir [file dirname $hmPath]
    if {![file isdirectory $dir]} { file mkdir $dir }
    ::Batch::Log INFO "保存模型：$hmPath"
    if {[catch {*writefile $hmPath} err]} {
        error "保存模型失败：$err"
    }
    set sz 0
    catch {set sz [expr {[file size $hmPath] / 1024 / 1024}]}
    ::Batch::Log INFO "模型已保存：$hmPath（$sz MB）"

    # 组件明细用索引键（与 inspect 一致）：comp.<n>.name / solids / elems / class
    for {set i 0} {$i < [llength $compNames]} {incr i} {
        ::Batch::Set comp.$i.name [lindex $compNames $i]
        ::Batch::Set comp.$i.solids [lindex $solidCounts $i]
        ::Batch::Set comp.$i.elems [lindex $elemCounts $i]
        ::Batch::Set comp.$i.class [lindex $classes $i]
    }

    ::Batch::Set status ok
    ::Batch::Set step_path $stp
    ::Batch::Set hm_path $hmPath
    ::Batch::Set hm_size_mb $sz
    ::Batch::Set merged $doMerge
    ::Batch::Set metal_component $metalName
    ::Batch::Set plastic_component $plasticName
    ::Batch::Set metal_material $metalMat
    ::Batch::Set plastic_material $plasticMat
    ::Batch::Set metal_solid_count $metalMoved
    ::Batch::Set plastic_solid_count $plasticMoved
    ::Batch::Set component_count [llength $compNames]
    ::Batch::SetList metal_candidates $metalClass
    ::Batch::SetList plastic_candidates $plasticClass
    ::Batch::SetList other_candidates $otherClass
    ::Batch::SetList removed_comps $removed
}

# ============================================================================
# 十、入口
# ============================================================================

proc ::Batch::Main {} {
    variable ScriptDir
    variable InputFile
    variable InputText
    variable OutputFile
    variable LogFile

    if {[info exists ::env(BATCH_SCRIPT_DIR)]} {
        set ScriptDir $::env(BATCH_SCRIPT_DIR)
    } else {
        set ScriptDir [file dirname [file normalize [info script]]]
    }
    if {[info exists ::env(BATCH_INPUT)]} { set InputFile $::env(BATCH_INPUT) }
    if {[info exists ::env(BATCH_INPUT_TEXT)]} { set InputText $::env(BATCH_INPUT_TEXT) }
    if {[info exists ::env(BATCH_OUTPUT)]} { set OutputFile $::env(BATCH_OUTPUT) }
    if {[info exists ::env(BATCH_LOG)]} { set LogFile $::env(BATCH_LOG) }

    ::Batch::Log INFO "========== 三杆弯批处理开始 =========="
    ::Batch::Log INFO "脚本目录：$ScriptDir"

    set failed 0
    set failMsg ""
    if {[catch {
        ::Batch::ReadInput
        ::Batch::LoadWizard
        ::Batch::NeutralizeWizardUi
        ::Batch::BuildTrees

        set action [string tolower [::Batch::Get action ""]]
        ::Batch::Log INFO "action=$action"
        if {$action eq "import_step"} {
            # STEP 导入只用 HyperMesh 原生命令，不 source 向导（省时也避免副作用）
            ::Batch::ResolveTemplatePath
        } else {
            ::Batch::LoadWizard
            ::Batch::NeutralizeWizardUi
            ::Batch::BuildTrees
        }
        switch -- $action {
            inspect     { ::Batch::ActionInspect }
            build_case  { ::Batch::ActionBuildCase }
            export_inp  { ::Batch::ActionExportInp }
            import_step { ::Batch::ActionImportStep }
            default     { error "未知 action：$action（支持 inspect / build_case / export_inp / import_step）" }
        }
    } err opts]} {
        set failed 1
        set failMsg $err
        set info ""
        if {[dict exists $opts -errorinfo]} { set info [dict get $opts -errorinfo] }
        ::Batch::Log ERROR "执行失败：$failMsg"
        if {$info ne ""} { ::Batch::Log ERROR $info }
        ::Batch::Set status error
        ::Batch::Set error [::Batch::Flatten $failMsg]
        if {$info ne ""} { ::Batch::Set errorinfo [::Batch::Flatten $info] }
    }

    ::Batch::WriteOutput
    ::Batch::FlushLog
    ::Batch::Log INFO "========== 三杆弯批处理结束（[expr {$failed ? {失败} : {成功}}]）=========="

    # 退出码：hmbatch 的 *quit 1 表示正常退出
    catch {*quit 1}
}

# hmbatch -tcl 直接执行本文件，无条件跑
::Batch::Main
