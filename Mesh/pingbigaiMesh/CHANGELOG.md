# Changelog

## Unreleased

- 恢复源面节点拓扑合并/收缩修复，质量检查前保护边界、几何线和外部元素引用节点。
- 新增 `surface` 阶段显式 `allow_surface_pending`：源面失败但已有壳网格时发布 `status=partial` / `meshing_status=surface_pending`。
- partial HM 可在人工修复后作为新 `volume` 计划输入；partial 禁止 retry，`solver_ready=false`。
- 补充上游 SHA-256；新增恢复路径尚未完成真实 HyperMesh 验收。

## 0.1.0

- Independent shield-cover mixed source/body/solder kernel and FRONT/BACK stages.
- Standard MCP, portable API/CLI, SKILL and thin plugins.
- Persistent confirmed plans, full-rerun retries, strict complete quality queries and reload validation.
