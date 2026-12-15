---
name: tet-mesh-opt
description: 在 Windows 使用 HyperMesh/SimLab 后端划分 Tet4、四角加密、优化已有四面体网格并独立重载验收；通过标准 MCP、JSON CLI 或 harness 适配器调用。
version: 1.0.2
platforms:
  - windows
---

# 四面体网格划分与优化

## Agent 能力边界与软件调用（必须执行）

- 网格工程师只负责指定组件的 Tet4 生成、四角加密、已有网格优化和质量验收；不负责几何修复、材料、连接、工况、INP 导出或 HPC。
- 不得在队长最终成果目录遗留测试脚本、Tcl、日志、临时模型或诊断文件；只交接网格 HM 和验收数据，由队长统一完成最终三文件清理。
- 默认使用执行机已安装的现有 HyperMesh/SimLab，包括较低版本；未经用户明确要求，不安装、不升级、不切换版本。
- 不做许可证前置检查，不要求许可证证明、许可日志或容量预检；直接按项目脚本调用。
- 体网格失败时记录失败实体、错误码和日志；证据指向自交、重叠边/面、短边或退化几何时，由队长转几何清理工程师，不擅自修几何，也不派 HPC 查许可证。
- `.hm` 的保存版本只是文件元数据；默认仍用现有软件读取，实际版本不兼容时报告真实错误，不自动升级。

## 首次使用与设备迁移：必须配置 SimLab

先调用 `tet_mesh_runtime_info`。**提醒用户：首次使用或迁移设备后，需要配置 SimLab 的真实 .bat/.exe 启动路径。**
软件配置优先级：单次 `simlab_path` / `--simlab-path` > `TET_MESH_OPT_SIMLAB_PATH` > config.toml 的 software.simlab_path。
HyperMesh 使用相同方式配置 hypermesh_path。模板留空，不使用开发机安装路径。
路径缺失/无效时依据 needs_configuration、error_code 和提示说明配置位置；不得虚构执行成功。
runtime_info 仅表示路径配置/文件存在；模型检查、范围预览和质量检查无需 SimLab。

## 工具与执行位置

工具业务名保持 `tet_mesh_*`。MCP 客户端可能添加服务前缀，按客户端实际注册名调用。
原生进程在 Windows 后端运行；通用 terminal 若指向 SSH，应使用已注册 MCP/plugin，或实际本机 JSON CLI。
核心与 harness 无关：不依赖 Hermes 会话、飞书身份、集群目录或任意 shell 工具。

## 范围与参数

1. 确认输入模型、用户指定组件及操作：普通生成、四角生成或已有网格优化。
2. `tet_mesh_inspect` → 等待 → `tet_mesh_job_result`，取得真实组件 ID、model_path、model_sha256。
3. 后续请求传 component_ids 和 expected_model_sha256。STEP 检查返回规范化 HM 时使用其路径与哈希。
4. 输入和尺寸使用毫米；四角采用全局 XY，比例基于 X 向包围盒。其它单位/方向需先明确转换。
5. 默认 size=0.5、minimum=0.025、collapse=0.1、hole_elements=8、corner_ratio=5、corner_size=0.3。
   最小尺寸 < 25% 全局尺寸/启用角部尺寸；角部尺寸 <= 全局尺寸；角区比例 >2；孔分段可为0。

## 执行

- `tet_mesh_generate`：refine_corners 决定四角加密，auto_optimize 默认 true。
- `tet_mesh_preview_corners`：预览范围，不能当作网格已生成。
- `tet_mesh_optimize`：对已有 Tet4/Tet10 产生新 Tet4 候选；原源模型与原组件网格保留。
- `tet_mesh_check`：单独验证选定 Tet4 的质量与边界拓扑。

写操作返回 queued/job_id。轮询 job_status，必要时 job_log；终态读取 job_result.result。
不能将工具提交成功、Tcl生成、进程退出或文件存在当作网格完成。
取消调用 tet_mesh_cancel_job，等待终态与进程清理确认。
重试调用 tet_mesh_retry_job；输入/检查点/算法变更导致拒绝时重新检查，不能绕过模型哈希绑定。

## 验收与报告

- 分别报告 generation_status、optimization_status、validation_status。
- 只有 result.success=true、status=completed、validation_status=passed 才报告请求工作全部通过。
- partial/failed/cancelled/interrupted 时报告真实错误、未完成阶段、保留模型和日志位置。
- 用 effective_components 与 source_id/output_id 映射描述成果，不能假定候选固定叫 opt_<原名>。
- 质量包含类型、最短边/高度、坍塌比、最大边长、Jacobian、正体积、闭合与非流形、适用的源体积/范围检查。
- 独立重载检查原模型数据/引用保持；几何预览/inspect 只有结构验收，不宣称 CAD 几何或网格质量通过。
- 优化克隆组件属性/材料及 Assembly 归属，但原节点/单元级集合、接触引用未自动迁移；solver_ready=false。
  下游必须选择实际候选组件并处理相应引用，不能同时导出原网格与重叠候选网格。
- 不修改输出的求解器单元类型来掩盖 Tet10 → Tet4 的阶次变化。

## CLI 与 API

工具未注册的 harness 可调用 `<独立Python> -m tet_mesh_opt.cli call <工具名> --json-file <参数文件>`。
使用 --home/--config 指定独立工程配置；标准输出仅为 JSON，原生日志在作业目录。
安装/迁移步骤和完整接口见 README.md；安装器生成标准 MCP command/args 连接描述。
