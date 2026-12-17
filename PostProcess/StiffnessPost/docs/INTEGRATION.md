# 接入契约

普通Python核心只导入任务/配置/算法接口，不要求abaqus模块。native/bridge.py在Abaqus Python2/3环境加载byte-preserved legacy_post.py，负责ODB、原Butterworth和AVI。数学函数单独提取做回归，不改变公式、采样、区间、符号或峰值规则。

后处理逻辑严格以用户指定 stiffness 目录的脚本为基准；包内 `native/legacy_post.py` 是 `abaqus_post.py` 的按字节冻结副本，来源摘要登记在 `PROVENANCE.json`。F-U Excel 的标准库函数由 `curve_excel.py` 从同一包资源加载，普通 Python 不执行原脚本的 Abaqus 导入或命令行入口。分析与报告重建均交付 `stiffness_FU_curve.xlsx`，用 `curve_excel` 单独登记阶段；未登记的原生工作目录曲线路径不进入数值检查点。

业务只限三杆弯仿真后处理，包括检查 ODB、核对求解/历史输出及结果正确性证据、刚度/曲线/峰值、规定成果和本任务收尾。其它操作和额外任务/GUI/任意脚本参数由 API/worker 返回 `OUT_OF_SCOPE`；Agent 同时拒绝非三杆弯请求，不改用其它工具代做。`runtime_info` 返回固定 scope、`gui_allowed=false`、成果扩展名和全部终态清理政策。

不得使用 GUI 方法打开软件。Abaqus 仅 `cae noGUI=`；Office 仅无窗口 COM、`WithWindow=0`，不得设置应用可见性、ShowWindow、窗口激活或 GUI 兜底。Office 归属脚本检测到可见窗口时中止；未能证明新 COM 进程归属时保留未验证标记，报告进程清理失败，不宣称已清理。

## 工具

MCP名称带stiffness_前缀；API接受带/不带前缀。

- runtime_info：本地配置/固定单位，不启动软件。
- inspect_odb：显式input_files，parameters可指定node_set/displacement_node_set/step_name；后台只读检查。
- 检查的 `inspection.result_validation` 返回 `diagnosticData` 中求解状态、分析错误/警告和计数。`passed` 表示确认成功完成且分析错误为零；中止/终止或有错误为 `failed`；缺失/未知/运行中/不可读为 `not_checked`，检查任务保留证据但返回失败，禁止继续分析。警告单独报告，不能把诊断通过当物理验收。
- plan_analysis：inspection_job_id、output_dir、parameters、selections；只用成功检查结果。
- run_analysis：同一plan及confirmed=true，返回job_id。
- plan_reports/run_reports：用source_job_id的已注册数值和媒体摘要，在新目录重建，另行确认。
- recover_job：job_id及本次confirmed=true；只恢复归属已登记的旧任务进程。未确认不执行恢复。新任务遇到待清理/已退出旧worker时停止并返回RECOVERY_REQUIRED，错误中提供旧job_id；恢复成功后再提交新任务。
- job_status/job_result/job_log/cancel_job：本机任务状态/结果/有界日志/取消。

selections为每个ODB一个对象，字段：step_name、force_ref、displacement_ref、force_region、displacement_region。ref格式为assembly:集合名或实例名:集合名，必须是检查库存中的唯一单参考节点。为空时仅使用检查中的无歧义proposed_selection；不会按最大数据变化自动替用户选歧义项。

parameters仅支持原设置：node_set、displacement_node_set、step_name、cutoff_frequency_khz、fit_start_force_n、fit_end_force_n。默认REF-LOADROD、位移跟随、3.0kHz、20..140N。固定N/mm/ms，不支持默默换单位。

## 结果

信封success代表接口请求；job_result.data.result中success/status、items[].stages/report和intermediate_files决定实际完成情况。最终文件只从files清单交付：PPTX、XLSX/CSV、已登记AVI。无额外JSON、SVG/PNG、日志或脚本；后处理显式豁免三个HM/INP限制，不生成HM/INP。

处理中仍使用v2不可变快照和原子登记保证中断一致性。所有终态先把已验证数值及job/plan/code绑定保存到私有账本，再删除检查点JSON、batch_results.json和任务工作目录。对外不返回results_path或内部快照；报告重建读取账本数据并核验摘要。已有v1检查点继续用于未收尾旧任务的严格核验。共享账本/配置/串行锁是控制状态，不属于交付文件，不因单个任务收尾删除。

分析阶段遇到CANCELLED/TIMEOUT/PROCESS_CLEANUP_FAILED时，只保留通过job/input/algorithm绑定、有限数值/历史与拟合参数校验的回执；worker登记后传播原错误，不执行后续媒体、导出、报告或ODB。保存失败不清除原清理要求；没有有效回执时不授予数值成功。

新分析在原数值函数之前再次核对 ODB 诊断，`odb_validation` 随原生回执登记，并参与数值准入和报告重建。分析计划要求检查中的 `result_validation` 通过；显式 selections 不能绕过诊断。旧检查/检查点缺少有效诊断时须重新检查和确认分析，不能补填成功标志直接重建报告。

数值快照副本不会保留未登记双视角路径；只有animation passed且两项媒体摘要登记后才保留媒体。最早已登记数值可在中间文件清理后重建CSV/Excel，缺媒体的PPT仍失败。原生正在处理的结果不因检查点保存而被修改。

账本 histories 原始力保留符号，filtered_force 保留原算法的方向归一化数值；Excel/CSV 与源脚本 F-U 工作簿一致，用 reaction_force_direction 还原滤波力的原始方向，signed fit 按原斜率/截距展示。不改写数值历史、不重新拟合或使用不同滤波；不再生成额外SVG/PNG交付文件。

报告重建先要求有效数值项；没有数值成果的旧partial也拒绝。零数值成功批次返回failed并跳过汇总/报告。API与worker统一核对已写终态回执，不把完成任务误判interrupted；有清理要求仍须显式恢复。

peak_is_fallback由原函数返回位置跟踪获得，只加标记不改变选峰计算；cracking_physically_verified=false。PPT结构验证覆盖实际slide引用、video/media关系、AVI视频头/帧完整性、content type及形状绑定timing；playback_validation始终为requires_manual_PowerPoint_check，不表示已解码或实机播放。

## 配置和运行

--config > STIFFNESS_POST_CONFIG > ~/.stiffnesspost/config.toml；相对软件/runtime/Node路径按配置文件目录解析。配置变化、输入/数值结果/媒体/代码/模板变化需新计划确认。Windows原生使用实际SMALauncher.exe，不走任意shell命令。

后台worker单runtime文件锁串行执行，监控PID出生身份，启动租约识别无主任务。临时环境变量指向私有任务目录，原生诊断、输入副本、临时脚本和媒体暂存均在收尾清理；只保留已确认新目录中的files白名单。归属标记、目录身份、链接或进程退出无法验证时拒绝删除并报告cleanup_required；清理不成功不得completed。Agent在工具目录外自建的计划/测试文件也必须按归属清单清理，不扫描或删除其它任务/用户目录。

任务结束或停止后必须删除本任务的临时/测试文件；最终只允许规定的 CSV/XLSX/PPTX/AVI 清单。worker 使用 `-B` 和 `PYTHONDONTWRITEBYTECODE=1`。停止请求返回 `cleanup_complete` 和完成判据，但 requested 不等于清理完成；查询遗留取消任务时，在确认 worker 已退出后先登记必要结果再清理。PID 仍存在但身份不可读时不当作已退出。

报告必须提供注册的私有任务目录，进程及 Office 记录写入该目录的 `report_diagnostics/`，不再写最终输出目录。恢复/退出检查还覆盖归属已核验的旧输出目录；归属未知时拒绝操作，进程活动时拒绝删除记录。所有待恢复终态即使缺少 `intermediate_files` 也执行数值归档和完整收尾；旧终态回执重放同样先归档再清理。API 与 `reap` 共用 `worker_exited`，不因身份不可读误判退出。

任务级 `job_lock` 位于 runtime/locks/<job_id>.lock；查询、恢复、worker 收尾与 reap 均持锁后重新读取任务。恢复时锁顺序为 native.lock → job_lock；普通查询/收尾只取 job_lock。已清理结果不再由过期 worker 覆盖。cleanup_pending 不能因为 cleanup_required=false 被跳过，客户端归档后中断可在同一确认恢复操作中续清理；源收尾未完成时禁止报告重建。

原生曲线适配层固定文件名 stiffness_FU_curve.xlsx，实体名称不会进入文件路径；目标与 .tmp 都核对任务目录和链接。CSV/Excel 在阶段 passed 之前登记 result.artifact_sha256（相对文件名→SHA-256），汇总登记 summary_sha256；交付核对已有摘要，变化或缺失时拒绝验收并保留证据，不将重新哈希当作新的成功基准。

输出目录、逐输入目录、成果和检查点路径规范化为实际路径后使用。清理前把成果清单和目录遍历项都规范化，先确认 keep 集合仍存在且未越出自有输出，再删除非交付文件；Windows 尾点/尾空格别名不引起误删。检查点加载比较规范化位置并保持原 SHA/job/plan/code 绑定，清理前归档数值，不依赖已删除的 JSON。

copy_verified_media 在唯一复制临时文件上校验复制后 SHA 和 AVI 结构，再发布；返回原登记 SHA，不用目标新 SHA 建立验收基准。分析发布和报告重建均使用该接口，复制失败删除临时文件、不登记错误媒体。

报告重建把源任务 ID/状态、旧阶段和错误登记到 source_provenance；当前 stages 仅评估当前数值准入、媒体复制和导出。保留已验证的 numerical 状态，不把历史 post_numerical/exports 失败继续作为当前失败；原 source 账本不改写，源数值失败/缺失仍阻止完整完成，双视角不完整仍不能生成完整 PPT。

Office报告要求无已有PowerPoint会话，新COM实例必须登记HWND/PID/出生身份才能处理。Node后端显式配置并仍依赖Office媒体链。共享多用户认证/HTTP服务不是当前功能，stdio部署在可信执行机，日志和ODB保持私有。
