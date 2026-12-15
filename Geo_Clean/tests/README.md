# Geom-Clean 测试

全部测试**不启动 HyperMesh、不调用 hmbatch、不访问网络**，只验证纯逻辑、守卫契约和执行器环境拼装。运行：

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
```

当前 120 项（Windows 无开发者模式时符号链接用例自动跳过）；test_packaging.py 覆盖包 manifest、安装版数据根和私有配置相对路径。

| 文件 | 覆盖 |
|---|---|
| `test_codec.py` | Tcl 转义（`\ " $ [ ]`、控制符、NUL 拒绝）、值编码（非有限数拒绝、嵌套容器）、hex 请求文件往返（含空格/元字符/中文 Windows 路径） |
| `test_config.py` | 示例/本地配置合并、未知字段拒绝、名称规则校验（未知规则/缺捕获组/重复）、补面方法与缝合公差、原生重试次数默认值、可执行文件缺失、非 ASCII 暂存目录回退 |
| `test_paths.py` | 指纹稳定性、原子拷贝、符号链接目标拒绝、默认任务目录 `<stem>_MMDD_HHMM` 与同分钟冲突后缀、工作区工件越界拒绝、`accept`/`finalize`/`cleanup` 行为、`preserve` 保留登记；原地模式仅接受 HM、验收后原子替换、清理后取消保护原文件、提交前清理失败保护原文件、失败清理删除生成 HM |
| `test_analysis.py` | 连通分组、完整闭环 vs 开放链（不 spline）、缝隙定位、几何身份（缺数据返回 None）、意图覆盖 |
| `test_naming.py` | 组件按名称归并：默认 Assembly 门禁分离不同归属；`merge_requires_assembly: false` 时跨 Assembly 同名合并、复用已有目标、冲突报告关闭 |
| `test_runner.py` | 缺陷签名跨保存稳定；完整清理调用顺序为修复→成体→合并→合并后扫描→最终验收；默认复制模式保持源文件；原地模式成功替换、失败/运行前取消/提交临界区取消保护原文件、STP 拒绝、修改前后 SHA-256 与工作目录清理 |
| `test_services_guards.py` | 无调用者拒绝（fail closed）、工作区外路径在执行前被拒、输出不覆盖输入、已有输出在执行前被拒、审计记录（调用者／相对路径／失败也记录）、实体 ID 校验、删除与补缝不可同批、缝隙组不共享边界、单次一个缝隙/一个实体组、补面方法与缝合公差透传、强制 `model_sha256` |
| `test_caller.py` | 身份格式校验、工作区判定（绝对路径/逃逸/符号链接/后缀/空文件）、输出必须不存在、审计 JSONL 有界性 |
| `test_step_context.py` | STEP 实体/薄壳名称与单位识别、注释过滤、同名混合意图、大注释跨内存映射扫描 |
| `test_mcp_contract.py` | 三个服务的工具名与入参 Schema 契约、`organize_components` 的三次原生会话超时 |
| `test_executor_env.py` | 取消文件、`hwdesktop` 环境变量与 TCL_LIBRARY、批处理目录自清理、进程内原生锁互斥、原生启动偶发失败的识别（仅 banner 非零退出重试）、完整日志 bootstrap 标记扫描与跨块标记识别 |
| `test_server_boundary.py` | 缺少身份拒绝构建、环境变量注入身份、注册工具与契约一致、子进程参数包含身份、**真实子进程无身份启动即失败** |

`tests/smoke_handshake.py` 是一次性冒烟脚本（不在自动发现范围）：带身份启动真实 MCP 服务并完成 stdio `initialize` 握手。

## 尚未覆盖（需要真实环境或后续工作）

- 真实 HyperMesh 原生操作（需要许可证和模型文件）。
- `runner.py` 命令行与 `mcp_client.py` 的完整 stdio 会话生命周期（需要子进程编排；握手已有一次性冒烟脚本）。
- `analysis.analyze_snapshot` 的完整缺陷分类矩阵（需要构造原生快照夹具）。
- 平台后端注入身份后的端到端联调（属于平台侧工作）。
