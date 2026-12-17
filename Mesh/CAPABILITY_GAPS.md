# 七个网格项目能力缺口盘点

对照原始脚本与 portable API/MCP/CLI 实现，缺口分为三类：

- **真实缺失**：原始脚本有、当前项目没有对应能力。
- **安全替代**：原始脚本在原模型内执行/回滚，当前项目用隔离副本、原子发布或更严格准入替代。
- **GUI 差异**：原始脚本的窗口、选择、表格、按钮交互，当前项目用 JSON/CLI/MCP 替代，不算功能缺失。

## 当前范围

当前覆盖七个 Mesh 项目：TetMesh、FPCMesh、ScrewMesh、GlassMesh、EnvelopeMesh、PCBMesh、pingbigaiMesh。各项目的实机证据范围不同，不能用离线通过或某一项目的原生记录替代其它项目验收。

## 当前七项目总表

| 项目 | 当前已具备/补齐的能力 | 仍保留的安全替代或暴露边界 | 当前原生证据 |
|---|---|---|---|
| TetMesh | STP/STEP 与 HM 输入；HM 原位原子交付；STP 网格 HM 交付；`returned_files` 交付门控 | 隔离计算与原子发布；STP 无已验收网格时返回零文件；不打开 GUI | 9 个合成 HyperMesh/SimLab 原生用例，含 HM 原位与 STP 交付；不代表生产模型或全部路径验收 |
| FPCMesh | 薄壁料厚识别、上表面网格、圆弧硬点与 Hex8 厚度拉伸 | 冻结副本与独立重载；拒绝已有工作区组件或目标单元；不负责几何修复 | 真实端到端验收尚未完成 |
| ScrewMesh | 螺丝 Hex8、可选孔圆角度对齐、可选 SimLab `structure_tet` | 外部 meshopt/input-clean 脚本须显式配置和审查；包围盒验收仅适用于 Hex8，Tet4/Tet10 不作包围盒验收 | 真实端到端验收尚未完成；SimLab 路径未验收 |
| GlassMesh | 源同步四步入口、二次 9→17 切割、角区 Mapping、Hex8 与最终集合审计 | 仅暴露单实体自动全流程；手动分阶段、冷重载恢复、策略覆盖和诊断报告未暴露；空涂层组件、旧集合和 tempcomp 为自有可变对象，非空涂层仍须通过最终精确划分验收 | 旧 core 有历史实机记录；当前源同步 core 尚未重新实机验收 |
| EnvelopeMesh | 逐目标结果与失败目标清理；`min_layers=1..1000` | partial 不发布 HM，只返回最近已验收 HM 或原输入；partial 不可 retry | 真实端到端验收尚未完成 |
| PCBMesh | `face_pending` 记录；调用方提供含 `__PCBMesh_WORK_<board>` 面网格的修复 HM 后 `continue`；`cleanup_work`；芯片本体/膜/焊锡及相关集合和接触面清理 | 分阶段 HM 与原子发布；pending 不返回诊断 HM；partial 不可 retry | 历史基础流程有记录；恢复路径未实机验收 |
| pingbigaiMesh | 逐字节 vendored `SolidMixedMesh.tcl`/`model_transaction.tcl`；原 `Generate`/`GenerateCore`；STP/HM 原位单 HM；源面合并、焊锡替换与原生事务 | pending 不返回诊断 HM；partial 不可 retry；`allow_surface_pending` 修复续跑仍待原生验收 | 当前源对齐版本已通过 HyperMesh 2020 隔离薄块验收：STP、HM 原位、FRONT/BACK、分步、替换、取消/重试与清理 |

> “已具备/补齐”表示执行路径和门控已实现，不表示已完成对应真实 HyperMesh/SimLab 验收。各项目 `docs/VERIFICATION.md` 记录实际边界。

## 当前共同边界

1. **真实软件验收**
   - 七个项目的证据范围分别记录，新增恢复、部分成功和 SimLab 路径不能仅凭离线 Python/Tcl stub 覆盖宣称实机通过。
   - 目标 HyperMesh/SimLab 版本、进程树、INP 往返和模型质量仍需按项目分别验收。

2. **重试语义**
   - 七个项目的 `retry_job` 都是同一失败计划的完整重跑，不是跨会话阶段恢复。
   - partial 是终态但不可 retry；恢复通过新阶段/新计划完成，不复用旧 Tcl 会话。

3. **工程验收**
   - 文件存在、进程退出码 0、MCP 成功、离线测试通过均不等于网格质量、材料/接触或求解有效。
   - `solver_ready=false` 保持有效。

## 历史详细盘点（2026-12-10，原四项目）

以下内容保留当时的四项目修补记录，不代表当前七项目的完整验收范围。

### 历史总表

| 项目 | 已补齐的真实能力 | 仍保留的安全替代 | GUI 差异 |
|---|---|---|---|
| pingbigaiMesh | 源面节点拓扑合并/收缩修复；显式 `surface_pending` 失败回退；调用方提供含保存源面壳的修复 HM 后 `volume` 继续 | 原模型内事务回滚 → 隔离副本 + 原子发布；失败返回上一步 HM；`retry_job` 完整重跑 | 组件/实体选择、阶段按钮 → API/CLI/MCP |
| EnvelopeMesh | 逐目标部分成功与失败报告；失败目标清理；`min_layers=1..1000` | 原模型内失败清理 → 隔离副本 + 原子发布；partial 不可 retry | 组件/实体选择、保存按钮 → API/CLI/MCP |
| ScrewMesh | 可选 SimLab `structure_tet` 四面体流程；`collapse`、`holnum`；独立 Tet4/Tet10 验收 | 原模型内修改 → 隔离副本 + 原子发布；外部脚本必须显式配置和审查 | 组件选择、按钮 → API/CLI/MCP |
| PCBMesh | `face_pending` 失败回退；调用方提供含 `__PCBMesh_WORK_<board>` 面网格的修复 HM 后 `continue`；`cleanup_work` 历史工作组件清理 | 原模型内阶段状态/回滚 → 分阶段 HM + 原子发布；失败返回上一步 HM；partial 不可 retry | 芯片表格、行编辑、按钮 → JSON/CLI/MCP |

### 1. pingbigaiMesh

#### 已补齐

1. **原脚本源对齐**
   - `SolidMixedMesh.tcl` 与 `model_transaction.tcl` 逐字节 vendored；47/10 个过程指纹见 `native/source_contract.json`。
   - headless driver 设置 `NoGui=1`，直接调用原 `Generate` / `GenerateCore`；不重写源面网格、节点合并、本体偏置、焊锡、替换或回滚过程。
   - 仅适配 STP 导入、请求/回执、纯几何 clean baseline、独立重载、原子单 HM 发布和终态清理。

2. **STP/HM 单文件交付**
   - STP/STEP 输出 `<stem>-mesh.hm`；HM 验收后原子写回原路径。
   - 失败/取消不覆盖原输入；终态删除临时脚本、日志、JSON、SQLite/WAL/SHM 和锁文件。

3. **失败源面的手工修复后继续体网格**
   - `surface --allow-surface-pending` 记录 partial，不发布或返回诊断 HM。
   - partial 通过结构/引用保持和独立重载，但 `validation_status=not_passed`、`validation_passed=false`、`solver_ready=false`。
   - 调用方提供含所选实体已保存源面壳网格的修复 HM 后，以同一选择新建 `volume` 计划；partial 不可 retry。

#### 仍保留的边界

- `allow_surface_pending` 质量失败后的修复续跑只有离线覆盖，尚未真实 HyperMesh 验收。
- `retry_job` 是同一失败计划的完整重跑，不是跨会话阶段恢复。

#### 证据

- `Mesh/pingbigaiMesh/src/pingbigaimesh/native/source/SolidMixedMesh.tcl`
- `Mesh/pingbigaiMesh/src/pingbigaimesh/native/model_transaction.tcl`
- `Mesh/pingbigaiMesh/src/pingbigaimesh/native/source_contract.json`
- `Mesh/pingbigaiMesh/docs/VERIFICATION.md`

### 2. EnvelopeMesh

#### 已补齐

1. **多目标部分成功与逐目标失败报告**
   - `allow_partial=true` 时逐目标 catch，返回 `target_results`。
   - 失败目标新增单元、节点、实体和临时组件被清理；清理失败则整批失败。
   - 只要存在失败目标就不发布 partial HM，而是返回最近一个已验收的上一步 HM（无则原输入）；全部目标失败采用相同回退规则。

2. **`min_layers` 范围恢复**
   - `core.py` 恢复为 1..1000，与原始 `ValidateConfig` 一致。

#### 结果语义

- 完整成功：`status=completed`、`validation_status=passed`。
- 部分成功：`status=partial`、`validation_status=passed_for_successful_targets`、`validation_passed=true`、`solver_ready=false`。
- partial 不可 retry；未完成目标需重新规划。

#### 证据

- `D:/jiaoben/abaquspost/PluginResourcePack/mesh/envelope.tcl:78-88, 134-148, 231-308`
- `Mesh/EnvelopeMesh/src/envelopemesh/native/driver.tcl:121-248`
- `Mesh/EnvelopeMesh/src/envelopemesh/core.py:60-82, 109-146`

### 3. ScrewMesh

#### 已补齐

1. **可选 SimLab 四面体流程**
   - 新增 `stage=structure_tet`，不需要螺丝组件，但需要结构件组件。
   - 执行原 `ScrewMesh` 入口：HyperMesh Tetmesh → Abaqus INP 导出 → 清理工作会话目标单元 → meshopt batch → inpclean batch → inpclean batch → 原重新导入，最后保存 HM 并独立验收。不得改成另外实现的单次清理/重映射链。
   - SimLab 启动器与两个外部脚本必须显式配置；未配置时保持原 Hex8 路径。
   - 执行器记录进程身份、限制超时、拒绝空输出、失败不发布，并尝试清理所属进程树。

2. **`collapse` 与 `holnum`**
   - `collapse` 范围 `(0,1]`，`holnum` 范围 `1..1000`。
   - 保留原变量默认值；原 `ScrewMesh` Tetmesh 的 `tet_clps` 固定 0.1、孔分段固定 30，变量 `collapse` 用于原 meshopt 参数，`holnum` 不覆盖原固定孔分段。

#### 仍保留的差异

- 不复刻原脚本在当前 HM 内直接修改的行为；portable 在冻结副本执行并原子发布。
- 外部 meshopt/input-clean 脚本不随包内置，调用方必须确认兼容性和授权。

#### 证据

- `D:/jiaoben/abaquspost/PluginResourcePack/mesh/Screwmesh.tcl:754-796`
- `Mesh/ScrewMesh/src/screwmesh/executor.py`
- `Mesh/ScrewMesh/src/screwmesh/native/validation.tcl:180-379`

### 4. PCBMesh

#### 已补齐

1. **面网格失败后的保留与继续**
   - `surface` 计划新增 `allow_face_pending`，仅在该阶段有效。
   - 面质量失败时记录 `status=partial`、`meshing_status=face_pending`、`required_input_state="input HM must contain __PCBMesh_WORK_<board> surface mesh"`，不发布或返回诊断 HM。
   - partial 必须通过结构/引用保持和独立重载，但 `validation_status=not_passed`、`validation_passed=false`、`solver_ready=false`；失败结果只返回上一步 HM 并清理中间文件。

2. **从保存面网格继续**
   - 新增 `continue` 阶段，要求调用方提供的修复 HM 中已有 `__PCBMesh_WORK_<board>` 和所需 Quad4 源面网格，再调用 `BoardVolume`。
   - 不重新切分或重建面网格。

3. **旧工作组件清理**
   - 新增 `cleanup_work` 阶段，删除 `__PCBMesh_WORK_*` 组件及其关联元素/几何和不再使用的节点。
   - 普通 collectors 保留；无匹配组件时成功空操作。

#### 仍保留的差异

- 原始 `RememberPCBWork` / `PCBWorkMatchesInputs` / `GetManualPCBStage` 的原模型内状态机未复刻；portable 依赖分阶段 HM 和显式新计划。
- partial 不可 retry。

#### 证据

- `D:/jiaoben/abaquspost/PluginResourcePack/mesh/PCB.tcl:2839-3123`
- `Mesh/PCBMesh/src/pcbmesh/native/pcb_core.tcl:422-448, 459-499, 544-685`
- `Mesh/PCBMesh/src/pcbmesh/core.py:10-14, 106-169`

### 历史共性剩余边界

- 当时新增恢复/部分成功/SimLab 路径只有离线 Python/Tcl stub 覆盖。
- 四个项目的 `retry_job` 都是完整重跑；partial 不可 retry。
- 文件存在、进程退出码 0、MCP 成功或离线测试通过均不代替真实网格/工程验收。

### 不算缺失的能力

以下属于设计差异或安全增强，不建议按原样补回：

- 原脚本 GUI 选择、表格编辑、消息弹窗；
- 在原模型上直接修改/保存；
- 原模型内事务回滚；
- 任意 Tcl/脚本执行；
- 自动覆盖已有输出；
- 未经验证的已有网格复用；
- 非自由线删除。
