---
name: envelopemesh
version: 0.1.0
description: Use when inspecting, planning or running HyperMesh envelope Hex8 meshing on an isolated HM copy.
platforms: [windows]
---

# EnvelopeMesh — 独立包络六面体网格工具

API/CLI/MCP 共用 `envelopemesh_*` 10 个工具，详细契约见 `docs/INTEGRATION.md`。实际工具前缀以 harness 发现结果为准。不要直接执行内部 Tcl、worker 或原 GUI 脚本。

## 适用范围

有许可证的 Windows HyperMesh 2020，存在的 HM，用户指定的包络目标。`components` 模式按整个组件包围盒；`solids` 模式按每个实体包围盒。目标组件必须已有几何且当前没有单元；拒绝 `_envTmp*` 工作组件残留。算法沿包围盒最短边切 `min_layers` 片，逐片 solidmap 后缝合，单元移入目标组件。不负责 STEP、Geom-Clean、SimLab、Abaqus 或提交求解。

参数尺寸遵循模型原坐标单位，不推断为毫米。默认 mesh_size=0.5、mesh_min_size=0.025、jacobian=0.7、min_layers=2（允许 1..1000）。

## 调用流程

1. 用户明确输入路径、目标组件名或实体 ID 及新输出路径；输出父目录必须存在，输出文件不得已存在。
2. `envelopemesh_runtime_info` 查看配置，必要时要求配置 hmbatch.exe 和许可证。该工具不启动软件。
3. `envelopemesh_inspect` 只读检查冻结模型副本；查询 `envelopemesh_job_result` 获取组件/实体计数与包围盒。eligible 只是数量初筛，不是几何或质量验收。
4. `envelopemesh_plan` 生成计划，展示输入/输出/参数/目标模式，取得针对该计划的明确确认。plan 不启动 HyperMesh。
5. 用同一计划调用 `envelopemesh_run(plan=..., confirmed=true)`。queued 只表示提交成功；持续通过 job_status/job_result 获取结果。
6. 只有嵌套 result 的 success=true、status=completed、validation_status=passed、validation_passed=true 且有 output_path 才可交付完整新 HM。
7. 显式 `allow_partial=true` 时，逐目标结果写入 `target_results`；至少一个成功才发布 `status=partial`，验收范围为成功目标（`validation_status=passed_for_successful_targets`），`solver_ready=false`。partial 不可 retry。
首次“包络”请求不等于确认；重试也必须用户明确确认。失败不自动改名、重试或发布半成品。输入/代码漂移需要新计划。

## 安全与验收边界

- 只在冻结副本上操作，不覆盖源模型/已有输出。拒绝目标组件已有单元和 `_envTmp*` 残留。
- 第二进程独立重载，复验 Hex8 质量、包围盒一致性、体积比、逐组件单元归属与原模型结构/引用快照。
- `solver_ready=false`；不承诺所有材料卡片或节点/单元级求解引用可直接使用。
- 真实 HM 端到端验收尚未完成。不得用离线/MCP 测试通过替代生产可用证明。
- 同一 profile 使用 MCP 或 Hermes 插件之一；共享任务时指向同一可信 runtime。