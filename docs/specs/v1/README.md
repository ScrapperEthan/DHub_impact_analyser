# DHub V1 报告规格

V1 为 BA、Dev、QA 交付按实际调查结果生成的 Checklist。21 条 Investigation Guidelines 用于安排调查。Main 汇总 Domain 和 Code 的英文发现并校验英文评估，再按提交语言生成英文或简体中文说明。两种说明共用英文标题、问题、角色、状态和证据。 [动态 Checklist 规格](dynamic-checklist.md) · [当前 V1 架构](../../../dhub/README.md#当前-v1-架构) · [语言规则](language.md)

评估范围是整个 Decision Hub。首版使用四个耦合域和七个候选模块，领域边界与核查粒度仍需内网案例和需求方确认。FD2 Decisioning Process 用于定位决策步骤。Main 依据 BOE/PROD 背景寻找配置、审批、Promotion、模拟或生产执行的影响，再用本次原文核对。 [理解报告差异](chatgpt-conversation://6b113b04-bd58-83ec-be12-11238fb27540) · [BOE 与 PROD 背景](../../domain/boe-prod-context.md)

## 报告章节

| 固定英文标题 | 展示内容 |
| --- | --- |
| Requirement Information | 需求摘要、适用范围、现有支持度和假设。Jira 编号、标题、类型、参与人和日期采用用户提供的信息 |
| Functional Coupling Overview | 按公共配置、生命周期与跨环境同步、批处理与实时事件、BOE 模拟与洞察四类聚合核查状态、理由和未核查范围 |
| Checklist by Domain | 每个领域按 BA、Dev、QA 分组展示零至多条具体问题，每项独立状态、结论、条件、关联影响、回归场景和证据；所有领域保留调查覆盖说明 |
| Assessment Summary & Sign-off | 汇总子系统、环境、存储和配置的影响，列出待澄清问题、跨团队依赖、调查覆盖及人工签字栏 |

QA 场景写清测试前置条件、触发动作和预期断言，并区分当前行为、拟议行为、已读取的测试和建议验证。每个场景通过报告内 ID 关联核查项与证据。

报告必须能够脱离原始聊天、计划与 Trace 独立阅读。英文评估解释变更、适用条件、受影响规则/组件、影响传递机制与可观察的业务或技术后果；不为凑齐因果链而虚构依赖。Checklist 结论说明核查对象、原因与可验证条件，区分需要修改和仅需验证的工作，Potential impact 明确具体路径和未决条件。不得为简短删除关键影响或证据缺口。摘要优先呈现主要结论、范围和风险，影响说明解释决定结果的核心规则，Checklist 和回归场景说明具体工作与可验证断言，证据及覆盖提供追溯。必要时在相同输入条件下对比当前和拟议行为，使用有依据的数值或明确标记的建议测试输入，说明何种观察可以确认或排除具体影响。沿用现有报告字段，不新增图表结构。中文终稿只改善已有解释，不改变冻结结论。Chat 和 Report 共用读者导向和自然表达原则，保留各自交付规则，不增加 Agent 或润色调用。 [写作规范与加载顺序](../../../dhub/prompts/README.md#终稿表达规则)

## 核查结论与覆盖

| 英文状态 | 数据状态 | 判定依据 |
| --- | --- | --- |
| Affected | `impacted` | 当前资料支持影响和适用条件 |
| Potential impact | `potential` | 有具体影响路径，仍需核对某项条件或来源 |
| Not affected | `not_impacted` | 当前证据可在已查范围内排除影响 |
| Not applicable | `not_applicable` | 明确需求约束或其他可核对依据排除适用性 |
| Unverified | `unknown`，已核查 | 已查看相关范围，证据不足以得出结论 |
| Not checked | `unknown`，未核查 | 调查尚未覆盖，说明原因或需要补读的来源 |

七个候选模块各有 BA、Dev、QA 三个指导问题，组成 21 条英文 Investigation Guidelines。它们不再自动填充最终报告。根据实际调查、具体潜在影响和待核实事项生成英文 Checklist，每角色数量不限，保留独立状态与证据。所有七个领域均显示实际覆盖及缺口，空领域不得被隐藏或视为不受影响。 [动态 Checklist 规格](dynamic-checklist.md) · [现有指南来源](../../../dhub/reports/checklist_template.json)

核查项计数按实际生成的条目及核查过程计算，不代表全部领域或指南的完成比例。每个领域另有轻量覆盖说明，即使无条目也须展示 Not checked 或有依据的实际状态。来源覆盖标明已查 Confluence 页版本、固定 Git 提交、图覆盖和限制。评审可从影响项与核查项跳回同次运行的证据和 Trace。

## 报告数据契约

动态 `checklist_assessment` 记录 `schema_version: 2` 和 `template_version: v1-dynamic-1`。`language_policy` 标识英文结构及解释文字的语言规则。历史报告继续按已保存的版本和数据回放。 [现有 API 和报告字段](../../contracts/api-ui-trace.md#影响报告约定)

| 字段 | 用途 |
| --- | --- |
| `requirement_info` | 从原始需求提取评审信息，记录适用范围 |
| `radar[]` | 保存耦合域 ID、对应模块、归并状态和覆盖 |
| `modules[]` | 保存七个领域、动态 `checks[]`、`coverage`、实际条数和已核查数。每项独立记录 ID、角色、问题、范围、结论、状态及引用。同角色允许多项。有核查依据时为 `reviewed`，未调查时为 `unknown` 和 `unassessed`。部分覆盖时保留缺口 |
| `scope_summary` | 列出波及的子系统、环境、存储、配置和对应核查 |
| `open_questions[]` 与 `dependencies[]` | 保存问题、受影响契约、关联领域、跟进角色或已知人员、状态和已知结论 |
| `sign_off` | BA、Dev、QA 的待评审记录，系统生成时为 `pending_review` |

正式报告保存 `canonical_assessment`、所选语言的展示字段和共用的 `evidence`。在线分析还在外层保存 `investigation_findings` 和 `investigation_plan`，供调查结果回放。校验范围是同次运行的证据 ID 和关联目标，缺证的结论按规则降低确定性。评审时回到原文核对理由和条件。 [校验与本地化实现](../../../dhub/reports/README.md) · [V1 验收](../../validation/v1-acceptance.md) · [当前验证状态](../../current-status.md)

## 阶段时限与交付状态

在线分析从资料准备开始计时。默认总时限 600 秒，英文预留 60 秒，中文请求另留 40 秒。标准化、规划与两位调查员共用调查截止。Main 调查交付结构化 Findings、计划状态和缺口，截止时闭合开放任务并保留已有发现。随后 Main 按需读证并用独立消息生成、校验英文评估。完整 Report Schema 与英文写作示例用于评估阶段。尚未调查的领域保留 Not checked 与缺口。 [运行预算](../../architecture/agent-spec.md#运行状态和预算)

每次在线模型请求的默认输出上限是 **32768**。英文评估可在本阶段时限内做一次格式修复。遇到输出长度停止时，余量充足可重试一次精简评估，保留七领域覆盖、独立核查、证据、冲突和未查范围。 [输出额度与优先级](../../../dhub/config/README.md#模型设置)

正式评估可有零条影响项。调查不全时仍可交付有依据的部分结论。英文评估失败且已有证据时交付 `evidence_only`，显示阶段原因，并保留 Findings、计划、缺口和证据定位。中文失败时显示已经校验的英文结果。调查、报告、本地化状态及失败原因可独立查看。 [API 状态与 Trace](../../contracts/api-ui-trace.md#影响报告约定)
