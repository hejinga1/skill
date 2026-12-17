# Agent / 项目接入指南

## 安装与工具发现

在执行机器的 Python 环境安装 `glassmesh-bridge`。API/CLI 无第三方运行依赖；MCP 使用 `.[mcp]`。远程 Agent 的文件路径属于执行机，不属于聊天客户端。

```python
from glassmesh.api import API
api = API(home=r"<数据目录>", config_path=r"<执行机上的 config.toml>")
print(api.tools())
print(api.call('glassmesh_runtime_info'))
```

MCP 启动：

```text
<已安装包的Python> -m glassmesh.mcp_server --home <数据目录> --config <config.toml> --transport stdio
```

客户端注册配置模板见 `mcp.connection.example.json`。工具前缀按客户端发现结果为准；不要直接调用内部 Tcl 或 worker。

## 公共工具

| 工具 | 契约 |
| --- | --- |
| glassmesh_runtime_info | 配置/路径/版本，只读，不检查软件许可证 |
| glassmesh_inspect | 原生只读检查冻结副本，返回真实组件 ID/名称/数量及模型哈希 |
| glassmesh_plan | 文件指纹/参数/新输出路径校验；返回 plan，不启动 HyperMesh |
| glassmesh_run | 同一 plan + confirmed=true；返回 queued/job_id |
| glassmesh_job_status | 状态与阶段进度 |
| glassmesh_job_result | 最终执行和独立重载验收结果 |
| glassmesh_job_log | 有界日志尾部 |
| glassmesh_cancel_job | 取消本 runtime 的任务 |
| glassmesh_retry_job | 对同一失败计划重新确认后完整重跑 |
| glassmesh_list_jobs | 共享 runtime 的任务列表 |

所有入口共享 `contracts.py`。未知字段、无效类型或越界参数会拒绝。不会接受 arbitrary Tcl、任意命令或脚本路径。

## 与原始 Glassmesh.tcl 的能力边界

严格依据指定来源标识 `PluginResourcePack/Mesh/Glassmesh.tcl`（相对标识，不是运行时路径；原文件位置由用户/部署配置提供），212 个非 GUI 过程的参数和函数体保持原样，SHA-256 为 `01a67f198008f0a8b893548fd816dd91c8809b7515901db14f36dda92a6b2c26`。run 直接调用原 `generateGlassMesh`，顺序为 partitionGlass → addCornerHardPoints → meshGlassFaces → finishGlassMesh；driver 复现原自动按钮的前置保存与 `withPerfOptions { generateGlassMesh }` 调用，并通过原 `normalizeGlassCompName` 处理组件命名。默认圆弧系数为原 `1.1`，不保留适配层 1.2 覆盖。源指纹见 `src/glassmesh/native/source_contract.json`。原 GUI 回调不作为公共工具，协议/HM 隔离/验收/清理在外层完成。

原始脚本具备自动全流程、手动分阶段、二次区域切割（9→17）、人工面网格/冷重载恢复、角区 Mapping 修复、`bandPolicy=auto|forceSkip|forceStrict` 和四类诊断报告。当前 portable API 只暴露单实体自动全流程：

- 已包含并自动执行：九宫格切分、接缝抑制、二次 9→17 切割、四角/缺口硬点、表面网格、角区 Mapping、上下壳投影、Hex8 拉伸、14 个集合、最终审计和独立重载验收。
- 未暴露为公共工具：手动分阶段、人工面网格恢复、`bandPolicy` 覆盖、诊断报告。
- core 内保留人工恢复 helper，但公共 API 未暴露跨会话恢复，retry 从原始 HM 完整重跑；诊断报告仅有按需加载器，`Glassmesh_debug.tcl` 未随包内置。

遇到未暴露能力时停止并说明缺口，不得伪造阶段成功或把内部 Tcl 过程表述为独立 MCP 工具。正常 portable run 已自动包含二次切割与 Mapping。详细能力映射见 [`../SKILL.md`](../SKILL.md)。

## 必须遵守的确认流程

1. 用户指定存在的 `.hm`、玻璃组件名与新输出路径。
2. `inspect` 查看组件是否为单实体、无已有单元。eligible 仅表示名称/数量符合初筛，不能证明几何适配算法。
3. `plan` 返回完整计划。展示输入、输出、参数、可能失败和几何改动风险，取得针对该计划的明确确认。
4. 调用 `run`，不得凭最初“处理玻璃”请求替用户自动确认。
5. 查询结果：外层 `success` 表示查询成功，真正验收在嵌套 `result`。
6. 只交付验收通过且明确输出路径的新模型；失败返回最近一个已验收的上一步 HM（无则原输入），并清理全部中间文件。组件改名严格沿用原脚本逻辑，不自动重试。

计划摘要只检测计划变化，不是用户授权签名。计划变更、输入变更、代码变更或已有目标文件要求重新计划并确认。0.2.0 的 inspect/run/retry 是异步任务，不兼容 0.1.0 同步返回模型的语义。

## 配置与并发

- home：API/CLI 显式值 > GLASSMESH_HOME > 源码工程目录 > 用户目录 `.glassmesh`。
- config：显式路径 > GLASSMESH_CONFIG > `<home>/config.toml`。
- 软件路径：调用参数 > GLASSMESH_HYPERMESH_PATH > `[software] hypermesh_path`。
- runtime：GLASSMESH_RUNTIME > `[storage] runtime_directory` > `<home>/.runtime`。
- 默认成果根：GLASSMESH_OUTPUTS > `[storage] output_directory` > `<home>/outputs`；真正输出仍由 plan 显式指定。
- 配置文件中的相对路径相对于该文件解析；请求模型/输出相对路径相对于调用进程当前目录解析，跨 Agent 建议绝对路径。
- MCP 每次请求加载配置；后台任务使用提交时冻结的配置。

同一 runtime 共享作业库与文件锁。不同 runtime 的锁独立；若希望全局串行，必须让所有 Agent 使用同一 runtime。runtime 是可信本机数据目录，不是多租户权限隔离；取得它的读写权限即可查询/取消其中的任务。

## 原生约束和结果边界

Windows + HyperMesh 2020。runtime 必须是 ASCII 或有可用的 8.3 短路径别名。安装目录及模型路径用短路径/UTF-8 Tcl 参数传递，实际版本兼容性仍需原生测试。

算法生成 Hex8；默认参数与指定原脚本一致（包括 `corner_arc_factor=1.1`），不自动换算模型单位。组件名在原生执行时按原 `normalizeGlassCompName` 规则处理；既有空涂层组件、旧目标集合和 tempcomp 视为本任务拥有的可变对象，可在冻结副本内创建、清理或重建，不修改源 HM。涂层组件若已有非空单元，仍可能触发最终集合精确划分验收失败。输入或模型姿态不适用时应停止，不擅自修复几何或改变算法。

HyperMesh 安装须提供 Abaqus explicit 模板。driver 在原生运行时从 `hm_info -appinfo SPECIFIEDPATH TEMPLATES_DIR` 解析 `feoutput/abaqus/explicit`，并写入本次作业临时 `hypermesh.ini`；core 保留原过程的模板文件检查，不把目录当作模板文件。若作业目录已有旧 `hypermesh.ini`，将其作为显式覆盖配置保留。

结构快照核查已有实体 ID、几何范围、节点坐标、单元连接、组件几何归属与可查询引用，不是求解器卡片/全部材料字段的逐字节审计。独立重载还会核查 14 个集合非空、无重复、精确划分全部涂层壳单元，以及涂层节点与体网格耦合。质量检查不证明所有几何适配、实际空间层数或求解可用性；涂层壳质量在源算法中为 warning 级，Hex8 体单元按 `jacobian` 阈值强制验收。`solver_ready=false`，真实端到端验收尚未完成。

输出失败不发布；取消/超时没有算法兜底。queued 取消立即清理任务目录；running/中断任务先清理记录的进程，再删除冻结输入、脚本、日志、报告、基线、验收快照和发布临时文件。runtime 仅保留任务状态库与并发锁。重试不改变输出路径、不复用跨会话阶段；输入/代码漂移必须创建新计划。
