# 四个网格项目能力缺口盘点（修补后）

对照原始脚本与 portable API/MCP/CLI 实现，缺口分为三类：

- **真实缺失**：原始脚本有、当前项目没有对应能力。
- **安全替代**：原始脚本在原模型内执行/回滚，当前项目用隔离副本、原子发布或更严格准入替代。
- **GUI 差异**：原始脚本的窗口、选择、表格、按钮交互，当前项目用 JSON/CLI/MCP 替代，不算功能缺失。

## 总表

| 项目 | 已补齐的真实能力 | 仍保留的安全替代 | GUI 差异 |
|---|---|---|---|
| pingbigaiMesh | 源面节点拓扑合并/收缩修复；显式 `surface_pending` 诊断 HM；修复后 `volume` 继续 | 原模型内事务回滚 → 隔离副本 + 原子发布；`retry_job` 仍是完整重跑 | 组件/实体选择、阶段按钮 → API/CLI/MCP |
| EnvelopeMesh | 逐目标部分成功与失败报告；失败目标清理；`min_layers=1..1000` | 原模型内失败清理 → 隔离副本 + 原子发布；partial 不可 retry | 组件/实体选择、保存按钮 → API/CLI/MCP |
| ScrewMesh | 可选 SimLab `structure_tet` 四面体流程；`collapse`、`holnum`；独立 Tet4/Tet10 验收 | 原模型内修改 → 隔离副本 + 原子发布；外部脚本必须显式配置和审查 | 组件选择、按钮 → API/CLI/MCP |
| PCBMesh | `face_pending` 诊断 HM；`continue` 从保存面网格继续；`cleanup_work` 历史工作组件清理 | 原模型内阶段状态/回滚 → 分阶段 HM + 原子发布；partial 不可 retry | 芯片表格、行编辑、按钮 → JSON/CLI/MCP |

> 上述“已补齐”表示执行路径和离线门控已实现，不表示已完成真实 HyperMesh/SimLab 验收。各项目 `docs/VERIFICATION.md` 记录实际边界。

## 1. pingbigaiMesh

### 已补齐

1. **源面网格自动合并/收缩修复**
   - `mixed_core.tcl` 新增 `MeshTopology`、`ContractionProposal`、`MergeCloseSourceNodes`。
   - 质量检查前合并过近源节点、收缩退化单元；保护边界节点、几何线节点和被外部元素使用的节点。
   - 收缩前检查重复节点、退化、翻转、面积变化、拓扑和边界变化；局部重建后验证实际拓扑。

2. **失败源面的手工修复后继续体网格**
   - `surface` 计划新增 `allow_surface_pending`，仅在该阶段有效。
   - 源面失败但已有 Tria3/Quad4 壳网格时，发布 `status=partial`、`meshing_status=surface_pending`、`resume_stage=volume`。
   - partial 必须通过结构/引用保持和独立重载，但 `validation_status=not_passed`、`validation_passed=false`、`solver_ready=false`。
   - 人工修复该 HM 后，以同一选择新建 `volume` 计划；体阶段消费保存的源面壳，不重跑源面划分。
   - partial 不可 retry。

### 仍保留的差异

- 原始 `Generate` 的 `transactionState` / `committed-cleanup-pending` 原模型内状态机未复刻；portable 使用隔离 worker 模型和原子发布。
- `retry_job` 仍是同一失败计划的完整重跑，不是跨会话阶段恢复。

### 证据

- `D:/jiaoben/abaquspost/PluginResourcePack/mesh/SolidMixedMesh.tcl:287-477, 1453-1555`
- `Mesh/pingbigaiMesh/src/pingbigaimesh/native/mixed_core.tcl`
- `Mesh/pingbigaiMesh/src/pingbigaimesh/runtime.py:404-428, 488-499`

## 2. EnvelopeMesh

### 已补齐

1. **多目标部分成功与逐目标失败报告**
   - `allow_partial=true` 时逐目标 catch，返回 `target_results`。
   - 失败目标新增单元、节点、实体和临时组件被清理；清理失败则整批失败。
   - 至少一个目标成功时发布 partial HM；全部目标失败不发布。

2. **`min_layers` 范围恢复**
   - `core.py` 恢复为 1..1000，与原始 `ValidateConfig` 一致。

### 结果语义

- 完整成功：`status=completed`、`validation_status=passed`。
- 部分成功：`status=partial`、`validation_status=passed_for_successful_targets`、`validation_passed=true`、`solver_ready=false`。
- partial 不可 retry；未完成目标需重新规划。

### 证据

- `D:/jiaoben/abaquspost/PluginResourcePack/mesh/envelope.tcl:78-88, 134-148, 231-308`
- `Mesh/EnvelopeMesh/src/envelopemesh/native/driver.tcl:121-248`
- `Mesh/EnvelopeMesh/src/envelopemesh/core.py:60-82, 109-146`

## 3. ScrewMesh

### 已补齐

1. **可选 SimLab 四面体流程**
   - 新增 `stage=structure_tet`，不需要螺丝组件，但需要结构件组件。
   - 执行链：HyperMesh Tetmesh → Abaqus INP 导出 → SimLab meshopt → SimLab input-clean → 重新导入 → 独立 Tet4/Tet10 重载验收。
   - SimLab 启动器与两个外部脚本必须显式配置；未配置时保持原 Hex8 路径。
   - 执行器记录进程身份、限制超时、拒绝空输出、失败不发布，并尝试清理所属进程树。

2. **`collapse` 与 `holnum`**
   - `collapse` 范围 `(0,1]`，`holnum` 范围 `1..1000`。
   - `collapse` 进入 Tetmesh `tet_clps` 和 meshopt 参数；`holnum` 进入 Tetmesh 2D 参数。

### 仍保留的差异

- 不复刻原脚本在当前 HM 内直接修改的行为；portable 在冻结副本执行并原子发布。
- 外部 meshopt/input-clean 脚本不随包内置，调用方必须确认兼容性和授权。

### 证据

- `D:/jiaoben/abaquspost/PluginResourcePack/mesh/Screwmesh.tcl:754-796`
- `Mesh/ScrewMesh/src/screwmesh/executor.py`
- `Mesh/ScrewMesh/src/screwmesh/native/validation.tcl:180-379`

## 4. PCBMesh

### 已补齐

1. **面网格失败后的保留与继续**
   - `surface` 计划新增 `allow_face_pending`，仅在该阶段有效。
   - 面质量失败但已有壳网格时发布 `status=partial`、`meshing_status=face_pending`、`resume_stage=continue`。
   - partial 必须通过结构/引用保持和独立重载，但 `validation_status=not_passed`、`validation_passed=false`、`solver_ready=false`。

2. **从保存面网格继续**
   - 新增 `continue` 阶段，要求已有 `__PCBMesh_WORK_<board>` 和 Quad4 源面网格，再调用 `BoardVolume`。
   - 不重新切分或重建面网格。

3. **旧工作组件清理**
   - 新增 `cleanup_work` 阶段，删除 `__PCBMesh_WORK_*` 组件及其关联元素/几何和不再使用的节点。
   - 普通 collectors 保留；无匹配组件时成功空操作。

### 仍保留的差异

- 原始 `RememberPCBWork` / `PCBWorkMatchesInputs` / `GetManualPCBStage` 的原模型内状态机未复刻；portable 依赖分阶段 HM 和显式新计划。
- partial 不可 retry。

### 证据

- `D:/jiaoben/abaquspost/PluginResourcePack/mesh/PCB.tcl:2839-3123`
- `Mesh/PCBMesh/src/pcbmesh/native/pcb_core.tcl:422-448, 459-499, 544-685`
- `Mesh/PCBMesh/src/pcbmesh/core.py:10-14, 106-169`

## 共性剩余边界

1. **真实软件验收**
   - 新增恢复/部分成功/SimLab 路径目前只有离线 Python/Tcl stub 覆盖。
   - 必须在目标 HyperMesh/SimLab 版本上验证真实 API、进程树、INP 往返和模型质量。

2. **重试语义**
   - 四个项目的 `retry_job` 仍是完整重跑。
   - partial 是终态但不可 retry；恢复通过新阶段/新计划完成，不复用旧 Tcl 会话。

3. **工程验收**
   - 文件存在、进程退出码 0、MCP 成功、离线测试通过均不等于网格质量、材料/接触或求解有效。
   - `solver_ready=false` 保持有效。

## 不算缺失的能力

以下属于设计差异或安全增强，不建议按原样补回：

- 原脚本 GUI 选择、表格编辑、消息弹窗；
- 在原模型上直接修改/保存；
- 原模型内事务回滚；
- 任意 Tcl/脚本执行；
- 自动覆盖已有输出；
- 未经验证的已有网格复用；
- 非自由线删除。
