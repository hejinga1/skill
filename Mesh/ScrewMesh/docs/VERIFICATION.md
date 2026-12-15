# 验证范围与原生验收状态

## 状态

版本 0.1.0。本次为架构搭建及离线验证，**未启动真实 HyperMesh、未处理真实 HM、未证明生产可用**。源码中的 `native_verified=false` 与 provenance 保留此事实。

## 已执行的离线检查

- pytest：74 passed；覆盖计划确认/指纹、无效参数与组件列表、输出冲突、配置优先级、持久化/取消/互斥/中断、独立验收门控、Tcl Hex8 质量/包围盒/新增实体检查。
- 新增离线覆盖：`collapse` / `holnum` 边界、SimLab 配置解析与缺失拒绝、`structure_tet` worker 独立重载门控、Tcl Tet4/Tet10 验收过程存在性、meshopt 上游参数契约、INP 导入后组件重映射与临时组件清理。
- stdio MCP：初始化、10 工具发现、Schema 与公共契约一致、计划生成、未确认运行拒绝。
- 可迁移性：只复制包源码到含空格新目录，隔离 Python 启动并阻断 harness 导入。
- 非 editable wheel：构建、隔离目标安装、10 工具 API、原生资产及 share 配置完整性。
- 原 `Screwmesh.tcl` 摘要记录在 provenance。

## 离线模拟的边界

Tcl 测试替换 CAE 查询，证明控制流和验收条件，不证明 HM 2020 API 在真实模型上的全部兼容性。后台执行测试使用伪后端或故意拒绝的版本，不声称生成网格。

`structure_tet` 的配置解析、参数边界、worker 独立重载门控、meshopt 上游参数契约、目标组件限定导出、INP 导入后组件重映射/临时组件清理和 Tcl 验收过程已由离线测试覆盖；没有启动真实 SimLab，也没有验证真实 `meshopt_sold.py` / `inpclean.bat` 兼容性、INP 往返、进程树清理或 Tet4/Tet10 实模质量。

结构快照比较已有实体 ID、几何范围、节点坐标、单元连接、组件归属和引用。它不逐字段审计所有求解卡片、材料值，不判断所有几何姿态/单位。Hex8/Jacobian/体积/边界/包围盒检查不替代下游分析验收；螺栓几何尺寸（帽径、杆长、牙高）由记录与原始几何识别决定，未逐颗尺寸复算。

## 待执行的真实验收

由用户明确提供隔离的非生产螺丝装配 HM、精确组件名、hmbatch.exe、许可证和新输出路径：

1. inspect 确认组件计数、已有单元与识别到的螺栓数。
2. 生成计划并取得针对该计划的明确执行确认。
3. 完整运行；核查阶段日志和独立重载质量/结构/包围盒回执。
4. 在 HyperMesh 中人工查看每颗螺栓的帽/杆分层、孔口对齐和组件归属。
5. 非目标模型引用检查，并根据实际下游求解器判断适用性。
6. 用专用验证模型测试取消、超时、worker 中断、进程树清理和确认重试。
7. 保存软件版本、输入/输出 SHA-256、模型适用说明及可脱敏回执。

特别需实测：`hm_getcoordinatesofpointsonline` 采样、圆柱/半径聚类、`*createnode`/`*createelement` 节点顺序、Jacobian 修复收敛、孔硬点角度读取、hmbatch 进程树行为和中文/短路径约束。失败时不得放宽检查直接宣布成功。

SimLab 阶段还需实测：`*tetmesh` 参数与 `holnum` 解释、Abaqus Explicit 模板导出、meshopt/input-clean 脚本参数兼容性、INP 重新导入后的组件/单元映射、Tet4/Tet10 质量、SimLab 进程树归属和超时清理。未完成前 `simlab_end_to_end_verified=false`。