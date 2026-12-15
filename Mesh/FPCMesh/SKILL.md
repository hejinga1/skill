---
name: fpcmesh
version: 0.1.0
description: Use when inspecting, planning or running HyperMesh FPC thin-wall shell+thickness meshing on an isolated HM copy.
platforms: [windows]
---

# FPCMesh — 独立 FPC 薄壁网格工具

API/CLI/MCP 共用 `fpcmesh_*` 10 个工具，详细契约见 `docs/INTEGRATION.md`。实际工具前缀以 harness 发现结果为准。不要直接执行内部 Tcl、worker 或原 GUI 脚本。

## 适用范围

有许可证的 Windows HyperMesh 2020，存在的 HM，用户明确指定的 FPC 组件。每个目标组件必须有薄壁实体、且当前没有单元；拒绝已有 `tempfpc`、`tempfpcsolid` 或 `FPC_FAILED_*` 组件。原算法生成上表面四边形网格并按料厚拉伸 Hex8，体单元放回原实体所在组件；要求圆弧至少 3 个内部硬点、4 段网格。不负责 STEP、Geom-Clean、SimLab、Abaqus 或提交求解。

参数尺寸遵循模型原坐标单位，不推断为毫米。默认 mesh_size=0.5、mesh_min_size=0.05、jacobian=0.7、thick_layers=1、四边形 135/45 度、三角形 120/20 度。

## 调用流程

1. 用户明确输入路径、精确组件名及新输出路径；输出父目录必须存在，输出文件不得已存在。
2. `fpcmesh_runtime_info` 查看配置，必要时要求配置 hmbatch.exe 和许可证。该工具不启动软件。
3. `fpcmesh_inspect` 只读检查冻结模型副本；查询 `fpcmesh_job_result` 获取组件计数、料厚查询和 eligible 初筛。eligible 不是几何或质量验收。
4. `fpcmesh_plan` 生成计划，展示输入/输出/参数/风险，取得针对该计划的明确确认。plan 不启动 HyperMesh。
5. 用同一计划调用 `fpcmesh_run(plan=..., confirmed=true)`。queued 只表示提交成功；持续通过 job_status/job_result 获取结果。
6. 只有嵌套 result 的 success=true、status=completed、validation_status=passed、validation_passed=true 且有 output_path 才可交付新 HM。查询外层 success 不是网格成功。

首次“处理 FPC”请求不等于确认；重试也必须用户明确确认。失败不自动改名、重试或发布半成品。输入/代码漂移需要新计划。取消、超时和清理失败不得当作完成。

## 安全与验收边界

- 只在冻结副本上操作，不覆盖源模型/已有输出。拒绝既有工作区组件和目标组件已有单元。
- 第二进程独立重载，复验 Hex8 质量、圆弧分段、体积比、逐组件单元归属与原模型结构/引用快照。
- `solver_ready=false`；不承诺所有材料卡片或节点/单元级求解引用可直接使用。
- 真实 HM 端到端验收尚未完成。不得用离线/MCP 测试通过替代生产可用证明。
- 同一 profile 使用 MCP 或 Hermes 插件之一；共享任务时指向同一可信 runtime。不自动安装 Hermes 插件、修改配置或重启 Gateway。
