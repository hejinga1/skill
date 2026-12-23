# 接入指南（INTEGRATION）

threebar-assistant 是一个**独立项目**：在装有 HyperMesh 2020/hmbatch 的 Windows 执行机上，
按受控阶段完成“上游已网格化模型 → 创建并划分三杆 → 三杆弯 HM 副本 → Abaqus Explicit FRONT/BACK INP”的建模与导出。
核心零第三方依赖，通过 CLI 或 stdio MCP 接入，可被任意 Agent 或项目调用。

```powershell
# 从 GitLab 安装
pip install "git+https://gitlab.com/<group>/threebar-assistant.git"

# 或克隆后本地安装（含测试依赖）
git clone https://gitlab.com/<group>/threebar-assistant.git
cd threebar-assistant
pip install ".[test,mcp]"
```

前置条件：Windows x64、Python ≥ 3.11、HyperMesh 2020/hmbatch 与许可证、Abaqus Explicit 导出模板。非三杆组件必须由上游网格技能完成划分；SimLab 仅在上游网格技能或旧自定义资源包仍需要时配置。

## 配置（执行机私有，勿提交）

从 `config/config.example.toml` 复制为 `config/local.toml`（或用 `THREEBAR_CONFIG` 指向该文件）：

```toml
hmbatch_path   = "C:/path/to/hmbatch.exe"
# simlab_path    = "C:/path/to/SimLab.bat"   # 可选；仅上游网格技能或旧资源包需要
template_path  = "C:/path/to/abaqus/explicit"
# scripts_dir  = "..."   # 可选；默认使用包内 src/threebar/assets/3Bar
# diagnostics_dir = "C:/private/threebar-diagnostics"  # 临时私有诊断；成功后删除，默认系统临时根/threebar-diagnostics

[timeouts]
inspect = 1800
import_step = 3600
build_case = 14400
export_inp = 7200
```

**脚本/材料资源包已随仓库分发**（`src/threebar/assets/3Bar/`：9 个 Tcl 脚本 + `Mat/MaterialMapping.csv` + 172 份 Explicit 材料卡），
无需外部 `current_scripts` 目录。需要替换资源包时：`THREEBAR_BUNDLE` 环境变量或配置 `scripts_dir` 指向新位置。
执行器只把资源**复制进一次性工作区**使用，绝不修改原包；机器专属 `hypermesh.ini` 也只在该工作区生成。

## 方式一：CLI（四阶段受控流程）

```powershell
python -m threebar.cli check-dependencies                                    # 资源包/依赖自检
python -m threebar.cli prepare-case --input <hm/step/stp> --metal-component <名> --plastic-component <名>   # 省略 --output-dir 时自动建 <源文件同目录>/<stem>_3bar
python -m threebar.cli prepare-case --input <第一步HM> --metal-component <名> --plastic-component <名> --staged-hm   # 队长全流程：只保留第一步 HM + 双 INP
python -m threebar.cli inspect-case --plan plan.json                         # hmbatch 真实列组件
python -m threebar.cli classify-step --plan inspected.json --metal-components '["..."]' --plastic-components '["..."]' --confirmed   # STEP 分类后停止：requires_external_meshing
# 外部网格技能完成非三杆组件网格后，必须从新的 HM 重新 prepare-case
python -m threebar.cli execute-case --plan <ready_to_confirm的HM计划> --confirmed
```

契约要点：

- 每步打印**结构化 JSON**；错误以非零退出码返回
- 输出目录默认自动为源文件同目录的 `<stem>_3bar/`；显式传 `--output-dir <目录>` 时直接写入该目录，不建子目录。独立调用产物 HM 命名 `<stem>_3bar.hm`，双 INP 命名 `<stem>_FRONT_<load>.inp` / `<stem>_BACK_<load>.inp`，源文件不改动
- 队长全流程使用 `--staged-hm`：输入必须是第一步另存的 `<名称>-<两位编号>.hm`，输出目录必须是该 HM 所在目录；最终只保留该 HM 与 `<HM stem>_FRONT_<load>.inp` / `<HM stem>_BACK_<load>.inp`，不保留第二个建模 HM
- 成功结束时目录只保留上述 HM 与两个 INP；暂存副本、STEP 的 `unmerged.hm`/`classified.hm` 等中间文件全部删除
- NewTetmesh 等旧网格资源仍随包分发，但当前 ThreeBar 流程不调用；INP 导出暂存写入 `diagnostics_dir`，不在成果目录创建时间戳目录或 `3bar/` 导出树
- 同一文件重跑：若该目录只含本任务上次的 HM/INP、STEP 中间文件或符合命名的旧 `3bar/` 导出树，会整体清除后重建；混入其他文件则拒绝覆盖
- **阶段不可合并**：`prepare_case` 不运行 HyperMesh；`inspect_case` 才真实列组件（STEP 会导入为 `unmerged.hm` 不合并）；
  `classify_step` 仅 STEP 且必须对**明确选择的组件**取得本次确认，返回 `requires_external_meshing` 后当前计划不得 execute；必须先完成外部网格，再从新的 HM 重新 prepare；`execute_case` 只能对 `ready_to_confirm` 的 HM 计划执行
- **队长先检后派单**：收到 STEP/HM 后必须先 inspect 真实组件、`has_mesh`、单元数量、命名和材料分类，再判断是否需要网格工程师；不得仅凭“只到网格划分”直接派单
- 候选名（`metal_candidates` 等）只是提示，**不是授权**；不存在/重复/交叉/空选择一律拒绝
- `execute_case` 流程：校验非三杆组件已有网格 → 创建并划分三杆 → 材料/属性 → Tie/COHESIVE/接触 → 三杆/支撑/载荷 → FRONT/BACK 工况 → 七项检查 → 保存 HM；
  检查通过且无未删组件才重新打开副本导出两个 INP；返回 `status=passed` 前再次验证源文件未变、HM 与两个 INP 非空且属于本次输出目录
- **不提交 Abaqus 或 Slurm 作业**；失败保留本次私有输出供排查，不自动重试

## 方式二：MCP stdio（7 个工具）

```powershell
python -m threebar.mcp_server
```

| 工具 | 用途 |
|---|---|
| `describe_flow` | 流程与边界说明（显式声明不执行） |
| `check_dependencies` | 资源包/依赖自检（含 SHA-256） |
| `prepare_case` / `inspect_case` / `classify_step` / `execute_case` | 对应 CLI 四阶段 |
| `plan_handoff` | 旧静态兼容（只算指纹），勿与真正的 native `inspect_case` 混为一谈 |

MCP 服务需由目标 Agent 在执行机安装并登记；不同 OS 的客户端可远程连接，但所有输入/输出路径都属于 **Windows 执行机**。
可选 Hermes 原生插件在 `integrations/hermes-plugin/`（未安装/未启用）；MCP 与原生插件**择一接入**，避免工具重复。

## 边界与验收声明

- 物理模型的正确性和质量**仍需 HyperMesh/求解工程验证**；文件非空不等于可求解
- 旧 `build_case` 是整段写入操作，不可作为“只建工况”调用
- 离线单元与伪 hmbatch 协议测试已覆盖阶段顺序、复制隔离、确认、输入变化、七项检查和 FRONT/BACK 判据；
  **尚未用真实 HM/STEP、许可证和 hmbatch 跑通端到端流程**——计划回执只表明软件链路代码已准备
- 材料映射、材料卡、网格与 Tie 脚本仅是资源；用途由原生模型检查确认

## 0.3.1 校验与诊断契约

- 计划摘要不是签名。inspect/classify/execute 都再次校验完整字段、参数白名单、选择与路径；不能通过重算摘要注入原生 hm_path/copy_path/action/update_only。
- STEP 选择须有实际正实体数；目标组件若已存在，只能属于同一角色的显式选择，否则拒绝碰撞。原生合并回执必须 merge_verified=1，并提供 metal_solid_ids/plastic_solid_ids 和实体数；独立 inspect 读取的 solid_ids 与数量必须完全一致。
- 外部替换脚本包需要更新上述协议。旧计划缺少数量/ID/验收信息时重新准备和检查，不通过缺省字段放行。
- hmbatch/模板必须是非空文件；模板不能是空字符串或目录。timeouts 只支持已知动作的正整数，启动前检查。
- 任何原生通信异常都会清理本次拥有的进程并等待退出；清理未确认则保留资源并报告 cleanup_required，不自动重试。实际 hmbatch/SimLab 进程树行为仍需目标机验收。
- diagnostics_dir 在执行期间存放 request.txt、response.txt、native.log、stdout.log、outcome.json 以及 INP 导出暂存；旧自定义资源包如产生 NewTetmesh 目录，也位于该处。相对诊断路径按配置文件目录解析；不得放在源资源包内。inspection 中保存检查日志路径，执行 details 保存 build/export 日志路径。
- 任务成功后自动删除本次 inspect/classify/build/export 的 diagnostics_dir 任务目录；失败、取消或超时时保留现场，清理未确认则保留整个工作区。清理仅限 runtime 创建的 `threebar_*` 直属目录，拒绝删除无关路径或符号链接。prepare 不创建这些目录。

## 0.3.3 INP参数验收

执行成功还需核对实际INP内容与确认计划，而不只看文件名/非空：平铺单Explicit步/NLGEOM、时长、SMOOTH STEP、独立杆参考集合、支撑/加载DOF和载荷大小/符号、DT/TYPE/FREQUENCY、U/S/LE/PEEQ及加载参考点历史输出/间隔。

新增parameters.mass_scaling_frequency为正整数，默认1；mass_scale继续映射VARIABLE MASS SCALING的DT目标时间增量（按模型时间单位），不是质量倍率。FREQUENCY表示更新增量频率。旧计划缺新参数需重新准备/检查确认。

验收结果inp_validation.scope=case_parameters_only、solver_ready=false；不是完整INP语法、材料/网格/接触/物理求解证明。PART/INSTANCE作用域或INCLUDE依赖等当前无法完整验证的结构明确拒绝自动参数验收，需专项检查，不伪造通过。不引入真实模型到CI夹具；参考INP只在私有目录学习。

## 0.3.4 输出目录与临时文件

- 默认成果目录固定为输入旁的 `<stem>_3bar/`；显式 `--output-dir` 时直接使用该目录。重跑复用同一目录，不创建时间戳成果目录。
- 成功后只保留 `<stem>_3bar.hm`、`<stem>_FRONT_<load>.inp`、`<stem>_BACK_<load>.inp`。
- NewTetmesh 的任务目录、INP 导出暂存、请求/响应和原生日志均位于 diagnostics_dir；成果目录不再出现 `NewTetmesh_*` 或 `3bar/` 暂存树。
- INP 内容验收通过后才移动到成果目录；缺方向、内容错误或校验失败不会发布部分 INP。
- 输出目录含无关文件时拒绝覆盖；仅当旧 `3bar/` 树完全符合本任务命名时才允许替换。

## 0.3.5 任务完成后清理

- Skill 强制要求：任务成功后只保留最终成果目录中的 HM 与 FRONT/BACK INP 三个文件。
- 必须删除执行过程中生成的所有测试文件、临时文件和中间文件，包括测试/审计脚本、临时 HM/INP、日志、请求/响应文件、NewTetmesh 任务目录和 INP 导出暂存目录。
- `execute_case` 成功后自动删除本次 inspect/classify/build/export 的 diagnostics_dir 任务目录，并在结果中返回 `diagnostics_cleaned`。
- 清理仅限 runtime 创建的 `threebar_*` 直属任务目录；无关路径或符号链接会被拒绝。清理失败时抛出错误，不能声称任务已完整完成。
- 失败、取消或超时时先保留现场；用户明确要求清理或重新执行成功后再删除。

## 0.3.6 队长全流程短名 HM

- STP 输入先执行组件整理/分类、几何清理等，另存为 `<简洁基名>-01.hm`；HM 输入也先另存短名副本。
- 后续 ThreeBar 只基于第一步 HM，传 `staged_hm=true` / `--staged-hm`；不得再把原始 STP 或原始 HM 作为后续输入。
- 建模 HM 在 diagnostics_dir 的临时工作区创建，成功后删除；最终只保留第一步 HM 与 FRONT/BACK INP。
- 如果只要求第一步，完成 HM 另存后停止，不调用 ThreeBar。
- HM 文件名必须符合 `<名称>-<两位编号>.hm`，编号递增；禁止时间戳、长描述和中间文件命名进入最终目录。

## 0.3.7 全流程 review 修复

- INP 从 diagnostics 发布到成果目录使用跨盘安全移动，支持 diagnostics 与成果目录位于不同盘符。
- `staged_hm` 执行前将旧 INP 移到 recovery_dir；失败重跑时成果目录只保留第一步 HM，旧 INP 可在 recovery_dir 找回。
- diagnostics_dir 不得位于 staged HM 成果目录内。
- INP 发布前重新核对源 HM 哈希和建模 HM 非空。
- Hermes 插件支持 `staged_hm`，`output_dir` 为可选参数。

## 0.3.8 仅负责三杆网格

- ThreeBar 只创建并划分 `LoadRod` 与两根 `SupportRod`，不对任何非三杆组件执行网格划分。
- 所有参与的非三杆组件必须在上游完成网格划分；`build_case` 首先调用 `ValidateExternalMeshes`，缺少网格时立即停止。
- 当前流程不再调用 `RunMeshDivision`、NewTetmesh、FPC 或 Envelope；这些旧资源仅保留在包内。
- `simlab_path` 为可选配置，当前 ThreeBar 流程不依赖 SimLab。

## 0.3.9 STEP 分阶段与队长预检

- STEP 分类完成后状态为 `requires_external_meshing`，当前计划不能直接 execute。
- 标准流程改为：STEP 导入/分类 → 队长检查分类 HM → 外部网格技能完成非三杆网格 → 从新的 HM 重新 prepare → ThreeBar 执行。
- 队长收到模型后必须先 inspect，读取真实组件、网格状态、命名和材料分类，再决定是否派单；不得盲目派给网格工程师。
- 旧 STEP `ready_to_confirm` 计划即使被重新构造，也会在 execute 前被外部网格门控拦截。

## 0.3.10 COHESIVE 界面参数化、多对 COHESIVE 与 INP 验收

- `parameters` 新增 10 项 COHESIVE 界面参数（默认保持旧预设）：
  - `cohesive_criterion`：`MAXS`（默认）或 `QUADS`；
  - `cohesive_normal_stress` / `cohesive_shear_stress_1` / `cohesive_shear_stress_2`：有限正数，默认 `35`；
  - `cohesive_mixed_mode`：`NONE`（默认）、`BK` 或 `POWER LAW`；
  - `cohesive_fracture_energy`：`NONE` 模式下的单一断裂能（有限正数，默认 `0.01`）；`BK`/`POWER LAW` 模式下不可显式传入，规范化为 `null`；
  - `cohesive_power`、`cohesive_normal_fracture_energy`、`cohesive_shear_fracture_energy_1`、`cohesive_shear_fracture_energy_2`：`BK`/`POWER LAW` 模式下全部必填且为有限正数，`NONE` 模式下必须为 `null`（不做静默默认）。
- 新增可选 `cohesive_pairs`（CLI `--cohesive-pairs '[[compA, compB], ...]'`、API/MCP/Hermes 插件及 CloudDesktopMCP 同步支持）：
  - 不传或 `null` 时保持原有单对行为（使用 `metal_component` / `plastic_component`）；
  - 传入时必须为非空二元组列表、组件互异、无重复无序对、包含主 `metal_component`/`plastic_component` 配对，且所有成员参与计算、不在 `exclude` 中并在 `inspect_case` 中存在；
  - 多对模式下自动按 `CSurf_<comp>` / `CSurf_<comp>_1` 命名独立接触面，写入动态 `1+N` 行 `General_CONTACT`（第 1 行全局 `Friction_001`，其余 `N` 行绑定 `COHESIVE`），所有 COHESIVE 配对组件自动跳过 Auto-Tie、豁免 Tie 检查并全部纳入 `MID-PEEQ-set`；
  - 检测失败自动清理临时集合，且拒绝覆盖非 `SURFACE_ELEMENT` 同名集合；`rename_plastic_to` 与 `export_inp` 前缀纠偏同步覆盖 `cohesive_pairs`。
- `inp.py` 扩展只读核验 `*SURFACE INTERACTION, NAME=COHESIVE` 作用域下的 `*COHESIVE BEHAVIOR`、`*DAMAGE INITIATION` 与 `*DAMAGE EVOLUTION`（不与 `*MATERIAL` 损伤块混淆），以及 `*CONTACT PROPERTY ASSIGNMENT` 的全局摩擦行、COHESIVE 配对数、表面定义存在性与配对匹配，结果写入 `inp_validation.cohesive`。

## 0.3.15 同步完整材料库（195 份卡片，含 `PBT40D` 与 `NX3000`）

- 同步最新主材料库至 `Mat/`（`MaterialMapping.csv` 196 行、`ExplicitMat/` 195 份 `.inp` 卡片），以规范卡片 `PBT40D.inp`（`*MATERIAL, NAME=PBT40D`）替代临时 `PBT-40GF-DP.inp`，正式收录并修复 `NX3000.inp`（补齐前导 `*` 关键字并修正 `NAME=NX3000`）及 21 份其他扩展材料卡；保留历史 `PBT40G` / `PBT40GCOH` 向后兼容。

## 0.3.14 H04 新塑胶材料独立简写 `PBT40D`

- `MaterialMapping.csv` 新增简化名 **`PBT40D`** → `Mat/ExplicitMat/PBT-40GF-DP.inp`（`*MATERIAL, NAME=PBT-40GF-DP`，H04 线性 Drucker-Prager + Ductile 损伤 `Gf=0.8`），并设为默认塑胶简写；原有 `PBT40G` / `PBT40GCOH` 恢复历史卡片保持向后兼容。

## 0.3.13 H04 默认材料库与 COHESIVE 默认预设

- `Mat/ExplicitMat/AL6013A-T6.inp`、`PBT-40GF.inp`、`PBT-40GF-COHESIVE.inp` 更新为 H04 标定材料卡（63 点 `AL6013A-T6`、Drucker-Prager + Ductile `PBT-40GF`）。
- 默认 COHESIVE 参数升级为 `QUADS 50/60/60 MPa` + `BK POWER=2.0` + `0.1/0.15/0.15 N/mm`；如需回退单一断裂能模式，显式传 `cohesive_mixed_mode="NONE"` 与 `cohesive_fracture_energy`。
- `runtime.py` 新增子进程隔离临时目录与 pre-TCL 瞬态启动重试。

## 0.3.12 本机 HyperMesh 自动发现与 `runtime-info`

- 支持每人在各自 Windows 电脑上运行本地 HyperMesh，不再强制手工编写 `config/local.toml`：
  - 单版本本机 HyperMesh 自动发现 `hmbatch.exe` 并派生 `<hwdesktop>/templates/feoutput/abaqus/explicit` 模板；
  - 多版本本机安装时返回 `needs_confirmation` 并列出全部候选路径，需通过 `THREEBAR_CONFIG`、`HYPERMESH_BATCH_EXE` 或 `scripts/bootstrap.ps1 -HmbatchPath ...` 显式指定。
- 新增只读检查命令：`python -m threebar.cli runtime-info`（就绪退出码 `0`，需配置退出码 `2`）及 MCP 工具 `runtime_info`。

## 0.3.11 人工指令优先、已有材料保留与单方向/场输出可配

- `parameters` 新增 3 项可选覆盖开关（默认值与旧行为一致）：
  - `preserve_existing_materials`（默认 `false`）：为 `true` 时跳过 `MaterialMapping.csv` 映射表查表、`*-TM-*` 命名检查与材料重导入，完全保留人工在 HM 中已赋好的自定义材料与属性，仅核验所有参与组件均已绑定有效属性与 `ABAQUS_MATERIAL` 材料并补齐 `HOURGLASS_CONTROL`。
  - `export_directions`（默认 `["FRONT", "BACK"]`）：支持 `["FRONT"]`、`["BACK"]` 或 `["FRONT", "BACK"]`；执行端、CloudDesktopMCP 与 INP 验收同步按计划方向核验。
  - `output_stress_strain`（默认 `true`）：为 `false` 时关闭 `ALL_ALLPHONECOAT_S`（`S/LE/SDEG/STATUS`），INP 验收同步要求 `U/PEEQ` 存在且 `S/LE` 不输出。
- `3bar_batch.tcl` 检查 `CreateCase 0` 返回值，避免建工况内部失败被静默吞掉。

## 测试

```powershell
python -m pytest -q          # 本轮134项，不启动HyperMesh、不联网；包含 STEP 外部网格门控、队长预检约束、三杆网格职责与清理回归
```
