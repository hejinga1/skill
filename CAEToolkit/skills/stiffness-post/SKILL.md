---
name: stiffness-post
description: 检查用户确认的 N/mm/ms Abaqus ODB，生成刚度数值、Excel/CSV、曲线、双视角 AVI 和原模板 PPT，不提交求解。
---

# 刚度后处理

## 适用场景

用户明确选择 ODB，确认单位制为 N/mm/ms、时间截止 3.0/ms，需要刚度数值和/或报告。ODB 文件存在不能证明单位正确。本项目不提交求解、不修改模型。

## 前置检查

1. `cae capabilities` 中 `stiffness-post` 可用。
2. 运行 `cae run stiffness-post -- runtime-info`，核对配置、Abaqus/Office 相关路径和模板。
3. 用户明确输入 ODB、输出新目录、参考点/区域选择和参数。
4. 确认 N/mm/ms；3.0/ms = 3 kHz = 3000 Hz，不得把滤波参数改成 3000。
5. 告知用户分析/报告会启动本机作业并可能调用 Abaqus/PowerPoint；运行条件未验证时不得声称可用。

## 调用方式

```bash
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
2. **ODB 检查**：`inspect` 读取集合/历史候选并生成数值检查点。候选歧义时让用户选择 qualified 单参考点和精确 region。
3. **分析计划**：`plan` 返回输入 SHA、选择、参数、代码/模板绑定和新输出目录。展示 N/mm/ms 约定与风险，取得本次确认。
4. **执行分析**：`run --plan ... --confirmed`。queued 只是本机任务提交。
5. **读取结果**：`result` 检查各阶段实际状态；completed 必须在请求的数值、Excel/CSV、曲线、动画和 PPT 阶段都通过时才能报告完整交付。
6. **重建报告（可选）**：已有数值/媒体摘要未变时，`plan-reports` → `run-reports` 到新目录，不重复读取 ODB。
7. **人工播放**：AVI/PPT 结构检查通过后，仍需目标 PowerPoint 实际播放验证。

## 输出与验收

检查数值快照、Excel/CSV、曲线、双视角 AVI、原模板 PPT 是否对应当前输入哈希和参数。部分阶段失败时报告 partial，不冒充完整报告。

保留项目既有滤波、20..140N 拟合、60%/5N 峰值及全局最大值回退逻辑，不用其他算法替代。开裂字段是启发式指标，不是物理损伤证明。

## 失败、取消与恢复

- 输入、模板或参数变化后重新计划并确认，不复用旧计划。
- partial/failed 保留已通过数值检查点和诊断，不自动覆盖输出。
- `cancel` 只停止本项目拥有的本机任务，不终止用户已有 Abaqus/PowerPoint。
- `cleanup_required=true` 时先人工确认进程归属和清理结果，再使用 `recover --confirmed`；归属不明则停止。
- 没有有效数值时拒绝重建完整报告。

## 实机验收状态

真实 ODB 与目标 Office 播放尚未完成验收；离线测试和媒体结构检查不能代替实机结果。
