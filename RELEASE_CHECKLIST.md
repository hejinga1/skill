# 发布与实机验收清单

本清单是门槛，不是已完成声明。当前本地整改未自动提交 Git、上传仓库、签发许可证或启动真实计算。

## 用户/所有者需要决定

- 仓库布局已由所有者选择为根仓库统一跟踪：`CreateModel/ThreeBar`、`Geo_Clean` 和 `Mesh/TetMesh` 的嵌套 `.git` 元数据已移出，旧备份已按所有者要求删除；主仓库 `.git` 保留。是否另外拆分独立仓库、目标地址和可见性仍由用户指定；不得把根仓库提交当作已上传 GitLab 的证据。
- 分发授权：确认原算法、材料卡、三杆弯 PPT 模板以及 GlassMesh/ScrewMesh/EnvelopeMesh/FPCMesh 上游 Tcl 的权利与分发条款。`GlassMesh`、`HPCBridge`、`StiffnessPost`、`EnvelopeMesh`、`ScrewMesh`、`FPCMesh` 的 PUBLISHING 要求仍未闭环；`HyperMeshExpert` 也没有 LICENSE/PUBLISHING。不得擅自改成 MIT 或编造 NOTICE。
- 执行环境：指定目标 Windows 执行机、HyperMesh/SimLab/Abaqus/Office 版本及许可证；HPC 指定官方账号/SSH/主机钥/可信渠道适配器。凭据不放入聊天、模型、源码或测试产物。
- 验收输入：提供授权的非生产模型、小型作业、明确输出目录及本次操作确认。不复用生产目录作为首轮验收。

## 代码与包验收

1. 在新独立 Python 环境按各 pyproject 安装依赖，不复制旧 venv。
2. 十二个已登记项目分别检查源码元数据、构建产物和隔离安装接口。测试套件已移除，报告必须记录 `tests=not_run_removed`；交付检查通过不代表单元测试或原生验收通过。
3. 构建变更版本的 wheel/sdist；核对项目版本、__version__、SKILL、清单一致。
4. 校验 wheel ZIP、源码/原生资产/模板哈希、CLI/MCP 入口和 share 下的接入指南。
5. 在无源码目录依赖的隔离目录非 editable 安装并发现工具；Geo_Clean 要验证完整三服务握手，而不只验证单个服务或模块导入。
6. 确认安装目录只读时，私有配置、运行/诊断目录仍可工作；资源定位不能依赖源码 checkout。
7. 排除配置.local、state/.runtime、日志/outbox、快照、真实模型、虚拟环境和凭据。新包未实际生成时，不引用旧 dist 作为当前版本。
8. 按 HANDOFF.md 演练单位、组件、引用、确认、失败/取消和成果哈希变化拒绝；不搭建自动跳过确认的流水线。

## 原生验收（需另行明确确认）

- Geo_Clean：STEP/HM 导入、分类、修复、重载与失败保留；确认不删用途不明几何。
- TetMesh：真实模型 Tet4/加密/优化/兜底、候选引用、取消与重试；历史小长方体记录不能覆盖所有模型。
- GlassMesh：单块玻璃切分、角区、厚度 Hex8、14 集合和独立重载；核查原模型引用。
- pingbigaiMesh：surface/volume、源面修复、`surface_pending` 恢复与独立重载；历史基础流程不能覆盖新增恢复路径。
- EnvelopeMesh：多目标、逐目标 partial、失败清理、`min_layers` 边界和独立重载。
- ScrewMesh：螺丝 Hex8、`collapse`/`holnum`、可选 SimLab `structure_tet` 外部脚本链和独立 Tet4/Tet10 验收。
- PCBMesh：面网格失败恢复、`continue`、`cleanup_work`、芯片/焊锡/丝印阶段和独立重载；历史基础流程不能覆盖新增恢复路径。
- FPCMesh：薄壁识别、弧线硬点、Tria→Quad、按厚度 Hex8、原引用保持和独立重载。
- ThreeBar：真实 STEP/HM → 分类确认 → 网格/材料/接触 → 七检查 → 双 INP，人工核查工程设置。
- HPCBridge：授权小作业上传/提交/查询/未知回执恢复/取消/下载；测试通知失败重试和本人作业边界。
- StiffnessPost：旧/新同参数 ODB 数值比对、真实 Butterworth、双视角 AVI、Office 归属/取消以及目标 PowerPoint 实际播放。

各阶段记录软件版本、输入/成果 SHA、验收范围、失败与恢复证据。只有实际执行且通过的范围才标为已验收。

## 本地记录与GitLab CI方案

新分发包及远程流水线仍需实际构建验证。用户已选择根仓库统一跟踪；各已登记工程项目保留可独立执行的GitLab CI脚本：检查源码元数据，在临时venv进行标准wheel/sdist构建、字节/文档检查，再在另一安装环境做MCP发现。不调用已删除的测试目录，不产出JUnit；verification.json明确限定 `verification_scope=source_package_installed_interface`。只保留通过交付检查的产物，不自动发布Release；具体Runner条件与源码交付见各项目docs/GITLAB.md。

本地源码、YAML或脚本检查不能冒充GitLab流水线已执行；首次上传后须核对实际job状态与verification.json。CI不需要真实软件/集群凭据，也不替代实机验收或分发授权。
