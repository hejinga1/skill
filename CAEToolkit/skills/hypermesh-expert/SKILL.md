---
name: hypermesh-expert
description: 查询本机版本化 HyperMesh Tcl API，冻结只读或写操作计划，并仅依据作业目录外的 native 批准执行可信脚本。
---

# HyperMesh 专家

## 适用场景

需要按 HyperMesh 2020 官方帮助核对命令、盘点模型，或执行明确范围的冻结 Tcl 脚本。不是通用远程控制，也不是静态检查沙箱；未验证的旋转、修改、GUI 能力不得默认可执行。

## 前置检查

1. `cae capabilities` 中 `hypermesh-expert` 可用。
2. 准备私有 TOML 配置，核对 `execution.mode`、workspace、state 和 hmbatch 路径。
3. 原生执行前确认没有其他项目占用 hmbatch，并取得本次操作授权。
4. 输入模型、脚本、输出路径和验收标准明确；输出必须位于 workspace 且运行前不存在。
5. 不猜 API 签名、属性编号、单位或版本行为；缺文档时返回 `needs_api_docs`。

## 调用方式（MCP 优先，严禁裸跑旧 PATH 与全盘盲扫）

优先调用已绑定的 `cae-toolkit` MCP（`cae_capabilities`、`cae_invoke`）；禁止在终端裸跑可能命中旧环境的 `cae`，CLI 兜底使用 `%LOCALAPPDATA%\CAEToolkit\current\venv\Scripts\python.exe -I -m cae_toolkit.cli`。指定输入路径不存在且无附件时立即停止报阻塞，严禁递归扫描盘符根目录。

CLI 选项位于子命令之前：

```bash
cae run hypermesh-expert -- --config <private.toml> runtime-info
cae run hypermesh-expert -- --config <private.toml> build-api-index
cae run hypermesh-expert -- --config <private.toml> search-api hm_getvalue
cae run hypermesh-expert -- --config <private.toml> api-command hm_getvalue
cae run hypermesh-expert -- --config <private.toml> --spec <job-spec.json> create-job
cae run hypermesh-expert -- --config <private.toml> --job <job_id> --approval <外部批准.json> run-job
cae run hypermesh-expert -- --config <private.toml> --job <job_id> inspect-job
cae run hypermesh-expert -- --config <private.toml> --job <job_id> cancel-job
```

项目 MCP 工具：`hmexpert_runtime_info`、`hmexpert_search_api`、`hmexpert_api_command`、`hmexpert_create_job`、`hmexpert_run_job`、`hmexpert_inspect_job`、`hmexpert_cancel_job`。MCP 不接受 `config_path` 参数；运行需由调用方提供外部 `approval_path`。

统一 MCP 使用 `cae_invoke(project_id="hypermesh-expert", arguments=[...])`，参数顺序必须保留。

## 输入与批准参数

| 参数 | 必填 | 说明 |
|---|---|---|
| `--config` | 建议 | 私有 TOML；不得使用他人配置 |
| `--spec` | create-job | 作业规格 JSON，包含输入、脚本、声明输出和验收 |
| `--job` | 作业操作 | create-job 返回的真实作业 ID |
| `--approval` | native run-job | 作业目录之外的批准文件 |
| `--resume` | 否 | 仅允许按项目契约恢复 failed/cancelled 作业 |
| `--decision`、`--reason` | resolve-job | 状态与明确原因，仅可信宿主使用 |
| `--confirm`、`--reason` | break-lock | 仅在确认是陈旧锁时由人工使用 |

批准 JSON 最小结构：

```json
{
  "approval_format": 1,
  "plan_sha256": "<create-job 返回的计划 SHA-256>",
  "approved_by": "host:operator",
  "approved_at": "<实际 ISO 时间>",
  "scope": "native"
}
```

计划哈希和 scope 必须匹配；dry-run 批准不能用于 native。目录内自生成批准会被拒绝。工具只能校验记录绑定，不能证明批准的人类来源。

## 操作流程

1. **运行时检查**：`runtime-info`，确认模式、路径和 `native_execution_allowed`；不启动 HyperMesh。
2. **API 核对**：首次 `build-api-index`，随后 `search-api` / `api-command` 获取签名和来源。
3. **制定规格**：明确输入 SHA、只读/修改范围、冻结脚本、声明输出和验收条件。
4. **冻结计划**：`create-job`，审查输入、脚本内容、输出、命令和执行位置。
5. **外部批准**：用户审阅后，由可信宿主在作业目录外写批准文件；Agent 不生成批准。
6. **执行**：`run-job --job ... --approval ...`。执行器再次校验计划、脚本、输入和输出不存在。
7. **查询**：`inspect-job` 读取账本、状态和日志尾部；不忙轮询。
8. **结果核验**：检查 native receipt、退出码、声明输出存在和 SHA，并按任务要求独立重载核对。

## 脚本约定

- 成功路径让脚本自然结束；**不要调用 `exit 0`**，HyperMesh 会将其转成进程退出码 1。
- 失败分支使用 `exit 2`。
- 可读取 `HMEXPERT_JOB_ID`、`HMEXPERT_PLAN_SHA256`、`HMEXPERT_WORKSPACE`、`HMEXPERT_INPUT_n`、`HMEXPERT_INPUT_n_SHA256`、`HMEXPERT_OUTPUT_n`。
- 脚本可能产生外部副作用；静态检查不是沙箱，必须按具体任务审查。

## 输出与验收

原生成功回执位于作业的 `artifacts/native-receipt.json`。检查：

- 作业状态和进程退出码；
- 每个声明输出的实际路径、类型和 SHA；
- `cpu_limit_enforced` 等运行时事实；
- 独立重载后的实体数量、包围盒、`DATABASE_MODIFIED` 和输入保持情况。

退出码 0 和输出存在只证明执行事实，不代表物理/CAE 验收。

## 失败、取消与恢复

- 失败先读 `stdout.log` / `stderr.log`，保留诊断，不盲目重跑。
- `cancel-job` 只终止该作业启动的进程树；不清理未知锁或未知 running。
- `resolve-job`、`break-lock` 只供可信宿主人工处理，Agent 不得用它绕过失败状态。
- 输入或脚本变化后创建新计划并重新批准。

## 实机验收状态

已在 HyperMesh `2020.0.0.71` 完成一次真实只读盘点；旋转、修改、GUI、MCP 宿主注册和发布未验收。
