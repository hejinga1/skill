# 接入契约

普通Python核心只导入任务/配置/算法接口，不要求abaqus模块。native/bridge.py在Abaqus Python2/3环境加载byte-preserved legacy_post.py，负责ODB、原Butterworth和AVI。数学函数单独提取做回归，不改变公式、采样、区间、符号或峰值规则。

## 工具

MCP名称带stiffness_前缀；API接受带/不带前缀。

- runtime_info：本地配置/固定单位，不启动软件。
- inspect_odb：显式input_files，parameters可指定node_set/displacement_node_set/step_name；后台只读检查。
- plan_analysis：inspection_job_id、output_dir、parameters、selections；只用成功检查结果。
- run_analysis：同一plan及confirmed=true，返回job_id。
- plan_reports/run_reports：用source_job_id的已注册数值和媒体摘要，在新目录重建，另行确认。
- recover_job：job_id及本次confirmed=true；只恢复归属已登记的旧任务进程。未确认不执行恢复。新任务遇到待清理/已退出旧worker时停止并返回RECOVERY_REQUIRED，错误中提供旧job_id；恢复成功后再提交新任务。
- job_status/job_result/job_log/cancel_job：本机任务状态/结果/有界日志/取消。

selections为每个ODB一个对象，字段：step_name、force_ref、displacement_ref、force_region、displacement_region。ref格式为assembly:集合名或实例名:集合名，必须是检查库存中的唯一单参考节点。为空时仅使用检查中的无歧义proposed_selection；不会按最大数据变化自动替用户选歧义项。

parameters仅支持原设置：node_set、displacement_node_set、step_name、cutoff_frequency_khz、fit_start_force_n、fit_end_force_n。默认REF-LOADROD、位移跟随、3.0kHz、20..140N。固定N/mm/ms，不支持默默换单位。

## 结果

信封success代表接口请求；job_result.data.result中success/status和items[].stages/report决定实际完成情况。数值checkpoint在动画之前写；动画、Excel、曲线、PPT失败不会抹掉数值。失败输出保留，不自动重试覆盖。

检查点v2先写输出目录 `.checkpoints/batch_<snapshot_id>.json` 独立快照，再原子更新job目录的 `numerical_checkpoint.json`，最后发布 `batch_results.json`。登记提交前中断仍读取上一代，提交后导出失败读取已提交新一代；未登记快照不用于恢复。`results_path`与`results_sha256`指向登记快照，调用方不得假定固定文件名。快照保留且占用额外空间；v1检查点仍按原批次路径、摘要与job/plan/code绑定严格读取。

分析阶段遇到CANCELLED/TIMEOUT/PROCESS_CLEANUP_FAILED时，只保留通过job/input/algorithm绑定、有限数值/历史与拟合参数校验的回执；worker登记后传播原错误，不执行后续媒体、导出、报告或ODB。保存失败不清除原清理要求；没有有效回执时不授予数值成功。

数值快照副本不会保留未登记双视角路径；只有animation passed且两项媒体摘要登记后才保留媒体。最早数值检查点可重建CSV/Excel/曲线，缺媒体的PPT仍失败。原生正在处理的结果不因检查点保存而被修改。

histories原始力保留符号；filtered_force遵循原算法方向翻转，signed fit按原斜率/截距展示。Excel、CSV、SVG/PNG不重新拟合或使用不同滤波。

报告重建先要求有效数值项；没有数值成果的旧partial也拒绝。零数值成功批次返回failed并跳过汇总/报告。API与worker统一核对已写终态回执，不把完成任务误判interrupted；有清理要求仍须显式恢复。

peak_is_fallback由原函数返回位置跟踪获得，只加标记不改变选峰计算；cracking_physically_verified=false。PPT结构验证覆盖实际slide引用、video/media关系、AVI视频头/帧完整性、content type及形状绑定timing；playback_validation始终为requires_manual_PowerPoint_check，不表示已解码或实机播放。

## 配置和运行

--config > STIFFNESS_POST_CONFIG > ~/.stiffnesspost/config.toml；相对软件/runtime/Node路径按配置文件目录解析。配置变化、输入/数值结果/媒体/代码/模板变化需新计划确认。Windows原生使用实际SMALauncher.exe，不走任意shell命令。

后台worker单runtime文件锁串行执行，监控PID出生身份，启动租约识别无主任务。原生诊断和复制的输入在runtime，产物在已确认新目录；大ODB需要预留快照空间。取消后不要盲目重提；归属/清理未确认先人工核查。

Office报告要求无已有PowerPoint会话，新COM实例必须登记HWND/PID/出生身份才能处理。Node后端显式配置并仍依赖Office媒体链。共享多用户认证/HTTP服务不是当前功能，stdio部署在可信执行机，日志和ODB保持私有。
