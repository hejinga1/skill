---
name: hpcbridge
description: 通过 CAEToolkit 统一入口准备、确认、提交、监控、恢复、取消并下载调用者本人的 Slurm 作业，分别报告调度状态与求解验收。
---

# HPC 作业

## Agent 能力边界（必须执行）

- HPC 作业管理只负责 Slurm 作业准备、提交、查询、取消、恢复和结果下载。
- 不负责 HyperMesh/SimLab 网格划分、几何修复、材料/连接/工况或本地许可证诊断。
- 本地 CAE 脚本失败时，不得以“检查许可证”为由转交 HPC；HPC 只在用户明确选择求解输入、软件和资源后介入。
- 不主动做许可证前置检查；提交后若求解器实际返回许可证错误，按真实失败证据报告。

## 适用场景

用户需要首次接入 HPC，或已明确计算输入、软件、资源和目标集群，需要通过 CAEToolkit/直接 HPCBridge MCP 管理作业。共享部署必须有可信身份适配器；缺少时停止，不回退共享账户。

## 前置检查

HPC 部署探测与提交方式选择：

1. **优先调用直接 HPCBridge MCP**：先 `hpc_onboarding_status`，再按任务调用 `hpc_submission_result`、`hpc_user_jobs`、`hpc_job_status` 等。只有直接 MCP 不可用时才使用 `cae_invoke` 或 CLI；`cae-toolkit` 包装层超时不代表 HPCBridge 未配置。直接 MCP 缺失时，可先运行 `cae capabilities`，确认 `hpcbridge` 为 `available=true`；不可用即视为 HPC 未部署。
2. 已部署不等于已就绪：profile 不存在、`hpc_verify_connection` 未通过或 `hpc_check_environment` 未确认 Slurm 与求解器入口时，进入下方首次接入流程。已有 `verified` profile 时不要重复引导。
3. **HPC 可用时优先使用 HPC**，不要默认本地提交。
4. **HPC 未部署或验证失败时，停止并询问用户：“未检测到可用 HPC，是否改为本地提交？”** 等待用户明确选择后再继续；不得自动本地提交，不得用 terminal 直接 `sbatch`。
5. bootstrap / `switch-here` 会将 `HPCBRIDGE_CONFIG` 写入 MCP 环境及本机 `current\config\machine_env.json`。CLI 不得裸跑脱离配置的 `hpcbridge ...`；如果 MCP 已就绪而 CLI 返回 `NEEDS_REGISTRATION`，先核对 `HPCBRIDGE_CONFIG` 并优先使用 `cae-toolkit` MCP 或 `%LOCALAPPDATA%\CAEToolkit\current\venv\Scripts\python.exe -I -m cae_toolkit.cli run hpcbridge -- ...`，不要重新注册或覆盖 profile。
6. **查询、提交、恢复、取消、日志/下载和监控必须复用同一个 `HPCBRIDGE_CONFIG` 与 `profile`**，不得因为换了会话、工具或时间而裸跑。配置路径由当前执行机的 MCP 环境或 `current\config\machine_env.json` 提供，不硬编码旧开发机路径（如 `D:/hermes-desktop/...`）。
7. 已有 `submission_id`/`job_id` 时优先查账本和同一 profile 的作业状态，不重新引导接入；只有确实没有 profile 时才按 onboarding 的 `next_action` 处理。
8. 用户附件若位于 profile 工作区之外，先把明确指定的文件复制到 `hpc_onboarding_status` 返回的 `workspace`，再调用 `hpc_inspect_input` / `hpc_prepare_job`。HPCBridge 拒绝工作区外文件是安全策略，不得绕过。

## 首次接入：一次一项引导用户完成

**触发条件**：`hpc_onboarding_status` 返回 `needs_registration`、`needs_input`，或用户明确要求重新接入。已有 `verified` profile 时跳过本节；已有 `submission_id`/`job_id` 时不得重新接入。

**交互规则**：
- 通过 `clarify` 每轮只问一个字段，附用途、格式和示例；可以说明默认值，但不得替用户猜账号、地址或路径。
- 用户回复后先复述该值并校验格式，再问下一项。全部必填项收齐后才调用 `hpc_configure_profile`，不得声称尚未保存的值已经生效。
- 用户说“不知道/跳过”时，可选字段使用明确默认值；必填字段说明去哪查（官方 Portal、集群通知或管理员），不反复追问已知信息。
- 跨轮会话保留已收集值；新一轮先用 `hpc_onboarding_status` 恢复进度，已保存的字段不重复问。
- 密码、私钥、令牌都不进入聊天或工具参数；不得让用户把密码发来后由 Agent 代填。

### 第 0 步：确认接入前提

调用 `hpc_onboarding_status`，确认当前 `HPCBRIDGE_CONFIG` 和 `profile`。告知用户：需要已在官方 HPC Portal 注册账号，且当前电脑能访问集群登录地址（必要时连接 VPN/内网）。未注册时引导用户联系集群管理员，不自动注册。

### 第 1 步：登录地址

只问：

> 请输入集群登录地址（IP 或域名，不要加 `ssh://`、端口或用户名）。例如 `hpc.example.edu.cn`；如果不确定，请查看集群通知或 Portal。

收到后校验：只能是主机名或 IPv4，不含空格、`@`、`/`、端口和命令字符。发现 `ssh user@host`、`host:22` 或网址时，提取合法主机部分并请用户确认，不静默猜测。

### 第 2 步：集群账号

只问：

> 请输入你的 Linux 集群账号（通常是 Portal 账号的小写形式，例如 `zhangsan`）。这不是 Windows 用户名，也不是邮箱。

校验：小写字母或下划线开头，后续仅小写字母、数字、下划线、连字符；拒绝 `root`、邮箱和密码。

### 第 3 步：SSH 端口

只问：

> 请输入 SSH 端口；不知道可回复“默认”，将使用 22。

校验整数 `1..65535`。用户回复“默认”时使用 `22`。

### 第 4 步：本地计算文件目录

只问：

> 请输入一个已存在的本地文件夹，用于存放要上传的计算文件，例如 `D:/work/hpc-jobs`。请使用正斜杠；稍后可以先把 INP 文件复制到这里。

调用 `terminal` 用 `test -d "<路径>"` 检查目录存在且可写；不存在时请用户创建或提供另一个目录。该目录不能包含 HPCBridge 的 state 或私有配置。

### 第 5 步：远程工作目录

只问：

> 集群上用于存放作业的目录是什么？不知道可回复“默认”，将使用当前账号下的 `~/workshop`。

只接受绝对 POSIX 路径或 `~/...`；不要求用户现在创建，`hpc_verify_connection` 会报告远端目录状态。

### 第 6 步：跳板机（可选）

只问：

> 是否经过跳板机？没有可回复“没有”；有请输入 `主机名` 或 `用户名@主机名`，不要输入命令或密码。

拒绝带端口、空格、Shell 命令的 ProxyJump 值。

### 第 7 步：保存非敏感档案

汇总登录地址、账号、端口、本地目录、远程目录和跳板机，请用户确认“保存”后调用：

```text
hpc_configure_profile({
  profile: "<profile>",
  login_host: "<登录地址>",
  account: "<集群账号>",
  port: <端口>,
  workspace_root: "<本地目录>",
  remote_workshop: "<远程目录>",
  proxy_jump: "<跳板机或空字符串>"
})
```

成功标准：返回 `stage=configured`、实际 `workspace_posix` 与用户提供目录一致。失败时按错误修正对应字段，不覆盖其他 profile。

### 第 8 步：在本机终端建立 SSH 免密

不要让用户在聊天里输入密码。先请用户在自己的 PowerShell/终端执行：

```powershell
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -p <端口> <账号>@<登录地址> whoami
```

- 返回账号且与第 2 步一致：进入第 9 步。
- `Host key verification failed`：向集群管理员核对指纹后，由用户在自己的终端用官方指引信任主机；不得关闭主机钥检查或自动接受。
- `Permission denied (publickey)`：请用户在本机生成密钥（已有密钥则跳过）：
  ```powershell
  ssh-keygen -t ed25519 -C "<账号>@<登录地址>"
  ```
  按提示选择保存位置，不覆盖已有密钥；随后在**用户自己的终端**执行 `Get-Content "$HOME/.ssh/id_ed25519.pub"`，把公钥添加到官方 Portal/管理员指定的位置。公钥可以提交，私钥绝不上传、不发送。
- 没有 Portal 公钥入口时，可由用户在自己的终端运行 `ssh-copy-id -i <公钥路径> -p <端口> <账号>@<登录地址>`；密码只输入给该程序。Windows 缺少 `ssh-copy-id` 时使用 Git Bash/WSL 或 Portal，不伪造命令。
- 连接超时：请用户检查 VPN/内网、登录地址、端口和跳板机；不要改账号或重装软件。

用户回复“已配置公钥”后，再执行同一条 `ssh ... whoami`。只有实际返回正确账号才进入下一步；用户口头说“好了”不算验证通过。

### 第 9 步：验证连接与集群环境

依次调用：
1. `hpc_verify_connection`：核对主机信任、`whoami` 账号、HOME 和远程工作区；失败按返回的 `next_action` 处理。
2. `hpc_discover_environment`：尽力探测分区、module 和求解器；结果为空不是错误，改为请用户提供管理员确认的信息。
3. `hpc_check_environment`：核实实际求解器绝对路径、Slurm 命令和远端 `python3`。未知软件入口时先询问用户或管理员，不猜安装路径，也不自动安装软件。

成功标准：profile `verified`、连接验证通过、环境检查成功。然后告知用户“接入完成，后续查询、提交和监控都会使用这份配置”，列出实际使用的非敏感配置和 `workspace_posix`。接入完成不代表许可证充足或模型可求解；提交仍需单独预检和本次确认。

## 调用优先级与超时兜底

1. 每次调用前确认 `HPCBRIDGE_CONFIG` 与 `profile`（以当前执行机 MCP 环境或 `current\config\machine_env.json` 中已验证配置为准，默认 `profile=default`，不能硬编码或猜路径）。
2. **MCP 调用超时**后的只读兜底顺序：
   ```bash
   cae run hpcbridge -- runtime-info
   cae run hpcbridge -- user-jobs --profile <profile>
   cae run hpcbridge -- monitor status
   cae run hpcbridge -- monitor once
   ```
   需要实时单作业状态时使用 `cae run hpcbridge -- status <job_id> --profile <profile>`；需要保持持久监控时使用 `cae run hpcbridge -- monitor start`，查询生命周期使用 `monitor status`，停止使用 `monitor stop`。
3. **禁止因为一次查询失败改用默认配置、其他 profile 或重新注册**。已有 `submission_id`/`job_id` 时必须沿用原值；没有作业 ID 时才查询同一 profile 的队列。
4. 只读查询不得隐式转换成提交、恢复、取消或删除。`cae_invoke` 与 CLI 只选一条路径；包装层失败后不得重复执行同一次写操作。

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
cae run hpcbridge -- monitor status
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

同一操作只选择一条调用路径，避免 CLI 和 MCP 重复执行。首次接入优先使用直接 MCP 的 `hpc_configure_profile` / `hpc_verify_connection`，不要让用户手写 TOML；`onboard --setup-key` 仅作为用户本地终端的可选兜底，密码由系统 `ssh-copy-id` 在用户终端读取，不经过 Agent。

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
| `port` | 否 | SSH 端口，默认 22 |
| `remote_workshop` | 否 | 远程工作目录，默认 `~/workshop` |
| `proxy_jump` | 否 | 可选跳板机，主机名或 `用户名@主机名` |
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

1. **身份接入**：按上方首次接入步骤逐项收集、验证并保存；已有 verified profile 直接复用。未知主机钥不自动接受。
2. **输入检查**：`hpc_inspect_input` 读取有限头部；`hpc_check_environment` 核实软件、模块、远端 `python3` 和绝对可执行路径。
3. **上传（如需要）**：`hpc_upload_file` 只上传明确文件，不执行计算。
4. **准备计划**：`hpc_prepare_job` 冻结脚本、依赖、资源和预检票据。展示完整脚本、输入、输出、风险和是否重算，停止等待确认。
5. **提交**：使用同一 `draft_id + confirmation_token` 和 `confirmed=true`；共享渠道验证 `confirmation_ref`。
6. **查询**：用 `submission_id` 查账本，用 `job_id + profile` 查本人任务。只读查询不授权控制。
7. **控制**：cancel/delete 先以 `confirmed=false` 预检并取得 `confirmation_token`，展示同一 job_id/action 后等待本次人工确认，再用 `confirmed=true + confirmation_token` 执行。不得复用旧 token，不删除文件历史。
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

关键约定：`std.out`/`std.err`、`DSY_Force_OS=linux_a64`、`I_MPI_FABRICS='shm:tcp'`、`srun hostname` 生成 `mp_host_list`、`SMALauncher`、`mp_mode=MPI`、`double=off`。三杆弯等 Abaqus 显式求解任务在工单未另行指定墙时时默认 `time="24:00:00"`（严禁自行缩减为 `04:00:00`）。不得擅自更改为其它 MPI fabric、精度或输出文件名。其它站点不要复用 EHPC 的许可服务器和安装路径。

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
