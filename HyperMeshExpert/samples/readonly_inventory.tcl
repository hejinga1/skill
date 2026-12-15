# Read-only HyperMesh inventory. No save, export or model-modification commands.
set output [expr {[info exists ::env(HMEXPERT_OUTPUT_0)] ? $::env(HMEXPERT_OUTPUT_0) : ""}]
if {$output eq ""} {
    puts "HMEXPERT_OUTPUT_0 is not set"
    exit 2
}
file mkdir [file dirname $output]
set fh [open $output w]
fconfigure $fh -encoding utf-8

proc emit {channel message} {
    puts $message
    puts $channel $message
    flush $channel
}

proc envval {name} {
    if {[info exists ::env($name)]} {
        return $::env($name)
    }
    return ""
}

emit $fh "INVENTORY_BEGIN 1"
emit $fh "HMEXPERT_JOB_ID [envval HMEXPERT_JOB_ID]"
emit $fh "HMEXPERT_PLAN_SHA256 [envval HMEXPERT_PLAN_SHA256]"
emit $fh "HMEXPERT_WORKSPACE [envval HMEXPERT_WORKSPACE]"
set input [envval HMEXPERT_INPUT_0]
emit $fh "INPUT_0 $input"

foreach opt {VERSION DISPLAYVERSION CURRENTWORKINGDIR} {
    if {[catch {hm_info -appinfo $opt} value]} {
        set value "<error: $value>"
    }
    emit $fh "APPINFO_$opt $value"
}

set model_missing 0
if {[catch {hm_info currentfile} model_file]} {
    set model_file "<error: $model_file>"
}
if {[catch {hm_info database_empty} db_empty]} {
    set db_empty "<error: $db_empty>"
}
if {$model_file eq "" && $input ne ""} {
    foreach command {hm_openfile *openfile} {
        if {[catch {$command $input} open_error] == 0} {
            emit $fh "OPEN_FALLBACK $command ok"
            catch {set model_file [hm_info currentfile]}
            break
        } else {
            emit $fh "OPEN_FALLBACK $command failed $open_error"
        }
    }
}
emit $fh "MODEL_FILE $model_file"
emit $fh "DATABASE_EMPTY $db_empty"
if {[catch {hm_info database_modified} db_modified]} {
    set db_modified "<error: $db_modified>"
}
emit $fh "DATABASE_MODIFIED_BEFORE $db_modified"

if {$model_file eq "" || $db_empty eq "1"} {
    emit $fh "MODEL_NOT_LOADED 1"
    set model_missing 1
}

if {[catch {hm_getallmodels} models]} {
    emit $fh "MODEL_NAMES_ERROR $models"
} else {
    emit $fh "MODEL_NAMES $models"
}
if {[catch {hm_getcurrentmodel} current_model]} {
    emit $fh "CURRENT_MODEL_ERROR $current_model"
} else {
    emit $fh "CURRENT_MODEL $current_model"
}

set types {comps nodes elems mats props loads loadcols groups systems vectors points lines surfaces solids assems multibodies connectors equations}
foreach type $types {
    if {[catch {hm_createmark $type 1 "advanced" "all"} mark_error]} {
        emit $fh "ENTITY_ERROR $type $mark_error"
        continue
    }
    if {[catch {hm_marklength $type 1} count]} {
        emit $fh "ENTITY_ERROR $type $count"
        continue
    }
    emit $fh "ENTITY_COUNT $type $count"
}

if {[catch {hm_createmark comps 1 "advanced" "all"} comp_error] == 0} {
    if {[catch {set component_ids [hm_getmark comps 1]} id_error]} {
        emit $fh "COMPONENT_IDS_ERROR $id_error"
    } else {
        emit $fh "COMPONENT_IDS_COUNT [llength $component_ids]"
        set shown 0
        foreach component_id $component_ids {
            if {$shown >= 200} {
                emit $fh "COMPONENT_LIST_TRUNCATED_AT 200"
                break
            }
            if {[catch {hm_getvalue comps id=$component_id dataname=name} component_name]} {
                set component_name "<error: $component_name>"
            }
            emit $fh "COMPONENT $component_id $component_name"
            incr shown
        }
    }
} else {
    emit $fh "COMPONENT_IDS_ERROR $comp_error"
}

foreach type {mats props} {
    if {[catch {hm_createmark $type 1 "advanced" "all"} mark_error] == 0} {
        if {[catch {set ids [hm_getmark $type 1]} id_error] == 0} {
            set shown 0
            foreach entity_id $ids {
                if {$shown >= 100} {
                    emit $fh "[string toupper $type]_LIST_TRUNCATED_AT 100"
                    break
                }
                if {[catch {hm_getvalue $type id=$entity_id dataname=name} entity_name]} {
                    set entity_name "<error: $entity_name>"
                }
                emit $fh "[string toupper $type] $entity_id $entity_name"
                incr shown
            }
        } else {
            emit $fh "[string toupper $type]_IDS_ERROR $id_error"
        }
    } else {
        emit $fh "[string toupper $type]_IDS_ERROR $mark_error"
    }
}

if {[catch {hm_createmark comps 1 "advanced" "all"} box_mark_error] == 0} {
    if {[catch {hm_getboundingbox comps 1 1 0 0} box]} {
        emit $fh "BOUNDING_BOX_ERROR $box"
    } else {
        emit $fh "BOUNDING_BOX $box"
    }
} else {
    emit $fh "BOUNDING_BOX_ERROR $box_mark_error"
}

if {[catch {hm_info database_modified} db_modified_after]} {
    set db_modified_after "<error: $db_modified_after>"
}
emit $fh "DATABASE_MODIFIED_AFTER $db_modified_after"
emit $fh "INVENTORY_END 1"
close $fh

if {$model_missing} {
    puts "Model was not loaded; report written to $output"
    exit 2
}
puts "Inventory report written to $output"
