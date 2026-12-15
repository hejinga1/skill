---
name: tet-mesh-opt
description: 使用 HyperMesh/SimLab 对明确组件生成 Tet4、执行全局 XY 四角加密或优化已有四面体网格，并独立重载验收候选。
---

# Tet4 网格

## 软件调用与许可证策略（必须执行）

- 默认使用执行机已安装的现有 HyperMesh/SimLab，包括较低版本；未经用户明确要求，不安装、不升级、不切换版本。
- 不做许可证前置检查，不要求许可证证明、许可日志或容量预检；直接按项目脚本调用。
- 以实际退出码、原生日志和网格回执判断结果；只有实际报错时才报告对应错误，不提前猜测许可证问题。
- `.hm` 的保存版本只是文件元数据；默认仍用现有软件读取，实际版本不兼容时报告真实错误，不自动升级。

## Agent 能力边界（必须执行）

- 网格工程师只对明确指定的组件执行 Tet4 生成、四角加密或已有网格优化，并交付网格 HM、组件映射和质量检查。
- 不负责几何修复、材料、属性、连接、工况、INP 导出或 HPC 求解。
- 不得在队长最终成果目录遗留测试脚本、Tcl、日志、临时模型或诊断文件；只交接网格 HM 和验收数据，由队长统一完成最终三文件清理。
- 体网格失败时记录失败实体、错误码和日志；证据指向自交、重叠边/面、短边或退化几何时，交给队长转几何清理工程师，不擅自修几何。
- 不得把 SimLab/HyperMesh 网格失败转交 HPC 查询许可证。

## 适用场景

输入 HM/STEP 的指定组件需要普通 Tet4 生成、四角加密，或已有 Tet4/Tet10 需要优化为 Tet4 候选。输入几何和尺寸单位必须为 mm；不负责任意单位转换、求解器引用迁移或提交求解。

## 前置检查

1. `cae capabilities` 中 `tet-mesh-opt` 可用。
2. 首次使用或迁移设备后运行 `cae run tet-mesh-opt -- runtime-info`，配置真实 SimLab `.bat/.exe` 和 hmbatch 路径。
3. 路径优先级：单次参数 > 环境变量 > `config.toml`；不得保留开发机默认路径。
4. 确认输入 SHA、实际组件 ID、全局 XY 角点和输出目录。
5. 优化/检查要求 HM；生成和检查可接受 STEP，检查返回规范化 HM 后应使用其新路径和哈希。

## 调用方式

```bash
cae run tet-mesh-opt -- inspect --input <model.hm> --components <ID1,ID2> --wait
cae run tet-mesh-opt -- preview-corners --input <model.hm> --components <ID1,ID2> --output-directory <目录>
cae run tet-mesh-opt -- generate --input <model.hm> --components <ID1,ID2> --element-size 0.5 --refine-corners --output-directory <目录> --wait
cae run tet-mesh-opt -- optimize --input <model.hm> --components <ID1,ID2> --output-directory <目录> --wait
cae run tet-mesh-opt -- check --input <model.hm> --components <ID1,ID2> --wait
cae run tet-mesh-opt -- result <job_id> --wait
```

通用调用：`cae run tet-mesh-opt -- call <业务操作名> --json-file <参数JSON> --wait`，业务名如 `inspect`、`generate`，不带 `tet_mesh_` 前缀。

项目 MCP 工具：`tet_mesh_runtime_info`、`tet_mesh_inspect`、`tet_mesh_generate`、`tet_mesh_optimize`、`tet_mesh_check`、`tet_mesh_preview_corners`、`tet_mesh_job_status`、`tet_mesh_job_result`、`tet_mesh_job_log`、`tet_mesh_cancel_job`、`tet_mesh_retry_job`、`tet_mesh_list_jobs`。

## 输入参数

| 参数 | 必填 | 说明 |
|---|---|---|
| `--input` | 是 | HM/STEP；optimize/check 要求 HM |
| `--components` | 生成/优化 | 逗号分隔的真实组件 ID，不使用显示名猜测 |
| `--expected-model-sha256` | 建议 | inspect 返回的模型哈希，拒绝陈旧 ID |
| `--output-directory` | 写操作 | 新输出目录；项目会创建，可能覆盖该目录内同名成果，需确认 |
| `--hypermesh-path` | 否 | 单次 hmbatch 路径 |
| `--simlab-path` | 生成/优化 | 单次 SimLab 启动器路径 |
| `--wait` | 否 | 等待终态；否则必须查询 job |

### 网格参数

| 字段 | 默认值 | 约束/说明 |
|---|---|---|
| `element_size` | 0.5 mm | 正数，全局尺寸 |
| `minimum_size` | 0.025 mm | 小于全局尺寸的 25% |
| `minimum_collapse` | 0.1 | 0 到 1 之间 |
| `maximum_size` | 5 × element_size | 最大边；null 使用默认 |
| `jacobian` | 0.7 | 正数且不超过 1 |
| `volume_tolerance` | 0.02 | 正数且小于 1 |
| `units` | mm | 仅允许 mm，无隐式转换 |
| `refine_corners` | false | 全局 XY 四角加密 |
| `corner_ratio` | 5 | X 向包围盒宽/角区长，须大于 2 |
| `corner_size` | 0.3 mm | 不大于全局尺寸且大于 4 × minimum_size |
| `hole_elements` | 8 | 圆周分段，0 表示不施加控制 |
| `auto_optimize` | true | 每个实体生成成功后优化 |
| `native_fallback` | true | SimLab 计算失败时可用 HyperMesh 兜底；取消/清理失败不兜底 |
| `native_merge_tolerance` | 0.2 × minimum_size | 原生节点合并容差 |
| `simlab_timeout_seconds` | 配置值 | 单次 SimLab 超时 |

## 操作流程

1. **模型检查**：`inspect` → `job_result`，记录真实组件 ID、规范化模型路径和 SHA。
2. **范围预览**：四角任务先 `preview-corners`，核对全局 XY 分割面；预览不是网格生成。
3. **生成/优化**：传入实际 `component_ids` 和 `expected_model_sha256`。生成使用 `generate`；已有 Tet4/Tet10 使用 `optimize`。
4. **阶段监控**：queued 后查询 `status`，必要时读取日志；终态读取 `job_result`。
5. **独立检查**：需要时对选定 Tet4 执行 `check`；质量检查不要求 SimLab。
6. **成果交接**：记录候选路径、SHA、`effective_components` 和 source→output ID 映射。

## 输出与验收

分别报告 `generation_status`、`optimization_status`、`validation_status`。只有 `result.success=true`、`status=completed`、`validation_status=passed` 才可称请求工作全部通过。

质量检查包含类型、最短边/高度、坍塌比、最大边长、Jacobian、正体积、闭合/非流形和源体积/范围检查。独立重载需确认原模型数据和引用保持。

优化克隆组件属性/材料和 Assembly 归属，但原节点/单元集合、接触引用未自动迁移，返回 `solver_ready=false`。不得用修改求解器单元类型掩盖 Tet10→Tet4，不得同时交付重叠的原网格和候选。

## 失败、取消与恢复

- partial/failed/cancelled/interrupted 时报告未完成阶段、错误和保留日志。
- 体网格失败时记录失败实体、错误码和日志；证据指向自交、重叠边/面、短边或退化几何时，由队长转几何清理工程师，不擅自修几何。
- 不主动检查许可证，也不把网格失败转 HPC 查询许可证；只有实际错误信息明确指向许可证时才如实报告。
- `cancel_job` 后等待终态和进程清理确认。
- `retry_job` 只重试同一输入哈希、参数和代码的终态失败作业；检查点或算法变化时重新 inspect/plan。
- 不绕过模型哈希绑定，不把 inspect 的结构验收说成网格质量通过。

## 实机验收状态

当前只有历史小模型验证记录，真实模型 Tet4/加密/优化和候选引用仍需实机验收。
