# Changelog

## Unreleased（2026-12-16）

- TetMesh 接受 STP/STEP 和 HM：STP 输出 `<stem>-mesh.hm`，HM 独立验收后原子写回输入原路径，最多返回一个真实 HM。
- 保留脚本入口与默认网格参数；默认不四角加密、开启自动优化。只允许无 GUI 的 hmbatch 与 SimLab `-nographics`。
- 新增受控发布临时文件登记/中止恢复；queued 取消即时清理，失败/结束清理交换文件、日志、Tcl、JSON、测试与检查点。
- STP 没有验收网格时返回零文件；HM 失败回退最近已验收阶段到原路径，没有成功阶段时原 HM 不变。
- 独立原生重载明确报告 reload_passed，不再通过默认 True 代替验收；返回文件路径集中在 returned_files。
- 下面的旧 HM-only 和另存策略已被上方 TetMesh 规则替代。

- 此前 Mesh 全局契约：公共输入仅接受 `.hm`；默认输出 `<输入stem>-mesh.hm`，拒绝覆盖已有输出。
- 终态清理冻结输入、日志、检查点和全部中间文件；失败返回最近一个已验收的上一步 HM（无则原输入），并记录 `fallback_path` / `fallback_sha256`。
- 重试从原始 HM 完整重跑，不再复用已清理的生成检查点。
- 不检查用户软件许可证；只负责网格划分、优化、质量检查和重载验收，拒绝材料、接触、求解、HPC、后处理及几何修复等任务。

## 1.0.2（本地打包整改，未发布）

- 将 SKILL、接入指南和验收记录显式纳入 wheel 数据文件。
- 不改变算法基线、native 资产或原网格/候选引用契约；历史原生验证未重跑。
- 输出改为目录语义：`output_directory`（CLI `--output-directory`），默认 `<输入目录>/mesh`，缺目录自动创建，同名输出可覆盖；输入永不覆盖。
- 作业结束后清理执行文件，仅保留结果回执；结果读取一次后连同作业记录一并删除。

## 1.0.1

- 修复代码审查发现的 7 项缺陷（详见 `docs/REVIEW-2026-11-16.md`）：
  - P1：排队等待 native.lock 期间升级代码会导致执行新原生资源；锁内重校代码摘要，复制资产增加摘要校验。
  - P1：原生清理失败后仍继续独立验收，且 failed 状态的待清理作业被恢复查询遗漏；清理失败直接终失败并纳入恢复。
  - P1：监控器死亡但其记录的子进程存活时恢复永远超时；按 PID+birth 直接终止记录进程树并确认退出。
  - P2：queued→running 取消竞态丢失取消标志；改为带状态守卫的原子更新并按 rowcount 回落协作取消。
  - P2：节点连接完全相同的重复 Tet4 被判为完整合格网格；增加重复连接检测。
  - P2：无 owner 的 queued 作业永久挂起；新增 300 秒启动租约与超时恢复。
- 新增 `tests/test_review_findings.py`：9 项离线回归，覆盖上述修复。
- 仓库结构调整为多 Agent 接入形态：新增 `docs/INTEGRATION.md` 接入指南与 `mcp.connection.example.json` 模板；Hermes 适配器移至 `integrations/hermes/`（可选集成示例）；添加 MIT LICENSE。

## 1.0.0

- 独立 Python API、JSON CLI、12 个标准 MCP 工具和 Hermes 薄适配器。
- 基于 NewTetmesh 2026.11.14-single.13 的完整自包含算法及内嵌资产。
- 必配软件路径、跨 harness 参数/结果契约、持久作业与版本绑定重试。
- 原生兜底计算失败分流、取消/非流形检查、参数化合并容差。
- 独立候选质量验证、属性/装配映射、保存后原生重载验收。
