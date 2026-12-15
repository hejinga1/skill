namespace eval ::TetMeshOpt {variable Args {}; variable CancelFile ""; variable ProgressPath ""}
set ::TetMeshOpt::Phase generation
proc ::TetMeshOpt::ReadRequest {path} {
    set f [open $path r]; set text [read $f]; close $f
    foreach line [split $text \n] {
        if {$line eq ""} {continue}
        lassign [split $line \t] key hex
        dict set ::TetMeshOpt::Args $key [encoding convertfrom utf-8 [binary format H* $hex]]
    }
}
proc ::TetMeshOpt::Get {key {default ""}} {
    if {[dict exists $::TetMeshOpt::Args $key]} {return [dict get $::TetMeshOpt::Args $key]}
    return $default
}
proc ::TetMeshOpt::String {value} {
    set out "\""
    foreach c [split $value ""] {
        scan $c %c n
        switch -- $c {
            "\"" {append out {\"}}
            "\\" {append out {\\}}
            default {if {$n < 32} {append out [format {\u%04x} $n]} else {append out $c}}
        }
    }
    append out "\""; return $out
}
proc ::TetMeshOpt::Object {pairs} {
    set out {}; foreach {key value} $pairs {lappend out "[String $key]:$value"}
    return "\{[join $out ,]\}"
}
proc ::TetMeshOpt::Array {values} {return "\[[join $values ,]\]"}
proc ::TetMeshOpt::Numbers {values} {return [Array $values]}
proc ::TetMeshOpt::Strings {values} {
    set out {}; foreach value $values {lappend out [String $value]}; return [Array $out]
}
proc ::TetMeshOpt::NumericObject {values} {
    set out {}; foreach {key value} $values {lappend out $key $value}; return [Object $out]
}
proc ::TetMeshOpt::WriteJson {path text} {
    set f [open "$path.tmp" w]; fconfigure $f -encoding utf-8 -translation lf
    puts $f $text; close $f; file rename -force "$path.tmp" $path
}
proc ::TetMeshOpt::CheckCancelled {} {
    if {$::TetMeshOpt::CancelFile ne "" && [file exists $::TetMeshOpt::CancelFile]} {
        set ::NewTetmesh::CancelRequested 1
        return -code error -errorcode {NEWTETMESH CANCELLED} "网格任务已取消。"
    }
}
proc ::TetMeshOpt::Progress {} {
    if {$::TetMeshOpt::ProgressPath eq "" || ![info exists ::NewTetmesh::LastResult]} {return}
    set result $::NewTetmesh::LastResult
    set status running
    if {[dict exists $result status]} {set status [dict get $result status]}
    set total 0; set done 0
    if {[dict exists $result total]} {set total [dict get $result total]}
    if {[dict exists $result solids]} {set done [dict size [dict get $result solids]]}
    if {$::TetMeshOpt::Phase eq "optimization"} {
        set total [llength $::NewTetmesh::selectCompList]
        if {[info exists ::NewTetmeshOpt::LastRecords]} {set done [llength $::NewTetmeshOpt::LastRecords]} else {set done 0}
    }
    WriteJson $::TetMeshOpt::ProgressPath [Object [list phase [String $::TetMeshOpt::Phase] total $total done $done \
        status [String running] native_status [String $status] message [String $::NewTetmesh::statusText]]]
}
