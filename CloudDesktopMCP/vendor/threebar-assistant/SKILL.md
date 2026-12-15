---
name: threebar-assistant
description: Build confirmed three-point-bend HM models and FRONT/BACK INP on Windows.
version: 0.3.3
platforms: [windows]
metadata:
  hermes:
    tags: [hypermesh, three-point-bend, abaqus, mcp]
---

# 3Bar Assistant：三杆弯建模与 INP 导出

## 适用范围

在具备 HyperMesh/hmbatch 和 SimLab 的 Windows 执行机上，将用户给定的 STEP/HM 模型建成三杆弯 HM 副本，并导出 Abaqus Explicit FRONT/BACK INP。Agent 可以经本项目的标准 MCP、独立 CLI 或可选 Hermes 原生插件调用**相同的 Python 工作流**；当前尚未在任何 Hermes profile 中安装/启用。输入文件、组件名、输出目录均针对**实际执行机的文件系统**，不能把其他 harness 的本地路径直接照搬。

涉及：确认参与组件、金属与塑胶中框 → 网格划分（复杂四面体/FPC/包络六面，由原向导决定）→ 材料、属性、单元类型 → Tie/COHESIVE/通用接触 → 三杆/支撑/加载与 FRONT/BACK 工况 → 七项检查 → 保存 HM → 导出双 INP。**不提交 Abaqus/Slurm 计算**，不把“已导出”说成“已求解”。

## 必备条件

- 从 `config/config.example.toml` 创建执行机私有 `config/local.toml`（或 `THREEBAR_CONFIG` 指向它）；配置 HyperMesh 的 hmbatch、SimLab 启动器和 Abaqus Explicit 模板。安装 Python 3.11+，MCP 方式另需 `mcp` 依赖；许可证、目标材料卡和目标机软件功能均应核对。资源包随仓库分发（`src/threebar/assets/3Bar/`），需要外部资源时设 `THREEBAR_BUNDLE` 或配置 `scripts_dir`。
- 每次请求需要实际存在、非空的 `.hm/.step/.stp`、拟作为金属/塑胶中框的准确名称，以及一个**尚不存在的**目标输出目录。`prepare_case` 只校验文件和参数，不证明组件名正确。
- 网格/材料/连接/工况会修改副本，可能耗时并占用许可证。不要对生产模型做首次端到端试验。

## INP参数验收（0.3.3）

parameters.mass_scaling_frequency为正整数，默认1；mass_scale是DT时间增量，不能当质量倍数。真实输出与计划参数/方向/采样匹配后才接受，文件名（例如7mm）不能代替实际BOUNDARY。

返回inp_validation及solver_ready=false；case_parameters_only检查不等于完整模型/材料/接触或求解有效。复杂多部件/多金属/多接触图按明确范围检查，不能为了旧接口自动合并/删附件。未支持的作用域/依赖明确停止，旧计划重新准备确认。

## 调用顺序（不可跳步）

1. 调 `prepare_case(input_path, metal_component, plastic_component, output_dir, parameters?, participate?, exclude?, rename_plastic_to?)` 获取带 SHA-256 的计划（不运行 hmbatch）。展示用户指定路径、参与/排除集合与案例参数；若缺失或不确定，询问。
2. 调 `inspect_case(plan)`：HM 由 hmbatch 读取真实组件；STEP 只导入新 HM，返回候选（首次导入 **merge=false**）。不从关键字直接确定材料类别；`inspect_case` 可能在新输出目录写入 `unmerged.hm`，运行前告知用户。若未找到指定名称，停止并让用户修正后重建计划。
3. STEP 路径：展示 `inspection.components` 完整源组件清单及 `metal_candidates`/`plastic_candidates`/`other_candidates` 三组提示，取得用户对本次**具体金属/塑胶归类**的确认后，使用 `classify_step(plan, metal_components, plastic_components, confirmed=true)`。候选类别不限制人工选择，但所选名称必须真实存在于完整清单，两组须非空、不重复、不重叠。旧检查计划若缺少完整清单、实际实体数或合并验收信息，使用新的输出目录重新准备和检查。该操作重新导入并合并到 `classified.hm`；拒绝目标名碰撞和移动失败，核验数量及重载后的精确实体 ID，再返回新的计划。HM 输入不走此步。
4. 对新的 `ready_to_confirm` 计划，展示**完整**输入/输出、组件、网格/材料/连接/工况及双 INP 写入范围，等待用户在检查结果之后确认。随后才调 `execute_case(plan, confirmed=true)`；不代用户批准，不传旧计划，不调用原始 `3bar_batch.tcl` 绕过阶段门控。执行器自动在独立输出目录复制模型并逐步调用原脚本；旧 `build_case` 本身会执行网格、材料和连接，不能用它“只建工况”。
5. 仅当返回 `status=passed`、`check_passed=true`、HM 非空且双方向 `inp_files` 齐全时汇报完成。状态为 `failed`、超时或返回部分 INP 时列出实际已产生项和问题，不自动再次执行以免重复覆盖；导出不是求解提交。**真实 HM/STEP 端到端测试仍未完成**，任何离线通过都不等于生产可用。

MCP 工具名：`prepare_case`、`inspect_case`、`classify_step`、`execute_case`（另有 `describe_flow`、`check_dependencies`、`plan_handoff` 兼容旧规划接口）；CLI `python -m threebar.cli --help`。可选 Hermes 原生插件的同名功能带 `threebar_` 前缀；在同一 profile 选择 MCP 或插件其中之一。完整 CLI 实例、资源布局与迁移要求见 `README.md`。

## 安全边界

0.3.1 在调用前重新校验计划结构和参数，不能将摘要当授权签名或注入内部动作/路径。模板为非空文件，超时为正整数。Ctrl+C/超时/通信错误都尝试清理并确认退出；若 cleanup_required，先人工核查进程和模型，不自动重试。诊断目录持久保留请求、响应和日志，按私有模型数据管理；路径见 inspection/details 或异常消息。

原项目和归档 Tcl、旧 Hermes 插件/Gateway/config.yaml 不随本包修改；任务期间从归档复制一次性私有脚本目录并只在该目录生成 `hypermesh.ini`。源模型不覆盖，新目录专用；输入变化、组件归属不明、七项检查未通过或缺少 FRONT/BACK INP 则不能报成功。输出文件不是几何质量、材料真实性或可求解性的充分证明，仍需真实模型和工程验收。
