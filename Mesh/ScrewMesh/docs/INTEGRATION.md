# Agent / 项目接入指南

## 安装与工具发现

在执行机器的 Python 环境安装 `screwmesh-bridge`。API/CLI 无第三方运行依赖；MCP 使用 `.[mcp]`。远程 Agent 的文件路径属于执行机，不属于聊天客户端。

```python
from screwmesh.api import API
api = API(home=r"C:\tools\ScrewMesh", config_path=r"C:\tools\ScrewMesh\config.toml")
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
| screwmesh_runtime_info | 配置/路径/版本，只读，不验证许可证 |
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

## 必须遵守的确认流程

1. 用户指定存在的 `.hm`、螺丝/结构件组件名与新输出路径。
2. `inspect` 查看组件计数、已有单元、识别到的螺栓数和包围盒；bolt_count 仅为识别初筛。
3. `plan` 返回完整计划。展示输入、输出、参数、结构件列表、可能失败和几何改动风险，取得针对该计划的明确确认。
4. 调用 `run`，不得凭最初“划螺丝”请求替用户自动确认。
5. 查询结果：外层 `success` 表示查询成功，真正验收在嵌套 `result`。
6. 只交付验收通过且明确输出路径的新模型；失败保留诊断日志，不自动改名或重试。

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

Windows + HyperMesh 2020 + 许可证。runtime 必须是 ASCII 或有可用的 8.3 短路径别名。安装目录及模型路径用短路径/UTF-8 Tcl 参数传递，实际版本兼容性仍需原生测试。

只处理近似 Z 轴（±Z，法向容差约 0.05）圆柱；其它轴向螺栓不会被识别。螺丝/结构件组件不得已有单元；结构件孔对齐只读取孔圆硬点角度，不改变结构件几何。

`stage=structure_tet` 使用调用方配置的 SimLab 启动器和脚本，依次执行 HyperMesh Tetmesh、INP 导出、meshopt、input-clean、重新导入与独立 Tet4/Tet10 验收。脚本接口为 meshopt `<input> <output> <collapse> <mesh_min_size>`、input-clean `<input> <output>`，两者均带 `-nographics`；`holnum` 用于 HyperMesh Tetmesh 的 2D 参数。执行器记录进程身份、限制超时、拒绝空输出并在失败时清理所属进程；不执行任意 Tcl 或未经配置的脚本。该 SimLab 执行链尚未完成真实软件验收。

结构快照核查已有实体 ID、几何范围、节点坐标、单元连接、组件几何归属与可查询引用。质量检查覆盖螺丝组件 Hex8 类型、Jacobian、正体积、重复连接、外边界闭合/非流形、单元包围盒一致；`structure_tet` 另检查 Tet4/Tet10 类型、Jacobian、正体积、节点退化、重复连接、逐组件单元集合和导入临时组件清理。`solver_ready=false`，真实端到端验收尚未完成。

输出失败不发布；取消/超时没有算法兜底。重试不改变输出路径、不复用跨会话阶段；输入/代码漂移必须创建新计划。