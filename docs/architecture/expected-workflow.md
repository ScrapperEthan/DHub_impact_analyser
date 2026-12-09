# Expected Workflow — DHub Process Impact Analyser

> 设计规格 / Target behaviour · 2026-11-26
>
> 第 1–5 节记录调查设计与 Frequency Cap 示例，第 6 节对照当前 V1 源码。 [工具契约](../contracts/expected-tools.md) · [版本路线图](../README.md#版本路线图) · [V0 需求](../specs/v0/poc-requirements.md)

## 1. 目的与输入输出

Business 或 Developer 提出拟议变更（Change Request），系统在开发前调查其对 DHub 的业务规则、Decision Process、代码、配置和测试的影响，并提供可回溯的证据。系统不自动修改代码、不执行生产决策、不把拟议行为当成已经上线的行为。

- **输入**：自然语言 User Story / Change Request，可包含 Campaign、Channel、Market、Inbound/Outbound、Batch/Real-time、边界条件及期望行为。
- **知识输入**：Decision Process Baseline、DHub System Overview、Glossary、Confluence FD1–FD5 及 Core Component Documentation 的 Markdown 与元数据。
- **代码输入**：一个 Git 仓库（94% Python、4% Shell、2% PowerShell）、固定的 Git 提交及可用的 CodeGraph 索引。
- **输出**：Impact Report（现有支持程度、受影响的业务规则和流程步骤、技术修改点、间接影响、冲突、回归场景、证据和待确认项）。

## 2. Three Agents

| Agent | 职责 | 所需上下文 | 输出 |
| --- | --- | --- | --- |
| Main Process Impact Analyser | 理解需求、选择规划方式、分配任务、综合证据、判断影响、决定补查及交付结果 | 用户需求、精简 Baseline、系统概览、术语表及调查发现 | 可选 Investigation Plan、Investigation Task、聊天回复或 Impact Report |
| Domain Knowledge Investigator | 调查 Confluence 中的现有业务规则、例外、流程位置、适用范围与后续 FD 差异 | 业务调查任务、知识快照、已知术语 | Domain Findings、业务证据、Code Hints、知识缺口 |
| Code Investigator | 调查真实代码实现、调用依赖、配置及现有测试 | 代码调查任务、Domain Findings、固定仓库提交 | Code Findings、技术证据、依赖关系及待验证项 |

Cross-layer Process Impact Analysis 是 Main Agent 的综合能力，不是第四个 Agent。Decision Process Baseline 是导航上下文，不是第四个 Agent，也不是此系统需要执行的业务流程。

### Decision Process Baseline

调查以 FD2 Requirements → Decisioning Process 的 21 步为起点，用它定位现有规则。每次仍须核对规则原文、后续 Feature Drop（FD）、代码提交和部署状态。

| Phase | Steps | 调查位置 |
| --- | --- | --- |
| P1 Initialization | 1–3 | 客户和渠道上下文、加载活跃 Campaign、渠道筛选 |
| P2 Multi-Layered Eligibility Filtering | 4–8 | Campaign、Channel、Communication Strategy eligibility、实时上下文、客户旅程 |
| P3 Business Value Calculation | 9 | 计算 Arbitration Score |
| P4 Contact Permissions | 10–13 | Contact Policy、Suppression Rules |
| P5 Final Arbitration & Fatigue Management | 14–20 | UCG、Gradual Rollout、排序、冲突解决、Step 18 Frequency Cap、Quiet Time、Channel Limit、Mobile Slot Suppression |
| P6 Delivery | 21 | 推送选定的 Campaign |

例如，算分在 P3，按分数排序在 P5。CEH Eligibility 的实际接入位置需要文档或源码证据。当前共享提示词提供了 [六阶段基线](../../dhub/prompts/common.md#decision-process-baseline)、系统概览和业务术语，细节以原文核对为准。

## 3. Expected Workflow

![一次从业务规则切入的影响分析。Main 规划并派 Domain，收到发现后派 Code。关键证据有缺口时继续调查，最后输出影响报告。](../diagrams/expected-workflow.svg)

图中展示了从业务规则切入的一种路径。在线运行时，Main 根据问题决定调查顺序，并在每次拿到发现后判断是否继续派单。右侧虚线表示补查发现回到 Main，可在预算内重复。

### Adaptive Planning

Chatbot 和 Analyser 共用规划工具。遇到简单问题，Main 可以直接答复或做聚焦调查。复杂问题可先建显式计划，也可以等首轮发现暴露出新的范围或证据缺口再建。计划可反复修订，并沿用同次运行的发现与证据。两种模式按各自的证据要求决定何时交付。 [运行机制](agent-spec.md#adaptive-planning)

### Step 0 — Bind Source Snapshots

- 将此次调查与一个 Confluence 内容快照和项目仓库的 commit SHA 绑定。
- CodeGraph 索引必须与被调查 commit 对齐；否则使用搜索和源码阅读，并记录图覆盖缺口。
- 保存来源状态、FD 覆盖、缺失页面和仓库可用性。禁止在同次调查中悄悄切换到更新的规则或代码。

### Step 1 — Understand Requirement（Main）

保留用户原文，提取目标、变更类型、对象、作用范围、期望行为、保持不变的行为和假设。用 Baseline 初步判断可能涉及的 Phase / Step，形成业务调查问题，而非先确定代码修改结论。

例如用户明确限定 Outbound 时，不能将 Inbound 也纳入默认变更范围。范围不明确但仍可调查时记录假设和待确认项；无法形成有效任务时才要求补充需求。

### Step 2 — Investigate Domain Knowledge（Domain）

1. 从业务任务提取术语、别名、配置名和候选 Step。
2. 按 FD 或层级翻阅目录，检索关键词和短语。根据命中量和覆盖状态调整查询，用页版本和章节 ID 读原文核对适用条件、表格、例外和上下文。
3. 核对相关后续 FD、链接页面与冲突描述；区分 documented、proposed、superseded、unknown。FD 序号、页版本和实际部署状态是不同概念。
4. 返回 Domain Findings：规则、冲突、适用范围、Phase/Step、原文证据、Code Hints 和待代码确认的问题。

Domain Agent 可以提供候选函数名或配置键，但不能凭文档声称某个实现已部署。

### Step 3 — Refine Code Investigation Task（Main）

将 Domain Findings 转成具体可验证的问题。任务需要包括：

- 待确认的业务规则、例外及限定范围；
- 相关 Phase/Step 和原文 evidence IDs；
- Code Hints（术语、可能的函数/配置命名）；
- 要确认的现有逻辑、调用方、共享依赖、配置和测试；
- 已知假设、禁止擅自扩展的范围。

Main 在派单的 `question` 中写明英文问题。Code Investigator 同时接收已有业务与代码 findings、英文调查请求和资料快照。 [多轮调查和交接](agent-spec.md#多轮调查和交接)

### Step 4 — Investigate Code（Code）

1. 核对仓库版本与索引可用性，定位候选实现。
2. 用文件名和字面或标识符变体搜索定位候选，用 CodeGraph 查符号关系、调用链与共享实现。遇到范围过宽或覆盖不全时调整搜索。
3. 按固定提交及行号读取源码，长行可指定字符偏移。确认条件分支、参数、配置读取、默认值及调用侧差异。
4. 查阅已有测试断言和下游消费者；跨仓库依赖必须有源码、接口契约或配置证据，不能靠同名函数推断。
5. 返回 Code Findings，包括实现、依赖、配置、现有测试、证据和技术限制。运行时把搜索和图查询的实际覆盖状态一并传给 Main。

读取现有测试不等于执行测试。代码提交中的行为也不等于生产部署行为。

### Step 5 — Cross-layer Process Impact Analysis（Main）

Main 在本次运行内从需求追溯到规则、流程步骤和实现，再核对实现如何影响调用方、配置、测试和下游行为。

![跨层影响关系。需求关联业务规则与例外，规则映射到决策步骤及代码实现，源码把调查引向调用方和共享依赖、配置与已有测试。调用关系还可能影响下游行为。](../diagrams/impact-evidence.svg)

每条关系都需要说明为什么相关、适用什么范围、由什么证据支持。单纯的流程先后顺序或 CodeGraph 邻接关系不能直接证明下游代码必须修改。

Main 应区分：

| 结论 | 含义 |
| --- | --- |
| Existing support | 已支持、部分支持、需要变更或未知 |
| Direct change | 新需求直接改变的规则、流程行为或实现 |
| Indirect effect | 候选集合、调用方或下游行为可能受影响 |
| Verify | 共享函数、配置、测试等需要确认，未必需要修改 |
| Conflict | 文档之间、文档与实现或新需求与现有规则存在差异 |
| Open question | 当前证据不足，无法确认 |

结论需要与本次读取的 Evidence ID 对应。预期行为是根据需求推导的，不是已经验证的新实现。

### Step 6 — Targeted Follow-up（Main + Investigator）

如果存在影响最终结论的关键缺口，且预算允许：

- 业务适用范围、后续 FD、例外条件不清楚 → 交 Domain 补查。
- 实现分支、共享调用、配置或测试不清楚 → 交 Code 补查。
- 补查任务携带明确问题、之前的发现及相关证据。调查员也能看到本次运行最近 8 次自己的搜索及其状态，据此选择补查范围。
- 调查结果追加到现有发现，再由 Main 综合。预算耗尽或资料不可访问时，保留有证据的结论并说明限制。

每次 Investigator 受派最多尝试 8 次资料工具调用，单次运行合计最多执行 50 次。Main 派单独立计数，最多 50 次。在线分析从快照准备起计时，调查截止后进入预留的英文报告与适用的中文本地化阶段。 [运行状态和预算](agent-spec.md#运行状态和预算)

### Step 7 — Generate Impact Report（Main）

报告至少包含需求摘要、假设、现有支持程度、影响项（类型、对象、原因、确定性、证据和关联）、回归场景（当前/拟议行为）、覆盖范围、待确认事项。Trace 提供实际工具调用及来源定位。无证据的确认项必须降级。

## 4. Agent Handoff Contract

下列是 Agent 交接的逻辑数据契约。调查计划与影响报告已有运行时校验。

| 数据对象 | 关键字段 |
| --- | --- |
| InvestigationPlan（可选） | version, goal, scope, candidate_steps, tasks[], reason；原始需求作为独立字段交接 |
| InvestigationTask | target_agent, questions, scope, constraints, hints, prior_evidence_ids, prior_findings（补查时） |
| DomainFindings | rules[], conflicts[], code_hints[], coverage, open_questions[] |
| CodeFindings | implementations[], dependencies[], configurations[], existing_tests[], coverage, open_questions[] |
| Evidence | evidence_id, source_type, excerpt, tool_span_id；文档 page_id/version/section，代码 repo_id/commit_sha/path/lines |
| ImpactReport | requirement_summary, assumptions, current_support, impact_items[], regression_scenarios[], coverage, open_questions[], evidence[] |

Domain / Code 的每条事实应携带 evidence_ids。Graph State 或单次运行共享 Runtime 保存这些数据；工具由各 Agent 白名单控制，不由另一个 Investigator 随意调用。Main 负责调度，不需要直接具备全部搜索工具。

## 5. Example — Frequency Cap

需求：Mandatory outbound campaigns should no longer bypass the frequency cap, even when Allow mandate campaign override is enabled.

| 阶段 | Expected Result（以合成示例说明） |
| --- | --- |
| Main Plan | 限定 Outbound Mandatory；确认超额时不得豁免；保留 Inbound 原行为 |
| Domain | 查到 P5 Step 18 与 override 配置、例外规则及文档依据 |
| Main Refine | 要求查共享 Frequency Cap 实现、两个入口、配置读取、测试、下游候选集合 |
| Code | 核对 should_allow_campaign、Inbound/Outbound caller、配置及现有断言 |
| Main Analyse | Outbound 为直接行为变更；Inbound 为共享逻辑隔离验证；Delivery 可能因候选减少而间接受影响 |
| Follow-up | 如缺配置、已有测试或下游证据，则定向补查 |
| Report | 超额且 override 开启时 Outbound Mandatory 从放行改拦截；Inbound 保持原行为；提供证据与回归场景 |

### 离线演示的实际调用

| 阶段 | 执行内容 |
| --- | --- |
| Main 规划 | 匹配英文或中文内置需求后发布英文任务，先核对规则，再查实现 |
| Domain 首查 | 浏览目录，按 `mandatory campaign frequency cap` 搜索，读取 `DEMO-FD2` 的 Phase 5 / Step 18 和 `DEMO-SETTINGS` 的 Frequency Cap。返回 `should_allow_campaign`、`allow_mandate_campaign_override` 两个代码线索 |
| Main 更新计划 | 核对规则来源后更新业务任务状态 |
| Code 首查 | 查询两个合成仓库的版本，搜索共享函数，取 CodeGraph 首条关系，读取 `frequency.py`、`inbound.py`、`outbound.py` |
| Main 更新计划 | 加入配置与已有回归断言、下游交付两个任务 |
| Code 补查 | 按需调用 `codegraph_read_result` 取后续窗口。读取 `global_settings.json`、`test_frequency.py`、`channel/delivery.py` |
| Main 出报告 | 更新补查任务状态，用 `demo_report()` 关联已读证据。经过 `ground_report()` 校验后，按提交语言呈现说明 |

**沿证据追踪影响。** P5 Step 18 的旧豁免条件对应共享函数 `should_allow_campaign`。Outbound 是直接变更范围，Inbound 调用用于验证共享逻辑的隔离。override 配置的适用语义与 Quiet Time 分别核实，现有断言用来定位要补的回归场景。进入 Delivery 的候选活动可能减少，这项发现用于检查下游影响。

| Frequency Cap 输入 | 示例现有行为 | 拟议行为 |
| --- | --- | --- |
| Outbound Mandatory，豁免开启，超额 | 放行 | 拦截 |
| Outbound Mandatory，豁免关闭，超额 | 拦截 | 拦截 |
| Outbound Mandatory，未超额 | 放行 | 放行 |
| Outbound Marketing，超额 | 拦截 | 拦截 |
| Inbound Mandatory，豁免开启，超额 | 放行 | 放行 |

合成案例读到原文时会确认 P5 Step 18 与豁免规则，并把配置、测试和下游影响列为潜在项。其他英文离线需求只做基础检索。不能标准化的中文离线需求返回覆盖限制。真实项目行为以指定版本的内网资料为准。 [PoC 验收](../validation/v0-acceptance.md) · [演示报告](../../dhub/reports/demo.py)

## 6. Workflow 与当前实现的边界

### 6.1 LangGraph 节点与实际交接

![V1 在线流程。分析和 Chat 每次绑定资料快照，共享英文调查循环。分析校验英文评估后呈现报告，Chat 交付本轮回复和证据。](../diagrams/current-workflow.svg)

`analyzer` 建立单次快照与运行时。分析按需标准化需求后进入 Main，Chat 带当前问题和历史进入 Main。在线的两条路径都走 `MainLoop` 的 `main` 和 `delegate` 节点。离线演示按固定路径调用相同的资料工具。 [运行入口](../../dhub/analyzer.py) · [Main](../../dhub/agents/main.py) · [调查循环](../../dhub/agents/main_loop.py) · [模块依赖图](../../dhub/README.md#当前-v1-架构)

项目模式按已配置来源判断覆盖。Decision Process 调查优先使用 `decision-engine-instant-decision-svc` 的 `dev` 分支快照。缺少已配置来源或匹配的索引时，报告说明缺口。 [analyzer.py](../../dhub/analyzer.py) · [配置解析](../../dhub/config/settings.py)

| 环节 | V1 节点或函数 | 实际交接 |
| --- | --- | --- |
| 固定资料快照 | `analyzer._start_runtime` → `Sources.snapshot` | 绑定文档与代码版本，分析运行将快照写入记录 |
| 理解、规划与综合 | `main` | 按任务指令理解需求或对话上下文，依据已取得的调查结果决定下一步 |
| 维护显式计划 | `delegate` → `update_plan` | 校验计划、分配版本，并及时发布快照。Main 通过工具结果得到已保存的计划 |
| 查业务规则或实现 | `delegate` → `Domain.run` 或 `Code.run` | 派单带具体问题、相关 Findings 和证据定位。显式任务附 `task_id`。调查员在本次快照上执行只读工具 |
| 继续调查 | `delegate` → `main` | 追加 Findings 和证据索引。按需查找其他发现或在本次证据表复读，继续判断是否补查 |
| 交付调查 | `main` → `END` | Chat 交付回复。分析保留 Findings、计划任务状态、证据引用和缺口 |
| 生成、校验与呈现 | `write_report()` → `ground_report()` → `render_assessment()` | Main 按需复核后独立生成英文评估，按阶段预算修复格式或精简重试，再按提交语言呈现 |

离线样例按固定顺序调查，并从首次 Code 调查保存的结果接着翻页。真实资料上的发现和报告质量仍需项目联调验证。 [离线 Main](../../dhub/agents/offline.py) · [Domain](../../dhub/agents/domain.py) · [Code](../../dhub/agents/code.py)

### 6.2 从网页请求到报告

```text
POST /api/runs
  api.runs.create_run → SerialTaskQueue.submit → RunStore.create_run
  api.runs.execute_run → analyzer.analyze
    Sources 绑定文档和仓库快照 → AgentRuntime
    Main 标准化 → 英文调查 → Findings、计划和证据索引
    Main 按需复读 → 独立英文评估 → 校验证据
    render_assessment 按 locale 呈现说明
  RunStore.finish_run → 报告、状态和 run.finished

GET /api/runs/{run_id}                       → 快照、状态、报告
GET /api/runs/{run_id}/stream?after_seq={n}   → 流式 Trace 和计划版本
GET /api/runs/{run_id}/events?after_seq={n}   → 分页读取同一事件序列
POST /api/chat/stream                       → 当前轮调查事件、计划版本和回复
```

FastAPI 用同一个工作线程处理分析和聊天。分析事件写入 SQLite，按游标重放。Chat 页面收到本轮事件、证据和回复，浏览器保存会话。在线网关逐次返回完整模型结果，页面的 NDJSON 来自应用的调查事件。 [Web 与 Trace 契约](../contracts/api-ui-trace.md)

### 6.3 State、Runtime 与证据校验

- `MainTurn` 是 LangGraph 的消息与输出状态。同次运行的 `State` 保存稳定 ID 的结构化 Findings 和最新计划。 [Main 规划提示词](../../dhub/prompts/main-plan.md)
- **AgentRuntime** 保存单次运行的快照、证据、资料工具计数、截止时间、限制说明和 Trace。Investigator 按白名单执行工具，将 `role=tool` 结果送回模型。到时停止派单，尚未返回的外部结果丢弃。适配器可设置自己的请求超时以及时释放连接。
- **Report** 由 Pydantic 校验。现有支持状态为 `supported`、`partially_supported`、`change_required` 或 `unknown`。影响项的 `kind` 对应流程、规则、代码、配置、测试、下游或冲突，`effect` 表示直接变更、间接影响或需核实，`status` 表示已确认、潜在或未知。`related_item_ids` 记录本次报告内的关联，回归场景保留 `given`、`before`、`proposed` 和证据引用。
- **ground_report** 去掉未知证据 ID 和无效关联。没有有效引用的现有支持或确认项降为 `unknown`，无证据的场景清空 `before`。当前校验的范围是引用能否定位，引用是否支持具体结论仍需核对原文。超时、缺资料等限制随报告返回。

调查到期时闭合开放任务。Main 用已有 Findings、索引、选读证据和缺口生成英文评估，引用校验使用完整的运行证据表。评估保存在 `report.canonical_assessment`，外层字段用于呈现。中文生成只接收允许翻译的字段，失败时保留正式英文评估。英文评估未完成时保存调查结果和阶段原因。 [报告模块](../../dhub/reports/README.md) · [角色实现](../../dhub/agents/README.md)
