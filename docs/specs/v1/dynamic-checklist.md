# V1 动态 Impact Assessment Checklist

2026-12-04 · 本规格细化 V1 动态 Checklist、领域覆盖和历史回放。 [V1 报告规格](README.md) · [当前实现与验证](../../current-status.md)

## 1. 调查指南与交付清单分离

保留当前七个候选 Domain（M01–M07）、四类功能耦合雷达、BA / Dev / QA 三种角色、现有六种核查状态。现有 21 个宽泛问题（每个 Domain、每个角色一个）改作英文 **Investigation Guidelines**：提醒 Main 检查业务、实现、依赖和回归角度，而不是要求最终报告逐条回答的固定题目。可复用 `checklist_template.json` 作为指南来源，具体文件命名和内部结构由实现决定。

Main 在规划、派单、补查及形成评估时参考七个领域和指南。结合需求、Glossary、BOE/PROD 背景、真实来源及已发现的依赖，调查超出指南的问题；不把领域划分视为整个 DHub 生态的穷尽。证据指向未能归入现有领域的影响时，不得丢弃；明确最接近的现有领域及真实范围，并在汇总中注明领域分类缺口，供后续评审。无需按 21 个指南机械派发 21 次任务，也不增加固定调用次数或引入新 Agent。

## 2. 动态核查项

最终 **Checklist by Domain** 由实际调查与有依据的待核查事项产生。每个 Domain 下 BA、Dev、QA 各允许零条、一条或多条；不设每角色、每领域固定数量，不要求总数等于或至少为 21，也不为凑数量扩写。缺省指南不得自动补成最终核查行。只有在指南本身恰好是独立、具体且与需求相关的核查事项时，才可用它表达实际核查项。

- 一条核查项对应一个可独立评审的业务规则、适用范围、技术路径、契约、影响或 QA 验证目标。不同状态、影响对象、条件、证据边界或验证责任需要分别判断时，拆成不同项；同一判断的多个佐证不必拆分。
- BA 说明业务适用性、结果、例外和需要确认的决策；Dev 区分需修改的实现、间接行为影响、仅需验证的依赖；QA 对应可执行的测试目标、前置条件、触发动作及预期断言，关联回归场景 ID。QA 的影响状态不是测试执行结果或人工签字。
- 不能只生成已确认的影响。与需求相关的已确认影响、具体潜在影响、实际尝试后未核实的事项、有依据排除的影响或不适用项都应按情况保留。对已识别但未开展的具体核查，可生成 Not checked 项并说明下一步。
- 英文 Question 应直接指向实际规则、对象或验证问题，避免 “Which implementation paths need verification?” 这类通用提问代替全部细项。结论、范围、状态、实际证据 ID、调查跨度、影响项及回归场景独立关联。不能凭空生成内部标识符、引用、测试或影响。
- 每条 check_id 在一次英文 Canonical Assessment 内唯一，推荐以 module ID、role 和有辨识度的主题或序号组成，例如 `M05-DEV-INBOUND`、`M05-DEV-CONFIG`；不要用 role 作为唯一键，不覆盖同角色其他条目。ID 及顺序冻结后两种报告完全一致，历史 ID 保持原样，不承诺两次独立调查生成同一 ID。

### 示例（虚构，不是业务结论）

需求：Remove the Frequency Cap exemption for Outbound Mandatory Campaigns.

| Domain | Role | Example Question | Example Status |
| --- | --- | --- | --- |
| M05 | BA | Does the change affect Outbound Mandatory Campaign eligibility? | Affected |
| M05 | BA | Do other Frequency Cap exemptions remain applicable? | Unverified |
| M05 | Dev | Which Outbound Frequency Cap exemption condition needs modification? | Affected |
| M05 | Dev | Does Inbound share the affected Frequency Cap implementation? | Potential impact |
| M05 | Dev | Is the exemption controlled by configuration? | Unverified |
| M05 | QA | How should eligibility be verified below, at and above the cap? | Affected |
| M05 | QA | How should existing Inbound behaviour be verified? | Potential impact |

每条状态仅作格式演示，真实报告按证据和实际核查情况决定。若没有取得真实配置、调用链或测试，不得复制上述结论。

## 3. 保留现有状态及七个领域的覆盖

沿用 [V1 六种状态](README.md#核查结论与覆盖)，不新增另一套影响等级。Potential impact 需要具体可解释的影响路径、相关证据或实际调查线索，并列出待核实条件；不能把未调查领域一律标为 Potential impact。Unverified 表示已尝试但证据不足；Not checked 表示未开展或缺少真实核查记录；Not affected / Not applicable 需要原有证据或明确需求约束。保留当前确定性降级及同次运行引用校验。

Checklist 数量不能证明调查覆盖。所有七个 Domain 均保留在最终报告，哪怕某个领域没有任何具体 Checklist。每个领域提供简洁的 Investigation Coverage 说明（可复用模块字段或添加轻量结构）：说明实际调查范围、未覆盖范围/角色、结论及相关真实证据或调查跨度、后续缺口。无需把 21 个宽泛问题作为固定报告行，也无需新建独立 Agent 或复杂覆盖页面。

- 完全未调查或遗漏的领域默认显示 Not checked，不能被过滤掉或显示 Not affected。没有证据的空数组不是排除影响的依据。
- 已尝试调查但缺资料的范围显示 Unverified，说明查过什么、缺什么。如果存在明确潜在影响，生成独立 Potential impact 核查项。
- 对部分调查的领域，即使存在 Affected 或 Not affected 的核查项，也要显式保留其余未核查/未核实范围。不能把一条已核查记录解释为整个 Domain 或整个角色都已覆盖。
- 确有证据排除某条影响路径时，保留对应具体结论；确实没有需列为独立项的事项时允许空 Checklist，但领域覆盖说明须指出已查范围和依据。角色为空不代表无影响。
- 后端继续根据实际核查项计算模块与雷达状态、实际条数及已核查数量，兼顾显式领域覆盖缺口；已确认影响不得被未核查覆盖掉，但缺口不能被确认影响隐藏。空领域无实际条目时可显示 0 items，仍展示覆盖状态。不得用动态项数量作为全部指南已完成的百分比。签字继续待人工确认。

## 4. 接入与兼容

保留 Main / Domain / Code、英文调查、英文 Canonical Assessment、证据校验、终稿本地化、四类雷达和报告章节。前端在每个 Domain 下按 BA、Dev、QA 分组，组内逐项展示问题、状态、结论及证据和回归引用；空角色可显示 No checklist items，不能据此标为 Not affected。Domain 的覆盖说明始终可见，支持证据与 Trace 跳转。固定 UI 标签及所有生成的 Checklist Questions 始终为英文；解释（含覆盖原因）按 report locale。中文终稿不得新增、删除、合并或重新排序核查项或覆盖记录，不改变状态、ID、关联或计数。

Main 通过 `investigation_guidelines` 读取 21 条英文指南。新版 `checklist_assessment` 的 `schema_version` 为 `2`，`template_version` 为 `v1-dynamic-1`。各 `modules[]` 记录 `checks`、`coverage`、`check_count` 和 `reviewed_count`。`coverage` 记录实际范围、结论、缺口、有效证据及跨度，以及 `unreviewed_roles`。`unknown` 配合 `reviewed` 表示 Unverified，配合 `unassessed` 表示 Not checked。 [报告实现](../../../dhub/reports/README.md)

`language_policy: english-checklist-v1` 继续标识报告使用英文结构。前端按 Checklist 版本选择动态分组或旧视图。历史 V0 与固定题目 V1 从已保存的报告回放。

新提示词见 [main-report.md](../../../dhub/prompts/main-report.md)，验收见 [V1 验收](../../validation/v1-acceptance.md#动态-checklist-与领域覆盖)。不修改 V2 的七领域草案，也不将其 51 条题目机械搬入 V1。真实领域划分和指南仍需需求方、BA/Dev/QA 与内网证据验证。
