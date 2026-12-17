# ScrewMesh bridge 0.1.0

独立、可安装的 HyperMesh 螺丝六面体与可选结构件四面体网格工程。核心 API/CLI 仅依赖 Python 标准库；可选 stdio MCP 和 Hermes 薄适配器共用同一套 10 工具契约。不依赖 Hermes、Geom-Clean 或原 PluginResourcePack 目录。

**重要：真实 HyperMesh 端到端验收尚未完成。离线测试与 MCP 可调用，不表示网格已生产可用。发布前还需确认原算法授权，见 `PUBLISHING.md`。**

## 指定原脚本（必须遵守）

唯一算法依据为指定来源标识 `PluginResourcePack/Mesh/Screwmesh.tcl`（相对标识，不是运行时路径；原文件位置由用户/部署配置提供）。保留 21 个非 GUI 网格过程的原始参数与函数体，SHA-256 为 `3a6b9c5f5707f4e226bac58cf76cd2a6a3ce28d7b03d8cf1a371007a8041143d`，源指纹见 `src/screwmesh/native/source_contract.json`；不再修改原圆识别或 `nodecleartempmark` 行为来让测试通过。

螺丝主流程直接调用原 `GenScrewAndHole` 处理全部螺丝与结构件列表；结构件阶段直接调用原 `ScrewMesh`，保留固定 30 孔分段、原 INP 交换及连续两次 `inpclean.bat`。原 GUI 的选择、面板、保存回调不作为公共工具执行。隔离 HM、协议、独立验收、失败回退和清理位于算法外层；验收失败不改变原算法。

## 算法与边界

保留原 `Screwmesh.tcl` 无 UI 六面体算法：从螺丝组件的圆柱面/线识别螺栓（半径聚类、帽区、螺柱、螺纹外径），逐颗程序化生成帽部与杆部 Hex8，带 Jacobian 修复循环；可选提供结构件组件，用孔圆硬点角度对齐螺丝参考方向。原文件摘要与抽取说明见 `src/screwmesh/native/provenance.json`。

**严格按原脚本识别与轴向逻辑**：仅处理近似 ±Z 轴（法向容差约 0.05）的圆柱，不支持任意轴向、斜螺丝或斜孔适配。`adapt_oblique` 不是公共参数。

原脚本的 `ScrewMesh` 四面体修复流程已通过 `stage=structure_tet` 适配恢复；配置 SimLab `-auto` 启动器、兼容的 meshopt 与 input-clean 脚本后，执行结构件四面体划分、Abaqus INP 交换、外部优化/清理、重新导入与独立 Tet4/Tet10 重载验收。未配置 SimLab 时只执行原 Hex8 路径。

- Windows、Python 3.11+、HyperMesh 2020 / hmbatch.exe。
- `screws` 阶段输入为含螺丝圆柱几何的 `.hm`；`structure_tet` 阶段只要求指定结构件组件。螺丝组件与结构件组件当前都不得已有单元。
- 螺丝/结构组件列表必须互斥；严格沿用原脚本的近似 ±Z 轴识别，不支持任意轴向、斜螺丝或斜孔适配。
- 不支持 STEP 导入、几何修复或 Abaqus 提交；结构件体网格仅在显式 `structure_tet` 且 SimLab 配置完整时执行。
- 尺寸遵循模型原坐标单位，不推断为毫米。
- 默认 `mesh_size=0.5`、`mesh_min_size=0.025`、`jacobian=0.7`、`head_layers=1`、`collapse=0.1`、`holnum=8`。
- `head_layers` 是螺帽轴向层数，默认 1 层；仍接受用户显式设置 1..50。原 Tcl 过程的签名默认值 2 保持不变，但公共 API/CLI/MCP 计划总会显式传入 `head_layers`，因此默认执行一层。
- 不提供 `adapt_oblique` 参数，也不执行任意轴向或斜孔扩展。
- 核心 Jacobian 修复门槛固定 0.7；验收 `jacobian` 参数高于 0.7 时可能正确失败。

## 安装与迁移

```powershell
python scripts/install.py
& .\.venv\Scripts\screwmesh.exe runtime-info
```

也可在指定 Python 环境安装源码或 wheel：

```powershell
python -m pip install ".[mcp,test]"
```

路径优先级：单次调用 `hypermesh_path` > `SCREWMESH_HYPERMESH_PATH` > 配置文件。不内置开发机安装路径。`runtime-info` 仅查看配置与文件存在，不启动软件或检测许可证。

`structure_tet` 还需要 `software.simlab_path`、`software.meshopt_script`、`software.inpclean_script`，也可用对应 `SCREWMESH_*` 环境变量覆盖。外层将经审查的 meshopt `.py` 准备为 `meshopt_sold.py`；原 `inpclean.bat` 原样复制，兼容 input-clean `.py` 则生成对应 batch。原 `ScrewMesh` 使用同一个 `temp.inp`，生成 meshopt batch 并连续调用 input-clean batch 两次。原 Tetmesh 孔分段固定 30，`holnum` 不覆盖这一源常量。缺失资源、实际执行失败或验收不通过时不交付失败候选。

## 使用流程

先 inspect 核实组件的螺栓数量与已有单元，再 plan 展示输入/输出/参数并取得本次确认。

```powershell
screwmesh inspect --input <input.hm> --components "SCREW_1,PLATE" --wait
screwmesh plan --input <input.hm> --screws "SCREW_1,SCREW_2" --structures "PLATE" --output <asm-screw.hm> > plan.json
# 仅生成螺丝、不做孔对齐：
screwmesh plan --input <input.hm> --screws "SCREW_1" --output <asm-screw.hm>
# 仅修复结构件四面体（不需要螺丝组件）：
screwmesh plan --input <input.hm> --structures "PLATE" --stage structure_tet --parameters '{"collapse":0.1,"holnum":8}' --output <asm-structure.hm>
# 用户确认该计划后才执行：
screwmesh run --plan plan.json --confirmed --wait
```

`run` 不带 `--wait` 时立即返回 `queued/job_id`；后台 worker 独立执行。stdout 为单个 JSON 对象，原生日志写作业目录。

```powershell
screwmesh status <job_id>
screwmesh result <job_id>
screwmesh log <job_id> --lines 100
screwmesh cancel <job_id>
screwmesh retry <job_id> --confirmed --wait
screwmesh jobs
screwmesh tools
```

## API / MCP / Agent 接入

```python
from screwmesh.api import API
api = API(home=r"<数据目录>")
planned = api.call("screwmesh_plan", {
    "input_path": r"<执行机上的 asm.hm>",
    "screw_component_names": ["SCREW_1"],
    "structure_component_names": ["PLATE"],
    "output_path": r"<执行机上的 asm-screw.hm>",
})
# 展示 planned['plan'] 并得到针对该计划的确认后：
# queued = api.call('screwmesh_run', {'plan': planned['plan'], 'confirmed': True})
```

标准 MCP 命令为包环境 Python `-m screwmesh.mcp_server --home <数据目录> --transport stdio`。安装器生成 `mcp.connection.json`，模板见 `mcp.connection.example.json`。其它 Agent 接入先读 [`docs/INTEGRATION.md`](docs/INTEGRATION.md)。

## 任务、验收和恢复

输入、计划、参数、软件配置与代码摘要在提交时冻结。默认作业库和日志在 `.runtime/`，输出必须是新文件，已存在即拒绝。

同一 runtime 的 API/CLI/MCP/plugin 共享 SQLite 与 OS 文件锁，原生执行串行。取消、超时与 worker 中断不会发布输出；重试要求再次确认、相同输入/代码和冻结配置。

必要验收：螺丝组件内 Hex8（config 208）、Jacobian 阈值、正体积、重复连接、闭合/非流形边界、逐组件单元集合与记录一致、单元包围盒一致、原模型（含结构件几何）结构/引用快照不变、除螺丝组件新单元及其节点外无新增实体；第二个 HyperMesh 进程独立重载复验，失败不发布模型。该范围不等于螺栓几何尺寸或求解就绪。

- `structure_tet` 独立验收检查原过程实际导入组件的 Tet4（config 204）或 Tet10（config 304）、Jacobian、正体积、节点退化、重复连接、单元集合与原有对象/引用；原导入新增实体按保存的精确快照复核，不自行重映射或删除原过程生成的组件。SimLab 退出、INP 非空和重新导入均不等于质量通过；原入口适配当前只有离线测试。

**仅 `job_result.result.success=true`、`status=completed`、`validation_status=passed`、`validation_passed=true` 且含 `output_path` 时才能交付。** `solver_ready=false`。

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