# Changelog

## Unreleased

- 网格算法改为逐字节 vendored 的 `SolidMixedMesh.tcl` 与 `model_transaction.tcl`；headless driver 设置 `NoGui=1` 并直接调用原 `Generate` / `GenerateCore`，过程指纹见 `native/source_contract.json`。
- 接通 `.stp/.step` → `<输入stem>-mesh.hm` 与 `.hm` 独立验收后原子原位写回；最终最多一个网格 HM，失败/取消不覆盖原输入。
- 仅接受 `hmbatch.exe`，不打开 GUI；除用户明确要求外采用原脚本默认参数。
- 恢复原源面节点合并、adopted source shells 保留、源面质量 pending、焊锡实际路径长度检查和原生焊锡替换事务语义。
- 修复 fallback 自动改名和损坏最新 trusted 记录无法回退的问题；终态清理 SQLite/WAL/SHM，保留共享 `native.lock` 以避免锁 inode 分裂；当前进程内保留结果以支持重复查询和确认重试。
- 提交、原生执行与空闲账本清理共用跨进程文件锁，防止清理误删并发提交的新任务。
- 新增 `surface` 阶段显式 `allow_surface_pending`：源面失败时记录 `status=partial` / `meshing_status=surface_pending`，不发布或返回诊断 HM，而是只返回最近一个已验收的上一步 HM（无则原输入；STP/STEP 无已验收网格时返回零文件）并清理中间文件。
- partial 不在本项目内发布或返回诊断 HM；调用方须自行提供含所选实体已保存源面壳网格的修复 HM 作为新 `volume` 计划输入。partial 禁止 retry，`solver_ready=false`。
- 当前源对齐版本已通过 HyperMesh 2020.0.0.71 隔离薄块验收（STP、HM 原位、FRONT/BACK、分步、焊锡替换、取消/重试、独立重载与终态清理）；`allow_surface_pending` 质量失败后的修复续跑仍待原生验收。

## 0.1.0

- Independent shield-cover mixed source/body/solder kernel and FRONT/BACK stages.
- Standard MCP, portable API/CLI, SKILL and thin plugins.
- Persistent confirmed plans, full-rerun retries, strict complete quality queries and reload validation.
