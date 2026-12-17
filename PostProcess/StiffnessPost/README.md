# StiffnessPost 0.1.2

独立GitLab仓库的CI构建/隔离安装和上传边界见[docs/GITLAB.md](docs/GITLAB.md)。CI配置已准备，不表示流水线或新分发包已完成。

独立的三杆弯 ODB 后处理工程：数值、历史数据、Excel/汇总、曲线、双视角AVI、原模板可播放媒体PPT全部保留。Python API、JSON CLI、stdio MCP共用11工具契约，不依赖Tk、Hermes或Codex缓存。原应用保持不动。

**未启动真实Abaqus或PowerPoint验收。离线/模拟结果不代表真实ODB、动画或播放可用。**

## 三杆弯后处理专属范围与无 GUI 执行

只负责三杆弯 ODB 检查、求解/历史输出证据和结果正确性核对、原脚本的刚度/曲线/峰值分析、Excel/CSV/动画/PPT，以及本任务取消/清理。其它工作（几何、网格、材料/接触/载荷、建模、求解、HPC、通用软件操作、非三杆弯后处理）全部拒绝。API/worker 仅接受既定后处理操作，范围外操作或额外任务/GUI/脚本参数返回 `OUT_OF_SCOPE`。

禁止 GUI 方法打开软件。Abaqus 仅 `cae noGUI=`，原动画在该进程内使用离屏视口；Office 仅后台、无窗口 COM，并以 `WithWindow=0` 打开文档。不设置应用 `Visible=-1`，不调用 `ShowWindow`、窗口激活或鼠标/键盘操作；当前 Office 若不能无窗口执行则返回失败，不通过 GUI 兜底。结构和数值证据只能证明各自验收范围，未执行的物理/播放验收保持未验证。

## ODB 求解状态与诊断准入

只读检查 `diagnosticData.jobStatus`、分析错误/警告及其计数，结果保存在 `inspection.result_validation`。确认求解成功完成、分析错误为零且证据可读才 `passed`；求解中止/终止或有分析错误为 `failed`；诊断缺失、状态未知/仍运行或证据无效为 `not_checked`。后两者阻止分析计划，显式参考点选择不能绕过。警告单独返回，不等同于致命错误；诊断通过也不代表物理结果已经验证。

原脚本开始数值计算前再次检查诊断，将 `odb_validation` 绑定到原生数值回执及检查点；没有有效诊断的数值回执和旧任务不能直接用于报告重建。旧记录需重新检查 ODB 并按新计划明确确认，不自动重新执行分析。原 `abaqus_post.py`、滤波/拟合/峰值公式和模板保持原样。

## Agent 交付与清理约束

最终目录和 `job_result.data.result.files` 只交付 PPTX、XLSX/CSV 和已登记 AVI；不交付 JSON、SVG/PNG、日志、测试/临时脚本或运行目录。后处理不受总控“三个 HM/INP 文件”限制，不生成 HM/INP。后处理逻辑以用户指定的 stiffness 源脚本为基准，运行使用包内冻结副本，不依赖源目录存在。

所有终态均先保存必要结果到私有账本，再清理本任务中间文件。只有请求阶段通过且 `intermediate_files=cleaned` 才完整完成；清理失败报告 `cleanup_required`。任务输出必须新建并登记归属，已有用户文件、原始 ODB、共享账本/配置不删除；归属不明或进程退出无法证明时保留必要恢复证据。

任务结束或停止后必须删除本任务产生的临时文件、测试文件、临时脚本及目录，最终只保留已登记的 `history.csv`、`stiffness.xlsx`、`stiffness_FU_curve.xlsx`、双视角 AVI、`stiffness_summary.xlsx` 和报告 PPTX。worker 禁止生成包目录 bytecode；系统临时路径绑定到自有任务目录。`cancel` 的 requested 不表示已清理，必须查询到 `intermediate_files=cleaned`；已退出的取消 worker 由结果观察接口完成遗留清理，不将无法读取进程身份当作退出证明。

报告的新进程记录统一放在私有任务目录的 `report_diagnostics/`。恢复和清理同时覆盖经归属核验的旧输出侧记录，活跃 Office/后端进程未退出时不删除记录或目录。中断记录即使没有 `intermediate_files` 字段也必须先归档有效数值，再完成文件收尾；恢复不再只清除标志。API 与 worker 使用同一退出判定，PID 存在而出生身份不可读时不发起清理。

恢复以收尾阶段为准：`cleanup_required=false` 但仍为 `cleanup_pending` 时必须继续清理；归档后客户端中断也可重试，未清理完不能重建报告。API 查询、恢复、worker 收尾和旧任务回收共用任务级锁，并在获得锁后重新读取账本，避免重复删除和过期结果覆盖。锁在 runtime 的 `locks/` 中，是共享控制状态，不属于交付文件，不随单个任务删除。

实体名称不作为文件路径使用。原生曲线固定写入私有任务目录的 `stiffness_FU_curve.xlsx`，同时校验目标和 `.tmp` 文件，拒绝目录变化及链接；绝对路径或 `../` 等名称不能导致目录外写入。原脚本仍按字节冻结，仅适配文件范围。

CSV、Excel、F-U 工作簿在写入成功时登记 `artifact_sha256`，批次汇总登记 `summary_sha256`，并随检查点保存。交付必须核对导出时摘要，不能重新计算一个新摘要当作验收；已改写、损坏或缺少摘要的文件不报完整完成，保留必要证据并返回 `cleanup_required`，不删除被改写的成果。

输出目录、输入分目录、成果清单和检查点路径统一规范化；Windows 的尾点/尾空格别名不作为不同文件处理。删除前先核对保留清单中的成果仍在目录内且存在，避免把已登记成果当临时文件删除；数值快照在清理前按规范路径归档到账本。

AVI 先复制到本任务唯一临时文件，核对复制后摘要与原登记摘要一致，并验证容器/帧结构，再发布到最终文件名。变化或不完整时不发布、不刷新验收基准，并删除复制临时文件。分析交付与报告重建使用同一规则。

报告重建的历史失败阶段和错误保存在 `source_provenance`，当前 `items[].stages` 重新评估数值准入、媒体复制、CSV/Excel/F-U；不把旧 `post_numerical`/`exports` 失败当作新任务失败。原数值准入仍须通过；没有数值成果的输入保持失败，缺双视角媒体仍不能生成完整报告。

## 数值与P1检查点保证

历史区域必须通过真实HistoryPoint或严格Node INSTANCE.LABEL标识证明实例/节点身份一致；名称评分只做候选提示。无法证明或metadata/key矛盾时拒绝，不改原数值算法。

有效数值项、结果路径/摘要会及时保存到job/plan/code绑定检查点。报告失败、取消或worker中断后，job_result仍保留数值成果。新任务遇到待清理旧任务或已退出worker时返回 `RECOVERY_REQUIRED`，不自动清理旧进程；先显式 `recover <旧job_id> --confirmed`，只恢复任务记录的PID/出生身份。清理确认后才能从有效检查点计划重建。

处理中仍先写 `.checkpoints/` 独立数值快照、原子提交登记，再更新 `batch_results.json`，保留P1中断一致性。终态收尾把已验证快照及绑定数据存入私有账本，然后删除这些JSON文件和任务目录；对外不返回 `results_path`。报告重建校验账本数据/最终AVI摘要，不依赖已删除文件。已有v1检查点的原路径和摘要核验仍用于未收尾的旧任务。

分析原生进程取消/超时/清理失败时，已有完整且绑定一致的数值回执会先严格校验并登记，再保留原错误停止后续阶段；不继续媒体、导出或报告。纯数值检查点移除未登记动画路径，不修改正在处理的原生结果；媒体登记成功后才写入可重建媒体的检查点。最早检查点中断后也可从已登记数值重建CSV/Excel；无双视角媒体仍不能生成完整PPT。

## 0.1.2 P2整改（本地版本，未发布）

零数值成功返回failed并拒绝报告重建；API/worker先核对已写出的终态回执，不把完成任务误判为中断。AVI/PPT检查容器、帧、slide/媒体关系及形状绑定timing，拒绝空头、截断、重复或外部媒体。结构通过仍不能证明视频可播放，必须目标PowerPoint人工验收。范围见docs/REVIEW_P2.md。

本轮交付约束是源码改动，尚未重新构建/隔离安装；已有dist/0.1.0和此前0.1.2 wheel都不能代表当前源码。

## 保持的算法与单位

指定来源的 `abaqus_post.py` 按字节同步到 native/legacy_post.py，SHA-256 为 `9403c8734f591d315e4ebb5bf767154db2a86de5ba495bfe3cf755154524e14d`；数学函数精确抽离、数值等价回归，不用SciPy等其它滤波替代Abaqus Butterworth。PPT Python/Node 脚本、AVI 转换和模板保持与指定来源一致；PowerShell 的适配负责 Office 进程归属和无 GUI 约束，不改变媒体和版式逻辑。

源脚本的 F-U 曲线 Excel 在数值检查点和动画之前生成。普通 Python 导出和报告重建直接加载同一冻结脚本中的 Excel 函数，交付 `stiffness_FU_curve.xlsx`，保留原始力、还原方向后的滤波力、带符号拟合值及三条曲线。CSV 和 `stiffness.xlsx` 使用相同方向约定，账本中的原数值历史不改写。

- RF3优先，全零时尝试CF3；U3默认跟随力节点集，也可明确选择另一参考点。
- 原滤波/插值/拟合/力方向处理完全保持；默认首次达到20..140 N的区间拟合。
- 原峰值60%/下降超过5N判据与全局最大值回退保持。添加peak_is_fallback，不把该字段当真实开裂证明。
- 固定输入单位N、mm、ms。Abaqus收到截止频率3.0（每ms，即3 kHz），不是3000；对外另显示3000 Hz。ODB本身不证明单位，调用方须确认。
- 默认只接受唯一单参考节点；同名/多节点/多个历史候选必须明确选择，不做未经验证的支反力求和。

## 安装与配置

```powershell
python -m pip install ".[mcp]"
```

复制 config.example.toml 为私有配置文件，填写实际Abaqus SMALauncher.exe、runtime目录和报告后端；不要复制虚拟环境。报告保留 `reports/三杆弯模板.pptx`，模板摘要不变。Office后端要求Windows PowerPoint；Node是可选显式配置，仍使用Office媒体链，不能冒充不需要Office的后端。

```powershell
stiffness-post --config C:\private\stiffness.toml runtime-info
stiffness-post --config C:\private\stiffness.toml inspect --input C:\models\case.odb --wait
# 用完成的检查job_id计划；selections-file可明确选step/qualified set/history region。
stiffness-post --config C:\private\stiffness.toml plan --inspection-job <job_id> --output-dir C:\results\new-case > plan.json
# 展示输入、选择、N/mm/ms、算法参数和输出范围，等待本次确认后：
stiffness-post --config C:\private\stiffness.toml run --plan plan.json --confirmed --wait
```

输出目录必须新建且父目录存在。每个输入有序号隔离，不把同名ODB输出混合。检查/执行使用后台worker，CLI --wait只是客户端行为；关闭客户端不等于取消任务。

## 输出与阶段

每个成功数值结果交付 history.csv、stiffness.xlsx（保留内嵌曲线）、stiffness_FU_curve.xlsx（源脚本的三条 F-U 曲线）和已登记双视角AVI；批次交付 stiffness_summary.xlsx 与原模板PPT。数值checkpoint先于动画写出，但 result.json、batch_results.json、检查点及日志都是过程中间文件，收尾后删除；不再生成额外SVG/PNG。

numerical、csv、excel、curve_excel、animation、summary、report状态分别报告。请求阶段均通过且文件清理成功才completed；部分失败为partial，必要数值数据保存在私有账本，不把缺动画的PPT说成完整报告。

PPT沿用原模板、版式与媒体插入/转换链。ZIP、slide、AVI关系、embedded media与timing验收，不用静态图冒充视频；当前未执行解码/播放验收，不通过 GUI 打开 PowerPoint 播放，结构校验不能代替播放证据。

```powershell
stiffness-post --config C:\private\stiffness.toml result <job_id>
stiffness-post --config C:\private\stiffness.toml log <job_id>
stiffness-post --config C:\private\stiffness.toml cancel <job_id>
# 账本中的注册数值与最终AVI未变时，不重新读ODB即可重建Excel/CSV/PPT：
stiffness-post --config C:\private\stiffness.toml plan-reports --source-job <analysis_job_id> --output-dir C:\results\new-report > report-plan.json
stiffness-post --config C:\private\stiffness.toml run-reports --plan report-plan.json --confirmed --wait
```

## API / MCP

```python
from stiffness_post.api import API
api = API(r"C:\private\stiffness.toml")
print(api.call('stiffness_runtime_info'))
```

MCP运行包环境Python `-m stiffness_post.mcp_server --config <私有配置>`，发现11工具。`call <工具> --json-file <文件>`覆盖全部CLI功能。工具调用路径属于执行机。

## 执行与Office安全

输入只读、分析前冻结副本并核验SHA；代码/配置/原算法/模板绑定计划。runtime需充足空间，原生执行串行，异常/取消只处理本任务PID与出生身份。确认退出后删除自有工作目录和非交付文件；未确认归属时保留必要恢复记录，不强杀未知进程。调用者自行生成的计划/测试脚本也应按本任务清单清理，不删除用户提供的既有文件。

PowerPoint已有会话时报告停止，不附着或退出用户应用；COM实例必须HWND定位PID并记录出生身份后才处理，清理只针对该实例。无法证明归属不强杀。真实Office进程行为/并发启动仍需专门验收。

见 docs/INTEGRATION.md、docs/VERIFICATION.md 和 PUBLISHING.md。未修改原程序、未上传仓库或执行计算。
