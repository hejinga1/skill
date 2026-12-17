# pingbigaiMesh bridge 0.1.0

独立、可迁移的 HyperMesh 2020 屏蔽盖混合网格工程。提供 Python API、JSON CLI、标准 stdio MCP、通用 SKILL 和可选插件；Python 3.11+ 核心仅使用标准库，Tcl 算法随包分发。

## 功能

- 按组件或显式 Solid ID 选择薄壁实体，读取 native basic 料厚和 advanced 源/目标/侧面组。
- `FRONT` / `BACK` 按全局 Z 区分；混合 Tria3/Quad4 源面网格。
- 反源面 CAD 外法向的原生单层偏置，生成 Wedge6/Hex8，本体 BACK 平面目标局部修正。
- 从完成的本体提取外表面，在所属组件实际极值 Z 选择焊锡底面，单层原生偏置；严格复用本体底层节点。
- `auto`、`surface`、`volume`；现有混合网格检查；显式 `replace_solder` 可替换同名焊锡旧网格。
- 源面节点拓扑合并/收缩修复；显式 `allow_surface_pending` 只记录失败状态，不发布或返回诊断 HM；失败时只返回回退 HM。调用方须自行提供包含所选实体已保存源面壳网格的修复 HM 后才能重新 plan `volume`。
- 异步任务、进度/日志、取消、确认重试，以及保存后第二进程重载验收。

原算法来源标识为 `PluginResourcePack/Mesh/SolidMixedMesh.tcl` 及其 `PluginResourcePack/Mesh/model_transaction.tcl` 依赖（相对来源标识，不是运行时路径；原文件位置由用户/部署配置提供）。两个源文件逐字节 vendored 在包内，SHA-256 为 `57b6e5740fe066cbb1b10730aa187d8462fb93a7f3ab09e556f0239e98111c0e` / `a838c53be9b022c232ffaae251371fbd6139e2e899177626566142c6fe6733c0`，过程指纹见 `src/pingbigaimesh/native/source_contract.json`。headless driver 设置 `NoGui=1`，直接调用原 `Generate` / `GenerateCore`；不重写网格、节点合并、偏置、焊锡、替换或恢复过程。默认 mesh_size=0.5、mesh_min_size=0.05、Jacobian=0.7、solder_height=0.05。本体和焊锡固定各一层；焊锡名为 `<owner>-CJ-R-SAC305`。原坐标单位保留，源/目标面须能以全局 Z 区分。

## 输入与交付

- `.stp` / `.step`：原生导入后输出同目录 `<输入stem>-mesh.hm`。
- `.hm`：在冻结副本上完成网格和独立重载验收，通过后原子写回输入原路径。
- 最终最多一个网格 HM；失败或取消不覆盖原 HM。没有已验收网格时，STP/STEP 返回零文件，HM 返回原始输入。
- 不打开任何软件 GUI，只调用 `hmbatch.exe`；除用户明确要求外采用原脚本默认参数。

## 安装和配置

```powershell
python scripts/install.py
# 或：
python -m pip install ".[mcp]"
pingbigaimesh runtime-info
```

配置 `software.hypermesh_path` 为本机 `hmbatch.exe`，或使用 `PINGBIGAIMESH_HYPERMESH_PATH` / 单次 `--hypermesh-path`。`PINGBIGAIMESH_HOME`、`PINGBIGAIMESH_CONFIG`、`PINGBIGAIMESH_RUNTIME` 分别控制数据、配置与作业目录。无需 SimLab、原 PluginResourcePack 或其它网格包。

## 工作流

```powershell
pingbigaimesh inspect --input <input.stp> --components SHIELD-R-STEEL --wait
pingbigaimesh plan --input <input.stp> --components SHIELD-R-STEEL --side FRONT --save-plan plan.json
pingbigaimesh run --plan plan.json --confirmed --wait
# HM 输入省略 --output，验收后写回输入 <input.hm> 原路径。
pingbigaimesh check --input <input-mesh.hm> --components SHIELD-R-STEEL --wait
pingbigaimesh result <job_id>
pingbigaimesh log <job_id>
pingbigaimesh cancel <job_id>
pingbigaimesh retry <job_id> --confirmed --wait
```

`surface` 保存源面网格；使用该输出重新计划 `volume`，从所选 CAD 源面上的现有壳网格生成本体与焊锡。`auto` 直接串联。默认拒绝已有本体网格和同名焊锡；`--replace-solder` 只授权在新网格验收后替换同名焊锡单元，原模型其它引用仍受保护。

源面质量失败时，可显式使用 `surface --allow-surface-pending` 记录 `status=partial`、`meshing_status=surface_pending`、`required_input_state="input HM must contain saved source shell mesh"`、`validation_status=not_passed`，但不会发布或返回诊断 HM。失败结果只返回最近一个已验收的上一步 HM（无则原输入；STP/STEP 无已验收网格时返回零文件）并清理中间文件。调用方必须自行提供包含所选实体已保存源面壳网格的修复 HM，再以同一组件/实体选择重新计划 `volume`。partial 不可 retry。

输入、参数、代码、软件路径在提交时冻结。终态后冻结输入、Tcl、日志、JSON、临时 HM 和 SQLite/WAL/SHM 全部清理；`native.lock` 作为共享互斥文件保留，避免删除锁 inode 导致并发等待者分裂。当前进程内保留终态结果以支持重复查询和确认重试。重试要求同一输入/代码和再次确认，从原始输入完整重跑。

## 接入与验收

`SKILL.md` 和 `docs/INTEGRATION.md` 为通用 Agent 接入说明；MCP 命令为 `python -m pingbigaimesh.mcp_server --home <data> --transport stdio`。插件入口 `pingbigaimesh.plugin:register`，Hermes 适配单独提供。

只有嵌套结果 `success=true`、`status=completed`、`validation_status=passed`、`validation_passed=true` 且存在 `output_path` 才交付相应阶段成果。体网格检查覆盖完整 Jacobian 查询、类型、正体积、退化/重复连接、闭合边界和每个本体连通性；焊锡校验共节点、方向、高度和实际路径长度。CAD 总体积拟合与求解连接不是本工程的验收承诺；`solver_ready=false`。

```powershell
$env:PYTHONPATH = 'src'
python -m pytest tests -q -p no:cacheprovider
python scripts/verify-mcp.py
python -m pip wheel . --no-deps --no-build-isolation --wheel-dir dist
python scripts/verify-wheel.py
python scripts/verify-portability.py
```

验证记录与适用边界见 `docs/VERIFICATION.md`。当前源对齐版本已通过 HyperMesh 2020.0.0.71 隔离薄块验收，覆盖 STP、HM 原位、FRONT/BACK、分步、焊锡替换、取消/重试和终态清理；`allow_surface_pending` 质量失败后的修复续跑仍待原生验收。wheel 的技能/插件/导出脚本位于 `share/pingbigaimesh-bridge/`。
