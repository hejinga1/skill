# Agent / 项目接入指南

## 安装与工具发现

在执行机器的 Python 环境安装 `envelopemesh-bridge`。API/CLI 无第三方运行依赖；MCP 使用 `.[mcp]`。远程 Agent 的文件路径属于执行机，不属于聊天客户端。

```python
from envelopemesh.api import API
api = API(home=r"C:\tools\EnvelopeMesh", config_path=r"C:\tools\EnvelopeMesh\config.toml")
print(api.tools())
print(api.call('envelopemesh_runtime_info'))
```

MCP 启动：

```text
<已安装包的Python> -m envelopemesh.mcp_server --home <数据目录> --config <config.toml> --transport stdio
```

客户端注册配置模板见 `mcp.connection.example.json`。工具前缀按客户端发现结果为准；不要直接调用内部 Tcl 或 worker。

## 公共工具

| 工具 | 契约 |
| --- | --- |
| envelopemesh_runtime_info | 配置/路径/版本，只读，不检查软件许可证 |
| envelopemesh_inspect | 原生只读检查冻结副本，返回真实组件/实体 ID、名称、数量与包围盒 |
| envelopemesh_plan | 文件指纹/参数/新输出路径/目标模式校验；返回 plan，不启动 HyperMesh |
| envelopemesh_run | 同一 plan + confirmed=true；返回 queued/job_id |
| envelopemesh_job_status | 状态与阶段进度 |
| envelopemesh_job_result | 最终执行和独立重载验收结果 |
| envelopemesh_job_log | 有界日志尾部 |
| envelopemesh_cancel_job | 取消本 runtime 的任务 |
| envelopemesh_retry_job | 对同一失败计划重新确认后完整重跑 |
| envelopemesh_list_jobs | 共享 runtime 的任务列表 |

所有入口共享 `contracts.py`。未知字段、无效类型或越界参数会拒绝。不会接受 arbitrary Tcl、任意命令或脚本路径。

## 目标模式

- `mode="components"`：`component_names` 为精确组件名列表（1..50），按组件整体包围盒包络。
- `mode="solids"`：`solid_ids` 为模型内实体 ID 列表（1..1000），按每个实体包围盒包络，单元放回该实体所在组件。
- 两种模式互斥；同名/重复目标或 `_envTmp*` 组件名会被拒绝。
- `parameters.min_layers` 允许 1..1000；`allow_partial` 为布尔值，默认 false。

## 必须遵守的确认流程

1. 用户指定存在的 `.hm`、目标组件名或实体 ID 与新输出路径。
2. `inspect` 查看目标是否存在、是否已有单元、包围盒和几何计数。
3. `plan` 返回完整计划。展示输入、输出、参数、目标模式、可能失败和几何改动风险，取得针对该计划的明确确认。
4. 调用 `run`，不得凭最初“包络”请求替用户自动确认。
5. 查询结果：外层 `success` 表示查询成功，真正验收在嵌套 `result`。
6. 只交付验收通过且明确输出路径的新模型；失败返回最近一个已验收的上一步 HM（无则原输入），并清理全部中间文件，不自动改名或重试。

部分成功：`allow_partial=true` 时逐目标执行并返回 `target_results`。失败目标的新增实体被清理；只要存在失败目标，就不发布 partial HM，而是返回回退 HM。结果保留 `status=partial`、`meshing_status=partial`、`validation_status=passed_for_successful_targets`。`validation_passed=true` 仅表示成功目标通过独立重载，不表示全部请求目标通过。partial 不可 retry。

计划摘要只检测计划变化，不是用户授权签名。计划变更、输入变更、代码变更或已有目标文件要求重新计划并确认。inspect/run/retry 是异步任务。

## 配置与并发

- home：API/CLI 显式值 > ENVELOPEMESH_HOME > 源码工程目录 > 用户目录 `.envelopemesh`。
- config：显式路径 > ENVELOPEMESH_CONFIG > `<home>/config.toml`。
- 软件路径：调用参数 > ENVELOPEMESH_HYPERMESH_PATH > `[software] hypermesh_path`。
- runtime：ENVELOPEMESH_RUNTIME > `[storage] runtime_directory` > `<home>/.runtime`。
- 默认成果根：ENVELOPEMESH_OUTPUTS > `[storage] output_directory` > `<home>/outputs`；真正输出仍由 plan 显式指定。
- 配置文件中的相对路径相对于该文件解析；请求模型/输出相对路径相对于调用进程当前目录解析，跨 Agent 建议绝对路径。
- MCP 每次请求加载配置；后台任务使用提交时冻结的配置。

同一 runtime 共享作业库与文件锁。不同 runtime 的锁独立；若希望全局串行，必须让所有 Agent 使用同一 runtime。

## 原生约束和结果边界

Windows + HyperMesh 2020。runtime 必须是 ASCII 或有可用的 8.3 短路径别名。安装目录及模型路径用短路径/UTF-8 Tcl 参数传递，实际版本兼容性仍需原生测试。

输入必须包含可选为包络目标的几何；目标组件不得已有单元。尺寸遵循模型单位，不自动换算。输入或模型姿态不适用时应停止，不擅自修复/改名。

结构快照核查已有实体 ID、几何范围、节点坐标、单元连接、组件几何归属与可查询引用。质量检查覆盖目标组件 Hex8 类型、Jacobian、正体积、重复连接、外边界闭合/非流形、包围盒一致、体积比。`solver_ready=false`，真实端到端验收尚未完成。

输出失败不发布；取消/超时没有算法兜底。重试不改变输出路径、不复用跨会话阶段；输入/代码漂移必须创建新计划。