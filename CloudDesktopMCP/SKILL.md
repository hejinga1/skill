---
name: cloud-desktop-simulation
version: 0.1.0
description: Use the authenticated cloud desktop MCP to prepare, inspect and build three-bar HyperMesh copies, with separate human approvals and verified artifact downloads.
---

# 云桌面仿真执行桥

适用于 TeamX 的三杆弯仿真工程师及其小队。与现有 `threebar-assistant` skill 配合使用；本 skill 不是通用远程桌面、终端或鼠标控制。MCP 必须先由操作人安装并绑定到每个需要使用的员工。

## 先核对

- 使用 `cloud_health` 检查连接。返回 ok 只证明 API 可达，**不证明 HyperMesh 许可证或真实建模已通过**。
- 取得用户明确指定的 HM/STEP 模型、金属/塑胶组件名、工况和输出目标。不要猜组件材料类别。
- 本机模型必须位于配置的 `upload_root`；输出下载到 `download_root`。本机路径不能直接作为云桌面路径。
- 首版只支持 HyperMesh 三杆弯的现有 Python 工作流，不执行 HPC、求解、后处理或任意 shell。

## 工具顺序

1. `cloud_upload_model(local_file, model_id)` 上传用户指定模型。UUID 由客户端工具能力生成并保留，重试使用同一个 ID。只上传本次模型，不上传私有配置。
2. `cloud_prepare_case(case_id, model_id, metal_component, plastic_component, requirement, parameters, ...)` 准备计划，不启动软件。字段使用 threebar-assistant 的参数名，展示返回的完整参数；禁止把网页草稿参数原样当成另一套 Schema。
3. `cloud_request_operation(case_id, action="inspect", request_id)` 请求检查，返回 `awaiting_approval`。告诉用户检查可能导入 STEP 并写入新目录、占用许可证；**等待操作人从云桌面审批 CLI 批准**。
4. 用户启动已批准 Worker 后，用 `cloud_operation_status` 查询；不要忙循环。成功后 `cloud_get_case` 获取真实组件清单。
5. STEP 需要分类时，展示完整清单并取得用户对具体金属/塑胶选择的确认；用 `cloud_request_operation(action="classify", metal_components=[...], plastic_components=[...])` 提交选择，仍需独立操作人批准。候选关键词不是批准。
6. 当计划为 `ready_to_confirm` 时，展示输入、输出、组件、参数、网格/材料/接触及 HM/双 INP 写入范围，再请求 `execute`。必须等待**检查后针对该具体计划**的独立批准。页面早先的工况确认不能替代这一步。
7. 返回 succeeded 后核对 result：`status=passed`、`check_passed=true`、HM 与 FRONT/BACK INP、摘要及实际参数验收。用 `cloud_list_artifacts` 和 `cloud_download_artifact` 下载；摘要不匹配不能报成功。

## 参数映射

| 工作台字段 | MCP parameters 字段 |
|---|---|
| position=span/edge | rod_mode=跨距/边距 |
| distance | rod_distance（正数） |
| diameter | rod_diameter（正数） |
| load_type=displacement/force | load_type=加载位移/加载力 |
| load_value | load_value（正数，显式传入，不使用后端默认8） |
| duration | calculation_time（正数） |
| mass_scale | mass_scale（DT目标时间增量，不是质量倍率） |

后端还含 mass_scaling_frequency、output_field_interval、output_history_interval，准备回执中完整显示并纳入确认。**当前后端固定导出 FRONT 与 BACK 两个方向；若用户只勾一个方向，报告不支持，不擅自添加另一个方向。**

## 禁止事项与失败处理

- MCP 没有批准工具。不要用 shell、文件工具或另一个账号调用审批 CLI；批准属于真人操作人，不属于队长或数字员工。
- 不把任务请求、队长回复、计划摘要或 HTTP 200 当成建模成功；不把导出 INP 说成已求解。
- 失败保留模型与日志；不要自动重新执行、覆盖目录、解除 blocked 或恢复 running。中断时先由操作人核对软件进程和本次目录，再以新 case_id 重新准备。
- 不修改原模型、不下载输入/密钥目录、不扫描其他任务。使用一个项目密钥代表一个授权小队，不能给互不信任的小队共用。
- 建模 skill 本身包含网格/材料等步骤；队长应明确分工，避免几何或网格员工重复修改同一副本。
