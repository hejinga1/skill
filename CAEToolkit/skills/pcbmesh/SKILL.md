---
name: pcbmesh
description: 将明确指定的 HM PCB、芯片、焊点和膜划分为网格，并执行阶段质量检查与独立重载验收。
---

# PCB 网格

## Mesh 全局约束（必须执行）

- 只接受 `.hm` 输入，最终只交付一个 `.hm`；不接受 STEP 或其它格式作为公共输入。
- 只负责网格划分、网格优化、质量检查和独立重载验收；拒绝几何修复、材料、属性、接触、摩擦、绑定、载荷、工况、求解、HPC、后处理及 CAD 语义修复等非网格任务。
- 不检查用户软件许可证，不要求许可证证明或日志；直接调用用户已配置的 HyperMesh/SimLab 和脚本，实际报错时如实报告。
- 任务成功、失败或取消都清理全部中间文件。失败时返回最近一个已验收的上一步 HM；没有成功步骤时返回原始输入 HM，并在结果中给出 `fallback_path` / `fallback_sha256`。

## 适用场景

用户明确要求对 `.hm` 中的 PCB、芯片、焊点或膜执行网格划分、清理、复用或替换。项目使用模型坐标单位，面侧基于全局 Z。项目不负责 STEP 导入、几何修复、材料、接触、求解、HPC 或后处理。

## 前置检查

`runtime-info` 会只读探测本机 HyperMesh，并在 `software_discovery` 中返回候选路径、版本和来源。显式配置优先；只有一个候选时自动采用，多个候选时必须让用户确认，不得擅自选择版本或安装软件。

1. `cae capabilities` 中 `pcbmesh` 可用。
2. 运行 `cae run pcbmesh -- runtime-info`，核对 hmbatch 路径；原生 runtime 工作目录必须为 ASCII 路径，或具有可用的 Windows 8.3 短路径别名。不检查软件许可证。
3. 输入必须为 `.hm`，输出必须为不存在的新 HM，输出父目录存在。
4. 用 inspect 核对主板/芯片名称、几何范围、自由线和已有网格；芯片名必须为 `<device>-R-<material>` 或 `<device>-I-<material>`。
5. `--chips` 接收 UTF-8 JSON **文件路径**（如 `chips.json`），不是内联 JSON；每行包含 `component_name`、`direction`、`solder_height`、`solder_layers`，`package` 可选。

## 调用方式（MCP 优先，严禁裸跑旧 PATH 与全盘盲扫）

优先调用已绑定的 `cae-toolkit` MCP（`cae_capabilities`、`cae_invoke`）；禁止在终端裸跑可能命中旧环境的 `cae`，CLI 兜底使用 `%LOCALAPPDATA%\CAEToolkit\current\venv\Scripts\python.exe -I -m cae_toolkit.cli`。指定输入路径不存在且无附件时立即停止报阻塞，严禁递归扫描盘符根目录。

```bash
cae run pcbmesh -- inspect --input <input.hm> --components <主板,芯片> --wait
cae run pcbmesh -- plan --input <input.hm> --board <主板组件> --chips <chips.json> --output <new.hm> --save-plan plan.json
cae run pcbmesh -- run --plan plan.json --confirmed --wait
cae run pcbmesh -- check --input <meshed.hm> --wait
cae run pcbmesh -- result <job_id>
```

CLI 的 `result` 不支持 `--wait`，先查询 status 至终态再读取 result。`--save-plan` 只写入调用方拥有的本次临时文件，run 终态后由调用方删除；不要删除用户已有 JSON。优先使用 MCP 在内存中传递 plan。

统一 MCP 使用 `cae_invoke(project_id="pcbmesh", arguments=[...])`。项目工具前缀为 `pcbmesh_`。

## 操作流程

1. 只读检查输入、主板、芯片和焊盘范围。
2. 生成计划，展示输入/输出 SHA、stage、芯片行表、复用/替换选项和风险，取得明确确认。
3. 执行 `all`，或按 `split` → `surface` → `volume` 分阶段；每阶段重新 plan。
4. 查询终态并读取嵌套 result。
5. 独立重载复验阶段对应的单元类型、Jacobian、正体积、连接、集合、体积比、TOP/BOTTOM 放置和原引用保持。

## 输出与验收

每个成功阶段只交付一个 `.hm`。阶段成功必须满足嵌套 `success=true`、`status=completed`、`validation_status=passed`、`validation_passed=true` 且存在 `output_path`；`split`/`surface` 成功不等于完整体网格。所有结果保持 `solver_ready=false`。

任务终态清理冻结输入、Tcl、日志、JSON 和临时 HM。失败时返回最近一个已验收的上一步 HM（无则原输入），结果包含 `fallback_path` / `fallback_sha256`。`allow_face_pending` 只记录 partial，不发布或返回诊断 HM；调用方须自行提供包含 `__PCBMesh_WORK_<board>` 及其所需 Quad4 源面网格的修复 HM 后才能重新 plan `continue`。partial 不可 retry。

## 失败、取消与恢复

- 不检查用户软件许可证，不要求许可证证明；直接调用已配置的 HyperMesh。
- partial/failed/cancelled/interrupted 时停止下游，报告失败阶段、错误和回退 HM。
- retry 从原始 HM 完整重跑，不复用已清理的 Tcl 会话或检查点。
- 拒绝材料、属性、接触、摩擦、绑定、载荷、工况、求解、HPC、后处理及几何/CAD 语义修复等非网格任务。

## 实机验收状态

历史基础流程有 HyperMesh 2020.0.0.71 的 PCB/芯片/焊锡验证记录；新增 `face_pending` 失败回退与用户修复后继续路径尚未完成真实端到端验收。离线测试不代替任意 PCB 几何验收。
