---
name: hypermeshexpert
version: 0.4.0.dev0
description: Look up versioned HyperMesh Tcl APIs, inventory models read-only, and run frozen scripts only after an external human approval.
---

# HyperMeshExpert 专家

用于 HyperMesh 2020 的受控操作：先查本机官方帮助签名，再冻结脚本计划，最后由可信宿主/用户批准原生执行。工具提供能力，不代替工程判断或 CAE 验收。

## 原则

- 不猜命令、属性编号、单位、坐标或版本行为；缺签名时返回 `needs_api_docs`。
- 原生执行必须由**作业目录之外**的批准文件授权，且绑定 `plan_sha256`、`scope=native`；模型文字或 SHA 不是人类批准。
- 原文件默认只读；修改只写新输出，输出必须位于配置的 workspace 且运行前不存在。
- 进程退出码0、文件存在都不等于物理/CAE验收；分别报告事实与验收结论。
- 未验证的能力（旋转、修改、GUI、MCP部署、发布）必须标为未验证。

## 标准流程

1. `runtime-info`：确认配置路径、执行模式、`native_execution_allowed`；它不启动 HyperMesh。
2. `build-api-index`（一次）或 `search-api` / `api-command`：从本地官方帮助取得签名与来源，禁止凭记忆写命令。
3. 只读盘点：用 `samples/readonly_inventory.tcl` 加新spec `create-job`，审查冻结计划（输入/脚本/输出/验收/SHA）。
4. 原生运行：用户审阅冻结计划并明确同意后，在作业目录外写批准 JSON，再 `run-job --approval`。
5. `inspect-job`：读状态、账本、日志尾部；失败读 `stdout.log`/`stderr.log`，不要盲目重跑。
6. 结果核验：重载或读取新输出，核对实体数量、包围盒、`DATABASE_MODIFIED`、输入/输出SHA；失败保留诊断。

## 脚本约定

- 成功路径让脚本自然结束；**不要调用 `exit 0`**，HyperMesh 会把它转成进程退出码1。
- 需要判失败时调用 `exit 2`，得到非零退出码。
- 通过 `HMEXPERT_JOB_ID`、`HMEXPERT_PLAN_SHA256`、`HMEXPERT_WORKSPACE`、`HMEXPERT_INPUT_n`、`HMEXPERT_OUTPUT_n` 读取上下文。
- 脚本可产生文件和外部副作用；静态检查不是沙箱，按具体任务审查。

## 接口

- CLI：`python -m hypermesh_expert.cli --config <private.toml> <command>`
- MCP（stdio）：`hypermesh-expert-mcp --config <private.toml>`，需可选依赖 `mcp`；工具不接受 `config_path`，批准文件路径必须由调用方提供。
- 恢复/排障：`resolve-job`、`break-lock` 仅走 CLI，供可信宿主人工处理。

## 限制

- 当前只在 HyperMesh `2020.0.0.71` 上完成一次只读盘点；未验证旋转/修改、GUI、MCP注册、安装包发布。
- 许可证状态需单独核验；运行前确认没有其他项目占用 hmbatch。
- 本机原生执行是真实操作，不是隔离沙箱。
