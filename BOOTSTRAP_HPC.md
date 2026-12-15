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
  -InstallRoot "$env:LOCALAPPDATA\CAEToolkit\HPC" `
  -NonInteractive -Yes
```

bootstrap 只安装：

- `cae-agent-toolkit[mcp]`
- `hpcbridge`

并只构建：

- `CAEToolkit/skills/hpcbridge`

Python 环境按以下逻辑自动选择：

1. 当前 Python 已具备 `mcp` 和 `psutil` 时直接复用，避免联网。
2. 否则创建独立 venv 并安装依赖。
3. 离线环境可追加 `-Wheelhouse <wheel-dir>`；依赖已满足时可追加 `-NoDeps`。

Agent 不应要求用户选择这些参数；自行探测当前环境后传入即可。

### 3. 自动注册 TeamX（可选）

如果当前 Agent 有 TeamX 管理权限，追加：

```powershell
-RegisterTeamX
```

如果当前 Agent 仍在旧的“直连 HPCBridge Skill/MCP”模式，可追加：

```powershell
-ReplaceLegacyDirectHpc
```

该开关只移除旧 agent-owned `hpcbridge` Skill 和旧直连 `hpcbridge` MCP 绑定，不删除 workspace MCP 服务，也不影响其它 Skill。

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
- `cae run hpcbridge -- runtime-info` 可执行
- HPCBridge 配置和 state 已生成
- CAEToolkit MCP 配置包含 `HPCBRIDGE_CONFIG`
- Skill ZIP 只包含 `hpcbridge`

### 5. 汇报

Agent 读取：

```text
%LOCALAPPDATA%\CAEToolkit\HPC\bootstrap-receipt.json
```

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
