# 通用 Agent 接入

项目不依赖 Multica 私有接口。支持三种执行方式：

1. **Skill + CLI**：Agent 读取 Skill，通过 terminal 调用 `cae`。
2. **Skill + MCP**：Agent 绑定 Skill，并登记 `cae-toolkit` stdio MCP。
3. **仅 MCP**：直接使用三个结构化工具。

目标机器需先安装项目和依赖。Skill 加载、终端执行权限、MCP 支持情况由具体 Agent 决定。宿主不允许脚本时，不要绕过限制。
