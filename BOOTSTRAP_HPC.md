# HPC 专用 Agent 自主加载

本入口只加载 CAEToolkit 统一层和 HPCBridge，不安装其它 CAE 项目，也不导入其它 Skill。

## Agent 收到仓库地址后的标准流程

当用户说“加载这个仓库的 HPC 能力”或“只加载 hpcbridge Skill”时，Agent 应自行完成以下步骤，不得要求用户手工执行命令。

### 1. 克隆仓库

优先克隆用户指定的 Release Tag/Commit；未指定时使用仓库默认分支，并在回执中记录实际提交号。

```powershell
git clone <repo-url> <workspace>\.tools\CAE-Agent-Toolkit
git -C <workspace>\.tools\CAE-Agent-Toolkit checkout <tag-or-commit>
```

### 2. 运行 HPC 专用 bootstrap

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File `
  <repo>\scripts\bootstrap_hpc.ps1 `
  -SourceRoot <repo> `
  -NonInteractive -Yes
```

bootstrap 只安装：

- `cae-agent-toolkit[mcp]`
- `hpcbridge`

并只构建：

- `CAEToolkit/skills/hpcbridge`

Python 环境按以下逻辑自动选择：

1. 默认在按员工与选择隔离的持久 InstallRoot 下创建独立 venv；只有显式 `-ReusePython` 才复用经过持久性检查的 Python。
2. bootstrap 补齐声明的构建依赖；离线时使用 `-Wheelhouse <wheel-dir>`，缺包即停止，不回退网络。
3. 依赖已满足时可使用 `-NoDeps`，但不跳过构建依赖和验证。长路径问题使用 `-BuildRoot` 指定短构建暂存目录，InstallRoot/运行 Python 不得位于 Temp、multica-task-* 等任务目录。

Agent 不应要求用户选择这些参数；自行探测当前环境后传入即可。

### 3. 自动注册 TeamX（可选）

如果当前 Agent 有 TeamX 管理权限，追加：

```powershell
-RegisterTeamX
```

使用员工私有 `cae-toolkit-<配置摘要>` MCP，保留既有服务，不更新共享 MCP。`-ReplaceLegacyDirectHpc` 已退役，传入会停止；旧私有 Skill 冲突应报告并保留，不通过删除或清空绑定迁移。旧 Python 入口现在委托同一通用实现，需要完整仓库，不再维护独立的破坏性注册逻辑。

Agent ID 按以下顺序自动解析：

1. `-AgentId`
2. `MULTICA_AGENT_ID`
3. `TEAMX_AGENT_ID`
4. `CAE_AGENT_ID`
5. `-AgentName` 唯一匹配

如果宿主没有注入身份且 Agent 不知道自己的 ID，Agent 应通过 `multica agent list` 解析自己的唯一名称后传入 `-AgentName`，仍不得要求用户操作。

### 4. 验证

bootstrap 自动验证：

- `cae capabilities` 中 `hpcbridge.available=true`
- 全新 stdio MCP 能初始化、发现工具并转发 HPCBridge 的只读 `--help`
- HPCBridge 配置已生成，state 路径已写入配置
- CAEToolkit MCP 配置包含 `HPCBRIDGE_CONFIG`
- Skill ZIP 只包含 `hpcbridge`

### 5. 汇报

Agent 读取：

```text
<InstallRoot>\bootstrap-receipt.json
```

InstallRoot 以引导输出为准，默认位于 `%LOCALAPPDATA%/CAEToolkit/deployments/`。检查 schema_version=3 的 status/phase、持久解释器位置和实际绑定核验；安装回执不证明 SSH/Slurm 或求解器已就绪，接入仍需独立验证。

向用户简要汇报：

- 加载的 Skill
- 安装的项目
- MCP 名称
- TeamX Agent ID（如有）
- 验证结果
- 未执行任何 HPC 作业提交

## 安全边界

- 不自动接受 SSH 未知主机钥。
- 不读取、复制或上传私钥、密码、令牌。
- 不自动覆盖已有私有配置。
- 不删除其它 Skill、MCP 或 Agent 绑定。
- 不安装未请求的其它 CAE 项目。
- 不自动提交、取消或重提 HPC 作业。
