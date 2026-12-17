# Fixed operation driver; request values are decoded as data, never evaluated.
namespace eval ::TetMeshOpt {}
set ::TetMeshOpt::ResourceDir [file dirname [file normalize [info script]]]
source -encoding utf-8 [file join $::TetMeshOpt::ResourceDir codec.tcl]
source -encoding utf-8 [file join $::TetMeshOpt::ResourceDir model.tcl]

proc ::TetMeshOpt::LoadModel {} {
    set path [Get model_path]
    hm_answernext yes
    if {[string tolower [file extension $path]] eq ".hm"} {
        *readfile $path 0
    } else {
        *setgeomrefinelevel 1
        set options [list "AttributesAsMetadata=on" "BodyIDAsMetadata=off" "CleanupTol=-0.01" \
            "ColorsAsMetadata=off" "CreationType=TreeOfComponents" "DensityAsMetadata=off" \
            "DoNotMergeEdges=off" "FullNameAsMetadata=off" "ImportBlanked=off" \
            "ImportCoordinateSystems=on" "ImportForVisualizationOnly=off" \
            "ImportFreeCurves=on" "ImportFreePoints=on" "LayerAsMetadata=off" \
            "LegacyHierarchyAsMetadata=off" "MID=MaterialId" "MaterialName=Material" \
            "MeshFlag=MeshFlag" "OriginalIdAsMetadata=on" "PID=PID" "PartNumber=PartNumber" \
            "Revision=Revision" "ScaleFactor=1.0" "SkipCreationOfSolid=off" "SplitComponents=Body" \
            "StitchingAcrossBodies=on" "TagsAsMetadata=on" "TargetUnits=CAD units" "ThicknessName=Thickness" "UID=UID"]
        set code [catch {*geomimport auto_detect $path {*}$options} text opts]
        set endCode [catch {*end_batch_import} endText endOpts]
        if {$code} {return -options $opts $text}
        if {$endCode} {return -options $endOpts $endText}
    }
}
proc ::TetMeshOpt::Configure {} {
    set ::TetMeshOpt::CancelFile [Get cancel_file]
    set ::TetMeshOpt::ProgressPath [Get progress_path]
    namespace eval ::NewTetmesh {variable Embedded 1}
    source -encoding utf-8 [file join $::TetMeshOpt::ResourceDir NewTetmesh.tcl]
    rename ::NewTetmesh::CheckCancelled ::NewTetmesh::OriginalCheckCancelled
    proc ::NewTetmesh::CheckCancelled {} {
        ::TetMeshOpt::CheckCancelled
        ::NewTetmesh::OriginalCheckCancelled
    }
    foreach {key variable} {element_size meshSize minimum_size meshMinSize minimum_collapse minimumCollapse \
        hole_elements holeElementCount corner_ratio cornerRegionRatio corner_size cornerMeshSize \
        volume_tolerance VolumeTolerance simlab_timeout_seconds TimeoutSeconds auto_optimize AutoOptimizeAfterMesh \
        native_fallback EnableNativeFallback native_merge_tolerance NativeMergeTolerance preserve_failed_mesh PreserveFailedMesh} {
        set ::NewTetmesh::$variable [Get $key]
    }
    set ::NewTetmesh::simpath [Get simlab_path]
    set ::NewTetmesh::simpathLoadError ""
    if {![file isfile $::NewTetmesh::simpath]} {set ::NewTetmesh::simpathLoadError "请配置有效的 SimLab 启动路径。"}
    if {[llength [info commands tk_messageBox]]} {rename tk_messageBox ::TetMeshOpt::OriginalMessageBox}
    proc ::tk_messageBox {args} {return ok}
    foreach command {tk_getSaveFile tk_getOpenFile} {
        if {[llength [info commands ::$command]]} {rename ::$command ::TetMeshOpt::Original_$command}
        proc ::$command {args} {error "自动化工具需要显式路径，不能使用文件对话框。"}
    }
}
proc ::TetMeshOpt::Checkpoint {} {
    if {[Get working_path] eq ""} {return}
    hm_answernext yes
    *writefile [Get working_path] 1
}
proc ::TetMeshOpt::Resume {} {
    set path [Get resume_directory]
    if {$path eq ""} {return}
    set file [file join $path result.tcldict]
    set result [::NewTetmesh::ReadText $file]
    set old [dict get $result task_dir]
    dict set result task_dir $path
    dict for {solid item} [dict get $result solids] {
        foreach key {output final_mesh cache_reference} {
            if {[dict exists $item $key]} {dict set item $key [string map [list $old $path] [dict get $item $key]]}
        }
        if {[dict exists $item job]} {
            set job [dict get $item job]
            foreach key {stp python mapping} {
                if {[dict exists $job $key]} {dict set job $key [string map [list $old $path] [dict get $job $key]]}
            }
            dict set item job $job
        }
        dict set result solids $solid $item
    }
    ::NewTetmesh::WriteText $file $result
    ::NewTetmesh::OpenTaskForRetry $path
    ::NewTetmesh::ClearFailedTaskMeshes
    set ::NewTetmesh::ResumeTaskDir $path
}
proc ::TetMeshOpt::OptimizationJson {} {
    set rows {}
    if {![info exists ::NewTetmeshOpt::LastRecords]} {return [Array {}]}
    foreach row $::NewTetmeshOpt::LastRecords {
        set fields [list source_id [hm_getvalue comps name=[dict get $row source] dataname=id] \
            source_name [String [dict get $row source]] status [String [dict get $row status]]]
        foreach key {output_id element_count} {if {[dict exists $row $key]} {lappend fields $key [dict get $row $key]}}
        foreach key {output_name error} {if {[dict exists $row $key]} {lappend fields $key [String [dict get $row $key]]}}
        lappend rows [Object $fields]
    }
    return [Array $rows]
}
proc ::TetMeshOpt::SolidsJson {} {
    set rows {}
    if {![dict exists $::NewTetmesh::LastResult solids]} {return [Array {}]}
    dict for {solid row} [dict get $::NewTetmesh::LastResult solids] {
        set fields [list solid_id $solid]
        foreach key {component_id imported native_fallback resumed reused_export} {
            if {[dict exists $row $key]} {lappend fields $key [dict get $row $key]}
        }
        foreach key {component status integrity quality error} {
            if {[dict exists $row $key]} {lappend fields $key [String [dict get $row $key]]}
        }
        foreach key {warnings messages} {if {[dict exists $row $key]} {lappend fields $key [Strings [dict get $row $key]]}}
        if {[dict exists $row quality_details]} {lappend fields quality_details [NumericObject [dict get $row quality_details]]}
        lappend rows [Object $fields]
    }
    return [Array $rows]
}
proc ::TetMeshOpt::ContextJson {context} {
    set fields {}; set planes {}
    foreach key {xLow xHigh yLow yHigh cornerLength regionRatio clearance} {
        if {[dict exists $context $key]} {lappend fields $key [dict get $context $key]}
    }
    if {[dict exists $context splitPlanes]} {
        foreach plane [dict get $context splitPlanes] {
            lassign $plane name nx ny nz x y z
            lappend planes [Object [list name [String $name] normal [Numbers [list $nx $ny $nz]] origin [Numbers [list $x $y $z]]]]
        }
        lappend fields split_planes [Array $planes]
    }
    return [Object $fields]
}
proc ::TetMeshOpt::Main {} {
    ReadRequest $::TetMeshOpt::InputPath
    set ::TetMeshOpt::CandidateSources {}; set ::TetMeshOpt::CandidateIds [Get inherited_candidates]
    set action [Get operation]; set generation not_requested; set optimization not_requested
    set qualityRows {}; set qualityPassed 0; set preserved 0; set saved 0; set selected {}; set effective {}
    set error ""; set errorCode ""; set baseline {}; set cornerContext {}; set originalErrorInfo ""
    set code [catch {
        Configure
        LoadModel
        set selected [SelectedComponents [expr {$action eq "generate" || $action eq "preview_corners"}]]
        set names {}
        foreach id $selected {
            set name [hm_getvalue comps id=$id dataname=name]
            lappend names $name; dict set ::TetMeshOpt::CandidateSources "opt_$name" $id
        }
        set ::NewTetmesh::selectCompList $names
        if {$action eq "validate"} {
            set baseline [::NewTetmesh::ReadText [Get baseline_path]]
            set errors [CheckPreserved $baseline [Get allowed_candidates]]
            if {[llength $errors]} {error "模型保持验收失败：[join $errors {; }]"}
            set preserved 1
            set effective $selected
        } else {
            Checkpoint
            if {[Get resume_directory] ne ""} {
                set baseline [::NewTetmesh::ReadText [Get baseline_path]]
            } else {
                set baseline [Snapshot]
                ::NewTetmesh::WriteText [Get baseline_path] $baseline
            }
            if {$action eq "generate"} {
                Resume
                set result [::NewTetmesh::RunImproved [Get refine_corners]]
                set generation [dict get $result status]
                if {[dict exists $result corner_context]} {set cornerContext [dict get $result corner_context]}
                if {[dict exists $result error_code] && [dict get $result error_code] eq {NEWTETMESH CLEANUP_FAILED}} {
                    return -code error -errorcode {NEWTETMESH CLEANUP_FAILED} [dict get $result error]
                }
                if {[Get auto_optimize]} {
                    set optimization skipped
                    if {[dict exists $result auto_optimize]} {
                        set optimization [expr {[dict get $result auto_optimize ok] ? "success" : "failed"}]
                    }
                }
            } elseif {$action eq "optimize"} {
                foreach id $selected {MeshVolume $id}
                ::NewTetmeshOpt::RunMeshOptimization
                set good 0
                foreach row $::NewTetmeshOpt::LastRecords {if {[dict get $row status] eq "success"} {incr good}}
                set optimization [expr {$good == [llength $selected] ? "success" : ($good>0 ? "partial" : "failed")}]
            } elseif {$action eq "preview_corners"} {
                ::NewTetmesh::ValidateParameters 1
                set cornerContext [::NewTetmesh::CreateCornerRefinementContext [::NewTetmesh::CollectSolidRecords]]
            }
            set effective $selected
            if {$action in {generate optimize} && [info exists ::NewTetmeshOpt::LastRecords]} {
                if {$action eq "optimize"} {set effective {}}
                foreach row $::NewTetmeshOpt::LastRecords {
                    if {[dict get $row status] ne "success"} {continue}
                    set source [hm_getvalue comps name=[dict get $row source] dataname=id]
                    set output [dict get $row output_id]
                    set pos [lsearch -exact $effective $source]
                    if {$pos >= 0} {set effective [lreplace $effective $pos $pos $output]} else {lappend effective $output}
                }
            }
            set errors [CheckPreserved $baseline $::TetMeshOpt::CandidateIds]
            if {[llength $errors]} {error "原模型数据/引用保持检查失败：[join $errors {; }]"}
            set preserved 1
        }
        if {$action in {generate optimize check validate} && ![Get skip_quality 0]} {
            set qualityPassed [expr {[llength $effective]>0}]
            foreach id $effective {
                set expectedVolume ""; set box {}
                if {$action ne "optimize" && [llength [ComponentIds solids $id]]} {
                    lassign [ExpectedGeometry $id] expectedVolume box
                }
                if {[Get expectations_path] ne ""} {
                    set expectations [::NewTetmesh::ReadText [Get expectations_path]]
                    if {[dict exists $expectations $id]} {lassign [dict get $expectations $id] expectedVolume box}
                }
                if {[dict exists $::TetMeshOpt::CandidateMetrics $id]} {
                    set q [dict get $::TetMeshOpt::CandidateMetrics $id]
                } else {set q [Quality $id $expectedVolume $box]}
                if {![dict get $q passed]} {set qualityPassed 0}
                lappend qualityRows [NumericObject $q]
            }
        } else {set qualityPassed 1}
        if {$action ne "validate"} {Checkpoint; set saved 1}
    } error options]
    if {$code} {
        if {[dict exists $options -errorcode]} {set errorCode [dict get $options -errorcode]}
        if {[dict exists $options -errorinfo]} {set originalErrorInfo [dict get $options -errorinfo]}
        if {$action eq "generate" && $generation eq "not_requested"} {set generation failed}
        if {$action eq "optimize" && $optimization eq "not_requested"} {set optimization failed}
        # Retain the last per-solid checkpoint, never overwrite it with a broken native state.
        if {[file isfile [Get working_path]]} {set saved 1}
    } else {set error ""}
    set success [expr {!$code && $preserved && $qualityPassed &&
        $generation in {not_requested success} && $optimization in {not_requested success}}]
    set status [expr {$success ? "completed" : ($saved ? "partial" : "failed")}]
    if {[Get operation] eq "validate" && !$success} {set status failed}
    if {$errorCode eq {NEWTETMESH CANCELLED} || ([info exists ::NewTetmesh::CancelRequested] && $::NewTetmesh::CancelRequested)} {set status cancelled}
    set nativeDir ""
    if {[info exists ::NewTetmesh::LastResult] && [dict exists $::NewTetmesh::LastResult task_dir]} {
        set nativeDir [dict get $::NewTetmesh::LastResult task_dir]
    }
    set expect {}
    foreach id $effective {
        if {![hm_entityinfo exist comps $id -byid] || ![llength [ComponentIds elems $id]]} {continue}
        if {[dict exists $::TetMeshOpt::CandidateExpectations $id]} {
            dict set expect $id [dict get $::TetMeshOpt::CandidateExpectations $id]
        } else {dict set expect $id [ExpectedGeometry $id]}
    }
    if {[Get expectations_output] ne ""} {::NewTetmesh::WriteText [Get expectations_output] $expect}
    set summary ""
    if {[info exists ::NewTetmesh::LastResult] && [dict exists $::NewTetmesh::LastResult summary]} {set summary [dict get $::NewTetmesh::LastResult summary]}
    set components [ComponentsJson]
    WriteJson $::TetMeshOpt::ReportPath [Object [list success [expr {$success ? "true" : "false"}] \
        status [String $status] operation [String $action] algorithm_version [String $::NewTetmesh::Version] \
        generation_status [String $generation] optimization_status [String $optimization] \
        quality_passed [expr {$qualityPassed ? "true" : "false"}] quality_checked [expr {$action in {generate optimize check validate} && ![Get skip_quality 0] ? "true" : "false"}] \
        preservation_passed [expr {$preserved ? "true" : "false"}] \
        reload_passed [expr {$action eq "validate" && !$code && $preserved ? "true" : "false"}] \
        saved [expr {$saved ? "true" : "false"}] selected_components [Numbers $selected] effective_components [Numbers $effective] \
        candidate_ids [Numbers $::TetMeshOpt::CandidateIds] components $components quality [Array $qualityRows] \
        solids [SolidsJson] optimization [OptimizationJson] summary [String $summary] \
        native_task_directory [String $nativeDir] corner_context [ContextJson $cornerContext] \
        error [String $error] error_code [String $errorCode] error_info [String $originalErrorInfo]]]
}
if {[info exists ::TetMeshOpt::InputPath] && [catch {::TetMeshOpt::Main} fatal fatalOptions]} {
    ::TetMeshOpt::WriteJson $::TetMeshOpt::ReportPath [::TetMeshOpt::Object [list success false \
        status [::TetMeshOpt::String failed] error [::TetMeshOpt::String $fatal] \
        error_info [::TetMeshOpt::String [dict get $fatalOptions -errorinfo]]]]
}
