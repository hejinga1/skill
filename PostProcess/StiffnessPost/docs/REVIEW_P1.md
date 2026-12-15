# P1 修复范围与回归验证（历史阶段记录）

当前0.1.2的P2整改见REVIEW_P2.md；下述88项测试和旧包状态是P1阶段记录，不是当前分发包验收。

本次仅补齐P1，不修改数值算法、单位、P2整体状态/报告计划策略或PPT媒体验证。

## 1. 旧任务恢复必须显式确认

`worker.reap`改为启动前检查，不再自动调用`recover`。已有`cleanup_required=true`任务阻止新原生工作；queued/running任务的worker已退出或启动租约过期时，保留有效检查点并登记interrupted/cleanup_required=true，再返回`RECOVERY_REQUIRED`及旧job_id。

先调用`recover_job(job_id, confirmed=true)`或CLI `recover <旧job_id> --confirmed`。清理成功才清除标记；恢复过的interrupted任务不会因旧worker身份再次被阻塞。恢复只处理原有PID/出生身份登记，未修改进程归属规则。

## 2. 检查点提交保持上一代可读

旧流程先覆盖batch_results.json、再更新检查点摘要；两次写入间中断会使上一代摘要失效。

新流程使用检查点v2：

1. 在输出目录`.checkpoints/`中写新的独立数值快照，不覆盖旧快照。
2. 原子替换job目录`numerical_checkpoint.json`，登记快照路径/摘要和job/plan/code绑定。
3. 最后更新用户可见的`batch_results.json`。

步骤1或2失败可继续加载上一代；步骤3失败可加载已经提交的新一代。未登记快照不用于恢复；登记快照损坏或绑定不一致则拒绝，不通过扫描旧快照绕过校验。`results_path`指向登记快照，报告重建不依赖固定批次文件名。

已有v1检查点保持原路径/摘要严格读取；下一次保存使用v2。快照保留且需要额外输出空间，不自动清理。本修复验证的是写入错误/进程中断一致性，不承诺断电后的文件系统持久性。

## 3. 原生异常后的数值保留

分析进程返回CANCELLED、TIMEOUT或PROCESS_CLEANUP_FAILED时，NativeExecutor仍读取本次任务目录的回执，核对job_id、输入摘要、原算法摘要、success以及有限数值/历史行/拟合参数。有效数值通过异常携带给worker，先登记检查点再传播原错误；不继续媒体复制、导出、报告或下一个ODB。取消仍为cancelled，保留有效数值的超时/清理失败为failed；清理失败仍要求显式恢复。没有有效回执时保留原错误，不伪造数值成果，也不扩展inspect恢复策略。

保存检查点本身失败时仍传播原生错误，尤其不清除PROCESS_CLEANUP_FAILED对应的清理要求。首次检查点无法写入时不能保证数值已登记；原生回执及诊断保留，不将磁盘写入失败说成保存成功。

## 4. 纯数值检查点不携带未登记媒体

checkpoint.save使用独立数据副本。双视角路径只有在animation阶段passed且两项摘要均已登记时才保留，否则从该代数值快照移除；不修改worker正在处理的原生结果。媒体复制/摘要登记后的检查点仍保留媒体信息。最早检查点提交后中断可重新计划并实际重建CSV/Excel/曲线；没有双视角媒体时PPT仍失败，不冒充完整报告。

## 5. 验证

新增`tests/test_p1_durability.py`共18项：待清理任务、死worker、过期启动租约、未确认拒绝/确认后放行、原生启动前阻塞；v1/v2三处写入失败；原子替换时OSError/KeyboardInterrupt；结果摘要、job/plan/code、路径与snapshot_id异常拒绝。

新增`tests/test_p1_native_recovery.py`共38项：三类原生异常保留有效数值并停止后续阶段、显式清理后实际重建CSV/Excel；最早检查点中断后重建曲线；未登记媒体副本隔离；错误job/input/algorithm绑定、success、summary、history、非有限数值和拟合参数拒绝；inspect不补救；检查点保存失败不掩盖清理要求。

本次全量离线测试：**88 passed in 10.74s**。Python 3.12.13测试进程临时追加已有Python3.11库目录，补充纯Python openpyxl3.1.5依赖；Pillow实际使用12.2.0。未安装/复制环境或添加运行时路径依赖。默认环境仍缺openpyxl，需按pyproject声明安装。

原算法/模板摘要、正负方向数值回归、CLI/MCP 11工具发现及现有P1检查通过。`test_p2_unchanged.py`仍通过：零数值成功的partial/报告计划策略、空AVI文件头可通过结构检查的旧行为未改。复审发现的P2（reap忽略已写终态回执、误判中断并阻塞新任务）本次也未修复。

未启动真实Abaqus或PowerPoint、未清理真实进程、未发布或重建分发包。当前dist仍为0.1.0，不代表本次源码修复已打包。真实ODB、动画/播放和Office进程行为仍需单独验收。
