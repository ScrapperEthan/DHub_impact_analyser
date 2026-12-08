# V1 调查语言、界面与 Checklist 报告语言

2026-12-04 · 英文调查与中英文报告规则。 [当前实现与验证](../../current-status.md)

分析页继续提供 **English / 简体中文**，默认 English。该选择控制应用界面与新报告的解释文字。Main、Domain、Code 使用共同的英文调查、资料快照和证据规则。正式报告以同一份英文评估生成供 BA、Dev、QA 审阅的 Impact Assessment Checklist。 [V1 报告规格](README.md)

## 1. 统一英文调查（强制）

内网 Confluence 文档为英文。无论用户输入中文还是英文、选择哪种报告语言，调查阶段均使用英语：

| 内容 | 语言与约束 |
| --- | --- |
| 原始需求 | 原样保存，保留 Jira、名称、明确约束、原文引用；不覆盖 |
| Normalized Requirement | 英文；忠实转换需求、条件、例外、范围和未决问题，不自行补充假设。依据 Glossary 使用项目实际术语 |
| Investigation Plan / Replan | 英文，包括 goal、scope、candidate steps、任务、理由及备注 |
| Delegation / Investigator Findings | 英文，包括任务、rules、implementations、code hints、coverage、conflicts、open questions 等生成文字 |
| Confluence 搜索 | `search_documents` 的 query 必须是英文业务术语、实际英文标题、缩写或精确标识符；中文需求先按语义和 Glossary 转为英文搜索词。零命中时用英文同义词、短语、FD/页面目录缩小或扩大范围，不用中文关键词重试 |
| Code / CodeGraph 查询 | 英文自然语言及原样的真实 symbols、路径、配置键、接口等；精确匹配不翻译标识符 |
| Checklist | 英文调查指南与动态生成的具体英文核查项分离；两种终稿复用同一冻结评估的 module/check ID、问题、范围及状态语义 |
| 原始证据 / Trace | 保留原文、原始工具参数及结果，生成的计划和调查说明为英文，不按 UI 语言改写历史 |

例：中文需求“取消 Outbound 强制营销活动的频控豁免”应先依据术语转换为 “Remove the Frequency Cap exemption for Outbound Mandatory Campaigns.”，搜索 `Frequency Cap`、`Mandatory Campaign exemption` 等英文短语。实际术语须由 Glossary 和来源校正，示例不是项目业务结论。

Confluence 和代码检索规则属于调查员的共享职责，Chat 调用相同 Investigator 时也须遵守英文检索及英文调查交接；Chat 的用户可见回复跟随当前对话语言，明确指定的语言优先，无法判断时默认英文；不受报告 locale 控制。离线非样例路径也不得把中文用户原文直接作为英文资料的关键词；不能可靠标准化时报告限制，不编造查询或证据。禁止中文检索关键词进入 Confluence 查询的可验证约束需覆盖工具入口或调用边界（不改写实际原始证据/精确定位字段）；失败可让 Agent 用英文重新组织查询，不静默删除中文词。

## 2. 报告字段语言契约

| 内容 | English | 简体中文 |
| --- | --- | --- |
| 应用导航、按钮、历史、运行状态、计划与 Trace 控件、普通界面错误 | English | 中文 |
| 报告标题、固定章节、字段标签、耦合域 / Module 名称、Checklist 问题（含动态新增核查项）、BA/Dev/QA、核查状态和评估类型、签字栏、计数标签、证据标签 | English | English |
| Requirement Summary / Executive Summary、假设、适用条件、Checklist conclusion、影响原因、BA/Dev/QA 建议、雷达理由、QA 回归场景、Domain 调查范围与覆盖说明、Open Questions / Dependencies 的实际问题和解释、系统生成的报告降级说明 | English | 简体中文 |
| 原始需求、用户提供的 Jira/标题/类型/姓名/日期、正式系统名称、代码/配置标识符、证据 ID、引用原文和定位 | 原样 | 原样 |

中文模式是 **English Checklist + Chinese explanations**，不是全中文 Checklist。正文保持专业自然的中文，Campaign、Treatment、Frequency Cap、Promotion、BOE、PROD、Inbound、Outbound 等项目术语优先沿用 Glossary 和来源中的英文；必要时首次附中文解释。不能将明确业务概念误译或改变适用条件。结构字段名、枚举、稳定 ID 不变。固定结构标签与应用 UI 翻译分离，不能对报告容器直接使用当前界面语言翻译所有标签。新报告的动态新增 Checklist question 也是英文；待澄清问题（Open Questions 的内容）则是解释性内容，随报告语言。

示意（虚构，仅展示格式）：

| Field | English Report | Chinese Report |
| --- | --- | --- |
| Module | Decision Kernel | Decision Kernel |
| Role | Dev | Dev |
| Question | Does Inbound share the affected Frequency Cap implementation? | Does Inbound share the affected Frequency Cap implementation? |
| Status | Potential impact | Potential impact |
| Conclusion | Check whether Inbound and Outbound share the affected Frequency Cap function. | 需要核查 Inbound 和 Outbound 是否共用受影响的 Frequency Cap 方法。 |
| Evidence | 同一实际证据 ID（示意不填） | 同一实际证据 ID（示意不填） |

## 3. 生成阶段隔离与 Canonical Assessment

1. 接收原始需求并标准化为英文调查需求，保留原文供需求信息提取、精确引用和证据校验。Main 按英文指南规划调查并输出精简 Findings、缺口和待复核的证据窗口，计划记录任务状态。Domain/Code 使用同一套英文交接与取证规则。
2. 调查结束后，Main 在英文评估时间内读取选中的证据窗口，再用独立消息、Report Schema 和英文写作规范生成 Canonical Assessment。按原有 Schema 和证据规则校验 module/check ID、状态、证据和工具跨度、影响分类、适用范围、回归场景、覆盖与缺口。应用将校验后的结果作为冻结结论。
3. 仅在终稿阶段使用保存的 report locale。英文可以直接使用经过校验和英文表达规范的 Canonical Assessment；中文从同一冻结结果本地化允许的解释文字。终稿阶段不可调用调查工具、重新派单或重新判定影响；可由 Main 的独立阶段/无工具模型调用实现，无需新 Agent。使用 `main-writing-common.md`（Chat 与 Report 共用）、`main-writing-report.md` 及独立的 `report-style-en.md` / `report-style-zh.md`。11 组中英文配对 Few-shot 覆盖 Impact Reason、Dev Check、Coverage、BA Check、QA Scenario、Open Question、Summary、跨组件 Potential impact、具体 Checklist、相同条件下变更前后行为及可确认或排除影响的验证依据。英文评估中的建议测试输入、数值、断言与适用范围在中文说明中原义保留。英文评估负责建立完整解释与行动建议；中文本地化仅调整获准字段中原有内容的语序与表述，不新增事实、机制、定义、例子或任务。英文调查阶段不加载中文终稿规范。
4. 固定英文结构由程序提供。动态核查问题、ID、顺序、状态、影响类型、证据与跨度引用、回归关联和原始引文取自冻结的英文评估。终稿按字段允许列表翻译说明，包括覆盖范围、结论和缺口，并保留回归前提、适用条件和例外的原意。计数、雷达状态与签字状态由程序计算。中文生成失败时，报告显示已校验的英文结果、实际证据及失败提示。 [动态 Checklist](dynamic-checklist.md)
5. 保存与回放时保留 Canonical Assessment（或等效可复用的英文结构化结果）及所选语言的报告，复用同次 run 的证据与 Trace，不重复调查。V1 不强制新增报告内即时切换或额外 API；但同一 Canonical Assessment 应可生成两种语言版本供验收，后续可复用。独立真实模型运行可能存在随机差异，验收跨语言一致性必须以同一冻结结果为基础，而非要求两个独立 LLM 调查逐字一致。

## 4. 界面切换与兼容

| 行为 | 预期 |
| --- | --- |
| 首次进入 | 默认 English，切换立即更新应用 UI，保留输入及当前运行，浏览器记住偏好，分析与聊天共用 UI 偏好 |
| 提交新分析 | 按提交时所选语言生成终稿解释；始终英文调查与英文 Checklist |
| 运行中切换 | 通用 UI 即时更新；已提交运行按原选择完成，调查行为不变，新选择用于下一次提交 |
| 打开历史 | 页面框架按当前 UI 语言；新报告固定英文结构及原生成语言正文。旧 V0/V1 报告保持原有正文、标题、标签和模板语义，不用新模板或语言规则重算历史 |

`POST /api/runs` 保持现有 `requirement`、可选 `locale`（`en` / `zh-CN`，默认 `en`，无效值返回 422）。运行详情、列表、证据和回放契约保持兼容。应有可识别新报告语言策略/模板版本的标记，不能仅依据 locale 或现有 schema_version 推断新旧展示行为。旧记录无此标记时保持既有展示。报告本地化、离线样例、部分报告、格式修复、超时及失败路径均遵循相同的语言边界。系统生成的调查日志保留英文，面向报告读者的缺口说明按报告 locale；应用自身错误按 UI 语言。

## 5. 实现与验收入口

Main 在调查前保留需求原文，并按需生成英文 `normalized_requirement`。原文供 Main 提取元数据和核验精确引用，Investigator 接收英文任务。应用将校验后的 `canonical_assessment`、报告展示字段与共用的 `evidence` 保存到同一运行。`language_policy: english-checklist-v1` 标识英文结构，Checklist 的 `schema_version: 2` 标识动态分组。`explanation_locale` 标识采用英文评估正文还是中文本地化结果。中文生成失败时 `localization_status` 为 `failed`，使用英文说明并显示提示。

中文本地化从 `translations` 对象或直接以字段路径为键的 JSON 对象读取结果。程序只遍历所请求的说明字段，采用非空字符串，其余说明沿用英文，额外字段跳过。任意一个请求字段有可用译文即可交付，正文可同时包含中英文。调用失败或请求字段均无可用文本时，展示英文评估并记录阶段诊断。模型按写作要求保留原义，结构化的状态、关联及引用来自已校验的英文评估。

中文成功时，`GET /api/runs/{run_id}` 的同一个 JSON 同时提供 `report` 外层的中文展示字段与 `report.canonical_assessment` 中的英文评估，共用 `report.evidence`。提交 English 的运行直接交付英文。页面按运行保存的语言展示报告，双语数据可从同一运行详情读取。

中文终稿在专用预留阶段使用已校验英文评估。剩余预算用尽时直接保留英文，记录阶段错误。英文评估未生成时，调查结果用当前 UI 语言显示标题、状态和降级提示，并保留已生成的 Findings、计划、证据及失败原因。旧记录按其保存的结构和语言呈现。 [阶段状态](../../contracts/api-ui-trace.md#影响报告约定)

实现入口见 [Agents](../../../dhub/agents/README.md)、[报告](../../../dhub/reports/README.md) 和 [前端](../../../dhub/static/README.md)。本地及内网验证结果见 [Current Status](../../current-status.md)。 [V1 双语验收](../../validation/v1-acceptance.md#界面与报告语言)
