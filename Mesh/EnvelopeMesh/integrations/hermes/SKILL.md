# Hermes 可选集成

业务流程使用工程根目录 `SKILL.md` 和 `docs/INTEGRATION.md`；核心包不依赖 Hermes。

1. 在 Hermes 的实际 Python 环境安装本项目。
2. 若选择原生插件，将 `adapter/` 复制到目标 profile 的 `plugins/envelopemesh-native/`，由用户在该 profile 启用插件。
3. 或使用标准 MCP，按生成的 `mcp.connection.json` 配置；同一 profile 不同时启用两种入口。
4. 多入口共享任务时配置相同 ENVELOPEMESH_HOME/ENVELOPEMESH_RUNTIME；原生 runtime 工作目录必须为 ASCII 路径，或具有可用的 Windows 8.3 短路径别名。

不依赖 hardcoded sys.path，不提供自动修改 Hermes 配置、启动服务或重启 Gateway 的脚本。当前适配器有离线注册测试，未宣称特定 Hermes 托管版本已实测。
