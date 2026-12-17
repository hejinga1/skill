# GitLab 源码交付与 CI

本项目作为独立仓库交付，CI 脚本不依赖 `D:\skill` 或另一个项目目录。上传前由所有者确认仓库地址、可见性和原代码/算法/材料/模板的分发授权；私有仓库也不自动解决授权问题。

## Pipeline

`.gitlab-ci.yml` 要求带 `windows`、`python` 标签的 Windows Runner，建议 Python 3.12（含 venv/ensurepip 和 Tk/Tcl），临时目录可写，并可访问批准的依赖源。无需 HyperMesh、SimLab、Abaqus、Office、HPC 账号或许可证。

`scripts/ci_verify.py` 会检查源码元数据，在临时虚拟环境安装依赖和项目、构建 wheel/sdist、逐字节核对源码/原生资源/文档，再在另一个干净环境安装 wheel。`installed_probe.py` 使用 Python `-I` 核对安装位置、版本、MCP 工具/Schema 和只读 `pingbigaimesh_runtime_info` 响应；不调用建模、求解、上传、取消真实作业等工具。构建和安装环境会清除 `PINGBIGAIMESH_*`、HyperMesh 路径及用户 Python 注入变量。

仅通过后的 `dist/ci/` 作为 14 天 CI 产物保留，包含 wheel、sdist 和 verification.json；失败包不自动交付。没有自动发布 Release、包注册表或 Git 提交/推送。测试套件已移除，报告记录 `tests=not_run_removed`，不产出 JUnit；passed 仅表示源码、打包和安装接口验证，不表示单元测试通过，也不是原生或物理验收。

## 本机安全检查

```powershell
python scripts/ci_verify.py --validate-only
```

这只检查版本和资源路径，不安装、不构建。完整脚本可在授权的构建工作区运行，但需要下载依赖；不修改全局 Python 环境。已有 `dist/ci` 时拒绝覆盖，不自动删除旧成果。

## 上传与后续发布

- 先检查 .gitignore 和待提交清单，不上传 .venv/.runtime/state、日志/outbox、私有配置、凭据或真实模型/快照；文件名排除不是完整秘密扫描，所有者仍需审查内容。
- 配置示例只保留占位/空软件路径，目标用户在自己的私有配置中填写。不要给本 CI 注入真实 HPC/SSH 凭据。
- 不复制虚拟环境，别人从源码安装或下载通过验证的 wheel 后重新配置软件路径。
- 交接必须明确成果路径/SHA、单位、实际组件映射、验收范围、引用未迁移项与 cleanup_required；交接 JSON 不是身份或本次人类确认。
- 仓库/授权明确后再由用户决定提交、推送与版本 Release。当前配置不表示已上传或已在 GitLab 运行。
