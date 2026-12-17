# 接入指南（INTEGRATION）

geom-clean 是一个**独立项目**：不依赖任何 Agent/harness，对 `.stp/.step/.hm` 模型做 HyperMesh 几何清理
（导入 → 几何修复 → 成体 → 组件名称归并 → 合并后扫描 → 保存重载验收）。
可通过三种方式被其它项目或 Agent 接入。核心依赖：Python ≥ 3.11、mcp、PyYAML、pydantic。

```powershell
# 从 GitLab 安装
pip install "git+https://gitlab.com/<group>/geom-clean.git"

# 或克隆后本地安装（含已验证依赖锁）
git clone https://gitlab.com/<group>/geom-clean.git
cd geom-clean
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install.ps1  # 或 pip install -r requirements.lock.txt -e .
```

前置条件：Windows x64、可用的 HyperMesh 2020 许可证（仅 `hmbatch` 批处理，无 GUI）。

## 1.0.2安装资源与私有配置

MCP manifest/默认配置从geom_clean包资源读取，不要求源码config目录。安装版默认数据根为用户的`.geom-clean`；源码运行保留项目根默认入口，GEOM_CLEAN_ROOT可显式覆盖。`--config`指定私有文件时，相对软件/暂存路径按该配置文件目录解析（显式GEOM_CLEAN_ROOT优先）。配置读取不创建安装目录内状态；临时/运行目录仅在实际使用时创建。SKILL、接入指南和示例配置已纳入包配置；新wheel须实际构建并隔离验证，不使用旧包代替。

## 方式一：Runner CLI（一条命令跑完整流程）

适合同进程/子进程调用，一条命令完成“整理分类”或“完整几何清理”：

```powershell
geom-clean --input "D:\models\housing.stp"                      # 完整清理，默认另存 HM
geom-clean --input "D:\models\housing.stp" --classify-only      # 仅整理分类
geom-clean --input "D:\models\housing.hm" --in-place-hm         # 明确要求时原地修改 HM
python -m geom_clean.runner --input "D:\models\housing.hm" --json   # 机器可读结果
```

契约要点：

- **退出码**：成功 `0`，其余 `1`；`--json` 输出单个 JSON 对象（`passed`/`failed`/`cancelled`，`validation_passed` 单独表示最终重载检查结果）
- 默认在输入文件所在目录直接输出一个 HM，不创建时间戳任务文件夹；`.stp/.step` 为 `<stem>.hm`，`.hm` 为 `<stem>-01.hm`，已存在时递增 `-02`、`-03`，不覆盖源文件或历史成果
- `--output-dir` 必须是已存在的目录，HM 直接保存到该目录，不再创建任务子目录
- `--in-place-hm` 仅接受 `.hm`，不能与 `--output-dir` 同用；工作副本完成全部重载验收后才原子替换原文件，暂存、清理和替换前均检查取消，失败或取消保持原文件不变并清理全部生成文件
- 原地模式结果包含 `in_place=true`、`input_sha256_before`、`input_sha256_after`；默认模式 `final_model_path` 指向直接输出的 HM
- `--config <文件>` 指定配置；默认合并 `config/config.example.yaml` 与 `config/config.local.yaml`
- 组件归并默认要求同一完整 Assembly 归属（`merge_requires_assembly: true`）；设为 `false` 时仅按名称归并
- `HYPERMESH_BATCH_EXE` 环境变量可覆盖 `hmbatch_path`；源目录不可写时不静默改位置，按工具返回的真实路径汇报

## 方式二：三个 MCP stdio 服务（Agent 原生工具调用）

三个服务可分别启动，长期 stdio，stdout 走协议、日志走 stderr：

| 服务 | 模块 | 工具 |
|---|---|---|
| cad_io | `geom_clean.mcp.cad_io_server` | `import_step`、`load_model`、`organize_components`、`save_model` |
| geom_check | `geom_clean.mcp.geom_check_server` | `scan_free_edges`、`classify_free_edges`、`locate_gaps`、`scan_geometry` |
| geom_repair | `geom_clean.mcp.geom_repair_server` | `apply_repair_plan`、`create_solids` |

```powershell
<独立Python> -m geom_clean.mcp.cad_io_server --caller-id <身份> --workspace-root <绝对目录> --config <可选>
```

客户端配置需设置 `GEOM_CLEAN_ROOT` 为本项目根目录；服务模块清单见 `config/mcp_servers.json`。

## 调用者身份与工作区契约（接入方必读）

**服务进程不发明身份，也不接受参数里的身份**——身份必须由平台后端在进程启动时注入：

- 启动必须提供 `--caller-id`（或 `GEOM_CLEAN_CALLER_ID`）和 `--workspace-root`（或 `GEOM_CLEAN_WORKSPACE`），缺失即拒绝启动（fail closed）
- 每次操作的 `input_path`/`output_path` 必须位于该调用者工作区内：绝对路径逃逸、`..`、符号链接一律拒绝；`output_path` 必须不存在，且不得覆盖已检查的输入
- 每次操作（含被拒尝试）在调用者工作区 `audit/operations.jsonl` 追加有界记录：调用者、操作、工作区相对路径、模型 SHA-256、耗时、状态（仅限本次执行期间）
- 默认模式下 Runner 结束时删除 runtime 临时工作区内的审计和全部中间文件，只在输入目录或指定输出目录保留一个直接输出的 HM；`--in-place-hm` 失败/取消时删除全部生成文件并保留原输入。本地单人 CLI 使用固定本地身份（`local-runner`/`local-client`）
- 这是**应用层路径白名单，不是操作系统沙箱**；多租户隔离需要独立进程/账户边界，不在本项目范围

## 并发模型

- 原生调用**跨进程串行化**（`.runtime` 内 OS 锁），同一时刻只有一个 HyperMesh 操作；没有队列优先级，后到者等待
- 三个 MCP 服务共享同一执行器与锁；Runner 与 MCP 可混合使用，作业互斥

## 配置优先级

| 项 | 顺序 |
|---|---|
| `hmbatch_path` | `HYPERMESH_BATCH_EXE` 环境变量 > `config/config.local.yaml` > `config/config.example.yaml` |
| 配置文件本身 | `--config` > 上述默认合并 |
| 项目根 | `GEOM_CLEAN_ROOT` > 安装位置 |

名称规则、策略轮次（默认最多 3 轮）、导入参数等见 `config/config.example.yaml` 与 `integrations/hermes/skill/SKILL.md`。默认先启用 `prefix` 族前缀规则，再启用 `alpha_suffix` 字母基名规则：字母基名相同、仅后缀数字段不同时归为同一类；`prefix` 的 `base` 捕获值原样作为目标名，包括尾部下划线。

## 能力边界（接入方须知情）

- **只负责几何相关工作**：几何清理、修复、整理、归类、封闭体检查、保存重载验收；已有网格仅随组件迁移并保留引用
- **不负责网格生产**：不划分面/体网格，不生成网格交付成果，不提交求解；如需用 HyperMesh 原始命令画临时网格验证实体或面封闭性，只能作为检查手段，不得写入最终 HM
- **不负责软件许可证等其它任务**：不申请、配置、释放或调度 HyperMesh/SimLab/Abaqus 等许可证，不处理 HPC、后处理或本技能范围外的 CAE 工作
- 仅 `hmbatch` 批处理：需要人工交互的操作不在范围
- 验收要求完整检查清单；缺项、空清单或把必需项改为可选均不通过；没有现有实体时体积项明确记录不适用依据
- 目录线索不等于软件可用：环境探针只确认产品根目录存在，可执行文件/版本/许可证未核验
- 单元与契约测试通过 ≠ 本机 HyperMesh 端到端验收；迁移新机器需重新验证路径、许可证与暂存目录

## 测试与冒烟

```powershell
python -B -m unittest discover -s tests -v     # 137 项，不启动 HyperMesh、不联网
python tests\smoke_handshake.py                # 真实 MCP 进程 initialize 握手
```
