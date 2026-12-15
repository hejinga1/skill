# StiffnessPost 0.1.2

独立GitLab仓库的CI构建/隔离安装和上传边界见[docs/GITLAB.md](docs/GITLAB.md)。CI配置已准备，不表示流水线或新分发包已完成。

独立的三杆弯 ODB 后处理工程：数值、历史数据、Excel/汇总、曲线、双视角AVI、原模板可播放媒体PPT全部保留。Python API、JSON CLI、stdio MCP共用11工具契约，不依赖Tk、Hermes或Codex缓存。原应用保持不动。

**未启动真实Abaqus或PowerPoint验收。离线/模拟结果不代表真实ODB、动画或播放可用。**

## 数值与P1检查点保证

历史区域必须通过真实HistoryPoint或严格Node INSTANCE.LABEL标识证明实例/节点身份一致；名称评分只做候选提示。无法证明或metadata/key矛盾时拒绝，不改原数值算法。

有效数值项、结果路径/摘要会及时保存到job/plan/code绑定检查点。报告失败、取消或worker中断后，job_result仍保留数值成果。新任务遇到待清理旧任务或已退出worker时返回 `RECOVERY_REQUIRED`，不自动清理旧进程；先显式 `recover <旧job_id> --confirmed`，只恢复任务记录的PID/出生身份。清理确认后才能从有效检查点计划重建。

P1补齐：先写输出目录 `.checkpoints/` 下的独立数值快照，再原子提交检查点登记，最后更新 `batch_results.json`。登记提交前中断可保留上一代，提交后导出失败可读取新一代。`job_result` 的 `results_path`/摘要绑定登记快照；报告重建使用该路径，不假定文件名为 `batch_results.json`。快照保留、不自动清理，须预留额外空间；已有v1检查点仍按原路径和摘要严格核验。

分析原生进程取消/超时/清理失败时，已有完整且绑定一致的数值回执会先严格校验并登记，再保留原错误停止后续阶段；不继续媒体、导出或报告。纯数值检查点移除未登记动画路径，不修改正在处理的原生结果；媒体登记成功后才写入可重建媒体的检查点。最早检查点中断后也可实际重建CSV/Excel/曲线；无双视角媒体仍不能生成完整PPT。

## 0.1.2 P2整改（本地版本，未发布）

零数值成功返回failed并拒绝报告重建；API/worker先核对已写出的终态回执，不把完成任务误判为中断。AVI/PPT检查容器、帧、slide/媒体关系及形状绑定timing，拒绝空头、截断、重复或外部媒体。结构通过仍不能证明视频可播放，必须目标PowerPoint人工验收。范围见docs/REVIEW_P2.md。

新0.1.2分发包尚需构建及隔离安装；不要使用旧dist/0.1.0作为整改交付。

## 保持的算法与单位

原 `abaqus_post.py` 按字节保留在 native/legacy_post.py；数学函数精确抽离、数值等价回归，不用SciPy等其它滤波替代Abaqus Butterworth。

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

每个成功数值结果生成 result.json、history.csv、stiffness.xlsx（保留内嵌曲线）、force_displacement.svg/png。批次生成 batch_results.json 和 stiffness_summary.xlsx。Abaqus双视角AVI复制为独立可追踪产物；数值checkpoint写在动画之前。

numerical、csv、excel、curves、animation、summary、report状态分别报告。完整阶段均通过才completed；部分失败为partial，数值/日志保留，不把缺动画的PPT说成完整报告。

PPT沿用原模板、版式与媒体插入/转换链。ZIP、slide、AVI关系、embedded media与timing验收，不用静态图冒充视频；最终播放效果必须在目标PowerPoint人工验收。

```powershell
stiffness-post --config C:\private\stiffness.toml result <job_id>
stiffness-post --config C:\private\stiffness.toml log <job_id>
stiffness-post --config C:\private\stiffness.toml cancel <job_id>
# 保存数值与媒体未变时，不重新读ODB即可重建Excel/曲线/PPT：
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

输入只读、分析前冻结副本并核验SHA；代码/配置/原算法/模板绑定计划。runtime需充足空间，原生执行串行，异常/取消清理本任务PID与出生身份，诊断保留。

PowerPoint已有会话时报告停止，不附着或退出用户应用；COM实例必须HWND定位PID并记录出生身份后才处理，清理只针对该实例。无法证明归属不强杀。真实Office进程行为/并发启动仍需专门验收。

见 docs/INTEGRATION.md、docs/VERIFICATION.md 和 PUBLISHING.md。未修改原程序、未上传仓库或执行计算。
