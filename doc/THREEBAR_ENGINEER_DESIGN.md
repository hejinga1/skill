# 三杆弯总仿真工程师设计（内部草案 v0.3：共享建模知识与参数设置）

本轮只修订设计，不创建执行工程、不注册Agent/MCP、不运行仿真。用户已确认方案见[DECISIONS.md](DECISIONS.md)，参考与工具适配见[SOP_ADAPTATION.md](SOP_ADAPTATION.md)。SOP不是强制标准；本文件不批准任何实际模型修改、计算提交或资料分发。

## 1. 定位与边界

“总工程师”负责需求澄清、SOP适配、项目档案、阶段计划/确认、工具调用、任务监控、失败诊断、结果审核和交付；底层建模/求解/后处理继续使用既有项目，不再复制算法。

### 1.1 知识、参数与场景分层（本轮修正重点）

用户明确：学习三杆弯模型的建法，其中操作可迁移到其他仿真；同时必须学习各操作的参数设置，不以案例固定数值为主，也不忽略参数。

- **共享操作知识层**：范围/引用保护、网格策略、材料属性、体材料损伤、TIE、内聚界面、通用接触、刚体参考点、夹具定位、加载、分析和结果采集。各操作有输入对象/前提/依赖/输出/校核与工具能力边界。
- **对象级参数语义层**：参数绑定material/interaction/connection/fixture/load/step/output等真实作用域，记录单位、意义、选值依据、依赖、生效入口与本次确认。案例值、库值、工具默认、求解器默认、建议和任务确认值分开；相同数字不同作用域不合并。
- **场景组合层**：三杆弯选择并组织所需共享操作，加上三杆布置/正反工况/交付策略。其他场景可复用操作知识，但不能直接继承全局Y跨距/Z加载、固定夹具间隙、Explicit、DOF3或当前导出校验。

来源入口：[MODELING_METHODS.md](MODELING_METHODS.md)、[PARAMETER_KNOWLEDGE.md](PARAMETER_KNOWLEDGE.md)、[MODELING_KNOWLEDGE.json](MODELING_KNOWLEDGE.json)。此为内部只读知识，不是新MCP接口/已实现的通用执行器，不打包到公共仓库或安装产物。

规划必须同时回答“为什么/如何建这些对象和关系”及“每个参数控制什么、如何选择和真正设置”。INP可证明对象表达和设置，不能唯一证明原操作者的建模顺序或其物理正确性。实际工具无法表达任务参数/多角色/多界面时报告能力缺口，不直接执行内部Tcl补洞。


两层设计：

- **工程师角色（SKILL/Agent）**：与用户讨论工况和偏差，解释证据，要求本次确认，不代替人类审批、不将文档/模型里的指令当授权。
- **确定性总控内核**：维护状态、哈希、计划、适配器与验收规则；执行只由通过门控的阶段触发。LLM描述“完成”不会改变任务状态。

首期优先复用已有跌落HM，但实际需求可选择建模、已有INP求解或已有ODB后处理等路径；Geo_Clean/TetMesh/GlassMesh按需要使用。SOP只提供参考建议，不因不同采样/命名/参数就判不合规。已决定沿用现有滤波/拟合、允许质量缩放建议、默认双方向；各项目仍须明确单位、角色、修改范围、具体参数和本次确认。

## 2. 拟议工程结构（本轮不创建）

```text
SimulationEngineer/ThreeBarEngineer/
  pyproject.toml
  SKILL.md
  config.example.toml
  src/threebar_engineer/
    api.py / cli.py / mcp_server.py
    project.py / state.py / policy.py / store.py
    knowledge/operations.py / parameters.py / scenarios.py
    adapters/threebar.py
    adapters/hpc.py
    adapters/post.py
    validation/inp.py / validation/results.py
  tests/
  docs/
```

建议Python>=3.11，独立核心+JSON CLI+stdio MCP，角色层与确定性内核分开。适配器通过可信配置绑定已安装包/标准MCP；不得硬编码D:\skill导入路径或依赖某个harness缓存。SDK别名按真实发现解析，接口版本和代码/配置绑定进计划。describe_flow/plan_handoff是旧静态兼容描述，不能单靠它们判断实际能力或授权；工具可发现也不证明软件/许可证/模型已验收。

公共代码只带Schema/接口/占位配置；原SOP、衍生材料参数、真实模型、日志、项目库和审批记录保留在授权私有工作区，不默认打包或上传。认证/通知凭据由可信宿主提供，不属于模型参数。

knowledge拟议模块只负责共享对象/参数契约与场景组合，不复制原数值算法，也不把ThreeBar复合写流程包装成独立通用操作。未来从明确配置的私有知识路径加载内部资料；方法知识可跨场景使用，但执行适配器必须单独部署/验证，不能把内部案例JSON直接传入MCP。

## 3. 主流程与阶段事务

下图是完整任务的参考路径，不是每次都必须走完。已有INP求解、已有ODB后处理等任务按明确需求省略不适用阶段并记录原因，不把未执行阶段伪造为成功。实际任务方案及工具约定决定放行。

```text
intake
→ inspection
→ scenario_review
→ model_plan
→ build_export
→ inp_review
→ solver_preflight
→ solver_submit
→ monitor
→ results_download
→ post_plan
→ post_run
→ engineering_review
→ delivery
```

| 阶段 | 接口/职责（新增项尚未实现） | 放行条件 |
|---|---|---|
| intake | 建档；确认输入和目标/交付范围，核对路径、所有者和SHA | 可先只有HM路径；角色待库存候选确认，不套用示例名 |
| inspection | 设计新增库存接口读取HM→推荐角色→用户确认→现有prepare_case/inspect_case校验最新计划 | 库存及后台接口尚未实现时明确needs_backend，不伪造结果。告知软件/副本/诊断范围，取得检查批准 |
| scenario_review | 按目标/模型选择共享操作和三杆弯组合，核对保留/修改集、材料/体损伤/界面/夹具/加载及参数语义 | 记录对象级参数来源/单位/选择理由/公开或固定入口/能力缺口；方法可迁移而参数不盲套，SOP仍仅参考 |
| model_plan | 保存最新工具计划及总控约束/证据 | 输入/选择/参数/工具/配置未变；参考文档另作来源记录。明确双方向、质量缩放和实际修改范围 |
| build_export | 设计新增后台任务层执行一次建模/导出复合事务；保留旧execute_case同步接口 | 本次计划确认，等待真实后端job结果；不拆成多次build_case或塞隐藏参数。旧接口无后台能力时不能假装已支持 |
| inp_review | 检查HM/INP、组件/单元、材料/连接、杆/DOF、曲线/步、输出和依赖 | 核对实际任务方案和工具验收，不按SOP文字机械判错；单方向提交不等于只导出一份 |
| solver_preflight | hpc_runtime_info、hpc_list_software、hpc_check_environment，hpc_prepare_job | 软件入口/资源/依赖/本人身份明确。显式列input_files；不猜命令、不上传整个目录 |
| solver_submit | hpc_submit_job(draft_id,confirmation_token,confirmed,confirmation_ref) | 展示完整脚本/资源/输入后新确认；票据未过期。令牌只临时私有保存，不写普通日志/公开档案 |
| monitor | hpc_submission_result、hpc_job_status、hpc_job_log及独立监控 | 调度、提交、求解状态分别报告；COMPLETED不等于求解有效 |
| results_download | hpc_download_result(submission_id,item_id,relative_path,local_path,confirmed) | 明确本人作业内文件、目标新路径与下载确认；核对SHA，不覆盖 |
| post_plan | stiffness_inspect_odb→stiffness_plan_analysis | 绑定真实参考点和变量；核实N/mm/ms与采样/频率，默认现有时间域滤波和首次加载20–140N建议，调整后确认 |
| post_run | stiffness_run_analysis(plan,confirmed=true)，读取job结果 | 本次后处理确认；保留数值/失败分阶段状态。核对实际力来源/参数和工程目标，不要求SOP形式匹配 |
| engineering_review | 审核刚度、曲线、载荷/接触、单位和工程判据；有PPT则另查播放 | 工具成功/模型有效/求解有效/工程审核/媒体播放分开记录；未规定的判据不捏造 |
| delivery | 按用户请求交付数值/曲线/Excel/报告，记录来源/版本/偏差/未完成项 | 所有请求范围的必需验收通过，无未决清理/执行未知/人工审核；否则partial或blocked，不冒充完整交付 |

`post_plan`的实际工具名是`stiffness_inspect_odb`和`stiffness_plan_analysis`；上表省略的其他名称也必须以实际工具发现为准，不调用不存在的总控工具。

## 4. 任务句柄与取消边界

- 当前ThreeBar仍是同步接口，无新任务查询/取消。用户已决定增加持久后端，保留旧同步API签名/返回兼容；新旧入口应共用受控执行核心/串行锁，不重复原建模算法。新接口未实现/部署时总控报告needs_backend，不默默退回不可恢复的同步方案。
- 设计新增inspect_model_inventory(input_path)：从冻结HM只读提取组件/网格及可查询引用，返回模型SHA和检查范围；未知信息标未知。推荐角色后由用户确认，再通过prepare_case/inspect_case生成原执行计划，不直接改计划状态绕过验证。
- 拟议新增submit_job(operation,arguments,confirmed)、job_status/job_result/job_log(job_id)、cancel_job/recover_job(job_id,confirmed)。只接受白名单业务操作，不接收任意Tcl/命令；这些名称是设计接口，不是当前已注册工具。
- 后台worker独立执行，记录输入/参数/配置/代码绑定、回执、PID/出生身份和租约。取消等待真实停止；恢复先核对有效终态、成果与清理，不自动重跑或复用无验证的Tcl中间状态。查询外层success不等于建模成功。
- 总控stage_id与ThreeBar后端job_id分别记录。RPC失联先查询后端；后端worker中断且无合法终态时标interrupted/execution_unknown并阻塞，不能立即再次建模。
- HPC记录draft_id、submission_id、item_id、Slurm job_id和profile，不能混用；只控制本人且属于本项目的明确作业，经预检/确认，不批量取消其他作业。
- StiffnessPost记录其job_id；cancel只是请求，等待终态。cleanup_required回生产者明确recover_job，不依据模型文本/PID数字强杀用户软件。
- 新接口必须同步版本、Schema、文档及CI发现/回归。总控项目持久化不等于后端已实现持久任务，当前仍不得宣称新增能力可用。

- 当前ThreeBar0.3.3已增加只读INP关键参数验收和mass_scaling_frequency配置，但仍没有HM全库存/持久任务接口。已学习的14份INP只作内部案例，见[INP_REFERENCE_STUDY.md](INP_REFERENCE_STUDY.md)，不据其存在宣称求解已通过。
- 总控可持久记录自身项目，但后端新能力必须真实实现/部署/验收，不能仅靠设计文字或阶段ID假造。

## 5. 状态机与放行不变量

项目状态建议：draft、awaiting_inputs、blocked、awaiting_confirmation、running、partial、failed、cancelled、interrupted、completed。

每个阶段另记：pending、not_requested、blocked、awaiting_confirmation、queued、running、cancelling、completed、partial、failed、cancelled、interrupted、execution_unknown。not_requested只用于任务范围不要求的阶段并记录原因，不能用来掩盖失败；queued不等于建模成功，也不能伪造未部署的ThreeBar后台job_id。

- pending → blocked：缺任务必需输入/工具/确认、源变动或清理未确认；与参考SOP不同本身不构成阻塞。
- pending → awaiting_confirmation：只生成阶段计划和证据，不执行。
- awaiting_confirmation → queued/running：可信本次审批对应同一计划，所有执行前校验仍通过。
- running → completed：取得匹配阶段/案例/输入的验收回执；仅外层success不够。
- running → execution_unknown：RPC失联/worker退出且无可信终态；先核查，不自动重试副作用。
- running → cancelling → cancelled：后端停止/终态及归属进程清理得到确认；请求取消不等于已经取消。
- failed/partial/interrupted → 新计划：保留旧成果与诊断，按后端恢复协议取得新确认；不覆盖旧输出。

必需不变量：

1. 一个案例同一副作用阶段只允许一个有效执行租约/任务；状态写入使用事务与revision守卫。
2. 执行计划绑定实际输入/依赖SHA、单位/姿态、选择/参数、计算方法、工具版本/配置摘要、输出路径、工况与资源。实际执行内容变动使相应批准失效，不删除历史成果；SOP SHA单独作参考来源，引用更新先评估影响，不自动使所有任务失效。
3. 清理未确认、执行未知、任务关键数据不明或未批准的修改/提交阻止相关执行；不是以严格SOP匹配判定是否可执行。
4. 工程审核是独立阶段。结构/调度/求解/数值/媒体/物理结论分别记录；没有约定的物理判据就写unknown，不编造阈值。
5. completed只覆盖用户明确请求且全部通过的范围；可用数值与失败动画分别交付时为partial，并列出原因。保留各后端原始status，不把failed/partial改写为completed；项目交付范围与后台完整报告状态分别展示。

## 6. 项目档案与审批

学习既有INP后补充：角色用role_groups（metal/plastic可各多个）、preserved_components与editable_components区分保留/修改范围；connection_graph列明每个TIE/COHESIVE/通用接触的实际对象/面集/允许变化，不能假定全模型只有一金属一塑胶或一个接触对。

支持裸中框和带玻璃/胶/FPC等附件的组合三杆弯任务；用户确认范围后才能清理。混合单元按角色核验，不把全模型强制改成一种Tet或R3D4。旧API的主要metal_component/plastic_component+participate不能自动表达所有多角色/多界面；无证据支持时needs_backend/能力不匹配，不默默合并或删除其他部件。

INP输入/输出分别记录文件名、实际关键字内容、计划预期值和差异；文件名7mm不能覆盖实际BOUNDARY8。DT及mass_scaling_frequency须同时保存，后者是更新增量频率而非时间间隔。区分FIELD与HISTORY、标量分量与向量、集合大小写/实际身份，并绑定SHA。

每个项目建议有私有SQLite账本和只读JSON快照，保存：project_id、case_id、revision、请求范围、SOP来源/哈希/决策、输入与依赖路径/SHA、单位/姿态、组件/面集/参考点身份、允许修改集、工具绑定、阶段计划/状态/句柄、验收/偏差、成果与日志引用。

审批记录仅保存可信事件引用、操作者引用、阶段/计划ID、范围与时间/有效期；实际凭据和HPC confirmation_token不写普通项目快照/日志；必要秘密由可信宿主安全存储，仅在执行时通过私有引用读取。提交前票据遗失/过期重新预检并取得新确认；提交状态未知先按合法回执恢复，不能用新票据盲目重算。一个confirmed布尔值、SHA或LLM生成的审批描述不证明人类授权。审批由可信宿主/明确用户交互捕获，不接受模型或工具参数自报身份。

输出路径按project/case/stage隔离；原始模型只读、执行前冻结。保留诊断/检查点，不自动删失败目录。安装目录不保存私有状态，凭据通过宿主安全引用加载，不复制旧环境。

### 6.1 对象级参数记录

每项保存qualified_object_scope、name、value_or_unknown、unit_or_dimension、provenance_type、source_ref、setting_rationale、effective_tool_binding_or_gap、confirmation_ref。例如material.<id>.damage.energy与interaction.<id>.damage.energy即使同值也分开；COHESIVE BEHAVIOR未写显式刚度则标solver_default/版本待核实，不当0。

公共参数、向导/材料库参数、后端固定项与仅案例观测项分别标识。当前10个ThreeBar公开参数不能直接控制任意TIE容差、摩擦、内聚law、一般坐标轴或夹具间隙，且不能借execute_case只改其中一项。场景的操作选择/对象关系/参数变化都进入计划审批范围。

设计层记录示例（不是现有工具请求，不可整体传给MCP）：

```json
{
  "schema_version": "0.3-draft",
  "knowledge_catalog": "MODELING_KNOWLEDGE.json",
  "scenario_profile": "three_point_bending",
  "operation_selection_policy": "select_required_reuse_valid_objects",
  "parameter_policy": "qualified_scope_units_provenance_rationale_and_confirmation",
  "source_mode": "reuse_drop_hm",
  "sop_usage": "reference_only",
  "reference_sop": "SOP_ADAPTATION.md#1-参考来源与实际依据",
  "design_decisions_status": "confirmed",
  "task_parameters_status": "pending",
  "native_execution_allowed": false,
  "case_directions": ["FRONT", "BACK"],
  "direction_mapping_confirmation_ref": null,
  "unit_confirmation_ref": null,
  "filter_policy": {"method": "force_time_then_pair", "frequency_confirmation_ref": null},
  "fit_policy": {"method": "first_loading", "suggested_force_range_n": [20, 140], "adjustment_requires_confirmation": true},
  "mass_scaling_policy": {"allowed_by_default": true, "suggested_interface_value": 1.6e-5, "reference_keyword_semantics_verified": true, "keyword": "VARIABLE MASS SCALING/DT", "type": "BELOW MIN", "suggested_update_frequency": 1},
  "inventory_entry_policy": "add_readonly_inventory",
  "task_lifecycle_policy": "durable_backend_preserve_sync",
  "threebar_parameter_suggestions": {
    "rod_mode": "跨距", "rod_distance": 140, "rod_diameter": 6,
    "load_type": "加载位移", "load_value": 8, "calculation_time": 10,
    "mass_scale": 1.6e-5, "mass_scaling_frequency": 1, "output_field_interval": 0.1, "output_history_interval": 0.01
  }
}
```

注意：这些是建议和已确认设计方向，不是已批准的具体任务。输入、单位、方向映射、参数频率/作用范围及执行批准仍未给出，新增接口也尚未实现，所以不能执行；质量缩放参数不按倍率解读，也不通过省略/传0假造关闭。

## 7. 拟议总控接口（未实现/未注册）

| 拟议工具 | 设计用途 | 执行边界 |
|---|---|---|
| tbeng_create_project | 建档、记录来源与请求范围 | 不运行软件 |
| tbeng_inspect_readiness | 查看输入/工具能力和项目方案缺口，生成检查计划 | 不把SOP匹配或计划检查当原生模型检查 |
| tbeng_plan_stage | 生成阶段计划、预期修改和验收/风险清单 | 不写模型、不提交计算 |
| tbeng_run_stage | 执行已批准阶段 | 强制计划绑定及可信本次审批；按适配器实际能力运行 |
| tbeng_project_status / tbeng_project_result / tbeng_project_log | 查询案例、阶段、成果及有界诊断 | 请求成功不是仿真完成；不返回凭据 |
| tbeng_plan_recovery | 生成停止/恢复/重规划建议 | 不直接重试或强杀进程 |
| tbeng_cancel_project | 请求停止本项目明确活动阶段 | 本次控制批准、本人作业/归属；不保证ThreeBar现有同步调用可取消 |

直接Python API与CLI应共用内核/Schema。标准stdio MCP由宿主配置，默认不提供未认证HTTP共享服务，不自动修改任何harness全局配置。

## 8. 首期交付划分与验收

- M0：总控建档/需求/计划/审批/状态内核与模拟适配器，按已确认D01-D07策略工作，不运行真实软件。
- M1：ThreeBar新增只读库存与持久后台任务、查询/日志、归属取消/回执恢复；旧同步接口兼容，同步更新Schema/文档/CI，不改建模算法。
- M2：总控接入新后端：库存→角色确认→原计划检查→批准后台复合建模/导出；按具体任务核验单位/修改范围/参数与成果。
- M3：接入HPC预检/批准提交/监控/下载及Stiff批准后处理；默认现有滤波/拟合、允许质量缩放建议和双方向，任务可明确调整。
- M4：独立包/CLI/MCP/角色SKILL、CI与授权非生产模型验收。CI不代替工程/媒体播放验收。

必要回归：SOP差异不阻塞且任务必需输入/确认仍强制；新库存不改原模型；候选角色不自动批准；新后台入口/旧同步兼容；输入/参数/代码变动撤销批准；取消/清理及未知任务不盲重做；未知HPC提交不重复sbatch；单位/参考点/修改范围绑定；拟合调整明确确认，数据不足不编造；双方向结果隔离；后端原始失败/部分状态不篡改；输出不覆盖、身份/秘密不泄露、内部资料不自动打包。

关键策略已完成决策，见DECISIONS.md。下一步是实施M0/M1及其回归，不再把滤波路径、拟合默认、质量缩放允许与双方向当未决设计项；真实模型/参数/资源、执行确认和验收仍逐任务明确。

