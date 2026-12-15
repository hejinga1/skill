# 交付与验证结果

推荐使用最终发行包：`dist/CloudDesktopMCP-0.1.0-final.zip`（442758 bytes）。
SHA-256：`bec15bd5b816951a2bd0a31b43dccf8f3828df9346b6c6d13895fb6b3e90bd80`。
`dist/CloudDesktopMCP-0.1.0.zip` 是先前验证版本，请使用带final标签的包。

## 已验证

- 26项独立桥接测试通过，包含真实stdio MCP initialize/list_tools，8个工具可发现。
- 伪执行器端到端：上传、准备、人工批准、检查、再批准执行、HM/双INP及回执下载和摘要校验。
- 认证、重定向拒绝、路径穿越、范围限制、幂等请求、错误阻断、未批准不可执行、软件清理未确认全局阻断。
- 最终ZIP的245文件逐个SHA-256核对通过；解压到带空格的新目录后26项测试及CLI入口再次通过。
- 安装/启动PowerShell脚本语法解析通过；本轮未执行新虚拟环境的完整MCP依赖安装。
- 本地文档链接检查通过；复制到vendor的ThreeBar后端保留MIT许可与资源，原项目未修改。

## 未验证 / 未执行

- 未启动HyperMesh/SimLab，未消耗许可证，未用真实模型验收。
- 原ThreeBar pytest回归未重跑：在项目`.verification-venv`中安装测试依赖时出现下载SHA-256不匹配；没有绕过校验或使用该文件。此测试环境和缓存不进入发行包。
- 未修改TeamX/员工/MCP配置，未派发任务、创建公网隧道或系统服务。
- 未接入力学工作台自动派发；本项目只提供可由TeamX员工调用的云桌面执行桥。
- 不支持通用鼠标/桌面控制、HPC、求解、后处理、旧running任务跨机器续跑；ThreeBar后端固定FRONT+BACK双方向。

开始阅读README.md、docs/TEAMX.md及docs/MIGRATION.md。所有密钥、模型与机器私有配置均放在发行目录之外。
