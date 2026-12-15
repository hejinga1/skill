# Changelog

## Unreleased

- 新增 `surface` 阶段显式 `allow_face_pending`：面网格质量失败但已有壳网格时，发布 `status=partial` / `meshing_status=face_pending` 的诊断 HM。
- 新增 `continue` 阶段，从保存的 `__PCBMesh_WORK_<PCB>` Quad4 面网格继续体网格；新增 `cleanup_work` 阶段清理历史工作组件。
- partial 必须通过结构与独立重载验收，`validation_status=not_passed`、`solver_ready=false`，禁止 retry；真实 HyperMesh 恢复路径尚未验收。

## 0.2.0

- Audited the 92-procedure PCB.tcl source and added a packaged feature coverage map.
- Added validated existing chip/solder/film reuse and film extraction from an existing body.
- Added PCB/film replacement with collector/set-ID retention and exact named-set update scopes.
- Chip cleanup now matches all solder materials and retains collectors/geometry for regeneration.
- Added explicit extra pad collectors, operation summaries and dangling-reference rejection.
- Updated shared API/CLI/MCP/plugin/SKILL contracts and native regression scenarios.

## 0.1.0

- Independent PCB/chip/solder/film kernel, explicit split/surface/volume and cleanup stages.
- Shared API/CLI/MCP/plugin schemas, portable SKILL and install/export helpers.
- Persistent jobs, frozen plans, cancellation/retry, complete quality inventory and independent reload.
