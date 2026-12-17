---
name: pcbmesh
version: 0.2.0
description: Inspect, plan, mesh or clean HyperMesh PCB, chip, solder and film models through portable API/CLI/MCP tools.
platforms: [windows]
---

# PCBMesh

## Mesh 全局约束（必须执行）

- 只接受 `.hm` 输入，最终只交付一个 `.hm`；不接受 STEP 或其它格式作为公共输入。
- 只负责网格划分、网格优化、质量检查和独立重载验收；拒绝几何修复、材料、属性、接触、摩擦、绑定、载荷、工况、求解、HPC、后处理及 CAD 语义修复等非网格任务。
- 不检查用户软件许可证，不要求许可证证明或日志；直接调用用户已配置的 HyperMesh/SimLab 和脚本，实际报错时如实报告。
- 任务成功、失败或取消都清理全部中间文件。失败时返回最近一个已验收的上一步 HM；没有成功步骤时返回原始输入 HM，并在结果中给出路径和 SHA-256。

适用 Windows HyperMesh 2020、已有 HM 和明确的主板/芯片名称。通用接口是 `pcbmesh_*` 11 个工具；实际命名以 Agent 发现结果为准。接入细节和 JSON 行表见 `docs/INTEGRATION.md`。

## 流程

1. 调用 `pcbmesh_runtime_info` 查看软件配置。缺失时配置本机 hmbatch.exe；原生 runtime 工作目录必须为 ASCII 路径，或具有可用的 Windows 8.3 短路径别名。此查询不代表网格功能验收。
2. `pcbmesh_inspect` 查询冻结副本的组件、几何范围、自由线 ID。等待 `job_result`；名称/数量初筛不等于几何质量通过。
3. `pcbmesh_plan` 指定 input/output、pcb_component_name、chips、stage、parameters。展示计划，取得针对该计划的明确确认。
4. 用原计划 `pcbmesh_run(plan=..., confirmed=true)`。queued 仅代表提交成功，持续查询 status/result。
5. 检查嵌套 result 的 success、completed、validation_status=passed、validation_passed=true、output_path 和 stage，再交付该阶段结果。

芯片名必须是 `<device>-R-<material>` 或 `<device>-I-<material>`。chips 每行有 component_name、TOP/BOTTOM direction、solder_height、solder_layers；package 是可选信息字段。CLI 的 `--chips` 接收 UTF-8 JSON 文件路径，不是内联 JSON。尺寸使用模型单位，面侧基于全局 Z。

## 分步和清理

- `all`：芯片/焊点 + 主板；`chips`：芯片/焊点；`board`：已有焊点到主板。
- `split` → 新 HM → `surface` → 新 HM → `volume`：各阶段重新计划。surface/split 成功不能描述成完整体网格。
- `surface --allow-face-pending` 在面质量失败时只记录 partial/face_pending，不发布或返回诊断 HM；失败结果只返回最近一个已验收的上一步 HM（无则原输入）并清理中间文件。调用方必须自行提供修复后的 HM，其中包含 `__PCBMesh_WORK_<board>` 组件及其所需 Quad4 源面网格，再重新 plan `stage=continue`；`cleanup_work` 清理历史 `__PCBMesh_WORK_*` 组件。partial 不可 retry。
- `delete_chip_mesh` 使用同批芯片行表，清理所选芯片本体、膜及所有 `<base>-SOLDER-R-*` 材料的单元，并删除相关 `<film>-COAT`、`<base>-F0-HIS`、`<base>-MO` 集合及接触面；保留组件、属性与几何供再次划分。`delete_silkscreen` 必须提供明确 line_ids，仅删除自由线。
- 已有网格用 `reuse_chip_mesh=true`（all/chips）验证后复用；已有本体缺少膜时，从其外表面补建膜。
- 主板更新用 `replace_pcb_mesh=true`（all/board/volume），保留原组件及同名 COAT/MO 集合 ID。其它用户引用必须仍有效；有未处理的旧单元引用时任务失败，先处理引用再重新计划。
- 焊盘曲线不在主板组件时，明确提供 `pad_component_names`（all/chips）；从 inspect 结果选择准确名称。
- 失败后读取 result 中的错误和 `fallback_path` / `fallback_sha256`；日志与中间文件已清理。明确确认后从原始 HM 完整 retry；输入/代码变化则重新 plan。

Python API、CLI、MCP、插件共享实现和任务库。优先使用标准 MCP；插件只需将 register_tool 映射为宿主工具注册。迁移时重新安装包、更新软件路径和连接描述，通用 SKILL 不包含机器绝对路径。

输出为新的 HM。完整 Jacobian 覆盖、类型/体积/连接、集合与原对象引用由独立重载复核。`solver_ready=false`，不把生成网格等同于材料/接触/求解设置就绪；按 `docs/VERIFICATION.md` 区分离线和实际原生证据。

原 `PCB.tcl` 的功能对应及适配边界见 `docs/PCB-TCL-COVERAGE.md`。交付时一并查看 `result.native.operations`，区分新建、复用和替换；查询成功不能代替阶段验收成功。
