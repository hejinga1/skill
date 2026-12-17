# 验证范围与原生验收状态

## 指定原脚本对齐验证（2026-12-16）

- 指定来源标识：`PluginResourcePack/Mesh/Glassmesh.tcl`（相对标识，不是运行时路径；原文件位置由用户/部署配置提供）；SHA-256 为 `01a67f198008f0a8b893548fd816dd91c8809b7515901db14f36dda92a6b2c26`。
- 212 个非 GUI 过程的名称、参数列表与函数体通过聚合 SHA-256 检查；默认 `corner_arc_factor=1.1` 与原命名空间/reset 一致。
- run 直接调用原 `generateGlassMesh`；原四步顺序已由 Tcl 受控替身验证。原 `prepareSetTemplate` 仅接受模板文件。
- 全套离线测试：244 项（242 passed、2 skipped）；Python AST、JSON 与 Tcl source 加载通过。
- 2026-12-16 源对齐轮次曾构建 `glassmesh_bridge-0.2.1-py3-none-any.whl`，包源码逐字节核对及非 editable 隔离目标安装通过；10 工具 API 与源合同资源发现通过。ScrewMesh/GlassMesh 两个包装 Skill ZIP 的结构校验通过，临时构建/安装文件已删除。本轮交付哈希与崩溃恢复修订尚未重新构建 wheel。
- stdio MCP：10 工具共享 Schema、计划与未确认执行拒绝通过；CAEToolkit 全套 44 项通过。以上均不代替真实圆角玻璃 HM 验收。
- Tcl 受控替身验证：组件改名走原 `normalizeGlassCompName`，run 保留前置保存并只调用一次 `withPerfOptions { generateGlassMesh }`。
- 清理回归验证：成功、失败、queued 取消和中断恢复均删除任务目录；发布成功不残留临时文件，失败只返回字节校验过的 HM。
- 当前 core SHA-256 为 `56116e2246bea612147e65d8e8ea06446cdabe7cf329bbd0a47ad76463bbe200`，原过程聚合指纹见 `source_contract.json`。
- 本轮未完成符合原算法形状要求的圆角玻璃 HM 全流程正向验收，`native_end_to_end_verified=false` 保持。普通方块不具备原九宫格切分所需圆弧/直线切点，不能用其失败结果替代圆角玻璃验收，也不据此修改原算法。
- 下述旧测试数量、构建/安装及模板目录兼容记录属于历史适配实现，不表示当前原入口已完成同等实机验收。

## 历史状态与当前验收边界

以下为历史适配轮次的状态与离线检查记录，不代表当前 `Unreleased` 源同步修订已完成同等实机验收。

历史状态：`Glassmesh_core.tcl` 以原始 `Glassmesh.tcl` 为算法来源重建为 headless core，并补齐二次 9→17 切割、角区 Mapping、最终审计和人工恢复 helper。GUI/Tk 选择、保存、面板和自动启动入口已移除。

**本次未启动真实 HyperMesh、未处理真实 HM、未证明生产可用。** `provenance.json` 中 `native_end_to_end_verified=false`。旧 0.2.1 core 的 TX1120-LCM 实机记录不视为本次源同步 core 的验收。

## 历史已执行的离线检查（不代表当前验收）

以下保留历史适配轮次的检查结果；当前源对齐版本的状态以上文“当前验收边界”为准，历史结果不表示当前原入口已完成同等实机验收。

- `pytest`：`57 passed`。
- stdio MCP：初始化通过，发现 10 个工具，`runtime_status="needs_configuration"`，`native_execution=false`。
- CAEToolkit Skill 校验：`glassmesh`，`valid=true`。
- 源码可迁移性：10 工具 API 可用，`harness_independent=true`，`native_execution=false`。
- 非 editable wheel：构建并在隔离目标安装通过；包内原生资产齐全，10 工具 API 可用，`harness_independent=true`，`native_execution=false`。
- Tcl headless 解析：core 可在 `tclsh` 以 UTF-8 source，定义 `finishGlassMesh`、`Mapping::replace` 和 `SecondarySplit::run`；不含 Tk/GUI 入口。
- 模板依赖：driver 在原生运行时从 HyperMesh `TEMPLATES_DIR` 解析 Abaqus explicit 模板并写入本次作业临时 `hypermesh.ini`；core 仅接受实际模板文件，干净 wheel 不再依赖外部 ini。
- 最终集合验收：14 个集合必须非空、无重复、精确划分全部涂层壳单元，且涂层节点必须与体网格耦合；独立重载会重复这些检查。
- provenance：JSON 解析通过，`algorithm_sha256` 与 core 实际 SHA-256 一致。

摘要：

- 上游 `Glassmesh.tcl` SHA-256：`01a67f198008f0a8b893548fd816dd91c8809b7515901db14f36dda92a6b2c26`
- 当前 core SHA-256：`e26be2d3f976d347fef0c247a10a06049dc673e25eec20d9303a702eb6088c89`
- 本次验证 wheel：`glassmesh_bridge-0.2.1-py3-none-any.whl`

## 离线模拟的边界

Tcl 测试替换 CAE 查询，证明控制流和验收条件，不证明 HM 2020 API 在真实模型上的全部兼容性。后台执行测试使用伪后端或故意拒绝的版本，不声称生成网格。

结构快照比较已有实体 ID、几何范围、节点坐标、单元连接、组件归属和引用，以及保存前/重载后的完整结构快照。它不逐字段审计所有求解卡片、材料值，不判断所有几何姿态/单位。Hex8/Jacobian/体积/最短边/重复连接/边界/14 集合检查不替代下游分析验收；层数主要是数量整除和原算法数量约束。

## 待执行的真实验收

由用户明确提供隔离的非生产单实体玻璃 HM、组件名、hmbatch.exe 和新输出路径：

1. inspect 确认组件计数；记录既有 tempcomp、目标涂层组件和目标集合，确认源 HM 不被覆盖，相关对象只在冻结副本中处理。
2. 生成计划并取得针对该计划的明确执行确认。
3. 完整运行；核查 mesh 阶段原生日志和独立重载质量/结构回执。
4. 在 HyperMesh 中人工查看九宫格、二次切割、角区 Mapping、厚度层、14 集合覆盖和质量。
5. 非目标模型引用检查，并根据实际下游求解器判断适用性。
6. 用专用验证模型测试取消、超时、worker 中断、进程树清理和确认重试。
7. 保存软件版本、输入/输出 SHA-256、模型适用说明及可脱敏回执。

特别需实测：HyperMesh 的实体查询/引用 API、Hex8 节点顺序、二次切割与 Mapping 的真实模型兼容性、浮点重载容差、hmbatch 进程树行为和中文/短路径约束。失败时不得放宽检查直接宣布成功。
