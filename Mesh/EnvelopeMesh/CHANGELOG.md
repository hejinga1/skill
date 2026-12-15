# Changelog

## Unreleased

- 恢复 `min_layers=1..1000` 的上游参数范围。
- 新增显式 `allow_partial`：逐目标执行、记录 `target_results`、清理失败目标新增实体，并在至少一个目标成功时发布 partial HM。
- partial 结果使用 `validation_status=passed_for_successful_targets`，`solver_ready=false`，禁止 retry；真实 HyperMesh 部分成功路径尚未验收。

## 0.1.0（初始本地工程，未发布）

- 从 `envelope.tcl` 抽取无头核心：移除 GUI 面板、Savehm 与选择入口，保留切片、solidblock、逐片 solidmap、equivalence 与组件迁移算法。
- 新增 headless driver：inspect / run / validate，支持 components 与 solids 两种目标模式并冻结逐目标基线。
- 新增独立重载验收：Hex8 类型/Jacobian/正体积/重复连接/闭合外边界、包围盒一致、体积比、原模型结构/引用快照、仅允许目标组件新增实体。
- 独立 API、JSON CLI、10 工具 MCP 与可选 Hermes 薄适配器，共用 contracts.py。
- config.toml、软件路径优先级、可迁移存储目录；SQLite 持久任务、独立 worker、OS 原生锁、取消、日志、无主任务恢复和确认重试。
- 输入/参数/软件配置/代码绑定；输出拒绝覆盖，失败不发布；`solver_ready=false`。
- 可安装 wheel、安装/连接导出/离线验证脚本、CI、Agent 接入说明。
- 真实 HM 端到端验收仍待执行，算法分发授权待确认。