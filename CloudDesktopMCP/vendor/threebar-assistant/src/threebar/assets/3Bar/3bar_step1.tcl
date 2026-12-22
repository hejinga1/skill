if {![info exists ::__THREEBAR_STEP1_UTF8_RELOADED__] && [info script] ne ""} {
    set ::__THREEBAR_STEP1_UTF8_RELOADED__ 1
    set __tb_step1_previous_encoding [encoding system]
    set __tb_step1_rc [catch {source -encoding utf-8 [info script]} __tb_step1_msg]
    catch {encoding system $__tb_step1_previous_encoding}
    unset -nocomplain ::__THREEBAR_STEP1_UTF8_RELOADED__
    unset -nocomplain __tb_step1_previous_encoding
    if {$__tb_step1_rc} { error $__tb_step1_msg }
    return
}

encoding system utf-8
catch {package require Tk}

# ParamChangeOption: 参数修改开关
#   1 = 允许修改工况设置中的全部选项
#   0 = 锁定工况设置中的全部选项，输入框、下拉框和勾选项不可修改

namespace eval ::ThreeRodBendStep1 {
    # 建立工况时因为仍被其他对象引用而没能删掉的未勾选组件；在完成提示里报给用户。
    variable LastUndeletedComponents {}
    variable ParamChangeOption 0
    # 兼容原有外部开关，但只读取一次，不创建或修改全局变量。
    if {[info exists ::ParamChangeOption]} {
        set ParamChangeOption $::ParamChangeOption
    }

    variable Window .threeRodBendStep1
    variable ScriptDir [file dirname [file normalize [info script]]]
    variable CurrentStep 1
    variable StepCount 6
    variable StepTitles
    array set StepTitles {
        1 "组件识别与名称检查"
        2 "网格划分"
        3 "材料属性"
        4 "连接关系"
        5 "工况设置"
        6 "检查导出"
    }
    variable StepDescriptions
    array set StepDescriptions {
        1 ""
        2 ""
        3 ""
        4 ""
        5 "创建三杆/加载/输出参数，设置计算参数与输出间隔，选择 FRONT/BACK 工况方向。"
        6 "汇总检查全部步骤，确认无错误后批量导出 FRONT/BACK INP。"
    }
    variable StepComplete
    array set StepComplete {
        1 0 2 0 3 0 4 0 5 0 6 0
    }
    variable StepWarning
    array set StepWarning {
        1 0 2 0 3 0 4 0 5 0 6 0
    }
    variable StepButtons
    array set StepButtons {}
    variable StepFrames
    array set StepFrames {}

    variable ModelPath "未连接 HyperMesh（当前为界面原型）"
    variable HeaderStatus "界面原型：按钮仅演示流程，不修改模型"
    variable StatusText "请选择左侧步骤查看界面。"
    variable ProgressValue 0

    variable MetalComponent ""
    variable PlasticComponent ""
    variable Step1Tree ""
    variable Step2Tree ""
    variable MeshMethod "复杂四面体"
    variable MeshMethodOptions {"复杂四面体" "FPC网格划分" "包络六面网格划分"}
    variable MeshMethodEditors {}
    variable Step3Tree ""
    variable MaterialModuleLoaded 0
    # 每次重新 source 流程版后，首次使用公共模块必须加载当前配套文件。
    variable ThreeBarModuleLoaded 0
    variable TieModuleLoaded 0
    variable IgnoredUnusedMaterialEntities {}
    variable IgnoredConnectionIssues {}
    variable Step4Tree ""
    variable Step8Tree ""

    variable RenameItem ""
    variable RenameOldName ""
    variable RenameComponentId ""
    variable RenamePrefix ""
    variable RenameMeshShort "TM"
    variable RenameMaterialShort ""
    variable RenamePreview ""
    variable RenameFocusPending 0
    variable ComponentCheckFailureMessage ""

    variable ConnectionA ""
    variable ConnectionB ""
    variable ConnectionType "TIE"
    variable ConnectionRelation "自动"
    variable ConnectionTolerance "0.1"

    variable RodMode "跨距"
    variable RodDistance "140"
    variable RodDiameter "6"

    variable LoadType "加载位移"
    variable LoadValue "8"
    variable CalculationTime "10"
    variable MassScale "1.6e-5"
    variable ExportFront 1
    variable ExportBack 1

    # 厂变量 S 与 LE 同写入 ALL_ALLPHONECOAT_S（还有 SDEG,STATUS），
    # 历史输出 U3/RF3/CF3 同写入 LoadRod_U_RF，均为整体开关 + 单一间隔。
    # 因此不再提供 OutputLE / OutputU3 / OutputRF3 / OutputCF3 及各自的间隔。
    variable OutputS 1
    variable OutputU 1
    variable OutputHistory 1
    variable OutputSInterval "0.1"
    variable OutputUInterval "0.1"
    variable OutputHistoryInterval "0.01"
    variable OutputMID 1
    variable OutputMIDInterval "0.1"
    variable OutputCOHESIVE 1
    variable OutputCOHESIVEInterval "0.1"
    variable ExportDirectory ""
    variable SubmitJob 0
    variable LastExportDirectory ""
    variable LastExportFiles {}

    # 第 6 步检查项清单（键 -> 标题/说明），与表格行顺序一一对应。
    # 只列第 2～6 步对应的检查项。第 1 步（组件识别与命名）
    # 由第 1 步自己负责，不在末尾模型检查里复查，因此不占行。
    variable CheckItemKeys {mesh material connect rod load output template}
    variable CheckItemInfo [dict create \
        mesh     [dict create title "所有参与组件已有网格" note "缺失网格时返回步骤 2"] \
        material [dict create title "材料与属性均已绑定" note "材料简称来自组件名称"] \
        connect  [dict create title "组件连接关系完整" note "COHESIVE / Tie / 通用接触"] \
        rod      [dict create title "三杆及参考集合已创建" note "REF-LOADROD / REF-SUPPORTROD"] \
        load     [dict create title "工况设置及质量缩放正确" note "加载 / 边界条件 / Mass_Scale 参数及唯一性"] \
        output   [dict create title "历史输出 U3/RF3/CF3 完整" note "刚度后处理必需"] \
        template [dict create title "Abaqus 导出模板有效" note "读取 hypermesh.ini"]
    ]
    variable ModelChecked 0
    variable EvaluatedItems {}
    variable NativeOperationDepth 0
    variable OperationUiState {}
    variable SuppressChildUserMessages 0
    variable NativeMessageGuards {}
}

proc Create3BarStep1UI {} {
    ::ThreeRodBendStep1::RunOperation \
        "加载三杆弯界面" {::ThreeRodBendStep1::CreateUI}
}

proc ::ThreeRodBendStep1::FocusWizardWindow {} {
    variable Window
    if {$Window eq "" || ![winfo exists $Window]} {
        return
    }
    catch {wm deiconify [winfo toplevel $Window]}
    catch {raise $Window}
    catch {focus -force $Window}
}

proc ::ThreeRodBendStep1::FocusRenamedComponent {} {
    variable Window
    variable Step1Tree
    variable RenameItem
    if {$Window eq "" || ![winfo exists $Window]} {
        return
    }
    catch {wm deiconify [winfo toplevel $Window]}
    catch {raise $Window}
    catch {focus -force $Window}
    if {$Step1Tree ne "" && [winfo exists $Step1Tree] &&
        [$Step1Tree exists $RenameItem]} {
        $Step1Tree selection set $RenameItem
        $Step1Tree focus $RenameItem
        $Step1Tree see $RenameItem
        catch {focus -force $Step1Tree}
    }
}

proc ::ThreeRodBendStep1::SourceEmbeddedModule {embeddedVariable scriptPath} {
    set namespaceName [namespace qualifiers $embeddedVariable]
    if {$namespaceName ne "" && ![namespace exists $namespaceName]} {
        namespace eval $namespaceName {}
    }

    set variableExisted [uplevel #0 [list info exists $embeddedVariable]]
    set previousValue ""
    if {$variableExisted} {
        set previousValue [uplevel #0 [list set $embeddedVariable]]
    }
    set previousEncoding [encoding system]

    uplevel #0 [list set $embeddedVariable 1]
    set code [catch {
        uplevel #0 [list source -encoding utf-8 $scriptPath]
    } result options]

    catch {encoding system $previousEncoding}
    if {$variableExisted} {
        uplevel #0 [list set $embeddedVariable $previousValue]
    } else {
        uplevel #0 [list unset -nocomplain $embeddedVariable]
    }

    if {$code} {
        return -options $options $result
    }
    # 某些子模块会在 source 时才定义额外的消息开关命令。若当前正处于
    # 向导操作中，source 返回后重新扫描一次，保证这些命令也被临时保护。
    if {[info exists ::ThreeRodBendStep1::NativeOperationDepth] &&
        $::ThreeRodBendStep1::NativeOperationDepth > 0} {
        catch {::ThreeRodBendStep1::InstallNativeMessageGuards}
        catch {::ThreeRodBendStep1::SetNativeMessagesBlocked 1}
    }
    return $result
}

proc ::ThreeRodBendStep1::WithTemporaryVariables {assignments script} {
    set savedValues {}
    foreach {variableName temporaryValue} $assignments {
        set namespaceName [namespace qualifiers $variableName]
        if {$namespaceName ne "" && ![namespace exists $namespaceName]} {
            namespace eval $namespaceName {}
        }
        set variableExisted [uplevel #0 [list info exists $variableName]]
        set previousValue ""
        if {$variableExisted} {
            set previousValue [uplevel #0 [list set $variableName]]
        }
        lappend savedValues $variableName $variableExisted $previousValue
        uplevel #0 [list set $variableName $temporaryValue]
    }

    set code [catch {uplevel 1 $script} result options]

    foreach {variableName variableExisted previousValue} $savedValues {
        if {$variableExisted} {
            uplevel #0 [list set $variableName $previousValue]
        } else {
            uplevel #0 [list unset -nocomplain $variableName]
        }
    }

    if {$code} {
        return -options $options $result
    }
    return $result
}

proc ::ThreeRodBendStep1::SetNativeMessagesBlocked {blocked} {
    catch {*setoption block_messages=$blocked}
    if {[llength [info commands hm_blockerrormessages]] > 0} {
        catch {hm_blockerrormessages $blocked}
    }
}

proc ::ThreeRodBendStep1::IsNativeMessageSwitch {commandName args} {
    switch -- $commandName {
        "*setoption" {
            foreach arg $args {
                if {[regexp -nocase {^block_messages=[01]$} [string trim $arg]]} {
                    return 1
                }
            }
        }
        "hm_blockerrormessages" -
        "hm_blockmessages" -
        "hm_blockmessage" -
        "hm_setmessagemode" {
            if {[llength $args] > 0 &&
                [string trim [lindex $args 0]] in {0 1}} {
                return 1
            }
        }
    }
    return 0
}

proc ::ThreeRodBendStep1::DispatchNativeMessageCommand {savedCommand commandName args} {
    variable NativeOperationDepth

    # 操作开始前已设置 block=1；子模块的开/关请求都由外层统一管理。
    # *setoption 若同时带有其他选项，只移除消息开关，不能丢掉其他设置。
    if {$NativeOperationDepth > 0 &&
        [::ThreeRodBendStep1::IsNativeMessageSwitch $commandName {*}$args]} {
        if {$commandName ne "*setoption"} {
            return
        }
        set remainingArgs {}
        foreach arg $args {
            if {![::ThreeRodBendStep1::IsNativeMessageSwitch $commandName $arg]} {
                lappend remainingArgs $arg
            }
        }
        if {[llength $remainingArgs] == 0} {
            return
        }
        set args $remainingArgs
    }
    # HyperMesh 原生命令不一定支持通过改名后的名字执行。
    # 非消息参数恢复原名后调用，无论成功或失败都重新装回临时 alias。
    set publicCommand "::$commandName"
    rename $publicCommand {}
    rename $savedCommand $publicCommand
    set code [catch {uplevel 1 [list $publicCommand {*}$args]} result options]
    rename $publicCommand $savedCommand
    interp alias {} $publicCommand {} \
        ::ThreeRodBendStep1::DispatchNativeMessageCommand $savedCommand $commandName
    if {$code} {
        return -options $options $result
    }
    return $result
}

proc ::ThreeRodBendStep1::InstallNativeMessageGuards {} {
    variable NativeMessageGuards

    if {[llength $NativeMessageGuards] > 0} {
        return
    }

    # 只在向导操作期间为实际存在的命令建立临时 alias；操作结束后完整恢复。
    # 这样 Tie、材料、网格等脚本被单独打开时不会受到影响。
    foreach commandName {
        *setoption
        hm_blockerrormessages
        hm_blockmessages
        hm_blockmessage
        hm_setmessagemode
    } {
        set publicCommand [namespace which -command $commandName]
        if {$publicCommand eq ""} {
            continue
        }
        set savedCommand "::ThreeRodBendStep1::__SavedNativeMessageCommand_[string map {* _} $commandName]"
        if {[llength [info commands $savedCommand]] > 0} {
            continue
        }
        if {[catch {rename $publicCommand $savedCommand}]} {
            continue
        }
        if {[catch {
            interp alias {} $publicCommand {} \
                ::ThreeRodBendStep1::DispatchNativeMessageCommand \
                $savedCommand $commandName
        }]} {
            catch {rename $savedCommand $publicCommand}
            continue
        }
        lappend NativeMessageGuards [list $publicCommand $savedCommand]
    }
}

proc ::ThreeRodBendStep1::RemoveNativeMessageGuards {} {
    variable NativeMessageGuards

    foreach guard $NativeMessageGuards {
        lassign $guard publicCommand savedCommand
        catch {rename $publicCommand {}}
        if {[llength [info commands $savedCommand]] > 0} {
            catch {rename $savedCommand $publicCommand}
        }
    }
    set NativeMessageGuards {}
}

proc ::ThreeRodBendStep1::SuppressHmUserMessages {} {
    set savedCommand ::ThreeRodBendStep1::__SavedHmUserMessage
    if {[llength [info commands $savedCommand]] > 0} {
        return
    }
    if {[llength [info commands ::hm_usermessage]] == 0} {
        return
    }
    if {[catch {rename ::hm_usermessage $savedCommand}]} {
        return
    }
    proc ::hm_usermessage {args} {
        return
    }
}

proc ::ThreeRodBendStep1::RestoreHmUserMessages {} {
    set savedCommand ::ThreeRodBendStep1::__SavedHmUserMessage
    if {[llength [info commands $savedCommand]] == 0} {
        return
    }
    catch {rename ::hm_usermessage {}}
    catch {rename $savedCommand ::hm_usermessage}
}

proc ::ThreeRodBendStep1::LockOperationUi {} {
    variable Window
    variable OperationUiState
    if {[llength [info commands winfo]] == 0 || ![winfo exists $Window]} { return }
    # 只禁用向导本身的 Windows 顶层窗口，阻止拖动、点击和键盘输入。
    # 不使用全局 grab 或系统鼠标锁；独立的确认/忽略/删除弹窗仍可操作。
    if {[llength $OperationUiState] == 0} {
        set OperationUiState [list $Window [wm attributes [winfo toplevel $Window] -disabled] [$Window cget -cursor]]
    }
    wm attributes [winfo toplevel $Window] -disabled 1
    $Window configure -cursor watch
}

proc ::ThreeRodBendStep1::UnlockOperationUi {} {
    variable OperationUiState
    set saved $OperationUiState
    set OperationUiState {}
    if {[llength $saved] == 0} { return }
    lassign $saved window disabled cursor
    if {![winfo exists $window]} { return }
    # 恢复原始状态，不能把原本不可编辑的参数统一启用。
    catch {$window configure -cursor $cursor}
    wm attributes [winfo toplevel $window] -disabled $disabled
}

proc ::ThreeRodBendStep1::CloseWizard {} {
    variable Window
    variable NativeOperationDepth
    if {$NativeOperationDepth > 0} { return }
    destroy $Window
}

proc ::ThreeRodBendStep1::RunOperation {label script} {
    variable NativeOperationDepth
    variable SuppressChildUserMessages

    set isOuter [expr {$NativeOperationDepth == 0}]
    incr NativeOperationDepth

    # 初始化也纳入 catch，锁定/消息保护的任何异常都必须进入统一清理。
    set code [catch {
        if {$isOuter} {
            ::ThreeRodBendStep1::LockOperationUi
            catch {hm_usermessage "正在${label}中"}
            catch {update idletasks}
            set SuppressChildUserMessages 1
            ::ThreeRodBendStep1::SetNativeMessagesBlocked 1
            ::ThreeRodBendStep1::InstallNativeMessageGuards
            ::ThreeRodBendStep1::SuppressHmUserMessages
        }
        uplevel 1 $script
    } result options]

    incr NativeOperationDepth -1
    if {$NativeOperationDepth < 0} {
        set NativeOperationDepth 0
    }
    if {$isOuter} {
        set SuppressChildUserMessages 0
        catch {::ThreeRodBendStep1::RestoreHmUserMessages}
        # 先撤销临时 alias，确保 HyperMesh 原生命令恢复后再解除消息屏蔽。
        # 如果先调用 SetNativeMessagesBlocked 0，HyperMesh 2020 可能会拒绝
        # 通过改名后的 *setoption 执行，导致整个导出流程被中断。
        catch {::ThreeRodBendStep1::RemoveNativeMessageGuards}
        catch {::ThreeRodBendStep1::SetNativeMessagesBlocked 0}
        set unlockCode [catch {::ThreeRodBendStep1::UnlockOperationUi} unlockMessage unlockOptions]
        if {$unlockCode && !$code} {
            set code $unlockCode
            set result $unlockMessage
            set options $unlockOptions
        }
        if {$code == 0} {
            catch {hm_usermessage "${label}完成"}
        } else {
            catch {hm_usermessage "${label}失败"}
        }
        catch {update idletasks}
        if {$code == 0 &&
            [info exists ::ThreeRodBendStep1::RenameFocusPending] &&
            $::ThreeRodBendStep1::RenameFocusPending} {
            set ::ThreeRodBendStep1::RenameFocusPending 0
            after idle ::ThreeRodBendStep1::FocusRenamedComponent
        }
    }

    if {$code} {
        return -options $options $result
    }
    return $result
}

proc ::ThreeRodBendStep1::RunCurrentStepCheck {} {
    variable CurrentStep
    variable StepTitles
    if {$::ThreeRodBendStep1::NativeOperationDepth > 0} {return 0}
    if {$CurrentStep == 1} {
        source -encoding utf-8 [file join $::ThreeRodBendStep1::ScriptDir PresetComponentCleanup.tcl]
        if {![::PresetComponentCleanup::Confirm rod $::ThreeRodBendStep1::Window \
            ::ThreeRodBendStep1::SetStatus ::ThreeRodBendStep1::RefreshComponentList]} {
            set ::ThreeRodBendStep1::StepComplete(1) 0
            set ::ThreeRodBendStep1::StepWarning(1) 1
            ::ThreeRodBendStep1::RefreshNavigation
            return 0
        }
    }
    set label "检查$StepTitles($CurrentStep)"
    set result [::ThreeRodBendStep1::RunOperation \
        $label {::ThreeRodBendStep1::CheckCurrentStep}]
    if {$CurrentStep == 1 && !$::ThreeRodBendStep1::StepComplete(1)} {
        set message $::ThreeRodBendStep1::ComponentCheckFailureMessage
        if {[string trim $message] eq ""} {
            set message $::ThreeRodBendStep1::StatusText
        }
        tk_messageBox -parent $::ThreeRodBendStep1::Window \
            -icon warning -type ok -title "组件名称检查未通过" \
            -message $message
    }
    if {$CurrentStep == 3 && !$::ThreeRodBendStep1::StepComplete(3)} {
        tk_messageBox -parent $::ThreeRodBendStep1::Window \
            -icon warning -type ok -title "材料属性检查未通过" \
            -message $::ThreeRodBendStep1::StatusText
    }
    return $result
}

proc ::ThreeRodBendStep1::CreateUI {} {
    variable Window
    catch {destroy $Window}
    toplevel $Window
    if {$::ThreeRodBendStep1::NativeOperationDepth > 0} {
        ::ThreeRodBendStep1::LockOperationUi
    }
    wm title $Window "界面原型"
    set screenWidth [winfo screenwidth $Window]
    set screenHeight [winfo screenheight $Window]
    set windowWidth [expr {min(1180, max(1000, $screenWidth - 80))}]
    set windowHeight [expr {min(860, max(620, $screenHeight - 80))}]
    wm geometry $Window "${windowWidth}x${windowHeight}"
    wm minsize $Window 1000 620
    wm protocol $Window WM_DELETE_WINDOW ::ThreeRodBendStep1::CloseWizard
    ::ThreeRodBendStep1::BuildInto
}
# 把向导主体(样式/左栏/页面/底栏)建进 $Window——可为 toplevel(独立运行)或外壳给的 frame(统一版)。
proc ::ThreeRodBendStep1::BuildInto {} {
    variable Window
    variable CurrentStep
    variable StepCount
    variable StepTitles
    variable StepButtons
    variable StepFrames
    variable StepComplete
    variable StepWarning
    array unset StepButtons
    array unset StepFrames
    array unset StepComplete
    array unset StepWarning
    array set StepComplete {1 0 2 0 3 0 4 0 5 0 6 0}
    array set StepWarning {1 0 2 0 3 0 4 0 5 0 6 0}
    set CurrentStep 1
    set MetalComponent ""
    set PlasticComponent ""

    ttk::style configure Wizard.TFrame -background "#FFFFFF"
    ttk::style configure Wizard.TLabel -background "#FFFFFF" -font {"Microsoft YaHei UI" 10}
    ttk::style configure WizardTitle.TLabel -background "#FFFFFF" \
        -foreground "#1F2937" -font {"Microsoft YaHei UI" 17 bold}
    ttk::style configure WizardSub.TLabel -background "#FFFFFF" \
        -foreground "#667085" -font {"Microsoft YaHei UI" 9}
    ttk::style configure WizardSection.TLabelframe -background "#FFFFFF"
    ttk::style configure WizardSection.TLabelframe.Label -background "#FFFFFF" \
        -foreground "#344054" -font {"Microsoft YaHei UI" 10 bold}
    ttk::style configure WizardLargeSection.TLabelframe -background "#FFFFFF"
    ttk::style configure WizardLargeSection.TLabelframe.Label -background "#FFFFFF" \
        -foreground "#344054" -font {"Microsoft YaHei UI" 12 bold}
    ttk::style configure WizardLarge.TLabel -background "#FFFFFF" \
        -foreground "#344054" -font {"Microsoft YaHei UI" 12}
    ttk::style configure WizardLargeSub.TLabel -background "#FFFFFF" \
        -foreground "#667085" -font {"Microsoft YaHei UI" 11}
    ttk::style configure WizardLarge.TEntry -font {"Microsoft YaHei UI" 11}
    ttk::style configure WizardLarge.TButton -font {"Microsoft YaHei UI" 11} \
        -padding {14 7}
    ttk::style configure WizardLarge.TCombobox -font {"Microsoft YaHei UI" 12}
    ttk::style configure WizardXLargeSection.TLabelframe -background "#FFFFFF"
    ttk::style configure WizardXLargeSection.TLabelframe.Label -background "#FFFFFF" \
        -foreground "#344054" -font {"Microsoft YaHei UI" 14 bold}
    ttk::style configure WizardXLarge.TLabel -font {"Microsoft YaHei UI" 14} \
        -foreground "#344054" -background "#FFFFFF"
    ttk::style configure WizardXLarge.TEntry -font {"Microsoft YaHei UI" 13}
    ttk::style configure WizardXLarge.TCombobox -font {"Microsoft YaHei UI" 13}
    ttk::style configure WizardXXLargeSection.TLabelframe -background "#FFFFFF"
    ttk::style configure WizardXXLargeSection.TLabelframe.Label -background "#FFFFFF" \
        -foreground "#344054" -font {"Microsoft YaHei UI" 16 bold}
    ttk::style configure WizardXXLarge.TLabel -font {"Microsoft YaHei UI" 16} \
        -foreground "#344054" -background "#FFFFFF"
    ttk::style configure WizardXXLarge.TEntry -font {"Microsoft YaHei UI" 14}
    ttk::style configure WizardXXLarge.TCombobox -font {"Microsoft YaHei UI" 14}
    # 第 5 步专用样式。锁定时不仅禁用控件，也统一灰显标题、标签和值。
    ttk::style configure WizardCaseXXLargeSection.TLabelframe -background "#FFFFFF"
    ttk::style configure WizardCaseXXLargeSection.TLabelframe.Label -background "#FFFFFF" \
        -foreground "#344054" -font {"Microsoft YaHei UI" 10 bold}
    ttk::style configure WizardCaseDisabledXXLargeSection.TLabelframe -background "#FFFFFF"
    ttk::style configure WizardCaseDisabledXXLargeSection.TLabelframe.Label -background "#FFFFFF" \
        -foreground "#98A2B3" -font {"Microsoft YaHei UI" 10 bold}
    ttk::style configure WizardCaseXLargeSection.TLabelframe -background "#FFFFFF"
    ttk::style configure WizardCaseXLargeSection.TLabelframe.Label -background "#FFFFFF" \
        -foreground "#344054" -font {"Microsoft YaHei UI" 10 bold}
    ttk::style configure WizardCaseDisabledXLargeSection.TLabelframe -background "#FFFFFF"
    ttk::style configure WizardCaseDisabledXLargeSection.TLabelframe.Label -background "#FFFFFF" \
        -foreground "#98A2B3" -font {"Microsoft YaHei UI" 10 bold}
    ttk::style configure WizardCaseXXLarge.TLabel -background "#FFFFFF" \
        -foreground "#344054" -font {"Microsoft YaHei UI" 16}
    ttk::style configure WizardCaseDisabledXXLarge.TLabel -background "#FFFFFF" \
        -foreground "#98A2B3" -font {"Microsoft YaHei UI" 16}
    ttk::style configure WizardCaseLarge.TLabel -background "#FFFFFF" \
        -foreground "#344054" -font {"Microsoft YaHei UI" 12}
    ttk::style configure WizardCaseDisabledLarge.TLabel -background "#FFFFFF" \
        -foreground "#98A2B3" -font {"Microsoft YaHei UI" 12}
    ttk::style configure WizardCaseXXLarge.TEntry -font {"Microsoft YaHei UI" 14}
    ttk::style map WizardCaseXXLarge.TEntry \
        -foreground [list disabled "#98A2B3"] \
        -fieldbackground [list disabled "#F2F4F7"]
    ttk::style configure WizardCaseLarge.TEntry -font {"Microsoft YaHei UI" 11}
    ttk::style map WizardCaseLarge.TEntry \
        -foreground [list disabled "#98A2B3"] \
        -fieldbackground [list disabled "#F2F4F7"]
    ttk::style configure WizardCaseXXLarge.TCombobox -font {"Microsoft YaHei UI" 14}
    ttk::style map WizardCaseXXLarge.TCombobox \
        -foreground [list disabled "#98A2B3"] \
        -fieldbackground [list disabled "#F2F4F7"] \
        -selectforeground [list disabled "#98A2B3"] \
        -selectbackground [list disabled "#F2F4F7"]
    ttk::style configure WizardCase.TCheckbutton -background "#FFFFFF" \
        -foreground "#344054"
    ttk::style map WizardCase.TCheckbutton \
        -foreground [list disabled "#98A2B3"] \
        -background [list disabled "#FFFFFF"]
    ttk::style configure WizardMeshMethod.TCombobox \
        -font {"Microsoft YaHei UI" 11} -padding {4 2}
    ttk::style configure Wizard.Treeview -font {"Microsoft YaHei UI" 11} -rowheight 32
    ttk::style configure Wizard.Treeview.Heading -font {"Microsoft YaHei UI" 11 bold}
    ttk::style configure Primary.TButton -font {"Microsoft YaHei UI" 10 bold} -padding {16 7}
    ttk::style configure Normal.TButton -font {"Microsoft YaHei UI" 10} -padding {12 7}
    ttk::style configure WizardDialog.TFrame -background "#F8FAFC"
    ttk::style configure WizardDialog.TLabel -background "#F8FAFC" \
        -foreground "#344054" -font {"Microsoft YaHei UI" 10}
    ttk::style configure WizardDialog.TButton -font {"Microsoft YaHei UI" 10} \
        -padding {16 7}

    grid rowconfigure $Window 0 -weight 1
    grid columnconfigure $Window 0 -weight 1

    frame $Window.body -background "#FFFFFF"
    grid $Window.body -row 0 -column 0 -sticky nsew
    grid rowconfigure $Window.body 0 -weight 1
    grid columnconfigure $Window.body 1 -weight 1

    frame $Window.body.sidebar -background "#F4F6F8" -width 220
    grid $Window.body.sidebar -row 0 -column 0 -sticky ns
    grid columnconfigure $Window.body.sidebar 0 -weight 1
    grid rowconfigure $Window.body.sidebar 12 -weight 1

    label $Window.body.sidebar.caption -text "建模流程" -anchor w \
        -background "#F4F6F8" -foreground "#344054" \
        -font {"Microsoft YaHei UI" 11 bold}
    grid $Window.body.sidebar.caption -row 0 -column 0 -sticky ew -padx 18 -pady {12 6}

    for {set step 1} {$step <= $StepCount} {incr step} {
        set button $Window.body.sidebar.step$step
        button $button -text "$step  $StepTitles($step)" -anchor w \
            -relief flat -bd 0 -highlightthickness 0 \
            -font {"Microsoft YaHei UI" 10} \
            -command [list ::ThreeRodBendStep1::ShowStep $step]
        grid $button -row $step -column 0 -sticky ew -padx 10 -pady 1 -ipady 4
        set StepButtons($step) $button
    }

    label $Window.body.sidebar.progressLabel -text "流程进度" -anchor w \
        -background "#F4F6F8" -foreground "#667085" \
        -font {"Microsoft YaHei UI" 9}
    ttk::progressbar $Window.body.sidebar.progress -orient horizontal -mode determinate \
        -maximum 100 -variable ::ThreeRodBendStep1::ProgressValue
    grid $Window.body.sidebar.progressLabel -row 10 -column 0 -sticky ew -padx 18 -pady {8 4}
    grid $Window.body.sidebar.progress -row 11 -column 0 -sticky ew -padx 18

    frame $Window.body.main -background "#FFFFFF"
    grid $Window.body.main -row 0 -column 1 -sticky nsew
    grid rowconfigure $Window.body.main 0 -weight 1
    grid columnconfigure $Window.body.main 0 -weight 1

    frame $Window.body.main.content -background "#FFFFFF"
    grid $Window.body.main.content -row 0 -column 0 -sticky nsew -padx 28 -pady 20
    grid rowconfigure $Window.body.main.content 0 -weight 1
    grid columnconfigure $Window.body.main.content 0 -weight 1

    for {set step 1} {$step <= $StepCount} {incr step} {
        set framePath $Window.body.main.content.step$step
        ttk::frame $framePath -style Wizard.TFrame
        set StepFrames($step) $framePath
    }

    ::ThreeRodBendStep1::BuildStep1 $StepFrames(1)
    ::ThreeRodBendStep1::BuildStep2 $StepFrames(2)
    ::ThreeRodBendStep1::BuildStep3 $StepFrames(3)
    ::ThreeRodBendStep1::BuildStep4 $StepFrames(4)
    ::ThreeRodBendStep1::BuildStep5 $StepFrames(5)
    ::ThreeRodBendStep1::BuildStep6 $StepFrames(6)

    frame $Window.footer -background "#F8FAFC" -height 72 \
        -highlightbackground "#D0D5DD" -highlightthickness 1
    grid $Window.footer -row 1 -column 0 -sticky ew
    grid columnconfigure $Window.footer 1 -weight 1

    ttk::button $Window.footer.previous -text "上一步" -style Normal.TButton \
        -command ::ThreeRodBendStep1::PreviousStep
    label $Window.footer.status -textvariable ::ThreeRodBendStep1::StatusText \
        -background "#F8FAFC" -foreground "#475467" \
        -font {"Microsoft YaHei UI" 9} -anchor w
    ttk::button $Window.footer.execute -text "执行当前步骤" -style Normal.TButton \
        -command ::ThreeRodBendStep1::ExecuteCurrentStep
    ttk::button $Window.footer.check -text "检查当前步骤" -style Normal.TButton \
        -command ::ThreeRodBendStep1::RunCurrentStepCheck
    ttk::button $Window.footer.next -text "下一步" -style Primary.TButton \
        -command ::ThreeRodBendStep1::NextStep
    grid $Window.footer.previous -row 0 -column 0 -padx {22 10} -pady 15
    grid $Window.footer.status -row 0 -column 1 -sticky ew -padx 8
    grid $Window.footer.check -row 0 -column 2 -padx 6 -pady 15
    grid $Window.footer.next -row 0 -column 3 -padx {10 22} -pady 15
    bind $Window <FocusIn> [list ::ThreeRodBendStep1::OnWizardFocus %W]

    ::ThreeRodBendStep1::DetectModelPath
    ::ThreeRodBendStep1::RefreshComponentList
    ::ThreeRodBendStep1::RefreshMeshList
    ::ThreeRodBendStep1::ShowStep 1
    catch {raise $Window}
    catch {focus -force $Window}
}

proc ::ThreeRodBendStep1::DetectModelPath {} {
    variable ModelPath
    variable ExportDirectory
    if {[llength [info commands hm_info]] > 0} {
        set currentFile ""
        catch {set currentFile [string trim [hm_info currentfile]]}
        if {$currentFile ne ""} {
            set ModelPath "当前模型：$currentFile"
            # 默认沿用当前 HM 文件的完整路径，保留用户手动选择的保存位置。
            if {[string trim $ExportDirectory] eq ""} {
                set ExportDirectory $currentFile
            }
        } else {
            set ModelPath "当前模型：尚未保存"
        }
    }
}

proc ::ThreeRodBendStep1::CreateTree {parent name columnSpecs {height 8}} {
    set wrapper $parent.${name}Wrapper
    ttk::frame $wrapper -style Wizard.TFrame
    set columns {}
    foreach spec $columnSpecs {
        lappend columns [lindex $spec 0]
    }
    ttk::treeview $wrapper.tree -columns $columns -show headings \
        -height $height -style Wizard.Treeview
    ttk::scrollbar $wrapper.scroll -orient vertical -command [list $wrapper.tree yview]
    $wrapper.tree configure -yscrollcommand \
        [list ::ThreeRodBendStep1::UpdateTreeScroll $wrapper.tree $wrapper.scroll]
    foreach spec $columnSpecs {
        lassign $spec key heading width anchor
        $wrapper.tree heading $key -text $heading
        $wrapper.tree column $key -width $width -minwidth 70 -anchor $anchor
    }
    grid $wrapper.tree -row 0 -column 0 -sticky nsew
    grid $wrapper.scroll -row 0 -column 1 -sticky ns
    grid rowconfigure $wrapper 0 -weight 1
    grid columnconfigure $wrapper 0 -weight 1
    # 为每个表格使用独立的高优先级绑定标签，避免 HyperMesh 全局滚轮绑定抢先处理。
    set wheelTag "ThreeRodBendStep1TreeWheel_[string map {. _} $wrapper.tree]"
    bind $wheelTag <MouseWheel> \
        [list ::ThreeRodBendStep1::ScrollTreeByWheel $wrapper.tree %D]
    bind $wheelTag <Button-4> \
        [list ::ThreeRodBendStep1::ScrollTreeByButton $wrapper.tree -1]
    bind $wheelTag <Button-5> \
        [list ::ThreeRodBendStep1::ScrollTreeByButton $wrapper.tree 1]
    bindtags $wrapper.tree [linsert [bindtags $wrapper.tree] 0 $wheelTag]
    bind $wrapper.tree <Enter> [list focus $wrapper.tree]
    return [list $wrapper $wrapper.tree]
}

proc ::ThreeRodBendStep1::UpdateTreeScroll {tree scrollbar first last} {
    $scrollbar set $first $last
    variable Step2Tree
    if {[info exists Step2Tree] && $tree eq $Step2Tree} {
        ::ThreeRodBendStep1::ScheduleMeshMethodEditorsSync $tree
    }
}

proc ::ThreeRodBendStep1::ScrollTreeByWheel {tree delta} {
    if {![winfo exists $tree]} {
        return -code break
    }
    set units [expr {max(1,int(abs(double($delta)) / 120.0))}]
    if {$delta > 0} {
        set units [expr {-$units}]
    }
    $tree yview scroll $units units
    return -code break
}

proc ::ThreeRodBendStep1::ScrollTreeByButton {tree direction} {
    if {[winfo exists $tree]} {
        $tree yview scroll $direction units
    }
    return -code break
}

proc ::ThreeRodBendStep1::BuildStep1 {parent} {
    variable Step1Tree

    grid rowconfigure $parent 1 -weight 1
    grid columnconfigure $parent 0 -weight 1

    ttk::frame $parent.model -style Wizard.TFrame
    grid $parent.model -row 0 -column 0 -sticky ew -pady {0 10}
    grid columnconfigure $parent.model 0 -weight 1
    ttk::button $parent.model.refresh -text "刷新组件" -style Normal.TButton \
        -command [list ::ThreeRodBendStep1::RunOperation \
            "刷新组件" ::ThreeRodBendStep1::RefreshComponentList]
    ttk::button $parent.model.rename -text "修改选中组件名称" -style Normal.TButton \
        -command ::ThreeRodBendStep1::OpenRenameDialog
    grid $parent.model.refresh -row 0 -column 1 -sticky e -padx {12 6} -pady 8
    grid $parent.model.rename -row 0 -column 2 -sticky e -padx {6 12} -pady 8

    lassign [::ThreeRodBendStep1::CreateTree $parent components {
        {name "组件名称" 300 w}
        {participate "参与计算" 100 center}
        {mesh "网格简称" 100 center}
        {material "材料简称" 120 center}
        {status "名称状态" 140 center}
    } 7] treeFrame tree
    set Step1Tree $tree
    grid $treeFrame -row 1 -column 0 -sticky nsew -pady 4
    bind $tree <Button-1> [list ::ThreeRodBendStep1::ToggleParticipation $tree %x %y]
    bind $tree <space> [list ::ThreeRodBendStep1::ToggleSelectedParticipation $tree]
    bind $tree <MouseWheel> [list ::ThreeRodBendStep1::ScrollTreeByWheel $tree %D]
    bind $tree <Button-4> [list ::ThreeRodBendStep1::ScrollTreeByButton $tree -1]
    bind $tree <Button-5> [list ::ThreeRodBendStep1::ScrollTreeByButton $tree 1]

    ttk::labelframe $parent.selection -text "中框组件指定" \
        -style WizardLargeSection.TLabelframe
    grid $parent.selection -row 2 -column 0 -sticky ew -pady {10 0}
    grid columnconfigure $parent.selection 1 -weight 1
    ttk::label $parent.selection.metalLabel -text "金属中框：" \
        -style WizardLarge.TLabel
    ttk::entry $parent.selection.metal -textvariable ::ThreeRodBendStep1::MetalComponent \
        -state readonly -style WizardLarge.TEntry
    ttk::button $parent.selection.metalPick -text "用表格选中项指定" \
        -style WizardLarge.TButton \
        -command [list ::ThreeRodBendStep1::AssignSelectedRole METAL]
    ttk::label $parent.selection.plasticLabel -text "塑胶中框：" \
        -style WizardLarge.TLabel
    ttk::entry $parent.selection.plastic -textvariable ::ThreeRodBendStep1::PlasticComponent \
        -state readonly -style WizardLarge.TEntry
    ttk::button $parent.selection.plasticPick -text "用表格选中项指定" \
        -style WizardLarge.TButton \
        -command [list ::ThreeRodBendStep1::AssignSelectedRole PLASTIC]
    grid $parent.selection.metalLabel -row 0 -column 0 -padx {12 6} -pady 8 -sticky e
    grid $parent.selection.metal -row 0 -column 1 -padx 6 -pady 8 -sticky ew
    grid $parent.selection.metalPick -row 0 -column 2 -padx {6 12} -pady 8
    grid $parent.selection.plasticLabel -row 1 -column 0 -padx {12 6} -pady 8 -sticky e
    grid $parent.selection.plastic -row 1 -column 1 -padx 6 -pady 8 -sticky ew
    grid $parent.selection.plasticPick -row 1 -column 2 -padx {6 12} -pady 8

}

proc ::ThreeRodBendStep1::BuildStep2 {parent} {
    variable Step2Tree
    variable MeshMethodOptions

    grid rowconfigure $parent 0 -weight 1
    grid columnconfigure $parent 0 -weight 1

    lassign [::ThreeRodBendStep1::CreateTree $parent mesh {
        {name "组件名称" 430 w}
        {status "网格状态" 140 center}
        {meshEnabled "是否划分网格" 150 center}
        {method "网格划分方式" 230 center}
    } 8] treeFrame tree
    set Step2Tree $tree
    $tree configure -selectmode extended
    grid $treeFrame -row 0 -column 0 -sticky nsew
    bind $tree <Button-1> [list ::ThreeRodBendStep1::ToggleMeshDivisionSelection $tree %x %y]
    bind $tree <space> [list ::ThreeRodBendStep1::ToggleSelectedMeshDivision $tree]
    bind $tree <MouseWheel> [list ::ThreeRodBendStep1::ScrollTreeByWheel $tree %D]
    bind $tree <Button-4> [list ::ThreeRodBendStep1::ScrollTreeByButton $tree -1]
    bind $tree <Button-5> [list ::ThreeRodBendStep1::ScrollTreeByButton $tree 1]
    bind $tree <Configure> [list ::ThreeRodBendStep1::ScheduleMeshMethodEditorsSync $tree]

    ttk::frame $parent.meshActions -style Wizard.TFrame
    grid $parent.meshActions -row 1 -column 0 -sticky ew -pady {10 0}
    # 这一行的按钮统一宽度：“网格划分”只有 4 字，三个“打开…界面”有 9 字，
    # 不改宽度时两者相差一倍多，排在一起很失衡。
    set meshButtonWidth 15
    ttk::button $parent.meshActions.run -text "网格划分" \
        -style Primary.TButton \
        -width $meshButtonWidth \
        -command [list ::ThreeRodBendStep1::RunOperation \
            "网格划分" ::ThreeRodBendStep1::RunMeshDivision]
    grid $parent.meshActions.run -row 0 -column 0 -sticky ew -padx {0 10} -pady 8

    # 只打开各划分脚本自己的参数面板，不执行划分。
    # 控件名用固定 ASCII（中文方法名正则清到空了）；
    # 方法名与 MeshMethodOptions 一一对应，改名时两处同步。
    set panelButtonColumn 1
    foreach {buttonName buttonLabel buttonMethod} {
        openTet "打开四面体划分界面" "复杂四面体"
        openFpc "打开FPC划分界面"      "FPC网格划分"
        openEnv "打开包络划分界面"  "包络六面网格划分"
    } {
        ttk::button $parent.meshActions.$buttonName -text $buttonLabel \
            -style Normal.TButton \
            -width $meshButtonWidth \
            -command [list ::ThreeRodBendStep1::RunOperation \
                $buttonLabel \
                [list ::ThreeRodBendStep1::OpenMeshMethodPanel $buttonMethod]]
        grid $parent.meshActions.$buttonName -row 0 -column $panelButtonColumn \
            -sticky ew -padx {0 10} -pady 8
        incr panelButtonColumn
    }

    # 同一行的列统一宽度：- width 是按字体平均字符宽算的，
    # Primary（10pt 粗体 + padding 16）与默认样式字号不同，同一个数字排出来像素宽度差一截。
    # grid 的 -uniform 才能让这些列真正等宽（取四者中最宽的那个）。
    for {set col 0} {$col < $panelButtonColumn} {incr col} {
        grid columnconfigure $parent.meshActions $col -uniform meshButtonRow
    }

}

proc ::ThreeRodBendStep1::BuildStep3 {parent} {
    variable Step3Tree

    grid rowconfigure $parent 0 -weight 1
    grid columnconfigure $parent 0 -weight 1

    lassign [::ThreeRodBendStep1::CreateTree $parent materialProperties {
        {name "组件名" 360 w}
        {material "材料名" 220 center}
        {elementType "单元类型" 190 center}
        {thickness "厚度" 140 center}
    } 8] treeFrame tree
    set Step3Tree $tree
    grid $treeFrame -row 0 -column 0 -sticky nsew
    $tree configure -selectmode extended
    bind $tree <MouseWheel> [list ::ThreeRodBendStep1::ScrollTreeByWheel $tree %D]
    bind $tree <Button-4> [list ::ThreeRodBendStep1::ScrollTreeByButton $tree -1]
    bind $tree <Button-5> [list ::ThreeRodBendStep1::ScrollTreeByButton $tree 1]

    ttk::frame $parent.actions -style Wizard.TFrame
    grid $parent.actions -row 1 -column 0 -sticky ew -pady {10 0}
    ttk::button $parent.actions.refresh -text "刷新材料属性" \
        -style Primary.TButton \
        -command [list ::ThreeRodBendStep1::RunOperation \
            "刷新材料属性" ::ThreeRodBendStep1::RefreshMaterialProperties]
    pack $parent.actions.refresh -side left -padx {0 8}
    ttk::button $parent.actions.manager -text "打开材料属性管理界面" \
        -style Normal.TButton \
        -command ::ThreeRodBendStep1::OpenMaterialManager
    pack $parent.actions.manager -side left -padx {0 8}
}
# 打开 mat_pro.tcl 的材料属性管理界面(.matManager)；与落球/跌落的同名按钮一致。
proc ::ThreeRodBendStep1::OpenMaterialManager {} {
    if {[winfo exists .matManager]} {
        catch {wm deiconify .matManager}
        catch {raise .matManager}
        catch {focus -force .matManager}
        return 1
    }
    set code [catch {
        ::ThreeRodBendStep1::EnsureMaterialModuleLoaded
        if {![llength [info commands ::MatProManage]]} {
            error {mat_pro.tcl 未提供材料属性管理界面入口 MatProManage}
        }
        ::MatProManage
        if {![winfo exists .matManager]} {error {材料属性管理界面创建后未显示}}
    } message]
    if {$code} {
        ::ThreeRodBendStep1::SetStatus {材料属性管理界面未打开，请查看提示。}
        tk_messageBox -parent $::ThreeRodBendStep1::Window -icon error \
            -title 打开材料属性管理界面失败 -message $message
        return 0
    }
    ::ThreeRodBendStep1::SetStatus {已打开材料属性管理界面。}
    return 1
}

proc ::ThreeRodBendStep1::BuildStep4 {parent} {
    variable Step4Tree

    grid rowconfigure $parent 0 -weight 1
    grid columnconfigure $parent 0 -weight 1

    lassign [::ThreeRodBendStep1::CreateTree $parent connections {
        {master "Master组件" 260 w}
        {slave "Slave组件" 200 w}
        {relation "连接关系" 140 center}
        {tolerance "容差" 100 center}
    } 8] treeFrame tree
    set Step4Tree $tree
    grid $treeFrame -row 0 -column 0 -sticky nsew

    ttk::frame $parent.actions -style Wizard.TFrame
    grid $parent.actions -row 1 -column 0 -sticky ew -pady {10 0}
    ttk::button $parent.actions.tie -text "打开Tie管理属性" -style Normal.TButton \
        -command [list ::ThreeRodBendStep1::RunOperation \
            "打开Tie管理属性" ::ThreeRodBendStep1::OpenTieManager]
    ttk::button $parent.actions.autoTie -text "自动创建Tie" -style Normal.TButton \
        -command [list ::ThreeRodBendStep1::RunOperation \
            "自动创建Tie" ::ThreeRodBendStep1::CreateConnections]
    ttk::button $parent.actions.cohesive -text "创建COHESIVE连接" -style Normal.TButton \
        -command [list ::ThreeRodBendStep1::RunOperation \
            "创建COHESIVE连接" ::ThreeRodBendStep1::CreateCohesiveConnection]
    pack $parent.actions.tie -side left -padx {0 8}
    pack $parent.actions.autoTie -side left -padx {0 8}
    pack $parent.actions.cohesive -side left -padx {0 8}
}

proc ::ThreeRodBendStep1::ApplyCaseParameterEditState {parent} {
    variable ParamChangeOption
    set comboState [expr {$ParamChangeOption ? "readonly" : "disabled"}]
    set optionState [expr {$ParamChangeOption ? "normal" : "disabled"}]
    set sectionStyle [expr {
        $ParamChangeOption
        ? "WizardCaseXXLargeSection.TLabelframe"
        : "WizardCaseDisabledXXLargeSection.TLabelframe"
    }]
    set outputSectionStyle [expr {
        $ParamChangeOption
        ? "WizardCaseXLargeSection.TLabelframe"
        : "WizardCaseDisabledXLargeSection.TLabelframe"
    }]
    set largeLabelStyle [expr {
        $ParamChangeOption
        ? "WizardCaseXXLarge.TLabel"
        : "WizardCaseDisabledXXLarge.TLabel"
    }]
    set smallLabelStyle [expr {
        $ParamChangeOption
        ? "WizardCaseLarge.TLabel"
        : "WizardCaseDisabledLarge.TLabel"
    }]

    foreach {widget style} [list \
        $parent.settings $sectionStyle \
        $parent.load $sectionStyle \
        $parent.direction $outputSectionStyle \
        $parent.field $outputSectionStyle \
        $parent.history $outputSectionStyle \
        $parent.settings.modeLabel $largeLabelStyle \
        $parent.settings.distanceLabel $largeLabelStyle \
        $parent.settings.diameterLabel $largeLabelStyle \
        $parent.load.typeLabel $largeLabelStyle \
        $parent.load.valueLabel $largeLabelStyle \
        $parent.load.timeLabel $largeLabelStyle \
        $parent.load.massLabel $largeLabelStyle \
        $parent.field.sLabel $smallLabelStyle \
        $parent.field.uLabel $smallLabelStyle \
        $parent.field.midLabel $smallLabelStyle \
        $parent.field.cohesiveLabel $smallLabelStyle \
        $parent.history.allLabel $smallLabelStyle] {
        if {[winfo exists $widget]} {
            $widget configure -style $style
        }
    }

    foreach widget [list \
        $parent.settings.distance \
        $parent.settings.diameter \
        $parent.load.value \
        $parent.load.time \
        $parent.load.mass] {
        if {[winfo exists $widget]} {
            $widget configure -style WizardCaseXXLarge.TEntry
        }
    }

    foreach widget [list \
        $parent.field.sInterval \
        $parent.field.uInterval \
        $parent.field.midInterval \
        $parent.field.cohesiveInterval \
        $parent.history.allInterval] {
        if {[winfo exists $widget]} {
            $widget configure -style WizardCaseLarge.TEntry
        }
    }

    foreach widget [list \
        $parent.settings.mode \
        $parent.load.type] {
        if {[winfo exists $widget]} {
            $widget configure -style WizardCaseXXLarge.TCombobox
        }
    }

    foreach widget [list \
        $parent.direction.front \
        $parent.direction.back \
        $parent.field.s \
        $parent.field.u \
        $parent.field.mid \
        $parent.field.cohesive \
        $parent.history.all] {
        if {[winfo exists $widget]} {
            $widget configure -style WizardCase.TCheckbutton
        }
    }

    # 正面/背面工况方向始终可选，不随“允许修改参数”锁定（与落球的方向/输出开关一致）。
    foreach widget [list \
        $parent.settings.mode \
        $parent.load.type] {
        if {[winfo exists $widget]} {
            $widget configure -state $comboState
        }
    }

    foreach widget [list \
        $parent.settings.distance \
        $parent.settings.diameter \
        $parent.load.value \
        $parent.load.time \
        $parent.load.mass \
        $parent.field.s \
        $parent.field.sInterval \
        $parent.field.u \
        $parent.field.uInterval \
        $parent.field.mid \
        $parent.field.midInterval \
        $parent.field.cohesive \
        $parent.field.cohesiveInterval \
        $parent.history.all \
        $parent.history.allInterval] {
        if {[winfo exists $widget]} {
            $widget configure -state $optionState
        }
    }
    foreach widget [list $parent.direction.front $parent.direction.back] {
        if {[winfo exists $widget]} {$widget configure -state normal}
    }
}

proc ::ThreeRodBendStep1::BuildStep5 {parent} {
    grid columnconfigure $parent 0 -weight 1
    grid columnconfigure $parent 1 -weight 1

    ttk::labelframe $parent.settings -text "三杆参数" \
        -style WizardCaseXXLargeSection.TLabelframe
    grid $parent.settings -row 0 -column 0 -sticky nsew -padx {0 8}
    grid columnconfigure $parent.settings 1 -weight 1
    ttk::label $parent.settings.modeLabel -text "定位方式：" -style WizardCaseXXLarge.TLabel
    ttk::combobox $parent.settings.mode -textvariable ::ThreeRodBendStep1::RodMode \
        -state readonly -values {跨距 边距} -style WizardCaseXXLarge.TCombobox
    ttk::label $parent.settings.distanceLabel -text "距离 (mm)：" -style WizardCaseXXLarge.TLabel
    ttk::entry $parent.settings.distance -textvariable ::ThreeRodBendStep1::RodDistance \
        -style WizardCaseXXLarge.TEntry
    ttk::label $parent.settings.diameterLabel -text "杆径 (mm)：" -style WizardCaseXXLarge.TLabel
    ttk::entry $parent.settings.diameter -textvariable ::ThreeRodBendStep1::RodDiameter \
        -style WizardCaseXXLarge.TEntry
    grid $parent.settings.modeLabel -row 0 -column 0 -sticky e -padx 20 -pady 8
    grid $parent.settings.mode -row 0 -column 1 -sticky ew -padx {0 20} -pady 8
    grid $parent.settings.distanceLabel -row 1 -column 0 -sticky e -padx 20 -pady 8
    grid $parent.settings.distance -row 1 -column 1 -sticky ew -padx {0 20} -pady 8
    grid $parent.settings.diameterLabel -row 2 -column 0 -sticky e -padx 20 -pady 8
    grid $parent.settings.diameter -row 2 -column 1 -sticky ew -padx {0 20} -pady 8

    ttk::labelframe $parent.load -text "加载参数" -style WizardCaseXXLargeSection.TLabelframe
    grid $parent.load -row 0 -column 1 -sticky nsew -padx {8 0} -pady {0 8}
    grid columnconfigure $parent.load 1 -weight 1
    ttk::label $parent.load.typeLabel -text "加载类型：" -style WizardCaseXXLarge.TLabel
    ttk::combobox $parent.load.type -textvariable ::ThreeRodBendStep1::LoadType \
        -state readonly -values {加载力 加载位移} -style WizardCaseXXLarge.TCombobox
    ttk::label $parent.load.valueLabel -text "加载数值：" -style WizardCaseXXLarge.TLabel
    ttk::entry $parent.load.value -textvariable ::ThreeRodBendStep1::LoadValue \
        -style WizardCaseXXLarge.TEntry
    ttk::label $parent.load.timeLabel -text "计算时长 (ms)：" -style WizardCaseXXLarge.TLabel
    ttk::entry $parent.load.time -textvariable ::ThreeRodBendStep1::CalculationTime \
        -style WizardCaseXXLarge.TEntry
    ttk::label $parent.load.massLabel -text "质量缩放大小：" -style WizardCaseXXLarge.TLabel
    ttk::entry $parent.load.mass -textvariable ::ThreeRodBendStep1::MassScale \
        -style WizardCaseXXLarge.TEntry
    grid $parent.load.typeLabel -row 0 -column 0 -sticky e -padx 20 -pady 8
    grid $parent.load.type -row 0 -column 1 -sticky ew -padx {0 20} -pady 8
    grid $parent.load.valueLabel -row 1 -column 0 -sticky e -padx 20 -pady 8
    grid $parent.load.value -row 1 -column 1 -sticky ew -padx {0 20} -pady 8
    grid $parent.load.timeLabel -row 2 -column 0 -sticky e -padx 20 -pady 8
    grid $parent.load.time -row 2 -column 1 -sticky ew -padx {0 20} -pady 8
    grid $parent.load.massLabel -row 3 -column 0 -sticky e -padx 20 -pady 8
    grid $parent.load.mass -row 3 -column 1 -sticky ew -padx {0 20} -pady 8

    ttk::labelframe $parent.direction -text "输出工况方向" \
        -style WizardCaseXLargeSection.TLabelframe
    grid $parent.direction -row 1 -column 0 -columnspan 2 -sticky ew -pady {8 0}
    ttk::checkbutton $parent.direction.front -text "FRONT 正面工况" \
        -variable ::ThreeRodBendStep1::ExportFront -style WizardCase.TCheckbutton
    ttk::checkbutton $parent.direction.back -text "BACK 背面工况" \
        -variable ::ThreeRodBendStep1::ExportBack -style WizardCase.TCheckbutton
    pack $parent.direction.front $parent.direction.back -side left -anchor w -padx 20 -pady {18 8}

    ttk::labelframe $parent.field -text "场变量输出" -style WizardCaseXLargeSection.TLabelframe
    grid $parent.field -row 2 -column 0 -sticky nsew -padx {0 8} -pady {8 0}
    grid columnconfigure $parent.field 2 -weight 1
    ttk::label $parent.field.sLabel -text "输出间隔(ms)：" -style WizardCaseLarge.TLabel
    ttk::entry $parent.field.sInterval -textvariable ::ThreeRodBendStep1::OutputSInterval \
        -width 8 -style WizardCaseLarge.TEntry
    ttk::checkbutton $parent.field.s -text "S/LE/SDEG" -style WizardCase.TCheckbutton \
        -variable ::ThreeRodBendStep1::OutputS
    ttk::checkbutton $parent.field.u -text "U - 位移" -style WizardCase.TCheckbutton \
        -variable ::ThreeRodBendStep1::OutputU
    ttk::label $parent.field.uLabel -text "输出间隔(ms)：" -style WizardCaseLarge.TLabel
    ttk::entry $parent.field.uInterval -textvariable ::ThreeRodBendStep1::OutputUInterval \
        -width 8 -style WizardCaseLarge.TEntry
    ttk::checkbutton $parent.field.mid -text "PEEQ - 中框塑性应变" -style WizardCase.TCheckbutton \
        -variable ::ThreeRodBendStep1::OutputMID
    ttk::label $parent.field.midLabel -text "输出间隔(ms)：" -style WizardCaseLarge.TLabel
    ttk::entry $parent.field.midInterval -textvariable ::ThreeRodBendStep1::OutputMIDInterval \
        -width 8 -style WizardCaseLarge.TEntry
    ttk::checkbutton $parent.field.cohesive -text "COHESIVE-损伤" -style WizardCase.TCheckbutton \
        -variable ::ThreeRodBendStep1::OutputCOHESIVE
    ttk::label $parent.field.cohesiveLabel -text "输出间隔(ms)：" -style WizardCaseLarge.TLabel
    ttk::entry $parent.field.cohesiveInterval -textvariable ::ThreeRodBendStep1::OutputCOHESIVEInterval \
        -width 8 -style WizardCaseLarge.TEntry
    grid $parent.field.s -row 0 -column 0 -sticky w -padx 16 -pady 6
    grid $parent.field.sLabel -row 0 -column 1 -sticky e -padx {0 4} -pady 6
    grid $parent.field.sInterval -row 0 -column 2 -sticky w -padx {0 16} -pady 6
    grid $parent.field.u -row 1 -column 0 -sticky w -padx 16 -pady 6
    grid $parent.field.uLabel -row 1 -column 1 -sticky e -padx {0 4} -pady 6
    grid $parent.field.uInterval -row 1 -column 2 -sticky w -padx {0 16} -pady 6
    grid $parent.field.mid -row 2 -column 0 -sticky w -padx 16 -pady 6
    grid $parent.field.midLabel -row 2 -column 1 -sticky e -padx {0 4} -pady 6
    grid $parent.field.midInterval -row 2 -column 2 -sticky w -padx {0 16} -pady 6
    grid $parent.field.cohesive -row 3 -column 0 -sticky w -padx 16 -pady 6
    grid $parent.field.cohesiveLabel -row 3 -column 1 -sticky e -padx {0 4} -pady 6
    grid $parent.field.cohesiveInterval -row 3 -column 2 -sticky w -padx {0 16} -pady 6

    ttk::labelframe $parent.history -text "历史输出（REF-LOAD）" \
        -style WizardCaseXLargeSection.TLabelframe
    grid $parent.history -row 2 -column 1 -sticky nsew -padx {8 0} -pady {8 0}
    grid columnconfigure $parent.history 2 -weight 1
    ttk::checkbutton $parent.history.all -text "U3/RF3/CF3" -style WizardCase.TCheckbutton \
        -variable ::ThreeRodBendStep1::OutputHistory
    ttk::label $parent.history.allLabel -text "输出间隔(ms)：" -style WizardCaseLarge.TLabel
    ttk::entry $parent.history.allInterval -textvariable ::ThreeRodBendStep1::OutputHistoryInterval \
        -width 8 -style WizardCaseLarge.TEntry
    grid $parent.history.all -row 0 -column 0 -sticky w -padx 16 -pady 6
    grid $parent.history.allLabel -row 0 -column 1 -sticky e -padx {0 4} -pady 6
    grid $parent.history.allInterval -row 0 -column 2 -sticky w -padx {0 16} -pady 6

    ttk::frame $parent.actions -style Wizard.TFrame
    grid $parent.actions -row 3 -column 0 -columnspan 2 -sticky ew -pady {14 0}
    ttk::button $parent.actions.create -text "建立工况" -style Primary.TButton \
        -command [list ::ThreeRodBendStep1::RunOperation \
            "建立工况" ::ThreeRodBendStep1::CreateCase]
    ttk::button $parent.actions.update -text "更新工况" -style Normal.TButton \
        -command [list ::ThreeRodBendStep1::RunOperation \
            "更新工况" ::ThreeRodBendStep1::UpdateCase]
    pack $parent.actions.create -side left -padx 20 -pady 8
    pack $parent.actions.update -side left -padx 8 -pady 8

    ::ThreeRodBendStep1::ApplyCaseParameterEditState $parent
}

proc ::ThreeRodBendStep1::CreateCase {{checkAfterCreate 1}} {
    variable Window
    # 单独保留本次建立工况的错误，避免被 HyperMesh 属性面板刷新覆盖。
    variable LastCreateCaseErrorInfo ""
    variable MetalComponent
    variable PlasticComponent
    variable Step1Tree
    variable RodMode
    variable RodDistance
    variable RodDiameter
    variable LoadType
    variable LoadValue
    variable CalculationTime
    variable MassScale
    variable OutputS
    variable OutputU
    variable OutputHistory
    variable OutputMID
    variable OutputCOHESIVE
    variable OutputSInterval
    variable OutputUInterval
    variable OutputMIDInterval
    variable OutputCOHESIVEInterval
    variable OutputHistoryInterval
    variable StepComplete
    variable StepWarning
    variable LastUndeletedComponents

    set StepComplete(5) 0
    set StepWarning(5) 1
    ::ThreeRodBendStep1::RefreshNavigation
    lassign [::ThreeRodBendStep1::ValidateMidComponentSelection] valid reason
    if {!$valid} {
        tk_messageBox -parent $Window -icon warning -title "建立工况" -message $reason
        return 0
    }
    if {[llength [info commands hm_getmark]] == 0} {
        tk_messageBox -parent $Window -icon warning -title "建立工况" -message "未连接 HyperMesh，无法建立工况。"
        return 0
    }
    if {[catch {::ThreeRodBendStep1::EnsureThreeBarModuleLoaded} err]} {
        tk_messageBox -parent $Window -icon error -title "建立工况" -message $err
        return 0
    }

    set metal [string trim $MetalComponent]; set plastic [string trim $PlasticComponent]


    if {[catch {
        # 删除第一步里未勾选"参与计算"的组件。**这是刻意的，不是疏漏。**
        #
        # 三杆弯分析要求模型里只保留参与计算的组件，所以建立工况时把未勾选的直接删掉。
        # 注意这与落球/跌落**语义不同**：那两个流程的"不参与计算"只是不纳入导出范围
        # （导出时临时关掉输出、导出后恢复），从不删用户组件。
        #
        # 后果要清楚：
        #   - 删除是永久的，没有确认弹窗；
        #   - 想保留某个组件就必须在第一步勾上它，建立工况之后再勾已经来不及。
        # 反向引用现在是查的（ComponentBlockingReferrers）：被集合/载荷/接触组引用的
        # 组件不删，收进 LastUndeletedComponents，在完成提示里报给用户。
        # 原来不查，删完会留下悬空引用，要等 Abaqus 读 INP 才报错。
        # 改动此处之前先确认现场流程是否依赖这个行为。
        set LastUndeletedComponents {}
        if {[info exists Step1Tree] && $Step1Tree ne "" && [winfo exists $Step1Tree]} {
            foreach item [$Step1Tree children {}] {
                set values [$Step1Tree item $item -values]
                if {[lindex $values 1] ne "☑"} {
                    set compName [lindex $values 0]
                    if {$compName ne ""} {
                        *createmark components 1 $compName
                        set compIds [hm_getmark components 1]
                        if {[llength $compIds] > 0} {
                            # 被别处引用的组件不删，收集起来在完成提示里报给用户。
                            # 直接删会留下悬空引用，而那要等导出后 Abaqus 读 INP 才报错。
                            set blocking [::ThreeRodBendStep1::ComponentBlockingReferrers \
                                [lindex $compIds 0]]
                            if {[llength $blocking]} {
                                lappend LastUndeletedComponents \
                                    "$compName（被 [join $blocking {、}] 引用）"
                                continue
                            }
                            # 上面的引用查询用了 mark 2，会覆盖 mark，所以重新建一次再删。
                            *createmark components 1 $compName
                            *deletemark components 1
                        }
                    }
                }
            }
        }

        # 建立工况：先按案例层整层清空（跨工况，保连接+材料集合），再从干净状态重建。
        source -encoding utf-8 [file join $::ThreeRodBendStep1::ScriptDir PresetComponentCleanup.tcl]
        ::PresetComponentCleanup::WipeCaseLayer

        ::ThreeRodBendStep1::WithTemporaryVariables [list \
            ::ThreeRodBend::AutoMetalComp $metal \
            ::ThreeRodBend::AutoPlasticComp $plastic \
            ::ThreeRodBend::RodDiameter $RodDiameter \
            ::ThreeRodBend::LoadSet $RodMode \
            ::ThreeRodBend::LoadDis $RodDistance \
            ::ThreeRodBend::LoadType $LoadType \
            ::ThreeRodBend::LoadValue $LoadValue] {
            ::ThreeRodBend::ValidateCaseEntityTypes 0
            ::ThreeRodBend::CteateHourglass
            # 创建杆及获取模型外包络前，显示全部组件的几何和单元。
            # 包络选取依赖显示状态，不能沿用前面模块隔离/隐藏组件的状态。
            *clearmarkall 1
            *createmark components 1 all
            *showentitybymark 1
            ::ThreeRodBend::CreateRod $::ThreeRodBend::RodDiameter
            ::ThreeRodBend::MoveRod "FRONT" $::ThreeRodBend::LoadSet $::ThreeRodBend::LoadDis

            ::ThreeRodBend::Createloadstep $CalculationTime $MassScale $::ThreeRodBend::MassFrequence

            # 建立工况不创建或更新连接；Tie、General_CONTACT 和 COHESIVE 由连接关系页处理。
            ::ThreeRodBendStep1::RefreshCaseOutputs
        }
	} errMsg errOptions]} {
		set LastCreateCaseErrorInfo [dict get $errOptions -errorinfo]
		puts "建立工况失败：\n$LastCreateCaseErrorInfo"
		set StepComplete(5) 0
		set StepWarning(5) 1
		::ThreeRodBendStep1::RefreshNavigation
		set failureMessage [string trim $errMsg]
		if {$failureMessage eq ""} {
			set failureMessage [string trim $LastCreateCaseErrorInfo]
		}
		if {$failureMessage eq ""} {
			set failureMessage "未知错误，请查看 HyperMesh 命令窗口。"
		}
		tk_messageBox -parent $Window -icon error -title "建立工况" \
			-message "建立工况失败：$failureMessage"
		return 0
	}
    # 保留供显式调用者使用的延后检查选项；更新工况不再调用此创建流程。
    if {!$checkAfterCreate} { return 1 }
    if {![::ThreeRodBendStep1::CheckCase 0]} { return 0 }
    # 有组件因为被别处引用而没删掉时必须说出来：用户以为"没勾就会被删"，
    # 模型里却还留着它，后面看检查结果会对不上。
    set completion "工况建立完成，工况检查通过。"
    set icon info
    if {[llength $LastUndeletedComponents]} {
        set icon warning
        append completion "\n\n以下未勾选的组件因为仍被其他对象引用，没有删除：\n"
        append completion [join $LastUndeletedComponents \n]
        append completion "\n请先在 HyperMesh 中解除这些引用，或确认保留这些组件。"
    }
    tk_messageBox -parent $Window -icon $icon -title "建立工况" -message $completion
    return 1
}

# 查一个组件的反向引用，返回"会阻止删除的外部引用"列表（空 = 可以安全删）。
#
# 为什么需要：下面建立工况时会删掉未勾选"参与计算"的组件（那是刻意的，见调用处），
# 但原来不查引用。未勾选的组件若被集合/载荷/接触组引用，删完会留下悬空引用——
# 导出的 INP 里就是指向不存在组件的集合，要等 Abaqus 读到才报错，
# 而那时用户已经离开 HyperMesh，很难回溯到是哪一步删掉的。
#
# 判据与落球 Case::Loads::AssertReferences 一致：属于本组件自己的单元/节点
# 不算外部引用（它们随组件一起删掉），其余任何引用都算。
#
# 查不出来时**当作有引用**：宁可少删一个组件（用户可以自己在 HyperMesh 里删），
# 也不留悬空引用。这个方向的保守是有意的。
#
# 7/2/0/0 的含义与落球 Read::ReferrerTypes 那一处相同：查全部类型的反向引用，
# 结果放进 mark 2。注意这个查询会覆盖 mark，所以调用方删除前要重新建 mark 1。
proc ::ThreeRodBendStep1::ComponentBlockingReferrers {id} {
    if {[catch {hm_getcrossreferencedentities comps $id 7 2 0 0 -byid} types]} {
        return [list "无法读取反向引用（$types）"]
    }
    set blocking {}
    foreach type $types {
        # 本组件自己的单元/节点随组件一起删，不算外部引用。
        if {$type in {elems elements elem nodes node}} { continue }
        if {[catch {hm_getmark $type 2} refs]} {
            lappend blocking "无法读取 $type 的引用"
            continue
        }
        foreach ref $refs {
            lappend blocking "$type ID=$ref"
        }
    }
    return $blocking
}

proc ::ThreeRodBendStep1::CleanupCaseGroups {} {
    return [::ThreeRodBendStep1::CleanupGroupsForModule case]
}

proc ::ThreeRodBendStep1::CleanupConnectionGroups {{kind contact}} {
    if {$kind ni {contact tie}} { error "未知连接清理分类：$kind" }
    return [::ThreeRodBendStep1::CleanupGroupsForModule $kind]
}

proc ::ThreeRodBendStep1::CleanupGroupsForModule {module} {
    # 先完整读取并制定清理清单，读取失败时不进行删除。
    switch -- $module {
        case {
            set cards {VARIABLE_MASS_SCALING}
            set presets [dict create Mass_Scale VARIABLE_MASS_SCALING]
        }
        contact {
            set cards {General_CONTACT SURFACE_INTERACTION}
            set presets [dict create General_CONTACT General_CONTACT \
                Friction_001 SURFACE_INTERACTION COHESIVE SURFACE_INTERACTION]
        }
        tie {
            set cards {TIE}
            set presets [dict create]
        }
        default { error "未知 groups 清理模块：$module" }
    }
    set records {}
    *createmark groups 1 all
    foreach gid [lsort -integer -unique [hm_getmark groups 1]] {
        set card [hm_getvalue groups id=$gid dataname=cardimage]
        # 类型决定所属模块；不属于本模块的 groups 不改名、不去重、不删除。
        if {$card ni $cards} { continue }
        set name [hm_getvalue groups id=$gid dataname=name]
        lappend records [list $gid $name $card]
    }
    set keepIds {}
    set keepByName [dict create]
    dict for {preset card} $presets {
        set candidates {}
        set named {}
        foreach record $records {
            lassign $record gid name actualCard
            if {$actualCard ne $card} { continue }
            if {$name eq $preset} {
                lappend named $gid
            } elseif {$preset in {Mass_Scale General_CONTACT} &&
                      ![dict exists $presets $name]} {
                # 单例类型允许复用不同名的对象；两种接触属性不能按类型互相替代。
                lappend candidates $gid
            }
        }
        if {[llength $named] > 0} { set candidates $named }
        if {[llength $candidates] > 0} {
            set keep [lindex $candidates 0]
            dict set keepByName $preset $keep
            lappend keepIds $keep
        }
    }
    set seenTies [dict create]
    foreach record $records {
        lassign $record gid name card
        if {$card ne "TIE" || [dict exists $presets $name]} { continue }
        set key ""
        # 只按实际主从引用去重，不按名字猜测。不同组件对、不同表面均保留。
        # 读取不清楚的 Tie 保留，不能将其当成重复项误删。
        if {![catch {
            set mode [hm_getvalue groups id=$gid dataname=3062]
            set master [hm_getvalue groups id=$gid dataname=masterentityids]
            set slave [hm_getvalue groups id=$gid dataname=slaveentityids]
            if {$mode in {0 1} && [llength $master] > 0 && [llength $slave] > 0} {
                set master [lsort -integer -unique $master]
                set slave [lsort -integer -unique $slave]
                if {[lindex $master 0] > 0 && [lindex $slave 0] > 0} {
                    set key [list $mode [lsort -dictionary [list $master $slave]]]
                }
            }
        }]} {
            if {$key ne "" && [dict exists $seenTies $key]} { continue }
        }
        if {$key ne ""} { dict set seenTies $key $gid }
        lappend keepIds $gid
    }
    set deleteIds {}
    set deletedNames {}
    foreach record $records {
        lassign $record gid name card
        if {[lsearch -exact $keepIds $gid] < 0} {
            lappend deleteIds $gid
            lappend deletedNames "$name (ID=$gid, $card)"
        }
    }
    if {[llength $deleteIds] > 0} {
        *createmark groups 1 {*}$deleteIds
        *deletemark groups 1
        *createmark groups 1 all
        set remaining [hm_getmark groups 1]
        foreach gid $deleteIds {
            if {[lsearch -exact $remaining $gid] >= 0} {
                error "多余 group ID=$gid 删除失败，$module 模块更新已停止。"
            }
        }
    }
    dict for {name gid} $keepByName {
        if {[hm_getvalue groups id=$gid dataname=name] ne $name} {
            *setvalue groups id=$gid name=$name
        }
    }
    return $deletedNames
}

proc ::ThreeRodBendStep1::ReadOtherStepOutputIds {targetStepId} {
    set result {}
    foreach id [::ThreeRodBendCheck::ReadEntityIds loadsteps all] {
        if {$id eq $targetStepId} { continue }
        lappend result {*}[::ThreeRodBendCheck::ReadParameter loadsteps $id ob_ids "载荷步 ID=$id"]
    }
    return [lsort -unique $result]
}

proc ::ThreeRodBendStep1::RefreshCaseOutputs {} {
    variable MetalComponent
    variable PlasticComponent
    # 写入前读取原绑定和共享引用，读取失败时不创建、删除或覆盖输出。
    set stepId [::ThreeRodBendCheck::CaseEntityId loadsteps ThreeRodLoad ""]
    set oldIds [::ThreeRodBendCheck::ReadParameter loadsteps $stepId ob_ids ThreeRodLoad]
    set otherIds [::ThreeRodBendStep1::ReadOtherStepOutputIds $stepId]
    set specs {
        OutputS OutputSInterval ALL_ALLPHONECOAT_S CreateFieldOutput_S_LE
        OutputU OutputUInterval ALL_NODE_DIS CreateFieldOutput_U
        OutputMID OutputMIDInterval OUT_PEEQ CreateFieldOutput_MID
        OutputCOHESIVE OutputCOHESIVEInterval OUT_COHESIVE CreateFieldOutput_COHESIVE
        OutputHistory OutputHistoryInterval LoadRod_U_RF CreateHISOutput_U_RF
    }
    set presetNames {}
    set existingIds [dict create]
    foreach {flag interval name creator} $specs {
        lappend presetNames $name
        set ids [::ThreeRodBendCheck::ReadEntityIds outputblocks $name]
        set id ""
        if {[llength $ids] > 0} {
            set id [::ThreeRodBendCheck::CaseEntityId outputblocks $name ""]
        }
        dict set existingIds $name $id
    }
    set outputIds {}
    foreach id $oldIds {
        set name [::ThreeRodBendCheck::ReadParameter outputblocks $id name "ThreeRodLoad 原输出 ID=$id"]
        if {[lsearch -exact $presetNames $name] < 0} { lappend outputIds $id }
    }
    set deleteIds {}
    ::ThreeRodBendStep1::WithTemporaryVariables [list \
        ::ThreeRodBend::AutoMetalComp [string trim $MetalComponent] \
        ::ThreeRodBend::AutoPlasticComp [string trim $PlasticComponent]] {
        foreach {flag interval name creator} $specs {
            if {[set ::ThreeRodBendStep1::$flag]} {
                # 关闭底层函数的全量绑定，由此处统一维护 ThreeRodLoad 的引用。
                ::ThreeRodBend::$creator [set ::ThreeRodBendStep1::$interval] 0
                lappend outputIds [::ThreeRodBendCheck::CaseEntityId outputblocks $name ""]
            } else {
                set id [dict get $existingIds $name]
                # 其他载荷步仍在使用的预设块只解除本工况引用，不删除共享对象。
                if {$id ne "" && [lsearch -exact $otherIds $id] < 0} {
                    lappend deleteIds $id
                }
            }
        }
        *setvalue loadsteps id=$stepId ob_ids={outputblocks $outputIds}
        foreach id $deleteIds {
            *createmark outputblocks 1 $id
            *deletemark outputblocks 1
        }
    }
}

proc ::ThreeRodBendStep1::UpdateCase {} {
    variable Window
    variable RodMode
    variable RodDistance
    variable LoadType
    variable LoadValue
    variable CalculationTime
    variable MassScale
    variable OutputS
    variable OutputU
    variable OutputHistory
    variable OutputMID
    variable OutputCOHESIVE
    variable OutputSInterval
    variable OutputUInterval
    variable OutputHistoryInterval
    variable OutputMIDInterval
    variable OutputCOHESIVEInterval
    variable StepComplete
    variable StepWarning
    variable MetalComponent
    variable PlasticComponent

    set StepComplete(5) 0
    set StepWarning(5) 1
    ::ThreeRodBendStep1::RefreshNavigation
    if {[llength [info commands hm_getmark]] == 0} {
        tk_messageBox -parent $Window -icon warning -title "更新工况" -message "未连接 HyperMesh，无法更新工况。"
        return
    }

    if {[catch {::ThreeRodBendStep1::EnsureThreeBarModuleLoaded} errMsg]} {
        tk_messageBox -parent $Window -icon error -title "更新工况" -message $errMsg
        return
    }

    # 先读取杆组件。查询失败不能作为“缺失”触发补建，也不能先清理模型。
    set missing {}
    if {[catch {
        foreach name {LoadRod SupportRod} {
            set ids [::ThreeRodBendCheck::ReadEntityIds components $name]
            if {[llength $ids] == 0} { lappend missing $name }
        }
    } rodReadError]} {
        ::ThreeRodBendStep1::SetStatus "未读取到杆组件信息"
        tk_messageBox -parent $Window -icon error -title "更新工况" \
            -message "未读取到杆组件信息\n\n$rodReadError"
        return 0
    }
    if {[llength $missing] > 0} {
        set message "缺少杆组件：[join $missing {、}]。\n更新工况已停止，未修改模型。\n如需重新创建三杆，请点击“建立工况”；该操作会重建整套杆，请先确认。"
        ::ThreeRodBendStep1::SetStatus "更新工况已停止：缺少杆组件 [join $missing {、}]。"
        tk_messageBox -parent $Window -icon warning -title "更新工况" -message $message
        return 0
    }

    # 参数和中框选择先校验，确认可以更新后再删除多余 groups。
    set deletedGroups {}
    if {[catch {
        set massScaleValue [::ThreeRodBend::RequirePositiveNumber "质量缩放大小" $MassScale]
        set calculationTimeValue [::ThreeRodBend::RequirePositiveNumber "计算时长" $CalculationTime]
        set loadValue [::ThreeRodBend::RequirePositiveNumber "加载数值" $LoadValue]
        lassign [::ThreeRodBendStep1::ValidateMidComponentSelection] valid reason
        if {!$valid} { error $reason }
        ::ThreeRodBend::ValidateCaseEntityTypes 0
        set deletedGroups [::ThreeRodBendStep1::CleanupCaseGroups]
        ::ThreeRodBend::EnsureCaseEntity groups Mass_Scale VARIABLE_MASS_SCALING
    } errMsg errOptions]} {
        set failureMessage [string trim $errMsg]
        if {$failureMessage eq "" && [dict exists $errOptions -errorinfo]} {
            set failureMessage [string trim [dict get $errOptions -errorinfo]]
        }
        if {$failureMessage eq ""} {
            set failureMessage "未知错误，请查看 HyperMesh 命令窗口。"
        }
        set StepComplete(5) 0
        set StepWarning(5) 1
        ::ThreeRodBendStep1::RefreshNavigation
        ::ThreeRodBendStep1::SetStatus "更新工况失败：$failureMessage"
        tk_messageBox -parent $Window -icon error -title "更新工况" \
            -message "清理/更新工况质量缩放 groups 失败：$failureMessage"
        return
    }

    # 对象已经存在时，更新工况不能只做存在性判断，必须把界面参数写回模型。
    if {[catch {
        # 清理多余质量缩放对象，再重绑引用；不创建或重建杆几何。
        lappend deletedGroups {*}[::ThreeRodBendStep1::CleanupCaseGroups]

        # 公共函数补齐缺少的工况实体，完整刷新参数并重新绑定引用。
        # 临时同步三杆脚本变量，避免界面变量与模型变量不一致。
        ::ThreeRodBendStep1::WithTemporaryVariables [list \
            ::ThreeRodBend::LoadSet $RodMode \
            ::ThreeRodBend::LoadDis $RodDistance \
            ::ThreeRodBend::LoadType $LoadType \
            ::ThreeRodBend::LoadValue $loadValue] {
            ::ThreeRodBend::Updateloadstep \
                $LoadType "FRONT" $calculationTimeValue $massScaleValue
        }

        ::ThreeRodBendStep1::RefreshCaseOutputs
    } errMsg errOptions]} {
        set failureMessage [string trim $errMsg]
        if {$failureMessage eq "" && [dict exists $errOptions -errorinfo]} {
            set failureMessage [string trim [dict get $errOptions -errorinfo]]
        }
        if {$failureMessage eq ""} {
            set failureMessage "未知错误，请查看 HyperMesh 命令窗口。"
        }
        set StepComplete(5) 0
        set StepWarning(5) 1
        ::ThreeRodBendStep1::SetStatus "更新工况失败：$failureMessage"
        ::ThreeRodBendStep1::RefreshNavigation
        tk_messageBox -parent $Window -icon error -title "更新工况" \
            -message "更新工况失败：$failureMessage"
        return
    }

    if {![::ThreeRodBendStep1::CheckCase 0]} { return 0 }
    ::ThreeRodBendStep1::SetStatus "已删除 [llength $deletedGroups] 个多余质量缩放 groups，并更新质量缩放、加载和输出参数；接触与连接未修改。"
    tk_messageBox -parent $Window -icon info -title "更新工况" \
        -message "工况更新完成，工况检查通过。\n已删除 [llength $deletedGroups] 个多余质量缩放 groups，未修改接触与连接。"
    return 1
}

# 页面下方状态只显示第一条问题 + 省略号，完整列表见弹窗，避免长文本撑宽窗口。
proc ::ThreeRodBendStep1::CaseStatusSummary {prefix issues} {
    if {![llength $issues]} {return $prefix}
    set first [string map [list \r\n { } \n { } \r { }] [lindex $issues 0]]
    if {[string length $first] > 50} {set first "[string range $first 0 49]…"}
    if {[llength $issues] > 1} {return "$prefix$first ……（共 [llength $issues] 条，详见弹窗）"}
    return "$prefix$first（详见弹窗）"
}
proc ::ThreeRodBendStep1::CheckCase {{showSuccess 1}} {
    variable Window
    variable StepComplete
    variable StepWarning
    set StepComplete(5) 0
    set StepWarning(5) 1
    ::ThreeRodBendStep1::RefreshNavigation
    set issues {}
    if {[llength [info commands hm_getmark]] == 0} {
        lappend issues "当前未连接 HyperMesh，无法检查工况。"
    } elseif {[catch {::ThreeRodBendStep1::EnsureThreeBarModuleLoaded} message]} {
        lappend issues "加载工况检查模块失败：$message"
    } else {
        # 本页包含三杆、加载/边界条件、质量缩放及输出设置；复用最终检查函数。
        foreach {label checkProc} {
            三杆及参考集合 ::ThreeRodBendCheck::CheckRods
            工况及质量缩放 ::ThreeRodBendCheck::CheckLoadCase
            输出设置 ::ThreeRodBendCheck::CheckOutputs
        } {
            if {[catch {set found [$checkProc]} message]} {
                lappend issues "$label 检查失败：$message"
            } else {
                foreach issue $found { lappend issues "$label：$issue" }
            }
        }
    }
    set passed [expr {[llength $issues] == 0}]
    set StepComplete(5) $passed
    set StepWarning(5) [expr {!$passed}]
    ::ThreeRodBendStep1::RefreshNavigation
    if {!$passed} {
        ::ThreeRodBendStep1::SetStatus [::ThreeRodBendStep1::CaseStatusSummary "工况检查未通过：" $issues]
        tk_messageBox -parent $Window -icon warning -title "工况检查未通过" \
            -message [join $issues \n]
        return 0
    }
    ::ThreeRodBendStep1::SetStatus "工况检查通过：三杆、加载、边界条件、质量缩放及输出设置均符合要求。"
    if {$showSuccess} {
        ::ThreeRodBendStep1::ShowCheckSuccessDialog caseCheck "工况检查通过，可以进入下一步。"
    }
    return 1
}

proc ::ThreeRodBendStep1::BuildStep6 {parent} {
    variable Step8Tree

    grid rowconfigure $parent 0 -weight 1
    grid columnconfigure $parent 0 -weight 1

    lassign [::ThreeRodBendStep1::CreateTree $parent validation {
        {item "检查项目" 470 w}
        {status "状态" 130 center}
        {detail "说明" 310 w}
    } 7] treeFrame tree
    set Step8Tree $tree
    grid $treeFrame -row 0 -column 0 -sticky nsew
    foreach key $::ThreeRodBendStep1::CheckItemKeys {
        $tree insert {} end -values [::ThreeRodBendStep1::CheckItemRow $key]
    }

    ttk::labelframe $parent.export -text "INP 导出" -style WizardSection.TLabelframe
    grid $parent.export -row 1 -column 0 -sticky ew -pady {10 0}
    grid columnconfigure $parent.export 1 -weight 1
    ttk::label $parent.export.pathLabel -text "HM文件保存路径：" -style Wizard.TLabel
    ttk::entry $parent.export.path -textvariable ::ThreeRodBendStep1::ExportDirectory
    ttk::button $parent.export.browse -text "选择HM文件" \
        -command ::ThreeRodBendStep1::SelectExportDirectory
    ttk::checkbutton $parent.export.submit -text "是否提交计算" \
        -variable ::ThreeRodBendStep1::SubmitJob
    grid $parent.export.pathLabel -row 0 -column 0 -sticky e -padx {12 6} -pady 8
    grid $parent.export.path -row 0 -column 1 -sticky ew -padx 6 -pady 8
    grid $parent.export.browse -row 0 -column 2 -padx {6 12} -pady 8
    grid $parent.export.submit -row 1 -column 0 -columnspan 3 -sticky w -padx 12 -pady 6

    ttk::frame $parent.actions -style Wizard.TFrame
    grid $parent.actions -row 2 -column 0 -sticky ew -pady {12 0}
    ttk::button $parent.actions.validate -text "模型检查" -style Normal.TButton \
        -command [list ::ThreeRodBendStep1::RunOperation \
            "模型检查" ::ThreeRodBendStep1::CheckModel]
    ttk::button $parent.actions.both -text "导出Inp" \
        -style Primary.TButton \
        -command [list ::ThreeRodBendStep1::RunOperation \
            "导出INP" ::ThreeRodBendStep1::ExportInp]
    pack $parent.actions.validate $parent.actions.both -side left -padx {0 8}
}

proc ::ThreeRodBendStep1::SelectedExportDirections {} {
    variable ExportFront
    variable ExportBack
    set directions {}
    if {$ExportFront} { lappend directions FRONT }
    if {$ExportBack} { lappend directions BACK }
    if {[llength $directions] == 0} { error "请至少选择一个导出方向（FRONT/BACK）。" }
    return $directions
}

proc ::ThreeRodBendStep1::ExportInp {} {
    variable ExportDirectory
    variable Step1Tree
    variable MetalComponent
    variable PlasticComponent
    variable RodMode
    variable RodDistance
    variable RodDiameter
    variable LoadType
    variable LoadValue
    variable CalculationTime
    variable MassScale
    variable SubmitJob
    set outputFiles {}
    # 本次尝试不能沿用上一次成功导出的记录，包括前置检查失败的情况。
    set ::ThreeRodBendStep1::LastExportFiles {}
    set ::ThreeRodBendStep1::LastExportDirectory ""

    if {[llength [info commands hm_getmark]] == 0} {
        ::ThreeRodBendStep1::SetStatus "未连接 HyperMesh，无法导出。"; return
    }
    if {$ExportDirectory eq ""} {
        ::ThreeRodBendStep1::SetStatus "请先设置保存路径。"; return
    }
    if {[catch {::ThreeRodBendStep1::EnsureThreeBarModuleLoaded} err]} {
        ::ThreeRodBendStep1::SetStatus $err; return
    }
    if {[catch {set directions [::ThreeRodBendStep1::SelectedExportDirections]} err]} {
        ::ThreeRodBendStep1::SetStatus $err
        tk_messageBox -parent $::ThreeRodBendStep1::Window -icon warning -title "禁止导出 INP" -message $err
        return -code error $err
    }

    # 在删组件、保存 HM、导出或提交计算之前重新检查，不能沿用旧的通过状态。
    if {[catch {set passed [::ThreeRodBendStep1::CheckModel 0]} checkError]} {
        set ::ThreeRodBendStep1::StepComplete(6) 0
        set ::ThreeRodBendStep1::StepWarning(6) 1
        ::ThreeRodBendStep1::RefreshNavigation
        ::ThreeRodBendStep1::SetStatus "INP导出已阻止：模型检查执行失败。"
        tk_messageBox -parent $::ThreeRodBendStep1::Window -icon error \
            -title "禁止导出 INP" -message "模型检查执行失败，未进行导出：$checkError"
        return -code error "INP导出已阻止：$checkError"
    }
    if {$passed ne "1"} {
        ::ThreeRodBendStep1::SetStatus "INP导出已阻止：模型检查未通过，请处理检查表中的问题后重试。"
        return -code error "模型检查未通过，禁止导出 INP。"
    }

    if {[catch {
        if {[info exists Step1Tree] && $Step1Tree ne "" && [winfo exists $Step1Tree]} {
            foreach item [$Step1Tree children {}] {
                set values [$Step1Tree item $item -values]
                if {[lindex $values 1] ne "☑"} {
                    set compName [lindex $values 0]
                    if {$compName ne ""} {
                        *createmark components 1 $compName
                        if {[llength [hm_getmark components 1]] > 0} { *deletemark components 1 }
                    }
                }
            }
        }
        set hmSavePath [file normalize [string trim $ExportDirectory]]
        if {[file extension $hmSavePath] eq ""} {
            append hmSavePath ".hm"
        }
        set hmSaveDir [file dirname $hmSavePath]
        if {![file isdirectory $hmSaveDir]} {
            file mkdir $hmSaveDir
        }
        if {![file isdirectory $hmSaveDir]} {
            error "无法创建 HM 文件目录：$hmSaveDir"
        }
        hm_answernext yes
        *writefile "$hmSavePath" 1
        if {![file isfile $hmSavePath]} {
            error "HM 文件保存失败，无法继续导出 INP：$hmSavePath"
        }
        set ExportDirectory $hmSavePath
        ::ThreeRodBendStep1::WithTemporaryVariables [list \
            ::ThreeRodBend::LoadList $directions \
            ::ThreeRodBend::AutoMetalComp [string trim $MetalComponent] \
            ::ThreeRodBend::AutoPlasticComp [string trim $PlasticComponent] \
            ::ThreeRodBend::RodDiameter $RodDiameter \
            ::ThreeRodBend::LoadSet $RodMode \
            ::ThreeRodBend::LoadDis $RodDistance \
            ::ThreeRodBend::LoadType $LoadType \
            ::ThreeRodBend::LoadValue $LoadValue] {
            set outputFiles [::ThreeRodBend::ExportAutomaticCases $CalculationTime $MassScale]
        }
        if {[llength $outputFiles] == 0} {
            error "未生成任何 INP 文件。请确认 ThreeRodLoad、Load 和导出工况均已建立。"
        }
        set missingOutputFiles {}
        foreach outputFile $outputFiles {
            set outputFile [file normalize $outputFile]
            if {![file isfile $outputFile] || [file size $outputFile] <= 0} {
                lappend missingOutputFiles $outputFile
            }
        }
        if {[llength $missingOutputFiles] > 0} {
            error "以下 INP 文件未生成：\n[join $missingOutputFiles "\n"]"
        }
    } errMsg exportOptions]} {
        if {[dict exists $exportOptions -threerodexportfiles]} {
            set outputFiles [dict get $exportOptions -threerodexportfiles]
        }
        # 只记录本次返回且仍然存在的非空文件，不搜索目录中的历史文件。
        foreach outputFile $outputFiles {
            if {[catch {
                set path [file normalize $outputFile]
                set valid [expr {[file isfile $path] && [file size $path] > 0}]
            }] || !$valid} { continue }
            lappend ::ThreeRodBendStep1::LastExportFiles [file nativename $path]
        }
        if {[llength $::ThreeRodBendStep1::LastExportFiles] > 0} {
            set ::ThreeRodBendStep1::LastExportDirectory \
                [file dirname [lindex $::ThreeRodBendStep1::LastExportFiles 0]]
            set exportError "INP部分导出完成：$errMsg"
        } else {
            set exportError "INP导出失败：$errMsg"
        }
        append exportError "\n\n本次未提交计算。"
        ::ThreeRodBendStep1::SetStatus $exportError
        catch {
            tk_messageBox -parent $::ThreeRodBendStep1::Window -icon error \
                -title "导出 INP" -message $exportError
        }
        return -code error $exportError
    }
    set normalizedOutputFiles {}
    foreach outputFile $outputFiles {
        if {$outputFile eq ""} {
            continue
        }
        lappend normalizedOutputFiles [file nativename [file normalize $outputFile]]
    }
    set outputFiles $normalizedOutputFiles
    set outputCount [llength $outputFiles]
    set outputDirectory ""
    if {$outputCount > 0} {
        set outputDirectory [file dirname [lindex $outputFiles 0]]
    } else {
        set outputDirectory "未返回导出文件路径"
    }
    set ::ThreeRodBendStep1::LastExportDirectory $outputDirectory
    set ::ThreeRodBendStep1::LastExportFiles $outputFiles

    ::ThreeRodBendStep1::SetStatus \
        "INP导出完成，共 $outputCount 个文件。目录：$outputDirectory"
    set exportMessage "INP导出完成\n\n导出目录：\n$outputDirectory"
    if {$outputCount > 0} {
        append exportMessage "\n\n文件："
        foreach outputFile $outputFiles {
            append exportMessage "\n[file tail $outputFile]"
        }
    }
    # 只提交本次已验证的 INP，不能调用会重新建模和导出的 RunAutomatic。
    if {$SubmitJob} {
        if {[catch {
            set batPath [::ThreeRodBend::CreateAbaqusSubmissionBat $outputFiles]
            ::ThreeRodBend::LaunchAbaqusSubmissionBat $batPath
        } submitError]} {
            ::ThreeRodBendStep1::SetStatus "INP导出完成，但提交计算失败：$submitError"
            tk_messageBox -parent $::ThreeRodBendStep1::Window -icon warning \
                -title "INP导出完成，提交计算失败" \
                -message "$exportMessage\n\n提交计算失败：$submitError\n已导出的 INP 文件保留，无需重新建模。"
            return 0
        }
        append exportMessage "\n\n已启动计算提交脚本：\n[file nativename $batPath]\n计算结果请查看 Abaqus 日志。"
        ::ThreeRodBendStep1::SetStatus "INP导出完成，共 $outputCount 个文件，已启动计算提交脚本。目录：$outputDirectory"
    }
    tk_messageBox -parent $::ThreeRodBendStep1::Window -icon info \
        -title "导出 INP" \
        -message $exportMessage
    return 1
}
# ============================================================================
# 模型检查：按向导模块拆分。一个模块一个过程，模块内部再分小项。
# 每个过程只负责「发现问题并返回问题字符串列表」，不碰界面；
# 归类到第 6 步表格由 ::ThreeRodBendStep1::CheckModel 统一完成。
# 这样单个模块可以单独调用、单独测试，新增检查项只需往对应模块里加。
# ============================================================================
namespace eval ::ThreeRodBendCheck {

    # 每根杆：杆组件 / 刚度属性(RIGID_BODY) / 参考点集合(NSET)
    # 命名关系来自 3bar.tcl:1978, 2079, 1904。
    variable RodSpecs {
        {LoadRod    RIGID-LoadRod    REF-LOADROD}
        {SupportRod RIGID-SupportRod REF-SUPPORTROD}
    }

    # 每个输出项：标签 / 输出块 / 勾选变量 / 间隔变量 / 引用的集合
    # 集合名来自 3bar.tcl 的实际引用: Grav_Elements(1575)、MID-PEEQ-set(1281)、REF-LOADROD(1433)。
    variable OutputSpecs {
        {"S/LE/SDEG"                        ALL_ALLPHONECOAT_S {OutputS}        OutputSInterval      Grav_Elements}
        {"U - 位移"                        ALL_NODE_DIS       {OutputU}        OutputUInterval      ""}
        {"PEEQ - 中框塑性应变"              OUT_PEEQ            {OutputMID}      OutputMIDInterval    MID-PEEQ-set}
        {"COHESIVE-损伤"                    OUT_COHESIVE        {OutputCOHESIVE} OutputCOHESIVEInterval ""}
        {"U3/RF3/CF3"                       LoadRod_U_RF        {OutputHistory} OutputHistoryInterval REF-LOADROD}
    }

    # 不属于业务组件、不参与检查的内置/临时/刚体组件
    proc IsSkippedComponent {compName} {
        if {[::ThreeRodBendStep1::IsBuiltInRodComponent $compName]} { return 1 }
        if {[string match "RIGID*" $compName]} { return 1 }
        if {$compName eq "HOURGLASS_CONTROL"} { return 1 }
        # 导出前尚未删除不参与计算的组件；检查时尊重界面中的排除选择。
        if {[info exists ::ThreeRodBendStep1::Step1Tree]} {
            set tree $::ThreeRodBendStep1::Step1Tree
            if {$tree ne "" && [winfo exists $tree]} {
                foreach item [$tree children {}] {
                    set values [$tree item $item -values]
                    if {[lindex $values 0] eq $compName} {
                        return [expr {[lindex $values 1] ne "☑"}]
                    }
                }
            }
        }
        return 0
    }

    # 集合内的实体个数；集合不存在返回 -1。
    # 读写均取自 3bar.tcl 已验证用法：定位用 *createmark sets 1 "$name"(1433)，
    # 读内容用 dataname=ids（写入侧为 ids={nodes ...}(1901)）。
    proc SetEntityCount {setName} {
        return [::ThreeRodBendStep1::SetEntityCount $setName]
    }

    # 读取异常与业务值不匹配分开报告；调用者可按小项 catch 后继续其他检查。
    proc ReadParameter {entity id attr {label ""}} {
        if {$label eq ""} { set label "$entity ID=$id" }
        if {[catch {hm_getvalue $entity id=$id dataname=$attr} value options]} {
            return -options $options "$label 无法读取参数 $attr：$value"
        }
        return $value
    }

    proc ReadEntityIds {entity selector {label ""}} {
        if {$label eq ""} { set label "$entity <$selector>" }
        if {[catch {
            *createmark $entity 1 $selector
            hm_getmark $entity 1
        } ids options]} {
            return -options $options "$label 无法读取实体列表：$ids"
        }
        return $ids
    }

    proc ParameterIssues {entity label id attrValPairs} {
        set issues {}
        foreach {attr val} $attrValPairs {
            if {[catch {ReadParameter $entity $id $attr "$label (ID=$id)"} cur]} {
                lappend issues $cur
            } elseif {![NumericValuesEqual $cur $val]} {
                lappend issues "$label (ID=$id) 参数 $attr 不一致（实际：$cur，预设：$val）"
            }
        }
        return $issues
    }

    # 通用小项：按「属性 -> 预设值」表比对 group 的卡片参数
    proc GroupParamIssues {label gid attrValPairs} {
        return [ParameterIssues groups $label $gid $attrValPairs]
    }

    proc ReadTieComponentPair {gid} {
        # 流程预设为 Component 类型；只信实际引用，不从 Tie/CSurf 名称推断。
        set mode [ReadParameter groups $gid 3062 "Tie ID=$gid"]
        if {$mode ne "1"} {
            error "Tie ID=$gid 参数 3062 不一致（实际：$mode，预设：1 / Component 类型）"
        }
        set pair {}
        set componentIds {}
        foreach attr {masterentityids slaveentityids} {
            set ids [ReadParameter groups $gid $attr "Tie ID=$gid"]
            if {[llength $ids] != 1 || ![string is integer -strict $ids] || $ids <= 0} {
                error "Tie ID=$gid 参数 $attr 引用无效（实际：$ids，预设：一个有效组件 ID）"
            }
            set name [ReadParameter comps $ids name "Tie ID=$gid 的组件 ID=$ids"]
            if {[string trim $name] eq ""} { error "Tie ID=$gid 参数 $attr 引用了无名称的组件 ID=$ids" }
            lappend componentIds $ids
            lappend pair $name
        }
        if {[lindex $componentIds 0] == [lindex $componentIds 1]} {
            error "Tie ID=$gid 主从引用相同组件（ID=[lindex $componentIds 0]），连接无效"
        }
        return $pair
    }

    # HyperMesh 读回的数值可能改变科学计数法格式（例如
    # 1.6e-5 / 1.600000e-05），数值参数不能直接按字符串比较。
    proc NumericValuesEqual {actual expected} {
        set actual [string trim $actual]
        set expected [string trim $expected]
        if {![string is double -strict $actual] ||
            ![string is double -strict $expected]} {
            return [expr {$actual eq $expected}]
        }
        set actualValue [expr {double($actual)}]
        set expectedValue [expr {double($expected)}]
        set tolerance [expr {
            max(1.0e-12, abs($expectedValue) * 1.0e-8)
        }]
        return [expr {
            abs($actualValue - $expectedValue) <= $tolerance
        }]
    }
}

# ---- 模块一：网格 ----
proc ::ThreeRodBendCheck::CheckMesh {{resultsVar ""}} {
    # 页面与最终模型检查共用此入口；结果仅描述网格存在性，不读取单元类型。
    # 可选的逐组件结果供页面更新表格，避免页面再扫描一遍网格。
    if {$resultsVar ne ""} { upvar 1 $resultsVar results }
    set results [dict create]
    set issues {}
    if {[catch {set compIds [::ThreeRodBendCheck::ReadEntityIds comps all]} message]} {
        return [list $message]
    }
    set checkedCount 0
    foreach compId $compIds {
        if {[catch {set compName [::ThreeRodBendCheck::ReadParameter comps $compId name]} message]} {
            lappend issues $message
            continue
        }
        if {[::ThreeRodBendCheck::IsSkippedComponent $compName]} {
            dict set results $compName [list skipped "未参与检查"]
            continue
        }
        incr checkedCount
        if {[catch {
            lassign [::ThreeRodBendStep1::GetMeshElementTypes $compName] hasMesh meshStatus
        } message]} {
            dict set results $compName [list error $message]
            lappend issues $message
        } elseif {!$hasMesh} {
            dict set results $compName [list missing $meshStatus]
            lappend issues "$compName：$meshStatus"
        } else {
            dict set results $compName [list present $meshStatus]
        }
    }
    # 参与列表中的组件若已被模型外部操作删除，也不能因枚举不到而漏检。
    foreach compName [::ThreeRodBendStep1::GetParticipatingComponentNames] {
        if {![dict exists $results $compName] &&
            ![::ThreeRodBendCheck::IsSkippedComponent $compName]} {
            set message "$compName 无法读取组件信息：参与计算的组件不存在或名称读取失败，请刷新组件列表"
            dict set results $compName [list error $message]
            lappend issues $message
        }
    }
    if {$checkedCount == 0 && [llength $issues] == 0} {
        lappend issues "未发现需要检查的参与计算组件。"
    }
    return $issues
}

# ---- 模块二：材料属性 ----
# 仅检查参与计算的业务组件的 SOLIDSECTION 沙漏开关及引用；不涉及三杆或材料物性。
proc ::ThreeRodBendCheck::CheckMaterialHourglass {} {
    set issues {}
    set expectedId ""
    set resolved 0
    foreach compId [::ThreeRodBendCheck::ReadEntityIds comps all] {
        if {[catch {set compName [::ThreeRodBendCheck::ReadParameter comps $compId name]} message]} {
            lappend issues $message
            continue
        }
        if {[::ThreeRodBendCheck::IsSkippedComponent $compName]} { continue }
        if {[catch {
            set propId [::ThreeRodBendCheck::ReadParameter comps $compId propertyid $compName]
            if {![string is integer -strict $propId] || $propId <= 0} {
                error "$compName 参数 propertyid 引用无效：$propId，无法检查沙漏控制"
            }
            set card [::ThreeRodBendCheck::ReadParameter props $propId cardimage "$compName 属性 ID=$propId"]
        } message]} {
            lappend issues $message
            continue
        }
        if {$card ne "SOLIDSECTION"} { continue }
        if {!$resolved} {
            set resolved 1
            if {[catch {set expectedId [::ThreeRodBendCheck::CaseEntityId props HOURGLASS_CONTROL SECTION_CONTROLS]} message]} {
                lappend issues "沙漏控制：$message"
            }
        }
        lappend issues {*}[::ThreeRodBendCheck::ParameterIssues props "$compName 沙漏控制" $propId {838 1}]
        if {[catch {set refId [::ThreeRodBendCheck::ReadParameter props $propId 839 "$compName 沙漏控制"]} message]} {
            lappend issues $message
            continue
        }
        if {![string is integer -strict $refId] || $refId <= 0} {
            lappend issues "$compName 沙漏控制参数 839 引用无效（实际：$refId，预设：HOURGLASS_CONTROL）"
            continue
        }
        if {$expectedId ne "" && $refId ne $expectedId} {
            lappend issues "$compName 沙漏控制参数 839 引用不一致（实际：$refId，预设：$expectedId）"
        }
        lappend issues {*}[::ThreeRodBendCheck::ParameterIssues props "$compName 实际引用的沙漏控制" $refId \
            {name HOURGLASS_CONTROL cardimage SECTION_CONTROLS}]
    }
    return $issues
}

# 普通业务组件仅核对身份和从属关系，不读取材料物理参数。
proc ::ThreeRodBendCheck::CheckMaterialBindings {} {
    set issues {}
    if {[catch {
        set compIds [::ThreeRodBendCheck::ReadEntityIds comps all]
        set mapping [::matManager::readmatdict $::matManager::materialdictepath]
    } message]} { return [list "无法读取材料属性预设/组件列表：$message"] }
    foreach compId $compIds {
        if {[catch {
            set compName [::ThreeRodBendCheck::ReadParameter comps $compId name]
            if {[::ThreeRodBendCheck::IsSkippedComponent $compName]} { continue }
            set propId [::ThreeRodBendCheck::ReadParameter comps $compId propertyid $compName]
            if {$propId eq "" || $propId eq "0"} {
                lappend issues "$compName 未指定材料属性"
                continue
            }
            set matId [::ThreeRodBendCheck::ReadParameter props $propId materialid "$compName 属性 ID=$propId"]
            if {$matId eq "" || $matId eq "0"} {
                lappend issues "$compName 材料属性未绑定材料"
            }
            set info [::matManager::parseCompName $compName]
            # 命名不合格属于第一模块，不在最终检查中重复判定命名。
            if {![dict get $info ok]} { continue }
            lappend issues {*}[::ThreeRodBendCheck::ParameterIssues props "$compName 属性" $propId \
                [list name $compName cardimage [dict get $info section]]]
            set expectedProp [::ThreeRodBendCheck::CaseEntityId props $compName [dict get $info section]]
            if {$propId ne $expectedProp} {
                lappend issues "$compName 参数 propertyid 从属关系不一致（实际：$propId，预设：$expectedProp）"
            }
            if {$matId eq "" || $matId eq "0"} { continue }
            lappend issues {*}[::ThreeRodBendCheck::ParameterIssues mats "$compName 材料" $matId {cardimage ABAQUS_MATERIAL}]
            set actualName [::ThreeRodBendCheck::ReadParameter mats $matId name "$compName 材料"]
            set key [dict get $info matkey]
            if {![dict exists $mapping $key]} {
                lappend issues "$compName 材料简称 $key 不存在于材料映射表中"
            } else {
                set expectedName [dict get $mapping $key]
                if {[::matManager::normalizeMatName $actualName] ne [::matManager::normalizeMatName $expectedName]} {
                    lappend issues "$compName 材料名称不一致（实际：$actualName，预设：$expectedName）"
                }
            }
        } message] == 1} { lappend issues $message }
    }
    return $issues
}

proc ::ThreeRodBendCheck::CheckPreservedMaterialBindings {} {
    set issues {}
    if {[catch {set compIds [::ThreeRodBendCheck::ReadEntityIds comps all]} message]} {
        return [list "无法读取组件列表：$message"]
    }
    foreach compId $compIds {
        if {[catch {
            set compName [::ThreeRodBendCheck::ReadParameter comps $compId name]
            if {[::ThreeRodBendCheck::IsSkippedComponent $compName]} { continue }
            set propId [::ThreeRodBendCheck::ReadParameter comps $compId propertyid $compName]
            if {![string is integer -strict $propId] || $propId <= 0} {
                lappend issues "$compName 未指定材料属性（保留已有材料模式要求组件已绑定属性）"
                continue
            }
            set propCard [string trim [::ThreeRodBendCheck::ReadParameter props $propId cardimage "$compName 属性 ID=$propId"]]
            if {$propCard eq "" || $propCard eq "<None>"} {
                lappend issues "$compName 属性 ID=$propId 缺少有效的 cardimage"
            }
            set matId [::ThreeRodBendCheck::ReadParameter props $propId materialid "$compName 属性 ID=$propId"]
            if {![string is integer -strict $matId] || $matId <= 0} {
                lappend issues "$compName 材料属性 ID=$propId 未绑定材料"
                continue
            }
            lappend issues {*}[::ThreeRodBendCheck::ParameterIssues mats "$compName 材料" $matId {cardimage ABAQUS_MATERIAL}]
        } message] == 1} {
            lappend issues $message
        }
    }
    return $issues
}

# 复用第 3 步的 ::matManager::detectInconsistent，它已经覆盖
# 「材料是否与组件名一致」和「单元类型是否与组件名一致」两件事。
proc ::ThreeRodBendCheck::CheckMaterial {} {
    set issues {}
    if {[catch {set hourglassIssues [::ThreeRodBendCheck::CheckMaterialHourglass]} message]} {
        lappend issues "沙漏控制检查失败：$message"
    } else {
        lappend issues {*}$hourglassIssues
    }
    unset -nocomplain ::ThreeRodBendStep1::IgnoredItemNotes(material)
    set preserveMode [expr {
        [info exists ::ThreeRodBend::PreserveExistingMaterials] &&
        $::ThreeRodBend::PreserveExistingMaterials
    }]
    if {$preserveMode} {
        lappend issues {*}[::ThreeRodBendCheck::CheckPreservedMaterialBindings]
        if {[catch {set unused [::ThreeRodBendStep1::GetUnusedMaterialEntities]} message]} {
            lappend issues "未使用的属性/材料检查失败：$message"
        } else {
            set remaining [::ThreeRodBendStep1::FilterIgnoredUnusedMaterialEntities $unused]
            lappend issues {*}[::ThreeRodBendStep1::UnusedMaterialEntityDetails $remaining]
        }
        return $issues
    }
    lappend issues {*}[::ThreeRodBendCheck::CheckMaterialBindings]
    # 按实体类型、ID 和名称逐项匹配忽略记录，新增问题不能自动放行。
    if {[catch {set unused [::ThreeRodBendStep1::GetUnusedMaterialEntities]} message]} {
        lappend issues "未使用的属性/材料检查失败：$message"
    } else {
        set remaining [::ThreeRodBendStep1::FilterIgnoredUnusedMaterialEntities $unused]
        lappend issues {*}[::ThreeRodBendStep1::UnusedMaterialEntityDetails $remaining]
    }
    # 材料/单元类型与组件名的一致性（复用向导第 3 步的实现）
    if {[llength [info commands ::matManager::detectInconsistent]] > 0} {
        if {[catch {set bad [::ThreeRodBendStep1::DetectMaterialInconsistencies]} message]} {
            lappend issues "材料/单元类型检查失败：$message"
        } else {
            foreach row $bad {
                if {[llength $row] < 5} {
                    lappend issues "材料/单元类型检查返回了不完整的结果：$row"
                    continue
                }
                if {[::ThreeRodBendCheck::IsSkippedComponent [lindex $row 0]]} { continue }
                # 组件名解析不了的行属于第 1 步的命名规则范畵，
                # 不在此复查；此时材料模块也无法判定应有材料，跳过。
                if {[catch {set nmInfo [::matManager::parseCompName [lindex $row 0]]} message]} {
                    lappend issues "[lindex $row 0] 无法读取命名预设：$message"
                    continue
                }
                if {![dict get $nmInfo ok]} { continue }
                lappend issues "[lindex $row 0]：[lindex $row 4]"
            }
        }
    } else {
        lappend issues "材料/单元类型检查函数未加载，无法完成检查。"
    }
    return $issues
}

# ---- 模块四：连接关系 ----
proc ::ThreeRodBendCheck::CheckTieParameters {gid} {
    set issues [::ThreeRodBendCheck::ParameterIssues groups "Tie ID=$gid" $gid \
        {329 2 321 1 322 NO 2744 1 2745 {SURFACE TO SURFACE}}]
    if {[catch {set tolerance [::ThreeRodBendCheck::ReadParameter groups $gid 146 "Tie ID=$gid"]} message]} {
        lappend issues $message
    } elseif {![::AutoTie::IsValidTolerance $tolerance]} {
        lappend issues "Tie ID=$gid 参数 146 容差不一致（实际：$tolerance，要求：有限的非负数）"
    }
    return $issues
}

proc ::ThreeRodBendCheck::CheckGeneralContactParameters {gid} {
    # 1955 才是 *CONTACT INCLUSIONS 的输出开关；仅有 4577=1 不会启用接触域。
    # All Exterior 要求 1956=0，否则模板不会输出 ALL EXTERIOR。
    # 1973 控制 *CONTACT PROPERTY ASSIGNMENT，不能只检查下面的属性引用行。
    set issues [::ThreeRodBendCheck::GroupParamIssues General_CONTACT $gid \
        {name General_CONTACT cardimage General_CONTACT 1955 1 1956 0 4577 1 1973 1}]
    lappend issues {*}[::ThreeRodBendCheck::CheckGeneralContactFriction $gid]
    return $issues
}

proc ::ThreeRodBendCheck::CheckGeneralContactFriction {gid} {
    if {[catch {
        set frictionId [::ThreeRodBendCheck::CaseEntityId groups Friction_001 SURFACE_INTERACTION]
        set count [::ThreeRodBendCheck::ReadParameter groups $gid 1974 General_CONTACT]
        set expectedPairCount 1
        if {[llength [info commands ::ThreeRodBend::GetCohesivePairs]] > 0} {
            set pairs [::ThreeRodBend::GetCohesivePairs]
            if {[llength $pairs] > 0} { set expectedPairCount [llength $pairs] }
        }
        set expectedWithCohesive [expr {1 + $expectedPairCount}]
        if {$count != 1 && $count != $expectedWithCohesive} {
            error "General_CONTACT 参数 1974 不一致（实际：$count，预设：1 或 $expectedWithCohesive）"
        }
        foreach attr {1975 1976 1977} {
            set rows($attr) [::ThreeRodBendCheck::ReadParameter groups $gid $attr General_CONTACT]
            if {[llength $rows($attr)] != $count} { error "General_CONTACT 参数 $attr 行数不一致" }
        }
        set globalCount 0
        foreach master $rows(1975) slave $rows(1976) interaction $rows(1977) {
            if {$master eq "0" && $slave eq "0"} {
                incr globalCount
                if {$interaction ne $frictionId} {
                    error "General_CONTACT 全局摩擦行参数 1977 引用不一致（实际：$interaction，预设：Friction_001 ID=$frictionId）"
                }
            }
        }
        if {$globalCount != 1} { error "General_CONTACT 全局摩擦行数量不一致（实际：$globalCount，预设：1）" }
    } message]} { return [list $message] }
    return {}
}

# 覆盖 COHESIVE、Friction_001、通用接触，以及组件间的 Tie。
proc ::ThreeRodBendCheck::CheckConnections {} {
    set issues {}
    unset -nocomplain ::ThreeRodBendStep1::IgnoredItemNotes(connect)
    set midCohesiveConfigured 0
    set selectedMid [list [string trim $::ThreeRodBendStep1::MetalComponent] \
        [string trim $::ThreeRodBendStep1::PlasticComponent]]
    set ignoreMissingMid [::ThreeRodBendStep1::IsConnectionIssueIgnored cohesive $selectedMid]

    # -- 小项 1：COHESIVE（金属中框与塑胶中框之间的连接属性）
    if {[catch {set ids [::ThreeRodBendCheck::ReadEntityIds groups COHESIVE]} message]} {
        lappend issues $message
    } elseif {[llength $ids] > 0} {
        set gid [lindex $ids 0]
        if {[catch {set cohesiveExpected [::ThreeRodBend::CohesiveExpectedAttributes]} message]} {
            lappend issues "COHESIVE 预设参数无效：$message"
        } else {
            foreach m [::ThreeRodBendCheck::GroupParamIssues COHESIVE $gid $cohesiveExpected] {
                lappend issues $m
            }
        }
    } elseif {!$ignoreMissingMid} {
        lappend issues "未检测到\"COHESIVE\"的连接（金属中框与塑胶中框）连接"
    }

    # -- 小项 2：Friction_001（通用接触的摩擦）
    if {[catch {set ids [::ThreeRodBendCheck::ReadEntityIds groups Friction_001]} message]} {
        lappend issues $message
    } elseif {[llength $ids] > 0} {
        set gid [lindex $ids 0]
        foreach m [::ThreeRodBendCheck::GroupParamIssues Friction_001 $gid \
            {cardimage SURFACE_INTERACTION 64 1 1888 1 91 0 93 0 78 0 95 0 133 1 108 0.1}] {
            lappend issues $m
        }
    } else {
        lappend issues "未检测到\"Friction_001\"的连接"
    }

    # -- 小项 3：通用接触（按 cardimage 找，不依赖组件名）
    set gcCount 0
    set gcId ""
    set tieIds {}
    foreach gid [::ThreeRodBendCheck::ReadEntityIds groups all] {
        if {[catch {set ci [::ThreeRodBendCheck::ReadParameter groups $gid cardimage]} message]} {
            lappend issues $message
            continue
        }
        if {$ci eq "TIE"} { lappend tieIds $gid }
        if {$ci eq "General_CONTACT"} {
            incr gcCount
            set gcId $gid
        }
    }
    if {$gcCount > 1} {
        lappend issues "检测到多个类型为 General_CONTACT 的groups"
    } elseif {$gcCount == 1} {
        lappend issues {*}[::ThreeRodBendCheck::CheckGeneralContactParameters $gcId]
        set expectedPairCount 1
        if {[llength [info commands ::ThreeRodBend::GetCohesivePairs]] > 0} {
            set pairs [::ThreeRodBend::GetCohesivePairs]
            if {[llength $pairs] > 0} { set expectedPairCount [llength $pairs] }
        }
        if {[catch {set rows [::ThreeRodBendStep1::GetMidCohesiveConnectionRows 1]} message]} {
            lappend issues $message
        } elseif {[llength $rows] == $expectedPairCount && $expectedPairCount > 0} {
            set midCohesiveConfigured 1
        } elseif {!$ignoreMissingMid} {
            lappend issues "General_CONTACT 中未正确设置中框的 COHESIVE 连接（已匹配 [llength $rows]/$expectedPairCount 对）"
        }
    } else {
        lappend issues "未检测到 General_CONTACT 通用接触"
    }

    if {$ignoreMissingMid && !$midCohesiveConfigured} {
        lappend ::ThreeRodBendStep1::IgnoredItemNotes(connect) \
            "已忽略金属/塑胶中框缺失 COHESIVE 连接：[join $selectedMid {、}]"
    }

    # -- 小项 6：组件间的 Tie 连接
    # 二次判断：金属/塑胶中框及显式 COHESIVE 配对组件靠 COHESIVE 连接，不要求 Tie；
    # 但 COHESIVE 未建立时仍需提示缺失。
    set tiedComps {}
    set seenTiePairs [dict create]
    foreach gid $tieIds {
        lappend issues {*}[::ThreeRodBendCheck::CheckTieParameters $gid]
        if {[catch {set pair [::ThreeRodBendCheck::ReadTieComponentPair $gid]} message]} {
            lappend issues $message
            continue
        }
        if {[llength $pair] == 2} {
            set key [lsort $pair]
            if {[dict exists $seenTiePairs $key]} {
                lappend issues "Tie ID=$gid 与 ID=[dict get $seenTiePairs $key] 连接重复（[join $pair { / }]，主从互换也视为重复）"
                continue
            }
            dict set seenTiePairs $key $gid
            lappend tiedComps [lindex $pair 0]
            lappend tiedComps [lindex $pair 1]
        }
    }
    # 中框组件：优先取界面指定的金属/塑胶中框及全部 COHESIVE 配对组件；
    # 同时按命名约定 MID-METAL-* / MID-PLASTIC-* 识别，使直接检查已有模型时也能匹配。
    set midFrameComps {}
    foreach roleName [list [string trim $::ThreeRodBendStep1::MetalComponent] \
                           [string trim $::ThreeRodBendStep1::PlasticComponent]] {
        if {$roleName ne "" && [lsearch -exact $midFrameComps $roleName] < 0} { lappend midFrameComps $roleName }
    }
    if {[llength [info commands ::ThreeRodBend::GetCohesiveComponentNames]] > 0} {
        if {![catch {set cohesiveNames [::ThreeRodBend::GetCohesiveComponentNames]}]} {
            foreach roleName $cohesiveNames {
                if {$roleName ne "" && [lsearch -exact $midFrameComps $roleName] < 0} { lappend midFrameComps $roleName }
            }
        }
    }
    if {[llength [info commands ::ThreeRodBend::GetCohesiveComponentNames]] > 0} {
        if {![catch {set cohesiveNames [::ThreeRodBend::GetCohesiveComponentNames]}]} {
            foreach roleName $cohesiveNames {
                if {$roleName ne "" && [lsearch -exact $midFrameComps $roleName] < 0} {
                    lappend midFrameComps $roleName
                }
            }
        }
    }
    set componentNames {}
    if {[catch {set compIds [::ThreeRodBendCheck::ReadEntityIds comps all]} message]} {
        lappend issues $message
        set compIds {}
    }
    foreach compId $compIds {
        if {[catch {set nm [::ThreeRodBendCheck::ReadParameter comps $compId name]} message]} {
            lappend issues $message
            continue
        }
        lappend componentNames $nm
        if {[string match -nocase "MID-METAL-*" $nm] || [string match -nocase "MID-PLASTIC-*" $nm]} {
            lappend midFrameComps $nm
        }
    }
    set preserveMode [expr {
        [info exists ::ThreeRodBend::PreserveExistingMaterials] &&
        $::ThreeRodBend::PreserveExistingMaterials
    }]
    foreach compName $componentNames {
        if {[string first "-M-" $compName] >= 0} { continue }
        if {[::ThreeRodBendCheck::IsSkippedComponent $compName]} { continue }
        if {!$preserveMode && ![regexp {^.+-[A-Za-z]+-[A-Za-z0-9_]+$} $compName]} { continue }
        if {$midCohesiveConfigured && [lsearch -exact $midFrameComps $compName] >= 0} { continue }
        if {$ignoreMissingMid && [lsearch -exact $selectedMid $compName] >= 0} { continue }
        if {[lsearch -exact $tiedComps $compName] < 0} {
            if {[::ThreeRodBendStep1::IsConnectionIssueIgnored tie [list $compName]]} {
                lappend ::ThreeRodBendStep1::IgnoredItemNotes(connect) "$compName 缺失 Tie（已忽略）"
            } else {
                lappend issues "$compName 未检测到 Tie 连接关系"
            }
        }
    }
    return $issues
}

# ---- 模块五：三杆 ----
# 引用字段与节点选择方式均来自 3bar.tcl::RefreshRodCaseSettings。
# 刚体属性引用组件，并非组件的 propertyid；后者仍应是普通实体属性。
proc ::ThreeRodBendCheck::CheckRodReferenceBindings {rodName compId rigidName refName} {
    set issues {}
    set refId ""
    if {[catch {set refId [::ThreeRodBendCheck::CaseEntityId sets $refName NSET]} message]} {
        lappend issues $message
    } elseif {[catch {
        set nodeIds [::ThreeRodBendCheck::ReadParameter sets $refId ids $refName]
    } message]} {
        lappend issues $message
    } elseif {[llength $nodeIds] == 0} {
        lappend issues "$refName (ID=$refId) 参考点集合为空，预设为一个参考节点"
    } elseif {[llength $nodeIds] != 1} {
        lappend issues "$refName (ID=$refId) 参数 ids 数量不一致（实际：[llength $nodeIds]，预设：1）"
    } else {
        # 允许用户在该杆组件内选择任意一个节点，不要求仍为创建时的首节点。
        if {[catch {
            *createmark nodes 1 $rodName
            set rodNodes [hm_getmark nodes 1]
        } message]} {
            lappend issues "$rodName 无法读取参数 组件节点列表：$message"
        } elseif {[lsearch -exact $rodNodes [lindex $nodeIds 0]] < 0} {
            lappend issues "$refName (ID=$refId) 参数 ids 引用不一致：参考节点 [lindex $nodeIds 0] 不属于杆组件 $rodName"
        }
    }
    # 参考集合读取失败时，仍检查刚体类型、引用模式和组件引用。
    if {[catch {set rigidId [::ThreeRodBendCheck::CaseEntityId props $rigidName RIGID_BODY]} message]} {
        lappend issues $message
    } else {
        lappend issues {*}[::ThreeRodBendCheck::ParameterIssues props $rigidName $rigidId \
            [list 3329 2 1523 1 1524 $compId]]
        if {$refId ne ""} {
            lappend issues {*}[::ThreeRodBendCheck::ParameterIssues props $rigidName $rigidId \
                [list 3330 $refId]]
        }
    }
    return $issues
}

# 模型内只允许三杆预设中的刚体属性；不受未使用材料/属性的忽略记录影响。
proc ::ThreeRodBendCheck::CheckRodRigidPropertyScope {} {
    variable RodSpecs
    set allowed {}
    foreach spec $RodSpecs { lappend allowed [lindex $spec 1] }
    set issues {}
    if {[catch {set ids [::ThreeRodBendCheck::ReadEntityIds props all]} message]} {
        return [list $message]
    }
    foreach id $ids {
        if {[catch {set card [::ThreeRodBendCheck::ReadParameter props $id cardimage]} message]} {
            lappend issues $message
            continue
        }
        if {$card ne "RIGID_BODY"} { continue }
        if {[catch {set name [::ThreeRodBendCheck::ReadParameter props $id name]} message]} {
            lappend issues $message
        } elseif {[lsearch -exact $allowed $name] < 0} {
            lappend issues "属性 $name (ID=$id) 为预设范围外的 RIGID_BODY，不允许存在；仅允许：[join $allowed {、}]"
        }
    }
    return $issues
}

# 普通属性/材料只检查预设名称、卡片类型及实际从属关系，不读取材料物性参数。
proc ::ThreeRodBendCheck::CheckRodMaterialBindings {rodName compId} {
    set issues {}
    set expectedProp ""
    set expectedMat ""
    foreach {entity card target} {
        props SOLIDSECTION expectedProp
        mats ABAQUS_MATERIAL expectedMat
    } {
        if {[catch {set $target [::ThreeRodBendCheck::CaseEntityId $entity $rodName $card]} message]} {
            lappend issues "$rodName 普通属性/材料检查：$message"
        }
    }
    if {[catch {set propId [::ThreeRodBendCheck::ReadParameter comps $compId propertyid $rodName]} message]} {
        lappend issues $message
        return $issues
    }
    if {![string is integer -strict $propId] || $propId <= 0} {
        lappend issues "$rodName 参数 propertyid 引用无效（实际：$propId，预设：$rodName 的 SOLIDSECTION 属性）"
        return $issues
    }
    if {$expectedProp ne "" && $propId ne $expectedProp} {
        lappend issues "$rodName 参数 propertyid 从属关系不一致（实际：$propId，预设：$expectedProp）"
    }
    lappend issues {*}[::ThreeRodBendCheck::ParameterIssues props "$rodName 实际绑定的普通属性" $propId \
        [list name $rodName cardimage SOLIDSECTION]]
    if {[catch {set matId [::ThreeRodBendCheck::ReadParameter props $propId materialid "$rodName 属性 ID=$propId"]} message]} {
        lappend issues $message
        return $issues
    }
    if {![string is integer -strict $matId] || $matId <= 0} {
        lappend issues "$rodName 参数 materialid 引用无效（实际：$matId，预设：$rodName 的 ABAQUS_MATERIAL 材料）"
        return $issues
    }
    if {$expectedMat ne "" && $matId ne $expectedMat} {
        lappend issues "$rodName 属性 ID=$propId 参数 materialid 从属关系不一致（实际：$matId，预设：$expectedMat）"
    }
    lappend issues {*}[::ThreeRodBendCheck::ParameterIssues mats "$rodName 实际绑定的材料" $matId \
        [list name $rodName cardimage ABAQUS_MATERIAL]]
    return $issues
}

proc ::ThreeRodBendCheck::CheckRods {} {
    set issues {}
    variable RodSpecs
    if {[catch {set scopeIssues [::ThreeRodBendCheck::CheckRodRigidPropertyScope]} message]} {
        lappend issues "刚体属性范围检查失败：$message"
    } else {
        lappend issues {*}$scopeIssues
    }
    foreach rodSpec $RodSpecs {
        lassign $rodSpec rodName rodRigidProp rodRefSet
        if {[catch {set rodCompIds [::ThreeRodBendCheck::ReadEntityIds components $rodName]} message]} {
            lappend issues $message
            continue
        }
        if {[llength $rodCompIds] > 0} {
            if {[llength $rodCompIds] != 1} {
                lappend issues "杆组件 $rodName 存在多个同名对象，ID：$rodCompIds"
                continue
            }
            set compId [lindex $rodCompIds 0]
            # 绑定关系单独检查；无网格也不能把集合或刚体引用问题跳过。
            if {[catch {
                set bindingIssues [::ThreeRodBendCheck::CheckRodReferenceBindings \
                    $rodName $compId $rodRigidProp $rodRefSet]
            } message]} {
                lappend issues "$rodName 刚体/参考点引用检查失败：$message"
            } else {
                lappend issues {*}$bindingIssues
            }
            if {[catch {
                set materialIssues [::ThreeRodBendCheck::CheckRodMaterialBindings $rodName $compId]
            } message]} {
                lappend issues "$rodName 普通属性/材料从属关系检查失败：$message"
            } else {
                lappend issues {*}$materialIssues
            }
            *createmark elems 1 "by comp" $rodName
            if {[hm_marklength elems 1] == 0} {
                lappend issues "杆组件 $rodName 无单元"
                continue
            }
            set firstElem [lindex [hm_getmark elems 1] 0]
            # config 单独不足以定型：208 可能是 C3D8R(type 7)、C3D8I(type 5) 或
            # SC8R(type 17)，均为 hex8 但 Abaqus 单元不同。建杆用 208 7 即 C3D8R。
            lappend issues {*}[::ThreeRodBendCheck::ParameterIssues elems \
                "杆组件 $rodName 的单元（要求 C3D8R）" $firstElem {config 208 type 7}]
        } else {
            lappend issues "杆组件 $rodName 不存在"
        }
    }
    return $issues
}

# ---- 工况设置小项：质量缩放 ----
proc ::ThreeRodBendCheck::CheckMassScale {} {
    set issues {}
    set massIds {}
    set massNames {}
    set namedIds {}
    # 遍历所有 groups，以 cardimage 检测重复，不能只查询 Mass_Scale 名称。
    *createmark groups 1 all
    foreach gid [hm_getmark groups 1] {
        if {[catch {
            set name [hm_getvalue groups id=$gid dataname=name]
            set card [hm_getvalue groups id=$gid dataname=cardimage]
        } message]} {
            lappend issues "无法读取 group ID=$gid 的名称或类型：$message"
            continue
        }
        if {$name eq "Mass_Scale"} {
            lappend namedIds $gid
            if {$card ne "VARIABLE_MASS_SCALING"} {
                lappend issues "Mass_Scale (ID=$gid) 的 cardimage 不是 VARIABLE_MASS_SCALING"
            }
        }
        if {$card eq "VARIABLE_MASS_SCALING"} {
            lappend massIds $gid
            lappend massNames "$name (ID=$gid)"
        }
    }
    if {[llength $massIds] == 0} {
        lappend issues "未检测到 VARIABLE_MASS_SCALING 类型的质量缩放"
    } elseif {[llength $massIds] > 1} {
        lappend issues "存在 [llength $massIds] 个 VARIABLE_MASS_SCALING 类型的质量缩放，只允许一个：[join $massNames {、}]"
    }
    if {[llength $namedIds] == 0} {
        lappend issues "未找到名称为 Mass_Scale 的质量缩放"
    } elseif {[llength $namedIds] > 1} {
        lappend issues "存在多个名为 Mass_Scale 的 group，ID：[join $namedIds {、}]"
    }
    set frequency 1
    if {[info exists ::ThreeRodBend::MassFrequence]} {
        set frequency $::ThreeRodBend::MassFrequence
    }
    set expected [list 3078 1 3082 1 3083 1 3084 2 \
        3079 $::ThreeRodBendStep1::MassScale 3085 $frequency]
    foreach gid $massIds label $massNames {
        foreach {attr value} $expected {
            if {[catch {set actual [hm_getvalue groups id=$gid dataname=$attr]} message]} {
                lappend issues "$label 无法读取参数 $attr：$message"
            } elseif {![::ThreeRodBendCheck::NumericValuesEqual $actual $value]} {
                lappend issues "$label 参数 $attr 与预设值不一致（实际：$actual，预设：$value）"
            }
        }
    }
    return $issues
}

# ---- 模块五：工况设置 ----
# 以下小项只读取工况，不创建/刷新对象，也不检查接触、杆几何或输出。
# 参数依据 3bar.tcl 的 RefreshCaseCurve / RefreshSupportConstraint /
# RefreshLoadCollector / Createloadstep；修改写入预设时须同步这些检查。
proc ::ThreeRodBendCheck::CaseEntityId {entity name {card "__unchecked__"}} {
    set ids [::ThreeRodBendCheck::ReadEntityIds $entity $name]
    if {[llength $ids] == 0} { error "未找到 $name ($entity)" }
    if {[llength $ids] != 1} { error "$name ($entity) 存在多个同名对象，ID：$ids" }
    set id [lindex $ids 0]
    if {$card ne "__unchecked__"} {
        set actual [::ThreeRodBendCheck::ReadParameter $entity $id cardimage $name]
        if {$card eq "" && $actual eq "<None>"} { set actual "" }
        if {$actual ne $card} {
            error "$name (ID=$id) 参数 cardimage 不一致（实际：$actual，预设：$card）"
        }
    }
    return $id
}

# 数组逐项比较，不能按字符串比较，也不能把重复的集合引用去重。
# unordered 仅用于载荷步实体列表；absolute 仅用于正反向加载幅值。
proc ::ThreeRodBendCheck::CaseListParameterIssues {entity label id attr expected {unordered 0} {absolute 0}} {
    if {[catch {set actual [::ThreeRodBendCheck::ReadParameter $entity $id $attr $label]} message]} {
        return [list $message]
    }
    set values $actual
    if {$unordered} {
        set values [lsort $values]
        set expected [lsort $expected]
    }
    set equal [expr {[llength $values] == [llength $expected]}]
    if {$equal} {
        foreach value $values target $expected {
            if {$absolute && [string is double -strict $value]} { set value [expr {abs(double($value))}] }
            if {![::ThreeRodBendCheck::NumericValuesEqual $value $target]} { set equal 0; break }
        }
    }
    if {!$equal} {
        set note ""
        if {$absolute} { set note "，加载幅值按绝对值核对，允许 FRONT/BACK 的正负号" }
        return [list "$label (ID=$id) 参数 $attr 不一致（实际：$actual，预设：$expected$note）"]
    }
    return {}
}

proc ::ThreeRodBendCheck::CheckCaseCurve {} {
    set id [::ThreeRodBendCheck::CaseEntityId curves load_curve]
    set issues [::ThreeRodBendCheck::ParameterIssues curves load_curve $id \
        {markertype 1 4421 1 4429 1}]
    # Altair 2020 自带 HMCurveEditor.tcl 使用此接口，返回 {{x y} ...}。
    if {[catch {set points [hm_curve_getpointcords $id]} message]} {
        lappend issues "load_curve (ID=$id) 无法读取参数 曲线点：$message"
    } else {
        set expected [list [list 0 0] [list $::ThreeRodBendStep1::CalculationTime 1]]
        set equal [expr {[llength $points] == 2}]
        if {$equal} {
            foreach point $points target $expected {
                if {[llength $point] != 2} { set equal 0; break }
                foreach value $point preset $target {
                    if {![::ThreeRodBendCheck::NumericValuesEqual $value $preset]} { set equal 0 }
                }
            }
        }
        if {!$equal} {
            lappend issues "load_curve (ID=$id) 参数 曲线点不一致（实际：$points，预设：$expected）"
        }
    }
    return $issues
}

proc ::ThreeRodBendCheck::CheckCaseSupportConstraint {} {
    set id [::ThreeRodBendCheck::CaseEntityId loadcols BC_SupportRod HISTORY]
    set refId [::ThreeRodBendCheck::CaseEntityId sets REF-SUPPORTROD NSET]
    set issues [::ThreeRodBendCheck::ParameterIssues loadcols BC_SupportRod $id \
        {1626 1 1639 1 1640 1}]
    foreach {attr expected} [list 1641 [list $refId] 1642 {1} 1643 {6} 1644 {0}] {
        lappend issues {*}[::ThreeRodBendCheck::CaseListParameterIssues loadcols BC_SupportRod $id $attr $expected]
    }
    return $issues
}

proc ::ThreeRodBendCheck::CheckCaseLoadCollector {} {
    set id [::ThreeRodBendCheck::CaseEntityId loadcols Load HISTORY]
    set curveId [::ThreeRodBendCheck::CaseEntityId curves load_curve]
    set refId [::ThreeRodBendCheck::CaseEntityId sets REF-LOADROD NSET]
    set value $::ThreeRodBendStep1::LoadValue
    set refs [list $refId $refId $refId]
    if {$::ThreeRodBendStep1::LoadType eq "加载位移"} {
        set params [list 1645 1 1626 1 1699 0 1679 1 1680 $curveId 1640 3]
        set arrays [list 1641 $refs 1642 {1 3 4} 1643 {2 3 6}]
        set magnitudeAttr 1644
        set magnitudes [list 0 $value 0]
    } elseif {$::ThreeRodBendStep1::LoadType eq "加载力"} {
        set params [list 1645 1 1626 0 1679 0 1699 1 1704 1 1705 $curveId 1720 1 1721 3]
        set arrays [list 1722 $refs 1723 {3 1 2}]
        set magnitudeAttr 1724
        set magnitudes [list $value 0 0]
    } else {
        error "加载类型预设无效：$::ThreeRodBendStep1::LoadType"
    }
    set issues [::ThreeRodBendCheck::ParameterIssues loadcols Load $id $params]
    foreach {attr expected} $arrays {
        lappend issues {*}[::ThreeRodBendCheck::CaseListParameterIssues loadcols Load $id $attr $expected]
    }
    # 向导建立/更新采用 FRONT；导出会切换 FRONT/BACK。此处检查幅值而非强制负号，
    # 避免合法 BACK 工况在再次检查/导出时误报；此处不新增方向与杆位置关系检查。
    lappend issues {*}[::ThreeRodBendCheck::CaseListParameterIssues loadcols Load $id $magnitudeAttr $magnitudes 0 1]
    return $issues
}

proc ::ThreeRodBendCheck::CheckCaseLoadStep {} {
    set id [::ThreeRodBendCheck::CaseEntityId loadsteps ThreeRodLoad ""]
    set issues [::ThreeRodBendCheck::ParameterIssues loadsteps ThreeRodLoad $id [list \
        445 1 208 1 195 1 214 1 2287 YES 4430 1 4431 0.06 4432 1.2 \
        1883 1 1884 3 2891 1 1891 $::ThreeRodBendStep1::CalculationTime]]
    # 每类引用独立读取；一类缺失不能跳过其余引用检查。接触/输出引用不属于此小项。
    foreach {attr specs} {
        groups_ids {{groups Mass_Scale VARIABLE_MASS_SCALING}}
        ids {{loadcols BC_SupportRod HISTORY} {loadcols Load HISTORY}}
        2892 {{sets REF-LOADROD NSET}}
    } {
        if {[catch {
            set expected {}
            foreach spec $specs { lappend expected [::ThreeRodBendCheck::CaseEntityId {*}$spec] }
        } message]} {
            lappend issues "ThreeRodLoad 参数 $attr 引用检查失败：$message"
        } else {
            lappend issues {*}[::ThreeRodBendCheck::CaseListParameterIssues loadsteps ThreeRodLoad $id $attr $expected 1]
        }
    }
    return $issues
}

proc ::ThreeRodBendCheck::CheckLoadCase {} {
    set issues {}
    foreach {label checkProc} {
        质量缩放 CheckMassScale
        加载曲线 CheckCaseCurve
        支撑杆约束 CheckCaseSupportConstraint
        加载设置 CheckCaseLoadCollector
        载荷步 CheckCaseLoadStep
    } {
        if {[catch {set found [::ThreeRodBendCheck::$checkProc]} message]} {
            lappend issues "$label 检查失败：$message"
        } else {
            foreach issue $found { lappend issues "$label：$issue" }
        }
    }
    return $issues
}

# ---- 模块七：输出 ----
# 与 3bar.tcl 的五个输出创建函数一致；不改变输出变量或输出生成逻辑。
proc ::ThreeRodBendCheck::OutputParameterPreset {name} {
    switch -- $name {
        ALL_ALLPHONECOAT_S {
            return [list {1565 FIELD 5563 1 1591 1 1592 1 2544 2 1601 3} 1602 {S LE SDEG STATUS} 2545 ELSET]
        }
        OUT_PEEQ {
            return [list {1565 FIELD 5563 1 1591 1 1592 1 2544 2 1601 1} 1602 {PEEQ} 2545 ELSET]
        }
        ALL_NODE_DIS {
            return [list {1565 FIELD 5563 1 1582 1 1583 0 1589 1} 1590 {U} "" ""]
        }
        LoadRod_U_RF {
            return [list {1565 HISTORY 5563 1 1582 1 1583 1 2528 1 1589 3} 1590 {U3 RF3 CF3} 2529 NSET]
        }
        OUT_COHESIVE {
            return [list {1565 FIELD 1603 1 1614 1 1616 2} 1617 {CSTRESS CSDMG} "" ""]
        }
        default { error "未定义输出块 $name 的检查预设" }
    }
}

proc ::ThreeRodBendCheck::CheckOutputVariables {id name attr expected} {
    if {[catch {set actual [::ThreeRodBendCheck::ReadParameter outputblocks $id $attr $name]} message]} {
        return [list $message]
    }
    # 创建函数将 SDEG,STATUS 写在同一行；逗号和空白均为变量分隔符，顺序不影响含义。
    set variables [regexp -all -inline {[^,\s]+} [join $actual " "]]
    if {[lsort $variables] ne [lsort $expected]} {
        return [list "$name (ID=$id) 参数 $attr 输出变量不一致（实际：$actual，预设：[join $expected {, }]）"]
    }
    return {}
}

proc ::ThreeRodBendCheck::CheckOutputSetReference {id name attr setName card} {
    set issues {}
    set expectedId ""
    if {[catch {set expectedId [::ThreeRodBendCheck::CaseEntityId sets $setName $card]} message]} {
        lappend issues "输出 $name：预设集合检查失败：$message"
    }
    if {[catch {set actualIds [::ThreeRodBendCheck::ReadParameter outputblocks $id $attr $name]} message]} {
        lappend issues $message
        return $issues
    }
    if {[llength $actualIds] != 1 || ($expectedId ne "" && $actualIds ne [list $expectedId])} {
        lappend issues "$name (ID=$id) 参数 $attr 集合引用不一致（实际 ID：$actualIds，预设：$setName ID=$expectedId）"
    }
    # 检查输出块真正引用的集合，而不是只检查同名预设集合。
    foreach setId [lsort -unique $actualIds] {
        if {![string is integer -strict $setId] || $setId <= 0} {
            lappend issues "$name 参数 $attr 引用了无效的集合 ID=$setId"
            continue
        }
        lappend issues {*}[::ThreeRodBendCheck::ParameterIssues sets \
            "$name 实际引用的集合" $setId [list cardimage $card]]
        if {[catch {set ids [::ThreeRodBendCheck::ReadParameter sets $setId ids "$name 实际引用的集合 ID=$setId"]} message]} {
            lappend issues $message
        } elseif {[llength $ids] == 0} {
            lappend issues "输出 $name：实际引用的集合 ID=$setId 为空"
        }
    }
    return $issues
}

proc ::ThreeRodBendCheck::CheckOutputBlock {id name interval setName} {
    ::ThreeRodBendCheck::CaseEntityId outputblocks $name ""
    lassign [::ThreeRodBendCheck::OutputParameterPreset $name] params varAttr variables setAttr setCard
    # activesuppressed / outputsuppressed 来自 HyperMesh 2020 outputblocks 官方数据项。
    set issues [::ThreeRodBendCheck::ParameterIssues outputblocks $name $id \
        [concat {1564 1 1576 1 activesuppressed 0 outputsuppressed 0} [list 1577 $interval] $params]]
    lappend issues {*}[::ThreeRodBendCheck::CheckOutputVariables $id $name $varAttr $variables]
    if {$setAttr ne ""} {
        lappend issues {*}[::ThreeRodBendCheck::CheckOutputSetReference $id $name $setAttr $setName $setCard]
    }
    return $issues
}

proc ::ThreeRodBendCheck::CheckOutputs {} {
    set issues {}
    variable OutputSpecs
    set enabledBlocks {}
    foreach spec $OutputSpecs {
        lassign $spec obLabel obName obFlags obIntervalVar obSetName
        set obEnabled 0
        foreach flagName $obFlags {
            if {[set ::ThreeRodBendStep1::$flagName]} { set obEnabled 1 }
        }
        if {[catch {set obIds [::ThreeRodBendCheck::ReadEntityIds outputblocks $obName]} message]} {
            lappend issues $message
            continue
        }
        if {!$obEnabled} {
            # 关闭项仅允许因其他载荷步正在引用而保留，且不得再挂到 ThreeRodLoad。
            if {[llength $obIds] > 0} {
                if {[catch {
                    set stepId [::ThreeRodBendCheck::CaseEntityId loadsteps ThreeRodLoad ""]
                    set linkedIds [::ThreeRodBendCheck::ReadParameter loadsteps $stepId ob_ids ThreeRodLoad]
                    set otherIds [::ThreeRodBendStep1::ReadOtherStepOutputIds $stepId]
                } message]} {
                    lappend issues "输出 $obLabel：无法检查关闭项的载荷步引用：$message"
                } else {
                    foreach id $obIds {
                        if {[lsearch -exact $linkedIds $id] >= 0 || [lsearch -exact $otherIds $id] < 0} {
                            lappend issues "输出 $obLabel：界面已关闭，但预设输出块 $obName 仍绑定本工况或未被其他载荷步使用（ID：$id），请更新工况。"
                        }
                    }
                }
            }
            continue
        }
        if {[llength $obIds] == 0} {
            lappend issues "输出 $obLabel：未找到输出块 $obName"
            continue
        }
        if {[llength $obIds] != 1} {
            lappend issues "输出 $obLabel：存在多个同名输出块 $obName（ID：$obIds）"
            continue
        }
        set id [lindex $obIds 0]
        lappend enabledBlocks [list $id $obName]
        if {[catch {
            set found [::ThreeRodBendCheck::CheckOutputBlock $id $obName \
                [string trim [set ::ThreeRodBendStep1::$obIntervalVar]] $obSetName]
        } message]} {
            lappend issues "输出 $obLabel 检查失败：$message"
        } else {
            lappend issues {*}$found
        }
    }
    if {[llength $enabledBlocks] > 0} {
        # ob_ids 为官方 loadsteps 数据项；只检查插件启用项的绑定，不排斥其他脚本的输出。
        if {[catch {
            set stepId [::ThreeRodBendCheck::CaseEntityId loadsteps ThreeRodLoad ""]
            set linkedIds [::ThreeRodBendCheck::ReadParameter loadsteps $stepId ob_ids ThreeRodLoad]
        } message]} {
            lappend issues "输出与载荷步的引用检查失败：$message"
        } else {
            foreach block $enabledBlocks {
                lassign $block id name
                set count [llength [lsearch -all -exact $linkedIds $id]]
                if {$count != 1} {
                    lappend issues "ThreeRodLoad 参数 ob_ids 引用不一致：输出 $name (ID=$id) 被引用 $count 次，预设为 1 次"
                }
            }
        }
    }
    return $issues
}

# ---- 模块八：导出模板 ----
proc ::ThreeRodBendCheck::CheckExport {} {
    set issues {}
    if {[catch {::ThreeRodBendStep1::SelectedExportDirections} message]} {
        lappend issues $message
    }
    set scriptDir $::ThreeRodBendStep1::ScriptDir
    set iniPath [file join $scriptDir "hypermesh.ini"]
    if {![file isfile $iniPath]} {
        lappend issues "未找到 Abaqus 导出模板配置文件：$iniPath"
        return $issues
    }
    set tplPath ""
    if {[catch {set tplPath [::ThreeRodBend::ReadPathConfigFile $iniPath]}]} {
        if {[catch {
            set fh [open $iniPath r]
            set tplPath [string trim [read $fh]]
            close $fh
        }]} {
            lappend issues "无法读取导出模板配置：$iniPath"
            return $issues
        }
    }
    if {$tplPath eq ""} {
        lappend issues "导出模板配置为空：$iniPath"
        return $issues
    }
    if {![file exists $tplPath]} {
        lappend issues "导出模板路径不存在：$tplPath"
    }
    return $issues
}

proc ::ThreeRodBendStep1::CheckModel {{showSuccess 1}} {
    variable Window
    variable StepComplete
    variable StepWarning

    # 每次从未通过状态开始；前置加载失败也不能残留上次的检查结果。
    set ::ThreeRodBendStep1::ModelIssues {}
    array unset ::ThreeRodBendStep1::ItemIssues
    array unset ::ThreeRodBendStep1::IgnoredItemNotes
    set ::ThreeRodBendStep1::ModelChecked 0
    set ::ThreeRodBendStep1::EvaluatedItems {}
    set StepComplete(6) 0
    set StepWarning(6) 1
    ::ThreeRodBendStep1::RefreshCheckTable
    ::ThreeRodBendStep1::RefreshNavigation
    if {[llength [info commands hm_getmark]] == 0} {
        ::ThreeRodBendStep1::SetStatus "未连接 HyperMesh，无法执行模型检查。"
        tk_messageBox -parent $Window -icon warning -title "模型检查" \
            -message "未连接 HyperMesh，无法执行模型检查。"
        return 0
    }
    # Tie 解析、三杆预设值、单元类型对照表分别在三个脚本里，按需加载。
    foreach loader {EnsureTieModuleLoaded EnsureThreeBarModuleLoaded EnsureMaterialModuleLoaded} {
        if {[catch {::ThreeRodBendStep1::$loader} err]} {
            ::ThreeRodBendStep1::SetStatus $err
            tk_messageBox -parent $Window -icon error -title "模型检查" \
                -message "无法加载检查模块：$err"
            return 0
        }
    }

    set ::ThreeRodBendStep1::ModelChecked 1
    # 本轮真正执行过的检查项。comp 尚未实现，不得显示通过，
    # 避免把"没检查"显示成"检查通过"。
    # 只覆盖第 2～6 步。第 1 步（组件识别与命名）由第 1 步自己负责，不在此复查。

    # 模块清单：表格项 -> 检查过程。新增模块在这里加一行即可。
    set modules {
        {mesh     ::ThreeRodBendCheck::CheckMesh}
        {material ::ThreeRodBendCheck::CheckMaterial}
        {connect  ::ThreeRodBendCheck::CheckConnections}
        {rod      ::ThreeRodBendCheck::CheckRods}
        {load     ::ThreeRodBendCheck::CheckLoadCase}
        {output   ::ThreeRodBendCheck::CheckOutputs}
        {template ::ThreeRodBendCheck::CheckExport}
    }
    foreach mod $modules {
        lassign $mod itemKey procName
        lappend ::ThreeRodBendStep1::EvaluatedItems $itemKey
        if {[catch {$procName} msgs]} {
            # 单个模块出错不应中断其余模块，记下来继续
            ::ThreeRodBendStep1::RecordIssue $itemKey "该模块检查执行失败：$msgs"
            continue
        }
        foreach m $msgs {
            ::ThreeRodBendStep1::RecordIssue $itemKey $m
        }
    }

    # 先刷新表格，让每一项都返回具体结果，再弹总的问题汇总。
    ::ThreeRodBendStep1::RefreshCheckTable
    # 只更新本轮检查覆盖的步骤，不替第一步的命名检查放行。
    foreach {step keys} {2 mesh 3 material 4 connect 5 {rod load output}} {
        set passed 1
        foreach key $keys {
            if {[info exists ::ThreeRodBendStep1::ItemIssues($key)]} { set passed 0 }
        }
        set StepComplete($step) $passed
        set StepWarning($step) [expr {!$passed}]
    }
    ::ThreeRodBendStep1::RefreshNavigation
    if {[llength $::ThreeRodBendStep1::ModelIssues] > 0} {
        set msg ""
        foreach item $::ThreeRodBendStep1::ModelIssues {
            append msg "$item\n"
        }
        tk_messageBox -parent $Window -icon warning -title "模型检查" -message $msg
        ::ThreeRodBendStep1::SetStatus "模型检查未通过，禁止导出 INP。"
        return 0
    }

    set StepComplete(6) 1
    set StepWarning(6) 0
    ::ThreeRodBendStep1::RefreshNavigation
    ::ThreeRodBendStep1::SetStatus "模型检查通过，可以导出 INP。"
    if {$showSuccess} {
        tk_messageBox -parent $Window -icon info -title "模型检查" -message "模型检查通过，各步骤设置完整，可直接导出。"
    }
    return 1
}

# 返回指定 set 内的实体个数；集合不存在时返回 -1。
# 写法均取自 3bar.tcl 已验证的用法：
#   定位 set -> *createmark sets 1 "$name" + hm_getmark sets 1（3bar.tcl:1433）
#   读内容   -> hm_getvalue sets id=$id dataname=ids（写入侧为 ids={nodes ...}，3bar.tcl:1901）
# 注意不能用 *createmark sets 2 $id 再 hm_marklength：那个 mark 装的是 set 实体本身，
# 长度恒为 1（HyperMesh 2020 实测），空与否都判不出来。
proc ::ThreeRodBendStep1::SetEntityCount {setName} {
    set setIds [::ThreeRodBendCheck::ReadEntityIds sets $setName]
    if {[llength $setIds] == 0} {
        return -1
    }
    set ents [::ThreeRodBendCheck::ReadParameter sets [lindex $setIds 0] ids $setName]
    return [llength [string trim $ents]]
}

# 检查项清单：键 -> 标题 / 说明。第 6 步表格与各检查模块共用这份数据。
# 注：comp 一项目前尚未实现对应检查，不会被置为"通过"，保留"待检查"，避免说假话。
proc ::ThreeRodBendStep1::CheckItemTitle {key} {
    dict get $::ThreeRodBendStep1::CheckItemInfo $key title
}

proc ::ThreeRodBendStep1::CheckItemNote {key} {
    dict get $::ThreeRodBendStep1::CheckItemInfo $key note
}

proc ::ThreeRodBendStep1::CheckItemRow {key} {
    return [list [::ThreeRodBendStep1::CheckItemTitle $key] "! 待检查" \
        [::ThreeRodBendStep1::CheckItemNote $key]]
}

# 记录一条问题：同时进入总列表和该检查项的列表，供表格按项展示。
proc ::ThreeRodBendStep1::RecordIssue {key message} {
    lappend ::ThreeRodBendStep1::ModelIssues $message
    if {![info exists ::ThreeRodBendStep1::ItemIssues($key)]} {
        set ::ThreeRodBendStep1::ItemIssues($key) {}
    }
    lappend ::ThreeRodBendStep1::ItemIssues($key) $message
}

# 按每个检查项的实际结果刷新第 6 步表格。
proc ::ThreeRodBendStep1::RefreshCheckTable {} {
    variable Step8Tree
    if {$Step8Tree eq "" || ![winfo exists $Step8Tree]} { return }
    set items [$Step8Tree children {}]
    set idx 0
    foreach key $::ThreeRodBendStep1::CheckItemKeys {
        if {$idx >= [llength $items]} { break }
        set item [lindex $items $idx]
        incr idx
        set title [::ThreeRodBendStep1::CheckItemTitle $key]
        set note  [::ThreeRodBendStep1::CheckItemNote $key]
        if {[info exists ::ThreeRodBendStep1::ItemIssues($key)]} {
            set msgs $::ThreeRodBendStep1::ItemIssues($key)
            set detail [lindex $msgs 0]
            if {[llength $msgs] > 1} {
                append detail "（共 [llength $msgs] 项）"
            }
            $Step8Tree item $item -values [list $title "✗ 未通过" $detail]
        } elseif {$::ThreeRodBendStep1::ModelChecked &&
                  [lsearch -exact $::ThreeRodBendStep1::EvaluatedItems $key] >= 0} {
            if {[info exists ::ThreeRodBendStep1::IgnoredItemNotes($key)] &&
                [llength $::ThreeRodBendStep1::IgnoredItemNotes($key)] > 0} {
                $Step8Tree item $item -values [list $title "✓ 通过（有忽略项）" \
                    [join $::ThreeRodBendStep1::IgnoredItemNotes($key) {；}]]
            } else {
                $Step8Tree item $item -values [list $title "✓ 通过" $note]
            }
        } else {
            $Step8Tree item $item -values [list $title "! 待检查" $note]
        }
    }
}

proc ::ThreeRodBendStep1::OnWizardFocus {widget} {
    variable Window
    variable CurrentStep
    variable NativeOperationDepth
    if {$widget eq $Window && $CurrentStep == 4 && $NativeOperationDepth == 0} {
        ::ThreeRodBendStep1::RefreshConnectionList
    }
}

proc ::ThreeRodBendStep1::ShowStep {step} {
    variable Window
    variable CurrentStep
    variable StepCount
    variable StepTitles
    variable StepDescriptions
    variable StepFrames

    if {$step < 1 || $step > $StepCount} { return }
    set CurrentStep $step
    foreach index [array names StepFrames] {
        if {[winfo exists $StepFrames($index)]} {
            grid remove $StepFrames($index)
        }
    }
    if {![info exists StepFrames($step)] ||
        ![winfo exists $StepFrames($step)]} {
        return
    }
    grid $StepFrames($step) -row 0 -column 0 -sticky nsew
    set ::ThreeRodBendStep1::StatusText "当前步骤：$StepTitles($step)"
    if {$step == 3} {
        if {![::ThreeRodBendStep1::RefreshMaterialPropertyList]} {
            ::ThreeRodBendStep1::RefreshNavigation
            return 0
        }
    }
    if {$step == 4} {
        if {![::ThreeRodBendStep1::RefreshConnectionList]} {
            ::ThreeRodBendStep1::RefreshNavigation
            return 0
        }
    }
    ::ThreeRodBendStep1::RefreshNavigation
    return 1
}

proc ::ThreeRodBendStep1::IsBuiltInRodComponent {name} {
    set normalizedName [string tolower [string trim $name]]
    return [expr {[lsearch -exact {
        loadrod supportrod support1 support2 temprod
    } $normalizedName] >= 0}]
}

proc ::ThreeRodBendStep1::ParseComponentName {name} {
    if {[regexp {^.+-([A-Za-z0-9_]+)-([A-Za-z0-9_]+)$} $name -> meshShort materialShort]} {
        return [list 1 $meshShort $materialShort]
    }
    return [list 0 "—" "—"]
}

proc ::ThreeRodBendStep1::GetDefaultMeshMethodForComponent {componentName} {
    lassign [::ThreeRodBendStep1::ParseComponentName $componentName] valid meshShort materialShort
    if {$valid && [string equal -nocase $meshShort "R"]} {
        return "FPC网格划分"
    }
    if {$valid && [string equal -nocase $meshShort "TM"]} {
        return "复杂四面体"
    }
    return "复杂四面体"
}

proc ::ThreeRodBendStep1::GetComponentRows {} {
    set names {}
    set hyperMeshAvailable [expr {
        [llength [info commands hm_getmark]] > 0 &&
        [llength [info commands hm_getvalue]] > 0
    }]
    if {$hyperMeshAvailable} {
        if {[catch {
            *createmark comps 1 all
            set componentIds [hm_getmark comps 1]
            foreach componentId $componentIds {
                set componentName [string trim [hm_getvalue comps id=$componentId dataname=name]]
                if {$componentName ne ""} {
                    lappend names $componentName
                }
            }
        } message options]} {
            return -options $options "读取当前模型组件失败：$message"
        }
    } else {
        set names {
            MID-METAL-TM-AL6013
            MID-PLASTIC-TM-PBT40G
            BATTERY-COVER-TM-PCABS
            CAMERA-HOLDER-TM-SUS304
        }
    }

    set rows {}
    foreach componentName [lsort -dictionary -unique $names] {
        if {[::ThreeRodBendStep1::IsBuiltInRodComponent $componentName]} {
            continue
        }
        lassign [::ThreeRodBendStep1::ParseComponentName $componentName] valid meshShort materialShort
        lappend rows [list $componentName "☑" $meshShort $materialShort "待检查"]
    }
    return $rows
}

proc ::ThreeRodBendStep1::RefreshComponentList {} {
    variable Window
    variable Step1Tree
    variable StepComplete
    variable StepWarning
    if {$Step1Tree eq "" || ![winfo exists $Step1Tree]} {
        return
    }

    set previousParticipation {}
    foreach item [$Step1Tree children {}] {
        set values [$Step1Tree item $item -values]
        dict set previousParticipation [lindex $values 0] [lindex $values 1]
    }

    if {[catch {set componentRows [::ThreeRodBendStep1::GetComponentRows]} message]} {
        set StepComplete(1) 0
        ::ThreeRodBendStep1::SetStatus $message
        ::ThreeRodBendStep1::RefreshNavigation
        return
    }

    $Step1Tree delete [$Step1Tree children {}]
    foreach row $componentRows {
        set componentName [lindex $row 0]
        if {[dict exists $previousParticipation $componentName]} {
            lset row 1 [dict get $previousParticipation $componentName]
        }
        $Step1Tree insert {} end -values $row
    }
    set StepComplete(1) 0
    set StepWarning(1) 0
    ::ThreeRodBendStep1::RefreshDependentComponentTables
    if {[winfo exists $Window.footer]} {
        ::ThreeRodBendStep1::RefreshNavigation
    }
    ::ThreeRodBendStep1::SetStatus "已刷新组件列表，请检查组件命名。"
}

proc ::ThreeRodBendStep1::CheckComponentNames {} {
    variable Step1Tree
    variable StepComplete
    variable StepWarning
    variable ComponentCheckFailureMessage
    set ComponentCheckFailureMessage ""
    set StepComplete(1) 0
    set StepWarning(1) 1
    ::ThreeRodBendStep1::RefreshNavigation
    if {$Step1Tree eq "" || ![winfo exists $Step1Tree]} {
        set ComponentCheckFailureMessage "组件表格尚未创建，无法执行组件名称检查。"
        ::ThreeRodBendStep1::SetStatus "组件表格尚未创建。"
        return 0
    }

    # 与材料模块共用网格简称库及厚度写法，避免两处规则不一致。
    if {[catch {::ThreeRodBendStep1::EnsureMaterialModuleLoaded} message]} {
        set StepComplete(1) 0
        set StepWarning(1) 1
        set ComponentCheckFailureMessage "无法检查网格简称库：$message"
        ::ThreeRodBendStep1::SetStatus "无法检查网格简称库：$message"
        ::ThreeRodBendStep1::RefreshNavigation
        return 0
    }

    set invalidNames {}
    set invalidItems {}
    set invalidDetails {}
    set checkableCount 0
    foreach item [$Step1Tree children {}] {
        set values [$Step1Tree item $item -values]
        set componentName [string trim [lindex $values 0]]
        if {[::ThreeRodBendStep1::IsBuiltInRodComponent $componentName]} {
            continue
        }
        incr checkableCount
        lassign [::ThreeRodBendStep1::ParseComponentName $componentName] valid meshShort materialShort
        set reason "名称格式不正确"
        if {$valid} {
            if {[catch {
                set nameInfo [::matManager::parseCompName $componentName]
                set valid [dict get $nameInfo ok]
                set reason [dict get $nameInfo reason]
            } message]} {
                set valid 0
                set reason "无法读取命名预设：$message"
            }
        }
        lset values 2 $meshShort
        lset values 3 $materialShort
        if {$valid} {
            lset values 4 "✓ 合格"
        } else {
            lset values 4 "✗ $reason"
            lappend invalidNames $componentName
            lappend invalidItems $item
            lappend invalidDetails "$componentName：$reason"
        }
        $Step1Tree item $item -values $values
    }

    if {[llength $invalidNames] == 0 && $checkableCount > 0} {
        set StepComplete(1) 1
        set StepWarning(1) 0
        ::ThreeRodBendStep1::SetStatus "所有组件命名准确，可以进入下一步。"
    } elseif {[llength $invalidNames] == 0} {
        set StepComplete(1) 0
        set StepWarning(1) 1
        set ComponentCheckFailureMessage "未发现可检查的组件，请确认当前模型中存在需要检查的组件。"
        ::ThreeRodBendStep1::SetStatus "未发现可检查的组件。"
    } else {
        set StepComplete(1) 0
        set StepWarning(1) 1
        $Step1Tree selection set $invalidItems
        $Step1Tree see [lindex $invalidItems 0]
        set ComponentCheckFailureMessage \
            "发现 [llength $invalidDetails] 个组件名称不合格：\n\n[join [lrange $invalidDetails 0 11] \n]"
        if {[llength $invalidDetails] > 12} {
            append ComponentCheckFailureMessage \
                "\n\n其余 [expr {[llength $invalidDetails] - 12}] 项请查看表格。"
        }
        append ComponentCheckFailureMessage \
            "\n\n不合格组件已在表格中选中，请修改后重新检查。"
        ::ThreeRodBendStep1::SetStatus \
            "发现命名不正确的组件：[join $invalidNames {、}]。请修改后重新检查。"
    }
    if {[llength $invalidNames] > 0 || $checkableCount == 0} {
        ::ThreeRodBendStep1::RefreshNavigation
        return 0
    }

    lassign [::ThreeRodBendStep1::ValidateMidComponentSelection] selectionValid selectionMessage
    if {!$selectionValid} {
        set StepComplete(1) 0
        set StepWarning(1) 1
        set ComponentCheckFailureMessage $selectionMessage
        ::ThreeRodBendStep1::SetStatus $selectionMessage
        ::ThreeRodBendStep1::RefreshNavigation
        return 0
    }
    ::ThreeRodBendStep1::RefreshNavigation
    return 1
}

proc ::ThreeRodBendStep1::GetParticipatingComponentNames {} {
    variable Step1Tree

    set names {}
    if {$Step1Tree eq "" || ![winfo exists $Step1Tree]} {
        return $names
    }
    foreach item [$Step1Tree children {}] {
        set values [$Step1Tree item $item -values]
        if {[lindex $values 1] eq "☑"} {
            lappend names [lindex $values 0]
        }
    }
    return [lsort -dictionary -unique $names]
}

proc ::ThreeRodBendStep1::RefreshDependentComponentTables {} {
    if {[llength [info commands ::ThreeRodBendStep1::RefreshMeshList]] > 0} {
        ::ThreeRodBendStep1::RefreshMeshList
    }
    # 名称/参与范围变化只使下游结果失效；各页进入时再读取自身的数据。
    foreach step {2 3 4 5 6} {
        set ::ThreeRodBendStep1::StepComplete($step) 0
        set ::ThreeRodBendStep1::StepWarning($step) 0
    }
}

proc ::ThreeRodBendStep1::EntityListContainsId {value targetId} {
    if {$targetId eq ""} { return 0 }
    foreach token [regexp -all -inline {[0-9]+} $value] {
        if {$token eq $targetId} { return 1 }
    }
    return 0
}

proc ::ThreeRodBendStep1::GetMidCohesiveConnectionRows {{strict 0}} {
    if {[catch {::ThreeRodBendStep1::ReadMidCohesiveConnectionRows} rows options]} {
        if {$strict} { return -options $options $rows }
        return {}
    }
    return $rows
}

proc ::ThreeRodBendStep1::GetMidCohesiveConnectionRow {{strict 0}} {
    set rows [::ThreeRodBendStep1::GetMidCohesiveConnectionRows $strict]
    if {[llength $rows] > 0} {
        return [lindex $rows 0]
    }
    return {}
}

proc ::ThreeRodBendStep1::ReadMidCohesiveConnectionRow {} {
    set rows [::ThreeRodBendStep1::ReadMidCohesiveConnectionRows]
    if {[llength $rows] > 0} {
        return [lindex $rows 0]
    }
    return {}
}

proc ::ThreeRodBendStep1::ReadMidCohesiveConnectionRows {} {
    variable MetalComponent
    variable PlasticComponent

    set pairs {}
    if {[llength [info commands ::ThreeRodBend::GetCohesivePairs]] > 0} {
        set pairs [::ThreeRodBend::GetCohesivePairs]
    }
    if {[llength $pairs] == 0} {
        set metal [string trim $MetalComponent]
        set plastic [string trim $PlasticComponent]
        if {$metal eq "" || $plastic eq ""} { return {} }
        if {$metal eq $plastic} { error "COHESIVE 的金属与塑胶中框不能是同一个组件" }
        set pairs [list [list $metal $plastic]]
    }

    if {[llength [info commands ::ThreeRodBend::CohesivePairSetSpecs]] > 0} {
        set specs [::ThreeRodBend::CohesivePairSetSpecs $pairs]
    } else {
        lassign [lindex $pairs 0] compA compB
        set specs [list [list $compA $compB $compA $compB]]
    }

    set cohesiveIds [::ThreeRodBendCheck::ReadEntityIds groups COHESIVE]
    if {[llength $cohesiveIds] > 1} {
        error "COHESIVE 存在多个同名对象，COHESIVE 引用不唯一"
    }
    set cohesiveId [lindex $cohesiveIds 0]
    if {$cohesiveId ne ""} {
        set ci [::ThreeRodBendCheck::ReadParameter groups $cohesiveId cardimage COHESIVE]
        if {$ci ne "SURFACE_INTERACTION"} {
            error "COHESIVE 参数 cardimage 不一致（实际：$ci，预设：SURFACE_INTERACTION）"
        }
    }

    set expectedPairs {}
    set expectedSetIds [dict create]
    foreach spec $specs {
        lassign $spec compA compB setNameA setNameB
        set idsA [::ThreeRodBendCheck::ReadEntityIds sets $setNameA]
        set idsB [::ThreeRodBendCheck::ReadEntityIds sets $setNameB]
        foreach ids [list $idsA $idsB] label [list $setNameA $setNameB] {
            if {[llength $ids] > 1} { error "$label 存在多个同名对象，COHESIVE 引用不唯一" }
        }
        set setIdA [lindex $idsA 0]
        set setIdB [lindex $idsB 0]
        foreach setInfo [list [list $setIdA $setNameA] [list $setIdB $setNameB]] {
            lassign $setInfo setId setName
            if {$setId eq ""} { continue }
            set cardImage [::ThreeRodBendCheck::ReadParameter sets $setId cardimage $setName]
            set support [::ThreeRodBendCheck::ReadParameter sets $setId support $setName]
            set faceCount [::ThreeRodBendCheck::ReadParameter sets $setId facesmax $setName]
            if {$cardImage ne "SURFACE_ELEMENT" || $support ne "1" ||
                ![string is integer -strict $faceCount] || $faceCount <= 0} {
                error "$setName (ID=$setId) COHESIVE 表面参数不一致（cardimage=$cardImage，support=$support，facesmax=$faceCount；预设为非空 Surface Segment）"
            }
            dict set expectedSetIds $setId 1
        }
        lappend expectedPairs [list $compA $compB $setIdA $setIdB]
    }

    set generalContactIds {}
    foreach gid [::ThreeRodBendCheck::ReadEntityIds groups all] {
        set cardImage [::ThreeRodBendCheck::ReadParameter groups $gid cardimage]
        if {$cardImage eq "General_CONTACT"} {
            lappend generalContactIds $gid
        }
    }
    if {[llength $generalContactIds] == 0} { return {} }
    if {[llength $generalContactIds] > 1} { error "检测到多个类型为 General_CONTACT 的 groups" }

    set generalContactId [lindex $generalContactIds 0]
    set groupName [::ThreeRodBendCheck::ReadParameter groups $generalContactId name General_CONTACT]
    if {$groupName ne "General_CONTACT"} {
        error "General_CONTACT 参数 name 不一致（实际：$groupName，预设：General_CONTACT）"
    }
    set rowCount [::ThreeRodBendCheck::ReadParameter groups $generalContactId 1974 General_CONTACT]
    set masterSets [::ThreeRodBendCheck::ReadParameter groups $generalContactId 1975 General_CONTACT]
    set slaveSets [::ThreeRodBendCheck::ReadParameter groups $generalContactId 1976 General_CONTACT]
    set interactions [::ThreeRodBendCheck::ReadParameter groups $generalContactId 1977 General_CONTACT]
    set expectedWithCohesive [expr {1 + [llength $expectedPairs]}]
    if {$rowCount != 1 && $rowCount != $expectedWithCohesive} {
        error "General_CONTACT 参数 1974 不一致（实际：$rowCount，预设：1 或 $expectedWithCohesive）"
    }
    foreach values [list $masterSets $slaveSets $interactions] attr {1975 1976 1977} {
        if {[llength $values] != $rowCount} {
            error "General_CONTACT 参数 $attr 行数不一致（实际：[llength $values]，1974=$rowCount）"
        }
        foreach id $values {
            if {![string is integer -strict $id] || $id < 0} {
                error "General_CONTACT 参数 $attr 引用无效：$id"
            }
        }
    }

    set matchedCounts [dict create]
    set rowIndex 0
    foreach master $masterSets slave $slaveSets interaction $interactions {
        incr rowIndex
        foreach sid [list $master $slave] {
            if {$sid != 0} {
                ::ThreeRodBendCheck::ReadParameter sets $sid name "General_CONTACT 第 $rowIndex 行表面 ID=$sid"
            }
        }
        if {$interaction == 0} { error "General_CONTACT 第 $rowIndex 行交互属性引用为空" }
        set ci [::ThreeRodBendCheck::ReadParameter groups $interaction cardimage "General_CONTACT 第 $rowIndex 行交互属性"]
        if {$ci ne "SURFACE_INTERACTION"} {
            error "General_CONTACT 第 $rowIndex 行交互属性 cardimage 不一致（实际：$ci，预设：SURFACE_INTERACTION）"
        }
        set hitIdx -1
        set idx 0
        foreach ep $expectedPairs {
            lassign $ep compA compB setIdA setIdB
            if {$setIdA ne "" && $setIdB ne "" && $cohesiveId ne "" &&
                $master eq $setIdA && $slave eq $setIdB && $interaction eq $cohesiveId} {
                set hitIdx $idx
                break
            }
            incr idx
        }
        if {$hitIdx >= 0} {
            dict incr matchedCounts $hitIdx
        } elseif {($cohesiveId ne "" && $interaction eq $cohesiveId) ||
                  [dict exists $expectedSetIds $master] ||
                  [dict exists $expectedSetIds $slave]} {
            error "General_CONTACT 第 $rowIndex 行 COHESIVE 引用不一致：配对表面与 COHESIVE 必须在同一行按预设配对"
        }
    }

    set rows {}
    set idx 0
    foreach ep $expectedPairs {
        lassign $ep compA compB setIdA setIdB
        set count [expr {[dict exists $matchedCounts $idx] ? [dict get $matchedCounts $idx] : 0}]
        if {$count > 1} {
            error "General_CONTACT 中 $compA / $compB 的 COHESIVE 连接重复"
        }
        if {$count == 1} {
            lappend rows [list $compA $compB "COHESIVE" "-"]
        }
        incr idx
    }
    if {[llength $rows] > 0 && [llength $rows] < [llength $expectedPairs]} {
        error "General_CONTACT 中 COHESIVE 连接不完整（仅匹配 [llength $rows]/[llength $expectedPairs] 对）"
    }
    return $rows
}

proc ::ThreeRodBendStep1::GetConnectionRows {} {
    set rows {}
    foreach cohesiveRow [::ThreeRodBendStep1::GetMidCohesiveConnectionRows 1] {
        if {[llength $cohesiveRow] == 4} {
            lappend rows $cohesiveRow
        }
    }
    # 流程版严格读取显示字段；不沿用独立 Tie 面板将查询失败替换为“未知类型”的回退。
    # 同时不改写独立面板的 AllTieInfo 缓存。
    foreach gid [::ThreeRodBendCheck::ReadEntityIds groups all] {
        set card [::ThreeRodBendCheck::ReadParameter groups $gid cardimage]
        if {$card ne "TIE"} { continue }
        set name [::ThreeRodBendCheck::ReadParameter groups $gid name]
        set label "Tie $name (ID=$gid)"
        set mode [::ThreeRodBendCheck::ReadParameter groups $gid 3062 $label]
        switch -- $mode {
            0 { set entity sets }
            1 { set entity comps }
            default { error "$label 参数 3062 不一致（实际：$mode，预期：0 或 1）" }
        }
        set pair {}
        foreach attr {masterentityids slaveentityids} {
            set id [::ThreeRodBendCheck::ReadParameter groups $gid $attr $label]
            if {$id eq "" || $id eq "0"} {
                lappend pair "未设置"
            } else {
                if {![string is integer -strict $id] || $id < 0} {
                    error "$label 参数 $attr 引用无效：$id"
                }
                lappend pair [::ThreeRodBendCheck::ReadParameter $entity $id name "$label $attr"]
            }
        }
        set tolerance [::ThreeRodBendCheck::ReadParameter groups $gid 146 $label]
        lappend rows [list {*}$pair $card $tolerance]
    }
    return $rows
}

proc ::ThreeRodBendStep1::RefreshConnectionList {{resetRows 0}} {
    variable Step4Tree
    variable StepComplete
    variable StepWarning

    if {[catch {
        if {$Step4Tree eq "" || ![winfo exists $Step4Tree]} { error "连接表格尚未创建。" }
        $Step4Tree delete [$Step4Tree children {}]
        ::ThreeRodBendStep1::EnsureTieModuleLoaded
        if {[llength [info commands hm_getmark]] == 0} { error "未连接 HyperMesh。" }
        set rows [::ThreeRodBendStep1::GetConnectionRows]
    } message]} {
        set StepComplete(4) 0
        set StepWarning(4) 1
        ::ThreeRodBendStep1::SetStatus "连接表格未更新：$message"
        ::ThreeRodBendStep1::RefreshNavigation
        return 0
    }
    foreach row $rows {
        $Step4Tree insert {} end -values $row
    }
    if {[llength $rows] == 0} {
        set StepComplete(4) 0
        ::ThreeRodBendStep1::SetStatus "连接信息读取完成：未检测到可显示的 Tie/COHESIVE 连接，请执行接触和连接检查。"
    } else {
        ::ThreeRodBendStep1::SetStatus "连接信息读取完成，共 [llength $rows] 条；读取成功不代表连接检查通过。"
    }
    ::ThreeRodBendStep1::RefreshNavigation
    return 1
}

proc ::ThreeRodBendStep1::EnsureTieModuleLoaded {} {
    variable ScriptDir
    variable TieModuleLoaded

    set required {TieAutomatic getAllTieIds IsValidTolerance deleteUnreferencedSegmentSets deleteSelected}
    set missing {}
    foreach name $required {
        if {[llength [info commands ::AutoTie::$name]] == 0} { lappend missing $name }
    }
    if {[info exists TieModuleLoaded] && $TieModuleLoaded && [llength $missing] == 0} {
        return 1
    }

    set scriptPath [file join $ScriptDir TieManage.tcl]
    if {![file isfile $scriptPath]} {
        error "未找到 Tie 管理脚本：$scriptPath"
    }
    # 本次向导首次使用时重新加载函数，保留已有 Tie 面板的容差、选择和界面状态。
    set savedState {}
    foreach name [info vars ::AutoTie::*] {
        if {[array exists $name]} {
            lappend savedState $name array [array get $name]
        } elseif {[info exists $name]} {
            lappend savedState $name scalar [set $name]
        }
    }
    set TieModuleLoaded 0
    set code [catch {
        ::ThreeRodBendStep1::SourceEmbeddedModule \
            ::AutoTie::Embedded $scriptPath
    } message options]
    foreach {name type value} $savedState {
        unset -nocomplain $name
        if {$type eq "array"} { array set $name $value } else { set $name $value }
    }
    if {$code} {
        return -options $options "加载 Tie 管理脚本失败：$message"
    }
    foreach name $required {
        if {[llength [info commands ::AutoTie::$name]] == 0} {
            error "Tie 管理脚本未提供所需功能：$name"
        }
    }
    set TieModuleLoaded 1
    return 1
}

proc ::ThreeRodBendStep1::EnsureThreeBarModuleLoaded {} {
    variable ScriptDir
    variable ThreeBarModuleLoaded

    # 函数齐全不代表实现是最新版；本次入口加载后必须成功 source 一次配套文件。
    # 后续调用复用已加载模块，避免在同一流程内反复重载。
    set requiredCommands {
        GetCohesivePairs GetCohesiveComponentNames CohesivePairSetSpecs
        EnsureCohesiveSurfaceSets EnsureMidSurfaceSets CohesiveConfig CohesiveExpectedAttributes
        EnsureCohesiveInteraction CreateGeneralContact CreateGeneralContactPairs
        CreateFieldOutput_COHESIVE ValidateCaseEntityTypes CaseEntitySpecs
        FindCaseEntity EnsureCaseEntity CteateHourglass Createloadstep
        RefreshRodCaseSettings RefreshRodRigidProperties RefreshCaseCurve RequirePositiveNumber
        RefreshSupportRodElementLists ReadSupportRodElementLists
        CreateAbaqusSubmissionBat LaunchAbaqusSubmissionBat
        ConnectionEntitySpecs ValidateConnectionEntityTypes
    }
    set missing {}
    foreach name $requiredCommands {
        if {![llength [info commands ::ThreeRodBend::$name]]} {lappend missing $name}
    }
    if {[info exists ThreeBarModuleLoaded] && $ThreeBarModuleLoaded &&
        [llength $missing] == 0} {
        return 1
    }

    set ThreeBarModuleLoaded 0
    set scriptPath [file join $ScriptDir 3bar.tcl]
    if {![file isfile $scriptPath]} {
        error "未找到三杆脚本：$scriptPath"
    }
    # 重载函数时保留现有杆单元列表、用户配置等会话状态，避免影响原版工具。
    set savedState {}
    foreach name [info vars ::ThreeRodBend::*] {
        if {[array exists $name]} {
            lappend savedState $name array [array get $name]
        } elseif {[info exists $name]} {
            lappend savedState $name scalar [set $name]
        }
    }
    set code [catch {
        ::ThreeRodBendStep1::SourceEmbeddedModule \
            ::ThreeRodBend::Embedded $scriptPath
    } message options]
    foreach {name type value} $savedState {
        unset -nocomplain $name
        if {$type eq "array"} { array set $name $value } else { set $name $value }
    }
    if {$code} {
        return -options $options "加载三杆脚本失败：$message"
    }
    set missing {}
    foreach name $requiredCommands {
        if {![llength [info commands ::ThreeRodBend::$name]]} {lappend missing $name}
    }
    if {[llength $missing] > 0} {
        error "三杆脚本缺少所需接口：[join $missing {、}]。请确认 $scriptPath 与流程版配套更新。"
    }
    set ThreeBarModuleLoaded 1
    return 1
}

proc ::ThreeRodBendStep1::OpenTieManager {} {
    if {[catch {::ThreeRodBendStep1::EnsureTieModuleLoaded} errMsg]} {
        ::ThreeRodBendStep1::SetStatus $errMsg
        return
    }
    if {[llength [info commands hm_getmark]] == 0} {
        ::ThreeRodBendStep1::SetStatus "未连接 HyperMesh，无法打开 Tie 管理界面。"
        return
    }
    ::AutoTie::TieManage
    ::ThreeRodBendStep1::RefreshConnectionList
}

proc ::ThreeRodBendStep1::EnsureCohesiveGeneralContact {metal plastic} {
    ::ThreeRodBendStep1::EnsureThreeBarModuleLoaded
    ::ThreeRodBend::ValidateConnectionEntityTypes

    set pairs [::ThreeRodBend::GetCohesivePairs]
    if {[llength $pairs] == 0} {
        set pairs [list [list $metal $plastic]]
    }
    set surfacePairs [::ThreeRodBend::EnsureCohesiveSurfaceSets $pairs]
    ::ThreeRodBendStep1::CleanupConnectionGroups contact
    set cohesiveGroupId [::ThreeRodBend::EnsureCohesiveInteraction]
    set generalContactId \
        [::ThreeRodBend::CreateGeneralContactPairs \
            $surfacePairs $cohesiveGroupId]
    # split 产生的多余接触 groups 也在连接模块内处理，不触碰 Tie 和 Mass_Scale。
    ::ThreeRodBendStep1::CleanupConnectionGroups contact

    lassign [lindex $surfacePairs 0] firstSetA firstSetB
    return [list \
        $generalContactId \
        $firstSetA \
        $firstSetB \
        $cohesiveGroupId]
}

proc ::ThreeRodBendStep1::CreateCohesiveConnection {} {
    variable MetalComponent
    variable PlasticComponent

    lassign [::ThreeRodBendStep1::ValidateMidComponentSelection] valid reason
    if {!$valid} {
        ::ThreeRodBendStep1::SetStatus $reason
        return 0
    }
    if {[llength [info commands hm_getmark]] == 0} {
        ::ThreeRodBendStep1::SetStatus \
            "未连接 HyperMesh，无法创建或更新 COHESIVE 通用接触。"
        return 0
    }

    set metal [string trim $MetalComponent]
    set plastic [string trim $PlasticComponent]
    if {[catch {
        lassign [::ThreeRodBendStep1::EnsureCohesiveGeneralContact \
            $metal $plastic] \
            generalContactId metalSetId plasticSetId cohesiveGroupId
    } errMsg]} {
        ::ThreeRodBendStep1::SetStatus \
            "创建或更新 COHESIVE 通用接触失败：$errMsg"
        return 0
    }

    if {![::ThreeRodBendStep1::RefreshConnectionList 1]} { return 0 }
    set expectedCount [llength [::ThreeRodBend::GetCohesivePairs]]
    if {$expectedCount <= 0} { set expectedCount 1 }
    if {[llength [::ThreeRodBendStep1::GetMidCohesiveConnectionRows]] != $expectedCount} {
        ::ThreeRodBendStep1::SetStatus \
            "已更新 General_CONTACT，但中框的 COHESIVE 引用检查未通过。"
        return 0
    }

    ::ThreeRodBendStep1::SetStatus \
        "已创建或更新 General_CONTACT（ID $generalContactId），并设置 $expectedCount 对中框 COHESIVE 连接。"
    ::ThreeRodBendStep1::FocusWizardWindow
    after idle ::ThreeRodBendStep1::FocusWizardWindow
    return 1
}

proc ::ThreeRodBendStep1::CreateConnections {} {
    variable MetalComponent
    variable PlasticComponent

    lassign [::ThreeRodBendStep1::ValidateMidComponentSelection] valid reason
    if {!$valid} {
        ::ThreeRodBendStep1::SetStatus $reason
        return
    }

    if {[llength [info commands hm_getmark]] == 0} {
        ::ThreeRodBendStep1::SetStatus \
            "界面原型：未连接 HyperMesh，无法执行自动 Tie。"
        return
    }

    set metal [string trim $MetalComponent]
    set plastic [string trim $PlasticComponent]

    if {[catch {::ThreeRodBendStep1::EnsureTieModuleLoaded} errMsg]} {
        ::ThreeRodBendStep1::SetStatus $errMsg
        return
    }
    set cohesiveComps [list $metal $plastic]
    if {[llength [info commands ::ThreeRodBend::GetCohesiveComponentNames]] > 0} {
        if {![catch {set extraCohesive [::ThreeRodBend::GetCohesiveComponentNames]}]} {
            foreach nm $extraCohesive {
                if {$nm ne "" && [lsearch -exact $cohesiveComps $nm] < 0} {
                    lappend cohesiveComps $nm
                }
            }
        }
    }
    set preserveMode [expr {
        [info exists ::ThreeRodBend::PreserveExistingMaterials] &&
        $::ThreeRodBend::PreserveExistingMaterials
    }]
    # 金属/塑胶中框及显式 COHESIVE 配对组件由单独的 COHESIVE 流程处理，不参与自动 Tie；
    # 名字含 "-M-" 或（默认模式下）不符合“名称-类型-材料”格式的组件也排除，与第 5 步一致。
    set complist {}
    foreach compName [::ThreeRodBendStep1::GetParticipatingComponentNames] {
        if {[lsearch -exact $cohesiveComps $compName] >= 0} { continue }
        if {[string first "-M-" $compName] >= 0} { continue }
        if {!$preserveMode && ![regexp {^.+-[A-Za-z]+-[A-Za-z0-9_]+$} $compName]} { continue }
        lappend complist $compName
    }
    # 先筛选＜没网格或名字对不上的组件会让
    # *detectandcreateface2facecontacts 报 the selected nodes did not define any faces。
    set tieFilter [::ThreeRodBendStep1::PrepareAutoTie $complist]
    set tieReady [dict get $tieFilter readyIds]
    if {[llength $tieReady] >= 2} {
        if {[catch {set autoTieOk [::AutoTie::AutoTieComponents $tieReady]} errMsg]} {
            ::ThreeRodBendStep1::SetStatus "自动 Tie 创建失败：$errMsg"
            return
        }
        if {!$autoTieOk} {
            ::ThreeRodBendStep1::SetStatus "自动 Tie 未执行（请检查 TieManage 容差设置）。"
            return
        }
    }
    set tieNotes {}
    if {[llength $tieReady] < 2} {
        lappend tieNotes "可创建 Tie 的组件不足两个（已跳过），本次未创建 Tie。"
    }
    set skipNotes [::ThreeRodBendStep1::AutoTieSkipNotes $tieFilter]
    if {$skipNotes ne ""} { lappend tieNotes $skipNotes }
    ::ThreeRodBendStep1::CleanupConnectionGroups tie
    if {![::ThreeRodBendStep1::RefreshConnectionList 1]} {
        ::ThreeRodBendStep1::FocusWizardWindow
        return 0
    }
    set statusMessage "已对除金属/塑胶中框外的参与组件执行自动 Tie。"
    if {[llength $tieNotes] > 0} {
        append statusMessage " [join $tieNotes { }]"
    }
    ::ThreeRodBendStep1::SetStatus $statusMessage
    # AutoTie 完成提示可能把焦点留在 Tie 管理器；完成后恢复向导窗口。
    ::ThreeRodBendStep1::FocusWizardWindow
    after idle ::ThreeRodBendStep1::FocusWizardWindow
}

proc ::ThreeRodBendStep1::ConnectionIgnoreKey {kind componentNames} {
    # 缺失连接的忽略只绑定到本次确认的组件身份，不按问题文字或整个模块放行。
    set key [list $kind]
    foreach name $componentNames {
        if {$name eq "" || [catch {
            set id [hm_getvalue comps name=$name dataname=id]
        }] || ![string is integer -strict $id] || $id <= 0} { return "" }
        lappend key [list $id $name]
    }
    return $key
}

proc ::ThreeRodBendStep1::IsConnectionIssueIgnored {kind componentNames} {
    variable IgnoredConnectionIssues
    set key [::ThreeRodBendStep1::ConnectionIgnoreKey $kind $componentNames]
    return [expr {$key ne "" && [dict exists $IgnoredConnectionIssues $key]}]
}

proc ::ThreeRodBendStep1::FinishConnectionCheck {} {
    variable Window
    variable StepComplete
    variable StepWarning
    # 缺失连接的忽略仍由本页收集；接触参数和连接结果统一由连接检查函数判断。
    if {[catch {
        ::ThreeRodBendStep1::EnsureThreeBarModuleLoaded
        ::ThreeRodBend::ValidateConnectionEntityTypes
        set issues [::ThreeRodBendCheck::CheckConnections]
    } message]} {
        set issues [list "接触与连接检查失败：$message"]
    }
    set passed [expr {[llength $issues] == 0}]
    set StepComplete(4) $passed
    set StepWarning(4) [expr {!$passed}]
    ::ThreeRodBendStep1::RefreshNavigation
    if {!$passed} {
        ::ThreeRodBendStep1::SetStatus "接触与连接检查未通过：[join $issues {；}]"
        tk_messageBox -parent $Window -icon warning -title "接触与连接检查" \
            -message [join $issues \n]
        return 0
    }
    ::ThreeRodBendStep1::ShowCheckSuccessDialog tieConnections \
        "接触与连接检查通过（已确认的缺失连接忽略项继续生效），可以进入下一步。"
    return 1
}

proc ::ThreeRodBendStep1::CheckConnections {} {
    variable Window
    variable MetalComponent
    variable PlasticComponent
    variable StepComplete
    variable StepWarning

    variable IgnoredConnectionIssues
    set StepComplete(4) 0
    set StepWarning(4) 1
    ::ThreeRodBendStep1::RefreshNavigation
    lassign [::ThreeRodBendStep1::ValidateMidComponentSelection] valid reason
    if {!$valid} {
        ::ThreeRodBendStep1::SetStatus $reason
        return
    }

    if {[llength [info commands hm_getmark]] == 0} {
        ::ThreeRodBendStep1::SetStatus \
            "界面原型：未连接 HyperMesh，无法执行 Tie 检查。"
        return
    }

    if {[catch {::ThreeRodBendStep1::EnsureTieModuleLoaded} errMsg]} {
        ::ThreeRodBendStep1::SetStatus $errMsg
        return
    }

    set metal [string trim $MetalComponent]
    set plastic [string trim $PlasticComponent]

    set connected [dict create]
    if {[catch {
        set seenTiePairs [dict create]
        foreach gid [::ThreeRodBendCheck::ReadEntityIds groups all] {
            if {[::ThreeRodBendCheck::ReadParameter groups $gid cardimage] ne "TIE"} { continue }
            set pair [::ThreeRodBendCheck::ReadTieComponentPair $gid]
            set key [lsort $pair]
            if {[dict exists $seenTiePairs $key]} {
                error "Tie ID=$gid 与 ID=[dict get $seenTiePairs $key] 连接重复（[join $pair { / }]）"
            }
            dict set seenTiePairs $key $gid
            foreach comp $pair {
                dict set connected $comp 1
            }
        }
        set expectedPairCount 1
        if {[llength [info commands ::ThreeRodBend::GetCohesivePairs]] > 0} {
            set pairs [::ThreeRodBend::GetCohesivePairs]
            if {[llength $pairs] > 0} { set expectedPairCount [llength $pairs] }
        }
        set cohesiveOk [expr {
            [llength [::ThreeRodBendStep1::GetMidCohesiveConnectionRows 1]] == $expectedPairCount
        }]
        # 参数错误不能由“忽略缺失连接”放行。
        foreach gid [::ThreeRodBendCheck::ReadEntityIds groups all] {
            set card [::ThreeRodBendCheck::ReadParameter groups $gid cardimage]
            set parameterIssues {}
            if {$card eq "TIE"} { set parameterIssues [::ThreeRodBendCheck::CheckTieParameters $gid] }
            if {$card eq "General_CONTACT"} { set parameterIssues [::ThreeRodBendCheck::CheckGeneralContactParameters $gid] }
            if {[llength $parameterIssues]} { error [join $parameterIssues "\n"] }
        }
    } message]} {
        ::ThreeRodBendStep1::SetStatus "接触与连接检查失败：$message"
        tk_messageBox -parent $Window -icon warning -title "接触与连接检查" \
            -message $message
        return 0
    }

    set missing {}
    set missingKeys {}
    if {!$cohesiveOk && ![::ThreeRodBendStep1::IsConnectionIssueIgnored cohesive [list $metal $plastic]]} {
        lappend missing "金属中框与塑胶中框的 cohesive 连接"
        lappend missingKeys [::ThreeRodBendStep1::ConnectionIgnoreKey cohesive [list $metal $plastic]]
    }

    set cohesiveComps [list $metal $plastic]
    if {[llength [info commands ::ThreeRodBend::GetCohesiveComponentNames]] > 0} {
        if {![catch {set extraCohesive [::ThreeRodBend::GetCohesiveComponentNames]}]} {
            foreach nm $extraCohesive {
                if {$nm ne "" && [lsearch -exact $cohesiveComps $nm] < 0} {
                    lappend cohesiveComps $nm
                }
            }
        }
    }
    foreach comp [::ThreeRodBendStep1::GetParticipatingComponentNames] {
        if {[lsearch -exact $cohesiveComps $comp] >= 0} { continue }
        if {[string first "-M-" $comp] >= 0} { continue }
        if {![dict exists $connected $comp] &&
            ![::ThreeRodBendStep1::IsConnectionIssueIgnored tie [list $comp]]} {
            lappend missing $comp
            lappend missingKeys [::ThreeRodBendStep1::ConnectionIgnoreKey tie [list $comp]]
        }
    }

    if {[llength $missing] == 0} {
        return [::ThreeRodBendStep1::FinishConnectionCheck]
    }

    set answer [tk_messageBox -parent $Window -icon question -type yesno \
        -title "检查Tie" \
        -message "以下对象未发现连接关系：\n[join $missing {、}]\n是否忽略？"]
    if {$answer eq "yes"} {
        if {[lsearch -exact $missingKeys ""] >= 0} {
            set StepComplete(4) 0
            set StepWarning(4) 1
            ::ThreeRodBendStep1::RefreshNavigation
            tk_messageBox -parent $Window -icon error -title "检查Tie" \
                -message "无法读取缺失连接对应的组件 ID，未保存忽略记录，请刷新组件后重试。"
            return
        }
        foreach key $missingKeys { dict set IgnoredConnectionIssues $key 1 }
        return [::ThreeRodBendStep1::FinishConnectionCheck]
    }
    set StepComplete(4) 0
    set StepWarning(4) 1
    ::ThreeRodBendStep1::SetStatus "存在未忽略的缺失连接关系，检查未通过，不可进入下一步。"
    ::ThreeRodBendStep1::RefreshNavigation
}

proc ::ThreeRodBendStep1::RefreshNavigation {} {
    variable Window
    variable CurrentStep
    variable StepCount
    variable StepTitles
    variable StepComplete
    variable StepWarning
    variable StepButtons
    variable ProgressValue

    for {set step 1} {$step <= $StepCount} {incr step} {
        set button $StepButtons($step)
        if {$StepWarning($step)} {
            set symbol "!"
            set background "#FDECEC"
            set foreground "#B42318"
            set font {"Microsoft YaHei UI" 10 bold}
        } elseif {$step == $CurrentStep} {
            set symbol "●"
            set background "#D9EEFA"
            set foreground "#0B6FA4"
            set font {"Microsoft YaHei UI" 10 bold}
        } elseif {$StepComplete($step)} {
            set symbol "✓"
            set background "#E8F5E9"
            set foreground "#19733A"
            set font {"Microsoft YaHei UI" 10}
        } else {
            set symbol "○"
            set background "#F4F6F8"
            set foreground "#475467"
            set font {"Microsoft YaHei UI" 10}
        }
        $button configure -text "$symbol  $step  $StepTitles($step)" \
            -background $background -activebackground $background \
            -foreground $foreground -activeforeground $foreground -font $font
    }

    set completed 0
    for {set step 1} {$step <= $StepCount} {incr step} {
        if {$StepComplete($step)} { incr completed }
    }
    set ProgressValue [expr {100.0 * $completed / $StepCount}]
    $Window.footer.check configure \
        -text [expr {
            $CurrentStep == 2 ? "检查网格" :
            ($CurrentStep == 3 ? "检查材料属性" :
            ($CurrentStep == 4 ? "检查接触和连接" :
            ($CurrentStep == 5 ? "工况检查" : "检查当前步骤")))
        }]
    if {$CurrentStep == 6} {
        if {[winfo manager $Window.footer.execute] eq "grid"} {
            grid remove $Window.footer.execute
        }
        if {[winfo manager $Window.footer.check] eq "grid"} {
            grid remove $Window.footer.check
        }
        if {[winfo manager $Window.footer.next] eq "grid"} {
            grid remove $Window.footer.next
        }
    } elseif {$CurrentStep == 5} {
        if {[winfo manager $Window.footer.execute] eq "grid"} {
            grid remove $Window.footer.execute
        }
        grid $Window.footer.check -row 0 -column 2 -padx 6 -pady 15
        grid $Window.footer.next -row 0 -column 3 -padx {10 22} -pady 15
    } elseif {$CurrentStep <= 4} {
        if {[winfo manager $Window.footer.execute] eq "grid"} {
            grid remove $Window.footer.execute
        }
        grid $Window.footer.check -row 0 -column 2 -padx 6 -pady 15
        grid $Window.footer.next -row 0 -column 3 -padx {10 22} -pady 15
    } else {
        grid $Window.footer.execute -row 0 -column 2 -padx 6 -pady 15
        grid $Window.footer.check -row 0 -column 3 -padx 6 -pady 15
        grid $Window.footer.next -row 0 -column 4 -padx {10 22} -pady 15
    }
    $Window.footer.previous configure \
        -state [expr {$CurrentStep == 1 ? "disabled" : "normal"}]
    $Window.footer.next configure \
        -state [expr {$CurrentStep == $StepCount ? "disabled" : "normal"}]
}

proc ::ThreeRodBendStep1::PreviousStep {} {
    variable CurrentStep
    if {$CurrentStep > 1} {
        ::ThreeRodBendStep1::ShowStep [expr {$CurrentStep - 1}]
    }
}

proc ::ThreeRodBendStep1::NextStep {} {
    variable CurrentStep
    variable StepCount
    variable StepComplete
    variable StepWarning
    if {$CurrentStep < $StepCount} {
        if {!$StepComplete($CurrentStep)} {
            set StepWarning($CurrentStep) 1
        }
        ::ThreeRodBendStep1::ShowStep [expr {$CurrentStep + 1}]
    }
}

proc ::ThreeRodBendStep1::CheckCurrentStep {} {
    variable CurrentStep
    variable StepTitles
    variable StepComplete
    variable StepWarning
    if {$CurrentStep == 1} {
        if {[::ThreeRodBendStep1::CheckComponentNames]} {
            ::ThreeRodBendStep1::ShowStep1CheckSuccessDialog
        }
        return
    }
    if {$CurrentStep == 2} {
        ::ThreeRodBendStep1::CheckMesh
        return
    }
    if {$CurrentStep == 3} {
        ::ThreeRodBendStep1::CheckMaterialProperties
        return
    }
    if {$CurrentStep == 4} {
        ::ThreeRodBendStep1::CheckConnections
        return
    }
    if {$CurrentStep == 5} {
        return [::ThreeRodBendStep1::CheckCase]
    }
    set StepComplete($CurrentStep) 1
    set StepWarning($CurrentStep) 0
    ::ThreeRodBendStep1::SetStatus \
        "界面原型：已将“$StepTitles($CurrentStep)”标记为检查通过。"
    ::ThreeRodBendStep1::RefreshNavigation
}

proc ::ThreeRodBendStep1::ExecuteCurrentStep {} {
    variable CurrentStep
    variable StepTitles
    variable StepComplete
    set StepComplete($CurrentStep) 1
    ::ThreeRodBendStep1::SetStatus \
        "界面原型：已模拟执行“$StepTitles($CurrentStep)”，未修改模型。"
    ::ThreeRodBendStep1::RefreshNavigation
}

proc ::ThreeRodBendStep1::RefreshMeshList {{resetStatuses 0}} {
    variable Window
    variable Step1Tree
    variable Step2Tree
    variable MeshMethod
    variable MeshMethodEditors
    variable StepComplete
    variable StepWarning

    if {$Step2Tree eq "" || ![winfo exists $Step2Tree]} {
        return
    }

    ::ThreeRodBendStep1::DestroyMeshMethodEditors

    set previousStatus {}
    set previousMeshEnabled {}
    set previousMethod {}
    foreach item [$Step2Tree children {}] {
        set values [$Step2Tree item $item -values]
        dict set previousStatus [lindex $values 0] [lindex $values 1]
        if {[llength $values] > 2} {
            dict set previousMeshEnabled [lindex $values 0] [lindex $values 2]
        }
        if {[llength $values] > 3} {
            dict set previousMethod [lindex $values 0] [lindex $values 3]
        }
    }
    $Step2Tree delete [$Step2Tree children {}]

    if {$Step1Tree ne "" && [winfo exists $Step1Tree]} {
        set participating [::ThreeRodBendStep1::GetParticipatingComponentNames]
        foreach item [$Step1Tree children {}] {
            set values [$Step1Tree item $item -values]
            set componentName [lindex $values 0]
            if {[lsearch -exact $participating $componentName] < 0} {
                continue
            }
            set meshStatus "待检查"
            set meshEnabled [expr {[lindex $values 1] eq "☑" ? "☑" : "☐"}]
            set meshMethod \
                [::ThreeRodBendStep1::GetDefaultMeshMethodForComponent $componentName]
            if {!$resetStatuses && [dict exists $previousStatus $componentName]} {
                set meshStatus [dict get $previousStatus $componentName]
            }
            if {[dict exists $previousMeshEnabled $componentName] &&
                [dict get $previousMeshEnabled $componentName] in [list "☑" "☐"]} {
                set meshEnabled [dict get $previousMeshEnabled $componentName]
            }
            if {[dict exists $previousMethod $componentName]} {
                set meshMethod [dict get $previousMethod $componentName]
            }
            $Step2Tree insert {} end -values \
                [list $componentName $meshStatus $meshEnabled $meshMethod]
        }
    }
    set StepComplete(2) 0
    set StepWarning(2) 0
    if {[winfo exists $Window.footer]} {
        ::ThreeRodBendStep1::RefreshNavigation
    }
    ::ThreeRodBendStep1::ScheduleMeshMethodEditorsSync $Step2Tree
}

proc ::ThreeRodBendStep1::DestroyMeshMethodEditors {} {
    variable MeshMethodEditors

    dict for {item editor} $MeshMethodEditors {
        catch {destroy $editor}
    }
    set MeshMethodEditors [dict create]
}

proc ::ThreeRodBendStep1::ScheduleMeshMethodEditorsSync {tree} {
    if {[llength [info commands after]] == 0} {
        return
    }
    after idle [list ::ThreeRodBendStep1::SyncMeshMethodEditors $tree]
}

proc ::ThreeRodBendStep1::SyncMeshMethodEditors {tree} {
    variable MeshMethodOptions
    variable MeshMethodEditors

    if {![winfo exists $tree]} {
        return
    }

    ::ThreeRodBendStep1::ResizeMeshTreeColumns $tree
    set activeItems {}
    foreach item [$tree children {}] {
        lappend activeItems $item
        set values [$tree item $item -values]
        if {[dict exists $MeshMethodEditors $item]} {
            set editor [dict get $MeshMethodEditors $item]
        } else {
            set editor $tree.meshMethod_[string map {I ""} $item]
            ttk::combobox $editor -state readonly -values $MeshMethodOptions \
                -style WizardMeshMethod.TCombobox
            bind $editor <<ComboboxSelected>> \
                [list ::ThreeRodBendStep1::ApplyMeshMethodEditor $tree $item $editor]
            bind $editor <MouseWheel> \
                [list ::ThreeRodBendStep1::ScrollTreeByWheel $tree %D]
            bind $editor <Button-4> \
                [list ::ThreeRodBendStep1::ScrollTreeByButton $tree -1]
            bind $editor <Button-5> \
                [list ::ThreeRodBendStep1::ScrollTreeByButton $tree 1]
            dict set MeshMethodEditors $item $editor
        }

        $editor configure -values $MeshMethodOptions
        $editor set [lindex $values 3]
        set bbox [$tree bbox $item #4]
        if {[llength $bbox] == 4} {
            lassign $bbox cellX cellY cellWidth cellHeight
            place $editor -x $cellX -y $cellY \
                -width $cellWidth -height $cellHeight
        } else {
            place forget $editor
        }
    }

    dict for {item editor} $MeshMethodEditors {
        if {[lsearch -exact $activeItems $item] < 0} {
            catch {destroy $editor}
            dict unset MeshMethodEditors $item
        }
    }
}

proc ::ThreeRodBendStep1::ResizeMeshTreeColumns {tree} {
    if {![winfo exists $tree]} {
        return
    }
    set treeWidth [winfo width $tree]
    if {$treeWidth <= 1} {
        return
    }

    set available [expr {$treeWidth - 2}]
    if {$available < 400} {
        return
    }
    set nameWidth [expr {int($available * 0.42)}]
    set statusWidth [expr {int($available * 0.16)}]
    set enabledWidth [expr {int($available * 0.18)}]
    set methodWidth [expr {$available - $nameWidth - $statusWidth - $enabledWidth}]
    $tree column name -width $nameWidth -minwidth 150 -stretch 1
    $tree column status -width $statusWidth -minwidth 90 -stretch 1
    $tree column meshEnabled -width $enabledWidth -minwidth 110 -stretch 1
    $tree column method -width $methodWidth -minwidth 150 -stretch 1
}

proc ::ThreeRodBendStep1::ApplyMeshMethodEditor {tree item editor} {
    if {![winfo exists $editor] || ![winfo exists $tree] ||
        ![$tree exists $item]} {
        return
    }
    set values [$tree item $item -values]
    lset values 3 [$editor get]
    $tree item $item -values $values
    set componentName [lindex $values 0]
    ::ThreeRodBendStep1::SetStatus \
        "已为组件“$componentName”设置网格划分方式为“[lindex $values 3]”。"
}

proc ::ThreeRodBendStep1::ToggleMeshDivisionSelection {tree x y} {
    set item [$tree identify item $x $y]
    set column [$tree identify column $x $y]
    if {$item eq "" || $column ne "#3"} {
        return
    }

    set values [$tree item $item -values]
    set current [lindex $values 2]
    set next [expr {$current eq "☑" ? "☐" : "☑"}]
    lset values 2 $next
    $tree item $item -values $values
    ::ThreeRodBendStep1::SetStatus \
        "已将组件“[lindex $values 0]”设置为[expr {$next eq "☑" ? "需要划分网格" : "不划分网格"}]。"
}

proc ::ThreeRodBendStep1::ToggleSelectedMeshDivision {tree} {
    set items [$tree selection]
    if {[llength $items] == 0} {
        return
    }
    set firstValues [$tree item [lindex $items 0] -values]
    set next [expr {[lindex $firstValues 2] eq "☑" ? "☐" : "☑"}]
    foreach item $items {
        set values [$tree item $item -values]
        lset values 2 $next
        $tree item $item -values $values
    }
    ::ThreeRodBendStep1::SetStatus \
        "已将选中组件设置为[expr {$next eq "☑" ? "需要划分网格" : "不划分网格"}]。"
}

proc ::ThreeRodBendStep1::GetMeshElementTypes {componentName} {
    if {[llength [info commands hm_getmark]] == 0} {
        return [list 0 "未连接 HyperMesh"]
    }

    if {[catch {
        *createmark elems 1 "by comp" $componentName
        set elementIds [hm_getmark elems 1]
    } message options]} {
        return -options $options "$componentName 无法读取网格单元列表：$message"
    }
    if {[llength $elementIds] == 0} {
        return [list 0 "无网格"]
    }
    return [list 1 "有网格"]
}

proc ::ThreeRodBendStep1::IsComponentParticipating {componentName} {
    variable Step1Tree
    if {$Step1Tree eq "" || ![winfo exists $Step1Tree]} {
        return 0
    }
    foreach item [$Step1Tree children {}] {
        set values [$Step1Tree item $item -values]
        if {[lindex $values 0] eq $componentName} {
            return [expr {[lindex $values 1] eq "☑"}]
        }
    }
    return 0
}

proc ::ThreeRodBendStep1::CheckMesh {} {
    variable Step2Tree
    variable StepComplete
    variable StepWarning

    set StepComplete(2) 0
    set StepWarning(2) 1
    ::ThreeRodBendStep1::RefreshNavigation
    if {$Step2Tree eq "" || ![winfo exists $Step2Tree]} {
        ::ThreeRodBendStep1::SetStatus "网格组件表格尚未创建。"
        return 0
    }

    set meshResults [dict create]
    if {[catch {set issues [::ThreeRodBendCheck::CheckMesh meshResults]} message]} {
        set issues [list "网格检查执行失败：$message"]
    }
    set missingParticipatingItems {}
    foreach item [$Step2Tree children {}] {
        set values [$Step2Tree item $item -values]
        set componentName [lindex $values 0]
        if {[dict exists $meshResults $componentName]} {
            lassign [dict get $meshResults $componentName] state meshStatus
            if {$state eq "missing" || $state eq "error"} {
                lappend missingParticipatingItems $item
            }
        } else {
            set meshStatus "未获取到组件检查结果，请刷新列表"
        }
        lset values 1 $meshStatus
        $Step2Tree item $item -values $values
    }

    if {[llength $issues] > 0} {
        if {[llength $missingParticipatingItems] > 0} {
            $Step2Tree selection set $missingParticipatingItems
            $Step2Tree see [lindex $missingParticipatingItems 0]
        }
        ::ThreeRodBendStep1::SetStatus \
            "网格检查未通过：[join $issues {；}]。"
        ::ThreeRodBendStep1::RefreshNavigation
        return 0
    }

    set StepComplete(2) 1
    set StepWarning(2) 0
    ::ThreeRodBendStep1::SetStatus "所有参与计算组件均已存在网格，可以进入下一步。"
    ::ThreeRodBendStep1::RefreshNavigation
    ::ThreeRodBendStep1::ShowStep2CheckSuccessDialog
    return 1
}

proc ::ThreeRodBendStep1::EnsureMaterialModuleLoaded {} {
    variable ScriptDir
    variable MaterialModuleLoaded

    if {[llength [info commands ::matManager::updateStringData]] > 0 &&
        [llength [info commands ::matManager::detectInconsistent]] > 0 &&
        [llength [info commands ::matManager::ReadTableParameter]] > 0 &&
        [llength [info commands ::matManager::EnsureEntityCardImage]] > 0} {
        set MaterialModuleLoaded 1
        return 1
    }

    set scriptPath [file join $ScriptDir mat_pro.tcl]
    if {![file isfile $scriptPath]} {
        error "未找到材料属性脚本：$scriptPath"
    }
    set savedState {}
    foreach name [info vars ::matManager::*] {
        if {[array exists $name]} {
            lappend savedState $name array [array get $name]
        } elseif {[info exists $name]} {
            lappend savedState $name scalar [set $name]
        }
    }
    set code [catch {
        ::ThreeRodBendStep1::SourceEmbeddedModule \
            ::matManager::Embedded $scriptPath
    } message options]
    foreach {name type value} $savedState {
        unset -nocomplain $name
        if {$type eq "array"} { array set $name $value } else { set $name $value }
    }
    if {$code} {
        return -options $options "加载材料属性脚本失败：$message"
    }
    if {[llength [info commands ::matManager::updateStringData]] == 0 ||
        [llength [info commands ::matManager::detectInconsistent]] == 0 ||
        [llength [info commands ::matManager::ReadTableParameter]] == 0 ||
        [llength [info commands ::matManager::EnsureEntityCardImage]] == 0} {
        error "材料属性脚本未提供所需的表格和检查功能。"
    }
    set MaterialModuleLoaded 1
    return 1
}

proc ::ThreeRodBendStep1::DetectMaterialInconsistencies {} {
    return [::ThreeRodBendStep1::WithTemporaryVariables \
        [list ::matManager::StrictCheckReads 1 \
            ::matManager::StrictCheckComponentNames [::ThreeRodBendStep1::GetParticipatingComponentNames]] \
        {::matManager::detectInconsistent 0}]
}

proc ::ThreeRodBendStep1::GetFallbackMaterialPropertyRows {} {
    return [list \
        [list "MID-METAL-TM-AL6013" "AL6013" "C3D10M" "无"] \
        [list "MID-PLASTIC-TM-PBT40G" "PBT40G" "C3D10M" "无"] \
        [list "BATTERY-COVER-TM-PCABS" "PCABS" "C3D10M" "无"] \
        [list "CAMERA-HOLDER-TM-SUS304" "SUS304" "C3D10M" "无"]]
}

proc ::ThreeRodBendStep1::GetMaterialPropertyRows {} {
    set hyperMeshAvailable [expr {
        [llength [info commands hm_getmark]] > 0 &&
        [llength [info commands hm_getvalue]] > 0 &&
        [llength [info commands *createmark]] > 0
    }]
    if {!$hyperMeshAvailable} {
        set rows [::ThreeRodBendStep1::GetFallbackMaterialPropertyRows]
        set participating [::ThreeRodBendStep1::GetParticipatingComponentNames]
        set filtered {}
        foreach row $rows {
            if {[lsearch -exact $participating [lindex $row 0]] >= 0} {
                lappend filtered $row
            }
        }
        return $filtered
    }

    if {[catch {
        set participating [::ThreeRodBendStep1::GetParticipatingComponentNames]
        set componentIds {}
        foreach componentName $participating {
            set ids [::ThreeRodBendCheck::ReadEntityIds comps $componentName]
            if {[llength $ids] != 1} { error "无法唯一读取组件 $componentName（ID：$ids），请刷新组件列表。" }
            lappend componentIds {*}$ids
        }
        ::ThreeRodBendStep1::WithTemporaryVariables \
            [list ::matManager::StrictCheckReads 1 \
                ::matManager::StrictCheckComponentNames $participating] \
            {::matManager::updateStringData [lsort -unique $componentIds]}
    } rows options]} {
        return -options $options "读取材料属性失败：$rows"
    }

    set result {}
    foreach row $rows {
        if {[llength $row] >= 4} {
            set componentName [lindex $row 0]
            if {[lsearch -exact \
                    [::ThreeRodBendStep1::GetParticipatingComponentNames] \
                    $componentName] >= 0} {
                lappend result [lrange $row 0 3]
            }
        }
    }
    return $result
}

proc ::ThreeRodBendStep1::RefreshMaterialPropertyList {} {
    variable Step3Tree
    variable StepComplete
    variable StepWarning

    if {$Step3Tree eq "" || ![winfo exists $Step3Tree]} {
        set StepComplete(3) 0
        set StepWarning(3) 1
        ::ThreeRodBendStep1::SetStatus "材料属性表格未更新：表格尚未创建。"
        return 0
    }
    # 旧数据不能在读取失败后继续冒充当前模型状态。
    $Step3Tree delete [$Step3Tree children {}]
    if {[catch {::ThreeRodBendStep1::EnsureMaterialModuleLoaded} message]} {
        set StepComplete(3) 0
        set StepWarning(3) 1
        ::ThreeRodBendStep1::SetStatus "材料属性表格未更新：$message"
        ::ThreeRodBendStep1::RefreshNavigation
        return 0
    }
    if {[catch {set rows [::ThreeRodBendStep1::GetMaterialPropertyRows]} message]} {
        set StepComplete(3) 0
        set StepWarning(3) 1
        ::ThreeRodBendStep1::SetStatus "材料属性表格未更新：$message"
        ::ThreeRodBendStep1::RefreshNavigation
        return 0
    }

    foreach row $rows {
        $Step3Tree insert {} end -values $row
    }
    set StepComplete(3) 0
    set StepWarning(3) 0
    if {[winfo exists $::ThreeRodBendStep1::Window.footer]} {
        ::ThreeRodBendStep1::RefreshNavigation
    }
    return 1
}

proc ::ThreeRodBendStep1::ValidateAndPreserveMaterials {} {
    variable StepComplete
    variable StepWarning

    if {[llength [info commands hm_getmark]] == 0 ||
        [llength [info commands *createmark]] == 0} {
        error "当前未连接 HyperMesh，无法核验已有材料属性。"
    }
    ::ThreeRodBendStep1::EnsureThreeBarModuleLoaded
    ::ThreeRodBendStep1::EnsureMaterialModuleLoaded
    set componentNames [::ThreeRodBendStep1::GetParticipatingComponentNames]
    if {[llength $componentNames] == 0} {
        error "没有参与计算的组件，无法核验已有材料属性。"
    }
    ::ThreeRodBend::CteateHourglass
    set hourglassId [::ThreeRodBendCheck::CaseEntityId props HOURGLASS_CONTROL SECTION_CONTROLS]
    set missing {}
    foreach compName $componentNames {
        set ids [::ThreeRodBendCheck::ReadEntityIds comps $compName]
        if {[llength $ids] != 1} {
            lappend missing "$compName（组件不存在或不唯一）"
            continue
        }
        set compId [lindex $ids 0]
        set propId [::ThreeRodBendCheck::ReadParameter comps $compId propertyid $compName]
        if {![string is integer -strict $propId] || $propId <= 0} {
            lappend missing "$compName（未绑定属性）"
            continue
        }
        set propCard [string trim [::ThreeRodBendCheck::ReadParameter props $propId cardimage "$compName 属性 ID=$propId"]]
        if {$propCard eq "" || $propCard eq "<None>"} {
            lappend missing "$compName（属性 ID=$propId 缺少有效 cardimage）"
            continue
        }
        set matId [::ThreeRodBendCheck::ReadParameter props $propId materialid "$compName 属性 ID=$propId"]
        if {![string is integer -strict $matId] || $matId <= 0} {
            lappend missing "$compName（属性 ID=$propId 未绑定材料）"
            continue
        }
        set matCard [string trim [::ThreeRodBendCheck::ReadParameter mats $matId cardimage "$compName 材料 ID=$matId"]]
        if {$matCard ne "ABAQUS_MATERIAL"} {
            lappend missing "$compName（材料 ID=$matId 的 cardimage 为 '$matCard'，需为 ABAQUS_MATERIAL）"
            continue
        }
        if {$propCard eq "SOLIDSECTION"} {
            *setvalue props id=$propId STATUS=2 838=1
            *setvalue props id=$propId STATUS=2 839={props $hourglassId}
        }
    }
    if {[llength $missing] > 0} {
        set StepComplete(3) 0
        set StepWarning(3) 1
        error "保留已有材料核验失败（请确保人工已为参与组件赋好属性和 ABAQUS_MATERIAL 材料）：\n[join $missing \n]"
    }
    set StepComplete(3) 1
    set StepWarning(3) 0
    return 1
}

proc ::ThreeRodBendStep1::RefreshMaterialProperties {} {
    variable StepComplete
    variable StepWarning

    if {[llength [info commands hm_getmark]] == 0 ||
        [llength [info commands *createmark]] == 0} {
        set StepComplete(3) 0
        set StepWarning(3) 1
        ::ThreeRodBendStep1::SetStatus "当前未连接 HyperMesh，无法刷新材料属性。"
        ::ThreeRodBendStep1::RefreshNavigation
        return 0
    }

    set componentNames [::ThreeRodBendStep1::GetParticipatingComponentNames]
    if {[llength $componentNames] == 0} {
        set StepComplete(3) 0
        set StepWarning(3) 1
        ::ThreeRodBendStep1::SetStatus "没有参与计算的组件，无法刷新材料属性。"
        ::ThreeRodBendStep1::RefreshNavigation
        return 0
    }

    set refreshFailures [dict create]
    set remainingDetails {}
    if {[catch {
        ::ThreeRodBendStep1::EnsureMaterialModuleLoaded
        ::matManager::RunQuiet "刷新材料属性中" {
            foreach componentName $componentNames {
                set componentErrors {}
                if {[catch {
                    ::matManager::UpdateGiveMatandPro $componentName
                } message]} {
                    lappend componentErrors "材料或属性刷新失败：$message"
                }
                if {[catch {
                    ::matManager::updateElemtypeForComp $componentName
                } message]} {
                    lappend componentErrors "单元类型刷新失败：$message"
                }
                if {[llength $componentErrors] > 0} {
                    dict set refreshFailures $componentName $componentErrors
                }
            }
        }
        if {![::ThreeRodBendStep1::RefreshMaterialPropertyList]} {
            error $::ThreeRodBendStep1::StatusText
        }
        # 与最终材料检查完全共用规则，包含类型/从属、沙漏和未使用项的忽略记录。
        set remainingDetails [::ThreeRodBendCheck::CheckMaterial]
    } message]} {
        set StepComplete(3) 0
        set StepWarning(3) 1
        ::ThreeRodBendStep1::SetStatus "刷新材料属性失败：$message"
        ::ThreeRodBendStep1::RefreshNavigation
        return 0
    }

    set StepComplete(3) 0
    if {[dict size $refreshFailures] > 0 || [llength $remainingDetails] > 0} {
        set StepWarning(3) 1
        set details {}
        dict for {componentName errors} $refreshFailures {
            lappend details "$componentName：[join $errors {；}]"
        }
        foreach detail $remainingDetails {
            if {[lsearch -exact $details $detail] < 0} {
                lappend details $detail
            }
        }
        ::ThreeRodBendStep1::SetStatus \
            "材料属性刷新后仍存在问题：[join $details {；}]"
        ::ThreeRodBendStep1::RefreshNavigation
        return 0
    } else {
        set StepWarning(3) 0
        ::ThreeRodBendStep1::SetStatus \
            "已按 mat_pro.tcl 规则逐个刷新参与计算组件的材料、属性和单元类型，请检查材料属性。"
    }
    ::ThreeRodBendStep1::RefreshNavigation
    return 1
}

proc ::ThreeRodBendStep1::ReportMaterialInconsistencies {inconsistent} {
    variable Step3Tree
    variable StepComplete
    variable StepWarning

    set participating [::ThreeRodBendStep1::GetParticipatingComponentNames]
    set filteredInconsistent {}
    foreach row $inconsistent {
        if {[lsearch -exact $participating [lindex $row 0]] >= 0} {
            lappend filteredInconsistent $row
        }
    }
    set inconsistent $filteredInconsistent

    set inconsistentNames {}
    set inconsistentDetails {}
    set inconsistentItems {}
    foreach row $inconsistent {
        set componentName [lindex $row 0]
        set reason [lindex $row 4]
        lappend inconsistentNames $componentName
        if {$reason eq ""} { set reason "无法读取完整的材料属性检查结果" }
        lappend inconsistentDetails "$componentName：$reason"
        if {$Step3Tree ne "" && [winfo exists $Step3Tree]} {
            foreach item [$Step3Tree children {}] {
                if {[lindex [$Step3Tree item $item -values] 0] eq $componentName} {
                    lappend inconsistentItems $item
                    break
                }
            }
        }
    }
    lappend inconsistentDetails {*}[::ThreeRodBendCheck::CheckMaterialBindings]
    # 页面检查及刷新后的结果判定共用最终检查的沙漏规则，忽略未使用项不能跳过引用错误。
    if {[catch {set hourglassIssues [::ThreeRodBendCheck::CheckMaterialHourglass]} message]} {
        lappend inconsistentDetails "沙漏控制检查失败：$message"
    } else {
        lappend inconsistentDetails {*}$hourglassIssues
    }
    if {[llength $inconsistentDetails] > 0} {
        set StepComplete(3) 0
        set StepWarning(3) 1
        if {[llength $inconsistentItems] > 0} {
            $Step3Tree selection set $inconsistentItems
            $Step3Tree see [lindex $inconsistentItems 0]
        }
        ::ThreeRodBendStep1::SetStatus \
            "组件材料属性存在问题：[join $inconsistentDetails {；}]。"
        ::ThreeRodBendStep1::RefreshNavigation
        return 0
    }

    set StepComplete(3) 1
    set StepWarning(3) 0
    ::ThreeRodBendStep1::SetStatus "所有组件材料属性检查通过，可以进入下一步。"
    ::ThreeRodBendStep1::RefreshNavigation
    ::ThreeRodBendStep1::ShowCheckSuccessDialog \
        step3CheckSuccess "所有组件材料属性检查通过，可以进入下一步。"
    return 1
}

proc ::ThreeRodBendStep1::GetUnusedMaterialEntities {} {
    # HyperMesh 2020 官方查询：考虑数据库引用关系，不只检查组件 propertyid。
    # 返回格式为 {实体类型 ID ...} 的列表；仅保留属性和材料，不操作其他实体。
    set unusedIds [dict create props {} mats {}]
    foreach group [hm_getunusedoremptyentities mode=unused outputmark=2] {
        set entityType [lindex $group 0]
        switch -- $entityType {
            properties { set entityType props }
            materials { set entityType mats }
        }
        if {![dict exists $unusedIds $entityType]} { continue }
        foreach id [lrange $group 1 end] {
            dict lappend unusedIds $entityType $id
        }
    }
    set result [dict create props {} mats {}]
    foreach entityType {props mats} {
        foreach id [lsort -integer -unique [dict get $unusedIds $entityType]] {
            set name [hm_getvalue $entityType id=$id dataname=name]
            dict lappend result $entityType [list $id $name]
        }
    }
    return $result
}

proc ::ThreeRodBendStep1::FilterIgnoredUnusedMaterialEntities {unused} {
    variable IgnoredUnusedMaterialEntities
    set remaining [dict create props {} mats {}]
    set ignored [dict create props {} mats {}]
    foreach type {props mats} {
        foreach entry [dict get $unused $type] {
            if {[dict exists $IgnoredUnusedMaterialEntities $type] &&
                [lsearch -exact [dict get $IgnoredUnusedMaterialEntities $type] $entry] >= 0} {
                dict lappend ignored $type $entry
            } else {
                dict lappend remaining $type $entry
            }
        }
    }
    foreach detail [::ThreeRodBendStep1::UnusedMaterialEntityDetails $ignored] {
        lappend ::ThreeRodBendStep1::IgnoredItemNotes(material) "已忽略：$detail"
    }
    return $remaining
}

proc ::ThreeRodBendStep1::UnusedMaterialEntityDetails {unused} {
    set details {}
    foreach {entityType label} {props 属性（pro） mats 材料（mat）} {
        set entries [dict get $unused $entityType]
        if {[llength $entries] == 0} { continue }
        set names {}
        foreach entry $entries {
            lassign $entry id name
            lappend names "$name (ID=$id)"
        }
        lappend details "未使用的${label}，共 [llength $entries] 个：[join $names {、}]"
    }
    return $details
}

proc ::ThreeRodBendStep1::CloseUnusedMaterialDialog {dialog answer} {
    set ::ThreeRodBendStep1::UnusedMaterialDialogAnswer $answer
    catch {grab release $dialog}
    destroy $dialog
}

proc ::ThreeRodBendStep1::ShowUnusedMaterialDialog {unused} {
    variable Window
    variable UnusedMaterialDialogAnswer
    set UnusedMaterialDialogAnswer no
    set dialog $Window.unusedMaterials
    catch {destroy $dialog}
    toplevel $dialog
    wm title $dialog "未使用的属性和材料"
    wm transient $dialog $Window
    wm minsize $dialog 560 300

    ttk::frame $dialog.body -padding 16
    pack $dialog.body -fill both -expand 1
    ttk::label $dialog.body.message -text "发现以下未使用项。可删除、忽略，或不忽略并返回处理。"
    pack $dialog.body.message -anchor w -pady {0 10}
    ttk::frame $dialog.body.list
    pack $dialog.body.list -fill both -expand 1
    text $dialog.body.list.text -width 85 -height 14 -wrap word \
        -yscrollcommand [list $dialog.body.list.scroll set]
    ttk::scrollbar $dialog.body.list.scroll -orient vertical \
        -command [list $dialog.body.list.text yview]
    pack $dialog.body.list.scroll -side right -fill y
    pack $dialog.body.list.text -side left -fill both -expand 1
    $dialog.body.list.text insert end \
        [join [::ThreeRodBendStep1::UnusedMaterialEntityDetails $unused] \n\n]
    $dialog.body.list.text configure -state disabled
    ttk::label $dialog.body.note -text "删除仅针对当前列出的未使用项；其他材料、属性及单元类型仍须检查通过。"
    pack $dialog.body.note -anchor w -pady 10
    ttk::frame $dialog.body.actions
    pack $dialog.body.actions -fill x
    ttk::button $dialog.body.actions.delete -text "删除未使用项" \
        -command [list ::ThreeRodBendStep1::CloseUnusedMaterialDialog $dialog delete]
    ttk::button $dialog.body.actions.ignore -text "忽略" \
        -command [list ::ThreeRodBendStep1::CloseUnusedMaterialDialog $dialog yes]
    ttk::button $dialog.body.actions.reject -text "不忽略" \
        -command [list ::ThreeRodBendStep1::CloseUnusedMaterialDialog $dialog no]
    pack $dialog.body.actions.delete -side left
    pack $dialog.body.actions.reject $dialog.body.actions.ignore -side right -padx {8 0}
    wm protocol $dialog WM_DELETE_WINDOW \
        [list ::ThreeRodBendStep1::CloseUnusedMaterialDialog $dialog no]
    bind $dialog <Escape> [list ::ThreeRodBendStep1::CloseUnusedMaterialDialog $dialog no]
    ::ThreeRodBendStep1::CenterWindow $dialog
    grab $dialog
    focus $dialog.body.actions.reject
    tkwait window $dialog
    ::ThreeRodBendStep1::FocusWizardWindow
    return $UnusedMaterialDialogAnswer
}

proc ::ThreeRodBendStep1::DeleteUnusedMaterialEntities {confirmedUnused} {
    # 每类删除前重新查询引用状态，只删除弹窗已列出且仍未使用的相同 ID/名称。
    # 先删属性再删材料；新出现的未使用项由刷新后的弹窗再次列出，不扩大删除范围。
    set errors {}
    foreach entityType {props mats} {
        if {[catch {
            set current [::ThreeRodBendStep1::GetUnusedMaterialEntities]
            set ids {}
            foreach entry [dict get $confirmedUnused $entityType] {
                if {[lsearch -exact [dict get $current $entityType] $entry] >= 0} {
                    lappend ids [lindex $entry 0]
                }
            }
            if {[llength $ids] > 0} {
                *createmark $entityType 1 {*}$ids
                *deletemark $entityType 1
            }
        } message]} {
            lappend errors "$entityType 删除失败：$message"
        }
    }
    if {[llength $errors] > 0} { error [join $errors \n] }
}

proc ::ThreeRodBendStep1::ConfirmUnusedMaterialEntities {unused} {
    variable Window
    variable IgnoredUnusedMaterialEntities
    set IgnoredUnusedMaterialEntities {}
    while {[llength [::ThreeRodBendStep1::UnusedMaterialEntityDetails $unused]] > 0} {
        set answer [::ThreeRodBendStep1::ShowUnusedMaterialDialog $unused]
        if {$answer eq "yes"} {
            set IgnoredUnusedMaterialEntities $unused
            return 1
        }
        if {$answer ne "delete"} { return 0 }
        if {[catch {
            ::ThreeRodBendStep1::DeleteUnusedMaterialEntities $unused
        } message]} {
            tk_messageBox -parent $Window -icon error -title "删除未使用项" -message $message
        }
        ::ThreeRodBendStep1::RefreshMaterialPropertyList
        if {[catch {set remaining [::ThreeRodBendStep1::GetUnusedMaterialEntities]} message]} {
            tk_messageBox -parent $Window -icon error -title "删除后检查失败" -message $message
            return 0
        }
        if {$remaining eq $unused} {
            tk_messageBox -parent $Window -icon warning -title "删除未使用项" \
                -message "未使用项仍然存在，尚未通过检查。请检查实体是否可删除，或选择忽略。"
        }
        set unused $remaining
    }
    return 1
}

proc ::ThreeRodBendStep1::CheckMaterialProperties {} {
    variable Step3Tree
    variable StepComplete
    variable StepWarning
    variable IgnoredUnusedMaterialEntities
    set IgnoredUnusedMaterialEntities {}

    if {[llength [info commands hm_getmark]] == 0 ||
        [llength [info commands *createmark]] == 0} {
        set StepComplete(3) 0
        set StepWarning(3) 1
        ::ThreeRodBendStep1::SetStatus "当前未连接 HyperMesh，无法检查材料属性。"
        ::ThreeRodBendStep1::RefreshNavigation
        return 0
    }
    if {[catch {::ThreeRodBendStep1::EnsureMaterialModuleLoaded} message]} {
        set StepComplete(3) 0
        set StepWarning(3) 1
        ::ThreeRodBendStep1::SetStatus $message
        ::ThreeRodBendStep1::RefreshNavigation
        return 0
    }

    # 快速模式：每个组件只采样首个单元，
    # 避免 scanCompElemTypes 逐单元查询带来的性能瓶颈。
    set inconsistent {}
    if {[catch {
        set inconsistent [::matManager::RunQuiet "检查材料属性中" {
            ::ThreeRodBendStep1::DetectMaterialInconsistencies
        }]
        set unused [::ThreeRodBendStep1::GetUnusedMaterialEntities]
    } message]} {
        set StepComplete(3) 0
        set StepWarning(3) 1
        ::ThreeRodBendStep1::SetStatus "检查材料属性失败：$message"
        ::ThreeRodBendStep1::RefreshNavigation
        return 0
    }
    if {![::ThreeRodBendStep1::RefreshMaterialPropertyList]} {
        set StepComplete(3) 0
        set StepWarning(3) 1
        ::ThreeRodBendStep1::RefreshNavigation
        return 0
    }
    if {![::ThreeRodBendStep1::ConfirmUnusedMaterialEntities $unused]} {
        set StepComplete(3) 0
        set StepWarning(3) 1
        ::ThreeRodBendStep1::SetStatus "存在未使用的属性或材料，未确认忽略，材料属性检查不通过。"
        ::ThreeRodBendStep1::RefreshNavigation
        return 0
    }
    return [::ThreeRodBendStep1::ReportMaterialInconsistencies $inconsistent]
}

proc ::ThreeRodBendStep1::GetMeshTargetComponents {} {
    variable Step2Tree
    set components {}
    if {$Step2Tree ne "" && [winfo exists $Step2Tree]} {
        foreach item [$Step2Tree selection] {
            lappend components [lindex [$Step2Tree item $item -values] 0]
        }
    }
    if {[llength $components] > 0} {
        return $components
    }

    variable Step1Tree
    if {$Step1Tree ne "" && [winfo exists $Step1Tree]} {
        foreach item [$Step1Tree children {}] {
            set values [$Step1Tree item $item -values]
            if {[lindex $values 1] eq "☑"} {
                lappend components [lindex $values 0]
            }
        }
    }
    return [lsort -dictionary -unique $components]
}

proc ::ThreeRodBendStep1::GetMeshTargetsByMethod {} {
    variable Step2Tree
    variable MeshMethod

    set targets [dict create]
    if {$Step2Tree eq "" || ![winfo exists $Step2Tree]} {
        return $targets
    }

    foreach item [$Step2Tree children {}] {
        set values [$Step2Tree item $item -values]
        if {[lindex $values 2] ne "☑"} {
            continue
        }
        set componentName [lindex $values 0]
        set method [string trim [lindex $values 3]]
        if {$method eq ""} {
            set method $MeshMethod
        }
        if {$method ne ""} {
            dict lappend targets $method $componentName
        }
    }
    return $targets
}

proc ::ThreeRodBendStep1::EnsureMeshScriptLoaded {method} {
    variable ScriptDir

    switch -- $method {
        "复杂四面体" {
            if {[llength [info commands ::NewTetmesh::RunStandardStep1]] == 0} {
                set scriptPath [file join $ScriptDir mesh NewTetmesh.tcl]
                if {![file isfile $scriptPath]} {
                    error "未找到复杂四面体网格脚本：$scriptPath"
                }
                ::ThreeRodBendStep1::SourceEmbeddedModule \
                    ::NewTetmesh::Embedded $scriptPath
            }
            if {[llength [info commands ::NewTetmesh::RunStandardStep1]] == 0} {
                error "复杂四面体网格脚本未提供可调用命令。"
            }
        }
        "FPC网格划分" {
            if {[llength [info commands ::FPCmesh::AutoButton]] == 0} {
                set scriptPath [file join $ScriptDir mesh fpcmesh.tcl]
                if {![file isfile $scriptPath]} {
                    error "未找到 FPC 网格脚本：$scriptPath"
                }
                ::ThreeRodBendStep1::SourceEmbeddedModule \
                    ::FPCmesh::Embedded $scriptPath
            }
            if {[llength [info commands ::FPCmesh::AutoButton]] == 0} {
                error "FPC 网格脚本未提供可调用命令。"
            }
        }
        "包络六面网格划分" {
            if {[llength [info commands ::Envelope::GenCompEnvelopeHex]] == 0} {
                set scriptPath [file join $ScriptDir mesh envelope.tcl]
                if {![file isfile $scriptPath]} {
                    error "未找到包络六面网格脚本：$scriptPath"
                }
                ::ThreeRodBendStep1::SourceEmbeddedModule \
                    ::Envelope::Embedded $scriptPath
            }
            if {[llength [info commands ::Envelope::GenCompEnvelopeHex]] == 0} {
                error "包络六面网格脚本未提供可调用命令。"
            }
        }
        default {
            error "未知网格划分方式：$method"
        }
    }
}

# 单个组件的网格质量检查：返回不合格单元个数，-1 表示读不到单元。
# 判据复用仓库内已验证的写法：
#   标记组件单元  *createmark elems 1 "by comp" $name（fpcmesh.tcl:674 同欣）
#   雄比检测   *elementtestjacobian elements 1 <阈值> 2 2 0（fpcmesh.tcl:679）
#   取不合格集  hm_getmark elements 2
# 阀值取 0.7：fpcmesh.tcl 与 envelope.tcl 的默认集比阈值均为 0.7，与仓库一致。
proc ::ThreeRodBendStep1::CountBadQualityElements {compName {jacobianThreshold 0.7}} {
    if {[llength [info commands hm_getmark]] == 0} { return -1 }
    if {[catch {*createmark elems 1 "by comp" $compName; set elems [hm_getmark elems 1]}]} {
        return -1
    }
    if {[llength $elems] == 0} { return -1 }
    if {[catch {
        *createmark elements 1 {*}$elems
        *createmark elements 2
        *elementtestjacobian elements 1 $jacobianThreshold 2 2 0 "  Jacobian  "
        set bad [hm_getmark elements 2]
        *clearmark elements 1
        *clearmark elements 2
    }]} {
        catch {*clearmark elements 1}
        catch {*clearmark elements 2}
        return -1
    }
    return [llength $bad]
}

# 读取组件的薄度（mm）。赋值写法参考 mat_pro.tcl:738 的 hm_getvalue props dataname=thickness。
# 读不到返回空字符串，由调用方回退到默认值。
proc ::ThreeRodBendStep1::GetComponentThickness {compName} {
    if {[llength [info commands hm_getmark]] == 0} { return "" }
    if {[catch {*createmark comps 1 $compName; set compIds [hm_getmark comps 1]}]} { return "" }
    if {[llength $compIds] == 0} { return "" }
    if {[catch {set propId [hm_getvalue comps id=[lindex $compIds 0] dataname=propertyid]}]} {
        return ""
    }
    if {$propId eq "" || $propId == 0} { return "" }
    if {[catch {set t [hm_getvalue props id=$propId dataname=thickness]}]} { return "" }
    return [string trim $t]
}

# 薄度方向层数 = 薄度 / 网格尺寸，向上取整，至少 1 层。
# 手写取整而不用 ceil()，避兏依赖 Tcl 版本。
proc ::ThreeRodBendStep1::ComputeThickLayers {thickness meshSize} {
    if {![string is double -strict $thickness] || ![string is double -strict $meshSize]} {
        return 1
    }
    if {[expr {double($meshSize)}] <= 0} { return 1 }
    set raw [expr {double($thickness) / double($meshSize)}]
    set n [expr {int($raw)}]
    if {$raw > $n} { incr n }
    if {$n < 1} { set n 1 }
    return $n
}

# FPC 网格划分前，按薄度与网格尺寸算出薄度方向层数写入 ::FPCmesh::thickLayers，
# 不再用面板里那个用户手填的值（fpcmesh.tcl:1168 的输入框）。
proc ::ThreeRodBendStep1::ApplyFpcThickLayers {compName} {
    if {[llength [info commands hm_getmark]] == 0} { return 1 }
    if {![info exists ::FPCmesh::meshSize]} { return 1 }
    set meshSize $::FPCmesh::meshSize
    set thickness [::ThreeRodBendStep1::GetComponentThickness $compName]
    if {$thickness eq ""} {
        # 读不到薄度时保持原值，不自作主张改成 1 层
        return $::FPCmesh::thickLayers
    }
    set layers [::ThreeRodBendStep1::ComputeThickLayers $thickness $meshSize]
    set ::FPCmesh::thickLayers $layers
    return $layers
}

# 打开指定划分方式的参数面板，只负责把界面起来，不执行划分。
# 面板入口：四面体 -> ::NewTetmesh::ShowPanel（NewTetmesh.tcl:3153）；
#           FPC      -> DropProcessFPCmesh（fpcmesh.tcl:1153）；
#           包络      -> DropProcessEnvelope（envelope.tcl:210）。
# 后两个是全局过程，在各自脚本 source 时定义，不带命名空间。
proc ::ThreeRodBendStep1::OpenMeshMethodPanel {method} {
    if {[llength [info commands hm_getmark]] == 0} {
        ::ThreeRodBendStep1::SetStatus "当前未连接 HyperMesh，无法打开划分界面。"
        return 0
    }
    if {[catch {::ThreeRodBendStep1::EnsureMeshScriptLoaded $method} err]} {
        ::ThreeRodBendStep1::SetStatus $err
        return 0
    }
    switch -- $method {
        "复杂四面体" {
            if {[catch {::NewTetmesh::ShowPanel} err]} {
                ::ThreeRodBendStep1::SetStatus "打开四面体划分界面失败：$err"
                return 0
            }
        }
        "FPC网格划分" {
            if {[llength [info commands DropProcessFPCmesh]] == 0} {
                ::ThreeRodBendStep1::SetStatus "FPC 网格脚本未提供界面入口 DropProcessFPCmesh。"
                return 0
            }
            if {[catch {DropProcessFPCmesh} err]} {
                ::ThreeRodBendStep1::SetStatus "打开 FPC 划分界面失败：$err"
                return 0
            }
        }
        "包络六面网格划分" {
            if {[llength [info commands DropProcessEnvelope]] == 0} {
                ::ThreeRodBendStep1::SetStatus "包络网格脚本未提供界面入口 DropProcessEnvelope。"
                return 0
            }
            if {[catch {DropProcessEnvelope} err]} {
                ::ThreeRodBendStep1::SetStatus "打开包络划分界面失败：$err"
                return 0
            }
        }
        default {
            ::ThreeRodBendStep1::SetStatus "未知网格划分方式：$method"
            return 0
        }
    }
    return 1
}

# 自动 Tie 前的组件筛选，第 4 步与第 5 步共用。
# 返回 dict：ready 可交给 AutoTieComponents 的；noMesh 存在但没网格；
# missing 模型里没这个名字。
# 理由：*detectandcreateface2facecontacts 靠组件上的节点定面，没网格或名字对不上时
# 它会报 the selected nodes did not define any faces 并中断整批。
proc ::ThreeRodBendStep1::PrepareAutoTie {complist} {
    set ready {}
    set readyIds {}
    set noMesh {}
    set missing {}
    foreach compName $complist {
        if {[catch {*createmark comps 1 $compName; set __ids [hm_getmark comps 1]}] ||
            [llength $__ids] == 0} {
            lappend missing $compName
            continue
        }
        lassign [::ThreeRodBendStep1::GetMeshElementTypes $compName] hasMesh __meshState
        if {$hasMesh} {
            lappend ready $compName
            # 同时收集 ID：手工路径（autoSelectComps / TieSegment）传给
            # TieAutomatic 的是 hm_getmark comps 1 得到的 ID，向导传的是名字，
            # 而 TieAutomatic 内部是 *createmark components 2 {*}$complist。
            # 这里统一成 ID，避开这一差异。
            lappend readyIds {*}$__ids
        } else {
            lappend noMesh $compName
        }
    }
    return [dict create ready $ready readyIds $readyIds noMesh $noMesh missing $missing]
}

# 把筛选结果组成一句警告；没有被跳过的组件时返回空字符串。
proc ::ThreeRodBendStep1::AutoTieSkipNotes {filterResult} {
    set notes {}
    dict with filterResult {}
    if {[llength $noMesh] > 0} {
        lappend notes "跳过无网格组件（请先在第 2 步划分）：[join $noMesh {、}]"
    }
    if {[llength $missing] > 0} {
        lappend notes "跳过模型中不存在的组件（名字可能已改）：[join $missing {、}]"
    }
    return [join $notes "\n"]
}

proc ::ThreeRodBendStep1::RunMeshDivision {} {
    variable StepComplete
    variable StepWarning

    set targets [::ThreeRodBendStep1::GetMeshTargetsByMethod]
    if {[dict size $targets] == 0} {
        ::ThreeRodBendStep1::SetStatus "请先勾选需要划分网格的组件。"
        return 0
    }
    if {[llength [info commands hm_getmark]] == 0} {
        ::ThreeRodBendStep1::SetStatus "当前未连接 HyperMesh，无法执行网格划分。"
        return 0
    }

    # 只对当前没有网格的组件执行划分。已有网格的跳过并汇总告知，
    # 避免重复划分把已有网格覆盖掉（各划分脚本都是整体重划，不是增量补网）。
    set alreadyMeshed {}
    dict for {method components} $targets {
        set todo {}
        foreach comp $components {
            lassign [::ThreeRodBendStep1::GetMeshElementTypes $comp] hasMesh __meshStatus
            if {$hasMesh} {
                lappend alreadyMeshed $comp
            } else {
                lappend todo $comp
            }
        }
        if {[llength $todo] > 0} {
            dict set targets $method $todo
        } else {
            dict unset targets $method
        }
    }
    if {[dict size $targets] == 0} {
        if {[llength $alreadyMeshed] > 0} {
            ::ThreeRodBendStep1::SetStatus "勾选的组件均已有网格，无需划分：[join [lsort -unique $alreadyMeshed] {、}]"
        } else {
            ::ThreeRodBendStep1::SetStatus "没有需要划分网格的组件。"
        }
        return 0
    }

    # 逐个组件调用：某个组件失败不影响其余组件继续划分，
    # 失败原因先记录，全部结束后统一汇总。
    # 分割过程中阻止弹窗（写法取自 3bar.tcl:957 的批量导出），
    # 否则单个组件的提示框会阻塞后续组件。
    catch {*setoption block_messages=1}
    set total 0
    set doneCount 0
    set failedList {}
    set qualityBadList {}
    dict for {method components} $targets {
        if {[catch {::ThreeRodBendStep1::EnsureMeshScriptLoaded $method} loadErr]} {
            foreach comp $components {
                incr total
                lappend failedList "$comp（$loadErr）"
            }
            continue
        }
        foreach comp $components {
            incr total
            if {[catch {
                switch -- $method {
                    "复杂四面体" {
                        ::ThreeRodBendStep1::WithTemporaryVariables [list \
                            ::NewTetmesh::Embedded 1 \
                            ::NewTetmesh::selectCompList [list $comp] \
                            ::NewTetmesh::cornerRefinementEnabled 0] {
                            ::NewTetmesh::RunStandardStep1
                        }
                    }
                    "FPC网格划分" {
                        set currentThickLayers 1
                        if {[info exists ::FPCmesh::thickLayers]} {
                            set currentThickLayers $::FPCmesh::thickLayers
                        }
                        ::ThreeRodBendStep1::WithTemporaryVariables [list \
                            ::FPCmesh::selectCompList [list $comp] \
                            ::FPCmesh::thickLayers $currentThickLayers] {
                            # 层数按该组件的厚度与网格尺寸现算，向上取整。
                            ::ThreeRodBendStep1::ApplyFpcThickLayers $comp
                            ::FPCmesh::AutoButton
                        }
                    }
                    "包络六面网格划分" {
                        ::ThreeRodBendStep1::WithTemporaryVariables [list \
                            ::Envelope::selectEnvCompList [list $comp]] {
                            ::Envelope::GenCompEnvelopeHex [list $comp]
                        }
                    }
                }
            } meshErr]} {
                lappend failedList "$comp（$meshErr）"
                continue
            }
            incr doneCount
            # 质量不合格也保留网格，只记录不回滚，
            # 因为删掉就没网格了，还要重新划一遍。
            set badCount [::ThreeRodBendStep1::CountBadQualityElements $comp]
            if {$badCount > 0} {
                lappend qualityBadList "$comp（$badCount 个单元）"
            }
        }
    }
    catch {*setoption block_messages=0}

    set StepComplete(2) 0
    set StepWarning(2) 0
    # 划分结束后自动刷新表格，看到最新的网格状态与质量结果。
    ::ThreeRodBendStep1::RefreshMeshList 1

    set details {}
    dict for {method components} $targets {
        lappend details "$method：[join $components {、}]"
    }
    if {[llength $alreadyMeshed] > 0} {
        lappend details "已跳过（已有网格）：[join [lsort -unique $alreadyMeshed] {、}]"
    }
    if {[llength $failedList] > 0} {
        lappend details "划分失败：[join $failedList {；}]"
    }
    if {[llength $qualityBadList] > 0} {
        lappend details "质量未通过（已保留）：[join $qualityBadList {、}]"
    }

    set summary "已完成 $doneCount/$total 网格划分，其中 [llength $qualityBadList] 个组件网格质量未通过检查（已保留）"
    if {[llength $details] > 0} {
        append summary "。[join $details {；}]"
    }
    append summary "。请点击“检查网格”。"
    ::ThreeRodBendStep1::SetStatus $summary
    return 1
}

proc ::ThreeRodBendStep1::SetStatus {message} {
    set ::ThreeRodBendStep1::StatusText $message
}

proc ::ThreeRodBendStep1::AssignSelectedRole {role} {
    variable Step1Tree
    variable StepComplete
    variable MetalComponent
    variable PlasticComponent
    set selection [$Step1Tree selection]
    if {[llength $selection] != 1} {
        ::ThreeRodBendStep1::SetStatus "请先在组件表格中选择一个组件。"
        return
    }
    set values [$Step1Tree item [lindex $selection 0] -values]
    set componentName [lindex $values 0]
    if {$role eq "METAL"} {
        set MetalComponent $componentName
        ::ThreeRodBendStep1::SetStatus "已在界面原型中指定金属中框：$componentName"
    } else {
        set PlasticComponent $componentName
        ::ThreeRodBendStep1::SetStatus "已在界面原型中指定塑胶中框：$componentName"
    }
    set StepComplete(1) 0
    ::ThreeRodBendStep1::RefreshNavigation
}

proc ::ThreeRodBendStep1::ValidateMidComponentSelection {} {
    variable Step1Tree
    variable MetalComponent
    variable PlasticComponent

    set selectedNames [dict create \
        METAL [string trim $MetalComponent] \
        PLASTIC [string trim $PlasticComponent]]
    set errors {}
    set tableNames {}
    if {$Step1Tree ne "" &&
        [llength [info commands winfo]] > 0 &&
        [winfo exists $Step1Tree]} {
        foreach item [$Step1Tree children {}] {
            lappend tableNames [lindex [$Step1Tree item $item -values] 0]
        }
    }

    foreach role {METAL PLASTIC} {
        set componentName [dict get $selectedNames $role]
        set roleLabel [expr {$role eq "METAL" ? "金属中框" : "塑胶中框"}]
        if {$componentName eq ""} {
            lappend errors "$roleLabel未选择"
        } elseif {[::ThreeRodBendStep1::IsBuiltInRodComponent $componentName]} {
            lappend errors "$roleLabel不能选择内置杆组件"
        } elseif {[lsearch -exact $tableNames $componentName] < 0} {
            lappend errors "$roleLabel组件不存在于当前组件列表"
        }
    }

    if {[dict get $selectedNames METAL] ne "" &&
        [dict get $selectedNames METAL] eq [dict get $selectedNames PLASTIC]} {
        lappend errors "金属中框和塑胶中框不能选择同一个组件"
    }

    if {[llength $errors] > 0} {
        return [list 0 "请先完成中框组件选择：[join $errors {；}]。"]
    }
    return [list 1 ""]
}

proc ::ThreeRodBendStep1::ToggleParticipation {tree x y} {
    set row [$tree identify item $x $y]
    set column [$tree identify column $x $y]
    if {$row eq "" || $column ne "#2"} {
        return
    }

    set values [$tree item $row -values]
    set participation [lindex $values 1]
    if {$participation eq "☑"} {
        set participation "☐"
    } else {
        set participation "☑"
    }
    lset values 1 $participation
    $tree item $row -values $values
    ::ThreeRodBendStep1::RefreshDependentComponentTables
    ::ThreeRodBendStep1::SetStatus \
        "已将组件“[lindex $values 0]”设置为[expr {$participation eq "☑" ? "参与计算" : "不参与计算"}]。"
    return
}

proc ::ThreeRodBendStep1::ToggleSelectedParticipation {tree} {
    set selection [$tree selection]
    if {[llength $selection] != 1} {
        return
    }
    set row [lindex $selection 0]
    set values [$tree item $row -values]
    set participation [lindex $values 1]
    if {$participation ni [list "☑" "☐"]} {
        return
    }
    if {$participation eq "☑"} {
        set participation "☐"
    } else {
        set participation "☑"
    }
    lset values 1 $participation
    $tree item $row -values $values
    ::ThreeRodBendStep1::RefreshDependentComponentTables
    ::ThreeRodBendStep1::SetStatus \
        "已将组件“[lindex $values 0]”设置为[expr {$participation eq "☑" ? "参与计算" : "不参与计算"}]。"
    return
}

proc ::ThreeRodBendStep1::OpenRenameDialog {} {
    variable Window
    variable Step1Tree
    variable RenameItem
    variable RenameOldName
    variable RenameComponentId
    variable RenamePrefix
    variable RenameMeshShort
    variable RenameMaterialShort

    set selection [$Step1Tree selection]
    if {[llength $selection] != 1} {
        ::ThreeRodBendStep1::SetStatus "请先在组件表格中选择一个组件。"
        return
    }
    set RenameItem [lindex $selection 0]
    set values [$Step1Tree item $RenameItem -values]
    set RenameOldName [lindex $values 0]
    set RenameComponentId ""
    if {[llength [info commands hm_getvalue]] > 0} {
        catch {
            set RenameComponentId \
                [hm_getvalue comps name=$RenameOldName dataname=id]
        }
    }
    set parts [split $RenameOldName "-"]
    if {[llength $parts] >= 3} {
        set RenamePrefix [join [lrange $parts 0 end-2] "-"]
        set RenameMeshShort [lindex $parts end-1]
        set RenameMaterialShort [lindex $parts end]
    } else {
        set RenamePrefix $RenameOldName
        set RenameMeshShort "TM"
        set RenameMaterialShort ""
    }

    set dialog $Window.renameDialog
    catch {destroy $dialog}
    toplevel $dialog
    wm title $dialog "修改组件名称 - 界面原型"
    wm transient $dialog $Window
    wm resizable $dialog 0 0
    grab $dialog

    ttk::frame $dialog.body -padding 18
    pack $dialog.body -fill both -expand 1
    grid columnconfigure $dialog.body 1 -weight 1
    ttk::label $dialog.body.oldLabel -text "当前名称："
    ttk::label $dialog.body.old -text $RenameOldName -font {"Microsoft YaHei UI" 9 bold}
    ttk::label $dialog.body.prefixLabel -text "保留前缀："
    ttk::entry $dialog.body.prefix -textvariable ::ThreeRodBendStep1::RenamePrefix -width 42
    ttk::label $dialog.body.meshLabel -text "网格简称："
    ttk::entry $dialog.body.mesh -textvariable ::ThreeRodBendStep1::RenameMeshShort
    ttk::label $dialog.body.materialLabel -text "材料简称："
    ttk::entry $dialog.body.material -textvariable ::ThreeRodBendStep1::RenameMaterialShort
    ttk::separator $dialog.body.sep -orient horizontal
    ttk::label $dialog.body.previewLabel -text "新名称预览："
    ttk::label $dialog.body.preview -textvariable ::ThreeRodBendStep1::RenamePreview \
        -foreground "#175CD3" -font {"Microsoft YaHei UI" 10 bold}
    ttk::button $dialog.body.cancel -text "取消" -command [list destroy $dialog]
    ttk::button $dialog.body.confirm -text "确认修改" \
        -command [list ::ThreeRodBendStep1::RunOperation \
            "修改组件名称" \
            [list ::ThreeRodBendStep1::ApplyRenamePreview $dialog]]

    grid $dialog.body.oldLabel -row 0 -column 0 -sticky e -padx 6 -pady 7
    grid $dialog.body.old -row 0 -column 1 -sticky w -padx 6 -pady 7
    grid $dialog.body.prefixLabel -row 1 -column 0 -sticky e -padx 6 -pady 7
    grid $dialog.body.prefix -row 1 -column 1 -sticky ew -padx 6 -pady 7
    grid $dialog.body.meshLabel -row 2 -column 0 -sticky e -padx 6 -pady 7
    grid $dialog.body.mesh -row 2 -column 1 -sticky ew -padx 6 -pady 7
    grid $dialog.body.materialLabel -row 3 -column 0 -sticky e -padx 6 -pady 7
    grid $dialog.body.material -row 3 -column 1 -sticky ew -padx 6 -pady 7
    grid $dialog.body.sep -row 4 -column 0 -columnspan 2 -sticky ew -pady 10
    grid $dialog.body.previewLabel -row 5 -column 0 -sticky e -padx 6 -pady 7
    grid $dialog.body.preview -row 5 -column 1 -sticky w -padx 6 -pady 7
    grid $dialog.body.cancel -row 6 -column 0 -pady {14 0}
    grid $dialog.body.confirm -row 6 -column 1 -sticky e -pady {14 0}

    foreach widget [list $dialog.body.prefix $dialog.body.mesh $dialog.body.material] {
        bind $widget <KeyRelease> ::ThreeRodBendStep1::UpdateRenamePreview
    }
    ::ThreeRodBendStep1::UpdateRenamePreview
    ::ThreeRodBendStep1::CenterWindow $dialog
    focus $dialog.body.material
}

proc ::ThreeRodBendStep1::UpdateRenamePreview {} {
    variable RenamePrefix
    variable RenameMeshShort
    variable RenameMaterialShort
    variable RenamePreview
    set prefix [string trim $RenamePrefix " -"]
    set mesh [string trim $RenameMeshShort " -"]
    set material [string trim $RenameMaterialShort " -"]
    set RenamePreview "$prefix-$mesh-$material"
}

proc ::ThreeRodBendStep1::ApplyRenamePreview {dialog} {
    variable Step1Tree
    variable StepComplete
    variable RenameItem
    variable RenameOldName
    variable RenameComponentId
    variable RenamePreview
    variable RenameMeshShort
    variable RenameMaterialShort
    variable MetalComponent
    variable PlasticComponent

    ::ThreeRodBendStep1::UpdateRenamePreview
    set prefix [string trim $::ThreeRodBendStep1::RenamePrefix " -"]
    set mesh [string trim $RenameMeshShort " -"]
    set material [string trim $RenameMaterialShort " -"]
    if {$prefix eq "" || ![regexp {^[A-Za-z0-9_]+$} $mesh] ||
        ![regexp {^[A-Za-z0-9_]+$} $material]} {
        tk_messageBox -parent $dialog -icon warning -title "名称不完整" \
            -message "前缀不能为空；网格简称和材料简称只允许字母、数字、下划线。"
        return
    }

    if {[catch {
        ::ThreeRodBendStep1::SyncComponentName \
            $RenameOldName $RenamePreview $RenameComponentId
    } message options]} {
        tk_messageBox -parent $dialog -icon error -title "组件改名失败" \
            -message $message
        return
    }

    set values [$Step1Tree item $RenameItem -values]
    lset values 0 $RenamePreview
    lset values 2 $mesh
    lset values 3 $material
    lset values 4 "待检查"
    $Step1Tree item $RenameItem -values $values
    ::ThreeRodBendStep1::UpdateComponentReferences \
        $RenameOldName $RenamePreview $mesh $material
    if {$MetalComponent eq $RenameOldName} { set MetalComponent $RenamePreview }
    if {$PlasticComponent eq $RenameOldName} { set PlasticComponent $RenamePreview }
    set StepComplete(1) 0
    destroy $dialog
    ::ThreeRodBendStep1::RefreshDependentComponentTables
    ::ThreeRodBendStep1::SetStatus \
        "已更新组件名称：$RenameOldName → $RenamePreview，请重新检查。"
    ::ThreeRodBendStep1::RefreshNavigation
    # RunOperation 解锁主窗口后再恢复焦点，避免在操作锁定期间抢焦点失败。
    set ::ThreeRodBendStep1::RenameFocusPending 1
}

proc ::ThreeRodBendStep1::SyncComponentName {oldName newName {componentId ""}} {
    if {$oldName eq $newName} {
        return
    }
    if {[llength [info commands hm_getvalue]] == 0 ||
        [llength [info commands *setvalue]] == 0} {
        return
    }

    if {$componentId eq ""} {
        if {[catch {
            set componentId [hm_getvalue comps name=$oldName dataname=id]
        } message options]} {
            return -options $options "无法找到组件“$oldName”，未同步组件名称：$message"
        }
    }
    if {[llength $componentId] != 1 || [lindex $componentId 0] == 0} {
        error "无法唯一确定组件“$oldName”，未同步组件名称。"
    }
    set componentId [lindex $componentId 0]

    set existingId ""
    if {![catch {
        set existingId [hm_getvalue comps name=$newName dataname=id]
    }]} {
        if {[llength $existingId] > 1} {
            error "目标名称“$newName”已被多个组件占用。"
        }
        if {[llength $existingId] == 1 &&
            [lindex $existingId 0] != 0 &&
            [lindex $existingId 0] != $componentId} {
            error "目标名称“$newName”已被其他组件占用。"
        }
    }

    if {[catch {
        *setvalue comps id=$componentId name=$newName
    } message options]} {
        return -options $options "组件“$oldName”改名失败：$message"
    }
    if {![catch {
        set liveName [string trim \
            [hm_getvalue comps id=$componentId dataname=name]]
    }] && $liveName ne $newName} {
        error "组件改名后校验失败，当前名称仍为“$liveName”。"
    }
}

proc ::ThreeRodBendStep1::ShowStep1CheckSuccessDialog {} {
    ::ThreeRodBendStep1::ShowCheckSuccessDialog \
        step1CheckSuccess "组件命名和中框组件选择均已检查通过，可以进入下一步。"
}

proc ::ThreeRodBendStep1::ShowStep2CheckSuccessDialog {} {
    ::ThreeRodBendStep1::ShowCheckSuccessDialog \
        step2CheckSuccess "所有参与计算组件均已存在网格，可以进入下一步。"
}

proc ::ThreeRodBendStep1::ShowCheckSuccessDialog {dialogName message} {
    variable Window
    set dialog $Window.$dialogName
    catch {destroy $dialog}
    toplevel $dialog
    wm title $dialog "检查完成"
    wm transient $dialog $Window
    wm resizable $dialog 0 0

    ttk::frame $dialog.body -style WizardDialog.TFrame -padding 20
    pack $dialog.body -fill both -expand 1
    ttk::label $dialog.body.message \
        -text $message \
        -style WizardDialog.TLabel -justify left -anchor w
    ttk::frame $dialog.body.actions -style WizardDialog.TFrame
    ttk::button $dialog.body.actions.stay -text "留在当前步骤" \
        -style WizardDialog.TButton -width 12 \
        -command [list ::ThreeRodBendStep1::CloseStep1CheckSuccessDialog $dialog]
    ttk::button $dialog.body.actions.next -text "进入下一步" \
        -style WizardDialog.TButton -width 12 \
        -command [list ::ThreeRodBendStep1::ContinueToNextStepFromDialog $dialog]
    pack $dialog.body.message -fill x -pady {0 18}
    pack $dialog.body.actions -fill x
    pack $dialog.body.actions.next $dialog.body.actions.stay \
        -side right -padx {8 0}

    wm protocol $dialog WM_DELETE_WINDOW \
        [list ::ThreeRodBendStep1::CloseStep1CheckSuccessDialog $dialog]
    ::ThreeRodBendStep1::CenterWindow $dialog
    grab $dialog
    focus $dialog.body.actions.next
}

proc ::ThreeRodBendStep1::CloseStep1CheckSuccessDialog {dialog} {
    catch {grab release $dialog}
    catch {destroy $dialog}
}

proc ::ThreeRodBendStep1::ContinueToNextStepFromDialog {dialog} {
    ::ThreeRodBendStep1::CloseStep1CheckSuccessDialog $dialog
    ::ThreeRodBendStep1::NextStep
}

proc ::ThreeRodBendStep1::UpdateComponentReferences {oldName newName mesh material} {
    variable Step2Tree
    variable Step3Tree
    variable Step4Tree

    if {$Step2Tree ne "" && [winfo exists $Step2Tree]} {
        foreach item [$Step2Tree children {}] {
            set values [$Step2Tree item $item -values]
            if {[lindex $values 0] eq $oldName} {
                lset values 0 $newName
                $Step2Tree item $item -values $values
            }
        }
    }

    if {$Step3Tree ne "" && [winfo exists $Step3Tree]} {
        foreach item [$Step3Tree children {}] {
            set values [$Step3Tree item $item -values]
            if {[lindex $values 0] eq $oldName} {
                lset values 0 $newName
                lset values 1 $material
                $Step3Tree item $item -values $values
            }
        }
    }

    if {$Step4Tree ne "" && [winfo exists $Step4Tree]} {
        foreach item [$Step4Tree children {}] {
            set values [$Step4Tree item $item -values]
            if {[lindex $values 0] eq $oldName} {
                lset values 0 $newName
            }
            if {[lindex $values 1] eq $oldName} {
                lset values 1 $newName
            }
            $Step4Tree item $item -values $values
        }
    }
}

proc ::ThreeRodBendStep1::UpdateTreeComponentName {tree oldName newName} {
    if {$tree eq "" || ![winfo exists $tree]} { return }
    foreach item [$tree children {}] {
        set values [$tree item $item -values]
        if {[lindex $values 0] eq $oldName} {
            lset values 0 $newName
            $tree item $item -values $values
        }
    }
}

proc ::ThreeRodBendStep1::AddConnectionPreview {} {
    variable Step4Tree
    variable ConnectionA
    variable ConnectionB
    variable ConnectionType
    variable ConnectionRelation
    if {$ConnectionA eq "" || $ConnectionB eq ""} {
        ::ThreeRodBendStep1::SetStatus "请先选择组件 A 和组件 B。"
        return
    }
    if {$ConnectionA eq $ConnectionB} {
        ::ThreeRodBendStep1::SetStatus "组件 A 和组件 B 不能相同。"
        return
    }
    $Step4Tree insert {} end -values \
        [list $ConnectionA $ConnectionB $ConnectionType $ConnectionRelation "! 未创建"]
    ::ThreeRodBendStep1::SetStatus "已添加连接清单项，尚未修改模型。"
}

proc ::ThreeRodBendStep1::DeleteSelectedConnection {} {
    variable Step4Tree
    set selection [$Step4Tree selection]
    if {[llength $selection] == 0} {
        ::ThreeRodBendStep1::SetStatus "请先选择需要从清单删除的连接。"
        return
    }
    foreach item $selection {
        $Step4Tree delete $item
    }
    ::ThreeRodBendStep1::SetStatus "已从界面清单移除选中连接，未修改模型。"
}

proc ::ThreeRodBendStep1::SelectExportDirectory {} {
    variable ExportDirectory
    set initialPath [string trim $ExportDirectory]
    if {$initialPath eq ""} {
        catch {set initialPath [string trim [hm_info currentfile]]}
    }
    set initialDir [pwd]
    set initialFile "filename.hm"
    if {$initialPath ne ""} {
        set initialDir [file dirname $initialPath]
        set initialFile [file tail $initialPath]
    }
    set hmFile [tk_getSaveFile -title "选择HM文件保存位置" \
        -initialdir $initialDir -initialfile $initialFile \
        -defaultextension ".hm" \
        -filetypes {{"HyperMesh 文件" {.hm}} {"所有文件" {*.*}}}]
    if {$hmFile ne ""} {
        set ::ThreeRodBendStep1::ExportDirectory $hmFile
    }
    # refocus wizard window after file dialog closes
    if {[winfo exists $::ThreeRodBendStep1::Window]} {
        raise $::ThreeRodBendStep1::Window
        focus -force $::ThreeRodBendStep1::Window
    }
}

# 把对话框居中到向导主窗口上。
#
# 原来这里是"相对屏幕、单趟定位、用 winfo width"，三个毛病：
#   1. 按屏幕居中：主窗口在副屏时，对话框会跑到主屏中央，离它要修饰的窗口一整块屏幕。
#   2. 单趟定位：`wm geometry +x+y` 定位的是窗口**框架**（含标题栏和边框），
#      而 winfo width/height 读的是**客户区**。两者差一个边框，于是实际落点
#      总是偏右下约 (边框宽, 标题栏高)——实测 x 偏 8、y 偏 31。
#   3. 窗口已经显示之后才移动，用户会看到它先在左上角闪一下再跳到中间。
#
# 现在的做法与落球/跌落的 UI::CenterDialog 是同一套（见下面那段注释）：
#   - 先 withdraw，位置算完再 deiconify，不闪；
#   - 尺寸取 max(minsize, 请求尺寸)，避免算出比实际更小的框；
#   - 钳到屏幕内，副屏关掉或分辨率变小时不会把对话框推到看不见的地方；
#   - **两趟定位**：第一趟按目标写 geometry，再读回 rootx/rooty 看框架实际落在哪，
#     用差值反推第二趟该写什么。这样不必知道边框有多厚，任何主题下都准。
#
# 为什么三杆自己有一份而不复用落球那份：三杆是独立单文件，用户会直接 source
# 3bar_step1.tcl 单独运行，那时 BallDropWizard 目录根本没加载。
# 三份实现的核心算法必须一致，由 tests/threerod_dialogs.tcl 的绊线锁住。
proc ::ThreeRodBendStep1::CenterWindow {window} {
    variable Window
    # 父窗口不在（独立运行的某些路径）时退回屏幕居中，总比不定位好。
    set parent $Window
    if {$parent eq "" || ![winfo exists $parent]} {
        update idletasks
        lassign [wm minsize $window] minWidth minHeight
        set width [expr {max($minWidth,[winfo reqwidth $window])}]
        set height [expr {max($minHeight,[winfo reqheight $window])}]
        set x [expr {([winfo screenwidth $window]-$width)/2}]
        set y [expr {([winfo screenheight $window]-$height)/2}]
        wm geometry $window "+$x+$y"
        return
    }
    wm withdraw $window
    update idletasks
    lassign [wm minsize $window] minWidth minHeight
    set width [expr {max($minWidth,[winfo reqwidth $window])}]
    set height [expr {max($minHeight,[winfo reqheight $window])}]
    set targetX [expr {[winfo rootx $parent]+([winfo width $parent]-$width)/2}]
    set targetY [expr {[winfo rooty $parent]+([winfo height $parent]-$height)/2}]
    set targetX [expr {max(0,min($targetX,[winfo screenwidth $window]-$width))}]
    set targetY [expr {max(0,min($targetY,[winfo screenheight $window]-$height))}]
    wm geometry $window ${width}x${height}+$targetX+$targetY
    wm deiconify $window
    update idletasks
    set posX [expr {max(0,$targetX+$targetX-[winfo rootx $window])}]
    set posY [expr {max(0,$targetY+$targetY-[winfo rooty $window])}]
    wm geometry $window +$posX+$posY
    update idletasks
}

proc ::ThreeRodBendStep1::RunningStandalone {} {
    if {![info exists ::argv0] || [info script] eq ""} { return 0 }
    set scriptPath ""
    set executablePath ""
    catch {set scriptPath [file normalize [info script]]}
    catch {set executablePath [file normalize $::argv0]}
    return [expr {$scriptPath ne "" && [string equal -nocase $scriptPath $executablePath]}]
}

# 从 *createbutton 的 EvalTcl 、或命令窗口 source 本文件时，都要能拉起界面。
# 早先用的 RunningStandalone 只在“把本文件当主脚本跑”时为真
# （[info script] 等于 $::argv0），被 source 时为偏；于是按钮点下去只定义了过程、
# 界面不出现。判据改成与 3bar.tcl:3588 一致的“未被嵌入加载”形式。
# 只想加载不弹界面的场合（被其它脚本 source），先设
#   set ::THREERODSTEP1_NO_AUTOOPEN 1
# 放在全局而不是命名空间里：命名空间要等本文件 source 完才存在，
# 调用方来不及提前设。
if {![info exists ::THREERODSTEP1_NO_AUTOOPEN] || !$::THREERODSTEP1_NO_AUTOOPEN} {
    after 0 Create3BarStep1UI
}
