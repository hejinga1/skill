# 单机统一环境与一键跟机切换指南（方案 A + 多人本机接入）

本仓库默认采用 **方案 A：单机统一环境（`%LOCALAPPDATA%\CAEToolkit\current`）+ 一键跟机切换（`scripts/switch-here.ps1`）**：

- **零 `venv` 冲突**：每台 Windows 电脑只维护一套统一环境 `%LOCALAPPDATA%\CAEToolkit\current\venv`，内置全部 12 个 CAE 包；同步写入 `current\config\machine_env.json`（仅非敏感软件/配置路径白名单）并将 `current\venv\Scripts` 前置到用户 `PATH`，无论通过 `cae-toolkit` MCP 还是 CLI `cae run` 都能一致命中本机环境，彻底消灭 `Command for threebar is not installed` 和旧 `D:\hermes-desktop\venv` 抢占问题。
- **一键跟机切换**：换到任何一台装有 HyperMesh/Abaqus 并登录 TeamX 的 Windows 电脑，在本机 PowerShell 运行一条 `scripts/switch-here.ps1`，即可把整个 `三杆弯仿真小队`（或指定数字员工）的 `runtime_id`、统一 `cae-toolkit` MCP 与最新 Skill 一次性切换到当前电脑；小队 5 名成员全部运行在同一台机上，不再需要跨机 `scp` 中转。
- **多人各自跑自己电脑 HyperMesh**：同事在自己电脑建自己名下的数字员工/小队，在本机跑同一条 `scripts/switch-here.ps1`（或 `scripts/bootstrap.ps1 -Unified`），复用同一套仓库代码和 Skill，各自软件/许可证/文件完全隔离。

> `CloudDesktopMCP/` 仅作为可选的远程云桌面桥接保留；使用本地 HyperMesh 时无需部署。

---

## 一、方案 A：换到任意一台 Windows 电脑，一键把小队切到本机

### 前置条件（在目标 Windows 电脑上）

1. 本机已安装 **HyperMesh**（含 `hmbatch.exe` 与 `templates\feoutput\abaqus\explicit`）；如需后处理，本机已安装 **Abaqus**（`SMALauncher.exe`）与 **Microsoft PowerPoint**。
2. 本机已安装 **Python 3.11+** 与 **Git**。
3. 本机已登录 **TeamX 客户端**，且至少有一个本机 Runtime 在线（例如 `Step Code (<本机名>)`、`Opencode (<本机名>)`）。

### 一键切换命令（在当前电脑 PowerShell 运行）

先预览（可选，不改任何文件或 TeamX 配置）：

```powershell
powershell -File scripts/switch-here.ps1 `
  -Squad "三杆弯仿真小队" `
  -Provider stepcode `
  -HmbatchPath "C:\Program Files\Altair\2020\hwdesktop\hm\bin\win64\hmbatch.exe" `
  -WhatIf
```

确认无误后执行切换：

```powershell
powershell -File scripts/switch-here.ps1 `
  -Squad "三杆弯仿真小队" `
  -Provider stepcode `
  -HmbatchPath "C:\Program Files\Altair\2020\hwdesktop\hm\bin\win64\hmbatch.exe" `
  -Yes
```

参数说明：
- **单版本 HyperMesh 电脑**：可省略 `-HmbatchPath`（自动发现并派生 Abaqus Explicit 模板）；多版本电脑必须显式传 `-HmbatchPath`，绝不猜测版本。
- **Abaqus 路径**：单版本 Abaqus 自动发现 `SMALauncher.exe` 并生成 `current\config\stiffnesspost.toml`；多版本可传 `-AbaqusPath`。
- **已验证 HPC 配置自动保留**：脚本会自动检测本机已有的 `hpcbridge.toml`（无需重新注册集群或丢失作业账本）；也可显式传 `-HpcBridgeConfig`。
- **仅切换单个或多个数字员工**：把 `-Squad` 换成 `-AgentName "三杆弯仿真工程师"` 或 `-AgentId <id>`。

### 切换后自动完成的 6 件事

1. 在 `%LOCALAPPDATA%\CAEToolkit\current\` 构建/原地更新全量 12 个 CAE 包与 13 个 Skill ZIP；
2. 生成本机隔离的 `config\threebar.toml`、`config\stiffnesspost.toml`、`config\machine_env.json` 与 `mcp\cae-toolkit.json`；
3. 自动运行 `cae capabilities`、全部 HyperMesh/Abaqus 项目的只读 `runtime-info` 与真实 stdio MCP 探活；
4. 将 `%LOCALAPPDATA%\CAEToolkit\current\venv\Scripts` 前置到当前 Windows 用户 `PATH`（不改动系统 `HKLM`）；
5. 批量更新目标员工的 `runtime_id`（及跨 provider 兼容 `model`）、合并更新统一 `cae-toolkit` MCP（**保留所有非 CAE MCP，移除旧电脑失效 `cae-toolkit*`**）并隔离导入绑定最新 Skill（**不删除旧 Skill**）；
6. 读回核验每个员工并写入 `%LOCALAPPDATA%\CAEToolkit\current\switch-receipt.json`。

---

## 二、后续版本升级（留在当前电脑）

拉取最新代码后直接再跑一遍同一条 `scripts/switch-here.ps1 ... -Yes` 即可（也可传 `-RepoUrl https://github.com/hejinga1/skill.git -Ref <Commit>`），原地更新 `current\venv` 并同步最新 Skill。

---

## 三、新同事在自己电脑接入（跑他们自己的本地 HyperMesh）

> **边界提示**：把你的数字员工开放权限给同事，实际执行的依然是你绑定的那台电脑；想让同事跑**他们自己电脑的 HyperMesh 与许可证**，必须让他们按以下步骤建自己的数字员工。

1. 同事在自己电脑登录 TeamX，新建绑定到自己电脑在线 Runtime 的数字员工或小队（例如 `三杆弯仿真小队-张三`）。
2. 克隆本仓库到自己电脑，并在**自己电脑 PowerShell** 运行：
   ```powershell
   git clone https://github.com/hejinga1/skill.git D:\CAE\skill
   cd D:\CAE\skill
   powershell -File scripts/switch-here.ps1 -Squad "三杆弯仿真小队-张三" -Yes
   # 若装了多个 HyperMesh 版本，追加 -HmbatchPath "<本机hmbatch.exe路径>"
   ```
3. 核对 `%LOCALAPPDATA%\CAEToolkit\current\switch-receipt.json` 中 `status=switched`、`runtime_info` 为 `ready`、`mcp_verification.status=passed` 即可开始使用。

---

## 四、实测避坑规则（已固化进 Skill 与小队规范）

1. **MCP 优先，严禁裸跑旧 `PATH` 里的 `cae`**：数字员工统一优先调用 `cae-toolkit` MCP（`cae_capabilities`、`cae_invoke`）；CLI 兜底仅使用 `%LOCALAPPDATA%\CAEToolkit\current\venv\Scripts\python.exe -I -m cae_toolkit.cli`。
2. **禁止全盘盲扫找模型**：工单给出的输入路径在本机不存在且无附件/中转路径时，立即停止报阻塞，严禁对 `C:\`/`D:\` 等盘符根目录递归 `glob`。
3. **队长收到 `.hm` 先只读 `inspect_case`**：所有非三杆组件已有合格网格时直接跳过几何清理与网格工程师，避免无效派单。
4. **飞书桥接附件体积红线**：飞书入站单文件 ≤ 20 MiB（超大原始模型走中转路径 + SHA256），出站回传单文件 ≤ 30 MiB、整批合计 ≤ 50 MiB（严禁把 `.hm`/`.inp`/`.odb` 塞进结果附件）。

---

## 五、非 TeamX 客户端（OpenCode / Claude Code / Cursor / Hermes）

不使用 TeamX 时，直接用统一模式安装本地环境：

```powershell
powershell -File scripts/bootstrap.ps1 `
  -Unified -Profile full `
  -HmbatchPath "C:\Program Files\Altair\2020\hwdesktop\hm\bin\win64\hmbatch.exe" `
  -NonInteractive -Yes
```

将生成的 `%LOCALAPPDATA%\CAEToolkit\current\mcp\cae-toolkit.json` 导入任意标准 stdio MCP 客户端即可。
