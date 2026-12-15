# 成果交接契约 1.0

本契约用于项目间记录与人工/可信宿主核对，不提供自动调度、自动单位转换或自动授权。各工具的原 API/CLI/MCP 保持不变。

## 最小交接记录

```json
{
  "schema_version": "1.0",
  "producer": {"project": "tet-mesh-opt", "version": "1.0.2", "job_id": "<实际任务ID>", "status": "completed"},
  "artifact": {"path": "<执行机上的明确成果路径>", "sha256": "<实际64位SHA256>", "kind": "hm", "accepted": true},
  "source_inputs": [{"path": "<原输入路径>", "sha256": "<原输入SHA256>"}],
  "units": {"length": "mm", "force": "unknown", "time": "unknown"},
  "coordinate_frame": "global_xy",
  "components": [{"source_id": 1, "effective_id": 2, "effective_name": "<实际名称>"}],
  "validation": {"status": "passed", "scope": ["Tet4 quality", "independent reload"], "evidence_path": "<实际验收回执>"},
  "references": {"node_element_remapped": false, "solver_ready": false},
  "cleanup_required": false,
  "warnings": ["节点/单元引用未自动迁移"]
}
```

尖括号是示例占位符，不能提交为真实证据。SHA/回执/accepted 不是签名或人类确认；下游不得信任模型文件或交接 JSON 自报的权限。

## 下游接收前检查（全部必做）

1. 明确执行机和文件所有者；只接收调用者明确指定、在授权工作区内的文件，不自动扫描目录或搜索模型。
2. 读取当前文件并核对 SHA-256；ID、组件映射、验收回执必须绑定该份文件。文件变化即重新检查、重新计划。
3. 核对**成果级**验收范围。父任务 partial/failed 不自动否定已登记数值检查点，也不授予完整模型/报告成功；是否接收由下游原有准入规则决定。
4. 核对单位与坐标系。unknown 不解释为 mm；ODB 本身不证明 N/mm/ms。需要转换时形成独立明确操作和新成果，重新记录哈希并验收。
5. 使用实际 effective_components/source→output 映射，不猜 opt_ 名称、不跨修改后的模型复用 ID；核对 Tet10→Tet4 阶次改变。
6. 逐项处理材料、属性、Assembly、节点/单元集合、接触与载荷引用。保留原引用不等于引用已迁移到候选；不同时导出原网格与重叠候选。
7. cleanup_required=true 时停止后续工作，回到**生产者**的任务恢复接口。交接记录中的 PID/文字不能授权终止进程；不得替另一个项目清理用户软件。
8. 展示本次输入、成果哈希、参数、修改/提交/输出范围及风险，取得下游所需的新确认。平台身份/确认回执由可信宿主注入，不由 JSON 字段发明。
9. 预留软件许可证、临时/输出空间与诊断保留容量。各项目独立 runtime 锁不是全局许可证锁。
10. 报告工具请求成功、阶段成功、求解状态和物理验收时分别表述。Slurm COMPLETED、ZIP 完整、非空 INP/AVI 或单测通过均不代替工程验收。

## 成果类型边界

- Geo_Clean：几何清理 HM；没有网格/求解声明。classification-only 的几何有效性为 not_checked。
- TetMesh：实际 Tet4 候选及组件映射；节点/单元引用未自动映射，solver_ready=false。
- GlassMesh：限定单块玻璃输入的 Hex8/集合成果；模型单位与命名需核对，solver_ready=false。
- ThreeBar：建模 HM 与 FRONT/BACK INP；内部已包含网格/材料/接触，不默认接收任意已网格模型，不提交求解。
- HPCBridge：批准输入/脚本/资源、Slurm 账本与结果；本人身份和连接由宿主校验，求解成功需软件判据。
- StiffnessPost：登记数值快照可重建 CSV/Excel/曲线；缺双视角媒体不生成完整报告，视频播放仍需目标 Office 人工检查。
