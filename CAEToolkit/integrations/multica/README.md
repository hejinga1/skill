# Multica 接入

本目录只配置本地 Skill/MCP，不包含远程执行、云桌面或页面派发。

## 安装

在目标 Runtime 机器上：

```bash
python -m pip install ./CAEToolkit[mcp]
python scripts/install_projects.py
cae capabilities
```

引导安装默认安装 `../` 下的六个核心项目和 HyperMeshExpert。仅需部分能力时，在 `CAEToolkit` 内单独安装对应目录。

## 导入 Skill

1. 运行 `python -m cae_toolkit.skills build --all`。
2. 在 Multica Skill 页面逐个导入 `dist/skills/*.zip` 解压后的目录。
3. 将 `cae-orchestrator` 绑定给需要协调任务的数字员工。
4. 将项目 Skill 按职责绑定给对应员工。
5. 一个员工可以绑定多个 Skill；小队不会自动继承所有绑定。

Multica 的实际上传、保存和运行时行为需在目标工作区验收。

## MCP

Multica 的具体 MCP 登记界面和运行时支持以其当前版本为准。标准 stdio 登记配置：

```bash
python scripts/export_mcp.py --output dist/mcp.json
```

已安装项目时配置只包含 Python 绝对路径，不包含源码路径。仅在未安装的源码目录做开发验证时，额外传入 `--source-root .`。

如运行时没有安装 `mcp`，入口会提示安装 `cae-agent-toolkit[mcp]`。CLI 不依赖 MCP。

## 能力边界

- `cae_capabilities`：项目与命令可用性。
- `cae_project_info`：单个项目信息。
- `cae_invoke`：使用显式参数数组调用项目 CLI，不使用 shell。

MCP 可用不证明 HyperMesh、SimLab、Abaqus、集群或 Office 已通过实机验收。
