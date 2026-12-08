# DHUB-005 — Output Token Limit、Evidence 按需交接与 Trace Tree

- 首次记录：2026-12-08
- 优先级：P0（输出限制阻断正式报告）；P1（上下文交接、Trace UI）
- 状态：Local verified（A1–A8，A9 待内网复测）
- 范围：V1 Analyser、共享 Agent Runtime、LLM 配置与 Trace；Chat 共用能力需回归
- 关联：[DHUB-001 Time Budget](2026-12-07-v1-time-budget-report-recovery.md)、[DHUB-004 运行诊断](2026-12-08-chat-report-failure-diagnostics.md)
- 来源：2026-12-08 内网测试截图、开发者确认和本地源码核查。第 1–5 节保留故障基线和修复要求，当前结果见第 6–7 节。

## 1. 现象与诊断

跨渠道频控相关需求，中文报告，调查计划 v9 显示 4/4 完成，24 次工具调用，保留 Confluence 与源码证据。主 Agent 总耗时约 505.39 秒，终态 partial / evidence-only，未产生有效 Canonical Assessment。

| 阶段 | 现象 | 剩余总时间 | 剩余阶段时间 |
| --- | --- | --- | --- |
| Investigation | 14:54:15，LLMError / token_limit | 182.938 s | 82.938 s |
| Finalize English report | 14:55:48，耗时 93.39 s，LLMError / token_limit | 89.516 s | 49.516 s |

错误为 The model response reached its output token limit. 本次尚未进入中文本地化；不能归因于中文翻译，也不是已证实的 Time Budget 耗尽。计划完成并不等于评估完成。

开发者确认内网配置了 `LLM_MAX_TOKENS=6000`。这是两次输出截断的首要原因候选；6000 是已知配置，是否被 DHUB 前缀、站点 YAML、网关实际限制覆盖，以及失败调用实际 output/reasoning tokens，需日志核对。不要将其称为已确认的 input context overflow。

本地 `dhub/llm/openai_chat.py` 在 finish_reason=length 时标记 truncated（某些兼容网关也可能将上下文限制映射为 length）；`local_responses.py` 在 incomplete_details.reason=max_output_tokens 时标记 truncated；`agents/runtime.py::chat` 抛出 token_limit。HTTP 错误目前以 gateway_http 为主。现有 trace 持久化 llm.finished，但前端未显示，usage 归一化仅包含 input/output/total。

## 2. P0：默认输出额度 32K，并保留显式配置

用户明确决定默认 32K（32768），不是 32000，也不是每轮必须生成 32K。它是单次调用允许的最大输出，不是输入窗口或整个 run 的累计预算。

- 将默认有效 `LLM_MAX_TOKENS` 调整为 32768，检查 `dhub/config/settings.yaml`、`settings.py`、`model.py`、`.env.example`、部署说明及测试，避免多个默认值不一致。
- 保留 `DHUB_LLM_MAX_TOKENS` > `LLM_MAX_TOKENS` > 站点 YAML > 内置默认值的优先级。对缺省、空值和显式合法正整数行为做测试；非法值应清晰报错。不能静默覆盖用户明确配置的小额度。
- 内网原有显式 6000 必须由部署者改为 32768 或移除旧覆盖，单改代码默认值不会生效。验证真实网关允许的 max output 和 context window，若不支持 32768，应明确告警并采用模型支持的显式配置，不能假装已获得 32K。
- 两个 provider 保持各自正确的请求字段（max_tokens / max_output_tokens）。如果内网适配器另有实现，应一同核实。Reasoning tokens 可能计入输出预算。
- 不要求本轮增加复杂的按阶段配置机制；32K 为统一默认上限，仍用精简 Prompt 控制正常输出。阶段级上限为后续可选增强。
- 记录每次模型调用的安全诊断：phase/agent/operation、有效请求上限、provider/model、input/output/total/reasoning tokens（网关支持时）、原始 finish reason 或 incomplete reason、错误分类及剩余时间。未提供的数据标记 unavailable，不伪造；不记录敏感完整 prompt 或源文件。
- 区分已明确的 output_token_limit 与 context_limit；兼容 length 不能明确归因时保留原始原因和不确定性。保留旧 token_limit 事件回放兼容性。

## 3. P0：调查与正式报告职责分离、输出截断专用恢复

当前 `agents/main.py::_assess_online` 从调查开始加载完整报告 Schema、写作规则、英文报告 Few-shot，`_run_online` 可直接返回 Report；异常后 `_write_report` 再用新 Messages 生成完整 JSON。若首次失败已设置 repair，后一次失败直接退出，未专门降低输出规模或重新分配额度。

建议实现（与用户确定的 32K 和 Evidence 策略配合，不引入新 Agent）：
- Main 调查阶段只用业务背景、Planning、调查指南与最小调查完成契约；以结构化 Findings、任务状态、证据引用及 gaps 结束，不要求输出完整 Report JSON。
- 正式英文评估阶段使用独立 Messages，加载现有 Humanizer / Clear Explain、报告 Schema 与英文风格；仅在这里生成正式评估并校验。中文继续使用既有 Canonical Assessment 本地化契约。Chat 不强制走报告阶段。
- 保持 DHUB-001 时间预留和动态 Runtime Budget；不能因 32K 延长调用而吞掉中文预算。测试实际输出耗时。
- 输出截断不是 JSON 格式错误：禁止把截断 JSON 当完整报告、禁止在相同额度和相同输出规模下机械重试。按剩余预算选择有界的精简报告重试（保留七领域覆盖、Not checked/gaps、证据引用和必要结构），或模型允许时增额；需要时评估分块按领域生成并程序化组装作为后续方案，不强制在 PoC 一次完成。
- 不把未评估的领域标记为无影响。若无法生成有效正式评估，保留已有 Findings、Plan、Evidence 与具体失败原因，沿用 partial/evidence-only；若英文已校验而中文失败，继续展示英文评估。
- 保留报告 Schema、动态 Checklist、证据校验和历史回放的兼容性。不要用删除重要核查项来换取短报告。

## 4. P1：共享 Findings，Evidence 按需拉取（明确架构决定）

### 4.1 当前行为和边界

`agents/runtime.py::investigate` 每个 Subagent assignment 创建独立 messages，`chat_with_tools` 仅在本次 assignment 内积累原始工具消息；Main、Domain、Code 不共享完整 transcript。Domain/Code 的 run 入口却每次传入此前全部 domain_findings、code_findings、plan 与 snapshot。共享 Runtime 保存 evidence 字典及 trace、预算等。

`tools/utils/delegation.py::run_investigation` 将完整 finding 存入 State，并将本次 evidence（每条 excerpt 至多 1200 字符）与 finding 一起返回 Main；Main 把工具返回追加到 transcript。`main.py::_assess_online` 的备用 report_data 又注入全部 evidence（每条 excerpt 至多 1800 字符）。目前不存在独立的按 ID 读取已有 Evidence Store 的模型工具。其他 Subagent 当前不一定直接收到这些 evidence excerpt；但 findings 无统一长度限制，可能携带原文，且反复传入。应区分已存在的膨胀路径和未来需要防止的路径，不宣称所有 Agent 已共享原文。

### 4.2 目标设计

**共享的是调查结论、证据索引和资料访问能力，而不是证据全文或其他 Agent 的 Messages。**

- Shared Investigation State：保存所有结构化 Findings，包含 finding_id（若现有结构未具备则增量加入稳定 ID）、task_id/agent、业务或代码结论、适用条件/例外、相关标识符、evidence_ids、缺口等。允许 Main/Domain/Code 共享 findings；默认交接优先选当前任务相关的 findings，仍可按需发现其他 findings。不要将原文段落或长代码块伪装成 finding 重复塞进 Context。
- Shared Evidence Store：复用现有 run-scoped runtime.evidence 与来源快照，保存现有允许留存的证据内容、定位字段、来源版本/commit、原始 tool span、任务关联和截断信息。完整已有证据及持久化报告证据保持可用，不因 Context 裁剪而丢弃。证据窗口可能不是整篇文档或整个文件，需更多内容时沿用来源工具和 continuation。
- Evidence Index：交接仅给紧凑引用，如 E3、类型、标题/路径、版本/commit、section/line range、简短相关性说明（可由 finding 提供），不得默认附 excerpt。可按相关性选择索引或通过工具查找；不要求每轮重新传入整个索引。
- Evidence Retrieval：建议新增共享只读 `list_evidence`（按 task/agent/source/关键词等查找，分页，返回 metadata）和 `read_evidence`（按 evidence_id 读取已存窗口，支持受限长度/分页）；具体名称及参数可由实施者与现有工具契约协调。Main 和两个 Subagent 可用；不是让一个 Agent 重新执行另一个 Agent 的所有工具。
- 读取已有证据应复用原 ID、来源快照及原始 Trace，不重复注册同一原文；新 retrieval span 记录访问关系。run 范围隔离、沿用敏感字段过滤、权限和版本验证，不允许跨 run 任意取证。未知 ID、截断、缺证返回明确错误或 continuation。计入合理的独立读取预算及全局时间，不允许无界读取。
- 报告阶段优先使用 Findings 与引用索引，只按需读取对关键影响、冲突或不充分 findings 的证据。若保留严格无工具的最终 JSON 生成调用，则在它之前安排有界的证据核对/选取步骤，只附选中的必要摘录；不要同时要求无工具且按需调用工具。最终由应用用完整 Store 做引用校验和 UI 展示。
- 对未实际核查的细节不得仅凭 E ID 推断；必须按需读证或标为缺口。保持原始 Evidence、报告、导出和 Evidence→Trace 跳转可追溯。
- 先实现以上交接与字段裁剪，不引入 Memory Agent、外部向量数据库或复杂摘要。必要时在 Main 的长 transcript 中将已完成任务的旧 tool call/result 配对替换为结构化 state 引用；不得破坏 Responses native tool history 或 Chat Completions call/result 配对。保留当前任务近期消息及关键信息，按输入 token 观测结果决定进一步 compaction。

### 4.3 示例（示意，不是实际业务证据）

Domain 返回 finding: “A shared customer-level frequency cap may apply across channels; verify the configuration and counter key.”，evidence_ids: [E1, E2]。Code 收到结论和 E1/E2 的定位，不收到 Confluence 原文；如果需要确认例外，调用 read_evidence(E2)，否则直接按线索调查实现。Main 同理，最终引用 E1/E2；应用从 Store 展示对应证据。仅示意交接机制，不是已证实的频控规则。

## 5. P1：Trace 真正父子折叠与模型诊断

截图中折叠“核对业务规则”后，其 search_documents/read_document 仍可见。`dhub/static/investigation.js::createTraceView` 当前根据 parent_span_id 计算 depth，实际将所有 details row append 到同一 list。应以现有 span_id/parent_span_id 构建真正树形结构，父节点折叠隐藏全部后代（包括 tool 与孙级 span）；不能只改 CSS 缩进。
- 分离 details 的结果摘要容器与 children 容器，render 更新摘要不能清掉子节点。正确处理实时事件、重复更新、先子后父、历史回放、缺父节点与 locale 切换。
- 调查中展开正在执行的分支，完成后默认收起成功的子任务，失败节点默认可发现；不强制覆盖用户手动折叠的状态。
- Evidence 定位自动展开所有祖先，再高亮、滚动与键盘聚焦目标工具；保留总工具次数、角色、耗时、状态及 cache hit。
- 将现有 llm.finished 或其安全摘要纳入诊断详情，可查看逐次模型 usage、输出上限、结束原因；默认折叠，避免每次模型往返淹没业务工具记录。避免 phase.issue 与 agent.finished 重复信息造成误读。
- 中文界面中降级标题和状态保持语言一致；本轮核心仍是父子折叠和诊断，非全量 UI 重做。

## 6. 验收（实施者回填实际结果）

| 编号 | 验收条件 | 实际结果 |
| --- | --- | --- |
| A1 | 两种 provider 的默认请求额度为 32768，验证覆盖、空值、非法值和部署示例。 | 本地通过。捕获 `max_tokens` / `max_output_tokens`，验证默认、显式 6000 和其他合法值，以及 DHUB 前缀、站点 YAML 和空值的优先级。 |
| A2 | 模拟 6000 输出截断、context 超限、歧义 length、缺失 usage 和 reasoning usage，检查安全诊断。 | 本地通过。分类和结束原因分别保留，缺失用量按不可用显示。诊断测试检查提示词、原文和凭证字段。 |
| A3 | 优先调查，随后用独立英文阶段形成 Canonical Assessment。回归中英文与 Chat。 | 本地通过。捕获调查与报告的实际请求，核对独立消息、写作 Few-shot 和 Report Schema 的加载范围、冻结英文评估及 Chat 的原生工具往返。 |
| A4 | 注入输出截断和时间不足，核对恢复、调查结果保留及中文失败回退。 | 本地通过。模拟首次评估、格式修复、精简重试分别耗时 3、6、8 秒，英文截止和中文预留生效。余量不足时直接交付调查结果，重复截断时停止重试。中文失败保留已校验英文评估。 |
| A5 | 多轮 Domain/Code 默认交接只传 Findings 和证据定位。捕获请求并比较输入体积。 | 本地通过。合成案例的英文报告用户消息为 6706 字符，同材料加入默认证据摘录的对照为 7165 字符。实际网关输入 Token 待 A9 核对。 |
| A6 | 三个 Agent 可按需查询证据，保留原 ID、版本、Git SHA、定位及工具跨度。覆盖分页、截断、无效 ID、跨运行与预算。 | 本地通过。查索引和复读命中原窗口，Trace 关联 `original_tool_span_id`。测试覆盖工具参数、已存窗口分页、原来源续读和运行隔离。 |
| A7 | 正式报告、引用、未核查领域、冲突和历史回放验证。 | 本地通过。以运行详情 API 的 JSON 导出与 SQLite 重开回读核对报告、Findings、计划、原始证据和引用校验。模型测试保留七个 Domain 与未核查或冲突范围。 |
| A8 | 桌面浏览器真实父子折叠、实时更新、证据跳转、回放及中英文状态。 | 本地通过。Chrome 1440 × 900 验证隐藏整棵子树、先子后父、重复与缺父事件、手动折叠、证据焦点及 Chat 模型诊断回放。 |
| A9 | 用真实网关和同资料快照比较 6000 与 32768，验收中英文正式报告。 | 待内网复测。需目标部署、实际模型能力及网关 usage。 [部署与取证步骤](../deployment/intranet-poc-handoff.md#模型输出额度) |

实施顺序建议：先 A1/A2 快速解除限制并获取诊断 → A3/A4 解决阶段耦合和恢复 → A5–A7 证据交接 → A8 UI（可并行）→ A9 内网验收。维持当前三 Agent，不提前实施 V2 Specialists。

## 7. 处理记录

2026-12-08 登记内网现象。核对当时的平铺 Trace、独立 Investigator 消息、累积 Findings 和证据摘录注入。开发者确认内网显式配置 6000，决定默认 32768 并按需交接证据。

2026-12-08 完成本地实施，验证基线为 `342d7be` 加本次工作区改动。`LLM_MAX_TOKENS` 控制所有在线模型调用的单次输出额度，因此沿用通用变量名。调查与英文评估分别使用独立的输出契约。现有 Main、Domain、Code 共享 Findings 和同次运行的证据表。报告和 Chat 共用嵌套 Trace，模型详情按父跨度折叠。 [配置](../../dhub/config/README.md#模型设置) · [运行时](../../dhub/agents/README.md) · [工具](../contracts/expected-tools.md#13-共享-findings-与-evidence) · [报告](../specs/v1/README.md) · [Trace](../contracts/api-ui-trace.md#trace-事件)

### 本地测试

| 命令 | 结果 |
| --- | --- |
| `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` | 78/78 通过，含输出额度、阶段预算、交接与 SQLite 回放专项。 |
| `node --test tests/js/chat-history.test.mjs` | 6/6 通过，含证据祖先和安全模型诊断回放。 |
| `.\.venv\Scripts\python.exe -m unittest discover -s tests/browser -v` | 18/18 通过。Chrome 158.0.8127.91，1440 × 900，合成资料与模拟网关。 |
| `.\.venv\Scripts\python.exe -m pip check` 和 `git -c core.safecrlf=false diff --check` | 依赖与差异格式检查通过。 |

### 内网复测

核对部署 Git SHA、实际 provider/model、网关允许的单次输出与上下文窗口。检查 `DHUB_LLM_MAX_TOKENS`、`LLM_MAX_TOKENS` 和站点 YAML，处理生效的旧 6000 覆盖。在相同资料和模型条件下运行原跨渠道频控案例，比较两个额度，分别记录 `run_id`、每次请求额度、用量、结束原因、阶段耗时和最终报告状态。中英文由同一 Canonical Assessment 追溯到原证据。若网关只支持较低额度，记录限制及实际部署值。 [Current Status](../current-status.md) · [正式验收](../validation/v1-acceptance.md#dhub-005-输出额度证据交接与-trace)
