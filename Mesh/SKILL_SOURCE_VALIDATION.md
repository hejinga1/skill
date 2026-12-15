# 四个网格 SKILL 与原始脚本一致性校验（修补后）

校验日期：2026-12-10  
校验范围：`Mesh/pingbigaiMesh`、`Mesh/EnvelopeMesh`、`Mesh/ScrewMesh`、`Mesh/PCBMesh` 的 `SKILL.md`，对照 `D:/jiaoben/abaquspost/PluginResourcePack/mesh` 下的原始脚本及各项目 portable native/core/contracts/provenance。

## 结论总表

| 项目 | 原始脚本 | 结论 | 已修正/补齐 |
|---|---|---|---|
| pingbigaiMesh | `SolidMixedMesh.tcl` | 核心描述一致；恢复能力已接入 | 补上游 SHA-256；源面合并/收缩修复；显式 `surface_pending` 与修复后 `volume` |
| EnvelopeMesh | `envelope.tcl` | 核心描述一致；部分成功已接入 | provenance SHA 与 extraction 描述；`min_layers=1..1000`；逐目标 partial |
| ScrewMesh | `Screwmesh.tcl` | 轴向和可选字段缺陷已修正；SimLab 可选阶段已接入 | 近似 ±Z；数组默认值；`collapse`/`holnum`；`structure_tet` 外部脚本契约 |
| PCBMesh | `PCB.tcl` | 核心描述一致；恢复能力已接入 | `face_pending`、`continue`、`cleanup_work`；契约/SKILL/README 同步 |

## 1. pingbigaiMesh → `SolidMixedMesh.tcl`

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
- `allow_surface_pending=true` 仅用于 `surface`；失败但有壳网格时发布 partial 诊断 HM。
- partial 返回 `meshing_status=surface_pending`、`resume_stage=volume`、`validation_status=not_passed`，不可 retry。
- 人工修复后以同一选择新建 `volume` 计划，从保存源面壳继续。
- provenance 记录上游 SHA-256 `57b6e5740fe066cbb1b10730aa187d8462fb93a7f3ab09e556f0239e98111c0e`。

### 证据

- `Mesh/pingbigaiMesh/SKILL.md`
- `Mesh/pingbigaiMesh/src/pingbigaimesh/contracts.py:31-51`
- `Mesh/pingbigaiMesh/src/pingbigaimesh/native/mixed_core.tcl`
- `Mesh/pingbigaiMesh/src/pingbigaimesh/runtime.py:404-428`
- `D:/jiaoben/abaquspost/PluginResourcePack/mesh/SolidMixedMesh.tcl:287-477, 1453-1555`

## 2. EnvelopeMesh → `envelope.tcl`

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
   - 失败目标新增实体被清理；至少一个成功才发布 partial。
   - partial 使用 `validation_status=passed_for_successful_targets`，不可 retry。

### 证据

- `Mesh/EnvelopeMesh/SKILL.md`
- `Mesh/EnvelopeMesh/src/envelopemesh/native/provenance.json`
- `Mesh/EnvelopeMesh/src/envelopemesh/native/driver.tcl:121-248`
- `Mesh/EnvelopeMesh/src/envelopemesh/core.py:60-82, 109-146`
- `D:/jiaoben/abaquspost/PluginResourcePack/mesh/envelope.tcl:1-7, 78-88, 151-308`

## 3. ScrewMesh → `Screwmesh.tcl`

### 一致项

- 10 个公共工具与 `contracts.py` 一致。
- 螺丝与结构件组件列表互斥。
- 从圆柱面/线识别螺栓，程序化生成帽部+杆部 Hex8。
- 可使用结构件孔圆硬点角度对齐。
- 默认 `mesh_size=0.5`、`mesh_min_size=0.025`、`jacobian=0.7`、`head_layers=2`。
- 核心 Jacobian 修复门槛固定 0.7。
- 独立重载复验 Hex8、组件集合、包围盒和原模型引用。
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

- `stage=structure_tet`：结构件 Tetmesh → INP 导出 → SimLab meshopt → input-clean → 重新导入 → 独立 Tet4/Tet10 验收。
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
- `D:/jiaoben/abaquspost/PluginResourcePack/mesh/Screwmesh.tcl:184-215, 683-735, 754-796`

## 4. PCBMesh → `PCB.tcl`

### 一致项

- 11 个公共工具与 `contracts.py` 一致。
- 芯片名必须为 `<device>-R-<material>` 或 `<device>-I-<material>`。
- chips 行字段：`component_name`、`direction`、`solder_height`、`solder_layers`，`package` 可选。
- 阶段：`all/chips/board/split/surface/volume/continue/cleanup_work/delete_chip_mesh/delete_silkscreen`。
- `delete_chip_mesh` 清理本体、膜和所有 `<base>-SOLDER-R-*` 焊锡材料单元/相关集合，保留组件。
- `delete_silkscreen` 要求显式 `line_ids`。
- `reuse_chip_mesh`、`replace_pcb_mesh`、`pad_component_names` 的适用范围与 SKILL 一致。
- 输出新 HM，独立重载验收，`solver_ready=false`。

### 新增 portable 能力

- `allow_face_pending=true` 仅用于 `surface`；面失败但有壳网格时发布 partial。
- partial 返回 `meshing_status=face_pending`、`resume_stage=continue`、`validation_status=not_passed`，不可 retry。
- `continue` 从 `__PCBMesh_WORK_<PCB>` 的 Quad4 面网格继续体网格。
- `cleanup_work` 清理历史工作组件、关联元素/几何和不再使用节点，保留普通 collectors。

### 证据

- `Mesh/PCBMesh/SKILL.md`
- `Mesh/PCBMesh/src/pcbmesh/contracts.py:22-57`
- `Mesh/PCBMesh/src/pcbmesh/core.py:10-14, 106-169`
- `Mesh/PCBMesh/src/pcbmesh/native/pcb_core.tcl:422-448, 459-499, 544-685`
- `D:/jiaoben/abaquspost/PluginResourcePack/mesh/PCB.tcl:2839-3123`

## 自动检查结果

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

## 验收边界

- 所有通过结果均为离线 Python/Tcl stub 测试。
- pingbigaiMesh 与 PCBMesh 的历史基础流程有真实 HyperMesh 2020.0.0.71 记录；本次新增恢复路径未做实机验收。
- EnvelopeMesh 与 ScrewMesh（含 SimLab）未完成真实端到端验收。
- 不得用测试通过、MCP 成功、文件存在或进程退出码 0 代替真实网格/工程验收。
