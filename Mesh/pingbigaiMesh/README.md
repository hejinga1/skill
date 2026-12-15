# pingbigaiMesh bridge 0.1.0

独立、可迁移的 HyperMesh 2020 屏蔽盖混合网格工程。提供 Python API、JSON CLI、标准 stdio MCP、通用 SKILL 和可选插件；Python 3.11+ 核心仅使用标准库，Tcl 算法随包分发。

## 功能

- 按组件或显式 Solid ID 选择薄壁实体，读取 native basic 料厚和 advanced 源/目标/侧面组。
- `FRONT` / `BACK` 按全局 Z 区分；混合 Tria3/Quad4 源面网格。
- 反源面 CAD 外法向的原生单层偏置，生成 Wedge6/Hex8，本体 BACK 平面目标局部修正。
- 从完成的本体提取外表面，在所属组件实际极值 Z 选择焊锡底面，单层原生偏置；严格复用本体底层节点。
- `auto`、`surface`、`volume`；现有混合网格检查；显式 `replace_solder` 可替换同名焊锡旧网格。
- 源面节点拓扑合并/收缩修复；显式 `allow_surface_pending` 保存可人工修复后继续体网格的诊断源面 HM。
- 异步任务、进度/日志、取消、确认重试，以及保存后第二进程重载验收。

原算法来源为 `SolidMixedMesh.tcl`。当前是独立无界面适配；默认 mesh_size=0.5、mesh_min_size=0.05、Jacobian=0.7、solder_height=0.05。本体和焊锡固定各一层；焊锡名为 `<owner>-CJ-R-SAC305`。原坐标单位保留，源/目标面须能以全局 Z 区分。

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
pingbigaimesh inspect --input C:\models\shield.hm --components SHIELD-R-STEEL --wait
pingbigaimesh plan --input C:\models\shield.hm --components SHIELD-R-STEEL --side FRONT --output C:\models\shield-mesh.hm --save-plan plan.json
pingbigaimesh run --plan plan.json --confirmed --wait
# 也可通过 --solids 101,102 选择实体。
pingbigaimesh check --input C:\models\shield-mesh.hm --wait
pingbigaimesh result <job_id>
pingbigaimesh log <job_id>
pingbigaimesh cancel <job_id>
pingbigaimesh retry <job_id> --confirmed --wait
```

`surface` 保存源面网格；使用该输出重新计划 `volume`，从所选 CAD 源面上的现有壳网格生成本体与焊锡。`auto` 直接串联。默认拒绝已有本体网格和同名焊锡；`--replace-solder` 只授权在新网格验收后替换同名焊锡单元，原模型其它引用仍受保护。

源面质量失败但已产生 Tria3/Quad4 壳网格时，可显式使用 `surface --allow-surface-pending` 发布诊断 HM。结果为 `status=partial`、`meshing_status=surface_pending`、`resume_stage=volume`，`validation_status=not_passed`。在独立 CAE 会话中修复该 HM 后，以同一组件/实体选择重新计划 `volume`；体网格阶段只消费已保存源面壳，不重新运行失败的面网格划分。partial 不可 retry。

同一 runtime 的所有传输共享 SQLite 和 OS 原生锁。输入、参数、代码、软件路径在提交时冻结。成果必须是新 HM，输入不覆盖；结果读取不删除任务。重试要求同一输入/代码和再次确认，完整重跑。

## 接入与验收

`SKILL.md` 和 `docs/INTEGRATION.md` 为通用 Agent 接入说明；MCP 命令为 `python -m pingbigaimesh.mcp_server --home <data> --transport stdio`。插件入口 `pingbigaimesh.plugin:register`，Hermes 适配单独提供。

只有嵌套结果 `success=true`、`status=completed`、`validation_status=passed`、`validation_passed=true` 且存在 `output_path` 才交付相应阶段成果。体网格检查覆盖完整 Jacobian 查询、类型、正体积、退化/重复连接、闭合边界和每个本体连通性；焊锡校验共节点、方向和高度。CAD 总体积拟合与求解连接不是本工程的验收承诺；`solver_ready=false`。

```powershell
$env:PYTHONPATH = 'src'
python -m pytest tests -q -p no:cacheprovider
python scripts/verify-mcp.py
python -m pip wheel . --no-deps --no-build-isolation --wheel-dir dist
python scripts/verify-wheel.py
python scripts/verify-portability.py
```

验证记录与适用边界见 `docs/VERIFICATION.md`。

已用 HyperMesh 2020.0.0.71 的隔离薄块验证 FRONT/BACK、分步、焊锡替换、取消及重试；验证不代表任意复杂曲面均适用。wheel 的技能/插件/导出脚本位于 `share/pingbigaimesh-bridge/`。
