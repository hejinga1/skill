# 安全边界

- 云端只绑定127.0.0.1，外部可达性由操作人配置的可信HTTPS/私网隧道决定。没有自动公网发布、系统服务、开机自启或持久隧道。
- HTTP API要求独立Bearer密钥，拒绝浏览器Origin、未知路由、超限JSON和路径穿越。客户端强制远程HTTPS、验证证书、禁止重定向，不携带TeamX密钥到云桌面。
- 密钥为小队级，不是多租户用户身份；不互信的小队需独立state/密钥/端口。上传目录和下载目录由操作人配置，不接受模型生成的任意服务器路径。
- 上传在独立UUID目录；校验SHA-256后才准备计划。只接收HM/STEP，分块大小256KiB、模型最大512MiB。最多1000模型/1000案例；磁盘配额和保留期由操作人管理。
- 原生操作固定为inspect/classify/execute，使用server保存的计划。没有shell、任意Tcl、脚本URL、注册表、桌面截图或全盘文件工具。
- MCP提交操作不等于授权。真人必须在云桌面 `review` 之后用相同digest批准；不暴露approve API。可见的digest用于匹配具体计划，不是密钥或通用授权签名。
- 调用者不能传confirmed=true绕过批准；只有已批准Worker内部调用后端confirmed=True。上层页面确认不能替代检查后的执行授权。
- 如果Agent与批准CLI运行在同一Windows账号且可任意使用shell，则这个隔离不成立。生产部署应分开机器/账号，Agent只持有队列密钥，云端state与批准CLI仅对操作人可访问。
- 单Worker、失败阻断、running不重领。若后端报告软件进程清理未确认，整个队列全局阻断后续领取，不能只换case后继续运行；操作人核实软件已退出后，应保留旧state并初始化新state。接口不能中断执行中的软件；手工关闭Worker后先核对其软件进程和诊断，禁止直接重试。
- 文件结果验收包含HM/双INP存在和摘要，已有后端进一步验收实际INP参数；不是求解或工程物理正确性证明。
- 输出只允许本案例目录中的HM/INP/JSON/TXT/LOG，不能读取agent.key、输入根或私有配置。下载不覆盖用户文件。

## Windows目录权限

init生成密钥时不打印内容，但Windows chmod不是完整ACL保证。操作人应检查私有state及客户端配置目录权限。

在目标私有目录上，使用Windows安全属性移除无关用户访问，仅保留操作人/SYSTEM/必要管理员。若用命令行，请先确认实际账号再设置ACL，例如对**新建的专用目录**执行：

```powershell
# 示例：不要对原项目、用户主目录或共享模型目录执行
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
icacls D:\CloudSimPrivate /inheritance:r /grant:r "${identity}:(OI)(CI)F" 'SYSTEM:(OI)(CI)F'
```

该ACL操作不由安装脚本自动执行。按你的IT策略保留备份/管理员权限。凭据、运行数据库、模型、许可证及本机配置不得进入发行ZIP。

## 诊断

云端异常返回通用错误，不把异常原文作为远程结果（它可能包含路径或配置）。实际软件诊断持久保存在state/diagnostics；按私有工程数据处理。不要把模型数据和日志发布公网。
