# Multica 交付清单

## 交付文件

主包：`dist/CAE-Toolkit-Release-0.1.0.zip`

包内包含：

- `CAEToolkit/`：统一 CLI、MCP、Skill 构建和扩展系统；
- 十二个项目源码；
- `CAEToolkit/dist/skills/`：13 个独立 Skill ZIP；
- `RELEASE_MANIFEST.json`：文件大小和 SHA-256；
- 根目录交接与发布检查文档。

## 目标机安装

1. 解压到新目录，例如 `D:\tools\CAE-Toolkit-Release`。
2. 进入该目录的 `CAEToolkit`。
3. 使用 Python >= 3.11 创建虚拟环境并激活。
4. 安装统一层及所需项目：

```powershell
python -m pip install .
python scripts/install_projects.py
```

5. 验证：

```powershell
cae capabilities
cae doctor
```

`capabilities` 应列出 12 个已登记项目。若仅安装部分项目，未安装项返回不可用属于预期。

## Skill 导入

1. 进入 `CAEToolkit/dist/skills/`。
2. 对每个 ZIP 解压，得到 `<skill-id>/SKILL.md`。
3. 在 Multica Skill 页面逐个导入该目录。
4. 将 `cae-orchestrator` 绑定给总控数字员工。
5. 按职责把项目 Skill 绑定给对应员工。
6. 同一员工可绑定多个 Skill；不要默认给所有员工绑定写操作能力。

## MCP 登记（可选）

安装 MCP 依赖并生成配置：

```powershell
python -m pip install ".[mcp]"
python scripts/export_mcp.py --output dist/mcp.json
```

将 `mcpServers` 配置登记到支持本机 stdio MCP 的运行时。生成配置不包含源码路径或密钥。

## 实机验收清单

- [ ] Multica 成功保存 13 个 Skill。
- [ ] 总控员工能根据任务选择项目 Skill。
- [ ] 至少一个员工成功发现并调用统一 MCP。
- [ ] `cae capabilities` 在目标机显示预期项目可用。
- [ ] 至少一个项目的 `--help` 通过统一入口调用成功。
- [ ] 使用获准模型完成一次真实 CAE 操作并核对产物。
- [ ] 记录实际软件版本、输入/输出哈希和失败恢复行为。

前六项属于统一层和接入验收；最后一项属于项目实机验收，不能由离线测试代替。
