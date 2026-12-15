# 发布记录

## 0.3.3（本地INP验收/配置整改，未发布）

- 新增只读INP工况参数校验并纳入execute_case导出接受：内容错误、缺输出、错误方向/载荷/时间/采样等不能因文件非空而passed。
- 新增mass_scaling_frequency正整数默认1并传入私有Tcl参数；mass_scale是DT时间增量，不是质量倍率。
- 17项新增合成INP回归及原测试共111项通过，不打包真实模型；未启动原生软件或计算。
- 验收scope=case_parameters_only、solver_ready=false；不改变原建模/材料数学算法，不宣称完整语法/求解或实机验收。旧计划需重新准备检查。

## 0.3.2（本地打包整改，未发布）

- 将 SKILL、接入指南、配置示例和审查说明显式纳入 wheel 数据文件。
- 不改变阶段确认、模型参数、Tcl/材料卡或 INP 导出算法；真实端到端验收仍未完成。

## 0.3.1

- 修复重算计划摘要后参数覆盖原生模型路径/动作的缺陷；调用前校验完整计划、参数与选择，受控字段不被展开参数覆盖。
- STEP 分类拒绝目标组件与未选/另一角色组件碰撞；移动异常直接失败，核验合并后的实体 ID/数量，独立重读匹配后才进入 ready_to_confirm。
- 空模板、目录模板、空文件和无效超时在启动前拒绝。
- 所有原生通信异常（包括 Ctrl+C）统一清理并等待退出；清理未确认保留脚本，回执标明 cleanup_required。
- 持久诊断保存请求/响应/native.log/stdout.log/outcome.json，配置 diagnostics_dir；不记录完整环境或凭据配置。
- 27 项 review 回归加入现有测试；旧伪后端升级为实体数量/ID 验收协议。真实 HM/STEP 端到端仍未验收。
- 外部自定义脚本包及旧 STEP 检查计划须升级协议并重新检查，不提供跳过验收的兼容回退。

## 0.3.0

- 脚本/材料资源包收编入库：原外部布局 `skills/current_scripts/3Bar`（9 个 Tcl + `Mat/MaterialMapping.csv` + 172 份 Explicit 材料卡）随仓库分发为 `src/threebar/assets/3Bar/`；`bundle_path()` 新增 `THREEBAR_BUNDLE` 环境变量优先，配置 `scripts_dir` 仍可指向外部资源包。执行器依旧只复制使用、不修改原包。
- 仓库重组为独立多 Agent 接入形态：新增 `docs/INTEGRATION.md` 接入指南（CLI 四阶段、MCP 7 工具、配置与资源包约定）、MIT `LICENSE`、`.gitlab-ci.yml`（67 项离线回归 + wheel 构建核验）与 `.gitignore`。
- Hermes 原生插件继续位于 `integrations/hermes-plugin/`（可选集成，未安装/未启用），核心无 harness 依赖不变。

## 0.2.0

- 阶段化受控流程：`prepare_case` → `inspect_case` → `classify_step`（仅 STEP）→ `execute_case(confirmed=true)`。
- 输入副本隔离执行、源文件 SHA-256 保护、七项原生检查、FRONT/BACK INP 导出判据。
- CLI 与 stdio MCP 双入口；`build_case` 明确标注为整段写入操作，不可用于跳过阶段。
