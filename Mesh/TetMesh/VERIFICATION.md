# 验证记录

## 本轮整改（2026-12-16）

- STP/STEP→`<stem>-mesh.hm`；HM 独立验收后原子提交到输入原路径，不另存第二个最终 HM。
- 当前内置脚本网格算子保持，默认参数与脚本一致；默认不四角加密，开启自动优化，禁止 GUI 启动。
- 原位复制/提交失败、复制后取消、外部修改输入、STP 无验收网格、优化失败的原位回退及重复查询、queued取消清理已有回归。
- 已执行 TetMesh 207 项回归通过、CAEToolkit 44 项通过；独立 stdio MCP 初始化/12 个共享 Schema 发现通过，Python AST 通过。
- 实际 HyperMesh 2020 / SimLab 2026 合成小模型 9 用例通过：HM inspect、原位默认生成/自动优化、check；STP inspect、生成 `<stem>-mesh.hm`/默认自动优化、check；HM/STP 错误选择失败；运行中取消。
- 两个生成用例的 generation_status、optimization_status 均 success，独立重载 validation_passed=true；全部 9 个作业中间目录已删除，返回文件数均最多一个，STP 源哈希不变，HM 原位内容已更新，失败/取消没有覆盖原始输入。
- 软件调用采用 hmbatch 和 SimLab -nographics/隐藏进程；本轮没有运行 GUI 入口。以上是合成小模型证据，不代表任意生产模型、所有原生兜底或四角路径均已验收。
- 当前 `tet_mesh_opt-1.0.2-py3-none-any.whl` 标准构建、包内源码逐字节检查、非 editable 隔离安装通过；隔离导入确认新输入模式和 publication 模块，已安装 MCP 12 Schema 精确匹配且 runtime-info 通过。临时构建/安装文件已删除，未发布或安装到用户 Skill 环境。
- `tet-mesh-opt` 包装 Skill 校验及 ZIP 结构检查通过；临时构建文件已删除。
- 临时文件使用受控登记，终态清理；服务任务记录不是模型交付物。

## 历史记录（不替代本轮原位/STP 验收）

下述为历史原生验证记录。旧版本的路径、检查点复用及一次性结果读取策略已被本轮契约替代，不能引用旧包作为当前整改交付。

环境：Windows x64、Python 3.12.13、HyperMesh 2020.0.0.71、SimLab 2026。
算法基线 `2026.11.14-single.13`，本工程修订 `portable.1`。
验证使用单独生成的 2 × 1.5 × 0.8 mm 解析 STEP 长方体；HM 验证副本含材料、属性、Assembly 和已有空 `opt_cube` 组件。

## 原生验证

| 验证项 | 结果 |
| --- | --- |
| STEP 导入、实际 ID 查询及 HM 独立重载 | 通过 |
| 普通四面体划分 + 自动优化 | 通过，原始生成 132 个 Tet4 |
| 原生最短边/高度、坍塌比、正体积、Jacobian、最大边、边界闭合/非流形与源几何验收 | 通过 |
| 已有网格独立优化 | 通过，生成独立候选，原源网格保留 |
| 已有 opt_cube 名称冲突 | 保留旧组件；新结果使用 opt_cube_1，后续独立优化使用 opt_cube_2 |
| 材料/属性及 Assembly/Module 数据保持 | 原生保存及第二进程重载通过 |
| 四角范围预览与分割加密 | 通过；原始 body 未混入工作副本导出 |
| HyperMesh 原生兜底生成与质量/重载 | 通过，181 个 Tet4 |
| 原生任务取消 | 正确返回 cancelled，无成果成功声明 |
| 取消任务后的重试 | 重新执行及独立重载通过 |
| 已验证生成检查点复用 | 通过，solid 的 resumed=1 |
| 不满足严格最大边阈值的任务及其重试 | 均正确失败，不因复用检查点变为成功 |
| 验证输入文件哈希保持 | 通过 |

原生详细回执位于 `.runtime/verification/`：
`native-verification.json`、`fallback-verification.json`、`retry-verification.json`。
这些记录同时保留明确的阶段状态、输入/输出哈希、实际组件映射及日志路径。

## 通用接口与接入

- 16 项自动检查全部通过，覆盖路径优先级、配置提醒、参数约束、持久取消/互斥、Tcl 控制流、优化资产编译及受控 Module 归属。
- 独立 stdio MCP 初始化及 12 个工具发现通过；软件路径未配置时可发现工具并得到配置提醒。
- 独立核心复制到含空格的新目录，在隔离 Python 启动下阻断 Hermes/tools/gateway/opencode/geom_clean 导入，12 个工具及配置位置解析通过。
- Hermes 实际注册审查：新增 12 个 plugin 工具；CLI 可见 140，总注册 199，Schema/handler 问题 0，18/18 既有只读 smoke 通过。
- 独立环境 `pip check` 通过。网络依赖下载阻塞时使用本机同版本已安装依赖离线建立独立环境；运行时不引用原依赖环境。
- 核心 API/CLI 无第三方运行依赖；MCP 依赖独立安装的 SDK。
- 非 editable wheel 在新目录以 --no-deps 安装通过；原生资产和 share/tet-mesh-opt 的 SKILL/配置说明完整。
- Hermes skill_view('tet-mesh-opt') 返回 available；新会话可加载已启用的 plugin。

## 本次原生验证发现并修复

- 优化静态求解器导出造成 mm → m 缩小：统一显式毫米系统与原始网格导出。
- 修复前加入候选体积/范围验证；使用文档支持的节点合并模式。
- 原生兜底参数嵌套 Tcl 列表形成字面花括号：改为平坦参数字符串。
- 四角导出消费残留跨实体类型 mark：清空 mark 并设置明确几何显示数组。
- 纯 FE 候选无 CAD bounding box：通过真实节点坐标计算范围。
- 原生 HM 重载几何浮点量化：使用严格数量/ID/引用匹配及 1e-7 量级数值比较。
- 仅允许本作业候选加入原 Module/Assembly，未授权引用变化仍拒绝。

本记录不表示任意模型/软件版本全部适用。当前契约是毫米、全局 XY 四角、Tet4 候选及原模型引用保持；节点/单元级引用不自动映射到候选，solver_ready=false。
