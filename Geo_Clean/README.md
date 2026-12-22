# Geom-Clean 1.0.3（本地整改版，未发布）

按独立GitLab仓库交付，CI标准构建和隔离安装方案见[docs/GITLAB.md](docs/GITLAB.md)；本机不再要求先生成安装包。

独立的 HyperMesh 几何清理项目：一个 SKILL、三个官方 SDK stdio MCP、共享原生执行器和自动 Runner。
核心无任何 harness 依赖；提供 Runner CLI 与三个 MCP 服务两种接入方式，可被任意 Agent 或项目调用
（从 GitLab 安装即可）。Hermes 技能与本地调用入口作为可选集成示例保留在 `integrations/hermes/`。
用户只提供 `.stp/.step/.hm` 路径；默认在输入文件所在目录直接输出一个 HM，不创建时间戳任务文件夹。临时处理目录位于 runtime/系统临时目录，结束后清理。
只有明确要求原地修改传入的 `.hm` 时才使用 `--in-place-hm`；`.stp/.step` 始终必须另存为 HM。
版本发布说明见 [`CHANGELOG.md`](CHANGELOG.md)。

**接入方先读 [`docs/INTEGRATION.md`](docs/INTEGRATION.md)**：两种调用方式、调用者身份与工作区契约、并发模型与能力边界。

## 安装与运行

当前验证环境：Windows x64、Python 3.12、HyperMesh 2020；Python 最低版本为 3.11，需要可用的 HyperMesh 许可证。
在本项目目录中执行 PowerShell：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install.ps1
```

可指定 Python：在安装命令末尾添加 `-Python "D:\Python312\python.exe"`。
安装器创建独立 `.venv`，安装 `requirements.lock.txt` 中的已验证依赖及项目；临时目录和 pip 配置仅在安装过程中设置。

编辑 `config/config.local.yaml`，配置实际软件位置：

```yaml
hmbatch_path: D:/soft/hypermesh/Altair/2020/hwdesktop/hm/bin/win64/hmbatch.exe
```

运行：

```powershell
.\.venv\Scripts\geom-clean.exe --input "D:\models\housing.stp"
```

机器可读结果：

```powershell
.\.venv\Scripts\python.exe -m geom_clean.runner --input "D:\models\housing.hm" --json
```

`--config <文件>` 使用指定私有配置，相对软件/暂存路径按该配置目录解析（显式GEOM_CLEAN_ROOT优先）。源码默认合并项目config示例与local文件；安装版默认使用用户`.geom-clean/config/config.local.yaml`，包内默认配置与MCP manifest无需源码目录。
仅执行整理分类时添加 `--classify-only`：导入、Assembly核对、名称归并、保存重载和清理，几何有效性状态为 `not_checked`。
默认输出到输入文件所在目录：`.stp/.step` 输出 `<stem>.hm`，`.hm` 输出 `<stem>-01.hm`；目标已存在时自动递增 `-02`、`-03`，不覆盖源文件或历史成果。
需要指定其他位置时，可用 `--output-dir <已存在目录>` 直接指定输出目录；不会创建任务子目录，目录不存在时直接报错。
明确要求修改传入的 HM 时添加 `--in-place-hm`：仅接受 `.hm`，不能与 `--output-dir` 同用；全部修复和重载验收通过后，才原子替换原 HM。暂存、清理和最终替换前都会再次检查取消；失败或取消时原文件字节保持不变，并删除本次生成的全部临时文件。结果记录 `input_sha256_before` / `input_sha256_after`。
`HYPERMESH_BATCH_EXE` 可覆盖软件路径。完整策略和名称正则见默认配置及 [`integrations/hermes/skill/SKILL.md`](integrations/hermes/skill/SKILL.md)。

查看正式版本：`.\.venv\Scripts\geom-clean.exe --version`。

## 集成示例：Hermes（可选）

当前项目位于Hermes技能目录时，正式入口可直接加载：

```powershell
hermes chat -s geom-clean -q "对指定STEP/HM进行整理分类"
```

Hermes的终端需能访问本机模型和HyperMesh。现有配置使用SSH终端时，可使用本次调用的本地入口：

```powershell
& "D:\hermes-desktop\venv\Scripts\python.exe" .\integrations\hermes\run-hermes-local.py --home "D:\hermes-desktop\hermes-home" --input "<STEP/HM路径>" --output-dir "<已存在输出目录>"
```

安装到其他Hermes目录时执行 `python integrations/hermes/install-hermes-skill.py --home <Hermes数据目录>`。安装器在项目已可直接发现时复用正式入口，其他位置则导出技能，并拒绝覆盖已有同名文件。

## 自动流程

以下为默认直接输出模式；`--in-place-hm` 仅在最终验收通过后把工作 HM 原子替换回原输入路径。

1. 在 runtime/系统临时目录创建本次专用工作目录；输出位置不创建时间戳任务文件夹。
2. 冻结并校验输入；STEP使用 `auto_detect` 和 `CreationType=TreeOfComponents` 导入并结束batch后另存到工作目录，HM输入加载副本后另存。建立原组件用途/几何快照。
3. **先修复几何**：原生提取红边，取得线/面/实体所有者和连通关系。用途来自 CAD 定义、原生闭合实体或项目策略，未知用途保留并报告。
4. 已判定游离面/重复面先删除，再读取新保存 HM 获取当前 ID；逐缺口补面、保存和复检。
5. **修复后成体**：对修复后原生封闭且尚未成体的适用面组逐组创建实体（`*solids_create_from_surfaces 1 4 -1 2`）；每组独立评估，其它组件的缺陷不会让整批成体被跳过；独立失败组保留检查点并继续其他组。
6. **再分类合并**：按名称规则生成候选，默认核对 Assembly 层级/完整归属/隔离范围后归并（`merge_requires_assembly: false` 时只按名称）；合并完成后删除空组件。
7. **合并后扫描与最终验收**：对合并后的模型重新扫描，调用 `load_model(..., validate_assemblies=true)` 重新核对装配，并做完整几何复检。
8. 关闭服务和原生进程，把已验收工作 HM 原子发布到直接输出路径；删除本次快照、请求、日志、审计、中间模型和临时工作目录；返回最终状态、HM 路径、处理数量及检查/错误详情。

```text
源目录/
├── housing.stp
└── housing.hm
```

成功返回 `passed`，失败返回 `failed`，取消返回 `cancelled`；`validation_passed` 单独表示最终重载检查结果。CLI 成功退出码为 0，其余为 1。
普通阶段失败后也会尝试重载已有保留模型；任务失败而保留模型复检通过时，`status=failed`、`validation_passed=true` 分别汇报执行与检查结果。
默认直接输出模式下，失败/取消时若已有最后有效保存的 HM，会直接发布为唯一输出文件；尚未生成可保存 HM 时不产生输出。临时工作目录始终清理，不在输出位置遗留任务文件夹。
`--in-place-hm` 模式下，失败、取消或提交前清理失败均不替换原文件；原 HM 保持进入任务前的字节，临时工作目录和生成 HM 全部清理。

## 三个 MCP

| 服务 | 工具 |
|---|---|
| `cad_io` | `import_step`、`load_model`、`organize_components`、`save_model` |
| `geom_check` | `scan_free_edges`、`classify_free_edges`、`locate_gaps`、`scan_geometry` |
| `geom_repair` | `apply_repair_plan`、`create_solids` |

Runner 依据 `config/mcp_servers.json` 启动服务并检查精确工具集合。也可由目标 Agent 分别启动：

```powershell
.\.venv\Scripts\python.exe -m geom_clean.mcp.cad_io_server
.\.venv\Scripts\python.exe -m geom_clean.mcp.geom_check_server
.\.venv\Scripts\python.exe -m geom_clean.mcp.geom_repair_server
```

以上每条命令启动一个长期 stdio 服务，供 MCP 客户端连接；stdout 用于协议，日志发到 stderr。
三个服务均接受 `--config`。目标客户端使用绝对 Python 路径，并设置 `GEOM_CLEAN_ROOT` 为本项目根目录。
几何执行包独立运行；Hermes本地调用由 `integrations/hermes/run-hermes-local.py` 提供。

## 调用者身份与工作区边界

多用户平台接入的前置约束：**服务进程不发明身份，也不接受参数里的身份**。

- 启动时必须提供 `--caller-id`（或环境变量 `GEOM_CLEAN_CALLER_ID`）和 `--workspace-root`（或 `GEOM_CLEAN_WORKSPACE`）；缺失即拒绝启动（fail closed）。
- 身份由平台后端在进程启动时注入；工具参数、模型输出、配置文件都不能充当身份。
- 每个调用者的 `input_path`/`output_path` 必须位于其工作区内：绝对路径、`..` 逃逸、符号链接一律拒绝；MCP 工具的 `output_path` 必须不存在，且不得覆盖已检查的输入模型。Runner 的 `--in-place-hm` 是独立的上层提交模式，只在最终验收通过后替换原文件。
- 每次操作（含被拒绝的尝试）在该调用者工作区 `audit/operations.jsonl` 追加一条有界记录：调用者、操作、工作区相对路径、模型 SHA-256、耗时、状态；不记录完整原生日志或错误堆叠。
- 默认模式下 Runner 结束时删除 runtime 临时工作区内的审计和全部中间文件，只在输入目录或指定输出目录保留一个直接输出的 HM；原地模式失败/取消时删除全部生成文件，成功时只保留已替换的原 HM。审计仅用于本次执行期间，不随产物保留。
- 本地单人 CLI 使用固定本地身份（`local-runner`/`local-client`）与默认工作区；平台接入必须显式注入。

该约束是应用层路径白名单，不是操作系统级隔离：同一 Windows 账户下的其他进程仍可访问这些文件。真正的多租户隔离需要独立的进程／账户边界，不在本项目范围内。

## 原生检查与模型交接

- STEP导入先执行 `*setgeomrefinelevel 1`，使用 `CreationType=TreeOfComponents`、`SplitComponents=Body`、属性/原始ID/标签元数据及坐标系导入参数，随后执行 `*end_batch_import`，保留实际装配树。
- `import_settings` 返回读取器、细化级别、创建类型、完整30项导入参数及batch完成状态。`TargetUnits=CAD units`、`ScaleFactor=1.0` 保留CAD坐标尺度；完整命令见SKILL第4节。
- 分类使用“名称候选 + Assembly核对”，记录装配ID/名称、父子层级、完整路径及多重归属。默认（`merge_requires_assembly: true`）同名但完整装配归属不同的组件分别分类；共同祖先不能代替归属一致性。设为 `false` 时先只按名称归并、忽略 Assembly 归属差异，合并后的实体计数/原生引用仍校验。
- 默认启用首条 `prefix` 规则，按 `base` 捕获值归并整个组件族并保留尾部下划线。例如 `^(?P<base>04_PANDORA_MID_COVER_(?:MET|PLA)_).*$` 会将 MET/PLA 的 body、copy、数字后缀组件分别归并为 `04_PANDORA_MID_COVER_MET_` 和 `04_PANDORA_MID_COVER_PLA_`。
- 第二条默认启用 `alpha_suffix` 字母基名规则：组件名字母基名相同、仅末尾数字段或数字分隔符不同时归为同一类，例如 `Part1`、`Part_2`、`Part-3`、`Part5.6` 归并为 `Part`；大小写或基名内部字母不同则保持分类。
- 检测到破面、缺口、游离面或多余重复面等可修复缺陷时自动修复并复检，不询问是否修复；证据不足、用途不明或无法可靠修复时才停止该项并报告。
- 每个Assembly按递归组件成员核对隔离显示的面/实体/单元，归并后再次核对范围。隔离运行在独立只读原生会话中，显示状态不写入最终HM。
- `validation_scope` 列明原生线拓扑/正长度、面面积/边界环、实体闭合 bounds/正体积、全形面重合、同连通对象相交及用途/红边检查。
- 验收要求完整检查清单；缺项、空清单或把必需项任意改为可选均不能通过。没有现有实体时体积项明确记录不适用依据，成体后重新成为必需检查。
- 正常薄壳的开放轮廓可保留；空间尺寸、面数或采样特征不能单独授权删除。独立有效实体不因同名归并而删除。
- 全形面重合调用 `*surfacemark_duplicate_check`；仅删除同原始部件内明确多余、未被实体拥有的面。曲面同样使用原生比较。
- 未成体重复面需有明确部件用途或有效实体上的代表面；用途不明时保留。缺口返回原生边界包围盒、位置和尺寸，补面和成体前再次原生核对完整环/独立封闭面组。
- 显式 `solid_component_patterns` 声明的部件在合并前即可把无可归属的独立残留面判为游离面并删除；仅靠推断得到 solid 用途时仍要求该组件已有闭合体。
- 修复 ID 与已检查模型 SHA-256 绑定，每组操作后重查。无改善或新增必需缺陷时保留前一检查点；失败组不会阻塞其他独立缺口。
- 名称归并核对全部原生对象数量及引用快照，保留集合/装配映射和 HM 中的源组件记录。不能保留的异构组件属性/求解器引用返回错误。合并完成后删除没有任何实体或收集对象的空组件，删除 ID 由 `deleted_empty_component_ids` 返回。
- 必需检查无法查询、用途不明或成体未完成时返回失败，不能以文件存在或退出码代替验收。
- `model_units` 从 STEP/配置记录，未知时为 `unknown`，不缩放坐标；`geometry_precision` 使用模型坐标单位。STEP 元数据采用内存映射扫描，避免一次性加载整个文件。
- `.runtime` 是原生 ASCII staging 和跨进程锁位置。native 调用串行化；超时/取消结束进程树，随后清理本次 staging。启动失败重试通过分块扫描完整日志中的 bootstrap 标记判断，不因日志尾部截断误判。
- 默认最多3个策略轮次，同一几何动作每轮最多一次。无改善或新增同等/更严重已判定缺陷时保留前一检查点；阶段HM临时位于工作目录根，决策和动作回执在内存中保存。

当前主体是面/实体CAD几何，验证范围以 `validation_scope` 为准。独立纯线/点模型、独立曲面参数域自交/裁剪失效诊断、异构求解器引用迁移及其他软件版本需要针对性适配。已有网格随组件迁移并保持引用。
Geo_Clean SKILL 只负责几何清理、修复、整理、归类、封闭体检查和保存重载验收；不负责面/体网格生产、求解提交、HPC、后处理或软件许可证申请/配置/释放/调度。必要时可用 HyperMesh 原始命令创建临时网格，仅用于验证实体是否正确、面是否封闭；不得写入最终交付 HM，不得作为网格成果保留。

Assembly隔离参考（实际名称/ID从当前模型读取）：

```tcl
*createmark assemblies 2 "OCA_2"
*createstringarray 2 "elements_on" "geometry_on"
*isolateonlyentitybymark 2 1 2
```

执行器先清空各实体类型旧mark 2，再用Assembly ID精确选择；结果包含 `classification` 和带模型哈希的 `assembly_checks`。

## 测试

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests
```

全部测试不启动 HyperMesh、不联网。本轮137项运行；Windows无开发者模式时符号链接用例跳过。覆盖范围与未覆盖项见 [`tests/README.md`](tests/README.md)。

## 已知限制

- **不负责网格生产与求解**：本项目只做几何清理、修复、整理、归类和成体检查；不划分交付网格、不提交求解。临时检查性网格只能用于验证几何/实体，且不得进入最终 HM。
- **不负责软件许可证等其它任务**：不申请、配置、释放或调度许可证；仅使用目标机已经可用的 `hmbatch` 和许可证。
- **目录线索不等于软件可用**：环境探针只确认产品根目录存在；可执行文件、版本、许可证与断开远程会话后的持续运行均未核验。
- **应用层隔离**：调用者工作区是路径白名单，不是操作系统沙箱（见上节）。
- **单用户串行**：原生调用跨进程串行化，同一时刻只有一个 HyperMesh 操作；没有队列优先级。
- **GUI 模式未实现**：仅 `hmbatch` 批处理；需要人工交互的 HyperMesh 操作不在范围内。
- **审计尽力而为且不落盘**：审计写入失败不会中断操作；任务结束时审计随工作区清理删除。
- **真实联调未完成**：单元与契约测试通过不等于在本机 HyperMesh 上端到端验收；迁移到新机器需重新验证路径、许可证与暂存目录。

## 迁移

1. 复制整个 `Geom-Clean` 项目到目标机器。
2. 重新运行安装器建立该机器的 `.venv`，修改 `hmbatch_path`；必要时配置 ASCII `staging_dir`。
3. 运行 CLI 或配置目标 MCP 客户端的三个启动命令及 `GEOM_CLEAN_ROOT`。
4. 将正式 `integrations/hermes/skill/SKILL.md` 安装到目标技能目录 `geom-clean/SKILL.md`，或使用Hermes安装器。

源码可独立迁移；`.venv/.runtime` 不作为迁移资源。当前Hermes中的旧0.1导出版已归档，活动入口统一为 `geom-clean`。

```text
Geom-Clean/
├── CHANGELOG.md             # 正式版发布记录
├── config/                  # 默认/本机配置、MCP manifest
├── docs/INTEGRATION.md      # 多 Agent 接入指南
├── integrations/hermes/     # Hermes 技能与本地调用（可选集成示例）
├── scripts/install.ps1      # 独立环境安装
├── src/geom_clean/          # Runner、MCP、检查和共享执行器
│   ├── caller.py            # 调用者身份与工作区判定
│   ├── mcp/
│   └── tcl/                 # HyperMesh 2020 原生适配
├── tests/                   # 不启动 HyperMesh 的自动化测试
├── pyproject.toml
└── requirements.lock.txt
```
