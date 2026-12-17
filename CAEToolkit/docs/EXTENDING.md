# Skill、脚本与插件扩展

`skills/` 是 Skill 唯一维护源。现有项目旧 SKILL 不在构建时自动复制，避免同名内容分叉。编写规范见 [SKILL_AUTHORING.md](SKILL_AUTHORING.md)。

## 新增 Skill

```bash
python -m cae_toolkit.skills create my-workflow --type workflow --description "描述触发条件"
python -m cae_toolkit.skills validate my-workflow
python -m cae_toolkit.skills build my-workflow
```

生成的目录：

```text
skills/my-workflow/
├── skill.toml
├── SKILL.md
├── modules/       # 可选内容模块，按文件名顺序合并
├── scripts/       # 可选支持脚本，随 Skill 打包
└── references/    # 可选参考文件
```

`skill.toml` 登记类型、版本、能力和兼容 Agent。构建时扫描目录，不要求修改核心注册表。

## 修改现有 Skill

编辑 `SKILL.md` 即可。较长内容可移入 `modules/*.md`，构建时附加到入口文件。修改后重新构建，不需要安装项目核心。

## 添加项目或插件

- 新内置项目同时登记到根 `projects.toml`、`src/cae_toolkit/resources/projects.json`、`scripts/install_projects.py` 和 `scripts/build_release.py`；`profile=full` 会安装全部已登记项目。新外部项目仍可登记到外部 JSON 注册表，通过 `CAE_TOOLKIT_REGISTRY` 加载；格式见 `src/cae_toolkit/resources/projects.json`。
- 独立 Python 插件放在 `plugins/<id>/`，包含 `plugin.toml` 和 `main.py`，通过 `cae plugin <id> -- ...` 调用。
- Skill 支持脚本用于辅助 Agent，不应绕过核心的输入、确认和输出检查。

## 构建全部

```bash
python -m cae_toolkit.skills build --all
```

产物位于 `dist/skills/`。构建校验 Multica 的 512 个支持文件、8 MiB 支持文件和 1 MiB 入口文件限制。容量通过不代表 Multica 已实际导入，也不代表目标运行时允许执行脚本。
