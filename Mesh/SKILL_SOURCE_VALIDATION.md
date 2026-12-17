# 七个网格 SKILL 与原始脚本一致性校验

校验日期：2026-12-10；当前范围更新：2026-12-16。
校验范围：`Mesh/TetMesh`、`Mesh/FPCMesh`、`Mesh/ScrewMesh`、`Mesh/GlassMesh`、`Mesh/EnvelopeMesh`、`Mesh/PCBMesh`、`Mesh/pingbigaiMesh` 的 `SKILL.md`，对照指定来源标识 `PluginResourcePack/mesh` 下的原始脚本及各项目 portable native/core/contracts/provenance。`PluginResourcePack` 仅为相对来源标识，不是运行时路径；原文件位置由用户或部署配置提供，运行时不依赖该目录。下方历史证据中的开发机绝对路径已替换为相对来源标识，历史指纹与行号保留。

## 指定原脚本约束更新（2026-12-17）

- ScrewMesh 严格依据用户指定 `PluginResourcePack/Mesh/Screwmesh.tcl`：21 个非 GUI 过程的名称、参数和函数体保持原样；一次调用原 `GenScrewAndHole` 全部选择，结构件调用原 `ScrewMesh`，固定 30 孔分段并连续两次 `inpclean.bat`。不再使用改写的圆识别或单次 cleanup 链。
- GlassMesh 严格依据用户指定 `PluginResourcePack/Mesh/Glassmesh.tcl`：212 个非 GUI 过程保持原样，run 调用原 `generateGlassMesh` 四步入口，圆弧系数恢复为 `1.1`，模板保持原文件检查。
- 两项目 `source_contract.json` 记录原脚本 SHA-256 和过程聚合指纹；回归不依赖原脚本机器路径。GUI 回调不执行，HM 隔离/协议/独立验收/清理在外层。
- pingbigaiMesh 严格依据用户指定 `PluginResourcePack/Mesh/SolidMixedMesh.tcl` 及 `model_transaction.tcl`：两个源文件逐字节 vendored，47/10 个过程指纹见 `source_contract.json`；headless 适配只设置 `NoGui=1` 并调用原 `Generate` / `GenerateCore`。
- 历史离线回归（2026-12-16 至 2026-12-17，不代表当前版本或后续改版的验收状态）：TetMesh 207 passed；FPCMesh 247 passed / 1 skipped；ScrewMesh 275 passed / 1 skipped；GlassMesh 242 passed / 2 skipped；EnvelopeMesh 249 passed / 1 skipped；PCBMesh 223 passed；pingbigaiMesh 216 passed；Mesh 跨包 17 项通过。以上仅为历史离线记录，不据此宣称原入口真实生产模型已验收。
- TetMesh 当前证据为 9 个合成 HyperMesh/SimLab 原生用例，包含 HM 原位交付和 STP 网格 HM 交付；不代表生产模型或全部路径已验收。
- 下方 2026-12-10 详细记录为历史；旧结构件单次 input-clean、组件重映射、旧 Glass 默认值或旧 TetMesh 验收状态不代表当前行为。

## 当前结论总表

| 项目 | 原始脚本 | 当前结论 | 已修正/补齐或当前边界 |
|---|---|---|---|
| TetMesh | `NewTetmesh.tcl` | 公共参数与 STP/HM 交付契约已对齐 | `element_size`/`minimum_size`/`minimum_collapse`；HM 原位与 STP 交付；9 个合成原生用例，不是生产或全路径验收 |
| FPCMesh | `fpcmesh.tcl` | 核心描述与无头算法一致 | 薄壁识别、上表面网格、圆弧硬点和 Hex8 厚度拉伸；真实端到端未验收 |
| ScrewMesh | `Screwmesh.tcl` | 轴向和可选字段缺陷已修正；SimLab 可选阶段已接入 | 近似 ±Z；数组默认值；`collapse`/`holnum`；`structure_tet` 外部脚本契约；包围盒验收仅 Hex8 |
| GlassMesh | `Glassmesh.tcl` | 指定源过程与四步入口一致 | 二次 9→17 切割、Mapping、源默认值；空涂层组件/旧集合/tempcomp 为自有可变对象，非空涂层仍须通过最终精确划分验收；当前源同步 core 未重新实机验收 |
| EnvelopeMesh | `envelope.tcl` | 核心描述一致；部分成功已接入 | provenance SHA 与 extraction 描述；`min_layers=1..1000`；逐目标 partial 不发布 HM，只返回已验收 HM 或原输入 |
| PCBMesh | `PCB.tcl` | 核心描述一致；恢复能力已接入 | `face_pending`、调用方修复 HM 后 `continue`、`cleanup_work`；芯片清理覆盖本体/膜/焊锡及相关 COAT/F0-HIS/MO 集合和接触面 |
| pingbigaiMesh | `SolidMixedMesh.tcl` | 指定源文件逐字节保留；原入口直接调用 | 47/10 过程指纹；STP/HM 原位；当前源对齐版本通过隔离薄块实机验收；pending 修复续跑未验收 |

## 当前范围补充

### TetMesh → `NewTetmesh.tcl`

- 公共参数使用 `element_size`、`minimum_size`、`minimum_collapse`，默认值与包内脚本一致；默认不四角加密并开启自动优化。
- STP/STEP 交付 `<stem>-mesh.hm`，HM 独立验收后原子写回输入原路径；最终最多一个已验收 HM。
- 成功门控包含 `validation_passed=true` 与 `returned_files` 中实际交付文件检查；STP 失败可能返回零文件。
- 当前 9 个合成 HyperMesh/SimLab 原生用例覆盖 HM 原位与 STP 交付，不代表生产模型、全部原生兜底或四角路径已验收。

### FPCMesh → `fpcmesh.tcl`

- 保留薄壁料厚识别、工作区复制、上表面 tria→quad→优化和按料厚拉伸 Hex8 的无头算法。
- 输入要求目标组件有薄壁实体且无单元，并拒绝既有工作区组件；不负责 STEP、几何修复或求解。
- provenance 固定原文件摘要；真实 HyperMesh 端到端验收尚未完成。

### GlassMesh → `Glassmesh.tcl`

- `source_contract.json` 记录指定源脚本 SHA-256、过程聚合指纹、四步入口和默认参数；GUI 回调不作为公共工具。
- 当前 portable 入口只暴露单实体自动全流程；手动分阶段、人工面网格/冷重载恢复、`bandPolicy` 覆盖和诊断报告未暴露。
- 既有空涂层组件、旧目标集合和 tempcomp 属于本任务拥有的可变对象；非空涂层组件仍可能触发最终集合精确划分验收失败。
- 旧 0.2.1 core 的原生记录属于历史证据；当前源同步 core 尚未重新实机验收。

## 历史详细校验（2026-12-10，原四项目）

以下保留当时的四项目校验记录，不替代当前七项目范围和各项目最新验收状态。

### 历史结论总表

| 项目 | 原始脚本 | 当时的结论 | 当时已修正/补齐 |
|---|---|---|---|
| pingbigaiMesh | `SolidMixedMesh.tcl` | 核心描述一致；恢复能力已接入 | 补上游 SHA-256；源面合并/收缩修复；显式 `surface_pending` 与修复后 `volume` |
| EnvelopeMesh | `envelope.tcl` | 核心描述一致；部分成功已接入 | provenance SHA 与 extraction 描述；`min_layers=1..1000`；逐目标 partial |
| ScrewMesh | `Screwmesh.tcl` | 轴向和可选字段缺陷已修正；SimLab 可选阶段已接入 | 近似 ±Z；数组默认值；`collapse`/`holnum`；`structure_tet` 外部脚本契约 |
| PCBMesh | `PCB.tcl` | 核心描述一致；恢复能力已接入 | `face_pending`、`continue`、`cleanup_work`；契约/SKILL/README 同步 |

## 1. pingbigaiMesh → `SolidMixedMesh.tcl`（历史详细记录）

### 一致项

- 11 个公共工具与 `contracts.py` 一致。
- 默认 `auto`；`surface` 保存混合源面网格，`volume` 使用该 HM 再生成本体/焊锡；每阶段重新 plan。
- FRONT/BACK 按全局 Z 区分。
- 本体使用 native basic 料厚、反 CAD 外法向偏置、固定一层。
- 焊锡沿 FRONT -Z / BACK +Z，固定一层。
- 默认尺寸 `0.5`、最小源面尺寸 `0.05`、Jacobian `0.7`、焊锡高度 `0.05`，均为模型坐标单位。
- 焊锡名 `<owner>-CJ-R-SAC305`。
- 验收涵盖 Hex8/Wedge6、正体积、退化/重复连接、闭合边界、本体连通性、焊锡共节点与高度、原对象/引用保持。
- `solver_ready=false`；surface 成功不等同于体网格完成。

### 新增 portable 能力

- 源面节点拓扑合并/收缩修复，保护边界、几何线和外部引用节点。
- `allow_surface_pending=true` 仅用于 `surface`；失败时记录 partial，不发布或返回诊断 HM，而是只返回最近一个已验收的上一步 HM（无则原输入）。
- partial 返回 `meshing_status=surface_pending`、`required_input_state="input HM must contain saved source shell mesh"`、`validation_status=not_passed`，不可 retry。
- 调用方自行提供包含所选实体已保存源面壳网格的修复 HM 后，以同一选择新建 `volume` 计划，从保存源面壳继续。
- provenance 记录上游 SHA-256 `57b6e5740fe066cbb1b10730aa187d8462fb93a7f3ab09e556f0239e98111c0e`。

### 证据

- `Mesh/pingbigaiMesh/SKILL.md`
- `Mesh/pingbigaiMesh/src/pingbigaimesh/contracts.py:31-51`
- `Mesh/pingbigaiMesh/src/pingbigaimesh/native/mixed_core.tcl`
- `Mesh/pingbigaiMesh/src/pingbigaimesh/runtime.py:404-428`
- 指定来源标识 `PluginResourcePack/Mesh/SolidMixedMesh.tcl:287-477, 1453-1555`

## 2. EnvelopeMesh → `envelope.tcl`（历史详细记录）

### 一致项

- 10 个公共工具与 `contracts.py` 一致。
- `components` 模式按组件包围盒，`solids` 模式按实体包围盒。
- 沿包围盒最短边切 `min_layers` 片，逐片 solidmap，缝合后移入目标组件。
- 默认 `mesh_size=0.5`、`mesh_min_size=0.025`、`jacobian=0.7`、`min_layers=2`。
- 输出父目录必须存在，输出文件不得已存在。
- 独立重载复验 Hex8、包围盒、体积比、组件归属和原模型引用。
- `solver_ready=false`，真实端到端未验收。

### 已修正/新增

1. **provenance**
   - 上游 SHA-256 修正为 `cf5d424b39c3f059bfb385e1d30c4e3a22254092e67d615308786a8cf3161c1a`。
   - extraction 改为准确描述：移除 GUI，仅保留 5 个算法过程，并做了临时组件、失败清理和验收简化/增强；不再声称 byte-for-byte。

2. **参数范围**
   - `min_layers` 恢复为 1..1000，与原始 `ValidateConfig` 一致。

3. **部分成功**
   - `allow_partial` 默认 false；为 true 时逐目标执行并返回 `target_results`。
   - 失败目标新增实体被清理；只要存在失败目标就不发布 partial HM，而是只返回最近一个已验收的上一步 HM（无则原输入）。
   - partial 使用 `validation_status=passed_for_successful_targets`，不可 retry。

### 证据

- `Mesh/EnvelopeMesh/SKILL.md`
- `Mesh/EnvelopeMesh/src/envelopemesh/native/provenance.json`
- `Mesh/EnvelopeMesh/src/envelopemesh/native/driver.tcl:121-248`
- `Mesh/EnvelopeMesh/src/envelopemesh/core.py:60-82, 109-146`
- 指定来源标识 `PluginResourcePack/Mesh/envelope.tcl:1-7, 78-88, 151-308`

## 3. ScrewMesh → `Screwmesh.tcl`（历史详细记录）

### 一致项

- 10 个公共工具与 `contracts.py` 一致。
- 螺丝与结构件组件列表互斥。
- 从圆柱面/线识别螺栓，程序化生成帽部+杆部 Hex8。
- 可使用结构件孔圆硬点角度对齐。
- 默认 `mesh_size=0.5`、`mesh_min_size=0.025`、`jacobian=0.7`、`head_layers=2`。
- 核心 Jacobian 修复门槛固定 0.7。
- 独立重载复验 Hex8、组件集合、Hex8 包围盒和原模型引用；Tet4/Tet10 不作包围盒验收。
- `solver_ready=false`，真实端到端未验收。

### 已修正

1. **轴向描述**
   - 由“只处理 +Z”修正为“只处理近似 Z 轴（±Z，法向容差约 0.05）的圆柱”。
   - 依据：`abs(abs($nz)-1.0) <= 0.05`。

2. **可选数组字段**
   - `structure_component_names` 缺省值改为 `[]`，不再以 `None` 违反 array Schema。
   - `inspect.component_names` 的同类缺省值也改为 `[]`。
   - MCP 省略可选字段的 plan 路径已恢复。

### 新增 portable 能力

- `stage=structure_tet`：直接调用原 `ScrewMesh`，保留 Tetmesh、INP 导出/目标单元清理、meshopt、两次 inpclean、原重新导入顺序，然后由外层保存 HM 并独立验收。
- `collapse` 范围 `(0,1]`，`holnum` 范围 `1..1000`。
- SimLab 启动器和两个外部脚本必须显式配置；脚本接口、进程归属、超时、空输出和不发布语义已文档化。
- `structure_tet` 不需要螺丝组件；`screws` 阶段仍至少需要一个螺丝组件。
- provenance 增加 `simlab_end_to_end_verified=false`，没有把离线测试描述为真实 SimLab 验收。

### 证据

- `Mesh/ScrewMesh/SKILL.md`
- `Mesh/ScrewMesh/src/screwmesh/contracts.py:24-55, 90-115`
- `Mesh/ScrewMesh/src/screwmesh/core.py:14-16, 43-70, 79-127`
- `Mesh/ScrewMesh/src/screwmesh/executor.py`
- `Mesh/ScrewMesh/src/screwmesh/native/validation.tcl:159-379`
- 指定来源标识 `PluginResourcePack/Mesh/Screwmesh.tcl:184-215, 683-735, 754-796`

## 4. PCBMesh → `PCB.tcl`（历史详细记录）

### 一致项

- 11 个公共工具与 `contracts.py` 一致。
- 芯片名必须为 `<device>-R-<material>` 或 `<device>-I-<material>`。
- chips 行字段：`component_name`、`direction`、`solder_height`、`solder_layers`，`package` 可选。
- 阶段：`all/chips/board/split/surface/volume/continue/cleanup_work/delete_chip_mesh/delete_silkscreen`。
- `delete_chip_mesh` 清理本体、膜和所有 `<base>-SOLDER-R-*` 焊锡材料单元，以及相关 `<film>-COAT`、`<base>-F0-HIS`、`<base>-MO` 集合和接触面，保留组件、属性与几何。
- `delete_silkscreen` 要求显式 `line_ids`。
- `reuse_chip_mesh`、`replace_pcb_mesh`、`pad_component_names` 的适用范围与 SKILL 一致。
- 输出新 HM，独立重载验收，`solver_ready=false`。

### 新增 portable 能力

- `allow_face_pending=true` 仅用于 `surface`；面失败时记录 partial，不发布或返回诊断 HM，而是只返回最近一个已验收的上一步 HM（无则原输入）。
- partial 返回 `meshing_status=face_pending`、`required_input_state="input HM must contain __PCBMesh_WORK_<board> surface mesh"`、`validation_status=not_passed`，不可 retry。
- `continue` 使用调用方提供的修复 HM，要求其中包含 `__PCBMesh_WORK_<PCB>` 和所需 Quad4 面网格。
- `cleanup_work` 清理历史工作组件、关联元素/几何和不再使用节点，保留普通 collectors。

### 证据

- `Mesh/PCBMesh/SKILL.md`
- `Mesh/PCBMesh/src/pcbmesh/contracts.py:22-57`
- `Mesh/PCBMesh/src/pcbmesh/core.py:10-14, 106-169`
- `Mesh/PCBMesh/src/pcbmesh/native/pcb_core.tcl:422-448, 459-499, 544-685`
- 指定来源标识 `PluginResourcePack/Mesh/PCB.tcl:2839-3123`

## 历史自动检查结果（2026-12-10）

| 项目 | 离线测试 | 结果 |
|---|---:|---|
| pingbigaiMesh | 28 | 通过 |
| EnvelopeMesh | 69 | 通过 |
| ScrewMesh | 74 | 通过 |
| PCBMesh | 43 | 通过 |

最终回归（2026-12-10）：

- 四个项目 pytest 分别通过：PCBMesh 43、pingbigaiMesh 28、EnvelopeMesh 69、ScrewMesh 74。
- 四个项目 stdio MCP 均通过：PCBMesh/pingbigaiMesh 各 11 工具，EnvelopeMesh/ScrewMesh 各 10 工具；未确认执行均被拒绝，未启动原生软件。
- 四个项目非 editable wheel 均构建并在隔离目标安装通过；工具发现、原生资产与 harness 独立性检查通过，`native_execution=false`。

工具数与默认值静态核对：

```text
pingbigai: 11 tools, {mesh_size:0.5, mesh_min_size:0.05, jacobian:0.7, solder_height:0.05}
envelope:  10 tools, {mesh_size:0.5, mesh_min_size:0.025, jacobian:0.7, min_layers:2}
screw:     10 tools, {mesh_size:0.5, mesh_min_size:0.025, jacobian:0.7, head_layers:2, collapse:0.1, holnum:8}
pcb:       11 tools, {pcb_size:0.25, chip_size:0.4, solder_size:0.07, pcb_layers:3, chip_layers:3, jacobian:0.7, solder_material:SAC305, minimum_size:0.001}
```

## 当前验收边界（历史记录与当前状态严格区分）

以下保留既有验收记录，但历史记录只绑定当时的代码/模型/软件版本，不代表当前版本、后续代码改版、任意模型或全部路径已验收。

- TetMesh 当前有 9 个合成 HyperMesh/SimLab 原生用例，包含 HM 原位与 STP 交付；这不是生产模型或全部路径验收。
- pingbigaiMesh 当前源对齐版本已通过真实 HyperMesh 2020.0.0.71 隔离薄块验收（STP、HM 原位、FRONT/BACK、分步、焊锡替换、取消/重试与清理），仅绑定 `verified_code_sha256=4fb429500bba5df442bf45e456b4bc47d36eeeb01e03ef6add5b29d691ac3fb2`；`allow_surface_pending` 修复续跑未验收。PCBMesh 仍只有历史基础流程记录。
- EnvelopeMesh、ScrewMesh（含 SimLab）与 FPCMesh 未完成真实端到端验收。
- GlassMesh 旧 core 的原生记录属于历史；当前源同步 core 尚未重新实机验收。
- 不得用测试通过、MCP 成功、文件存在或进程退出码 0 代替真实网格/工程验收。离线回归、历史 wheel 安装和历史原生记录均不代表当前版本已重新验收。
