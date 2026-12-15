# CAE 工具链项目目录

> 统一 Agent 接入与可扩展 Skill/MCP 骨架见 [CAEToolkit](CAEToolkit/README.md)。它保留各项目独立安装，提供统一 CLI、能力发现和 Skill 构建；不包含远程执行。通用 Agent 自主加载见 [BOOTSTRAP.md](BOOTSTRAP.md)，HPC-only 入口见 [BOOTSTRAP_HPC.md](BOOTSTRAP_HPC.md)，总体架构与方案见 [HPC_AGENT_BOOTSTRAP_ARCHITECTURE.md](HPC_AGENT_BOOTSTRAP_ARCHITECTURE.md)。

本目录包含七个独立 Python 项目，不是自动执行的总流水线。本文及 `projects.toml` 是项目清单；`HANDOFF.md` 规定成果交接；`RELEASE_CHECKLIST.md` 列出发布和实机验收门槛。

| 项目 | 本地源码版本 | 入口与能力 | 原生验收范围 |
|---|---|---|---|
| [Geo_Clean](Geo_Clean/README.md) | 1.0.2 | `geom-clean`；STEP/HM 整理、修复、成体 | 未完成真实端到端验收 |
| [TetMesh](Mesh/TetMesh/README.md) | 1.0.2 | `tet-mesh-opt`；Tet4 生成、加密、候选优化 | 仅文档记录的小型验证模型；本次未重跑 |
| [GlassMesh](Mesh/GlassMesh/README.md) | 0.2.1 | `glassmesh`；单块玻璃 Hex8 网格 | 未完成真实端到端验收 |
| [ThreeBar](CreateModel/ThreeBar/README.md) | 0.3.9 | `threebar-assistant`；三杆弯建模与双 INP 导出 | 未完成真实端到端验收 |
| [HPCBridge](HPC/HPCBridge/README.md) | 0.2.1 | `hpcbridge`；通用 Slurm 提交、恢复、监控 | 已完成真实 SSH/Slurm 提交冒烟；求解结果未验收 |
| [StiffnessPost](PostProcess/StiffnessPost/README.md) | 0.1.2 | `stiffness-post`；ODB 数值、导出、动画/PPT | 未完成真实 ODB/Office 验收 |
| [HyperMeshExpert](HyperMeshExpert/README.md) | 0.4.0.dev0 | `hypermesh-expert`；受控 HyperMesh API 检索与原生作业 | 离线/夹具验证，未完成端到端验收 |

版本是本地整改版本，不表示已公开发布或已生成对应 wheel。部署前必须检查实际包版本、源码/资源摘要和隔离安装结果，不使用旧 `dist/` 产物替代当前源码。

## 能力组合（不是自动授权）

- 通用 CAD：Geo_Clean → 根据模型类型选择 TetMesh **或** GlassMesh。
- 三杆弯：经人工核对的 STEP/HM → ThreeBar（内部已包含网格/材料/接触）→ INP。
- 求解：用户选择 INP/其他计算文件 → HPCBridge 预检、确认、提交 → 用户核对求解结果。
- 后处理：用户明确选择 ODB、确认 N/mm/ms → StiffnessPost。

不要默认把 TetMesh/GlassMesh 的网格交给 ThreeBar 再次划分；不要同时导出原网格和重叠候选；不要将 Slurm COMPLETED 或文件存在当作物理计算成功。

## 必须统一核对的边界

1. 文件路径、SHA-256、来源、成果级验收范围与父任务状态。
2. 单位：Geo_Clean 保留 CAD 尺度；GlassMesh 使用模型单位；TetMesh 要求 mm；StiffnessPost 要求 N/mm/ms。没有自动单位转换。
3. 实际组件 ID/映射、网格阶次及节点/单元级引用；ID 与具体模型 SHA 绑定。
4. 本次用户确认、待清理任务及执行位置；交接记录不能充当授权或进程归属证据。
5. 软件/许可证并发容量。各项目原生锁只覆盖各自 runtime，没有全局 CAE 调度器。

## 当前整改与待办

- Geo_Clean 的 MCP manifest/默认配置已改为包资源；安装版私有数据根不再默认指向安装目录。
- StiffnessPost 已修零数值准入、完成回执误判和 AVI/PPT 媒体结构检查；视频仍需目标 PowerPoint 人工播放。
- 缺失的 SKILL/接入指南已登记到相关包配置。
- 各项目使用独立GitLab仓库；项目自带`.gitlab-ci.yml`、两份脚本`scripts/ci_verify.py`、`scripts/installed_probe.py`及`docs/GITLAB.md`，不依赖本根目录执行。CI在临时环境测试、构建并安装验证wheel/sdist，只保留通过后的产物，不自动发布。
- 新分发包仍需在实际GitLab Runner构建及隔离验证；本地源码检查不能冒充远程流水线已成功。
- 仓库地址、可见性、LICENSE/NOTICE、真实模型/集群验收由所有者明确决定。未自动提交、上传、修改许可证或运行生产计算。
