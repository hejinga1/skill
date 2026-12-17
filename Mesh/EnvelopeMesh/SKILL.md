---
name: envelopemesh
version: 0.1.0
description: Use when inspecting, planning or running HyperMesh envelope Hex8 meshing on an isolated HM copy.
platforms: [windows]
---

# EnvelopeMesh — 独立包络六面体网格工具

## Mesh 全局约束（必须执行）

- 只接受 `.hm` 输入，最终只交付一个 `.hm`；不接受 STEP 或其它格式作为公共输入。
- 只负责网格划分、网格优化、质量检查和独立重载验收；拒绝几何修复、材料、属性、接触、摩擦、绑定、载荷、工况、求解、HPC、后处理及 CAD 语义修复等非网格任务。
- 不检查用户软件许可证，不要求许可证证明或日志；直接调用用户已配置的 HyperMesh/SimLab 和脚本，实际报错时如实报告。
- 任务成功、失败或取消都清理全部中间文件。失败时返回最近一个已验收的上一步 HM；没有成功步骤时返回原始输入 HM，并在结果中给出路径和 SHA-256。

API/CLI/MCP 共用 `envelopemesh_*` 10 个工具，详细契约见 `docs/INTEGRATION.md`。实际工具前缀以 harness 发现结果为准。不要直接执行内部 Tcl、worker 或原 GUI 脚本。

## 适用范围

Windows HyperMesh 2020，存在的 HM，用户指定的包络目标。`components` 模式按整个组件取包络源，`solids` 模式按每个实体取包络源。目标组件必须已有几何且当前没有单元；拒绝 `_envTmp*` 工作组件残留。网格方式严格按原 `envelope.tcl`：默认 `adapt_oblique=true`、`orientation=auto`，从源几何点云（实体边线顶点 + 每条边 129 个采样点；组件含其实体、单元节点与组件节点）求 XY 凸包，取最小面积旋转矩形（角度归一化到 (-45,45]，面积并列取 |angle| 较小者），Z 范围取原生包围盒，再在旋转局部坐标系内直接 `*createnode` / `*createlist nodes` / `*createelement 208` 生成结构化 Hex8 网格，并做结构检查，支持斜器件（仅绕全局 Z 轴旋转）。`adapt_oblique=false` 或 `orientation=axis` 时退回原脚本轴对齐路径：沿包围盒最短边切 `min_layers` 片，逐片 solidmap 后缝合。不负责 STEP、Geom-Clean、SimLab、Abaqus 或提交求解。

参数尺寸遵循模型原坐标单位，不推断为毫米。默认 mesh_size=0.5、mesh_min_size=0.025、jacobian=0.7、min_layers=2（允许 1..1000）、orientation=auto、angle=0.0、adapt_oblique=true。`orientation` 取 `auto`（自动识别斜器件角度）、`axis`（强制轴对齐）或 `angle`（使用 `angle` 指定的度数）。

## 调用流程

1. 用户明确输入路径、目标组件名或实体 ID 及新输出路径；输出父目录必须存在，输出文件不得已存在。
2. `envelopemesh_runtime_info` 查看配置，必要时要求配置 hmbatch.exe；原生 runtime 工作目录必须为 ASCII 路径，或具有可用的 Windows 8.3 短路径别名。该工具不启动软件。
3. `envelopemesh_inspect` 只读检查冻结模型副本；查询 `envelopemesh_job_result` 获取组件/实体计数与包围盒。eligible 只是数量初筛，不是几何或质量验收。
4. `envelopemesh_plan` 生成计划，展示输入/输出/参数/目标模式，取得针对该计划的明确确认。plan 不启动 HyperMesh。
5. 用同一计划调用 `envelopemesh_run(plan=..., confirmed=true)`。queued 只表示提交成功；持续通过 job_status/job_result 获取结果。
6. 只有嵌套 result 的 success=true、status=completed、validation_status=passed、validation_passed=true 且有 output_path 才可交付完整新 HM。
7. 显式 `allow_partial=true` 时，逐目标结果写入 `target_results`。只要存在失败目标，就不发布 partial HM，而是返回最近一个已验收的上一步 HM（无则原输入）；结果保留 `status=partial` 和成功目标的验收范围，`solver_ready=false`。partial 不可 retry。
首次“包络”请求不等于确认；重试也必须用户明确确认。失败不自动改名、重试或发布半成品。输入/代码漂移需要新计划。

## 安全与验收边界

- 只在冻结副本上操作，不覆盖源模型/已有输出。拒绝目标组件已有单元和 `_envTmp*` 残留。
- 第二进程独立重载，复验 Hex8 质量、包围盒一致性、体积比、逐组件单元归属与原模型结构/引用快照。
- `solver_ready=false`；不承诺所有材料卡片或节点/单元级求解引用可直接使用。
- 真实 HM 端到端验收尚未完成。不得用离线/MCP 测试通过替代生产可用证明。
- 同一 profile 使用 MCP 或 Hermes 插件之一；共享任务时指向同一可信 runtime。