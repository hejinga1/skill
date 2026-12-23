---
name: pingbigaimesh
description: 将明确指定的屏蔽盖 STP/STEP/HM 划分为混合 Hex8/Wedge6 本体和焊锡网格，执行质量检查与独立重载验收；HM 验收后原位写回。
---

# 屏蔽盖混合网格

## Mesh 全局约束（必须执行）

- 接受 `.stp`、`.step`、`.hm`。STP/STEP 输出 `<输入stem>-mesh.hm`；HM 在独立验收通过后原子写回原路径。最终最多交付一个 `.hm`。
- 只负责网格划分、网格优化、质量检查和独立重载验收；拒绝几何修复、材料、属性、接触、摩擦、绑定、载荷、工况、求解、HPC、后处理及 CAD 语义修复等非网格任务。
- 不检查用户软件许可证，不要求许可证证明或日志；直接调用用户已配置的 HyperMesh 和脚本，实际报错时如实报告。
- 不打开任何软件的 GUI，只使用 `hmbatch.exe`。除非用户明确要求，网格参数采用原脚本默认值。
- 任务成功、失败或取消都清理全部中间文件。失败时返回最近一个已验收的上一步 HM；没有成功步骤时，HM 返回原始输入，STP/STEP 返回零文件，并给出 `fallback_path` / `fallback_sha256`。

## 指定原脚本约束（必须执行）

- 严格依据指定来源标识 `PluginResourcePack/Mesh/SolidMixedMesh.tcl`（相对标识，不是运行时路径；原文件位置由用户/部署配置提供）及其 `model_transaction.tcl` 依赖。
- 包内源文件逐字节保留，SHA-256 为 `57b6e5740fe066cbb1b10730aa187d8462fb93a7f3ab09e556f0239e98111c0e` / `a838c53be9b022c232ffaae251371fbd6139e2e899177626566142c6fe6733c0`，47/10 个过程指纹见 `src/pingbigaimesh/native/source_contract.json`；headless 适配只设置 `NoGui=1` 并调用原 `Generate` / `GenerateCore`。
- 不重写源面网格、节点合并、本体偏置、焊锡、替换或回滚过程；GUI 回调不执行。

## 适用场景

用户明确要求对屏蔽盖组件或实体执行 FRONT/BACK 混合面网格、单层本体偏置和焊锡网格。项目使用模型坐标单位，不负责几何修复、材料、接触、求解、HPC 或后处理。

## 前置检查

`runtime-info` 会只读探测本机 HyperMesh，并在 `software_discovery` 中返回候选路径、版本和来源。显式配置优先；只有一个候选时自动采用，多个候选时必须让用户确认，不得擅自选择版本或安装软件。

1. `cae capabilities` 中 `pingbigaimesh` 可用。
2. 运行 `cae run pingbigaimesh -- runtime-info`，核对 `hmbatch.exe` 路径；原生 runtime 工作目录必须为 ASCII 路径，或具有可用的 Windows 8.3 短路径别名。不检查软件许可证。
3. 确认输入存在、可读且为 `.stp/.step/.hm`。STP/STEP 的目标固定为同目录 `<输入stem>-mesh.hm` 且不得已存在；HM 的 `output_path` 必须省略或等于输入。
4. 用 inspect 获取真实组件/Solid ID、料厚和源/目标面组；ID 与输入 SHA 绑定。

## 调用方式（MCP 优先，严禁裸跑旧 PATH 与全盘盲扫）

优先调用已绑定的 `cae-toolkit` MCP（`cae_capabilities`、`cae_invoke`）；禁止在终端裸跑可能命中旧环境的 `cae`，CLI 兜底使用 `%LOCALAPPDATA%\CAEToolkit\current\venv\Scripts\python.exe -I -m cae_toolkit.cli`。指定输入路径不存在且无附件时立即停止报阻塞，严禁递归扫描盘符根目录。

```bash
cae run pingbigaimesh -- inspect --input <input.stp> --components <组件名> --wait
cae run pingbigaimesh -- plan --input <input.stp> --components <组件名> --side FRONT --save-plan plan.json
cae run pingbigaimesh -- run --plan plan.json --confirmed --wait
cae run pingbigaimesh -- plan --input <input.hm> --components <组件名> --side BACK
cae run pingbigaimesh -- check --input <meshed.hm> --components <组件名> --wait
cae run pingbigaimesh -- result <job_id>
```

CLI 的 `result` 不支持 `--wait`，先查询 status 至终态再读取 result。`--save-plan` 只写入调用方拥有的本次临时文件，run 终态后由调用方删除；不要删除用户已有 JSON。优先使用 MCP 在内存中传递 plan。

统一 MCP 使用 `cae_invoke(project_id="pingbigaimesh", arguments=[...])`。项目工具前缀为 `pingbigaimesh_`。

## 操作流程

1. 只读检查输入和目标范围。
2. 生成计划，展示输入/目标路径、SHA、组件、FRONT/BACK、stage 和参数，取得针对该计划的明确确认。
3. 执行 `auto`，或分步 `surface` → 目标 HM → `volume`；每步重新 plan。HM 各阶段验收后写回同一路径。
4. 查询终态，读取嵌套 result，不只看外层查询 success。
5. 对体网格检查类型、Jacobian、正体积、退化/重复连接、闭合边界、本体连通性、焊锡共节点/方向/高度/实际路径长度和原引用保持。

## 输出与验收

只交付一个最终 `.hm`。完整阶段必须满足嵌套 `success=true`、`status=completed`、`validation_status=passed`、`validation_passed=true` 且存在 `output_path`。`surface` 成功不等于体网格完成；所有结果保持 `solver_ready=false`。

任务终态清理冻结输入、Tcl、日志、JSON、INP、临时 HM、SQLite/WAL/SHM 和锁文件。失败时返回最近一个已验收的上一步 HM（无则原输入；STP/STEP 无已验收网格时返回零文件），结果包含 `fallback_path` / `fallback_sha256`，不得交付失败候选。

## 失败、取消与恢复

- 不检查用户软件许可证，不要求许可证证明；直接调用已配置的 HyperMesh 和脚本。
- partial/failed/cancelled/interrupted 时停止下游，报告失败阶段、错误和回退 HM。
- `allow_surface_pending` 只记录 partial，不发布或返回诊断 HM；调用方须自行提供包含所选实体已保存源面壳网格的修复 HM 后才能重新 plan `volume`。
- retry 从原始输入完整重跑，不复用已清理的 Tcl 会话或检查点。
- 拒绝材料、属性、接触、摩擦、绑定、载荷、工况、求解、HPC、后处理及几何/CAD 语义修复等非网格任务。

## 实机验收状态

当前源对齐版本已通过 HyperMesh 2020.0.0.71 隔离薄块验收，覆盖 STP、HM 原位、FRONT/BACK、分步、焊锡替换、取消/重试和终态清理。`allow_surface_pending` 质量失败后的修复续跑仍待原生验收；离线测试和 MCP 成功不代表任意复杂曲面可用。
