# Changelog

## 0.2.1（求解器绝对路径门禁，未发布）

- Breaking：`software` 预设和 `prepare_job` 的求解器 `executables` 必须是 POSIX 绝对路径；裸命令（如 `abaqus`）返回 `NEEDS_ABSOLUTE_EXECUTABLE`。
- Breaking：`script_text`/`script_path` 必须至少声明一个绝对可执行，且脚本文本必须引用它；否则 `SCRIPT_EXECUTABLE_MISMATCH`。
- `hpc_check_environment` 允许传裸名用于解析，返回 `resolved_paths`，环境证明按绝对路径绑定；登录 shell 证明不再是最终依据。
- 冻结脚本在 `#SBATCH` 之后注入受管 PATH（绝对可执行所在目录），覆盖求解器包装器内部子命令查找。
- 失败作业：`worker` 与 `hpc_job_log` 返回有界的 `failure_evidence`，归类 command not found/module/license/input/MPI/OOM/permission，并给出 `next_action`。
- `policy.redact` 对 `resolved_paths`/`script_text`/`executables` 豁免账号名替换，仍脱敏密码/私钥模式。
- 新增 Abaqus `template = "abaqus"`：按已核验的 SMALauncher 方式生成脚本，动态写 `abaqus_v6.env`（含 `mp_host_list`）、`LM_LICENSE_FILE`、`ulimit`、`cpus/mp_mode=MPI/job/scratch/int`；Abaqus job 名取输入文件 stem。
- Abaqus 模板使用 `set -eo pipefail` 和 `${LD_LIBRARY_PATH:-}`，避免 `set -u` 导致 `LD_LIBRARY_PATH: unbound variable`。
- 可选 `nolicensecheck = true` 仅按站点模板显式启用，并在预检中警告；默认关闭，不把 `NOLICENSECHECK` 当许可证容量修复。
- 预检对 `license_file`/Abaqus 模板增加 license 容量未验证警告（调度接受不等于 license 可用）。
- 旧裸命令配置、旧 draft 与旧环境证明不自动迁移；已提交作业和历史查询不受影响。
- Windows 传输优先使用 System32 OpenSSH，避免 Git/MSYS ssh/scp 与 Windows OpenSSH 的 identity/known_hosts 绑定漂移。
- 草稿准备只保留冻结 snapshot，不再保留双份 packet；自动清理 24 小时前的未提交草稿和已全部取得作业号的巨型快照，并提供 `drafts cleanup` CLI。
- 拒绝 Slurm `--wrap`，防止绕过脚本审阅和嵌套提交限制；cancel/delete 增加一次性预检 token。
- MCP session 按本机 principal + 配置路径稳定生成，重启不再自动失效；环境检查增加远端 `python3` 依赖。
- 一键安装/自安装脚本按安装根目录动态生成 state 路径；wheel/sdist 包含 TeamX Skill、PowerShell/BAT 安装器和 TeamX 加载脚本。
- 新增 HPC 专用 Agent 自主加载入口：只安装 CAEToolkit + HPCBridge，只构建 hpcbridge Skill，支持非交互运行、显式 Python 复用、离线 wheelhouse、TeamX 员工私有绑定；旧直连模式不再自动删除或迁移。
- 已完成 EHPC 站点真实 SSH/Slurm 提交冒烟（作业 11588 进入 RUNNING）；module 初始化、运行时库、license 容量和正式求解结果仍需后续验收。

## 0.2.0（首次接入引导，未发布）

- 新增 onboarding_status、discover_environment、configure_profile、verify_connection 四个工具，Agent 可按 next_action 驱动首次接入。
- 用户只需提供集群登录地址、账号、本地工作区；不再要求理解 ssh_alias。SSH 别名/cert/known_hosts 仍由本机 SSH 负责。
- 本地 SQLite 可按 principal 保存非敏感 profile；旧 TOML `ssh_alias`/`linux_user` 仍兼容。
- 新增 `hpcbridge onboard` 本地引导：密码只由系统 ssh-copy-id 在用户终端读取，不进入工具参数、日志或状态库。
- 探测（SSH 候选/分区/module/求解器）为尽力而为，结果可为空并带 reason；空结果不阻断手动填写。
- 共享模式要求可信 profile_store/discovery/transport 适配器，缺适配器返回 identity_provider_required，不回退共享账户。
- SSH 连接错误细分为主机钥未知、凭据缺失、身份不符、网络失败，并给出可执行 next_action。
- 修复聊天/JSON 转义把 `\t`/`\n` 变成控制字符导致的路径损坏：自动还原为反斜杠，响应统一返回实际绝对路径 `workspace`/`workspace_posix`、`local_path`/`local_path_posix`。
- `verify_connection` 返回 `checks.credentials.existing`（实际存在的 SSH 密钥路径，仅路径，不读私钥内容）。
- 默认 state 目录不可写时返回 `PRIVATE_STATE_REQUIRED` 并提示配置 `[storage] state_directory`，不再报模糊失败；新增 `HPCBRIDGE_STATE` 与 `hpcbridge onboard --state-dir` 便于 DLP/只读 HOME 环境。
- `onboarding_status` 就绪后说明输入文件/软件/命令/资源要求，减少“放什么文件”的歧义。
- `check_environment` 增加 batch-like PATH 检查：仅在 `~/.bashrc`/登录环境存在、Slurm 批处理找不到的命令会返回 `batch_path_missing` 警告；`prepare_job` 同步提示，避免 `abaqus: command not found` 直到作业失败才发现。
- `discover_environment` 的可执行程序候选增加 `batch_available`/`batch_reason`。
- 新增 onboarding 离线测试；真实集群、Portal 注册、ssh-copy-id 交互仍未验收。

## 0.1.1（本地CI/文档修订，未发布）

- 为独立GitLab仓库准备临时环境测试、wheel/sdist构建、资源/文档比对和安装后只读MCP验证。
- CI只保留通过产物，不自动提交、推送、发布或连接真实集群。
- 新增docs/GITLAB.md并纳入安装包文档；原Slurm、身份、确认票据和账本逻辑未修改。
- 新版本仍需实际GitLab流水线和原代码分发授权，不将旧0.1.0包作为当前交付。

## 0.1.0

- 初始独立通用HPC/Slurm接口与离线验收；真实集群与渠道接入未验收。
