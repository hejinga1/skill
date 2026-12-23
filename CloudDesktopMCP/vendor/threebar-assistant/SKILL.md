---
name: threebar-assistant
description: Build confirmed three-point-bend HM models and FRONT/BACK INP on Windows.
version: 0.3.15
platforms: [windows]
metadata:
  hermes:
    tags: [hypermesh, three-point-bend, abaqus, mcp]
---

# 3Bar Assistant：三杆弯建模与 INP 导出

## 软件调用与许可证策略（必须执行）

- 默认使用执行机已经安装的现有 HyperMesh/hmbatch 和 Abaqus Explicit 模板，包括较低版本；未经用户明确要求，不安装、不升级、不切换软件版本。
- 不把许可证检查作为前置条件，不要求许可证证明、许可日志或容量预检；直接按 ThreeBar 脚本调用 hmbatch。
- 以实际进程退出码、原生日志和 `execute_case` 回执判断结果；只有软件实际报错时才报告对应错误，不提前猜测或许可证问题。
- `.hm` 显示较高版本只说明保存该文件的软件版本，不是 `.inp` 的格式版本。默认仍用现有软件读取；若实际发生版本不兼容，报告真实兼容性错误，不自动升级。

## Agent 能力边界（必须执行）

- 三杆弯工程师只创建并划分 `LoadRod` 与两根 `SupportRod`，并完成材料、属性、连接、工况、七项检查和 HM/INP 导出。
- 严禁对非三杆组件调用 NewTetmesh、FPC、Envelope、TetMesh、solidmap 或任何其他网格流程。
- 不做几何清理；发现自交、重叠边/面、短边或退化几何时，返回具体实体和证据，由队长转几何清理工程师。
- 不诊断 HyperMesh/SimLab/Abaqus 许可证，不把网格或许可证问题转交 HPC。
- 队长必须先 inspect/分类并确认真实组件、网格状态、命名和材料分类，再决定是否派单；不得把“只到网格划分”直接当作立即派单。

## 适用范围

在具备 HyperMesh/hmbatch 和 Abaqus Explicit 导出模板的 Windows 执行机上，将用户给定的、已完成非三杆组件网格划分的 STEP/HM 模型建成三杆弯 HM 副本，并导出 Abaqus Explicit FRONT/BACK INP。STEP 输入只用于导入/分类阶段，分类后必须交给外部网格技能完成非三杆网格，再从新的 HM 重新 prepare；当前 STEP 计划不得直接 execute。Agent 可以经本项目的标准 MCP、独立 CLI 或可选 Hermes 原生插件调用**相同的 Python 工作流**；当前尚未在任何 Hermes profile 中安装/启用。输入文件、组件名、输出目录均针对**实际执行机的文件系统**，不能把其他 harness 的本地路径直接照搬。

涉及：确认参与组件、金属与塑胶中框 → 校验非三杆组件已有网格 → 创建三杆并划分三杆网格 → 材料、属性、单元类型 → Tie/COHESIVE/通用接触 → 三杆/支撑/加载与 FRONT/BACK 工况 → 七项检查 → 保存 HM → 导出双 INP。**不负责除三杆外任何组件的网格划分**。**不提交 Abaqus/Slurm 计算**，不把“已导出”说成“已求解”。

## 必备条件

- 执行机需具备 Windows HyperMesh (`hmbatch.exe`) 与 Abaqus Explicit 模板：单版本本机安装会自动发现 `hmbatch.exe` 并派生模板（`threebar-assistant runtime-info` 可只读核验）；多版本或自定义路径时，由 `scripts/bootstrap.ps1 -HmbatchPath ...` 自动生成隔离的 `threebar.toml`（通过 `THREEBAR_CONFIG` 绑定），或从 `config/config.example.toml` 创建私有配置。SimLab 仅在上游网格技能或旧自定义资源包仍需要时配置，当前 ThreeBar 流程不调用 SimLab。安装 Python 3.11+，MCP 方式另需 `mcp` 依赖；目标材料卡和目标机软件功能以实际脚本回执为准，不做许可证前置检查。资源包随仓库分发（`src/threebar/assets/3Bar/`），需要外部资源时设 `THREEBAR_BUNDLE` 或配置 `scripts_dir`。
- 每次请求需要实际存在、非空的 `.hm/.step/.stp`、拟作为金属/塑胶中框的准确名称，以及一个目标输出目录。`.step/.stp` 只能进入导入/分类阶段，分类计划状态为 `requires_external_meshing`，不得直接执行；外部网格完成后必须用新的 HM 重新 prepare。独立调用时省略输出目录默认源文件同目录的 `<stem>_3bar/`；队长全流程必须使用 `staged_hm=true`，输入为第一步另存的短名 HM，输出目录为该 HM 所在目录。`prepare_case` 只校验文件和参数，不证明组件名正确。队长流程最终只保留第一步 HM 与同目录的 `<HM stem>_FRONT_<load>.inp` / `<HM stem>_BACK_<load>.inp`，不保留第二个 HM；独立调用仍可保留 `<stem>_3bar.hm` 与双 INP。
- 网格/材料/连接/工况会修改副本，可能耗时并启动原生软件。不要对生产模型做首次端到端试验。
- 所有参与的非三杆组件必须在进入 ThreeBar 前完成网格划分；缺少网格时停止并交给上游网格技能处理，不得在本流程中补划。

## 队长预检约束（必须先检查，后派单）

- 收到 STEP/HM 文件后，队长必须先调用 `inspect_case` 或等效只读检查，获取真实组件清单、`has_mesh`、单元数量、命名和材料分类；不得仅凭用户说“只到网格划分”就直接派单给网格工程师。
- STEP 输入先完成导入/分类，再对分类后的 HM 做上述预检；不得跳过分类直接判断网格。
- 先判断哪些组件已有网格、哪些缺少网格、哪些命名或单元类型不符合 ThreeBar 的 TM 要求，再决定是否需要网格工程师介入。
- 只有明确缺少网格或网格不合格时才能派单；派单必须带上具体组件名、源 HM 路径与 SHA、要求的网格方法/类型/质量、输出路径和“不做材料、连接、工况、INP 导出”的范围。
- 如果所有非三杆组件已经具备合格网格，跳过网格工程师，直接进入 ThreeBar 建模阶段。
- 组件归属、材料类别或网格状态不明确时，先向用户确认，不得自行猜测或盲目派单。

## 实际人工指令优先原则（必须执行）

- 在安全边界与工程核验前提下，**本次实际人工指令与明确确认方案优先于参考 SOP 和工具默认预设**。
- 当人工已拆分好组件、在 HM 中赋好自定义材料并要求保留时，必须传入 `parameters.preserve_existing_materials=true`，不得以 `MaterialMapping.csv` 缺少简称、组件名无 `-TM-` 后缀或材料曲线不同于默认库为由拒绝或覆盖已有材料。
- 当人工明确指定多金属多对 `COHESIVE`、具体 `COHESIVE` 准则/断裂能、单方向导出（`export_directions=["FRONT"]` 或 `["BACK"]`）或关闭 `S/LE` 场输出（`output_stress_strain=false`）时，必须如实通过对应参数执行，不得擅自改回默认双方向或默认预设。

## 方法保真约束（必须执行）

- 队长和所有子 Agent 的每一步操作都必须严格按本项目脚本中的实现方式和顺序执行，不得擅自替换、省略、合并、重排或改变方法。
- 网格职责仅限创建并划分 `LoadRod` 与两根 `SupportRod`；严禁对非三杆组件调用 NewTetmesh、FPC、Envelope、TetMesh、solidmap 或任何其他网格划分流程。
- 非三杆组件网格必须由上游网格技能在进入本流程前完成；本流程只做存在性校验，不补划、不重划、不替换上游网格方法。
- 材料、属性、单元类型、Tie、COHESIVE、通用接触、三杆创建、杆定位、载荷步、输出和 INP 导出必须沿用原脚本命令与已暴露配置开关，不得私自改算法或绕过检查。
- 允许按实际人工指令通过计划中明确暴露的参数（含 `cohesive_pairs`、`cohesive_*`、`preserve_existing_materials`、`export_directions`、`output_stress_strain` 等）覆盖默认预设；阶段门控与核验逻辑不得跳过。
- 脚本失败、能力不支持或结果不符合预期时，必须停止并报告真实错误和现场，不得静默回退、绕过检查或自行创造替代流程。

## 任务完成后的清理约束（必须执行）

- 任务成功后，队长 `staged_hm` 模式只保留第一步 HM 与已确认 `export_directions` 对应方向的 INP（默认双方向共 3 个文件，人工指定单方向时共 2 个文件）；独立调用模式只保留 `<stem>_3bar.hm` 与已确认方向的 INP。
- 必须删除执行过程中生成的所有测试文件、临时文件和中间文件，包括但不限于测试/审计脚本、Tcl、Python、Shell、批处理、临时 INP/HM、日志、请求/响应文件、NewTetmesh 任务目录和 INP 导出暂存目录；不论由队长、三杆弯工程师还是其他 Agent 生成，都不得保留。
- `diagnostics_dir` 中本次任务产生的目录也必须在成功后删除；不得以“保留诊断”为由遗留本次测试/临时产物。
- 队长必须在成功回执后递归审计最终成果目录，确认恰好只有第一步 HM 与已确认 `export_directions` 的 INP 普通文件（默认 3 个，单方向 2 个），且没有任何子目录、符号链接或额外文件。
- 清理失败时必须明确报告未清理路径，不得声称任务已完整完成。
- 失败、取消或超时时先保留现场供排查；用户明确要求清理后，或重新执行成功后再删除对应临时产物。

## 队长全流程输入与命名约束（必须执行）

1. 输入为 `.stp/.step` 时，第一步先执行组件整理/分类、几何清理等，并另存为短名 HM；默认文件名 `<简洁基名>-01.hm`，编号按 `-01`、`-02` 递增。HM 必须放在本次专用成果目录。
2. 输入为 `.hm` 时，也必须先另存为短名 HM 副本，默认 `<简洁基名>-01.hm`；后续不得直接使用原始 HM。
3. 第一步另存的 HM 是后续唯一模型输入。调用 ThreeBar 时必须传 `staged_hm=true`，`input_path` 指向该 HM，`output_dir` 指向该 HM 所在目录。
4. 后续流程只基于该 HM，不再接受原始 STP，不再产生新的中间 HM 或中间文件；ThreeBar 的建模 HM 仅在 diagnostics_dir 中临时存在，成功后删除。
5. 最终只保留第一步 HM 与最终 FRONT/BACK INP；如果用户只要求第一步，则完成 HM 另存后停止，不调用 ThreeBar。
6. 所有另存文件名必须简洁、短，禁止时间戳、长描述、`unmerged`、`classified`、`working` 等中间命名进入最终成果目录。
7. `diagnostics_dir` 不得位于 staged HM 成果目录内；失败重跑时旧 INP 会移入 recovery_dir，不得留在成果目录冒充当前成果。

## INP参数验收

parameters.mass_scaling_frequency为正整数，默认1；mass_scale是DT时间增量，不能当质量倍数。COHESIVE 界面默认预设已更新为 H04 标定参数（`cohesive_criterion="QUADS"`、三向应力 `50/60/60 MPa`、`cohesive_mixed_mode="BK"`、`cohesive_power=2.0`、三向临界断裂能 `0.1/0.15/0.15 N/mm`、`cohesive_fracture_energy=null`），对应内置默认材料库（195 份卡片）中的 `AL6013A-T6`（简写 `AL6013`，`ρ=0.00278, E=67758.5`, 63 点塑性）、`PBT40D`（`PBT40D.inp`，默认塑胶简写，`ρ=0.00156, E=6402.19`, 线性 Drucker-Prager + Ductile 损伤 `Gf=0.8`）以及 `NX3000`（`NX3000.inp`，`ρ=0.00268, E=75000`, 塑性 `270/370 MPa`）等；原有 `PBT40G`（`PBT-40GF`）与 `PBT40GCOH`（`PBT-40GF-COHESIVE`）保持原样向后兼容。如需回退旧单断裂能模式（`cohesive_mixed_mode="NONE"`），必须显式传入 `cohesive_fracture_energy`（且不得同时传混合模式字段）。多金属中框需要多对 COHESIVE 时，在 `prepare_case` 中显式传入 `cohesive_pairs`（必须包含主 `metal_component`/`plastic_component` 配对，所有成员须在模型中且参与计算）。真实输出与计划参数/方向/采样及 COHESIVE 卡片与接触分配匹配后才接受，文件名（例如7mm）不能代替实际BOUNDARY。

返回inp_validation及solver_ready=false；case_parameters_only检查不等于完整模型/材料/接触或求解有效。复杂多部件/多金属/多接触图按明确范围检查，不能为了旧接口自动合并/删附件。未支持的作用域/依赖明确停止，旧计划重新准备确认。

## 调用顺序（不可跳步）

1. 调 `prepare_case(input_path, metal_component, plastic_component, output_dir, parameters?, participate?, exclude?, rename_plastic_to?, staged_hm?, cohesive_pairs?)` 获取带 SHA-256 的计划（不运行 hmbatch）。队长全流程必须传 `staged_hm=true`。展示用户指定路径、参与/排除集合、COHESIVE 配对与案例参数；若缺失或不确定，询问。
2. 调 `inspect_case(plan)`：HM 由 hmbatch 读取真实组件；独立 STEP 调用只导入新 HM，返回候选（首次导入 **merge=false**）。队长 `staged_hm` 模式输入已是第一步 HM，不走 STEP 导入。不从关键字直接确定材料类别；独立 STEP 调用可能在新输出目录写入 `unmerged.hm`，运行前告知用户。若未找到指定名称，停止并让用户修正后重建计划。
3. STEP 路径：展示 `inspection.components` 完整源组件清单及 `metal_candidates`/`plastic_candidates`/`other_candidates` 三组提示，取得用户对本次**具体金属/塑胶归类**的确认后，使用 `classify_step(plan, metal_components, plastic_components, confirmed=true)`。候选类别不限制人工选择，但所选名称必须真实存在于完整清单，两组须非空、不重复、不重叠。旧检查计划若缺少完整清单、实际实体数或合并验收信息，使用新的输出目录重新准备和检查。该操作重新导入并合并到 `classified.hm`；拒绝目标名碰撞和移动失败，核验数量及重载后的精确实体 ID，返回状态 `requires_external_meshing`。此时必须停止，不得调用 `execute_case`；先按“队长预检约束”检查分类后的 HM，再交由外部网格技能完成非三杆组件网格划分。外部网格完成后，必须使用新的 HM 重新 `prepare_case`，旧 STEP 计划作废。HM 输入不走此步。
4. 仅对新的、状态为 `ready_to_confirm` 的 HM 计划，展示**完整**输入/输出、组件、网格/材料/连接/工况及双 INP 写入范围，等待用户在检查结果之后确认。随后才调 `execute_case(plan, confirmed=true)`；不代用户批准，不传旧计划，不调用原始 `3bar_batch.tcl` 绕过阶段门控。执行器在 diagnostics_dir 的临时工作区复制模型并逐步调用原脚本；`staged_hm` 模式成功后删除建模 HM，只把双 INP 发布到第一步 HM 所在目录。旧 `build_case` 本身会执行外部网格校验、三杆创建与网格、材料和连接，不能用它“只建工况”。
5. 仅当返回 `status=passed`、`check_passed=true`、HM 非空且双方向 `inp_files` 齐全时汇报完成。状态为 `failed`、超时或返回部分 INP 时列出实际已产生项和问题，不自动再次执行以免重复覆盖；导出不是求解提交。**真实 HM/STEP 端到端测试仍未完成**，任何离线通过都不等于生产可用。

MCP 工具名：`prepare_case`、`inspect_case`、`classify_step`、`execute_case`（另有 `describe_flow`、`check_dependencies`、`plan_handoff` 兼容旧规划接口）；CLI `python -m threebar.cli --help`。可选 Hermes 原生插件的同名功能带 `threebar_` 前缀；在同一 profile 选择 MCP 或插件其中之一。完整 CLI 实例、资源布局与迁移要求见 `README.md`。

## 安全边界

0.3.1 在调用前重新校验计划结构和参数，不能将摘要当授权签名或注入内部动作/路径。模板为非空文件，超时为正整数。Ctrl+C/超时/通信错误都尝试清理并确认退出；若 cleanup_required，先人工核查进程和模型，不自动重试。诊断目录用于执行期间的请求、响应、日志与 INP 导出暂存；旧自定义资源包如产生 NewTetmesh 目录，也位于该处。任务成功后必须删除本次诊断目录，失败、取消或超时才保留现场。路径见 inspection/details 或异常消息。

原项目和归档 Tcl、旧 Hermes 插件/Gateway/config.yaml 不随本包修改；任务期间从归档复制一次性私有脚本目录并只在该目录生成 `hypermesh.ini`。源模型不覆盖，新目录专用；输入变化、组件归属不明、七项检查未通过或缺少 FRONT/BACK INP 则不能报成功。输出文件不是几何质量、材料真实性或可求解性的充分证明，仍需真实模型和工程验收。
