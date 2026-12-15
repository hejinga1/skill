# API / CLI / MCP 接入

所有工具来自 contracts.py；标准信封包含 schema_version、tool_version、operation、success、status、data、warnings、error、next_action。success 不是计算成功。身份/凭据/原生transport由可信执行宿主设置，不是模型参数。

## 部署

- 个人模式：私有 config.toml 或本地状态数据库 + 本地 OS principal；可用 login_host/account 直接连接，也兼容旧 ssh_alias。普通用户不需要理解 SSH 别名。不能把个人 stdio 服务直接当作已认证的多用户 HTTP 服务。
- 共享模式：mode=shared，可信宿主提供 Context、transport_factory、approval_verifier；外部作业另需 job_authorizer；首次接入还需 profile_store 与可选 discovery_provider。缺适配器拒绝，不回退共享账户。
- 本地引导：`hpcbridge onboard` 只收集登录地址/账号/本地工作区；密码由系统 `ssh-copy-id` 在用户自己的终端读取，HPCBridge 不接收、不保存密码。共享模式不提供本地 password 输入。默认 state 目录不可写时用 `--state-dir` 或 `HPCBRIDGE_STATE` 指定可写私有目录。
- 本项目只实现 stdio，不提供未认证 HTTP endpoint。

```python
from hpcbridge.api import API
api = API('/private/hpcbridge.toml')
result = api.call('hpc_runtime_info', {})
```

工具：runtime_info、onboarding_status、discover_environment、configure_profile、verify_connection、list_software、inspect_input、check_environment、upload_file、prepare_job、submit_job、resume_submission、submission_result、list_jobs（本服务账本）、user_jobs（个人实际队列/失败历史）、job_status、control_job、job_log、download_result、monitor_status、notification_status，均带 hpc_ 前缀。

## 首次接入状态机

`onboarding_status` 每次从持久化事实重算阶段：needs_registration → needs_input（login_host/account/workspace_root）→ configured → verified → ready。`configure_profile` 只接受非敏感字段并落库（本地 SQLite 或宿主 profile_store），从不接受 password/private_key/token；路径中的 `\t`/`\n` 等转义损伤会还原为反斜杠，响应返回实际绝对路径 `workspace`/`workspace_posix`。`discover_environment` 对 SSH 候选、分区、module、求解器逐项返回 available/reason，结果可为空，不阻断后续手动填写。`verify_connection` 只读校验主机信任、whoami 与远程工作区，成功后记录校验绑定；本地传输返回 `checks.credentials.existing`（实际存在的 SSH 密钥路径，仅路径不读内容）。共享模式缺少适配器时返回 identity_provider_required。

接入成功后 `next_action.type=prepare_job`，列出需要的信息：工作区内的求解器输入文件、software 或 script_text、executables/modules、resources。输入路径同样经过转义还原；输出日志/下载返回相对路径和本地绝对路径，不把远程绝对目录或密钥路径当作可访问结果。

CLI `hpcbridge --config <私有配置> call <工具名> --json-file <参数JSON>` 覆盖全部接口；`tools` 返回发现数据。MCP 命令为包环境 Python `-m hpcbridge.mcp_server --config <私有配置> --transport stdio`。

## 软件与生成草稿

已配置软件使用 executable/arguments/modules/parameters/foreground/完成标志。`executable` 必须是 POSIX 绝对路径；参数先类型校验，再逐项 shell quote，资源CPU默认1而不是固定64。多节点必须显式声明并核实MPI映射。

未配置软件不等于不支持：调用方 Agent 可以根据计算文件生成 script_text，提供显式绝对 executables/modules 和输入清单，使用同一环境检查/冻结/确认通道。`hpc_check_environment` 会把裸名解析成 `resolved_paths`；`prepare_job` 拒绝裸命令，并在冻结脚本的 `#SBATCH` 之后注入受管 PATH。脚本文本必须引用声明的绝对路径，否则 `SCRIPT_EXECUTABLE_MISMATCH`。没有可信软件完成判据时求解状态仍为 unknown。识别不是授权，也不是程序已安装的证明。

失败作业的 `submission_result`/`job_log` 返回有界 `failure_evidence` 和 `next_action`（command not found、module、license、input、MPI、OOM、permission），不自动重提。

Abaqus 预设 `template = "abaqus"` 复现已核验的 SMALauncher 方式：生成 `abaqus_v6.env`（含 `mp_host_list`）、`LM_LICENSE_FILE`、`ulimit`，命令带 `cpus/mp_mode=MPI/job/scratch/int`；使用 `set -eo pipefail` 和 `${LD_LIBRARY_PATH:-}`，避免 `set -u` 未定义变量。`nolicensecheck` 默认关闭，只有站点允许时显式启用；预检会对 license 容量未验证发出警告，调度接受不等于 license 可用。

prepare_job 单例字段或 cases 列表二选一，一批1..32普通作业。用户脚本的资源来自 #SBATCH，不混入模板资源覆盖。不自动搜依赖、扫描目录或解压。

## 确认与恢复

确认前冻结实际文本/文件/模块/资源与软件定义；身份、连接和代码也被绑定。未使用票据15分钟有效、数据库仅存摘要；已使用票据只恢复原批次。相同内容默认不重算，new_submission=true 用新预检票据创建新周期。

人类确认不由一个bool自动证明；个人Agent必须在预检后等待用户，共享模式必须由trusted approval_verifier验证本次人类来源。日志证据不能当授权。cancel/delete 必须先以 confirmed=false 取得 confirmation_token，等待本次人类确认后，用 confirmed=true + 同一 confirmation_token 执行；token 绑定账户、会话、连接、job_id 和 action，15 分钟有效且只能使用一次。

未知提交只有合法回执才恢复ID；没有回执不能证明未提交。已取得ID不重复上传/提交。原输入删除后仍用批准快照；快照篡改/连接或软件变化不会自动重新授权。

## 通知适配

默认本地 outbox 与外部发送分离。ChannelAdapter 定义认证、传输、确认和外部作业授权接口。FeishuSink 由trusted credential_provider/recipient_resolver提供凭据和目标，模型不能自报接收者或选择另一用户凭据。Multica 的实际协议由接入方实现，不猜API地址或签名。

监控CLI的start/stop只控制本地监控进程，不控制Slurm任务。共享环境通过可信宿主运行 poll_once(api)/dispatch_outbox(api, sink)，禁止用本地默认context替代请求用户。
