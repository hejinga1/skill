# 接入指南（INTEGRATION）

tet-mesh-opt 是一个**独立项目**：不依赖任何 Agent/harness，可通过三种方式被其它项目或 Agent 接入。核心（API/CLI）只依赖 Python 标准库；MCP 入口需要可选依赖 `mcp`。

```powershell
# 从 GitLab 安装（核心零依赖；需要 MCP 时加 [mcp]）
pip install "tet-mesh-opt[mcp] @ git+https://gitlab.com/<group>/tet-mesh-opt.git"

# 或克隆后本地安装
git clone https://gitlab.com/<group>/tet-mesh-opt.git
cd tet-mesh-opt
pip install ".[mcp]"
```

前置条件：Windows x64、Python ≥ 3.11、本机已安装 HyperMesh 2020（`hmbatch.exe`）与 SimLab 2026（`.bat`/`.exe` 启动文件）。

## TetMesh 输入输出与默认执行规则

- STP/STEP 输入输出 `<输入stem>-mesh.hm`；HM 输入在原路径交付，不另存最终 HM。原位写回使用独立验收后原子提交，失败候选不能覆盖输入。
- 除非用户明确要求，按脚本默认参数执行；默认 `refine_corners=false`、`auto_optimize=true`，不打开任何 GUI。HyperMesh 仅允许 `hmbatch.exe`，SimLab 带 `-nographics`。
- 最终 `returned_files` 最多一个已存在 HM；任务结束/中止删除全部临时脚本、测试文件、交换文件、日志和检查点。STP 无验收网格时返回零文件；HM 无成功步骤时保留原输入。
- `inspect` 和 `preview_corners` 只返回检查/范围数据，不发布无网格 HM。优化与质量检查要求已有网格的 HM。

## 方式一：作为 Python 库

适合同进程内调用（你自己的 Agent 后端、脚本、服务）：

```python
from tet_mesh_opt.api import API

api = API(home=r"D:\tools\tet-mesh-opt")   # 省略时按下面的路径规则解析
print(api.call("tet_mesh_runtime_info"))
print(api.call("tet_mesh_generate", {
    "input_model_path": r"D:\models\part.hm",
    "component_ids": [1],
    "simlab_path": r"C:\SimLab\bin\win64\SimLab.bat",
}))
```

`API.call(name, arguments)` 对全部 12 个工具返回同一个信封结构（`success` / `status` / `error_code` / `error` / 业务字段）。提交类调用立即返回 `queued` + `job_id`，用 `tet_mesh_job_result` 读终态。

## 方式二：作为 CLI 子进程

适合任意语言的 Agent 直接 spawn，无需 Python 依赖：

```powershell
tet-mesh-opt runtime-info
tet-mesh-opt inspect --input "D:\models\part.hm" --hypermesh-path "C:\Altair\hmbatch.exe" --wait
tet-mesh-opt generate --input "D:\models\frame.stp" --components 1,2 --wait
# 默认普通划分及自动优化；明确要求四角加密时才添加 --refine-corners
tet-mesh-opt status <job_id>
tet-mesh-opt result <job_id>
tet-mesh-opt cancel <job_id>
tet-mesh-opt retry <job_id> --wait
```

契约要点：

- **stdout 只有一个 JSON 对象**（信封），native/HyperMesh 日志写文件，不混入 stdout
- 省略 `--wait` 立即返回 `queued` + `job_id`；`--wait` 只是客户端轮询行为，作业始终由独立 worker 进程持久执行——提交方退出不影响作业
- 完整接口用 `call <tool> --json-file <UTF-8文件>`（PowerShell 里复杂 JSON 推荐此方式）
- 软件路径未配置时命令仍可执行，返回 `needs_configuration` 与配置提示，不会启动 CAE

## 方式三：作为 MCP stdio 服务

适合原生支持 MCP 的 Agent（工具发现 + 结构化调用）：

```json
{
  "transport": "stdio",
  "command": "D:\\tools\\tet-mesh-opt\\.venv\\Scripts\\python.exe",
  "args": ["-m", "tet_mesh_opt.mcp_server", "--home", "D:\\tools\\tet-mesh-opt",
           "--config", "D:\\tools\\tet-mesh-opt\\config.toml"],
  "env": {}
}
```

（模板见仓库根目录 `mcp.connection.example.json`；在本机执行 `python scripts\export-mcp.py --home <目录>` 可生成本机实际的 `mcp.connection.json`，该文件为生成物，不入库。）

- 12 个工具与 API/CLI **共用同一套 Schema**（`contracts.py` 是唯一真源），MCP 客户端可能加服务前缀，按客户端实际注册名调用
- 每次调用重新读取配置；已提交作业使用其冻结配置
- 工具发现不要求软件路径已配置——未配置时返回 `needs_configuration` 和提示

## 并发与多消费者模型

| 场景 | 行为 |
|---|---|
| 多个入口（API/CLI/MCP/plugin）共用同一 runtime | 共享同一个 SQLite 作业库和 OS 级 `native.lock`；任一入口提交的作业可被其它入口查询/取消/重试 |
| 多个 Agent 同时提交 | 原生执行**全局串行**（HyperMesh 单实例约束），后到者按 `lock_timeout_seconds` 排队等待，不会并发驱动 CAE |
| 需要完全隔离 | 每个消费者一个独立 home/runtime（`--home` 或 `TET_MESH_OPT_HOME` / `TET_MESH_OPT_RUNTIME`），作业库与锁互相独立 |

worker 是独立进程：提交方（Agent 进程）退出、崩溃都不影响已提交作业；重启后可按 `job_id` 恢复查询。

## 配置与路径优先级

**软件路径**（HyperMesh/SimLab）：单次调用参数 > `TET_MESH_OPT_HYPERMESH_PATH` / `TET_MESH_OPT_SIMLAB_PATH` > `config.toml` 的 `[software]`。首次使用及迁移设备后必须配置，模板留空、不内置开发机路径。

**数据位置**：

| 项 | 解析顺序 |
|---|---|
| home | `--home` / `TET_MESH_OPT_HOME` > `pyproject.toml` 所在目录（工程模式）> `~/.tet-mesh-opt` |
| runtime_directory（作业库 `.runtime`） | `TET_MESH_OPT_RUNTIME` > `config.toml` `[storage] runtime_directory` > `<home>/.runtime` |
| 成果目录（模型输出） | STP：`output_directory` > 输入目录，输出 `<stem>-mesh.hm`，拒绝已有输出；HM：固定输入原路径，不能重定向到其它目录 |
| `[storage] output_directory` | 仅作为历史配置保留；模型成果不再默认写入 `<home>/outputs` |
| config.toml 本身 | `--config` / `TET_MESH_OPT_CONFIG` > `<home>/config.toml` |

相对路径相对于配置文件所在目录解析。

## Windows 前置条件与已知约束

- HyperMesh 2020 的启动 Tcl 读取器使用系统代码页：**runtime 工作目录必须是 ASCII 路径**（模型源文件可用中文）
- SimLab 批处理启动器要求路径可被 Windows CP936 表示
- 后端自动使用 8.3 短路径别名缩短原生工作路径；数据位置与公开成果路径不变
- 只有计算失败允许原生兜底；取消、超时、进程清理失败**不**触发兜底

## 作业生命周期与恢复

```
queued → running → completed | partial | failed | cancelled | interrupted
```

- `interrupted`：worker 异常退出，可能遗留原生进程；后续原生执行或重试会先做进程清理（`cleanup_required`）
- `retry_job`：锁定输入哈希、参数与代码哈希，从原始 STP/HM 完整重跑；不复用已清理的检查点。HM 已原位交付导致哈希变化时，应重新 inspect 当前 HM 并选择适当操作
- 作业终态后删除冻结输入、检查点、原生临时目录和日志；成功只保留最终 HM，失败只保留最近一个已验收的上一步 HM（无则原输入），结果记录 `fallback_path` / `fallback_sha256`
- `job_result` 可重复读取；SQLite 服务记录保留，冻结输入、过程脚本、原生临时目录和日志删除，不返回已删除文件作为交付物
- 输入或代码漂移都会拒绝执行（`CODE_VERSION_CHANGED` / `FROZEN_MODEL_CHANGED` 等），不会“差不多就跑”

## 验收声明边界

源码审查、Schema 校验与离线回归**不替代**真实网格验收。作业结果中的 `generation_status` / `optimization_status` / `validation_status` 分开报告，只有请求阶段全部通过才返回 `success/completed`；`validation_status=passed` 表示第二进程独立重载复验通过。
