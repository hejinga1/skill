# GitLab 源码交付与 CI

本项目作为独立仓库交付，CI 脚本不依赖 `D:\skill` 或另一个项目目录。上传前由所有者确认仓库地址、可见性以及代码、官方帮助解析产物的分发授权；私有仓库也不会自动解决授权问题。

## Pipeline

`.gitlab-ci.yml` 要求带 `windows`、`python` 标签的 Windows Runner，建议 Python 3.12（含 `venv`/`ensurepip`），临时目录可写，并可访问批准的依赖源。CI 无需 HyperMesh、许可证、模型、HPC 账号或网络访问真实软件。

`scripts/ci_verify.py` 会检查源码元数据，在临时虚拟环境安装项目和 `[mcp]` 依赖、构建 wheel/sdist、核对源码与分发文档，再在另一个干净环境安装 wheel。`scripts/installed_probe.py` 使用 `python -I` 核对安装位置、版本、7 个 stdio MCP 工具及 `hmexpert_runtime_info` 只读响应；CI 配置固定为 `execution.mode = "disabled"`，不创建批准、不创建作业、不启动 `hmbatch`。

仅通过后的 `dist/ci/` 作为 14 天 CI 产物保留，包含 wheel、sdist 和 `verification.json`；失败产物不自动交付。没有自动发布 Release、发布包注册表或 Git 提交/推送。测试套件已移除，报告记录 `tests=not_run_removed`，不产出 JUnit；CI `passed` 只表示源码、打包和安装接口验证，不表示单元测试通过，也不是 HyperMesh 实机或工程验收。

## 本机安全检查

```powershell
python scripts/ci_verify.py --validate-only
```

这只检查版本、源码清单和分发文档路径，不安装、不构建。完整脚本可在授权的构建工作区运行，但需要下载依赖；不会修改全局 Python 环境。已有 `dist/ci` 时会拒绝覆盖，不自动删除旧成果。

## 上传与后续发布

- 先检查 `.gitignore` 和待提交清单；不上传 `private/`、`.venv`、状态/工作区、模型、日志、任务账本、API 索引或真实文档快照。文件名排除不是完整秘密扫描，所有者仍需审查内容。
- `config.example.toml` 只保留空软件路径和 `mode="disabled"`；目标用户在私有配置中填写实际路径。
- 当前代码和第三方资料分发许可未确定；不得因 CI 通过就添加 LICENSE、发布 Release 或上传公共仓库。
- 交接必须明确成果路径/SHA、配置模式、验收范围和未验收边界；CI 报告不是 native 或物理验收证据。
