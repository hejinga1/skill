namespace eval ::GeomClean {variable Input {}; variable Errors {}; variable Messages {}; variable Reader none; variable StepImportInfo null}

proc ::GeomClean::String {value} {
    set out ""
    foreach char [split $value ""] {
        scan $char %c code
        switch -- $char {
            "\\" {append out "\\\\"}
            "\"" {append out "\\\""}
            "\n" {append out "\\n"}
            "\r" {append out "\\r"}
            "\t" {append out "\\t"}
            default {if {$code < 32} {append out [format {\u%04x} $code]} else {append out $char}}
        }
    }
    return "\"$out\""
}
proc ::GeomClean::Object {pairs} {
    set rows {}; foreach {key value} $pairs {lappend rows "[String $key]:$value"}
    return "\{[join $rows ,]\}"
}
proc ::GeomClean::Array {rows} {return "\[[join $rows ,]\]"}
proc ::GeomClean::Strings {values} {set rows {}; foreach value $values {lappend rows [String $value]}; return [Array $rows]}
proc ::GeomClean::Number {value} {
    if {![string is double -strict $value] || [regexp -nocase {nan|inf} $value]} {return null}
    return $value
}
proc ::GeomClean::Numbers {values} {set rows {}; foreach value $values {lappend rows [Number $value]}; return [Array $rows]}
proc ::GeomClean::CompactIdsJson {values {maxList 4096}} {
    set count [llength $values]
    if {$count <= $maxList} {return [Numbers $values]}
    set first [lindex $values 0]
    set last [lindex $values end]
    set h 2166136261
    foreach v $values {
        set h [expr {(($h ^ int($v)) * 16777619) & 0xFFFFFFFF}]
    }
    return [Object [list compact true count $count min [Number $first] max [Number $last] checksum [String [format "%08x" $h]]]]
}
proc ::GeomClean::Bool {value} {return [expr {$value ? "true" : "false"}]}
proc ::GeomClean::Get {key {default ""}} {variable Input; if {[dict exists $Input $key]} {return [dict get $Input $key]}; return $default}
proc ::GeomClean::Require {key} {set value [Get $key]; if {$value eq ""} {error "Missing $key"}; return $value}
proc ::GeomClean::ReadInput {} {
    variable InputPath; variable Input
    set f [open $InputPath r]; fconfigure $f -encoding ascii; set text [read $f]; close $f
    set Input {}
    foreach line [split $text \n] {
        if {$line eq ""} {continue}
        set at [string first = $line]
        if {$at < 1} {error "Invalid request"}
        set hex [string range $line [expr {$at+1}] end]
        if {![regexp {^(?:[0-9a-fA-F]{2})*$} $hex]} {error "Invalid request encoding"}
        dict set Input [string range $line 0 [expr {$at-1}]] [encoding convertfrom utf-8 [binary format H* $hex]]
    }
}
proc ::GeomClean::Ids {entity} {*createmark $entity 1 all; return [lsort -unique -integer [hm_getmark $entity 1]]}
proc ::GeomClean::Select {entity ids} {
    foreach id $ids {if {![string is integer -strict $id] || $id <= 0} {error "Invalid $entity ID: $id"}}
    *createmark $entity 1 "by id only" {*}$ids
    set got [lsort -unique -integer [hm_getmark $entity 1]]
    if {$got ne [lsort -unique -integer $ids]} {error "Missing or unexpected $entity selection: $ids"}
    return $got
}
proc ::GeomClean::Difference {after before} {
    set known {}; foreach id $before {dict set known $id 1}
    set result {}; foreach id $after {if {![dict exists $known $id]} {lappend result $id}}; return $result
}
proc ::GeomClean::Bounds {entity id} {
    Select $entity [list $id]
    if {[catch {hm_getboundingbox $entity 1 2 0 0} value] || [llength $value] != 6} {return null}
    return [Numbers $value]
}
proc ::GeomClean::InstallUi {} {
    proc ::tk_messageBox {args} {lappend ::GeomClean::Messages [join $args { }]; return yes}
    proc ::tk_getSaveFile {args} {error "Interactive save dialog is not supported"}
    proc ::tk_getOpenFile {args} {error "Interactive open dialog is not supported"}
}
proc ::GeomClean::StepImportOptions {} {
    return [list \
        "AttributesAsMetadata=on" "BodyIDAsMetadata=off" "CleanupTol=-0.01" \
        "ColorsAsMetadata=off" "CreationType=TreeOfComponents" "DensityAsMetadata=off" \
        "DoNotMergeEdges=off" "FullNameAsMetadata=off" "ImportBlanked=off" \
        "ImportCoordinateSystems=on" "ImportForVisualizationOnly=off" \
        "ImportFreeCurves=on" "ImportFreePoints=on" "LayerAsMetadata=off" \
        "LegacyHierarchyAsMetadata=off" "MID=MaterialId" "MaterialName=Material" \
        "MeshFlag=MeshFlag" "OriginalIdAsMetadata=on" "PID=PID" \
        "PartNumber=PartNumber" "Revision=Revision" "ScaleFactor=1.0" \
        "SkipCreationOfSolid=off" "SplitComponents=Body" "StitchingAcrossBodies=on" \
        "TagsAsMetadata=on" "TargetUnits=CAD units" "ThicknessName=Thickness" "UID=UID"]
}
proc ::GeomClean::ImportStep {path} {
    variable Reader; variable StepImportInfo
    set Reader auto_detect
    set options [StepImportOptions]
    set StepImportInfo [Object [list reader [String $Reader] refinement_level 1 \
        creation_type [String TreeOfComponents] options [Strings $options] completed false batch_import_ended false]]
    *setgeomrefinelevel 1
    set code [catch {*geomimport "auto_detect" $path {*}$options} message errorOptions]
    # Always finish an attempted batch import before reporting its result.
    set endCode [catch {*end_batch_import} endMessage endOptions]
    set StepImportInfo [Object [list reader [String $Reader] refinement_level 1 \
        creation_type [String TreeOfComponents] options [Strings $options] \
        completed [Bool [expr {!$code && !$endCode}]] batch_import_ended [Bool [expr {!$endCode}]]]]
    if {$code} {
        if {$endCode} {append message "; end_batch_import failed: $endMessage"}
        return -options $errorOptions $message
    }
    if {$endCode} {return -options $endOptions $endMessage}
}
proc ::GeomClean::OpenModel {} {
    variable Reader
    set path [Get model_path]
    if {$path eq ""} {return}
    catch {hm_answernext yes}
    if {[string tolower [file extension $path]] eq ".hm"} {
        set Reader hm_native
        if {[catch {*readfile $path 0}]} {*readfile $path}
    } else {
        ImportStep $path
    }
}
proc ::GeomClean::SaveModel {} {
    set path [Get output_path]
    if {$path eq ""} {return 0}
    catch {hm_answernext yes}
    *writefile $path 1
    if {![file isfile $path] || [file size $path] <= 0} {error "Output HM was not saved"}
    return 1
}
proc ::GeomClean::Version {} {
    if {![catch {hm_info -appinfo VERSION} value]} {return $value}
    if {![catch {hm_getversion} value]} {return $value}
    return unknown
}
proc ::GeomClean::Capabilities {} {
    set result {}
    foreach command {*geomimport *setgeomrefinelevel *end_batch_import hm_getsurfaceedges hm_getsurfacesfromedge hm_getsurfacesfromsolid hm_getsolidsfromsurface hm_getvolumeofsolid hm_getlinetype hm_linelength hm_getcoordinatesofpointsonline hm_getareaofsurface hm_getsolidboundsforsurfaces hm_getexistingentitytypes hm_getreferencedentities hm_getcrossreferencedentities hm_assemlist *isolateonlyentitybymark *surfacemark_duplicate_check *surfacecreateruled *selfstitchcombine hm_collisioninit hm_collisionentitycreate hm_collisioncheck hm_collisionend} {
        lappend result $command [Bool [expr {[llength [info commands ::$command]] > 0}]]
    }
    return [Object $result]
}
