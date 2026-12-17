# GitLab 源码交付与 CI

本项目作为独立仓库交付，CI脚本不依赖D:\skill或另一个项目目录。上传前由所有者确认仓库地址、可见性和原代码/算法/材料/模板的分发授权；私有仓库也不自动解决授权问题。

## Pipeline

`.gitlab-ci.yml`要求带`windows`、`python`标签的Windows Runner，建议Python3.12（含venv/ensurepip和Tk/Tcl），临时目录可写，并可访问批准的依赖源。无需HyperMesh、SimLab、Abaqus、Office、HPC账号或许可证。

`scripts/ci_verify.py`会检查源码元数据，在临时虚拟环境安装依赖和项目、构建wheel/sdist、逐字节核对源码/原生资源/文档，再在另一个干净环境安装wheel。`installed_probe.py`使用Python -I核对安装位置、版本、MCP工具/Schema和只读响应；不调用建模、求解、上传、取消真实作业等工具。

仅通过后的`dist/ci/`作为14天CI产物保留，包含wheel、sdist和verification.json；失败包不自动交付。没有自动发布Release、包注册表或Git提交/推送。测试套件已移除，报告记录`tests=not_run_removed`，不产出JUnit；passed仅表示源码、打包和安装接口验证，不表示单元测试通过，也不是原生或物理验收。

## 本机安全检查

```powershell
python scripts/ci_verify.py --validate-only
```

这只检查版本和资源路径，不安装、不构建。完整脚本可在授权的构建工作区运行，但需要下载依赖；不修改全局Python环境。已有dist/ci时拒绝覆盖，不自动删除旧成果。六仓库的两份CI脚本保持同一版本，修改时同步并复验。

## 上传与后续发布

- 先检查.gitignore和待提交清单，不上传.venv/.runtime/state、日志/outbox、私有配置、凭据或真实模型/快照；文件名排除不是完整秘密扫描，所有者仍需审查内容。
- 配置示例只保留占位/空软件路径，目标用户在自己的私有配置中填写。不要给本CI注入真实HPC/SSH/飞书凭据。
- 不复制虚拟环境，别人从源码安装或下载通过验证的wheel后重新配置软件和许可证。
- 交接必须明确成果路径/SHA、单位、实际组件映射、验收范围、引用未迁移项与cleanup_required；交接JSON不是身份或本次人类确认。
- 仓库/授权明确后再由用户决定提交、推送与版本Release。当前配置不表示已上传或已在GitLab运行。
