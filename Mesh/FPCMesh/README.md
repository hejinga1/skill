# FPCMesh bridge 0.1.0

独立、可安装的 HyperMesh FPC 薄壁件网格工程。核心 API/CLI 仅依赖 Python 标准库；可选 stdio MCP 和 Hermes 薄适配器共用同一套 10 工具契约。不依赖 Hermes、Geom-Clean 或原 PluginResourcePack 目录。

**重要：真实 HyperMesh 端到端验收尚未完成。离线测试与 MCP 可调用，不表示网格已生产可用。发布前还需确认原算法授权，见 `PUBLISHING.md`。**

## 算法与边界

保留原 `fpcmesh.tcl` 无 UI 算法：薄壁料厚识别 → 复制实体到 `tempfpc` 工作区并只保留上表面 → 内部连接线/圆弧硬点 → 逐面 tria→quad→质量优化 → 按料厚 `*elemoffset` 拉伸 Hex8 并放回原实体组件。原文件摘要与抽取说明见 `src/fpcmesh/native/provenance.json`。

- Windows、Python 3.11+、有许可证的 HyperMesh 2020 / hmbatch.exe。
- 输入为含薄壁实体的 `.hm`；目标组件必须有实体、且当前没有单元。
- 不支持 STEP 导入、几何修复、SimLab 或求解提交。
- 尺寸遵循模型原坐标单位，不推断或强制转换为毫米。
- 默认 `mesh_size=0.5`、`mesh_min_size=0.05`、`jacobian=0.7`、`thick_layers=1`、四边形 135/45 度、三角形 120/20 度。
- 拒绝已有 `tempfpc`、`tempfpcsolid` 或 `FPC_FAILED_*` 组件，避免与上一轮工作区/诊断结果混淆；也拒绝已有单元的目标组件。

## 安装与迁移

```powershell
python scripts/install.py
& .\.venv\Scripts\fpcmesh.exe runtime-info
```

也可在指定 Python 环境安装源码或 wheel：

```powershell
python -m pip install ".[mcp,test]"
```

仅 API/CLI 使用可安装 `.`，不需要第三方运行依赖。迁移时交付源码或 wheel，不复制虚拟环境和运行状态；目标机器重新安装并配置 `config.toml`：

```toml
[software]
hypermesh_path = 'C:\Altair\hwdesktop\hm\bin\win64\hmbatch.exe'
```

路径优先级：单次调用 `hypermesh_path` > `FPCMESH_HYPERMESH_PATH` > 配置文件。不内置开发机安装路径。`runtime-info` 仅查看配置与文件存在，不启动软件或检测许可证。

## 使用流程

先 inspect 核实组件，再 plan 展示输入/输出/参数并取得本次确认。plan 只做文件、参数和路径校验，不是几何预检。

```powershell
fpcmesh inspect --input C:\models\fpc.hm --components "FPC_A,FPC_B" --wait
fpcmesh plan --input C:\models\fpc.hm --components "FPC_A,FPC_B" --output C:\models\fpc-new.hm > plan.json
# 用户确认该计划后才执行：
fpcmesh run --plan plan.json --confirmed --wait
```

`run` 不带 `--wait` 时立即返回 `queued/job_id`；后台 worker 独立执行。stdout 为单个 JSON 对象，原生日志写作业目录。`--wait` 仅是客户端等待，关闭客户端不自动取消已提交作业。

```powershell
fpcmesh status <job_id>
fpcmesh result <job_id>
fpcmesh log <job_id> --lines 100
fpcmesh cancel <job_id>
fpcmesh retry <job_id> --confirmed --wait
fpcmesh jobs
fpcmesh tools
```

## API / MCP / Agent 接入

```python
from fpcmesh.api import API
api = API(home=r"C:\tools\FPCMesh")
planned = api.call("fpcmesh_plan", {
    "input_path": r"C:\models\fpc.hm",
    "component_names": ["FPC_A"],
    "output_path": r"C:\models\fpc-new.hm",
})
# 展示 planned['plan'] 并得到针对该计划的确认后：
# queued = api.call('fpcmesh_run', {'plan': planned['plan'], 'confirmed': True})
```

标准 MCP 命令为包环境 Python `-m fpcmesh.mcp_server --home <数据目录> --transport stdio`。安装器生成 `mcp.connection.json`，模板见 `mcp.connection.example.json`。其它 Agent 接入先读 [`docs/INTEGRATION.md`](docs/INTEGRATION.md)。

Hermes 插件在 `integrations/hermes/adapter/`，是可选示例；同一 profile 选择 MCP 或插件之一。不自动修改 Hermes 配置或重启 Gateway。

## 任务、验收和恢复

输入、计划、参数、软件配置与代码摘要在提交时冻结。默认作业库和日志在 `.runtime/`，输出位置由用户计划显式指定，且父目录需存在；输出必须是新文件，已存在即拒绝。

同一 runtime 的 API/CLI/MCP/plugin 共享 SQLite 与 OS 文件锁，原生执行串行。只清理本作业记录的 PID/启动身份；清理失败阻止后续原生运行。无主作业使用 300 秒启动租约识别中断。重试要求再次确认、相同输入/代码和冻结配置，从原始副本完整重跑，不复用跨会话 Tcl 中间状态。

必要验收：目标组件内 Hex8（config 208）、Jacobian 阈值、正体积、重复连接、非空/闭合外边界、单元数按厚度层数整除、网格/几何体积比 ±2%、原圆弧至少 3 个内部硬点与 4 段、原模型实体/几何/引用快照不变、除目标组件新单元及其节点外无新增实体；第二个 HyperMesh 进程独立重载复验，失败不发布模型。该范围不等于全模型空间厚度分析或求解就绪。

**仅 `job_result.result.success=true`、`status=completed`、`validation_status=passed`、`validation_passed=true` 且含 `output_path` 时才能交付。查询工具外层 success 只表示查询成功。** `solver_ready=false`：不自动保证分析卡片、材料参数及所有求解引用可用。

## 本地验证

```powershell
$env:PYTHONPATH = 'src'
python -m pytest tests -q -p no:cacheprovider
python scripts/verify-mcp.py
python -m pip wheel . --no-deps --wheel-dir dist
python scripts/verify-wheel.py
python scripts/verify-portability.py
```

测试不依赖原脚本本机路径，不启动真实 CAE。验收范围及缺失项见 `docs/VERIFICATION.md`。
