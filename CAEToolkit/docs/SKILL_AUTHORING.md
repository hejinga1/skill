# Skill 编写规范

新 Skill 使用包内模板 `src/cae_toolkit/resources/skill-template.md`。`cae-skills create` 会自动生成相同结构。

## 必备章节

- 适用场景与不适用场景；
- 前置检查；
- CLI 与 MCP 调用方式；
- 输入参数表；
- 分阶段流程；
- 输出与验收；
- 失败、取消与恢复；
- 安全与工程边界；
- 实机验收状态。

## 写作规则

1. 命令必须与当前 CLI/MCP 契约一致，不写假设存在的参数。
2. CLI 统一使用 `cae run <project-id> -- <项目参数>`；查看帮助使用 `cae run <project-id> -- --help`。
3. MCP 同时列出业务工具名和关键参数字段；宿主添加前缀时以实际发现结果为准。
4. 区分 queued、进程完成、业务阶段成功和工程验收。
5. 所有写操作说明计划确认、输入哈希和输出目录规则。
6. 默认值必须来自源码或公开契约；用户未确认的关键工程参数不能静默使用默认值。
7. 未完成实机验收的能力明确标注，不用离线测试替代。
8. 长篇参数细节可拆到 `modules/`，但构建后的单个入口仍须满足 Multica 1 MiB 限制。

## 新增项目

项目 Skill 使用 `type = "project"`，在 `skill.toml` 的 `capabilities.provides` 登记业务能力。跨项目流程使用 `workflow`，总控使用 `orchestrator`，辅助功能使用 `extension`。
