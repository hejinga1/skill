# 3Bar Assistant 0.3.3 — 三杆弯建模与 INP 导出（独立包）

独立GitLab仓库的CI构建/隔离安装和上传边界见[docs/GITLAB.md](docs/GITLAB.md)。

本地0.3.3整改，未发布：新增INP关键参数验收和mass_scaling_frequency（正整数默认1），明确核对实际方向/载荷/时间/DT与输出采样；旧计划需重新准备/检查。原建模/材料算法不重写，非空INP不代表参数正确。新wheel仍由CI实际构建/隔离验证。

本项目以可移植 Python 核心为唯一执行入口，通过 CLI、stdio MCP 或可选 Hermes 原生插件，为有 HyperMesh 2020/hmbatch + SimLab 许可证的 Windows 执行机提供 STEP/HM → 三杆弯 HM 副本 → Abaqus Explicit FRONT/BACK INP 的完整**受控流程**。核心无任何 harness 依赖，可从 GitLab 安装后被任意 Agent 或项目调用；Hermes 原生插件作为可选集成示例位于 `integrations/hermes-plugin/`（未安装/未启用）。不会修改现有 Hermes gateway、插件或 config.yaml；工具默认不在任何 profile 中注册。Tcl、材料/网格/Tie 脚本及 172 份材料卡随仓库分发（`src/threebar/assets/3Bar/`），执行器会把它们复制到一次性工作区，机器专属 `hypermesh.ini` 也只在该工作区生成。

**接入方先读 [`docs/INTEGRATION.md`](docs/INTEGRATION.md)**：CLI 四阶段流程、MCP 工具表、配置与资源包约定、确认语义与能力边界。

## 流程与安全边界

1. `prepare_case`：校验输入 `.hm/.stp/.step` 存在且非空，检查金属/塑胶组件名、支撑/加载/时长及输出目录，计算源文件 SHA-256，生成状态 `requires_inspection` 的计划。**不运行 HyperMesh、不写输出目录。**
2. `inspect_case`：HM 用 hmbatch 列出组件、网格状态，只有两个明确组件确实存在才进入 `ready_to_confirm`。STEP 会在独立输出目录导入为 `unmerged.hm`，**不合并**；关键字候选只用于人工复核。此步骤可能生成模型文件和运行日志，不是纯只读。
3. `classify_step`（仅 STEP）：从 `inspection.components` 的完整导入组件清单中明确选择金属/塑胶组件，经用户本次确认后在新 HM 中合并并重新读取模型。`metal_candidates`、`plastic_candidates`、`other_candidates` 仅作提示，未识别组件也可人工指定；不存在、重复、交叉或空选择及未经确认的操作均拒绝。旧检查计划若没有完整组件清单、实际实体数或合并验收信息，需要用新的输出目录重新准备和检查。目标名与未选/另一角色组件碰撞、移动失败、数量或重载实体 ID 不一致均拒绝，不生成待确认的成功计划。
4. `execute_case(plan, confirmed=true)`：必须对上述**具体计划**在检查后取得新的明确确认。输入副本上按旧向导执行：网格 → 材料/属性 → Tie、COHESIVE 与接触 → 三杆、支撑与载荷 → FRONT/BACK 工况 → 七项检查 → 保存 HM。检查通过且没有未删除组件时才重新打开副本导出两个 INP。返回 `status=passed` 前再次验证源文件未变、HM/两个 INP 均存在非空且属于这次输出目录，并校验实际INP与计划的载荷大小/符号、步/时长、DOF/幅值、DT/FREQUENCY、输出变量/间隔一致。该范围是case_parameters_only，solver_ready=false，不代替完整语法、几何/材料/接触或求解验收；失败报告真实结果并保留本次私有输出以排查，不自动重试或声称成功。**不提交 Abaqus 或 Slurm 作业。**

`build_case` 是旧脚本的整段写入操作，不可作为“只建工况”调用；其网格和材料阶段只在 `execute_case` 的本次确认之后发生。物理模型的正确性和质量仍需要 HyperMesh/求解工程验证，文件非空不等于可求解。

## 独立 CLI（Python 3.11+）

```bash
# 在本项目目录，首次在 config/local.toml 配好执行机器路径，或设 THREEBAR_CONFIG
PYTHONPATH=src python -m threebar.cli check-dependencies
PYTHONPATH=src python -m threebar.cli prepare-case --input 'C:/models/input.hm' --metal-component 'MID-METAL-TM-AL6013' --plastic-component 'MID-PLASTIC-TM-PBT40GCOH' --output-dir 'C:/models/threebar_output'
```

把 prepare 输出的 JSON 保存成 `plan.json`，调用 `inspect-case --plan plan.json`，**把新的计划 JSON 再保存**。如果来自 STEP，先对候选分类取得确认，调用 `classify-step --plan inspected.json --metal-components '["..."]' --plastic-components '["..."]' --confirmed`，保存返回的完整计划。审核最终计划与输出目录后，另行取得对本次建模+导出的明确确认，再调用 `execute-case --plan inspected-or-classified.json --confirmed`。CLI 打印结构化 JSON；发生错误以非零退出码返回。**不要将计划流程压成一个自动跳过用户确认的脚本**。

## 其他 harness／Hermes

- `python -m threebar.mcp_server` 提供 stdio MCP：`describe_flow`、`check_dependencies`、`plan_handoff`（旧静态兼容）及 `prepare_case`、`inspect_case`、`classify_step`、`execute_case`。MCP 服务需由目标 Agent 在执行机安装并登记。不同 OS 的客户端可远程连接，但所有输入与输出路径均属于 **Windows 执行机**。
- 可选 Hermes 原生适配器位于 `integrations/hermes-plugin/`，**未安装/未启用**。MCP 与原生插件请择一接入指定 profile，避免工具重复；不要改全局现有 `hermes-sim` 插件或旧 gateway。
- `SKILL.md` 写给其他 Agent 的调用规范。不要把现有 `plan_handoff`（只算指纹）与真正的 native `inspect_case` 混为一谈。

## 迁移与本机前提

1. 从 GitLab 克隆或 `pip install` 本项目（脚本/材料资源包已包含在 `src/threebar/assets/3Bar/`，无需外部 `current_scripts` 目录）。
2. 在目标机安装 Python 3.11+、hmbatch/HyperMesh 2020、SimLab 与许可证，从 `config/config.example.toml` **新建本机私有** `config/local.toml`（或者用 `THREEBAR_CONFIG` 指向该文件），填写 `hmbatch_path`、`simlab_path`、`template_path`（Abaqus Explicit 模板）及必要超时。旧硬编码路径不复制为可执行配置。
3. 需要替换资源包时设 `THREEBAR_BUNDLE` 或配置 `scripts_dir`；执行器只复制使用，不修改原包。材料映射、172 份材料卡、三类网格与 Tie 脚本仅是资源；用途由原生模型检查确认。
4. 运行 `python -m threebar.cli check-dependencies` 自检；MCP 方式另需 `pip install .[mcp]`。安装/注册服务或创建 `local.toml` 前应先确定目标运行 profile，避免触及旧环境。

## 0.3.1 修复与诊断

- 执行前重新验证计划字段、参数白名单、组件选择和路径；计划摘要可重算，不代替输入校验或用户授权。参数不能覆盖 hm_path/copy_path/action/update_only 等内部字段。
- 模板必须是明确配置的非空文件；超时必须是正整数，所有配置校验在启动原生进程前完成。
- Ctrl+C、超时、通信异常均尝试清理本次拥有的原生进程树并等待退出。清理未确认则报告 cleanup_required，保留脚本工作区，不自动重试。
- 请求、响应、native.log、stdout.log、outcome.json 持久保留到 diagnostics_dir；默认是系统临时根下 threebar-diagnostics，不自动删除。可在私有 TOML 中指定 diagnostics_dir；相对诊断路径按配置文件目录解析。
- 正常结束后只移除可重建的脚本副本；检查计划的 inspection 或执行结果的 details 包含诊断路径，异常消息也会报告路径。诊断可能包含模型路径和输入参数，按私有数据管理，不提交仓库；磁盘空间和保留期限由运行方管理。

## 验证状态

离线单元与伪 hmbatch 协议测试已覆盖阶段顺序、复制隔离、确认、输入变化、七项检查和 FRONT/BACK 输出判据；**尚未用真实 HM/STEP、许可证和 hmbatch 跑通端到端流程**。计划回执只表明软件链路代码已准备，不能替代实际建模验收。
