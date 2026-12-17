# HyperMesh thin-solid mixed mesh. Temporary rollback snapshots only;
# never auto-saves, exports or overwrites the user's business model file.
namespace eval ::SolidMixedMesh {variable scriptDir [file dirname [file normalize [info script]]]}
if {![info exists ::SolidMixedMesh::NoGui] || !$::SolidMixedMesh::NoGui} {package require Tk}
namespace eval ::SolidMixedMesh {
    # Remove obsolete callbacks/state even when re-sourced in an existing session.
    foreach ::SolidMixedMesh::name {EntityName OwnerLabel RemoveTargets SelectFaces BuildPrevious CheckParameters DisabledTransitionVolume MakeReconstructedVolume} {
        if {[llength [info commands ::SolidMixedMesh::$name]]} {rename ::SolidMixedMesh::$name {}}
    }
    foreach ::SolidMixedMesh::name {frontFaces backFaces angleQuadMax angleQuadMin angleTriaMax angleTriaMin} {unset -nocomplain ::SolidMixedMesh::$name}
    unset ::SolidMixedMesh::name
    foreach {::SolidMixedMesh::key ::SolidMixedMesh::value} {mode solids targets {} side FRONT busy 0 status {界面阶段：尚未接入划分算法；不会修改几何或网格。}} {
        if {![info exists ::SolidMixedMesh::$key]} {variable $key $value}
    }
    # Upgrade old untouched defaults on reload, retain user-entered other values.
    if {![info exists ::SolidMixedMesh::defaultsVersion] || $::SolidMixedMesh::defaultsVersion < 2} {
        if {![info exists ::SolidMixedMesh::size] || $::SolidMixedMesh::size eq "0.25"} {set ::SolidMixedMesh::size 0.5}
        if {![info exists ::SolidMixedMesh::layers] || $::SolidMixedMesh::layers eq "3"} {set ::SolidMixedMesh::layers 1}
        set ::SolidMixedMesh::defaultsVersion 2
    }
    # Body is always one layer; solder height is independent of CAD thickness.
    set ::SolidMixedMesh::layers 1
    if {![info exists ::SolidMixedMesh::solderDefaultsVersion]} {
        if {![info exists ::SolidMixedMesh::solderHeight] || $::SolidMixedMesh::solderHeight eq "0.5"} {set ::SolidMixedMesh::solderHeight 0.05}
        set ::SolidMixedMesh::solderDefaultsVersion 1
    }
    if {![info exists ::SolidMixedMesh::solderHeight]} {variable solderHeight 0.05}
    variable qualityDefaults {meshMinSize 0.05 jacobian 0.7}
    foreach {::SolidMixedMesh::key ::SolidMixedMesh::value} $qualityDefaults {if {![info exists ::SolidMixedMesh::$key]} {variable $key $value}}
    variable window .solid_mixed_mesh
    unset ::SolidMixedMesh::key ::SolidMixedMesh::value
}
proc ::SolidMixedMesh::Notify {message {icon warning}} {
    variable window
    tk_messageBox -parent $window -title {实体混合网格} -icon $icon -type ok -message $message
}
proc ::SolidMixedMesh::HostAvailable {} {
    return [expr {[llength [info commands *createmarkpanel]] && [llength [info commands hm_getmark]] && [llength [info commands *createmark]] && [llength [info commands *clearmark]]}]
}
proc ::SolidMixedMesh::Pick {entity prompt} {
    variable window; variable busy
    if {$busy} {return {}}
    if {![HostAvailable]} {error {未检测到 HyperMesh 选择接口。请在 HyperMesh 内 source 此脚本。}}
    set saved [hm_getmark $entity 1]
    set busy 1
    set floating [expr {[winfo toplevel $window] eq $window}]
    if {$floating} {wm withdraw $window}
    update idletasks
    set code [catch {
        *clearmark $entity 1
        *createmarkpanel $entity 1 $prompt
        set ids [hm_getmark $entity 1]
    } result options]
    set restoreCode [catch {
        *clearmark $entity 1
        if {[llength $saved]} {*createmark $entity 1 {*}$saved}
    } restoreResult]
    set busy 0
    if {$floating && [winfo exists $window]} {wm deiconify $window; raise $window}
    update idletasks
    if {$code} {return -options $options $result}
    if {$restoreCode} {error "选择结束，但恢复 $entity 标记失败：$restoreResult"}
    return $ids
}
proc ::SolidMixedMesh::Refresh {} {
    variable window; variable targets
    $window.body.target.controls.count configure -text "已选 [llength $targets] 个对象"
}
proc ::SolidMixedMesh::ChangeMode {} {
    variable targets; variable status
    set targets {}
    set status {选择方式已切换，请重新选择目标。}
    Refresh
}
proc ::SolidMixedMesh::SelectTargets {} {
    variable mode; variable targets; variable status
    set label [expr {$mode eq "comps" ? "组件（应包含 Solid）" : "Solid"}]
    if {[catch {Pick $mode "请选择目标 $label，可多选"} ids]} {Notify $ids error; return}
    if {![llength $ids]} {set status {已取消选择；保留原选择。}; return}
    set targets [lsort -integer -unique $ids]
    set status {目标已更新；当前不生成网格。}
    Refresh
}
proc ::SolidMixedMesh::Clear {} {
    variable targets; variable status
    set targets {}
    set status {已清空界面选择；没有删除模型实体。}
    Refresh
}
proc ::SolidMixedMesh::Parameters {} {
    variable targets; variable mode; variable size; variable layers; variable side; variable solderHeight
    set size [string trim $size]; set layers 1; set solderHeight [string trim $solderHeight]
    if {![llength $targets]} {error {请先选择组件或 Solid。}}
    if {![string is double -strict $size] || [catch {expr {$size > 0 && $size < Inf}} valid] || !$valid} {error {网格尺寸必须是有限正数。}}
    if {![string is double -strict $solderHeight] || [catch {expr {$solderHeight > 0 && $solderHeight < Inf}} valid] || !$valid} {error {焊锡高度必须是有限正数。}}
    if {$side ni {FRONT BACK}} {error {请选择正面或背面。}}
    set result [dict create entityType $mode targetIds $targets elementSize $size thicknessLayers 1 solderHeight $solderHeight side $side]
    foreach {key lo hi} {meshMinSize 0.001 1000 jacobian 0.010 0.999} {
        set v [string trim [set ::SolidMixedMesh::$key]]
        if {![string is double -strict $v] || [catch {expr {$v >= $lo && $v <= $hi}} valid] || !$valid} {error "质量参数 $key 必须在 $lo 至 $hi 范围内。"}
        dict set result $key $v
    }
    if {[dict get $result meshMinSize]>=$size} {error {最小单元尺寸必须小于网格尺寸。}}
    return $result
}
proc ::SolidMixedMesh::Close {} {
    variable window
    if {[winfo exists $window] && [winfo toplevel $window] ne $window} {
        if {[llength [info commands hm_exitpanel]]} {hm_exitpanel}
    } elseif {[winfo exists $window]} {destroy $window}
}
proc ::SolidMixedMesh::Reset {} {
    variable size; variable layers; variable side; variable work; variable solderHeight
    set size 0.5; set layers 1; set side FRONT; set solderHeight 0.05
    variable qualityDefaults
    foreach {key value} $qualityDefaults {set ::SolidMixedMesh::$key $value}
    unset -nocomplain work
    Clear
}
proc ::SolidMixedMesh::Build {} {
    variable window; variable status
    if {[winfo exists .solid_mixed_mesh]} {destroy .solid_mixed_mesh}
    if {[llength [info commands hm_framework]]} {
        catch {hm_exitpanel}
        set window .solidMixedMeshEmbedded
        catch {destroy $window}
        frame $window
        set embedded 1
    } else {
        set window .solid_mixed_mesh
        toplevel $window
        wm title $window {实体混合网格 · FPC式面板预览}
        wm geometry $window 1050x320
        wm minsize $window 1030 300
        set embedded 0
    }
    set font [list 微软雅黑 8]
    frame $window.bottom
    pack $window.bottom -side bottom -fill x -padx 8 -pady 4
    button $window.bottom.back -text 返回 -font $font -width 10 -command ::SolidMixedMesh::Close
    button $window.bottom.reset -text 清除所有变量 -font $font -width 15 -command ::SolidMixedMesh::Reset
    pack $window.bottom.back $window.bottom.reset -side right -padx 3
    frame $window.body
    pack $window.body -side top -anchor nw -fill x -padx 10 -pady 4
    set base $window.body
    foreach group {params target actions manual} title {{实体参数配置} {对象选择} {自动网格划分} {手动分步操作}} col {0 1 2 3} {
        labelframe $base.$group -text $title -font $font
        grid $base.$group -row 0 -column $col -padx 5 -pady 1 -sticky nw
    }
    foreach key {size meshMinSize solderHeight jacobian} title {{网格尺寸：} {最小单元尺寸：} {焊锡高度：} {雅可比：}} row {0 1 2 3} {
        label $base.params.${key}Label -text $title -font $font
        entry $base.params.$key -textvariable ::SolidMixedMesh::$key -width 8 -font $font
        grid $base.params.${key}Label -row $row -column 0 -padx 2 -pady 2 -sticky w
        grid $base.params.$key -row $row -column 1 -padx 2 -pady 2 -sticky w
    }
    label $base.params.sideLabel -text {面侧选择：} -font $font
    frame $base.params.side
    radiobutton $base.params.side.front -text 正面 -variable ::SolidMixedMesh::side -value FRONT -font $font
    radiobutton $base.params.side.back -text 背面 -variable ::SolidMixedMesh::side -value BACK -font $font
    pack $base.params.side.front $base.params.side.back -side left
    grid $base.params.sideLabel -row 4 -column 0 -padx 2 -pady 2 -sticky w
    grid $base.params.side -row 4 -column 1 -padx 2 -pady 2 -sticky w
    frame $base.target.controls
    pack $base.target.controls -anchor w
    frame $base.target.controls.mode
    pack $base.target.controls.mode -anchor w
    radiobutton $base.target.controls.mode.comp -text 组件 -variable ::SolidMixedMesh::mode -value comps -font $font -command ::SolidMixedMesh::ChangeMode
    radiobutton $base.target.controls.mode.solid -text Solid -variable ::SolidMixedMesh::mode -value solids -font $font -command ::SolidMixedMesh::ChangeMode
    pack $base.target.controls.mode.comp $base.target.controls.mode.solid -side left
    button $base.target.controls.pick -text 挑选组件/Solid -font $font -width 18 -command ::SolidMixedMesh::SelectTargets
    pack $base.target.controls.pick -anchor w -padx 5 -pady 2
    label $base.target.controls.count -text {已选 0 个对象} -font $font
    pack $base.target.controls.count -anchor w -padx 5
    button $base.actions.mesh -text 自动网格划分 -font $font -width 18 -command {::SolidMixedMesh::Run auto}
    pack $base.actions.mesh -anchor w -padx 5 -pady 2
    foreach key {surface volume} text {{面网格划分} {体网格生成}} {
        button $base.manual.$key -text $text -font $font -width 15 -command [list ::SolidMixedMesh::Run $key]
        pack $base.manual.$key -anchor w -padx 5 -pady 2
    }
    if {$embedded} {
        hm_framework addpanel $window SolidMixedMesh
        hm_framework drawpanel $window
    }
    set status {}
    Refresh
}
proc ::SolidMixedMesh::AllIds {entity} {
    *createmark $entity 2 all
    return [hm_getmark $entity 2]
}
proc ::SolidMixedMesh::Difference {a b} {
    set seen {}; foreach id $b {dict set seen $id 1}
    set result {}; foreach id $a {if {![dict exists $seen $id]} {lappend result $id}}
    return $result
}
proc ::SolidMixedMesh::ResolveSolids {params} {
    set ids [dict get $params targetIds]
    if {[dict get $params entityType] eq "comps"} {
        *createmark solids 1 "by comps" {*}$ids
        set ids [hm_getmark solids 1]
    }
    if {![llength $ids]} {error {选择范围中没有 Solid。}}
    return [lsort -integer -unique $ids]
}
proc ::SolidMixedMesh::SolidThickness {solid} {
    # FPC-compatible BASIC result: each item is {thickness solidID}.
    *createmark solids 1 $solid
    if {[catch {hm_getgeometricthinsolidinfo solids 1} details options]} {
        return -options $options "Solid $solid basic 料厚识别失败：$details"
    }
    foreach pair $details {
        lassign $pair thickness sid
        if {$sid ne $solid} {continue}
        if {[llength $pair]!=2 || ![string is double -strict $thickness] || ![expr {$thickness>0 && $thickness<1e100}]} {
            error "Solid $solid basic 返回无效料厚：$pair"
        }
        return $thickness
    }
    error "Solid $solid basic 结果中没有匹配的料厚配对。"
}
proc ::SolidMixedMesh::Plan {solid params} {
    set thickness [SolidThickness $solid]
    *createmark solids 1 $solid
    set candidates [hm_getgeometricthinsolidinfo solids 1 mode=advanced]
    if {[llength $candidates]!=1} {error "Solid $solid 薄壁面组不唯一，停止处理。"}
    lassign [lindex $candidates 0] estimate sid master slave along
    if {$sid!=$solid || ![llength $master] || ![llength $slave] || ![llength $along]} {error "Solid $solid 未获得完整源/目标/侧面组。"}
    # Native thin-solid detection can put a genuine horizontal end patch in ALONG.
    # Recover only verified horizontal planar patches; retain curved/vertical side faces.
    set keep {}
    foreach f $along {
        *createmark surfs 1 $f
        set box [hm_getboundingbox surfs 1 0 0 0]
        set xyz {}; for {set i 0} {$i<3} {incr i} {lappend xyz [expr {([lindex $box $i]+[lindex $box [expr {$i+3}]])/2.0}]}
        set normal [hm_getsurfacenormalatcoordinate $f {*}$xyz]
        if {abs([lindex $box 5]-[lindex $box 2])<1e-6 && [lindex $normal 5]>0.99} {
            lappend master $f
        } elseif {abs([lindex $box 5]-[lindex $box 2])<1e-6 && [lindex $normal 5]<-0.99} {
            lappend slave $f
        } else {lappend keep $f}
    }
    set along $keep
    # Business convention for this part: front = face group with higher global Z bbox center.
    *createmark surfs 1 {*}$master
    set a [hm_getboundingbox surfs 1 0 0 0]
    *createmark surfs 1 {*}$slave
    set b [hm_getboundingbox surfs 1 0 0 0]
    set za [expr {([lindex $a 2]+[lindex $a 5])/2.0}]
    set zb [expr {([lindex $b 2]+[lindex $b 5])/2.0}]
    if {abs($za-$zb)<1e-6} {error "Solid $solid 正背面沿全局 Z 无法区分；请调整姿态后处理。"}
    if {$za>$zb} {set front $master; set back $slave} else {set front $slave; set back $master}
    if {[dict get $params side] eq "FRONT"} {set source $front; set dest $back} else {set source $back; set dest $front}
    set comp [hm_getvalue solids id=$solid dataname=collector]
    set name [hm_getvalue comps id=$comp dataname=name]
    if {$name eq ""} {error "Solid $solid 查不到所属组件。"}
    return [dict create solid $solid source $source dest $dest along $along component $name componentId $comp estimate $estimate actualThickness $thickness params $params]
}
proc ::SolidMixedMesh::MakeSurface {plan} {
    set before [AllIds elems]
    *currentcollector components [dict get $plan component]
    *createmark surfs 1 {*}[dict get $plan source]
    *defaultremeshsurf 1 [dict get $plan params elementSize] 2 2 2 0 1 1 1 0 0 0 0
    set ids [Difference [AllIds elems] $before]
    if {![llength $ids]} {error {混合源面网格没有生成单元。}}
    set counts {}
    foreach e $ids {
        set c [hm_getvalue elems id=$e dataname=config]
        if {$c ni {103 104}} {error "源面单元 $e 不是三角形或四边形（config=$c）。"}
        dict incr counts $c
    }
    dict set plan shells $ids
    dict set plan surfaceTypes $counts
    return $plan
}
proc ::SolidMixedMesh::PolygonVector {nodes points} {
    set out {0.0 0.0 0.0}
    set a [dict get $points [lindex $nodes 0]]
    for {set i 1} {$i<[llength $nodes]-1} {incr i} {
        set b [dict get $points [lindex $nodes $i]]; set c [dict get $points [lindex $nodes [expr {$i+1}]]]
        set u {}; set v {}; foreach x $a y $b z $c {lappend u [expr {$y-$x}]; lappend v [expr {$z-$x}]}
        lassign $u ux uy uz; lassign $v vx vy vz
        set cross [list [expr {$uy*$vz-$uz*$vy}] [expr {$uz*$vx-$ux*$vz}] [expr {$ux*$vy-$uy*$vx}]]
        for {set j 0} {$j<3} {incr j} {lset out $j [expr {[lindex $out $j]+[lindex $cross $j]}]}
    }
    return $out
}
proc ::SolidMixedMesh::MeshTopology {elements} {
    set edges {}; set signatures {}; set boundary {}
    dict for {e ns} $elements {
        set sig [lsort -integer $ns]
        if {[dict exists $signatures $sig]} {return [dict create valid 0 reason duplicate]}
        dict set signatures $sig 1
        for {set i 0} {$i<[llength $ns]} {incr i} {dict incr edges [lsort -integer [list [lindex $ns $i] [lindex $ns [expr {($i+1)%[llength $ns]}]]]]}
    }
    dict for {edge count} $edges {
        if {$count>2} {return [dict create valid 0 reason nonmanifold]}
        if {$count==1} {lappend boundary $edge}
    }
    return [dict create valid 1 boundary [lsort $boundary]]
}
proc ::SolidMixedMesh::ContractionProposal {elements points keep drop} {
    set proposed {}; set changed {}; set deleted {}; set originalVector {0 0 0}; set newVector {0 0 0}
    dict for {e old} $elements {
        set next {}
        foreach node $old {
            if {$node==$drop} {set node $keep}
            if {![llength $next] || [lindex $next end]!=$node} {lappend next $node}
        }
        if {[llength $next]>1 && [lindex $next 0]==[lindex $next end]} {set next [lrange $next 0 end-1]}
        if {[llength [lsort -integer -unique $next]]!=[llength $next]} {return [dict create valid 0 reason nonadjacentCollapse]}
        if {$next ne $old} {
            lappend changed $e
            set before [PolygonVector $old $points]
            for {set i 0} {$i<3} {incr i} {lset originalVector $i [expr {[lindex $originalVector $i]+[lindex $before $i]}]}
            if {[llength $next]<3} {lappend deleted $e; continue}
            set after [PolygonVector $next $points]; set dot 0.0; set square 0.0
            foreach a $before b $after {set dot [expr {$dot+$a*$b}]; set square [expr {$square+$a*$a}]}
            if {$square<1e-24 || $dot<=0.2*$square} {return [dict create valid 0 reason inversion]}
            for {set i 0} {$i<3} {incr i} {lset newVector $i [expr {[lindex $newVector $i]+[lindex $after $i]}]}
        }
        dict set proposed $e $next
    }
    set oldTopo [MeshTopology $elements]; set newTopo [MeshTopology $proposed]
    if {![dict get $oldTopo valid] || ![dict get $newTopo valid]} {return [dict create valid 0 reason topology]}
    if {[dict get $oldTopo boundary] ne [dict get $newTopo boundary]} {return [dict create valid 0 reason boundaryChanged]}
    set error2 0; set scale 0
    foreach a $originalVector b $newVector {set error2 [expr {$error2+($a-$b)**2}]; set scale [expr {$scale+$a*$a}]}
    if {$error2>1e-8*max($scale,1e-24)} {return [dict create valid 0 reason areaChanged]}
    return [dict create valid 1 elements $proposed changed $changed deleted $deleted]
}
# Conservative final source-node equivalence: no CAD/free-edge or foreign-mesh nodes.
proc ::SolidMixedMesh::MergeCloseSourceNodes {plan} {
    set ids [dict get $plan shells]
    set tolerance [dict get $plan params meshMinSize]
    set own {}; set elements {}; set points {}; set edges {}; set protected {}
    foreach e $ids {
        dict set own $e 1
        set ns [hm_getvalue elems id=$e dataname=nodes]
        dict set elements $e $ns
        foreach n $ns {
            if {![dict exists $points $n]} {dict set points $n [hm_getvalue nodes id=$n dataname=coordinates]}
        }
        for {set i 0} {$i<[llength $ns]} {incr i} {
            dict incr edges [lsort -integer [list [lindex $ns $i] [lindex $ns [expr {($i+1)%[llength $ns]}]]]]
        }
    }
    dict for {edge count} $edges {if {$count!=2} {foreach n $edge {dict set protected $n 1}}}
    # Protect every original source CAD edge, including internal feature boundaries.
    set lines {}
    foreach s [dict get $plan source] {foreach loop [hm_getsurfaceedges $s] {lappend lines {*}$loop}}
    if {[llength $lines]} {
        foreach n [hm_getgeometrynodes [concat lines [lsort -integer -unique $lines]]] {dict set protected $n 1}
    }
    # Never reconnect nodes owned by unrelated elements.
    foreach e [AllIds elems] {
        if {[dict exists $own $e]} {continue}
        foreach n [hm_getvalue elems id=$e dataname=nodes] {if {[dict exists $points $n]} {dict set protected $n 1}}
    }
    set surfaceNodes {}
    foreach s [dict get $plan source] {
        *createmark elems 1 "by surface" $s
        foreach e [hm_getmark elems 1] {
            if {![dict exists $own $e]} {continue}
            foreach n [dict get $elements $e] {dict set surfaceNodes $n $s 1}
        }
    }
    set cells {}; set removed {}; set merged 0; set skipped 0; set candidates 0
    foreach n [lsort -integer [dict keys $points]] {
        if {[dict exists $protected $n]} {continue}
        set p [dict get $points $n]; set cell {}
        foreach x $p {lappend cell [expr {int(floor($x/$tolerance))}]}
        set nearby {}
        lassign $cell ix iy iz
        foreach dx {-1 0 1} {foreach dy {-1 0 1} {foreach dz {-1 0 1} {
            set key [list [expr {$ix+$dx}] [expr {$iy+$dy}] [expr {$iz+$dz}]]
            if {[dict exists $cells $key]} {lappend nearby {*}[dict get $cells $key]}
        }}}
        set combined 0
        foreach keep [lsort -integer -unique $nearby] {
            if {[dict exists $removed $keep]} {continue}
            set q [dict get $points $keep]; set distance 0.0
            foreach a $p b $q {set distance [expr {$distance+($a-$b)**2}]}
            if {$distance >= $tolerance*$tolerance} {continue}
            incr candidates
            set sharedSurface 0
            if {[dict exists $surfaceNodes $n] && [dict exists $surfaceNodes $keep]} {
                foreach s [dict keys [dict get $surfaceNodes $n]] {if {[dict exists $surfaceNodes $keep $s]} {set sharedSurface 1; break}}
            }
            if {!$sharedSurface} {incr skipped; continue}
            set proposal [ContractionProposal $elements $points $keep $n]
            if {![dict get $proposal valid]} {incr skipped; puts "SMM_CONTRACT_SKIP $keep $n [dict get $proposal reason]"; continue}
            set proposed [dict get $proposal elements]
            set changed [dict get $proposal changed]
            set before [AllIds elems]
            set created {}; set mapped {}
            # Construct every valid replacement first; native node replacement otherwise
            # destroys degenerate quads instead of converting them to triangles.
            set code [catch {
                foreach e $changed {
                    if {![dict exists $proposed $e]} {continue}
                    set ns [dict get $proposed $e]
                    set comp [hm_getvalue elems id=$e dataname=collector]
                    *currentcollector components [hm_getvalue comps id=$comp dataname=name]
                    set type [hm_getvalue elems id=$e dataname=type]
                    if {[llength $ns] != [llength [dict get $elements $e]]} {set type 1}
                    *createlist nodes 1 {*}$ns
                    *createelement [expr {100+[llength $ns]}] $type 1 0
                    set added [Difference [AllIds elems] [concat $before $created]]
                    if {[llength $added]!=1} {error {局部重构未生成唯一替换单元。}}
                    set newId [lindex $added 0]; lappend created $newId
                    dict set mapped $e $newId
                    if {[hm_getvalue elems id=$newId dataname=nodes] ne $ns} {error {替换单元节点顺序不一致。}}
                }
            } msg opts]
            if {$code} {
                set added [Difference [AllIds elems] $before]
                if {[llength $added]} {*createmark elems 1 {*}$added; *deletemark elems 1}
                return -options $opts $msg
            }
            *createmark elems 1 {*}$changed
            *deletemark elems 1
            set nextElements {}
            dict for {e ns} $proposed {
                if {[dict exists $mapped $e]} {dict set nextElements [dict get $mapped $e] $ns} else {dict set nextElements $e $ns}
            }
            set elements $nextElements
            set ids [lsort -integer [dict keys $elements]]
            set actual {}
            foreach e $ids {dict set actual $e [hm_getvalue elems id=$e dataname=nodes]}
            if {[dict get [MeshTopology $actual] boundary] ne [dict get [MeshTopology $proposed] boundary]} {error {节点收缩后实际边界不一致。}}
            dict set removed $n $keep
            puts "SMM_CONTRACT_MERGED keep=$keep drop=$n replaced=[llength $mapped] removedDegenerate=[llength [dict get $proposal deleted]]"
            incr merged; set combined 1; break
        }
        if {!$combined} {dict lappend cells $cell $n}
    }
    if {[dict size $removed]} {
        *clearmark nodes 1
        *clearmark nodes 2
        *createmark nodes 1 {*}[dict keys $removed]
        *nodemarkcleartempmark 1
    }
    set counts {}
    foreach e $ids {dict incr counts [hm_getvalue elems id=$e dataname=config]}
    dict set plan shells $ids
    dict set plan surfaceTypes $counts
    dict set plan nodeMerge [dict create tolerance $tolerance candidatePairs $candidates merged $merged skipped $skipped protectedNodes [dict size $protected]]
    puts "SMM_NODE_MERGE [dict get $plan nodeMerge]"
    return $plan
}
proc ::SolidMixedMesh::SurfaceQuality {ids params} {
    foreach e $ids {if {[hm_getvalue elems id=$e dataname=config] ni {103 104}} {error "源面单元 $e 不是三角形或四边形。"}}
    set report {}; set union {}
    *createmark elements 1 {*}$ids
    *clearmark elements 2
    *elementtestjacobian elements 1 [dict get $params jacobian] 2 2 0 {SMM 2D Jacobian}
    dict set report jacobian [hm_getmark elements 2]
    *createmark elements 1 {*}$ids
    dict set report minLength [hm_getelemcheckelems 1 2 length below [dict get $params meshMinSize]]
    set summary {}
    dict for {key bad} $report {
        lappend union {*}$bad
        if {[llength $bad]} {lappend summary "$key=[llength $bad]"}
    }
    dict set report badElements [lsort -integer -unique $union]
    dict set report summary [join $summary {，}]
    puts "SMM_SURFACE_QUALITY [dict get $report summary] uniqueBad=[llength [dict get $report badElements]]"
    return $report
}
proc ::SolidMixedMesh::RequireSurfaceQuality {plan} {
    set report [SurfaceQuality [dict get $plan shells] [dict get $plan params]]
    variable lastSurfaceQuality
    set lastSurfaceQuality $report
    if {[llength [dict get $report badElements]]} {
        return -code error -errorcode {SMM SOURCE_QUALITY} "Solid [dict get $plan solid]源面网格质量未通过检查，已保留网格，可进行手工修改。"
    }
    return $report
}
proc ::SolidMixedMesh::CheckVolumeDegeneracy {ids} {
    set failures {}; set tolerance 1.0e-6
    foreach e $ids {
        set config [hm_getvalue elems id=$e dataname=config]
        if {$config ni {206 208}} {lappend failures $e; continue}
        set ns [hm_getvalue elems id=$e dataname=nodes]
        set expected [expr {$config==206 ? 6 : 8}]
        if {[llength $ns]!=$expected || [llength [lsort -integer -unique $ns]]!=$expected} {lappend failures $e; continue}
        set points {}; foreach n $ns {lappend points [hm_getvalue nodes id=$n dataname=coordinates]}
        set invalid 0
        for {set i 0} {$i<$expected && !$invalid} {incr i} {
            for {set j [expr {$i+1}]} {$j<$expected} {incr j} {
                set d 0.0
                foreach a [lindex $points $i] b [lindex $points $j] {set d [expr {$d+($a-$b)**2}]}
                if {$d<=$tolerance*$tolerance} {set invalid 1; break}
            }
        }
        if {$invalid} {lappend failures $e}
    }
    variable lastDegenerateElements
    set lastDegenerateElements $failures
    if {[llength $failures]} {
        error "检测到 [llength $failures] 个退化或不支持的体单元（重合距离阈值 $tolerance）。禁止接受塌缩成四面体/金字塔的五面体或六面体；手动模式也不能跳过。示例单元：[join [lrange $failures 0 9] {, }]。"
    }
    return 1
}
proc ::SolidMixedMesh::ValidateVolume {plan ids} {
    CheckVolumeDegeneracy $ids
    if {![llength $ids]} {error {薄壁偏置未生成体单元。}}
    set counts {}; set faces {}
    foreach e $ids {
        set c [hm_getvalue elems id=$e dataname=config]
        if {$c ni {206 208}} {error "新增单元 $e 不是五面体或六面体：config=$c。"}
        dict incr counts $c
        set ns [hm_getvalue elems id=$e dataname=nodes]
        if {$c==208} {
            set patterns {{0 1 2 3} {4 7 6 5} {0 4 5 1} {1 5 6 2} {2 6 7 3} {3 7 4 0}}
        } else {set patterns {{0 2 1} {3 4 5} {0 1 4 3} {1 2 5 4} {2 0 3 5}}}
        foreach pattern $patterns {
            set f {}; foreach i $pattern {lappend f [lindex $ns $i]}
            dict incr faces [lsort -integer $f]
        }
    }
    *createmark elems 1 {*}$ids
    set jacobian [dict get $plan params jacobian]
    set bad [hm_getelemcheckelems 1 3 jacobian below $jacobian]
    set qualityFailures [llength $bad]
    if {$qualityFailures} {puts "SMM_BAD_JAC ids={$bad}"}
    set boundary {}; set internal 0
    dict for {f count} $faces {
        if {$count>2} {error {体网格存在非流形重复连接面。}}
        if {$count==2} {incr internal} else {foreach n $f {dict set boundary $n 1}}
    }
    *createmark elems 1 {*}$ids
    set actualbbox [hm_getboundingbox elems 1 0 0 0]
    set qualityPassed [expr {$qualityFailures==0}]
    puts "SMM_CHECK types={$counts} internalFaces=$internal actualbbox={$actualbbox} badJacobian=$qualityFailures CADgate=disabled"
    if {$qualityFailures && ![dict exists $plan manualVolume]} {error "新增体单元存在 $qualityFailures 个 Jacobian < $jacobian。"}
    return [dict create elementTypes $counts actualbbox $actualbbox internalFaces $internal qualityPassed $qualityPassed badJacobianCount $qualityFailures]
}
proc ::SolidMixedMesh::RetiredCadValidation {plan ids} {
    error {CAD 体积及对应检查已停用。}
    set allSurfs [concat [dict get $plan source] [dict get $plan dest] [dict get $plan along]]
    set boxes {}; foreach s $allSurfs {
        *createmark surfs 1 $s
        dict set boxes $s [hm_getboundingbox surfs 1 0 0 0]
    }
    set maxDeviation 0.0; set worstNode 0
    foreach n [dict keys $boundary] {
        set p [hm_getvalue nodes id=$n dataname=coordinates]
        set best 1e300
        dict for {s b} $boxes {
            set bound 0.0
            for {set i 0} {$i<3} {incr i} {
                set x [lindex $p $i]; set lo [lindex $b $i]; set hi [lindex $b [expr {$i+3}]]
                if {$x<$lo} {set bound [expr {$bound+($lo-$x)**2}]} elseif {$x>$hi} {set bound [expr {$bound+($x-$hi)**2}]}
            }
            if {$bound>$best} {continue}
            set q [hm_getsurfacenormalatcoordinate $s {*}$p]; set d 0.0
            for {set i 0} {$i<3} {incr i} {set d [expr {$d+([lindex $p $i]-[lindex $q $i])**2}]}
            if {$d<$best} {set best $d}
        }
        set deviation [expr {sqrt($best)}]
        if {$deviation>$maxDeviation} {set maxDeviation $deviation; set worstNode $n}
    }
    *createmark elems 1 {*}$ids
    set volume [lindex [hm_getmass elems 1] 1]
    set cadVolume [hm_getvolumeofsolid solids [dict get $plan solid]]
    set ratio [expr {$volume/$cadVolume}]
    puts "SMM_CHECK types={$counts} boundaryNodes=[dict size $boundary] internalFaces=$internal maxCADDeviation=$maxDeviation worstNode=$worstNode volumeRatio=$ratio"
    if {$maxDeviation>0.005} {error "体网格外边界节点偏离 CAD，最大 $maxDeviation（节点 $worstNode），阈值 0.005。"}
    if {abs($ratio-1)>0.02} {error "体网格/CAD 体积比 $ratio，未通过 2% 完整性检查。"}
    set qualityPassed [expr {$qualityFailures==0}]
    if {$qualityFailures && ![dict exists $plan manualVolume]} {error "新增体单元存在 $qualityFailures 个 Jacobian < $jacobian。"}
    return [dict create elementTypes $counts maxCADDeviation $maxDeviation volumeRatio $ratio internalFaces $internal qualityPassed $qualityPassed badJacobianCount $qualityFailures]
}
proc ::SolidMixedMesh::ClosestOnFaces {faces p {cacheName {}}} {
    # Optional caller-owned cache: discarded at the end of one CAD operation.
    # Never persist across model edits/reloads. Exact list keys; no quantization.
    if {$cacheName eq ""} {set cache {}} else {upvar 1 $cacheName cache}
    set key [list $faces $p]
    if {[dict exists $cache answers $key]} {return [dict get $cache answers $key]}
    set best 1e300; set answer {}; set owner 0
    foreach s $faces {
        if {![dict exists $cache boxes $s]} {
            *createmark surfs 1 $s
            dict set cache boxes $s [hm_getboundingbox surfs 1 0 0 0]
        }
        set b [dict get $cache boxes $s]; set bound 0.0
        # Inflate by CAD numerical guard only (not an acceptance tolerance).
        # HM closest-point output can lie ~0.000178 beyond its native bbox.
        # Keep original traversal and strict comparison for identical tie ownership.
        for {set i 0} {$i<3} {incr i} {
            set x [lindex $p $i]; set lo [expr {[lindex $b $i]-0.005}]; set hi [expr {[lindex $b [expr {$i+3}]]+0.005}]
            if {$x<$lo} {set bound [expr {$bound+($lo-$x)**2}]} elseif {$x>$hi} {set bound [expr {$bound+($x-$hi)**2}]}
        }
        if {$bound>$best} {continue}
        set q [hm_getsurfacenormalatcoordinate $s {*}$p]; set d 0.0
        for {set i 0} {$i<3} {incr i} {set d [expr {$d+([lindex $q $i]-[lindex $p $i])**2}]}
        if {$d<$best} {set best $d; set answer $q; set owner $s}
    }
    set result [list [expr {sqrt($best)}] $answer $owner]
    dict set cache answers $key $result
    return $result
}
# CAD-normal sweep: one immutable source node -> one layer path.  HM2020's
# multi-surface option parser rejects even its documented SourceEntityType=nodes;
# single-face vector projection supplies a seed, then a CAD-normal root solve
# keeps the endpoint ON the chosen ray (native projection alone is not exact).
proc ::SolidMixedMesh::PlanarRayCandidate {p v plane thickness} {
    set value 0.0; set derivative 0.0
    foreach a $p b [dict get $plane point] c [dict get $plane normal] d $v {
        set value [expr {$value+($b-$a)*$c}]
        set derivative [expr {$derivative+$d*$c}]
    }
    if {abs($derivative)<1e-8} {return [dict create valid 0]}
    set t [expr {$value/$derivative}]
    if {$t<0.5*$thickness || $t>3*$thickness} {return [dict create valid 0]}
    set ray {}; foreach a $p b $v {lappend ray [expr {$a+$t*$b}]}
    return [dict create valid 1 t $t ray $ray]
}
proc ::SolidMixedMesh::VerifiedHorizontalPlanes {faces cacheName} {
    upvar 1 $cacheName cadCache
    set planes {}
    foreach face $faces {
        if {![dict exists $cadCache boxes $face]} {
            *createmark surfs 1 $face
            dict set cadCache boxes $face [hm_getboundingbox surfs 1 0 0 0]
        }
        set b [dict get $cadCache boxes $face]
        if {abs([lindex $b 5]-[lindex $b 2])>=1e-6} {continue}
        set z [expr {([lindex $b 2]+[lindex $b 5])/2.0}]
        set valid 1; set reference {}
        # Bounding-box flatness must agree with native CAD at multiple probes.
        foreach fractions {{.5 .5} {.1 .1} {.9 .1} {.1 .9} {.9 .9}} {
            lassign $fractions fx fy
            set x [expr {[lindex $b 0]+$fx*([lindex $b 3]-[lindex $b 0])}]
            set y [expr {[lindex $b 1]+$fy*([lindex $b 4]-[lindex $b 1])}]
            if {[catch {hm_getsurfacenormalatcoordinate $face $x $y $z} q] || [llength $q]!=6} {set valid 0; break}
            if {abs([lindex $q 2]-$z)>1e-7 || abs([lindex $q 5])<.9999999999} {set valid 0; break}
            if {$reference eq ""} {set reference $q} elseif {[lindex $q 5]*[lindex $reference 5]<.99999} {set valid 0; break}
        }
        if {$valid} {dict set planes $face [dict create point [lrange $reference 0 2] normal [lrange $reference 3 5]]}
    }
    return $planes
}
proc ::SolidMixedMesh::CadSweepTargets {plan coords thickness {cacheName {}}} {
    if {$cacheName eq ""} {set cadCache {}} else {upvar 1 $cacheName cadCache}
    set owners {}; set neighbors {}; set edges {}
    foreach e [dict get $plan shells] {
        set ns [hm_getvalue elems id=$e dataname=nodes]; set center {0 0 0}
        foreach n $ns {for {set i 0} {$i<3} {incr i} {lset center $i [expr {[lindex $center $i]+[lindex [dict get $coords $n] $i]/double([llength $ns])}]}}
        lassign [ClosestOnFaces [dict get $plan source] $center cadCache] d q face
        foreach n $ns {dict set owners $n $face 1}
        for {set i 0} {$i<[llength $ns]} {incr i} {
            set a [lindex $ns $i]; set b [lindex $ns [expr {($i+1)%[llength $ns]}]]
            dict set neighbors $a $b 1; dict set neighbors $b $a 1
            dict incr edges [lsort -integer [list $a $b]]
        }
    }
    set boundary {}; dict for {edge count} $edges {if {$count==1} {foreach n $edge {dict set boundary $n 1}}}
    set directions {}
    dict for {n p} $coords {
        set v {0 0 0}
        foreach face [dict keys [dict get $owners $n]] {
            set normal [lrange [hm_getsurfacenormalatcoordinate $face {*}$p] 3 5]
            for {set i 0} {$i<3} {incr i} {lset v $i [expr {[lindex $v $i]-[lindex $normal $i]}]}
        }
        set mag 0; foreach a $v {set mag [expr {$mag+$a*$a}]}; set mag [expr {sqrt($mag)}]
        if {$mag<1e-8} {error "源节点 $n 的 CAD 内法向不唯一。"}
        set unit {}; foreach a $v {lappend unit [expr {$a/$mag}]}; dict set directions $n $unit
    }
    # CAD face splits at tight fillets are not sharp-feature constraints.  A
    # regularized interior field prevents the focal collision of normal rays;
    # free-edge nodes stay fixed, and each endpoint must satisfy its side CAD.
    set smoothingPasses [expr {[dict get $plan params side] eq "BACK" ? 5 : 4}]
    for {set iteration 0} {$iteration<$smoothingPasses} {incr iteration} {
        set next $directions
        dict for {n v} $directions {
            if {[dict exists $boundary $n]} {continue}
            set count [dict size [dict get $neighbors $n]]; set out {}
            for {set i 0} {$i<3} {incr i} {
                set x [expr {0.5*[lindex $v $i]}]
                foreach j [dict keys [dict get $neighbors $n]] {set x [expr {$x+0.5*[lindex [dict get $directions $j] $i]/$count}]}
                lappend out $x
            }
            set mag 0; foreach a $out {set mag [expr {$mag+$a*$a}]}; set mag [expr {sqrt($mag)}]
            if {$mag<1e-8} {error "源节点 $n 的平滑法向退化。"}
            set unit {}; foreach a $out {lappend unit [expr {$a/$mag}]}; dict set next $n $unit
        }
        set directions $next
    }
    # Qualify plane groups without changing the regularized ray field.
    set sourcePlanes [VerifiedHorizontalPlanes [dict get $plan source] cadCache]
    set destPlanes [VerifiedHorizontalPlanes [dict get $plan dest] cadCache]
    set featureNodes $boundary; set lines {}
    foreach s [dict get $plan source] {foreach loop [hm_getsurfaceedges $s] {lappend lines {*}$loop}}
    if {[llength $lines]} {
        foreach n [hm_getgeometrynodes [concat lines [lsort -integer -unique $lines]]] {dict set featureNodes $n 1}
    }
    set choices {}; set groups {}; set fastTargets {}; set planeRejected 0
    dict for {n p} $coords {
        set v [dict get $directions $n]
        if {[dict get $plan params side] eq "BACK"} {
            lassign [ClosestOnFaces [dict get $plan source] $p cadCache] sd sq sf
            if {abs([lindex $sq 5])>0.999999} {set v {}; foreach a [lrange $sq 3 5] {lappend v [expr {-$a}]}}
        }
        dict set directions $n $v
        set predicted {}; foreach a $p b $v {lappend predicted [expr {$a+$thickness*$b}]}
        lassign [ClosestOnFaces [dict get $plan dest] $predicted cadCache] d q face
        dict set choices $n $face
        if {[dict exists $featureNodes $n] || [dict size [dict get $owners $n]]!=1 || ![dict exists $destPlanes $face]} {continue}
        set sf [lindex [dict keys [dict get $owners $n]] 0]
        if {![dict exists $sourcePlanes $sf] || abs([lindex $p 2]-[lindex [dict get $sourcePlanes $sf point] 2])>1e-7} {continue}
        dict lappend groups [list $sf $face] $n
    }
    dict for {pair nodes} $groups {
        lassign $pair sf face
        set plane [dict get $destPlanes $face]
        foreach n $nodes {
            set candidate [PlanarRayCandidate [dict get $coords $n] [dict get $directions $n] $plane $thickness]
            if {![dict get $candidate valid]} {incr planeRejected; continue}
            set ray [dict get $candidate ray]
            # Every endpoint must independently lie on the native trimmed CAD.
            if {[catch {hm_getsurfacenormalatcoordinate $face {*}$ray} q] || [llength $q]!=6} {incr planeRejected; continue}
            set error2 0.0; foreach a $ray b [lrange $q 0 2] {set error2 [expr {$error2+($a-$b)**2}]}
            if {$error2>=1e-14 || abs([lindex $q 5])<.9999999999} {incr planeRejected; continue}
            dict set candidate residual [expr {sqrt($error2)}]
            dict set fastTargets $n $candidate
        }
    }
    set before [AllIds nodes]; set scratch 0
    set code [catch {
        *createnode 0 0 0 0 0 0
        set added [Difference [AllIds nodes] $before]
        if {[llength $added]!=1} {error {CAD 射线临时节点创建失败。}}
        set scratch [lindex $added 0]; set targets {}; set maxResidual 0; set maxSide 0
        dict for {n p} $coords {
            set v [dict get $directions $n]
            set face [dict get $choices $n]
            if {[dict exists $fastTargets $n]} {
                set ray [dict get $fastTargets $n ray]
                set t [dict get $fastTargets $n t]
                set error2 [expr {[dict get $fastTargets $n residual]**2}]
            } else {
            *nodemodify $scratch {*}$p; *createmark nodes 1 $scratch
            *createvector 1 {*}$v
            *markprojecttosurface nodes 1 1 $face
            set seed [hm_getvalue nodes id=$scratch dataname=coordinates]
            set t 0; foreach a $p b $seed c $v {set t [expr {$t+($b-$a)*$c}]}
            for {set it 0} {$it<25} {incr it} {
                set ray {}; foreach a $p c $v {lappend ray [expr {$a+$t*$c}]}
                set q [hm_getsurfacenormalatcoordinate $face {*}$ray]
                set value 0; set derivative 0; set error2 0
                foreach a $ray b [lrange $q 0 2] c [lrange $q 3 5] d $v {
                    set value [expr {$value+($a-$b)*$c}]; set derivative [expr {$derivative+$d*$c}]
                    set error2 [expr {$error2+($a-$b)**2}]
                }
                if {$error2<1e-14 || abs($derivative)<1e-8} {break}
                set t [expr {$t-$value/$derivative}]
            }
            }
            set residual [expr {sqrt($error2)}]
            # CAD trim noise on this model reaches .000579.  This numerical
            # root tolerance (.001) is stricter than the unchanged .005 gate.
            if {$residual>0.001 || $t<0.5*$thickness || $t>3*$thickness} {error "源节点 $n 的 CAD 射线未通过：目标面 $face，残差 $residual，路径长 $t。"}
            if {$residual>$maxResidual} {set maxResidual $residual}
            if {[dict exists $boundary $n]} {
                lassign [ClosestOnFaces [dict get $plan along] $ray cadCache] sideDeviation sidePoint sideFace
                if {$sideDeviation>0.005} {error "边界源节点 $n 的射线目标离侧面 $sideFace 偏差 $sideDeviation。"}
                if {$sideDeviation>$maxSide} {set maxSide $sideDeviation}
            }
            dict set targets $n $ray
        }
    } result options]
    # Scope cleanup to the scratch ID; never clear pre-existing temp nodes.
    set added [Difference [AllIds nodes] $before]
    *clearmark nodes 1; *clearmark nodes 2
    if {[llength $added]} {*createmark nodes 1 {*}$added; *nodemarkcleartempmark 1}
    if {[llength [Difference [AllIds nodes] $before]]} {error {CAD 射线临时节点清理未完成。}}
    if {$code} {return -options $options $result}
    puts "SMM_PLANAR_BATCH sourcePlanes=[dict size $sourcePlanes] destPlanes=[dict size $destPlanes] groups=[dict size $groups] hits=[dict size $fastTargets] rejected=$planeRejected fallback=[expr {[dict size $targets]-[dict size $fastTargets]}]"
    puts "SMM_CAD_SWEEP paths=[dict size $targets] freeEdgeNodes=[dict size $boundary] rootResidual=$maxResidual sideResidual=$maxSide"
    return $targets
}
proc ::SolidMixedMesh::ActualThickness {plan} {
    if {![dict exists $plan actualThickness]} {error {工作 plan 未缓存 basic 料厚，请重新建立工作阶段。}}
    set thickness [dict get $plan actualThickness]
    puts "SMM_THICKNESS $thickness solid=[dict get $plan solid] mode=basic cached=1"
    return $thickness
}
proc ::SolidMixedMesh::RollbackVolume {before nodesBefore} {
    set added [Difference [AllIds elems] $before]
    if {[llength $added]} {*createmark elems 1 {*}$added;*deletemark elems 1}
    set nodes [Difference [AllIds nodes] $nodesBefore]
    *clearmark nodes 1;*clearmark nodes 2
    *clearlist nodes 1;*clearlist nodes 2
    *clearmark elems 1;*clearmark elems 2
    *clearlist elems 1;*clearlist elems 2
    if {[llength $nodes]} {
        foreach n $nodes {*nodeaddtempmark $n}
        *createmark nodes 1 {*}$nodes;*nodemarkcleartempmark 1
    }
    if {[llength [Difference [AllIds elems] $before]] || [llength [Difference [AllIds nodes] $nodesBefore]]} {error {新增体网格回滚未完成。}}
}
proc ::SolidMixedMesh::RestoreSourceShells {snapshot} {
    dict for {e data} $snapshot {
        if {[hm_entityinfo exist elems $e]} {
            if {[hm_getvalue elems id=$e dataname=config] != [dict get $data config]} {error "源面 ID $e 被原生命令复用；禁止覆盖。"}
            continue
        }
        *currentcollector components [dict get $data owner]
        *createlist nodes 1 {*}[dict get $data nodes]
        *createelement [dict get $data config] [dict get $data type] 1 0
        set created [hm_latestentityid elems]
        *createmark elems 1 $created
        *renumber elems 1 $e 1 0 0
        if {[hm_getvalue elems id=$e dataname=nodes] ne [dict get $data nodes]} {error {原生命令消耗源面后的精确恢复失败。}}
    }
}
proc ::SolidMixedMesh::LocalPlaneClosest {faces p cacheName} {
    upvar 1 $cacheName cache
    set best 1e300;set answer {};set owner 0
    foreach s $faces {
        if {![dict exists $cache boxes $s]} {*createmark surfs 1 $s;dict set cache boxes $s [hm_getboundingbox surfs 1 0 0 0]}
        set box [dict get $cache boxes $s];set bound 0
        foreach i {0 1 2} {set x [lindex $p $i];set lo [expr {[lindex $box $i]-.005}];set hi [expr {[lindex $box [expr {$i+3}]]+.005}];if {$x<$lo} {set bound [expr {$bound+($lo-$x)**2}]} elseif {$x>$hi} {set bound [expr {$bound+($x-$hi)**2}]}}
        if {$bound>$best} {continue}
        set q [hm_getsurfacenormalatcoordinate $s {*}$p];set d2 0
        foreach x $p y [lrange $q 0 2] {set d2 [expr {$d2+($x-$y)**2}]}
        if {$d2<$best} {set best $d2;set answer $q;set owner $s}
    }
    return [list [expr {sqrt($best)}] $answer $owner]
}
# Local plane-intersection correction of native offset nodes. No CAD rays.
proc ::SolidMixedMesh::RepairNativePlaneTargets {plan bodyBySource sourceCoords sourceConnectivity outward thickness} {
    set cadCache {};set nodeMap {};set incidents {};set constraints {};set owners {};set qualified 0
    # This repair is for the BACK planar upper cap only, not every horizontal
    # ledge in a stepped solid. FRONT keeps the native baseline unchanged.
    if {[dict get $plan params side] ne "BACK"} {return [dict create qualifiedFaces 0 moved 0]}
    set repairSide [dict get $plan params side]
    *createmark surfs 1 {*}[dict get $plan dest]
    set targetZ [lindex [hm_getboundingbox surfs 1 0 0 0] [expr {$repairSide eq "BACK" ? 5 : 2}]]
    dict for {e v} $bodyBySource {
        set ns [hm_getvalue elems id=$v dataname=nodes];set half [expr {[llength $ns]/2}]
        for {set j 0} {$j<$half} {incr j} {
            set a [lindex $ns $j];set b [lindex $ns [expr {$j+$half}]]
            if {[dict exists $nodeMap $a] && [dict get $nodeMap $a]!=$b} {error "Native offset shared-node mismatch $a"}
            dict set nodeMap $a $b;dict lappend incidents $a $e
        }
        set src [dict get $sourceConnectivity $e];set center {0 0 0}
        foreach a $src {foreach i {0 1 2} {lset center $i [expr {[lindex $center $i]+[lindex [dict get $sourceCoords $a] $i]/double([llength $src])}]}}
        lassign [LocalPlaneClosest [dict get $plan source] $center cadCache] sd sq sf
        set normal [lrange $sq 3 5];set valid [expr {$sd<.001 && abs([lindex $normal 2])>.99999999}]
        foreach a $src {
            set p [dict get $sourceCoords $a];set q [hm_getsurfacenormalatcoordinate $sf {*}$p];set d 0;set dot 0
            foreach x $p y [lrange $sq 0 2] z $normal {set d [expr {$d+($x-$y)*$z}]}
            foreach x $normal y [lrange $q 3 5] {set dot [expr {$dot+$x*$y}]}
            if {abs($d)>1e-6 || $dot<.99999999} {set valid 0}
        }
        if {!$valid} {continue}
        set predicted {};foreach x $center y $normal {lappend predicted [expr {$x-$thickness*$y}]}
        lassign [LocalPlaneClosest [dict get $plan dest] $predicted cadCache] td tq tf
        set tn [lrange $tq 3 5];set dot 0;foreach x $normal y $tn {set dot [expr {$dot+$x*$y}]}
        if {$td>.01 || abs($dot)<.99999999 || abs([lindex $tq 2]-$targetZ)>1e-6} {continue}
        set plane 0;foreach x [lrange $tq 0 2] y $tn {set plane [expr {$plane+$x*$y}]}
        # Confirm CAD target is planar over this source footprint, not a tangent plane.
        foreach a $src {
            set p {};foreach x [dict get $sourceCoords $a] y $normal {lappend p [expr {$x-$thickness*$y}]}
            set q [hm_getsurfacenormalatcoordinate $tf {*}$p];set dot 0;set d 0
            foreach x [lrange $q 0 2] y $tn {set d [expr {$d+$x*$y}]}
            foreach x [lrange $q 3 5] y $tn {set dot [expr {$dot+$x*$y}]}
            if {abs($d-$plane)>1e-6 || $dot<.99999999} {set valid 0}
        }
        if {!$valid} {continue}
        incr qualified
        foreach a $src {dict lappend constraints $a [list $tn $plane $tf];dict lappend owners $a $e}
    }
    set targets {};set changed 0;set maxMove 0;set maxResidual 0
    dict for {a rows} $constraints {
        set b [dict get $nodeMap $a];set original [hm_getvalue nodes id=$b dataname=coordinates];set p $original
        # Single-plane horizontal interiors retain source XY. At shared nonplanar
        # seams retain the native tangential seed; intersect ALL planar constraints.
        if {[llength [dict get $incidents $a]]==[llength [dict get $owners $a]] && abs([lindex [lindex [lindex $rows 0] 0] 2])>.99999999} {lset p 0 [lindex [dict get $sourceCoords $a] 0];lset p 1 [lindex [dict get $sourceCoords $a] 1]}
        set basis {};set values {}
        foreach row $rows {
            lassign $row n h tf;set r $n;set value $h
            foreach u $basis k $values {
                set dot 0;foreach x $r y $u {set dot [expr {$dot+$x*$y}]}
                foreach i {0 1 2} {lset r $i [expr {[lindex $r $i]-$dot*[lindex $u $i]}]}
                set value [expr {$value-$dot*$k}]
            }
            set mag 0;foreach x $r {set mag [expr {$mag+$x*$x}]};set mag [expr {sqrt($mag)}]
            if {$mag<1e-8} {if {abs($value)>1e-6} {error "Incompatible shared CAD planes sourceNode=$a"};continue}
            set u {};foreach x $r {lappend u [expr {$x/$mag}]};lappend basis $u;lappend values [expr {$value/$mag}]
        }
        foreach u $basis k $values {
            set dot 0;foreach x $p y $u {set dot [expr {$dot+$x*$y}]}
            foreach i {0 1 2} {lset p $i [expr {[lindex $p $i]+($k-$dot)*[lindex $u $i]}]}
        }
        # A source boundary may correspond to an inward-shifted trimmed target
        # boundary. Use closest point ONLY on its already paired planar face;
        # never select an arbitrary nearby CAD plane. Recheck all shared planes.
        foreach row $rows {
            lassign $row n h tf;set q [hm_getsurfacenormalatcoordinate $tf {*}$p];set d2 0
            foreach x $p y [lrange $q 0 2] {set d2 [expr {$d2+($x-$y)**2}]}
            if {$d2>1e-12} {set candidate [lrange $q 0 2];set compatible 1
                foreach other $rows {lassign $other on oh of;set value 0;foreach x $candidate y $on {set value [expr {$value+$x*$y}]};if {abs($value-$oh)>1e-6} {set compatible 0}}
                if {$compatible} {set p $candidate}
            }
        }
        foreach row $rows {
            lassign $row n h tf;set q [hm_getsurfacenormalatcoordinate $tf {*}$p];set d2 0
            foreach x $p y [lrange $q 0 2] {set d2 [expr {$d2+($x-$y)**2}]}
            set d [expr {sqrt($d2)}];set maxResidual [expr {max($maxResidual,$d)}]
            if {$d>.001} {error "Local target outside trimmed CAD node=$a face=$tf residual=$d"}
        }
        set d2 0;foreach x $p y $original {set d2 [expr {$d2+($x-$y)**2}]};set d [expr {sqrt($d2)}]
        if {$d>3*$thickness} {error "Excessive local target movement node=$a distance=$d"}
        if {$d>1e-9} {dict set targets $b $p;incr changed;set maxMove [expr {max($maxMove,$d)}]}
    }
    # Preflight complete correspondence and trimmed constraints before any mutation.
    dict for {b p} $targets {*nodemodify $b {*}$p}
    puts "SMM_LOCAL_PLANES qualifiedFaces=$qualified constrainedNodes=[dict size $constraints] moved=$changed maxMove=$maxMove trimmedResidual=$maxResidual"
    return [dict create qualifiedFaces $qualified constrainedNodes [dict size $constraints] moved $changed maxMove $maxMove trimmedResidual $maxResidual]
}

proc ::SolidMixedMesh::MakeVolume {plan} {
    if {[dict exists $plan volumeElements] && [llength [dict get $plan volumeElements]]} {error {不能重复偏置。}}
    set before [AllIds elems];set nodesBefore [AllIds nodes]
    set ids [dict get $plan shells];set layers 1
    if {[llength [Difference $ids $before]]} {error {源面单元已不存在。}}
    set flipped {}; set sourceCoords {}; set sourceConnectivity {}; set outward {};set sourceSnapshot {}
    foreach e $ids {
        set ns [hm_getvalue elems id=$e dataname=nodes]
        dict set sourceSnapshot $e [dict create nodes $ns config [hm_getvalue elems id=$e dataname=config] type [hm_getvalue elems id=$e dataname=type] owner [hm_getvalue comps id=[hm_getvalue elems id=$e dataname=collector] dataname=name]]
        dict set sourceConnectivity $e $ns
        foreach n $ns {dict set sourceCoords $n [hm_getvalue nodes id=$n dataname=coordinates]}
    }
    set code [catch {
        # Only orient source shells to their outward CAD normal; no paths/projection/reconstruction.
        if {[dict exists $plan source]} {
            set faceByElement {}
            foreach s [dict get $plan source] {
                *createmark elems 1 "by surface" $s
                foreach e [hm_getmark elems 1] {dict set faceByElement $e $s}
            }
            foreach e $ids {
                set ns [dict get $sourceConnectivity $e]; set center {0 0 0}
                foreach n $ns {foreach i {0 1 2} {lset center $i [expr {[lindex $center $i]+[lindex [dict get $sourceCoords $n] $i]/double([llength $ns])}]}}
                if {[dict exists $faceByElement $e]} {
                    set q [hm_getsurfacenormalatcoordinate [dict get $faceByElement $e] {*}$center]
                } else {
                    set best 1e300; set q {}
                    foreach s [dict get $plan source] {
                        set candidate [hm_getsurfacenormalatcoordinate $s {*}$center]; set d2 0
                        foreach a $center b [lrange $candidate 0 2] {set d2 [expr {$d2+($a-$b)**2}]}
                        if {$d2<$best} {set best $d2;set q $candidate}
                    }
                }
                set normal [lrange $q 3 5];dict set outward $e $normal
                set dot 0;foreach a [hm_getelementnormal $e vertex 1] b $normal {set dot [expr {$dot+$a*$b}]}
                if {abs($dot)<1e-8} {error "源面 $e 法向与 CAD 外法向不明确；禁止猜测方向。"}
                if {$dot<0} {*element2Dshiftnodes $e 2 0 0 0 0;lappend flipped $e}
            }
        }
        set thickness [ActualThickness $plan]
        puts "SMM_BODY_DIRECTION side=[dict get $plan params side] negativeOutward=1 flipped=[llength $flipped] thickness=$thickness thicknessSource=nativeBasic"
        *currentcollector components [dict get $plan component]
        *createmark elems 1 {*}$ids
        puts "SMM_BODY_COMMAND *elemoffset 1 1 0 0 -0 0 0 $thickness 0 1 0"
        *elemoffset 1 1 0 0 -0 0 0 $thickness 0 1 0
        set volume [Difference [AllIds elems] $before]
        set localMap {};set sourceSignatures {}
        dict for {e ns} $sourceConnectivity {dict set sourceSignatures [lsort -integer $ns] $e}
        foreach v $volume {
            set ns [hm_getvalue elems id=$v dataname=nodes];set half [expr {[llength $ns]/2}]
            set sig [lsort -integer [lrange $ns 0 [expr {$half-1}]]]
            if {![dict exists $sourceSignatures $sig]} {error {Native source cap correspondence lost before local correction}}
            dict set localMap [dict get $sourceSignatures $sig] $v
        }
        dict set plan localPlaneAcceptance [RepairNativePlaneTargets $plan $localMap $sourceCoords $sourceConnectivity $outward $thickness]
        CheckVolumeDegeneracy $volume
        if {![llength $volume]} {error {原生命令未生成体单元；未修改 literal 参数。}}
        *createmark elems 1 {*}$volume
        set invalid [hm_getelemcheckelems 1 3 jacobian below 0.000001]
        set bodyBySource {}; set sourceBySignature {};set inwardMin 1e300;set pathMin 1e300;set pathMax 0
        dict for {e ns} $sourceConnectivity {dict set sourceBySignature [lsort -integer $ns] $e}
        foreach v $volume {
            set ns [hm_getvalue elems id=$v dataname=nodes];set half [expr {[llength $ns]/2}]
            set cap [lrange $ns 0 [expr {$half-1}]];set sig [lsort -integer $cap]
            if {![dict exists $sourceBySignature $sig]} {error {原生本体源节点层对应丢失。}}
            set source [dict get $sourceBySignature $sig];dict set bodyBySource $source $v
            for {set j 0} {$j<$half} {incr j} {
                set a [hm_getvalue nodes id=[lindex $ns $j] dataname=coordinates]
                set b [hm_getvalue nodes id=[lindex $ns [expr {$j+$half}]] dataname=coordinates]
                set d2 0;foreach x $a y $b {set d2 [expr {$d2+($y-$x)**2}]}
                set d [expr {sqrt($d2)}];set pathMin [expr {min($pathMin,$d)}];set pathMax [expr {max($pathMax,$d)}]
            }
            if {[dict exists $outward $source]} {
                set dot 0
                foreach i {0 1 2} {
                    set delta 0
                    for {set j 0} {$j<$half} {incr j} {
                        set a [hm_getvalue nodes id=[lindex $ns $j] dataname=coordinates]
                        set b [hm_getvalue nodes id=[lindex $ns [expr {$j+$half}]] dataname=coordinates]
                        set delta [expr {$delta+([lindex $b $i]-[lindex $a $i])/$half}]
                    }
                    set dot [expr {$dot+$delta*[lindex [dict get $outward $source] $i]}]
                }
                set inwardMin [expr {min($inwardMin,-$dot)}]
                if {$dot>=-1e-6} {error "本体 $v 未沿源面外法向的反向进入实体。"}
            }
        }
        puts "SMM_BODY_INWARD checked=[dict size $outward] minInward=$inwardMin pathMin=$pathMin pathMax=$pathMax thickness=$thickness"
        if {[llength $invalid]} {error "原生偏置产生 [llength $invalid] 个翻转或近零 Jacobian 单元；禁止接受。"}
        dict for {n xyz} $sourceCoords {if {[hm_getvalue nodes id=$n dataname=coordinates] ne $xyz} {error {原生命令移动了源节点。}}}
        dict set plan bodyBySource $bodyBySource
        dict set plan volumeElements $volume
        dict set plan acceptance [ValidateVolume $plan $volume]
        foreach e $flipped {if {[hm_entityinfo exist elems $e]} {*element2Dshiftnodes $e 2 0 0 0 0}}
        set flipped {}
        RestoreSourceShells $sourceSnapshot
    } result options]
    if {$code} {
        set rollback [catch {
            RollbackVolume $before $nodesBefore
            foreach e $flipped {if {[hm_entityinfo exist elems $e]} {*element2Dshiftnodes $e 2 0 0 0 0}}
            RestoreSourceShells $sourceSnapshot
        } rollbackError]
        if {$rollback} {append result "；回滚失败：$rollbackError"}
        return -options $options $result
    }
    return $plan
}
# Retired implementation is not executed or callable by generation.
proc ::SolidMixedMesh::RetiredCadVolume {plan} {
    error {CAD 路径/重建已停用。}
    set code [catch {
        set thickness [ActualThickness $plan]
        foreach e $ids {
            set ns [hm_getvalue elems id=$e dataname=nodes];set p {0 0 0}
            foreach n $ns {
                set q [hm_getvalue nodes id=$n dataname=coordinates];dict set coords $n $q
                for {set i 0} {$i<3} {incr i} {lset p $i [expr {[lindex $p $i]+[lindex $q $i]/double([llength $ns])}]}
            }
            lassign [ClosestOnFaces [dict get $plan source] $p cadCache] d q owner
            set dot 0;foreach a [hm_getelementnormal $e vertex 1] b [lrange $q 3 5] {set dot [expr {$dot+$a*$b}]}
            if {$dot<0} {*element2Dshiftnodes $e 2 0 0 0 0;lappend flipped $e}
        }
        set targets [CadSweepTargets $plan $coords $thickness cadCache]
        *currentcollector components [dict get $plan component]
        set layerNodes {}
        dict for {source p} $coords {
            for {set layer 1} {$layer<=$layers} {incr layer} {
                set xyz {};foreach a $p b [dict get $targets $source] {lappend xyz [expr {$a+($b-$a)*$layer/double($layers)}]}
                *createnode {*}$xyz 0 0 0
                dict set layerNodes $source $layer [hm_latestentityid nodes]
            }
        }
        set volume {}
        foreach e $ids {
            set base [hm_getvalue elems id=$e dataname=nodes];set lower $base
            for {set layer 1} {$layer<=$layers} {incr layer} {
                set upper {};foreach n $base {lappend upper [dict get $layerNodes $n $layer]}
                set ns [concat $lower $upper]
                *createlist nodes 1 {*}$ns
                set config [expr {200+2*[llength $base]}]
                *createelement $config 1 1 0
                set created [hm_latestentityid elems]
                lappend volume $created
                set actual [hm_getvalue elems id=$created dataname=nodes]
                set half [llength $base];set correspondence {}
                for {set i 0} {$i<$half} {incr i} {dict set correspondence [lindex $lower $i] [lindex $upper $i]}
                set pairOk [expr {[hm_getvalue elems id=$created dataname=config]==$config && [hm_getvalue elems id=$created dataname=collector]==[dict get $plan componentId] && [lsort -integer $actual] eq [lsort -integer $ns]}]
                set nativeCap [lreverse $lower]
                set start [lsearch -exact $nativeCap [lindex $actual 0]]
                for {set i 0} {$i<$half && $pairOk} {incr i} {
                    set a [lindex $actual $i];set b [lindex $actual [expr {$i+$half}]]
                    if {$a ne [lindex $nativeCap [expr {($start+$i)%$half}]] || ![dict exists $correspondence $a] || [dict get $correspondence $a]!=$b} {set pairOk 0}
                }
                if {!$pairOk} {error {固定连接创建结果改变了源节点层间对应。}}
                set lower $upper
            }
        }
        if {[llength $volume]!=[llength $ids]*$layers} {error {固定连接扫掠体数量错误。}}
        CheckVolumeDegeneracy $volume
        *createmark elems 1 {*}$volume
        set invalid [hm_getelemcheckelems 1 3 jacobian below 0.000001]
        if {[llength $invalid]} {error "直接偏置产生 [llength $invalid] 个翻转或近零 Jacobian 单元，需局部扫掠。"}
        dict set plan volumeElements $volume
        dict set plan actualThickness $thickness
        dict set plan extrusionTopologyPreserved 1
        dict set plan acceptance [ValidateVolume $plan $volume]
        foreach e $flipped {*element2Dshiftnodes $e 2 0 0 0 0}
        set flipped {}
    } result options]
    if {$code} {
        set rollback [catch {RollbackVolume $before $nodesBefore} rollbackError]
        foreach e $flipped {catch {*element2Dshiftnodes $e 2 0 0 0 0}}
        if {$rollback} {append result "；回滚失败：$rollbackError"}
        return -options $options $result
    }
    return $plan
}
proc ::SolidMixedMesh::AdoptSourceMesh {plan} {
    set ids {}; set counts {}; set missing {}
    foreach s [dict get $plan source] {
        *createmark elems 1 "by surface" $s
        set shells {}
        foreach e [hm_getmark elems 1] {
            set config [hm_getvalue elems id=$e dataname=config]
            if {$config in {103 104}} {lappend shells $e}
        }
        if {![llength $shells]} {lappend missing $s}
        lappend ids {*}$shells
    }
    if {[llength $missing]} {error "已有源面网格覆盖不完整，缺少 Surface：[join $missing {, }]。"}
    set ids [lsort -integer -unique $ids]
    foreach e $ids {dict incr counts [hm_getvalue elems id=$e dataname=config]}
    dict set plan shells $ids
    dict set plan surfaceTypes $counts
    dict set plan adoptedSource 1
    return $plan
}
proc ::SolidMixedMesh::VolumeFacePatterns {config} {
    if {$config==208} {return {{0 1 2 3} {4 7 6 5} {0 4 5 1} {1 5 6 2} {2 6 7 3} {3 7 4 0}}}
    if {$config==206} {return {{0 2 1} {3 4 5} {0 1 4 3} {1 2 5 4} {2 0 3 5}}}
    error "不支持的本体单元类型 $config。"
}
proc ::SolidMixedMesh::LowestOuterFaces {shells bodyMinZ {side FRONT}} {
    if {$side ni {FRONT BACK}} {error {焊锡面侧必须为 FRONT 或 BACK。}}
    # Native all-points plane selection at the completed owner body's actual bbox.
    # Intersect with ONLY this Find Faces batch; never consume foreign plane shells.
    *createmark elems 1 "on plane" 0 0 $bodyMinZ 0 0 1 0.001 1 0
    set onPlane {}; foreach e [hm_getmark elems 1] {dict set onPlane $e 1}
    set result {}
    foreach e $shells {
        if {[hm_getvalue elems id=$e dataname=config] ni {103 104}} {error {Find Faces 返回非三角/四边形面。}}
        if {![dict exists $onPlane $e]} {continue}
        set points {}; set allOnPlane 1
        set f [hm_getvalue elems id=$e dataname=nodes]
        foreach n $f {
            set p [hm_getvalue nodes id=$n dataname=coordinates]; dict set points $n $p
            # HM2020 may over-select at the tolerance boundary; enforce all nodes,
            # not the former maxZ-minZ span gate (opposite +/-tol is allowed).
            if {abs([lindex $p 2]-$bodyMinZ)>0.001} {set allOnPlane 0}
        }
        if {!$allOnPlane} {continue}
        # Preserve the nonzero XY-area rule, including thin vertical side walls.
        if {abs([lindex [PolygonVector $f $points] 2])<1e-12} {continue}
        lappend result $e
    }
    # Plane membership only supplies seeds. Native feature-angle expansion recovers
    # the complete bottom face, including members outside the seed tolerance band.
    set seeds $result
    if {[llength $seeds]} {
        *createmark elems 1 {*}$seeds
        *appendmark elems 1 "by face"
        set expanded {}; foreach e [hm_getmark elems 1] {dict set expanded $e 1}
        set result {}
        foreach e $shells {
            if {![dict exists $expanded $e]} {continue}
            set normal [hm_getelementnormal $e vertex 1]
            # A smooth fillet can expand around a side wall at a large host feature
            # angle. Reject that ambiguity, never reapply the seed-node Z gate.
            if {abs([lindex $normal 2])<0.999} {error "by face 扩选到非底面 $e，法向=$normal；停止焊锡，禁止卷入侧壁。"}
            lappend result $e
        }
    }
    puts "SMM_BOTTOM side=$side actualBodyPlaneZ=$bodyMinZ tolerance=0.001 seeds=[llength $seeds] selected=[llength $result] method=nativeByFace"
    return $result
}
proc ::SolidMixedMesh::FindSolderFaces {plans} {
    set body {}; set faceOwners {}; set side {}
    dict for {solid plan} $plans {
        set planSide [dict get $plan params side]
        if {$planSide ni {FRONT BACK} || ($side ne "" && $planSide ne $side)} {error {焊锡所有本体计划必须具有一致的 FRONT/BACK 面侧。}}
        set side $planSide
        set ids [dict get $plan volumeElements]
        CheckVolumeDegeneracy $ids
        lappend body {*}$ids
        # Connectivity is used ONLY to attribute native shells to a Solid,
        # never as a replacement for native exterior-face extraction.
        foreach e $ids {
            set ns [hm_getvalue elems id=$e dataname=nodes]
            foreach pattern [VolumeFacePatterns [hm_getvalue elems id=$e dataname=config]] {
                set f {}; foreach i $pattern {lappend f [lindex $ns $i]}
                dict set faceOwners [lsort -integer $f] $solid 1
            }
        }
    }
    set body [lsort -integer -unique $body]
    if {![llength $body] || [llength [Difference $body [AllIds elems]]]} {error {本次本体体网格为空或已不存在。}}
    set before [AllIds elems]
    *createmark elems 1 {*}$body
    *findfaces elems 1
    set added [Difference [AllIds elems] $before]
    if {![llength $added]} {error {原生 Find Faces 未创建本体外表面。}}
    set bySolid {}
    foreach e $added {
        if {[hm_getvalue elems id=$e dataname=config] ni {103 104}} {error {Find Faces 新增了非面单元。}}
        set sig [lsort -integer [hm_getvalue elems id=$e dataname=nodes]]
        if {![dict exists $faceOwners $sig] || [dict size [dict get $faceOwners $sig]]!=1} {error {Find Faces 外表面不属于唯一的本次 Solid。}}
        dict lappend bySolid [lindex [dict keys [dict get $faceOwners $sig]] 0] $e
    }
    set kept {}; set result {}; set ownerBodies {}; set ownerSelected {}
    dict for {solid plan} $plans {dict lappend ownerBodies [dict get $plan component] {*}[dict get $plan volumeElements]}
    set ownerMin {}
    dict for {owner ids} $ownerBodies {
        *createmark elems 1 {*}$ids
        set box [hm_getboundingbox elems 1 0 0 0]
        dict set ownerMin $owner [lindex $box [expr {$side eq "FRONT" ? 2 : 5}]]
        puts "SMM_BODY_BBOX owner={$owner} actualbbox={$box}"
    }
    dict for {solid plan} $plans {
        if {![dict exists $bySolid $solid]} {error "Solid $solid 未提取到外表面。"}
        set owner [dict get $plan component]
        set lowest [LowestOuterFaces [dict get $bySolid $solid] [dict get $ownerMin $owner] $side]
        dict incr ownerSelected $owner [llength $lowest]
        dict set result $solid $lowest; lappend kept {*}$lowest
    }
    dict for {owner count} $ownerSelected {
        if {!$count} {error "组件 $owner 本体 $side actualbbox 极值 Z=[dict get $ownerMin $owner] 没有 .001 容差内的水平外表面；禁止选择其他水平面替代。"}
    }
    set removed [Difference $added $kept]
    if {[llength $removed]} {*createmark elems 1 {*}$removed; *deletemark elems 1}
    puts "SMM_FIND_FACES body=[llength $body] exterior=[llength $added] lowest=[llength $kept] discarded=[llength $removed]"
    return $result
}
# Commit only after all new meshes passed. Native undo retains IDs and solver
# metadata, unlike manual createelement reconstruction. Undo only this deletion.
proc ::SolidMixedMesh::CommitSolderReplacement {ids} {
    if {![llength $ids]} {return}
    if {[hm_ishistorysupported *deletemark]!=1} {error {当前宿主不支持焊锡网格的无损删除事务。}}
    set recording [expr {![catch {hm_getundoactions} actions]}]
    set historyLimit [hm_gethistorylimit];set memoryLimit [lindex [hm_gethistorymemorylimit] 0]
    # A zero/small user history limit must not silently discard rollback data.
    *sethistorylimit -1
    *sethistorymemorylimit -1
    if {!$recording} {*sethistoryrecord 1}
    set label {SMM replace accepted solder mesh}
    set started 0
    set code [catch {
        *startnotehistorystate $label
        set started 1
        *createmark elems 1 {*}$ids
        *deletemark elems 1
        foreach e $ids {if {[hm_entityinfo exist elems $e]} {error {旧焊锡网格未完全删除。}}}
    } msg opts]
    if {$started} {
        set endCode [catch {*endnotehistorystate $label} endMsg]
        if {!$code && $endCode} {set code 1;set msg $endMsg;set opts [dict create -code 1 -level 0]}
    }
    if {$code} {
        set missing 0
        foreach e $ids {if {![hm_entityinfo exist elems $e]} {set missing 1;break}}
        if {$missing} {
            set rollback [catch {
                *undohistorystate 1
                foreach e $ids {if {![hm_entityinfo exist elems $e]} {error {旧焊锡网格原生事务恢复不完整。}}}
            } rollbackMsg]
            if {$rollback} {append msg "；旧焊锡恢复失败：$rollbackMsg"}
        }
    }
    *sethistorylimit $historyLimit
    *sethistorymemorylimit $memoryLimit
    *sethistoryrecord $recording
    if {$code} {return -options $opts $msg}
}
proc ::SolidMixedMesh::BuildSolder {plans params} {
    set side [dict get $params side]
    if {$side ni {FRONT BACK}} {error {焊锡面侧必须为 FRONT 或 BACK。}}
    set direction [expr {$side eq "FRONT" ? -1 : 1}]
    set height [dict get $params solderHeight]
    if {![string is double -strict $height] || [catch {expr {$height>0 && $height<Inf}} valid] || !$valid} {error {焊锡高度必须是有限正数。}}
    set before [AllIds elems]; set nodesBefore [AllIds nodes]; set compsBefore [AllIds comps]
    set groups {}; set existingNames {}; set oldSolder {}; set targetComps {}
    foreach c $compsBefore {dict set existingNames [hm_getvalue comps id=$c dataname=name] $c}
    # Freeze each old target once; aggregate same-owner solids into one replacement.
    dict for {solid plan} $plans {
        if {[dict get $plan params side] ne $side} {error {焊锡参数面侧与本体计划不一致。}}
        set name "[dict get $plan component]-CJ-R-SAC305"
        if {![dict exists $targetComps $name]} {
            set comp 0
            if {[dict exists $existingNames $name]} {
                set comp [dict get $existingNames $name]
                *createmark elems 1 "by comps" $comp
                lappend oldSolder {*}[hm_getmark elems 1]
            }
            dict set targetComps $name $comp
        }
        dict set groups $name $solid {}
    }
    dict for {solid plan} $plans {
        foreach e [dict get $plan volumeElements] {
            if {[lsearch -exact $oldSolder $e]>=0} {error {焊锡目标包含本次本体单元；禁止替换。}}
        }
    }
    set current [hm_info currentcollector component]; set currentName {}
    if {$current} {set currentName [hm_getvalue comps id=$current dataname=name]}
    set protectedOrphans {};set originalTemp {};set used {}
    foreach e $before {foreach n [hm_getvalue elems id=$e dataname=nodes] {dict set used $n 1}}
    foreach n $nodesBefore {
        if {![dict exists $used $n] && ![hm_getvalue nodes id=$n dataname=preserveflag]} {
            lappend protectedOrphans $n
            if {[hm_getvalue nodes id=$n dataname=tempflag]} {lappend originalTemp $n}
        }
    }
    set protectedFaces 0; set protectedName {}
    set code [catch {
        if {[llength $protectedOrphans]} {*createmark nodes 1 {*}$protectedOrphans;*makepreservednodes 1}
        # Find Faces may replace ^faces. Isolate any existing collector by ID.
        if {[dict exists $existingNames ^faces]} {
            set protectedFaces [dict get $existingNames ^faces]
            set protectedName __SMM_faces_saved
            while {[dict exists $existingNames $protectedName]} {append protectedName _}
            *setvalue comps id=$protectedFaces name=$protectedName
        }
        set sourceFaces [FindSolderFaces $plans]
        dict for {solid shells} $sourceFaces {
            dict set groups "[dict get $plans $solid component]-CJ-R-SAC305" $solid $shells
        }
        dict for {name solids} $groups {
            set comp [dict get $targetComps $name]
            if {!$comp} {*createentity comps name=$name;set comp [hm_latestentityid comps]}
            *currentcollector components $name
            set allFaces {}; set signatures {}; set baseCoords {}; set nodeMap {}
            dict for {solid faces} $solids {
                foreach face $faces {
                    set f [hm_getvalue elems id=$face dataname=nodes]
                    set sig [lsort -integer $f]
                    if {[dict exists $signatures $sig]} {error {重复焊锡底面，停止并回滚。}}
                    dict set signatures $sig $solid
                    foreach n $f {dict set baseCoords $n [hm_getvalue nodes id=$n dataname=coordinates]}
                    set normal [hm_getelementnormal $face vertex 1]
                    if {abs([lindex $normal 2])<0.999} {error {焊锡源面法向不能明确沿目标 Z 方向。}}
                    # Normalize ONLY temporary Find Faces shells: FRONT -Z, BACK +Z.
                    if {[lindex $normal 2]*$direction<0} {*element2Dshiftnodes $face 2 0 0 0 0}
                    lappend allFaces $face
                }
            }
            set offsetBefore [AllIds elems]
            *createmark elems 1 {*}$allFaces
            puts "SMM_SOLDER_COMMAND *elemoffset 1 1 0 0 0 0 0 $height 0 0 0 owner={$name}"
            *elemoffset 1 1 0 0 0 0 0 $height 0 0 0
            set volume [Difference [AllIds elems] $offsetBefore]
            if {[llength $volume]!=[llength $allFaces]} {error {原生焊锡偏置没有生成逐面对应的一层体单元。}}
            set bySolid {}; set seen {}; set maxXY 0; set maxZError 0; set maxPathError 0
            foreach e $volume {
                set config [hm_getvalue elems id=$e dataname=config]
                if {$config ni {206 208} || [hm_getvalue elems id=$e dataname=collector]!=$comp} {error {焊锡单元类型或组件归属错误。}}
                set ns [hm_getvalue elems id=$e dataname=nodes];set half [expr {[llength $ns]/2}]
                set sig [lsort -integer [lrange $ns 0 [expr {$half-1}]]]
                if {![dict exists $signatures $sig] || [dict exists $seen $sig]} {error {原生焊锡底层未精确复用本体节点或重复偏置。}}
                dict set seen $sig 1;dict lappend bySolid [dict get $signatures $sig] $e
                for {set i 0} {$i<$half} {incr i} {
                    set a [lindex $ns $i];set b [lindex $ns [expr {$i+$half}]]
                    if {[dict exists $nodeMap $a] && [dict get $nodeMap $a]!=$b} {error {焊锡相邻单元层间共节点丢失。}}
                    dict set nodeMap $a $b
                    set p [dict get $baseCoords $a];set q [hm_getvalue nodes id=$b dataname=coordinates]
                    if {[hm_getvalue nodes id=$a dataname=coordinates] ne $p} {error {原生焊锡偏置移动了本体节点。}}
                    set d2 0;foreach x $p y $q {set d2 [expr {$d2+($y-$x)**2}]}
                    set dz [expr {[lindex $q 2]-[lindex $p 2]}]
                    set xy [expr {hypot([lindex $q 0]-[lindex $p 0],[lindex $q 1]-[lindex $p 1])}]
                    set maxXY [expr {max($maxXY,$xy)}];set maxZError [expr {max($maxZError,abs($dz-$direction*$height))}]
                    set maxPathError [expr {max($maxPathError,abs(sqrt($d2)-$height))}]
                    if {$dz*$direction<=0 || $xy>0.045*$height+1e-8 || abs($dz-$direction*$height)>0.001*$height+1e-8 || abs(sqrt($d2)-$height)>0.001*$height+1e-8} {error {原生焊锡偏置的目标 Z 方向或厚度误差超限；没有平整化源面。}}
                }
            }
            puts "SMM_SOLDER_DISPLACEMENT nativeNormal=1 maxXY=$maxXY maxZError=$maxZError maxPathError=$maxPathError sharedNodes=[dict size $nodeMap]"
            dict for {solid faces} $solids {
                set ids {};if {[dict exists $bySolid $solid]} {set ids [dict get $bySolid $solid]}
                if {![llength $faces]} {
                    dict set plans $solid solderElements {}
                    dict set plans $solid solderComponentId $comp
                    dict set plans $solid solderAcceptance [dict create faceCount 0 height $height badJacobianCount 0 qualityPassed 1]
                    continue
                }
                CheckVolumeDegeneracy $ids
                *createmark elems 1 {*}$ids
                set inverted [hm_getelemcheckelems 1 3 jacobian below 0.000001]
                if {[llength $inverted]} {error {焊锡产生翻转或近零 Jacobian 单元。}}
                set bad [hm_getelemcheckelems 1 3 jacobian below [dict get $params jacobian]]
                if {[llength $bad] && ![dict exists $plans $solid manualVolume]} {error {自动生成焊锡未达到雅可比门槛。}}
                dict set plans $solid solderElements $ids
                dict set plans $solid solderComponentId $comp
                dict set plans $solid solderAcceptance [dict create faceCount [llength $faces] height $height nativeNormal 1 maxXY $maxXY maxZError $maxZError maxPathError $maxPathError badJacobianCount [llength $bad] qualityPassed [expr {![llength $bad]}]]
                puts "SMM_SOLDER solid=$solid comp=$comp name={$name} faces=[llength $faces] height=$height side=$side directionZ=$direction nativeNormal=1 maxXY=$maxXY maxZError=$maxZError badJacobian=[llength $bad]"
            }
        }
        set scaffold {}; dict for {solid shells} $sourceFaces {lappend scaffold {*}$shells}
        set live [AllIds elems]
        set scaffold [Difference $scaffold [Difference $scaffold $live]]
        if {[llength $scaffold]} {*createmark elems 1 {*}$scaffold; *deletemark elems 1}
        foreach c [Difference [AllIds comps] $compsBefore] {
            if {[hm_getvalue comps id=$c dataname=name] eq "^faces"} {
                *createmark comps 1 $c; *deletemark comps 1
            }
        }
        if {$protectedFaces} {*setvalue comps id=$protectedFaces name=^faces}
        CleanupNewUnusedNodes $nodesBefore
        # Last mutation, for all owners together. Failed deletion restores originals
        # natively before the existing rollback removes only newly created entities.
        CommitSolderReplacement $oldSolder
    } msg opts]
    if {$code} {
        set cleanup [catch {
            set added [Difference [AllIds elems] $before]
            if {[llength $added]} {*createmark elems 1 {*}$added; *deletemark elems 1}
            set comps [Difference [AllIds comps] $compsBefore]
            if {[llength $comps]} {*createmark comps 1 {*}$comps; *deletemark comps 1}
            set newNodes [Difference [AllIds nodes] $nodesBefore]
            *clearmark nodes 1; *clearmark nodes 2
            *clearlist nodes 1; *clearlist nodes 2
            *clearmark elems 1; *clearmark elems 2
            *clearlist elems 1; *clearlist elems 2
            *clearmark comps 1; *clearmark comps 2
            if {[llength $newNodes]} {
                foreach n $newNodes {*nodeaddtempmark $n}
                *createmark nodes 1 {*}$newNodes
                *nodemarkcleartempmark 1
            }
            RollbackVolume $before $nodesBefore
            if {[llength $protectedOrphans]} {*createmark nodes 1 {*}$protectedOrphans;*clearpreservednodes 1}
            if {[llength $originalTemp]} {*createmark nodes 1 {*}$originalTemp;*nodemarkaddtempmark 1}
            if {[llength [Difference [AllIds comps] $compsBefore]]} {error {焊锡组件回滚不完整。}}
        } cleanupMsg]
        if {$protectedFaces} {catch {*setvalue comps id=$protectedFaces name=^faces}}
        catch {*currentcollector components $currentName}
        if {$cleanup} {append msg "；焊锡回滚失败：$cleanupMsg"}
        return -options $opts $msg
    }
    if {[llength $protectedOrphans]} {*createmark nodes 1 {*}$protectedOrphans;*clearpreservednodes 1}
    if {[llength $originalTemp]} {*createmark nodes 1 {*}$originalTemp;*nodemarkaddtempmark 1}
    catch {*currentcollector components $currentName}
    return $plans
}
proc ::SolidMixedMesh::CleanupNewUnusedNodes {nodesBefore} {
    set added [Difference [AllIds nodes] $nodesBefore]
    set used {}
    foreach e [AllIds elems] {foreach n [hm_getvalue elems id=$e dataname=nodes] {dict set used $n 1}}
    set unused {}; foreach n $added {if {![dict exists $used $n]} {lappend unused $n}}
    foreach entity {nodes elems} {foreach mark {1 2} {*clearmark $entity $mark; *clearlist $entity $mark}}
    if {[llength $unused]} {
        foreach n $unused {*nodeaddtempmark $n}
        *createmark nodes 1 {*}$unused
        *nodemarkcleartempmark 1
    }
    set remaining [Difference $unused [Difference $unused [AllIds nodes]]]
    if {[llength $remaining]} {error "本次未使用临时节点清理失败：$remaining"}
    puts "SMM_NODE_CLEAN added=[llength $added] removedUnused=[llength $unused] protectedOriginal=[llength $nodesBefore]"
    return [llength $unused]
}
proc ::SolidMixedMesh::Generate {params {stage auto}} {
    variable scriptDir
    variable transactionState
    if {[info exists transactionState] && [dict get $transactionState status] eq "recovery"} {
        return -code error -errorcode {SMM BODY_RECOVERY_REQUIRED} "SMM_BODY_RECOVERY_REQUIRED: snapshot=[dict get $transactionState path]; sealed=[dict get $transactionState guard]; token=[dict get $transactionState token]。恢复并核验模型前禁止继续生成。"
    }
    if {[info exists transactionState] && [dict get $transactionState status] eq "committed-cleanup-pending"} {
        set token [dict get $transactionState token]
        set cleanupCode [catch {::ModelTransaction::Commit $token} commitResult]
        set pending [expr {$cleanupCode || $commitResult eq "0"}]
        if {!$cleanupCode && ![catch {dict get $commitResult cleanupPending} flag]} {set pending $flag}
        set disposition {本体已提交，不会回滚}
        if {[dict exists $transactionState restored]} {set disposition {模型及缓存已恢复，本次生成失败}}
        if {$pending} {
            return -code error -errorcode {SMM BODY_COMMITTED_CLEANUP_PENDING} "SMM_BODY_COMMITTED_CLEANUP_PENDING: $disposition；临时文件清理未完成。snapshot=[dict get $transactionState path]; sealed=[dict get $transactionState guard]; token=$token；再次启动仅重试清理。$commitResult"
        }
        unset transactionState
        return -code error -errorcode {SMM BODY_CLEANUP_COMPLETE} "SMM_BODY_CLEANUP_COMPLETE: 临时文件清理完成；$disposition；未重复生成，也未启动焊锡。请检查现有模型和工作阶段后继续。"
    }
    # Production never falls back to entity-difference cleanup as body rollback.
    foreach command {Begin Rollback Commit} {
        if {![llength [info commands ::ModelTransaction::$command]]} {
            source -encoding utf-8 [file join $scriptDir .. model_transaction.tcl]
            break
        }
    }
    foreach command {Begin Rollback Commit} {
        if {![llength [info commands ::ModelTransaction::$command]]} {error "MODEL_TRANSACTION_REQUIRED: $command"}
    }
    set tempDirectory {}
    foreach key {TEMP TMP} {
        if {[info exists ::env($key)] && $::env($key) ne {}} {set tempDirectory $::env($key); break}
    }
    if {$tempDirectory eq {}} {error {MODEL_TRANSACTION_TEMP_DIRECTORY_REQUIRED}}
    # Restore presence and values, including arrays and task caches created mid-run.
    set savedWork {}
    set stateNames [lsort -unique [concat [info vars ::SolidMixedMesh::work] [info vars ::SolidMixedMesh::*cache*] [info vars ::SolidMixedMesh::*Cache*]]]
    foreach name $stateNames {
        if {[array exists $name]} {dict set savedWork $name [list array [array get $name]]
        } elseif {[info exists $name]} {dict set savedWork $name [list scalar [set $name]]}
    }
    set token [::ModelTransaction::Begin $tempDirectory]
    set recovery [dict create token $token path [file join $tempDirectory $token] guard "[file join $tempDirectory $token].sealed"]
    if {[llength [info commands ::ModelTransaction::Info]] && ![catch {::ModelTransaction::Info $token} tx]} {
        foreach key {path guard} {if {[dict exists $tx $key]} {dict set recovery $key [dict get $tx $key]}}
    }
    set code [catch {
        set nodesBefore [AllIds nodes]
        # Complete the entire body batch and its cleanup BEFORE committing.
        set result [GenerateCore $params $stage 0]
        CleanupNewUnusedNodes $nodesBefore
        set result
    } result options]
    if {$code} {
        set rollbackCode [catch {::ModelTransaction::Rollback $token} rollbackError rollbackOptions]
        foreach name [lsort -unique [concat [info vars ::SolidMixedMesh::work] [info vars ::SolidMixedMesh::*cache*] [info vars ::SolidMixedMesh::*Cache*]]] {unset -nocomplain $name}
        if {$rollbackCode} {
            set transactionState $recovery
            dict set transactionState status recovery
            dict set transactionState savedWork $savedWork
            dict set transactionState rollbackError $rollbackError
            dict append options -errorinfo "\nSMM_BODY_ROLLBACK_FAILED: $rollbackError\nRecovery snapshot=[dict get $recovery path]; sealed=[dict get $recovery guard]; token=$token。模型恢复未核验；工作缓存已隔离，禁止继续生成。\n[dict get $rollbackOptions -errorinfo]"
        } else {
            dict for {name value} $savedWork {
                lassign $value kind data
                if {$kind eq "array"} {array set $name $data} else {set $name $data}
            }
            set pending [expr {$rollbackError eq "0"}]
            if {![catch {dict get $rollbackError cleanupPending} flag]} {set pending $flag}
            if {$pending} {
                set transactionState $recovery
                foreach key {path guard} {if {![catch {dict get $rollbackError $key} value]} {dict set transactionState $key $value}}
                dict set transactionState status committed-cleanup-pending
                dict set transactionState restored 1
                dict append options -errorinfo "\nSMM_ROLLBACK_CLEANUP_PENDING: 模型及缓存已恢复，仅临时文件清理未完成。snapshot=[dict get $transactionState path]; sealed=[dict get $transactionState guard]; token=$token"
            }
        }
        return -options $options $result
    }
    # Commit cleanup cannot turn a successful body into a rollback candidate.
    set commitCode [catch {::ModelTransaction::Commit $token} commitResult commitOptions]
    set pending [expr {$commitCode || $commitResult eq "0"}]
    if {!$commitCode && ![catch {dict get $commitResult cleanupPending} flag]} {set pending $flag}
    if {$pending} {
        set transactionState $recovery
        dict set transactionState status committed-cleanup-pending
        dict set transactionState warning $commitResult
        return -code error -errorcode {SMM BODY_COMMITTED_CLEANUP_PENDING} "SMM_BODY_COMMITTED_CLEANUP_PENDING: 本体已提交并保留，不会回滚；临时文件清理未完成，焊锡尚未启动。snapshot=[dict get $recovery path]; sealed=[dict get $recovery guard]; token=$token；再次启动仅重试清理。$commitResult"
    }
    if {$stage eq "surface"} {return $result}
    # Solder owns its existing independent transaction: failure retains committed body.
    set code [catch {
        set result [BuildSolder $result $params]
        dict for {solid plan} $result {dict set ::SolidMixedMesh::work $solid $plan}
        set result
    } result options]
    set cleanupCode [catch {CleanupNewUnusedNodes $nodesBefore} cleanupError]
    if {$code} {
        if {$cleanupCode} {dict append options -errorinfo "\nSMM_SOLDER_CLEANUP_FAILED: $cleanupError"}
        return -options $options $result
    }
    if {$cleanupCode} {return -code error -errorcode {SMM SOLDER_CLEANUP_FAILED} "SMM_SOLDER_CLEANUP_FAILED: 本体及焊锡已生成并保留，仅临时节点清理失败；不会回滚模型。$cleanupError"}
    return $result
}
# Direct callers retain the legacy body+solder behavior; production passes 0.
# This low-level seam alone does not promise whole-model snapshot rollback.
proc ::SolidMixedMesh::GenerateCore {params {stage auto} {includeSolder 1}} {
    dict set params thicknessLayers 1
    variable work
    set solids [ResolveSolids $params]
    set result {}
    set plans {}
    if {$stage eq "volume"} {
        # Validate the whole manual batch before extrusion or publishing adopted work.
        foreach solid $solids {
            if {![info exists work] || ![dict exists $work $solid]} {
                set plan [AdoptSourceMesh [Plan $solid $params]]
            } else {set plan [dict get $work $solid]}
            foreach key {entityType targetIds elementSize thicknessLayers side} {
                if {[dict get $plan params $key] ne [dict get $params $key]} {error {尺寸、层数、面侧或选择范围已变化，请重新划分面网格。}}
            }
            dict set plans $solid $plan
        }
    } else {
        foreach solid $solids {
            if {[info exists work] && [dict exists $work $solid]} {error "Solid $solid 已有工作阶段；请继续体网格生成，或清理本次网格后清除变量。"}
            set plan [Plan $solid $params]
            *createmark elems 1 "by comps" [dict get $plan componentId]
            if {[llength [hm_getmark elems 1]]} {error "Solid $solid 所属组件已有网格，本次不自动重划。"}
            dict set plans $solid $plan
        }
    }
    foreach solid $solids {
        if {$stage eq "volume"} {
            set plan [dict get $plans $solid]
            if {![info exists work] || ![dict exists $work $solid]} {
                dict set work $solid $plan
            }
            dict set plan params $params
        } else {
            set plan [dict get $plans $solid]
            *createmark elems 1 "by solids" $solid
            if {[llength [hm_getmark elems 1]]} {error "Solid $solid 已存在网格，不自动覆盖。"}
            *createmark elems 1 "by surface" {*}[dict get $plan source]
            if {[llength [hm_getmark elems 1]]} {error "Solid $solid 源面已有网格，不自动覆盖。"}
            set plan [MakeSurface $plan]
            dict set work $solid $plan
        }
        if {$stage eq "volume"} {
            # Manual extrusion consumes existing shells as-is; source quality is advisory.
            dict set plan manualVolume 1
            dict set plan surfaceQuality [SurfaceQuality [dict get $plan shells] $params]
        } else {
            if {![dict exists $plan adoptedSource]} {set plan [MergeCloseSourceNodes $plan]}
            dict set work $solid $plan
            if {$stage eq "auto"} {
                dict set plan surfaceQuality [SurfaceQuality [dict get $plan shells] $params]
            } else {
                dict set plan surfaceQuality [RequireSurfaceQuality $plan]
            }
        }
        dict set work $solid $plan
        if {$stage ne "surface"} {
            set plan [MakeVolume $plan]
            dict set work $solid $plan
            # Only delete this run's source shells after acceptance. Keep nodes used by solids.
            set live [AllIds elems]
            set cleanup [dict get $plan shells]
            set obsolete [Difference $cleanup [Difference $cleanup $live]]
            if {[llength $obsolete] && ![dict exists $plan adoptedSource]} {*createmark elems 1 {*}$obsolete; *deletemark elems 1}
            dict set work $solid $plan
        }
        dict set result $solid $plan
    }
    if {$stage ne "surface" && $includeSolder} {
        set result [BuildSolder $result $params]
        dict for {solid plan} $result {dict set work $solid $plan}
    }
    return $result
}
proc ::SolidMixedMesh::Run {stage} {
    variable status; variable busy; variable lastError
    if {$busy} {return}
    if {[catch {Parameters} p]} {Notify $p; return}
    set oldBlock [hm_getoption block_messages]
    set snapshots {}
    foreach entity {elems nodes surfs solids comps} {
        foreach mark {1 2} {dict set snapshots $entity $mark [hm_getmark $entity $mark]}
    }
    set collectorId [hm_info currentcollector component]
    set collector ""
    if {$collectorId} {set collector [hm_getvalue comps id=$collectorId dataname=name]}
    *setoption block_messages=1
    set busy 1; set status {正在处理薄壁混合网格…}; update idletasks
    set code [catch {Generate $p $stage} result options]
    catch {*currentcollector components $collector}
    dict for {entity marks} $snapshots {
        dict for {mark ids} $marks {catch {*clearmark $entity $mark; if {[llength $ids]} {*createmark $entity $mark {*}$ids}}}
    }
    catch {*setoption block_messages=$oldBlock}
    set busy 0
    if {$code} {
        set lastError $options; set status "未完成：$result"
        if {[dict exists $options -errorcode] && [dict get $options -errorcode] in {{SMM SOURCE_QUALITY} {SMM SOLDER_EXISTS}}} {
            Notify $result error
        } else {
            # Generate reports whether the body was restored, retained, or needs
            # recovery. Do not overwrite that result with a retention claim.
            Notify $result error
        }
    } else {
        set bad 0
        dict for {solid plan} $result {
            if {[dict exists $plan acceptance badJacobianCount]} {incr bad [dict get $plan acceptance badJacobianCount]}
            if {[dict exists $plan solderAcceptance badJacobianCount]} {incr bad [dict get $plan solderAcceptance badJacobianCount]}
        }
        set status "生成完成 [dict size $result] 个 Solid（未自动保存）。"
        if {$bad} {append status " $bad 个体单元未达到雅可比门槛。"; Notify "体网格已生成并保留。$bad 个单元未达到设定的雅可比门槛；生成完成不代表质量验收通过。" warning}
    }
}
# Unload the abandoned CAD path/reconstruction callbacks, including on re-source.
foreach ::SolidMixedMesh::retired {RetiredCadValidation RetiredCadVolume ClosestOnFaces PlanarRayCandidate VerifiedHorizontalPlanes CadSweepTargets} {
    if {[llength [info commands ::SolidMixedMesh::$::SolidMixedMesh::retired]]} {rename ::SolidMixedMesh::$::SolidMixedMesh::retired {}}
}
unset ::SolidMixedMesh::retired
if {![info exists ::SolidMixedMesh::NoGui] || !$::SolidMixedMesh::NoGui} {::SolidMixedMesh::Build}