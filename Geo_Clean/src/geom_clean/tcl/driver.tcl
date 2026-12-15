set ::GeomClean::Root [file dirname [file normalize [info script]]]
foreach file {core.tcl cad_io.tcl assemblies.tcl geom_check.tcl geom_repair.tcl} {source -encoding utf-8 [file join $::GeomClean::Root $file]}

proc ::GeomClean::Main {} {
    variable ReportPath; variable Messages; variable Reader; variable StepImportInfo
    set data null; set saved 0; set operation ""; set detail ""
    set code [catch {
        ReadInput; InstallUi; set operation [Require operation]; OpenModel
        switch -- $operation {
            capabilities {set data [Object [list version [String [Version]] capabilities [Capabilities]]]}
            import_step - load_model - save_model {set data [Summary]}
            organize_components {set data [OrganizeComponents]}
            classify_components {set data [ClassifyComponents]}
            scan_geometry {set data [GeometrySnapshot]}
            apply_repair_plan {set data [ApplyRepairPlan]}
            create_solids {set data [CreateSolids]}
            default {error "Unsupported operation: $operation"}
        }
        set saved [SaveModel]
    } message options]
    if {$code && [dict exists $options -errorinfo]} {set detail [dict get $options -errorinfo]}
    set error ""; if {$code} {set error $message}
    set result [Object [list success [Bool [expr {!$code}]] saved [Bool $saved] operation [String $operation] data $data \
        software_version [String [Version]] reader [String $Reader] import_settings $StepImportInfo \
        error [String $error] error_info [String $detail] messages [Strings $Messages]]]
    set f [open $ReportPath w]; fconfigure $f -encoding utf-8 -translation lf; puts $f $result; close $f
    catch {hm_answernext yes}
    catch {*quit 1}
}
if {![info exists ::GEOM_CLEAN_NO_AUTO_RUN] || !$::GEOM_CLEAN_NO_AUTO_RUN} {::GeomClean::Main}
