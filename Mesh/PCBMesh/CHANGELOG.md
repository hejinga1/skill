# Changelog

## Unreleased

- 修复提交/worker 认领竞态：submit 在 `native.lock` 内写入 spawned worker 的稳定 `pid`/`birth`，worker 仅可认领自己的 owner，不再把 owner 覆盖为 0；无需复制 pingbigaiMesh 的锁文件删除策略。
- 非 completed 结果不再无条件删除 `final-publication.json`：marker 的 job/path/SHA 与可信快照及已发布 HM 全部匹配时保留完成证据，供 `recover_completed_result` 恢复；不匹配、损坏或已发布的 HM 变化时仍清除。
- `runtime_info.native_verified` 增加当前 `code_digest()` 与 `provenance.verified_code_sha256` 精确匹配门控；历史实机记录不再冒充当前代码验收，当前字段为 `null`，返回值 `false`。

- 新增 `surface` 阶段显式 `allow_face_pending`：面网格质量失败时记录 `status=partial` / `meshing_status=face_pending`，不发布或返回诊断 HM，而是只返回最近一个已验收的上一步 HM（无则原输入）并清理中间文件；`continue` 须由调用方提供含 `__PCBMesh_WORK_<board>` 面网格的修复 HM。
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
