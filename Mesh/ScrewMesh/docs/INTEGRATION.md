# Agent / 项目接入指南

## 指定源脚本约束

严格以指定来源标识 `PluginResourcePack/Mesh/Screwmesh.tcl`（相对标识，不是运行时路径；原文件位置由用户/部署配置提供）为计算依据，21 个原过程的参数和函数体保持原样，SHA-256 为 `3a6b9c5f5707f4e226bac58cf76cd2a6a3ce28d7b03d8cf1a371007a8041143d`。Hex8 一次调用原 `GenScrewAndHole` 全部选择；结构件阶段调用原 `ScrewMesh`，保留固定 30 孔分段和两次 input-clean batch。不要自行修改原圆识别、孔处理、节点清理或重排原链路。源指纹见 `src/screwmesh/native/source_contract.json`，原 GUI 回调不作为 MCP 工具；隔离、协议、验收及清理在外层进行。

## 安装与工具发现

在执行机器的 Python 环境安装 `screwmesh-bridge`。API/CLI 无第三方运行依赖；MCP 使用 `.[mcp]`。远程 Agent 的文件路径属于执行机，不属于聊天客户端。

```python
from screwmesh.api import API
api = API(home=r"<数据目录>", config_path=r"<执行机上的 config.toml>")
print(api.tools())
print(api.call('screwmesh_runtime_info'))
```

MCP 启动：

```text
<已安装包的Python> -m screwmesh.mcp_server --home <数据目录> --config <config.toml> --transport stdio
```

客户端注册配置模板见 `mcp.connection.example.json`。工具前缀按客户端发现结果为准；不要直接调用内部 Tcl 或 worker。

## 公共工具

| 工具 | 契约 |
| --- | --- |
| screwmesh_runtime_info | 配置/路径/版本，只读，不检查软件许可证 |
| screwmesh_inspect | 原生只读检查冻结副本，返回组件 ID/名称/实体与单元计数、识别到的螺栓数、包围盒 |
| screwmesh_plan | 文件指纹/参数/新输出路径/组件列表校验；返回 plan，不启动 HyperMesh |
| screwmesh_run | 同一 plan + confirmed=true；返回 queued/job_id |
| screwmesh_job_status | 状态与阶段进度 |
| screwmesh_job_result | 最终执行和独立重载验收结果 |
| screwmesh_job_log | 有界日志尾部 |
| screwmesh_cancel_job | 取消本 runtime 的任务 |
| screwmesh_retry_job | 对同一失败计划重新确认后完整重跑 |
| screwmesh_list_jobs | 共享 runtime 的任务列表 |

所有入口共享 `contracts.py`。未知字段、无效类型或越界参数会拒绝。除显式配置并冻结的 SimLab meshopt/input-clean 脚本外，不会接受 arbitrary Tcl、任意命令或脚本路径。

## 目标字段

- `screw_component_names`：精确螺丝组件名列表（0..50）；`stage=screws` 时至少 1 个，每个组件当前不得有单元。
- `structure_component_names`：精确结构件组件名列表（0..50），用于孔圆硬点角度对齐或 `stage=structure_tet`；同样不得有单元。
- `stage=screws` 需要螺丝组件；`stage=structure_tet` 需要结构件组件且不需要螺丝组件。两组名称必须互斥；重复名称会被拒绝。
- `parameters.collapse` 为 `(0,1]`，`parameters.holnum` 为 `1..1000` 的整数。
- `parameters.head_layers` 为螺帽轴向层数，默认 1，可显式设置为 1..50。公共计划始终显式传入，原 Tcl 过程签名默认 2 仅保留作源一致性，不改变公共默认执行一层的约定。
- 不提供 `parameters.adapt_oblique`；严格保留原脚本近似 ±Z 轴识别，不增加任意轴向或斜孔适配。

## 必须遵守的确认流程

1. 用户指定存在的 `.hm`、螺丝/结构件组件名与新输出路径。
2. `inspect` 查看组件计数、已有单元、识别到的螺栓数和包围盒；bolt_count 仅为识别初筛。
3. `plan` 返回完整计划。展示输入、输出、参数、结构件列表、可能失败和几何改动风险，取得针对该计划的明确确认。
4. 调用 `run`，不得凭最初“划螺丝”请求替用户自动确认。
5. 查询结果：外层 `success` 表示查询成功，真正验收在嵌套 `result`。
6. 只交付验收通过且明确输出路径的新模型；失败返回最近一个已验收的上一步 HM（无则原输入），并清理全部中间文件，不自动改名或重试。

计划摘要只检测计划变化，不是用户授权签名。计划变更、输入变更、代码变更或已有目标文件要求重新计划并确认。inspect/run/retry 是异步任务。

## 配置与并发

- home：API/CLI 显式值 > SCREWMESH_HOME > 源码工程目录 > 用户目录 `.screwmesh`。
- config：显式路径 > SCREWMESH_CONFIG > `<home>/config.toml`。
- 软件路径：调用参数 > SCREWMESH_HYPERMESH_PATH > `[software] hypermesh_path`。
- SimLab 路径：`SCREWMESH_SIMLAB_PATH` > `[software] simlab_path`；脚本分别为 `SCREWMESH_MESHOPT_SCRIPT` / `SCREWMESH_INPCLEAN_SCRIPT` > 配置。
- runtime：SCREWMESH_RUNTIME > `[storage] runtime_directory` > `<home>/.runtime`。
- 默认成果根：SCREWMESH_OUTPUTS > `[storage] output_directory` > `<home>/outputs`；真正输出仍由 plan 显式指定。
- 配置文件中的相对路径相对于该文件解析；请求模型/输出相对路径相对于调用进程当前目录解析，跨 Agent 建议绝对路径。
- MCP 每次请求加载配置；后台任务使用提交时冻结的配置。

同一 runtime 共享作业库与文件锁。不同 runtime 的锁独立；若希望全局串行，必须让所有 Agent 使用同一 runtime。

## 原生约束和结果边界

Windows + HyperMesh 2020。runtime 必须是 ASCII 或有可用的 8.3 短路径别名。安装目录及模型路径用短路径/UTF-8 Tcl 参数传递，实际版本兼容性仍需原生测试。

只处理近似 Z 轴（±Z，法向容差约 0.05）圆柱；其它轴向螺栓不会被识别。螺丝/结构件组件不得已有单元。孔口硬点清理和角度对齐按原 `GenScrewAndHole` 执行，属于原脚本的网格准备步骤；不扩展为通用 CAD/几何修复。原过程错误或结构/引用验收不通过时如实失败并回退。不支持任意轴向、斜螺丝或斜孔适配。

`stage=structure_tet` 准备调用方经审查的 `meshopt_sold.py` 和 input-clean batch 后，直接调用指定原脚本的 `::Screwmesh::ScrewMesh`。保留 HyperMesh Tetmesh 固定 30 孔分段、原 `temp.inp` 原位交换、meshopt batch、连续两次 `inpclean.bat` 和原重新导入行为；不采用另外实现的导出/优化/导入链。原 batch 可直接提供，兼容 `.py` 资源由外层生成对应 batch。外层记录拥有的进程身份、限制超时、保存 HM 和独立验收；不检查许可证，也不执行未配置脚本。该原入口适配尚未完成真实 SimLab 验收。

结构快照核查原有实体/引用并复核保存后的完整状态。Hex8 或原结构件入口实际导入的 Tet4/Tet10 均须独立检查类型、Jacobian、正体积、退化/重复连接和单元集合；原过程导入新增实体按精确快照复核，不自行重映射组件。`solver_ready=false`，原入口的真实端到端验收尚未完成。

输出失败不发布；取消/超时没有算法兜底。重试不改变输出路径、不复用跨会话阶段；输入/代码漂移必须创建新计划。