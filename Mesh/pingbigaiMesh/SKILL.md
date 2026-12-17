---
name: pingbigaimesh
version: 0.1.0
description: Inspect, plan and mesh thin shield covers into mixed Hex8/Wedge6 bodies and solder using portable HyperMesh tools.
platforms: [windows]
---

# pingbigaiMesh — 屏蔽盖混合网格

## Mesh 全局约束（必须执行）

- 接受 `.hm`、`.stp`、`.step`。STP/STEP 输出 `<输入stem>-mesh.hm`；HM 在独立重载验收通过后原子写回原路径。最终最多交付一个 `.hm`。
- 只负责网格划分、网格优化、质量检查和独立重载验收；拒绝几何修复、材料、属性、接触、摩擦、绑定、载荷、工况、求解、HPC、后处理及 CAD 语义修复等非网格任务。
- 不检查用户软件许可证，不要求许可证证明或日志；直接调用用户已配置的 HyperMesh 和脚本，实际报错时如实报告。
- 不打开任何软件的 GUI，只使用 `hmbatch.exe`。除用户明确要求外，网格参数采用原脚本默认值。
- 任务成功、失败或取消都清理全部中间文件。失败时返回最近一个已验收的上一步 HM；没有成功步骤时，HM 返回原始输入，STP/STEP 返回零文件，并在结果中给出路径和 SHA-256。
- 网格算法严格依据指定来源标识 `PluginResourcePack/Mesh/SolidMixedMesh.tcl`（相对标识，不是运行时路径；原文件位置由用户/部署配置提供）及其 `model_transaction.tcl` 依赖。两个源文件逐字节 vendored 在包内，SHA-256 为 `57b6e5740fe066cbb1b10730aa187d8462fb93a7f3ab09e556f0239e98111c0e` / `a838c53be9b022c232ffaae251371fbd6139e2e899177626566142c6fe6733c0`，过程指纹见 `src/pingbigaimesh/native/source_contract.json`。headless 适配只设置 `NoGui=1` 并调用原 `Generate` / `GenerateCore`，不重写网格、节点合并、偏置、焊锡或恢复过程。

使用 `pingbigaimesh_*` 11 个公共工具。安装、通用 MCP 与插件接入见 `docs/INTEGRATION.md`；不直接调用内部 Tcl/worker。

1. `runtime_info` 查看配置，必要时配置本机 `hmbatch.exe`；原生 runtime 工作目录必须为 ASCII 路径，或具有可用的 Windows 8.3 短路径别名。
2. `inspect` 冻结副本，查询实际 Solid ID、basic 料厚、源/目标面组。通过 `job_result` 读取结果。
3. `plan` 指定 HM/STP/STEP、`component_names` 或 `solid_ids`（二选一）、FRONT/BACK、stage 和参数。HM 的 `output_path` 必须省略或等于输入；STP/STEP 只能使用固定的 `<输入stem>-mesh.hm`。
4. 展示同一计划并取得明确确认，然后 `run(confirmed=true)`。
5. `job_status` / `job_result` 等待终态。只有嵌套 `success=true`、`status=completed`、`validation_status=passed`、`validation_passed=true` 和 `output_path` 才交付指定阶段成果。

## 约定

- 默认 `auto`；`surface` 保存混合源面网格，`volume` 使用该 HM 再生成本体/焊锡。每阶段重新 plan。HM 输入各阶段都在验收后写回同一路径；STP/STEP 首阶段生成 `<stem>-mesh.hm`，后续使用该路径。
- `surface --allow-surface-pending` 在源面质量失败时只记录 `partial` / `surface_pending`，不发布或返回诊断 HM；失败结果只返回最近一个已验收的上一步 HM（无则原输入；STP/STEP 无已验收网格时返回零文件）并清理中间文件。调用方必须自行提供包含所选实体已保存源面壳网格的修复 HM，再以相同选择重新 plan `volume`；partial 不可 retry。
- FRONT/BACK 依全局 Z；本体 native basic 料厚、反 CAD 外法向偏置、固定一层；焊锡沿 FRONT -Z / BACK +Z，也固定一层。
- 默认尺寸 0.5、最小源面尺寸 0.05、Jacobian 0.7、焊锡高度 0.05，全部为模型坐标单位。
- 组件名 `<owner>-CJ-R-SAC305` 的旧焊锡仅在计划显式 `replace_solder=true` 时允许替换；其它对象/引用仍需保持。
- 读取失败 result 中的错误和 `fallback_path` / `fallback_sha256`；日志与中间文件已清理。确认同一请求后从原始输入完整 retry，不依赖 Tcl 会话缓存。
- 运行中的作业使用临时 SQLite 账本和跨进程原生锁；终态结果被消费且所有作业清理完成后删除账本和 WAL/SHM，`native.lock` 作为共享互斥 inode 保留。当前进程内可重复查询结果并执行确认重试。

迁移时交付源码/wheel、通用 SKILL 和接入文档，在新机器重新安装 Python 环境并配置软件路径/MCP command。MCP 与插件任选接入，共享任务时指向同一 runtime。

验收包括完整 Jacobian 覆盖、Hex8/Wedge6、正体积、重复/退化连接、闭合边界、本体连通性、焊锡共节点/方向/高度/实际路径长度、原对象及引用保持。`solver_ready=false`；surface 成功不是体网格完成，离线通过不是任意实体的原生成功。

## 实机验收状态

当前源对齐版本已通过 HyperMesh 2020.0.0.71 隔离薄块验收，覆盖 STP、HM 原位、FRONT/BACK、分步、焊锡替换、取消/重试和终态清理。`allow_surface_pending` 质量失败后的修复续跑仍待原生验收；历史记录不替代当前代码哈希对应的验收结果。
