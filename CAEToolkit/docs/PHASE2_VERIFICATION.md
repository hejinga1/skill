# 第二阶段验收报告

## 修复

- MCP 导出配置默认不再写入源码绝对路径；仅开发模式显式使用 `--source-root`。
- Skill 校验覆盖模块合并后的入口大小，并拒绝符号链接。
- Skill 和插件目录支持 `CAE_TOOLKIT_SKILLS_DIR`、`CAE_TOOLKIT_PLUGINS_DIR`。
- 插件入口默认 `main.py`。
- 发行包排除 `.egg-info`、测试残留、缓存、私有目录、压缩包和日志。

## 隔离迁移结果

将发行 ZIP 解压到全新路径后：

- 逐项目调用 setuptools 后端成功生成 8 个 wheel。
- 使用 `--no-deps --no-index --target` 成功隔离安装 8 个 wheel。
- 统一能力发现识别 7 个项目，版本与预期一致。
- 7 个项目经统一入口调用 `--help`，退出码均为 0。
- 已安装包中的 Tcl、native、三杆材料资产和报告资源存在。
- 新路径下发现 8 个 Skill 和 1 个插件，8 个 Skill 均重新构建成功。
- 安装态 MCP stdio 初始化、工具发现和 `cae_project_info` 调用通过。

## 发行包完整性

最终构建信息以 `dist/release-report.json` 为准。验证时：

- 清单中的 572 个文件 SHA-256 全部匹配；
- ZIP 内禁止目录/文件检查为 0 违规；
- 包含 8 个 Skill ZIP 和发行清单。

## 未通过/未执行

- 一次 `pip wheel` 调用超时；改用 setuptools `build_wheel` 后成功。
- 一次多项目 `pip install` 在 600 秒超时且未生成目标目录；改为逐项目构建 wheel 后隔离安装成功。
- 当前沙箱默认临时目录不可写；涉及临时目录的测试显式指定项目 `.tmp`。
- 未在实际 Multica 工作区导入 Skill。
- 未执行真实 HyperMesh/SimLab/Abaqus、集群、ODB 或 Office 验收。
