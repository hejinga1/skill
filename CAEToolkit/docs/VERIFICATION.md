# 验收记录

本文件记录统一层的实际检查，不替代各项目实机验收。

## 已执行

- `python -m unittest discover -s tests -v`
- `python -m cae_toolkit.skills build --all`
- `python scripts/install_projects.py --dry-run`
- `python scripts/export_mcp.py --output dist/mcp.json`
- MCP stdio 启动检查

## 实际结果

- 单元测试：6 项通过。当前执行沙箱的默认临时目录不可写，测试运行时将 `tempfile.tempdir` 指向项目内 `.tmp`；目标正常机器可直接运行标准命令。
- Skill 构建：13 个 ZIP 全部生成；每个 Skill 均通过容量和入口校验。
- MCP：真实 stdio 初始化、工具发现和 `cae_project_info` 调用通过，发现 3 个工具。
- Wheel：通过 setuptools `build_wheel` 生成 `cae_agent_toolkit-0.1.0-py3-none-any.whl`；隔离目录安装后，包导入和 7 项目能力注册表读取通过。
- 项目安装脚本 dry-run：7 个源项目路径和 pip 命令正确。
- MCP 配置导出：`dist/mcp.json` 生成成功。
- 一次 `pip wheel` 调用超时，随后使用同一 setuptools 后端的 `build_wheel` 完成构建；未把超时调用记为成功。

## 结果边界

- 命令发现只说明项目 CLI 是否已安装，不证明 HyperMesh/SimLab/Abaqus/Office 或集群可用。
- Skill ZIP 构建和容量校验通过，不代表 Multica 已实际导入、保存并绑定。
- 未运行真实模型、未提交集群作业、未生成真实 ODB 报告。
- 未修改现有六个项目和 HyperMeshExpert 的源码。
