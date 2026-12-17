# Tet Mesh Opt 1.0.2

独立GitLab仓库的CI构建/隔离安装和上传边界见[docs/GITLAB.md](docs/GITLAB.md)。

本地整改版本，未发布；本轮更新 STP/HM 输入、HM 原位原子交付、无 GUI 约束和终态清理。网格计算算子保持当前内置脚本，输入输出/验收协议已更新；最新实机验收以 `VERIFICATION.md` 的本轮记录为准。

独立的 HyperMesh/SimLab 四面体划分、四角加密与已有网格优化工程。
核心无任何 harness 依赖；提供 Python API、JSON CLI、标准 MCP stdio 三种接入方式，
可被任意 Agent 或项目调用（从 GitLab 安装即可）。Hermes 薄适配器作为可选集成示例保留在 `integrations/hermes/`。
算法基线为 `2026.11.14-single.13`，本工程适配修订为 `portable.1`。

**接入方先读 [`docs/INTEGRATION.md`](docs/INTEGRATION.md)**：三种调用方式、并发模型、配置优先级与 Windows 前置条件。

## 当前执行规则（2026-12-16）

- 输入 STP/STEP：交付 `<输入stem>-mesh.hm`，源文件不变；输入 HM：已验收网格原子写回输入原路径，不生成第二个最终 HM。
- 严格使用包内 `NewTetmesh.tcl` 的现有划分/优化入口，不在 Python 重组网格算法。除非用户明确要求，全部网格参数采用脚本默认值；默认不四角加密，默认开启自动优化。
- 不打开任何软件 GUI：HyperMesh 仅允许 `hmbatch.exe`，SimLab 使用 `-nographics`，禁止选择面板和文件对话框。
- 处理只能在受控临时目录内生成必要交换文件；成功、失败、中止均清理脚本、测试文件、Tcl、日志、STEP/INP、JSON 和检查点。最终 `returned_files` 最多一个真实 HM。
- 原位计算使用冻结副本，只有独立重载/网格验收通过的模型可提交。失败保留最近已验收阶段；没有成功阶段时 HM 保持原输入，STP 返回零文件，不伪造无网格 HM。
- 任务记录属于服务状态，不是模型交付物；中间文件目录删除后仍可重复查询结果。实机结果以本轮验证记录为准，不用历史记录冒充当前验收。

## 必须配置软件路径

**首次使用及迁移设备后，需要配置 SimLab 启动文件路径。**
编辑工程 `config.toml`，或另建配置并通过 `--config` / `TET_MESH_OPT_CONFIG` 指定：

```toml
[software]
hypermesh_path = 'C:\Your installation\hwdesktop\hm\bin\win64\hmbatch.exe'
simlab_path = 'C:\Your installation\SimLab\bin\win64\SimLab.bat'
```

以上仅为示例，需替换为当前设备真实路径。模板留空，不自动使用开发机路径。
软件配置优先级：单次工具参数 / CLI 参数 > `TET_MESH_OPT_HYPERMESH_PATH`、`TET_MESH_OPT_SIMLAB_PATH` > 配置文件。
`simlab_path` 接受 `.bat/.exe` 启动文件，不接受安装目录。
`runtime-info` 只检查配置和文件存在；不启动软件，也不将文件存在当作原生功能验收。
模型检查、四角范围预览和质量检查只要求 HyperMesh。

## 安装与迁移

Windows / Python >=3.11：

```powershell
python ".\scripts\install.py"
& ".\.venv\Scripts\tet-mesh-opt.exe" runtime-info
```

也可使用 `python -m pip install '.[mcp]'`；仅 API/CLI 可安装 `.`，无第三方运行依赖。
迁移交付源码或 wheel、依赖锁、配置模板；目标设备重新建立 Python 环境，配置软件路径。
安装器根据当前位置生成 `mcp.connection.json`（生成物，不入库）；模板见 `mcp.connection.example.json`，其它 harness 把其中 command/args 映射至各自 MCP 配置即可。
离线依赖可用 `python scripts/install.py --wheelhouse <依赖wheel目录>` 安装。
算法及六项内嵌运行资产随包分发，无需原 PluginResourcePack 目录、Geom-Clean 或 Hermes 安装。

## CLI：标准输出为一个 JSON 对象

```powershell
tet-mesh-opt runtime-info
tet-mesh-opt tools
tet-mesh-opt inspect --input "C:\models\part.hm" --hypermesh-path "C:\Altair\hmbatch.exe" --wait
tet-mesh-opt generate --input "C:\models\part.hm" --components 1 --simlab-path "C:\SimLab\SimLab.bat" --wait
tet-mesh-opt generate --input "C:\models\frame.hm" --components 1,2 --refine-corners --corner-size 0.3 --wait
tet-mesh-opt generate --input "C:\models\frame.stp" --components 1 --output-directory "D:\out" --wait
tet-mesh-opt optimize --input "C:\models\meshed.hm" --components 1 --wait
tet-mesh-opt check --input "C:\models\meshed.hm" --components 1 --wait
tet-mesh-opt status <job_id>
tet-mesh-opt result <job_id>
tet-mesh-opt log <job_id> --lines 100
tet-mesh-opt cancel <job_id>
tet-mesh-opt retry <job_id> --wait
```

省略 `--wait` 时立即返回 queued/job_id。完整接口支持 `call <tool> --json-file <UTF-8文件>`。
日志在作业目录中；标准输出不混入 native 日志。同步等待只是客户端行为，作业由独立 worker 持久运行。
在 PowerShell 中复杂 JSON 建议使用 `--json-file`。

## API 与 MCP

```python
from tet_mesh_opt.api import API

api = API(home=r"C:\tools\Tet_MeshOpt")
print(api.call("tet_mesh_runtime_info"))
print(api.call("tet_mesh_generate", {
    "input_model_path": r"C:\models\part.hm",
    "component_ids": [1],
    "simlab_path": r"C:\SimLab\SimLab.bat",
}))
```

```text
<独立 Python> -m tet_mesh_opt.mcp_server --home <工程或数据目录> --transport stdio
```

MCP 12 个工具与 API/CLI 共用接口定义。软件路径缺失时工具仍可发现，并返回 needs_configuration 和配置提示。
MCP 在每次调用时读取配置；已提交作业使用其冻结配置。

## 功能与验收契约

- 公共生成输入接受 STP/STEP 和 HM；已有网格优化/质量检查只接受 HM，拒绝其它格式。
- 输入单位为毫米，尺寸参数为毫米；四角识别使用全局 XY，角区长度依据 X 向包围盒宽度。
- HM 加载副本并保留原 ID；STP/STEP 在受控原生会话中导入，查询其实际组件 ID，不发布中间几何 HM。
- 输入被冻结并记录 SHA-256；使用 inspect 返回的模型路径/哈希和实际 ID。ID 不可跨修改后的模型复用。
- 默认尺寸 0.5、最小尺寸 0.025、坍塌比 0.1、孔分段 8、四角比例 5、角部尺寸 0.3。
- 最大边长默认 5×全局尺寸；原生节点合并容差默认 0.2×最小尺寸。最小尺寸小于全局/启用角部尺寸的 25%。
- 只有计算失败允许原生兜底；取消、超时、进程监控/清理失败不触发兜底。
- 质量检查覆盖 Tet4 类型、最短边/高度、坍塌比、正体积、最大边长、Jacobian、体网格边界闭合与非流形性、适用的源体积/包围盒。
- 独立 HyperMesh 进程重载输出，复验质量与原模型对象/引用快照；记录 validation_status。
- generation_status、optimization_status、validation_status 分开报告。请求阶段全部通过才返回 success/completed。
- **优化生成新 Tet4 候选组件，保留原组件网格**；已有 opt_ 不覆盖，返回实际 source_id → output_id/output_name。
- 候选克隆组件属性/材料引用及直接 Assembly 归属；源节点/单元集合、接触等引用保持原样，**不宣称已映射到新网格或求解就绪**。下游必须使用 effective_components 并处理节点/单元级引用。
- Tet10 工作副本会降阶，候选为 Tet4。该单元阶次必须与下游求解器类型一致。

## 成果、任务与恢复

STP/STEP 成果默认写入输入目录，文件名为 `<输入stem>-mesh.hm`；可指定已存在的 `output_directory`，已有输出拒绝覆盖。HM 成果固定在输入原路径，独立网格验收通过后原子写回，不产生第二个最终 HM。
任务库在 `.runtime/`；作业终态删除冻结输入、脚本、日志、检查点和全部中间文件，只交付最终或已验收回退 HM。服务任务记录保留，结果可重复读取；STP 无已验收网格时交付零文件。
可由 `--home`、`TET_MESH_OPT_HOME`、storage 配置改变位置；路径相对于配置文件解析。
只发布经过网格与重载验收的模型；阶段部分失败时返回最近一个已验收的生成 HM。HM 无成功步骤则原文件不变；STP 无验收网格则返回零文件。结果记录 `returned_files`、`fallback_path` / `fallback_sha256`，最多一个 HM。
MCP、CLI 和 plugin 使用同一 runtime 时共享 SQLite 作业库和 OS 原生执行锁。
worker 异常退出会报告 interrupted；后续原生执行或重试先确认该作业进程清理。
重试锁定输入哈希、参数与代码哈希，从原始 STP/HM 完整重跑，不复用已清理的检查点。HM 已原位交付导致哈希变化时，重新 inspect 当前 HM 并选择适当操作。

后端自动使用 Windows 8.3 文件系统别名，缩短原生工作路径并支持中文安装/模型路径；数据位置及公开成果路径不改变。
未提供短路径别名的卷需使用较短的 ASCII 工作目录；SimLab 批处理参数须能由 CP936 表示。
可配置 storage.runtime_directory；这些原生后端约束与 harness 无关。

## 集成示例：Hermes（可选）

```powershell
& ".\.venv\Scripts\python.exe" ".\integrations\hermes\install-hermes.py" --home "<Hermes home>"
```

该脚本安装 `integrations/hermes/adapter` 的薄 plugin 和连接描述；工程已处于 Hermes skills 下时复用 `integrations/hermes/SKILL.md`。
按脚本提示在 Hermes config 的 plugins.enabled 添加 `hermes-tet-mesh-opt`，CLI toolsets 添加 `tet_mesh_opt`，然后重启会话。
其它 harness 首选标准 MCP；通用业务 SKILL 与 harness 注册配置独立。

## 验证

```powershell
& ".\.venv\Scripts\python.exe" -m unittest discover -s tests -v
& ".\.venv\Scripts\python.exe" ".\scripts\verify-mcp.py"
```

原生验收记录在 `VERIFICATION.md`；源码审查和 Schema 校验不替代真实网格验收。

原生验证脚本均要求显式软件路径，只使用单独生成的验证模型：
`make-verification-model.py`、`make-reference-fixture.py`、`verify-native.py`、`verify-native-fallback.py`、`verify-retry.py`。
