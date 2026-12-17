# HM2020 native whole-database transaction. No business-file save, export or merge.
# Begin tempDirectory ?verificationCommand? -> opaque token
# Rollback token -> restores model/currentfile, checks sealed snapshot + verifier;
# successful rollback removes only owned temporaries; failed rollback retains recovery.
# Commit token -> {status committed cleanupPending 0|1 ...}; cleanup failure is
# a warning, never a model failure. Retry Commit for cleanup; Rollback then rejects.
# Run returns the script result, preserving Tcl return/break/continue and errors.
# Tested envelope: node/element/resource/set/include DB, node flags, listed marks,
# component currentcollector, currentinclude, currentfile and dirty/clean (dirty
# needs an old node). Verifiers must not mutate model data; custom card-value
# verification is required for solver-specific acceptance.
# NOT certified: all solver cards/CAD fidelity without a caller-supplied verifier,
# non-component current collectors, arbitrary entity marks, history, GUI selections,
# empty-dirty models. Included CAD (direct or via component) is rejected read-only
# before snapshot writes, even with a custom verifier. Caller must not claim
# universal transparency.
# hm_setcurrentfilename is installed/deprecated, native-tested incl. empty path.
# Full reload invalidates external handles/history; listed marks are restored.
namespace eval ::ModelTransaction {
 variable transactions
 variable serial
 if {![info exists transactions]} {set transactions {}}
 if {![info exists serial]} {set serial 0}
}
proc ::ModelTransaction::Capture {} {
 set result {}
 set savedMarks {}
 foreach type {nodes elems comps mats props sets solids surfs lines points} {dict set savedMarks $type [hm_getmark $type 2]}
 set code [catch {
 foreach type {nodes elems comps mats props sets solids surfs lines points} {
  *createmark $type 2 all
  set ids [lsort -integer [hm_getmark $type 2]]
  dict set result $type $ids
  foreach id $ids {
   switch $type {
    nodes {set fields {x y z inputsystem outputsystem tempflag preserveflag}}
    elems {set fields {config type nodes collector propertyid}}
    comps {set fields {name materialid propertyid color includeid}}
    mats {set fields {name cardimage includeid}}
    props {set fields {name cardimage materialid includeid}}
    sets {set fields {name ids includeid}}
    default {set fields {}}
   }
   foreach field $fields {
    dict set result data $type $id $field [hm_getvalue $type id=$id dataname=$field]
   }
  }
 }
 dict set result includes [lsort -integer [hm_getincludes]]
 } msg opts]
 set cleanupCode [catch {dict for {type ids} $savedMarks {*clearmark $type 2; if {[llength $ids]} {*createmark $type 2 {*}$ids}}} cleanupMsg cleanupOpts]
 if {$code} {return -options $opts $msg}
 if {$cleanupCode} {return -options $cleanupOpts $cleanupMsg}
 return $result
}
proc ::ModelTransaction::SameFile {a b} {
 if {![file isfile $a] || ![file isfile $b] || [file size $a] != [file size $b]} {return 0}
 set x [open $a rb]
 set y [open $b rb]
 set code [catch {
  set same 1
  while {![eof $x]} {
   if {[read $x 1048576] ne [read $y 1048576]} {set same 0; break}
  }
 } msg opts]
 catch {close $x}; catch {close $y}
 if {$code} {return -options $opts $msg}
 return $same
}
proc ::ModelTransaction::CurrentFile {value} {
 hm_setcurrentfilename $value
 if {[hm_info currentfile] ne $value} {error "MODEL_TRANSACTION_CURRENTFILE_MISMATCH: $value"}
}
# HM2020 .hm reload keeps the component but resets included CAD includeid to 0.
# A legal move repairs some in-session memberships, not a persistent/sealed full
# snapshot (faces also differ). Until that envelope is certified, reject BEFORE
# any marks, dirty/session restoration, directory creation or snapshot write.
# Read-only hm_entitylist includes inactive entities; never use include query
# marks here. Check direct CAD ownership AND its component, including already
# reloaded models whose geometry includeid has silently become master-model 0.
proc ::ModelTransaction::CheckIncludedCad {} {
 set code [catch {
  foreach type {solids surfs lines points} {
   foreach id [hm_entitylist $type id all] {
    set inc [hm_getvalue $type id=$id dataname=includeid]
    if {![string is integer -strict $inc] || $inc < 0} {error "Invalid $type/$id includeid: $inc"}
    set comp [hm_getvalue $type id=$id dataname=collector]
    if {![string is integer -strict $comp] || $comp < 0} {error "Invalid $type/$id collector: $comp"}
    set compInc 0
    if {$comp > 0} {
     set compInc [hm_getvalue comps id=$comp dataname=includeid]
     if {![string is integer -strict $compInc] || $compInc < 0} {error "Invalid comps/$comp includeid: $compInc"}
    }
    if {$inc > 0 || $compInc > 0} {
     error "MODEL_TRANSACTION_INCLUDED_CAD_UNSUPPORTED: $type/$id includeid=$inc collector=$comp componentIncludeid=$compInc; HM2020 snapshot reload does not preserve included CAD ownership; no snapshot written" {} {MODEL_TRANSACTION INCLUDED_CAD_UNSUPPORTED}
    }
   }
  }
 } msg opts]
 if {$code} {
  if {[dict get $opts -errorcode] ne {MODEL_TRANSACTION INCLUDED_CAD_UNSUPPORTED}} {
   dict append opts -errorinfo "\nIncluded CAD read-only preflight failed; no snapshot written."
   return -options $opts "MODEL_TRANSACTION_INCLUDED_CAD_PREFLIGHT_FAILED: $msg"
  }
  return -options $opts $msg
 }
}
proc ::ModelTransaction::Begin {tempDirectory {verificationCommand ::ModelTransaction::Capture}} {
 variable transactions
 variable serial
 if {[dict size $transactions]} {error "MODEL_TRANSACTION_ALREADY_ACTIVE"}
 CheckIncludedCad
 set dirty [hm_info database_modified]
 foreach kind {loadcol systcol vectorcol beamsectcol multibody} {
  if {[hm_info currentcollector $kind] != 0} {error "MODEL_TRANSACTION_UNVERIFIED_CURRENTCOLLECTOR: $kind"}
 }
 set currentInclude [hm_info currentinclude]
 set currentComp [hm_info currentcomponent]
 set marks {}
 foreach type {nodes elems comps mats props sets solids surfs lines points} {
  foreach mark {1 2} {dict set marks $type $mark [hm_getmark $type $mark]}
 }
 set original [hm_info currentfile]
 set tx [dict create currentfile $original dirty $dirty currentInclude $currentInclude currentComp $currentComp marks $marks tempNodes {} verifier $verificationCommand status active]
 set path {}; set guard {}; set token {}; set sealed 0
 # Every mutating preflight step belongs to the same finally/recovery boundary.
 set code [catch {
  *createmark nodes 2 all
  set nodes [hm_getmark nodes 2]
  if {$dirty && ![llength $nodes]} {error "MODEL_TRANSACTION_DIRTY_RESTORE_UNSUPPORTED_WITHOUT_NODES"}
  foreach node $nodes {
   if {[hm_getvalue nodes id=$node dataname=tempflag]} {dict lappend tx tempNodes $node}
  }
  RestoreSession $tx
  CurrentFile $original
  file mkdir $tempDirectory
  set path [file join [file normalize $tempDirectory] "model_transaction_[pid]_[clock clicks]_[incr serial].hm"]
  set guard "$path.sealed"
  set handle [open $path {WRONLY CREAT EXCL}]
  close $handle
  set token [file tail $path]
  dict set tx path $path; dict set tx guard $guard
  # Only this exclusively-created placeholder may ever be overwritten.
  hm_answernext yes
  *writefile $path 0
  if {![file isfile $path] || [file size $path] == 0} {error "MODEL_TRANSACTION_EMPTY_SNAPSHOT"}
  file copy $path $guard
  if {![SameFile $path $guard]} {error "MODEL_TRANSACTION_SNAPSHOT_COPY_MISMATCH"}
  set sealed 1
  RestoreSession $tx
  # Caller verifier must be read-only for model data. Snapshot precedes it so
  # session side effects and verifier failures cannot strand a clean session.
  dict set tx expected [uplevel #0 $verificationCommand]
 } msg opts]
 set restoreCode [catch {
  if {!$dirty && [hm_info database_modified] && $sealed} {
   hm_answernext yes
   *readfile $path
   foreach node [dict get $tx tempNodes] {*nodeaddtempmark $node}
  }
  RestoreSession $tx
 } restoreMsg restoreOpts]
 # Even an earlier mark/dirty/collector restore failure must not strand the
 # current filename at the recovery path or mask the primary exception.
 set fileCode [catch {CurrentFile $original} fileMsg fileOpts]
 if {$fileCode} {
  if {$restoreCode} {dict append restoreOpts -errorinfo "\nCurrentfile restore also failed: $fileMsg"} else {
   set restoreCode $fileCode; set restoreMsg $fileMsg; set restoreOpts $fileOpts
  }
 }
 if {$code || $restoreCode} {
  if {$restoreCode} {
   # No token is returned on failure, but a known recovery token blocks reentry.
   if {$token eq {}} {set token "blocked_[pid]_[incr serial]"}
   dict set transactions $token $tx
  }
  if {$code} {
   dict append opts -errorinfo "\nRecovery snapshot=$path; sealed=$guard; token=$token"
   if {$restoreCode} {dict append opts -errorinfo "\nSession restore also failed: $restoreMsg"}
   return -options $opts $msg
  }
  dict append restoreOpts -errorinfo "\nRecovery snapshot=$path; sealed=$guard; token=$token"
  return -options $restoreOpts $restoreMsg
 }
 dict set transactions $token $tx
 return $token
}
proc ::ModelTransaction::RestoreSession {tx} {
 set inc [dict get $tx currentInclude]
 if {[hm_info currentinclude] ne $inc} {
  if {$inc ne {}} {*setcurrentinclude 0 $inc} else {*setcurrentinclude 0 {}}
 }
 if {[hm_info currentinclude] ne $inc} {error "MODEL_TRANSACTION_CURRENTINCLUDE_MISMATCH"}
 set comp [dict get $tx currentComp]
 if {$comp ne {}} {*currentcollector components $comp}
 if {[hm_info currentcomponent] ne $comp} {error "MODEL_TRANSACTION_COLLECTOR_MISMATCH"}
 dict for {type marks} [dict get $tx marks] {
  dict for {mark ids} $marks {
   *clearmark $type $mark
   if {[llength $ids]} {*createmark $type $mark {*}$ids}
   if {[lsort -integer [hm_getmark $type $mark]] ne [lsort -integer $ids]} {error "MODEL_TRANSACTION_MARK_MISMATCH: $type/$mark"}
  }
 }
 if {[dict get $tx dirty] && ![hm_info database_modified]} {
  # Documented native no-op node update sets dirty without changing model data.
  set dirtyCode [catch {
   *createmark nodes 2 all
   set n [lindex [hm_getmark nodes 2] 0]
   if {$n eq {}} {error "MODEL_TRANSACTION_DIRTY_RESTORE_UNSUPPORTED_WITHOUT_NODES"}
   *nodemodify $n [hm_getvalue nodes id=$n dataname=x] [hm_getvalue nodes id=$n dataname=y] [hm_getvalue nodes id=$n dataname=z]
  } dirtyMsg dirtyOpts]
  set markCode [catch {
   *clearmark nodes 2
   set ns [dict get $tx marks nodes 2]
   if {[llength $ns]} {*createmark nodes 2 {*}$ns}
  } markMsg markOpts]
  if {$dirtyCode} {
   if {$markCode} {dict append dirtyOpts -errorinfo "\nDirty scratch mark restore also failed: $markMsg"}
   return -options $dirtyOpts $dirtyMsg
  }
  if {$markCode} {return -options $markOpts $markMsg}
 }
 if {[hm_info database_modified] != [dict get $tx dirty]} {error "MODEL_TRANSACTION_DIRTY_MISMATCH"}
 CurrentFile [dict get $tx currentfile]
}
proc ::ModelTransaction::Info {token} {
 variable transactions
 if {![dict exists $transactions $token]} {error "MODEL_TRANSACTION_UNKNOWN_TOKEN: $token"}
 return [dict get $transactions $token]
}
proc ::ModelTransaction::Commit {token} {
 variable transactions
 set tx [Info $token]
 # Irreversible commit boundary precedes best-effort temporary cleanup.
 dict set tx status committed
 dict set transactions $token $tx
 set code [catch {file delete [dict get $tx path] [dict get $tx guard]} msg opts]
 if {$code} {
  dict set tx cleanupError $msg
  dict set transactions $token $tx
  return [dict create status committed cleanupPending 1 token $token path [dict get $tx path] guard [dict get $tx guard] warning $msg]
 }
 dict unset transactions $token
 return [dict create status committed cleanupPending 0 token $token]
}
proc ::ModelTransaction::Rollback {token} {
 set tx [Info $token]
 if {[dict exists $tx status] && [dict get $tx status] eq "committed"} {error "MODEL_TRANSACTION_ALREADY_COMMITTED: $token"}
 set path [dict get $tx path]
 set guard [dict get $tx guard]
 if {![SameFile $path $guard]} {error "MODEL_TRANSACTION_CORRUPT_SNAPSHOT: $path; sealed=$guard"}
 set code [catch {
  # Accept DISCARD prompt, never Save original file. *readfile has one documented argument.
  hm_answernext yes
  *readfile $path
  if {![SameFile $path $guard]} {error "MODEL_TRANSACTION_SNAPSHOT_MODIFIED_DURING_READ: $path"}
  # Native .hm reload clears tempflag on connected nodes; restore captured flags.
  foreach node [dict get $tx tempNodes] {*nodeaddtempmark $node}
  set actual [uplevel #0 [dict get $tx verifier]]
  if {$actual ne [dict get $tx expected]} {error "MODEL_TRANSACTION_READBACK_MISMATCH: $path"}
  RestoreSession $tx
 } msg opts]
 set restoreCode [catch {CurrentFile [dict get $tx currentfile]} restoreMsg restoreOpts]
 if {$code} {
  dict append opts -errorinfo "\nRecovery snapshot=$path; sealed=$guard; token=$token"
  if {$restoreCode} {dict append opts -errorinfo "\nCurrentfile restore also failed: $restoreMsg"}
  return -options $opts $msg
 }
 if {$restoreCode} {dict append restoreOpts -errorinfo "\nRecovery snapshot=$path; sealed=$guard; token=$token"; return -options $restoreOpts $restoreMsg}
 Commit $token
}
proc ::ModelTransaction::Run {tempDirectory script {verificationCommand ::ModelTransaction::Capture}} {
 set token [Begin $tempDirectory $verificationCommand]
 set code [catch {uplevel 1 $script} msg opts]
 # Only errors abort. Tcl return -code error arrives as TCL_RETURN with -code 1.
 set isError [expr {$code == 1 || ($code == 2 && [dict get $opts -code] == 1)}]
 if {$isError} {
  if {[catch {Rollback $token} rollbackMsg rollbackOpts]} {
   # Preserve original message, errorcode and stack; append secondary diagnostics.
   dict append opts -errorinfo "\nMODEL_TRANSACTION_ROLLBACK_FAILED: $rollbackMsg\nRecovery token=$token"
   if {[dict exists $rollbackOpts -errorinfo]} {dict append opts -errorinfo "\n[dict get $rollbackOpts -errorinfo]"}
  }
 } else {
  Commit $token
 }
 # Cross this wrapper's procedure boundary without consuming caller control flow.
 if {$code && $code != 1} {dict incr opts -level 1}
 return -options $opts $msg
}
