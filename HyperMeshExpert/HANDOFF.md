# HyperMeshExpert 续做记录（P4只读盘点已原生执行完成）

执行清单：plan-53，任务53–58；项目`D:\skill\HyperMeshExpert`。切换项目后先读本文件与PLAN.md，核对实际文件/验证结果，再显式恢复清单；磁盘记录不是执行批准。

## 状态

- P0 / 53：完成，方案/计划/续做文件与权限边界PASS。
- P1 / 54：完成，独立配置/只读runtime_info/JSON CLI及离线测试。
- P2 / 55：完成，本地官方帮助只读解析、版本化API索引、命令检索/签名/来源。
- P3 / 56：完成，源码0.4.0.dev0；dry-run作业内核+原生hmbatch worker已实现；离线48项测试PASS。
- P4 / 57：完成只读盘点。job `20261125T090753Z-dda3922d`，plan SHA `249784d6…186feb36`，native `completed`，退出码0，CPU上限已生效；报告`D:\test\test_HypermeshExpert\readonly_inventory.txt`（10585B，SHA `68924a9b…8513ea6`），`DATABASE_MODIFIED`前后均为0。
- P5 / 58：进行中（未部署）。已实现stdio MCP server、`SKILL.md`、`COVERAGE.md`与`hypermesh-expert-mcp`入口；54项测试OK（含mcp契约），wheel构建和隔离venv安装通过。MCP未注册、未发布，GUI未做；许可证状态仍未单独核验。

## 用户授权策略（2026-11-24）

用户明确授权：1) 在本机Windows启动hmbatch；2) 允许LLM/用户生成的任意脚本，`D:\test\test_HypermeshExpert`下所有权限，允许联网和调用外部程序，CPU约70%，无时间上限；3) 对`D:\file\0929\test.hm`拥有所有权限。

这不是OS级沙箱。工具实现冻结脚本、输入SHA校验、输出必须为新且位于workspace、串行锁、账本和native批准；CPU 70%用Windows Job Object尽力限制，失败时receipt记`cpu_limit_enforced=false`。任意Tcl仍可能越界，需按任务审查具体脚本。

## 环境约束与进程注意

- 本会话默认`python`（uv cpython-3.12.13）处于受限沙箱：不能写`D:\test\test_HypermeshExpert`、项目目录或`TEMP`，`tempfile`报无可用临时目录。**改用`D:\soft\python311\python.exe`可正常读写并已跑通测试与原生作业**；PowerShell本身也可写workspace。
- 跑测试前把`TEMP`/`TMP`指向workspace内可写目录（如`D:\test\test_HypermeshExpert\tmp`），否则stdlib测试在默认uv Python下会卡住/失败。
- **hmbatch退出码陷阱**：Tcl中显式`exit 0`会被HM转为进程退出码1（实测`exit 0`→1、脚本自然结束→0）。成功路径不要在Tcl里调用`exit`；需要判失败时用`exit 2`（得到非零）。首轮作业即因此失败，报告仍有效，已归档为`readonly_inventory.first-attempt-exit1.txt`。
- 运行前确认没有其他项目hmbatch占用许可证；本次执行时`Mesh/GlassMesh`的hmbatch已退出。
- 实际HyperMesh版本已确认`2020.0.0.71`；许可证未单独核验；`test.hm`输入SHA前后一致，未保存/修改模型。

## 当前文件

- 源码：`src/hypermesh_expert/`下`config.py`、`api.py`、`cli.py`、`helpindex.py`、`plan.py`、`jobs.py`、`native.py`、`mcp_server.py`。
- 测试：`tests/test_readiness.py`、`test_api_index.py`、`test_jobs.py`、`test_native.py`、`test_mcp_contract.py`。
- P5资料：`SKILL.md`、`COVERAGE.md`；MCP入口`hypermesh-expert-mcp`（可选依赖`mcp>=1.20,<2`）。
- 只读盘点：`samples/readonly_inventory.tcl`（成功路径不`exit`）、`samples/run_readonly_inventory.ps1`、`private/readonly_inventory.spec.json`；首轮退出码1的报告归档在workspace `readonly_inventory.first-attempt-exit1.txt`。
- `private/local.toml`：`mode="native"`、`cpu_percent=70`、`workspace_dir="D:\test\test_HypermeshExpert"`、`state_dir="D:\test\test_HypermeshExpert\state"`、help/index路径、test.hm路径；Git及包排除。
- 版本0.4.0.dev0；README/config.example/HANDOFF已更新。

## 原生执行实现要点

- `execution.mode`允许disabled/dry-run/native；native批准scope必须native，dry-run批准不能用于native；批准须独立于作业目录。
- 运行前校验plan SHA/脚本SHA/输入SHA/输出仍不存在；串行锁；状态/日志/账本；失败/取消需`--resume`；未知running需`resolve-job`；锁残留需`break-lock --confirm --reason`。
- 冻结`.tcl`写入作业目录，命令`hmbatch.exe <第一个.hm> -nocommand -tcl <frozen.tcl>`；脚本通过`HMEXPERT_INPUT_n`/`HMEXPERT_OUTPUT_n`等环境变量获取路径。
- 脚本成功路径必须自然结束（不要`exit 0`）；失败用`exit 2`得到非零退出码。
- 输出必须在workspace内；成功后校验每个输出为文件并记录SHA256，写`artifacts/native-receipt.json`；非零退出码或缺失输出判失败；取消用`taskkill /T /F`仅终止本作业进程树。

## 已执行验证

用`D:\soft\python311\python.exe`在项目目录运行，最新54 tests OK（安装`mcp`时；无`mcp`时53 OK + 1 skip）。覆盖：配置/CLI边界、P2解析/索引/来源、P3冻结/批准/漂移/锁/取消/恢复/未知执行、native argv/env/receipt/非零退出/缺失输出/取消/workspace约束/非Tcl拒绝/CPU参数校验、MCP工具注册/schema/配置绑定/批准必需。

P4只读盘点已真实执行（job `20261125T090753Z-dda3922d`）：`native completed`、退出码0、`cpu_limit_enforced=true`；报告SHA与receipt一致；`MODEL_FILE D:\file\0929\test.hm`、`DATABASE_MODIFIED_BEFORE/AFTER 0`、`INVENTORY_BEGIN/END 1`，输入SHA `df8059ba…fcaa` 未变。模型：`2020.0.0.71`，288 comps、4,996,875 nodes、3,663,178 elems、39 mats、290 props、2 loads、262 groups、39 assems；包围盒已记录在报告。未保存/导出/修改模型。

P2真实帮助索引已重新构建并持久化：`private/api-index-2020.json`，901页/895命令/6非命令页。

P5第一增量已验证：MCP用`mcp 1.30.0`实际构建，7个工具schema不含`config_path`，`hmexpert_run_job`强制`approval_path`且不生成批准；无`mcp`时入口以退出码2提示可选依赖。wheel `hypermesh_expert-0.4.0.dev0-py3-none-any.whl`构建成功，并在workspace隔离venv安装后跑通`hypermesh-expert runtime-info`与`hypermesh-expert-mcp --help`。未注册MCP、未发布、未做GUI。

## 下一动作：根据盘点结果准备旋转/修改（尚未批准）

1. 确认要旋转的组件ID/名称、旋转轴、轴上一点、角度、单位、中心、范围与引用处理；这些必须由用户逐项明确。
2. 旋转/修改只对副本或新输出操作，默认不改`test.hm`；新输出路径需位于workspace且当前不存在。
3. 编写新Tcl（成功路径不调用`exit`），用新spec create-job，打印新plan并取得新的native批准。
4. 运行后重载/检查新输出，报告实体数量、包围盒和`DATABASE_MODIFIED`；失败需如实回传stdout/stderr与inspect结果。
5. 若暂不修改，P5剩余项为MCP注册/实际宿主接入、GUI与安装包发布；这些需单独确认，当前只完成MCP契约、SKILL/覆盖清单和本地wheel/隔离安装验证。

## 中断/执行边界

用户说继续本工程时先读HANDOFF/PLAN及当前文件，核对Git/未提交改动与实际状态；通过task_list(includeHistory=true)找到plan-53并显式恢复。新会话从磁盘事实重建待办，不重做已完成阶段或补写批准。漂移/未知执行/清理未确认不重跑；真实检查/旋转各需本次批准。
