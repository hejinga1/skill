# Skill 操作手册整改验收

## 完成内容

- 新增包内标准模板 `resources/skill-template.md`，`cae-skills create` 自动使用。
- 新增 `docs/SKILL_AUTHORING.md`，规定必备章节、CLI/MCP 写法和工程边界。
- 8 个内置 Skill 均补齐适用场景、前置检查、调用方式、输入参数、操作流程、输出与验收、失败/取消/恢复、实机状态。
- 总控增加七项目能力映射、调用路径和跨项目交接规则。
- ThreeBar 补齐 10 个参数及 prepare/inspect/classify/execute 阶段。
- HPCBridge 补齐接入、预检、提交、查询、恢复、下载和状态解释。
- HyperMeshExpert 补齐全局 CLI 选项位置、外部批准和脚本约定。
- 其余四个项目补齐真实参数、阶段、输出和验收规则。

## 自动检查

- 10 项单元测试通过。
- 内置 Skill 必备章节检查通过。
- 文档引用的 CLI 子命令/选项和 MCP 业务工具名与源码契约存在性检查通过。
- 新建 Skill 模板章节和占位符替换检查通过。
- 8 个 Skill ZIP 全部重新构建并通过 Multica 容量校验。
- 统一 MCP stdio 握手、工具发现和调用通过。
- wheel 重新构建，包含 Skill 模板资源。

## 验证边界

契约检查是静态存在性校验，不执行真实 CAE。命令示例中的路径、JSON 文件和计划文件需由实际任务生成；未在 Multica 实际导入，也不代表项目实机验收完成。
