---
name: screwmesh
description: 将明确指定的 HM 螺丝组件严格按 Screwmesh.tcl 划分为 Hex8，并可执行结构件 Tet 网格、质量检查和独立重载验收。
---

# 螺丝与结构件网格

## Mesh 全局约束（必须执行）

- 只接受 `.hm` 输入，最终只交付一个 `.hm`；不接受 STEP 或其它格式作为公共输入。
- 只负责网格划分、网格优化、质量检查和独立重载验收；拒绝几何修复、材料、属性、接触、摩擦、绑定、载荷、工况、求解、HPC、后处理及 CAD 语义修复等非网格任务。
- 不检查用户软件许可证，不要求许可证证明或日志；直接调用用户已配置的 HyperMesh/SimLab 和脚本，实际报错时如实报告。
- 任务成功、失败或取消都清理全部中间文件。失败时返回最近一个已验收的上一步 HM；没有成功步骤时返回原始输入 HM，并在结果中给出 `fallback_path` / `fallback_sha256`。

## 指定原脚本约束（必须执行）

- 严格依据指定来源标识 `PluginResourcePack/Mesh/Screwmesh.tcl`（相对标识，不是运行时路径；原文件位置由用户/部署配置提供）；网格计算过程不自行改写，SHA-256 为 `3a6b9c5f5707f4e226bac58cf76cd2a6a3ce28d7b03d8cf1a371007a8041143d`，源指纹及 21 个过程的一致性由 `src/screwmesh/native/source_contract.json` 记录。
- 默认 `head_layers=1`（螺帽轴向最少一层），公共计划始终显式传入该参数；原 Tcl 过程签名默认 2 保持原样。用户仍可显式设置 1..50。
- 一次调用原 `GenScrewAndHole` 处理全部螺丝与结构件列表；严格保留原脚本的近似 ±Z 轴识别，**不支持任意轴向、斜螺丝或斜孔适配**。公共 API 不接受 `adapt_oblique`。
- `structure_tet` 调用原 `ScrewMesh`：固定 30 孔分段，INP 交换、meshopt 和连续两次 `inpclean.bat` 保持原顺序。用户资源缺失时报告配置问题，不伪造替代流程。
- 原 GUI 回调不属于 MCP 工具。错误和质量不通过如实返回回退 HM，不为测试通过更换算法或放宽验收。

## 适用场景

用户明确要求对 `.hm` 中的螺丝组件执行 Hex8 网格，或对结构件执行可选的 SimLab Tet 流程。项目使用模型坐标单位，不负责 STEP 导入、几何修复、材料、接触、Abaqus 提交、求解、HPC 或后处理。

## 前置检查

`runtime-info` 会只读探测本机 HyperMesh/SimLab，并在 `software_discovery` 中返回候选路径、版本和来源。显式配置优先；只有一个候选时自动采用，多个候选时必须让用户确认，不得擅自选择版本或安装软件。

1. `cae capabilities` 中 `screwmesh` 可用。
2. 运行 `cae run screwmesh -- runtime-info`，核对 hmbatch 路径；原生 runtime 工作目录必须为 ASCII 路径，或具有可用的 Windows 8.3 短路径别名。不检查软件许可证。
3. 输入必须为 `.hm`，输出必须为不存在的新 HM，输出父目录存在。
4. 用 inspect 核对螺丝/结构件组件、已有单元、识别数量和包围盒；两列表必须互斥。仅近似 ±Z 轴圆柱会被识别。
5. `structure_tet` 还需用户配置 SimLab 启动器、meshopt 和 input-clean 脚本；脚本由用户提供并审查。

## 调用方式（MCP 优先，严禁裸跑旧 PATH 与全盘盲扫）

优先调用已绑定的 `cae-toolkit` MCP（`cae_capabilities`、`cae_invoke`）；禁止在终端裸跑可能命中旧环境的 `cae`，CLI 兜底使用 `%LOCALAPPDATA%\CAEToolkit\current\venv\Scripts\python.exe -I -m cae_toolkit.cli`。指定输入路径不存在且无附件时立即停止报阻塞，严禁递归扫描盘符根目录。

```bash
cae run screwmesh -- inspect --input <input.hm> --components <组件名> --wait
cae run screwmesh -- plan --input <input.hm> --screws <螺丝组件> --structures <结构件组件> --output <new.hm>
cae run screwmesh -- plan --input <input.hm> --structures <结构件组件> --stage structure_tet --output <new.hm>
cae run screwmesh -- run --plan plan.json --confirmed --wait
cae run screwmesh -- result <job_id>
```

`plan` 只向标准输出返回 JSON，不支持 `--save-plan`。使用 CLI 时，把本次返回的计划写入调用方拥有的 UTF-8 临时 `plan.json`，在 run 终态后删除；`result` 不支持 `--wait`，先查询 status 至终态再读取 result。优先使用 MCP 在内存中传递 plan，避免生成计划文件。

统一 MCP 使用 `cae_invoke(project_id="screwmesh", arguments=[...])`。项目工具前缀为 `screwmesh_`。

## 操作流程

1. 只读检查组件和螺栓识别初筛。
2. 生成计划，展示输入/输出 SHA、组件、stage、参数和外部脚本，取得明确确认。
3. 一次调用原 `GenScrewAndHole` 处理全部选择；`structure_tet` 调用原 `ScrewMesh`，原 meshopt 与两次 input-clean batch 保持原顺序。外部交换文件只作临时过程文件，不交付 INP。
4. 查询终态并读取嵌套 result。
5. 独立重载复验单元类型、Jacobian、正体积、重复连接、闭合/非流形边界、逐组件集合、Hex8 包围盒和原引用保持；Tet4/Tet10 不作包围盒验收。

## 输出与验收

只交付一个最终 `.hm`。完整成功必须满足嵌套 `success=true`、`status=completed`、`validation_status=passed`、`validation_passed=true` 且存在 `output_path`。所有结果保持 `solver_ready=false`。

任务终态清理冻结输入、Tcl、日志、JSON、INP 和临时 HM。失败时返回最近一个已验收的上一步 HM（无则原输入），结果包含 `fallback_path` / `fallback_sha256`。

## 失败、取消与恢复

- 不检查用户软件许可证，不要求许可证证明；直接调用已配置的 HyperMesh、SimLab 和用户脚本。
- partial/failed/cancelled/interrupted 时停止下游，报告失败阶段、错误和回退 HM。
- retry 从原始 HM 完整重跑，不复用已清理的 Tcl 会话、INP 或检查点。
- 拒绝材料、属性、接触、摩擦、绑定、载荷、工况、求解、HPC、后处理及几何/CAD 语义修复等非网格任务。

## 实机验收状态

真实 HyperMesh/SimLab 端到端验收尚未完成；`structure_tet` 当前只有离线测试。不得用脚本退出、INP 存在或 MCP 成功代替真实网格质量验收。
