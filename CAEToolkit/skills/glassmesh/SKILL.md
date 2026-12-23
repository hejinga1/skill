---
name: glassmesh
description: 对指定的单块未切分玻璃组件执行源同步的 portable HyperMesh Hex8 自动流程（含二次切割与 Mapping），遵循原始 Glassmesh.tcl 的组件命名、四步入口和算法逻辑，并识别分阶段、恢复、策略覆盖和诊断能力的暴露边界。
---

# 玻璃网格

## Mesh 全局约束（必须执行）

- 只接受 `.hm` 输入，最终只交付一个 `.hm`；不接受 STEP 或其它格式作为公共输入。
- 只负责网格划分、网格优化、质量检查和独立重载验收；拒绝几何修复、材料、属性、接触、摩擦、绑定、载荷、工况、求解、HPC、后处理及 CAD 语义修复等非网格任务。
- 不检查用户软件许可证，不要求许可证证明或日志；直接调用用户已配置的 HyperMesh/SimLab 和脚本，实际报错时如实报告。
- 任务成功、失败或取消都清理全部中间文件。失败时返回最近一个已验收的上一步 HM；没有成功步骤时返回原始输入 HM，并在结果中给出 `fallback_path` / `fallback_sha256`。

## 指定原脚本约束（必须执行）

- 严格依据指定来源标识 `PluginResourcePack/Mesh/Glassmesh.tcl`（相对标识，不是运行时路径；原文件位置由用户/部署配置提供）；212 个非 GUI 过程的名称、参数和函数体保持原样，SHA-256 为 `01a67f198008f0a8b893548fd816dd91c8809b7515901db14f36dda92a6b2c26`，源指纹见 `src/glassmesh/native/source_contract.json`。
- run 直接调用原 `generateGlassMesh`，依次为 `partitionGlass` → `addCornerHardPoints` → `meshGlassFaces` → `finishGlassMesh`；不自行拆解、替换或重排原流程。
- driver 复现原自动按钮的前置保存与 `withPerfOptions { generateGlassMesh }` 调用；组件选择后调用原 `normalizeGlassCompName`，不在 plan 阶段擅自拒绝或改名。
- `corner_arc_factor` 默认是原脚本的 `1.1`，不得继续用适配器的 1.2 默认覆盖。二次 9→17 切割、Mapping、壳配对、厚度网格及集合审计均沿用原过程。
- 原 GUI 回调不作为 MCP 工具。输入不适用、原脚本报错或验收失败时如实返回回退 HM，不修改算法或放宽检查。

## 适用场景

Windows HyperMesh 2020 上已有 HM，包含单个未切分、无已有单元的玻璃实体。组件名按原脚本 `normalizeGlassCompName` 规则处理为 `TP-LENS-R-<material>`；命名冲突或改名失败时保留原脚本的提示与回退行为。当前 portable 入口执行源脚本自动全流程：九宫格切分 → 接缝抑制 → 二次 9→17 区域切割 → 四角/缺口硬点 → 表面网格与角区 Mapping → 上下壳投影 → 厚度 Hex8 → 14 个集合与最终审计。不负责 STEP 导入、Geom-Clean、SimLab、Abaqus 或求解。

## 原始脚本能力与当前暴露

| 原始 `Glassmesh.tcl` 能力 | 当前 portable API |
|---|---|
| `generateGlassMesh` 自动全流程 | 已暴露；直接调用原 `generateGlassMesh` 四步入口 |
| 手动分阶段：`partitionGlass`、`addCornerHardPoints`、`meshGlassFaces`、`finishGlassMesh` | 未暴露为独立公共工具 |
| 二次区域切割 9→17：`splitSecondaryRegions` / `SecondarySplit::run` | 已包含并自动执行；不是独立公共工具 |
| 角区 Mapping：`Glassmesh::Mapping::replace` / `Mapping::finalAudit` | 已包含并自动执行；不是独立公共工具 |
| 人工面网格与冷重载恢复：`meshGlassFacesManual`、`manualSurfaceComplete`、`resumeGlassSurfaceState` | helper 已包含在 core，但公共 API 未暴露；retry 从原始 HM 完整重跑 |
| 补带策略 `bandPolicy=auto|forceSkip|forceStrict` | core 有变量，公共 plan 参数未暴露；只能自动判定 |
| 面分类、上下配对、四角侧面边、上下面 bbox 诊断报告 | core 仅有按需加载器；诊断文件未随包内置，且未暴露为 MCP 工具 |
| GUI 选择、保存和面板 | 已从 headless core 移除 |

遇到上表“未暴露”能力时停止并说明缺口，不得把内部 Tcl 过程表述为独立 MCP 工具，也不得伪造阶段成功。正常 portable run 已自动包含二次切割与 Mapping。

## 前置检查

`runtime-info` 会只读探测本机 HyperMesh，并在 `software_discovery` 中返回候选路径、版本和来源。显式配置优先；只有一个候选时自动采用，多个候选时必须让用户确认，不得擅自选择版本或安装软件。

1. `cae capabilities` 中 `glassmesh` 可用。
2. 运行 `cae run glassmesh -- runtime-info`，核对 hmbatch 路径和配置；原生 runtime 工作目录必须为 ASCII 路径，或具有可用的 Windows 8.3 短路径别名。该命令不启动软件。
3. 用户明确输入 HM、组件名和新输出 HM 路径；输出父目录必须存在。
4. 确认尺寸采用模型原坐标单位，不自动推断或转换为 mm。
5. 告知用户 run 会启动 HyperMesh 并写入冻结副本；不检查或管理许可证。HyperMesh 安装须提供 Abaqus explicit 模板，driver 会从 `TEMPLATES_DIR` 自动解析并写入作业临时 `hypermesh.ini`。

## 调用方式（MCP 优先，严禁裸跑旧 PATH 与全盘盲扫）

优先调用已绑定的 `cae-toolkit` MCP（`cae_capabilities`、`cae_invoke`）；禁止在终端裸跑可能命中旧环境的 `cae`，CLI 兜底使用 `%LOCALAPPDATA%\CAEToolkit\current\venv\Scripts\python.exe -I -m cae_toolkit.cli`。指定输入路径不存在且无附件时立即停止报阻塞，严禁递归扫描盘符根目录。

```bash
cae run glassmesh -- plan --input <input.hm> --component <组件名> --output <new-output.hm> --parameters '<JSON>'
cae run glassmesh -- inspect --input <input.hm> --component <组件名> --wait
cae run glassmesh -- run --plan <计划文件> --confirmed --wait
cae run glassmesh -- status <job_id>
cae run glassmesh -- result <job_id>
```

项目 MCP 工具使用 `glassmesh_` 前缀：`glassmesh_runtime_info`、`glassmesh_inspect`、`glassmesh_plan`、`glassmesh_run`、`glassmesh_job_status`、`glassmesh_job_result`、`glassmesh_job_log`、`glassmesh_cancel_job`、`glassmesh_retry_job`、`glassmesh_list_jobs`。

统一 MCP 使用 `cae_invoke(project_id="glassmesh", arguments=[...])`。

## 输入参数

| 参数 | 必填 | 说明 |
|---|---|---|
| `--input` | 是 | 执行机上的已有 HM |
| `--component` | plan 必填 | 玻璃组件名；run 按原脚本规范改名，inspect 时可省略 |
| `--output` | plan 必填 | 新 HM 路径，不得覆盖源模型 |
| `--parameters` | 否 | JSON 对象，尺寸使用模型单位 |
| `--plan` | run 必填 | `plan` 返回的精确计划 |
| `--confirmed` | run/retry | 用户对当前计划的明确确认 |
| `--hypermesh-path` | 否 | 单次覆盖 hmbatch 路径 |
| `--wait` | 否 | 等待终态；不使用时必须显式查询状态 |

### parameters

| 字段 | 默认值 | 说明 |
|---|---|---|
| `mesh_size` | 0.8 | 全局网格尺寸 |
| `mesh_min_size` | 0.025 | 最小尺寸 |
| `jacobian` | 0.7 | Jacobian 阈值 |
| `corner_size` | 0.3 | 角区尺寸 |
| `corner_arc_factor` | 1.1 | 与原 `Glassmesh.tcl`、命名空间和 reset 默认值一致 |
| `thick_layers` | 4 | 厚度分层数 |
| `skip_meshed_faces` | true | 保留原脚本语义；正常新建流程中不起作用 |
| `material` | CG5 | 目标材料标识，用于原脚本组件命名与集合命名 |

## 操作流程

1. **只读检查**：`inspect` 获取真实组件和 eligible 初筛；eligible 不等于几何或质量通过。
2. **生成计划**：`plan` 校验输入、参数和输出，不启动 HyperMesh。展示输入/输出 SHA、组件、全部参数和写入风险。
3. **人工确认**：首次“处理玻璃”不等于确认；必须针对当前计划取得确认。
4. **执行**：`run --plan ... --confirmed`。queued 只表示提交成功。
5. **监控**：用 `status` 查询进度，必要时读取 `job_log`；终态读取 `result`。
6. **验收**：读取嵌套业务 result，不只看外层信封。

## 输出与验收

交付新 HM 需同时满足：

- 嵌套 `result.success=true`；
- `status=completed`；
- `validation_status=passed`；
- `validation_passed=true`；
- `output_path` 存在且与计划一致。

独立第二进程需复验 Hex8 质量、14 个约定集合、结构引用快照和原模型数据保持。14 个集合须非空、无重复、精确划分全部涂层壳单元，涂层节点须与体网格耦合。厚度校验不等于完整几何厚度分析；涂层壳质量在源算法中为 warning 级，Hex8 体单元按 `jacobian` 阈值强制验收。返回 `solver_ready=false`，材料卡和节点/单元级求解引用仍需下游核对。

## 失败、取消与恢复

- 失败不自动重试或交付半成品；返回最近一个已验收的上一步 HM（无则原输入），并清理全部中间文件。组件改名严格沿用原脚本逻辑。
- `cancel_job` 只取消本项目拥有的作业；queued 取消立即清理，running 取消由 worker 终止所属进程后清理；清理失败前不得开始另一原生执行。
- `retry_job` 需要再次明确确认，且只重跑同一计划；输入或代码变化必须新建计划。
- 不覆盖已有输出；既有空涂层组件、旧目标集合和 tempcomp 视为本任务拥有的可变对象，可在冻结副本内清理或重建，不修改源 HM。涂层组件若已有非空单元，仍可能触发最终集合精确划分验收失败。
- 需要人工面网格恢复、单独分阶段执行、显式 `bandPolicy` 覆盖或诊断报告时，转独立原生 HyperMesh/脚本流程；当前 portable retry 不复用跨会话 Tcl 状态。正常 run 已自动包含二次切割与 Mapping。

## 实机验收状态

旧 0.2.1 core 记录过一次真实 HM 端到端验收；本次源同步 core 尚未重新实机验收。未暴露路径不得视为已验收，MCP/离线测试通过也不代表生产玻璃模型可用。
