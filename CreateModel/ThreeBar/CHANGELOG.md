# 发布记录

## 0.3.15（同步外部完整材料库 195 份卡片：规范化 `PBT40D` 与收录修复版 `NX3000`，未发布）

- 同步主材料库（`Mat/MaterialMapping.csv` 扩展至 196 行，`Mat/ExplicitMat/` 扩展至 195 份 `.inp` 卡片），新增 23 份扩展材料卡（含 `PBT40D.inp`、`NX3000.inp`、`PBT40.inp`、`AL6013HG03.inp`、`ADHE*`、`AL9B/AL5913`、`PBT9B/PBT5913`、`PCB*`、`PMIC*`、`SOC*`、`UFS*`、`S301H.inp`）。
- 使用规范命名的 `Mat/ExplicitMat/PBT40D.inp`（`*MATERIAL, NAME=PBT40D`，同 H04 Drucker-Prager + Ductile 损伤参数）取代 0.3.14 临时 `PBT-40GF-DP.inp`，与 `MaterialMapping.csv` 第 256 行 `PBT40D` 完全一致。
- 修复仓库副本 `Mat/ExplicitMat/NX3000.inp` 中缺失的前导 `*` 关键字（`*MATERIAL`、`*DENSITY`、`*ELASTIC`、`*PLASTIC`）并将 `NAME=NX300` 统一为 `NAME=NX3000`（数值保持 `ρ=0.00268, E=75000, ν=0.3, σ_y=270/370 MPa`），同时在 `MaterialMapping.csv` 第 196 行补齐编号 `257` 与类别 `铝合金`。
- 保留历史 `PBT40G`（`PBT-40GF.inp`）与 `PBT40GCOH`（`PBT-40GF-COHESIVE.inp`）卡片向后兼容；已在 HyperMesh 2020 `hmbatch` 完成 `MID-METAL-TM-AL6013` + `MID-PLASTIC-TM-PBT40D` + `MID-METAL-TM-NX3000` 三组件双 COHESIVE 端到端实机验证。

## 0.3.14（H04 新塑胶材料独立命名为 `PBT40D` 并恢复历史 `PBT40G`/`PBT40GCOH`，未发布）

- `Mat/MaterialMapping.csv` 新增条目 `235,PBT-40GF-H04-DP,PBT-40GF-DP,PBT40D,塑胶,`，新增 `Mat/ExplicitMat/PBT-40GF-DP.inp`（`*MATERIAL, NAME=PBT-40GF-DP`，H04 线性 Drucker-Prager + 21 点拉伸硬化 + Ductile 损伤 `Gf=0.8`）。
- 将 `3bar.tcl`（`PlasticMaterialShortName`）与 `3bar_batch.tcl`（`plastic_material`）的默认塑胶简写更新为 **`PBT40D`**（对应组件名如 `MID-PLASTIC-TM-PBT40D`）。
- 恢复历史 `Mat/ExplicitMat/PBT-40GF.inp`（`PBT40G`）与 `Mat/ExplicitMat/PBT-40GF-COHESIVE.inp`（`PBT40GCOH`）原内容，避免影响依赖旧简写的模型；`AL6013A-T6.inp`（`AL6013`）与默认 COHESIVE（`QUADS 50/60/60` + `BK POWER=2.0`, `0.1/0.15/0.15`）保持 H04 标定版。

## 0.3.13（H04 材料库与 COHESIVE 默认预设升级及 hmbatch 隔离重试，未发布）

- 内置默认材料库升级为 H04 最终标定卡片（来源 `Mid-frame-3pb-final.inp`）：
  - `Mat/ExplicitMat/AL6013A-T6.inp`：`ρ=0.00278 g/mm³`、`E=67758.5 MPa`、`ν=0.3`，完整保留 63 点 `*PLASTIC` 表（`215.6822 → 338.9202 → 314.5558 MPa`）。
  - `Mat/ExplicitMat/PBT-40GF.inp` 与 `Mat/ExplicitMat/PBT-40GF-COHESIVE.inp`：`ρ=0.00156 g/mm³`、`E=6402.19 MPa`、`ν=0.30`，线性 `*DRUCKER PRAGER`（`30.96°, 1.0, 0.0`）+ 21 点拉伸硬化表 + `CRITERION=DUCTILE`（`-1/3: 0.2`, `+1/3: 0.01253759`）+ `TYPE=ENERGY, SOFTENING=LINEAR`（`Gf=0.8 N/mm`）。
- COHESIVE 界面默认预设切换为 H04 参数（同步更新 `workflow.py`、`inp.py`、`3bar.tcl`、`3bar_batch.tcl` 与 SKILL）：
  - `cohesive_criterion="QUADS"`、`cohesive_normal_stress=50`、`cohesive_shear_stress_1=60`、`cohesive_shear_stress_2=60`；
  - `cohesive_mixed_mode="BK"`、`cohesive_power=2.0`、`cohesive_normal_fracture_energy=0.1`、`cohesive_shear_fracture_energy_1=0.15`、`cohesive_shear_fracture_energy_2=0.15`、`cohesive_fracture_energy=null`。
  - 仍支持显式切换回 `cohesive_mixed_mode="NONE"`（须显式传 `cohesive_fracture_energy`，系统自动清空继承的混合模式默认值并拒绝同时传入混合模式字段）。
- `runtime.py` 为每次 `hmbatch` 子进程隔离 `TEMP`/`TMP`/`TMPDIR`（`root/hm_tmp`）与 `ALTAIR_HOME`/`HW_ROOTDIR`，并增加仅限 pre-TCL 阶段（无 `response.txt` 且无 `native.log` 的非零退出如 exit 104）的最多 2 次瞬态启动重试。
- 已在本机 HyperMesh 2020 `hmbatch` 完成默认 H04 材料自动导入 + COHESIVE `QUADS/BK` + 七项全过 + INP 导出与 `validate_export` 实机验证。

## 0.3.12（本地单机自动发现 HyperMesh 与多人本机分发支持，未发布）

- 新增只读软件发现模块 `threebar.discovery` 与 `threebar-assistant runtime-info` CLI 子命令及 MCP `runtime_info` 工具：
  - 按 `THREEBAR_CONFIG` > `config/local.toml` > `~/.threebar/local.toml` > `THREEBAR_HMBATCH_PATH`/`HYPERMESH_BATCH_EXE` > 本机只读自动发现（注册表 / 环境变量 / 常见 Altair 安装目录 / `PATH`）解析 `hmbatch.exe`，并自动从 `<hwdesktop>/templates/feoutput/abaqus/explicit` 派生 Abaqus Explicit 模板（可由 `THREEBAR_TEMPLATE_PATH` 或 `template_path` 覆盖）。
  - 严格沿用“显式配置优先；单候选自动采用；多候选必须由用户确认（`needs_confirmation`），不得猜测版本；零候选返回 `needs_configuration`”策略；不启动 HyperMesh、不检查许可证。
- `scripts/bootstrap.ps1` / `scripts/bootstrap.py` 新增 `-HmbatchPath`、`-TemplatePath`、`-ThreeBarConfig`，加载 `threebar` 时自动发现本机 HyperMesh、生成隔离的 `<InstallRoot>/config/threebar.toml`、写入 `THREEBAR_CONFIG` 并执行 `runtime-info` 只读验收。

## 0.3.11（本地人工指令优先、已有材料保留与单方向/场输出可配，未发布）

- `parameters` 白名单新增 3 项人工指令覆盖参数（默认均保持原有行为向后兼容）：
  - `preserve_existing_materials`（布尔，默认 `false`）：开启后跳过 `MaterialMapping.csv` 查表、`*-TM-*` 命名限制和材料重导入，完全保留人工已在 HM 中赋好的自定义属性与 `ABAQUS_MATERIAL` 材料卡片（如 `NX300`、Drucker-Prager `PBT-40GF` 等），仅核验所有参与组件均已绑定有效属性与材料并补齐/核验 `HOURGLASS_CONTROL`。
  - `export_directions`（数组，默认 `["FRONT", "BACK"]`）：支持按人工指令选择 `["FRONT"]`、`["BACK"]` 或 `["FRONT", "BACK"]`；`workflow.py`、`3bar_batch.tcl` 与 `CloudDesktopMCP/src/cloud_sim/backend.py` 同步按请求方向验收产物数量与文件名。
  - `output_stress_strain`（布尔，默认 `true`）：支持按人工指令关闭 `ALL_ALLPHONECOAT_S`（`S/LE/SDEG/STATUS`），同时在 `inp.py` 中对应核验。
- `3bar_batch.tcl` 修复 `CreateCase 0` 返回失败值 `0` 时未中止报错的隐患，并清理重命名处重复代码。
- 在 `CreateModel/ThreeBar/SKILL.md`、`CAEToolkit/skills/threebar/SKILL.md` 与 `CAEToolkit/skills/cae-orchestrator/SKILL.md` 中明确写入“实际人工指令优先”规则及按 `export_directions` 核对交付文件数的清理审计标准。
- 已在本机 HyperMesh 2020 `hmbatch` 完成 3 组件（含非 `-TM-` 命名、`NX300` 及 Drucker-Prager `PBT-40GF` 自定义材料）全流程端到端合成模型验证（`prepare → inspect → execute → 7项全过 → FRONT单方向无S/LE导出 → validate_export`）及缺材料负向拦截验证；完整真实生产模型端到端验收状态不变。

## 0.3.10（本地 COHESIVE 界面参数化、多金属多对 COHESIVE 与 INP 验收，未发布）

- `parameters` 白名单新增 10 项 COHESIVE 界面参数，默认保持原脚本预设（`cohesive_criterion="MAXS"`、三向起始应力 `35/35/35`、`cohesive_mixed_mode="NONE"`、`cohesive_fracture_energy=0.01`）。
- 支持显式配置 `cohesive_criterion`（`MAXS`/`QUADS`）、`cohesive_normal_stress`/`cohesive_shear_stress_1`/`cohesive_shear_stress_2`、`cohesive_mixed_mode`（`NONE`/`BK`/`POWER LAW`）、`cohesive_fracture_energy`（`NONE` 模式）以及 `cohesive_power` 与三向临界断裂能 `cohesive_normal_fracture_energy`/`cohesive_shear_fracture_energy_1`/`cohesive_shear_fracture_energy_2`（`BK`/`POWER LAW` 模式必填且不得与单一断裂能混用，不做静默默认）。
- `prepare_case`（Python API / CLI `--cohesive-pairs` / MCP / Hermes 插件 / CloudDesktopMCP）新增可选 `cohesive_pairs`（`[[compA, compB], ...]`），支持多金属双/多对 COHESIVE（如两金属中框分别与同一塑胶中框建立独立 `CSurf_<comp>` / `CSurf_<comp>_1` 接触面，写入动态 `1+N` 行 `General_CONTACT`），不传时保持原有单对行为；所有 COHESIVE 配对组件自动跳过 Auto-Tie、豁免 Tie 检查，并同步纳入 `MID-PEEQ-set`。
- `3bar.tcl` 新增 `CohesiveConfig`/`CohesiveExpectedAttributes` 与 `GetCohesivePairs`/`CohesivePairSetSpecs`/`EnsureCohesiveSurfaceSets`/`CreateGeneralContactPairs`；`3bar_step1.tcl` 的连接创建/检查与 `3bar_batch.tcl` 的 `ApplyCaseParams`/`rename_plastic_to`/`ActionExportInp` 同步支持多对 COHESIVE。
- `inp.py` 新增对 `*SURFACE INTERACTION, NAME=COHESIVE` 下 `*COHESIVE BEHAVIOR`、`*DAMAGE INITIATION`、`*DAMAGE EVOLUTION`（与 `*MATERIAL` 损伤块隔离）及 `*CONTACT PROPERTY ASSIGNMENT` 接触对与 `*SURFACE` 定义的只读核验，结果写入 `inp_validation.cohesive`。
- 已在本机 HyperMesh 2020 `hmbatch` 完成单对/双对 COHESIVE 写入、检查、模式切换、失败临时集合清理与 Abaqus Explicit 模板导出往返验证；完整真实 HM/STEP 端到端验收状态不变。

## 0.3.9（本地 STEP 分阶段与队长预检，未发布）

- STEP 分类完成后的状态由 `ready_to_confirm` 改为 `requires_external_meshing`，当前计划不得直接 execute。
- `execute_case` 对 STEP 计划返回 `blocked/external_meshing_required`，并明确要求外部网格完成后从新的 HM 重新 prepare。
- 旧 STEP `ready_to_confirm` 计划也在执行前被外部网格门控拦截。
- Skill 与 CAEToolkit wrapper/orchestrator 增加“队长先检后派单”约束：先 inspect 真实组件和网格状态，再判断是否需要网格工程师。
- 更新 STEP 分阶段文档和回归测试；真实 HyperMesh 端到端验收状态不变。

## 0.3.8（本地网格职责收窄，未发布）

- ThreeBar 只负责创建并划分 `LoadRod` 与两根 `SupportRod`，不再划分任何非三杆组件。
- `build_case` 改为调用 `ValidateExternalMeshes`：非三杆参与组件缺少网格时立即停止，并提示交由上游网格技能处理。
- 移除 `ActionBuildCase` 对 `RunMeshDivision` 的调用；NewTetmesh/FPC/Envelope 资源保留但不被当前流程调用。
- SimLab 路径改为可选；当前 ThreeBar 流程不再要求配置 SimLab。
- Skill 与 CAEToolkit wrapper 增加网格职责边界和方法保真约束。
- 新增外部网格校验、禁止调用非三杆网格划分、SimLab 可选等回归；真实 HyperMesh 端到端验收状态不变。

## 0.3.7（本地全流程 review 修复，未发布）

- INP 发布改为跨盘安全的 `shutil.move`，避免 diagnostics 与成果目录位于不同盘符时 `Path.replace` 失败。
- `staged_hm` 执行前将旧 FRONT/BACK INP 移到 recovery_dir；失败重跑不再在成果目录遗留旧 INP。
- 禁止 diagnostics_dir 位于 staged HM 成果目录内，避免 inspect 后 execute 校验失败。
- INP 发布前重新核对源 HM 哈希和建模 HM 非空，避免源变化后仍发布新 INP。
- Hermes 插件 Schema 补充 `staged_hm`，并将 `output_dir` 改为可选。
- 诊断清理在删除前验证全部路径类型，避免部分清理后才发现非法路径。
- 129 项离线测试通过；真实 HyperMesh/SimLab 端到端验收状态不变。

## 0.3.6（本地球队长流程短名 HM，未发布）

- 新增 `staged_hm` 队长模式：STP 先整理/清理并另存 `<名称>-01.hm`，HM 也先另存短名副本；后续只基于该 HM。
- `staged_hm` 模式最终只保留第一步 HM 与 FRONT/BACK INP，不再保留第二个建模 HM；建模 HM 在 diagnostics_dir 临时创建并删除。
- 队长模式要求 HM 文件名符合 `<名称>-<两位编号>.hm`，输出目录必须是该 HM 所在目录。
- CLI 新增 `--staged-hm`，API/MCP `prepare_case` 新增 `staged_hm` 参数。
- Skill 与 CAEToolkit wrapper 增加队长全流程输入、命名、分步停止和禁止中间文件约束。

## 0.3.5（本地任务完成后清理，未发布）

- Skill 新增强制清理约束：任务成功后只保留最终 HM 与 FRONT/BACK INP，删除执行过程中生成的所有测试文件、临时文件和中间文件。
- `execute_case` 成功后自动删除本次 inspect/classify/build/export 的 diagnostics_dir 任务目录；失败、取消或超时仍保留现场供排查。
- 诊断清理仅限 runtime 创建的 `threebar_*` 直属任务目录，拒绝删除无关路径或符号链接。
- 新增诊断清理安全回归；真实 HyperMesh/SimLab 端到端验收状态不变。

## 0.3.4（本地输出目录整改，未发布）

- 默认输出固定为源文件同目录的 `<stem>_3bar/`，同一文件重跑复用该目录，不再创建时间戳成果目录。
- 成功后只保留 `<stem>_3bar.hm`、`<stem>_FRONT_<load>.inp`、`<stem>_BACK_<load>.inp` 三个最终文件。
- NewTetmesh 任务目录和 INP 导出暂存改写入 diagnostics_dir，不再污染成果目录；失败诊断仍独立保留。
- INP 先完成内容验收再发布到成果目录，避免失败时留下部分方向 INP。
- 输出目录含无关文件时拒绝覆盖；旧 `3bar/` 导出树仅在内容符合本任务命名时允许替换。
- 120 项离线测试通过；未启动真实 HyperMesh/SimLab，端到端验收状态不变。

## 0.3.3（本地INP验收/配置整改，未发布）

- 新增只读INP工况参数校验并纳入execute_case导出接受：内容错误、缺输出、错误方向/载荷/时间/采样等不能因文件非空而passed。
- 新增mass_scaling_frequency正整数默认1并传入私有Tcl参数；mass_scale是DT时间增量，不是质量倍率。
- 17项新增合成INP回归及原测试共111项通过，不打包真实模型；未启动原生软件或计算。
- 验收scope=case_parameters_only、solver_ready=false；不改变原建模/材料数学算法，不宣称完整语法/求解或实机验收。旧计划需重新准备检查。

## 0.3.2（本地打包整改，未发布）

- 将 SKILL、接入指南、配置示例和审查说明显式纳入 wheel 数据文件。
- 不改变阶段确认、模型参数、Tcl/材料卡或 INP 导出算法；真实端到端验收仍未完成。

## 0.3.1

- 修复重算计划摘要后参数覆盖原生模型路径/动作的缺陷；调用前校验完整计划、参数与选择，受控字段不被展开参数覆盖。
- STEP 分类拒绝目标组件与未选/另一角色组件碰撞；移动异常直接失败，核验合并后的实体 ID/数量，独立重读匹配后才进入 ready_to_confirm。
- 空模板、目录模板、空文件和无效超时在启动前拒绝。
- 所有原生通信异常（包括 Ctrl+C）统一清理并等待退出；清理未确认保留脚本，回执标明 cleanup_required。
- 持久诊断保存请求/响应/native.log/stdout.log/outcome.json，配置 diagnostics_dir；不记录完整环境或凭据配置。
- 27 项 review 回归加入现有测试；旧伪后端升级为实体数量/ID 验收协议。真实 HM/STEP 端到端仍未验收。
- 外部自定义脚本包及旧 STEP 检查计划须升级协议并重新检查，不提供跳过验收的兼容回退。

## 0.3.0

- 脚本/材料资源包收编入库：原外部布局 `skills/current_scripts/3Bar`（9 个 Tcl + `Mat/MaterialMapping.csv` + 172 份 Explicit 材料卡）随仓库分发为 `src/threebar/assets/3Bar/`；`bundle_path()` 新增 `THREEBAR_BUNDLE` 环境变量优先，配置 `scripts_dir` 仍可指向外部资源包。执行器依旧只复制使用、不修改原包。
- 仓库重组为独立多 Agent 接入形态：新增 `docs/INTEGRATION.md` 接入指南（CLI 四阶段、MCP 7 工具、配置与资源包约定）、MIT `LICENSE`、`.gitlab-ci.yml`（67 项离线回归 + wheel 构建核验）与 `.gitignore`。
- Hermes 原生插件继续位于 `integrations/hermes-plugin/`（可选集成，未安装/未启用），核心无 harness 依赖不变。

## 0.2.0

- 阶段化受控流程：`prepare_case` → `inspect_case` → `classify_step`（仅 STEP）→ `execute_case(confirmed=true)`。
- 输入副本隔离执行、源文件 SHA-256 保护、七项原生检查、FRONT/BACK INP 导出判据。
- CLI 与 stdio MCP 双入口；`build_case` 明确标注为整段写入操作，不可用于跳过阶段。
