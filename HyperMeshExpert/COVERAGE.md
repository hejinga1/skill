# 覆盖与验证状态

区分“接口存在”“离线测试通过”“真实原生验证”。下表只记录已实际核对的事实。

| 能力 | 接口 | 状态 | 证据 |
|---|---|---|---|
| 私有TOML配置 / runtime_info | CLI `runtime-info` | 已验证（离线+真实路径） | 54项测试（无`mcp`时53+1 skip）；本机路径检查成功 |
| 官方帮助API索引 | CLI `build-api-index` / `search-api` / `api-command` | 已验证（真实帮助） | 901页、895命令、6非命令页；索引写入`private/api-index-2020.json` |
| 冻结计划/批准/锁/账本/取消/恢复 | CLI `create-job` / `run-job` / `inspect-job` / `cancel-job` / `resolve-job` / `break-lock` | 已验证（离线） | 54项测试覆盖漂移、批准绑定、锁、取消、恢复、未知执行 |
| 原生hmbatch执行 | CLI `run-job`（`execution.mode=native`） | 已验证1次真实只读作业 | job `20261125T090753Z-dda3922d`，退出码0，CPU上限生效，receipt已生成 |
| 只读模型盘点 | `samples/readonly_inventory.tcl` | 已验证（`test.hm`） | 288 comps、4,996,875 nodes、3,663,178 elems；`DATABASE_MODIFIED`前后为0 |
| stdio MCP | `hypermesh-expert-mcp` | 契约已验证，未注册/部署 | 用`mcp 1.30.0`实际构建；7个工具，schema不含`config_path`，`run-job`强制`approval_path` |
| 专家SKILL | `SKILL.md` | 已编写 | 与CLI/MCP/审批边界一致 |
| 旋转/修改模型 | 通用脚本计划 | 未验证 | 需真实组件、轴/轴上点、角度、单位、中心/范围、新输出与第二次批准 |
| GUI / MCP注册 / 安装包发布 | — | 未实现/未批准 | 需单独确认 |

## 关键事实

- 实际版本：HyperMesh `2020.0.0.71`（`APPINFO_DISPLAYVERSION`）。
- `hmbatch`中显式`exit 0`会得到进程退出码1；成功脚本应自然结束，失败用`exit 2`。
- 输入`test.hm` SHA：`df8059ba16390f5a535f7753b066e868fe9bb724f9fd2ec9642515a07802fcaa`，盘点前后未变。
- 盘点报告：`D:\test\test_HypermeshExpert\readonly_inventory.txt`，SHA `68924a9bc74bd2e6285f78b9cc9ae7619a652ba96551a0f8d1423ae188513ea6`。
