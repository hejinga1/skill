# 验证记录

## 已执行（离线）

- 提取前的源码审查确认继承Slurm包校验、远端SHA、flock、标记/回执及账本机制。
- 继承的Slurm离线回归：211 passed、1 skipped；所有SSH/SCP/shell/Slurm调用均被内存协议模拟替换。
- 当前完整测试：260 passed、1 skipped；跳过项是当前文件系统大小写一致条件下无法复现的目录大小写场景。覆盖票据、快照、重算/幂等、未知回执恢复、账号/文件权限、软件草稿、诊断、共享拒绝/人类回执、监控/outbox、CLI/MCP、草稿清理、cancel/delete 预检 token、`--wrap` 拒绝和远端 `python3` 要求。
- 新增 onboarding 离线测试：状态机、登录地址+账号配置、不接收密码/密钥、尽力探测（含空结果）、共享模式缺适配器拒绝、主机/账号/工作区校验、路径转义还原、SSH 密钥路径枚举、只读 HOME 的 state 目录覆盖、batch-like PATH 缺失警告。
- 新增 0.2.1 测试：裸求解器命令拒绝、脚本文本必须引用绝对路径、check_environment 解析裸名到绝对路径、受管 PATH 注入位置、失败归类（command not found/module/license）、worker 写入 failure_evidence、脱敏豁免路径但保留密码脱敏、Abaqus SMALauncher 模板（abaqus_v6.env/mp_host_list/license/ulimit/`set -eo`）。
- MCP实际本地stdio初始化和标准结果验证通过；MCP session 在同一配置路径下保持稳定，重启不再使未使用票据立即失效。
- EHPC 真实冒烟：System32 OpenSSH 连接、profile/远程工作区校验、Slurm/Abaqus 命令解析、831 MiB INP 上传与预检均通过；作业 11588 已真实提交并进入 RUNNING，独立 worker 与每 30 分钟监控已启用。正式求解结果、许可证容量和 ODB 正确性仍未验收。

- 非 editable wheel 在隔离目标安装通过，阻断Hermes/gateway/desktop/onboarding/tools导入后仍可发现21工具并返回注册提醒。
- wheel与源码24个Python文件一致；sdist排除实际state、数据库、日志与虚拟环境。

测试中的slurm状态和软件完成标记是模拟数据，不是实际计算。

## 未执行

- Portal账户注册、SSH凭据设置、主机钥信任核验。
- `hpcbridge onboard --setup-key` 的 ssh-copy-id 交互、真实主机指纹核对和 ProxyJump 链路。
- 目标求解器的正式运行、module/license 容量、MPI/资源行为和真正求解结果验收。
- 真实集群控制、取消、恢复的完整故障演练；当前只完成提交与查询冒烟。
- ODB 下载、哈希校验和结果工程验收。
- 飞书/Multica真实认证与消息投递、共享部署安全测试。
- 远程CI运行、代码仓库提交/上传。

## 真实验收建议

使用明确授权的测试账号和小型作业；先核对官方Portal和SSH身份，按模板/Agent草稿分别预检确认，验证文件SHA与目录、lost-reply恢复、未知提交不重复、个人作业owner、取消与结果日志。单独验证monitor生命周期和通知失败重试。输入/账号/模板不确定或无法判定求解成功时必须报告unknown，不放宽校验宣布成功。
