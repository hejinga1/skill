# Changelog

## 0.1.0（初始本地工程，未发布）

- 从 `fpcmesh.tcl` 抽取无头核心：移除 GUI 面板、Savehm、组件选择面板与一键存盘流程，保留薄壁识别、工作副本清理、硬点、逐面 tria→quad→优化与厚度拉伸算法。
- 新增 headless driver：inspect / run / validate，按用户组件顺序逐实体执行并冻结逐实体基线。
- 新增独立重载验收：Hex8 类型/Jacobian/正体积/重复连接/闭合外边界、层数整除、网格与几何体积比、圆弧内部硬点与分段、原模型结构/引用快照、仅允许目标组件新增实体。
- 独立 API、JSON CLI、10 工具 MCP 与可选 Hermes 薄适配器，共用 contracts.py。
- config.toml、软件路径优先级、可迁移存储目录；无开发机路径回退。
- SQLite 持久任务、独立 worker、OS 原生锁、取消、日志、无主任务恢复和确认重试。
- 输入/参数/软件配置/代码绑定；输出拒绝覆盖，失败不发布；`solver_ready=false`。
- 可安装 wheel、安装/连接导出/离线验证脚本、CI、Agent 接入说明。
- 真实 HM 端到端验收仍待执行，算法分发授权待确认。
