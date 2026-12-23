---
name: envelopemesh
description: 将明确指定的 HM 包络组件或实体划分为 Hex8 网格，并执行质量检查与独立重载验收。
---

# 包络六面体网格

## Mesh 全局约束（必须执行）

- 只接受 `.hm` 输入，最终只交付一个 `.hm`；不接受 STEP 或其它格式作为公共输入。
- 只负责网格划分、网格优化、质量检查和独立重载验收；拒绝几何修复、材料、属性、接触、摩擦、绑定、载荷、工况、求解、HPC、后处理及 CAD 语义修复等非网格任务。
- 不检查用户软件许可证，不要求许可证证明或日志；直接调用用户已配置的 HyperMesh/SimLab 和脚本，实际报错时如实报告。
- 任务成功、失败或取消都清理全部中间文件。失败时返回最近一个已验收的上一步 HM；没有成功步骤时返回原始输入 HM，并在结果中给出 `fallback_path` / `fallback_sha256`。

## 适用场景

用户明确要求对 `.hm` 中的包络目标执行 Hex8 网格划分。支持 `components` 与 `solids` 两种模式，尺寸使用模型原坐标单位。网格方式严格遵循原 `envelope.tcl`：默认 `adapt_oblique=true`、`orientation=auto`，按源点云 XY 凸包的最小面积旋转矩形（角度归一化到 (-45,45]）绕全局 Z 轴定向，并在旋转局部坐标系内直接生成结构化 Hex8 网格，支持斜器件；`adapt_oblique=false` 或 `orientation=axis` 时退回轴对齐切片 solidmap 路径。`orientation` 可为 `auto`、`axis` 或 `angle`（配合 `angle` 度数）。项目不负责 STEP 导入、几何修复、材料、接触、求解、HPC 或后处理。

## 前置检查

`runtime-info` 会只读探测本机 HyperMesh，并在 `software_discovery` 中返回候选路径、版本和来源。显式配置优先；只有一个候选时自动采用，多个候选时必须让用户确认，不得擅自选择版本或安装软件。

1. `cae capabilities` 中 `envelopemesh` 可用。
2. 运行 `cae run envelopemesh -- runtime-info`，核对 hmbatch 路径；原生 runtime 工作目录必须为 ASCII 路径，或具有可用的 Windows 8.3 短路径别名。不检查软件许可证。
3. 输入必须为 `.hm`，输出必须为不存在的新 HM，输出父目录存在。
4. 用 inspect 核对目标、已有单元和包围盒；目标组件不得已有单元或 `_envTmp*` 残留。

## 调用方式（MCP 优先，严禁裸跑旧 PATH 与全盘盲扫）

优先调用已绑定的 `cae-toolkit` MCP（`cae_capabilities`、`cae_invoke`）；禁止在终端裸跑可能命中旧环境的 `cae`，CLI 兜底使用 `%LOCALAPPDATA%\CAEToolkit\current\venv\Scripts\python.exe -I -m cae_toolkit.cli`。指定输入路径不存在且无附件时立即停止报阻塞，严禁递归扫描盘符根目录。

```bash
cae run envelopemesh -- inspect --input <input.hm> --components <组件名> --wait
cae run envelopemesh -- plan --input <input.hm> --components <组件名> --output <new.hm>
cae run envelopemesh -- run --plan plan.json --confirmed --wait
cae run envelopemesh -- result <job_id>
```

`plan` 只向标准输出返回 JSON，不支持 `--save-plan`。使用 CLI 时，把本次返回的计划写入调用方拥有的 UTF-8 临时 `plan.json`，在 run 终态后删除；`result` 不支持 `--wait`，先查询 status 至终态再读取 result。优先使用 MCP 在内存中传递 plan，避免生成计划文件。

统一 MCP 使用 `cae_invoke(project_id="envelopemesh", arguments=[...])`。项目工具前缀为 `envelopemesh_`。

## 操作流程

1. 只读检查目标和包围盒。
2. 生成计划，展示输入/输出 SHA、目标模式、全部参数和风险，取得明确确认。
3. 执行网格划分；显式 `allow_partial` 时逐目标记录 `target_results`。
4. 查询终态并读取嵌套 result。
5. 独立重载复验 Hex8、Jacobian、正体积、重复连接、闭合/非流形边界、包围盒、体积比、组件归属和原引用保持。

## 输出与验收

只交付一个最终 `.hm`。完整成功必须满足嵌套 `success=true`、`status=completed`、`validation_status=passed`、`validation_passed=true` 且存在 `output_path`。结果保持 `solver_ready=false`。

任务终态清理冻结输入、Tcl、日志、JSON 和临时 HM。失败时返回最近一个已验收的上一步 HM（无则原输入），结果包含 `fallback_path` / `fallback_sha256`。`allow_partial` 只要存在失败目标，就不发布 partial HM，而是返回回退 HM；partial 不可 retry。

## 失败、取消与恢复

- 不检查用户软件许可证，不要求许可证证明；直接调用已配置的 HyperMesh。
- partial/failed/cancelled/interrupted 时停止下游，报告失败目标、错误和回退 HM。
- retry 从原始 HM 完整重跑，不复用已清理的 Tcl 会话或检查点。
- 拒绝材料、属性、接触、摩擦、绑定、载荷、工况、求解、HPC、后处理及几何/CAD 语义修复等非网格任务。

## 实机验收状态

真实 HyperMesh 端到端验收尚未完成；当前只有离线 Python/Tcl stub 覆盖。不得用测试通过、MCP 成功或文件存在代替真实网格验收。
