# DHub V1 报告规格

2026-12-04 · 报告规格

V1 将最终影响报告调整为供 BA、Dev、QA 共同评审的 Checklist，并提供简体中文与英文。继续由现有 Main Agent 汇总 Domain Knowledge Investigator 和 Code Investigator 的发现，使用原有调查计划、工具、预算和证据。V1 的变更落在报告生成、校验、展示和语言选择。 [V0 Agent 职责](../../agent-spec.md) · [语言切换规格](language.md) · [V2 领域专家架构](../v2/README.md)

需求方已确认评估范围是整个 Decision Hub 系统生态，最终产物是 Checklist。现有四类功能耦合域和七个模块可作为首版报告模板，正式的领域边界、核查项及粒度待内网和需求方核对。FD2 的 Decisioning Process 继续用作决策相关内容的业务导航。报告按当前来源和实际调查呈现结论与缺口。 [理解报告差异](chatgpt-conversation://6b113b04-bd58-83ec-be12-11238fb27540)

## 报告章节

| 中文界面 | English | 展示内容 |
| --- | --- | --- |
| 需求信息 | Requirement Information | 结论先行，显示需求摘要、适用范围、当前支持度与假设。Jira 编号、名称、类型、参与人和评审日期采用用户提供的信息，缺项留空或提示待补充 |
| 功能模块耦合雷达 | Functional Coupling Overview | 从报告核查项归并各耦合域的结论，展示理由、未核查范围及跳转入口。模板初稿包括公共配置、生命周期与跨环境同步、批处理与实时事件、BOE 模拟与洞察四类 |
| 分模块核查清单 | Checklist by Domain | 按模板领域分组，展示 BA 的业务影响、Dev 的实现或契约影响、QA 的回归建议。每条记录展示核查问题、结论、条件、相关影响项、回归场景和证据。各项按实际完成程度显示状态 |
| 评估汇总与签字 | Assessment Summary & Sign-off | 汇总波及的子系统、环境、数据存储与配置，说明直接修改、间接影响和待验证项。列出待澄清问题、跨团队依赖和实际来源覆盖，预留 BA、Dev、QA 人工确认栏 |

出现在报告中的 QA 回归场景写清测试前置条件、触发动作和预期断言。区分当前可证明的行为与拟议变更后的预期。关联到对应核查项及证据，并清楚标注已读取的现有测试与建议验证。

## 核查结论与覆盖

| 报告状态 | 数据状态 | 判定依据 |
| --- | --- | --- |
| 受影响 / Affected | `impacted` | 当前资料支持所述影响及适用条件 |
| 可能受影响 / Potential impact | `potential` | 有具体影响路径，列明还需验证的条件或来源 |
| 未受影响 / Not affected | `not_impacted` | 当前证据支持排除某条影响路径，写明已查范围 |
| 不适用 / Not applicable | `not_applicable` | 有明确需求约束或其他可核对依据支持排除该项的适用性 |
| 待核实 / Unverified | `unknown`，已核查 | 已开展相关核查，资料或结论不足 |
| 未核查 / Not checked | `unknown`，未核查 | 本次调查尚未覆盖，说明原因或下一步 |

首版模板提供七个候选领域，各有 BA、Dev、QA 三个起始核查问题。Main 根据已经完成的调查填写有依据的核查，模板中缺少调查结果的项显示未核查。需要后续验证的组件和路径进待澄清，例如只确认了 Instant Decision 的实现时，单独提示 BOE 模拟或批处理的资料缺口。单次报告可包含模板已有的核查项和该需求特有的核查项。 [当前模板](../../../dhub/reports/checklist_template.json)

核查覆盖按报告中实际有核查过程的项计算。来源覆盖继续展示实际阅读的 Confluence 页版本、固定 Git 提交、图覆盖和资料限制。两者均可回到同次运行的证据和 Trace。在同一领域中，确认的影响与剩余缺口同时显示。

## 报告数据契约

在现有报告中增加 `checklist_assessment`，以 `schema_version: 1` 和 `template_version` 记录结构及模板版本。已有的 `summary`、`current_support`、`impact_items`、`regression_scenarios`、`coverage`、`open_questions` 和 `evidence` 继续可读。根据报告有没有 Checklist 扩展选择对应视图。 [现有 API 和报告字段](../../api-ui-trace.md#影响报告约定)

| 扩展字段 | 用途 |
| --- | --- |
| `requirement_info` | 记录可提取的需求信息与适用范围。原始需求仍取自运行记录 |
| `radar[]` | 耦合域的稳定 ID、对应 `module_ids[]`、归并状态、理由和缺口 |
| `modules[]` | 领域 ID 和核查记录。核查项记录角色、问题、结论、范围与状态，可引用影响项、回归场景、证据及实际工具跨度。有实际核查记录用 `reviewed`，无调查记录用 `unknown` 和 `unassessed`，显示“未核查” |
| `scope_summary` | 汇总相关组件、环境、存储与配置。记录确需实施的改动与需要验证的影响，关联实际核查 |
| `open_questions[]`、`dependencies[]` | 结构化记录问题、关联领域、受影响契约、责任人或建议跟进角色、状态及已知结论，未知人名留空 |
| `sign_off` | BA、Dev、QA 的待确认材料，系统生成时为 `pending_review`，后续由实际评审人签字 |

V1 为可引用的回归场景分配报告内的 `id`。报告校验检查同次运行内的证据 ID 和引用目标，缺少支撑的确定结论降为可能受影响或待核实。评审时按引用原文核对结论与适用条件。既有影响项继续用其证据可信度状态，Checklist 使用上述核查状态。历史回放保留原有影响项和证据定位。

V1 在 Main 的报告阶段根据选定模板和语言组织终稿。报告层负责字段校验、显示状态、计数与证据跳转。Main、Domain、Code 仍按现有流程规划、派单和取证。领域专家、固定目录驱动的跨域调度和来源扩展见 V2。 [V1 实施与验收](../../validation/v1-acceptance.md) · [V2 调查编排](../v2/orchestration.md)
