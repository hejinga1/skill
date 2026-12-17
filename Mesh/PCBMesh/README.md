# PCBMesh bridge 0.2.0

独立的 HyperMesh 2020 主板、芯片、焊点和膜网格工程，提供 Python API、JSON CLI、标准 stdio MCP 和可选插件适配。算法与运行时随包交付，核心仅依赖 Python 3.11+ 标准库；迁移时重新安装源码/wheel，配置当地 HyperMesh 路径。

## 功能

- PCB 上的闭合矩形/圆形焊盘识别、形状筛选、重复/相交轮廓筛选，TOP/BOTTOM 焊点分层拉伸。
- 小圆焊盘采用质量受控的四边形 O-grid，矩形焊盘使用原生面网格及局部优化。
- 芯片本体拉伸、外露膜、`<film>-COAT` 和 `<chip-base>-F0-HIS` 集合。
- PCB 副本按焊点区域切分、面网格、三角形转全四边形优化、板厚拉伸、主板上下膜和 `<chip-base>-MO` 集合。
- `all`、`chips`、`board`、`split`、`surface`、`volume` 分步工作流；显式选择的芯片网格清理及自由丝印线清理。
- 可选 `allow_face_pending` 只记录面阶段失败状态，不发布或返回诊断 HM；失败时只返回回退 HM。调用方须自行提供包含 `__PCBMesh_WORK_<board>` 及其所需 Quad4 源面网格的修复 HM 后才能重新 plan `continue`，`cleanup_work` 清理历史工作组件。
- 现有网格检查、异步任务、进度、日志、取消和确认重试；独立 HyperMesh 进程重载验收后才发布新的 HM。
- 已有芯片/焊点/膜复用、从已有本体补建膜、已有 PCB 本体/膜替换及同名 COAT/MO 集合 ID 保留。
- 芯片清理覆盖本体、膜和 `<base>-SOLDER-R-*` 所有焊锡材料单元，并删除相关 COAT/F0-HIS/MO 集合及接触面，保留组件/属性/几何供重新划分；支持额外焊盘曲线组件。

Tcl 是原 `PCB.tcl` 的无界面适配，不依赖其全局函数、GUI 或外部 `model_transaction.tcl`。事务边界是冻结模型副本及成果发布；失败现场仅在执行期间临时保留，终态全部清理。

## 安装和配置

```powershell
python scripts/install.py
# 或在现有独立 Python 环境：
python -m pip install ".[mcp]"
pcbmesh runtime-info
```

编辑 `config.toml` 的 `software.hypermesh_path`，或使用 `PCBMESH_HYPERMESH_PATH` / 单次 `--hypermesh-path`。`--home` / `PCBMESH_HOME` 选择数据目录，`--config` / `PCBMESH_CONFIG` 选择配置；存储路径相对配置文件解析。无需 SimLab。

## 使用

芯片组件名为 `<device>-R-<material>` 或 `<device>-I-<material>`，同批器件基名须唯一。`--chips` 接收 UTF-8 JSON **文件路径**，不是内联 JSON；`examples/chips.json` 展示行格式，`package` 是信息字段，焊盘形状由几何识别。默认 PCB/芯片/焊点尺寸为 0.25/0.4/0.07，PCB/芯片本体各 3 层，Jacobian 0.7。尺寸使用模型坐标单位；PCB 和器件的工作面须沿全局 Z。

```powershell
pcbmesh inspect --input C:\models\board.hm --components PCB-R-PCB343,U1-R-CHIP --wait
pcbmesh plan --input C:\models\board.hm --board PCB-R-PCB343 --chips examples/chips.json --output C:\models\board-mesh.hm --save-plan plan.json
pcbmesh run --plan plan.json --confirmed --wait
pcbmesh status <job_id>
pcbmesh result <job_id>
pcbmesh log <job_id> --lines 100
pcbmesh cancel <job_id>
pcbmesh retry <job_id> --confirmed --wait
pcbmesh check --input C:\models\board-mesh.hm --wait
```

`split` 输出含 `__PCBMesh_WORK_<PCB-ID>` 的几何工作副本；`surface` 输入该 HM 并输出工作面网格；`volume` 输入面阶段 HM，沿板厚生成本体/膜/集合并移除工作副本。每一步均以新的 HM 为成果，后一步重新 plan。`chips` 可先生成焊点，`board` 再处理主板。`delete_silkscreen` 使用显式 `line_ids`，仅接受自由线；`delete_chip_mesh` 使用同一芯片行表，清理本体、膜、所有焊锡材料单元及相关 COAT/F0-HIS/MO 集合和接触面，保留组件、属性与几何。清理也通过 plan/run。

面网格质量失败时，可显式使用 `surface --allow-face-pending` 记录 `status=partial`、`meshing_status=face_pending`、`required_input_state="input HM must contain __PCBMesh_WORK_<board> surface mesh"`，但不会发布或返回诊断 HM。失败结果只返回最近一个已验收的上一步 HM（无则原输入）并清理中间文件。调用方必须自行提供包含 `__PCBMesh_WORK_<board>` 组件及其所需 Quad4 源面网格的修复 HM，再重新 plan `stage=continue`；历史工作组件可用 `stage=cleanup_work` 清理。partial 不可 retry。

复用与替换进入计划指纹，适用于以下场景：

```powershell
# 芯片/焊点已经有网格：验证后复用，必要时从本体补建膜。
pcbmesh plan --input C:\models\meshed.hm --board PCB-R-PCB343 --chips examples/chips.json --stage chips --reuse-chip-mesh --output C:\models\reused.hm --save-plan reuse.json
# 更新已有主板，保留组件 ID，并更新同名 COAT/MO 集合 ID。
pcbmesh plan --input C:\models\meshed.hm --board PCB-R-PCB343 --chips examples/chips.json --stage board --replace-pcb-mesh --output C:\models\replaced.hm --save-plan replace.json
# 焊盘曲线存放在其它组件：
pcbmesh plan --input C:\models\board.hm --board PCB-R-PCB343 --chips examples/chips.json --pad-components PAD_CURVES --output C:\models\new.hm --save-plan plan.json
```

`reuse_chip_mesh` 适用于 all/chips，`replace_pcb_mesh` 适用于 all/board/volume；`native.operations` 说明哪些对象被生成、复用或替换。已有非目标引用必须仍然有效；替换不能静默丢失用户的节点/单元集合引用。原脚本功能对应表见 `docs/PCB-TCL-COVERAGE.md`。

`run` 不带 `--wait` 返回 queued/job_id；worker 独立运行。结果可以重复读取，但终态后冻结输入、日志和中间文件全部清理；重试从原始 HM 完整重跑，不复用 Tcl 会话缓存。输入/代码变化需要新计划，已有输出拒绝覆盖。

## Agent、SKILL、MCP、插件

- 通用技能：`SKILL.md`；迁移指南：`docs/INTEGRATION.md`。
- MCP：`python -m pcbmesh.mcp_server --home <data> --transport stdio`；`scripts/export-mcp.py` 生成当前机器的连接描述。
- 插件：`pcbmesh.plugin:register`，声明见 `integrations/plugins/manifest.json`；Hermes 示例在 `integrations/hermes/adapter/`。
- 11 个工具由 `contracts.py` 统一定义，MCP/插件不复制业务实现。

验收是指定阶段的网格/结构/引用检查，`split`、`surface` 成功不是整板体网格成功。仅嵌套结果 `success=true`、`status=completed`、`validation_status=passed`、`validation_passed=true` 且有 `output_path` 才交付该阶段成果。`solver_ready=false`，器件/焊点/主板之间的求解连接不自动配置。

## 验证

```powershell
$env:PYTHONPATH = 'src'
python -m pytest tests -q -p no:cacheprovider
python scripts/verify-mcp.py
python -m pip wheel . --no-deps --no-build-isolation --wheel-dir dist
python scripts/verify-wheel.py
python scripts/verify-portability.py
```

具体离线/原生验证范围见 `docs/VERIFICATION.md`。

已用 HyperMesh 2020.0.0.71 的隔离生成模型验证上述自动/分步流程、BOTTOM 芯片及两类清理；其它几何仍按运行验收判断。wheel 的 SKILL、MCP 模板、插件和导出脚本安装在 `share/pcbmesh-bridge/`。
