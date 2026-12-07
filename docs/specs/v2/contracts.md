# V2 数据与交付契约

本规格描述 V2 的候选调查交接和覆盖扩展。报告沿用 V1 的章节、证据关联和双语契约。 [V1 报告规格](../v1/README.md) · [V1 语言切换](../v1/language.md) · [V0 API、页面和 Trace](../../contracts/api-ui-trace.md)

## 任务、发现和核查

| 对象 | 主要字段与写入方 |
| --- | --- |
| 需求与快照 | 保留原始 `requirement`。Main 提取标题、Jira 编号、用户提供的参与人和日期、变更类型、拟议行为、适用范围与假设。运行时固定 `checklist_version`、提示词版本、知识快照、各仓库 commit 和可用索引 |
| Checklist 目录 | 版本化记录 `module_id`、`check_id`、BA/Dev/QA 角色和核查定义。固定排序和 ID 用于覆盖校验与历史回放。原文到位后逐项核对，保留可追踪的变更关系 |
| 调查请求与任务 | Specialist 请求包含目标 Investigator、问题、`check_ids[]`、作用范围、已有 findings 和所需证据。Main 接受后分配稳定 `task_id`。任务根据范围带一个或多个 `check_ids`，并可关联引出它的发现 |
| Investigator findings | 每条结构化发现由运行时赋 ID，记录 `task_id`、类型、范围、适用条件、结论和 `evidence_ids[]`。Domain 输出规则、例外、冲突与代码线索。Code 输出实现、依赖、配置或现有测试。两侧都返回实际调查范围、`retrieval_coverage`、`tool_errors` 与后续问题 |
| Specialist 产物 | 返回 `module_id`、`checks[]`、`investigation_requests[]`、`dependencies[]` 与未解问题。跨领域依赖需含目标 ID、对象或契约、条件、理由、下一条问题、相关核查和证据 ID。复核返回受影响项的修订，服务端按原 `check_id` 合入 |
| 单条核查 | 含 `check_id`、`role`、`status`、`scope`、`as_is`、`proposed_change`、`conclusion`、`impact_type`、`implementation_change`、`impact_path[]`、`evidence_ids[]`、`open_questions[]` 和 `regression_scenarios[]`。运行时补上 `task_ids[]` 与 `assessment_stage`，分别追溯工作并区分 `screened`、`reviewed` 和 `unassessed` |

`scope` 明确业务对象、渠道、环境、执行模式及版本等适用条件。影响路径每段描述原因、依赖或共享契约、可观察结果，并指向支撑该段的证据。待证的路径用假设表述。回归场景给出前置条件、触发动作和断言，分别记录已有测试、本次建议和已知的预期差异。

服务端按目录校验领域、角色、重复 ID、必填字段和关联。正式分析的报告扩展对所选目录版本内每个核查 ID 恰有一条结果。M01–M07 共 51 项是当前候选目录。模型返回缺项、超时或跳过时，根据实际执行情况补 `unknown` 与原因，标记 `unassessed`。已完成初筛且仍无结论的项保留 `screened`。这些计数可区分报告字段齐全与实际调查深度。

### 判定和证据校验

| 核查状态 | 使用条件 |
| --- | --- |
| `impacted` | 证据支持在所述条件下存在因果影响。以预期描述拟议变更之后的结果 |
| `potential` | 存在可说明的影响路径，待核实其中的条件、依赖或实现。列出具体缺口 |
| `not_impacted` | 已查范围的证据支持排除该影响，写清所排除的路径和适用边界 |
| `not_applicable` | 明确的需求约束或证据表明该检查在作用范围之外，记录依据。若共享资产或下游路径仍可能纳入，继续调查 |
| `unknown` | 无法判断适用性或影响，写明缺少的资料、范围或运行条件 |

- `impact_type` 取 `direct`、`indirect`、`mixed`、`none`、`unknown`。`implementation_change` 独立取 `required`、`not_required`、`none`、`unknown`。例如上游打分改变最终选择，下游可受间接影响，相关下游实现仍可在有证据时判定 `not_required`。
- `impacted`、`not_impacted` 和实现改动的确定判定要求当前运行的证据。搜索空结果、截断、无权限或缺代码仓库的范围保留 `potential` 或 `unknown`。若核查在已验证子范围已有结论，另列未查子范围和限制。显式需求约束可作为 `not_applicable` 的范围依据，保存为需求引用。
- 证据由运行时在原文工具调用中登记，以 `run_id + evidence_id` 定位。角色可引用本次交接提供或本轮读取的证据，校验其实际 `tool_span_id`、来源定位和快照一致性。允许一个证据支持多个核查，保留原始任务归属，通过核查与任务的关联复用。删除无效引用，并根据剩余支撑把确定结论降级为 `potential` 或 `unknown`。引用存在性的自动校验配合相关性核对及人工抽检。
- `module_status` 和雷达由服务端归并。全项 `not_applicable` 时领域状态同为 `not_applicable`。其余按 `impacted`、`potential`、`unknown`、`not_impacted` 的顺序取第一个存在的状态，附各状态计数。报告同时保留已确认影响和未解项。接入时将归并规则同步到共享 Specialist 提示词。

### 核查片段示例

以下为合成示例。假设当前运行的 T3 与 E3 只核实了 Online 读取路径。

```json
{
  "check_id": "M04-DEV01",
  "role": "Dev",
  "assessment_stage": "reviewed",
  "status": "potential",
  "scope": {
    "environments": ["Prod", "BOE"],
    "modes": ["Online Decision", "Customer Simulation"]
  },
  "as_is": "The sample online path reads a prepared policy result.",
  "proposed_change": "Apply the same frequency cap to mandatory outbound campaigns.",
  "conclusion": "Check whether simulation uses the changed policy or recalculates it.",
  "impact_type": "indirect",
  "implementation_change": "unknown",
  "impact_path": [
    {
      "from": "Outbound contact policy",
      "to": "Customer Simulation outcome",
      "condition": "Simulation applies the same policy under equivalent inputs.",
      "basis": "hypothesis",
      "evidence_ids": []
    }
  ],
  "evidence_ids": ["E3"],
  "task_ids": ["T3"],
  "open_questions": ["Which implementation produces the BOE simulation policy result?"],
  "regression_scenarios": [
    {
      "given": "An equivalent customer, campaign version and contact history",
      "when": "Run the online and customer simulation paths",
      "assertion": "Compare the frequency decision and its reason under the same policy inputs."
    }
  ]
}
```

## 报告和签字材料

V2 扩展 V1 的 `checklist_assessment`，增加领域核查的执行覆盖、关联任务和固定的提示词版本。V1 字段保留原语义。如果将来需要改变已有字段语义，则按新 Schema 版本读取和回放。

| 新增内容 | 展示及关联 |
| --- | --- |
| 需求信息与耦合雷达 | 引用运行保存的原始需求，按所用模板展示评审信息、耦合域状态、理由、缺口入口 |
| 领域核查矩阵 | 每个领域呈现归并结果及 BA/Dev/QA 核查。各行可查看影响路径、证据、任务与关联 `impact_item_ids[]`，并展开待查范围 |
| 波及面和实际覆盖 | 按子系统、环境、异步接口、存储和配置汇总已确认与可能影响。覆盖行记录组件、适用环境/模式、实际查询范围、所用快照引用、覆盖状态与原因。图或源码未覆盖的范围可定位到对应核查 |
| 待澄清与跨团队依赖 | 记录问题或共享契约、涉及领域、触发条件、当前证据、建议跟进角色和 `open` 状态。由用户提供的提出人、责任人和已有结论可随需求保存 |
| BA / Dev / QA 评审 | 机器生成的评审项初始为 `pending_review`。BA 确认业务口径、范围和例外，Dev 确认实现、数据契约和上线依赖，QA 确认跨系统回归和断言。实际人员完成签字 |

Main 负责撰写摘要、关键风险和待澄清事项。服务端将 `impacted` 投影为对应影响项的 `confirmed`，将 `potential` 投影为 `potential`。重要 `unknown` 进入待确认事项或现有 `verify` 影响项。核查中的排除和不适用结论留在 Checklist。多个核查可关联同一个影响项，合并须确保作用对象、范围和原因一致。现有 `current_support` 继续回答当次资料下系统对整条需求的支持情况。

关键来源、强制路径或核查结果缺失时标为 `partial`，已验证发现可随报告交付。运行因预算或期限中止时，用已经校验的结果填充确定性的部分摘要和缺口。能形成有效报告且完成本次要求的关键调查时标为 `succeeded`，可带本身需要 BA/Dev 判断的问题。Main 或报告校验失败且无法形成有效结果时沿用 `failed`，保留证据和 Trace 以供定位。

## API、实时事件与回放

- 分析沿用 `POST /api/runs` 与既有读取接口。Chat 沿用文本回复和本轮证据。桌面分析页从执行中的任务和 Trace 更新进度，终态读取报告并显示 Checklist。Chat 在运行中同步显示相关领域核查、调查和动态计划。
- `plan.updated` 保持完整快照与稳定任务 ID。任务可增加 `check_ids[]`，新增 `agent: "specialist"` 时附 `module_id`。PlanTask 仍描述工作状态，核查状态记录在报告扩展。任务按调查问题分组，历史计划缺少新增字段时按现有方式读取。
- 延用 `agent.started`、`agent.finished`、`tool.started`、`tool.finished`。Specialist 使用 `agent_id: "specialist"`，在事件摘要带领域、核查项和任务 ID。共享调查的跨度归属实际调用者，关联核查用 ID 建立。前端按序号与 span 合并、从证据定位实际来源调用。
- SQLite 保存分析运行终态及报告扩展，回放使用当时存下的计划、证据、版本和报告语言。V0、V1、V2 记录可混合查看。聊天 Trace 按现有会话保存边界处理，当前页显示实时进度。事件只存且只显示可公开的执行摘要，凭证、敏感原文和模型内部推理留在可见数据之外。
