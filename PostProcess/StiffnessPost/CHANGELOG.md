# Changelog

## 0.1.3（本机 Abaqus 自动发现与只读 `software_discovery`，未发布）

- 新增只读软件发现模块 `stiffness_post.software_discovery`，按 `STIFFNESS_POST_ABAQUS_EXECUTABLE` / `ABAQUS_EXECUTABLE` > 配置文件 `software.abaqus_executable` > 本机唯一发现的 `SMALauncher.exe` 顺序解析；多版本返回 `needs_confirmation` 不猜版本。
- `runtime_info` 返回 `software_discovery.abaqus` 并校核文件存在性；配合根目录 `scripts/bootstrap.ps1 -Unified` 与 `scripts/switch-here.ps1` 自动生成本机隔离的 `stiffnesspost.toml`。

## 未发布：第三轮三项 Review 修复

- 输出/输入分目录、成果和检查点使用规范路径，删除前校验保留集合，修复 Windows 尾点/尾空格别名误删及快照定位问题。
- AVI 用唯一复制临时文件核对原登记 SHA 和结构，验证后发布，失败清理临时文件；分析和重建不刷新摘要接受变化媒体。
- 历史非数值失败保存在 source_provenance，报告当前阶段重新评估；保留源数值准入和缺失输入的失败状态，不修改原数值算法。

## 未发布：第二轮四项 Review 修复

- 原生曲线固定文件名并校验目录/目标/临时链接，实体名称不再影响写入路径，原脚本字节不变。
- cleanup_pending 依据阶段续清理，不再因 cleanup_required=false 跳过；归档后客户端中断可恢复，未收尾源禁止重建报告。
- API 查询/恢复、worker 收尾、reap 共用任务级锁并刷新账本，避免并发清理和过期结果覆盖。
- CSV/Excel/F-U 与批次汇总登记导出时摘要，交付拒绝变化或缺失摘要，不删除被改写的成果。

## 未发布：四项 Review 修复

- 报告进程记录改写私有任务目录；恢复和退出检查兼容经归属核验的旧输出侧记录，防止遗留 Office 进程和误删恢复证据。
- 待恢复终态不再依赖 intermediate_files 是否存在，始终先归档再完成收尾；旧终态回执重放同样清理。
- API/worker 共用 worker_exited，PID 存在但身份不可读时不清理或误报中断。
- 新增只读 ODB 求解状态、分析错误/警告和计数检查；中止/错误/诊断不明阻止计划，分析前再次校核，数值回执与报告源要求有效诊断。原数学算法、源脚本及模板不变。

## 未发布：三杆弯专属、终态清理与无 GUI 约束

- API/worker 明确拒绝范围外操作及额外 GUI/脚本/其它任务参数，运行信息和 MCP 描述限定三杆弯后处理。
- Office 不再设置应用 Visible=-1；只允许无窗口 COM/WithWindow=0，移除 ShowWindow 声明；可见窗口或归属不明时中止并报告。
- worker 禁止生成 bytecode；遗留取消任务在确认 worker 退出后清理，进程身份不可读不当作退出证据。停止请求与清理完成分别报告。
- 两份 Skill 明确任务结束/停止必须删除自有临时及测试文件，仅交付规定 CSV/XLSX/AVI/PPTX，并拒绝其它工作和 GUI 兜底。

## 未发布：严格对齐用户指定 stiffness 脚本

- 按字节同步指定目录的 abaqus_post.py，更新来源摘要；数学函数、PPT/AVI 逻辑和模板核对一致。
- 补齐源脚本数值检查点之前的 F-U Excel 导出；普通 Python 与报告重建复用同一冻结脚本函数，交付 stiffness_FU_curve.xlsx。
- Excel/CSV 的滤波力按源脚本还原负力方向，不改变数值历史、滤波、拟合或峰值计算。
- 更新曲线阶段/交付清单，隔离未登记的原生曲线路径；同步两份 Agent Skill 的来源约束。

## 未发布：Agent 交付与任务收尾约束

- 只交付PPTX、XLSX/CSV、已登记AVI，不生成额外SVG/PNG；返回清单不暴露内部JSON检查点。
- 所有终态按任务目录/输出归属及进程身份安全清理脚本、日志、快照和其它中间文件；清理失败不能完整完成。
- 数值恢复数据在清理前存入私有账本，报告重建不依赖已删除JSON；共享配置和其它作业状态不删除。
- 后处理Skill明确豁免三个HM/INP文件规则；保持现有数值算法/参数，不同步桌面增量。
- 本轮仅源码整改，未重新构建分发包或执行真实Abaqus/Office验收。

## 0.1.2（本地整改，未发布）

- 零数值成功返回failed；拒绝无有效数值的报告重建，包括旧partial任务。
- API和worker共享终态回执核对，避免已完成任务误判中断；仍要求显式确认待清理任务。
- 新增AVI容器/视频帧检查和PPT关系/content type/shape timing检查；不宣称已解码或播放验证。
- P1数值保留、不可变检查点、未登记媒体隔离和原算法/模板保持。
- 新分发包尚待标准构建及隔离安装；不将旧0.1.0包作为当前版本。

## 0.1.1

- 严格历史节点身份与数值检查点/恢复确认修复；详见docs/REVIEW_P1.md。
