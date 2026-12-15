# 验证与未验收范围

## 当前0.1.2整改验证

全量离线115 passed in 11.28s；包含P1/P2回归及11项CI交付守卫测试。新增的CI守卫覆盖资源/文档/版本不一致、私有路径、临时环境隔离和失败只读响应拒绝。6仓库CI YAML、脚本一致性及源码资源路径本地校验通过。

新包改由GitLab CI标准构建和隔离安装验收；本机未生成新包、未触发远程流水线。仍未进行真实ODB/Office验收，结构校验不表示媒体已播放，旧dist不能代表当前源码。CI方案见GITLAB.md，P2范围见REVIEW_P2.md。

## 历史P1补齐验证（0.1.1）

全量离线测试：**88 passed in 10.74s**，CLI/MCP实际发现11工具。在前次18项恢复确认/检查点中断回归之外，新增38项原生异常回执校验、未登记媒体隔离、数值导出实际重建与保存失败清理标记回归。P2整体状态/报告策略、媒体验证与启动guard完成回执误判仍待修。测试进程临时补充现有openpyxl3.1.5路径，Pillow实际使用12.2.0；默认Python环境仍缺openpyxl。未安装依赖、未启动原生软件、未清理真实进程。本次未重建wheel/sdist，dist仍为0.1.0；下述旧版构建/隔离安装记录不能替代当前源码验收。详见 REVIEW_P1.md。

## 历史离线验证记录（0.1.0）

历史离线测试：20 passed in 2.55s。CLI/MCP实际本地发现10工具、配置状态和未确认执行拒绝通过；PowerShell静态Parser验证3份脚本成功，不执行Office代码。wheel/sdist构建通过，26个代码/媒体/模板资源与源码匹配，原应用源文件摘要未变。非editable wheel隔离安装后，阻断Abaqus/Tk/Hermes等导入仍可使用API和CSV/Excel/SVG/PNG。

原abaqus_post.py和三杆弯模板按字节保留，摘要见PROVENANCE.json。数值函数来源片段hash相同；正/负力方向历史的全部结果与原公式逐项一致。RF3全零/CF3优先替换和数值checkpoint也通过替身Abaqus协议验证；没有调用真正的Butterworth或生成真实ODB动画。

已覆盖固定3.0每ms传给算子、对外3kHz/3000Hz，输入/计划确认、歧义选择、源变化、数字成功但动画失败的保留、Excel嵌入图/CSV/SVG/PNG、PPT媒体关系/AVI/timing、Office归属guard和取消不触发fallback。PowerShell Parser对3份脚本验证，无Office代码执行。

首次导出测试因当前Python缺openpyxl收集失败；随后用同版本Python可用的openpyxl3.1.5/Pillow12环境验证。第三方依赖在pyproject声明，原应用环境只作为测试工具来源，不成为项目路径依赖，不复制虚拟环境。

实际Abaqus 2022/其它版本、SMALauncher、Graphics viewport、原滤波、真实多实例集合/参考点匹配、PowerPoint HWND/进程树、模板播放与画面均未做原生验收。需隔离非生产ODB，旧/新同参数比对数值、曲线和峰值；再人工检查双视角、模板布局和播放。不能用离线/ZIP校验说成实际动画已可播放或模型已开裂。

不修改旧程序、不提交计算、不上传仓库、不调用未经确认的数据或原生程序。本次代码/依赖/模板交付与真实软件/许可证验收是不同阶段。
