# 接入指南（INTEGRATION）

threebar-assistant 是一个**独立项目**：在装有 HyperMesh 2020/hmbatch + SimLab 许可证的 Windows 执行机上，
按受控阶段完成 STEP/HM → 三杆弯 HM 副本 → Abaqus Explicit FRONT/BACK INP 的建模与导出。
核心零第三方依赖，通过 CLI 或 stdio MCP 接入，可被任意 Agent 或项目调用。

```powershell
# 从 GitLab 安装
pip install "git+https://gitlab.com/<group>/threebar-assistant.git"

# 或克隆后本地安装（含测试依赖）
git clone https://gitlab.com/<group>/threebar-assistant.git
cd threebar-assistant
pip install ".[test,mcp]"
```

前置条件：Windows x64、Python ≥ 3.11、HyperMesh 2020/hmbatch 与许可证、SimLab、Abaqus Explicit 导出模板。

## 配置（执行机私有，勿提交）

从 `config/config.example.toml` 复制为 `config/local.toml`（或用 `THREEBAR_CONFIG` 指向该文件）：

```toml
hmbatch_path   = "C:/path/to/hmbatch.exe"
simlab_path    = "C:/path/to/SimLab.bat"
template_path  = "C:/path/to/abaqus/explicit"
# scripts_dir  = "..."   # 可选；默认使用包内 src/threebar/assets/3Bar
# diagnostics_dir = "C:/private/threebar-diagnostics"  # 持久私有诊断；默认系统临时根/threebar-diagnostics

[timeouts]
inspect = 1800
import_step = 3600
build_case = 14400
export_inp = 7200
```

**脚本/材料资源包已随仓库分发**（`src/threebar/assets/3Bar/`：9 个 Tcl 脚本 + `Mat/MaterialMapping.csv` + 172 份 Explicit 材料卡），
无需外部 `current_scripts` 目录。需要替换资源包时：`THREEBAR_BUNDLE` 环境变量或配置 `scripts_dir` 指向新位置。
执行器只把资源**复制进一次性工作区**使用，绝不修改原包；机器专属 `hypermesh.ini` 也只在该工作区生成。

## 方式一：CLI（四阶段受控流程）

```powershell
python -m threebar.cli check-dependencies                                    # 资源包/依赖自检
python -m threebar.cli prepare-case --input <hm/step/stp> --metal-component <名> --plastic-component <名> --output-dir <目录>
python -m threebar.cli inspect-case --plan plan.json                         # hmbatch 真实列组件
python -m threebar.cli classify-step --plan inspected.json --metal-components '["..."]' --plastic-components '["..."]' --confirmed
python -m threebar.cli execute-case --plan inspected-or-classified.json --confirmed
```

契约要点：

- 每步打印**结构化 JSON**；错误以非零退出码返回
- **阶段不可合并**：`prepare_case` 不运行 HyperMesh；`inspect_case` 才真实列组件（STEP 会导入为 `unmerged.hm` 不合并）；
  `classify_step` 仅 STEP 且必须对**明确选择的组件**取得本次确认；`execute_case` 必须对检查后的**具体计划**取得新的明确确认
- 候选名（`metal_candidates` 等）只是提示，**不是授权**；不存在/重复/交叉/空选择一律拒绝
- `execute_case` 流程：网格 → 材料/属性 → Tie/COHESIVE/接触 → 三杆/支撑/载荷 → FRONT/BACK 工况 → 七项检查 → 保存 HM；
  检查通过且无未删组件才重新打开副本导出两个 INP；返回 `status=passed` 前再次验证源文件未变、HM 与两个 INP 非空且属于本次输出目录
- **不提交 Abaqus 或 Slurm 作业**；失败保留本次私有输出供排查，不自动重试

## 方式二：MCP stdio（7 个工具）

```powershell
python -m threebar.mcp_server
```

| 工具 | 用途 |
|---|---|
| `describe_flow` | 流程与边界说明（显式声明不执行） |
| `check_dependencies` | 资源包/依赖自检（含 SHA-256） |
| `prepare_case` / `inspect_case` / `classify_step` / `execute_case` | 对应 CLI 四阶段 |
| `plan_handoff` | 旧静态兼容（只算指纹），勿与真正的 native `inspect_case` 混为一谈 |

MCP 服务需由目标 Agent 在执行机安装并登记；不同 OS 的客户端可远程连接，但所有输入/输出路径都属于 **Windows 执行机**。
可选 Hermes 原生插件在 `integrations/hermes-plugin/`（未安装/未启用）；MCP 与原生插件**择一接入**，避免工具重复。

## 边界与验收声明

- 物理模型的正确性和质量**仍需 HyperMesh/求解工程验证**；文件非空不等于可求解
- 旧 `build_case` 是整段写入操作，不可作为“只建工况”调用
- 离线单元与伪 hmbatch 协议测试已覆盖阶段顺序、复制隔离、确认、输入变化、七项检查和 FRONT/BACK 判据；
  **尚未用真实 HM/STEP、许可证和 hmbatch 跑通端到端流程**——计划回执只表明软件链路代码已准备
- 材料映射、材料卡、网格与 Tie 脚本仅是资源；用途由原生模型检查确认

## 0.3.1 校验与诊断契约

- 计划摘要不是签名。inspect/classify/execute 都再次校验完整字段、参数白名单、选择与路径；不能通过重算摘要注入原生 hm_path/copy_path/action/update_only。
- STEP 选择须有实际正实体数；目标组件若已存在，只能属于同一角色的显式选择，否则拒绝碰撞。原生合并回执必须 merge_verified=1，并提供 metal_solid_ids/plastic_solid_ids 和实体数；独立 inspect 读取的 solid_ids 与数量必须完全一致。
- 外部替换脚本包需要更新上述协议。旧计划缺少数量/ID/验收信息时重新准备和检查，不通过缺省字段放行。
- hmbatch/SimLab/模板必须是非空文件；模板不能是空字符串或目录。timeouts 只支持已知动作的正整数，启动前检查。
- 任何原生通信异常都会清理本次拥有的进程并等待退出；清理未确认则保留资源并报告 cleanup_required，不自动重试。实际 hmbatch/SimLab 进程树行为仍需目标机验收。
- diagnostics_dir 持久存放 request.txt、response.txt、native.log、stdout.log、outcome.json。相对诊断路径按配置文件目录解析；不得放在源资源包内。正常/错误返回都有诊断路径；异常文字也携带路径。inspection 中保存检查日志路径，执行 details 保存 build/export 日志路径。
- 不自动删除诊断；正常结束只清理临时脚本副本，清理失败则保留整个工作区。日志可能含模型路径/参数，运行方负责访问权限、空间和保留期限，不上传到仓库。prepare 不创建这些目录。

## 0.3.3 INP参数验收

执行成功还需核对实际INP内容与确认计划，而不只看文件名/非空：平铺单Explicit步/NLGEOM、时长、SMOOTH STEP、独立杆参考集合、支撑/加载DOF和载荷大小/符号、DT/TYPE/FREQUENCY、U/S/LE/PEEQ及加载参考点历史输出/间隔。

新增parameters.mass_scaling_frequency为正整数，默认1；mass_scale继续映射VARIABLE MASS SCALING的DT目标时间增量（按模型时间单位），不是质量倍率。FREQUENCY表示更新增量频率。旧计划缺新参数需重新准备/检查确认。

验收结果inp_validation.scope=case_parameters_only、solver_ready=false；不是完整INP语法、材料/网格/接触/物理求解证明。PART/INSTANCE作用域或INCLUDE依赖等当前无法完整验证的结构明确拒绝自动参数验收，需专项检查，不伪造通过。不引入真实模型到CI夹具；参考INP只在私有目录学习。

## 测试

```powershell
python -m pytest -q          # 本轮111项，不启动HyperMesh、不联网；17项新增INP参数回归使用小型合成夹具
```
