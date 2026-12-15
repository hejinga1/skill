# StiffnessPost 0.1.2 P2 整改

本次不修改原数值算法、单位、Butterworth、模板或原媒体生成脚本；不执行真实Abaqus/Office。

## 状态与报告准入

零数值成功（含空批次）返回failed，不调用汇总/报告生成。报告重建必须存在success=true且numerical=passed的数值项；旧partial但没有数值成果也拒绝。混合成功/失败仍为partial，已验证数值的失败/取消任务继续按P1检查点与显式恢复规则重建导出。

## 完成回执

API观察与worker启动检查使用同一terminal_receipt读取规则。旧worker退出但已写完整匹配job_id的终态回执时，先将该终态同步到账本；没有清理要求则不误判interrupted，不自动清理进程。有cleanup_required的终态仍阻止新原生工作并要求用户显式recover。

## AVI/PPT结构检查

AVI检查RIFF范围/块边界/填充、hdrl/avih/strl视频格式、正帧率/尺寸、movi帧内容和声明帧数；无压缩帧检查尺寸所需最低数据量。空12字节AVI头、不完整流/帧或截断文件拒绝。经典AVI及帧数一致的AVI/AVIX分段结构可检查；未知编码仍不进行解码。

PPT检查ZIP唯一part、实际演示文稿slide关系、视频/嵌入媒体关系类型和内部目标、AVI content type、唯一媒体引用、形状ID与对应video timing目标。空timing、重复媒体、外部链接、错误形状/关系/类型均拒绝。原生AVI复制前也做容器检查。

**通过结构校验不等于可播放、双视角正确或编解码器可用。**结果始终要求requires_manual_PowerPoint_check；最终必须在目标PowerPoint实机播放和人工查看。

## 离线验证与交付

整改后全量测试：104 passed in 10.86s。覆盖P1保持、零数值失败/旧partial拒绝、终态回执对齐，以及AVI/PPT结构异常。测试使用现有openpyxl3.1.5/Pillow12.2.0，不安装全局运行依赖。

当前缺setuptools>=68/wheel，联网安装构建工具两次超时；本次尚未生成0.1.2 wheel/sdist，旧dist/0.1.0不是整改交付。构建与隔离安装完成后才能声称分发包一致。见D:\skill的RELEASE_CHECKLIST.md；未提交、上传或变更分发授权。
