# CAE 工具链项目目录

> 统一 Agent 接入与可扩展 Skill/MCP 骨架见 [CAEToolkit](CAEToolkit/README.md)。它保留各项目独立安装，提供统一 CLI、能力发现和 Skill 构建；不包含远程执行。**默认采用“单机统一环境 (`%LOCALAPPDATA%\CAEToolkit\current`) + 一键跟机切换 (`scripts/switch-here.ps1`)”方案**，换电脑或团队接入指南见 [TEAM_ONBOARDING.md](TEAM_ONBOARDING.md)；通用 Agent 自主加载见 [BOOTSTRAP.md](BOOTSTRAP.md)，HPC-only 入口见 [BOOTSTRAP_HPC.md](BOOTSTRAP_HPC.md)，总体架构与方案见 [HPC_AGENT_BOOTSTRAP_ARCHITECTURE.md](HPC_AGENT_BOOTSTRAP_ARCHITECTURE.md)。`CloudDesktopMCP` 仅作为可选的云桌面桥接保留。

本目录包含十二个已登记的独立 Python 项目，不是自动执行的总流水线。本文及 `projects.toml` 是项目清单；`HANDOFF.md` 规定成果交接；`RELEASE_CHECKLIST.md` 列出发布和实机验收门槛。

| 项目 | 本地源码版本 | 入口与能力 | 原生验收范围 |
|---|---|---|---|
| [Geo_Clean](Geo_Clean/README.md) | 1.0.4 | `geom-clean`；STEP/HM 整理、修复、成体（本机 HyperMesh 自动发现 + 大型网格紧凑清单） | 未完成真实端到端验收 |
| [TetMesh](Mesh/TetMesh/README.md) | 1.0.2 | `tet-mesh-opt`；Tet4 生成、加密、候选优化 | 当前证据为 9 个合成 HyperMesh/SimLab 原生用例，含 HM 原位与 STP 交付；不代表生产模型或全部路径验收 |
| [GlassMesh](Mesh/GlassMesh/README.md) | 0.2.1 | `glassmesh`；单块玻璃 Hex8 网格 | 未完成真实端到端验收 |
| [pingbigaiMesh](Mesh/pingbigaiMesh/README.md) | 0.1.0 | `pingbigaimesh`；屏蔽件混合 Hex8/Wedge6 与焊锡网格，支持 STP/STEP 与 HM 原位 | 当前源对齐版本已通过 HyperMesh 2020 隔离薄块验收；pending 修复续跑未验收 |
| [EnvelopeMesh](Mesh/EnvelopeMesh/README.md) | 0.1.0 | `envelopemesh`；包覆体 Hex8 网格与逐目标 partial | 未完成真实端到端验收 |
| [ScrewMesh](Mesh/ScrewMesh/README.md) | 0.1.0 | `screwmesh`；螺丝 Hex8 与可选结构 Tet 流程 | 未完成真实端到端验收；SimLab 路径未验收 |
| [PCBMesh](Mesh/PCBMesh/README.md) | 0.2.0 | `pcbmesh`；PCB/芯片/焊锡网格与阶段恢复 | 历史基础流程有记录；恢复路径未实机验收 |
| [FPCMesh](Mesh/FPCMesh/README.md) | 0.1.0 | `fpcmesh`；FPC 薄壁件 Hex8 网格 | 未完成真实端到端验收 |
| [ThreeBar](CreateModel/ThreeBar/README.md) | 0.3.15 | `threebar-assistant`；三杆弯建模与 INP 导出（195 份材料卡，默认 H04 `AL6013`/`PBT40D`、含 `NX3000` 与 COHESIVE QUADS/BK 预设） | 已完成 `AL6013`/`PBT40D`/`NX3000` 三组件双 COHESIVE HyperMesh 2020 `hmbatch` 端到端验证及 FANG-107 真实三杆弯全流程建模+求解验证 |
| [HPCBridge](HPC/HPCBridge/README.md) | 0.2.1 | `hpcbridge`；通用 Slurm 提交、恢复、监控 | 已完成真实 SSH/Slurm 提交冒烟；求解结果未验收 |
| [StiffnessPost](PostProcess/StiffnessPost/README.md) | 0.1.4 | `stiffness-post`；ODB 数值、导出、动画/PPT（支持本机 Abaqus 2022 自动发现与 noGUI 桥接） | 已完成真实 Abaqus 2022 noGUI + 后台 PowerPoint 双 24GB ODB 后处理与结构校验；人工播放与物理正确性仍需复核 |
| [HyperMeshExpert](HyperMeshExpert/README.md) | 0.4.0.dev0 | `hypermesh-expert`；受控 HyperMesh API 检索与原生作业 | 离线/夹具验证，未完成端到端验收 |

版本是本地整改版本，不表示已公开发布或已生成对应 wheel。部署前必须检查实际包版本、源码/资源摘要和隔离安装结果，不使用旧 `dist/` 产物替代当前源码。

## 能力组合（不是自动授权）

- 通用 CAD：Geo_Clean → 根据模型类型选择 TetMesh **或** GlassMesh。
- 领域网格：pingbigaiMesh、EnvelopeMesh、ScrewMesh、PCBMesh、FPCMesh 只能由用户明确选择；不要被通用 CAD 流程自动替换或串联。
- 三杆弯：经人工核对的 STEP/HM → ThreeBar（内部已包含网格/材料/接触）→ INP。
- 求解：用户选择 INP/其他计算文件 → HPCBridge 预检、确认、提交 → 用户核对求解结果。
- 后处理：用户明确选择 ODB、确认 N/mm/ms → StiffnessPost。

不要默认把 TetMesh/GlassMesh 的网格交给 ThreeBar 再次划分；不要同时导出原网格和重叠候选；不要将 Slurm COMPLETED 或文件存在当作物理计算成功。

## Mesh 全局约束

`Mesh/` 下 TetMesh 与 pingbigaimesh 接受 STP/STEP（输出 `<stem>-mesh.hm`）和 HM（网格原位写回输入路径），最终最多一个 HM；其它项目只接受 `.hm` 输入并交付一个 HM。TetMesh 默认不开 GUI、不四角加密并自动优化；pingbigaimesh 严格采用 `SolidMixedMesh.tcl` 原脚本默认参数且不开 GUI。所有项目统一遵守：不检查用户软件许可证，直接调用已配置的 HyperMesh/SimLab 和用户脚本；只负责网格划分、优化、质量检查与重载验收，拒绝材料、属性、接触、摩擦、绑定、载荷、工况、求解、HPC、后处理及几何/CAD 语义修复等非网格任务。`runtime-info` 会只读发现 HyperMesh/SimLab 候选路径并在 `software_discovery` 中报告；显式配置优先，单候选自动采用，多候选必须由用户确认，不得擅自选择版本或安装软件。原生进程退出且成果交付确认后清理中间文件；交付失败时保留可信快照并标记 `cleanup_required`，不得删除唯一的已验收成果。失败时返回最近一个已验收的上一步 HM（无则原输入；TetMesh/pingbigaimesh 的 STP/STEP 无已验收网格时返回零文件），并记录路径和 SHA-256。

## 必须统一核对的边界

1. 文件路径、SHA-256、来源、成果级验收范围与父任务状态。
2. 单位：Geo_Clean 保留 CAD 尺度；GlassMesh 和五个领域 Mesh 项目使用模型单位；TetMesh 要求 mm；StiffnessPost 要求 N/mm/ms。没有自动单位转换。
3. 实际组件 ID/映射、网格阶次及节点/单元级引用；ID 与具体模型 SHA 绑定。
4. 本次用户确认、待清理任务及执行位置；交接记录不能充当授权或进程归属证据。
5. 软件/许可证并发容量。各项目原生并发控制只覆盖各自 runtime，没有全局 CAE 调度器。

## 当前整改与待办

- Geo_Clean 的 MCP manifest/默认配置已改为包资源；安装版私有数据根不再默认指向安装目录。
- StiffnessPost 已修零数值准入、完成回执误判和 AVI/PPT 媒体结构检查；视频仍需目标 PowerPoint 人工播放。
- 缺失的 SKILL/接入指南已登记到相关包配置。
- 源码当前按根仓库统一跟踪；`CreateModel/ThreeBar`、`Geo_Clean`、`Mesh/TetMesh` 的旧嵌套 Git 元数据已移出，旧备份已按所有者要求删除。各已登记工程项目的 `.gitlab-ci.yml`、`scripts/ci_verify.py`、`scripts/installed_probe.py`和`docs/GITLAB.md`仍按可独立交付设计，不依赖本根目录执行。测试套件已移除；CI只检查源码元数据、构建并隔离安装验证wheel/sdist，报告明确记录 `tests=not_run_removed`，不产出JUnit，也不表示单元测试通过。只保留通过交付检查的产物，不自动发布。
- 新分发包仍需在实际GitLab Runner构建及隔离验证；本地源码检查不能冒充远程流水线已成功。
- CloudDesktopMCP（可选云桌面桥接）的 vendor ThreeBar 已同步到 0.3.15，真实云桌面端到端仍未验收；默认推荐使用每台电脑各自的本地 HyperMesh（见 [TEAM_ONBOARDING.md](TEAM_ONBOARDING.md)）。
- 仓库地址、可见性、LICENSE/NOTICE、真实模型/集群验收由所有者明确决定。GlassMesh、HPCBridge、StiffnessPost、EnvelopeMesh、ScrewMesh、FPCMesh、HyperMeshExpert 的授权仍是发布阻塞点。未自动提交、上传、修改许可证或运行生产计算。
