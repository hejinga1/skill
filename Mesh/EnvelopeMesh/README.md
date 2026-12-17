# EnvelopeMesh bridge 0.1.0

独立、可迁移的 HyperMesh 2020 包络六面体网格工程。核心 API/CLI 仅依赖 Python 标准库；stdio MCP 和 Hermes 薄适配器共用同一套 10 工具契约。不依赖 Hermes、Geom-Clean 或原 PluginResourcePack 目录。

**重要：真实 HyperMesh 端到端验收尚未完成。离线测试与 MCP 可调用，不表示网格已生产可用。发布前还需确认原算法授权，见 `PUBLISHING.md`。**

## 算法与边界

保留原 `envelope.tcl` 的两条无 UI 网格路径。默认斜器件适配（`adapt_oblique=true`、`orientation=auto`）：对源点云（实体边线顶点 + 每条边 129 个采样点）做 XY 凸包，求最小面积旋转矩形，角度归一化到 (-45,45]、面积并列取 |angle| 较小者，Z 范围取原生包围盒，再在旋转局部坐标系内用 `*createnode`、`*createlist nodes`、`*createelement 208` 生成结构化 Hex8 网格。`adapt_oblique=false` 或 `orientation=axis` 时走轴对齐路径：沿最短边切 `min_layers` 片，逐片 `*solidblock` + `solidmap`，`*equivalence` 缝合后移入目标组件并删除临时组件。原文件摘要与抽取说明见 `src/envelopemesh/native/provenance.json`。

- Windows、Python 3.11+、HyperMesh 2020 / hmbatch.exe。
- `components` 模式按整个组件取包络源，`solids` 模式按每个实体取包络源；斜器件适配只绕全局 Z 轴旋转。
- 目标组件当前不得已有单元（实体与引用保留），并拒绝 `_envTmp*` 残留工作组件。
- 不支持 STEP 导入、几何修复、SimLab、Abaqus 或提交求解。
- 尺寸遵循模型原坐标单位，不推断或转换为毫米。
- 默认 `mesh_size=0.5`、`mesh_min_size=0.025`、`jacobian=0.7`、`min_layers=2`、`orientation=auto`、`angle=0.0`、`adapt_oblique=true`；`min_layers` 恢复为 1..1000。
- `orientation` 可选 `auto`（自动求最小面积旋转矩形）、`axis`（强制轴对齐）或 `angle`（使用 `angle` 度数）。

## 安装与迁移

```powershell
python scripts/install.py
& .\.venv\Scripts\envelopemesh.exe runtime-info
```

也可在指定 Python 环境安装源码或 wheel：

```powershell
python -m pip install ".[mcp,test]"
```

路径优先级：单次 `hypermesh_path` > `ENVELOPEMESH_HYPERMESH_PATH` > 配置文件。不内置开发机安装路径。`runtime-info` 仅查看配置与文件存在，不启动软件或检测许可证。

## 使用流程

先 inspect 核实组件/实体范围与已有单元，再 plan 展示输入/输出/参数并取得本次确认。

```powershell
envelopemesh inspect --input C:\models\part.hm --components "ENV_A,ENV_B" --wait
envelopemesh plan --input C:\models\part.hm --components "ENV_A,ENV_B" --output C:\models\part-env.hm > plan.json
# 实体模式：envelopemesh plan --input C:\models\part.hm --mode solids --solids 101,102 --output C:\models\part-env.hm
# 用户确认该计划后才执行：
envelopemesh run --plan plan.json --confirmed --wait
```

`run` 不带 `--wait` 时立即返回 `queued/job_id`；后台 worker 独立执行。stdout 为单个 JSON 对象，原生日志写作业目录。

```powershell
envelopemesh status <job_id>
envelopemesh result <job_id>
envelopemesh log <job_id> --lines 100
envelopemesh cancel <job_id>
envelopemesh retry <job_id> --confirmed --wait
envelopemesh jobs
envelopemesh tools
```

## 部分成功

默认仍为全有或全无：任一目标失败且未显式允许部分成功时，整批不发布。使用 `plan --allow-partial` 后：

- 每个目标独立执行，返回 `target_results`，包含 `target`、`component`、`status` 和失败时的 `error`。
- 失败目标新增的单元、节点、实体和临时组件会被清理；清理失败则整批失败。
- 只要存在失败目标，就不发布 partial HM；结果为 `status=partial`、`meshing_status=partial`、`validation_status=passed_for_successful_targets`、`validation_passed=true`、`solver_ready=false`，并返回最近一个已验收的上一步 HM（无则原输入）。
- 所有目标失败时同样返回回退 HM。partial 不可 retry；需要重新规划未完成目标。

## API / MCP / Agent 接入

```python
from envelopemesh.api import API
api = API(home=r"C:\tools\EnvelopeMesh")
planned = api.call("envelopemesh_plan", {
    "input_path": r"C:\models\part.hm",
    "component_names": ["ENV_A", "ENV_B"],
    "output_path": r"C:\models\part-env.hm",
    "allow_partial": True,
})
# 展示 planned['plan'] 并得到针对该计划的确认后：
# queued = api.call('envelopemesh_run', {'plan': planned['plan'], 'confirmed': True})
```

标准 MCP 命令为包环境 Python `-m envelopemesh.mcp_server --home <数据目录> --transport stdio`。安装器生成 `mcp.connection.json`，模板见 `mcp.connection.example.json`。其它 Agent 接入先读 [`docs/INTEGRATION.md`](docs/INTEGRATION.md)。

## 任务、验收和恢复

输入、计划、参数、软件配置与代码摘要在提交时冻结。默认作业库和日志在 `.runtime/`，输出必须是新文件，已存在即拒绝。

同一 runtime 的 API/CLI/MCP/plugin 共享 SQLite 与 OS 文件锁，原生执行串行。取消、超时与 worker 中断不会发布输出；重试要求再次确认、相同输入/代码和冻结配置。partial 是终态，但不能 retry。

必要验收：目标均为 Hex8（config 208）、Jacobian 阈值、正体积、重复连接、闭合/非流形边界、目标包围盒与记录一致、网格体积与包围盒体积比在 1% 内、原模型结构/引用快照不变、除目标组件新单元及其节点外无新增实体、无 `_envTmp*` 残留；第二个 HyperMesh 进程独立重载复验，失败不发布模型。该范围不等于全模型体积或求解就绪。

**仅 `job_result.result.success=true`、`status=completed`、`validation_status=passed`、`validation_passed=true` 且含 `output_path` 时才能交付完整结果。** partial 必须按上述部分成功语义单独报告。`solver_ready=false`。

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
