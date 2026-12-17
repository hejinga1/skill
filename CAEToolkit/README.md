# CAE Agent Toolkit

统一项目包与可独立加载的 Skill/MCP 模块。面向 Multica，同时兼容其它支持 Skill、MCP 或命令行的 Agent。不包含远程执行、云桌面、页面派发或许可证验证。

## 已接入项目

`geom-clean`、`tet-mesh-opt`、`glassmesh`、`pingbigaimesh`、`envelopemesh`、`screwmesh`、`pcbmesh`、`fpcmesh`、`threebar`、`hpcbridge`、`stiffness-post`、`hypermesh-expert`。各项目保持独立，统一层不复制算法。

## 安装

需要 Python >= 3.11。建议在目标机器新建虚拟环境：

```bash
python -m pip install ./CAEToolkit
python scripts/install_projects.py
cae capabilities
cae doctor
```

`cae capabilities` 在部分项目未安装时返回 2，并列出缺失命令；这不是 CAE 执行失败。仅安装部分项目：

```bash
python scripts/install_projects.py geom-clean threebar
```

## 使用

```bash
cae capabilities
cae run threebar -- --help
cae project geom-clean --help
cae plugin hello --name CAE
```

项目参数以对应 CLI 的 `--help` 为准。统一入口不自动扫描模型或启动 CAE 软件。

## Skill 扩展

```bash
python -m cae_toolkit.skills list
python -m cae_toolkit.skills create my-workflow --type workflow
python -m cae_toolkit.skills validate my-workflow
python -m cae_toolkit.skills build --all
python scripts/build_release.py
```

Skill 唯一维护源为 `skills/`。支持内容模块、支持脚本、独立注册和 Multica 容量校验。完整发行包包含统一层、十二个源码项目和 13 个统一 Skill ZIP，并生成 SHA-256 清单。详见 [扩展指南](docs/EXTENDING.md)。

## MCP

```bash
python -m pip install './CAEToolkit[mcp]'
python scripts/export_mcp.py --output dist/mcp.json
cae-toolkit-mcp
```

提供 `cae_capabilities`、`cae_project_info`、`cae_invoke` 三个工具。`cae_invoke` 使用参数数组，不经过 shell。

## 文档

- [架构与迁移盘点](docs/ARCHITECTURE.md)
- [Skill、脚本与插件扩展](docs/EXTENDING.md)
- [Multica 接入](integrations/multica/README.md)
- [通用 Agent 接入](integrations/generic-agent/README.md)

## 验证

```bash
python -m unittest discover -s tests -v
```

离线测试只验证统一层，不代表真实 CAE、集群或 Office 验收。
