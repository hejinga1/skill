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
```

`-ReplaceLegacyDirectHpc` 已退役，传入会停止，不再删除旧私有 Skill 或移除旧 MCP。

## 7. TeamX 自动绑定、方案 A 一键跟机与本机软件发现

> 方案 A（单机统一环境 + 一键跟机切换）与多人各自接入完整手册见 [`TEAM_ONBOARDING.md`](TEAM_ONBOARDING.md)。

### 方式一：方案 A — 一键把小队/数字员工切到当前电脑（推荐）

每台 Windows 电脑只维护一套统一环境 `%LOCALAPPDATA%\CAEToolkit\current\`（含全部 12 个 CAE 包、`config\machine_env.json`、`config\threebar.toml`、`config\stiffnesspost.toml`、保留的 `hpcbridge.toml` 与 `mcp\cae-toolkit.json`），并自动将 `current\venv\Scripts` 前置到用户 `PATH`：

```powershell
# 单版本 HyperMesh 电脑：
powershell -File scripts/switch-here.ps1 `
  -Squad "三杆弯仿真小队" `
  -Yes

# 多版本 HyperMesh 电脑（显式指定版本，不猜测）：
powershell -File scripts/switch-here.ps1 `
  -Squad "三杆弯仿真小队" `
  -Provider stepcode `
  -HmbatchPath "C:\Program Files\Altair\2020\hwdesktop\hm\bin\win64\hmbatch.exe" `
  -Yes
```

`switch-here.ps1` 自动完成：
1. 识别当前电脑在线 TeamX Runtime（可用 `-Provider` 或 `-RuntimeId` 显式指定），拒绝修改正在 `working` 或 `mcp_config_redacted=true` 的员工；
2. 通过 `bootstrap.ps1 -Unified -Profile full` 原地构建/更新 `%LOCALAPPDATA%\CAEToolkit\current\`，自动发现本机 HyperMesh/Abaqus 并保留本机已有 `hpcbridge.toml`；
3. 保留所有非 CAE MCP 服务，将旧电脑失效 `cae-toolkit*` 替换为本机统一 `cae-toolkit`，批量更新目标员工的 `runtime_id`、兼容 `model` 与最新 Skill，并读回核验写入 `current\switch-receipt.json`。

### 方式二：单个数字员工选择性绑定（`bootstrap.ps1`）

```powershell
powershell -File scripts/bootstrap.ps1 `
  -RepoUrl https://github.com/hejinga1/skill.git -Ref <tag-or-commit> `
  -Skill threebar `
  -RegisterTeamX `
  -AgentName "<绑定到本机Runtime的数字员工名>" `
  -NonInteractive -Yes
```

加 `-Unified` 可安装到 `%LOCALAPPDATA%\CAEToolkit\current`；也支持 `-AbaqusPath`、`-StiffnessPostConfig`、`-HmbatchPath`、`-TemplatePath`、`-ThreeBarConfig`。

### 本机 HyperMesh 自动发现与多版本指定

加载 `threebar`、`geom-clean` 或任一网格 Skill 时，bootstrap 会只读探测当前 Windows 电脑已安装的 `hmbatch.exe` 与 Abaqus Explicit 模板（不启动软件、不查许可证）：

- **本机仅有 1 个 HyperMesh**：自动选中并固定写入 `<InstallRoot>\config\threebar.toml` 与 `<InstallRoot>\mcp\cae-toolkit.json`（含 `THREEBAR_CONFIG`、`HYPERMESH_BATCH_EXE` 及对应网格项目环境变量），无需手工写 TOML。
- **本机安装了多个 HyperMesh 版本**：不会猜测版本，在回执 `local_hypermesh.candidates` 中列出所有候选并标记 `needs_configuration`。用以下参数显式指定即可：

```powershell
powershell -File scripts/bootstrap.ps1 `
  -RepoUrl https://github.com/hejinga1/skill.git -Ref <tag-or-commit> `
  -Skill threebar `
  -HmbatchPath "C:\Program Files\Altair\2020\hwdesktop\hm\bin\win64\hmbatch.exe" `
  -RegisterTeamX -AgentName "<数字员工名>" `
  -NonInteractive -Yes
```

也支持可选 `-TemplatePath <explicit模板路径>` 与 `-ThreeBarConfig <已有threebar.toml>`。

Agent ID 自动解析顺序：

1. `-AgentId`
2. `MULTICA_AGENT_ID`
3. `TEAMX_AGENT_ID`
4. `CAE_AGENT_ID`
5. `-AgentName` 唯一匹配

如果宿主没有注入身份，Agent 应通过 `multica agent list` 解析自己的唯一名称，并传入 `-AgentName`，不能要求用户手工绑定。

安装前先确认目标身份和可读的员工私有 MCP 配置。接入使用员工私有 `cae-toolkit-<配置摘要>` 名称，不修改工作区共享 MCP，也不覆盖员工已有的其它服务；含脱敏配置（`mcp_config_redacted=true`）时停止，提示在员工所有者的本机 PowerShell 执行 `-RegisterTeamX`，或去掉 `-RegisterTeamX`（可带 `-AgentId <id>`）仅原地升级本机 `venv` 与配置。Skill 内容与产物一致时复用，否则以 `rename` 策略隔离导入。只替换当前员工所选项目的工作区 Skill 引用，保留旧 Skill 记录与无关绑定；旧私有 Skill 内容冲突、禁用状态无法保留或平台未按预期替换时停止，不执行删除或先清空再绑定的兜底。注册后读回核验配置和绑定，具体 MCP 名称以回执为准。

## 8. Python 与离线模式

bootstrap 的 Python 与构建策略：

1. 默认由选定的 Python 创建 `<InstallRoot>/venv`，不再根据已安装 mcp/psutil 自动复用宿主环境。
2. 仅显式 `-ReusePython -PythonPath <持久Python>` 才复用已有环境；调用者应确认这是可修改的环境，而非任务临时 venv。解释器、prefix、base_prefix、模块和项目命令都必须位于非临时目录；所选项目的模块和命令必须来自该 Python 环境，不能以源码 checkout 或 PATH 中另一环境的入口冒充安装。
3. 缺少 `setuptools>=68` 等声明的构建依赖时，由 bootstrap 在目标 Python 中安装并复核，不要求用户手工 pip。
4. `-Wheelhouse <wheel-dir>` 明确使用离线解析，缺包就停止，不回退网络。未提供 Wheelhouse 时使用配置的 pip 依赖源。
5. `-NoDeps` 仅跳过项目运行依赖安装，不跳过构建依赖及最终验证；新环境缺少 MCP 等依赖时不能借此冒充加载成功。

Agent 应自行探测当前环境，不需要用户选择这些参数。

bootstrap 会先对 `<InstallRoot>/.tmp` 做实际写入检查，通过后同步当前进程的 `TEMP`/`TMP`/`TMPDIR`、pip 缓存位置和 Python 的临时目录缓存。可用 `-BuildRoot D:/CAE-build` 指定较短的构建暂存目录；该目录只放可清理的构建文件，不能包含 InstallRoot，也不能位于运行 venv 内。目录不可写时停止并报告，不修改系统权限。

长路径问题应分别处理：源码可以来自任务目录，但运行环境必须装到持久目录，例如经确认的 `D:/CAE/mesh`；构建暂存另放短目录。禁止使用 `%TEMP%/multica-task-*/...` 作为 InstallRoot、MCP command 或复用 Python 的位置，也不能直接搬移已经生成的 venv。

统一 CLI 和 MCP 优先查找自身 Python 的命令目录（Windows 为 `Scripts`，其它平台按 `sysconfig` 确定），不要求先激活虚拟环境。显式命令覆盖仍优先，未找到时回退到原有 `PATH`；执行项目时只给子进程补充命令目录，不修改系统全局 `PATH`。MCP 配置绑定目标 Python，不复制父进程的凭据或完整环境。

bootstrap 使用目标 Python 的 `-I -m cae_toolkit.cli capabilities` 验证安装，并从安装目录启动全新 stdio MCP 进程，验证初始化、工具发现及每个所选项目的 `--help` 转发。网格项目额外运行只读 `runtime-info`。所有检查均不运行模型；`needs_configuration` 单独记录，不能升级为实机就绪。统一转发不接收交互 stdin，SSH 密码等只能在用户自己的认证工具中处理。

## 9. 输出位置

默认安装根目录按目标员工和选择隔离（无 TeamX 注册时员工部分为 `local`）：

```text
%LOCALAPPDATA%\CAEToolkit\deployments\<员工摘要或local>\<选择摘要>
```

生成：

```text
<InstallRoot>\venv\
<InstallRoot>\skills\
<InstallRoot>\mcp\cae-toolkit.json
<InstallRoot>\bootstrap-receipt.json
```

显式指定 InstallRoot 时仍检查持久性和部署归属。旧格式回执、不同员工/选择或无归属的已有 venv/MCP 文件不会被覆盖，应选择新的持久目录。`-WhatIf` 只输出计划，不创建目录、不克隆仓库或修改绑定。

回执使用 schema_version=3，区分 `in_progress`、`failed`、`installed`、`registered`，记录阶段、部分注册状态、部署归属、真实解释器/模块路径和只读验证范围。通过预检并开始部署后的失败会写失败回执；预检失败不会覆盖已有回执，不能沿用旧成功声明。`native_execution_verified` 保持 false；`configuration_status=needs_configuration` 表示仍需确认软件路径。回执本身不是环境永久存活的证明，跨会话使用前仍需核对路径和启动情况。

ThreeBar 额外生成（当本机自动发现或显式指定了 HyperMesh + Abaqus Explicit 模板时）：

```text
<InstallRoot>\config\threebar.toml
<InstallRoot>\state\threebar-diagnostics\   # 仅在 ASCII 路径下启用，成功后自动清理任务子目录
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
- TeamX 只新增或替换所选项目的绑定；原有无关绑定保留，不计作本次新加载。
- MCP 是回执记录的员工私有 `cae-toolkit-<配置摘要>`；其它服务保持原样。
- HPC 配置只在加载 `hpcbridge` 时生成。

只加载 HPC 时，其它项目 `available=false` 是正常状态，不需要安装另外十一项。`available=true` 仅表示命令入口可发现，不代表 SSH/Slurm 已接通；HPC 连接应通过独立的只读接入验证，作业提交仍需本次明确确认。
