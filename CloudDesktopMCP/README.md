# CloudDesktopMCP — 云桌面三杆弯仿真执行桥

给现有 TeamX/Multica 数字员工增加**云桌面受控软件操作能力**。项目自包含 MCP 客户端、云桌面服务/Worker、人工审批 CLI、三杆弯 Python 后端及 Tcl/材料资源，支持复制目录迁移。由你自行添加到 TeamX，安装脚本不会修改 TeamX、员工或小队。

## 架构

```text
TeamX 数字员工（已有 skill + 本项目 SKILL.md）
   ↓ stdio MCP（运行在员工 Runtime 所在机器）
认证 HTTPS 连接 / 私有网络
   ↓
云桌面 API（只绑定 127.0.0.1:19484）
   ↓ 请求落库为 awaiting_approval
真人操作人查看具体计划 → approve
   ↓ 已批准队列
云桌面 Worker → bundled threebar-assistant → hmbatch / SimLab
   ↓
状态、HM / FRONT+BACK INP、摘要校验与下载
```

**不包含任意终端、鼠标点击、桌面截屏、HPC 提交或求解。** 这是软件脚本操作桥，不是通用远程控制。首版只封装已有三杆弯流程；TetMesh/HPCBridge/StiffnessPost 未接入此桥，不能把它们当成可调用工具。

## 快速开始

1. 两台机器复制本目录。执行 `scripts/install.ps1 -Role client` 或 `-Role cloud` 创建各自虚拟环境和依赖。不会运行 HyperMesh。
2. 云桌面运行 `python scripts/bootstrap.py init --state-dir D:/CloudSimPrivate/server`。该目录必须不存在；生成密钥但不打印它。按 [SECURITY.md](docs/SECURITY.md) 设置私有目录 ACL。
3. 将 `config/cloud.example.toml`、`config/threebar.example.toml` 复制到项目以外的私有目录，填写实际 hmbatch、SimLab 和 Abaqus Explicit 模板路径。
4. `scripts/cloud-launch.ps1 -Config D:/CloudSimPrivate/cloud.toml -Action doctor` 仅检查文件/资源，不启动软件、不验证许可证。
5. 启动 API：`scripts/cloud-launch.ps1 -Config D:/CloudSimPrivate/cloud.toml -Action serve`。保持前台窗口；服务默认不运行 Worker。
6. 用受批准的 HTTPS 隧道或私有网络连接云桌面 API。只转发 19484，不公开审批 CLI/数据库，也不要公开现有平台13000、18080、15432端口。项目不自动创建隧道。
7. 本机填写私有 client.toml，通过安全途径单独配置云桌面生成的 agent.key 文件；凭据不放在 MCP JSON、skill 或迁移包里。
8. 生成 TeamX 配置，见 [TEAMX.md](docs/TEAMX.md)。MCP 登记按员工绑定，团队不会自动继承。先给队长添加，再按分工给几何/网格员工添加。

完整迁移步骤见 [MIGRATION.md](docs/MIGRATION.md)。

## 批准与执行

Agent 请求操作后不能自行批准。真人在云桌面运行：

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py scripts/bootstrap.py --config D:/CloudSimPrivate/cloud.toml pending
& $py scripts/bootstrap.py --config D:/CloudSimPrivate/cloud.toml review <operation-id>
# 先核对 requirement、plan、selection 与目标目录，再使用刚查看的 digest
& $py scripts/bootstrap.py --config D:/CloudSimPrivate/cloud.toml approve <operation-id> --digest <digest> --yes
& $py scripts/bootstrap.py --config D:/CloudSimPrivate/cloud.toml worker --execute-approved
```

`--watch` 可显式保持前台 Worker；每次只运行一个操作。拒绝用 `reject <id> --digest <digest>`。没有远程批准 API，也没有 MCP 批准工具。页面上早先的工况确认不等于检查后建模方案的批准。

## 状态与数据

- operation：awaiting_approval → queued → running → succeeded / failed；也可 rejected。
- case plan：requires_inspection → requires_selection（STEP）或 ready_to_confirm → 执行结果。
- 失败将 case 标为 blocked；不可自动重跑。进程异常后 running 不会重新领取，操作人需检查进程及日志；新任务用新 case_id，不手改 SQLite。
- 结果只表示建模和参数验收；`solver_ready=false`，不承诺模型物理正确或可求解。
- 模型最大512 MiB，分块256 KiB；下载最大2 GiB。只接受 .hm/.stp/.step 输入，输出下载不覆盖已有文件。任务路径由云端生成，API不接受命令或任意服务器路径。

## 交付范围

- 新项目：`src/cloud_sim/`，8个 MCP 工具、HTTP协议、持久队列和人工审批。
- 云端后端：`vendor/threebar-assistant/`（现有0.3.3，保留MIT许可和原说明），包括213份源码/测试/配置示例/Tcl/材料资源文件。
- 软件不随包：Python解释器、HyperMesh、SimLab、Abaqus模板与许可证需目标机安装。
- 不包含用户模型、TeamX凭据、云端 agent.key、运行数据库或机器专属配置。
- 不自动接入力学工作台→TeamX派发桥；本项目解决数字员工调用云桌面工具，页面派发仍是单独集成。

## 验证与边界

```powershell
python scripts/check.py
```

测试使用合成文本和伪软件执行器，不启动 HyperMesh、不提交计算。桥接检查包含真实stdio MCP初始化与工具发现。原三杆弯后端的pytest回归未重跑：测试依赖下载出现SHA-256不匹配，未绕过校验；不将其旧文档中的历史111项结果当成本项目本轮结果。MCP协议发现及离线门禁/传输测试通过不代表真实云桌面许可证或建模成功。现有三杆弯后端文档明确真实HM/STEP端到端尚未验收；迁移后需用获准的模型单独验收。
