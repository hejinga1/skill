---
name: pingbigaimesh
version: 0.1.0
description: Inspect, plan and mesh thin shield covers into mixed Hex8/Wedge6 bodies and solder using portable HyperMesh tools.
platforms: [windows]
---

# pingbigaiMesh — 屏蔽盖混合网格

使用 `pingbigaimesh_*` 11 个公共工具。安装、通用 MCP 与插件接入见 `docs/INTEGRATION.md`；不直接调用内部 Tcl/worker。

1. runtime_info 查看配置，必要时配置本机 hmbatch.exe。
2. inspect 冻结副本，查询实际 Solid ID、basic 料厚、源/目标面组。通过 job_result 读取结果。
3. plan 指定 HM、新输出路径、component_names 或 solid_ids（二选一）、FRONT/BACK、stage 和参数。
4. 展示同一计划并取得明确确认，然后 run confirmed=true。
5. job_status/job_result 等待终态。只有嵌套 success=true、completed、validation_status=passed、validation_passed=true 和 output_path 才交付指定阶段成果。

## 约定

- 默认 auto；surface 保存混合源面网格，volume 使用该 HM 再生成本体/焊锡。每阶段重新 plan。
- `surface --allow-surface-pending` 可在源面质量失败但已有壳网格时发布诊断 HM；partial 不是质量通过。修复后以同一选择重新 plan `volume`，从保存的源面壳继续；partial 不可 retry。
- FRONT/BACK 依全局 Z；本体 native basic 料厚、反 CAD 外法向偏置、固定一层；焊锡沿 FRONT -Z / BACK +Z，也固定一层。
- 默认尺寸 0.5、最小源面尺寸 0.05、Jacobian 0.7、焊锡高度 0.05，全部为模型坐标单位。
- 组件名 `<owner>-CJ-R-SAC305` 的旧焊锡仅在计划显式 replace_solder=true 时允许替换；其它对象/引用仍需保持。
- 读取失败 result/log 后，确认同一请求再 retry。结果和日志可重复查询，重试不依赖 Tcl 会话缓存。

迁移时交付源码/wheel、通用 SKILL 和接入文档，在新机器重新安装 Python 环境并配置软件路径/MCP command。MCP 与插件任选接入，共享任务时指向同一 runtime。

验收包括完整 Jacobian 覆盖、Hex8/Wedge6、正体积、重复/退化连接、闭合边界、本体连通性、焊锡共节点与高度、原对象及引用保持。`solver_ready=false`；surface 成功不是体网格完成，离线通过不是任意实体的原生成功。
