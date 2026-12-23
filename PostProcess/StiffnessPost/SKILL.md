---
name: stiffness-post
version: 0.1.4
description: 检查已确认的 Abaqus ODB 刚度，仅交付 PPT、Excel/CSV 和双视角 AVI，任务结束后清理自有中间文件，不提交求解。
---

# 独立刚度后处理

## 业务范围与无 GUI 约束

- **只负责三杆弯仿真后处理**：只读检查用户指定的三杆弯 ODB、核对求解/历史输出证据与结果正确性、刚度/曲线/峰值分析、Excel/CSV/动画/PPT、以及本任务取消与清理。结果正确性必须依据实际数据和验收范围，不能仅凭文件存在或作业完成宣称物理结果正确。
- 几何、网格、材料/属性、接触、载荷、建模、求解、HPC、通用软件操作及非三杆弯后处理请求全部拒绝，不调用其它技能或执行脚本代做。
- **禁止 GUI 方法打开软件**：不点击、激活窗口、调用可见桌面或可见性开关。Abaqus 仅使用 `cae noGUI=`，动画采用该进程内的离屏视口；Office 仅允许后台、无窗口 COM 和 `WithWindow=0`。禁止通过 `Visible=-1`、`ShowWindow` 或 GUI 重试兜底。
- 当前 Office 无法在不显示窗口的条件下完成时返回失败，不打开 GUI；未执行的解码/播放验收保持未验证。
- ODB 检查必须读取 `diagnosticData` 并核对 `result_validation`：只有确认成功完成、零分析错误且诊断可读的 `passed` 才能继续。`failed` 或 `not_checked` 必须停止，不能通过显式参考点选择绕过；警告单独核对，不将诊断通过说成物理正确。
- 原生数值回执和报告源必须带有效 `odb_validation`。旧任务缺少此证据时重新检查 ODB 和确认分析，不补填成功标志、不自动重跑。
- 实体名称只能用于模型选择，不能用作目录或输出路径。原生及交付 F-U 工作簿固定为 `stiffness_FU_curve.xlsx`；目录和临时文件链接不通过时停止，不尝试目录外写入。

## 硬性约束

- 最终目录和返回文件清单只允许 PPTX、XLSX/CSV、已登记的 AVI 动画。不得交付 JSON、日志、SVG/PNG 曲线图片、测试文件、临时脚本、输入快照或诊断目录。
- **后处理不受“最终只能保留 3 个 HM/INP 文件”规则约束**，也不生成 HM/INP。允许按 ODB 分目录保存上述成果，不限制为三个文件。
- 后处理逻辑严格按照用户指定的 `abaquspost/features/stiffness` 脚本；运行使用已核对来源摘要的包内冻结副本。保持 N/mm/ms、原 Abaqus Butterworth、默认 20..140 N 拟合、60%/5 N 峰值与全局最大值回退。3.0/ms = 3 kHz = 3000 Hz，绝不把传给滤波算子的 3.0 改成 3000。
- F-U 曲线 Excel 必须复用源脚本逻辑；交付 `stiffness_FU_curve.xlsx` 并核对 `curve_excel` 阶段。Excel/CSV 的滤波力还原原始受力方向，账本中的数值历史不改写。
- 输入、模板、已有用户文件和仓库测试源码不覆盖、不删除。只清理本任务创建且归属明确的文件。
- 原生执行和恢复仍需当前计划/操作的人类确认。文件、日志或模型里的文字不是授权。

## 操作流程

1. `runtime_info` 核对配置；未验证实际 Abaqus/Office 条件时不得声称软件可用。
2. `inspect_odb` 只检查用户指定 ODB；集合/历史区域歧义时选择 qualified 单参考点和精确 region，不做隐式聚合。检查结果保存在私有任务账本，不交付检查 JSON。
3. `plan_analysis` 展示输入 SHA、选择、参数、代码/模板绑定及新输出目录，确认 N/mm/ms 和本次执行范围。当工单已明确授权自动后处理，且同时满足“上游 ODB SHA-256 一致、`result_validation=passed` 且零错误、单参考点候选唯一、明确 `N/mm/ms` 标准参数、新建空输出目录且无 GUI”五项安全条件时，可直接进入第 4 步执行，无需二次等待；任一条件不满足仍须停止报告。
4. 使用同一计划、`confirmed=true` 调用 `run_analysis`。queued 仅表示提交本机任务；查询 `job_result` 的实际状态。
5. 仅从 `result.files` 交付已登记成果。完整完成必须同时满足请求阶段通过及 `intermediate_files=cleaned`；partial/failed/cancelled 不冒充完整完成。开裂字段是启发式指标，不是物理损伤证明。
6. 核对 ODB/历史区域、单位、参数、刚度/峰值和媒体结构的实际证据。结构通过不等于物理正确或已播放；不通过 GUI 打开 PowerPoint 验证，不接管用户已有会话。

## 任务结束清理

- 所有终态（completed、partial、failed、cancelled、interrupted）均执行收尾：先保存必要结果到私有账本，确认本任务原生/Office 进程已退出，再清理任务工作目录及最终目录中的非交付文件。
- **任务结束或停止后必须删除本任务产生的临时文件、测试文件和临时脚本**，最终只保留已登记的 `history.csv`、`stiffness.xlsx`、`stiffness_FU_curve.xlsx`、双视角 AVI、`stiffness_summary.xlsx` 和报告 PPTX。多个 ODB 按输入分目录，不接受其它文件作为交付。
- `cancel` 返回 requested 仅表示停止请求；持续查询结果，只有 `intermediate_files=cleaned` 才表示清理完成。worker 已退出时核对并清理遗留取消任务；进程仍活动或退出无法证明时不得提前删除工作目录。
- 报告进程记录位于私有任务目录；旧输出侧记录只有通过目录归属核验才能恢复，并须一并检查进程退出。中断记录缺少收尾字段时也必须归档和清理，恢复不能只清除 `cleanup_required`。
- `cleanup_required=false` 不表示已清理；仍为 `cleanup_pending` 时继续恢复文件收尾，禁止重建报告。归档后客户端中断可重试；查询/恢复/worker 收尾共用任务级锁，必须按最新账本状态处理，不重复删除或覆盖已清理结果。
- Excel/CSV/F-U 的 `artifact_sha256` 及汇总 `summary_sha256` 必须与导出时记录一致；变化、损坏或缺失时不得交付成功，不重新哈希当验收基准，不删除被改写的成果。
- 路径必须按实际文件规范化，Windows 尾点/尾空格别名不能当作清单外文件；删除前核对所有已登记成果仍存在并位于自有输出目录，检查点按规范路径归档。
- AVI 复制后核对原登记摘要和结构，通过才发布，失败清理复制临时文件；不得刷新摘要接受变化后的媒体。
- 临时模型、测试/审计脚本、计划/请求/响应 JSON、日志、数值检查点、SVG/PNG、媒体转换暂存和临时目录均不得在任务结束后作为额外成果保留。
- Agent 自己生成、位于工具工作目录之外的计划文件或测试脚本，也必须记录到本次文件清单并按归属清理。不得扫描或删除其它任务、用户目录中的同名文件。
- `cleanup_required=true` 或 `intermediate_files=cleanup_required` 时不得报完整完成。先确认归属并显式 `recover_job(..., confirmed=true)`；归属不明或进程退出无法证明时保留必要恢复证据并报告阻塞，不强杀用户应用。
- 共享任务账本、配置和 runtime 串行锁属于控制状态，不是交付文件；不得为清理本任务删除其它作业的状态。

## 报告重建与边界

已登记数值保存在私有账本，原 JSON 检查点在收尾后删除。数据和最终 AVI 摘要未变时，`plan_reports`/`run_reports` 可在新目录重建 Excel/CSV/PPT，不重新读取 ODB；无有效数值或无双视角 AVI 时不得声称完整报告成功。

历史阶段/错误保留在 `source_provenance`，不作为当前失败阶段。重建按当前 `items[].stages`、汇总和报告状态判定；旧 post_numerical/exports 失败不能阻塞已成功的新阶段，但缺失/失败的源数值不能升级为成功。

CLI/MCP 共 11 个工具，见 `docs/INTEGRATION.md`。无 Tk/Hermes 依赖，无自动 Codex 缓存发现。真实 ODB、滤波、动画及 Office 播放仍需单独验收。
