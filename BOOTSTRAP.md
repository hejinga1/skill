# CAEToolkit Agent 自主加载

本入口让数字员工在只获得仓库地址的情况下，自主安装 CAEToolkit、选定项目和 Skill，并完成 MCP 注册、Agent 绑定与验证。当前支持单 Skill、多 Skill 和包含 13 个统一 Skill 的全量加载。

## 1. 用户只需要提供

```text
加载这个仓库的 geom-clean 能力：
https://git.example.com/cae/CAE-Agent-Toolkit.git
```

或：

```text
加载这个仓库的 hpcbridge 和 threebar 能力：
https://git.example.com/cae/CAE-Agent-Toolkit.git
```

或：

```text
加载这个仓库的全部 CAE 能力：
https://git.example.com/cae/CAE-Agent-Toolkit.git
```

## 2. Agent 自主流程

1. 克隆用户指定 Tag/Commit。
2. 阅读 `AGENTS.md`、`BOOTSTRAP.md` 和 `HPC_AGENT_BOOTSTRAP_ARCHITECTURE.md`。
3. 按请求运行根目录 `scripts/bootstrap.ps1`：单 Skill 用 `-Skill`，多 Skill 用 `-Skills`，全量用 `-Profile full`，并追加 `-NonInteractive -Yes`；未指定时默认 HPC-only 兼容行为。
4. bootstrap 自动解析 Skill 与项目依赖。
5. 只安装选定项目。
6. 只构建选定 Skill ZIP。
7. 生成 MCP 配置和必要私有配置。
8. 可选自动注册 TeamX Skill/MCP 并绑定当前 Agent。
9. 自动验证 `cae capabilities`。
10. 读取 `bootstrap-receipt.json` 并汇报。

用户不需要手工执行 `git clone`、`pip install`、Skill 导入、MCP 注册或 Agent 绑定。

## 3. 加载单个 Skill

源码选择：默认使用当前仓库；`-SourceRoot` 指定已检出的本地目录；`-RepoUrl` 指定远程仓库，可同时用 `-Ref` 指定 Tag/Commit。`-SourceRoot` 与 `-RepoUrl` 互斥，`-Ref` 必须配合 `-RepoUrl`，不会静默忽略指定版本。本地目录的版本由调用者预先检出，bootstrap 不修改该目录的 Git 状态。

```powershell
powershell -File scripts/bootstrap.ps1 `
  -Skill geom-clean `
  -NonInteractive -Yes
```

只安装：

- CAEToolkit
- `geom-clean`

只构建：

- `geom-clean` Skill

HPC：

```powershell
powershell -File scripts/bootstrap.ps1 `
  -Skill hpcbridge `
  -NonInteractive -Yes
```

ThreeBar：

```powershell
powershell -File scripts/bootstrap.ps1 `
  -Skill threebar `
  -NonInteractive -Yes
```

`threebar` Skill 会自动映射到 `threebar-assistant` 项目。

## 4. 加载多个 Skill

```powershell
powershell -File scripts/bootstrap.ps1 `
  -Skills geom-clean,threebar `
  -NonInteractive -Yes
```

也可以重复传：

```powershell
powershell -File scripts/bootstrap.ps1 `
  -Skill geom-clean -Skill threebar `
  -NonInteractive -Yes
```

bootstrap 只安装这些 Skill 对应的项目，不导入其它 Skill。

## 5. 全量加载

```powershell
powershell -File scripts/bootstrap.ps1 `
  -Profile full `
  -NonInteractive -Yes
```

安装全部已登记项目：

- `geom-clean`
- `tet-mesh-opt`
- `glassmesh`
- `pingbigaimesh`
- `envelopemesh`
- `screwmesh`
- `pcbmesh`
- `fpcmesh`
- `threebar-assistant`
- `hpcbridge`
- `stiffness-post`
- `hypermesh-expert`

构建全部 13 个统一 Skill：

- `cae-orchestrator`
- `geom-clean`
- `tet-mesh-opt`
- `glassmesh`
- `pingbigaimesh`
- `envelopemesh`
- `screwmesh`
- `pcbmesh`
- `fpcmesh`
- `threebar`
- `hpcbridge`
- `stiffness-post`
- `hypermesh-expert`

## 6. HPC 兼容入口

原有 HPC 专用入口保留：

```powershell
powershell -File scripts/bootstrap_hpc.ps1 -NonInteractive -Yes
```

它等价于：

```powershell
powershell -File scripts/bootstrap.ps1 -Skill hpcbridge -NonInteractive -Yes
```

也支持 `scripts/bootstrap.ps1 -Profile hpc -NonInteractive -Yes`；两种 HPC-only 入口继续只安装 CAEToolkit + HPCBridge，并只构建、导入和绑定 `hpcbridge`。

HPC 可追加：

```powershell
-HpcBridgeConfig <已有配置>
-ReplaceLegacyDirectHpc
```

## 7. TeamX 自动绑定

```powershell
powershell -File scripts/bootstrap.ps1 `
  -Skill geom-clean `
  -RegisterTeamX `
  -AgentId <current-agent-id> `
  -NonInteractive -Yes
```

Agent ID 自动解析顺序：

1. `-AgentId`
2. `MULTICA_AGENT_ID`
3. `TEAMX_AGENT_ID`
4. `CAE_AGENT_ID`
5. `-AgentName` 唯一匹配

如果宿主没有注入身份，Agent 应通过 `multica agent list` 解析自己的唯一名称，并传入 `-AgentName`，不能要求用户手工绑定。

## 8. Python 与离线模式

bootstrap 自动选择 Python：

1. 当前 Python 已有 `mcp` 和 `psutil` 时直接复用。
2. 否则创建独立 venv。
3. 离线环境可使用：
   - `-Wheelhouse <wheel-dir>`
   - `-NoDeps`
   - `-ReusePython`

Agent 应自行探测当前环境，不需要用户选择这些参数。

bootstrap 会先对 `<InstallRoot>/.tmp` 做实际写入检查，通过后同步 `TEMP`/`TMP`/`TMPDIR`、pip 缓存位置和 Python 的临时目录缓存。目录不可写时在安装前停止并报告具体路径，不修改系统权限。

统一 CLI 和 MCP 优先查找自身 Python 的命令目录（Windows 为 `Scripts`，其它平台按 `sysconfig` 确定），不要求先激活虚拟环境。显式命令覆盖仍优先，未找到时回退到原有 `PATH`；执行项目时只给子进程补充命令目录，不修改系统全局 `PATH`。MCP 配置绑定目标 Python，不复制父进程的凭据或完整环境。

bootstrap 使用目标 Python 的 `-I -m cae_toolkit.cli capabilities` 验证安装，避免依赖 `cae` 包装器所在位置或误用其它环境。

## 9. 输出位置

默认安装根目录：

```text
%LOCALAPPDATA%\CAEToolkit
```

生成：

```text
<InstallRoot>\venv\
<InstallRoot>\skills\
<InstallRoot>\mcp\cae-toolkit.json
<InstallRoot>\bootstrap-receipt.json
```

HPC 额外生成：

```text
<InstallRoot>\config\hpcbridge.toml
<InstallRoot>\state\hpcbridge\
```

## 10. 安全边界

- 不自动接受 SSH 未知主机钥。
- 不读取、复制或上传私钥、密码、令牌。
- 不自动覆盖已有私有配置。
- 不删除其它 Skill、MCP 或 Agent 绑定。
- 不安装未请求的项目。
- 不自动提交、取消或重提 HPC 作业。
- 固定 Tag/Commit，并记录提交号。
- 权限、网络或身份不足时报告准确阻塞点。

## 11. Agent 验证清单

加载完成后检查：

- `bootstrap-receipt.json` 中 `skills` 只包含选定 Skill。
- `projects` 只包含选定项目。
- `cae capabilities` 中选定项目 `available=true`。
- 未选定项目没有被安装。
- TeamX 只绑定选定 Skill。
- MCP 名称为 `cae-toolkit`。
- HPC 配置只在加载 `hpcbridge` 时生成。

只加载 HPC 时，其它项目 `available=false` 是正常状态，不需要安装另外十一项。`available=true` 仅表示命令入口可发现，不代表 SSH/Slurm 已接通；HPC 连接应通过独立的只读接入验证，作业提交仍需本次明确确认。
