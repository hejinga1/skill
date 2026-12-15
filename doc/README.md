# 仿真工程师共享建模知识与三杆弯设计（内部）

用户明确：学习模型建法，部分操作可复用到其他仿真；同时学习各自参数的设置，不把案例常数当固定模板。SOP仍仅参考。当前已经建立内部只读知识和修订设计；总控执行工程、通用原语工具、HM库存/持久后台均未实现，也未注册Agent/MCP或启动仿真。原模型/材料及衍生资料的分发边界未改变。

## 阅读顺序

1. [DECISIONS.md](DECISIONS.md)：D01–D09，区分设计/知识政策与真实执行批准。
2. [MODELING_METHODS.md](MODELING_METHODS.md)：13个可复用操作、对象关系、前提/依赖、三杆弯组合、跨场景边界。
3. [PARAMETER_KNOWLEDGE.md](PARAMETER_KNOWLEDGE.md)：参数意义/单位/作用域/来源/设置依据、当前10个公开字段与未暴露参数。
4. [MODELING_KNOWLEDGE.json](MODELING_KNOWLEDGE.json)：13操作、16参数族、三杆弯知识组合与未验证的跨场景候选，不是执行请求。
5. [INP_REFERENCE_STUDY.md](INP_REFERENCE_STUDY.md)：14份既有模型的建法、参数与引用证据，案例不能证明生产可用。
6. [SOP_ADAPTATION.md](SOP_ADAPTATION.md)：参考建议、实际能力与任务级核验；原`中框三点弯仿真SOP-20260429.docx`不要求严格复刻。
7. [THREEBAR_ENGINEER_DESIGN.md](THREEBAR_ENGINEER_DESIGN.md)：v0.3，共享知识/参数/场景与角色/内核、计划/审批/状态/适配器设计。
8. [REFERENCE_PROVENANCE.md](REFERENCE_PROVENANCE.md)与[REFERENCE_MANIFEST.json](REFERENCE_MANIFEST.json)：14参考文件身份/SHA、23代表证据及需复核范围；追溯不是新模型标准。

## 使用与边界

- 先理解模型对象及物理目的，再选择共享操作/场景组合和对象级参数。保留/新建/修改均要明确，不能默认删附件或合并多角色。
- 参数记录区分案例观测、工具默认、材料库、求解器默认、建议、任务确认和未知；缺作用域/单位/依据/工具入口不能直接执行。
- 部分操作可迁移跌落、拉压、粘接等，但不是这些场景已完成实现/验证；当前ThreeBar复合写流程不能用来“只改接触/材料”。
- 原三杆弯时间域滤波/首加载拟合、质量缩放/方向策略保留为场景建议，不自动传播到其他仿真。暂无通用质量/能量判据。
- 上轮INP参数验收/频率增强保持原样且单列为历史实现；不是本轮建模方法学习的核心，也不是通用INP验证器。
- 内部知识/真实模型/材料曲线不作为公共包数据或CI夹具。参考文件只读，模型运行/修改/提交/控制仍需本次明确批准。

## 只读一致性检查

```bash
PYTHONDONTWRITEBYTECODE=1 python check_modeling_knowledge.py
```

检查操作/参数关联、依赖、文档链接、参数语义/源码绑定及版本、14参考INP的文件集合/大小/SHA和23代表证据；需读取约2.9GB参考文件。不启动CAE，不验证求解或物理结果；依据变化给出FAIL/needs_review和受影响知识，不自动刷新清单或限制新任务模型。适配器与工程内核可后续按已批准设计实施，但知识JSON/设计布尔值本身不授权执行。
