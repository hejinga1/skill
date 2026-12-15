# 安全边界

## 身份与凭据

- 执行身份来自 OS principal 或可信认证适配器，不来自 user_id/account/password 等请求字段；`account` 仅作为连接目标，owner 始终取自 Context。
- SSH凭据保持在操作方安全存储/SSH配置中。核心不读取私钥内容，不把密钥/密码复制到新仓库，不实现聊天/工具参数/配置文件中的密码注册。
- 本地引导只收集登录地址、账号、本地工作区。需要安装公钥时，`hpcbridge onboard --setup-key` 调用用户系统自带的 `ssh-copy-id`，密码由该程序在用户自己的终端读取；HPCBridge 进程、Agent、MCP、日志和状态库都不接触密码。
- 首次Portal注册仅提示官方地址；不自动注册账号、不自动安装软件或申请许可证。
- StrictHostKeyChecking=yes、BatchMode=yes、ForwardAgent=no，未知主机不自动接受；主机指纹由用户向运营方核对后自行信任。
- onboarding_status/verify_connection 会显示调用者自己的登录地址、账号、工作区以便确认；这些不是凭据。工具仍对密码/密钥模式脱敏，但脱敏不是万能秘密识别；不得提交含凭据的脚本/文件，也不要开启完整请求日志。

## 文件与权限

输入必须来自operator指定的caller-owned workspace，不能覆盖服务state/config或越界symlink。已知私钥/凭据文件拒绝。共享平台需可靠附件/工作区归属映射，不能把JSON中一个路径视为授权。

状态和配置保持私有。Unix state目录需0700；Windows运行方必须设置只允许相应用户/服务账号访问的NTFS ACL。默认state目录不可写时，在私有配置 `[storage] state_directory`、`HPCBRIDGE_STATE` 或 `hpcbridge onboard --state-dir` 指定可写且私有路径；工具返回 `PRIVATE_STATE_REQUIRED` 而不是静默改位置。密钥不在state，但state包含用户名引用、模型元数据和批准快照，仍然敏感。不要上传state/config/日志或保留任意明文凭据。

用户路径可能被聊天/JSON 把 `\t` 等转义成控制字符；工具会还原并在响应中返回实际绝对路径。不得用原始用户字符串去访问文件。SSH密钥位置只通过 `verify_connection` 的 `checks.credentials.existing` 暴露路径，核心不读取私钥内容。

单作业状态检查真实owner；共享模式还要求本人账本记录或trusted external-job grant。取消/删除不能当作文件清理。读取和下载只允许作业目录内相对文件，检查最终文件UID/路径边界；不自动读取绝对自定义结果目录。

## 提交与脚本

普通Slurm作业，拒绝数组/异构/跨集群header以及 `--wrap`（避免绕过脚本审阅和嵌套提交检查）。检测到直接sudo/su/嵌套sbatch会拒绝。静态检查并不证明任意脚本安全，用户代码仍需明确审阅、集群权限和必要的沙箱/资源策略。不存在一个公开任意SSH命令工具。

求解器入口必须是绝对路径；裸命令被拒绝，避免登录 shell 能解析而 Slurm 批处理找不到。`check_environment` 的登录检查不是批处理证明；环境证明绑定绝对路径和连接，并要求远端 `python3`（日志/结果校验依赖）。冻结脚本会在 `#SBATCH` 之后注入受管 PATH，脚本仍须引用绝对路径。module 初始化、运行时库和 license 仍不被证明。

Abaqus 模板会设置 `LM_LICENSE_FILE` 并生成 `abaqus_v6.env`/`mp_host_list`，但不会默认设置 `NOLICENSECHECK`；该选项只有站点明确允许时才能通过配置启用，并在预检中警告。许可证容量和合规性由 HPC 管理员/站点负责，调度回执不是许可证证明。

票据绑定内容但不替代人类确认。模型/输入/脚本/配置/软件变更要新预检和确认。未知提交不盲目重提；远端flock、提交标记和原子回执是防重复基础，不宣称分布式网络绝对exactly-once。

## 结果和通知

Slurm终态与求解器结果分开；literal marker、退出码和所属日志只能支持对应判据，不能证明物理模型正确。无判据时unknown。默认不发外部消息；trusted sink验证接收者与投递回执，稳定event_id+outbox用于重试去重，但消息平台本身的去重窗口仍有边界。

## 当前限制

个人部署已完成离线验证和 EHPC 站点真实 SSH/Slurm 提交冒烟验证；共享模式只提供明确的可信host接口，未替飞书/Multica实现其真实认证协议。实际SSH config、Slurm版本、Linux工具、文件系统hardlink/flock、模块/许可证与求解结果仍须在目标站点和授权测试账户上核验。
