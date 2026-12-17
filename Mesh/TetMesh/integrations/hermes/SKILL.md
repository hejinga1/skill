---
name: tet-mesh-opt
description: 使用无 GUI HyperMesh/SimLab 按脚本默认参数生成并自动优化 Tet4；STP 转单个网格 HM，HM 原路径交付，独立验收后清理全部临时文件。仅明确要求时四角加密。
version: 1.0.2
platforms:
  - windows
---

# 四面体网格划分与优化

## Mesh 全局约束（必须执行）

- 输入 `.stp/.step` 时输出 `<输入stem>-mesh.hm`；输入 `.hm` 时在原路径交付网格 HM，不另存第二个 HM。最终最多交付一个 `.hm`。
- 原位提交采用冻结副本计算、独立验收后原子写回；提交失败或取消不把失败候选覆盖到原 HM。
- 严格调用包内 `NewTetmesh.tcl` 的划分/优化入口；除非用户明确要求，网格参数全部使用脚本默认值。默认不采用四角加密（`refine_corners=false`），默认开启自动优化（`auto_optimize=true`）。
- 不打开任何软件的 GUI：HyperMesh 只用 `hmbatch.exe`，SimLab 以 `-nographics` 执行；不运行选择面板或文件对话框。
- 只负责网格划分、网格优化、质量检查和独立重载验收；拒绝几何修复、材料、属性、接触、摩擦、绑定、载荷、工况、求解、HPC、后处理及 CAD 语义修复等非网格任务。
- 不检查用户软件许可证，不要求许可证证明或日志；直接调用用户已配置的 HyperMesh/SimLab 和脚本，实际报错时如实报告。
- 任务成功、失败或取消都清理全部中间文件，包括临时脚本、测试文件、Tcl、STEP/INP 交换文件、JSON、日志和检查点；只返回 `returned_files` 中最多一个 HM，不返回已清理文件路径。
- 失败时返回最近一个已验收的上一步 HM，并给出 `fallback_path` / `fallback_sha256`。HM 输入没有成功步骤时保留原 HM；STP 输入没有已验收网格 HM 时返回零文件，不能生成空 HM 或仅有几何的 HM 冒充网格成果。

## Agent 能力边界与软件调用（必须执行）

- 网格工程师只负责指定组件的 Tet4 生成、四角加密、已有网格优化和质量验收；不负责几何修复、材料、连接、工况、INP 导出或 HPC。
- 不得在队长最终成果目录遗留测试脚本、Tcl、日志、临时模型或诊断文件；只交接网格 HM 和验收数据，由队长统一完成最终三文件清理。
- 默认使用执行机已安装的现有 HyperMesh/SimLab，包括较低版本；未经用户明确要求，不安装、不升级、不切换版本。
- 不做许可证前置检查，不要求许可证证明、许可日志或容量预检；直接按项目脚本调用。
- 体网格失败时记录失败实体、错误码和回退 HM；证据指向自交、重叠边/面、短边或退化几何时，由队长转几何清理工程师，不擅自修几何，也不派 HPC 查许可证。
- `.hm` 的保存版本只是文件元数据；默认仍用现有软件读取，实际版本不兼容时报告真实错误，不自动升级。

## 首次使用与设备迁移：必须配置 SimLab

先调用 `tet_mesh_runtime_info`。**提醒用户：首次使用或迁移设备后，需要配置 SimLab 的真实 .bat/.exe 启动路径。**
软件配置优先级：单次 `simlab_path` / `--simlab-path` > `TET_MESH_OPT_SIMLAB_PATH` > config.toml 的 software.simlab_path。
HyperMesh 使用相同方式配置 hypermesh_path。模板留空，不使用开发机安装路径。原生 runtime 工作目录必须为 ASCII 路径，或具有可用的 Windows 8.3 短路径别名。
路径缺失/无效时依据 needs_configuration、error_code 和提示说明配置位置；不得虚构执行成功。
runtime_info 仅表示路径配置/文件存在；模型检查、范围预览和质量检查无需 SimLab。

## 工具与执行位置

工具业务名保持 `tet_mesh_*`。MCP 客户端可能添加服务前缀，按客户端实际注册名调用。
原生进程在 Windows 后端运行；通用 terminal 若指向 SSH，应使用已注册 MCP/plugin，或实际本机 JSON CLI。
核心与 harness 无关：不依赖 Hermes 会话、飞书身份、集群目录或任意 shell 工具。

## 范围与参数

1. 确认输入模型、用户指定组件及操作：普通生成、四角生成或已有网格优化。
2. `tet_mesh_inspect` → 等待 → `tet_mesh_job_result`，取得真实组件 ID、model_path、model_sha256。
3. 后续请求传 component_ids 和 expected_model_sha256，绑定实际输入 STP/HM 的哈希。STP 导入和网格计算仍在隔离副本中进行，不交付中间转换 HM。
4. 输入和尺寸使用毫米；四角采用全局 XY，比例基于 X 向包围盒。其它单位/方向需先明确转换。
5. 默认 element_size=0.5、minimum_size=0.025、minimum_collapse=0.1、hole_elements=8、corner_ratio=5、corner_size=0.3。
   最小尺寸 < 25% 全局尺寸/启用角部尺寸；角部尺寸 <= 全局尺寸；角区比例 >2；孔分段可为0。

## 执行

- `tet_mesh_generate`：默认 `refine_corners=false`、`auto_optimize=true`；仅用户明确要求时改变。全部所选实体生成成功后按原脚本执行组件优化，不自行改写步骤或调参。
- `tet_mesh_preview_corners`：预览范围，不能当作网格已生成。
- `tet_mesh_optimize`：对已有 Tet4/Tet10 产生新 Tet4 候选；原源模型与原组件网格保留。
- `tet_mesh_check`：单独验证选定 Tet4 的质量与边界拓扑。

写操作返回 queued/job_id。轮询 job_status，必要时 job_log；终态读取 job_result.result。
不能将工具提交成功、Tcl生成、进程退出或文件存在当作网格完成。
取消调用 tet_mesh_cancel_job，等待终态与进程清理确认。
重试调用 tet_mesh_retry_job；从哈希一致的原始 STP/HM 完整重跑，不复用已清理的检查点。HM 已原位交付上一步网格导致哈希变化时，重新 inspect 并对当前 HM 选择 optimize，不强行重跑旧 generate 请求。

## 验收与报告

- 分别报告 generation_status、optimization_status、validation_status。
- 只有 result.success=true、status=completed、validation_status=passed、validation_passed=true，且 returned_files 中的交付文件存在且确为已验收 HM，才报告请求工作全部通过。
- partial/failed/cancelled/interrupted 时报告真实错误、未完成阶段和 `fallback_path` / `fallback_sha256`；STP 失败可能返回零文件（returned_files=[]）。中间日志已清理，不引用已删除文件。
- 用 effective_components 与 source_id/output_id 映射描述成果，不能假定候选固定叫 opt_<原名>。
- 质量包含类型、最短边/高度、坍塌比、最大边长、Jacobian、正体积、闭合与非流形、适用的源体积/范围检查。
- 独立重载检查原模型数据/引用保持；几何预览/inspect 只有结构验收，不宣称 CAD 几何或网格质量通过。
- 优化克隆组件属性/材料及 Assembly 归属，但原节点/单元级集合、接触引用未自动迁移；solver_ready=false。
  下游必须选择实际候选组件并处理相应引用，不能同时导出原网格与重叠候选网格。
- 不修改输出的求解器单元类型来掩盖 Tet10 → Tet4 的阶次变化。

## CLI 与 API

工具未注册的 harness 可调用 `<独立Python> -m tet_mesh_opt.cli call <工具名> --json-file <参数文件>`。
使用 --home/--config 指定独立工程配置；标准输出仅为 JSON。原生日志仅供执行期间诊断，终态后随中间文件清理。
安装/迁移步骤和完整接口见 README.md；安装器生成标准 MCP command/args 连接描述。
