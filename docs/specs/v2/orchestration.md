# V2 调查编排

Main 用同一个 LangGraph 入口接受 Chat 和 Analyser 请求。每个角色在同一运行内使用同一份资料快照。Main 从规范化需求、各领域疑点和当前证据决定下一步，并把实际执行与结论分别写入 Trace 和报告。 [V2 架构](README.md)

## 初筛范围

下表用七份提示词草案说明领域职责和触发条件。当前四类雷达关注点可映射 M01–M04，Kernel、审计和上线在草案中有独立核查。正式目录由内网系统梳理及需求方评审决定，可调整耦合域、核查项和专家职责。初筛疑点用于安排调查，雷达由核查结论和覆盖投影生成。

| ID | Specialist | Checklist 核查数 | 初筛看什么 |
| --- | --- | --- | --- |
| M01 | Shared Configuration | 9 | 雷达一。公共配置、引用与复制、作用域和覆盖、画像字段与回退 |
| M02 | Lifecycle & Synchronization | 8 | 雷达二。Campaign/Treatment 状态和版本、Promotion、资产刷新、Prod/BOE 同步和 Portal 通知 |
| M03 | Batch & Event | 8 | 雷达三。System/Outbound Batch、Message Director、历史数据、预计算和事件时效 |
| M04 | BOE Simulation | 9 | 雷达四。Customer Simulation、Campaign Simulation、Customer Insight/Explain 和 SQL Export |
| M05 | Decision Kernel | 8 | 请求上下文、资格、打分、仲裁、后置过滤、短路和状态传递 |
| M06 | Audit & History | 5 | 审计表、序列化、记录粒度、状态映射和下游消费者 |
| M07 | Release & Operations | 4 | 环境配置、Feature Flag、降级、性能与发布顺序 |

本地草案按 `dhub/prompts/specialist-01-*.md` 至 `specialist-07-*.md` 整理，共用规则位于 `dhub/prompts/specialist-common.md`。 [领域提示词讨论](chatgpt-conversation://6b114453-67a8-83ec-8c25-c5faf5b6edf5)

**BOE 环境与功能范围。** BOE 是业务配置工作区，涉及创建、修改、审批及向 PROD 发布；Simulation 只是相关功能之一。BOE/PROD 应作为跨领域分析维度，不将全部 BOE 职责归入 M04。当前七领域及其调度仍为候选，待架构重新讨论。业务定义、依据与核查方向见 [BOE 与 PROD 业务环境背景](../../domain/boe-prod-context.md)。

**模拟相关触发条件示例（草案 M04）。** 需求改变决策规则、打分或过滤时，Main 为所有适用的 BOE 路径安排核查，后续调查中发现这一条件也要更新范围。比较同等版本、输入、状态和数据时效，明确哪些差异来自 Override、预计算与重算，或 SQL 可表达范围。资料缺失时记录受限路径及原因。此规则触发调查，影响状态按证据判定。Chat 做这类变更评估时也适用。

## 共享调度

| 阶段 | 执行与交接 |
| --- | --- |
| **绑定范围** | Main 保存需求原文、已知条件和可能受影响的渠道、环境及运行模式。服务端固定知识快照、仓库 SHA、匹配的索引、Checklist 和提示词版本。会改变结论的歧义写入假设或待确认项 |
| **轻量初筛** | 正式报告按选定领域目录派发初筛。同一个执行入口按 ID 加载 `common.md`、`glossary.md`、`specialist-common.md` 和该领域的提示词。给该角色原始需求、相关范围、资料可用性和已登记摘要，返回其核查状态及聚焦的调查请求。初筛阶段只消费输入上下文，资料读取交给两位 Investigator |
| **聚焦取证** | Main 验证调查请求，合并等价问题，把任务派给 Domain 或 Code。优先调查强制范围、重要边界、同一证据可解决的多项疑点。可先查清业务条件再追实现，也可先核技术入口，两侧 findings 均可触发后续取证 |
| **回填与补查** | Investigator 交回已核对发现、实际覆盖、证据 ID 和限制。Main 将相关部分送回 Specialist 形成领域结论。有新证据、适用范围变化或跨域冲突时复核对应核查项。先保留一轮聚焦的跨域补查，后续追加须有明确证据缺口和剩余预算 |
| **校验与交付** | Main 依据已验证的核查结果总结影响，服务端从核查目录和登记结果计算覆盖、雷达及模块状态。未执行或未返回的核查由运行时补为 `unknown`，注明原因。完成条件和报告投影见 [数据与交付契约](contracts.md) |

Chat 可以直接答复，也可以按当前问题调用既有调查或相关领域。普通问答使用轻量路径。正式全域报告由 Analyser 提交。聊天历史可帮助理解所指需求，引用证据需要用本轮快照回读并登记。两种入口都允许先隐式调查，再视需要发布或修订计划。 [现有自适应计划](../../architecture/agent-spec.md#adaptive-planning)

### 两位 Investigator 与复用

- **Domain Knowledge Investigator** 查 Confluence 中的业务规则、例外、适用范围和版本差异，以规则 findings 和代码线索交接。**Code Investigator** 验证仓库、调用、实现分支、配置、数据契约和现有测试，将源码发现或未查明之处交接。搜索命中和 CodeGraph 提供读取入口，关键论断引用相关原文窗口。
- Specialist 把业务或代码问题交给 Main 派发，提交受益的 `check_ids`、范围、已有 findings 和期望证据。跨领域疑点也回到 Main，带目标领域、共享对象或契约、适用条件、推断依据和问题。Main 决定转派、复用、补查或记录缺口。
- 在同一次运行内，只有归一后的问题、来源类型、范围及快照均等价时才合并任务。命中缓存或复用既有发现时，记录任务与各核查项的关联，沿用原始证据归属和工具跨度。同一疑点再次进入调查需要新增线索、证据或范围。来源版本、环境或执行路径不同的结论各自保留。
- Specialist 与 Main 只接收经筛选的结论、证据定位和有界摘录。各 Investigator 保持自己的工具白名单。完整原文由来源工具按授权范围读取。

例如取消 Outbound Mandatory Campaign 的频控豁免时，M05 提出豁免规则与实现的调查请求，M03 提出共享历史范围的问题，M04 核对模拟与解释路径。Main 可把同一适用范围内的频控原文提供给三个领域，再单独验证各自的运行路径。若只取得 Instant Decision 的证据，实时服务的结论可先交付，批处理和 BOE 未查范围进入待澄清。 [V0 频控示例](../../architecture/expected-workflow.md#5-example--frequency-cap)

### 预算和部分结果

首期继承 V0 的端到端上限，包含准备快照的最长 300 秒、50 次实际资料工具调用、50 次 Investigator 派单、每次 Investigator 派单最多 8 次资料调用、50 次计划更新尝试。Specialist 调用单独计量，纳入同一运行截止时间和模型耗时。首轮每领域至多一次，后续复核只派给证据或范围发生变化的领域。Main 急停前优先闭合任务、记录限制并保留终稿时间。 [现有预算](../../architecture/agent-spec.md#运行状态和预算)

首条纵切采用串行调度，验证同一运行的任务、证据及回放。若真实案例表明初筛等待是瓶颈，先对独立且无资料工具的初筛试行有界并发。Main 在派发前预留预算，回收时串行提交任务状态、证据 ID 和事件顺序。过期结果弃用，解析失败按角色做一次有界修复或保留缺口。部分领域受限时，已验证的结论仍可交付。

## 资料范围及证据

V2 通过组件与来源映射表达实际覆盖。按组件记录适用环境和执行模式、获准的 Confluence 页或目录、仓库 ID 及路径范围、来源可用性和未覆盖原因。范围来源是内网资料目录和实际映射。当前以项目 Git 基线和可用文档起步。Portal、Precompile、System Batch、Outbound Batch、Message Director、BOE、下游审计与运维配置逐项核实，有资料时继续用既有仓库列表和文档快照扩展范围。 [V0 联调入口](../../deployment/intranet-poc-handoff.md#固定仓库并复用-codegraph)

| 来源 | 可支持的结论和定位 |
| --- | --- |
| Confluence 原文 | 以 `page_id + version + section_id` 和读取范围支持业务定义、例外、预期和有明确范围的版本关系。Topic Wiki 和提示词用于导航，引用回原页。版本冲突保留双方及适用条件 |
| Git 源码、配置及测试 | 以 `repo_id + commit_sha + path + 行号` 支持指定提交内的实现、配置和已有断言。CodeGraph 用匹配 SHA 的索引定位，图不可用时走 Git 搜索和原文核对，并记录图限制 |
| 环境与数据契约 | Prod/BOE、发布、异步回调和数据新鲜度依靠适用的配置或契约。若有获准的运行记录，可作为带版本和定位的资料纳入快照。每个未提供的来源范围记录为待查，已验证的另一侧继续可用 |

FD2 的 21 步是业务流程导航，Kernel 的 12 阶段是实现导航。只有证据能说明两者在特定流程和调用条件下的对应关系。Stage 5–6 的精确含义单列为内网核对项。业务定义与固定提交实现有差异时，报告同时给出两侧证据和对需求的影响。 [现有 Decision Process Baseline](../../architecture/expected-workflow.md#decision-process-baseline)

Topic Wiki 的生成、Hybrid RAG 和图覆盖优化由同一批用例的漏检原因决定。首先区分来源缺失、检索排序、工具读取和综合判断问题。检索优化沿用现有工具契约，继续按相关性排序并原文回读。 [现有检索契约](../../contracts/expected-tools.md#22-search_documents) · [混合检索候选](../../contracts/expected-tools.md#25-后续候选--hybrid-rag)
