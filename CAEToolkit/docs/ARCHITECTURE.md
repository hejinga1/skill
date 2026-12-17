# CAE Toolkit 架构与迁移盘点

## 范围

统一运行层接入十二个已登记项目：`geom-clean`、`tet-mesh-opt`、`glassmesh`、`pingbigaimesh`、`envelopemesh`、`screwmesh`、`pcbmesh`、`fpcmesh`、`threebar`、`hpcbridge`、`stiffness-post`、`hypermesh-expert`。不包含 CloudDesktopMCP、远程执行、云桌面和页面派发。

## 接入方式

| 项目 ID | 源目录 | 主命令 | 说明 |
|---|---|---|---|
| geom-clean | `../Geo_Clean` | `geom-clean` | 另有三个专用 MCP 命令 |
| tet-mesh-opt | `../Mesh/TetMesh` | `tet-mesh-opt` | MCP 命令 `tet-mesh-opt-mcp` |
| glassmesh | `../Mesh/GlassMesh` | `glassmesh` | MCP 命令 `glassmesh-mcp` |
| pingbigaimesh | `../Mesh/pingbigaiMesh` | `pingbigaimesh` | MCP 命令 `pingbigaimesh-mcp` |
| envelopemesh | `../Mesh/EnvelopeMesh` | `envelopemesh` | MCP 命令 `envelopemesh-mcp` |
| screwmesh | `../Mesh/ScrewMesh` | `screwmesh` | MCP 命令 `screwmesh-mcp` |
| pcbmesh | `../Mesh/PCBMesh` | `pcbmesh` | MCP 命令 `pcbmesh-mcp` |
| fpcmesh | `../Mesh/FPCMesh` | `fpcmesh` | MCP 命令 `fpcmesh-mcp` |
| threebar | `../CreateModel/ThreeBar` | `threebar-assistant` | MCP 命令 `threebar-assistant-mcp` |
| hpcbridge | `../HPC/HPCBridge` | `hpcbridge` | MCP 命令 `hpcbridge-mcp` |
| stiffness-post | `../PostProcess/StiffnessPost` | `stiffness-post` | MCP 命令 `stiffness-post-mcp` |
| hypermesh-expert | `../HyperMeshExpert` | `hypermesh-expert` | MCP 命令 `hypermesh-expert-mcp` |

统一层只转发参数并汇总诊断，不复制项目算法。项目可以独立安装，也可以由引导脚本安装到同一环境。

## 迁移注意事项

- 目标 Python 必须 >= 3.11；配置解析使用标准库 `tomllib`。
- 不复制 `.venv`、`build`、`dist`、`__pycache__`、`pytest-of-*`、私有配置、运行数据库或真实模型。
- 项目源码中的相对资源由各项目自身的包资源机制处理；统一层不假设当前工作目录。
- 私有数据默认写入用户数据目录，不写入安装目录。
- GlassMesh 和 StiffnessPost 源目录中存在大体量测试残留；StiffnessPost 的 PPT 模板约 16.5 MiB，不能放入 Multica Skill 支持文件。
- 现有 Skill 存在同名不同内容副本。新体系以 `skills/` 为唯一维护源，旧副本保留，不在本轮重写。
- 离线能力测试不能冒充 HyperMesh、集群、ODB 或 Office 实机验收。

## 验证边界

统一层测试覆盖命令构造、能力发现、配置覆盖、退出码传递和 Skill 构建。真实 CAE 执行仍由各项目原有验收流程负责。
