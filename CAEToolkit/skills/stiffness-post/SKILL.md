---
name: stiffness-post
description: 检查用户确认的 N/mm/ms Abaqus ODB，仅交付 PPT、Excel/CSV 和双视角 AVI；任务结束清理自有中间文件，不提交求解。
---

# 刚度后处理

## 业务范围与无 GUI 约束

- **只负责三杆弯仿真后处理**：三杆弯 ODB 检查、求解/历史输出证据与结果正确性核对、刚度/曲线/峰值、Excel/CSV/动画/PPT、本任务取消和清理。物理正确性必须有实际证据，不能仅凭文件存在或作业完成判断。
- 几何、网格、材料/接触/载荷、建模、求解、HPC、通用软件操作及非三杆弯后处理全部拒绝，不转用其它技能代做。
- **禁止 GUI 方法打开软件**：Abaqus 仅 `cae noGUI=`，动画使用进程内离屏视口；Office 仅后台、无窗口 COM、`WithWindow=0`。不得点击、激活窗口、设置 `Visible=-1`、使用 `ShowWindow` 或 GUI 兜底。
- 无窗口方式不可用时报告失败，不打开 GUI；未执行的解码/播放验收保持未验证。
- ODB 检查必须读取 `diagnosticData`、核对 `result_validation`；只有确认成功完成、零分析错误且证据可读的 `passed` 才能继续。`failed` 或 `not_checked` 必须停止，不能用显式 selections 绕过；警告单独核对，诊断通过不等于物理正确。
- 原生数值与报告源必须带有效 `odb_validation`。旧任务缺少此证据时重新检查和确认分析，不补填成功标志、不自动重跑。
- 实体名称不能用作输出路径；原生及交付 F-U 文件固定为 `stiffness_FU_curve.xlsx`。目录或临时文件链接校验失败时停止，不尝试目录外写入。

## 必须遵守的交付约束

- 最终目录及返回文件清单只允许 PPTX、XLSX/CSV、已登记 AVI 动画。不交付 JSON、日志、SVG/PNG、测试文件、临时脚本、输入快照或诊断目录。
- **后处理不受“最终只能保留 3 个 HM/INP 文件”规则约束**，不生成 HM/INP；允许按 ODB 分目录保存上述成果。
- 后处理逻辑严格按照用户指定的 `abaquspost/features/stiffness` 脚本，使用来源摘要已核对的包内冻结副本，保持原数值算法、参数和确认流程。
- 交付源脚本逻辑生成的 `stiffness_FU_curve.xlsx`，检查 `curve_excel` 阶段；Excel/CSV 的滤波力还原原始受力方向，不改写账本数值历史。
- 所有终态执行本任务中间文件清理；清理失败不得报告完整完成。只删除归属明确的本任务文件，不删除原始 ODB、模板、既有用户文件或仓库测试源码。

## 适用场景

用户明确选择三杆弯仿真 ODB，确认单位制为 N/mm/ms、时间截止 3.0/ms，需要结果正确性检查、刚度数值和/或报告。ODB 文件存在不能证明单位正确。本项目不提交求解、不修改模型。

## 前置检查

1. `cae capabilities` 中 `stiffness-post` 可用。
2. 运行 `cae run stiffness-post -- runtime-info`，核对配置、Abaqus/Office 相关路径和模板。
3. 用户明确输入 ODB、输出新目录、参考点/区域选择和参数。
4. 确认 N/mm/ms；3.0/ms = 3 kHz = 3000 Hz，不得把滤波参数改成 3000。
5. 告知用户分析/报告会启动本机作业并可能调用 Abaqus/PowerPoint；运行条件未验证时不得声称可用。

## 调用方式（MCP 优先，严禁裸跑旧 PATH）

- **第一优先**：通过已绑定的 `cae-toolkit` MCP 调用 `cae_invoke(project_id="stiffness-post", arguments=[...])` 或已注册的 `stiffness_*` 专用 MCP 工具；禁止在终端裸跑可能命中旧环境的 `cae`，CLI 兜底使用 `%LOCALAPPDATA%\CAEToolkit\current\venv\Scripts\python.exe -I -m cae_toolkit.cli run stiffness-post -- <参数>`。
- **禁止全盘盲扫找文件**：指定 ODB 路径不存在且无附件/中转路径时，立即停止报阻塞，严禁扫描盘符根目录猜输入。

```bash
cae run stiffness-post -- runtime-info
cae run stiffness-post -- inspect --input <input.odb> --parameters '<JSON>' --wait
cae run stiffness-post -- plan --inspection-job <job_id> --output-dir <新目录> --parameters '<JSON>' --selections-file <选择JSON>
cae run stiffness-post -- run --plan <计划文件> --confirmed --wait
cae run stiffness-post -- status <job_id>
cae run stiffness-post -- result <job_id>
cae run stiffness-post -- plan-reports --source-job <已完成数值作业ID> --output-dir <新报告目录>
cae run stiffness-post -- run-reports --plan <报告计划JSON> --confirmed --wait
```

通用调用：`cae run stiffness-post -- call <业务操作名> --json-file <参数JSON> --wait`，业务名如 `inspect_odb`、`plan_analysis`，不带 `stiffness_` 前缀。

项目 MCP 工具：`stiffness_runtime_info`、`stiffness_inspect_odb`、`stiffness_plan_analysis`、`stiffness_run_analysis`、`stiffness_plan_reports`、`stiffness_run_reports`、`stiffness_job_status`、`stiffness_job_result`、`stiffness_job_log`、`stiffness_recover_job`、`stiffness_cancel_job`。

## 输入参数

| 参数 | 必填 | 说明 |
|---|---|---|
| `--input` | inspect | 一个或多个用户指定 ODB |
| `--parameters` | 否 | JSON 对象；工程参数必须展示并确认 |
| `--inspection-job` | plan | inspect 返回的作业 ID |
| `--output-dir` | plan | 新输出目录，不覆盖旧成果 |
| `--selections-file` | 歧义时 | 精确参考点/区域选择，不做隐式聚合 |
| `--plan` | run | 当前计划对象 |
| `--confirmed` | run/recover | 对当前计划或恢复操作的人类确认 |
| `--source-job` | 重建报告 | 已有注册数值和媒体摘要的已完成作业 |
| `--wait` | 否 | 等待终态；否则必须查询状态 |

## 操作流程

1. **运行时检查**：读取配置和模板信息，不启动 Abaqus。
2. **ODB 检查**：`inspect` 读取集合/历史候选，结果保存在私有账本。候选歧义时让用户选择 qualified 单参考点和精确 region。
3. **分析计划**：`plan` 返回输入 SHA、选择、参数、代码/模板绑定和新输出目录。展示 N/mm/ms 约定与风险，取得本次确认。
   - **安全边界内免二次确认（自动后处理）**：仅当工单已明确要求自动后处理，且**同时满足**以下 5 条时，`inspect → plan` 通过后可直接执行 `run --confirmed`，无需停下二次等待：
     1. 输入 ODB 来自本工单上游求解通过且 SHA-256 核验一致的产物；
     2. `result_validation.status == "passed"` 且 `error_count == 0`；
     3. 测量参考点/历史区域候选**唯一**（多候选歧义仍强制停止）；
     4. 工单已明确单位制 `N/mm/ms` 及标准参数（滤波截止频率 `3.0/ms`、拟合区间 `20–140 N`、保留既有峰值逻辑）；
     5. 输出目录为新建空目录且全程无 GUI。
   - 任一条件不满足时必须停止并报告真实原因，不得猜测或绕过。
4. **执行分析**：`run --plan ... --confirmed`。queued 只是本机任务提交。
5. **读取与收尾**：`result` 检查实际阶段和清理状态，仅从 `result.files` 交付成果。completed 必须满足数值、Excel/CSV、动画、汇总和 PPT 通过且 `intermediate_files=cleaned`。
6. **重建报告（可选）**：私有账本中的注册数值和最终 AVI 摘要未变时，`plan-reports` → `run-reports` 到新目录；不依赖已删除 JSON，不重复读取 ODB。
7. **结果正确性核对**：核对 ODB/历史输出、单位、参数、数值和媒体结构证据；不通过 GUI 打开软件播放，未完成的播放/物理验收保持未验证。

## 输出与验收

检查 `result.files` 中的 Excel/CSV、双视角 AVI、原模板 PPT 是否对应当前输入哈希和参数；递归核对最终目录没有清单外文件。数值及必要恢复数据保存在私有账本，不作为额外 JSON 交付。部分阶段失败或清理失败报告 partial/failed，不冒充完整报告。

保留项目既有滤波、20..140N 拟合、60%/5N 峰值及全局最大值回退逻辑，不用其他算法替代。开裂字段是启发式指标，不是物理损伤证明。

## 失败、取消与恢复

- 输入、模板或参数变化后重新计划并确认，不复用旧计划。
- completed、partial、failed、cancelled、interrupted 均清理本任务工作目录和非交付文件。必要数值数据先登记到私有账本；JSON 检查点、日志、SVG/PNG、测试/审计脚本和媒体暂存不留作成果。
- **任务结束或停止后必须删除本任务产生的临时文件、测试文件和临时脚本**；只保留已登记的 `history.csv`、`stiffness.xlsx`、`stiffness_FU_curve.xlsx`、双视角 AVI、`stiffness_summary.xlsx` 和报告 PPTX，多个 ODB 按输入分目录。
- `cancel` 的 requested 不等于清理完成，持续查询到 `intermediate_files=cleaned`；worker 已退出时清理遗留取消任务，不在进程活动或归属/退出无法证明时提前删除目录。
- 报告进程记录统一在私有任务目录；旧输出侧记录经归属核验后才纳入恢复及退出检查。中断记录缺少收尾字段也必须完成归档/清理，恢复不能只清除标志。
- `cleanup_required=false` 但仍为 `cleanup_pending` 时继续恢复收尾，不重建报告。归档后客户端中断可重试；查询、恢复、worker 收尾共用任务级锁，按最新账本处理，不重复删除或覆盖已清理结果。
- Excel/CSV/F-U 的 `artifact_sha256` 和汇总 `summary_sha256` 必须与导出时摘要一致；变化、损坏或缺失时不交付成功，不重新哈希当验收基准，不删除被改写的成果。
- 文件与目录按实际路径规范化，Windows 尾点/尾空格别名不能当作未登记文件；删除前核对成果仍存在并在自有输出内，检查点按规范路径归档。
- AVI 复制后核对原登记摘要及结构，成功才发布；失败清理复制临时文件，不刷新摘要接受变化后的媒体。
- 历史失败保存在 `source_provenance`，当前报告按当前阶段判定，不继承旧 post_numerical/exports 失败；源数值失败/缺失仍不能升级为成功，缺双视角仍不能生成完整报告。
- Agent 自建且位于工具工作目录外的计划/测试文件也需记录归属并在收尾删除；不扫描或删除其它任务和用户目录。共享账本、配置、串行锁不是交付文件，不因本任务清理删除。
- `cancel` 只停止本项目拥有的本机任务，不终止用户已有 Abaqus/PowerPoint。
- `cleanup_required=true` 或 `intermediate_files=cleanup_required` 时先确认进程归属，再使用 `recover --confirmed`；无法证明归属或退出时保留必要恢复证据并报告阻塞，不报完整完成。
- 没有有效数值时拒绝重建完整报告。

## 实机验收状态

真实 ODB 与目标 Office 播放尚未完成验收；离线测试和媒体结构检查不能代替实机结果。
