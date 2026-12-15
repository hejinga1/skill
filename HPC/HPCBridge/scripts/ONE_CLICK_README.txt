HPCBridge 0.2.1 One-Click Installer
===================================

使用方法
--------
1. 将整个 ZIP 解压到任意目录。
2. 双击 install_hpcbridge.bat。
3. 安装器优先使用 py -3 或 python；也可以显式指定 Python。
4. 安装完成后，打开生成的 teamx-mcp.json。
5. 在 TeamX/Multica 的 Skills 页面导入 hpcbridge-skill.zip，并绑定到数字员工。
6. 在数字员工的 MCP 页面新增 STDIO Server，内容使用 teamx-mcp.json。
7. 新建任务，输入：
   先检查 HPC 是否已部署，并告诉我提交方式。不要提交作业。

默认安装位置
-------------
安装根目录: %LOCALAPPDATA%\HPCBridge
配置文件:   %LOCALAPPDATA%\HPCBridge\hpcbridge.toml
状态目录:   %LOCALAPPDATA%\HPCBridge\state
MCP 配置:   %LOCALAPPDATA%\HPCBridge\teamx-mcp.json
Skill:      %LOCALAPPDATA%\HPCBridge\hpcbridge-skill.zip

自定义安装位置
-------------
install_hpcbridge.bat -PythonPath "D:\path\python.exe" -InstallRoot "D:\path\hpcbridge"

状态目录始终按 <InstallRoot>\state 生成；已有配置文件不会被覆盖。

自动加载到 TeamX（可选）
------------------------
load_hpcbridge_to_teamx.ps1 -AgentId <agent-id> -McpConfig "<InstallRoot>\teamx-mcp.json"

注意事项
--------
- 安装器不会自动提交任何 HPC 作业。
- 配置模板按当前 EHPC 站点生成；换站点时请检查软件路径、分区和许可证服务器。
- 安装后旧草稿需要重新预检。
- 不要上传或分享状态目录、私有配置、SSH 密钥或计算输入文件。
