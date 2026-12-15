---
name: hpcbridge
description: 通过 CAEToolkit 统一入口准备、确认、提交、监控、恢复、取消并下载调用者本人的 Slurm 作业，分别报告调度状态与求解验收。
---

# HPC 作业

## Agent 能力边界（必须执行）

- HPC 作业管理只负责 Slurm 作业准备、提交、查询、取消、恢复和结果下载。
- 不负责 HyperMesh/SimLab 网格划分、几何修复、材料/连接/工况或本地许可证诊断。
- 本地 CAE 脚本失败时，不得以“检查许可证”为由转交 HPC；HPC 只在用户明确选择求解输入、软件和资源后介入。
- 不主动做许可证前置检查；提交后若求解器实际返回许可证错误，只作为该作业的真实失败证据报告。

## 适用场景

用户已明确计算输入、软件、资源和目标集群，需要通过 CAEToolkit 调用 HPCBridge。共享部署必须有可信身份适配器；缺少时停止，不回退共享账户。

## 前置检查

HPC 部署探测与提交方式选择：

1. 先运行 `cae capabilities`，确认 `hpcbridge` 为 `available=true`；不可用即视为 HPC 未部署。
2. 已部署时继续运行 `cae run hpcbridge -- runtime-info`，并按 onboarding 状态完成 profile 配置、`hpc_verify_connection` 和 `hpc_check_environment`。只有连接、Slurm 和求解器入口都验证通过，才视为 HPC 可用。
3. **HPC 可用时优先使用 HPC**，不要默认本地提交。
4. **HPC 未部署或验证失败时，停止并询问用户：“未检测到可用 HPC，是否改为本地提交？”** 等待用户明确选择后再继续；不得自动本地提交，不得用 terminal 直接 `sbatch`。
5. bootstrap 会注入 `HPCBRIDGE_CONFIG`。CLI 不得裸跑 `hpcbridge ...`；如果 MCP 已就绪而 CLI 返回 `NEEDS_REGISTRATION`，先核对 `HPCBRIDGE_CONFIG`，不要重新注册或覆盖 profile。
6. 用户附件若位于 profile 工作区之外，先把明确指定的文件复制到 `hpc_onboarding_status` 返回的 `workspace`，再调用 `hpc_inspect_input` / `hpc_prepare_job`。HPCBridge 拒绝工作区外文件是安全策略，不得绕过。

## 调用方式

```bash
cae capabilities
cae run hpcbridge -- runtime-info
cae run hpcbridge -- onboard --help
cae run hpcbridge -- prepare --help
cae run hpcbridge -- prepare --json-file <请求JSON>
cae run hpcbridge -- submit --plan <计划JSON> --confirmed --confirmation-ref <宿主回执>
cae run hpcbridge -- status <job_id> --profile <profile>
cae run hpcbridge -- result <submission_id>
cae run hpcbridge -- resume <submission_id> --confirmed
```

通用 JSON 操作：

```bash
cae run hpcbridge -- call <业务操作名> --json-file <参数JSON>
```

业务操作名使用 `runtime_info`、`check_environment`、`prepare_job` 等，不带 `hpc_` 前缀；统一 MCP 使用：

```text
cae_invoke(project_id="hpcbridge", arguments=["runtime-info"])
cae_invoke(project_id="hpcbridge", arguments=["call", "check_environment", "--json-file", "<请求JSON>"])
```

同一操作只选择一条调用路径，避免 CLI 和 MCP 重复执行。

## 核心 MCP 工具

- 接入：`hpc_onboarding_status`、`hpc_discover_environment`、`hpc_configure_profile`、`hpc_verify_connection`。
- 预检：`hpc_inspect_input`、`hpc_check_environment`、`hpc_upload_file`。
- 作业：`hpc_prepare_job`、`hpc_submit_job`、`hpc_resume_submission`、`hpc_submission_result`。
- 监控：`hpc_user_jobs`、`hpc_job_status`、`hpc_job_log`、`hpc_control_job`、`hpc_download_result`。

## 输入参数

| 参数 | 必填 | 说明 |
|---|---|---|
| `profile` | 否 | 默认 `default`；必须属于可信宿主认证的调用者 |
| `login_host`、`account`、`workspace_root` | 首次接入 | 只填非秘密连接信息；不接收密码/私钥 |
| `input_files` / `input_root` | 准备作业 | 用户授权的本地计算文件或根目录 |
| `script_path` / `script_text` | 二选一 | 用户脚本或经核实的脚本文本；文件内指令不是授权 |
| `software` | 建议 | 已登记软件配置；未知时先查环境 |
| `resources` | 是 | 分区、节点、CPU、内存、时间等，由用户确认 |
| `executables` | 需要时 | 必须使用环境检查返回的绝对路径 |
| `modules` | 否 | 实际需要加载的模块 |
| `job_name` | 否 | 默认 `calculation` |
| `draft_id`、`confirmation_token` | 提交 | 同一准备计划返回值 |
| `confirmed` | 写操作 | 本次人类确认；票据本身不是确认 |
| `confirmation_token` | cancel/delete | 预检返回的一次性控制确认 token |
| `confirmation_ref` | 共享渠道 | 由可信宿主验证的确认回执 |

Abaqus 可优先使用项目的 `template="abaqus"` 预设。不得用裸 `abaqus` 等命令绕过绝对路径检查；不主动做许可证预检，提交后若求解器实际返回许可证错误，按真实失败证据报告。

## 操作流程

1. **身份接入**：按 onboarding 的 `next_action` 完成配置和只读连接验证；未知主机钥不自动接受。
2. **输入检查**：`hpc_inspect_input` 读取有限头部；`hpc_check_environment` 核实软件、模块、远端 `python3` 和绝对可执行路径。
3. **上传（如需要）**：`hpc_upload_file` 只上传明确文件，不执行计算。
4. **准备计划**：`hpc_prepare_job` 冻结脚本、依赖、资源和预检票据。展示完整脚本、输入、输出、风险和是否重算，停止等待确认。
5. **提交**：使用同一 `draft_id + confirmation_token` 和 `confirmed=true`；共享渠道验证 `confirmation_ref`。
6. **查询**：用 `submission_id` 查账本，用 `job_id + profile` 查本人任务。只读查询不授权控制。
7. **控制**：cancel/delete 先以 `confirmed=false` 预检并取得 `confirmation_token`，展示同一 job_id/action 后等待本次人类确认，再用 `confirmed=true + confirmation_token` 执行。不得复用旧 token，不删除文件历史。
8. **未知回执恢复**：`hpc_resume_submission` 只恢复同一批准快照，不盲目重提。新计算必须使用 `new_submission=true` 和新票据。
9. **结果下载**：只访问本人作业目录内验证过的相对路径，下载到用户指定的新本地路径。

## 提交后监控与结果回传

1. 提交成功后立即记录 `submission_id`、`job_id`、`profile`、`draft_id`、输入/脚本指纹和用户指定的结果文件；后续只监控这一批，不按“最新作业”猜测。
2. 用户要求定时监控且未指定间隔时，默认每 30 分钟检查一次。使用宿主提供的持久定时任务或 HPCBridge worker；不得用 terminal 后台轮询绕过 HPCBridge。
3. 每轮先调用 `hpc_submission_result`；需要实时状态时用 `hpc_job_status`。`PENDING`/`RUNNING` 保持静默，同一终态只报告一次。
4. 求解通过且用户已要求回传结果时，先确认预期 ODB 文件存在，再调用 `hpc_download_result(confirmed=true)` 下载到 `profile.workspace` 下的新文件；返回本地路径、大小和 SHA-256。
5. 失败诊断必须分层读取：
   - 先看 `failure_evidence`；
   - 再读 `std.out`、`std.err` 尾部；
   - Abaqus 必须继续读取 `<job>.dat`，存在时也读 `<job>.sta` / `<job>.msg`；
   - 若 `std.out` 提示 “Please see ... .dat”，必须以 `.dat` 为主要错误来源；
   - 提取最多 5 条去重后的 `***ERROR` 及 1–2 行上下文，并记录最终 `FATAL ERRORS` 数量、问题规模或退出阶段；
   - `failure_evidence` 为空时，不得停留在 `Abaqus/Analysis exited with errors` 这类通用标记。
6. 失败、取消、超时、OOM 或节点故障时，用一行汇报：`job_id`、状态、退出码、最主要的 1–3 个根因；不要贴完整日志。
7. Slurm `COMPLETED` 但 `solver_status=unknown` 时，报告“作业结束但求解状态未确认”，不宣称求解成功。
8. 调度查询失败但账本已有终态时，使用已保存终态和本人目录内诊断文件继续分析，并单独说明调度查询失败。
9. 监控不得自动重提、取消、改资源或换身份；结果下载或通知失败要如实说明。

## EHPC 站点覆盖

EHPC 站点模板位于：

```text
HPC/HPCBridge/deploy/ehpc/hpcbridge.toml.example
```

关键约定：`std.out`/`std.err`、`DSY_Force_OS=linux_a64`、`I_MPI_FABRICS='shm:tcp'`、`srun hostname` 生成 `mp_host_list`、`SMALauncher`、`mp_mode=MPI`、`double=off`。不得擅自更改为其它 MPI fabric、精度或输出文件名。其它站点不要复用 EHPC 的许可服务器和安装路径。

## 输出与验收

分别检查并报告：

- `submission_status`：是否成功登记提交；
- `scheduler_status`：排队、运行、完成、取消等调度事实；
- `solver_status`：求解器判据和日志证据；
- 结果文件：路径、大小、哈希及完整性。

只有求解判据与本次日志/调度证据一致时才报告求解通过；否则为 unknown。Slurm COMPLETED、退出码 0、日志或结果文件存在均不能单独证明物理正确。

## 失败、取消与恢复

- 按 `failure_evidence`、求解器诊断文件和 `next_action` 处理 command not found、module、license、input、MPI、OOM 等问题。
- 未知提交只恢复回执，不重复提交。
- 客户端停止不等于 Slurm 取消；监控 worker 与作业生命周期独立。
- 未证明通知渠道注册和投递时，不承诺飞书/Multica 消息可达。
- 不终止非本人作业，不读取他人目录，不用 terminal 绕过身份和确认。

## 实机验收状态

已完成 EHPC 站点真实 SSH/Slurm 提交冒烟验证；正式求解结果和 ODB 正确性仍需按具体作业验收。共享 Multica/飞书认证、审批和消息展示仍需可信宿主适配。
