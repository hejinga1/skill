# Changelog

## Unreleased — 指定原脚本对齐（2026-12-16）

- 严格以用户指定 `PluginResourcePack/Mesh/Glassmesh.tcl` 为依据，212 个非 GUI 过程的名称、参数及函数体保持原样，新增 `source_contract.json` 聚合指纹回归检查。
- run 直接调用原 `generateGlassMesh` 四步入口，不由适配器重写或重排 partition/硬点/面网格/实体步骤。
- 默认圆弧系数恢复为原脚本 `1.1`，取消适配层的 `1.2` 默认覆盖；`prepareSetTemplate` 恢复原文件检查，并保留原命名规范 helper。
- 外层仅保留协议、隔离 HM、保存/独立验收、失败回退与清理，不执行原 GUI 回调。
- driver 复现原自动按钮的前置保存和单一 `withPerfOptions { generateGlassMesh }` 调用；组件选择后调用原 `normalizeGlassCompName`，预留对象在冻结副本内按原脚本逻辑处理。
- 恢复 GlassMesh 专用的仅 HM 输入、新 HM 输出契约；发布临时文件改用 `glassmesh` 所有权标识，禁止覆盖源模型或已有输出。
- queued 取消立即清理；中断任务先恢复所属进程再清理；所有终态删除任务目录，只保留计划指定的一个 HM 和 runtime 状态库/并发锁。
- 同步项目和 CAEToolkit Skill、README、集成指南及 provenance；离线 244 项（242 passed、2 skipped），完整圆角玻璃正向验收仍待完成。


## 此前本地适配记录（以下默认值/入口/模板策略已由上方约束替代）

- 以原始 `Glassmesh.tcl` 为算法来源重建 headless `Glassmesh_core.tcl`：补齐二次 9→17 切割、角区 Mapping、最终审计和人工恢复 helper；移除 GUI/Tk 选择、保存、面板与自动启动入口。
- driver 增加 `secondary_split` 阶段，按源脚本自动顺序执行；plan 的阶段列表同步更新。
- 同步项目 Skill、CAEToolkit canonical Skill、README、集成指南与 provenance，明确“core 已包含”与“公共 API 已暴露”的区别。
- 当前源同步 core 仅完成离线验证；旧 0.2.1 core 的 TX1120-LCM 实机验收记录不视为新 core 验收。
- 复查修复：driver 自动从 HyperMesh 安装解析 Abaqus explicit 模板并生成作业临时 `hypermesh.ini`，core 接受模板文件或目录；独立重载新增 14 集合精确划分、无重复和涂层节点耦合验收。
- plan 阶段提前校验精确组件名与 material 匹配，避免确认后才在原生预检失败（已由上方原脚本组件命名流程替代）。


- 根据原始 `Glassmesh.tcl` 补齐 Skill 能力映射：自动/手动分阶段、二次 9→17 切割、人工面网格/冷重载恢复、角区 Mapping、`bandPolicy` 和诊断报告；明确当前 portable API 的暴露边界。
- 同步项目 Skill、CAEToolkit canonical Skill、README、集成指南与 provenance，未把原脚本未暴露能力表述为 MCP 已支持。

- 此前本地 core 修订：细分几何侧面特征线两遍清理、切分失败自动重试、体积校验容错；去掉末尾自动弹面板调用。
- 桥接层 driver：每个网格阶段用 withPreservedMarks 包裹（与验证过的 UI 流程一致）。
- 校验层 validation：实体类型 canonical 大小写不敏感；允许原组件体单元归属增长；未建模实体只校验存在性；mesh_min_size 硬下限调整为 0.5x。
- 上述旧 core 曾在 HyperMesh 2020 + TX1120-LCM 上完成 dispatch run/validate 端到端验收（168600 Hex8）。

## 0.2.1（本地CI/文档修订，未发布）

- 独立GitLab CI用临时环境测试、标准构建及安装后MCP发现验证，核对源码/资源/文档一致性。
- 新增docs/GITLAB.md并纳入安装包；不改变原生算法，不自动发布或执行真实CAE。

## 0.2.0

- 独立 API、JSON CLI、10 工具 MCP 与可选 Hermes 薄适配器，共用 contracts.py。
- config.toml、软件路径优先级、可迁移存储目录；无开发机路径回退。
- SQLite 持久任务、独立 worker、OS 原生锁、取消、日志、无主任务恢复和确认重试。
- 输入/参数/软件配置/代码绑定；重试从冻结输入完整重跑，不跨会话恢复 Tcl 状态。
- 原算法移动至 native/，字节摘要保持不变；新增 inspect、保守命名冲突检查及 Hex8 质量/结构验收。
- 第二 HyperMesh 进程重载复验；失败不发布，输出拒绝覆盖，solver_ready=false。
- 可安装 wheel、安装/连接导出/离线验证脚本、CI、Agent 接入说明。
- 测试不再依赖原脚本绝对路径。真实 HM 端到端验收仍待执行，算法分发授权待确认。

### 0.1.0 迁移（接口破坏性变化）

- MCP `plan_mesh`/`run_mesh` 改为 `glassmesh_plan`/`glassmesh_run` 及完整任务工具。
- plan 返回统一信封中的 plan 字段；CLI run 可读取完整信封或 plan 对象。
- run 不再同步返回模型，返回 queued/job_id；用 job_result 或 CLI --wait 获取终态。
- 移除绕过任务/独立验收的同步 core.run/run_native 入口；公共入口为 API.call。
- 原 HYPERMESH_BATCH_EXE/GLASSMESH_TIMEOUT_SECONDS 改为 config.toml/GLASSMESH_HYPERMESH_PATH。
- integrations/hermes-plugin 移至 integrations/hermes/adapter，插件注册相同的10工具。

## 0.1.0

实验性同步桥接：输入副本、计划确认、无 UI Tcl、CLI/MCP 和可选插件；仅同一原生会话体单元数重载检查。
