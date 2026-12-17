# Changelog

## 原脚本对齐与默认层数（2026-12-17）

- 公共 `head_layers` 默认改为 1，API 计划与 Tcl driver 均显式传入；原 Tcl 过程签名默认 2 及函数体保持不变。
- 移除任意轴向/斜器件扩展，不提供 `adapt_oblique` 参数；严格沿用原脚本 ±Z 轴识别。
- 真实 HyperMesh 端到端尚未验收，`native_end_to_end_verified=false` 保持。

## Unreleased — 指定原脚本对齐（2026-12-16）

- 严格以用户指定 `PluginResourcePack/Mesh/Screwmesh.tcl` 为依据，21 个非 GUI 过程的名称、参数及函数体保持原样，新增 `source_contract.json` 聚合指纹回归检查。
- 撤销对原圆识别的拓扑改写，保留原 `nodecleartempmark`，不为适配测试更换算子。
- 主流程一次调用原 `GenScrewAndHole` 完整选择列表，不再在适配器内分组改调另一入口。
- `structure_tet` 调用原 `ScrewMesh`，保留固定 30 孔分段、原位 INP 交换和两次 `inpclean.bat`；外层只准备用户资源及完成 HM 交付/验收。
- 取消当前入口对原导入组件的自行重映射，按原过程实际输出的精确快照独立验收。
- 同步 Skill、README、集成指南、provenance 和 CAEToolkit 包装 Skill；离线 276 项（275 passed、1 skipped），原入口的真实模型验收仍待完成。

## 此前本地适配记录（以下实现已由上方原入口替代）

- 修正螺丝轴向说明为近似 ±Z（法向容差约 0.05）。
- 修复 MCP/API 省略可选 `structure_component_names` 时的数组默认值缺陷。
- 新增可选 `stage=structure_tet`：配置 SimLab `-auto` 启动器、meshopt 与 input-clean 脚本后，执行四面体划分、外部优化/清理、重新导入和独立 Tet4/Tet10 重载验收。
- 暴露 `collapse` 与 `holnum`；结构件阶段不再要求提供螺丝组件。
- INP 重新导入后将元素重映射到原结构件组件并清理导入临时组件；meshopt 保持上游 `input output collapse mesh_min_size` 参数契约。
- 结构件 Tet 验收新增重复连接检查；INP 导出仅包含目标结构件组件。
- 未配置 SimLab 时保持原 Hex8 路径；新增 SimLab 执行链尚未完成真实软件验收。

## 0.1.0（初始本地工程，未发布）

- 从 `Screwmesh.tcl` 抽取无头六面体核心：移除 GUI 面板、Savehm、选择入口与 SimLab 四面体修复流程，保留螺栓识别、孔圆读取/角度对齐、hexBolt 生成与 Jacobian 修复。
- 新增 headless driver：inspect / run / validate，冻结逐组件螺栓数、单元集合与包围盒基线。
- 新增独立重载验收：Hex8 类型/Jacobian/正体积/重复连接/闭合外边界、单元包围盒一致、原模型结构/引用快照、仅允许螺丝组件新增实体。
- 独立 API、JSON CLI、10 工具 MCP 与可选 Hermes 薄适配器，共用 contracts.py。
- config.toml、软件路径优先级、可迁移存储目录；SQLite 持久任务、独立 worker、OS 原生锁、取消、日志、无主任务恢复和确认重试。
- 输入/参数/软件配置/代码绑定；输出拒绝覆盖，失败不发布；`solver_ready=false`。
- 可安装 wheel、安装/连接导出/离线验证脚本、CI、Agent 接入说明。
- 真实 HM 端到端验收仍待执行，算法分发授权待确认。