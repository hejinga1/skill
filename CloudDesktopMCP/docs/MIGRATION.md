# 迁移与云桌面部署

## 安装形态：源码 ZIP 与 wheel

完整云桌面后端只从**源码 ZIP**交付：其中包含 `vendor/threebar-assistant`、Tcl 与材料资源，serve/worker/完整桥接必须通过 `scripts/bootstrap.py` 启动。

`pip install .` 生成的 wheel **仅含 `cloud_sim`，不含 vendor ThreeBar 或 Tcl 资源**，只适用于另行安装 ThreeBar 0.3.15 后的 MCP 客户端（`cloud_sim.client`）。wheel 不是完整云桌面后端，不能用它替代源码 ZIP 后直接运行 serve/worker。现有 `cloud-simulation` 与 `cloud-simulation-mcp` 脚本入口保留；完整部署仍统一使用 `python scripts/bootstrap.py ...`。

## 可迁移内容

整个 CloudDesktopMCP 目录包含 Python源代码、skill、MCP入口、云桌面入口、配置模板、测试和三杆弯Tcl/材料资源。不需要从原本机 `D:/skill/ThreeBar` 读取任何文件，启动器按自身目录定位 vendor。

迁移时复制发行 ZIP 并解压到任意路径，例如 `D:/tools/CloudDesktopMCP`。**不要复制 `.venv`**；虚拟环境含机器绝对路径，必须在目标机重建。执行 `scripts/install.ps1 -Role cloud`，再为客户端执行同样步骤。脚本不安装软件许可证、不建立TeamX连接、不设置开机自启。

## 私有配置与状态

将所有私有文件放在发行目录之外，例如：

```text
D:/CloudSimPrivate/
  cloud.toml
  threebar.toml
  server/                 # init创建；不要与另一小队共享
    agent.key
    jobs.sqlite3
    inputs/
    outputs/
    diagnostics/
  client/
    client.toml
    agent.key             # 经安全方式配置，不打印或放到对话里
    models/
    results/
```

云桌面不需要TeamX账号凭据。客户端只持有本桥的独立队列密钥。团队内部共享该队列；若给不同用户/团队使用，请分开state目录、端口与密钥，不声称有多租户隔离。

## 网络方式

MCP客户端执行在TeamX数字员工绑定的Runtime机器，不是TeamX网页服务器。云桌面API固定绑定loopback，不能把localhost地址直接当跨机器地址。

- 推荐受控VPN/SSH端口转发或获准HTTPS隧道。
- Remote endpoint必须HTTPS，默认系统证书验证，禁止重定向。
- HTTP只允许客户端localhost/127.0.0.1/::1，用于本机或已建立的本地隧道。
- 不改变现有Worker18384/18385协议；新桥使用19484。只转发新的执行桥端口，不公开数据库、私有配置或现有平台开发端口。

## 云桌面启动

```powershell
powershell -NoProfile -File scripts/install.ps1 -Role cloud
.\.venv\Scripts\python.exe scripts/bootstrap.py init --state-dir D:/CloudSimPrivate/server
# 手工复制cloud.example.toml、threebar.example.toml到私有目录并填写实际路径
powershell -NoProfile -File scripts/cloud-launch.ps1 -Config D:/CloudSimPrivate/cloud.toml -Action doctor
powershell -NoProfile -File scripts/cloud-launch.ps1 -Config D:/CloudSimPrivate/cloud.toml -Action serve
```

doctor仅检查文件/资源。inspect也可能启动HyperMesh并占用许可证，需先批准；Worker不随API自动启动，需在另一个窗口显式运行。

## 离线依赖

发行包包含源码和三杆资源，**不包含Python和第三方wheel**。在同架构/同Python版本的联网Windows机器准备离线依赖：

```powershell
python -m pip download --dest wheelhouse 'setuptools>=68' 'mcp>=1.20,<2'
```

把wheelhouse独立复制到目标项目内，再运行 `scripts/install.ps1 -Role cloud -Offline`。跨平台wheel不能直接通用。安装完成后先执行 `python scripts/check.py`；不要因为离线包安装成功就宣称软件可用。

## 升级与已有任务迁移

版本0.1.0只支持**代码和资源迁移、新建私有state**。不要把运行中的SQLite/WAL复制到另一机器，不自动改写保存计划中的绝对路径。旧任务的原state和产物原样保留；新机器使用新case_id重新上传/准备/检查/确认。也不要把旧approve digest当新机器授权。

若要保留结果，使用 `cloud_list_artifacts`/`cloud_download_artifact` 下载并校验摘要，或在服务停止后由操作人保留原state备份。未实现跨机器running续跑、自动崩溃恢复或执行中取消。

## 目标机验收

1. 单独核对HyperMesh版本、SimLab、模板、材料库和许可证。
2. API+MCP发现通过后上传一份获准的非生产HM/STEP。
3. 审查真实组件清单；STEP分类要明确选择。
4. 检查后的具体计划另行批准execute。
5. 验收HM、两个INP、七项检查、实际INP参数与摘要；导出不等于可求解。
6. 任意失败/超时先保留日志检查，不自动再跑。使用新case，原模型始终不覆盖。
