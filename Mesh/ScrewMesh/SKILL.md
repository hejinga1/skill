---
name: screwmesh
version: 0.1.0
description: Use when inspecting, planning or running HyperMesh screw Hex8 meshing, optional hole-angle alignment, or SimLab-backed structure Tet meshing on an isolated HM copy.
platforms: [windows]
---

# ScrewMesh — 独立螺丝六面体网格工具

## Mesh 全局约束（必须执行）

- 只接受 `.hm` 输入，最终只交付一个 `.hm`；不接受 STEP 或其它格式作为公共输入。
- 只负责网格划分、网格优化、质量检查和独立重载验收；拒绝几何修复、材料、属性、接触、摩擦、绑定、载荷、工况、求解、HPC、后处理及 CAD 语义修复等非网格任务。
- 不检查用户软件许可证，不要求许可证证明或日志；直接调用用户已配置的 HyperMesh/SimLab 和脚本，实际报错时如实报告。
- 任务成功、失败或取消都清理全部中间文件。失败时返回最近一个已验收的上一步 HM；没有成功步骤时返回原始输入 HM，并在结果中给出路径和 SHA-256。

API/CLI/MCP 共用 `screwmesh_*` 10 个工具，详细契约见 `docs/INTEGRATION.md`。实际工具前缀以 harness 发现结果为准。不要直接执行内部 Tcl、worker 或原 GUI 脚本。

## 指定原脚本与执行顺序（必须遵守）

- 唯一算法依据：指定来源标识 `PluginResourcePack/Mesh/Screwmesh.tcl`（相对标识，不是运行时路径；原文件位置由用户/部署配置提供）。项目保留其 21 个非 GUI 网格过程的原始名称、参数列表和函数体，SHA-256 为 `3a6b9c5f5707f4e226bac58cf76cd2a6a3ce28d7b03d8cf1a371007a8041143d`，源指纹见 `src/screwmesh/native/source_contract.json`。
- 一次调用原 `GenScrewAndHole` 处理全部螺丝与结构件列表；不分组改调、不增加任意轴向识别，不改变原圆识别、孔处理、Hex8 生成、Jacobian 修复及 `nodecleartempmark`。
- `structure_tet` 必须调用原 `ScrewMesh` 过程，保留原 HyperMesh Tetmesh 的固定 30 孔分段、原 INP 交换顺序以及连续两次 `inpclean.bat`，不得省略或合并。外层仅准备用户脚本、配置软件路径、保存 HM 和进行独立验收。
- 不执行原 GUI 的选择、面板和保存回调；这些不属于 MCP 工具。原脚本实际错误或验收失败时返回真实错误和回退 HM，不为通过测试修改算法或放宽质量检查。

## 适用范围

Windows HyperMesh 2020，存在的 HM，用户指定的螺丝组件与可选结构件组件。螺丝与结构件组件必须已有几何且当前没有单元，两列表互斥。算法从圆柱面/线识别螺栓并程序化生成帽部+杆部 Hex8，可选用结构件孔圆硬点角度对齐参考方向。**严格沿用原脚本的近似 Z 轴（±Z，法向容差约 0.05）识别，不支持任意轴向、斜螺丝或斜孔适配。** 可选 `stage=structure_tet` 通过外部 SimLab 脚本修复结构件四面体。不负责 STEP、Geom-Clean、Abaqus 提交或求解。

参数尺寸遵循模型原坐标单位，不推断为毫米。默认 mesh_size=0.5、mesh_min_size=0.025、jacobian=0.7、head_layers=1、collapse=0.1、holnum=8；核心 Jacobian 修复门槛固定 0.7。`head_layers` 为螺帽轴向层数，公共计划默认显式传 1；原 Tcl 过程签名默认 2 不改写，但不会被公共入口省略该参数。公共 API 不接受 `adapt_oblique`。

## 调用流程

1. 用户明确输入路径、螺丝/结构件组件名及新输出路径；输出父目录必须存在，输出文件不得已存在。
2. `screwmesh_runtime_info` 查看配置，必要时要求配置 hmbatch.exe；原生 runtime 工作目录必须为 ASCII 路径，或具有可用的 Windows 8.3 短路径别名。该工具不启动软件。
3. `screwmesh_inspect` 只读检查冻结模型副本；查询 `screwmesh_job_result` 获取组件的螺栓数、单元数与包围盒。bolt_count 只是识别初筛，不是质量验收。
4. `screwmesh_plan` 生成计划，展示输入/输出/参数/结构件列表，取得针对该计划的明确确认。plan 不启动 HyperMesh。
5. 用同一计划调用 `screwmesh_run(plan=..., confirmed=true)`。queued 只表示提交成功；持续通过 job_status/job_result 获取结果。
6. 只有嵌套 result 的 success=true、status=completed、validation_status=passed、validation_passed=true 且有 output_path 才可交付新 HM。

## SimLab 结构件四面体（可选）

- 仅 `stage=structure_tet` 启用；必须提供 `structure_component_names`，不需要螺丝组件。
- 配置 `software.simlab_path`、`software.meshopt_script`、`software.inpclean_script`，或对应 `SCREWMESH_SIMLAB_PATH`、`SCREWMESH_MESHOPT_SCRIPT`、`SCREWMESH_INPCLEAN_SCRIPT`。脚本由调用方提供并审查，不随包内置。
- meshopt 接口仍为 `<SimLab> -auto <meshopt_sold.py> <temp.inp> <temp.inp> <collapse> <mesh_min_size> -nographics`，由原 `ScrewMesh` 生成并调用 batch。可提供原 `inpclean.bat` 原样复制；提供兼容 `.py` 时外层生成对应 batch，原过程连续调用两次。原 HyperMesh Tetmesh 的孔分段固定为 30，`holnum` 变量不覆盖这个源常量。
- 执行顺序为原 `ScrewMesh`：HyperMesh Tetmesh → INP 导出 → 删除工作会话目标网格 → meshopt batch → inpclean batch → inpclean batch → INP 重新导入，然后由外层保存 HM 并独立验收。不得用另写的导出/导入或单次 cleanup 链替代。任一实际执行或验收失败都返回回退 HM。
- 当前只有离线测试，真实 HyperMesh/SimLab 端到端尚未验收；不得把脚本退出或 INP 存在描述为网格质量通过。

首次“划螺丝”请求不等于确认；重试也必须用户明确确认。失败不自动改名、重试或发布半成品。输入/代码漂移需要新计划。

## 安全与验收边界

- 只在冻结副本上操作，不覆盖源模型/已有输出。拒绝目标组件已有单元。
- 第二进程独立重载，复验 Hex8 质量、逐组件单元集合与 Hex8 包围盒一致性，以及 Tet4/Tet10 质量和原模型（含结构件几何）结构/引用快照；Tet4/Tet10 不作包围盒验收。
- `solver_ready=false`；不承诺螺栓尺寸、螺纹细节或求解引用可直接使用。
- 真实 HM 端到端验收尚未完成。不得用离线/MCP 测试通过替代生产可用证明。
- 同一 profile 使用 MCP 或 Hermes 插件之一；共享任务时指向同一可信 runtime。
