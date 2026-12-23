---
name: threebar
description: 在已确认的 STEP/HM 上分阶段完成三杆弯 HyperMesh 建模、七项检查并导出 FRONT/BACK Abaqus INP，不提交求解。
---

# 三杆弯建模

## 软件调用与许可证策略（必须执行）

- 默认使用执行机已安装的现有 HyperMesh 和 Abaqus Explicit 模板，包括较低版本；未经用户明确要求，不安装、不升级、不切换版本。
- 不把许可证检查作为前置条件，不要求许可证证明或日志；直接按 ThreeBar 脚本调用 hmbatch。
- 以实际退出码、原生日志和 `execute_case` 回执判断结果；只有实际报错时才报告对应错误。
- `.hm` 显示较高版本只说明保存该文件的软件版本，与 `.inp` 格式版本无关；默认仍用现有软件处理，实际不兼容时报告真实错误，不自动升级。

## Agent 能力边界（必须执行）

- 三杆弯工程师只创建并划分 `LoadRod` 与两根 `SupportRod`，并完成材料、属性、连接、工况、检查和 INP 导出。
- 严禁对非三杆组件调用 NewTetmesh、FPC、Envelope、TetMesh、solidmap 或任何其他网格流程。
- 不做几何清理；发现自交、重叠边/面、短边或退化几何时，返回证据并由队长转几何清理工程师。
- 不诊断 HyperMesh/SimLab/Abaqus 许可证，不把网格或许可证问题转交 HPC。
- 队长必须先 inspect/分类并确认真实组件和网格状态，再决定是否派单；不得把“只到网格划分”直接当作立即派单。

## 适用场景

用户明确提供 `.hm/.step/.stp`、金属中框组件、塑胶中框组件、工况和输出目录，要求生成三杆弯 HM 与双方向 INP。STEP 输入只用于导入/分类，分类后必须交给外部网格技能完成非三杆网格，再从新的 HM 重新 prepare；STEP 分类计划不得直接 execute。输入模型的非三杆组件必须已完成网格划分；本 Skill 只创建并划分三杆，不用于任意已网格模型，不负责 HPC 或求解。

## 前置检查

1. `cae capabilities` 中 `threebar` 可用，版本与计划一致。
2. 运行 `cae run threebar -- runtime-info` 和 `cae run threebar -- check-dependencies` 检查本机 HyperMesh、Abaqus Explicit 模板与资源包（单版本本机 HyperMesh 自动发现，多版本需显式配置，不猜测版本）。
3. 执行机自动发现或显式配置 hmbatch 与 Abaqus Explicit 模板（`bootstrap.ps1` 自动为每台电脑生成隔离的 `threebar.toml` 并绑定 `THREEBAR_CONFIG`）；SimLab 仅在上游网格技能或旧自定义资源包仍需要时配置，当前 ThreeBar 流程不调用 SimLab。不硬编码开发机路径。
4. 输入存在且非空；所有参与的非三杆组件必须已完成网格划分，组件名必须来自用户或真实检查结果。STEP 分类计划状态为 `requires_external_meshing` 时，必须先完成外部网格再重新 prepare。
5. 队长全流程必须先把输入整理/另存为短名 `<简洁基名>-01.hm`（编号递增），后续只基于该 HM；省略 `--output-dir` 时使用该 HM 所在目录，Agent 仍应展示并确认。成功后只保留该 HM 与 FRONT/BACK INP。
6. 告知用户 inspect/execute 会启动原生软件、写入副本；许可证不作为前置检查，直接执行脚本，实际报错时再报告。

## 调用方式（MCP 优先，严禁裸跑旧 PATH）

- **第一优先**：直接调用已绑定的 `cae-toolkit` MCP（`cae_capabilities`、`cae_invoke(project_id="threebar", arguments=[...])`），或已注册的专用 MCP 工具（`prepare_case`、`inspect_case`、`classify_step`、`execute_case`、`runtime_info`）。**禁止在终端裸跑 `cae`**，避免命中系统 `PATH` 里未装 `threebar-assistant` 的旧环境。
- **CLI 兜底**：仅当 MCP 不可用时，使用统一隔离环境绝对 Python 路径：`%LOCALAPPDATA%\CAEToolkit\current\venv\Scripts\python.exe -I -m cae_toolkit.cli run threebar -- <参数>`（自动加载本机 `machine_env.json`）。
- **禁止全盘盲扫找文件**：指定输入路径不存在且无附件/中转路径时立即停止报阻塞，不得对盘符根目录做递归扫描。

参数示例（`arguments` 数组或 CLI 参数）：

```bash
cae run threebar -- runtime-info
cae run threebar -- prepare-case --input <第一步HM> --metal-component <金属组件> --plastic-component <塑胶组件> --staged-hm --parameters '<JSON>'
cae run threebar -- inspect-case --plan <计划文件>
cae run threebar -- classify-step --plan <新计划JSON> --metal-components '<JSON数组>' --plastic-components '<JSON数组>' --confirmed
cae run threebar -- execute-case --plan <ready_to_confirm计划JSON> --confirmed
```

## 输入参数

| 参数 | 必填 | 说明 |
|---|---|---|
| `--input` | 是 | 执行机上的 HM/STEP/STP 路径 |
| `--metal-component`、`--plastic-component` | 是 | 初始指定组件名；STEP 检查后需按实际清单分类 |
| `--output-dir` | 否 | 成果目录；默认输入旁 `<stem>_3bar`。`staged_hm` 模式必须是第一步 HM 所在目录。含无关文件时拒绝 |
| `--staged-hm` | 队长流程必填 | 输入必须是第一步另存的 `<名称>-<NN>.hm`；最终只保留该 HM 与双 INP，不保留第二个 HM |
| `--parameters` | 否 | JSON 对象；关键工程值必须由用户确认 |
| `--participate`、`--exclude` | 否 | JSON 组件名数组，范围需明确 |
| `--cohesive-pairs` | 否 | 多金属/多对 COHESIVE 时的 JSON 二元组数组（如 `[["M1","P"],["M2","P"]]`）；须包含主金属/塑胶配对，所涉组件均跳过自动 Tie 并纳入 `MID-PEEQ-set` |
| `--rename-plastic-to` | 否 | 目标塑胶组件名；检查碰撞 |
| `--plan` | 是 | 上一步返回的精确计划，不手工改写 |
| `--confirmed` | 写操作 | 仅表示用户已确认当前计划，不是 Agent 自授权 |

### parameters

| 字段 | 取值/默认值 | 说明 |
|---|---|---|
| `rod_mode` | `跨距` / `边距`，默认 `跨距` | 杆件位置模式 |
| `rod_distance` | 正数，默认 140 | 与模式对应的距离，单位需与模型一致 |
| `rod_diameter` | 正数，默认 6 | 杆直径，单位需与模型一致 |
| `load_type` | `加载位移` / `加载力`，默认 `加载位移` | 加载类型 |
| `load_value` | 正数，默认 8 | **必须显式确认并传入，不使用隐式默认值** |
| `calculation_time` | 正数，默认 10 | 计算时间，单位需与模型/求解约定一致 |
| `mass_scale` | 正数，默认 1.6e-5 | DT 目标时间增量，不是质量倍率 |
| `mass_scaling_frequency` | 正整数，默认 1 | 质量缩放频率 |
| `output_field_interval` | 正数，默认 0.1 | 场输出采样间隔 |
| `output_history_interval` | 正数，默认 0.01 | 历史输出采样间隔 |
| `cohesive_criterion` | `MAXS` / `QUADS`，默认 `QUADS`（H04 预设） | COHESIVE 损伤起始准则 |
| `cohesive_normal_stress` | 正数，默认 50 | COHESIVE 法向起始应力（单位与模型一致） |
| `cohesive_shear_stress_1` | 正数，默认 60 | COHESIVE 第一切向起始应力 |
| `cohesive_shear_stress_2` | 正数，默认 60 | COHESIVE 第二切向起始应力 |
| `cohesive_mixed_mode` | `NONE` / `BK` / `POWER LAW`，默认 `BK`（H04 预设） | COHESIVE 能量损伤演化混合模式 |
| `cohesive_fracture_energy` | 正数（仅 `NONE` 模式必填；默认 `null`） | 单一断裂能；`BK`/`POWER LAW` 模式下不可显式传入，规范化为 `null` |
| `cohesive_power` | 正数，默认 `2.0`（`BK` / `POWER LAW` 必填） | 混合模式指数 `POWER`；`NONE` 模式规范化为 `null` |
| `cohesive_normal_fracture_energy` | 正数，默认 `0.1`（`BK` / `POWER LAW` 必填） | 法向临界断裂能 `G_Ic`；`NONE` 模式规范化为 `null` |
| `cohesive_shear_fracture_energy_1` | 正数，默认 `0.15`（`BK` / `POWER LAW` 必填） | 第一切向临界断裂能 `G_IIc`；`NONE` 模式规范化为 `null` |
| `cohesive_shear_fracture_energy_2` | 正数，默认 `0.15`（`BK` / `POWER LAW` 必填） | 第二切向临界断裂能 `G_IIIc`；`NONE` 模式规范化为 `null` |
| `preserve_existing_materials` | 布尔，默认 `false` | 人工已在 HM 赋好自定义材料时设为 `true`：跳过 `MaterialMapping.csv` 查表与 `*-TM-*` 命名限制，原样保留已有材料卡片并核验属性/材料/沙漏绑定 |
| `export_directions` | `["FRONT"]` / `["BACK"]` / `["FRONT","BACK"]`，默认双方向 | 按人工指令指定导出方向 |
| `output_stress_strain` | 布尔，默认 `true` | 是否输出 `ALL_ALLPHONECOAT_S`（`S/LE/SDEG/STATUS`）；设为 `false` 时仅输出 `U/PEEQ/CSTRESS/CSDMG` 与历史曲线 |

默认内置材料库（195 份卡片）包含 H04 默认材料简称：金属 `AL6013`（`AL6013A-T6`，63 点塑性）、塑胶 **`PBT40D`**（`PBT40D.inp`，线性 Drucker-Prager + Ductile 损伤 `Gf=0.8`），并同步包含 `NX3000`（`NX3000.inp`）等扩展卡片；历史 `PBT40G` / `PBT40GCOH` 仍保留兼容。

未知字段会被拒绝。不得把网页草稿字段或旧方向参数直接当作该 JSON。

## 实际人工指令优先原则（必须执行）

- 在安全边界与核验前提下，**本次实际人工指令与明确确认方案优先于参考 SOP 和工具默认预设**。
- 人工已明确拆好组件、赋好自定义材料并指示保留时，必须传 `parameters.preserve_existing_materials=true`，不得以 `MaterialMapping.csv` 缺少简称（如 `NX300`）或组件非 `-TM-` 命名为由拒绝或覆盖已有材料。
- 人工明确指定 `cohesive_pairs`、COHESIVE 参数、单方向 `export_directions` 或 `output_stress_strain=false` 时，必须按指令透传执行，不得擅自恢复默认值。

## 方法保真约束（必须执行）

- 队长和所有子 Agent 的每一步操作都必须严格按 ThreeBar 脚本中的实现方式和顺序执行，不得擅自替换、省略、合并、重排或改变方法。
- 网格职责仅限创建并划分 `LoadRod` 与两根 `SupportRod`；严禁对非三杆组件调用 NewTetmesh、FPC、Envelope、TetMesh、solidmap 或任何其他网格划分流程。
- 非三杆组件网格必须由上游网格技能在进入本流程前完成；本流程只做存在性校验，不补划、不重划、不替换上游网格方法。
- 材料、属性、单元类型、Tie、COHESIVE、通用接触、三杆创建、杆定位、载荷步、输出和 INP 导出必须沿用原脚本命令与已暴露配置开关，不得私自改算法或绕过检查。
- 允许按实际人工指令通过计划中明确暴露的参数（含 `cohesive_pairs`、`cohesive_*`、`preserve_existing_materials`、`export_directions`、`output_stress_strain` 等）覆盖默认预设；阶段门控与核验逻辑不得跳过。
- 脚本失败、能力不支持或结果不符合预期时，必须停止并报告真实错误和现场，不得静默回退、绕过检查或自行创造替代流程。

## 队长预检约束（必须先检查，后派单）

- 收到 STEP/HM 文件后，队长必须先调用 `inspect_case` 或等效只读检查，获取真实组件清单、`has_mesh`、单元数量、命名和材料分类；不得仅凭用户说“只到网格划分”就直接派单给网格工程师。
- STEP 输入先完成导入/分类，再对分类后的 HM 做上述预检；不得跳过分类直接判断网格。
- 先判断哪些组件已有网格、哪些缺少网格、哪些命名或单元类型不符合 ThreeBar 的 TM 要求，再决定是否需要网格工程师介入。
- 只有明确缺少网格或网格不合格时才能派单；派单必须带上具体组件名、源 HM 路径与 SHA、要求的网格方法/类型/质量、输出路径和“不做材料、连接、工况、INP 导出”的范围。
- 如果所有非三杆组件已经具备合格网格，跳过网格工程师，直接进入 ThreeBar 建模阶段。
- 组件归属、材料类别或网格状态不明确时，先向用户确认，不得自行猜测或盲目派单。

## 操作流程

1. **准备计划**：`prepare-case` 只校验文件与参数，不启动 hmbatch。展示完整参数、参与/排除范围和输出路径。
2. **检查真实组件**：`inspect-case --plan ...`。STEP 首次导入可能生成 `unmerged.hm`，需提前告知。
3. **STEP 分类**：展示完整 `inspection.components` 及候选分组，由用户确认具体金属/塑胶名称。两类必须非空、不重复、不重叠；然后执行带 `--confirmed` 的 `classify-step`。返回 `requires_external_meshing` 后必须停止，不得执行当前计划；先按队长预检约束检查分类 HM，再交由外部网格技能完成非三杆网格。外部网格完成后，用新的 HM 重新 `prepare-case`。HM 输入跳过此步。
4. **执行前确认**：只使用重新 prepare 后状态为 `ready_to_confirm` 的 HM 计划。再次展示组件、网格、材料、接触、工况和双 INP 写入范围。
5. **执行**：`execute-case --plan <ready_to_confirm计划JSON> --confirmed`。不得调用底层 Tcl 绕过阶段门控。
6. **验收**：读取最终回执和实际 INP；不能只看进程退出码。

## 输出与验收

预期成果（队长 `staged_hm` 模式，成功后目录内只保留第一步 HM 与已确认 `export_directions` 的 INP）：

- 第一步另存的 `<简洁基名>-01.hm`；
- 已确认导出方向的 `<HM stem>_FRONT_<load>.inp` 和/或 `<HM stem>_BACK_<load>.inp`（默认双方向共 3 个文件，人工指定单方向时共 2 个文件）。

不再保留第二个建模 HM；建模 HM 只在 diagnostics_dir 中临时存在，成功后删除。

NewTetmesh 任务目录、INP 导出暂存和原生日志位于 diagnostics_dir，不在成果目录创建时间戳目录或 `3bar/` 暂存树。

## 任务完成后的清理约束（必须执行）

- 任务成功后只保留最终成果目录中的第一步 HM 与已确认 `export_directions` 对应的 INP 文件（默认双方向 3 个，单方向 2 个）。
- 必须删除执行过程中生成的所有测试文件、临时文件和中间文件，包括但不限于测试/审计脚本、Tcl、Python、Shell、批处理、临时 HM/INP、日志、请求/响应文件、NewTetmesh 任务目录和 INP 导出暂存目录；不论由队长、三杆弯工程师还是其他 Agent 生成，都不得保留。
- `diagnostics_dir` 中本次任务产生的目录也必须在成功后删除；不得以“保留诊断”为由遗留本次测试/临时产物。
- 队长必须在成功回执后递归审计最终成果目录，确认恰好只有第一步 HM 与已确认 `export_directions` 对应的 INP 普通文件，且没有任何子目录、符号链接或额外文件。
- 清理失败时报告未清理路径，不得声称任务已完整完成。失败、取消或超时时先保留现场，用户明确要求清理或重新执行成功后再删除。

## 队长全流程输入与命名约束（必须执行）

1. 输入 `.stp/.step`：第一步先做组件整理/分类、几何清理等，另存为 `<简洁基名>-01.hm`；编号按 `-01`、`-02` 递增。HM 必须放在本次专用成果目录。
2. 输入 `.hm`：也必须先另存为 `<简洁基名>-01.hm` 副本，后续不得直接使用原始 HM。
3. 后续 ThreeBar 只接受第一步 HM，并传 `--staged-hm`；`output_dir` 使用该 HM 所在目录。
4. 不再产生新的中间 HM 或中间文件；最终只保留第一步 HM 与 FRONT/BACK INP。
5. 如果用户只要求第一步，完成 HM 另存后停止，不调用 ThreeBar。
6. 所有另存文件名必须简洁、短，禁止时间戳、长描述和 `unmerged`、`classified`、`working` 等中间命名进入最终目录。
7. `diagnostics_dir` 不得位于 staged HM 成果目录内；失败重跑时旧 INP 会移入 recovery_dir，不得留在成果目录冒充当前成果。

汇报完成需同时满足：

- `status=passed`；
- `check_passed=true`；
- HM 非空且双方向 `inp_files` 齐全；
- `inp_validation` 通过，实际载荷方向、幅值、约束、质量缩放、采样间隔、`COHESIVE` 损伤起始/演化卡片及 `*CONTACT PROPERTY ASSIGNMENT` 配对均与计划一致。

文件名中的数值不能代替 INP 内容检查。`case_parameters_only` 通过不等于完整模型/材料/接触验收。返回 `solver_ready=false`；导出不是求解。

## 失败、取消与恢复

- failed、超时或只有部分 INP 时，列出实际产物和问题，不自动重跑；部分 HM 只留在同一输出目录，原生暂存与日志留在 diagnostics_dir。
- 网格失败先记录失败组件、实体、错误码和日志；证据指向几何缺陷时由队长转几何清理工程师，不得派 HPC 查许可证。
- 不主动检查许可证；只有脚本实际返回许可证错误时才按真实错误报告，不扩大为许可证专题诊断。
- `cleanup_required=true` 时先人工核对进程、脚本目录和模型，再决定新 case。
- 输入、组件、参数或代码变化后重新准备和检查；旧计划不得复用。
- 保留失败现场和诊断目录，不覆盖源模型，不终止用户已有的其他 CAE 进程；任务成功后的本次诊断目录必须删除，成果目录含无关文件时拒绝覆盖。

## 实机验收状态

当前真实 HM/STEP 端到端尚未完成验收。离线测试、七项检查或文件生成均不能单独证明生产模型可求解。
