# Headless screw core extracted from Screwmesh.tcl. GUI panel, Savehm, pickers and the SimLab tets workflow removed; hex algorithm kept.
namespace eval ::Screwmesh {
    variable ::Screwmesh::meshSize 0.5
    variable ::Screwmesh::meshMinSize 0.025
    variable ::Screwmesh::selectCompList {}
	variable ::Screwmesh::selectScewCompList {}
    variable ::Screwmesh::collapse 0.1
    variable ::Screwmesh::holnum 8
}



proc ::Screwmesh::getcirfromlineid {lineid} {
  set linepoint [hm_getcoordinatesofpointsonline $lineid [list 0.0 1.0]]
  set p_start [lindex $linepoint 0]
  set p_end [lindex $linepoint 1]

  set equal 1
  for {set i 0} {$i < 3} {incr i} {
      if {[lrange $p_start $i $i] != [lrange $p_end $i $i]} {
          set equal 0
          break
      }
  }
  set cirif 0
  if {$equal==0} {
    set line3point [hm_getcoordinatesofpointsonline $lineid [list 0.0 0.5 1.0]]
    set p1 [lindex $line3point 0]
    set p2 [lindex $line3point 1]
    set p3 [lindex $line3point 2]

    set a_x [expr {[lindex $p2 0] - [lindex $p1 0]}]
    set a_y [expr {[lindex $p2 1] - [lindex $p1 1]}]
    set a_z [expr {[lindex $p2 2] - [lindex $p1 2]}]

    set b_x [expr {[lindex $p2 0] - [lindex $p3 0]}]
    set b_y [expr {[lindex $p2 1] - [lindex $p3 1]}]
    set b_z [expr {[lindex $p2 2] - [lindex $p3 2]}]

    set abs_a [expr {$a_x*$a_x+$a_y*$a_y+$a_z*$a_z}]
    set abs_b [expr {$b_x*$b_x+$b_y*$b_y+$b_z*$b_z}]
    set abs_ab_low [expr {sqrt($abs_a*$abs_b)}]
    set abs_ab_up [expr {$a_x*$b_x+$a_y*$b_y+$a_z*$b_z}]
    if {$abs_ab_low < 1e-12} { return 0 }
    set angle_cos [expr {$abs_ab_up/$abs_ab_low}]

    if {$angle_cos>-0.017 && $angle_cos<0.017} {
      set cirif 1
    }
  } else {
    set line5point [hm_getcoordinatesofpointsonline $lineid [list 0.0 0.25 0.5 0.75 1.0]]
    set p1 [lindex $line5point 0]
    set p2 [lindex $line5point 1]
    set p3 [lindex $line5point 2]

    set a_x [expr {[lindex $p2 0] - [lindex $p1 0]}]
    set a_y [expr {[lindex $p2 1] - [lindex $p1 1]}]
    set a_z [expr {[lindex $p2 2] - [lindex $p1 2]}]

    set b_x [expr {[lindex $p2 0] - [lindex $p3 0]}]
    set b_y [expr {[lindex $p2 1] - [lindex $p3 1]}]
    set b_z [expr {[lindex $p2 2] - [lindex $p3 2]}]

    set abs_a [expr {$a_x*$a_x+$a_y*$a_y+$a_z*$a_z}]
    set abs_b [expr {$b_x*$b_x+$b_y*$b_y+$b_z*$b_z}]
    set abs_ab_low [expr {sqrt($abs_a*$abs_b)}]
    set abs_ab_up [expr {$a_x*$b_x+$a_y*$b_y+$a_z*$b_z}]
    if {$abs_ab_low < 1e-12} { return 0 }
    set angle_cos1 [expr {$abs_ab_up/$abs_ab_low}]

    set p1 [lindex $line5point 2]
    set p2 [lindex $line5point 3]
    set p3 [lindex $line5point 4]

    set a_x [expr {[lindex $p2 0] - [lindex $p1 0]}]
    set a_y [expr {[lindex $p2 1] - [lindex $p1 1]}]
    set a_z [expr {[lindex $p2 2] - [lindex $p1 2]}]

    set b_x [expr {[lindex $p2 0] - [lindex $p3 0]}]
    set b_y [expr {[lindex $p2 1] - [lindex $p3 1]}]
    set b_z [expr {[lindex $p2 2] - [lindex $p3 2]}]

    set abs_a [expr {$a_x*$a_x+$a_y*$a_y+$a_z*$a_z}]
    set abs_b [expr {$b_x*$b_x+$b_y*$b_y+$b_z*$b_z}]
    set abs_ab_low [expr {sqrt($abs_a*$abs_b)}]
    set abs_ab_up [expr {$a_x*$b_x+$a_y*$b_y+$a_z*$b_z}]
    if {$abs_ab_low < 1e-12} { return 0 }
    set angle_cos2 [expr {$abs_ab_up/$abs_ab_low}]
    if {$angle_cos1>-0.017 && $angle_cos1<0.017 && $angle_cos2>-0.017 && $angle_cos2<0.017} {
      set cirif 1
    }
  }
  return $cirif}

# 由圆上3点求 {R cx cy cz nx ny nz}
proc ::Screwmesh::circleParams {lineid} {
  set pts [hm_getcoordinatesofpointsonline $lineid [list 0.0 0.33 0.66]]
  lassign [lindex $pts 0] ax ay az
  lassign [lindex $pts 1] bx by bz
  lassign [lindex $pts 2] cx cy cz
  set abx [expr {$bx-$ax}]; set aby [expr {$by-$ay}]; set abz [expr {$bz-$az}]
  set acx [expr {$cx-$ax}]; set acy [expr {$cy-$ay}]; set acz [expr {$cz-$az}]
  set nx [expr {$aby*$acz-$abz*$acy}]
  set ny [expr {$abz*$acx-$abx*$acz}]
  set nz [expr {$abx*$acy-$aby*$acx}]
  set n2 [expr {$nx*$nx+$ny*$ny+$nz*$nz}]
  if {$n2 < 1e-18} { return {} }
  set ab2 [expr {$abx*$abx+$aby*$aby+$abz*$abz}]
  set ac2 [expr {$acx*$acx+$acy*$acy+$acz*$acz}]
  set t1x [expr {$ny*$abz-$nz*$aby}]; set t1y [expr {$nz*$abx-$nx*$abz}]; set t1z [expr {$nx*$aby-$ny*$abx}]
  set t2x [expr {$acy*$nz-$acz*$ny}]; set t2y [expr {$acz*$nx-$acx*$nz}]; set t2z [expr {$acx*$ny-$acy*$nx}]
  set d [expr {2.0*$n2}]
  set ocx [expr {($ac2*$t1x+$ab2*$t2x)/$d}]
  set ocy [expr {($ac2*$t1y+$ab2*$t2y)/$d}]
  set ocz [expr {($ac2*$t1z+$ab2*$t2z)/$d}]
  set R [expr {sqrt($ocx*$ocx+$ocy*$ocy+$ocz*$ocz)}]
  set nL [expr {sqrt($n2)}]
  return [list $R [expr {$ax+$ocx}] [expr {$ay+$ocy}] [expr {$az+$ocz}] \
               [expr {$nx/$nL}] [expr {$ny/$nL}] [expr {$nz/$nL}]]
}

# 弦夹角余弦（纯计算，退化时返回2.0视为非圆）
proc ::Screwmesh::_chordCos {p1 p2 p3} {
  lassign $p1 x1 y1 z1
  lassign $p2 x2 y2 z2
  lassign $p3 x3 y3 z3
  set ax [expr {$x2-$x1}]; set ay [expr {$y2-$y1}]; set az [expr {$z2-$z1}]
  set bx [expr {$x2-$x3}]; set by [expr {$y2-$y3}]; set bz [expr {$z2-$z3}]
  set low [expr {sqrt(($ax*$ax+$ay*$ay+$az*$az)*($bx*$bx+$by*$by+$bz*$bz))}]
  if {$low < 1e-12} { return 2.0 }
  return [expr {($ax*$bx+$ay*$by+$az*$bz)/$low}]
}

# 由已采样的3点求圆参数（与circleParams同算法，省去重复采样）
proc ::Screwmesh::_circleParamsFromPts {pA pB pC} {
  lassign $pA ax ay az
  lassign $pB bx by bz
  lassign $pC cx cy cz
  set abx [expr {$bx-$ax}]; set aby [expr {$by-$ay}]; set abz [expr {$bz-$az}]
  set acx [expr {$cx-$ax}]; set acy [expr {$cy-$ay}]; set acz [expr {$cz-$az}]
  set nx [expr {$aby*$acz-$abz*$acy}]
  set ny [expr {$abz*$acx-$abx*$acz}]
  set nz [expr {$abx*$acy-$aby*$acx}]
  set n2 [expr {$nx*$nx+$ny*$ny+$nz*$nz}]
  if {$n2 < 1e-18} { return {} }
  set ab2 [expr {$abx*$abx+$aby*$aby+$abz*$abz}]
  set ac2 [expr {$acx*$acx+$acy*$acy+$acz*$acz}]
  set t1x [expr {$ny*$abz-$nz*$aby}]; set t1y [expr {$nz*$abx-$nx*$abz}]; set t1z [expr {$nx*$aby-$ny*$abx}]
  set t2x [expr {$acy*$nz-$acz*$ny}]; set t2y [expr {$acz*$nx-$acx*$nz}]; set t2z [expr {$acx*$ny-$acy*$nx}]
  set d [expr {2.0*$n2}]
  set ocx [expr {($ac2*$t1x+$ab2*$t2x)/$d}]
  set ocy [expr {($ac2*$t1y+$ab2*$t2y)/$d}]
  set ocz [expr {($ac2*$t1z+$ab2*$t2z)/$d}]
  set R [expr {sqrt($ocx*$ocx+$ocy*$ocy+$ocz*$ocz)}]
  set nL [expr {sqrt($n2)}]
  return [list $R [expr {$ax+$ocx}] [expr {$ay+$ocy}] [expr {$az+$ocz}] [expr {$nx/$nL}] [expr {$ny/$nL}] [expr {$nz/$nL}]]
}

# 从螺栓组件提取每个螺栓参数（仅处理 ~Z 轴向；返回参数 dict 列表）
proc ::Screwmesh::extractBolts {compName} {
  *createmark surfaces 2 "by collector name" $compName
  set sids [hm_getmark surfaces 2]
  *createmark lines 1 "by surface" {*}$sids
  set lids [hm_getmark lines 1]
  # 单次采样：每条线仅1次hm调用取15个参数点，同时用于圆识别、圆参数计算与螺纹外径探测
  # 参数索引: 0.0=0 0.1=1 0.2=2 0.25=3 0.3=4 0.33=5 0.4=6 0.5=7 0.6=8 0.66=9 0.7=10 0.75=11 0.8=12 0.9=13 1.0=14
  set allpts {}
  set circ {}
  foreach lid $lids {
    if {[catch {set pc [hm_getcoordinatesofpointsonline $lid [list 0.0 0.1 0.2 0.25 0.3 0.33 0.4 0.5 0.6 0.66 0.7 0.75 0.8 0.9 1.0]]}]} continue
    foreach p $pc { lappend allpts $p }
    # 圆识别（判据与原getcirfromlineid一致：闭合曲线查两组弦垂直，开曲线查一组）
    set p0 [lindex $pc 0]; set pE [lindex $pc 14]
    set equal 1
    for {set i 0} {$i < 3} {incr i} {
      if {[lindex $p0 $i] != [lindex $pE $i]} { set equal 0; break }
    }
    if {$equal} {
      set c1 [::Screwmesh::_chordCos $p0 [lindex $pc 3] [lindex $pc 7]]
      set c2 [::Screwmesh::_chordCos [lindex $pc 7] [lindex $pc 11] $pE]
      if {!($c1 > -0.017 && $c1 < 0.017 && $c2 > -0.017 && $c2 < 0.017)} continue
    } else {
      set c1 [::Screwmesh::_chordCos $p0 [lindex $pc 7] $pE]
      if {!($c1 > -0.017 && $c1 < 0.017)} continue
    }
    set cp [::Screwmesh::_circleParamsFromPts $p0 [lindex $pc 5] [lindex $pc 9]]
    if {[llength $cp]==0} continue
    lassign $cp R cx cy cz nx ny nz
    if {abs(abs($nz)-1.0) > 0.05} continue
    lappend circ [list $R $cx $cy $cz]
  }
  set groups {}
  foreach c $circ {
    lassign $c R cx cy cz
    set placed 0
    for {set i 0} {$i<[llength $groups]} {incr i} {
      set g [lindex $groups $i]
      if {abs([dict get $g x]-$cx)<0.3 && abs([dict get $g y]-$cy)<0.3} {
        dict lappend g circ $c; lset groups $i $g; set placed 1; break
      }
    }
    if {!$placed} { lappend groups [dict create x $cx y $cy circ [list $c]] }
  }
  set bolts {}
  foreach g $groups {
    # --- 半径聚类（容差0.05，替代 format %.2f 分箱，避免同一圆柱因半径噪声被拆箱）---
    set items {}
    foreach c [dict get $g circ] { lassign $c R cx cy cz; lappend items [list $R $cz] }
    set items [lsort -real -index 0 $items]
    set rbins {}
    foreach it $items {
      lassign $it R z
      set merged 0
      if {[llength $rbins] > 0} {
        lassign [lindex $rbins end] rm zl
        if {abs($R-$rm) < 0.05} {
          lappend zl $z
          set n [llength $zl]
          lset rbins end [list [expr {($rm*($n-1)+$R)/double($n)}] $zl]
          set merged 1
        }
      }
      if {!$merged} { lappend rbins [list $R [list $z]] }
    }
    if {[llength $rbins] < 2} continue

    # --- 螺帽 = 最大半径簇，帽区 z 范围由它自己的圆确定 ---
    lassign [lindex $rbins end] headR hzl
    set hzl [lsort -real $hzl]
    set hZmin [lindex $hzl 0]; set hZmax [lindex $hzl end]

    # --- 帽区扩展：帽边缘圆角/倒角的边圆(半径略小于帽径)正好落在真实帽顶/帽底平面上，
    #     将其计入帽区，恢复被圆角吃掉的帽高（十字孔圆半径远小于帽径，不会被误收）---
    set fw 0.3
    for {set pass 0} {$pass < 3} {incr pass} {
      set changed 0
      foreach bin $rbins {
        lassign $bin rm zl
        if {$rm < $headR-$fw || $rm >= $headR-0.001} continue
        foreach z $zl {
          if {$z > $hZmax && $z <= $hZmax+$fw} { set hZmax $z; set changed 1 }
          if {$z < $hZmin && $z >= $hZmin-$fw} { set hZmin $z; set changed 1 }
        }
      }
      if {!$changed} break
    }

    # --- 螺柱：只在"帽区之外有圆"的簇里选 z 跨度最大者 ---
    # （起子槽/沉孔圆都在帽区之内，被排除；等跨度时取半径大者）
    set shankR ""; set shankSpan -1; set szl {}
    foreach bin [lrange $rbins 0 end-1] {
      lassign $bin rm zl
      if {$rm >= $headR-0.05} continue
      set outside 0
      foreach z $zl { if {$z < $hZmin-0.02 || $z > $hZmax+0.02} { set outside 1; break } }
      if {!$outside} continue
      set zl [lsort -real $zl]
      set span [expr {[lindex $zl end]-[lindex $zl 0]}]
      if {$span > $shankSpan+1e-6 ||           ($span > $shankSpan-1e-6 && $shankR ne "" && $rm > $shankR)} {
        set shankSpan $span; set shankR $rm; set szl $zl
      }
    }
    if {$shankR eq ""} continue

    # --- 分界面 = 帽区靠螺柱一侧的边界 ---
    set sMid [expr {([lindex $szl 0]+[lindex $szl end])/2.0}]
    if {$sMid > ($hZmin+$hZmax)/2.0} {
      set iface $hZmax; set headOuter $hZmin
    } else {
      set iface $hZmin; set headOuter $hZmax
    }

    # --- 柱端 = 螺柱一侧最远的圆（含柱端倒角圆）---
    set shankEnd $iface
    foreach bin $rbins {
      lassign $bin rm zl
      foreach z $zl {
        if {$iface > $headOuter} {
          if {$z > $shankEnd} { set shankEnd $z }
        } else {
          if {$z < $shankEnd} { set shankEnd $z }
        }
      }
    }


    # --- 螺纹外径探测：螺柱z区间内所有线点(含螺旋牙顶边)的最大径向距离，把牙高计入螺柱半径 ---
    set gx [dict get $g x]; set gy [dict get $g y]
    set zlo [expr {$iface < $shankEnd ? $iface : $shankEnd}]
    set zhi [expr {$iface < $shankEnd ? $shankEnd : $iface}]
    set inset [expr {0.1*($zhi-$zlo) > 0.15 ? 0.1*($zhi-$zlo) : 0.15}]
    if {2*$inset < ($zhi-$zlo)} {
      set zlo [expr {$zlo+$inset}]; set zhi [expr {$zhi-$inset}]
    }
    set rmax $shankR
    foreach p $allpts {
      lassign $p px py pz
      if {$pz < $zlo || $pz > $zhi} continue
      if {abs($px-$gx) >= $headR || abs($py-$gy) >= $headR} continue
      set rr [expr {hypot($px-$gx,$py-$gy)}]
      if {$rr >= $headR-0.02} continue
      if {$rr > $rmax} { set rmax $rr }
    }
    set coreR $shankR
    if {$rmax > $shankR+0.02} { set shankR $rmax }
    set axz [expr {$iface>$headOuter ? 1 : -1}]
    set refdir [list 1 0 0]
    set circList [dict get $g circ]
    if {[llength $circList] >= 2} {
      lassign [lindex $circList 0] _R1 cx1 cy1 _cz1
      lassign [lindex $circList end] _R2 cx2 cy2 _cz2
      set dx [expr {$cx2-$cx1}]; set dy [expr {$cy2-$cy1}]
      set dl [expr {sqrt($dx*$dx+$dy*$dy)}]
      if {$dl > 1e-6} { set refdir [list [expr {$dx/$dl}] [expr {$dy/$dl}] 0] }
    }
    lappend bolts [dict create origin [list [dict get $g x] [dict get $g y] $headOuter]       axis [list 0 0 $axz] refdir $refdir       Rhead $headR Lhead [expr {abs($iface-$headOuter)}]       Rcore $coreR Rshank $shankR Lshank [expr {abs($shankEnd-$iface)}]]
  }
  return $bolts
}

proc ::Screwmesh::_norm {x y z} {
  set L [expr {sqrt($x*$x+$y*$y+$z*$z)}]
  if {$L < 1e-12} { return [list 1.0 0.0 0.0] }
  return [list [expr {$x/$L}] [expr {$y/$L}] [expr {$z/$L}]]
}
proc ::Screwmesh::_frame {ax ay az rx ry rz} {
  lassign [::Screwmesh::_norm $ax $ay $az] wx wy wz
  set d [expr {$rx*$wx + $ry*$wy + $rz*$wz}]
  set ux [expr {$rx-$d*$wx}]; set uy [expr {$ry-$d*$wy}]; set uz [expr {$rz-$d*$wz}]
  if {[expr {$ux*$ux+$uy*$uy+$uz*$uz}] < 1e-12} {
    set ux [expr {1.0-$wx*$wx}]; set uy [expr {-$wx*$wy}]; set uz [expr {-$wx*$wz}]
  }
  lassign [::Screwmesh::_norm $ux $uy $uz] ux uy uz
  set vx [expr {$wy*$uz-$wz*$uy}]; set vy [expr {$wz*$ux-$wx*$uz}]; set vz [expr {$wx*$uy-$wy*$ux}]
  return [list $wx $wy $wz $ux $uy $uz $vx $vy $vz]
}
proc ::Screwmesh::_ensureComp {name} {
  *createmark comps 1 all
  set found 0
  foreach id [hm_getmark comps 1] {
    if {[hm_getvalue comps id=$id dataname=name] eq $name} { set found 1; break }
  }
  if {!$found} { *createentity comps includeid=0 name=$name }
  *currentcollector components $name
}
proc ::Screwmesh::_keyAt {bkeyName k t} {
  upvar 1 $bkeyName bk
  if {$t==0} { return $bk($k) }
  return "pt_${k}_${t}"
}
proc ::Screwmesh::_ringHead {k t nRingInner} {
  if {$t==0} { return "pt_${k}_${nRingInner}" }
  return "hr_${k}_${t}"
}

# 生成一颗螺栓六面体
proc ::Screwmesh::hexBolt {compName ox oy oz ax ay az rx ry rz \
                           Rhead Lhead Rshank Lshank headLayers targetSize {nRingInner 2} {nRingHead 1}} {
  set PI 3.141592653589793
  set nCirc 8 ; set m 2
  ::Screwmesh::_ensureComp $compName
  lassign [::Screwmesh::_frame $ax $ay $az $rx $ry $rz] wx wy wz ux uy uz vx vy vz
  array set bkey {0 sq_2_1 1 sq_2_2 2 sq_1_2 3 sq_0_2 4 sq_0_1 5 sq_0_0 6 sq_1_0 7 sq_2_0}
  set A [expr {0.5*$Rshank}]
  array unset C2
  for {set i 0} {$i<=$m} {incr i} { for {set j 0} {$j<=$m} {incr j} {
    set C2(sq_${i}_${j}) "[expr {-$A+2.0*$A*$i/$m}] [expr {-$A+2.0*$A*$j/$m}]"
  }}
  set cc [expr {($A + $A/sqrt(2.0))/2.0}]
  set C2(sq_0_0) "[expr {-$cc}] [expr {-$cc}]"
  set C2(sq_2_0) "[expr {$cc}] [expr {-$cc}]"
  set C2(sq_0_2) "[expr {-$cc}] [expr {$cc}]"
  set C2(sq_2_2) "[expr {$cc}] [expr {$cc}]"
  for {set k 0} {$k<$nCirc} {incr k} {
    set th [expr {$k*2.0*$PI/$nCirc}]
    set Ox [expr {$Rshank*cos($th)}]; set Oy [expr {$Rshank*sin($th)}]
    lassign $C2($bkey($k)) bx by
    for {set t 1} {$t<=$nRingInner} {incr t} {
      set f [expr {double($t)/$nRingInner}]
      set C2(pt_${k}_${t}) "[expr {$bx+($Ox-$bx)*$f}] [expr {$by+($Oy-$by)*$f}]"
    }
  }
  for {set k 0} {$k<$nCirc} {incr k} {
    set th [expr {$k*2.0*$PI/$nCirc}]
    set Hx [expr {$Rhead*cos($th)}]; set Hy [expr {$Rhead*sin($th)}]
    lassign $C2(pt_${k}_${nRingInner}) sx sy
    for {set t 1} {$t<=$nRingHead} {incr t} {
      set f [expr {double($t)/$nRingHead}]
      set C2(hr_${k}_${t}) "[expr {$sx+($Hx-$sx)*$f}] [expr {$sy+($Hy-$sy)*$f}]"
    }
  }
  set innerQuads {} ; set headQuads {}
  for {set i 0} {$i<$m} {incr i} { for {set j 0} {$j<$m} {incr j} {
    lappend innerQuads [list sq_${i}_${j} sq_[expr {$i+1}]_${j} sq_[expr {$i+1}]_[expr {$j+1}] sq_${i}_[expr {$j+1}]]
  }}
  for {set k 0} {$k<$nCirc} {incr k} {
    set kn [expr {($k+1)%$nCirc}]
    for {set t 0} {$t<$nRingInner} {incr t} {
      lappend innerQuads [list [::Screwmesh::_keyAt bkey $k $t] [::Screwmesh::_keyAt bkey $kn $t] \
                               [::Screwmesh::_keyAt bkey $kn [expr {$t+1}]] [::Screwmesh::_keyAt bkey $k [expr {$t+1}]]]
    }
    for {set t 0} {$t<$nRingHead} {incr t} {
      lappend headQuads [list [::Screwmesh::_ringHead $k $t $nRingInner] [::Screwmesh::_ringHead $kn $t $nRingInner] \
                              [::Screwmesh::_ringHead $kn [expr {$t+1}] $nRingInner] [::Screwmesh::_ringHead $k [expr {$t+1}] $nRingInner]]
    }
  }
  set shankLayers [expr {int(ceil(double($Lshank)/$targetSize))}]
  if {$shankLayers < 1} { set shankLayers 1 }
  set svals {}
  for {set p 0} {$p<=$headLayers} {incr p} { lappend svals [expr {$Lhead*$p/double($headLayers)}] }
  for {set q 1} {$q<=$shankLayers} {incr q} { lappend svals [expr {$Lhead + $Lshank*$q/double($shankLayers)}] }
  set totLayers [expr {$headLayers + $shankLayers}]
  array unset NID
  set innerKeys [list]
  foreach key [array names C2] { if {[string range $key 0 2] ne "hr_"} { lappend innerKeys $key } }
  for {set p 0} {$p<=$totLayers} {incr p} {
    set s [lindex $svals $p]
    set keys $innerKeys
    if {$p <= $headLayers} { foreach key [array names C2 hr_*] { lappend keys $key } }
    foreach key $keys {
      lassign $C2($key) lx ly
      *createnode [expr {$ox+$s*$wx+$lx*$ux+$ly*$vx}] \
                  [expr {$oy+$s*$wy+$lx*$uy+$ly*$vy}] \
                  [expr {$oz+$s*$wz+$lx*$uz+$ly*$vz}] 0 0 0
      set NID($key,$p) [hm_latestentityid nodes]
    }
  }
  for {set p 0} {$p<$totLayers} {incr p} {
    set q [expr {$p+1}]
    foreach quad $innerQuads {
      lassign $quad a b c d
      *createlist nodes 1 $NID($a,$p) $NID($b,$p) $NID($c,$p) $NID($d,$p) \
                          $NID($a,$q) $NID($b,$q) $NID($c,$q) $NID($d,$q)
      *createelement 208 1 1 0
    }
    if {$p < $headLayers} {
      foreach quad $headQuads {
        lassign $quad a b c d
        *createlist nodes 1 $NID($a,$p) $NID($b,$p) $NID($c,$p) $NID($d,$p) \
                            $NID($a,$q) $NID($b,$q) $NID($c,$q) $NID($d,$q)
        *createelement 208 1 1 0
      }
    }
  }
  set shankEndOuter {}
  for {set k 0} {$k<$nCirc} {incr k} { lappend shankEndOuter $NID(pt_${k}_${nRingInner},$totLayers) }
  # 收集所有创建的节点id
  set allNodeIds {}
  foreach key [array names NID] { if {[lsearch $allNodeIds $NID($key)] < 0} { lappend allNodeIds $NID($key) } }

  # Jacobian 检查修复循环（目标 >= 0.7）
  set jacThresh 0.7
  set maxJacIter 10
  for {set ji 0} {$ji < $maxJacIter} {incr ji} {
    *createmark elems 1 "by collector name" $compName
    *createmark elements 2
    *elementtestjacobian elements 1 $jacThresh 2 2 0 "  Jacobian  "
    set bad [hm_getmark elems 2]
    if {[llength $bad] == 0} break

    foreach eid $bad {
      set enodes [hm_getvalue elems id=$eid dataname=nodes]
      if {[llength $enodes] < 8} continue

      # 计算8节点质心（坐标一次读取，后续复用）
      set coords {}
      set cx 0.0; set cy 0.0; set cz 0.0
      foreach nid $enodes {
        set xyz [hm_getvalue nodes id=$nid dataname=coordinates]
        lappend coords $xyz
        lassign $xyz x y z
        set cx [expr {$cx + $x}]; set cy [expr {$cy + $y}]; set cz [expr {$cz + $z}]
      }
      set cx [expr {$cx / 8.0}]; set cy [expr {$cy / 8.0}]; set cz [expr {$cz / 8.0}]

      # 找离质心最远的节点（用缓存坐标）
      set maxDist -1.0; set worstNid ""; set wxyz {}
      foreach nid $enodes xyz $coords {
        lassign $xyz x y z
        set d [expr {($x-$cx)*($x-$cx) + ($y-$cy)*($y-$cy) + ($z-$cz)*($z-$cz)}]
        if {$d > $maxDist} { set maxDist $d; set worstNid $nid; set wxyz $xyz }
      }

      # 向质心微调 5% 步长
      set step 0.05
      lassign $wxyz wx wy wz
      set nx [expr {$wx + ($cx-$wx)*$step}]
      set ny [expr {$wy + ($cy-$wy)*$step}]
      set nz [expr {$wz + ($cz-$wz)*$step}]
      *nodeedit $worstNid $nx $ny $nz
    }
  }

  return [dict create shankEndOuter $shankEndOuter totLayers $totLayers allNodes $allNodeIds]
}

# 驱动：遍历选中的螺丝组件，逐颗提取参数并画六面体
proc ::Screwmesh::GenScrewHex {compList {targetSize ""} {headLayers 2}} {
  if {$targetSize eq "" || $targetSize <= 0} { set targetSize $::Screwmesh::meshSize }
  set idx 0
  foreach comp $compList {
    foreach b [::Screwmesh::extractBolts $comp] {
      incr idx
      lassign [dict get $b origin] ox oy oz
      lassign [dict get $b axis]   ax ay az
      lassign [dict get $b refdir] rx ry rz
      ::Screwmesh::hexBolt $comp $ox $oy $oz $ax $ay $az $rx $ry $rz \
        [dict get $b Rhead] [dict get $b Lhead] [dict get $b Rshank] [dict get $b Lshank] \
        $headLayers $targetSize 1 2
    }
  }
  *nodecleartempmark
  return $idx
}

# 在候选面集合里识别圆柱壁面
proc ::Screwmesh::_wallSurfsFrom {candSurfs holeR ox oy} {
  set walls {}
  foreach s $candSurfs {
    if {[catch {*createmark lines 1 "by surface" $s}]} continue
    set zlev {}
    foreach e [hm_getmark lines 1] {
      if {[catch {set pcs [hm_getcoordinatesofpointsonline $e [list 0.25 0.5 0.75]]}]} continue
      foreach ppt $pcs {
        lassign $ppt px py pz
        if {abs(hypot($px-$ox,$py-$oy)-$holeR) < 0.1} {
          set zr [format %.3f $pz]
          if {[lsearch $zlev $zr]<0} { lappend zlev $zr }
        }
      }
    }
    if {[llength $zlev] >= 2} { lappend walls $s }
  }
  return $walls
}

# 孔附近相关面池：壁面 + 相邻面
proc ::Screwmesh::holeSurfPool {wallSurfs} {
  set pool $wallSurfs
  foreach ws $wallSurfs {
    if {[catch {*createmark lines 1 "by surface" $ws}]} continue
    foreach e [hm_getmark lines 1] {
      if {[catch {set ss [hm_getsurfacesfromedge $e]}]} continue
      foreach s $ss { if {[lsearch $pool $s]<0} { lappend pool $s } }
    }
  }
  return $pool
}

# 把面池里所有边按几何分类：弧线 / 壁缝线
proc ::Screwmesh::_holeEdges {pool holeR ox oy} {
  set arcs {}; set seams {}; array unset seen
  foreach ws $pool {
    if {[catch {*createmark lines 1 "by surface" $ws}]} continue
    foreach e [hm_getmark lines 1] {
      if {[info exists seen($e)]} continue
      set seen($e) 1
      if {[catch {set pcs [hm_getcoordinatesofpointsonline $e [list 0.0 0.25 0.5 0.75 1.0]]}]} continue
      set onR 1; set zs {}
      foreach ppt $pcs {
        lassign $ppt px py pz
        if {abs(hypot($px-$ox,$py-$oy)-$holeR) > 0.1} { set onR 0; break }
        lappend zs $pz
      }
      if {!$onR} continue
      set zs [lsort -real $zs]
      if {abs([lindex $zs end]-[lindex $zs 0]) <= 0.1} { lappend arcs $e } else { lappend seams $e }
    }
  }
  return [list $arcs $seams]
}

# 清理一个孔的上下圆边：先找线 → while>2循环清除硬点 → 剩余2条各加7个硬点
proc ::Screwmesh::cleanHoleCircles {pool holeR ox oy zmin zmax} {
  set walls [::Screwmesh::_wallSurfsFrom $pool $holeR $ox $oy]
  if {[llength $walls]==0} { return }

  set heResult [::Screwmesh::_holeEdges $walls $holeR $ox $oy]
  set allArcs [lindex $heResult 0]
  set allSeams [lindex $heResult 1]

  puts "  孔缝线: [llength $allSeams] 条 [join $allSeams " "]"
  puts "  孔圆线: [llength $allArcs] 条 [join $allArcs " "]"

  # 获取所有硬点角度（去重）
  set holePids {}
  foreach e $allArcs {
    if {[catch {*createmark points 1 "by lines" $e}]} continue
    foreach pid [hm_getmark points 1] {
      if {[lsearch $holePids $pid] < 0} { lappend holePids $pid }
    }
  }
  set holeAngles {}
  foreach pid $holePids {
    set px [hm_getvalue points id=$pid dataname=x]
    set py [hm_getvalue points id=$pid dataname=y]
    set angle [expr {atan2($py-$oy, $px-$ox)}]
    lappend holeAngles $angle
  }
  set sortedHole [lsort -real $holeAngles]
  set holeDeg {}
  foreach a $sortedHole { lappend holeDeg [format "%.1f" [expr {$a*57.2958}]] }
  puts "  孔硬点: [llength $holePids]个 角度=[join $holeDeg " "]"
  return $holeAngles
}

# 在螺丝轴附近查找圆柱孔（structLineData 为一次性采样好的 {线id 5点坐标} 缓存）
proc ::Screwmesh::findHoleGeom {structLineData ox oy shankR} {
  array unset arcR
  foreach item $structLineData {
    lassign $item e pc
    lassign [lindex $pc 2] mx my mz
    if {abs($mx-$ox)>5.0 || abs($my-$oy)>5.0} continue
    set rs {}; set zs {}
    foreach p $pc { lassign $p px py pz; lappend rs [expr {hypot($px-$ox,$py-$oy)}]; lappend zs $pz }
    set rs [lsort -real $rs]; set zs [lsort -real $zs]
    set rmin [lindex $rs 0]; set rmax [lindex $rs end]
    set zmin [lindex $zs 0]; set zmax [lindex $zs end]
    if {($rmax-$rmin)<0.05 && ($zmax-$zmin)<0.05 && $rmin>$shankR+0.02} {
      lappend arcR([format %.2f $rmin]) [list $e $zmin]
    }
  }
  set holeR ""
  foreach rkey [lsort -real [array names arcR]] {
    set zset {}
    foreach pair $arcR($rkey) { lassign $pair lid z; set zk [format %.2f $z]; if {[lsearch $zset $zk]<0} { lappend zset $zk } }
    if {[llength $zset] >= 2} { set holeR $rkey; break }
  }
  if {$holeR eq ""} { return {} }
  set arcLids {}; set zs {}
  foreach pair $arcR($holeR) { lassign $pair lid z; lappend arcLids $lid; lappend zs $z }
  set zs [lsort -real $zs]
  set wallSurfs [::Screwmesh::holeWallSurfs $arcLids $holeR $ox $oy]
  return [list $holeR [lindex $zs 0] [lindex $zs end] $wallSurfs $arcLids]
}

# 几何识别孔的圆柱壁面
proc ::Screwmesh::holeWallSurfs {holeLids holeR ox oy} {
  set cand {}
  foreach lid $holeLids {
    if {[catch {set ss [hm_getsurfacesfromedge $lid]}]} continue
    foreach s $ss { if {[lsearch $cand $s]<0} { lappend cand $s } }
  }
  return [::Screwmesh::_wallSurfsFrom $cand $holeR $ox $oy]
}

proc ::Screwmesh::_closestAngle {target angles} {
  set bestDiff 1e9
  set bestAngle $target
  foreach a $angles {
    set diff [expr {abs($a - $target)}]
    if {$diff > 3.14159} { set diff [expr {2*3.14159 - $diff}] }
    if {$diff < $bestDiff} { set bestDiff $diff; set bestAngle $a }
  }
  return $bestAngle
}

# 螺丝六面体 + 孔口加硬点 + 角度对齐（完整流程，GUI按钮调用）
proc ::Screwmesh::GenScrewAndHole {screwCompList structCompList {targetSize ""} {headLayers 2}} {
  if {$targetSize eq "" || $targetSize <= 0} { set targetSize $::Screwmesh::meshSize }
  set PI 3.141592653589793
  set structSurfs {}
  foreach sc $structCompList {
    *createmark surfaces 2 "by collector name" $sc
    foreach s [hm_getmark surfaces 2] { lappend structSurfs $s }
  }
  # 结构件线点一次性采样缓存（原来每颗螺丝都重新标记并采样全部结构线）
  set structLineData {}
  if {[llength $structSurfs] > 0} {
    if {![catch {*createmark lines 1 "by surface" {*}$structSurfs}]} {
      foreach e [hm_getmark lines 1] {
        if {[catch {set pc [hm_getcoordinatesofpointsonline $e [list 0.0 0.25 0.5 0.75 1.0]]}]} continue
        lappend structLineData [list $e $pc]
      }
    }
  }
  set idx 0
  set hasStruct [expr {[llength $structCompList] > 0}]
  foreach screwComp $screwCompList {
    foreach b [::Screwmesh::extractBolts $screwComp] {
      incr idx
      lassign [dict get $b origin] ox oy oz
      lassign [dict get $b axis] ax ay az
      set shankR [dict get $b Rshank]
      lassign [dict get $b refdir] rx ry rz
      set screwAngle [expr {atan2($ry, $rx)}]
      if {$hasStruct} {
        set hole [::Screwmesh::findHoleGeom $structLineData $ox $oy [dict get $b Rcore]]
        if {[llength $hole] > 0} {
          lassign $hole holeR zmin zmax wallSurfs arcLids
          set pool [::Screwmesh::holeSurfPool $wallSurfs]
          set holeAngles [::Screwmesh::cleanHoleCircles $pool $holeR $ox $oy $zmin $zmax]
          # 角度对齐
          if {[llength $holeAngles] > 0} {
            set closestHole [::Screwmesh::_closestAngle $screwAngle $holeAngles]
            set delta [expr {$closestHole - $screwAngle}]
            set cosd [expr {cos($delta)}]; set sind [expr {sin($delta)}]
            set newRx [expr {$rx*$cosd - $ry*$sind}]
            set newRy [expr {$rx*$sind + $ry*$cosd}]
            set rx $newRx; set ry $newRy
          }
        }
      }
      ::Screwmesh::hexBolt $screwComp $ox $oy $oz $ax $ay $az $rx $ry $rz \
        [dict get $b Rhead] [dict get $b Lhead] $shankR [dict get $b Lshank] \
        $headLayers $targetSize 1 2
    }
  }
  *nodecleartempmark
  return $idx
}
