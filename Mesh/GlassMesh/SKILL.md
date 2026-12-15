---
name: glassmesh
version: 0.2.1
description: Inspect, plan and run the source-synchronized portable HyperMesh glass Hex8 pipeline on an isolated HM copy; understand upstream staged, recovery and diagnostic capabilities and their current exposure limits.
platforms: [windows]
---

# GlassMesh — 独立玻璃网格工具

API/CLI/MCP 共用 `glassmesh_*` 10 个工具，详细契约见 `docs/INTEGRATION.md`。实际工具前缀以 harness 发现结果为准。不要直接执行内部 Tcl、worker 或原 GUI 脚本。

## 适用范围

有许可证的 Windows HyperMesh 2020，存在的 HM，单个未切分、无已有单元的玻璃实体。精确组件名需符合 `TP-LENS-R-<material>`；不自动改名，plan 阶段即校验组件名与 material 精确匹配。当前 portable 入口执行源脚本的自动全流程：九宫格切分 → 接缝抑制 → 二次 9→17 区域切割 → 四角/缺口硬点 → 表面网格与角区 Mapping → 上下壳投影 → 厚度方向 Hex8 实体网格 → 14 个集合与最终审计。不负责 STEP、Geom-Clean、SimLab、Abaqus 或提交求解。

参数尺寸遵循模型原坐标单位，不推断为毫米。Portable 默认 mesh_size=0.8、mesh_min_size=0.025、jacobian=0.7、corner_size=0.3、corner_arc_factor=1.2、thick_layers=4、skip_meshed_faces=true、material=CG5。源 `Glassmesh.tcl` 的 `cornerArcFactor` 默认是 1.1；portable 为保持既有契约仍传 1.2，不得混淆两套默认值。`skip_meshed_faces` 为兼容参数；当前 portable 输入要求无已有单元，因此正常流程中不起作用。

## 原始 Glassmesh.tcl 能力映射

以下能力来自 `D:/jiaoben/abaquspost/PluginResourcePack/mesh/Glassmesh.tcl`。Skill 必须区分“脚本具备”“core 已包含”和“当前 portable API 已暴露”，不得把内部过程说成独立 MCP 工具。

| 原始脚本能力 | 主要过程/入口 | 当前 portable 暴露情况 |
|---|---|---|
| 自动全流程 | `generateGlassMesh` → `partitionGlass` → `addCornerHardPoints` → `meshGlassFaces` → `finishGlassMesh` | 已暴露；driver 按 split/seams/secondary_split/hardpoints/surface/solids 执行同一顺序 |
| 手动分阶段 | `partitionGlass`、`addCornerHardPoints`、`meshGlassFaces`、`finishGlassMesh` | 未暴露为独立公共工具；plan/run 只执行完整流程 |
| 九宫格切分与接缝抑制 | `splitGlass`、`suppressGlassSeams` | 已包含并自动执行 |
| 二次区域切割（9→17） | `splitSecondaryRegions` / `SecondarySplit::run` | 已包含并自动执行；不是独立公共工具 |
| 四角硬点与缺口硬点 | `addCornerHardPoints`、`addNotchHardPoints` | 已包含并自动执行 |
| 表面网格、角区 Mapping 与上下壳投影 | `meshGlassFaces`、`Mapping::replace`、`projectBottomShell`、`pairSolidShells` | 已包含并自动执行；Mapping 不是独立公共工具 |
| 最终集合/质量审计 | `buildGlassSets`、`buildCoatSets`、`Mapping::finalAudit` | 已包含并自动执行 |
| 人工面网格/冷重载恢复 | `meshGlassFacesManual`、`manualSurfaceComplete`、`resumeGlassSurfaceState` | helper 已包含在 core，但公共 API 未暴露；当前输入仍要求无已有单元，retry 从冻结输入完整重跑 |
| 补带策略 | `bandPolicy=auto|forceSkip|forceStrict`，结果 `bandState=strict|skipped|rebuilt` | core 支持策略变量，但公共 plan 参数未暴露；当前只能使用自动判定 |
| 诊断报告 | 面分类、上下配对、四角侧面边、上下面 bbox 报告 | core 仅有按需加载器；`Glassmesh_debug.tcl` 未随包内置，且未暴露为 MCP 工具 |
| 参数重置 | `resetState` | 内部 helper，不属于 portable API |
| GUI 选择/保存/面板 | `SelectComp`、`Savehm`、`CreateUserPanel`、`DropProcessGlassmesh` | 已从 headless core 移除，不属于 portable API |

## 调用流程

1. 用户明确输入路径、精确组件名及新输出路径；路径属于执行机，输出父目录必须存在。
2. `glassmesh_runtime_info` 查看配置，必要时要求配置 hmbatch.exe 和许可证。该工具不启动软件。
3. `glassmesh_inspect` 只读检查冻结模型副本；查询 `glassmesh_job_result` 获取组件。eligible 仅是数量/命名初筛，不是几何或质量验收。
4. `glassmesh_plan` 生成计划，展示输入/输出/参数/风险，取得针对该计划的明确确认。plan 不启动 HyperMesh。
5. 用同一计划调用 `glassmesh_run(plan=..., confirmed=true)`。queued 只表示提交成功；持续通过 job_status/job_result 获取结果。
6. 只有嵌套 result 的 success=true、status=completed、validation_status=passed、validation_passed=true 且有 output_path 才可交付新 HM。查询外层 success 不是网格成功。

首次“处理玻璃”请求不等于确认；重试也必须用户明确确认。失败不自动改名、重试或发布半成品。输入/代码漂移需要新计划。取消、超时和清理失败不得当作完成。

## 何时停止并转原生流程

遇到以下请求时，当前 portable 10 工具契约无法完成，应停止并说明缺口，不得伪造阶段成功：

- 要求从已有面网格、人工修复面或冷重载状态继续拉伸；
- 要求单独执行切分、接缝抑制、二次切割、硬点、表面、Mapping 或实体阶段；
- 要求显式设置 `bandPolicy=forceSkip/forceStrict`；
- 要求执行面分类、上下配对、四角侧面边或上下面 bbox 诊断报告；
- 输入已切分、已有单元、存在 `tempcomp` 或需要自动改名。

这些场景需要用户提供隔离模型，并在独立的原生 HyperMesh/脚本流程中处理和验收。正常 portable run 已自动包含二次切割与 Mapping，无需另寻原生入口。

## 安全与验收边界

- 只在冻结副本上操作，不覆盖源模型/已有输出。保留源脚本算法；拒绝既有 tempcomp、目标涂层组件和目标集合的命名冲突。
- 第二进程独立重载，复验 Hex8 质量、14 个集合与结构引用快照。厚度校验不等于完整几何厚度分析。
- 14 个集合在最终审计和独立重载中均须非空、无重复、精确划分全部涂层壳单元；涂层节点须与体网格耦合。涂层壳质量在源算法中为 warning 级，不作为 portable validation 的失败判据；Hex8 体单元质量按 `jacobian` 阈值强制验收。
- `solver_ready=false`；不承诺所有材料卡片或节点/单元级求解引用可直接使用。
- 旧 0.2.1 core 记录过一次真实 HM 端到端验收；本次源同步 core 尚未重新实机验收。不得用离线/MCP 测试通过替代生产可用证明。
- 同一 profile 使用 MCP 或 Hermes 插件之一；共享任务时指向同一可信 runtime。不自动安装 Hermes 插件、修改配置或重启 Gateway。
