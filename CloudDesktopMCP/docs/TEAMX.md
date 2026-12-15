# 手工添加到 TeamX 小队

不重新创建员工，不迁移TeamX账号。本项目只提供软件操作MCP和配套skill，由你自己添加。

## 1. 在员工Runtime所在机器安装客户端

MCP的stdio进程运行在Runtime机器上，不在浏览器。你的现有小队登记了OpenCode Runtime；需在该机器放置CloudDesktopMCP并安装MCP依赖。

```powershell
powershell -NoProfile -File scripts/install.ps1 -Role client
# 先填写私有client.toml，再生成无密钥值的登记JSON
.\.venv\Scripts\python.exe scripts/export-mcp.py `
  --python .\.venv\Scripts\python.exe `
  --config D:/CloudSimPrivate/client/client.toml `
  --output teamx-mcp.json
```

生成JSON中的command应为**绝对Python路径**。若从别处运行脚本，用完整路径，或把 --python 参数改成 `D:/tools/CloudDesktopMCP/.venv/Scripts/python.exe`。MCP环境变量只保存配置文件位置，不包含密钥值。

## 2. 登记MCP和skill

- MCP名称：`cloud-desktop-simulation`，传输方式：stdio，按生成JSON填写command/args/env。
- 在TeamX的MCP库添加后，显式绑定给“三杆弯仿真工程师”。小队不会自动继承所有工具。
- 把本项目根 `SKILL.md` 添加为 `cloud-desktop-simulation` skill，并与已有 `threebar-assistant` 一起绑定给队长。
- 需要几何/网格员工使用时逐个绑定并明确分工。本桥首版只有三杆弯工具，不等于自动提供geom-clean/tet-mesh-opt完整远程接口。
- 后处理工程师与HPC员工不应默认拥有建模写权限。HPC提交是另一条独立确认流程。

## 3. 工具列表

| 工具 | 作用 |
|---|---|
| cloud_health | 连接检查，不启动软件 |
| cloud_upload_model | 分块上传受批准输入目录内的模型 |
| cloud_prepare_case | 生成云端私有计划，不运行软件 |
| cloud_get_case | 查询当前计划和检查结果 |
| cloud_request_operation | 请求inspect/classify/execute，等待独立真人批准 |
| cloud_operation_status | 查询批准/排队/运行/结束状态 |
| cloud_list_artifacts | 列真实输出文件、大小、SHA-256 |
| cloud_download_artifact | 下载到指定结果根，不覆盖已有文件 |

工具名可能被宿主加前缀，按真实发现结果使用。**没有cloud_approve或terminal工具**。不要让队长在shell里调用operator CLI；shell不应获得云桌面state/批准权限。

## 4. 安全与预期

工况确认后数字员工仍需取得实际模型和组件名；当前工作台参数字段必须映射到threebar字段，load_value需显式填写以避免使用后端默认8。完整映射和阶段顺序见根SKILL.md。

平台的“确认工况→TeamX派发”尚未由此项目自动实现。你可以先在TeamX给队长创建独立测试任务（明确模型、组件和参数），按真人批准流程验证工具；不要把安装MCP说成已自动派发。

MCP客户端使用独立agent.key，可读取所属队列和下载其产物；按小队分开密钥。该密钥能上传模型/请求操作，但不能通过HTTP批准执行。
