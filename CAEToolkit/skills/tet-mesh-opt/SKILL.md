---
name: tet-mesh-opt
description: 使用无 GUI HyperMesh/SimLab 按脚本默认参数生成并自动优化 Tet4；STP 转单个网格 HM，HM 原路径交付，独立验收后清理全部临时文件。仅明确要求时四角加密。
---

# Tet4 网格

## Mesh 全局约束（必须执行）

- 输入 `.stp/.step` 时输出 `<输入stem>-mesh.hm`；输入 `.hm` 时在原路径交付网格 HM，不另存第二个 HM。最终最多交付一个 `.hm`。
- 原位提交采用冻结副本计算、独立验收后原子写回；提交失败或取消不把失败候选覆盖到原 HM。
- 严格调用包内 `NewTetmesh.tcl` 的划分/优化入口；除非用户明确要求，网格参数全部使用脚本默认值。默认不采用四角加密（`refine_corners=false`），默认开启自动优化（`auto_optimize=true`）。
- 不打开任何软件的 GUI：HyperMesh 只用 `hmbatch.exe`，SimLab 以 `-nographics` 执行；不运行选择面板或文件对话框。
- 只负责网格划分、网格优化、质量检查和独立重载验收；拒绝几何修复、材料、属性、接触、摩擦、绑定、载荷、工况、求解、HPC、后处理及 CAD 语义修复等非网格任务。
- 不检查用户软件许可证，不要求许可证证明或日志；直接调用用户已配置的 HyperMesh/SimLab 和脚本，实际报错时如实报告。
- 任务成功、失败或取消都清理全部中间文件，包括临时脚本、测试文件、Tcl、STEP/INP 交换文件、JSON、日志和检查点；只返回 `returned_files` 中最多一个 HM，不返回已清理文件路径。
- 失败时返回最近一个已验收的上一步 HM，并给出 `fallback_path` / `fallback_sha256`。HM 输入没有成功步骤时保留原 HM；STP 输入没有已验收网格 HM 时返回零文件，不能生成空 HM 或仅有几何的 HM 冒充网格成果。

## 软件调用与许可证策略（必须执行）

- 默认使用执行机已安装的现有 HyperMesh/SimLab，包括较低版本；未经用户明确要求，不安装、不升级、不切换版本。
- 不做许可证前置检查，不要求许可证证明、许可日志或容量预检；直接按项目脚本调用。
- 以实际退出码、原生日志和网格回执判断结果；只有实际报错时才报告对应错误，不提前猜测许可证问题。
- `.hm` 的保存版本只是文件元数据；默认仍用现有软件读取，实际版本不兼容时报告真实错误，不自动升级。

## Agent 能力边界（必须执行）

- 网格工程师只对明确指定的组件执行 Tet4 生成、四角加密或已有网格优化，并交付网格 HM、组件映射和质量检查。
- 不负责几何修复、材料、属性、连接、工况、INP 导出或 HPC 求解。
- 不得在队长最终成果目录遗留测试脚本、Tcl、日志、临时模型或诊断文件；只交接网格 HM 和验收数据，由队长统一完成最终三文件清理。
- 体网格失败时记录失败实体、错误码和回退 HM；日志仅供执行期间诊断，终态清理。证据指向自交、重叠边/面、短边或退化几何时，交给队长转几何清理工程师，不擅自修几何。
- 不得把 SimLab/HyperMesh 网格失败转交 HPC 查询许可证。

## 适用场景

输入 STP/STEP 或 HM 的指定组件需要默认普通 Tet4 生成及自动优化；仅明确要求时四角加密。已有 Tet4/Tet10 的 HM 可单独优化为 Tet4 候选。输入几何和尺寸单位必须为 mm；不负责任何单位转换、求解器引用迁移或提交求解。

## 前置检查

`runtime-info` 会只读探测本机 HyperMesh/SimLab，并在 `software_discovery` 中返回候选路径、版本和来源。显式配置优先；只有一个候选时自动采用，多个候选时必须让用户确认，不得擅自选择版本或安装软件。

1. `cae capabilities` 中 `tet-mesh-opt` 可用。
2. 首次使用或迁移设备后运行 `cae run tet-mesh-opt -- runtime-info`，配置真实 SimLab `.bat/.exe` 和 hmbatch 路径；原生 runtime 工作目录必须为 ASCII 路径，或具有可用的 Windows 8.3 短路径别名。
3. 路径优先级：单次参数 > 环境变量 > `config.toml`；不得保留开发机默认路径。
4. 确认输入 SHA、实际组件 ID、全局 XY 角点和输出目录。
5. STP/STEP 可以直接交给本项目导入和生成，不需上游另存转换 HM；HM 输入固定原路径交付。优化/检查要求已有网格的 HM。

## 调用方式（MCP 优先，严禁裸跑旧 PATH 与全盘盲扫）

优先调用已绑定的 `cae-toolkit` MCP（`cae_capabilities`、`cae_invoke`）；禁止在终端裸跑可能命中旧环境的 `cae`，CLI 兜底使用 `%LOCALAPPDATA%\CAEToolkit\current\venv\Scripts\python.exe -I -m cae_toolkit.cli`。指定输入路径不存在且无附件时立即停止报阻塞，严禁递归扫描盘符根目录。

```bash
cae run tet-mesh-opt -- inspect --input <model.stp或model.hm> --components <ID1,ID2> --wait
cae run tet-mesh-opt -- generate --input <model.stp> --components <ID1,ID2> --wait
cae run tet-mesh-opt -- generate --input <model.hm> --components <ID1,ID2> --wait
cae run tet-mesh-opt -- optimize --input <model.hm> --components <ID1,ID2> --wait
cae run tet-mesh-opt -- check --input <model.hm> --components <ID1,ID2> --wait
cae run tet-mesh-opt -- result <job_id> --wait
```

通用调用：`cae run tet-mesh-opt -- call <业务操作名> --json-file <参数JSON> --wait`，业务名如 `inspect`、`generate`，不带 `tet_mesh_` 前缀。

项目 MCP 工具：`tet_mesh_runtime_info`、`tet_mesh_inspect`、`tet_mesh_generate`、`tet_mesh_optimize`、`tet_mesh_check`、`tet_mesh_preview_corners`、`tet_mesh_job_status`、`tet_mesh_job_result`、`tet_mesh_job_log`、`tet_mesh_cancel_job`、`tet_mesh_retry_job`、`tet_mesh_list_jobs`。

## 输入参数

| 参数 | 必填 | 说明 |
|---|---|---|
| `--input` | 是 | STP/STEP 或 HM；HM 在原路径交付 |
| `--components` | 生成/优化 | 逗号分隔的真实组件 ID，不使用显示名猜测 |
| `--expected-model-sha256` | 建议 | inspect 返回的模型哈希，拒绝陈旧 ID |
| `--output-directory` | STP 可选 | 已存在的 STP 输出目录，默认输入目录；HM 不能重定向，固定原路径 |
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
| `auto_optimize` | true | 全部所选实体生成成功后按组件自动优化，除非用户明确要求关闭 |
| `native_fallback` | true | SimLab 计算失败时可用 HyperMesh 兜底；取消/清理失败不兜底 |
| `native_merge_tolerance` | 0.2 × minimum_size | 原生节点合并容差 |
| `simlab_timeout_seconds` | 配置值 | 单次 SimLab 超时 |

## 操作流程

1. **模型检查**：`inspect` → `job_result`，记录真实组件 ID、输入 HM 路径和 SHA。
2. **范围预览**：四角任务先 `preview-corners`，核对全局 XY 分割面；预览不是网格生成。
3. **生成/优化**：传入实际 `component_ids` 和 `expected_model_sha256`。生成使用 `generate`；已有 Tet4/Tet10 使用 `optimize`。
4. **阶段监控**：queued 后查询 `status`，必要时读取日志；终态读取 `job_result`。
5. **独立检查**：需要时对选定 Tet4 执行 `check`；质量检查不要求 SimLab。
6. **成果交接**：记录候选路径、SHA、`effective_components` 和 source→output ID 映射。

## 输出与验收

分别报告 `generation_status`、`optimization_status`、`validation_status`。只有 `result.success=true`、`status=completed`、`validation_status=passed`、`validation_passed=true`，且 `returned_files` 中的交付文件存在且确为已验收 HM，才可称请求工作全部通过。

质量检查包含类型、最短边/高度、坍塌比、最大边长、Jacobian、正体积、闭合/非流形和源体积/范围检查。独立重载需确认原模型数据和引用保持。

优化克隆组件属性/材料和 Assembly 归属，但原节点/单元集合、接触引用未自动迁移，返回 `solver_ready=false`。不得用修改求解器单元类型掩盖 Tet10→Tet4，不得同时交付重叠的原网格和候选。

## 失败、取消与恢复

- partial/failed/cancelled/interrupted 时报告未完成阶段、错误和 `fallback_path` / `fallback_sha256`；STP 失败可能返回零文件（`returned_files=[]`）。中间日志已清理，不引用已删除文件。
- 体网格失败时记录失败实体、错误码和日志；证据指向自交、重叠边/面、短边或退化几何时，由队长转几何清理工程师，不擅自修几何。
- 不主动检查许可证，也不把网格失败转 HPC 查询许可证；只有实际错误信息明确指向许可证时才如实报告。
- `cancel_job` 后等待终态和进程清理确认。
- `retry_job` 只重试同一输入哈希、参数和代码的终态失败作业，从原始 HM 完整重跑；不复用已清理的检查点。输入或算法变化时重新 inspect/plan。
- 不绕过模型哈希绑定，不把 inspect 的结构验收说成网格质量通过。

## 实机验收状态

当前证据为 9 个合成 HyperMesh/SimLab 原生用例，包含 HM 原位交付与 STP 网格 HM 交付；不代表生产模型或全部路径已验收，真实模型 Tet4/加密/优化和候选引用仍需实机验收。
