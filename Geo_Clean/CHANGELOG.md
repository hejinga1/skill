# 发布记录

## 1.0.4（大型网格 HM 紧凑清单回传修复，未发布）

- `tcl/core.tcl` 新增 `CompactIdsJson`（默认阈值 `4096`），`tcl/cad_io.tcl` 对组件 `entities` 及 `ReferencesJson` 启用紧凑序列化：
  - 小模型（所有 CAD 实体与 ≤4096 单元/节点）保持原有精确 ID 数组，100% 向后兼容；
  - 大型已划网格 HM（如数十万单元/节点）改写为确定性摘要对象（`count`、`min`、`max`、32 位 FNV-1a `checksum`），避免生成数十 MB 单行 JSON 撑爆 stdio MCP 通道，同时保留重载前后严格一致性比对。

## 1.0.3（本机 HyperMesh 自动发现与只读 `runtime-info`，未发布）

- 新增只读软件发现模块 `geom_clean.software_discovery` 与 `geom-clean --runtime-info` 选项：
  - 解析优先级：`HYPERMESH_BATCH_EXE` > `hmbatch_path` > 本机唯一自动发现候选；多版本本机 HyperMesh 明确报错/返回 `needs_configuration`，不猜测版本。
  - 与根目录 `scripts/bootstrap.ps1` 联动支持每人在各自 Windows 电脑上开箱即用运行本地 HyperMesh。

## 1.0.2（本地整改，未发布）

- MCP manifest 与默认配置作为包资源读取；安装后不依赖源码 config 目录。
- 安装版默认使用用户 .geom-clean 数据根；显式配置的相对路径按配置目录解析，保留 GEOM_CLEAN_ROOT/source checkout 入口。
- 打包 SKILL、接入指南与配置示例；新增3项资源/定位回归。真实端到端验收仍未完成。
- 新增 `surfacecreateruled_selfstitch` 补面方法：在两长边界间生成精确直纹面并用 `*selfstitchcombine` 缝合；旧 `surfacesplineonlinesloop_67` 保留为后备，`stitch_tolerance` 可配置。
- 成体参数由非法 `-1` 改为文档值；Runner 缺陷签名改为实体/边界标识，修复无关删除导致既有缺口被误判为新增缺陷，以及删除失败后同组件补面被永久阻挡的问题。
- 本机 `config.local.yaml` 增加 `*PLASTIC*` solid 用途与直纹面策略；真实文件端到端验证：PLASTIC 两个曲边缺口补面、两条残留窄条删除后自由边归零。METAL 的 2 个无效实体与封闭壳无法成体仍未处理。
- 输出位置不再创建时间戳任务目录；早期 `<stem>_MMDD_HHMM>` 方案已由直接单文件输出替代。
- 任务结束只保留最终 `<stem>.hm`：审计 `audit/operations.jsonl`、输入快照、`organized/delete/patch/solids` 阶段 HM、日志和临时请求全部删除；删除失败如实返回。
- 新增 `merge_requires_assembly`（默认 true）；设为 false 时组件只按名称归并、忽略 Assembly 归属差异，合并后仍校验实体计数与原生引用。本机 `config.local.yaml` 已设为 false。
- 调整 Runner 顺序为“几何修复 → 修复后成体 → 组件分类合并/删除空组件 → 合并后扫描 → 最终重载复检”；`organize_components` 新增 `deleted_empty_component_ids`。
- 显式 solid 用途（`solid_component_patterns`）在合并前即可判定并删除无可归属的独立残留面；推断用途仍要求组件已有闭合体。
- 成体调整到组件合并/空组件清理之前执行，实体创建参数恢复项目标准 `*solids_create_from_surfaces 1 4 -1 2`；合并后只做扫描和最终验收，不再次自动成体。
- 实体闭合校验改为“实体的所有面可被一个或多个原生闭合面组覆盖”，修复含内面的有效实体（METAL 实体 1/3）被误判为 `invalid_solid` 的问题。
- 成体改为按独立闭合面组评估：某一组件存在其它必需缺陷时，不再整体跳过所有成体；每组仍由原生 `create_solids` 校验闭合/体积/归属，Runner 只拒绝新增缺陷或候选数未下降的结果。
- 新增 `native_retries`（默认 2）：hmbatch 在运行 TCL 前异常退出（日志只有 banner、无非零结构化结果）时自动重试；已进入 TCL 或超时/取消不重试。MCP 调用超时预算同步计入重试。
- 新增 `--in-place-hm`：明确要求时仅对传入 `.hm` 启用；仍在临时工作副本上完成全部修复与重载验收，通过后原子替换原文件。失败、取消或提交前清理失败均保持原文件字节不变，并返回修改前后 SHA-256；`.stp/.step` 始终另存 HM。
- 原地提交在暂存、清理和原子替换前再次检查取消，避免提交临界区收到取消后仍覆盖原 HM。
- MCP 输出路径默认必须不存在，拒绝覆盖历史 HM；符号链接输出统一拒绝。
- STEP 元数据扫描改为内存映射分块匹配，避免大型 STEP 文件一次性载入内存。
- 原生启动重试改为分块扫描完整日志中的 bootstrap 标记，避免长日志尾部截断导致已运行 Tcl 的崩溃被误判为启动失败。
- 明确 SKILL 职责边界：只负责几何清理/修复/整理/归类及验收；不负责网格生产、求解、HPC、后处理或软件许可证管理等其它任务。临时网格仅可用于实体/面封闭性检查，不得进入最终交付 HM。
- MCP 工具注册显式发布绑定方法的 `__signature__`，避免 FastMCP 1.30 等版本将实例 `self` 暴露为必填参数；新增三个服务全部工具的真实 Schema 回归测试。
- 默认输出改为在输入目录直接保存单个 HM，不再创建时间戳任务文件夹；`.stp/.step` 输出 `<stem>.hm`，`.hm` 输出 `<stem>-01.hm` 并递增，`--output-dir` 必须已存在且直接接收文件。临时工作目录移到 runtime/系统临时目录并彻底清理，原地模式语义保持不变。
- 默认启用首条 `prefix` 组件族归并规则：按 `base` 捕获值优先归并 body/copy/数字后缀组件，目标名保留尾部下划线；默认支持 PANDORA MET/PLA 族前缀。
- 默认启用第二条 `alpha_suffix` 字母基名规则：组件名字母基名相同、仅末尾数字段或数字分隔符不同时归为同一类；大小写和基名内部字母差异仍保持分类。
- SKILL 明确可修复破面/缺口/游离面自动处理并复检，不询问是否修复；证据不足、用途不明或无法可靠修复时才停止并报告。

## 1.0.1

- 仓库重组为独立多 Agent 接入形态：新增 `docs/INTEGRATION.md` 接入指南（Runner CLI / 三个 MCP 服务 / 调用者身份与工作区契约）。
- Hermes 技能与本地调用入口移至 `integrations/hermes/`（可选集成示例），核心无 harness 依赖不变。
- 新增 MIT `LICENSE` 与 GitLab CI（83 项离线回归 + MCP 握手冒烟 + wheel 构建）。

## 1.0.0 — 正式版

- 标准 `skill/SKILL.md` 正式入口，技能名称 `geom-clean`，平台Windows、后端HyperMesh 2020。
- 独立执行包、三个stdio MCP和完整/分类专用Runner；版本通过 `--version` 和 `skill_version` 返回。
- STEP TreeOfComponents完整参数导入、Assembly层级/隔离核对和组件名称归并。
- 已判定删面、独立缺口补面、封闭面组成体、检查点恢复和固定HM路径重载验收。
- 源文件哈希保护、用户确认输出目录、取消/失败收尾和过程文件清理。
- Hermes本地会话调用入口；统一活动技能并归档旧导出版。

正式版验收范围由 `validation_scope` 定义。分类模式的几何有效性为 `not_checked`；具体能力边界见SKILL和README。
