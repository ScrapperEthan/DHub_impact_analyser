# DHub PoC API 页面和 Trace

V1 沿用运行及事件接口。请求中的 `locale` 选择报告说明语言，新报告保存英文 Checklist 与已校验的英文评估。 [V1 报告字段](../specs/v1/README.md#报告数据契约) · [语言与历史回放](../specs/v1/language.md#4-界面切换与兼容)

## 最小运行服务

FastAPI 接收需求并运行 LangGraph。一个进程中的 Chat 和 Report 共用一个执行 worker。SQLite 保存 Report 请求、报告、Trace 和计划版本。开发部署支持 `demo` 和 `project` 两种模式，每次调查固定资料快照。演示模式标明使用合成资料，项目模式显示数据源状态。

| 方法与路径 | 契约 |
| --- | --- |
| `POST /api/runs` | 接收 `{"requirement":"…","locale":"zh-CN"}`。省略 `locale` 时默认 `en`。创建记录后返回 `202` 和 `{run_id, status:"queued"}`。请求校验或报告预留之和达到总时限返回 `422`。预留冲突附 `reserved_seconds` 和 `run_timeout_seconds`。拒绝发生在创建记录前 |
| `GET /api/runs?limit=50` | 按创建时间倒序返回 `{"runs":[…]}`，每项含 `run_id`、`requirement`（前 300 字符）、`data_mode`、`status`、`created_at`、`finished_at` 和已保存的 `locale`，不含报告和 Trace。`limit` 为 1–200 |
| `GET /api/runs/{run_id}` | 返回运行记录、`locale`、`source_snapshot`、`report`、可读的 `error` 以及 `queue_wait_ms` 和 `execution_ms`。时长字段在对应阶段结束后可用。报告存储前 `report` 为 `null`。V0 记录可缺少 `locale` |
| `GET /api/runs/{run_id}/events?after_seq=0` | 返回序号大于 `after_seq` 的事件，按 `seq` 递增。响应包含 `events` 和 `next_after_seq`，空列表沿用游标。可以用固定页长分批读取 |
| `GET /api/runs/{run_id}/stream?after_seq=0` | 随运行逐条发送同一事件序列。收到终态事件后结束，可用最后处理的 `seq` 恢复读取 |
| `POST /api/chat` | 接收 `{"message":"…","history":[{"user":"…","assistant":"…"}],"request_id":"<UUIDv4>"}`。`history` 和 `request_id` 可省略。完成后保留原响应 `{"reply":"…"}` |
| `POST /api/chat/stream` | 接收同一聊天请求，逐条发送本轮调查、计划和终态事件 |
| `GET /api/health` | 返回 `status`、`data_mode`、`chat_mode`、进程的 `asset_build` 及 `chat_limits`（`user_chars`、`assistant_chars`、`history_turns`、`context_chars`） |

未知运行返回 `404`。`source_snapshot` 包含知识快照 ID、导入覆盖范围和仓库列表，每条记录含仓库标识、分支、提交及可用性。缺失字段反映为未知或不可用。仓库在 detached HEAD 时分支可以为空，commit SHA 仍用于定位。

| 运行状态 | 含义 |
| --- | --- |
| `queued` / `running` | 已接收并等待执行，或已开始准备资料、调查或收尾。在线 Report 在进入独立英文评估时写入 `run.finalizing`。浏览器按此显示收尾中，快照仍使用 `running` |
| `succeeded` | 已交付通过校验的正式评估，适用的生成阶段完成 |
| `partial` | 已有可用结果，包括正式报告仍有调查缺口、中文失败而保留英文评估、仅完成取证，以及离线非样例的受限结果 |
| `failed` | 未交付可用评估或证据，或运行被中断。`error` 给出简短原因，Trace 仍可查看 |

队列满或服务停止接收任务时，提交返回 HTTP `503` 和 `X-DHub-Error-Code: QUEUE_FULL` 或 `SERVICE_STOPPING`。默认最多 8 个待执行任务，入队 120 秒仍未开始则结束为 `QUEUE_TIMEOUT`。Report 在原记录上写入失败终态。已接收的 Chat 流用 `chat.error`，同步 Chat 用 HTTP `503`。排队计时独立于准备快照时开始的 Agent 预算。断开 Chat 流可移除仍在排队的 Chat。已开始的 Chat 继续执行至结束或运行时限，底层外部调用的实际释放由适配器决定。Report 流断开后任务继续执行。 [配置](../../dhub/config/README.md#运行模式与路径)

### 流式消息与错误

两条流使用 `application/x-ndjson`，每个 UTF-8 JSON 对象以换行结束。静默期间默认每 12 秒发送 `heartbeat`，携带 `at` 和本流的 `request_id` 或 `run_id`。活跃业务事件重置保活间隔。响应带 `Cache-Control: no-store, no-transform` 和 `X-Accel-Buffering: no`。`heartbeat` 是传输消息，SQLite 回放仅保存带 `seq` 的业务事件。Report 流已开始后如果 SQLite 暂时无法读写，可发送无 `seq` 的 `stream.error`（`category: storage`、`error_code: STORE_ERROR`）并结束订阅。客户端复用 `run_id`，游标保留在最后成功处理的业务事件。

Report 在同一事务中保存报告（如有）、终态和 `run.finished`。连接中断后，页面用相同 `run_id` 和最后成功处理的 `seq` 续读，忽略重发的已处理事件。瞬时网络、服务错误或无终态的干净 EOF 最多自动恢复三次。非法 NDJSON、序号不连续或渲染失败会提示手动重试该运行。成功的快照可在渲染失败后重渲染。终态写入发生短暂 SQLite 错误时重试同一事务；两次均失败且工作已结束时，存储恢复后用 `STORE_ERROR` 结束残留运行并保留已写入的 Trace。进程重启时其余未完成记录以 `RUN_INTERRUPTED` 结束。

Chat 的 HTTP 响应通过 `X-DHub-Request-ID` 返回关联 ID。提交有效 UUIDv4 时使用该值，否则省略时由服务生成。校验拒绝也提供关联 ID，用于对照后台日志。`request_id` 只负责诊断关联。流中所有帧带此 ID 和时间 `at`。`chat.status` 先写 `queued`，真正执行时写 `running` 和 `queue_wait_ms`。`chat.completed` 携带 `reply` 与执行时间。`chat.error` 携带语义 HTTP 状态、`category`（`agent` 或 `queue`）、`error_code` 和安全的 `detail`。本轮登记了证据时，成功或失败终态前发送一次 `chat.evidence`，结构与 Report 证据相同，摘录最多 2000 字符，超出时标记 `excerpt_truncated`。证据 ID 每轮从 E1 开始。后台继续完成与浏览器已收到属于各自的可观测状态。

请求拒绝使用实际 HTTP 状态；应用可附 `X-DHub-Error-Code` 和 `X-DHub-Error-Category`。HTTP `422` 结构化字段只提供出错字段、类型和约束。技术详情分别显示网络、HTTP、流协议、Agent、页面显示和存储，以及队列和页面版本。日志关联 Chat 的 `request_id` 或 Report 的 `run_id`，记录阶段、队列及执行耗时、错误码和安全摘要。

### 聊天长度与浏览器历史

发送与接收按去掉首尾 Unicode 空白后的码点数计量。当前问题与每轮历史的 `user` 必须为 1–8000 字符，历史 `assistant` 为 1–12000 字符。HTTP 请求体最多 12 轮；模型上下文按从近到远取成对问答，含当前问题在内最多 32000 字符。浏览器仅选取有成功答复且长度有效的轮次，省略过长或超预算问答时显示提示。历史保留完整原文和答复。

浏览器在发出 Chat 请求前保存问题、时间、ID 和状态。进行中写入会节流，终态立即尝试写入。历史加载兼容旧问答，旧单会话迁移成功写入后才移除原 key。每轮缓存最近 6 个简化计划、最多 120 个跨度的白名单摘要及至多 50 条证据（摘录各 500 字符）。缓存优先保留已存证据的原工具及祖先，再保存较新的跨度和安全模型诊断。配额用尽或禁用存储时原记录保留，新内容在本标签页可读并提示保存状态。打开页面时遗留进行中的 Chat 显示为中断、后台结果未知。可回放范围取决于浏览器已收到并成功保存的帧。

### 页面资源版本

入口 HTML 用 `Cache-Control: no-cache` 和 ETag 重新验证。进程启动时生成资源快照，HTML 从 `/assets/{asset_build}/…` 加载脚本、样式、相对模块和图表渲染器，资源按内容指纹可长期缓存。旧指纹请求返回 `410`。页面通过 `/api/health` 识别进程切换，提交携带 `X-DHub-Asset-Build` 时服务核对版本，不匹配返回 `409 ASSET_BUILD_MISMATCH`。页面提示刷新并保留站点存储。未携带该头的 API 调用仍可提交。 [部署核对](../deployment/intranet-poc-handoff.md#部署版本与流式复测)

## 影响报告约定

报告由后端以结构化 JSON 交付，前端按字段渲染。

| 字段 | 内容 |
| --- | --- |
| `requirement_summary` 与 `assumptions[]` | 用户目标、适用范围、条件、已采用的假设 |
| `summary` 与 `current_support` | 一句话影响结论。`current_support` 含 `status`、`reason`、`evidence_ids`。状态为 `supported`、`partially_supported`、`change_required` 或 `unknown`，限于当次调查快照 |
| `impact_items[]` | 每项含 `id`、`kind`、`target`、`effect`、`status`、`reason` 和 `evidence_ids`。可带 `related_item_ids` 表示影响路径，例如代码影响指向对应业务规则 |
| `evidence[]` | 已读取的证据引用，结构见下 |
| `investigation_findings`、`investigation_plan` | 在线调查保留的结构化发现及最新计划。每次发现含稳定 `finding_id`、角色、任务和原有证据 ID。已交付报告与降级结果均可从运行 JSON 取得这些字段 |
| `regression_scenarios[]` | 情景、触发条件、当前预期、拟议预期和依据。可关联已有测试。证据未确定的预期留空或注明假设 |
| `coverage` 与 `open_questions[]` | 已调查资料、不完整来源和待业务方或开发者确认的问题 |
| `checklist_assessment` | V1 的版本化 Checklist，包含需求信息、雷达、各 Domain 的动态核查与覆盖、波及面、待澄清问题、跨团队依赖和签字项。`schema_version: 2`、`template_version: v1-dynamic-1` 使用动态分组；旧固定题目以 `schema_version: 1` 回放，V0 可缺少此对象 |
| `canonical_assessment` | 已校验的英文评估。包含相同的 Checklist、结论、覆盖及 `normalized_requirement`。通过外层 `evidence` 解析同次运行的证据引用。未完成正式评估时省略 |
| `investigation_status` | `complete` 表示调查阶段完成，`partial` 表示阶段受限或报告记录了调查缺口，`not_started` 表示未进入调查 |
| `report_status` | `completed` 表示英文评估已通过 Schema、语言和引用校验，允许零条影响项。`evidence_only` 表示评估未完成且有证据可回放，`failed` 表示评估未完成且无可用证据。降级也保留已经取得的 Findings、计划及失败原因 |
| `language_policy`、`explanation_locale`、`localization_status` | `english-checklist-v1` 使用固定英文 Checklist。`explanation_locale` 标识展示的说明版本。中文本地化采用可用译文并以英文补齐，状态为 `complete`。中文调用失败或其结果无可用译文时为 `failed`，显示英文评估。英文交付与降级调查结果为 `not_applicable`。运行记录的 `locale` 保持提交时的语言 |
| `report_issue`、`localization_issue` | 出现失败时记录 `phase`、`error_code` 和经过限长的 `error_summary`。详细的阶段时间与异常类别可在 Trace 查看 |

阶段状态随报告存储，`run.finished.output_summary` 也包含这三个字段。历史运行可能缺少阶段状态，仍按保存值回放。接收端仅在 `report_status` 明确为 `completed` 时据此确认正式评估完成。

`kind` 可为 `process`、`business_rule`、`code`、`configuration`、`test`、`downstream` 或 `conflict`。`effect` 可为 `direct_change`（拟议变更直接触及）、`indirect_effect`（输入输出或依赖可能受影响）或 `verify`（需要进一步核对）。影响项的 `status` 可为 `confirmed`、`potential` 或 `unknown`。`confirmed` 表示该影响有当前资料支持，拟议行为以预期表述。`potential` 写明推断和条件，`unknown` 写清所缺证据。已确认的影响和现有能力判断须有能够打开或定位的证据。

动态 Checklist 的 `modules[]` 始终有七个 Domain。每个 Domain 有 `checks`、`coverage`、`check_count`（实际条数）和 `reviewed_count`（已核查条数）。`coverage` 保存范围、结论、缺口、证据、调查跨度和 `unreviewed_roles`，可在零核查项时记录实际调查。`unknown` 配合 `assessment_stage` 的 `reviewed` 或 `unassessed` 分别显示 Unverified 或 Not checked。 [动态 Checklist 规格](../specs/v1/dynamic-checklist.md)

每条证据包含 `evidence_id`、`source_type`、`excerpt` 和 `tool_span_id`。证据 ID 在运行内唯一，`tool_span_id` 指向首次登记该证据的工具调用。新记录另有首次取证的 `agent` 和来源窗口截断信息。由显式任务派单收集的证据带有 `task_id`。来源定位如下。

| 来源类型 | 定位字段 |
| --- | --- |
| `confluence` | `page_id`、`version`、`title`、`section_id`、起止行号、章节内字符偏移、`feature_drop`、`source_url`（可用时） |
| `code` | `repo_id`、`branch`（可空）、`commit_sha`、`path`、`start_line`、`end_line`、`column_offset`、`end_column_offset`。配置和测试采用相同定位 |

后端检查证据 ID、读取来源和快照一致性，并保留足够上下文供人核对。前端在链接不可用时仍展示可复制的版本、章节或行号定位。

原文工具与证据条目使用同一读取窗口。有脱敏时使用等长掩码并标记 `redacted`。代码证据字段中的字符偏移从 0 开始，终点为开区间。Agent 交接只带证据索引，原文窗口通过 `read_evidence` 按需读取。重复读取及复读复用原证据 ID、`tool_span_id` 和 `task_id`，后续任务可在自己的 `plan.tasks[].evidence_ids` 引用同一证据。 [证据工具和续读](expected-tools.md#13-共享-findings-与-evidence)

## Trace 事件

服务端在执行边界记录事件。真实工具执行开始时写入 `tool.started`，结束时写入 `tool.finished`，两者共享 `span_id`。超时和失败在结束事件中展示。每次 Investigator 派单记录为主 Agent 下的 `agent.started` 和 `agent.finished`，`input_summary.question` 保存派单问题，`input_summary.task_id` 保存有关联的计划任务 ID。

| 字段或规则 | 用途 |
| --- | --- |
| `run_id`、`seq`、`at` | 分析事件附有运行 ID、连续递增序号及 ISO 8601 时间 |
| `type` | `run.started`、`run.finalizing`、`run.finished`、`agent.started`、`agent.finished`、`tool.started`、`tool.finished`、`plan.updated`、`llm.finished`、`phase.issue`、Chat 状态、证据和终态 |
| `span_id`、`parent_span_id`、`agent_id` | 关联同一事件对和调用层级。Run 是根。`agent_id` 为 `main`、`domain`、`code`，Run 事件可为空 |
| `status`、`elapsed_ms`、`queue_wait_ms` | 状态开始时为 `running`，结束时记录结果及耗时。任务生命周期事件另记录排队耗时。工具结束可为 `succeeded`、`partial`、`failed` 或 `timeout` |
| `stage` 或 `tool_name` | Agent 任务摘要或实际工具名。重复调用各有自己的 `span_id` |
| `input_summary`、`output_summary`、`error_code`、`error_summary` | 白名单参数、结果及错误摘要。搜索摘要有实际范围、返回数、截断状态、`has_more` 和可用性警告。来源全部不可用时，工具 Trace 为 `failed`，搜索摘要为 `unavailable` |

工具结束事件示例为合成数据。

```json
{
  "run_id": "demo-run-1",
  "seq": 9,
  "at": "2026-11-25T03:00:04.520Z",
  "type": "tool.finished",
  "span_id": "tool-3",
  "parent_span_id": "domain-1",
  "agent_id": "domain",
  "tool_name": "read_document",
  "status": "succeeded",
  "elapsed_ms": 24,
  "input_summary": {"page_id": "DEMO-FD2", "version": "1", "section": "Phase 5 / Step 18"},
  "output_summary": {"section_id": "sec-5", "start_line": 5, "end_line": 9, "truncated": false, "next_offset": null, "evidence_ids": ["E1"]}
}
```

Trace 的可见内容限于执行事实和获准展示的业务摘要。服务端在保存事件前过滤凭证、敏感参数和长原文，前端按文本显示。前端按 `seq` 去重，用 `span_id` 合并开始和结束事件，以 `parent_span_id` 嵌套子跨度。先到的子项在父项到达时归位，缺父项时可在根层查看。手动折叠优先于默认状态，证据跳转可展开祖先并把键盘焦点移到原工具。

`llm.finished` 是单条模型往返事件。`phase` 标识 `normalization`、`investigation`、`report` 或 `localization`，`parent_span_id` 关联当前 Agent 调用，显式任务另带 `task_id`。`input_summary` 记录 `call`、`operation`、`provider`、`model`、`output_token_limit`、调用前阶段及总预算、实际 `timeout_ms` 和可用调用计数。`output_summary` 记录调用后预算、工具调用数、`usage` 和安全的 `finish_reason`、`incomplete_reason`。网关明确提供时另有 `http_status`、`gateway_code` 或 `gateway_parameter`。`usage` 的 `input`、`output`、`total`、`reasoning` 只记录网关实际提供的值，整体未提供时为 `null`。`elapsed_ms` 是客户端往返耗时。Trace 按父跨度归组，模型调用详情默认折叠。分析事件由 SQLite 回放，聊天事件随本轮发送并按白名单缓存。

`phase.issue` 记录实际阶段（含 `preparation`）、操作、异常类型、剩余预算和分类错误。已知输出耗尽为 `output_token_limit`，明确上下文超限为 `context_limit`，只有兼容 `length` 且缺少支持输出耗尽的用量时为 `ambiguous_token_limit`。网关明确拒绝额度时为 `output_limit_rejected`。旧 `token_limit` 事件按保存内容回放。诊断只使用安全元数据和固定错误说明。

重复读取的 `tool.finished.output_summary` 带 `cache_hit: true`、`original_tool_span_id` 和复用的 `evidence_ids`。工具调用轨迹仍可逐次查看。

证据复读使用独立的 `tool.started` / `tool.finished` 对，带 `lookup: true`、阶段和适用的 `task_id`。`output_summary` 记录 `evidence_ids`、`original_tool_span_id`、返回字符数及截断/续读状态。Evidence 链接继续指向首次取证。

CodeGraph 查询与续读用 `result_ref` 关联 Trace。Trace 记录来源名称、返回量、捕获量、续读状态、截断和警告数量。原始查询、图正文、provider 警告文本和可续读的 `result_id` 留在调查工具调用中。`retrieval_coverage` 将实际搜索和图状态传给 Main。

工具失败时，Trace 行在状态旁显示 `error_code`，展开后显示 `error_summary`。调查员收到同一失败的结构化结果 `{error, message, tool, status, input, hint}`，其中 `input` 是 Trace 白名单参数，`hint` 给出改正参数、换用工具或记录缺口的建议。Investigator 的 findings 带 `tool_errors`，列出本次派单中失败的工具、错误码、说明和参数摘要，供 Main 重试、改派或更新计划。所有错误文本都经过与 Trace 相同的脱敏。

## 调查计划事件

接受新计划、修订计划或新增任务证据时，`plan.updated` 携带完整快照。其 `span_id` 指向所属 Main，版本从 1 开始，在该次请求内递增。每个任务的 `evidence_ids` 来自本次运行实际登记的证据。历史事件可能缺少该字段。采用直接答复或隐式规划时，页面随实际调用展示 Trace。

```json
{
  "type": "plan.updated",
  "agent_id": "main",
  "span_id": "main-1",
  "plan": {
    "version": 3,
    "goal": "Assess the impact of removing the Frequency Cap exemption for Outbound Mandatory Campaigns",
    "scope": {"Affected channel": "Outbound", "Regression scope": "Existing Inbound behavior"},
    "candidate_steps": ["P5 Step 18 · Frequency Cap"],
    "tasks": [
      {"id": "T1", "agent": "domain", "question": "Verify the exemption rule", "status": "completed", "evidence_ids": ["E1"]},
      {"id": "T2", "agent": "code", "question": "Check the shared implementation", "status": "completed", "evidence_ids": ["E2", "E3"]},
      {"id": "T3", "agent": "code", "question": "Review configuration and regression assertions", "status": "in_progress", "evidence_ids": []}
    ],
    "reason": "Both channels use the same implementation. Check whether the change can be isolated to Outbound."
  }
}
```

字段约束和任务状态见 [update_plan](expected-tools.md#12-update_plan)。计划描述待答问题及其状态，报告引用本次运行实际读取的证据。

## 页面要求

- **输入区**提供 **Change Request** 文本框、**Use Example** 和 **Run Analysis**。创建运行后显示当前状态和资料模式。
- **Report History** 是可收起的列表，显示最近 50 次运行的状态、需求、资料模式和时间。点击一项载入该运行的报告、计划和 Trace，当前运行高亮。
- **聊天页**左侧列出本浏览器的会话。失败和中断轮次保留问题及已收到的调查，并可通过 **Reuse question** 把原问题填回输入框。回复中的证据 ID 可打开 **Sources**，对应工具调用仍在 Trace 时可使用 **View Tool Call**。
- **报告区**把摘要和适用范围放在前面，随后展示影响项、风险或冲突、回归建议和待确认项。用 **Evidence-backed**、**Potential** 和 **Unverified** 标识证据状态。点击一条证据可查看来源定位，并高亮对应工具调用。
- **Download Report** 位于报告标题右侧，提供 HTML 和 JSON。当前运行进入终态且 `GET /api/runs/{run_id}` 返回了 `report` 时才可用，运行中、无报告或运行不存在时禁用。导出在浏览器内完成，不调用新接口，也不重新分析。JSON 是保存的 `report` 原样序列化。HTML 是单文件，内嵌样式，不含脚本和外部资源，展开全部折叠内容，不含 Trace 和 View Tool Call。降级结果沿用页面上的 **Investigation Result** 标题和警告。文件名为 `dhub-impact-<run_id>.html` / `.json`。 [DHUB-007](../ledger/2026-12-09-report-export-poc.md)
- **Trace 区**按时间显示三个 Agent 的任务和下挂的工具调用。角色用名称、颜色和缩进识别，例如主 Agent 用蓝、业务调查用紫、代码调查用绿。每行显示工具名、状态和时间或耗时，展开后可看到参数摘要、命中数、证据 ID 和错误摘要。
- **调查计划**展示版本、完成计数、范围、候选步骤、任务状态、修订原因和证据链接。用 **Previous Version** 和 **Next Version** 回看变化。聊天页的证据链接指向对应工具调用。
- **布局**以桌面浏览器为设计和验收目标，采用报告与调查双栏布局。窄屏适配不属于 V0 验收要求。逐事件更新进度，终态可滚动和展开。部分结果和失败保留相应说明，用户可以修改输入再次发起运行。
