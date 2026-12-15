# HyperMeshExpert（0.4.0.dev0，P4只读盘点完成 + P5本地契约/打包）

独立HyperMesh操作专家工程。源码根目录的`DESIGN.md`、`PLAN.md`、`HANDOFF.md`分别记录方案、实施/验收和中断续做（这些内部实施记录不进入安装包）。已本地构建wheel并在隔离venv安装验证，但未发布、未注册MCP；实际版本/许可证以运行结果为准。

## 当前已有功能

Python>=3.11，仅标准库。P1离线核心：私有TOML配置、只读runtime_info、JSON CLI。P2：本地官方帮助只读解析、版本化API索引、命令检索/签名/来源。P3：确定性作业内核（冻结计划、批准校验、串行锁、账本、状态/日志/取消/恢复），并已实现原生hmbatch worker与离线dry-run。P4：已对`test.hm`完成原生只读盘点（HyperMesh `2020.0.0.71`，退出码0，`DATABASE_MODIFIED`前后为0），报告与native receipt已生成。P5第一增量：stdio MCP契约、`SKILL.md`、`COVERAGE.md`、wheel构建与隔离安装已验证；MCP注册/GUI/发布未做。

原生执行是本机真实操作：会启动`hmbatch`、读取模型、运行冻结Tcl，并按脚本写声明输出。退出码和输出文件是事实，不等同于物理/CAE验收。

## 用户已授权的本机策略（2026-11-24）

用户明确授权：在本机Windows启动hmbatch；允许LLM/用户生成的任意脚本；`D:\test\test_HypermeshExpert`下所有权限；允许联网和调用外部程序；CPU上限约70%；无时间上限；对`D:\file\0929\test.hm`拥有所有权限。

这是策略授权，不是OS级沙箱：任意Tcl仍可能超出工作目录。工具的默认约束是冻结脚本、校验输入SHA、要求新输出且位于workspace、串行锁和账本；它不能证明脚本没有越界。CPU 70%通过Windows Job Object尽力实施，若OS拒绝则receipt记录`cpu_limit_enforced=false`。

## 原生执行与批准

- `execution.mode = "native"`时`run-job`才使用原生worker；`disabled`/`dry-run`分别拒绝/离线receipt。
- 批准JSON必须独立于作业目录，绑定`plan_sha256`，`scope`必须为`native`；dry-run批准不能用于native。目录内自生成批准拒绝。
- 运行前再次校验plan SHA、脚本内容、输入SHA，声明输出必须仍不存在。
- 冻结`.tcl`写入作业目录；第一个`.hm`输入作为hmbatch位置参数自动加载，命令为`hmbatch.exe <model.hm> -nocommand -tcl <frozen.tcl>`。
- 脚本可读取`HMEXPERT_JOB_ID`、`HMEXPERT_PLAN_SHA256`、`HMEXPERT_WORKSPACE`、`HMEXPERT_INPUT_n`、`HMEXPERT_INPUT_n_SHA256`、`HMEXPERT_OUTPUT_n`。
- stdout/stderr写入作业目录，成功后校验每个声明输出存在/为文件并记录SHA256，写`artifacts/native-receipt.json`；非零退出码或缺失输出判失败。
- 取消会在1秒轮询中`taskkill /T /F`只终止本作业启动的进程树；不自动清理未知锁/未知running。

## 只读盘点 test.hm（P4，已执行）

- `samples/readonly_inventory.tcl`：只查询，不保存/导出/修改。输出模型文件、版本、模型名、常见实体数量、组件/材料/属性名（截断保护）、包围盒、`database_modified`前后值。成功路径必须让脚本自然结束；**不要调用`exit 0`**，HM会把它转成进程退出码1。失败分支用`exit 2`。
- `private/readonly_inventory.spec.json`：输入`test.hm`，输出`D:\test\test_HypermeshExpert\readonly_inventory.txt`，含验收标准与API签名核验列表。
- `samples/run_readonly_inventory.ps1`：交互式；先runtime-info，再create-job，打印冻结计划摘要，要求输入`YES`后才写native批准并run/inspect/显示报告。
- 已完成结果：job `20261125T090753Z-dda3922d`，native `completed`、退出码0、CPU上限生效；报告10585B，`MODEL_FILE D:\file\0929\test.hm`、`DATABASE_MODIFIED_BEFORE/AFTER 0`；模型`2020.0.0.71`，288 comps、4,996,875 nodes、3,663,178 elems。首轮`exit 0`导致退出码1，报告已归档为`readonly_inventory.first-attempt-exit1.txt`。

**环境注意**：本机默认uv Python（3.12）在受限沙箱中不能写workspace/TEMP，原生作业可用`D:\soft\python311\python.exe`运行；跑测试前把`TEMP`/`TMP`指向可写目录。运行前确认没有其他项目的hmbatch占用许可证。

## MCP、专家SKILL与覆盖

- `SKILL.md`：专家使用流程、批准规则、脚本约定和限制。
- `COVERAGE.md`：接口/离线测试/真实原生验证的边界清单。
- stdio MCP：`hypermesh-expert-mcp --config <private.toml>`，需可选依赖`mcp>=1.20,<2`。工具不接受`config_path`；`hmexpert_run_job`强制外部`approval_path`，不生成批准。`resolve-job`/`break-lock`仅供可信宿主走CLI。
- 已用`mcp 1.30.0`验证7个工具注册与schema；未注册到任何宿主。无`mcp`时入口退出码2并提示安装。

## 配置与调用

私有配置示例字段见`config.example.toml`；本机`private/local.toml`已设为`mode="native"`、`cpu_percent=70`、`workspace_dir="D:\test\test_HypermeshExpert"`、`state_dir="D:\test\test_HypermeshExpert\state"`。相对路径基于配置文件目录。

```bash
PYTHONPATH=src python -m hypermesh_expert.cli --config private/local.toml runtime-info
PYTHONPATH=src python -m hypermesh_expert.cli --config private/local.toml build-api-index
PYTHONPATH=src python -m hypermesh_expert.cli --config private/local.toml search-api hm_getvalue
PYTHONPATH=src python -m hypermesh_expert.cli --config private/local.toml create-job --spec private/readonly_inventory.spec.json
PYTHONPATH=src python -m hypermesh_expert.cli --config private/local.toml run-job --job JOB --approval private/readonly_inventory.approval.json
PYTHONPATH=src python -m hypermesh_expert.cli --config private/local.toml inspect-job --job JOB
PYTHONPATH=src python -m hypermesh_expert.cli --config private/local.toml cancel-job --job JOB
PYTHONPATH=src python -m hypermesh_expert.cli --config private/local.toml resolve-job --job JOB --decision failed --reason "..."
PYTHONPATH=src python -m hypermesh_expert.cli --config private/local.toml break-lock --confirm --reason "..."
PYTHONPATH=src python -m hypermesh_expert.mcp_server --config private/local.toml
PYTHONPATH=src python -m unittest discover -s tests -v
```

或直接运行交互式只读盘点：`powershell -ExecutionPolicy Bypass -File samples/run_readonly_inventory.ps1`。

批准JSON格式：

```json
{
  "approval_format": 1,
  "plan_sha256": "<create-job 返回的 plan_sha256>",
  "approved_by": "host:operator",
  "approved_at": "2026-11-24T00:00:00+00:00",
  "scope": "native"
}
```

工具只校验批准记录与plan/scope绑定，无法证明批准的人类来源；不得由模型文字或SHA自动代替人工确认。

## 权限与分发

原始输入只读；实际软件启动、实体检查、写模型、外部程序/网络/发布均需相应阶段明确批准。原生盘点是读取操作；任何旋转/修改需基于盘点结果再次批准，并写新输出、提供组件/轴/中心/范围/单位/引用。dry-run不是原生验证，静态检查不是沙箱。

private目录、模型/日志/任务状态、API索引和官方完整文档不进入包配置。当前未确定代码/第三方资料分发许可，不自动编造LICENSE或建立/推送Git仓库。本地已构建`hypermesh_expert-0.4.0.dev0-py3-none-any.whl`并在workspace隔离venv安装验证（CLI与MCP入口可启动）；未发布到任何索引。
