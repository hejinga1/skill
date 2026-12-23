# 3Bar Assistant 0.3.15 — 三杆弯建模与 INP 导出（独立包）

独立GitLab仓库的CI构建/隔离安装和上传边界见[docs/GITLAB.md](docs/GITLAB.md)。

本地0.3.15整改，未发布：同步最新外部材料库至 `Mat/`（共 195 份 `.inp` 卡片与 196 行 `MaterialMapping.csv`）——采用规范命名 **`PBT40D`**（`Mat/ExplicitMat/PBT40D.inp`，`*MATERIAL, NAME=PBT40D`，H04 线性 Drucker-Prager + 21 点拉伸硬化 + Ductile 损伤 `Gf=0.8`）替代临时 `PBT-40GF-DP.inp`，正式收录 **`NX3000`**（`Mat/ExplicitMat/NX3000.inp`，已补齐缺失的前导 `*` 关键字并修正 `NAME=NX3000`）及 `PBT40`/`AL6013HG03`/`ADHE*`/`PCB*`/`SOC*`/`UFS*`/`PMIC*`/`S301H` 等共 23 份新增材料卡；保留历史 `PBT40G`（`PBT-40GF.inp`）与 `PBT40GCOH`（`PBT-40GF-COHESIVE.inp`）不变；默认 COHESIVE 参数保持 H04 预设（`QUADS 50/60/60 MPa` + `BK POWER=2.0` + `0.1/0.15/0.15 N/mm`）。已在本机 HyperMesh 2020 `hmbatch` 完成 `MID-METAL-TM-AL6013` + `MID-PLASTIC-TM-PBT40D` + `MID-METAL-TM-NX3000` 三组件双 COHESIVE 端到端验证。

本项目以可移植 Python 核心为唯一执行入口，通过 CLI、stdio MCP 或可选 Hermes 原生插件，为有 HyperMesh 2020/hmbatch 和 Abaqus Explicit 模板的 Windows 执行机提供“上游已网格化模型 → 创建并划分三杆 → 三杆弯 HM 副本 → Abaqus Explicit FRONT/BACK INP”的完整**受控流程**。核心无任何 harness 依赖，可从 GitLab 安装后被任意 Agent 或项目调用；Hermes 原生插件作为可选集成示例位于 `integrations/hermes-plugin/`（未安装/未启用）。不会修改现有 Hermes gateway、插件或 config.yaml；工具默认不在任何 profile 中注册。Tcl、材料/网格/Tie 脚本及 195 份材料卡随仓库分发（`src/threebar/assets/3Bar/`），执行器会把它们复制到一次性工作区，机器专属 `hypermesh.ini` 也只在该工作区生成。

**接入方先读 [`docs/INTEGRATION.md`](docs/INTEGRATION.md)**：CLI 四阶段流程、MCP 工具表、配置与资源包约定、确认语义与能力边界。

## 流程与安全边界

1. `prepare_case`：校验输入 `.hm/.stp/.step` 存在且非空，检查金属/塑胶组件名、支撑/加载/时长及输出目录，计算源文件 SHA-256，生成状态 `requires_inspection` 的计划。**不运行 HyperMesh、不写输出目录。**
2. `inspect_case`：HM 用 hmbatch 列出组件、网格状态，只有两个明确组件确实存在才进入 `ready_to_confirm`。STEP 会在独立输出目录导入为 `unmerged.hm`，**不合并**；关键字候选只用于人工复核。此步骤可能生成模型文件和运行日志，不是纯只读。
3. `classify_step`（仅 STEP）：从 `inspection.components` 的完整导入组件清单中明确选择金属/塑胶组件，经用户本次确认后在新 HM 中合并并重新读取模型。`metal_candidates`、`plastic_candidates`、`other_candidates` 仅作提示，未识别组件也可人工指定；不存在、重复、交叉或空选择及未经确认的操作均拒绝。旧检查计划若没有完整组件清单、实际实体数或合并验收信息，需要用新的输出目录重新准备和检查。目标名与未选/另一角色组件碰撞、移动失败、数量或重载实体 ID 不一致均拒绝。分类成功后状态为 `requires_external_meshing`，当前计划不得执行；必须先由外部网格技能完成非三杆组件网格，再从新的 HM 重新 `prepare_case`。
4. `execute_case(plan, confirmed=true)`：必须对上述**具体计划**在检查后取得新的明确确认。输入副本上按旧向导执行：校验非三杆组件已有网格 → 创建并划分三杆 → 材料/属性 → Tie、COHESIVE 与接触 → 三杆、支撑与载荷 → FRONT/BACK 工况 → 七项检查 → 保存 HM。检查通过且没有未删除组件时才重新打开副本导出两个 INP。返回 `status=passed` 前再次验证源文件未变、HM/两个 INP 均存在非空且属于这次输出目录，并校验实际INP与计划的载荷大小/符号、步/时长、DOF/幅值、DT/FREQUENCY、输出变量/间隔一致。该范围是case_parameters_only，solver_ready=false，不代替完整语法、几何/材料/接触或求解验收；失败报告真实结果，部分 HM 只留在同一输出目录，原生暂存与日志留在 diagnostics_dir，不自动重试或声称成功。**不提交 Abaqus 或 Slurm 作业。**

`build_case` 是旧脚本的整段写入操作，不可作为“只建工况”调用；其网格和材料阶段只在 `execute_case` 的本次确认之后发生。物理模型的正确性和质量仍需要 HyperMesh/求解工程验证，文件非空不等于可求解。

## 独立 CLI（Python 3.11+）

```bash
# 在本项目目录，首次在 config/local.toml 配好执行机器路径，或设 THREEBAR_CONFIG
PYTHONPATH=src python -m threebar.cli check-dependencies
PYTHONPATH=src python -m threebar.cli prepare-case --input 'C:/models/input.hm' --metal-component 'MID-METAL-TM-AL6013' --plastic-component 'MID-PLASTIC-TM-PBT40D'
```

独立调用省略 `--output-dir` 时自动在源文件同目录创建 `<源文件名>_3bar\`，成功后保留 `<源文件名>_3bar.hm` 与两个短名 INP。队长全流程必须使用 `--staged-hm`：输入为第一步另存的 `<简洁基名>-01.hm`，输出目录为该 HM 所在目录，成功后只保留该 HM 与 `<HM stem>_FRONT_<load>.inp` / `<HM stem>_BACK_<load>.inp`，不保留第二个 HM。NewTetmesh 任务目录和 INP 导出暂存放到 diagnostics_dir，任务成功后删除。

把 prepare 输出的 JSON 保存成 `plan.json`，调用 `inspect-case --plan plan.json`，**把新的计划 JSON 再保存**。如果来自 STEP，先对候选分类取得确认，调用 `classify-step --plan inspected.json --metal-components '["..."]' --plastic-components '["..."]' --confirmed`。返回 `requires_external_meshing` 后停止，先检查分类 HM 的真实组件/网格状态，再交给外部网格技能；外部网格完成后必须从新的 HM 重新 prepare。只有状态为 `ready_to_confirm` 的 HM 计划才能调用 `execute-case --plan <新计划> --confirmed`。CLI 打印结构化 JSON；发生错误以非零退出码返回。**不要将计划流程压成一个自动跳过用户确认的脚本**。

## 队长全流程模式

- 收到 STEP/HM 后必须先 `inspect_case`，读取真实组件、`has_mesh`、单元数量、命名和材料分类；不得直接派单给网格工程师。
- `.stp/.step`：先导入/分类得到 `classified.hm`，再检查其网格状态；只对明确缺少网格的组件派单。外部网格完成后，从新的 HM 重新 prepare。
- `.hm`：先另存为 `<简洁基名>-01.hm` 副本并检查；已有合格网格时跳过网格工程师。
- 后续 ThreeBar 只基于已完成非三杆网格的 HM，调用 `prepare-case ... --staged-hm`；`output_dir` 使用该 HM 所在目录。
- 最终只保留第一步 HM 与 FRONT/BACK INP，不保留第二个建模 HM；所有测试、临时和中间文件在成功后删除。
- 如果用户只要求第一步，完成 HM 另存后停止，不调用 ThreeBar。

## 其他 harness／Hermes

- `python -m threebar.mcp_server` 提供 stdio MCP：`describe_flow`、`check_dependencies`、`plan_handoff`（旧静态兼容）及 `prepare_case`、`inspect_case`、`classify_step`、`execute_case`。MCP 服务需由目标 Agent 在执行机安装并登记。不同 OS 的客户端可远程连接，但所有输入与输出路径均属于 **Windows 执行机**。
- 可选 Hermes 原生适配器位于 `integrations/hermes-plugin/`，**未安装/未启用**。MCP 与原生插件请择一接入指定 profile，避免工具重复；不要改全局现有 `hermes-sim` 插件或旧 gateway。
- `SKILL.md` 写给其他 Agent 的调用规范。不要把现有 `plan_handoff`（只算指纹）与真正的 native `inspect_case` 混为一谈。

## 迁移与本机前提

1. 从 GitLab 克隆或 `pip install` 本项目（脚本/材料资源包已包含在 `src/threebar/assets/3Bar/`，无需外部 `current_scripts` 目录）。
2. 在目标机安装 Python 3.11+、hmbatch/HyperMesh 2020、Abaqus Explicit 导出模板，从 `config/config.example.toml` **新建本机私有** `config/local.toml`（或者用 `THREEBAR_CONFIG` 指向该文件），填写 `hmbatch_path`、`template_path` 及必要超时。`simlab_path` 仅在上游网格技能或旧自定义资源包仍需要时配置。旧硬编码路径不复制为可执行配置。
3. 需要替换资源包时设 `THREEBAR_BUNDLE` 或配置 `scripts_dir`；执行器只复制使用，不修改原包。材料映射、195 份材料卡、三类网格与 Tie 脚本仅是资源；用途由原生模型检查确认。
4. 运行 `python -m threebar.cli check-dependencies` 自检；MCP 方式另需 `pip install .[mcp]`。安装/注册服务或创建 `local.toml` 前应先确定目标运行 profile，避免触及旧环境。

## 0.3.1 修复与诊断

- 执行前重新验证计划字段、参数白名单、组件选择和路径；计划摘要可重算，不代替输入校验或用户授权。参数不能覆盖 hm_path/copy_path/action/update_only 等内部字段。
- 模板必须是明确配置的非空文件；超时必须是正整数，所有配置校验在启动原生进程前完成。
- Ctrl+C、超时、通信异常均尝试清理本次拥有的原生进程树并等待退出。清理未确认则报告 cleanup_required，保留脚本工作区，不自动重试。
- 请求、响应、native.log、stdout.log、outcome.json 在执行期间写入 diagnostics_dir；默认是系统临时根下 threebar-diagnostics。可在私有 TOML 中指定 diagnostics_dir；相对诊断路径按配置文件目录解析。
- 任务成功后自动删除本次 inspect/classify/build/export 的诊断目录和所有暂存文件；失败、取消或超时时保留现场。清理仅限 runtime 创建的 `threebar_*` 直属任务目录，拒绝删除无关路径或符号链接。检查计划的 inspection 或执行结果会报告实际清理路径。

## 验证状态

离线单元与伪 hmbatch 协议测试已覆盖阶段顺序、复制隔离、确认、输入变化、七项检查和 FRONT/BACK 输出判据；**尚未用真实 HM/STEP、许可证和 hmbatch 跑通端到端流程**。计划回执只表明软件链路代码已准备，不能替代实际建模验收。
