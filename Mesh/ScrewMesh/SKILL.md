---
name: screwmesh
version: 0.1.0
description: Use when inspecting, planning or running HyperMesh screw Hex8 meshing, optional hole-angle alignment, or SimLab-backed structure Tet meshing on an isolated HM copy.
platforms: [windows]
---

# ScrewMesh — 独立螺丝六面体网格工具

API/CLI/MCP 共用 `screwmesh_*` 10 个工具，详细契约见 `docs/INTEGRATION.md`。实际工具前缀以 harness 发现结果为准。不要直接执行内部 Tcl、worker 或原 GUI 脚本。

## 适用范围

有许可证的 Windows HyperMesh 2020，存在的 HM，用户指定的螺丝组件与可选结构件组件。螺丝与结构件组件必须已有几何且当前没有单元，两列表互斥。算法从圆柱面/线识别螺栓并程序化生成帽部+杆部 Hex8，可选用结构件孔圆硬点角度对齐参考方向。只处理近似 Z 轴（±Z，法向容差约 0.05）的圆柱；可选 `stage=structure_tet` 通过外部 SimLab 脚本修复结构件四面体。不负责 STEP、Geom-Clean、Abaqus 提交或求解。

参数尺寸遵循模型原坐标单位，不推断为毫米。默认 mesh_size=0.5、mesh_min_size=0.025、jacobian=0.7、head_layers=2、collapse=0.1、holnum=8；核心 Jacobian 修复门槛固定 0.7。

## 调用流程

1. 用户明确输入路径、螺丝/结构件组件名及新输出路径；输出父目录必须存在，输出文件不得已存在。
2. `screwmesh_runtime_info` 查看配置，必要时要求配置 hmbatch.exe 和许可证。该工具不启动软件。
3. `screwmesh_inspect` 只读检查冻结模型副本；查询 `screwmesh_job_result` 获取组件的螺栓数、单元数与包围盒。bolt_count 只是识别初筛，不是质量验收。
4. `screwmesh_plan` 生成计划，展示输入/输出/参数/结构件列表，取得针对该计划的明确确认。plan 不启动 HyperMesh。
5. 用同一计划调用 `screwmesh_run(plan=..., confirmed=true)`。queued 只表示提交成功；持续通过 job_status/job_result 获取结果。
6. 只有嵌套 result 的 success=true、status=completed、validation_status=passed、validation_passed=true 且有 output_path 才可交付新 HM。

## SimLab 结构件四面体（可选）

- 仅 `stage=structure_tet` 启用；必须提供 `structure_component_names`，不需要螺丝组件。
- 配置 `software.simlab_path`、`software.meshopt_script`、`software.inpclean_script`，或对应 `SCREWMESH_SIMLAB_PATH`、`SCREWMESH_MESHOPT_SCRIPT`、`SCREWMESH_INPCLEAN_SCRIPT`。脚本由调用方提供并审查，不随包内置。
- meshopt 脚本接口：`<SimLab> -auto <meshopt_script> <input.inp> <output.inp> <collapse> <mesh_min_size> -nographics`；input-clean 脚本接口：`<SimLab> -auto <inpclean_script> <input.inp> <output.inp> -nographics`。`holnum` 用于 HyperMesh Tetmesh 的 2D 参数。
- 执行链为 HyperMesh Tetmesh → INP 导出 → SimLab meshopt → SimLab input-clean → 重新导入 → 独立 Tet4/Tet10 重载验收。任一阶段失败、超时、进程归属不明或输出为空都不发布。
- 当前只有离线测试，真实 HyperMesh/SimLab 端到端尚未验收；不得把脚本退出或 INP 存在描述为网格质量通过。

首次“划螺丝”请求不等于确认；重试也必须用户明确确认。失败不自动改名、重试或发布半成品。输入/代码漂移需要新计划。

## 安全与验收边界

- 只在冻结副本上操作，不覆盖源模型/已有输出。拒绝目标组件已有单元。
- 第二进程独立重载，复验 Hex8 或 Tet4/Tet10 质量、逐组件单元集合与包围盒、原模型（含结构件几何）结构/引用快照。
- `solver_ready=false`；不承诺螺栓尺寸、螺纹细节或求解引用可直接使用。
- 真实 HM 端到端验收尚未完成。不得用离线/MCP 测试通过替代生产可用证明。
- 同一 profile 使用 MCP 或 Hermes 插件之一；共享任务时指向同一可信 runtime。