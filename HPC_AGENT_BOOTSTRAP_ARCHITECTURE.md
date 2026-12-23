# CAEToolkit Agent 自主加载架构（通用 + HPC）

## 0. 通用 bootstrap 扩展（已实现）

HPC-only bootstrap 已泛化为仓库根通用入口：

```powershell
powershell -File scripts/bootstrap.ps1 -Skill geom-clean -NonInteractive -Yes
powershell -File scripts/bootstrap.ps1 -Skills geom-clean,threebar -NonInteractive -Yes
powershell -File scripts/bootstrap.ps1 -Profile full -NonInteractive -Yes
```

通用入口会：

- 从 `projects.toml` 和 CAEToolkit Skill 清单解析项目依赖；
- 只安装选定 Skill 对应的项目；
- 只读发现当前执行机本地 HyperMesh（单版本自动采用并生成每机独立的 `threebar.toml` 与 MCP 环境变量，多版本需 `-HmbatchPath` 显式确认，不跨机共享 `venv` 或硬编码开发机路径）；
- 只构建选定 Skill ZIP；
- 在目标员工私有配置中注册 `cae-toolkit` / `cae-toolkit-<配置摘要>` MCP，保留既有非 CAE 服务，不覆盖共享 MCP；
- 写入 `config\machine_env.json`（仅白名单非敏感路径），使 `cae-toolkit` MCP 与 `cae run` CLI 行为一致；
- 支持 **方案 A 一键跟机切换**（`scripts/switch-here.ps1`）：在 `%LOCALAPPDATA%\CAEToolkit\current\` 维护每台电脑唯一的统一环境，并将指定小队或数字员工的 `runtime_id`、统一 `cae-toolkit` MCP 与最新 Skill 一键切到当前电脑；
- 只绑定选定 Skill 到当前 Agent；
- 生成 `bootstrap-receipt.json` / `switch-receipt.json`。

换电脑跟机与多人接入详见 `TEAM_ONBOARDING.md`。

`scripts/bootstrap_hpc.ps1` 保留为兼容入口，等价于 `-Skill hpcbridge`。下文 HPC 专属细节继续适用。

## 1. 文档目的

本文档说明 CAE Agent Toolkit 仓库如何让数字员工在只获得仓库地址的情况下，自主完成代码安装、Skill 加载、MCP 注册、Agent 绑定和验证。

当前已实现 **通用选择性/全量自主加载**：

- 通过 `-Skill` 或 `-Skills` 只安装选定 Skill 依赖的项目并构建对应 Skill。
- 通过 `-Profile full` 安装全部已登记项目并构建全部 13 个统一 Skill。
- 默认生成独立本机配置和 state，不修改仓库模板。
- 只绑定选定 Skill 到当前 Agent，不修改其它 Agent 的绑定。
- `scripts/bootstrap_hpc.ps1` 保留为 HPC-only 兼容入口，等价于 `-Skill hpcbridge`。
- 不自动提交、取消或重提 HPC 作业。

## 2. 总要求

最终用户体验目标：

```text
用户提供仓库地址
      ↓
Agent 自行克隆仓库
      ↓
Agent 自行运行 bootstrap
       ↓
自动安装 CAEToolkit + 选定项目（或全量项目）
       ↓
自动构建选定 Skill（或全部 13 个统一 Skill）
      ↓
自动生成私有配置和 state
      ↓
自动导出并注册 CAEToolkit MCP
      ↓
自动导入 Skill 并绑定当前 Agent
      ↓
自动验证
      ↓
Agent 汇报加载结果
```

用户不需要手工执行 `git clone`、`pip install`、Skill 导入、MCP 注册或 Agent 绑定。

## 3. 总体架构

```text
仓库 monorepo
├── CAEToolkit                统一 CLI、能力发现、Skill 构建、MCP
├── HPC/HPCBridge             HPC 提交、监控、恢复、结果诊断
├── 其它 CAE 项目             独立能力，按需安装
├── scripts/bootstrap.ps1     通用选择性/全量 Agent 入口
├── scripts/bootstrap_hpc.ps1 HPC-only 兼容入口
├── AGENTS.md                 Agent 操作规则
├── BOOTSTRAP.md              通用加载说明
├── BOOTSTRAP_HPC.md          HPC-only 兼容操作说明
└── projects.toml             项目清单
```

运行关系：

```text
数字员工
   ↓
CAEToolkit Skill / MCP
   ↓
CAEToolkit 统一入口
   ↓
选定项目 Python 包（HPC-only 时为 HPCBridge）
   ↓
对应本机 CAE 软件或 SSH / Slurm
```

普通数字员工只依赖 CAEToolkit：

```text
cae capabilities
cae run <project-id> -- runtime-info
cae_invoke(project_id="<project-id>", arguments=[...])
```

HPCBridge 保持为独立 Python 包，CAEToolkit 不复制其提交逻辑。

## 4. 仓库布局

推荐以当前仓库根目录作为 monorepo 根：

```text
CAE-Agent-Toolkit/
├── CAEToolkit/
├── HPC/
│   └── HPCBridge/
├── Mesh/
├── CreateModel/
├── PostProcess/
├── HyperMeshExpert/
├── scripts/
│   ├── bootstrap.py
│   ├── bootstrap.ps1
│   └── bootstrap_hpc.ps1
├── AGENTS.md
├── BOOTSTRAP.md
├── BOOTSTRAP_HPC.md
├── HPC_AGENT_BOOTSTRAP_ARCHITECTURE.md
├── projects.toml
├── README.md
└── RELEASE_CHECKLIST.md
```

不能只上传 `CAEToolkit/`，因为项目安装器需要按仓库根目录解析 HPCBridge、Mesh 等兄弟项目。

## 5. 加载模式

### 5.1 全量模式

```powershell
powershell -File scripts/bootstrap.ps1 -Profile full -NonInteractive -Yes
```

安装全部十二个已登记项目，构建全部 13 个统一 Skill。

### 5.2 HPC-only 模式

```powershell
powershell -File scripts/bootstrap.ps1 -Skill hpcbridge -NonInteractive -Yes
```

或兼容入口：

```powershell
powershell -File scripts/bootstrap_hpc.ps1 -NonInteractive -Yes
```

只安装：

- `cae-agent-toolkit[mcp]`
- `hpcbridge`

只构建：

- `CAEToolkit/skills/hpcbridge`

### 5.3 指定 Skill 模式

```powershell
powershell -File scripts/bootstrap.ps1 -Skill geom-clean -NonInteractive -Yes
powershell -File scripts/bootstrap.ps1 -Skills pcbmesh,pingbigaimesh -NonInteractive -Yes
powershell -File scripts/bootstrap.ps1 -Skills hpcbridge,stiffness-post -NonInteractive -Yes
powershell -File scripts/bootstrap.ps1 -Profile full -NonInteractive -Yes
```

Skill 与项目依赖通过 `projects.toml` 和 Skill manifest 解析，只安装选定 Skill 依赖的项目。

## 6. Agent 自主加载流程

### 6.1 Agent 收到请求

用户示例：

```text
加载这个仓库的 geom-clean 能力：
https://git.example.com/cae/CAE-Agent-Toolkit.git

加载这个仓库的 pcbmesh 和 pingbigaimesh 能力：
https://git.example.com/cae/CAE-Agent-Toolkit.git

加载这个仓库的全部 CAE 能力：
https://git.example.com/cae/CAE-Agent-Toolkit.git
```

Agent 读取根目录 `AGENTS.md`、`BOOTSTRAP.md` 和本文档，自行执行后续步骤；HPC-only 请求同时遵循 `BOOTSTRAP_HPC.md`。

### 6.2 克隆仓库

Agent 优先克隆用户指定的 Release Tag/Commit：

```powershell
git clone <repo-url> <workspace>\.tools\CAE-Agent-Toolkit
git -C <workspace>\.tools\CAE-Agent-Toolkit checkout <tag-or-commit>
```

### 6.3 运行 bootstrap

通用入口：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File `
  <repo>\scripts\bootstrap.ps1 `
  -SourceRoot <repo> `
  -Skill geom-clean `
  -NonInteractive -Yes
```

多 Skill 使用 `-Skills <id1,id2>`；全量使用 `-Profile full`。HPC-only 兼容入口保持原行为：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File `
  <repo>\scripts\bootstrap_hpc.ps1 `
  -SourceRoot <repo> `
  -NonInteractive -Yes
```

### 6.4 TeamX 自动绑定

```powershell
powershell -File scripts\bootstrap_hpc.ps1 `
  -NonInteractive -Yes `
  -RegisterTeamX `
  -AgentId <current-agent-id>
```

旧直连模式不得通过删除私有 Skill 或清空绑定迁移。`-ReplaceLegacyDirectHpc` 已退役，传入即停止；冲突时保留旧记录并报告平台限制。

### 6.5 自动验证

bootstrap 自动验证：

- `cae capabilities` 中 `hpcbridge.available=true`
- 全新 stdio MCP 进程可初始化、发现工具并转发所选项目的只读 `--help`
- HPCBridge 配置已生成，state 路径已写入；SSH/Slurm 就绪另行核验
- CAEToolkit MCP 配置包含 `HPCBRIDGE_CONFIG`
- Skill ZIP 只包含 `hpcbridge`
- TeamX Skill/MCP 绑定成功（如启用）

## 7. Bootstrap 实现

### 7.1 入口文件

```text
scripts/bootstrap.ps1
scripts/bootstrap.py
scripts/bootstrap_hpc.ps1
HPC/HPCBridge/scripts/agent_bootstrap_hpc.ps1
HPC/HPCBridge/scripts/agent_bootstrap_hpc.py
```

通用 PowerShell 入口负责 Windows 参数转发，Python 负责实际安装、配置生成、Skill 构建、MCP 导出和 TeamX 注册；HPC 专用入口委托同一通用实现，避免保留不安全的旧注册分支。

### 7.2 Python 环境策略

bootstrap 按以下顺序选择 Python：

1. 显式 `-PythonPath`
2. `py -3`
3. `python`

环境策略：

1. 默认在持久 InstallRoot 下创建独立 venv，不自动复用宿主 Python。
2. 仅显式 `-ReusePython` 才复用；解释器、基础环境、模块和命令路径均须通过持久性检查。构建依赖由 bootstrap 在目标环境补齐并复核。
3. 离线环境可使用：
   - `-Wheelhouse <wheel-dir>`
   - `-NoDeps`（依赖已满足时）
   - `-ReusePython`（显式复用已核对的持久环境）

默认安装目录按员工与 Skill 选择隔离，位于 `%LOCALAPPDATA%/CAEToolkit/deployments/`。可显式指定经确认的持久短路径，如 `D:/CAE/mesh`；`-BuildRoot` 只控制构建暂存。Temp/tmp、multica-task-* 目录禁止承载运行环境；短目录不等于持久目录，不能以解决长路径为由绕过检查。

### 7.3 按选定 Skill 安装依赖

通用 bootstrap 始终安装 CAEToolkit，并只安装选定 Skill 映射到的项目：

```text
pip install <repo>/CAEToolkit[mcp]
pip install <repo>/<selected-project>
```

`-Profile full` 安装 `projects.toml` 中全部已登记项目。HPC-only 兼容模式仍只执行：

```text
pip install <repo>/CAEToolkit[mcp]
pip install <repo>/HPC/HPCBridge
```

此时不会安装 `geom-clean`、`tet-mesh-opt`、`glassmesh`、`threebar`、`stiffness-post`、`hypermesh-expert` 或其它未选定项目。

### 7.4 只构建选定 Skill

bootstrap 调用 CAEToolkit 的 Skill 构建接口，只处理选定 Skill；HPC-only 示例为：

```text
CAEToolkit/skills/hpcbridge
```

全量模式构建 `CAEToolkit/skills/` 下全部 13 个统一 Skill。

输出示例：

```text
<InstallRoot>\skills\hpcbridge-0.2.1.zip
```

## 8. 配置与状态

### 8.1 默认生成

```text
<InstallRoot>\venv\
<InstallRoot>\mcp\cae-toolkit.json
<InstallRoot>\skills\<selected-skill-version>.zip
<InstallRoot>\bootstrap-receipt.json
```

HPC-only 或选定 `hpcbridge` 时额外生成：

```text
<InstallRoot>\config\hpcbridge.toml
<InstallRoot>\state\hpcbridge\
<InstallRoot>\skills\hpcbridge-0.2.1.zip
```

### 8.2 动态 state 路径

配置中的状态目录始终按安装根目录生成：

```toml
[storage]
state_directory = "<InstallRoot>/state/hpcbridge"
```

不能写死开发机路径。

### 8.3 复用已有配置

当前机器已有可用 HPCBridge profile 时，可追加：

```powershell
-HpcBridgeConfig D:\hermes-desktop\hpcbridge\hpcbridge.toml
```

bootstrap 不覆盖该文件，只把它注入 MCP 环境变量。

### 8.4 MCP 配置

```json
{
  "mcpServers": {
    "cae-toolkit": {
      "command": "<venv-python>",
      "args": ["-I", "-m", "cae_toolkit.mcp_server"],
      "env": {
        "HPCBRIDGE_CONFIG": "<hpcbridge-config>"
      }
    }
  }
}
```

CAEToolkit MCP 提供：

- `cae_capabilities`
- `cae_project_info`
- `cae_invoke`

## 9. Skill 分层

### 9.1 普通 Agent

只绑定本次选定的统一 Skill，例如：

```text
CAEToolkit/skills/hpcbridge/SKILL.md
CAEToolkit/skills/pcbmesh/SKILL.md
```

这些 Skill 通过 CAEToolkit 调用对应项目；HPC-only 兼容模式仍只绑定 `hpcbridge`。

### 9.2 高级/开发 Agent

可使用完整版：

```text
HPC/HPCBridge/SKILL.md
```

并直接注册 HPCBridge MCP。

### 9.3 避免重复绑定

同一个普通 Agent 不要同时绑定：

- CAEToolkit `hpcbridge` 包装 Skill
- HPCBridge 完整版 Skill

否则会出现两套入口指令。

包装 Skill 当前版本为 `0.2.1`，已包含：

- HPC 部署探测
- `HPCBRIDGE_CONFIG` 规则
- 工作区外附件复制规则
- cancel/delete `confirmation_token`
- 每 30 分钟监控
- Abaqus `.dat/.sta/.msg` 失败诊断
- ODB 回传
- 不自动重提、取消或改资源

## 10. TeamX 注册逻辑

bootstrap 使用 `multica` CLI 完成：

```text
agent get <agent-id>
agent skills list <agent-id>
skill get <existing-id> --with-content
skill import --on-conflict rename
agent skills set <agent-id> --skill-ids <所选新版本与保留的无关工作区绑定>
agent update <agent-id> --mcp-config-stdin
```

内容一致的现有 Skill 直接复用；需要更新时隔离导入，不改共享内容。所选项目存在不一致的员工私有 Skill、配置被脱敏、禁用状态无法保留或并发变更时停止。不得删除旧 Skill、清空全部绑定或覆盖共享 MCP。员工私有 MCP 使用配置摘要命名，仅追加新条目并保留其它条目；已有旧服务不自动移除。读回验证后才记录注册成功，回执列出实际使用的私有 MCP 名称。

Agent ID 解析顺序：

1. `-AgentId`
2. `MULTICA_AGENT_ID`
3. `TEAMX_AGENT_ID`
4. `CAE_AGENT_ID`
5. `-AgentName` 唯一匹配

如果宿主没有注入身份，Agent 应通过 `multica agent list` 解析自己的唯一名称，并把 `-AgentName` 传给 bootstrap，不能要求用户手工绑定。

## 11. Bootstrap Receipt

通过持久性与部署归属预检后，记录本次执行状态，包括失败阶段：

```text
<InstallRoot>\bootstrap-receipt.json
```

内容包括：

- 仓库路径和提交号
- 安装根目录
- Python 路径
- 是否复用 Python
- 安装的项目
- 加载的 Skill
- Skill ZIP 路径
- HPCBridge 配置路径（仅加载 hpcbridge 时）
- MCP 配置路径
- TeamX Skill ID、员工私有 MCP 名称与 Agent ID
- 验证结果

schema_version=3 区分 in_progress/failed/installed/registered；包含部署归属、真实解释器与模块位置、每个网格项目的 runtime-info、MCP 只读转发结果。needs_configuration 不等于执行就绪，native_execution_verified 保持 false。回执原子写入，不能把旧回执或安装阶段成功冒充当前绑定/运行成功。跨任务必须再次确认其路径存在，任务临时目录的历史回执不能用于持久部署。

Receipt 是安装回执，不是 HPC 作业授权。

## 12. 安全边界

仓库中可以包含：

- 源码
- Skill
- 配置模板
- EHPC 站点覆盖模板
- 安装和 bootstrap 脚本
- MCP 导出和 TeamX 绑定脚本
- 测试和文档

仓库中不得包含：

- 当前机器的私有 `hpcbridge.toml`
- `state/`、SQLite、草稿、日志、outbox
- SSH 私钥、known_hosts、密码、令牌
- 真实 INP、ODB、模型和计算结果

Agent 必须遵守：

- 不自动接受 SSH 未知主机钥。
- 不读取、复制或上传私钥、密码、令牌。
- 不自动覆盖已有私有配置。
- 不删除其它 Skill、MCP 或 Agent 绑定。
- 不安装未请求的其它 CAE 项目。
- 不自动提交、取消或重提 HPC 作业。
- 固定 Tag/Commit，并记录提交号。
- 权限、网络或身份不足时报告准确阻塞点，不伪造成功。

## 13. 幂等与重复执行

bootstrap 重复执行时：

- 不重复创建 venv（除非环境缺失）。
- 不覆盖已有私有配置（包括 HPCBridge 配置）。
- 内容一致的已绑定 Skill 复用；其它版本隔离导入，旧 Skill 记录不删除。
- 员工私有 MCP 同配置复用，不覆盖其它私有条目或共享服务。
- 只调整所选项目的工作区 Skill 引用，保留无关绑定；不支持的私有冲突停止。
- `-ReplaceLegacyDirectHpc` 被拒绝，不再移除旧直连绑定。
- Receipt 每次更新，保留最新真实状态。

## 14. 当前验证状态

当前通用入口支持单 Skill、多 Skill 和全量模式；全量清单为 12 个已登记项目、13 个统一 Skill。测试目录已移除；以下数量及实际安装情况仅为旧实现的历史记录，不构成当前持久部署实现或当前机器状态的验收证据：

- 通用 bootstrap 单元测试：`7 passed`
- 单 Skill 实际安装：`geom-clean`
- 多 Skill 实际安装：`geom-clean + threebar`
- HPCBridge：`267 passed, 1 skipped`
- CAEToolkit：`23 passed`
- HPC-only 独立安装：仅安装 CAEToolkit + HPCBridge，仅构建 `hpcbridge` Skill
- TeamX Skill/MCP 自动绑定
- 当时 HPC Agent 仅绑定 `hpcbridge` 包装 Skill 和 `cae-toolkit` MCP；该历史 HPC-only 环境未安装其它 CAE 项目
- wheel/sdist 包含 bootstrap 脚本和文档
- `cae capabilities` 中 `hpcbridge.available=true`
- `cae run hpcbridge -- runtime-info` 正常返回

未执行或不在本轮声明范围：

- 自动提交、取消或重提 HPC 作业
- 所有项目的生产模型验收
- 每个目标机器上的全量安装复验

## 15. 当前加载能力与可选边界

### 15.1 选择性加载（已实现）

根 bootstrap 支持：

```text
-Skill <skill-id>
-Skills <id1,id2>
-Profile full
```

通过 `projects.toml` 和 Skill manifest 自动解析项目依赖，只安装选定项目并构建选定 Skill。

### 15.2 全量 CAE 加载（已实现）

按 `projects.toml` 安装全部 12 个已登记项目，构建全部 13 个统一 Skill，并注册统一 CAEToolkit MCP。

### 15.3 HPC-only 兼容（保留）

`scripts/bootstrap_hpc.ps1` 与 `-Profile hpc` 继续只安装 CAEToolkit + HPCBridge、只构建并绑定 `hpcbridge`；旧的删除式迁移开关已退役。

### 15.4 Geo_Clean 可选能力边界

`geom-clean` 是 CAEToolkit 已接入的可选几何清理项目，但**不属于当前 HPC-only 默认加载范围**。只有在用户明确选择 `geom-clean` Skill 或启用全量 CAE 加载时，才应安装 `Geo_Clean/` 并构建 `CAEToolkit/skills/geom-clean`。

Geo_Clean 的能力边界：

- **只负责几何相关工作**：STEP/HM 导入与另存、几何检查、清理、修复、封闭面组成体、组件整理/归类、Assembly 核对、保存重载验收及过程文件清理。
- **不负责生产网格**：不划分面网格或体网格，不生成网格交付成果，不提交求解。已有网格仅随组件迁移并保留引用。
- **允许检查性网格操作**：必要时可用 HyperMesh 原始命令创建临时网格，仅用于验证实体是否正确、面是否封闭；不得写入最终交付 HM，不得改变最终几何/网格统计，并在验收后清理。
- **不负责软件许可证等其它任务**：不申请、配置、释放或调度 HyperMesh/SimLab/Abaqus 等许可证，不处理 HPC、后处理或本技能范围之外的 CAE 工作。
- **默认直接输出模式**：接收到 `.stp/.step/.hm` 后先在 runtime/系统临时目录的工作副本上完成修复和验收，通过后在输入目录直接输出一个 HM，不创建时间戳任务文件夹；`.stp/.step` 为 `<stem>.hm`，`.hm` 为 `<stem>-01.hm`，重名递增。`--output-dir` 必须是已存在目录并直接接收文件。
- **显式原地模式**：只有明确要求修改传入 HM 时才使用 `--in-place-hm`；仅接受 `.hm`，不能与 `--output-dir` 同用。全部验收通过后才原子替换原文件，失败或取消保持原文件字节不变。
- **自动修复**：检测到可修复的缺口或游离面后按现有策略自动处理并复检，不增加额外的人工确认门禁；无法可靠修复的问题保留并列入最终报告。
- **执行顺序**：几何修复 → 修复后成体 → 组件归并 → 合并后扫描 → 最终重载验收。合并后不再自动补面或成体，遗留缺陷由最终验收报告。

HPC-only bootstrap 不应因为本文档提到 `geom-clean` 而安装或绑定该 Skill；当前 HPC-only 安装清单和验证结果保持不变。

## 16. Agent 快速操作卡

当用户要求加载本仓库能力时：

1. 阅读 `AGENTS.md`、`BOOTSTRAP.md` 和本文档；HPC-only 请求同时读取 `BOOTSTRAP_HPC.md`。
2. 克隆仓库指定 Tag/Commit。
3. 单个 Skill 运行 `scripts/bootstrap.ps1 -Skill <id>`，多个运行 `-Skills <id1,id2>`，全量运行 `-Profile full`，并追加 `-NonInteractive -Yes`。
4. HPC-only 请求可继续运行 `scripts/bootstrap_hpc.ps1 -NonInteractive -Yes`。
5. 需要 TeamX 绑定时追加 `-RegisterTeamX`，先解析当前 Agent 身份；使用持久安装目录和员工私有 MCP，不删除或覆盖既有共享资源。
6. 读取 `bootstrap-receipt.json`。
7. 核对回执阶段、持久解释器、选定项目可用性与 MCP 转发；网格项目检查只读 `runtime-info`，其它项目依其实际 CLI 支持检查。不得把 needs_configuration 当成执行就绪。
8. 向用户汇报加载的 Skill、项目、MCP 和验证结果。
9. 不自动提交任何 HPC 作业。
