if {![info exists ::__MAT_PRO_UTF8_RELOADED__] && [info script] ne ""} {
    set ::__MAT_PRO_UTF8_RELOADED__ 1
    set __mat_pro_rc [catch {source -encoding utf-8 [info script]} __mat_pro_msg __mat_pro_opts]
    unset -nocomplain ::__MAT_PRO_UTF8_RELOADED__
    if {$__mat_pro_rc} { return -options $__mat_pro_opts $__mat_pro_msg }
    unset -nocomplain __mat_pro_rc __mat_pro_msg __mat_pro_opts
    return
}
encoding system utf-8
# 定义命名空间和初始变量

namespace eval ::matManager {}
set ::matManager::scriptDir [file dirname [file normalize [info script]]]

if {$::matManager::scriptDir eq ""} {
    return -code error "mat_pro.tcl 初始化失败：scriptDir 为空（本文件必须以 source 方式载入）"
}


namespace eval ::matManager {
    variable ::matManager::materialdictepath [file join $scriptDir "Mat/MaterialMapping.csv"]
    variable ::matManager::materialepath [file join $scriptDir "Mat/ExplicitMat"]

    variable ::matManager::section_dict [dict create R SOLIDSECTION \
                         I SOLIDSECTION \
                         TS SOLIDSECTION \
                         TM SOLIDSECTION \
                         S SHELLSECTION \
                         SC SHELLSECTION \
                         M MEMBRANESECTION ]
    variable ::matManager::elemtype_dict [dict create R C3D8R \
                         I C3D8I \
                         TS C3D4 \
                         TM C3D10M \
                         S S4R \
                         SC SC8R \
                         M M3D4R ]


    variable ::matManager::elemtypeByConfigType [dict create \
                         208,7  C3D8R \
                         208,5  C3D8I \
                         206,1  C3D6 \
                         208,17 SC8R \
                         206,8  SC6R \
                         204,1  C3D4 \
                         210,3  C3D10M \
                         104,7  S4R \
                         103,7  S3 \
                         104,4  M3D4R \
                         103,4  M3D3 \
                         103,5  S3 \
                         104,5  S4 \
                         ]
    # 同一简写下可接受的单元变体（图中 S3/S4R、M3D3/M3D4R、SC6R/SC8R 两种都合法）。
    # C3D8R、C3D6 同属 -R- 实体单元；C3D8I 单独对应 -I- 实体单元。
    # 仅供一致性检测放行，不影响 *elementtype 的设置目标。
    variable ::matManager::elemtypeVariants [dict create \
                         S4R   {S3} \
                         M3D4R {M3D3} \
                         SC8R  {SC6R} \
                         C3D8R {C3D6} \
                         C3D6  {C3D8R} \
                         C3D8I {} \
                         ]
    # ===== 命名规则常量（规则全文见 parseCompName 注释）=====
    # 壳/膜厚度写法：简写 + 2位数字，厚度 = 数字/100 mm（0.1mm 写 S10，0.02mm 写 SC02）
    variable thicknessDigits 2
    variable thicknessDivisor 100.0
    # 膜单元固定厚度(mm)，简写 M 不带数字
    variable membraneDefaultThickness 0.001

    variable table ""
    variable allTableData {}
    variable searchEntry ""
    # 表格行(treeview item) -> 组件ID 的映射。组件ID改名后不变，
    # 选择行操作据此反查实时组件名，避免用表格里缓存的旧名。
    variable itemToComp {}
    # 用于记录右键点击的单元格信息
    variable clickedItem ""
    variable clickedColumn ""
    # 不一致检测结果窗口的点击单元格记录(独立于主表格)
    variable incClickedItem ""
    variable incClickedColumn ""
    # 信息栏静音的嵌套深度，见 QuietBegin/QuietEnd。
    # 用 info exists 守卫：重新 source 时若上一轮异常留下非 0 值，
    # 无条件赋 0 反而会让配对的 QuietEnd 把深度压成负数。这里保留旧值，
    # 由下面的初始化自检负责把残留的静音状态解掉。
    if {![info exists quietDepth]} {
        variable quietDepth 0
    }
}

# 初始化自检：任一必需变量缺失就在 source 阶段报错，而不是等点按钮时才暴露。
# 同时校验两张字典的键集一致——section_dict 有键而 elemtype_dict 没有会让
# parseCompName 在 dict get 处直接抛错。
namespace eval ::matManager {
    foreach __req {materialdictepath materialepath section_dict elemtype_dict \
                   elemtypeByConfigType elemtypeVariants thicknessDigits thicknessDivisor \
                   membraneDefaultThickness} {
        if {![info exists ::matManager::$__req]} {
            set __missing $__req
            unset -nocomplain __req
            return -code error "mat_pro.tcl 初始化失败：::matManager::$__missing 未定义"
        }
    }
    unset -nocomplain __req

    foreach __k [dict keys $::matManager::section_dict] {
        if {![dict exists $::matManager::elemtype_dict $__k]} {
            set __badkey $__k
            unset -nocomplain __k
            return -code error "mat_pro.tcl 初始化失败：简写 '$__badkey' 在 section_dict 中有、elemtype_dict 中没有"
        }
    }
    unset -nocomplain __k

    # 图中 5/6/7 行每行列了两种单元类型（S3/S4R、M3D3/M3D4R、SC6R/SC8R），两者都算合规。
    # 校验这三对在两张表里都齐：elemtypeByConfigType 负责「能不能认出来」，
    # elemtypeVariants 负责「算不算合规」。少一边就会出现
    # 「扫描显示 S3、检测却报应为 S4R」这种自相矛盾。
    foreach {__main __alt} {S4R S3 M3D4R M3D3 SC8R SC6R} {
        if {![dict exists $::matManager::elemtypeVariants $__main] || \
            [lsearch -exact [dict get $::matManager::elemtypeVariants $__main] $__alt] < 0} {
            set __m $__main ; set __a $__alt
            unset -nocomplain __main __alt
            return -code error "mat_pro.tcl 初始化失败：变体表缺 $__m -> $__a"
        }
        set __found 0
        dict for {__k2 __v2} $::matManager::elemtypeByConfigType {
            if {$__v2 eq $__main || $__v2 eq $__alt} { incr __found }
        }
        if {$__found < 2} {
            set __m $__main ; set __a $__alt
            unset -nocomplain __main __alt __k2 __v2
            return -code error "mat_pro.tcl 初始化失败：识别表里 $__m / $__a 没有齐全的 (config,type) 条目"
        }
    }
    unset -nocomplain __main __alt __k2 __v2 __found __m __a

    if {![file exists $::matManager::materialdictepath]} {
        puts "警告：材料对照表不存在 $::matManager::materialdictepath"
    }
    if {![file isdirectory $::matManager::materialepath]} {
        puts "警告：材料库目录不存在 $::matManager::materialepath"
    }

    # 每次 source 都把信息栏静音强制解掉并归零计数：上一轮如果在静音期间被
    # 中断（异常/手动 stop），残留的静音会让后续所有 HyperMesh 提示都不显示，
    # 而且现象是「什么都不报」，极难查。重新 source 就是恢复点。
    if {$::matManager::quietDepth != 0} {
        puts "提示：检测到上次残留的信息栏静音(depth=$::matManager::quietDepth)，已重置"
    }
    set ::matManager::quietDepth 0
    catch {*setoption block_messages=0}
    catch {hm_blockerrormessages 0}
}

proc ::matManager::CreateUserPanel {} {
    catch {destroy .matManager}
    catch {wm withdraw .matManager}
    
    set f .matManager 
    toplevel $f

    wm resizable $f 1 1
    wm geometry $f "1500x1000"
    wm title $f "材料属性定义" 
    
    catch {font create bigFont -family "微软雅黑" -size 11}
    catch {font create boldFont -family "微软雅黑" -size 12 -weight bold}
    catch {font create tableFont -family "微软雅黑" -size 11}
    
    # 主窗口自适应
    grid rowconfigure $f 0 -weight 1
    grid columnconfigure $f 0 -weight 1
    
    return $f
}

proc ::matManager::FocusMainWindow {} {
    if {![winfo exists .matManager]} { return }
    catch {wm deiconify .matManager}
    catch {raise .matManager}
    catch {focus -force .matManager}
}

proc ::matManager::MessageBox {args} {
    set result [tk_messageBox {*}$args]
    ::matManager::FocusMainWindow
    return $result
}

# ===== HyperMesh 左下角信息栏的静音封装 =====
# block_messages 压普通提示，hm_blockerrormessages 压报错——两者管的级别不同，
# 你在 fpcmesh.tcl:676 记过「block_messages 压不住 There are no valid elements
# on the screen 这个级别」。成对用法参 Drop.tcl:1743/1849 与 Drop.tcl:231-247。
#
# 用计数器支持嵌套：CreateGiveMatandPro 自己会静音，外层按钮也静音，
# 内层结束时不能把外层的静音一起解掉。
proc ::matManager::QuietBegin {{msg ""}} {
    variable quietDepth
    incr quietDepth
    if {$quietDepth == 1} {
        catch {*setoption block_messages=1}
        catch {hm_blockerrormessages 1}
    }
    if {$msg ne ""} {
        catch {hm_usermessage $msg}
    }
    catch {update idletasks}
}

proc ::matManager::QuietEnd {{msg ""}} {
    variable quietDepth
    incr quietDepth -1
    if {$quietDepth <= 0} {
        set quietDepth 0
        catch {*setoption block_messages=0}
        catch {hm_blockerrormessages 0}
    }
    # 收尾信息本身也要能显示，所以放在解封之后
    if {$msg ne ""} {
        catch {hm_usermessage $msg}
    }
    catch {update idletasks}
}

# 把一个按钮动作整段静音执行。无论 body 成功、报错还是 return，
# 都保证解封——否则一次异常会让信息栏永久静音，后面所有提示都看不到。
proc ::matManager::RunQuiet {msg body} {
    ::matManager::QuietBegin $msg
    set code [catch {uplevel 1 $body} result opts]
    ::matManager::QuietEnd
    if {$code == 1} {
        return -options $opts $result
    }
    return $result
}

proc ::matManager::readmatdict {materialdictepath} {
    if {![file exists $materialdictepath]} {
        puts "错误：文件 $materialdictepath 不存在！"
        return [dict create]
    }

    set material_dict [dict create]
    set filecontent [open $materialdictepath r]
    fconfigure $filecontent -encoding utf-8

    set firstline 1
    while {[gets $filecontent line] != -1} {
        # MaterialMapping.csv 带 UTF-8 BOM，只污染首行首字符。当前 key 取第4列所以侥幸没出错，
        # 但首行第1列会变成 BOM+"1"。这里显式剥掉，免得将来改列号时踩雷。
        if {$firstline} {
            set line [string trimleft $line \uFEFF]
            set firstline 0
        }
        set filecontent_line [string trim $line]
        if {$filecontent_line eq ""} {
            continue
        }
        
        set filecontent_rowcols [split $filecontent_line ","]
        
        if {[llength $filecontent_rowcols] < 4} {
            continue
        }
        
        set col3_value [string trim [lindex $filecontent_rowcols 2]]
        set col4_value [string trim [lindex $filecontent_rowcols 3]]
        
        if {$col3_value eq "" || $col4_value eq ""} {
            continue
        }
        
        # key 统一转小写，查找时不区分大小写
        dict set material_dict [string tolower $col4_value] $col3_value
    }
    
    close $filecontent
    return $material_dict
}

# 材料名归一化：忽略大小写、斜杠和空格差异（如 SUS304-3/4H 与 SUS304-34H、PET 与 pet）
proc ::matManager::normalizeMatName {name} {
    return [string tolower [string map {/ "" \\ "" " " ""} $name]]
}

# 在模型已有材料名列表中按归一化规则查找，返回模型中的实际材料名；找不到返回 ""
proc ::matManager::findModelMat {matname matnames} {
    set target [::matManager::normalizeMatName $matname]
    foreach n $matnames {
        if {[::matManager::normalizeMatName $n] eq $target} {
            return $n
        }
    }
    return ""
}

# 按材料名找 .inp 文件：先精确匹配，再按归一化名扫描目录；找不到返回 ""
proc ::matManager::findMatFile {matname} {
    set mat_path [file join $::matManager::materialepath "${matname}.inp"]
    if {[file exists $mat_path]} {
        return $mat_path
    }
    set target [::matManager::normalizeMatName $matname]
    foreach f [glob -nocomplain -directory $::matManager::materialepath *.inp] {
        if {[::matManager::normalizeMatName [file rootname [file tail $f]]] eq $target} {
            return $f
        }
    }
    return ""
}

# ============================================================================
# 组件命名规则解析（唯一权威实现，纯字符串逻辑、不碰 HyperMesh，可单独测试）
#
# 组件名按 "-" 切分，只用最后两段，前面几段是自由前缀：
#     <任意前缀...>-<截面段>-<材料段>
#
# 截面段 = 单元类型简写 + 可选 2 位数字厚度，**区分大小写**，简写必须大写：
#     R      C3D8R        SOLIDSECTION      不带数字
#     I      C3D8I        SOLIDSECTION      不带数字
#     TS     C3D4         SOLIDSECTION      不带数字
#     TM     C3D10M       SOLIDSECTION      不带数字
#     S+NN   S3/S4R       SHELLSECTION      必须 2 位数字，厚度=NN/100 mm（0.1mm -> S10）
#     SC+NN  SC6R/SC8R    SHELLSECTION      必须 2 位数字，厚度=NN/100 mm（0.02mm -> SC02）
#     M      M3D3/M3D4R   MEMBRANESECTION   只写 M、不带数字，厚度固定 0.001 mm
#
# 壳厚度的 2 位数字必须大于 0（'00' 判失败，不建零厚壳）。
#
# 材料段 = MaterialMapping.csv 第4列的简写，不区分大小写（查表前统一转小写）。
#
# 返回 dict：ok(0/1) reason section elemtype hasThickness thickness matkey key
# ============================================================================
proc ::matManager::parseCompName {compname} {
    set res [dict create ok 0 reason "" section "" elemtype "" \
                         hasThickness 0 thickness "" matkey "" key ""]

    set parts [split $compname "-"]
    if {[llength $parts] <= 2} {
        dict set res reason "组件命名不规范：至少需要 3 段（前缀-截面-材料）"
        return $res
    }

    set sectionpart [lindex $parts [expr {[llength $parts] - 2}]]
    dict set res matkey [string tolower [lindex $parts end]]

    # 整段必须是「字母+数字」且无多余字符；字母段原样保留，不做大小写折叠
    if {![regexp {^([A-Za-z]+)([0-9]*)$} $sectionpart -> key digits]} {
        dict set res reason "截面段 '$sectionpart' 格式非法：应为简写+可选2位数字"
        return $res
    }
    dict set res key $key

    if {![dict exists $::matManager::section_dict $key]} {
        # 大小写写错是最常见的失败原因，单独给一条能直接照着改的提示
        set upperkey [string toupper $key]
        if {[dict exists $::matManager::section_dict $upperkey]} {
            dict set res reason "截面简写 '$key' 大小写错误，应为 '$upperkey'（区分大小写）"
        } else {
            dict set res reason "截面简写 '$key' 不在字典中"
        }
        return $res
    }

    set section  [dict get $::matManager::section_dict  $key]
    set elemtype [dict get $::matManager::elemtype_dict $key]
    dict set res section  $section
    dict set res elemtype $elemtype

    set ndigit $::matManager::thicknessDigits

    if {$section eq "SOLIDSECTION"} {
        if {$digits ne ""} {
            dict set res reason "实体简写 '$key' 不应带数字，实为 '$sectionpart'"
            return $res
        }
        dict set res ok 1
        return $res
    }

    if {$section eq "MEMBRANESECTION"} {
        # 图中规则：膜单元只写 M，不带数字，厚度固定为默认值
        if {$digits ne ""} {
            dict set res reason "膜单元简写 'M' 不应带数字（厚度固定 $::matManager::membraneDefaultThickness mm），实为 '$sectionpart'"
            return $res
        }
        dict set res hasThickness 1
        dict set res thickness $::matManager::membraneDefaultThickness
        dict set res ok 1
        return $res
    }

    if {[string length $digits] != $ndigit} {
        dict set res reason "简写 '$key' 后应为 $ndigit 位数字，实为 '$digits'（如 0.1mm 写 ${key}10）"
        return $res
    }

    # 前导 0 不能让 scan 按八进制解释，用 %d 显式十进制
    scan $digits %d int_num
    # 厚度必须为正：'00' 会算出 0.0，属于无效属性，直接判失败而不是静默建出零厚壳
    if {$int_num <= 0} {
        dict set res reason "简写 '$key' 的厚度数字 '$digits' 无效：厚度必须大于 0"
        return $res
    }
    dict set res hasThickness 1
    dict set res thickness [expr {double($int_num) / $::matManager::thicknessDivisor}]
    dict set res ok 1
    return $res
}

proc ::matManager::AreElementTypesCompatible {expected actual} {
    if {$expected eq $actual} {
        return 1
    }
    if {[dict exists $::matManager::elemtypeVariants $expected] &&
        [lsearch -exact [dict get $::matManager::elemtypeVariants $expected] $actual] >= 0} {
        return 1
    }
    return 0
}

# 确保 HOURGLASS_CONTROL 属性存在并返回其 id。
# 原来「刷新（所有）」是先 *deletemark 删掉再重建：所有实体属性的 839 引用会指向已删除的
# 旧 id，而循环只给解析成功的组件重设，被跳过的组件（Ground、命名不规范、材料缺失）
# 就留下悬空引用。改为「不存在才建」，已存在时只补齐卡片值，不重建、不影响已有引用。
proc ::matManager::WriteUpdateValue {writer entity id args} {
    if {$writer eq {}} {return [*setvalue $entity id=$id {*}$args]}
    return [{*}$writer $entity $id {*}$args]
}
proc ::matManager::ensureHourglassProp {allpropname {writer {}}} {
    if {[lsearch -exact $allpropname "HOURGLASS_CONTROL"] == -1} {
        *createentity props cardimage=SECTION_CONTROLS includeid=0 name="HOURGLASS_CONTROL"
    }
    *createmark props 1 "HOURGLASS_CONTROL"
    set hgid [hm_getmark props 1]
    if {[llength $hgid] != 1} {
        error "HOURGLASS_CONTROL 属性未能创建或重名(取到 '$hgid')"
    }
    ::matManager::WriteUpdateValue $writer props $hgid STATUS=2 639=1
    ::matManager::WriteUpdateValue $writer props $hgid STATUS=2 829=ENHANCED
    ::matManager::WriteUpdateValue $writer props $hgid STATUS=2 2264=1
    ::matManager::WriteUpdateValue $writer props $hgid STATUS=2 4658=YES
    return $hgid
}

proc ::matManager::CreateGiveMatandPro {} {
    *createmark props 1 all
    set allpropids [hm_getmark props 1]

    set allpropname {}
    foreach propid $allpropids {
        set propname [hm_getvalue props id=$propid  dataname=name]
        lappend allpropname $propname
    }

    set HOURGLASSid [::matManager::ensureHourglassProp $allpropname]

    set matdict [::matManager::readmatdict $::matManager::materialdictepath]

    *clearmarkall
    *createmark comps 1 all
    set allcomplist [hm_getmark comps 1]
    set okcount 0
    set failcount 0
    
    ::matManager::QuietBegin "属性/材料处理中"
    # QuietBegin 之后到 QuietEnd 之间不能有未捕获的错误泄漏出去，否则信息栏会
    # 永久静音（现象是「什么都不报」，很难查）。主体整段包进 catch，
    # 出错也先解封再把错误抛出去。
    set __rc [catch {
    
    *clearmarkall	
    *createmark materials 1 all
    set allmaterialids [hm_getmark materials 1]
    set allmaterialnames {}
    foreach allmaterialid $allmaterialids { 
        set allmaterialname [hm_getvalue materials id=$allmaterialid dataname=name]
        lappend allmaterialnames $allmaterialname
    }
    
    foreach comp_id $allcomplist {
        set compname [hm_getvalue comps id=$comp_id dataname=name]
        if {$compname != "Ground" } {
            set nameinfo [::matManager::parseCompName $compname]
            if {[dict get $nameinfo ok]} {
                set section [dict get $nameinfo section]
                set current_comp_ok 1
                # 属性建不出来时不能继续往下赋材料，否则 proid 会是上一轮的残留值
                if {[catch {
                    if {[lsearch -exact $allpropname $compname] == -1} {
                        *createentity props cardimage=$section includeid=0 name=$compname
                    }
                    *createmark properties 1 $compname
                    set proid [hm_getmark properties 1]
                    if {[llength $proid] != 1} {
                        error "属性 $compname 未能创建或重名(取到 '$proid')"
                    }

                    if {[dict get $nameinfo hasThickness]} {
                        #厚度
                        *setvalue props id=$proid STATUS=1 111=[dict get $nameinfo thickness]
                    }
                    if {$section eq "SOLIDSECTION"} {
                        #沙漏
                        *setvalue props id=$proid STATUS=2 838=1
                        *setvalue props id=$proid STATUS=2 839={props $HOURGLASSid}
                    }
                } __secmsg]} {
                    puts "組件 $compname 属性创建失败: $__secmsg"
                    set current_comp_ok 0
                }

                if {$current_comp_ok} {
                    set simplematname [dict get $nameinfo matkey]
                    if {[dict exists $matdict $simplematname]} {
                        set allmatname [dict get $matdict $simplematname]
                        set actualmatname [::matManager::findModelMat $allmatname $allmaterialnames]
                        if {$actualmatname eq ""} {
                            set mat_path [::matManager::findMatFile $allmatname]

                            if {$mat_path eq ""} {
                                puts "材料文件 ${allmatname}.inp 不存在！"
                                set current_comp_ok 0
                            } else {
                                *feinputpreserveincludefiles
                                *createstringarray 8 "Abaqus " "Explicit " "LOADCOLS_DISPLAY_SKIP " "SYSTCOLS_DISPLAY_SKIP " \
                                    "PRIMITIVES_DISPLAY_SKIP " "CROSSSECTION_DISPLAY_SKIP " "CONTACTSURF_DISPLAY_SKIP " \
                                    "IMPORT_MATERIAL_METADATA "
                                *feinputwithdata2 "\#abaqus\\abaqus" "$mat_path" 0 0 0 0 0 1 8 1 0

                                # 重读模型材料列表，取导入后的实际材料名（.inp 内部 NAME 可能与文件名大小写不同）
                                *createmark materials 1 all
                                set allmaterialids [hm_getmark materials 1]
                                set allmaterialnames {}
                                foreach allmaterialid $allmaterialids {
                                    lappend allmaterialnames [hm_getvalue materials id=$allmaterialid dataname=name]
                                }
                                set actualmatname [::matManager::findModelMat $allmatname $allmaterialnames]
                                if {$actualmatname eq ""} {
                                    puts "导入 $mat_path 后未在模型中找到材料 $allmatname！"
                                    set current_comp_ok 0
                                }
                            }
                        }

                        if {$current_comp_ok} {
                            *createmark properties 1 $compname
                            set proid [hm_getmark properties 1]

                            *createmark mats 1 $actualmatname
                            set matid [hm_getmark mats 1]
                            *setvalue props id=$proid materialid={mats $matid}

                            set compid [hm_getvalue comps name=$compname dataname=id]
                            *setvalue comps id=$compid propertyid={props $proid}

                            incr okcount
                        } else {
                            incr failcount
                        }
                    } else {
                        puts "警告：字典matdict中不存在材料$simplematname"
                        incr failcount
                    }
                } else {
                    incr failcount
                }
            } else {
                puts "組件 $compname [dict get $nameinfo reason]"
                incr failcount
            }
        }
    }
    } __msg __opts]
    ::matManager::QuietEnd "已完成 $okcount 个組件,失敗$failcount"
    if {$__rc == 1} {
        return -options $__opts $__msg
    }
}

proc ::matManager::EnsureEntityCardImage {entity id expected {writer {}}} {
    set actual [::matManager::ReadTableParameter $entity $id cardimage]
    if {$actual ne $expected} {
        # 修改原对象的卡片类型，保留 ID 及既有引用；不删除共享属性/材料。
        if {[catch {::matManager::WriteUpdateValue $writer $entity $id cardimage=$expected} message options]} {
            return -options $options "$entity ID=$id 更新 cardimage 为 $expected 失败：$message"
        }
        set actual [::matManager::ReadTableParameter $entity $id cardimage]
        if {$actual ne $expected} {
            error "$entity ID=$id 更新后 cardimage 不一致（实际：$actual，预设：$expected）"
        }
    }
    return $id
}

proc ::matManager::UpdateGiveMatandPro {compname {writer {}} {hourglassForSolidsOnly 0}} {
    *createmark props 1 all
    set allpropids [hm_getmark props 1]
    
    set allpropname {}
    foreach propid $allpropids {
        set propname [hm_getvalue props id=$propid  dataname=name]
        lappend allpropname $propname
    }

    # 落球流程显式要求仅实体处理沙漏；默认仍兼容独立工具和三杆的调用。
    set HOURGLASSid {}
    set needsHourglass [expr {!$hourglassForSolidsOnly}]
    if {$hourglassForSolidsOnly} {
        set parsed [::matManager::parseCompName $compname]
        set needsHourglass [expr {[dict get $parsed ok] && [dict get $parsed section] eq "SOLIDSECTION"}]
    }
    if {$needsHourglass} {set HOURGLASSid [::matManager::ensureHourglassProp $allpropname $writer]}

    set matdict	[::matManager::readmatdict $::matManager::materialdictepath]

    *clearmarkall	
    *createmark materials 1 all
    set allmaterialids [hm_getmark materials 1]
    set allmaterialnames {}
    foreach allmaterialid $allmaterialids { 
        set allmaterialname [hm_getvalue materials id=$allmaterialid dataname=name]
        lappend allmaterialnames $allmaterialname
    }
    
    if {$compname != "Ground" } {
        set nameinfo [::matManager::parseCompName $compname]
        if {[dict get $nameinfo ok]} {
            set section [dict get $nameinfo section]
            set secok 1
            # 属性没建成就不能往下赋材料，否则 proid 为空或是上一次的残留
            if {[catch {
                if {[lsearch -exact $allpropname $compname] == -1} {
                    *createentity props cardimage=$section includeid=0 name=$compname
                }
                *createmark properties 1 $compname
                set proid [hm_getmark properties 1]
                if {[llength $proid] != 1} {
                    error "属性 $compname 未能创建或重名(取到 '$proid')"
                }
                ::matManager::EnsureEntityCardImage props $proid $section $writer

                if {[dict get $nameinfo hasThickness]} {
                    #厚度
                    ::matManager::WriteUpdateValue $writer props $proid STATUS=1 111=[dict get $nameinfo thickness]
                }
                #沙漏：只有实体需要，壳/膜不设（与「刷新（所有）」保持一致）
                if {$section eq "SOLIDSECTION"} {
                    ::matManager::WriteUpdateValue $writer props $proid STATUS=2 838=1
                    ::matManager::WriteUpdateValue $writer props $proid STATUS=2 "839=[list props $HOURGLASSid]"
                }
            } __secmsg __secopts]} {
                return -options $__secopts "组件 $compname 属性刷新失败：$__secmsg"
            }

            set simplematname [dict get $nameinfo matkey]
            if {!$secok} {
                # 属性都没建成，跳过材料赋予
            } elseif {[dict exists $matdict $simplematname]} {
                set allmatname [dict get $matdict $simplematname]
                set matok 1
                set actualmatname [::matManager::findModelMat $allmatname $allmaterialnames]
                if {$actualmatname eq ""} {
                    set mat_path [::matManager::findMatFile $allmatname]

                    if {$mat_path eq ""} {
                        puts "材料文件 ${allmatname}.inp 不存在！"
                        set matok 0
                    } else {
                        *feinputpreserveincludefiles
                        *createstringarray 8 "Abaqus " "Explicit " "LOADCOLS_DISPLAY_SKIP " "SYSTCOLS_DISPLAY_SKIP " \
                            "PRIMITIVES_DISPLAY_SKIP " "CROSSSECTION_DISPLAY_SKIP " "CONTACTSURF_DISPLAY_SKIP " \
                            "IMPORT_MATERIAL_METADATA "
                        *feinputwithdata2 "\#abaqus\\abaqus" "$mat_path" 0 0 0 0 0 1 8 1 0

                        # 重读模型材料列表，取导入后的实际材料名
                        *createmark materials 1 all
                        set allmaterialids [hm_getmark materials 1]
                        set allmaterialnames {}
                        foreach allmaterialid $allmaterialids {
                            lappend allmaterialnames [hm_getvalue materials id=$allmaterialid dataname=name]
                        }
                        set actualmatname [::matManager::findModelMat $allmatname $allmaterialnames]
                        if {$actualmatname eq ""} {
                            puts "导入 $mat_path 后未在模型中找到材料 $allmatname！"
                            set matok 0
                        }
                    }
                }

                if {$matok} {
                    *createmark properties 1 $compname
                    set proid [hm_getmark properties 1]

                    *createmark mats 1 $actualmatname
                    set matid [hm_getmark mats 1]
                    if {[llength $matid] != 1} { error "材料 $actualmatname 未能唯一确定（ID：$matid）" }
                    ::matManager::EnsureEntityCardImage mats $matid ABAQUS_MATERIAL $writer
                    ::matManager::WriteUpdateValue $writer props $proid "materialid=[list mats $matid]"

                    set compid [hm_getvalue comps name=$compname dataname=id]
                    ::matManager::WriteUpdateValue $writer comps $compid "propertyid=[list props $proid]"
                }
            } else {
                puts "警告：字典matdict中不存在材料$simplematname"
            }
        } else {
            puts "組件 $compname [dict get $nameinfo reason]"
        }
    }
}

proc ::matManager::ReadTableParameter {entity id attr} {
    if {[catch {hm_getvalue $entity id=$id dataname=$attr} value options]} {
        return -options $options "$entity ID=$id 无法读取参数 $attr：$value"
    }
    return $value
}

proc ::matManager::updateStringData { compidList {readElemtype 1} } {
    set MatProListString {}
    if {[llength $compidList]==0} {
        return [list [list "空" "空" "空" "空" ""]]
    } else {
        foreach compid $compidList {
            set comp_name [::matManager::ReadTableParameter comps $compid name]
            # 流程版只对参与检查的组件启用严格读取；独立工具默认展示行为不变。
            set strictReads [expr {[info exists ::matManager::StrictCheckReads] && $::matManager::StrictCheckReads}]
            if {$strictReads && [info exists ::matManager::StrictCheckComponentNames]} {
                set strictReads [expr {[lsearch -exact $::matManager::StrictCheckComponentNames $comp_name] >= 0}]
            }
            if { $comp_name != "Ground" && $comp_name != "BEAM" } {
                # 获取材料名称
                set comp_matname "无"
                if {[catch {
                    set comp_propid [::matManager::ReadTableParameter comps $compid propertyid]
                    if {$comp_propid != 0} {
                        set comp_matid [::matManager::ReadTableParameter props $comp_propid materialid]
                        if {$comp_matid != 0} {
                            set comp_matname [::matManager::ReadTableParameter mats $comp_matid name]
                        }
                    }
                } message options] && $strictReads} {
                    return -options $options "$comp_name：$message"
                }
                
                # 获取單元類型
                if {$readElemtype} {
                set comp_elemtype "未知"
                if {[catch {
                    # 原来用 hm_getvalue comps dataname=elements 取回整个组件的单元 id 列表，
                    # 只为了 lindex 0。大模型上这一步就是「更新表显示」和不一致检测卡顿的来源。
                    # 改用 mark + hm_marklength 判空（Tetmesh.tcl 里大量先例），
                    # 组件名走 "by collector name"，与本文件其它处的 "by comp" 同族。
                    *createmark elems 1 "by collector name" $comp_name
                    if {[hm_marklength elems 1] > 0} {
                        set comp_firstelem [lindex [hm_getmark elems 1] 0]
                        set comp_elemcfg  [::matManager::ReadTableParameter elems $comp_firstelem config]
                        set comp_elemtypeID [::matManager::ReadTableParameter elems $comp_firstelem type]
                        # 必须按 (config,type) 组合查，只用 type 会把 S4R 壳认成 C3D8R。
                        # 注意这里只看首单元：混合网格（quad+tria）下会失真，
                        # 要看全部组合用「深度扫描单元类型」按钮。
                        set comp_elemtype [::matManager::elemTypeName $comp_elemcfg $comp_elemtypeID]
                    }
                } message options] && $strictReads} {
                    return -options $options "$comp_name 无法读取单元参数：$message"
                }
                } else {
                    set comp_elemtype {暂不读取}
                }
                
                # 获取單元厚度
                set elemthickness "无"
                if {[catch {
                    set comp_propid [::matManager::ReadTableParameter comps $compid propertyid]
                    if {$comp_propid != 0} {
                        set comp_propcardimage [::matManager::ReadTableParameter props $comp_propid cardimage]
                        if {$comp_propcardimage == "MEMBRANESECTION" || $comp_propcardimage == "SHELLSECTION"} {
                            set elemthickness [::matManager::ReadTableParameter props $comp_propid thickness]
                        }
                    }
                } message options] && $strictReads} {
                    return -options $options "$comp_name：$message"
                }
                
                set matpro_info [list $comp_name $comp_matname $comp_elemtype $elemthickness $compid]
                lappend MatProListString $matpro_info
            }
        }
    }
    return $MatProListString 
}

# 表格自适应列宽
proc ::matManager::resize_table_columns {table win} {
    if {![winfo exists $table]} {return}
    set tw [winfo width $table]
    if {$tw <= 1} {return}   ;# 窗口尚未完成布局，等 <Configure> 再触发

    set ncols 4
    set base [expr {$tw / $ncols}]
    # 前 3 列等宽，最后一列吃掉整除余数并设为可伸缩，确保总宽正好等于表格宽度
    set last [expr {$tw - $base * ($ncols - 1)}]

    $table column 0 -width $base -anchor center -stretch 0
    $table column 1 -width $base -anchor center -stretch 0
    $table column 2 -width $base -anchor center -stretch 0
    $table column 3 -width $last -anchor center -stretch 1
}

# ========== 表格填充与搜索过滤 ==========

proc ::matManager::populateTable {data} {
    set table $::matManager::table
    if {![winfo exists $table]} {return}
    foreach row [$table children {}] { $table delete $row }
    set ::matManager::itemToComp {}
    foreach item $data {
        lassign $item comp_name mater_name elemtype elemthickness compid
        set rowid [$table insert {} end -values [list $comp_name $mater_name $elemtype $elemthickness]]
        dict set ::matManager::itemToComp $rowid $compid
    }
}

# 通过表格行绑定的组件ID反查“当前实时组件名”（改名后仍准确）；
# 找不到映射或组件已删除时，回退到表格显示的名字。
proc ::matManager::liveCompNameForItem {selectedItem} {
    if {[dict exists $::matManager::itemToComp $selectedItem]} {
        set cid [dict get $::matManager::itemToComp $selectedItem]
        if {$cid ne ""} {
            set nm ""
            if {![catch {set nm [hm_getvalue comps id=$cid dataname=name]}] && $nm ne ""} {
                return $nm
            }
        }
    }
    return [lindex [$::matManager::table item $selectedItem -values] 0]
}

proc ::matManager::filterAndPopulate {} {
    set table $::matManager::table
    if {![winfo exists $table]} {return}
    set keyword [string trim [$::matManager::searchEntry get]]
    if {$keyword eq ""} {
        ::matManager::populateTable $::matManager::allTableData
        return
    }
    set keyword [string tolower $keyword]
    set filtered {}
    foreach item $::matManager::allTableData {
        lassign $item comp_name mater_name
        if {[string match "*$keyword*" [string tolower $comp_name]] ||
            [string match "*$keyword*" [string tolower $mater_name]]} {
            lappend filtered $item
        }
    }
    ::matManager::populateTable $filtered
}

proc ::matManager::reloadAllData {{readElemtype 1}} {
    *createmark comps 1 all
    set allcompidlist [hm_getmark comps 1]
    set ::matManager::allTableData [::matManager::updateStringData $allcompidlist $readElemtype]
    ::matManager::filterAndPopulate
}

# 只刷新指定组件所在的行，其余行原样保留。
# 「选择行」类操作用这个而不是 reloadAllData：
#   1) 没改动的组件不必重读，大模型上差别很明显；
#   2) 深度扫描写回表里的多类型串（如 "C3D8R，C3D6"）不会被整表重读冲掉。
# 刷新后重新选中这些行，方便对同一批组件连续操作。
proc ::matManager::refreshRowsForComps {compids {readElemtype 1}} {
    if {[llength $compids] == 0} {
        return
    }

    # 新数据按 compid 建索引
    set fresh [dict create]
    foreach row [::matManager::updateStringData $compids $readElemtype] {
        set cid [lindex $row 4]
        if {$cid ne ""} {
            dict set fresh $cid $row
        }
    }

    set newdata {}
    foreach row $::matManager::allTableData {
        set cid [lindex $row 4]
        if {$cid ne "" && [dict exists $fresh $cid]} {
            lappend newdata [dict get $fresh $cid]
            dict unset fresh $cid
        } else {
            lappend newdata $row
        }
    }
    # 原表里没有的（比如刚建的组件）追加到末尾，不静默丢掉
    dict for {cid row} $fresh {
        lappend newdata $row
    }

    set ::matManager::allTableData $newdata
    ::matManager::filterAndPopulate

    # populateTable 重建了行，旧 item 已失效；按 compid 找回并重新选中
    set toselect {}
    dict for {rowid cid} $::matManager::itemToComp {
        if {[lsearch -exact $compids $cid] >= 0} {
            lappend toselect $rowid
        }
    }
    if {[llength $toselect] > 0} {
        catch {$::matManager::table selection set $toselect}
    }
}

# ========== 单元格选择与复制 ==========

# 记录右键点击的单元格并弹出菜单
proc ::matManager::showPopup {table X Y popup} {
    # 计算相对于表格的坐标
    set x [expr {$X - [winfo rootx $table]}]
    set y [expr {$Y - [winfo rooty $table]}]
    
    # 识别行和列（identify item 返回行ID，identify column 返回 "#N"）
    set item [$table identify item $x $y]
    set col  [$table identify column $x $y]
    
    if {$item eq "" || $col eq ""} {return}
    
    # 记录单元格位置（用于复制）
    set ::matManager::clickedItem $item
    set ::matManager::clickedColumn $col
    
    # 自动选中该行（方便观察，但不影响复制）
    $table selection set $item
    
    # 弹出菜单
    tk_popup $popup $X $Y
}

# 复制记录的单元格内容
proc ::matManager::copyClickedCell {} {
    set table $::matManager::table
    if {![winfo exists $table]} {return}
    
    set item $::matManager::clickedItem
    set col  $::matManager::clickedColumn
    
    if {$item eq "" || $col eq ""} {return}
    
    # identify column 返回的是显示列号 "#1" "#2" ...，需转换为 0 基索引
    if {![regexp {^#(\d+)$} $col -> colNum]} {return}
    set colIndex [expr {$colNum - 1}]
    if {$colIndex < 0} {return}
    
    set values [$table item $item -values]
    if {[llength $values] > $colIndex} {
        set text [lindex $values $colIndex]
        clipboard clear
        clipboard append $text
        hm_usermessage "已复制: $text"
    }
}

# 左键点击时记录所在单元格（供 Ctrl+C 使用）
proc ::matManager::recordClickedCell {table x y} {
    # 注意：这里用的是控件相对坐标 %x %y，无需再减去 rootx/rooty
    set item [$table identify item $x $y]
    set col  [$table identify column $x $y]
    if {$item eq "" || $col eq ""} {return}
    set ::matManager::clickedItem $item
    set ::matManager::clickedColumn $col
}

# 左键点击：切换该行选中状态（点击选中，再次点击取消高亮），其它行选择保持不变
# 同时记录所在单元格，供 Ctrl+C 复制使用
proc ::matManager::toggleRowSelection {table x y} {
    # 默认点击行为会让表格获得焦点；我们 break 掉默认行为，需手动补回，
    # 否则鼠标滚轮（MouseWheel 发给有焦点的控件）会失效
    focus $table
    set item [$table identify item $x $y]
    if {$item ne ""} {
        set col [$table identify column $x $y]
        if {$col ne ""} {
            set ::matManager::clickedItem $item
            set ::matManager::clickedColumn $col
        }
        if {[lsearch -exact [$table selection] $item] >= 0} {
            $table selection remove $item
        } else {
            $table selection add $item
        }
    }
    # 阻止 treeview 默认的点击行为（默认会清空其它选择且无法取消本行）
    return -code break
}

# Ctrl+C 复制当前点击列的内容（多选时复制该列所有选中行，换行分隔）
proc ::matManager::copyActiveCell {table} {
    if {![winfo exists $table]} {return}
    set col $::matManager::clickedColumn
    if {$col eq ""} {return}
    if {![regexp {^#(\d+)$} $col -> colNum]} {return}
    set colIndex [expr {$colNum - 1}]
    if {$colIndex < 0} {return}

    # 优先复制选中行在该列的值；若无选中则复制最后点击的那一格
    set selection [$table selection]
    if {[llength $selection] == 0} {
        set selection [list $::matManager::clickedItem]
    }
    set texts {}
    foreach item $selection {
        if {$item eq ""} {continue}
        set values [$table item $item -values]
        if {[llength $values] > $colIndex} {
            lappend texts [lindex $values $colIndex]
        }
    }
    if {[llength $texts] > 0} {
        clipboard clear
        clipboard append [join $texts \n]
        hm_usermessage "已复制 [llength $texts] 项: [lindex $texts 0]"
    }
}

# Ctrl+C 批量复制选中行的组件名（保持不变）
proc ::matManager::copySelectedComponentNames {table} {
    if {![winfo exists $table]} {return}
    set selection [$table selection]
    if {[llength $selection] == 0} {return}
    set names {}
    foreach item $selection {
        set values [$table item $item -values]
        if {[llength $values] > 0} {
            lappend names [lindex $values 0]
        }
    }
    if {[llength $names] > 0} {
        clipboard clear
        clipboard append [join $names \n]
        hm_usermessage "已复制 [llength $names] 个组件名"
    }
}

# 标记组件内指定构型的单元。
# 先按组件取全集，再与全模型构型标记求交，避免把混合网格中的其它单元
# 一起传给阶次转换命令。
proc ::matManager::markCompElementsByConfig {compname config} {
    *createmark elems 1 "by collector name" $compname
    *createmark elems 2 "by config type" 0 $config
    *markintersection elems 1 elems 2
    return [hm_marklength elems 1]
}

# 按组件名更新其单元类型（供“更新单元类型（所有）/（选择行）”复用）
proc ::matManager::updateElemtypeForComp {compname} {
    # 无单元的组件（如仅含几何）直接跳过，避免 createmark 报错中断循环。
    # 用 mark 计数而不是取回整个单元列表，省掉大组件上的无谓开销。
    set elemcount 0
    catch {
        *createmark elems 1 "by comp" $compname
        set elemcount [hm_marklength elems 1]
    }
    if {$elemcount == 0} {
        return
    }

    if {$compname == "Ground" } {
        *createmark elems 1 "by comp" $compname
        *elementtype 103 5
        *elementtype 104 5
        *elementsettypes 1
        return
    }

    set nameinfo [::matManager::parseCompName $compname]
    if {![dict get $nameinfo ok]} {
        puts "$compname [dict get $nameinfo reason]"
        return
    }

    set elemtype [dict get $nameinfo elemtype]
    if { $elemtype == "C3D8R"} {
        #hex8
        *createmark elems 1 "by comp" $compname
        *elementtype 208 7
        *elementsettypes 1
    } elseif { $elemtype == "C3D8I" } {
        #hex8
        *createmark elems 1 "by comp" $compname
        *elementtype 206 1
        *elementtype 208 5
        *elementsettypes 1
    } elseif { $elemtype == "C3D10M" } {
        # tetra10：只对组件内的 tetra4 升阶，避免混合网格导致转换失败
        set tetra4count [::matManager::markCompElementsByConfig $compname tetra4]
        if {$tetra4count > 0} {
            # 按 HyperMesh 标准示例：投影到几何；无几何时使用推断表面
            if {[catch {*orderchangetosecond 1 1 1} __ordmsg]} {
                return -code error "$compname 升阶(orderchangetosecond)失败: $__ordmsg"
            }
        }
        set tetra10count [::matManager::markCompElementsByConfig $compname tetra10]
        if {$tetra10count > 0} {
            *elementtype 210 3
            *elementsettypes 1
        }
    } elseif { $elemtype == "C3D4" } {
        # tetra4：只对组件内的 tetra10 降阶，避免混合网格导致转换失败
        set tetra10count [::matManager::markCompElementsByConfig $compname tetra10]
        if {$tetra10count > 0} {
            if {[catch {*orderchangetofirst 1} __ordmsg]} {
                return -code error "$compname 降阶(orderchangetofirst)失败: $__ordmsg"
            }
        }
        set tetra4count [::matManager::markCompElementsByConfig $compname tetra4]
        if {$tetra4count > 0} {
            *elementtype 204 1
            *elementsettypes 1
        }
    } elseif { $elemtype == "S4R" } {
        #quad4 tria3
        *createmark elems 1 "by comp" $compname
        *elementtype 103 7
        *elementtype 104 7
        *elementsettypes 1
    } elseif { $elemtype == "M3D4R" } {
        *createmark elems 1 "by comp" $compname
        *elementtype 104 4
        *elementtype 103 4
        *elementsettypes 1
    } elseif { $elemtype == "SC8R" } {
        #hex8
        *createmark elems 1 "by comp" $compname
        *elementtype 206 8
        *elementtype 208 17
        *elementsettypes 1
    } else {
        puts "单元类型不存在"
    }
}

# 在独立窗口中显示不一致组件列表（不影响主表格，无需二次刷新恢复）
proc ::matManager::showInconsistentWindow {rows} {
    set w .matInconsistent
    catch {destroy $w}
    toplevel $w
    wm title $w "单元类型/材料不一致检测结果"
    wm geometry $w "1100x600"
    grid rowconfigure $w 0 -weight 1
    grid columnconfigure $w 0 -weight 1

    set vs [ttk::scrollbar $w.vs -orient vertical]
    set tv [ttk::treeview $w.tv -show headings -yscrollcommand "$vs set" \
            -columns {Name Material GridType Thickness Reason} -style Custom.Treeview]
    $vs configure -command "$tv yview"

    $tv heading Name -text "组件名"
    $tv heading Material -text "材料名"
    $tv heading GridType -text "网格类型"
    $tv heading Thickness -text "厚度"
    $tv heading Reason -text "不一致原因"
    $tv column Name -width 260 -anchor center
    $tv column Material -width 200 -anchor center
    $tv column GridType -width 110 -anchor center
    $tv column Thickness -width 90 -anchor center
    $tv column Reason -width 360 -anchor w

    foreach r $rows {
        $tv insert {} end -values $r
    }

    grid $tv -row 0 -column 0 -sticky nsew
    grid $vs -row 0 -column 1 -sticky ns

    # ---------- 复制交互：右键菜单(复制单元格/整行/全部) + Ctrl+C ----------
    set popup [menu $tv.popup -tearoff 0]
    $popup add command -label "复制单元格" -command [list ::matManager::incCopyCell $tv]
    $popup add command -label "复制组件名"   -command [list ::matManager::incCopyComponentNames $tv]
    $popup add command -label "复制整行"   -command [list ::matManager::incCopyRow $tv]
    $popup add separator
    $popup add command -label "复制全部(含表头)" -command [list ::matManager::incCopyAll $tv]

    # 左键：记录点击的单元格(供 Ctrl+C 用)，保留默认选择行为
    bind $tv <Button-1> [list ::matManager::incRecordCell $tv %x %y]
    # 右键：记录单元格 + 选中该行 + 弹菜单
    bind $tv <Button-3> [list ::matManager::incShowPopup $tv %X %Y %x %y $popup]
    bind $tv <Button-2> [list ::matManager::incShowPopup $tv %X %Y %x %y $popup]
    # Ctrl+C：复制选中行在点击列的值(多选换行分隔)
    bind $tv <Control-Key-c> [list ::matManager::incCopyCell $tv]

    set info [label $w.info -text "共发现 [llength $rows] 个不一致组件（右键或 Ctrl+C 可复制）" -font bigFont]
    grid $info -row 1 -column 0 -columnspan 2 -pady 6 -sticky w
}

# 记录不一致窗口中点击的单元格(行/列)
proc ::matManager::incRecordCell {tv x y} {
    set item [$tv identify item $x $y]
    set col  [$tv identify column $x $y]
    if {$item eq "" || $col eq ""} {return}
    set ::matManager::incClickedItem $item
    set ::matManager::incClickedColumn $col
}

# 右键：记录单元格、选中该行、弹出菜单
proc ::matManager::incShowPopup {tv X Y x y popup} {
    set item [$tv identify item $x $y]
    set col  [$tv identify column $x $y]
    if {$item ne "" && $col ne ""} {
        set ::matManager::incClickedItem $item
        set ::matManager::incClickedColumn $col
        if {[lsearch -exact [$tv selection] $item] < 0} {
            $tv selection set $item
        }
    }
    tk_popup $popup $X $Y
}

# 复制点击列的值：有选中行则复制所有选中行该列(换行分隔)，否则复制最后点击的那一格
proc ::matManager::incCopyCell {tv} {
    if {![winfo exists $tv]} {return}
    set col $::matManager::incClickedColumn
    if {$col eq "" || ![regexp {^#(\d+)$} $col -> colNum]} {return}
    set colIndex [expr {$colNum - 1}]
    if {$colIndex < 0} {return}
    set selection [$tv selection]
    if {[llength $selection] == 0} {
        set selection [list $::matManager::incClickedItem]
    }
    set texts {}
    foreach item $selection {
        if {$item eq ""} {continue}
        set values [$tv item $item -values]
        if {[llength $values] > $colIndex} {
            lappend texts [lindex $values $colIndex]
        }
    }
    if {[llength $texts] > 0} {
        clipboard clear
        clipboard append [join $texts \n]
        hm_usermessage "已复制 [llength $texts] 项"
    }
}

# 复制所选行的组件名（第1列）；未选行时复制最后右键点击的那一行
proc ::matManager::incCopyComponentNames {tv} {
    if {![winfo exists $tv]} {return}
    set selection [$tv selection]
    if {[llength $selection] == 0 && $::matManager::incClickedItem ne ""} {
        set selection [list $::matManager::incClickedItem]
    }
    if {[llength $selection] == 0} {return}

    set names {}
    foreach item $selection {
        set values [$tv item $item -values]
        if {[llength $values] > 0 && [lindex $values 0] ne ""} {
            lappend names [lindex $values 0]
        }
    }
    if {[llength $names] == 0} {return}

    clipboard clear
    clipboard append [join $names \n]
    hm_usermessage "已复制 [llength $names] 个组件名"
}
# 复制整行(所有选中行；各列以制表符分隔，便于粘到Excel)
proc ::matManager::incCopyRow {tv} {
    if {![winfo exists $tv]} {return}
    set selection [$tv selection]
    if {[llength $selection] == 0 && $::matManager::incClickedItem ne ""} {
        set selection [list $::matManager::incClickedItem]
    }
    if {[llength $selection] == 0} {return}
    set lines {}
    foreach item $selection {
        lappend lines [join [$tv item $item -values] "\t"]
    }
    clipboard clear
    clipboard append [join $lines \n]
    hm_usermessage "已复制 [llength $lines] 行"
}

# 复制全部行(含表头；制表符分隔，直接粘到Excel成表)
proc ::matManager::incCopyAll {tv} {
    if {![winfo exists $tv]} {return}
    set lines {}
    # 表头
    set header {}
    foreach c [$tv cget -columns] {
        lappend header [$tv heading $c -text]
    }
    lappend lines [join $header "\t"]
    foreach item [$tv children {}] {
        lappend lines [join [$tv item $item -values] "\t"]
    }
    clipboard clear
    clipboard append [join $lines \n]
    hm_usermessage "已复制全部 [expr {[llength $lines]-1}] 行(含表头)"
}

# 检测“组件名隐含的材料/单元类型/厚度”与实际值是否一致
# 不一致的行直接弹独立窗口显示，不改动主表格
#
# deepScan=1（默认）时单元类型走深度扫描（逐单元，慢但对混合网格准确）；
# 传 0 则用首单元快速采样，混合网格会漏报。
proc ::matManager::detectInconsistent {{deepScan 1}} {
    # 单元类型这一列后面会被逐行覆盖，所以先按 0 刷（不付首单元采样的开销）
    ::matManager::reloadAllData [expr {$deepScan ? 0 : 1}]
    set matdict [::matManager::readmatdict $::matManager::materialdictepath]

    set inconsistent {}
    foreach row $::matManager::allTableData {
        set comp_name  [lindex $row 0]
        set mater_name [lindex $row 1]
        set gridtype   [lindex $row 2]
        set thickness  [lindex $row 3]

        if {$comp_name eq "" || $comp_name eq "空" || $comp_name eq "Ground"} {
            continue
        }

        if {$deepScan} {
            # 混合网格下首单元采样会失真，这里拿组件内出现过的全部类型
            if {[catch {
                lassign [::matManager::scanCompElemTypes $comp_name] gridtype __n __unk
                if {$__n == 0} { set gridtype "无单元" }
            } __dsmsg]} {
                puts "组件 $comp_name 单元类型扫描失败: $__dsmsg"
                set gridtype "扫描失败"
            }
        }

        set nameinfo [::matManager::parseCompName $comp_name]
        if {![dict get $nameinfo ok]} {
            lappend inconsistent [list $comp_name $mater_name $gridtype $thickness \
                                       [dict get $nameinfo reason]]
            continue
        }

        set simplematname [dict get $nameinfo matkey]

        set reasons {}

        # 材料一致性：组件名最后一段经字典映射后的材料名，应与表中“材料名”一致
        if {[dict exists $matdict $simplematname]} {
            set expectedMat [dict get $matdict $simplematname]
            if {[::matManager::normalizeMatName $expectedMat] ne [::matManager::normalizeMatName $mater_name]} {
                lappend reasons "材料应为 $expectedMat"
            }
        } else {
            lappend reasons \
                "组件材料$simplematname不存在于材料映射表中，请在 Mat/MaterialMapping.csv 中补充映射"
        }

        # 单元类型一致性：允许同一简写下的低阶/三角变体（如 S 既可 S4R 也可 S3）。
        # gridtype 可能是深度扫描写回的多类型串（"C3D8R，C3D6"），逐个判而不是整串比。
        set expectedElem [dict get $nameinfo elemtype]
        set badtypes {}
        set hasUnknownType 0
        if {$gridtype eq "无单元"} {
            # 纯几何组件，没有单元可判，不算类型不一致
        } else {
            foreach gt [split $gridtype "，"] {
                set gt [string trim $gt]
                if {$gt eq "" || $gt eq "暂不读取"} { continue }
                if {![::matManager::AreElementTypesCompatible $expectedElem $gt]} {
                    lappend badtypes $gt
                    if {[string match "未知(*" $gt]} {
                        set hasUnknownType 1
                    }
                }
            }
        }
        if {[llength $badtypes] > 0} {
            if {$hasUnknownType} {
                # 认不出的 (config,type) 组合会带出原始值：要么单元类型压根没设过，
                # 要么该组合需要补进 elemtypeByConfigType 表。
                lappend reasons \
                    "组件的单元类型不匹配：命名要求 $expectedElem，实际为 [join $badtypes "、"]（未在识别表中）"
            } else {
                lappend reasons \
                    "组件的单元类型不匹配：命名要求 $expectedElem，实际为 [join $badtypes "、"]"
            }
        }

        # 厚度一致性：只对命名里编码了厚度的壳/膜检查（实体没有厚度概念）。
        # 表里的厚度列在无属性时是"无"，有属性时是 hm_getvalue 返回的数字，可能带
        # 尾随零或科学计数法（0.10 / 1e-04），所以按数值+容差比，不做字符串比较。
        if {[dict get $nameinfo hasThickness]} {
            set expectedThick [dict get $nameinfo thickness]
            if {![string is double -strict $thickness]} {
                lappend reasons "厚度应为 $expectedThick（当前读到 '$thickness'）"
            } elseif {abs(double($thickness) - double($expectedThick)) > 1e-6} {
                lappend reasons "厚度应为 $expectedThick（当前 $thickness）"
            }
        }

        if {[llength $reasons] > 0} {
            lappend inconsistent [list $comp_name $mater_name $gridtype $thickness [join $reasons "；"]]
        }
    }

    # 只做检测和返回，弹窗交给调用方：调用方会把整段包在 RunQuiet 里，
    # 而 QuietBegin/End 会调 update idletasks，在静音期内弹模态框会互相干扰。
    return $inconsistent
}

# 把一个 (config,type) 组合翻成可读的单元类型名；不在识别表里就带出原始组合。
proc ::matManager::elemTypeName {cfg typ} {
    set key "$cfg,$typ"
    if {[dict exists $::matManager::elemtypeByConfigType $key]} {
        return [dict get $::matManager::elemtypeByConfigType $key]
    }
    return "未知($cfg,$typ)"
}

# 深度扫描：逐单元读 (config,type)，列出每个组件里出现过的**全部**单元类型组合。
#
# 为什么单独做成按钮而不是并入表格刷新：
#   表格里的单元类型只取组件的第一个单元（updateStringData），混合网格会失真——
#   实测 2_Shell 里 3 个 quad4 已设成 S4R(104,7)、174 个 tria3 停在 (103,25)，
#   首单元恰好是 tria3，整个组件就显示成 未知(103,25)。
#   而按 config 筛选（"by config type"）只搜**显示中**的实体（见 fpcmesh.tcl:688 的注释
#   和 Screwmesh.tcl:788 先 isolate 再筛的写法），纯读函数里不能去改用户的显示状态。
#   所以只剩逐单元查这条路，开销大，做成手动触发。
# 深度扫描一个组件的单元类型，返回「合并后的类型串」。
# 混合网格返回逗号分隔的多个类型（如 "C3D6，C3D8R"），按单元数从多到少排。
#
# 为什么逐单元读而不用 "by config" 建索引：
#   1) config 单独不足以定类型——hex8 可能是 C3D8R/C3D8I/SC8R，quad4 可能是 S4R/M3D4R，
#      6 个 config 里 4 个有歧义，仍需读 type。
#   2) "by config" 只搜**显示中**的实体（见 fpcmesh.tcl:688 的注释、Screwmesh.tcl:788
#      先 isolate 再筛），隐藏组件会漏；而 hm_getvalue elems id=X dataname=config
#      按 id 直查，不受显示状态影响。
#   3) config 代号→名字的映射（104→"quad4"）在 D:\CAEauto 里没有先例，不猜。
# 代价是每单元 2 次查询，所以只在手动触发的深度扫描里用，不进默认刷新路径。
proc ::matManager::scanCompElemTypes {compname} {
    *createmark elems 1 "by collector name" $compname
    set n [hm_marklength elems 1]
    if {$n == 0} {
        return [list "" 0 0]
    }

    # 组合 -> 个数
    set combos [dict create]
    set failed 0
    foreach e [hm_getmark elems 1] {
        set cfg ""
        set typ ""
        if {[catch {set cfg [hm_getvalue elems id=$e dataname=config]}] || \
            [catch {set typ [hm_getvalue elems id=$e dataname=type]}]} {
            incr failed
            continue
        }
        dict incr combos "$cfg,$typ"
    }

    set pairs {}
    dict for {k v} $combos {
        lappend pairs [list $k $v]
    }
    # 单元数多的排前面，主体类型在最前
    set pairs [lsort -integer -decreasing -index 1 $pairs]

    set names {}
    set hasUnknown 0
    foreach p $pairs {
        lassign $p k v
        lassign [split $k ","] cfg typ
        set nm [::matManager::elemTypeName $cfg $typ]
        if {[string match "未知(*" $nm]} {
            set hasUnknown 1
        }
        lappend names $nm
    }
    if {$failed > 0} {
        lappend names "读取失败x$failed"
        set hasUnknown 1
    }

    return [list [join $names "，"] $n $hasUnknown]
}

# 深度扫描：把每个组件的**全部**单元类型算出来，结果直接写回主表格的「网格类型」列。
# 默认刷新只看首单元（快），混合网格会失真；这里逐单元扫，慢，所以手动触发。
proc ::matManager::scanElemTypes {} {
    set table $::matManager::table
    if {![winfo exists $table]} {
        return
    }

    # 先按默认逻辑刷一遍拿到组件名/材料/厚度，再逐行把网格类型换成深度扫描的结果。
    # readElemtype 传 0：首单元采样的结果马上会被覆盖，没必要付那次开销。
    ::matManager::reloadAllData 0

    set newdata {}
    set mixedcount 0
    set unknowncount 0
    foreach row $::matManager::allTableData {
        lassign $row comp_name mater_name elemtype elemthickness compid
        if {$comp_name eq "" || $comp_name eq "空"} {
            lappend newdata $row
            continue
        }

        set scanres [list "" 0 0]
        if {[catch {set scanres [::matManager::scanCompElemTypes $comp_name]} __smsg]} {
            puts "组件 $comp_name 单元类型扫描失败: $__smsg"
            lappend newdata [list $comp_name $mater_name "扫描失败" $elemthickness $compid]
            continue
        }
        lassign $scanres typestr elemcount hasUnknown

        if {$elemcount == 0} {
            set typestr "无单元"
        } else {
            if {[llength [split $typestr "，"]] > 1} {
                incr mixedcount
            }
            if {$hasUnknown} {
                incr unknowncount
            }
        }

        lappend newdata [list $comp_name $mater_name $typestr $elemthickness $compid]
    }

    set ::matManager::allTableData $newdata
    ::matManager::filterAndPopulate

    # 只返回统计串，弹窗交给调用方：调用方把整段包在 RunQuiet 里，
    # 静音期内弹模态框会和 update idletasks 互相干扰。
    return "已扫描 [llength $newdata] 个组件。\n混合单元类型组件：$mixedcount 个\n含未识别类型组件：$unknowncount 个\n\n注意：表中「网格类型」现在是深度扫描结果，点「更新表显示」会回到快速模式（只看首单元）。"
}

# 创建界面面板
proc MatProManage {} {
    set f [::matManager::CreateUserPanel]
    set mainFrame [frame $f.main]
    pack $mainFrame -side left -anchor nw -fill both -expand true
    
    grid rowconfigure $mainFrame 0 -weight 7
    grid rowconfigure $mainFrame 1 -weight 0
    grid rowconfigure $mainFrame 2 -weight 3
    grid columnconfigure $mainFrame 0 -weight 1
    
    # ========== 组件选择区域 ==========
    set viewMatPro [labelframe $mainFrame.viewMatPro -text "组件选择" -font boldFont]
    grid $viewMatPro -row 0 -column 0 -padx 10 -pady 5 -sticky nsew
    
    grid rowconfigure $viewMatPro 0 -weight 0
    grid rowconfigure $viewMatPro 1 -weight 1
    grid rowconfigure $viewMatPro 2 -weight 0
    grid columnconfigure $viewMatPro 0 -weight 1
    grid columnconfigure $viewMatPro 1 -weight 0

    # ---------- 搜索框 ----------
    set searchFrame [frame $viewMatPro.searchFrame]
    grid $searchFrame -row 0 -column 0 -columnspan 2 -sticky ew -padx 5 -pady 2
    label $searchFrame.lbl -text "搜索：" -font bigFont
    set ::matManager::searchEntry [entry $searchFrame.entry -font tableFont -width 30]
    button $searchFrame.clearBtn -text "清除" -font bigFont -width 6 \
        -command {
            $::matManager::searchEntry delete 0 end
            ::matManager::filterAndPopulate
        }
    pack $searchFrame.lbl -side left -padx 2
    pack $searchFrame.entry -side left -fill x -expand true -padx 2
    pack $searchFrame.clearBtn -side left -padx 2
    
    bind $::matManager::searchEntry <KeyRelease> {
        ::matManager::filterAndPopulate
    }

    ttk::style configure Custom.Treeview -rowheight 36 -font tableFont
    ttk::style configure Custom.Treeview.Heading -font boldFont

    set vscroll [ttk::scrollbar $viewMatPro.vscroll -orient vertical] 
    set ::matManager::table $viewMatPro.table
    set table $::matManager::table
    
    ttk::treeview $table \
        -yscrollcommand "$vscroll set" \
        -selectmode extended \
        -show headings \
        -style Custom.Treeview    

    $vscroll configure -command "$table yview"
    
    $table configure -columns {Name Material GridType Thickness}
    $table heading Name -text "组件名"
    $table heading Material -text "材料名"
    $table heading GridType -text "网格类型"
    $table heading Thickness -text "厚度"
    
    # ---------- 右键菜单（复制单元格）----------
    set popup [menu $table.popup -tearoff 0]
    $popup add command -label "复制单元格内容" -font tableFont \
        -command { ::matManager::copyClickedCell }
    
    # 绑定右键（传递屏幕坐标 %X %Y 和已创建好的弹出菜单 $popup）
    bind $table <Button-3> [list ::matManager::showPopup %W %X %Y $popup]
    # macOS 兼容
    bind $table <Button-2> [list ::matManager::showPopup %W %X %Y $popup]
    
    # 左键点击：切换该行选中/取消，并记录当前单元格（供 Ctrl+C 使用）
    bind $table <Button-1> { ::matManager::toggleRowSelection %W %x %y }

    # Ctrl+C 复制当前点击列的内容（按单元格，而非固定组件名）
    bind $table <Control-Key-c> { ::matManager::copyActiveCell %W }

    grid $table  -row 1 -column 0 -sticky nsew
    grid $vscroll -row 1 -column 1 -sticky ns
    
    ::matManager::reloadAllData 0
    ::matManager::resize_table_columns $table $f
    bind $f <Configure> [list ::matManager::resize_table_columns $table $f]
    
    # ---------- 清除属性按钮（所有 / 选择行）----------
    set clearBtnFrame [frame $viewMatPro.clearBtnFrame]
    grid $clearBtnFrame -row 2 -column 0 -columnspan 2 -pady 8 -sticky ew
    grid columnconfigure $clearBtnFrame 0 -weight 1
    grid columnconfigure $clearBtnFrame 1 -weight 1

    # 清除属性（所有）：清除面板管理的全部组件属性
    set deletePropertyAll [button $clearBtnFrame.deletePropertyAll -text "清除属性（所有）" -font bigFont \
        -command [list apply {{} {
        set confirm [::matManager::MessageBox -parent .matManager -icon question -message "确定要清除所有组件的属性吗?" -type yesno]
        if {$confirm ne "yes"} {
            return
        }

        # 用表格行里记录的组件ID，不用缓存的组件名：改名后仍指向同一组件，
        # 与“清除属性（选择行）”的 liveCompNameForItem 保持同样的防改名行为。
        # 整段静音执行：RunQuiet 保证异常时也解封，不会把信息栏永久压住。
        set clearedcount 0
        ::matManager::RunQuiet "清除属性中" {
        foreach item $::matManager::allTableData {
            set selectedcompid [lindex $item 4]
            if {$selectedcompid eq ""} {
                continue
            }
            # 组件已被删除时查不到名字，跳过，避免 setvalue 报错中断循环
            set selectedcompname ""
            if {[catch {set selectedcompname [hm_getvalue comps id=$selectedcompid dataname=name]}] \
                || $selectedcompname eq ""} {
                continue
            }
            *setvalue comps id=$selectedcompid propertyid={props 0}
            incr clearedcount
        }

        ::matManager::reloadAllData
        }
        hm_usermessage "已按ID清除 $clearedcount 个組件的属性"
    }}]]

    # 清除属性（选择行）：仅清除选中行的组件属性，先判断是否存在已选择行
    set deletePropertySel [button $clearBtnFrame.deletePropertySel -text "清除属性（选择行）" -font bigFont \
        -command [list apply {{} {
        set table $::matManager::table
        set selectedItems [$table selection]
        if {[llength $selectedItems] == 0} {
            ::matManager::MessageBox -parent .matManager -icon warning -message "请先选择要清除的行属性"
            return
        }

        set confirm [::matManager::MessageBox -parent .matManager -icon question -message "确定要清除选中的属性吗?" -type yesno]
        if {$confirm ne "yes"} {
            return
        }

        # 先收集，再动手：刷新会重建表格行，边改边读 selection 会拿到失效的 item。
        # 直接用行里记录的组件ID，不经组件名，避免改名/重名带来的误伤。
        set compids {}
        foreach selectedItem $selectedItems {
            if {![dict exists $::matManager::itemToComp $selectedItem]} { continue }
            set cid [dict get $::matManager::itemToComp $selectedItem]
            if {$cid eq ""} { continue }
            lappend compids $cid
        }
        if {[llength $compids] == 0} {
            ::matManager::MessageBox -parent .matManager -icon warning -message "选中的行没有有效组件"
            return
        }

        # 整段静音执行：RunQuiet 保证异常时也解封
        set clearedcount 0
        ::matManager::RunQuiet "清除属性中" {
        foreach cid $compids {
            # 组件已被删除时查不到名字，跳过，避免 setvalue 报错中断循环
            set nm ""
            if {[catch {set nm [hm_getvalue comps id=$cid dataname=name]}] || $nm eq ""} {
                continue
            }
            *setvalue comps id=$cid propertyid={props 0}
            incr clearedcount
        }

        # 只刷这几行，不整表重读
        ::matManager::refreshRowsForComps $compids
        }
        hm_usermessage "已清除 $clearedcount 个組件的属性"
    }}]]

    grid $deletePropertyAll -row 0 -column 0 -padx 5 -sticky ew
    grid $deletePropertySel -row 0 -column 1 -padx 5 -sticky ew
    
    ######### 属性材料定义 #########
    set autoPropertyMaterial [labelframe $mainFrame.autoPropertyMaterial -text "属性材料定义" -font boldFont]
    grid $autoPropertyMaterial -row 2 -column 0 -padx 10 -pady 5 -sticky nsew
    
    grid rowconfigure $autoPropertyMaterial 0 -weight 1
    grid rowconfigure $autoPropertyMaterial 1 -weight 1
    grid columnconfigure $autoPropertyMaterial 0 -weight 1
    grid columnconfigure $autoPropertyMaterial 1 -weight 1
    grid columnconfigure $autoPropertyMaterial 2 -weight 1
    grid columnconfigure $autoPropertyMaterial 3 -weight 1
    
    set autoProcess [button $autoPropertyMaterial.autoProcess -text "刷新材料属性（所有）" -font bigFont -width 18 \
        -command [list apply {{} {
        # CreateGiveMatandPro 内部自己也 QuietBegin/End，靠 quietDepth 计数嵌套，
        # 内层结束不会把这里的静音一起解掉。
        ::matManager::RunQuiet "属性材料赋予中" {
            *clearmarkall
            *createmark comps 1 all
            ::matManager::CreateGiveMatandPro
            ::matManager::reloadAllData
        }
        ::matManager::MessageBox -parent .matManager -icon info -title "提示" -message "属性材料赋予完成"
    }}]]

    set updateProcess [button $autoPropertyMaterial.updateProcess -text "更新表显示" -font bigFont -width 18 \
        -command [list apply {{} {
        ::matManager::RunQuiet "更新表显示中" {
            ::matManager::reloadAllData
        }
        ::matManager::MessageBox -parent .matManager -icon info -title "提示" -message "已重新属性显示"
    }}]]
    
    set updateSelected [button $autoPropertyMaterial.updateSelected -text "刷新材料属性（选择行）" -font bigFont -width 18 \
        -command [list apply {{} {
        set table $::matManager::table
        set selectedItems [$table selection]
        if {[llength $selectedItems] == 0} {
            ::matManager::MessageBox -parent .matManager -icon warning -message "请先选择要更新的行"
            return
        }

        # 先收集，再动手：刷新会重建表格行，边改边读 selection 会拿到失效的 item
        set targets {}
        foreach selectedItem $selectedItems {
            set nm [::matManager::liveCompNameForItem $selectedItem]
            if {$nm eq "" || $nm eq "空"} { continue }
            set cid ""
            if {[dict exists $::matManager::itemToComp $selectedItem]} {
                set cid [dict get $::matManager::itemToComp $selectedItem]
            }
            lappend targets [list $nm $cid]
        }
        if {[llength $targets] == 0} {
            ::matManager::MessageBox -parent .matManager -icon warning -message "选中的行没有有效组件"
            return
        }

        set compids {}
        ::matManager::RunQuiet "刷新材料属性中" {
        foreach t $targets {
            lassign $t nm cid
            *createmark comps 1 $nm
            set selectedcompid [hm_getmark comps 1]
            *setvalue comps id=$selectedcompid propertyid={props 0}
            catch {*createmark props 1 $nm
            *deletemark props 1}
            ::matManager::UpdateGiveMatandPro $nm
            if {$cid ne ""} { lappend compids $cid }
        }

        # 只刷这几行，不整表重读
        ::matManager::refreshRowsForComps $compids
        }
        ::matManager::MessageBox -parent .matManager -icon info -title "提示" -message "已更新 [llength $targets] 个组件"
    }}]]

    set updateElemtype [button $autoPropertyMaterial.updateElemtype -text "更新单元类型（所有）" -font bigFont -width 18 \
        -command [list apply {{} {
        ::matManager::RunQuiet "更新单元类型中" {
        *clearmarkall
        *createmark comps 1 all
        set allcomplist [hm_getmark comps 1]

        foreach comp_id $allcomplist {
            set compname [hm_getvalue comps id=$comp_id dataname=name]
            ::matManager::updateElemtypeForComp $compname
        }

        ::matManager::reloadAllData
        }
        ::matManager::MessageBox -parent .matManager -icon info -title "提示" -message "单元类型更新完成"
    }}]]

    # 更新单元类型（选择行）：只改选中行组件的单元，只刷这几行，其余组件不碰。
    set updateElemtypeSel [button $autoPropertyMaterial.updateElemtypeSel -text "更新单元类型（选择行）" -font bigFont -width 18 \
        -command [list apply {{} {
        set table $::matManager::table
        set selectedItems [$table selection]
        if {[llength $selectedItems] == 0} {
            ::matManager::MessageBox -parent .matManager -icon warning -message "请先选择要更新的行"
            return
        }

        # 先把选中行的组件名和 id 都收集好，再动手。
        # populateTable 会重建行，边改边读 selection 会拿到失效的 item。
        set targets {}
        foreach selectedItem $selectedItems {
            set nm [::matManager::liveCompNameForItem $selectedItem]
            if {$nm eq "" || $nm eq "空"} { continue }
            set cid ""
            if {[dict exists $::matManager::itemToComp $selectedItem]} {
                set cid [dict get $::matManager::itemToComp $selectedItem]
            }
            lappend targets [list $nm $cid]
        }
        if {[llength $targets] == 0} {
            ::matManager::MessageBox -parent .matManager -icon warning -message "选中的行没有有效组件"
            return
        }

        set okcount 0
        set compids {}
        ::matManager::RunQuiet "更新单元类型中" {
        *clearmarkall
        foreach t $targets {
            lassign $t nm cid
            if {[catch {::matManager::updateElemtypeForComp $nm} __umsg]} {
                puts "组件 $nm 更新单元类型失败: $__umsg"
            } else {
                incr okcount
            }
            if {$cid ne ""} { lappend compids $cid }
        }

        # 只刷这几行，不整表重读
        ::matManager::refreshRowsForComps $compids
        }
        ::matManager::MessageBox -parent .matManager -icon info -title "提示" \
            -message "已更新 $okcount / [llength $targets] 个组件的单元类型"
    }}]]

    # 单元类型/材料不一致检测。检测过程静音，结果窗口/提示在解封后弹。
    set checkConsistency [button $autoPropertyMaterial.checkConsistency -text "单元类型/材料不一致检测" -font bigFont -width 18 \
        -command [list apply {{} {
        set inconsistent {}
        ::matManager::RunQuiet "不一致检测中" {
            set inconsistent [::matManager::detectInconsistent]
        }
        if {[llength $inconsistent] == 0} {
            ::matManager::MessageBox -parent .matManager -icon info -title "提示" \
                -message "不存在不一致材料/单元类型"
            return
        }
        ::matManager::showInconsistentWindow $inconsistent
    }}]]

    # 深度扫描：逐单元统计每个组件的全部单元类型，结果直接写回主表格的「网格类型」列。
    # 默认刷新只取首单元（快），混合网格（如 quad+tria）会失真；这个按钮给出完整结果。
    # 慢，所以手动触发。
    set scanElemtype [button $autoPropertyMaterial.scanElemtype -text "深度扫描单元类型" -font bigFont -width 18 \
        -command [list apply {{} {
        set confirm [::matManager::MessageBox -parent .matManager -icon question -type yesno \
            -title "深度扫描" \
            -message "将逐个单元读取类型并把结果写回表格「网格类型」列，混合网格会显示为「C3D6，C3D8R」这样的多类型。\n\n大模型可能耗时较久。继续吗?"]
        if {$confirm ne "yes"} {
            return
        }
        set scanres ""
        set scanerr ""
        ::matManager::RunQuiet "深度扫描单元类型中" {
            if {[catch {::matManager::scanElemTypes} scanres]} {
                set scanerr $scanres
            }
        }
        if {$scanerr ne ""} {
            ::matManager::MessageBox -parent .matManager -icon error -title "深度扫描" \
                -message "扫描失败：$scanerr"
            return
        }
        # scanElemTypes 返回统计串，弹窗放在解封之后
        ::matManager::MessageBox -parent .matManager -icon info -title "深度扫描完成" \
            -message $scanres
    }}]]

    # 第1列：刷新材料属性（所有 / 选择行）
    grid $autoProcess    -row 0 -column 0 -padx 10 -pady 10 -sticky ew
    grid $updateSelected -row 1 -column 0 -padx 10 -pady 10 -sticky ew
    # 第2列：更新单元类型（所有 / 选择行）
    grid $updateElemtype    -row 0 -column 1 -padx 10 -pady 10 -sticky ew
    grid $updateElemtypeSel -row 1 -column 1 -padx 10 -pady 10 -sticky ew
    # 第3列：更新表显示
    grid $updateProcess -row 0 -column 2 -padx 10 -pady 10 -sticky ew
    # 第4列：不一致检测 / 深度扫描
    grid $checkConsistency -row 0 -column 3 -padx 10 -pady 10 -sticky ew
    grid $scanElemtype     -row 1 -column 3 -padx 10 -pady 10 -sticky ew
}

# 执行入口
if {![info exists ::matManager::Embedded] || !$::matManager::Embedded} {
    MatProManage
}
