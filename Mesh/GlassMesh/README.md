# GlassMesh bridge 0.2.1

本地CI/交付文档修订，未发布；标准构建和隔离安装由GitLab CI执行，见[docs/GITLAB.md](docs/GITLAB.md)。内置 core 已按原始 `Glassmesh.tcl` 源同步，当前仅完成离线验证，摘要见 `src/glassmesh/native/provenance.json`。

独立、可安装的 HyperMesh 玻璃网格工程。核心 API/CLI 仅依赖 Python 标准库；可选 stdio MCP 和 Hermes 薄适配器共用同一套 10 工具契约。不依赖 Hermes、Geom-Clean 或原 PluginResourcePack 目录。

**历史验收记录（不代表当前源同步 core）：旧 0.2.1 core 曾在 Windows HyperMesh 2020 上用细分玻璃模型（TX1120-LCM）完成一次端到端验收：168600 个 Hex8，`dispatch run` 与 `dispatch validate` 均通过。本次源同步 core 尚未重新实机验收；发布前仍需确认原算法授权，见 `PUBLISHING.md`。**

## 指定原脚本（必须遵守）

唯一算法依据为指定来源标识 `PluginResourcePack/Mesh/Glassmesh.tcl`（相对标识，不是运行时路径；原文件位置由用户/部署配置提供）。保留 212 个非 GUI 过程的原始参数与函数体，SHA-256 为 `01a67f198008f0a8b893548fd816dd91c8809b7515901db14f36dda92a6b2c26`，源指纹见 `src/glassmesh/native/source_contract.json`。

run 直接调用原 `generateGlassMesh`，按 `partitionGlass` → `addCornerHardPoints` → `meshGlassFaces` → `finishGlassMesh` 执行；不由适配器重排步骤。driver 复现原自动按钮的前置保存与 `withPerfOptions { generateGlassMesh }` 调用，并通过原 `normalizeGlassCompName` 处理组件命名。默认 `corner_arc_factor=1.1`，与原命名空间和 reset 默认值一致，取消原适配层的 1.2 覆盖。原 GUI 回调不作为公共工具；协议、HM 隔离、保存/重载验收、失败回退和清理在外层完成。

## 算法与边界

Glassmesh 无 UI 算法：九宫格实体切分 → 接缝抑制 → 二次 9→17 区域切割 → 四角/缺口硬点 → 表面网格与角区 Mapping → 上下壳投影 → 厚度方向 Hex8 实体网格 → 14 个集合与最终审计。core 由原始 `Glassmesh.tcl` 源同步并移除 GUI/Tk 入口，摘要见 `src/glassmesh/native/provenance.json`。

### 与原始 Glassmesh.tcl 的能力边界

原始脚本还包含手动分阶段、人工面网格/冷重载恢复、`bandPolicy` 外部策略和四类诊断报告。当前 portable 10 工具契约只暴露单实体自动全流程；二次 9→17 切割与角区 Mapping 已包含在 core 并自动执行，但没有独立公共工具。公共 API 也未暴露分阶段、恢复、策略覆盖或诊断报告。需要这些独立能力时应停止 portable 流程，转入独立的原生 HyperMesh/脚本处理与验收，不得把内部 Tcl 过程表述为 MCP 已支持。完整映射见 [`SKILL.md`](SKILL.md)。

- Windows、Python 3.11+、HyperMesh 2020 / hmbatch.exe。
- 输入为单块、未切分、未网格化的玻璃 `.hm`，需具备原脚本九宫格切分所用的圆角边界及圆弧/直线切点；普通方块不等同于适用玻璃模型。不支持 STEP 导入、几何修复、SimLab 或求解提交。
- 尺寸遵循模型原坐标单位，不推断或强制转换为毫米。
- 原算法内部命名依赖 `TP-LENS-R-<material>`；执行时按原 `normalizeGlassCompName` 规则改名，命名冲突或改名失败时保留原脚本的提示与回退行为。
- 需要 HyperMesh 安装自带 Abaqus explicit 模板；driver 在原生运行时从 `TEMPLATES_DIR` 解析模板并写入本次作业临时 `hypermesh.ini`，不随包携带机器路径。旧 `hypermesh.ini` 仍可作为覆盖配置。
- 既有空涂层组件 `TP-LENS-M-<material>`、旧目标集合和 `tempcomp` 视为本任务拥有的可变对象，可在冻结副本内清理或重建，不修改源 HM；涂层组件若已有非空单元，仍可能触发最终集合精确划分验收失败。

## 安装与迁移

```powershell
python scripts/install.py
& .\.venv\Scripts\glassmesh.exe runtime-info
```

也可在指定 Python 环境安装源码或 wheel：

```powershell
python -m pip install ".[mcp,test]"
```

仅 API/CLI 使用可安装 `.`，不需要第三方运行依赖。迁移时交付源码或 wheel，不复制虚拟环境和运行状态；目标机器重新安装并配置 `config.toml`：

```toml
[software]
hypermesh_path = '<执行机上的 hmbatch.exe 绝对路径>'
```

路径优先级：单次调用 `hypermesh_path` > `GLASSMESH_HYPERMESH_PATH` > 配置文件。不内置开发机安装路径。`runtime-info` 仅查看配置与文件存在，不启动软件或检测许可证。

## 使用流程

先 inspect 核实组件，再 plan 展示输入/输出/参数并取得本次确认。plan 只做文件、参数和路径校验，不是几何预检。

```powershell
glassmesh inspect --input <input.hm> --component TP-LENS-R-CG5 --wait
glassmesh plan --input <input.hm> --component TP-LENS-R-CG5 --output <new-output.hm> > plan.json
# 用户确认该计划后才执行：
glassmesh run --plan plan.json --confirmed --wait
```

`run` 不带 `--wait` 时立即返回 `queued/job_id`；后台 worker 独立执行。stdout 为单个 JSON 对象，原生日志写作业目录。`--wait` 仅是客户端等待，关闭客户端不自动取消已提交作业。

```powershell
glassmesh status <job_id>
glassmesh result <job_id>
glassmesh log <job_id> --lines 100
glassmesh cancel <job_id>
glassmesh retry <job_id> --confirmed --wait
glassmesh jobs
glassmesh tools
```

`job_log` 只提供任务存活期间的日志尾部；任务进入终态并完成清理后，日志文件不再保留。

## API / MCP / Agent 接入

```python
from glassmesh.api import API
api = API(home=r"<数据目录>")
planned = api.call("glassmesh_plan", {
    "input_path": r"<执行机上的 glass.hm>",
    "component_name": "TP-LENS-R-CG5",
    "output_path": r"<执行机上的 glass-new.hm>",
})
# 展示 planned['plan'] 并得到针对该计划的确认后：
# queued = api.call('glassmesh_run', {'plan': planned['plan'], 'confirmed': True})
```

标准 MCP 命令为包环境 Python `-m glassmesh.mcp_server --home <数据目录> --transport stdio`。安装器生成 `mcp.connection.json`，模板见 `mcp.connection.example.json`。其它 Agent 接入先读 [`docs/INTEGRATION.md`](docs/INTEGRATION.md)。

Hermes 插件在 `integrations/hermes/adapter/`，是可选示例；同一 profile 选择 MCP 或插件之一。不自动修改 Hermes 配置或重启 Gateway。

## 任务、验收和恢复

输入、计划、参数、软件配置与代码摘要在提交时冻结。默认作业库和日志在 `.runtime/`，输出位置由用户计划显式指定，且父目录需存在；`output_directory` 仅供接入方读取默认成果根目录，不会自动替用户选择/创建已确认输出。

同一 runtime 的 API/CLI/MCP/plugin 共享 SQLite 与 OS 文件锁，原生执行串行。只清理本作业记录的 PID/启动身份；清理失败阻止后续原生运行。无主作业使用 300 秒启动租约识别中断。重试要求再次确认、相同输入/代码和冻结配置，从原始副本完整重跑，不复用跨会话 Tcl 中间状态。

成功、失败、取消和中断终态都会删除任务目录中的冻结输入、临时脚本、日志、报告、基线、验收快照和发布临时文件；输出目录只保留计划指定的一个 HM。queued 取消立即清理，running/中断任务先确认所属进程退出再清理。runtime 仅保留 `jobs.sqlite3` 与 `native.lock`，用于状态查询和并发串行，不作为成果文件。

必要验收包括 Hex8、Jacobian 阈值、正体积、最短边、重复连接、非空/闭合外边界、集合引用及原模型结构/引用快照；第二个 HyperMesh 进程独立重载复验，失败不发布模型。层数检查为数量整除与原算法数量校验，不等于全模型空间厚度分析。

**仅 `job_result.result.success=true`、`status=completed`、`validation_status=passed`、`validation_passed=true` 且含 `output_path` 时才能交付。查询工具外层 success 只表示查询成功。** `solver_ready=false`：不自动保证分析卡片、材料参数及所有求解引用可用。

## 本地验证

```powershell
$env:PYTHONPATH = 'src'
python -m pytest tests -q -p no:cacheprovider
python scripts/verify-mcp.py
# --no-build-isolation 要求当前环境已安装构建工具：
python -m pip install "setuptools>=68" wheel
python -m pip wheel . --no-deps --no-build-isolation --wheel-dir dist
python scripts/verify-wheel.py
python scripts/verify-portability.py
```

测试不依赖原脚本本机路径，不启动真实 CAE。验收范围及缺失项见 `docs/VERIFICATION.md`。0.2.0 接口变更见 `CHANGELOG.md`。
