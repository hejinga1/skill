
if {![info exists ::__THREEBAR_UTF8_RELOADED__] && [info script] ne ""} {
    set ::__THREEBAR_UTF8_RELOADED__ 1
    set __tb_rc [catch {source -encoding utf-8 [info script]} __tb_msg]
    unset -nocomplain ::__THREEBAR_UTF8_RELOADED__
    if {$__tb_rc} { error $__tb_msg }
    return
}
encoding system utf-8

# ParamChangeOption: 参数修改开关
#   1 = 允许修改工况设置中的全部选项
#   0 = 锁定工况设置中的全部选项
if {![info exists ::ParamChangeOption] &&
	(![info exists ::ThreeRodBend::Embedded] || !$::ThreeRodBend::Embedded)} {
	set ::ParamChangeOption 0
}

namespace eval ::ThreeRodBend {
	variable ScriptDir [file dirname [file normalize [info script]]]
	variable HypermeshIniPath [file join $ScriptDir "hypermesh.ini"]
}

proc ::ThreeRodBend::ReadPathConfigFile {path} {
	set handle [open $path rb]
	set bytes [read $handle]
	close $handle
	if {[string range $bytes 0 2] eq "\xEF\xBB\xBF"} {
		set bytes [string range $bytes 3 end]
	}
	set text [encoding convertfrom utf-8 $bytes]
	if {[encoding convertto utf-8 $text] ne $bytes} {
		set text [encoding convertfrom cp936 $bytes]
	}
	return [string trim $text]
}

set ::ThreeRodBend::hypermeshpath ""
if {[file exists $::ThreeRodBend::HypermeshIniPath]} {
	catch {
		set ::ThreeRodBend::hypermeshpath \
			[::ThreeRodBend::ReadPathConfigFile $::ThreeRodBend::HypermeshIniPath]
	}
}

namespace eval ::ThreeRodBend {
	variable hypermeshpath [string trim $hypermeshpath]
	variable MassFrequence 1
	variable CohesiveCriterion "QUADS"
	variable CohesiveNormalStress 50
	variable CohesiveShearStress1 60
	variable CohesiveShearStress2 60
	variable CohesiveMixedMode "BK"
	variable CohesiveFractureEnergy ""
	variable CohesivePower 2.0
	variable CohesiveNormalFractureEnergy 0.1
	variable CohesiveShearFractureEnergy1 0.15
	variable CohesiveShearFractureEnergy2 0.15
	variable CohesivePairs {}
	variable PreserveExistingMaterials 0
	variable Supportminlist [list]
	variable Supportmaxlist [list]
	variable LoadSet "跨距"
	variable LoadDis 140
	variable LoadType "加载位移"
	variable LoadValue 8
	variable LoadList {"FRONT" "BACK"}
	variable RodDiameter 6
	variable AutoMetalComp ""
	variable AutoPlasticComp ""
	variable MetalMaterialShortName "AL6013"
	variable PlasticMaterialShortName "PBT40GCOH"
	variable MaterialMappingPath [file join $ScriptDir "Mat/MaterialMapping.csv"]
	variable MaterialLibraryPath [file join $ScriptDir "Mat/ExplicitMat"]
	variable AutoTieTolerance 0.1
	variable AbaqusCpus 16
	variable ParallelSubmit 0
	variable AbaqusLauncherIniPath [file join $ScriptDir "abaqus.ini"]
	variable AbaqusLauncherFallbacks [list \
		{D:\soft\ABAQUS\SIMULIA\EstProducts\2022\win_b64\resources\install\cmdDirFeature\launcher.bat} \
		{D:\SIMULIA2022\Abaqus\Commands\abaqus.bat}]
}

proc ::ThreeRodBend::SourceEmbeddedModule {embeddedVariable scriptPath} {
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
	return $result
}

proc ::ThreeRodBend::WithTemporaryVariables {assignments script} {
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

proc ::ThreeRodBend::AbaqusLauncherCandidates {} {
	set candidates {}
	if {[file exists $::ThreeRodBend::AbaqusLauncherIniPath]} {
		catch {
			foreach line [split [::ThreeRodBend::ReadPathConfigFile \
					$::ThreeRodBend::AbaqusLauncherIniPath] "\n"] {
				set line [string trim $line]
				if {$line ne "" && [string index $line 0] ne "#"} {
					lappend candidates $line
				}
			}
		}
	}
	if {[llength $candidates] == 0} {
		set candidates $::ThreeRodBend::AbaqusLauncherFallbacks
	}
	return $candidates
}

proc Create3BarUI {} {
    if {[winfo exists .manager] || [winfo exists .ballimpact]} {
        tk_messageBox -icon warning -title "提示" -message "已有其它工具窗口打开，请先关闭后再打开本工具。"
        return
    }
    catch {destroy .threeRodBend}
    toplevel .threeRodBend
    wm title .threeRodBend "三杆弯工具"
    wm geometry .threeRodBend "1000x870"

    frame .threeRodBend.f1 -relief groove -bd 2
    label .threeRodBend.f1.title -text "三杆弯工况设置" -font {"SimHei" 10 bold} -anchor w
    pack .threeRodBend.f1.title -anchor w -padx 10 -pady 6
    pack .threeRodBend.f1 -side top -fill x -padx 12 -pady 8

    frame .threeRodBend.f1.row
    frame .threeRodBend.f1.row.left
    frame .threeRodBend.f1.row.right
    pack .threeRodBend.f1.row.left .threeRodBend.f1.row.right -side left -fill x -expand 1 -padx 10
    pack .threeRodBend.f1.row -fill x -padx 10 -pady 5

	frame .threeRodBend.f1.row.left.w
    label .threeRodBend.f1.row.left.w.lab -text "加载设置：" -width 15 -anchor w -font {"SimHei" 10}
    menubutton .threeRodBend.f1.row.left.w.cb -text "跨距" -width 12 -menu .threeRodBend.f1.row.left.w.cb.menu -font {"SimHei" 10} -relief sunken -bd 2
    menu .threeRodBend.f1.row.left.w.cb.menu
    .threeRodBend.f1.row.left.w.cb.menu configure -font {"SimHei" 10}
    
    .threeRodBend.f1.row.left.w.cb.menu add command -label "跨距" -command {
        .threeRodBend.f1.row.left.w.cb configure -text "跨距"
        .threeRodBend.f1.row.left.h.ent delete 0 end
        .threeRodBend.f1.row.left.h.ent insert 0 "112"
    }
    .threeRodBend.f1.row.left.w.cb.menu add command -label "边距" -command {
        .threeRodBend.f1.row.left.w.cb configure -text "边距"
        .threeRodBend.f1.row.left.h.ent delete 0 end
        .threeRodBend.f1.row.left.h.ent insert 0 "5"
    }
    pack .threeRodBend.f1.row.left.w.lab .threeRodBend.f1.row.left.w.cb -side left -padx 6
    pack .threeRodBend.f1.row.left.w -fill x -pady 6

    frame .threeRodBend.f1.row.left.h
    label .threeRodBend.f1.row.left.h.lab -text "距离(mm)：" -width 15 -anchor w -font {"SimHei" 10}
    entry .threeRodBend.f1.row.left.h.ent -width 10 -font {"SimHei 10"}
    .threeRodBend.f1.row.left.h.ent insert 0 "112"
    pack .threeRodBend.f1.row.left.h.lab .threeRodBend.f1.row.left.h.ent -side left -padx 6
    pack .threeRodBend.f1.row.left.h -fill x -pady 6

    frame .threeRodBend.f1.row.left.loadtype
    label .threeRodBend.f1.row.left.loadtype.lab -text "加载类型：" -width 15 -anchor w -font {"SimHei" 10}
    menubutton .threeRodBend.f1.row.left.loadtype.cb -text "加载力(N)" -width 12 -menu .threeRodBend.f1.row.left.loadtype.cb.menu -font {"SimHei" 10} -relief sunken -bd 2
    menu .threeRodBend.f1.row.left.loadtype.cb.menu
	.threeRodBend.f1.row.left.loadtype.cb.menu configure -font {"SimHei" 10}
    .threeRodBend.f1.row.left.loadtype.cb.menu add command -label "加载力(N)" -command {
        .threeRodBend.f1.row.left.loadtype.cb configure -text "加载力(N)"
        .threeRodBend.f1.row.left.loadval.ent delete 0 end
        .threeRodBend.f1.row.left.loadval.ent insert 0 "250"
    }
    .threeRodBend.f1.row.left.loadtype.cb.menu add command -label "加载位移(mm)" -command {
        .threeRodBend.f1.row.left.loadtype.cb configure -text "加载位移(mm)"
        .threeRodBend.f1.row.left.loadval.ent delete 0 end
        .threeRodBend.f1.row.left.loadval.ent insert 0 "1.5"
    }
    pack .threeRodBend.f1.row.left.loadtype.lab .threeRodBend.f1.row.left.loadtype.cb -side left -padx 6
    pack .threeRodBend.f1.row.left.loadtype -fill x -pady 6

    frame .threeRodBend.f1.row.left.loadval
    label .threeRodBend.f1.row.left.loadval.lab -text "加载数值：" -width 15 -anchor w -font {"SimHei" 10}
    entry .threeRodBend.f1.row.left.loadval.ent -width 10 -font {"SimHei 10"}
    .threeRodBend.f1.row.left.loadval.ent insert 0 "250"
    pack .threeRodBend.f1.row.left.loadval.lab .threeRodBend.f1.row.left.loadval.ent -side left -padx 6
    pack .threeRodBend.f1.row.left.loadval -fill x -pady 6
    frame .threeRodBend.f1.row.right.time
    label .threeRodBend.f1.row.right.time.lab -text "计算时长(ms)：" -width 15 -anchor w -font {"SimHei" 10}
    entry .threeRodBend.f1.row.right.time.ent -width 10 -font {"SimHei 10"}
    .threeRodBend.f1.row.right.time.ent insert 0 "10"
    pack .threeRodBend.f1.row.right.time.lab .threeRodBend.f1.row.right.time.ent -side left -padx 6
    pack .threeRodBend.f1.row.right.time -fill x -pady 6

    frame .threeRodBend.f1.row.right.mass
    label .threeRodBend.f1.row.right.mass.lab -text "质量缩放大小：" -width 15 -anchor w -font {"SimHei" 10}
    entry .threeRodBend.f1.row.right.mass.ent -width 10 -font {"SimHei 10"}
    .threeRodBend.f1.row.right.mass.ent insert 0 "1.6e-5"
    pack .threeRodBend.f1.row.right.mass.lab .threeRodBend.f1.row.right.mass.ent -side left -padx 6
    pack .threeRodBend.f1.row.right.mass -fill x -pady 6

    frame .threeRodBend.f1.row.right.roddia
    label .threeRodBend.f1.row.right.roddia.lab -text "杆径（直径/mm）：" -width 15 -anchor w -font {"SimHei" 10}
    entry .threeRodBend.f1.row.right.roddia.ent -width 10 -font {"SimHei 10"}
    .threeRodBend.f1.row.right.roddia.ent insert 0 "6"
    pack .threeRodBend.f1.row.right.roddia.lab .threeRodBend.f1.row.right.roddia.ent -side left -padx 6
    pack .threeRodBend.f1.row.right.roddia -fill x -pady 6
    frame .threeRodBend.f1.tipframe -relief flat -bd 0
    label .threeRodBend.f1.tipframe.txt -text "说明：跨距为支撑杆中心两杆间的距离；边距为支撑杆中心距离顶部/底部的距离" \
    -font {"SimHei" 8} -fg "#555555" -anchor w
    pack .threeRodBend.f1.tipframe.txt -anchor w -fill x -padx 15
    pack .threeRodBend.f1.tipframe -fill x -pady 8 -padx 5 -after .threeRodBend.f1.row

    frame .threeRodBend.f3 -relief groove -bd 2
    label .threeRodBend.f3.title -text "手动输出" -font {"SimHei" 10 bold} -anchor w
    pack .threeRodBend.f3.title -anchor w -padx 10 -pady 6
    pack .threeRodBend.f3 -side top -fill x -padx 12 -pady 8

    frame .threeRodBend.f3.row
    frame .threeRodBend.f3.row.left
    frame .threeRodBend.f3.row.right
    pack .threeRodBend.f3.row.left .threeRodBend.f3.row.right -side left -fill x -expand 1 -padx 10
    pack .threeRodBend.f3.row -fill x -padx 10 -pady 5

    frame .threeRodBend.f3.row.right.btn
    button .threeRodBend.f3.row.right.btn.build -text "生成工况" -width 12 -height 1 -bg "#e6f7ff" -font {"SimHei" 10} -command {
		#加载方式"跨距/边距"
		set LoadSetType [.threeRodBend.f1.row.left.w.cb cget -text]
		set LoadDistance [.threeRodBend.f1.row.left.h.ent get]
		
		#加载设置"加载力（N）,加载位移（mm）"
		set LoadMethod [.threeRodBend.f1.row.left.loadtype.cb cget -text]
		set LoadValue [.threeRodBend.f1.row.left.loadval.ent get]
		
		if { $LoadSetType == "跨距" } {
			set ::ThreeRodBend::LoadSet "跨距"
			set ::ThreeRodBend::LoadDis $LoadDistance
		} elseif {  $LoadSetType == "边距" } {
			set ::ThreeRodBend::LoadSet "边距"
			set ::ThreeRodBend::LoadDis $LoadDistance	
		} else {
		}
		
		if { $LoadMethod == "加载力(N)" } {
			set ::ThreeRodBend::LoadType "加载力"
			set ::ThreeRodBend::LoadValue $LoadValue
		} elseif {  $LoadMethod == "加载位移(mm)" } {
			set ::ThreeRodBend::LoadType "加载位移"
			set ::ThreeRodBend::LoadValue $LoadValue	
		} else {
		}		
		
		set Calculatetime [.threeRodBend.f1.row.right.time.ent get]
		set Massscale [.threeRodBend.f1.row.right.mass.ent get]
		set RodDiameter [.threeRodBend.f1.row.right.roddia.ent get]  ;# 读取杆径值
		set ::ThreeRodBend::RodDiameter $RodDiameter

		if {[string trim $::ThreeRodBend::AutoMetalComp] eq "" || [string trim $::ThreeRodBend::AutoPlasticComp] eq ""} {
			tk_messageBox -parent .threeRodBend -icon warning -title "提示" -message "未选择中框组件"
			return
		}
		::ThreeRodBend::ValidateCaseEntityTypes
		::ThreeRodBend::CteateHourglass
		::ThreeRodBend::CreateRod $::ThreeRodBend::RodDiameter
		::ThreeRodBend::MoveRod "FRONT" $::ThreeRodBend::LoadSet $::ThreeRodBend::LoadDis
					
		lassign [::ThreeRodBend::EnsureMidSurfaceSets \
			$::ThreeRodBend::AutoMetalComp \
			$::ThreeRodBend::AutoPlasticComp] \
			metalSurfaceSetId plasticSurfaceSetId
		set cohesiveGroupId [::ThreeRodBend::EnsureCohesiveInteraction]
		::ThreeRodBend::CreateGeneralContact $metalSurfaceSetId $plasticSurfaceSetId $cohesiveGroupId
		::ThreeRodBend::Createloadstep $Calculatetime $Massscale $::ThreeRodBend::MassFrequence

		set  timeinterval 0.01
		::ThreeRodBend::CreateFieldOutput_S_LE 0.1
		::ThreeRodBend::CreateHISOutput_U_RF 0.01
		::ThreeRodBend::CreateFieldOutput_U 0.1
		::ThreeRodBend::CreateFieldOutput_MID 0.1 
		::ThreeRodBend::CreateFieldOutput_COHESIVE 0.1

		tk_messageBox -message "三杆弯工况生成完成"
	}
    button .threeRodBend.f3.row.right.btn.export -text "批量导出" -width 12 -height 1 -bg "#e6f7ff" -font {"SimHei" 10} -command {
		hm_answernext yes 
		set saveinfo [hm_info currentfile]
		set file_path ""  

		if {[llength $saveinfo] == 0} {
			tk_messageBox -icon warning -message "文件尚未保存，请先保存文件" -title "保存提示"
			set filename [tk_getSaveFile -defaultextension ".hm" -filetypes {{"HyperMesh Files" {.hm}} {"All Files" {*.*}}} -initialdir [pwd] -initialfile "filename.hm"]
			if {$filename ne ""} {
				*writefile "$filename" 1 
				set file_path $filename   
				set saveinfo $filename
				set file_dir [file dirname $filename]
			} else {
				tk_messageBox -icon info -message "未保存文件" -title "提示"
				return
			}
		} else {
			hm_answernext yes 
			*writefile $saveinfo 1 
			set file_dir [file dirname $saveinfo]
		}	
	
		set Calculatetime [.threeRodBend.f1.row.right.time.ent get]
		set Massscale [.threeRodBend.f1.row.right.mass.ent get]
		set RodDiameter [.threeRodBend.f1.row.right.roddia.ent get]  ;# 读取杆径值

		#加载方式"跨距/边距"
		set LoadSetType [.threeRodBend.f1.row.left.w.cb cget -text]
		set LoadDistance [.threeRodBend.f1.row.left.h.ent get]
		
		#加载设置"加载力（N）,加载位移（mm）"
		set LoadMethod [.threeRodBend.f1.row.left.loadtype.cb cget -text]
		set LoadValue [.threeRodBend.f1.row.left.loadval.ent get]

		set filename_no_ext [file rootname [file tail $saveinfo]]
		set okcount 0
		set outPut_path [file join $file_dir "3bar/${filename_no_ext}"]					
		if {![file exists $outPut_path]} { file mkdir $outPut_path }
		
		*setoption block_messages=1
		
		if { $LoadSetType == "跨距" } {
			set ::ThreeRodBend::LoadSet "跨距"
			set ::ThreeRodBend::LoadDis $LoadDistance
		} elseif {  $LoadSetType == "边距" } {
			set ::ThreeRodBend::LoadSet "边距"
			set ::ThreeRodBend::LoadDis $LoadDistance	
		} else {
		}
		
		if { $LoadMethod == "加载力(N)" } {
			set ::ThreeRodBend::LoadType "加载力"
			set ::ThreeRodBend::LoadValue $LoadValue
		} elseif {  $LoadMethod == "加载位移(mm)" } {
			set ::ThreeRodBend::LoadType "加载位移"
			set ::ThreeRodBend::LoadValue $LoadValue
		} else {
		}		
		
		foreach  LoadDir $::ThreeRodBend::LoadList {
			set valueText [::ThreeRodBend::InpLoadValueWithUnit $::ThreeRodBend::LoadType $::ThreeRodBend::LoadValue]
			set outPutInppath [file join $outPut_path "${filename_no_ext}_${LoadDir}_${valueText}.inp"]
			
			::ThreeRodBend::MoveRod $LoadDir $::ThreeRodBend::LoadSet $::ThreeRodBend::LoadDis
			::ThreeRodBend::Updateloadstep $::ThreeRodBend::LoadType $LoadDir $Calculatetime $Massscale
			
			*retainmarkselections 0
			*createstringarray 4 "HMBOMCOMMENTS_XML" "HMSUBSYSTEMCOMMENTS_XML" "HMMATCOMMENTS_XML" "EXPORTIDS_SKIP"
			catch {file delete -force $outPutInppath}
			hm_answernext yes
			::ThreeRodBend::BindLoadCurveToLoadCollector
			*feoutputwithdata $::ThreeRodBend::hypermeshpath $outPutInppath 0 0 1 1 4
			incr okcount
		}
		*setoption block_messages=0
		tk_messageBox -message "导出完成" 
		*clearmarkall 1
		*clearmarkall 2
	}
    pack .threeRodBend.f3.row.right.btn.build .threeRodBend.f3.row.right.btn.export -side left -padx 8 -pady 8
    pack .threeRodBend.f3.row.right.btn -fill x -padx 15 -pady 5 -anchor center

    frame .threeRodBend.f4 -relief groove -bd 2
    label .threeRodBend.f4.title -text "全自动工况创建与输出" -font {"SimHei" 10 bold} -anchor w
    pack .threeRodBend.f4.title -anchor w -padx 10 -pady 6
    pack .threeRodBend.f4 -side top -fill x -padx 12 -pady 8

    frame .threeRodBend.f4.metal
    label .threeRodBend.f4.metal.lab -text "金属中框组件：" -width 15 -anchor w -font {"SimHei" 10}
    entry .threeRodBend.f4.metal.ent -textvariable ::ThreeRodBend::AutoMetalComp -state readonly -width 48 -font {"SimHei" 10}
    button .threeRodBend.f4.metal.pick -text "选择金属中框" -width 16 -font {"SimHei" 10} \
        -command {::ThreeRodBend::SelectMidComponent METAL}
    pack .threeRodBend.f4.metal.lab .threeRodBend.f4.metal.ent .threeRodBend.f4.metal.pick -side left -padx 6
    pack .threeRodBend.f4.metal -fill x -padx 15 -pady 4

    frame .threeRodBend.f4.plastic
    label .threeRodBend.f4.plastic.lab -text "塑胶中框组件：" -width 15 -anchor w -font {"SimHei" 10}
    entry .threeRodBend.f4.plastic.ent -textvariable ::ThreeRodBend::AutoPlasticComp -state readonly -width 48 -font {"SimHei" 10}
    button .threeRodBend.f4.plastic.pick -text "选择塑胶中框" -width 16 -font {"SimHei" 10} \
        -command {::ThreeRodBend::SelectMidComponent PLASTIC}
    pack .threeRodBend.f4.plastic.lab .threeRodBend.f4.plastic.ent .threeRodBend.f4.plastic.pick -side left -padx 6
    pack .threeRodBend.f4.plastic -fill x -padx 15 -pady 4

    frame .threeRodBend.f4.metalmat
    label .threeRodBend.f4.metalmat.lab -text "金属材料简化名：" -width 15 -anchor w -font {"SimHei" 10}
    entry .threeRodBend.f4.metalmat.ent -textvariable ::ThreeRodBend::MetalMaterialShortName -width 24 -font {"SimHei" 10}
    label .threeRodBend.f4.metalmat.tip -text "命名不规范时改为 MID-METAL-TM-{金属材料}" \
        -fg "#555555" -anchor w -font {"SimHei" 8}
    pack .threeRodBend.f4.metalmat.lab .threeRodBend.f4.metalmat.ent .threeRodBend.f4.metalmat.tip -side left -padx 6
    pack .threeRodBend.f4.metalmat -fill x -padx 15 -pady 4

    frame .threeRodBend.f4.plasticmat
    label .threeRodBend.f4.plasticmat.lab -text "塑胶材料简化名：" -width 15 -anchor w -font {"SimHei" 10}
    entry .threeRodBend.f4.plasticmat.ent -textvariable ::ThreeRodBend::PlasticMaterialShortName -width 24 -font {"SimHei" 10}
    label .threeRodBend.f4.plasticmat.tip -text "命名不规范时改为 MID-PLASTIC-TM-{塑胶材料}" \
        -fg "#555555" -anchor w -font {"SimHei" 8}
    pack .threeRodBend.f4.plasticmat.lab .threeRodBend.f4.plasticmat.ent .threeRodBend.f4.plasticmat.tip -side left -padx 6
    pack .threeRodBend.f4.plasticmat -fill x -padx 15 -pady 4

    frame .threeRodBend.f4.submitcfg
    label .threeRodBend.f4.submitcfg.parallelLab -text "是否并行：" -width 15 -anchor w -font {"SimHei" 10}
    checkbutton .threeRodBend.f4.submitcfg.parallel -text "并行计算" -variable ::ThreeRodBend::ParallelSubmit \
        -onvalue 1 -offvalue 0 -font {"SimHei" 10}
    label .threeRodBend.f4.submitcfg.cpusLab -text "单任务核数：" -width 12 -anchor e -font {"SimHei" 10}
    entry .threeRodBend.f4.submitcfg.cpus -textvariable ::ThreeRodBend::AbaqusCpus -width 8 -font {"SimHei" 10}
    label .threeRodBend.f4.submitcfg.tip -text "并行时总核数 = 任务数 × 单任务核数" -fg "#555555" -font {"SimHei" 8}
    pack .threeRodBend.f4.submitcfg.parallelLab .threeRodBend.f4.submitcfg.parallel \
        .threeRodBend.f4.submitcfg.cpusLab .threeRodBend.f4.submitcfg.cpus .threeRodBend.f4.submitcfg.tip \
        -side left -padx 6
    pack .threeRodBend.f4.submitcfg -fill x -padx 15 -pady 4

    frame .threeRodBend.f4.actions
    button .threeRodBend.f4.actions.auto -text "全自动创建并导出" -width 22 -height 1 -bg "#fff2e6" -font {"SimHei" 10 bold} \
        -command {::ThreeRodBend::RunAutomatic ASK}
    button .threeRodBend.f4.actions.submit -text "全自动导出并提交计算" -width 24 -height 1 -bg "#e8f5e9" -font {"SimHei" 10 bold} \
        -command {::ThreeRodBend::RunAutomatic ALWAYS}
    pack .threeRodBend.f4.actions.auto .threeRodBend.f4.actions.submit -side left -padx 8
    pack .threeRodBend.f4.actions -pady 8

    center_window .threeRodBend
}

proc center_window {w} {
    update idletasks
    set x [expr {([winfo screenwidth $w]-[winfo width $w])/2}]
    set y [expr {([winfo screenheight $w]-[winfo height $w])/2}]
    wm geometry $w "+$x+$y"
}

proc ::ThreeRodBend::FocusWindow {} {
	if {![winfo exists .threeRodBend]} { return }
	catch {wm deiconify .threeRodBend}
	catch {raise .threeRodBend}
	catch {focus -force .threeRodBend}
}

proc ::ThreeRodBend::SelectMidComponent {kind} {
	switch -- $kind {
		METAL   { set prompt "请选择一个金属中框组件" }
		PLASTIC { set prompt "请选择一个塑胶中框组件" }
		default { error "未知的中框类型：$kind" }
	}

	*clearmark comps 1
	*createmarkpanel comps 1 $prompt
	set ids [hm_getmark comps 1]
	::ThreeRodBend::FocusWindow

	if {[llength $ids] != 1} {
		tk_messageBox -parent .threeRodBend -icon warning -title "选择组件" -message "必须且只能选择一个组件。"
		return
	}

	set compId [lindex $ids 0]
	set compName [hm_getvalue comps id=$compId dataname=name]
	if {![::ThreeRodBend::IsValidMidName $compName]} {
		if {$kind eq "METAL"} {
			set shortName [string trim $::ThreeRodBend::MetalMaterialShortName]
		} else {
			set shortName [string trim $::ThreeRodBend::PlasticMaterialShortName]
		}
		if {[regexp {^[A-Za-z0-9_]+$} $shortName]} {
			if {[catch {set compName [::ThreeRodBend::NormalizeMidComponentName $compId $kind $shortName]} renameMsg]} {
				tk_messageBox -parent .threeRodBend -icon error -title "组件改名失败" -message $renameMsg
				return
			}
		} else {
			tk_messageBox -parent .threeRodBend -icon warning -title "组件命名不规范" \
				-message "所选组件 '$compName' 不符合 <名称>-TM-<材料> 格式。请填写对应的材料简化名；运行全自动流程时将自动改名。"
		}
	}
	if {$kind eq "METAL"} {
		set ::ThreeRodBend::AutoMetalComp $compName
	} else {
		set ::ThreeRodBend::AutoPlasticComp $compName
	}
}

proc ::ThreeRodBend::IsValidMidName {compName} {
	return [regexp {^.+-TM-[A-Za-z0-9_]+$} $compName]
}

proc ::ThreeRodBend::GetComponentId {compName} {
	set compId ""
	if {$compName eq "" || [catch {set compId [hm_getvalue comps name=$compName dataname=id]}] ||
		$compId eq "" || $compId == 0 || [llength $compId] != 1} {
		error "组件 '$compName' 不存在或名称不唯一，请重新选择。"
	}
	return $compId
}

proc ::ThreeRodBend::NormalizeMidComponentName {compId kind fallbackMaterial} {
	set currentName [hm_getvalue comps id=$compId dataname=name]
	set fallbackMaterial [string trim $fallbackMaterial]
	if {[::ThreeRodBend::IsValidMidName $currentName] && $fallbackMaterial eq ""} {
		return $currentName
	}
	if {![regexp {^[A-Za-z0-9_]+$} $fallbackMaterial]} {
		error "组件 '$currentName' 命名不规范；请填写有效的材料简化名（仅允许字母、数字和下划线）。"
	}

	if {[regexp {^(.*)-TM-[A-Za-z0-9_]+$} $currentName -> namePrefix]} {
		set targetName "${namePrefix}-TM-$fallbackMaterial"
	} elseif {$kind eq "METAL"} {
		set targetName "MID-METAL-TM-$fallbackMaterial"
	} else {
		set targetName "MID-PLASTIC-TM-$fallbackMaterial"
	}
	if {$targetName eq $currentName} { return $currentName }

	set existingId ""
	catch {set existingId [hm_getvalue comps name=$targetName dataname=id]}
	if {$existingId ne "" && $existingId != 0 && $existingId != $compId} {
		error "自动改名目标 '$targetName' 已被其他组件占用。"
	}

	*setvalue comps id=$compId name=$targetName
	return $targetName
}

proc ::ThreeRodBend::ComponentHasMesh {compName} {
	set count 0
	catch {
		*createmark elems 1 "by comp" $compName
		set count [llength [hm_getmark elems 1]]
	}
	return [expr {$count > 0}]
}

proc ::ThreeRodBend::EnsureNewTetmeshLoaded {} {
	if {[llength [info commands ::NewTetmesh::RunStandardStep1]] > 0} {
		return
	}
	# 相对本脚本定位：开发时是 <脚本目录>/NewTetmesh/，
	# 部署时是 <脚本目录>/mesh/。不写死绝对路径。
	set candidates [list \
		[file join $::ThreeRodBend::ScriptDir "NewTetmesh" "NewTetmesh.tcl"] \
		[file join $::ThreeRodBend::ScriptDir "mesh" "NewTetmesh.tcl"] \
		[file join $::ThreeRodBend::ScriptDir "NewTetmesh.tcl"]]
	foreach candidate $candidates {
		if {[file isfile $candidate]} {
			# 只借用它的划分能力：不弹面板、不弹任何消息框。
			::ThreeRodBend::SourceEmbeddedModule \
				::NewTetmesh::Embedded $candidate
			if {[llength [info commands ::NewTetmesh::RunStandardStep1]] == 0} {
				error "已加载 $candidate，但其中没有 ::NewTetmesh::RunStandardStep1。"
			}
			return
		}
	}
	error "未找到 NewTetmesh.tcl，无法自动划分网格。已查找：\n[join $candidates "\n"]"
}

proc ::ThreeRodBend::MeshMidComponent {compName} {
	# NewTetmesh 会把中间文件放在 hm 文件同级目录，所以必须先有保存路径。
	if {[string trim [hm_info currentfile]] eq ""} {
		error "组件 '$compName' 没有网格，需要自动划分；请先保存 HyperMesh 文件后重试。"
	}
	::ThreeRodBend::EnsureNewTetmeshLoaded

	# 中框弯曲工况不需要四角加密，走标准 Tet4 路线。
	::NewTetmesh::ResetNotifications
	set rc [catch {
		::ThreeRodBend::WithTemporaryVariables [list \
			::NewTetmesh::Embedded 1 \
			::NewTetmesh::selectCompList [list $compName] \
			::NewTetmesh::cornerRefinementEnabled 0] {
			::NewTetmesh::RunStandardStep1
		}
	} msg opts]
	set notes [::NewTetmesh::PendingNotifications]
	if {$rc} {
		return -options $opts $msg
	}

	# NewTetmesh 的前置校验是"记下消息后 return"，不抛异常，所以必须自己复核。
	if {![::ThreeRodBend::ComponentHasMesh $compName]} {
		set detail ""
		if {[llength $notes] > 0} {
			append detail "\n[join $notes "\n"]"
		}
		if {[info exists ::NewTetmesh::lastTaskDir] &&
			$::NewTetmesh::lastTaskDir ne ""} {
			append detail "\n划分日志：$::NewTetmesh::lastTaskDir"
		}
		error "自动划分未能为组件 '$compName' 生成网格。$detail"
	}
}

proc ::ThreeRodBend::EnsureComponentMesh {compName} {
	if {![::ThreeRodBend::ComponentHasMesh $compName]} {
		::ThreeRodBend::MeshMidComponent $compName
	}
	if {![::ThreeRodBend::ComponentHasMesh $compName]} {
		error "组件 '$compName' 划分网格后仍未检测到单元。"
	}
	::ThreeRodBend::EnsureSecondOrderMesh $compName
}

proc ::ThreeRodBend::MarkCompElementsByConfig {compName config} {
	set count 0
	catch {
		*createmark elems 1 "by collector name" $compName
		*createmark elems 2 "by config type" 0 $config
		*markintersection elems 1 elems 2
		set count [hm_marklength elems 1]
	}
	return $count
}

proc ::ThreeRodBend::EnsureSecondOrderMesh {compName} {
	set tetra4count [::ThreeRodBend::MarkCompElementsByConfig $compName tetra4]
	if {$tetra4count > 0} {
		if {[catch {*orderchangetosecond 1 1 1} __ordmsg]} {
			error "组件 '$compName' 升阶(orderchangetosecond)失败: $__ordmsg"
		}
	}
	set tetra10count [::ThreeRodBend::MarkCompElementsByConfig $compName tetra10]
	if {$tetra10count > 0} {
		*elementtype 210 3
		*elementsettypes 1
	}
}

proc ::ThreeRodBend::ReadMaterialMapping {} {
	set mappingPath $::ThreeRodBend::MaterialMappingPath
	if {![file exists $mappingPath]} {
		error "材料对照表不存在：$mappingPath"
	}

	set materialDict [dict create]
	set f [open $mappingPath r]
	fconfigure $f -encoding utf-8
	set firstLine 1
	while {[gets $f line] >= 0} {
		if {$firstLine} {
			set line [string trimleft $line \uFEFF]
			set firstLine 0
		}
		set cols [split [string trim $line] ","]
		if {[llength $cols] < 4} { continue }
		set fullName [string trim [lindex $cols 2]]
		set shortName [string tolower [string trim [lindex $cols 3]]]
		if {$fullName ne "" && $shortName ne ""} {
			dict set materialDict $shortName $fullName
		}
	}
	close $f
	return $materialDict
}

proc ::ThreeRodBend::NormalizeMaterialName {name} {
	return [string tolower [string map {/ "" \\ "" " " ""} $name]]
}

proc ::ThreeRodBend::FindMaterialFile {materialName} {
	set exactPath [file join $::ThreeRodBend::MaterialLibraryPath "${materialName}.inp"]
	if {[file exists $exactPath]} { return $exactPath }

	set target [::ThreeRodBend::NormalizeMaterialName $materialName]
	foreach p [glob -nocomplain -directory $::ThreeRodBend::MaterialLibraryPath *.inp] {
		if {[::ThreeRodBend::NormalizeMaterialName [file rootname [file tail $p]]] eq $target} {
			return $p
		}
	}
	return ""
}

proc ::ThreeRodBend::FindModelMaterial {materialName} {
	set target [::ThreeRodBend::NormalizeMaterialName $materialName]
	*createmark materials 1 all
	foreach matId [hm_getmark materials 1] {
		set liveName [hm_getvalue materials id=$matId dataname=name]
		if {[::ThreeRodBend::NormalizeMaterialName $liveName] eq $target} {
			return $liveName
		}
	}
	return ""
}

proc ::ThreeRodBend::EnsureModelMaterial {fullMaterialName} {
	set existingName [::ThreeRodBend::FindModelMaterial $fullMaterialName]
	if {$existingName ne ""} { return $existingName }

	set sourcePath [::ThreeRodBend::FindMaterialFile $fullMaterialName]
	if {$sourcePath eq ""} {
		error "材料文件 '${fullMaterialName}.inp' 不存在。"
	}

	set rc [catch {
		*feinputpreserveincludefiles
		*createstringarray 8 "Abaqus " "Explicit " "LOADCOLS_DISPLAY_SKIP " "SYSTCOLS_DISPLAY_SKIP " \
			"PRIMITIVES_DISPLAY_SKIP " "CROSSSECTION_DISPLAY_SKIP " "CONTACTSURF_DISPLAY_SKIP " \
			"IMPORT_MATERIAL_METADATA "
		*feinputwithdata2 "\#abaqus\\abaqus" "$sourcePath" 0 0 0 0 0 1 8 1 0
	} msg opts]
	if {$rc} { return -options $opts $msg }

	set importedName [::ThreeRodBend::FindModelMaterial $fullMaterialName]
	if {$importedName eq ""} {
		error "导入 '$sourcePath' 后，模型中未找到材料 '$fullMaterialName'。"
	}
	return $importedName
}

proc ::ThreeRodBend::RefreshMidMaterialProperty {compName} {
	if {![regexp {^.+-TM-([A-Za-z0-9_]+)$} $compName -> shortMaterialName]} {
		error "组件 '$compName' 不符合 <名称>-TM-<材料简化名> 格式。"
	}

	set materialDict [::ThreeRodBend::ReadMaterialMapping]
	set materialKey [string tolower $shortMaterialName]
	if {![dict exists $materialDict $materialKey]} {
		error "材料对照表中不存在简化名 '$shortMaterialName'。"
	}
	set fullMaterialName [dict get $materialDict $materialKey]
	set materialName [::ThreeRodBend::EnsureModelMaterial $fullMaterialName]

	*createmark props 1 $compName
	set propIds [hm_getmark props 1]
	if {[llength $propIds] == 0} {
		*createentity props cardimage=SOLIDSECTION includeid=0 name=$compName
		*createmark props 1 $compName
		set propIds [hm_getmark props 1]
	}
	if {[llength $propIds] != 1} {
		error "属性 '$compName' 不存在或名称不唯一。"
	}
	set propId [lindex $propIds 0]
	*setvalue props id=$propId cardimage="SOLIDSECTION"

	set hourglassId [hm_getvalue props name="HOURGLASS_CONTROL" dataname=id]
	if {$hourglassId eq "" || $hourglassId == 0} {
		error "未能创建 HOURGLASS_CONTROL 属性。"
	}
	*setvalue props id=$propId STATUS=2 838=1
	*setvalue props id=$propId STATUS=2 839={props $hourglassId}

	set materialId [hm_getvalue materials name=$materialName dataname=id]
	*setvalue props id=$propId materialid={mats $materialId}
	set compId [::ThreeRodBend::GetComponentId $compName]
	*setvalue comps id=$compId propertyid={props $propId}
	return $materialName
}

proc ::ThreeRodBend::GetCohesivePairs {} {
	variable CohesivePairs
	set raw $CohesivePairs
	if {[llength $raw] == 0} {
		set metal ""
		set plastic ""
		if {[info exists ::ThreeRodBendStep1::MetalComponent]} {
			set metal [string trim $::ThreeRodBendStep1::MetalComponent]
		}
		if {[info exists ::ThreeRodBendStep1::PlasticComponent]} {
			set plastic [string trim $::ThreeRodBendStep1::PlasticComponent]
		}
		if {$metal eq ""} { set metal [string trim $::ThreeRodBend::AutoMetalComp] }
		if {$plastic eq ""} { set plastic [string trim $::ThreeRodBend::AutoPlasticComp] }
		if {$metal eq "" || $plastic eq ""} { return {} }
		set raw [list [list $metal $plastic]]
	}
	set normalized {}
	set seen [dict create]
	foreach pair $raw {
		if {[llength $pair] != 2} {
			error "COHESIVE 组件配对格式无效：$pair（每项必须包含两个组件名）。"
		}
		set a [string trim [lindex $pair 0]]
		set b [string trim [lindex $pair 1]]
		if {$a eq "" || $b eq ""} {
			error "COHESIVE 组件配对包含空组件名。"
		}
		if {[string equal -nocase $a $b]} {
			error "COHESIVE 组件配对两端不能是同一个组件：$a。"
		}
		set key [lsort [list [string tolower $a] [string tolower $b]]]
		if {[dict exists $seen $key]} {
			error "COHESIVE 组件配对重复：$a / $b。"
		}
		dict set seen $key 1
		lappend normalized [list $a $b]
	}
	return $normalized
}

proc ::ThreeRodBend::GetCohesiveComponentNames {} {
	set names {}
	foreach pair [::ThreeRodBend::GetCohesivePairs] {
		foreach comp $pair {
			if {[lsearch -exact $names $comp] < 0} {
				lappend names $comp
			}
		}
	}
	return $names
}

proc ::ThreeRodBend::CohesivePairSetSpecs {pairs} {
	if {[llength $pairs] == 0} { return {} }
	if {[llength $pairs] == 1} {
		lassign [lindex $pairs 0] compA compB
		return [list [list $compA $compB $compA $compB]]
	}
	set counts [dict create]
	set usedNames [dict create]
	set specs {}
	foreach pair $pairs {
		lassign $pair compA compB
		set sideNames {}
		foreach comp [list $compA $compB] {
			set n 0
			if {[dict exists $counts $comp]} { set n [dict get $counts $comp] }
			while {1} {
				set candidate [expr {$n == 0 ? "CSurf_${comp}" : "CSurf_${comp}_${n}"}]
				incr n
				if {![dict exists $usedNames $candidate]} {
					dict set usedNames $candidate 1
					dict set counts $comp $n
					lappend sideNames $candidate
					break
				}
			}
		}
		lappend specs [list $compA $compB [lindex $sideNames 0] [lindex $sideNames 1]]
	}
	return $specs
}

proc ::ThreeRodBend::GetMidComponentIds {} {
	set candidates {}
	if {![catch {set cohesiveComps [::ThreeRodBend::GetCohesiveComponentNames]}]} {
		foreach compName $cohesiveComps {
			if {$compName ne "" && [lsearch -exact $candidates $compName] < 0} {
				lappend candidates $compName
			}
		}
	}
	foreach compName [list $::ThreeRodBend::AutoMetalComp $::ThreeRodBend::AutoPlasticComp] {
		if {$compName ne "" && [lsearch -exact $candidates $compName] < 0} {
			lappend candidates $compName
		}
	}
	set ids {}
	foreach compName $candidates {
		set compId ""
		if {![catch {set compId [hm_getvalue comps name=$compName dataname=id]}] &&
			$compId ne "" && $compId != 0 && [lsearch -exact $ids $compId] < 0} {
			lappend ids $compId
		}
	}
	if {[llength $ids] >= 2} { return $ids }

	set ids {}
	*createmark comps 1 all
	foreach compId [hm_getmark comps 1] {
		set compName [hm_getvalue comps id=$compId dataname=name]
		if {[string match "*MID*" $compName] &&
			([string match "*PLASTIC*" $compName] || [string match "*METAL*" $compName])} {
			lappend ids $compId
		}
	}
	return $ids
}

proc ::ThreeRodBend::FindComponentTie {masterId slaveId} {
	*createmark groups 1 all
	foreach groupId [hm_getmark groups 1] {
		set cardImage ""
		if {[catch {set cardImage [hm_getvalue group id=$groupId dataname=cardimage]}] || $cardImage ne "TIE"} {
			continue
		}
		set status ""
		set liveMaster ""
		set liveSlave ""
		if {[catch {set status [hm_getvalue group id=$groupId dataname=3062]}] || $status ne "1" ||
			[catch {set liveMaster [hm_getvalue group id=$groupId dataname=masterentityids]}] ||
			[catch {set liveSlave [hm_getvalue group id=$groupId dataname=slaveentityids]}]} {
			continue
		}
		if {($liveMaster == $masterId && $liveSlave == $slaveId) ||
			($liveMaster == $slaveId && $liveSlave == $masterId)} {
			return $groupId
		}
	}
	return ""
}

proc ::ThreeRodBend::EnsureMidTie {masterName slaveName} {
	set masterId [::ThreeRodBend::GetComponentId $masterName]
	set slaveId [::ThreeRodBend::GetComponentId $slaveName]
	if {$masterId == $slaveId} { error "金属中框和塑胶中框不能是同一个组件。" }

	set tieName "M:$masterName-S:$slaveName"
	set groupId [::ThreeRodBend::FindComponentTie $masterId $slaveId]
	if {$groupId eq ""} {
		*clearmarkall 1 2
		*createentity groups cardimage=TIE includeid=0 name=$tieName
		*createmark groups 1 $tieName
		set groupIds [hm_getmark groups 1]
		if {[llength $groupIds] != 1} {
			error "Tie '$tieName' 未能创建或名称不唯一。"
		}
		set groupId [lindex $groupIds 0]
		*splitcontactfromcontactgroup 1
	} else {
		*setvalue groups id=$groupId name=$tieName
	}

	*setvalue groups id=$groupId STATUS=2 3062=1
	*setvalue groups id=$groupId masterentityids={comps $masterId} slaveentityids={comps $slaveId} STATUS=2 329=2 146=$::ThreeRodBend::AutoTieTolerance
	*setvalue groups id=$groupId STATUS=2 321=1
	*setvalue groups id=$groupId STATUS=2 322="NO"
	*setvalue groups id=$groupId STATUS=2 2744=1
	*setvalue groups id=$groupId STATUS=2 2745="SURFACE TO SURFACE"
	return $groupId
}

proc ::ThreeRodBend::DeleteMidTie {firstName secondName} {
	set firstId [::ThreeRodBend::GetComponentId $firstName]
	set secondId [::ThreeRodBend::GetComponentId $secondName]
	if {$firstId == $secondId} { error "金属中框和塑胶中框不能是同一个组件。" }

	set deleteIds {}
	*createmark groups 1 all
	foreach groupId [hm_getmark groups 1] {
		set cardImage ""
		set status ""
		set liveMaster ""
		set liveSlave ""
		if {[catch {set cardImage [hm_getvalue group id=$groupId dataname=cardimage]}] ||
			$cardImage ne "TIE" ||
			[catch {set status [hm_getvalue group id=$groupId dataname=3062]}] ||
			$status ne "1" ||
			[catch {set liveMaster [hm_getvalue group id=$groupId dataname=masterentityids]}] ||
			[catch {set liveSlave [hm_getvalue group id=$groupId dataname=slaveentityids]}]} {
			continue
		}
		if {($liveMaster == $firstId && $liveSlave == $secondId) ||
			($liveMaster == $secondId && $liveSlave == $firstId)} {
			lappend deleteIds $groupId
		}
	}

	if {[llength $deleteIds] > 0} {
		*createmark groups 1 {*}$deleteIds
		*deletemark groups 1
	}
	return [llength $deleteIds]
}

proc ::ThreeRodBend::GetAllTieIds {} {
	*createmark groups 1 all
	set tieIds {}
	foreach groupId [hm_getmark groups 1] {
		set cardImage ""
		if {![catch {
			set cardImage [hm_getvalue groups id=$groupId dataname=cardimage]
		}] && $cardImage eq "TIE"} {
			lappend tieIds $groupId
		}
	}
	return $tieIds
}

proc ::ThreeRodBend::IsSurfaceSegmentSet {setId} {
	if {$setId eq "" || $setId == 0} { return 0 }
	if {[catch {set cardImage [hm_getvalue sets id=$setId dataname=cardimage]}] ||
		$cardImage ne "SURFACE_ELEMENT" ||
		[catch {set support [hm_getvalue sets id=$setId dataname=support]}] ||
		$support ne "1" ||
		[catch {set faceCount [hm_getvalue sets id=$setId dataname=facesmax]}] ||
		![string is integer -strict $faceCount] || $faceCount <= 0} {
		return 0
	}
	return 1
}

proc ::ThreeRodBend::SurfaceSegmentMatchesComponent {surfaceName compName} {
	set baseName "CSurf_$compName"
	if {$surfaceName eq $baseName} { return 1 }
	set prefix "${baseName}_"
	if {[string first $prefix $surfaceName] != 0} { return 0 }
	set suffix [string range $surfaceName [string length $prefix] end]
	return [string is integer -strict $suffix]
}

proc ::ThreeRodBend::DeleteGeneratedSurfaceSets {setIds {excludeIds {}}} {
	set deleteIds {}
	foreach setId [lsort -integer -unique $setIds] {
		if {[lsearch -exact $excludeIds $setId] != -1} { continue }
		set setName ""
		set cardImage ""
		if {![catch {set setName [hm_getvalue sets id=$setId dataname=name]}] &&
			![catch {set cardImage [hm_getvalue sets id=$setId dataname=cardimage]}] &&
			[string first "CSurf_" $setName] == 0 &&
			$cardImage eq "SURFACE_ELEMENT"} {
			lappend deleteIds $setId
		}
	}
	if {[llength $deleteIds] > 0} {
		*createmark sets 1 {*}$deleteIds
		*deletemark sets 1
	}
}

proc ::ThreeRodBend::ClearGeneralContactSurfaceReferences {} {
	set frictionId ""
	catch {set frictionId [hm_getvalue groups name=Friction_001 dataname=id]}

	*createmark groups 1 all
	foreach groupId [hm_getmark groups 1] {
		set cardImage ""
		if {[catch {
			set cardImage [hm_getvalue groups id=$groupId dataname=cardimage]
		}] || $cardImage ne "General_CONTACT"} {
			continue
		}
		*setvalue groups id=$groupId STATUS=2 1974=1
		*setvalue groups id=$groupId STATUS=2 1975={sets 0}
		*setvalue groups id=$groupId STATUS=2 1976={sets 0}
		if {$frictionId ne "" && $frictionId != 0} {
			*setvalue groups id=$groupId STATUS=2 1977={groups $frictionId}
		}
	}
}

proc ::ThreeRodBend::EnsureCohesiveSurfaceSets {pairs} {
	if {[llength $pairs] == 0} {
		error "创建 COHESIVE 接触面需要至少一对组件。"
	}
	set specs [::ThreeRodBend::CohesivePairSetSpecs $pairs]
	foreach spec $specs {
		lassign $spec compA compB setNameA setNameB
		set idA [::ThreeRodBend::GetComponentId $compA]
		set idB [::ThreeRodBend::GetComponentId $compB]
		if {$idA == $idB} {
			error "COHESIVE 配对两端不能是同一个组件：$compA。"
		}
	}

	# 如果全部目标 Surface Segment 集合已唯一存在且有效，直接复用。
	set existingPairs {}
	set allReusable 1
	foreach spec $specs {
		lassign $spec compA compB setNameA setNameB
		*createmark sets 1 $setNameA
		set idsA [hm_getmark sets 1]
		*createmark sets 1 $setNameB
		set idsB [hm_getmark sets 1]
		if {[llength $idsA] == 1 && [llength $idsB] == 1 &&
			[::ThreeRodBend::IsSurfaceSegmentSet [lindex $idsA 0]] &&
			[::ThreeRodBend::IsSurfaceSegmentSet [lindex $idsB 0]]} {
			lappend existingPairs [list [lindex $idsA 0] [lindex $idsB 0]]
		} else {
			set allReusable 0
			break
		}
	}
	if {$allReusable && [llength $existingPairs] == [llength $specs]} {
		return $existingPairs
	}

	# 保护非 SURFACE_ELEMENT 同名集合，防止误删用户或工况集合。
	set targetNames {}
	foreach spec $specs {
		lassign $spec compA compB setNameA setNameB
		lappend targetNames $setNameA $setNameB
	}
	foreach targetName $targetNames {
		*createmark sets 1 $targetName
		foreach existingId [hm_getmark sets 1] {
			set existingCard ""
			catch {set existingCard [string trim [hm_getvalue sets id=$existingId dataname=cardimage]]}
			if {$existingCard ne "" && $existingCard ne "SURFACE_ELEMENT"} {
				error "目标 COHESIVE 表面集合名 '$targetName' (ID=$existingId) 已存在且 cardimage 为 '$existingCard'，拒绝覆盖。"
			}
		}
	}

	set staged {}
	set stagedTempIds {}
	set token "[pid]_[clock clicks]"
	set pairIdx 0
	if {[catch {
		foreach spec $specs {
			lassign $spec compA compB setNameA setNameB
			set idA [::ThreeRodBend::GetComponentId $compA]
			set idB [::ThreeRodBend::GetComponentId $compB]
			set beforeTieIds [::ThreeRodBend::GetAllTieIds]
			*clearmarkall 1 2
			*createmark components 2 $idA $idB
			*detectandcreateface2facecontacts components 2 \
				$::ThreeRodBend::AutoTieTolerance 30 0 1 0 1 0 0 0 0 0 0 0 0 1 0 0 0

			set newTieIds {}
			foreach tieId [::ThreeRodBend::GetAllTieIds] {
				if {[lsearch -exact $beforeTieIds $tieId] == -1} {
					lappend newTieIds $tieId
				}
			}
			if {[llength $newTieIds] == 0} {
				error "未能在组件 '$compA' 与 '$compB' 之间检测到接触面。"
			}

			set setIdA ""
			set setIdB ""
			set generatedSetIds {}
			foreach tieId $newTieIds {
				set masterSetId ""
				set slaveSetId ""
				if {[catch {
					set masterSetId [hm_getvalue group id=$tieId dataname=masterentityids]
					set slaveSetId [hm_getvalue group id=$tieId dataname=slaveentityids]
				}] || $masterSetId eq "" || $slaveSetId eq ""} {
					continue
				}
				lappend generatedSetIds $masterSetId $slaveSetId

				set masterSetName ""
				set slaveSetName ""
				if {[catch {
					set masterSetName [hm_getvalue sets id=$masterSetId dataname=name]
					set slaveSetName [hm_getvalue sets id=$slaveSetId dataname=name]
				}]} {
					continue
				}
				if {[::ThreeRodBend::SurfaceSegmentMatchesComponent $masterSetName $compA] &&
					[::ThreeRodBend::SurfaceSegmentMatchesComponent $slaveSetName $compB]} {
					if {$setIdA eq "" && $setIdB eq ""} {
						set setIdA $masterSetId
						set setIdB $slaveSetId
					}
					continue
				}
				if {[::ThreeRodBend::SurfaceSegmentMatchesComponent $masterSetName $compB] &&
					[::ThreeRodBend::SurfaceSegmentMatchesComponent $slaveSetName $compA]} {
					if {$setIdA eq "" && $setIdB eq ""} {
						set setIdA $slaveSetId
						set setIdB $masterSetId
					}
				}
			}

			*createmark groups 1 {*}$newTieIds
			*deletemark groups 1

			if {$setIdA eq "" || $setIdB eq ""} {
				::ThreeRodBend::DeleteGeneratedSurfaceSets $generatedSetIds
				error "已生成组件 '$compA' 与 '$compB' 的接触面，但无法区分两侧的 Surface Segment。"
			}
			::ThreeRodBend::DeleteGeneratedSurfaceSets $generatedSetIds [list $setIdA $setIdB]
			*setvalue sets id=$setIdA name="__THREEBAR_COH_${token}_${pairIdx}_A"
			*setvalue sets id=$setIdB name="__THREEBAR_COH_${token}_${pairIdx}_B"
			lappend stagedTempIds $setIdA $setIdB
			lappend staged [list $setIdA $setIdB $setNameA $setNameB]
			incr pairIdx
		}
	} errMsg errOpts]} {
		if {[llength $stagedTempIds] > 0} {
			catch {
				*createmark sets 1 {*}$stagedTempIds
				*deletemark sets 1
			}
		}
		return -options $errOpts $errMsg
	}

	::ThreeRodBend::ClearGeneralContactSurfaceReferences
	set oldSetIdsToDelete {}
	foreach targetName $targetNames {
		*createmark sets 1 $targetName
		foreach oldSetId [hm_getmark sets 1] {
			if {[lsearch -exact $stagedTempIds $oldSetId] < 0} {
				lappend oldSetIdsToDelete $oldSetId
			}
		}
	}
	set oldSetIdsToDelete [lsort -integer -unique $oldSetIdsToDelete]
	if {[llength $oldSetIdsToDelete] > 0} {
		*createmark sets 1 {*}$oldSetIdsToDelete
		*deletemark sets 1
	}

	set resultPairs {}
	foreach item $staged {
		lassign $item setIdA setIdB setNameA setNameB
		foreach setInfo [list [list $setIdA $setNameA] [list $setIdB $setNameB]] {
			lassign $setInfo setId targetName
			set currentName [hm_getvalue sets id=$setId dataname=name]
			if {$currentName ne $targetName} {
				*setvalue sets id=$setId name=$targetName
			}
			*setvalue sets id=$setId cardimage="SURFACE_ELEMENT"
			*setvalue sets id=$setId support=1
			if {![::ThreeRodBend::IsSurfaceSegmentSet $setId]} {
				error "COHESIVE 表面集合 '$targetName' 未能转换为有效的 Surface Segment。"
			}
		}
		lappend resultPairs [list $setIdA $setIdB]
	}
	return $resultPairs
}

proc ::ThreeRodBend::EnsureMidSurfaceSets {metalName plasticName} {
	return [lindex [::ThreeRodBend::EnsureCohesiveSurfaceSets [list [list $metalName $plasticName]]] 0]
}

proc ::ThreeRodBend::EnsureMidSurfaceSet {compName} {
	set metalName [string trim $::ThreeRodBend::AutoMetalComp]
	set plasticName [string trim $::ThreeRodBend::AutoPlasticComp]
	if {$metalName eq "" || $plasticName eq ""} {
		error "创建中框 Surface Segment 需要同时指定金属和塑胶中框组件。"
	}
	lassign [::ThreeRodBend::EnsureMidSurfaceSets \
		$metalName $plasticName] metalSetId plasticSetId
	if {$compName eq $metalName} { return $metalSetId }
	if {$compName eq $plasticName} { return $plasticSetId }
	error "组件 '$compName' 不是当前指定的金属或塑胶中框。"
}

# 通用工况实体按「名称 + cardimage」复用；杆刚体属性的按类型补位
# 由 RefreshRodRigidProperties 单独处理，不扩大到其他实体类型。
# 空 cardimage 对应 Abaqus 模板中无命名卡片的 loadstep/outputblock。
proc ::ThreeRodBend::FindCaseEntity {entity name cardImage} {
	*createmark $entity 1 all
	set matches {}
	foreach id [hm_getmark $entity 1] {
		if {[hm_getvalue $entity id=$id dataname=name] eq $name} {
			lappend matches $id
		}
	}
	if {[llength $matches] > 1} {
		error "$entity 中存在多个名为 '$name' 的对象，无法确定要刷新哪一个。"
	}
	if {[llength $matches] == 0} { return "" }
	set id [lindex $matches 0]
	# HyperMesh 2020 官方 curves 数据项没有 cardimage；不能对曲线查询此字段。
	# 曲线按唯一名称复用，Amplitude 参数和数据点由 RefreshCaseCurve 统一刷新。
	if {$entity eq "curves" && $cardImage eq ""} { return $id }
	set actual [string trim [hm_getvalue $entity id=$id dataname=cardimage]]
	# 无卡片对象在 HyperMesh 中可能返回 <None>，与预设的空 cardimage 等价。
	# 仅兼容空预设，明确指定卡片的材料、属性、接触等仍严格检查类型。
	if {$cardImage eq "" && $actual eq "<None>"} { return $id }
	if {$actual ne $cardImage} {
		error "$entity '$name' (ID=$id) 的 cardimage 为 '$actual'，预设为 '$cardImage'；未覆盖该对象。"
	}
	return $id
}

proc ::ThreeRodBend::ConnectionEntitySpecs {} {
	return {
		{groups General_CONTACT General_CONTACT}
		{groups Friction_001 SURFACE_INTERACTION} {groups COHESIVE SURFACE_INTERACTION}
	}
}

proc ::ThreeRodBend::ValidateConnectionEntityTypes {} {
	foreach spec [::ThreeRodBend::ConnectionEntitySpecs] {
		::ThreeRodBend::FindCaseEntity {*}$spec
	}
}

proc ::ThreeRodBend::CaseEntitySpecs {{includeConnections 1}} {
	set specs {
		{props HOURGLASS_CONTROL SECTION_CONTROLS}
		{mats LoadRod ABAQUS_MATERIAL} {mats SupportRod ABAQUS_MATERIAL}
		{props LoadRod SOLIDSECTION} {props SupportRod SOLIDSECTION}
		{props RIGID-LoadRod RIGID_BODY} {props RIGID-SupportRod RIGID_BODY}
		{sets REF-LOADROD NSET} {sets REF-SUPPORTROD NSET}
		{loadcols BC_SupportRod HISTORY} {loadcols Load HISTORY}
		{groups Mass_Scale VARIABLE_MASS_SCALING}
		{curves load_curve {}} {loadsteps ThreeRodLoad {}}
		{sets MID-PEEQ-set ELSET} {sets Grav_Elements ELSET}
		{outputblocks OUT_COHESIVE {}} {outputblocks OUT_PEEQ {}}
		{outputblocks ALL_NODE_DIS {}} {outputblocks LoadRod_U_RF {}}
		{outputblocks ALL_ALLPHONECOAT_S {}}
	}
	# 原版全自动流程默认仍校验全部预设；流程版工况入口只取自己的实体。
	if {$includeConnections} {
		lappend specs {*}[::ThreeRodBend::ConnectionEntitySpecs]
	}
	return $specs
}

proc ::ThreeRodBend::ValidateCaseEntityTypes {{includeConnections 1}} {
	# 在创建/清理前检查所有已有预设，类型冲突时不删除或强制转换对象。
	foreach spec [::ThreeRodBend::CaseEntitySpecs $includeConnections] {
		::ThreeRodBend::FindCaseEntity {*}$spec
	}
}

proc ::ThreeRodBend::EnsureCaseEntity {entity name cardImage} {
	set id [::ThreeRodBend::FindCaseEntity $entity $name $cardImage]
	if {$id eq ""} {
		if {$cardImage eq ""} {
			*createentity $entity includeid=0 name=$name
		} else {
			*createentity $entity cardimage=$cardImage includeid=0 name=$name
		}
		set id [::ThreeRodBend::FindCaseEntity $entity $name $cardImage]
		if {$id eq ""} { error "创建 $entity '$name' 后未找到对象。" }
	}
	return $id
}

proc ::ThreeRodBend::CohesiveConfig {} {
	set criterion [string toupper [string trim $::ThreeRodBend::CohesiveCriterion]]
	switch -- $criterion {
		"MAXS"  { set criterionCode 1 }
		"QUADS" { set criterionCode 3 }
		default { error "不支持的 COHESIVE 损伤起始准则：$criterion（仅支持 MAXS / QUADS）。" }
	}
	set tn [::ThreeRodBend::RequirePositiveNumber "COHESIVE 法向起始应力" $::ThreeRodBend::CohesiveNormalStress]
	set ts1 [::ThreeRodBend::RequirePositiveNumber "COHESIVE 切向1起始应力" $::ThreeRodBend::CohesiveShearStress1]
	set ts2 [::ThreeRodBend::RequirePositiveNumber "COHESIVE 切向2起始应力" $::ThreeRodBend::CohesiveShearStress2]
	set mixedMode [string toupper [string trim $::ThreeRodBend::CohesiveMixedMode]]
	if {$mixedMode eq ""} { set mixedMode "BK" }
	if {$mixedMode ni [list "NONE" "BK" "POWER LAW"]} {
		error "不支持的 COHESIVE 混合模式：$mixedMode（仅支持 NONE / BK / POWER LAW）。"
	}
	set cfg [dict create \
		criterion $criterion \
		criterion_code $criterionCode \
		normal_stress $tn \
		shear_stress_1 $ts1 \
		shear_stress_2 $ts2 \
		mixed_mode $mixedMode]
	if {$mixedMode eq "NONE"} {
		set energy [::ThreeRodBend::RequirePositiveNumber "COHESIVE 断裂能" $::ThreeRodBend::CohesiveFractureEnergy]
		dict set cfg fracture_energy $energy
	} else {
		set power [::ThreeRodBend::RequirePositiveNumber "COHESIVE 混合模式指数 POWER" $::ThreeRodBend::CohesivePower]
		set g1c [::ThreeRodBend::RequirePositiveNumber "COHESIVE 法向临界断裂能" $::ThreeRodBend::CohesiveNormalFractureEnergy]
		set g2c [::ThreeRodBend::RequirePositiveNumber "COHESIVE 切向1临界断裂能" $::ThreeRodBend::CohesiveShearFractureEnergy1]
		set g3c [::ThreeRodBend::RequirePositiveNumber "COHESIVE 切向2临界断裂能" $::ThreeRodBend::CohesiveShearFractureEnergy2]
		dict set cfg power $power
		dict set cfg normal_fracture_energy $g1c
		dict set cfg shear_fracture_energy_1 $g2c
		dict set cfg shear_fracture_energy_2 $g3c
	}
	return $cfg
}

proc ::ThreeRodBend::CohesiveExpectedAttributes {} {
	set cfg [::ThreeRodBend::CohesiveConfig]
	set expected [list cardimage SURFACE_INTERACTION 2917 1 4750 1 4751 [dict get $cfg criterion_code]]
	if {[dict get $cfg criterion] eq "MAXS"} {
		lappend expected \
			4754 1 \
			4755 [dict get $cfg normal_stress] \
			4756 [dict get $cfg shear_stress_1] \
			4757 [dict get $cfg shear_stress_2]
	} else {
		lappend expected \
			4765 1 \
			4766 [dict get $cfg normal_stress] \
			4767 [dict get $cfg shear_stress_1] \
			4768 [dict get $cfg shear_stress_2]
	}
	lappend expected 4775 1 4776 "ENERGY"
	if {[dict get $cfg mixed_mode] eq "NONE"} {
		lappend expected \
			4777 0 \
			4781 0 \
			4791 1 \
			4792 [dict get $cfg fracture_energy]
	} else {
		lappend expected \
			4777 1 \
			4778 [dict get $cfg mixed_mode] \
			4781 1 \
			4782 [dict get $cfg power] \
			4838 1 \
			4839 [dict get $cfg normal_fracture_energy] \
			4840 [dict get $cfg shear_fracture_energy_1] \
			4841 [dict get $cfg shear_fracture_energy_2]
	}
	return $expected
}

proc ::ThreeRodBend::EnsureCohesiveInteraction {} {
	set cfg [::ThreeRodBend::CohesiveConfig]
	set cohesiveId [::ThreeRodBend::EnsureCaseEntity groups COHESIVE SURFACE_INTERACTION]

	*setvalue groups id=$cohesiveId STATUS=2 2917=1
	*setvalue groups id=$cohesiveId STATUS=2 2940=0
	*setvalue groups id=$cohesiveId STATUS=2 4750=1
	*setvalue groups id=$cohesiveId STATUS=2 4751=[dict get $cfg criterion_code]
	*setvalue groups id=$cohesiveId STATUS=2 4752=0
	if {[dict get $cfg criterion] eq "MAXS"} {
		*setvalue groups id=$cohesiveId STATUS=0 4765=0
		*setvalue groups id=$cohesiveId STATUS=0 4754=1
		*setvalue groups id=$cohesiveId STATUS=2 4755=[dict get $cfg normal_stress]
		*setvalue groups id=$cohesiveId STATUS=2 4756=[dict get $cfg shear_stress_1]
		*setvalue groups id=$cohesiveId STATUS=2 4757=[dict get $cfg shear_stress_2]
	} else {
		*setvalue groups id=$cohesiveId STATUS=0 4754=0
		*setvalue groups id=$cohesiveId STATUS=0 4765=1
		*setvalue groups id=$cohesiveId STATUS=2 4766=[dict get $cfg normal_stress]
		*setvalue groups id=$cohesiveId STATUS=2 4767=[dict get $cfg shear_stress_1]
		*setvalue groups id=$cohesiveId STATUS=2 4768=[dict get $cfg shear_stress_2]
	}

	*setvalue groups id=$cohesiveId STATUS=2 4775=1
	*setvalue groups id=$cohesiveId STATUS=2 4776="ENERGY"
	*setvalue groups id=$cohesiveId STATUS=2 4779=0
	*setvalue groups id=$cohesiveId STATUS=2 4783=0
	*setvalue groups id=$cohesiveId STATUS=2 4785=0
	*setvalue groups id=$cohesiveId STATUS=2 3856=0
	*setvalue groups id=$cohesiveId STATUS=2 3690=0
	if {[dict get $cfg mixed_mode] eq "NONE"} {
		*setvalue groups id=$cohesiveId STATUS=2 4777=0
		*setvalue groups id=$cohesiveId STATUS=2 4781=0
		*setvalue groups id=$cohesiveId STATUS=0 4838=0
		*setvalue groups id=$cohesiveId STATUS=0 4791=1
		*setvalue groups id=$cohesiveId STATUS=2 4792=[dict get $cfg fracture_energy]
	} else {
		*setvalue groups id=$cohesiveId STATUS=2 4777=1
		*setvalue groups id=$cohesiveId STATUS=2 4778=[dict get $cfg mixed_mode]
		*setvalue groups id=$cohesiveId STATUS=2 4781=1
		*setvalue groups id=$cohesiveId STATUS=2 4782=[dict get $cfg power]
		*setvalue groups id=$cohesiveId STATUS=0 4791=0
		*setvalue groups id=$cohesiveId STATUS=0 4838=1
		*setvalue groups id=$cohesiveId STATUS=2 4839=[dict get $cfg normal_fracture_energy]
		*setvalue groups id=$cohesiveId STATUS=2 4840=[dict get $cfg shear_fracture_energy_1]
		*setvalue groups id=$cohesiveId STATUS=2 4841=[dict get $cfg shear_fracture_energy_2]
	}
	return $cohesiveId
}

proc ::ThreeRodBend::RequirePositiveNumber {label value} {
	set value [string trim $value]
	if {![string is double -strict $value] ||
		[regexp -nocase {^(nan|[+-]?inf(inity)?)$} $value] ||
		[catch {expr {double($value) > 0.0}} valid] || !$valid} {
		error "$label 必须是大于 0 的数字。"
	}
	return $value
}

proc ::ThreeRodBend::ReadAutomaticSettings {} {
	set loadSetType [.threeRodBend.f1.row.left.w.cb cget -text]
	set loadDistance [::ThreeRodBend::RequirePositiveNumber "跨距/边距" [.threeRodBend.f1.row.left.h.ent get]]
	set loadMethod [.threeRodBend.f1.row.left.loadtype.cb cget -text]
	set loadValue [::ThreeRodBend::RequirePositiveNumber "加载数值" [.threeRodBend.f1.row.left.loadval.ent get]]
	set calculateTime [::ThreeRodBend::RequirePositiveNumber "计算时长" [.threeRodBend.f1.row.right.time.ent get]]
	set massScale [::ThreeRodBend::RequirePositiveNumber "质量缩放大小" [.threeRodBend.f1.row.right.mass.ent get]]
	set rodDiameter [::ThreeRodBend::RequirePositiveNumber "杆径" [.threeRodBend.f1.row.right.roddia.ent get]]

	switch -- $loadSetType {
		"跨距" { set ::ThreeRodBend::LoadSet "跨距" }
		"边距" { set ::ThreeRodBend::LoadSet "边距" }
		default { error "未知的加载设置：$loadSetType" }
	}
	set ::ThreeRodBend::LoadDis $loadDistance

	switch -- $loadMethod {
		"加载力(N)"    { set ::ThreeRodBend::LoadType "加载力" }
		"加载位移(mm)" { set ::ThreeRodBend::LoadType "加载位移" }
		default { error "未知的加载类型：$loadMethod" }
	}
	set ::ThreeRodBend::LoadValue $loadValue
	set ::ThreeRodBend::RodDiameter $rodDiameter
	return [list $calculateTime $massScale]
}

proc ::ThreeRodBend::GenerateAutomaticCase {calculateTime massScale metalSurfaceSetId plasticSurfaceSetId cohesiveGroupId} {
	::ThreeRodBend::ValidateCaseEntityTypes
	::ThreeRodBend::CreateRod $::ThreeRodBend::RodDiameter
	::ThreeRodBend::MoveRod "FRONT" $::ThreeRodBend::LoadSet $::ThreeRodBend::LoadDis
	::ThreeRodBend::CreateGeneralContact $metalSurfaceSetId $plasticSurfaceSetId $cohesiveGroupId
	::ThreeRodBend::Createloadstep $calculateTime $massScale $::ThreeRodBend::MassFrequence
	::ThreeRodBend::CreateFieldOutput_S_LE 0.1
	::ThreeRodBend::CreateHISOutput_U_RF 0.01
	::ThreeRodBend::CreateFieldOutput_U 0.1
	::ThreeRodBend::CreateFieldOutput_MID 0.1
	::ThreeRodBend::CreateFieldOutput_COHESIVE 0.1
}

proc ::ThreeRodBend::InpLoadValueWithUnit {loadType loadValue} {
	set valueText [string trim $loadValue]
	::ThreeRodBend::RequirePositiveNumber "加载数值" $valueText
	switch -- $loadType {
		"加载位移" { set unit mm }
		"加载力" { set unit N }
		default { error "无法确定加载类型的文件名单位：$loadType" }
	}
	return "${valueText}${unit}"
}

# 在同一目录生成临时 INP，成功后再替换正式文件。替换前备份旧文件，失败时可恢复。
proc ::ThreeRodBend::ExportInpSafely {outputPath} {
	set token "[pid]_[clock clicks]"
	set tempPath "[file rootname $outputPath].export_$token.inp"
	set backupPath "${outputPath}.backup_$token"
	while {[file exists $tempPath] || [file exists $backupPath]} {
		append token _1
		set tempPath "[file rootname $outputPath].export_$token.inp"
		set backupPath "${outputPath}.backup_$token"
	}
	set rc [catch {
		hm_answernext yes
		*feoutputwithdata $::ThreeRodBend::hypermeshpath $tempPath 0 0 1 1 4
		if {![file isfile $tempPath] || [file size $tempPath] <= 0} {
			error "INP 文件未生成或为空：$outputPath\n导出模板：$::ThreeRodBend::hypermeshpath"
		}
	} message options]
	if {$rc} {
		catch {file delete -force $tempPath}
		return -options $options $message
	}
	if {[file exists $outputPath]} {
		if {![file isfile $outputPath]} { error "INP 目标不是文件：$outputPath\n新文件保留于：$tempPath" }
		file copy $outputPath $backupPath
	}
	if {[catch {file rename -force $tempPath $outputPath} message options]} {
		if {[file isfile $backupPath]} {
			if {[catch {file copy -force $backupPath $outputPath} restoreError]} {
				append message "\n旧 INP 恢复失败：$restoreError\n旧文件备份：$backupPath"
			} else {
				catch {file delete -force $backupPath}
			}
		}
		return -options $options "替换 INP 失败：$message\n新文件保留于：$tempPath"
	}
	catch {file delete -force $backupPath}
	return $outputPath
}

proc ::ThreeRodBend::ExportAutomaticCases {calculateTime massScale} {
	if {[string trim $::ThreeRodBend::hypermeshpath] eq ""} {
		error "未配置 Abaqus 导出模板。请在脚本同目录创建 hypermesh.ini，并写入模板路径。"
	}
	if {![file exists $::ThreeRodBend::hypermeshpath]} {
		error "Abaqus 导出模板不存在：$::ThreeRodBend::hypermeshpath"
	}

	hm_answernext yes
	set saveInfo [string trim [hm_info currentfile]]
	if {$saveInfo eq ""} {
		set saveInfo [tk_getSaveFile -parent .threeRodBend -defaultextension ".hm" \
			-filetypes {{"HyperMesh Files" {.hm}} {"All Files" {*.*}}} \
			-initialdir [pwd] -initialfile "filename.hm"]
		if {$saveInfo eq ""} { error "已取消保存，自动导出终止。" }
	}

	hm_answernext yes
	*writefile "$saveInfo" 1
	set saveInfo [file normalize $saveInfo]
	if {![file isfile $saveInfo]} {
		error "HM 文件保存失败，无法继续导出 INP：$saveInfo"
	}
	set fileDir [file dirname $saveInfo]
	set fileBase [file rootname [file tail $saveInfo]]
	if {[info exists ::env(THREEBAR_INP_EXPORT_DIR)] && $::env(THREEBAR_INP_EXPORT_DIR) ne ""} {
		set outputDir [file normalize $::env(THREEBAR_INP_EXPORT_DIR)]
	} else {
		set outputDir [file join $fileDir "3bar" $fileBase]
	}
	if {![file isdirectory $outputDir]} {
		file mkdir $outputDir
	}
	if {![file isdirectory $outputDir]} {
		error "无法创建 INP 输出目录：$outputDir"
	}

	set outputFiles {}
	set loadDirection ""
	set rc [catch {
		*setoption block_messages=1
		foreach loadDirection $::ThreeRodBend::LoadList {
			set valueText [::ThreeRodBend::InpLoadValueWithUnit $::ThreeRodBend::LoadType $::ThreeRodBend::LoadValue]
			set outputPath [file normalize \
				[file join $outputDir "${fileBase}_${loadDirection}_${valueText}.inp"]]

			::ThreeRodBend::MoveRod $loadDirection $::ThreeRodBend::LoadSet $::ThreeRodBend::LoadDis
			::ThreeRodBend::Updateloadstep $::ThreeRodBend::LoadType $loadDirection $calculateTime $massScale

			*retainmarkselections 0
			*createstringarray 4 "HMBOMCOMMENTS_XML" "HMSUBSYSTEMCOMMENTS_XML" "HMMATCOMMENTS_XML" "EXPORTIDS_SKIP"
			::ThreeRodBend::BindLoadCurveToLoadCollector
			::ThreeRodBend::ExportInpSafely $outputPath
			lappend outputFiles $outputPath
		}
	} msg opts]
	catch {*setoption block_messages=0}
	catch {*clearmarkall 1 2}
	if {$rc} {
		# 错误返回也携带本次已完成的文件；不从磁盘猜测，避免把旧 INP 算作成功。
		dict set opts -threerodexportfiles $outputFiles
		set completedCount [llength $outputFiles]
		set failureMessage "已完成 $completedCount/[llength $::ThreeRodBend::LoadList] 个方向的 INP 导出。"
		set nextIndex $completedCount
		if {$loadDirection ne ""} {
			append failureMessage "\n失败方向：$loadDirection"
			incr nextIndex
		}
		set remaining [lrange $::ThreeRodBend::LoadList $nextIndex end]
		if {[llength $remaining] > 0} {
			append failureMessage "\n未执行方向：[join $remaining {、}]"
		}
		append failureMessage "\n失败原因：$msg"
		if {$completedCount > 0} {
			append failureMessage "\n\n本次已生成的 INP 文件（已保留）："
			foreach path $outputFiles {
				append failureMessage "\n[file nativename $path]"
			}
		} else {
			append failureMessage "\n\n本次没有成功导出的 INP 文件。"
		}
		return -options $opts $failureMessage
	}
	return $outputFiles
}

proc ::ThreeRodBend::MakeAbaqusJobName {inputPath} {
	set jobName [file rootname [file tail $inputPath]]
	regsub -all {[^A-Za-z0-9_]} $jobName "_" jobName
	regsub -all {_+} $jobName "_" jobName
	set jobName [string trim $jobName "_"]
	if {$jobName eq ""} { set jobName "ThreeBarJob" }
	if {![regexp {^[A-Za-z]} $jobName]} { set jobName "J_$jobName" }
	return $jobName
}

proc ::ThreeRodBend::EscapeBatchValue {value} {
	# BAT 中百分号会触发变量展开，文件名里的单个 % 必须写成 %%。
	return [string map {% %%} $value]
}

proc ::ThreeRodBend::CreateAbaqusSubmissionBat {outputFiles} {
	if {[llength $outputFiles] == 0} { error "没有可提交的 INP 文件。" }
	set cpus [string trim $::ThreeRodBend::AbaqusCpus]
	if {![string is integer -strict $cpus] || $cpus <= 0} {
		error "单任务核数必须是大于 0 的整数。"
	}
	set parallelSubmit [expr {$::ThreeRodBend::ParallelSubmit ? 1 : 0}]

	# 导出过程返回的已经是绝对路径。旧版 Tcl 的 file normalize 在部分
	# Windows 重定向目录中会错误改写路径，因此这里保留原路径。
	set firstInput [lindex $outputFiles 0]
	set outputDir [file dirname $firstInput]
	set normalizedFiles {}
	foreach inputPath $outputFiles {
		if {![file exists $inputPath]} { error "待提交文件不存在：$inputPath" }
		if {![string equal -nocase [file dirname $inputPath] $outputDir]} {
			error "本次导出的 INP 不在同一目录，无法生成统一提交脚本。"
		}
		lappend normalizedFiles $inputPath
	}

	set batPath [file join $outputDir "submit_3bar_jobs.bat"]
	set bat [open $batPath w]
	fconfigure $bat -encoding utf-8 -translation crlf
	# UTF-8 BOM 配合 chcp 65001，保证中文路径在 cmd.exe 中可用。
	puts -nonewline $bat \uFEFF
	puts $bat {@echo off}
	puts $bat {chcp 65001 >nul}
	puts $bat {setlocal}
	# BAT 与 INP 位于同一目录，并把当前目录切到 BAT 所在目录；Abaqus 的
	# odb/dat/msg/sta/com/prt 等输出因此都会生成在 INP 同一路径下。
	puts $bat {cd /d "%~dp0"}
	puts $bat {set "ABAQUS_EXE="}
	foreach launcherPath [::ThreeRodBend::AbaqusLauncherCandidates] {
		set launcherPath [::ThreeRodBend::EscapeBatchValue [file nativename $launcherPath]]
		puts $bat "if not defined ABAQUS_EXE if exist \"$launcherPath\" set \"ABAQUS_EXE=$launcherPath\""
	}
	puts $bat {for /f "delims=" %%A in ('where abaqus 2^>nul') do if not defined ABAQUS_EXE set "ABAQUS_EXE=%%A"}
	puts $bat {if not defined ABAQUS_EXE (}
	puts $bat {  echo ERROR: Abaqus launcher was not found. > submit_3bar_error.log}
	puts $bat {  exit /b 9009}
	puts $bat {)}
	puts $bat {set "FAILED=0"}

	set usedJobNames [dict create]
	foreach inputPath $normalizedFiles {
		set jobName [::ThreeRodBend::MakeAbaqusJobName $inputPath]
		set baseJobName $jobName
		set suffix 1
		while {[dict exists $usedJobNames [string tolower $jobName]]} {
			incr suffix
			set jobName "${baseJobName}_$suffix"
		}
		dict set usedJobNames [string tolower $jobName] 1

		set inputName [::ThreeRodBend::EscapeBatchValue [file tail $inputPath]]
		if {$parallelSubmit} {
			puts $bat "echo Submitting Abaqus job $jobName in parallel ..."
			puts $bat "start \"$jobName\" /b \"%COMSPEC%\" /d /c call \"%ABAQUS_EXE%\" job=$jobName input=\"$inputName\" int cpus=$cpus ask_delete=OFF ^> \"${jobName}.submit.log\" 2^>^&1"
			puts $bat {if errorlevel 1 set "FAILED=1"}
		} else {
			puts $bat "echo Starting Abaqus job $jobName ..."
			puts $bat "call \"%ABAQUS_EXE%\" job=$jobName input=\"$inputName\" int cpus=$cpus ask_delete=OFF > \"${jobName}.submit.log\" 2>&1"
			puts $bat {if errorlevel 1 (}
			puts $bat "  echo ERROR: $jobName failed. See ${jobName}.submit.log"
			puts $bat {  set "FAILED=1"}
			puts $bat {) else (}
			puts $bat "  echo Abaqus job $jobName completed."
			puts $bat {)}
		}
	}
	if {$parallelSubmit} {
		puts $bat {echo All Abaqus jobs have been submitted in parallel.}
	}
	puts $bat {exit /b %FAILED%}
	close $bat
	return $batPath
}

proc ::ThreeRodBend::LaunchAbaqusSubmissionBat {batPath} {
	if {![file exists $batPath]} { error "提交脚本不存在：$batPath" }
	set nativeBatPath [file nativename $batPath]
	set pids [exec cmd.exe /d /c $nativeBatPath &]
	return $pids
}

proc ::ThreeRodBend::RunAutomatic {{submitMode "ASK"}} {
	if {$submitMode ni {ASK ALWAYS}} { error "未知的提交模式：$submitMode" }
	set autoButton .threeRodBend.f4.actions.auto
	set submitButton .threeRodBend.f4.actions.submit
	catch {$autoButton configure -state disabled -text "处理中..."}
	catch {$submitButton configure -state disabled -text "处理中..."}
	catch {update idletasks}

	set rc [catch {
		lassign [::ThreeRodBend::ReadAutomaticSettings] calculateTime massScale

		set metalId [::ThreeRodBend::GetComponentId $::ThreeRodBend::AutoMetalComp]
		set plasticId [::ThreeRodBend::GetComponentId $::ThreeRodBend::AutoPlasticComp]
		if {$metalId == $plasticId} { error "金属中框和塑胶中框不能选择同一个组件。" }

		set metalName [::ThreeRodBend::NormalizeMidComponentName $metalId METAL $::ThreeRodBend::MetalMaterialShortName]
		set plasticName [::ThreeRodBend::NormalizeMidComponentName $plasticId PLASTIC $::ThreeRodBend::PlasticMaterialShortName]
		set ::ThreeRodBend::AutoMetalComp $metalName
		set ::ThreeRodBend::AutoPlasticComp $plasticName

		::ThreeRodBend::EnsureComponentMesh $metalName
		::ThreeRodBend::EnsureComponentMesh $plasticName

		::ThreeRodBend::CteateHourglass
		set metalMaterial [::ThreeRodBend::RefreshMidMaterialProperty $metalName]
		set plasticMaterial [::ThreeRodBend::RefreshMidMaterialProperty $plasticName]
		::ThreeRodBend::DeleteMidTie $metalName $plasticName
		lassign [::ThreeRodBend::EnsureMidSurfaceSets \
			$metalName $plasticName] \
			metalSurfaceSetId plasticSurfaceSetId
		set cohesiveId [::ThreeRodBend::EnsureCohesiveInteraction]

		::ThreeRodBend::GenerateAutomaticCase $calculateTime $massScale $metalSurfaceSetId $plasticSurfaceSetId $cohesiveId
		set outputFiles [::ThreeRodBend::ExportAutomaticCases $calculateTime $massScale]
		list $outputFiles $metalMaterial $plasticMaterial $cohesiveId
	} result opts]

	catch {$autoButton configure -state normal -text "全自动创建并导出"}
	catch {$submitButton configure -state normal -text "全自动导出并提交计算"}
	::ThreeRodBend::FocusWindow
	if {$rc} {
		tk_messageBox -parent .threeRodBend -icon error -title "全自动流程失败" -message $result
		return
	}

	lassign $result outputFiles metalMaterial plasticMaterial cohesiveId
	set submitModeText [expr {$::ThreeRodBend::ParallelSubmit ? "并行" : "串行"}]
	set doSubmit [expr {$submitMode eq "ALWAYS"}]
	if {$submitMode eq "ASK"} {
		set answer [tk_messageBox -parent .threeRodBend -icon question -type yesno -default no \
			-title "是否提交计算" \
			-message "工况创建完成并成功导出 [llength $outputFiles] 个 INP 文件。是否立即提交 Abaqus 计算？\n提交方式：$submitModeText；单任务核数：$::ThreeRodBend::AbaqusCpus"]
		set doSubmit [expr {$answer eq "yes"}]
	}

	if {$doSubmit} {
		set submitRc [catch {
			set batPath [::ThreeRodBend::CreateAbaqusSubmissionBat $outputFiles]
			set submitPids [::ThreeRodBend::LaunchAbaqusSubmissionBat $batPath]
		} submitMsg submitOpts]
		if {$submitRc} {
			tk_messageBox -parent .threeRodBend -icon error -title "提交计算失败" \
				-message "INP 已成功导出，但 Abaqus 提交失败：\n$submitMsg"
			return
		}
		tk_messageBox -parent .threeRodBend -icon info -title "已提交计算" \
			-message "成功导出 [llength $outputFiles] 个 INP 文件，并已按$submitModeText方式启动 Abaqus 提交脚本（每任务 $::ThreeRodBend::AbaqusCpus 核）：\n$batPath"
		return
	}

	tk_messageBox -parent .threeRodBend -icon info -title "全自动流程完成" \
		-message "工况、材料属性和 COHESIVE 接触已刷新，成功导出 [llength $outputFiles] 个 INP 文件；未提交计算。"
}

proc ::ThreeRodBend::CreateFieldOutput_COHESIVE {timeinterval {bindToStep 1}} {
	::ThreeRodBend::EnsureCaseEntity outputblocks OUT_COHESIVE ""

	set Alloutputblocksname {} 
	*createmark outputblocks 1 all
	set alloutputblocksId [hm_getmark outputblocks 1]
	foreach outputblocksId $alloutputblocksId {
		set outputblocksname [hm_getvalue outputblocks id=$outputblocksId  dataname=name]
		lappend Alloutputblocksname $outputblocksname 
	}
	
	if {[lsearch $Alloutputblocksname "OUT_COHESIVE"] != -1} {	
	
		*createmark outputblocks 1 "OUT_COHESIVE"
		set COHESIVE_OutId [hm_getmark outputblocks 1]
		*setvalue outputblocks id=$COHESIVE_OutId STATUS=2 1564=1
		*setvalue outputblocks id=$COHESIVE_OutId STATUS=2 1565="FIELD"
		
		*setvalue outputblocks id=$COHESIVE_OutId STATUS=2 1576=1	
		*setvalue outputblocks id=$COHESIVE_OutId STATUS=2 1577=$timeinterval
		
		*setvalue outputblocks id=$COHESIVE_OutId STATUS=2 1603=1
		
		*setvalue outputblocks id=$COHESIVE_OutId STATUS=2 1614=1
		*setvalue outputblocks id=$COHESIVE_OutId STATUS=2 1616=2

		*setvalue outputblocks id=$COHESIVE_OutId STATUS=2 ROW=0 1617= {CSTRESS}
		*setvalue outputblocks id=$COHESIVE_OutId STATUS=2 ROW=1 1617= {CSDMG}
	
	} else {

		*createentity outputblocks includeid=0 name="OUT_COHESIVE"
		*createmark outputblocks 1 "OUT_COHESIVE"
		set COHESIVE_OutId [hm_getmark outputblocks 1]
		*setvalue outputblocks id=$COHESIVE_OutId STATUS=2 1564=1
		*setvalue outputblocks id=$COHESIVE_OutId STATUS=2 1565="FIELD"
		
		*setvalue outputblocks id=$COHESIVE_OutId STATUS=2 1576=1	
		*setvalue outputblocks id=$COHESIVE_OutId STATUS=2 1577=$timeinterval
		
		*setvalue outputblocks id=$COHESIVE_OutId STATUS=2 1603=1
		
		*setvalue outputblocks id=$COHESIVE_OutId STATUS=2 1614=1
		*setvalue outputblocks id=$COHESIVE_OutId STATUS=2 1616=2

		*setvalue outputblocks id=$COHESIVE_OutId STATUS=2 ROW=0 1617= {CSTRESS}
		*setvalue outputblocks id=$COHESIVE_OutId STATUS=2 ROW=1 1617= {CSDMG}
	}
	
	*createmark outputblocks 1 all
	set alloutputblocksId [hm_getmark outputblocks 1]	
	*createmark loadsteps 1 "ThreeRodLoad"
	set LoadStepId [hm_getmark loadsteps 1]
	if {$bindToStep} { *setvalue loadsteps id=$LoadStepId ob_ids={outputblocks $alloutputblocksId} }
}

proc ::ThreeRodBend::CreateFieldOutput_MID {timeinterval {bindToStep 1}} {
	::ThreeRodBend::EnsureCaseEntity outputblocks OUT_PEEQ ""
	::ThreeRodBend::EnsureCaseEntity sets MID-PEEQ-set ELSET
	*createmark sets 1 all
	set allsetids [hm_getmark sets 1]
	set allsetname []
	foreach setid $allsetids {
		set setname [hm_getvalue set id=$setid  dataname=name]
		lappend allsetname $setname 
	}

	if {[lsearch -exact $allsetname "MID-PEEQ-set"] != -1} {
	
		set midsetid [hm_getvalue set name=MID-PEEQ-set dataname=id]
		*setvalue sets id=$midsetid cardimage="ELSET"
		*setvalue sets id=$midsetid ids={comps }
		
		set MID [::ThreeRodBend::GetMidComponentIds]
		
		if {[llength $MID] >= 2} {
			*setvalue sets id=$midsetid ids={comps {*}$MID}
		} else {
		}
					
	} else {
		*createentity sets cardimage=ELSET includeid=0 name="MID-PEEQ-set"
		set midsetid [hm_getvalue set name=MID-PEEQ-set dataname=id]
		*setvalue sets id=$midsetid ids={comps }
		
		set MID [::ThreeRodBend::GetMidComponentIds]
		
		if {[llength $MID] >= 2} {
			*setvalue sets id=$midsetid ids={comps {*}$MID}
		} else {
		}
	}
		
	##PEEQ
	set Alloutputblocksname {} 
	*createmark outputblocks 1 all
	set alloutputblocksId [hm_getmark outputblocks 1]
	foreach outputblocksId $alloutputblocksId {
		set outputblocksname [hm_getvalue outputblocks id=$outputblocksId  dataname=name]
		lappend Alloutputblocksname $outputblocksname 
	}
	
	if {[lsearch $Alloutputblocksname "OUT_PEEQ"] != -1} {

		*createmark outputblocks 1 "OUT_PEEQ"
		set PEEQ_OutId [hm_getmark outputblocks 1]
		
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 643=0
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 124=0
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 125=0
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 1897=0
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 749=0
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 750=0
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 2219=0
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 207=0
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 189=0
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 745=0
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 693=0
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 1564=0
		
		#激活OUTPUT Name of outputblock
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 1565="FIELD"
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 1564=1
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 5563=1
		#設置SET集合
		*createmark sets 1 "MID-PEEQ-set"
		set MID_PEEQId [hm_getmark sets 1]
		
		#激活ElemOutput
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 1591=1
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 1592=1

		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 2544=2
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 2545={sets $MID_PEEQId}

		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 1576=1
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 1577=$timeinterval
		
		#設置場變量輸出
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 1601=1
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 ROW=0 1602= {PEEQ}
		
	} else {
		*createentity outputblocks includeid=0 name="OUT_PEEQ"
		*createmark outputblocks 1 "OUT_PEEQ"
		set PEEQ_OutId [hm_getmark outputblocks 1]
		#激活OUTPUT Name of outputblock
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 1565="FIELD"
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 1564=1
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 5563=1
		#設置SET集合
		*createmark sets 1 "MID-PEEQ-set"
		set MID_PEEQId [hm_getmark sets 1]
		
		#激活ElemOutput
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 1591=1
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 1592=1

		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 2544=2
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 2545={sets $MID_PEEQId}

		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 1576=1
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 1577=$timeinterval
		
		#設置場變量輸出
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 1601=1
		*setvalue outputblocks id=$PEEQ_OutId STATUS=2 ROW=0 1602= {PEEQ}
		
	}
	*createmark outputblocks 1 all
	set alloutputblocksId [hm_getmark outputblocks 1]	
	*createmark loadsteps 1 "ThreeRodLoad"
	set LoadStepId [hm_getmark loadsteps 1]
	if {$bindToStep} { *setvalue loadsteps id=$LoadStepId ob_ids={outputblocks $alloutputblocksId} }
}	

proc ::ThreeRodBend::CreateFieldOutput_U {timeinterval {bindToStep 1}} {
	::ThreeRodBend::EnsureCaseEntity outputblocks ALL_NODE_DIS ""
	set Alloutputblocksname {} 
	*createmark outputblocks 1 all
	set alloutputblocksId [hm_getmark outputblocks 1]
	foreach outputblocksId $alloutputblocksId {
		set outputblocksname [hm_getvalue outputblocks id=$outputblocksId  dataname=name]
		lappend Alloutputblocksname $outputblocksname 
	}
	
	if {[lsearch $Alloutputblocksname "ALL_NODE_DIS"] != -1} {
		*createmark outputblocks 1 "ALL_NODE_DIS"
		set DisOutId [hm_getmark outputblocks 1]
		
		*setvalue outputblocks id=$DisOutId STATUS=2 643=0
		*setvalue outputblocks id=$DisOutId STATUS=2 124=0
		*setvalue outputblocks id=$DisOutId STATUS=2 125=0
		*setvalue outputblocks id=$DisOutId STATUS=2 1897=0
		*setvalue outputblocks id=$DisOutId STATUS=2 749=0
		*setvalue outputblocks id=$DisOutId STATUS=2 750=0
		*setvalue outputblocks id=$DisOutId STATUS=2 2219=0
		*setvalue outputblocks id=$DisOutId STATUS=2 207=0
		*setvalue outputblocks id=$DisOutId STATUS=2 189=0
		*setvalue outputblocks id=$DisOutId STATUS=2 745=0
		*setvalue outputblocks id=$DisOutId STATUS=2 693=0
		*setvalue outputblocks id=$DisOutId STATUS=2 1564=0
		
		#激活OUTPUT Name of outputblock
		*setvalue outputblocks id=$DisOutId STATUS=2 1565="FIELD"
		*setvalue outputblocks id=$DisOutId STATUS=2 1564=1
		*setvalue outputblocks id=$DisOutId STATUS=2 5563=1
		#設置SET集合

		#激活NodeOutput
		*setvalue outputblocks id=$DisOutId STATUS=2 1582=1
		*setvalue outputblocks id=$DisOutId STATUS=2 1583=0
		*setvalue outputblocks id=$DisOutId STATUS=2 1576=1
		*setvalue outputblocks id=$DisOutId STATUS=2 1577=$timeinterval
		
		#設置場變量輸出
		*setvalue outputblocks id=$DisOutId STATUS=2 1589=1
		*setvalue outputblocks id=$DisOutId STATUS=2 ROW=0 1590= {U}
		
	} else {
		*createentity outputblocks includeid=0 name="ALL_NODE_DIS"
		*createmark outputblocks 1 "ALL_NODE_DIS"
		set DisOutId [hm_getmark outputblocks 1]
		#激活OUTPUT Name of outputblock
		*setvalue outputblocks id=$DisOutId STATUS=2 1565="FIELD"
		*setvalue outputblocks id=$DisOutId STATUS=2 1564=1
		*setvalue outputblocks id=$DisOutId STATUS=2 5563=1
		#設置SET集合

		#激活NodeOutput
		*setvalue outputblocks id=$DisOutId STATUS=2 1582=1
		*setvalue outputblocks id=$DisOutId STATUS=2 1583=0
		*setvalue outputblocks id=$DisOutId STATUS=2 1576=1
		*setvalue outputblocks id=$DisOutId STATUS=2 1577=$timeinterval
		
		#設置場變量輸出
		*setvalue outputblocks id=$DisOutId STATUS=2 1589=1
		*setvalue outputblocks id=$DisOutId STATUS=2 ROW=0 1590= {U}
	}
		
	*createmark outputblocks 1 all
	set alloutputblocksId [hm_getmark outputblocks 1]	
	*createmark loadsteps 1 "ThreeRodLoad"
	set LoadStepId [hm_getmark loadsteps 1]
	if {$bindToStep} { *setvalue loadsteps id=$LoadStepId ob_ids={outputblocks $alloutputblocksId} }
}

proc ::ThreeRodBend::CreateHISOutput_U_RF {timeinterval {bindToStep 1}} {
	::ThreeRodBend::EnsureCaseEntity outputblocks LoadRod_U_RF ""
	::ThreeRodBend::FindCaseEntity sets REF-LOADROD NSET
	set Alloutputblocksname {} 
	*createmark outputblocks 1 all
	set alloutputblocksId [hm_getmark outputblocks 1]
	foreach outputblocksId $alloutputblocksId {
		set outputblocksname [hm_getvalue outputblocks id=$outputblocksId  dataname=name]
		lappend Alloutputblocksname $outputblocksname 
	}
	
	if {[lsearch $Alloutputblocksname "LoadRod_U_RF"] != -1} {
		*createmark outputblocks 1 "LoadRod_U_RF"
		set OutId [hm_getmark outputblocks 1]
		
		*setvalue outputblocks id=$OutId STATUS=2 643=0
		*setvalue outputblocks id=$OutId STATUS=2 124=0
		*setvalue outputblocks id=$OutId STATUS=2 125=0
		*setvalue outputblocks id=$OutId STATUS=2 1897=0
		*setvalue outputblocks id=$OutId STATUS=2 749=0
		*setvalue outputblocks id=$OutId STATUS=2 750=0
		*setvalue outputblocks id=$OutId STATUS=2 2219=0
		*setvalue outputblocks id=$OutId STATUS=2 207=0
		*setvalue outputblocks id=$OutId STATUS=2 189=0
		*setvalue outputblocks id=$OutId STATUS=2 745=0
		*setvalue outputblocks id=$OutId STATUS=2 693=0
		*setvalue outputblocks id=$OutId STATUS=2 1564=0
		
		#激活OUTPUT Name of outputblock
		*setvalue outputblocks id=$OutId STATUS=2 1565="HISTORY"
		*setvalue outputblocks id=$OutId STATUS=2 1564=1
		*setvalue outputblocks id=$OutId STATUS=2 5563=1
		#設置SET集合
		*createmark sets 1 "REF-LOADROD"
		set nodeSetId [hm_getmark sets 1]
		
		#激活NodeOutput
		*setvalue outputblocks id=$OutId STATUS=2 1582=1
		*setvalue outputblocks id=$OutId STATUS=2 1583=1
		*setvalue outputblocks id=$OutId STATUS=2 2528=1
		*setvalue outputblocks id=$OutId STATUS=2 2529={sets $nodeSetId}

		#更改为历史變量輸出
		*createmark outputblocks 1 "LoadRod_U_RF"
		*attributeupdatestringmark outputblocks 1 1565 2 2 0 "HISTORY"

		*setvalue outputblocks id=$OutId STATUS=2 1576=1
		*setvalue outputblocks id=$OutId STATUS=2 1577=$timeinterval
		
		*setvalue outputblocks id=$OutId STATUS=2 1589=3
		*setvalue outputblocks id=$OutId STATUS=2 ROW=0 1590= {U3}
		*setvalue outputblocks id=$OutId STATUS=2 ROW=1 1590= {RF3}
		*setvalue outputblocks id=$OutId STATUS=2 ROW=2 1590= {CF3}
		
	} else {
		*createentity outputblocks includeid=0 name="LoadRod_U_RF"
		*createmark outputblocks 1 "LoadRod_U_RF"
		set OutId [hm_getmark outputblocks 1]
		
		#激活OUTPUT Name of outputblock
				*setvalue outputblocks id=$OutId STATUS=2 1565="HISTORY"
		*setvalue outputblocks id=$OutId STATUS=2 1564=1
		*setvalue outputblocks id=$OutId STATUS=2 5563=1
		#設置SET集合
		*createmark sets 1 "REF-LOADROD"
		set nodeSetId [hm_getmark sets 1]
		
		#激活NodeOutput
		*setvalue outputblocks id=$OutId STATUS=2 1582=1
		*setvalue outputblocks id=$OutId STATUS=2 1583=1
		*setvalue outputblocks id=$OutId STATUS=2 2528=1
		*setvalue outputblocks id=$OutId STATUS=2 2529={sets $nodeSetId}

		#更改为历史變量輸出
		*createmark outputblocks 1 "LoadRod_U_RF"
		*attributeupdatestringmark outputblocks 1 1565 2 2 0 "HISTORY"

		*setvalue outputblocks id=$OutId STATUS=2 1576=1
		*setvalue outputblocks id=$OutId STATUS=2 1577=$timeinterval
		
		*setvalue outputblocks id=$OutId STATUS=2 1589=3
		*setvalue outputblocks id=$OutId STATUS=2 ROW=0 1590= {U3}
		*setvalue outputblocks id=$OutId STATUS=2 ROW=1 1590= {RF3}
		*setvalue outputblocks id=$OutId STATUS=2 ROW=2 1590= {CF3}
	}
		
	*createmark outputblocks 1 all
	set alloutputblocksId [hm_getmark outputblocks 1]	
	*createmark loadsteps 1 "ThreeRodLoad"
	set LoadStepId [hm_getmark loadsteps 1]
	if {$bindToStep} { *setvalue loadsteps id=$LoadStepId ob_ids={outputblocks $alloutputblocksId} }
}

proc ::ThreeRodBend::CreateFieldOutput_S_LE {timeinterval {bindToStep 1}} {
	::ThreeRodBend::EnsureCaseEntity outputblocks ALL_ALLPHONECOAT_S ""
	::ThreeRodBend::EnsureCaseEntity sets Grav_Elements ELSET

	set Alloutputblocksname {} 
	*createmark outputblocks 1 all
	set alloutputblocksId [hm_getmark outputblocks 1]
	foreach outputblocksId $alloutputblocksId {
		set outputblocksname [hm_getvalue outputblocks id=$outputblocksId  dataname=name]
		lappend Alloutputblocksname $outputblocksname 
	}
	
	*createmark sets 1 all
	set allsetids [hm_getmark sets 1]
	set allsetname []
	foreach setid $allsetids {
		set setname [hm_getvalue set id=$setid  dataname=name]
		lappend allsetname $setname 
	}
	
	if {[lsearch -exact $allsetname "Grav_Elements"] != -1} {

		set allsetid [hm_getvalue set name=Grav_Elements dataname=id]
			
		*setvalue sets id=$allsetid cardimage=ELSET
		*setvalue sets id=$allsetid ids={comps }
		
		*createmark comps 1 all
		set allcompId [hm_getmark comps 1]
		*createmark comps 2 "SupportRod" "LoadRod"
		set RodId [hm_getmark comps 2]

		set CompList $allcompId
		foreach gid $RodId {
			set CompList [lsearch -all -inline -not -exact $CompList $gid]
		}
		if {[llength $CompList] > 1} {
			*setvalue sets id=$allsetid ids={comps {*}$CompList}
		} else {
		}
					
	} else {
		*createentity sets cardimage=ELSET includeid=0 name="Grav_Elements"
		set allsetid [hm_getvalue set name=Grav_Elements dataname=id]
		*setvalue sets id=$allsetid ids={comps }
		
		*createmark comps 1 all
		set allcompId [hm_getmark comps 1]
		*createmark comps 2 "SupportRod" "LoadRod"
		set RodId [hm_getmark comps 2]

		set CompList $allcompId
		foreach gid $RodId {
			set CompList [lsearch -all -inline -not -exact $CompList $gid]
		}
		if {[llength $CompList] > 1} {
			*setvalue sets id=$allsetid ids={comps {*}$CompList}
		} else {
		}
	}
	
	if {[lsearch $Alloutputblocksname "ALL_ALLPHONECOAT_S"] != -1} {
		*createmark outputblocks 1 "ALL_ALLPHONECOAT_S"
		set S_OutId [hm_getmark outputblocks 1]
		
		*setvalue outputblocks id=$S_OutId STATUS=2 643=0
		*setvalue outputblocks id=$S_OutId STATUS=2 124=0
		*setvalue outputblocks id=$S_OutId STATUS=2 125=0
		*setvalue outputblocks id=$S_OutId STATUS=2 1897=0
		*setvalue outputblocks id=$S_OutId STATUS=2 749=0
		*setvalue outputblocks id=$S_OutId STATUS=2 750=0
		*setvalue outputblocks id=$S_OutId STATUS=2 2219=0
		*setvalue outputblocks id=$S_OutId STATUS=2 207=0
		*setvalue outputblocks id=$S_OutId STATUS=2 189=0
		*setvalue outputblocks id=$S_OutId STATUS=2 745=0
		*setvalue outputblocks id=$S_OutId STATUS=2 693=0
		*setvalue outputblocks id=$S_OutId STATUS=2 1564=0
		
		#激活OUTPUT Name of outputblock
		*setvalue outputblocks id=$S_OutId STATUS=2 1565="FIELD"
		*setvalue outputblocks id=$S_OutId STATUS=2 1564=1
		*setvalue outputblocks id=$S_OutId STATUS=2 5563=1
		
		#設置SET集合
		*createmark sets 1 "Grav_Elements"
		set ALLPHONECOATId [hm_getmark sets 1]
		
		#激活ElemOutput
		*setvalue outputblocks id=$S_OutId STATUS=2 1591=1
		*setvalue outputblocks id=$S_OutId STATUS=2 1592=1

		*setvalue outputblocks id=$S_OutId STATUS=2 2544=2
		*setvalue outputblocks id=$S_OutId STATUS=2 2545={sets $ALLPHONECOATId}

		*setvalue outputblocks id=$S_OutId STATUS=2 1576=1
		*setvalue outputblocks id=$S_OutId STATUS=2 1577=$timeinterval
		
		#設置場變量輸出
		*setvalue outputblocks id=$S_OutId STATUS=2 1601=3
		*setvalue outputblocks id=$S_OutId STATUS=2 ROW=0 1602= {S}
		*setvalue outputblocks id=$S_OutId STATUS=2 ROW=1 1602= {LE}
		*setvalue outputblocks id=$S_OutId STATUS=2 ROW=2 1602= {SDEG,STATUS}
		
	} else {
		*createentity outputblocks includeid=0 name="ALL_ALLPHONECOAT_S"
		*createmark outputblocks 1 "ALL_ALLPHONECOAT_S"
		set S_OutId [hm_getmark outputblocks 1]
		#激活OUTPUT Name of outputblock
		*setvalue outputblocks id=$S_OutId STATUS=2 1565="FIELD"
		*setvalue outputblocks id=$S_OutId STATUS=2 1564=1
		*setvalue outputblocks id=$S_OutId STATUS=2 5563=1
		
		#設置SET集合
		*createmark sets 1 "Grav_Elements"
		set ALLPHONECOATId [hm_getmark sets 1]
		
		#激活ElemOutput
		*setvalue outputblocks id=$S_OutId STATUS=2 1591=1
		*setvalue outputblocks id=$S_OutId STATUS=2 1592=1

		*setvalue outputblocks id=$S_OutId STATUS=2 2544=2
		*setvalue outputblocks id=$S_OutId STATUS=2 2545={sets $ALLPHONECOATId}

		*setvalue outputblocks id=$S_OutId STATUS=2 1576=1
		*setvalue outputblocks id=$S_OutId STATUS=2 1577=$timeinterval
		
		#設置場變量輸出
		*setvalue outputblocks id=$S_OutId STATUS=2 1601=3
		*setvalue outputblocks id=$S_OutId STATUS=2 ROW=0 1602= {S}
		*setvalue outputblocks id=$S_OutId STATUS=2 ROW=1 1602= {LE}
		*setvalue outputblocks id=$S_OutId STATUS=2 ROW=2 1602= {SDEG,STATUS}
	}
	
	*createmark outputblocks 1 all
	set alloutputblocksId [hm_getmark outputblocks 1]	
	*createmark loadsteps 1 "ThreeRodLoad"
	set LoadStepId [hm_getmark loadsteps 1]
	if {$bindToStep} { *setvalue loadsteps id=$LoadStepId ob_ids={outputblocks $alloutputblocksId} }
}

proc ::ThreeRodBend::CreateRod { Dia } {

	if { $Dia != 0 } {
	
		*nodecleartempmark 
		*createmark comps 1 all
		set allcompids [hm_getmark comps 1]
		
		set allcompname []
		foreach compid $allcompids {
			set compname [hm_getvalue comps id=$compid  dataname=name]
			lappend allcompname $compname
		}
		
		if {[lsearch -exact $allcompname "tempRod"] != -1} {
			catch {
				*createmark lines 1 "by comp" "tempRod"
				*deletemark lines 1
			}
			*createmark surfs 1 "by comp" "tempRod"	
			catch {*deletemark surfs 1}	
			*createmark elems 1 "by comp" "tempRod"	
			catch {	*deletemark elems 1	}
			*createmark solid 1 "by comp" "tempRod"	
			catch {	*deletemark solid 1	}

		} else {
			*createentity comps includeid=0 name="tempRod"
		}

		*currentcollector components "tempRod"
		
		*createnode 0 0 0 0 0 0
		set node_id [hm_getclosestnode 0 0 0]
		*createlist nodes 1 $node_id
		*createvector 1 1 0 0
		*createcirclefromcenterradius 1 1 [expr {$Dia/2.0}] 360 0

		*surfacemode 4
		*createmark lines 1 "by comp" "tempRod"
		*createplane 1 1 0 0 0 0 0
		*splinesurface lines 1 1 1 65
		
		*createmark comps 1 all
		set allcompId [hm_getmark comps 1]
		*createmark comps 2 "SupportRod" "LoadRod" "tempRod" "Support1" "Support2"
		set GroundId [hm_getmark comps 2]

		set CompList $allcompId
		foreach gid $GroundId {
			set CompList [lsearch -all -inline -not -exact $CompList $gid]
		}
		
		*createmark components 1 {*}$CompList
		set allboxsize [hm_getboundingbox comps 1 1 0 0]
		set minx [lindex $allboxsize 0]
		set miny [lindex $allboxsize 1]
		set minz [lindex $allboxsize 2]
		set maxx [lindex $allboxsize 3]
		set maxy [lindex $allboxsize 4]
		set maxz [lindex $allboxsize 5]
		
		set PhoneWeight [expr {$maxx - $minx}]
		
		*createmark surfaces 1 "by comp" "tempRod"
		*createvector 1 1 0 0
		*translatemark surfaces 1 1 [expr {-1.25*$PhoneWeight}]
		
		*createmark surfaces 1 "by comp" "tempRod"
		*solid_extrude_from_surfs 1 [expr {2.5*$PhoneWeight}] 0 0 9 0
		
		*solidmap_begin 0
		*solidmap_prepare_usrdataptr "SOURCE" 4
		*solidmap_prepare_usrdataptr "DEST" 4
		*solidmap_prepare_usrdataptr "ALONG" 32
		*createmark solids 1 [hm_latestentityid solids]
		*solid_prepare_entitylst solids 0
		*solidmap_set_source_size 0.5

		*solidmap_end 10370 0.5 0 0

		
		if {[lsearch -exact $allcompname "LoadRod"] != -1} {
			catch {
				*createmark lines 1 "by comp" "LoadRod"
				*deletemark lines 1
			}
			*createmark surfs 1 "by comp" "LoadRod"	
			catch {*deletemark surfs 1}	
			*createmark elems 1 "by comp" "LoadRod"	
			catch {	*deletemark elems 1	}
			*createmark solid 1 "by comp" "LoadRod"	
			catch {	*deletemark solid 1	}

		} else {
			*createentity comps includeid=0 name="LoadRod"
		}
		
		*currentcollector components "LoadRod"
		*createmark elems 1 "tempRod"	
		*duplicatemark elements 1 1
		
		if {[lsearch -exact $allcompname "Support1"] != -1} {
			catch {
				*createmark lines 1 "by comp" "Support1"
				*deletemark lines 1
			}
			*createmark surfs 1 "by comp" "Support1"	
			catch {*deletemark surfs 1}	
			*createmark elems 1 "by comp" "Support1"	
			catch {	*deletemark elems 1	}
			*createmark solid 1 "by comp" "Support1"	
			catch {	*deletemark solid 1	}

		} else {
			*createentity comps includeid=0 name="Support1"
		}
		
		*currentcollector components "Support1"
		*createmark elems 1 "tempRod"	
		*duplicatemark elements 1 1
		
		if {[lsearch -exact $allcompname "Support2"] != -1} {
			catch {
				*createmark lines 1 "by comp" "Support2"
				*deletemark lines 1
			}
			*createmark surfs 1 "by comp" "Support2"	
			catch {*deletemark surfs 1}	
			*createmark elems 1 "by comp" "Support2"	
			catch {	*deletemark elems 1	}
			*createmark solid 1 "by comp" "Support2"	
			catch {	*deletemark solid 1	}

		} else {
			*createentity comps includeid=0 name="Support2"
		}
		
		*currentcollector components "Support2"
		*createmark elems 1 "tempRod"	
		*duplicatemark elements 1 1
		
		*createmark components 1 "tempRod"
		*deletemark components 1
			
		if {[lsearch -exact $allcompname "SupportRod"] != -1} {
			catch {
				*createmark lines 1 "by comp" "SupportRod"
				*deletemark lines 1
			}
			*createmark surfs 1 "by comp" "SupportRod"	
			catch {*deletemark surfs 1}	
			*createmark elems 1 "by comp" "SupportRod"	
			catch {	*deletemark elems 1	}
			*createmark solid 1 "by comp" "SupportRod"	
			catch {	*deletemark solid 1	}
		} else {
			*createentity comps includeid=0 name="SupportRod"
		}
		
		*createmark elems 1 "by comp" "Support1"
		set ::ThreeRodBend::Supportminlist [hm_getmark elems 1]
		*createmark elements 1 "by comp" "Support1"
		*movemark elements 1 "SupportRod"

		*createmark elems 1 "by comp" "Support2"
		set ::ThreeRodBend::Supportmaxlist [hm_getmark elems 1]	
		*createmark elements 1 "by comp" "Support2"
		*movemark elements 1 "SupportRod"
		
		*createmark components 1 "Support1" "Support2"
		*deletemark components 1
			
		*createmark elems 1 "LoadRod" "SupportRod"
		*elementtype 208 7
		*elementsettypes 1
		
		*createmark components 1 "LoadRod"
		set Loadboxsize [hm_getboundingbox comps 1 1 0 0]
		set minx_Load [lindex $Loadboxsize 0]
		set miny_Load [lindex $Loadboxsize 1]
		set minz_Load [lindex $Loadboxsize 2]
		set maxx_Load [lindex $Loadboxsize 3]
		set maxy_Load [lindex $Loadboxsize 4]
		set maxz_Load [lindex $Loadboxsize 5]

		*createmark comps 1 "LoadRod"
		*createvector 1 1 0 0
		catch {*translatemark components 1 1 [expr  {( $minx + $maxx )/2-( $minx_Load + $maxx_Load )/2}]}
		
		*createvector 1 0 1 0
		catch {*translatemark components 1 1 [expr  {( $miny + $maxy )/2-( $miny_Load + $maxy_Load )/2}]}
		
		*createvector 1 0 0 1
		catch {*translatemark components 1 1 [expr {($maxz - $minz_Load) - 0.005}]}
	
		*createmark elems 1 "by box" $minx $miny $minz $maxx [expr {$miny+0.4*($maxy-$miny)}] $maxz 0 "inside" 0 0 0
		set boxsize1 [hm_getboundingbox elems 1 1 0 0]
		set minx_boxsize1 [lindex $boxsize1 0]
		set miny_boxsize1 [lindex $boxsize1 1]
		set minz_boxsize1 [lindex $boxsize1 2]
		set maxx_boxsize1 [lindex $boxsize1 3]
		set maxy_boxsize1 [lindex $boxsize1 4]
		set maxz_boxsize1 [lindex $boxsize1 5]
	
		*createmark elems 1 {*}$::ThreeRodBend::Supportminlist
		set support1boxsize [hm_getboundingbox elems 1 1 0 0]
		set minx_support1 [lindex $support1boxsize 0]
		set miny_support1 [lindex $support1boxsize 1]
		set minz_support1 [lindex $support1boxsize 2]
		set maxx_support1 [lindex $support1boxsize 3]
		set maxy_support1 [lindex $support1boxsize 4]
		set maxz_support1 [lindex $support1boxsize 5]
		
		*createmark elems 1 {*}$::ThreeRodBend::Supportminlist
		
		*createvector 1 1 0 0
		catch {*translatemark elems 1 1 [expr  {( $minx_boxsize1 + $maxx_boxsize1 )/2-( $minx_support1 + $maxx_support1 )/2}]}
		*createvector 1 0 1 0
		catch {*translatemark elems 1 1 [expr  { $miny_boxsize1 + 5 -( $miny_support1 + $maxy_support1 )/2}]}
		*createvector 1 0 0 1
		catch {*translatemark elems 1 1 [expr {($minz_boxsize1 - $maxz_support1) - 0.005}]}
	
	
		*createmark elems 1 "by box" $minx [expr {$maxy-0.4*($maxy-$miny)}] $minz $maxx $maxy $maxz 0 "inside" 0 0 0
		set boxsize2 [hm_getboundingbox elems 1 1 0 0]
		set minx_boxsize2 [lindex $boxsize2 0]
		set miny_boxsize2 [lindex $boxsize2 1]
		set minz_boxsize2 [lindex $boxsize2 2]
		set maxx_boxsize2 [lindex $boxsize2 3]
		set maxy_boxsize2 [lindex $boxsize2 4]
		set maxz_boxsize2 [lindex $boxsize2 5]
		
		*createmark elems 1 {*}$::ThreeRodBend::Supportmaxlist
		set support2boxsize [hm_getboundingbox elems 1 1 0 0]
		set minx_support2 [lindex $support2boxsize 0]
		set miny_support2 [lindex $support2boxsize 1]
		set minz_support2 [lindex $support2boxsize 2]
		set maxx_support2 [lindex $support2boxsize 3]
		set maxy_support2 [lindex $support2boxsize 4]
		set maxz_support2 [lindex $support2boxsize 5]
	
		*createmark elems 1 {*}$::ThreeRodBend::Supportmaxlist
		*createvector 1 1 0 0
		catch {*translatemark elems 1 1 [expr  {( $minx_boxsize2 + $maxx_boxsize2 )/2-( $minx_support2 + $maxx_support2 )/2}]}
		*createvector 1 0 1 0
		catch {*translatemark elems 1 1 [expr  { $maxy_boxsize2 - 5 -( $miny_support2 + $maxy_support2 )/2}]}
		*createvector 1 0 0 1
		catch {*translatemark elems 1 1 [expr {($minz_boxsize2 - $maxz_support2) - 0.005}]}		
		
	} else {
	
	}
	
	::ThreeRodBend::RefreshRodCaseSettings 1
}

# bindings 为 {杆名 组件ID 参考集合ID} 列表。先为所有预设保留同名对象，
# 再按 ID 顺序补位，避免先处理的杆抢占另一根杆的同名刚体属性。
proc ::ThreeRodBend::RefreshRodRigidProperties {bindings} {
	set records {}
	set allNames {}
	*createmark props 1 all
	foreach id [hm_getmark props 1] {
		# 全量读取成功后才开始改名/写入/删除，读取失败不得当作不存在。
		set name [hm_getvalue props id=$id dataname=name]
		set card [hm_getvalue props id=$id dataname=cardimage]
		dict lappend allNames $name $id
		if {$card eq "RIGID_BODY"} { dict set records $id $name }
	}
	set assigned {}
	set keep {}
	foreach binding $bindings {
		lassign $binding rod compId setId
		set name RIGID-$rod
		if {[dict exists $allNames $name]} {
			set ids [lsort -integer [dict get $allNames $name]]
			foreach id $ids {
				if {![dict exists $records $id]} {
					error "属性 $name (ID=$id) 的 cardimage 不是 RIGID_BODY；未覆盖该对象。"
				}
			}
			set id [lindex $ids 0]
			dict set assigned $rod $id
			lappend keep $id
		}
	}
	set available {}
	foreach id [lsort -integer [dict keys $records]] {
		if {[lsearch -exact $keep $id] < 0} { lappend available $id }
	}
	foreach binding $bindings {
		lassign $binding rod compId setId
		if {[dict exists $assigned $rod]} { continue }
		if {[llength $available] > 0} {
			set id [lindex $available 0]
			set available [lrange $available 1 end]
		} else {
			set id [::ThreeRodBend::EnsureCaseEntity props RIGID-$rod RIGID_BODY]
		}
		dict set assigned $rod $id
		lappend keep $id
	}
	foreach binding $bindings {
		lassign $binding rod compId setId
		set id [dict get $assigned $rod]
		set name RIGID-$rod
		if {[hm_getvalue props id=$id dataname=name] ne $name} {
			*setvalue props id=$id name=$name
		}
		*setvalue props id=$id STATUS=2 3329=2
		*setvalue props id=$id STATUS=2 3330={sets $setId}
		*setvalue props id=$id STATUS=2 1523=1
		*setvalue props id=$id STATUS=2 1524={comps $compId}
		foreach {attr expected} [list name $name cardimage RIGID_BODY 3329 2 3330 $setId 1523 1 1524 $compId] {
			set actual [hm_getvalue props id=$id dataname=$attr]
			if {$actual ne $expected} { error "$name (ID=$id) 更新后参数 $attr 不一致（实际：$actual，预设：$expected）。" }
		}
	}
	# 先确保保留对象绑定正确，再删除未被选中的 RIGID_BODY；不删除其他类型属性。
	if {[llength $available] > 0} {
		*createmark props 1 {*}$available
		*deletemark props 1
	}
	set remaining {}
	*createmark props 1 all
	foreach id [hm_getmark props 1] {
		if {[hm_getvalue props id=$id dataname=cardimage] eq "RIGID_BODY"} { lappend remaining $id }
	}
	if {[lsort -integer $remaining] ne [lsort -integer $keep]} {
		error "RIGID_BODY 清理后数量或对象不符（实际 ID：$remaining，预设 ID：$keep）。"
	}
	# 清理完成后再按预设名称反查，确认名称唯一且仍对应本次分配的属性 ID。
	foreach binding $bindings {
		lassign $binding rod compId setId
		set name RIGID-$rod
		set expectedId [dict get $assigned $rod]
		set actualId [::ThreeRodBend::FindCaseEntity props $name RIGID_BODY]
		if {$actualId ne $expectedId} {
			error "刚体属性名称确认失败：$name 对应 ID=$actualId，预设分配 ID=$expectedId。"
		}
	}
	return $assigned
}

# 仅更新杆的工况实体，不重新生成几何；每个杆组件仍只引用一个参考点。
proc ::ThreeRodBend::RefreshRodCaseSettings {{refreshReferenceNodes 0}} {
	set bindings {}
	foreach {rod setName} {LoadRod REF-LOADROD SupportRod REF-SUPPORTROD} {
		set compId [::ThreeRodBend::GetComponentId $rod]
		set setId [::ThreeRodBend::EnsureCaseEntity sets $setName NSET]
		set nodes [hm_getvalue sets id=$setId dataname=ids]
		*createmark nodes 1 $rod
		set rodNodes [hm_getmark nodes 1]
		if {[llength $rodNodes] == 0} { error "$rod 中未找到参考节点。" }
		if {$refreshReferenceNodes || [llength $nodes] != 1 ||
			[lsearch -exact $rodNodes [lindex $nodes 0]] < 0} {
			*setvalue sets id=$setId ids={nodes [lindex $rodNodes 0]}
		}
		set matId [::ThreeRodBend::EnsureCaseEntity mats $rod ABAQUS_MATERIAL]
		foreach {attr value} {182 1 184 1 183 2.4e-3 104 1 105 1 26 1 4 0.2 3 235000} {
			*setvalue mats id=$matId STATUS=2 $attr=$value
		}
		set propId [::ThreeRodBend::EnsureCaseEntity props $rod SOLIDSECTION]
		*setvalue props id=$propId materialid={mats $matId}
		*setvalue comps id=$compId propertyid={props $propId}

		lappend bindings [list $rod $compId $setId]
	}
	::ThreeRodBend::RefreshRodRigidProperties $bindings
}

proc ::ThreeRodBend::CreateGeneralContact {{metalSurfaceSetId ""} {plasticSurfaceSetId ""} {cohesiveGroupId ""}} {
	set configureCohesive [expr {
		$metalSurfaceSetId ne "" || $plasticSurfaceSetId ne "" || $cohesiveGroupId ne ""
	}]
	if {$configureCohesive} {
		if {$metalSurfaceSetId eq "" || $plasticSurfaceSetId eq "" || $cohesiveGroupId eq ""} {
			error "配置 General_CONTACT 的 COHESIVE 接触时，金属 Set、塑胶 Set 和 COHESIVE Group ID 缺一不可。"
		}
		return [::ThreeRodBend::CreateGeneralContactPairs \
			[list [list $metalSurfaceSetId $plasticSurfaceSetId]] $cohesiveGroupId]
	}
	return [::ThreeRodBend::CreateGeneralContactPairs {} ""]
}

proc ::ThreeRodBend::CreateGeneralContactPairs {surfacePairs cohesiveGroupId} {
	::ThreeRodBend::FindCaseEntity groups General_CONTACT General_CONTACT
	::ThreeRodBend::FindCaseEntity groups Friction_001 SURFACE_INTERACTION

	*createmark groups 1 all
	set allgroupids [hm_getmark groups 1]
	
	set allgroupname {}
	set generalContactIds {}
	set conflictingGeneralContactNameIds {}
	foreach groupid $allgroupids {
		set groupname [hm_getvalue groups id=$groupid  dataname=name]
		lappend allgroupname $groupname
		set groupCardImage ""
		catch {set groupCardImage [hm_getvalue groups id=$groupid dataname=cardimage]}
		if {$groupCardImage eq "General_CONTACT"} {
			lappend generalContactIds $groupid
		} elseif {$groupname eq "General_CONTACT"} {
			lappend conflictingGeneralContactNameIds $groupid
		}
	}
	set generalContactIds [lsort -integer -unique $generalContactIds]

	if {[llength $conflictingGeneralContactNameIds] > 0} {
		error "名为 General_CONTACT 的 Group 已存在，但其 cardimage 不是 General_CONTACT。"
	}

	# 全模型只保留一个 General_CONTACT。优先保留已经使用规范名称的对象；
	# 若都未使用规范名称，则保留 ID 最小的对象，最后统一重命名。
	if {[llength $generalContactIds] > 1} {
		set keepGeneralContactId ""
		foreach gid $generalContactIds {
			if {![catch {set groupName [hm_getvalue groups id=$gid dataname=name]}] &&
				$groupName eq "General_CONTACT"} {
				set keepGeneralContactId $gid
				break
			}
		}
		if {$keepGeneralContactId eq ""} {
			set keepGeneralContactId [lindex $generalContactIds 0]
		}

		set duplicateGeneralContactIds {}
		foreach gid $generalContactIds {
			if {$gid ne $keepGeneralContactId} {
				lappend duplicateGeneralContactIds $gid
			}
		}
		if {[llength $duplicateGeneralContactIds] > 0} {
			*createmark groups 1 {*}$duplicateGeneralContactIds
			*deletemark groups 1
		}
		set generalContactIds [list $keepGeneralContactId]
	}
	
	if {[lsearch -exact $allgroupname "Friction_001"] != -1} {
		*createmark groups 1 "Friction_001"
		set Fricition_001id [hm_getvalue groups name="Friction_001" dataname=id]
		
		*setvalue groups id=$Fricition_001id STATUS=2 64=1
		*setvalue groups id=$Fricition_001id STATUS=2 1888=1
		*setvalue groups id=$Fricition_001id STATUS=2 91=0
		*setvalue groups id=$Fricition_001id STATUS=2 93=0
		*setvalue groups id=$Fricition_001id STATUS=2 78=0
		*setvalue groups id=$Fricition_001id STATUS=2 95=0
		*setvalue groups id=$Fricition_001id STATUS=0 133=1
		*setvalue groups id=$Fricition_001id STATUS=2 108={0}
		*setvalue groups id=$Fricition_001id STATUS=2 116={0}
		*setvalue groups id=$Fricition_001id STATUS=2 122={0}
		*setvalue groups id=$Fricition_001id STATUS=2 123={0}
		*setvalue groups id=$Fricition_001id STATUS=2 108=0.1
		
		if {[llength $generalContactIds] > 0} {
		
			set General_CONTACTid [lindex $generalContactIds 0]
			*createmark groups 1 $General_CONTACTid
				
			*splitcontactfromcontactgroup $General_CONTACTid
			*setvalue groups id=$General_CONTACTid STATUS=2 4577=1
			*setvalue groups id=$General_CONTACTid STATUS=2 1973=1
			*setvalue groups id=$General_CONTACTid STATUS=0 1974=1
			*setvalue groups id=$General_CONTACTid STATUS=0 1955=1
			*setvalue groups id=$General_CONTACTid STATUS=2 1975={sets 0}
			*setvalue groups id=$General_CONTACTid STATUS=2 1976={sets 0}
			*setvalue groups id=$General_CONTACTid STATUS=2 1977={groups $Fricition_001id}

		} else {
		
			*createentity groups cardimage="General_CONTACT" includeid=0 name="General_CONTACT"	
			set General_CONTACTid [hm_getvalue groups name="General_CONTACT" dataname=id]	
			
			*splitcontactfromcontactgroup $General_CONTACTid
			*setvalue groups id=$General_CONTACTid STATUS=2 4577=1
			*setvalue groups id=$General_CONTACTid STATUS=2 1973=1
			*setvalue groups id=$General_CONTACTid STATUS=0 1974=1
			*setvalue groups id=$General_CONTACTid STATUS=0 1961=1
			*setvalue groups id=$General_CONTACTid STATUS=0 1955=1
			*setvalue groups id=$General_CONTACTid STATUS=2 1975={sets 0}
			*setvalue groups id=$General_CONTACTid STATUS=2 1976={sets 0}
			*setvalue groups id=$General_CONTACTid STATUS=2 1977={groups $Fricition_001id}
		}
	} else {
		*createentity groups cardimage=SURFACE_INTERACTION includeid=0 name=Friction_001
		set Fricition_001id [hm_getvalue groups name="Friction_001" dataname=id]
		*splitcontactfromcontactgroup $Fricition_001id

		*setvalue groups id=$Fricition_001id STATUS=2 64=1
		*setvalue groups id=$Fricition_001id STATUS=2 1888=1
		*setvalue groups id=$Fricition_001id STATUS=2 91=0
		*setvalue groups id=$Fricition_001id STATUS=2 93=0
		*setvalue groups id=$Fricition_001id STATUS=2 78=0
		*setvalue groups id=$Fricition_001id STATUS=2 95=0
		*setvalue groups id=$Fricition_001id STATUS=0 133=1
		*setvalue groups id=$Fricition_001id STATUS=2 108={0}
		*setvalue groups id=$Fricition_001id STATUS=2 116={0}
		*setvalue groups id=$Fricition_001id STATUS=2 122={0}
		*setvalue groups id=$Fricition_001id STATUS=2 123={0}
		*setvalue groups id=$Fricition_001id STATUS=2 108=0.1
		if {[llength $generalContactIds] > 0} {
		
			set General_CONTACTid [lindex $generalContactIds 0]
			*createmark groups 1 $General_CONTACTid
				
			*splitcontactfromcontactgroup $General_CONTACTid
			*setvalue groups id=$General_CONTACTid STATUS=2 4577=1
			*setvalue groups id=$General_CONTACTid STATUS=2 1973=1
			*setvalue groups id=$General_CONTACTid STATUS=0 1974=1
			*setvalue groups id=$General_CONTACTid STATUS=2 1975={sets 0}
			*setvalue groups id=$General_CONTACTid STATUS=2 1976={sets 0}
			*setvalue groups id=$General_CONTACTid STATUS=2 1977={groups $Fricition_001id}
			
		} else {
			*createentity groups cardimage="General_CONTACT" includeid=0 name="General_CONTACT"	
			set General_CONTACTid [hm_getvalue groups name="General_CONTACT" dataname=id]	
			
			*splitcontactfromcontactgroup $General_CONTACTid
			*setvalue groups id=$General_CONTACTid STATUS=2 4577=1
			*setvalue groups id=$General_CONTACTid STATUS=2 1973=1
			*setvalue groups id=$General_CONTACTid STATUS=0 1974=1
			*setvalue groups id=$General_CONTACTid STATUS=2 1975={sets 0}
			*setvalue groups id=$General_CONTACTid STATUS=2 1976={sets 0}
			*setvalue groups id=$General_CONTACTid STATUS=2 1977={groups $Fricition_001id}
		}	
	}

	if {![info exists General_CONTACTid] || $General_CONTACTid eq ""} {
		error "未能创建或取得类型为 General_CONTACT 的 Group。"
	}
	# 当前名称已正确时不能再次执行同名重命名，HyperMesh 会报
	# "The name specified already exists in the database."。
	set currentGeneralContactName \
		[hm_getvalue groups id=$General_CONTACTid dataname=name]
	if {$currentGeneralContactName ne "General_CONTACT"} {
		# split 后如果数据库中出现了另一个规范名称的 General Contact，
		# 优先复用该对象并删除当前重复项；否则才执行重命名。
		*createmark groups 1 "General_CONTACT"
		set namedGeneralContactIds [hm_getmark groups 1]
		if {[llength $namedGeneralContactIds] > 0} {
			set namedGeneralContactId [lindex $namedGeneralContactIds 0]
			set namedCardImage \
				[hm_getvalue groups id=$namedGeneralContactId dataname=cardimage]
			if {$namedCardImage ne "General_CONTACT"} {
				error "名为 General_CONTACT 的 Group 已存在，但其 cardimage 不是 General_CONTACT。"
			}
			if {$namedGeneralContactId ne $General_CONTACTid} {
				*createmark groups 1 $General_CONTACTid
				*deletemark groups 1
				set General_CONTACTid $namedGeneralContactId
			}
		} else {
			*setvalue groups id=$General_CONTACTid name="General_CONTACT"
		}
	}

	# 无论是原对象、新建对象，还是 split 后复用的规范名称对象，
	# 都在最终确定 ID 后统一刷新 General Contact 基础参数。
	# STATUS=0 的初始化不能保证接触域开关已启用；首次创建也必须显式写入。
	*setvalue groups id=$General_CONTACTid STATUS=2 1955=1
	*setvalue groups id=$General_CONTACTid STATUS=2 1956=0
	*setvalue groups id=$General_CONTACTid STATUS=2 4577=1
	*setvalue groups id=$General_CONTACTid STATUS=2 1973=1

	set configureCohesive [expr {[llength $surfacePairs] > 0 || $cohesiveGroupId ne ""}]
	if {$configureCohesive} {
		if {[llength $surfacePairs] == 0 || $cohesiveGroupId eq ""} {
			error "配置 General_CONTACT 的 COHESIVE 接触时，接触面配对列表和 COHESIVE Group ID 缺一不可。"
		}
		if {![info exists Fricition_001id] || $Fricition_001id eq ""} {
			error "未能取得 Friction_001 的 Group ID。"
		}
		set masterIds [list 0]
		set slaveIds [list 0]
		set interactionIds [list $Fricition_001id]
		foreach pair $surfacePairs {
			lassign $pair setA setB
			if {$setA eq "" || $setB eq ""} {
				error "配置 General_CONTACT 的 COHESIVE 接触时，表面 Set ID 不能为空。"
			}
			lappend masterIds $setA
			lappend slaveIds $setB
			lappend interactionIds $cohesiveGroupId
		}
		*setvalue groups id=$General_CONTACTid STATUS=2 1974=[expr {1 + [llength $surfacePairs]}]
		*setvalue groups id=$General_CONTACTid STATUS=2 1975={sets [join $masterIds " "]}
		*setvalue groups id=$General_CONTACTid STATUS=2 1976={sets [join $slaveIds " "]}
		*setvalue groups id=$General_CONTACTid STATUS=2 1977={groups [join $interactionIds " "]}
	}
	return $General_CONTACTid
}

proc ::ThreeRodBend::BindLoadCurveToLoadCollector {} {
	set curveId ""
	set loadColId ""
	catch { set curveId [hm_getvalue curve name=load_curve dataname=id] }
	catch { set loadColId [hm_getvalue loadcols name=Load dataname=id] }
	if {$curveId eq "" || $loadColId eq ""} {
		error "无法绑定加载曲线：Load 载荷集或 load_curve 曲线不存在。"
	}

	if {$::ThreeRodBend::LoadType eq "加载位移"} {
		*setvalue loadcols id=$loadColId STATUS=2 1626=1
		*setvalue loadcols id=$loadColId STATUS=2 1699=0
		*setvalue loadcols id=$loadColId STATUS=2 1679=1
		*setvalue loadcols id=$loadColId STATUS=2 1680={curves $curveId}
		*clearmark curves 2
		*createmark curves 1 $curveId
		*createmark loadcols 1 $loadColId
		*attributeupdateentitymark loadcols 1 1680 2 2 0 curves 1
	} else {
		*setvalue loadcols id=$loadColId STATUS=2 1626=0
		*setvalue loadcols id=$loadColId STATUS=2 1699=1
		*setvalue loadcols id=$loadColId STATUS=2 1704=1
		*setvalue loadcols id=$loadColId STATUS=2 1705={curves $curveId}
	}
}

proc ::ThreeRodBend::Updateloadstep {loadstype Direction {Time ""} {MassScaleTime ""}} {
	# 建立、更新和正反向导出共用同一套参数刷新，不能只修改加载值。
	if {$Time eq ""} {
		set stepId [::ThreeRodBend::FindCaseEntity loadsteps ThreeRodLoad ""]
		if {$stepId eq ""} { error "ThreeRodLoad 不存在，且未指定计算时长。" }
		set Time [hm_getvalue loadsteps id=$stepId dataname=1891]
	}
	if {$MassScaleTime eq ""} {
		set massId [::ThreeRodBend::FindCaseEntity groups Mass_Scale VARIABLE_MASS_SCALING]
		if {$massId eq ""} { error "Mass_Scale 不存在，且未指定质量缩放大小。" }
		set MassScaleTime [hm_getvalue groups id=$massId dataname=3079]
	}
	::ThreeRodBend::Createloadstep $Time $MassScaleTime \
		$::ThreeRodBend::MassFrequence $Direction $loadstype
}

proc ::ThreeRodBend::CteateHourglass {} {
	set HourglassID [::ThreeRodBend::EnsureCaseEntity props HOURGLASS_CONTROL SECTION_CONTROLS]
	*setvalue props id=$HourglassID STATUS=2 639=1
	*setvalue props id=$HourglassID STATUS=2 829="ENHANCED"
	*setvalue props id=$HourglassID STATUS=2 2264=1
	*setvalue props id=$HourglassID STATUS=2 4658="YES"
}

proc ::ThreeRodBend::Deleteloadstep {} {

	#删除输出
	catch {
		*createmark outputblocks 1 all
		*deletemark outputblocks 1
	}

	#删除component 
	#"Ball" "Ground" "Backblock" 落球     "Ground" 跌落 "Ground" 跌落
	catch {
		*createmark comps 1 "Ball" "Ground" "Backblock" "LoadRod" "SupportRod"
		*deletemark comps 1
	}

	##删除加载曲线
	set allcurvename {} 
	*createmark curves 1 all
	set allcurves [hm_getmark curves 1]
	foreach curveid $allcurves {
		set curvename [hm_getvalue curve id=$curveid  dataname=name]
		lappend allcurvename $curvename 
	}
	
	if {[lsearch -exact $allcurvename "load_curve"] != -1} {
		*createmark curves 1 "load_curve"
		catch {*deletemark curves 1}	
	}
	
	#删除加载工况
	*createmark loads 1 all
	catch {*deletemark loads 1}
	*createmark loadcols 1 all
	catch {*deletemark loadcols 1}
	*createmark loadsteps 1 all
	catch {*deletemark loadsteps 1}

	#删除其余工况集合

		#三杆弯：
	catch {
		*createmark sets 1 "REF-LOADROD" "REF-SUPPORTROD"
		*deletemark sets 1
	}
		#落球：
	catch {
		*createmark sets 1 "Velocity-Ball" "ref-Ground" "ref-Backblock"
		*deletemark sets 1
	}		
		#跌落：
	catch {
		*createmark sets 1 "VELOCITY_NODES" "fix"
		*deletemark sets 1
	}		

	#删除其余工况属性
		#三杆弯：
	catch {
		*createmark props 1 "LoadRod" "SupportRod" "RIGID-LoadRod" "RIGID-SupportRod"
		*deletemark props 1
	}
		#落球：
	catch {
		*createmark props 1 "Ball" "Ground" "ref-Ground" "Backblock" "ref-Backblock"
		*deletemark props 1
	}	
		#跌落：
	catch {
		*createmark props 1 "Ground" 
		*deletemark props 1
	}	
	
	
	#删除其余工况材料
		#三杆弯：
	catch {
		*createmark mats 1 "LoadRod" "SupportRod"
		*deletemark mats 1
	}
		#落球：
	catch {
		*createmark mats 1 "Ball" "Backblock" "Ground" 
		*deletemark mats 1
	}
		#跌落：
	catch {
		*createmark mats 1 "Ground" 
		*deletemark mats 1
	}
}


proc ::ThreeRodBend::RefreshCaseCurve {Time} {
	set curveId [::ThreeRodBend::FindCaseEntity curves load_curve ""]
	if {$curveId eq ""} {
		*createmark curves 1 all
		set beforeIds [hm_getmark curves 1]
		*xyplotcreatecurve "{0}" "" "" "" 1 "{0}" "" "" "" 1
		*createmark curves 1 all
		set newIds {}
		foreach id [hm_getmark curves 1] {
			if {[lsearch -exact $beforeIds $id] < 0} { lappend newIds $id }
		}
		if {[llength $newIds] != 1} { error "未能唯一确定新建的 load_curve 曲线。" }
		set curveId [lindex $newIds 0]
		set oldName [hm_getvalue curves id=$curveId dataname=name]
		*renamecollector curves $oldName "load_curve"
		set curveId [::ThreeRodBend::FindCaseEntity curves load_curve ""]
	}
	# 按官方曲线点命令更新，保留曲线 ID 及其他对象对它的引用。
	set count [hm_curve_getnumberofpoints $curveId]
	for {set i $count} {$i > 0} {incr i -1} {
		*curvedeletepoint $curveId $i
	}
	*curveaddpoint $curveId 0 0 0
	*curveaddpoint $curveId 1 $Time 1
	*xyplotcurvemodify "load_curve" "title" "load_curve" 0 1
	*setvalue curves id=$curveId markertype=1
	*setvalue curves id=$curveId STATUS=2 4421=1
	*setvalue curves id=$curveId STATUS=2 4429=1
	return $curveId
}

proc ::ThreeRodBend::RefreshSupportConstraint {} {
	set setId [::ThreeRodBend::EnsureCaseEntity sets REF-SUPPORTROD NSET]
	set id [::ThreeRodBend::EnsureCaseEntity loadcols BC_SupportRod HISTORY]
	foreach {attr value} {1626 1 1639 1 1640 1} {
		*setvalue loadcols id=$id STATUS=2 $attr=$value
	}
	*setvalue loadcols id=$id STATUS=2 1641={sets $setId}
	*setvalue loadcols id=$id STATUS=2 ROW=0 1642=1
	*setvalue loadcols id=$id STATUS=2 ROW=0 1643=6
	*setvalue loadcols id=$id STATUS=2 ROW=0 1644=0
	return $id
}

proc ::ThreeRodBend::RefreshLoadCollector {loadType Direction curveId} {
	set setId [::ThreeRodBend::EnsureCaseEntity sets REF-LOADROD NSET]
	set id [::ThreeRodBend::EnsureCaseEntity loadcols Load HISTORY]
	set value [expr {($Direction eq "FRONT" ? -1 : 1) * $::ThreeRodBend::LoadValue}]
	*setvalue loadcols id=$id STATUS=2 1645=1
	*setvalue loadcols id=$id STATUS=0 1639=1
	if {$loadType eq "加载位移"} {
		*setvalue loadcols id=$id STATUS=2 1626=1
		*setvalue loadcols id=$id STATUS=2 1699=0
		*setvalue loadcols id=$id STATUS=2 1679=1
		*setvalue loadcols id=$id STATUS=2 1680={curves $curveId}
		*clearmark curves 2
		*createmark curves 1 $curveId
		*createmark loadcols 1 $id
		*attributeupdateentitymark loadcols 1 1680 2 2 0 curves 1
		*setvalue loadcols id=$id STATUS=2 1640=3
		*setvalue loadcols id=$id STATUS=2 1641={sets $setId $setId $setId}
		foreach {row first last magnitude} [list 0 1 2 0 1 3 3 $value 2 4 6 0] {
			*setvalue loadcols id=$id STATUS=2 ROW=$row 1642=$first
			*setvalue loadcols id=$id STATUS=2 ROW=$row 1643=$last
			*setvalue loadcols id=$id STATUS=2 ROW=$row 1644=$magnitude
		}
	} else {
		*setvalue loadcols id=$id STATUS=2 1626=0
		*setvalue loadcols id=$id STATUS=2 1679=0
		*setvalue loadcols id=$id STATUS=2 1699=1
		*setvalue loadcols id=$id STATUS=2 1704=1
		*setvalue loadcols id=$id STATUS=2 1705={curves $curveId}
		*setvalue loadcols id=$id STATUS=2 1720=1
		*setvalue loadcols id=$id STATUS=2 1721=3
		*setvalue loadcols id=$id STATUS=2 1722={sets $setId $setId $setId}
		foreach {row dof magnitude} [list 0 3 $value 1 1 0 2 2 0] {
			*setvalue loadcols id=$id STATUS=2 ROW=$row 1723=$dof
			*setvalue loadcols id=$id STATUS=2 ROW=$row 1724=$magnitude
		}
	}
	return $id
}

proc ::ThreeRodBend::RefreshMassScale {size frequency} {
	set id [::ThreeRodBend::EnsureCaseEntity groups Mass_Scale VARIABLE_MASS_SCALING]
	foreach {attr value} {3078 1 3082 1 3083 1 3084 2} {
		*setvalue groups id=$id STATUS=2 $attr=$value
	}
	*setvalue groups id=$id STATUS=2 3079=$size
	*setvalue groups id=$id STATUS=2 3085=$frequency
	return $id
}

proc ::ThreeRodBend::Createloadstep {Time MassScaleTime MassFrequency {Direction FRONT} {loadType ""}} {
	::ThreeRodBend::ValidateCaseEntityTypes 0
	::ThreeRodBend::RequirePositiveNumber "计算时长" $Time
	::ThreeRodBend::RequirePositiveNumber "质量缩放大小" $MassScaleTime
	if {$Direction ni {FRONT BACK}} { error "未知工况方向：$Direction" }
	if {$loadType eq ""} { set loadType $::ThreeRodBend::LoadType }
	if {$loadType ni {加载位移 加载力}} { error "未知加载类型：$loadType" }
	::ThreeRodBend::CteateHourglass
	::ThreeRodBend::RefreshRodCaseSettings
	set curveId [::ThreeRodBend::RefreshCaseCurve $Time]
	set supportId [::ThreeRodBend::RefreshSupportConstraint]
	set loadId [::ThreeRodBend::RefreshLoadCollector $loadType $Direction $curveId]
	set massId [::ThreeRodBend::RefreshMassScale $MassScaleTime $MassFrequency]
	set stepId [::ThreeRodBend::EnsureCaseEntity loadsteps ThreeRodLoad ""]
	foreach {attr value} {445 1 208 1 195 1 214 1 2287 YES 4430 1 4431 0.06 4432 1.2 1883 1 1884 3 2891 1} {
		*setvalue loadsteps id=$stepId STATUS=2 $attr=$value
	}
	*setvalue loadsteps id=$stepId STATUS=2 1891=$Time
	*setvalue loadsteps id=$stepId groups_ids={groups $massId}
	*setvalue loadsteps id=$stepId ids={loadcols $supportId $loadId}
	set refId [::ThreeRodBend::FindCaseEntity sets REF-LOADROD NSET]
	*setvalue loadsteps id=$stepId STATUS=2 2892={sets $refId}
}

# 返回达到目标间隙所需的 Z 位移。正间隙=分离，负间隙=穿透；不取绝对值。
# side=1：杆在模型上方，使用圆柱下表面；side=-1：杆在下方，使用上表面。
proc ::ThreeRodBend::RodGapTranslation {nodeIds cy cz radius side {targetGap 0.005}} {
	if {$side ni {1 -1}} { error "杆的接触侧必须为 1 或 -1。" }
	if {![string is double -strict $radius] || $radius <= 0} {
		error "杆半径必须大于 0。"
	}
	if {![string is double -strict $targetGap] || $targetGap < 0} {
		error "目标间隙不能为负数。"
	}
	set minGap ""
	foreach nid $nodeIds {
		set y [hm_getvalue node id=$nid dataname=y]
		set z [hm_getvalue node id=$nid dataname=z]
		set dy [expr {$y - $cy}]
		if {abs($dy) > $radius} { continue }
		set surfaceZ [expr {$cz - $side * sqrt(max(0.0, $radius*$radius - $dy*$dy))}]
		set gap [expr {$side * ($surfaceZ - $z)}]
		if {$minGap eq "" || $gap < $minGap} { set minGap $gap }
	}
	if {$minGap eq ""} {
		error "杆的接触范围内没有有效模型节点，无法确定 0.005 间隙。"
	}
	return [expr {$side * ($targetGap - $minGap)}]
}

proc ::ThreeRodBend::RefineRodGap {label elemIds nodeIds radius side {targetGap 0.005}} {
	if {[llength $elemIds] == 0} { error "$label 的单元列表为空，无法微调。" }
	if {[catch {
		*createmark elems 1 {*}$elemIds
		set box [hm_getboundingbox elems 1 1 0 0]
		if {[llength $box] != 6} { error "无法读取杆的包络。" }
		set cy [expr {([lindex $box 1] + [lindex $box 4])/2.0}]
		set cz [expr {([lindex $box 2] + [lindex $box 5])/2.0}]
		set dz [::ThreeRodBend::RodGapTranslation $nodeIds $cy $cz $radius $side $targetGap]
		if {abs($dz) > 1.0e-9} {
			*createmark elems 1 {*}$elemIds
			*createvector 1 0 0 1
			*translatemark elems 1 1 $dz
		}
		# 从模型重新读取杆位置，不能只用预计位移认定微调成功。
		*createmark elems 1 {*}$elemIds
		set box [hm_getboundingbox elems 1 1 0 0]
		if {[llength $box] != 6} { error "无法读取微调后的杆包络。" }
		set cy [expr {([lindex $box 1] + [lindex $box 4])/2.0}]
		set cz [expr {([lindex $box 2] + [lindex $box 5])/2.0}]
		set residual [::ThreeRodBend::RodGapTranslation $nodeIds $cy $cz $radius $side $targetGap]
		if {abs($residual) > 1.0e-6} {
			set actualGap [expr {$targetGap - $side*$residual}]
			error "微调后最小 Z 间隙为 $actualGap，未达到 $targetGap。"
		}
	} message options]} {
		return -options $options "$label 微调失败：$message"
	}
	return $dz
}

# 只读取当前 SupportRod 的网格；每个共节点连通体对应一根支撑杆。
# 不创建组件/参考点/集合，也不依赖上次创建杆时缓存的单元 ID。
proc ::ThreeRodBend::ReadSupportRodElementLists {} {
	*createmark components 1 "SupportRod"
	if {[llength [hm_getmark components 1]] != 1} {
		error "SupportRod 组件不存在或不唯一。"
	}
	*createmark elems 1 "by comp" "SupportRod"
	set elements [hm_getmark elems 1]
	if {[llength $elements] == 0} { error "SupportRod 没有网格。" }
	set elementNodes [dict create]
	set nodeElements [dict create]
	foreach eid $elements {
		if {[catch {set nodes [hm_getvalue elems id=$eid dataname=nodes]} message]} {
			error "无法读取 SupportRod 单元 $eid 的节点：$message"
		}
		if {[llength $nodes] == 0} { error "SupportRod 单元 $eid 的节点列表为空。" }
		foreach nid $nodes {
			if {![string is integer -strict $nid] || $nid <= 0} {
				error "SupportRod 单元 $eid 的节点 ID 无效：$nid"
			}
			dict lappend nodeElements $nid $eid
		}
		dict set elementNodes $eid $nodes
	}
	set visited [dict create]
	set bodies {}
	foreach seed $elements {
		if {[dict exists $visited $seed]} { continue }
		set queue [list $seed]
		dict set visited $seed 1
		for {set i 0} {$i < [llength $queue]} {incr i} {
			set eid [lindex $queue $i]
			foreach nid [dict get $elementNodes $eid] {
				if {![dict exists $nodeElements $nid]} { continue }
				foreach adjacent [dict get $nodeElements $nid] {
					if {![dict exists $visited $adjacent]} {
						dict set visited $adjacent 1
						lappend queue $adjacent
					}
				}
				# 每个节点的邻接表只遍历一次。
				dict unset nodeElements $nid
			}
		}
		lappend bodies $queue
	}
	if {[llength $bodies] != 2} {
		error "SupportRod 应包含两个独立的支撑杆网格体，实际识别到 [llength $bodies] 个；请检查网格连接关系。"
	}
	set ordered {}
	foreach body $bodies {
		*createmark elems 1 {*}$body
		set box [hm_getboundingbox elems 1 1 0 0]
		if {[llength $box] != 6} { error "无法读取支撑杆网格体的包络。" }
		foreach coordinate $box {
			if {![string is double -strict $coordinate] || abs($coordinate) == Inf} {
				error "支撑杆网格体的包络坐标无效：$coordinate"
			}
		}
		foreach axis {0 1 2} {
			if {[lindex $box $axis] > [lindex $box [expr {$axis + 3}]]} {
				error "支撑杆网格体的包络范围无效。"
			}
		}
		set cy [expr {([lindex $box 1] + [lindex $box 4]) / 2.0}]
		lappend ordered [list $cy $body]
	}
	set ordered [lsort -real -index 0 $ordered]
	if {abs([lindex $ordered 0 0] - [lindex $ordered 1 0]) <= 1.0e-9} {
		error "两根支撑杆的 Y 向中心重合，无法确定支撑杆顺序。"
	}
	return [list [lindex $ordered 0 1] [lindex $ordered 1 1]]
}

proc ::ThreeRodBend::RefreshSupportRodElementLists {} {
	# 读取失败时清除旧缓存并停止，不允许回退到其他模型遗留的单元 ID。
	set ::ThreeRodBend::Supportminlist {}
	set ::ThreeRodBend::Supportmaxlist {}
	if {[catch {::ThreeRodBend::ReadSupportRodElementLists} lists options]} {
		return -options $options "未读取到杆组件信息：$lists"
	}
	lassign $lists ::ThreeRodBend::Supportminlist ::ThreeRodBend::Supportmaxlist
	return $lists
}

proc ::ThreeRodBend::MoveRod { Direction LoadSet LoadDis} {
	if {$Direction ni {FRONT BACK}} { error "未知工况方向：$Direction" }
	::ThreeRodBend::RefreshSupportRodElementLists
	*createmark components 1 "LoadRod"
	set Loadboxsize [hm_getboundingbox comps 1 1 0 0]
	set miny_Load [lindex $Loadboxsize 1]
	set maxy_Load [lindex $Loadboxsize 4]

	*createmark elems 1 {*}$::ThreeRodBend::Supportminlist
	set Supportboxsize1 [hm_getboundingbox elems 1 1 0 0]
	set miny_Support1 [lindex $Supportboxsize1 1]
	set maxy_Support1 [lindex $Supportboxsize1 4]

	*createmark elems 1 {*}$::ThreeRodBend::Supportmaxlist
	set Supportboxsize2 [hm_getboundingbox elems 1 1 0 0]
	set miny_Support2 [lindex $Supportboxsize2 1]
	set maxy_Support2 [lindex $Supportboxsize2 4]

	set RodRadius [expr {$::ThreeRodBend::RodDiameter/2.0}]

	*createmark comps 1 all
	set allcompId [hm_getmark comps 1]
	*createmark comps 2 "SupportRod" "LoadRod" "tempRod" "Support1" "Support2"
	set GroundId [hm_getmark comps 2]

	set CompList $allcompId
	foreach gid $GroundId {
		set CompList [lsearch -all -inline -not -exact $CompList $gid]
	}

	*createmark elems 1 "by comp" {*}$CompList
	set allboxsize [hm_getboundingbox elems 1 1 0 0]
	set minx_all [lindex $allboxsize 0]
	set miny_all [lindex $allboxsize 1]
	set minz_all [lindex $allboxsize 2]
	set maxx_all [lindex $allboxsize 3]
	set maxy_all [lindex $allboxsize 4]
	set maxz_all [lindex $allboxsize 5]

	if { $LoadSet == "跨距" } { 
		#压杆
		set cy  [expr {($miny_Load + $maxy_Load)/2}]
		set midy  [expr {($miny_all + $maxy_all)/2}]
	
		*createmark elems 1 "by comp" "LoadRod"
		*createvector 1 0 1 0
		catch {*translatemark elems 1 1 [expr {$midy - $cy}]}
	
		#支撑杆1
		set cy1  [expr {($miny_Support1 + $maxy_Support1)/2}]
		*createmark elems 1 {*}$::ThreeRodBend::Supportminlist
		*createvector 1 0 1 0
		catch {*translatemark elems 1 1 [expr {($midy - 0.5*$LoadDis) - $cy1}]}
	
		#支撑杆2
		set cy2  [expr {($miny_Support2 + $maxy_Support2)/2}]
		*createmark elems 1 {*}$::ThreeRodBend::Supportmaxlist
		*createvector 1 0 1 0
		catch {*translatemark elems 1 1 [expr {($midy + 0.5*$LoadDis) - $cy2}]}
	
	} elseif { $LoadSet == "边距" } {
	
		#压杆
		set cy  [expr {($miny_Load + $maxy_Load)/2}]
		set midy  [expr {($miny_all + $maxy_all)/2}]
	
		*createmark elems 1 "by comp" "LoadRod"
		*createvector 1 0 1 0
		catch {*translatemark elems 1 1 [expr {$midy - $cy}]}
	
		#支撑杆1
		set cy1  [expr {($miny_Support1 + $maxy_Support1)/2}]
		*createmark elems 1 {*}$::ThreeRodBend::Supportminlist
		*createvector 1 0 1 0
		catch {*translatemark elems 1 1 [expr {($miny_all + $LoadDis) - $cy1}]}
	
		#支撑杆2
		set cy2  [expr {($miny_Support2 + $maxy_Support2)/2}]
		*createmark elems 1 {*}$::ThreeRodBend::Supportmaxlist
		*createvector 1 0 1 0
		catch {*translatemark elems 1 1 [expr {($maxy_all - $LoadDis) - $cy2}]}
	
	} else {
	
	}

	*createmark components 1 "LoadRod"
	set Loadboxsize [hm_getboundingbox comps 1 1 0 0]
	set minx_Load [lindex $Loadboxsize 0]
	set miny_Load [lindex $Loadboxsize 1]
	set minz_Load [lindex $Loadboxsize 2]
	set maxx_Load [lindex $Loadboxsize 3]
	set maxy_Load [lindex $Loadboxsize 4]
	set maxz_Load [lindex $Loadboxsize 5]
	
	*createmark elems 1 {*}$::ThreeRodBend::Supportminlist
	set Supportboxsize1 [hm_getboundingbox elems 1 1 0 0]
	set minx_Support1 [lindex $Supportboxsize1 0]
	set miny_Support1 [lindex $Supportboxsize1 1]
	set minz_Support1 [lindex $Supportboxsize1 2]
	set maxx_Support1 [lindex $Supportboxsize1 3]
	set maxy_Support1 [lindex $Supportboxsize1 4]
	set maxz_Support1 [lindex $Supportboxsize1 5]
	
	*createmark elems 1 {*}$::ThreeRodBend::Supportmaxlist
	set Supportboxsize2 [hm_getboundingbox elems 1 1 0 0]
	set minx_Support2 [lindex $Supportboxsize2 0]
	set miny_Support2 [lindex $Supportboxsize2 1]
	set minz_Support2 [lindex $Supportboxsize2 2]
	set maxx_Support2 [lindex $Supportboxsize2 3]
	set maxy_Support2 [lindex $Supportboxsize2 4]
	set maxz_Support2 [lindex $Supportboxsize2 5]

	*createmark elems 1 "by box" $minx_all $miny_Load $minz_all $maxx_all $maxy_Load $maxz_all 0 "inside" 0 0 0
	set all_mid_elems [hm_getmark elems 1]
	*createmark elems 1 "by comp" "LoadRod"
	set LoadRod_elems [hm_getmark elems 1]
	
	set mid_elems [list]
	set mid_rodset [dict create]
	foreach e $LoadRod_elems { dict set mid_rodset $e 1 }
	foreach num $all_mid_elems {
		if {![dict exists $mid_rodset $num]} {
			lappend mid_elems $num
		}
	}

	*createmark elems 1 "by box" $minx_all $miny_Support1 $minz_all $maxx_all $maxy_Support1 $maxz_all 0 "inside" 0 0 0
	set all_support1_elems [hm_getmark elems 1]

	set support1_elems [list]
	set support1_rodset [dict create]
	foreach e $::ThreeRodBend::Supportminlist { dict set support1_rodset $e 1 }
	foreach num $all_support1_elems {
		if {![dict exists $support1_rodset $num]} {
			lappend support1_elems $num
		}
	}

	*createmark elems 1 "by box" $minx_all $miny_Support2 $minz_all $maxx_all $maxy_Support2 $maxz_all 0 "inside" 0 0 0
	set all_support2_elems [hm_getmark elems 1]

	set support2_elems [list]
	set support2_rodset [dict create]
	foreach e $::ThreeRodBend::Supportmaxlist { dict set support2_rodset $e 1 }
	foreach num $all_support2_elems {
		if {![dict exists $support2_rodset $num]} {
			lappend support2_elems $num
		}
	}

	*createmark nodes 1 "by elems" {*}$mid_elems
	set all_mid_nodes [hm_getmark nodes 1]

	*createmark nodes 1 "by elems" {*}$support1_elems
	set all_support1_nodes [hm_getmark nodes 1]

	*createmark nodes 1 "by elems" {*}$support2_elems
	set all_support2_nodes [hm_getmark nodes 1]

	if { $Direction == "FRONT"} {

		#压杆
		*createmark elems 1 {*}$mid_elems
		set boxsizemid [hm_getboundingbox elems 1 1 0 0]
		set minx_boxsizemid [lindex $boxsizemid 0]
		set miny_boxsizemid [lindex $boxsizemid 1]
		set minz_boxsizemid [lindex $boxsizemid 2]
		set maxx_boxsizemid [lindex $boxsizemid 3]
		set maxy_boxsizemid [lindex $boxsizemid 4]
		set maxz_boxsizemid [lindex $boxsizemid 5]
		
		*createmark elems 1 "by comp" "LoadRod"
		*createvector 1 0 0 1
		catch {*translatemark elems 1 1 [expr {$maxz_boxsizemid - $minz_Load }]}

		#支撑杆1
		*createmark elems 1 {*}$support1_elems
		set boxsize1 [hm_getboundingbox elems 1 1 0 0]
		set minx_boxsize1 [lindex $boxsize1 0]
		set miny_boxsize1 [lindex $boxsize1 1]
		set minz_boxsize1 [lindex $boxsize1 2]
		set maxx_boxsize1 [lindex $boxsize1 3]
		set maxy_boxsize1 [lindex $boxsize1 4]
		set maxz_boxsize1 [lindex $boxsize1 5]
	
		*createmark elems 1 {*}$::ThreeRodBend::Supportminlist
		*createvector 1 0 0 1
		catch {*translatemark elems 1 1 [expr {($minz_boxsize1 - $maxz_Support1) - 0.005}]}

		#支撑杆2
		*createmark elems 1 {*}$support2_elems
		set boxsize2 [hm_getboundingbox elems 1 1 0 0]
		set minx_boxsize2 [lindex $boxsize2 0]
		set miny_boxsize2 [lindex $boxsize2 1]
		set minz_boxsize2 [lindex $boxsize2 2]
		set maxx_boxsize2 [lindex $boxsize2 3]
		set maxy_boxsize2 [lindex $boxsize2 4]
		set maxz_boxsize2 [lindex $boxsize2 5]
		
		*createmark elems 1 {*}$::ThreeRodBend::Supportmaxlist
		*createvector 1 0 0 1
		catch {*translatemark elems 1 1 [expr {($minz_boxsize2 - $maxz_Support2) - 0.005}]}	
		
	} elseif { $Direction == "BACK"} {
		*clearmarkall
		#压杆移动
		*createmark elems 1 {*}$mid_elems
		set boxsizemid [hm_getboundingbox elems 1 1 0 0]
		set minx_boxsizemid [lindex $boxsizemid 0]
		set miny_boxsizemid [lindex $boxsizemid 1]
		set minz_boxsizemid [lindex $boxsizemid 2]
		set maxx_boxsizemid [lindex $boxsizemid 3]
		set maxy_boxsizemid [lindex $boxsizemid 4]
		set maxz_boxsizemid [lindex $boxsizemid 5]
		
		*createmark elems 1 "by comp" "LoadRod"
		*createvector 1 0 0 1
		catch {*translatemark elems 1 1 [expr {$minz_boxsizemid - $maxz_Load - 0.005}]}
		*clearmarkall
		#支撑杆1
		*createmark elems 1 {*}$all_support1_elems
		set boxsize1 [hm_getboundingbox elems 1 1 0 0]
		set minx_boxsize1 [lindex $boxsize1 0]
		set miny_boxsize1 [lindex $boxsize1 1]
		set minz_boxsize1 [lindex $boxsize1 2]
		set maxx_boxsize1 [lindex $boxsize1 3]
		set maxy_boxsize1 [lindex $boxsize1 4]
		set maxz_boxsize1 [lindex $boxsize1 5]
	
		*createmark elems 1 {*}$::ThreeRodBend::Supportminlist
		*createvector 1 0 0 1
		catch {*translatemark elems 1 1 [expr {($maxz_boxsize1 - $minz_Support1) - 0.005}]}
		*clearmarkall
		#支撑杆2
		*createmark elems 1 {*}$all_support2_elems
		set boxsize2 [hm_getboundingbox elems 1 1 0 0]
		set minx_boxsize2 [lindex $boxsize2 0]
		set miny_boxsize2 [lindex $boxsize2 1]
		set minz_boxsize2 [lindex $boxsize2 2]
		set maxx_boxsize2 [lindex $boxsize2 3]
		set maxy_boxsize2 [lindex $boxsize2 4]
		set maxz_boxsize2 [lindex $boxsize2 5]
		
		*createmark elems 1 {*}$::ThreeRodBend::Supportmaxlist
		*createvector 1 0 0 1
		catch {*translatemark elems 1 1 [expr {($maxz_boxsize2 - $minz_Support2) - 0.005}]}		
	
	}
	*createmark components 1 "LoadRod"
	set Loadboxsize [hm_getboundingbox comps 1 1 0 0]
	set minx_Load [lindex $Loadboxsize 0]
	set miny_Load [lindex $Loadboxsize 1]
	set minz_Load [lindex $Loadboxsize 2]
	set maxx_Load [lindex $Loadboxsize 3]
	set maxy_Load [lindex $Loadboxsize 4]
	set maxz_Load [lindex $Loadboxsize 5]
	
	*createmark elems 1 {*}$::ThreeRodBend::Supportminlist
	set Supportboxsize1 [hm_getboundingbox elems 1 1 0 0]
	set minx_Support1 [lindex $Supportboxsize1 0]
	set miny_Support1 [lindex $Supportboxsize1 1]
	set minz_Support1 [lindex $Supportboxsize1 2]
	set maxx_Support1 [lindex $Supportboxsize1 3]
	set maxy_Support1 [lindex $Supportboxsize1 4]
	set maxz_Support1 [lindex $Supportboxsize1 5]
	
	*createmark elems 1 {*}$::ThreeRodBend::Supportmaxlist
	set Supportboxsize2 [hm_getboundingbox elems 1 1 0 0]
	set minx_Support2 [lindex $Supportboxsize2 0]
	set miny_Support2 [lindex $Supportboxsize2 1]
	set minz_Support2 [lindex $Supportboxsize2 2]
	set maxx_Support2 [lindex $Supportboxsize2 3]
	set maxy_Support2 [lindex $Supportboxsize2 4]
	set maxz_Support2 [lindex $Supportboxsize2 5]

	# 微调仅沿 Z 平移：side=1 表示杆在模型上方，side=-1 表示杆在下方。
	# 以模型节点与理想圆柱接触侧的最小带符号 Z 间隙为准，统一留 0.005。
	set loadSide [expr {$Direction eq "FRONT" ? 1 : -1}]
	set supportSide [expr {-$loadSide}]
	::ThreeRodBend::RefineRodGap "LoadRod" $LoadRod_elems $all_mid_nodes $RodRadius $loadSide
	::ThreeRodBend::RefineRodGap "SupportRod（支撑杆1）" $::ThreeRodBend::Supportminlist $all_support1_nodes $RodRadius $supportSide
	::ThreeRodBend::RefineRodGap "SupportRod（支撑杆2）" $::ThreeRodBend::Supportmaxlist $all_support2_nodes $RodRadius $supportSide
}

if {![info exists ::ThreeRodBend::Embedded] || !$::ThreeRodBend::Embedded} {
    Create3BarUI
}
