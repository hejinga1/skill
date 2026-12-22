# 多人本机 HyperMesh 部署与迁移指南

本仓库默认采用 **“每人在各自 Windows 电脑运行自己的本地 HyperMesh + 各自绑定本机 Runtime 的独立数字员工”** 方案：

- **统一共享**：所有成员复用同一份 Git 仓库的代码、工程脚本与 Skill 定义。
- **完全隔离**：每个人的 Python `venv`、本机 HyperMesh 路径、`threebar.toml`、软件许可证、模型文件与任务并发都在各自电脑本地隔离运行，互不抢占、不依赖他人电脑开机。
- **不硬编码开发机路径**：禁止拷贝别人的 `venv` 或把别人的 `C:\Users\<其他人>\...` 路径写入配置。

> `CloudDesktopMCP/` 仅作为可选的远程云桌面桥接保留；使用各自电脑本地 HyperMesh 时无需部署 `CloudDesktopMCP`。

---

## 一、新成员在自己电脑首次接入（5 分钟）

### 前置条件（在自己的 Windows 电脑上）

1. 本机已安装 **HyperMesh**（例如 HyperMesh 2020，包含 `hwdesktop\hm\bin\win64\hmbatch.exe` 与 `hwdesktop\templates\feoutput\abaqus\explicit`）并具备可用许可证。
2. 本机已安装 **Python 3.11+** 与 **Git**。
3. 本机已登录 **TeamX 客户端**，且本机的本地 Runtime 在线（如 `Opencode (<本机名>)`、`Step Code (<本机名>)`、`Claude (<本机名>)` 等）。

### 第 1 步：在 TeamX 创建绑定到自己电脑的数字员工

1. 在 TeamX 中新建属于自己的数字员工（例如 `三杆弯仿真工程师-张三`，或分别新建队长 / 几何 / 网格 / 三杆弯等员工）。
2. **关键**：将该数字员工（以及同一协作小队中需要互传本地文件路径的所有 CAE 员工）的 **Runtime 全部绑定到自己这台电脑**的在线 Runtime。
   - 不要复用别人电脑上的 `agent_id`；不要把同一个 CAE 小队里的员工分散绑在两台不同电脑上。

### 第 2 步：在自己电脑 PowerShell 一键安装并绑定

在**自己电脑的 PowerShell**（不要在受限任务沙箱里跑首次 TeamX 绑定，以免 `multica` 返回脱敏 `mcp_config_redacted`）执行：

```powershell
# 克隆指定版本仓库（或进入已有本地仓库目录）
git clone https://github.com/hejinga1/skill.git D:\CAE\skill
cd D:\CAE\skill
git checkout <指定Tag或Commit>

# 仅加载三杆弯能力（自动发现本机 HyperMesh + Abaqus Explicit 模板并绑定到自己的数字员工）
powershell -File scripts/bootstrap.ps1 `
  -RepoUrl https://github.com/hejinga1/skill.git `
  -Ref <指定Tag或Commit> `
  -Skill threebar `
  -RegisterTeamX `
  -AgentName "三杆弯仿真工程师-张三" `
  -NonInteractive -Yes
```

需要加载多个能力或全量 13 个 CAE Skill 时，替换 `-Skill` 即可：

- 多 Skill：`-Skills geom-clean,tet-mesh-opt,threebar`
- 全量加载：`-Profile full`

`bootstrap.ps1` 会自动完成：

1. 在 `%LOCALAPPDATA%\CAEToolkit\deployments\<员工摘要>\<选择摘要>\` 下创建隔离的持久 `venv`；
2. 只读探测本机已安装的 HyperMesh `hmbatch.exe` 与 Abaqus Explicit 模板（不启动软件、不检许可证）：
   - **单版本 HyperMesh**：自动生成 `<InstallRoot>\config\threebar.toml`，并将 `THREEBAR_CONFIG`、`HYPERMESH_BATCH_EXE` 及对应网格环境变量写入 `<InstallRoot>\mcp\cae-toolkit.json`；
   - **多版本 HyperMesh**：不猜测版本，在回执中列出所有候选并要求显式指定 `-HmbatchPath`；
3. 自动运行 `cae capabilities`、各 HyperMesh 项目（网格 / `threebar` / `geom-clean`）的只读 `runtime-info` 以及真实 stdio MCP 探活；
4. 导入 Skill 并向该员工写入独立命名的私有 MCP（`cae-toolkit-<配置摘要>`），不改共享 MCP，不删其它配置。

### 第 3 步：核对回执

安装完成后查看输出或 `<InstallRoot>\bootstrap-receipt.json`：

- `status` 为 `registered`（纯本地无 TeamX 时为 `installed`），`phase` 为 `complete`；
- `local_hypermesh.hmbatch_path` 与 `template_path` 指向**本机**真实路径；
- `verification.runtime_info` 中所选项目为 `ready`；
- `verification.mcp.status` 为 `passed`。

> 回执验证仅证明本机环境与只读配置就绪（`native_execution_verified=false`），首次使用建议先对一个样例模型跑只读 `inspect_case` 实机冒烟。

---

## 二、本机装有多个 HyperMesh 版本怎么指定

如果电脑上同时装了 HyperMesh 2020 和 2022，首次运行会返回 `configuration_status: "needs_configuration"` 并列出所有候选路径。只需加上 `-HmbatchPath`（必要时加 `-TemplatePath`）重新运行即可：

```powershell
powershell -File scripts/bootstrap.ps1 `
  -RepoUrl https://github.com/hejinga1/skill.git `
  -Ref <指定Tag或Commit> `
  -Skill threebar `
  -HmbatchPath "C:\Program Files\Altair\2020\hwdesktop\hm\bin\win64\hmbatch.exe" `
  -RegisterTeamX `
  -AgentName "三杆弯仿真工程师-张三" `
  -NonInteractive -Yes
```

模板路径默认自动从 `<hwdesktop>/templates/feoutput/abaqus/explicit` 派生；如果模板在自定义位置，追加 `-TemplatePath "<explicit路径>"`。

---

## 三、后续版本升级

### 1. 标准升级（推荐，本机 PowerShell）

更新到新提交 `<新Commit>` 时，在自己电脑 PowerShell 直接用原参数重跑即可（原地升级同一个 `InstallRoot` 的 `venv`、同步新 Skill，且保留未修改的私有配置）：

```powershell
powershell -File scripts/bootstrap.ps1 `
  -RepoUrl https://github.com/hejinga1/skill.git `
  -Ref <新Commit> `
  -Skill threebar `
  -RegisterTeamX `
  -AgentName "三杆弯仿真工程师-张三" `
  -NonInteractive -Yes
```

### 2. 仅原地升级本机包与配置（不触碰 TeamX MCP）

如果在数字员工任务沙箱内执行 `-RegisterTeamX` 触发 `Agent MCP configuration is redacted`（TeamX 对任务令牌脱敏 `mcp_config`），**不得覆盖脱敏配置**；可以：

- **仅升级本机环境**（不改 TeamX MCP）：去掉 `-RegisterTeamX`，按需传 `-AgentId <员工ID>` 原地更新对应目录：
  ```powershell
  powershell -File scripts/bootstrap.ps1 `
    -RepoUrl https://github.com/hejinga1/skill.git `
    -Ref <新Commit> `
    -Skill threebar `
    -AgentId <员工ID> `
    -NonInteractive -Yes
  ```
- 若 Skill 文档或 MCP 环境变量本身有更新，在员工所有者的本机 PowerShell 执行标准升级命令即可。

升级完成后，重开一个新的数字员工对话，使 MCP 加载最新版本的 Python 进程。

---

## 四、旧电脑退役 / 换新电脑迁移

1. **不要复制旧电脑的 `venv` 目录**。
2. 在新电脑装好 HyperMesh、Python 3.11+、Git 和 TeamX 客户端。
3. 在 TeamX 中把员工的 Runtime 切换到新电脑的在线 `runtime_id`（或干脆新建绑定新电脑的员工）。
4. 在新电脑 PowerShell 运行第 2 步的 `bootstrap.ps1` 命令，自动为新电脑发现本机 HyperMesh、重建持久 `venv` 并写入新电脑的 `cae-toolkit-<配置摘要>` MCP。
5. 如果沿用了旧 `agent_id`，确认新电脑的 `cae-toolkit-<新摘要>` 可用后，在 TeamX 界面中删掉指向旧电脑路径的失效旧 MCP 条目。

---

## 五、非 TeamX 客户端（OpenCode / Claude Code / Cursor / Hermes）

如果不使用 TeamX，去掉 `-RegisterTeamX` 直接运行：

```powershell
powershell -File scripts/bootstrap.ps1 `
  -RepoUrl https://github.com/hejinga1/skill.git `
  -Ref <指定Tag或Commit> `
  -Skills geom-clean,tet-mesh-opt,threebar `
  -NonInteractive -Yes
```

生成的 `<InstallRoot>\mcp\cae-toolkit.json` 可直接导入任意标准 stdio MCP 客户端，`THREEBAR_CONFIG` 与本机 `hmbatch.exe` 环境变量均已自动写入。
