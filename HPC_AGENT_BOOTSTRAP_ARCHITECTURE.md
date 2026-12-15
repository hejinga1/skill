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
- 只构建选定 Skill ZIP；
- 注册一个 `cae-toolkit` MCP；
- 只绑定选定 Skill 到当前 Agent；
- 生成 `bootstrap-receipt.json`。

`scripts/bootstrap_hpc.ps1` 保留为兼容入口，等价于 `-Skill hpcbridge`。下文 HPC 专属细节继续适用。

## 1. 文档目的

本文档说明 CAE Agent Toolkit 仓库如何让数字员工在只获得仓库地址的情况下，自主完成代码安装、Skill 加载、MCP 注册、Agent 绑定和验证。

当前已实现的范围是 **HPC-only 自主加载**：

- 只安装 CAEToolkit 和 HPCBridge。
- 只构建、导入和绑定 `hpcbridge` Skill。
- 不安装其它 CAE 项目。
- 不修改其它 Agent 的 Skill/MCP 绑定。
- 不自动提交、取消或重提 HPC 作业。

全量 CAE 加载和任意 Skill 的选择性加载可以按同一架构扩展，但当前代码入口只固定加载 HPC。

## 2. 总要求

最终用户体验目标：

```text
用户提供仓库地址
      ↓
Agent 自行克隆仓库
      ↓
Agent 自行运行 bootstrap
      ↓
自动安装 CAEToolkit + HPCBridge
      ↓
自动构建 hpcbridge Skill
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
├── scripts/bootstrap_hpc.ps1 HPC-only Agent 入口
├── AGENTS.md                 Agent 操作规则
├── BOOTSTRAP_HPC.md          HPC-only 详细操作说明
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
HPCBridge Python 包
   ↓
SSH / Slurm / Abaqus
```

普通数字员工只依赖 CAEToolkit：

```text
cae capabilities
cae run hpcbridge -- runtime-info
cae_invoke(project_id="hpcbridge", arguments=[...])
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

不能只上传 `CAEToolkit/`，因为项目安装器需要按仓库根目录解析 HPCBridge 等兄弟项目。

## 5. 加载模式

### 5.1 全量模式

```powershell
powershell -File scripts/bootstrap.ps1 -Profile full -NonInteractive -Yes
```

安装全部七个项目，构建全部八个 Skill。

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
powershell -File scripts/bootstrap.ps1 -Skills hpcbridge,stiffness-post -NonInteractive -Yes
powershell -File scripts/bootstrap.ps1 -Profile full -NonInteractive -Yes
```

Skill 与项目依赖通过 `projects.toml` 和 Skill manifest 解析，只安装选定 Skill 依赖的项目。

## 6. HPC-only 自主加载流程

### 6.1 Agent 收到请求

用户示例：

```text
加载这个仓库的 HPC 能力：
https://git.example.com/cae/CAE-Agent-Toolkit.git
```

Agent 读取根目录 `AGENTS.md` 和 `BOOTSTRAP_HPC.md`，自行执行后续步骤。

### 6.2 克隆仓库

Agent 优先克隆用户指定的 Release Tag/Commit：

```powershell
git clone <repo-url> <workspace>\.tools\CAE-Agent-Toolkit
git -C <workspace>\.tools\CAE-Agent-Toolkit checkout <tag-or-commit>
```

### 6.3 运行 bootstrap

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File `
  <repo>\scripts\bootstrap_hpc.ps1 `
  -SourceRoot <repo> `
  -InstallRoot "$env:LOCALAPPDATA\CAEToolkit\HPC" `
  -NonInteractive -Yes
```

### 6.4 TeamX 自动绑定

```powershell
powershell -File scripts\bootstrap_hpc.ps1 `
  -NonInteractive -Yes `
  -RegisterTeamX `
  -AgentId <current-agent-id>
```

旧直连模式迁移：

```powershell
-ReplaceLegacyDirectHpc
```

该开关只移除旧 agent-owned `hpcbridge` Skill 和旧直连 `hpcbridge` MCP 绑定，不删除 workspace MCP 服务，也不影响其它 Skill。

### 6.5 自动验证

bootstrap 自动验证：

- `cae capabilities` 中 `hpcbridge.available=true`
- `cae run hpcbridge -- runtime-info` 可执行
- HPCBridge 配置和 state 已生成
- CAEToolkit MCP 配置包含 `HPCBRIDGE_CONFIG`
- Skill ZIP 只包含 `hpcbridge`
- TeamX Skill/MCP 绑定成功（如启用）

## 7. Bootstrap 实现

### 7.1 入口文件

```text
scripts/bootstrap_hpc.ps1
HPC/HPCBridge/scripts/agent_bootstrap_hpc.ps1
HPC/HPCBridge/scripts/agent_bootstrap_hpc.py
```

PowerShell 负责 Windows 参数转发，Python 负责实际安装、配置生成、Skill 构建、MCP 导出和 TeamX 注册。

### 7.2 Python 环境策略

bootstrap 按以下顺序选择 Python：

1. 显式 `-PythonPath`
2. `py -3`
3. `python`

环境策略：

1. 当前 Python 已具备 `mcp` 和 `psutil` 时直接复用，避免联网。
2. 否则创建独立 venv 并安装依赖。
3. 离线环境可使用：
   - `-Wheelhouse <wheel-dir>`
   - `-NoDeps`（依赖已满足时）
   - `-ReusePython`（强制复用当前 Python）

### 7.3 仅安装 HPC 依赖

bootstrap 只执行：

```text
pip install <repo>/CAEToolkit[mcp]
pip install <repo>/HPC/HPCBridge
```

不会安装：

- `geom-clean`
- `tet-mesh-opt`
- `glassmesh`
- `threebar`
- `stiffness-post`
- `hypermesh-expert`

### 7.4 仅构建 hpcbridge Skill

bootstrap 调用 CAEToolkit 的 Skill 构建接口，只处理：

```text
CAEToolkit/skills/hpcbridge
```

输出示例：

```text
<InstallRoot>\skills\hpcbridge-0.2.1.zip
```

## 8. 配置与状态

### 8.1 默认生成

```text
<InstallRoot>\config\hpcbridge.toml
<InstallRoot>\state\hpcbridge\
<InstallRoot>\mcp\cae-toolkit.json
<InstallRoot>\skills\hpcbridge-0.2.1.zip
<InstallRoot>\bootstrap-receipt.json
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
      "args": ["-m", "cae_toolkit.mcp_server"],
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

只绑定：

```text
CAEToolkit/skills/hpcbridge/SKILL.md
```

该 Skill 通过 CAEToolkit 调用 HPCBridge。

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
skill import --on-conflict overwrite
workspace mcp add/update cae-toolkit
agent skills add <agent-id> --skill-ids <skill-id>
agent mcp add <agent-id> <mcp-server-id>
```

Agent ID 解析顺序：

1. `-AgentId`
2. `MULTICA_AGENT_ID`
3. `TEAMX_AGENT_ID`
4. `CAE_AGENT_ID`
5. `-AgentName` 唯一匹配

如果宿主没有注入身份，Agent 应通过 `multica agent list` 解析自己的唯一名称，并把 `-AgentName` 传给 bootstrap，不能要求用户手工绑定。

## 11. Bootstrap Receipt

每次成功执行生成：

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
- HPCBridge 配置路径
- MCP 配置路径
- TeamX Skill/MCP/Agent ID
- 验证结果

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
- 不覆盖已有 HPCBridge 私有配置。
- Skill 使用 `overwrite` 更新同一 ID。
- MCP 使用 `update` 更新同一服务。
- Agent 绑定使用 `add`，不替换其它绑定。
- 只有显式 `-ReplaceLegacyDirectHpc` 才移除旧直连 HPC 绑定。
- Receipt 每次更新，保留最新真实状态。

## 14. 当前验证状态

已通过：

- 通用 bootstrap 单元测试：`7 passed`
- 单 Skill 实际安装：`geom-clean`
- 多 Skill 实际安装：`geom-clean + threebar`
- 全量模式实际安装与 Skill 构建：7 个项目、8 个 Skill
- HPCBridge：`267 passed, 1 skipped`
- CAEToolkit：`23 passed`
- HPC-only 独立安装
- 仅安装 CAEToolkit + HPCBridge
- 仅构建 `hpcbridge` Skill
- TeamX Skill/MCP 自动绑定
- 当前 HPC Agent 仅绑定 `hpcbridge` 包装 Skill 和 `cae-toolkit` MCP
- 其它 CAE 项目均未安装
- wheel/sdist 包含 bootstrap 脚本和文档
- `cae capabilities` 中 `hpcbridge.available=true`
- `cae run hpcbridge -- runtime-info` 正常返回

未执行：

- 自动提交 HPC 作业
- 自动取消或重提作业
- 其它 CAE 项目的全量加载
- 任意 Skill 的选择性加载扩展

## 15. 后续扩展

### 15.1 任意 Skill 选择

在根 bootstrap 增加：

```text
-Skill <skill-id>
-Skills <id1,id2>
-Profile full
```

通过 `projects.toml` 和 Skill manifest 自动解析项目依赖。

### 15.2 全量 CAE 加载

按 `projects.toml` 安装全部项目，构建全部 Skill，并注册统一 CAEToolkit MCP。

### 15.3 中央仓库分发

使用固定 Release Tag、SHA-256 清单和可选签名，禁止直接执行未固定的远程脚本。

### 15.4 Geo_Clean 可选能力边界

`geom-clean` 是 CAEToolkit 已接入的可选几何清理项目，但**不属于当前 HPC-only 默认加载范围**。只有在用户明确选择 `geom-clean` Skill 或启用全量 CAE 加载时，才应安装 `Geo_Clean/` 并构建 `CAEToolkit/skills/geom-clean`。

Geo_Clean 的能力边界：

- **只负责几何相关工作**：STEP/HM 导入与另存、几何检查、清理、修复、封闭面组成体、组件整理/归类、Assembly 核对、保存重载验收及过程文件清理。
- **不负责生产网格**：不划分面网格或体网格，不生成网格交付成果，不提交求解。已有网格仅随组件迁移并保留引用。
- **允许检查性网格操作**：必要时可用 HyperMesh 原始命令创建临时网格，仅用于验证实体是否正确、面是否封闭；不得写入最终交付 HM，不得改变最终几何/网格统计，并在验收后清理。
- **不负责软件许可证等其它任务**：不申请、配置、释放或调度 HyperMesh/SimLab/Abaqus 等许可证，不处理 HPC、后处理或本技能范围之外的 CAE 工作。
- **默认另存模式**：接收到 `.stp/.step/.hm` 后先另存工作 HM，几何修复和验收均在副本上进行；默认只保留最终工作 HM。
- **显式原地模式**：只有明确要求修改传入 HM 时才使用 `--in-place-hm`；仅接受 `.hm`，不能与 `--output-dir` 同用。全部验收通过后才原子替换原文件，失败或取消保持原文件字节不变。
- **自动修复**：检测到可修复的缺口或游离面后按现有策略自动处理并复检，不增加额外的人工确认门禁；无法可靠修复的问题保留并列入最终报告。
- **执行顺序**：几何修复 → 修复后成体 → 组件归并 → 合并后扫描 → 最终重载验收。合并后不再自动补面或成体，遗留缺陷由最终验收报告。

HPC-only bootstrap 不应因为本文档提到 `geom-clean` 而安装或绑定该 Skill；当前 HPC-only 安装清单和验证结果保持不变。

## 16. Agent 快速操作卡

当用户要求“加载这个仓库的 HPC 能力”时：

1. 阅读 `AGENTS.md`、`BOOTSTRAP_HPC.md` 和本文档。
2. 克隆仓库指定 Tag/Commit。
3. 运行：
   ```powershell
   powershell -File scripts/bootstrap_hpc.ps1 -NonInteractive -Yes
   ```
4. 需要 TeamX 绑定时追加：
   ```powershell
   -RegisterTeamX -AgentId <current-agent-id>
   ```
5. 旧直连模式迁移追加：
   ```powershell
   -ReplaceLegacyDirectHpc
   ```
6. 读取 `bootstrap-receipt.json`。
7. 验证 `cae capabilities` 和 `cae run hpcbridge -- runtime-info`。
8. 向用户汇报加载的 Skill、项目、MCP 和验证结果。
9. 不自动提交任何 HPC 作业。
