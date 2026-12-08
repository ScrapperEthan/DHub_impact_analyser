# DHUB-004 — Chat 失败、历史缺失与报告无响应：诊断及修复任务

- 日期：2026-12-08
- 优先级：P1（如内网确认正常流程无法交付，提升为 P0）
- 状态：Local verified（A，待内网复测；阶段 B 待实施，C 暂缓；17:09 新增复现见第 10 节，本次仅记录）
- 本地审查基线：`c480a99`，审查时 Git 工作区干净。
- 内网截图记录：内网诊断基线 `23320fd`，来源基线 `c480a99`；内网实际部署进程、浏览器加载版本及故障日志尚未核实。
- 关联：[DHUB-001 时间预算与报告降级](2026-12-07-v1-time-budget-report-recovery.md)、[当前状态](../current-status.md)、[API/UI/Trace 契约](../contracts/api-ui-trace.md)。

## 1. 给 Codex 的任务

修复 V1 Chat 与 Impact Report 的运行可靠性，优先确保用户能知道任务是否提交、排队、调查、收尾、完成或失败；已完成的工作不能因为最后一步失败、渲染异常或浏览器断线而无声消失。按下文 A、B、C 分阶段实施，A 为本轮必做；B 为下一阶段可靠性升级，先做接口与安全设计、在隔离和数据保留边界明确后实施；C 暂缓，不为了消除排队直接扩大并发。若 A 与 B 需要共同的数据模型，先说明迁移方案，不做临时双重数据源。

开始前阅读根 AGENTS.md、[源码导读](../../dhub/README.md)、Agent/Runtime、配置、Store 及相关模块 README、[测试说明](../../tests/README.md)、现有 API 契约与 DHUB-001。以实际 checkout 为准，核对已有修复并保留用户及内网已有扩展。不要修改实际业务资料、网关凭证或擅自覆盖内网配置；不引入 V2 Specialist，不改变现有 Checklist、英文调查、Canonical Assessment 与中文本地化规则，不重写 Humanizer/Clear Explain 提示词。最终给出改动文件、测试结果、待内网验证项目及限制；不把本地模拟通过当成内网故障关闭。

## 2. 内网故障复盘与证据边界

用户在 2026-12-08 内网测试时遇到：

1. Chat 出现计划并执行调查，最后显示“连接失败，请重试”；历史不可见。
2. Impact Report 点击开始后没有明显反应，也看不到调查记录。
3. 内网 Codex 的截图记录了代码对比和复现诊断：静态文件混用、单线程排队、422、存储失败、最终回复失败、无保活等情景。截图报告 16/16 合成诊断和 126/126 既有回归通过，合成诊断位于内网 `.local/`，不属于正式回归；诊断未修改应用源文件，未提交或 push。这里仅转述截图，不声称本地重新运行或核验内网原始测试脚本。

目前未获得原始请求、Technical Details、Network/Console、运行 ID、真实代理配置及后端日志。不能认定所有历史均被删除，也不能认定 Chat 与 Report 一定由同一根因引发。静态混用和代理 idle timeout 是待内网证实的候选。磁盘 Git SHA 一致不代表实际进程已更新或浏览器加载了一致的资源。

## 3. 本地已确认的代码缺陷

以下位置以 c480a99 为参考，后续优先按符号定位而非固定行号。

| 编号 | 代码位置 | 已确认行为及影响 |
| --- | --- | --- |
| D1 | `dhub/static/chat.js:281-340`，submit handler | fetch、NDJSON 解析、Plan/Trace 渲染、持久化与最终渲染在同一 try/catch；TypeError/SyntaxError 一概显示 Connection failed。无法分辨网络、协议、UI 或存储失败。 |
| D2 | `chat.js:317-340`，`validTurns`、`loadSessions` | 收到有效回复且完成 collapse 等前置处理后才 push/save；首轮失败没有已保存会话，刷新或切换可丢失本轮问题和调查。失败时恢复输入，不代表任务已停止。 |
| D3 | `chat.js:67-80`，`saveSessions` | 任意 localStorage.setItem 异常均尝试删除最旧的其他会话；不区分 QuotaExceededError 和 SecurityError，也不提示未保存。可能使旧会话从内存列表消失；不等同于持久层数据一定被删除。 |
| D4 | `chat.js:244-250,323` | 成功仅保存 user/assistant/evidence；Plan、Trace 不持久化，历史无法完整回放。旧数据加载只接受有 user/assistant 字符串的轮次，不能直接承载 failed/pending。 |
| D5 | `dhub/analyzer.py:73-87`，`answer_chat` | 仅在 Main.reply 成功之后发送 chat.evidence；最终 LLM 失败时已登记证据可能无法送达。Chat 无独立后端持久化、没有可恢复终态。 |
| D6 | `dhub/app.py:141,192-219,224-240` | Chat（同步和流式）与 Report 共用 max_workers=1 的 executor。断线 future.cancel() 不能强行取消已运行线程；随后 Report 可能正常返回 202 但保持 queued、没有调查事件。队列等待不在 Agent 自开始运行的 RunBudget 中。 |
| D7 | `app.py:192-219,278-292`，两个 stream | Chat queue.get() 与 Report 等待数据库事件均无定时保活输出。静默期间可能触发代理空闲超时；X-Accel-Buffering:no 不等于已保活。 |
| D8 | `dhub/static/index.html`、`chat.html`、`app.js:154,274-281`、`chat.js:320`、`investigation.js` | HTML/JS/CSS 及模块导入没有统一版本化资源路径。缺失 fill-offline-example 节点时 addEventListener 抛错、submit 尚未绑定；旧 Plan view 缺少 collapse 时，Chat 已收到 completed 仍会在保存前抛错，Report 读取完成快照时也可能在渲染前失败。真实内网是否混用待验证。 |
| D9 | `app.py:40-60` ChatTurn/ChatRequest、`chat.js` history 构建 | API 限制 assistant 每轮最多 12000 字符、user 最多 8000，最多 12 轮；前端未做对应历史长度处理。长回复（尤其新版写作规则）可能使下一轮 POST 422；应保留原始展示内容而非截断历史页面。 |
| D10 | `app.py:224-231`、`config/settings.py:73-80` | 在线 Report 的阶段预留总和必须小于 run_timeout。例如总 60s 与默认英文 60s + 中文 40s 不兼容，返回 422、未创建 run。完整前端应显示校验错误，不能单凭 422 解释完全无响应。 |
| D11 | `app.js` followRun/renderSnapshot/renderRun | 一般异常每 2s 重试，包括确定性前端错误；reportSignature 在 createReportView 成功之前写入，渲染失败后可能错误跳过同一报告的重渲染；事件游标与渲染耦合，须核查重放去重及错误恢复。 |
| D12 | `app.py` Chat routes、`analyzer.py`、日志 | Chat 没有类似 run_id 的稳定关联 ID，难以串联请求、队列、Trace 和网关日志。主 Agent 的部分 phase.issue 还会被 Chat isStep 过滤，需核对关键失败是否可见。 |
| D13 | `agents/runtime.py:118-209`、`main.py:56-63` | Chat 使用 RunBudget.start(settings) 且 report_reserves(None) 为零，没有独立最终回复预留；调查可能耗尽预算。run_before_deadline 用 daemon Thread 包装阻塞操作，等待超时不代表底层调用已结束；不得将逻辑取消等同于物理资源释放。 |

### 3.1 可能的故障传播路径（假设）

Chat 开始调查 → 一段时间无事件或前端解析/渲染异常 → 浏览器显示失败 → 后端已运行线程没有被 future.cancel() 终止 → Report 返回 202 但排队，Trace 暂无事件。

另一条独立路径：旧 HTML 缺少新 JS 需要的节点 → 初始化提前抛错 → submit handler 未注册 → 点击报告按钮没有应用级 POST。新旧 investigation.js 混用也可能使 collapse 抛错，即使模型已成功返回。

区分这些路径比单纯增加 timeout、改 prompt 或提高 worker 数量重要。

## 4. 阶段 A — V1 稳定性修复（本轮必须交付）

### A1. 错误分类、诊断和前端解耦（D1/D8/D10/D11/D12）

- 明确区分请求传输/HTTP（含 422）、NDJSON 协议/提前 EOF、Agent/provider、前端渲染、存储五类。捕获范围按阶段拆分；不要用异常类名直接推断网络故障。
- 给 Chat 单轮稳定 request/turn ID；后端生成或验证客户端 ID，并贯穿队列、日志、事件、终态及 UI 技术详情；Report 沿用 run_id。日志包含阶段、错误码、安全摘要、时间、队列状态，不输出凭证、请求 headers、完整业务原文或不必要的堆栈到浏览器。
- 成功结果先更新独立状态并可靠保存，再进行可失败的 UI 渲染、折叠等操作。渲染失败不能把已完成的任务改为 Agent 失败，允许重渲染。
- Report 区分未提交、提交被拒绝、已创建但 queued、running、terminal、回放/渲染失败；422 显示具体参数约束。不要将 queued 显示成已经调查；重复点击避免意外重复创建任务。
- 仅瞬时可恢复的网络/服务故障进行有界退避重试；确定性协议/渲染错误显示明确诊断与手动重试入口，不无限每两秒重试。报告缓存签名只在成功渲染后提交；事件重放游标不跳过未成功处理的业务事件，已处理事件去重。
- 中英文界面文案同步，关键 main phase.issue 在 Chat 诊断区可见。

### A2. Chat 本地历史安全与即时保存（D2/D3/D4/D9）

- 发送前创建并保存 session/turn、用户原文、时间、状态（例如 submitting/queued/running/succeeded/partial/failed/interrupted/cancelled；只显示实际支持的状态），再发请求。接收的 Plan/Trace/Evidence 至少保留可安全持久化的有界诊断摘要；不能等待最终答案才保存。写入节流，终态立即尝试落盘，区分中断与后台已失败。
- 浏览器刷新时，没有后端可恢复能力的 in-flight turn 标记 interrupted/unknown，不能假装成功或声称后台已取消；保留原问题及已收到的数据。
- 兼容旧 session 格式和 legacy history；迁移成功写入后才删除旧 key；无损保留已保存内容和活动会话。失败轮次可见、可重试，不能作为已验证的 assistant 答复注入后续模型上下文。
- 不因任意存储异常删除旧会话。QuotaExceededError 与 SecurityError 分开处理；优先保留持久层原数据，明确显示仅内存保存/容量不足。达到上限时仅按明确、可解释的保留策略处理，不静默清理全部历史。避免将完整内部 tool 输出无界写入 localStorage；确认现有内网数据保留要求，若无法存储敏感 Trace，保存受限摘要并说明。
- 对 ChatRequest 的每轮及总长度/数量约束建立统一契约。提交前校验当前问题；历史上下文在独立副本中有界裁剪或省略过长轮次并保留完整展示记录，明确模型上下文不完整。不发送未完成轮次或无效 role 对。前后端长度计量一致（包括中文和 Unicode）；422 仍可诊断。保持现有 API 兼容。

### A3. 统一静态资源版本（D8）

- HTML 与所有 JS/CSS、ES module import（含 chat-render 子模块）使用同一构建版本或内容指纹；HTML 可重新验证，带指纹的资源可按部署策略缓存。不要只给入口 app.js 加 query 而漏掉依赖。部署切换保证已打开页面不会取到错误版本的依赖，或检测不一致并提示安全刷新。
- `/api/health` 或适当诊断入口公开不敏感的部署版本/asset build ID，便于与实际进程和浏览器一致性对照。
- 可选 DOM 节点不存在时安全跳过；核心节点/模块缺失时显示初始化错误而不是静默按钮失效。兼容旧组件时不要让 collapse 等辅助功能阻断保存或显示核心结果。
- 部署手册写清重启、版本核对及 Disable cache 刷新的诊断步骤。不要默认 Clear site data，避免历史丢失。

### A4. 保活、任务状态与排队可观测性（D6/D7/D12）

- Chat 与 Report 的 NDJSON stream 在无业务事件时定期发送合法 heartbeat（初始建议 10–15s，可配置；须低于已知代理 idle timeout）。客户端明确识别 heartbeat，不把它渲染成调查步骤，不污染 SQLite Trace，不占用 Report seq 或推动 replay cursor。
- 设置合适的代理/客户端防缓冲策略；验证长时间无模型事件时 heartbeat 实际到达客户端。保活不能替代任务总时限或 provider 超时。
- 明确 queued/running/finalizing（如真实阶段可识别）/terminal，记录排队耗时与执行耗时。排队超时/拒绝须有明确状态及清理，具体配置值根据内网负载确认，不允许无界排队。
- 保留当前串行执行模型；浏览器断线与后台终态分开。若本轮只实现 queued task 的取消，明确运行中任务仍可能占用 worker；为 cooperative cancellation 预留接口，不能仅调用 future.cancel() 后显示 cancelled。
- Report 继续使用已存在的 SQLite 任务及事件回放；断线后复用原 run_id，不创建重复任务。

### A5. 最终回复失败的证据保护（D5/D13）

- 即使最终回复失败，也尝试发送已成功登记、可安全输出的 Evidence 和相应调查摘要，再发送明确终态；保证正常回复不会重复发送冲突证据；处理连接断开无法送达的限制。
- 不得把未校验的模型文本或工具原文包装成已确认结论；无可用答案时明确说明失败、已有证据和缺口。完整 Partial Answer 与后端持久化放到阶段 B。保留 DHUB-001 的报告降级和证据校验。
- A 阶段若尚无后端 Chat 数据库，必须明确断线时只能保存客户端已收到的事件，不能保证未到达客户端的证据可恢复。

## 5. 阶段 B — Chat 后端可靠性升级（后续，安全边界先行）

DHub Chat 会进行长时、多轮企业调查，不应长期依赖 localStorage 作为唯一数据源。优先复用 Report 的 SQLite、事件序列、任务状态和重放基础能力，不强行复用报告 Schema。建议设计 session_id、turn_id、request_id、稳定 event seq、队列/执行时间、答复及证据、Plan/Trace、终态错误码和覆盖缺口。

- 创建任务时即持久化用户问题，执行与 stream 订阅解耦；持续保存受控事件；浏览器重连使用授权任务 ID 和 after_seq，去重、有序回放。刷新、关闭页面或断网不应自动丢失任务；重启恢复未完成任务须定义 interrupted/failed 规则。用户主动取消与浏览器断线不同。
- 访问隔离是上线前置条件：目前无账号隔离，不能新增全局可列出其他用户 Chat 的接口；先确认真实认证身份、授权、会话所有权及管理员权限，并验证跨会话访问拒绝。不能把随机 ID 当作授权。明确内部业务数据允许保存哪些字段、访问期限、容量上限、清理和日志脱敏策略；未满足则仅保留阶段 A 的受限浏览器方案或本地模拟，不发布共享历史功能。旧浏览器历史迁移须防重复和跨用户泄露。
- Chat 增加独立、可配置的 Final Answer Reserve（例如初始 30–60s，仅为建议，依据真实网关耗时调整）；校验总预算大于预留，离线和短预算测试适配。沿用 DHUB-001 的 monotonic deadline 和每轮动态剩余时间注入；收尾阶段禁止新增调查派单、工具调用和无界 repair，先基于已有发现完成回答。不得影响 Report 的英文/中文分阶段预算。
- 终态区分 succeeded、partial（有可用答案但覆盖受限，或明确 evidence-only 子状态）、failed（无可用结论）、cancelled；保留所有已校验证据及局限，无证据不编造答案。用结构化状态传达模型故障和用户可采取的下一步。
- Cooperative cancellation：Token 贯穿 Main/Investigator/Runtime/工具和 provider，关键边界检查；终态写入幂等、迟到结果隔离；取消请求与实际终止分开。Python 线程无法强制安全终止，底层不支持取消时靠 I/O 超时和资源上限，并记录尚在运行的外部调用；禁止无限创建超时后未结束的 daemon threads。
- 保留现有 `POST /api/chat` 与 `/api/chat/stream` 兼容契约或提供明确迁移方案；无需为 B 引入额外 Writer 或 Agent。

### 5.1 实施顺序与迁移方案

| 顺序 | 技术设计 | 完成依据 |
| --- | --- | --- |
| B1 身份与留存 | 由内网认证层提供经验证的稳定用户 subject。会话、单轮任务、快照、订阅、取消、迁移和清理共用所有权查询。身份头由受信认证代理注入并校验。管理员访问需明确授权和审计。先确认原问题、答复、证据定位、摘录、Plan 和 Trace 摘要的保存许可，再定义每用户容量、总容量、有效期、备份与清理周期 | T14 覆盖跨用户读取、列举、订阅、取消和删除拒绝，以及授权审计和到期删除 |
| B2 单一持久化 | 同一个 SQLite 增加 `chat_sessions(session_id, owner_subject, created_at, updated_at)`、`chat_turns(turn_id, session_id, request_id, state, timestamps, question, answer, evidence, gaps, error_code)` 和 `chat_events(turn_id, seq, at, type, payload)`。为会话与请求 ID 建唯一键。同 ID 同请求返回原任务，不同请求返回 409。创建事务保存问题与排队状态。按任务分配序号并写白名单事件。终态事务同时保存答复、证据、缺口和终态事件。沿用独立 Report 表 | T13 用临时库检查旧库迁移、并发回放、事务回滚和请求幂等 |
| B3 授权 API 与迁移 | 增加授权会话列表与创建、`POST /api/chat/sessions/{session_id}/turns`（202，返回 turn ID 和关联 ID）、`GET /api/chat/turns/{turn_id}` 与 `GET …/stream?after_seq=N`。旧 POST 作为兼容包装，保留 `reply` JSON 和终态 NDJSON。订阅读取已提交事件，断线后任务继续。重启时将旧 `queued/running/finalizing` 结为 `interrupted` 并保留检查点，用户可以另发。旧浏览器历史由当前认证用户选择导入，按来源会话与轮次 ID 幂等，核对所有权和提交结果后标记迁移完成。新页面以 SQLite 为唯一历史来源 | T13、T14 覆盖刷新、重连、重启、重复提交、重复导入及换账号访问。身份或留存待确认时继续用 A 的浏览器路径 |
| B4 收尾与取消 | 在现有 `RunBudget` 增加 Chat 独立收尾预留，建议以 45 秒作可测试起点，按真实网关耗时调整并校验总时限大于预留。调查关闭时冻结校验证据和缺口，以现有 Main 无工具收尾。可用答案但覆盖受限标 `partial`，仅有证据用独立 `evidence_only` 交付标记，无可用产物标 `failed`。授权取消先持久化 `cancel_requested`，Token 贯穿 Agent、工具和 provider，在逻辑停止后写 `cancelled`。底层 I/O 以原生超时限制。对不合作的适配器按实际存活调用限额，迟到事件独立隔离 | T15、T16 用可控时钟、阻塞适配器与并发终态事务验证收尾、取消、迟到隔离和资源上限。完整复跑 DHUB-001 |

先用合成资料在单进程中验证身份、持久化和回放，再接入收尾与取消。上线验收依赖身份、数据字段与留存策略确认。Worker 并发属于阶段 C。

## 6. 阶段 C — 调度与并发（暂缓）

统一 Chat/Report 的任务生命周期，评估独立队列/公平调度、并发上限、backpressure 和取消资源回收。先验证内网模型网关 quota/rate limit、CodeGraph adapter 线程安全、固定 Git/Confluence 快照、SQLite 写并发及隔离，再决定 worker 数；不默认改为 5 或 10，不绕过现有串行安全边界。为 V2 Domain Specialists 预留复用能力，但本问题修复不依赖 V2。

## 7. 内网复测所需最小证据

1. 保留原页面和浏览器存储，展开 Chat Technical Details，记录异常类型/安全摘要、关联 ID；不要先清除站点数据。
2. DevTools Network 查看 `POST /api/chat/stream` HTTP 状态及最后有效事件类型（chat.completed/chat.error/EOF 等）；Console 第一条错误、脚本路径和行号。只记录脱敏元数据。
3. Report 点击是否产生 `POST /api/runs`？没有请求先查 JS 初始化；422 查校验细节；202 查 run_id、GET 快照及 queued/running/terminal、events 是否存在。若有事件无 UI，定位渲染或解析。
4. 对照 Chat 断线时间、后端日志、Report queued 到 running 的时间，确认是否存在 worker 占用；核对实际模型/I/O 超时、run_timeout、阶段预留和代理 idle timeout。
5. 核对实际运行进程版本与 HTML/JS/模块加载版本；DevTools Disable cache 后刷新对比。若所有旧 Chat 不可见，核对 origin（协议、域名/IP、端口）、浏览器 profile、存储权限/配额。不分享完整 HAR、token、Authorization 或业务原文。

## 8. 验收矩阵

正式回归不得只存在被忽略的 .local 脚本。使用合成资料、临时 SQLite、模拟网关/可控时钟及桌面 Chrome；测试必须有断言，不仅检查 HTTP 200 或脚本未崩溃。

| ID | 复现场景 | 通过条件 | 阶段 |
| --- | --- | --- | --- |
| T01 | 真实 fetch 失败、HTTP 422/500、非法 JSON、提前 EOF、chat.error | 错误分类及关联 ID 正确，不混称连接失败；输入/记录可恢复 | A |
| T02 | 已收到 chat.completed 后故意使 collapse 或 markdown 渲染抛错 | 答复已保存，显示 UI 故障而非模型失败；重新打开可读 | A |
| T03 | 首轮调查后最终 LLM 失败 | 会话及问题保留，已收到的证据/摘要、错误和局限可见；不造成功答复 | A |
| T04 | QuotaExceededError / SecurityError / legacy 迁移失败 | 旧持久记录不被静默删除，用户获知未保存，刷新行为可解释 | A |
| T05 | 成功、失败、进行中会话刷新和切换 | 成功历史兼容，失败可见，未完成标明中断/未知；失败答复不进入 LLM 上下文 | A |
| T06 | 12000/12001 字符 assistant，8000/8001 字符 user，中文/Unicode 和多轮超总长度 | 边界一致、合法上下文可提交，原答复完整显示；非法请求明确提示 | A |
| T07 | 旧 HTML + 新 JS、旧 investigation.js + 新 Chat/Report、ES module 缓存混用 | 核心功能安全运行或明确提示资源版本不匹配；不出现无声无响应 | A |
| T08 | Chat 占用 worker 后启动 Report；Chat 连接断开 | Report 显示真实 queued，队列耗时可查；前一任务结束后开始，不重复创建；不假报取消 | A |
| T09 | Chat/Report 长时间无业务事件、代理模拟空闲断线 | 两者保活可见且不污染 Trace/cursor；Report 可从原 run_id 恢复 | A |
| T10 | Report 在线配置 60s 与默认预留冲突 | POST 422，用户看见约束，未产生幽灵 run；合法英文/中文配置正常 | A |
| T11 | Report 完成快照渲染失败、短暂断线重放 | 确定性错误不无限重试，恢复后报告可正确渲染，事件不丢失不重复 | A |
| T12 | 最终答复失败但已取得证据、主 Agent phase.issue | 证据和安全诊断在终态前可收到；连接已断时不声称客户端已收到 | A |
| T13 | Chat 后端持久化后刷新、关闭页面、断线、重启 | 在授权范围内可恢复已保存任务、Plan/Trace/Evidence 与终态；无重复轮次 | B |
| T14 | 不同用户尝试访问、列出或订阅彼此会话；历史迁移与清理 | 未授权访问被拒绝、留存策略可验证、迁移幂等 | B |
| T15 | 调查耗时接近 deadline、最终调用失败、证据不足 | 收尾预留受硬约束保护；partial/evidence-only/failed 区分，无伪造结论 | B |
| T16 | 排队取消、运行中取消、底层调用不能取消、迟到结果 | 实际状态正确，终态不被覆盖；外部调用受超时和资源限制 | B |
| T17 | 多 Chat/Report 并行、限流、数据源与数据库竞争 | 隔离、限流、公平性和资源回收通过后才允许扩大 worker | C |

A 实施后运行全套 `python -m unittest discover -s tests -v`（Windows 使用项目 .venv），按改动新增正式 Python/JS/浏览器回归，记录实际测试数量及耗时；执行依赖检查、Git diff 检查及桌面端中英文离线/模拟在线测试。核对 DHUB-001 的英文评估、中文失败回退、partial/evidence-only、证据引用与历史报告回放不回归。若内网已有 126 项测试而本地数量不同，以各 checkout 实际结果记录，不硬编码预期数量。

## 9. 处理记录及关闭条件

- 2026-12-08：依据用户三张内网诊断截图和本地 c480a99 源码审查建立任务；本次未执行测试、未修改应用代码。截图所述 16/16、126/126 属于内网记录，不能替代本地验证。
- 2026-12-08：在实际 checkout `c480a99` 核对 D1–D13 后实施 A。改动集中于 `dhub/app.py`、`analyzer.py`、`agents/`、`store/`、`config/`、`static/` 及正式测试和文档。当前实现沿用原 Main、调查计划、评估、多语言交付及报告降级路径。

### 9.1 缺陷核对与阶段 A 交付

| 缺陷 | 当前结果 | 验收 |
| --- | --- | --- |
| D1 | 复核旧 Chat 提交处理器将网络、解析和 UI 混在同一捕获范围。现在请求、流读取/解析、Agent 终态、渲染和保存分别诊断，显示关联 ID 和安全错误码 | T01、T02、T04 |
| D2 | 复核首轮在答复前没有持久记录。现在先保存问题及提交状态，调查中定期保存，终态立即尝试保存；刷新遗留进行中轮次显示结果未知 | T03、T05 |
| D3 | 复核旧保存循环会从内存移除旧会话。现在保留已有持久记录，区分配额与权限问题，仅内存的内容在当前标签页可读 | T04 |
| D4 | 复核旧历史只回放完整问答及证据。现在兼容旧格式并回放失败状态、最近计划、Trace 摘要和证据定位，保留用户原文与完整答复 | T02、T04、T05 |
| D5 | 复核原代码仅在 Main 成功返回后发证据。现在成功或失败终态前发出一次已登记证据，并保留计划缺口及 Main 诊断。断线后的恢复以客户端已接收且保存的帧为界 | T03、T12 |
| D6 | 复核断开的运行中 Chat 仍占共享 worker。共享处理保持串行，队列有容量、超时、拒绝和明确状态。断开只移除仍在排队的 Chat。Report 继续使用已有 ID，排队时长可查 | T08、T09 |
| D7 | 复核两条流原先在静默时等待业务数据。现在发送定时保活并带防缓冲响应头。Trace 和 replay cursor 只处理业务事件。真实代理待复测 | T09 |
| D8 | 复核缺少示例节点会中止旧页初始化。相对模块混用与过时 Plan 方法缺失通过模拟复现，内网混用仍待证实。现在各资源走同一指纹，核心资源缺失时提示刷新，可选节点或折叠方法缺失时可正常交付 | T02、T07 |
| D9 | 复核原前端直接提交最近 12 轮。现在按 Unicode 码点校验当轮问题，用独立副本选取合法的近期成功问答，并提示省略的模型上下文。历史保留完整内容 | T05、T06 |
| D10 | 复核预算冲突原本会在建单前返回 422。现在页面明确显示拒绝原因、实际预留秒数和总时限；合法中英文配置可以创建 | T10 |
| D11 | 复核原回放会循环重试任意错误，且提前写渲染签名。现在瞬时错误限次退避，渲染或确定性协议错误手动恢复，渲染成功才更新签名，事件处理成功才推进游标 | T07、T09、T11 |
| D12 | 复核原 Chat 缺关联 ID，关键 Main 阶段诊断被过滤。现在稳定 UUID 串联请求、队列、日志、流、终态与 UI，Main 阶段问题可在 Chat Trace 回放 | T01、T12 |
| D13 | 复核 Chat 无独立收尾预留，外部操作可在逻辑超时后继续。A 已分开队列与订阅生命周期，保护已登记证据及失败诊断。Chat 独立收尾、运行中协作取消及底层调用回收列入 B。Report 继续使用 DHUB-001 阶段预算 | T08、T12，T15–T16 属于 B |

### 9.2 自动化与桌面验收记录

Windows 项目虚拟环境的全量 `python -m unittest discover -s tests -v` 通过 66/66（74.985 秒），含 10 项新增可靠性用例。Node `node --test tests/js/chat-history.test.mjs` 通过 5/5。Chrome 158.0.8127.91 在 1440 × 900 视口运行 `python -m unittest discover -s tests/browser -v`，通过 15/15（59.264 秒）。浏览器使用真实回环应用 HTTP，模型用离线样例或模拟网关，数据库为临时 SQLite。依赖检查、改动 JavaScript 语法检查、Git diff 检查及 504 个本地 Markdown 链接和锚点检查通过。 [完整命令](../../tests/README.md#运行可靠性验收)

| 场景 | 本地结果 |
| --- | --- |
| T01–T04 | fetch 拒绝、HTTP 422/500、解析失败、提前 EOF 和 Agent 失败分别诊断。注入 Markdown 渲染异常后答复仍可重开。最终模型失败后还能查看证据与阶段原因。配额、权限和失败迁移保留原记录 |
| T05–T07 | 旧问答、失败和遗留进行中轮次均可回看，未完成轮次排除在模型上下文外。Unicode 与上下文上限通过。模拟旧 HTML、缺少核心模块、可选按钮或 Plan 方法，核对 CSS、模块、iframe 和供应商脚本的同一指纹 |
| T08–T10 | Chat 与 Report 串行等待、队列满拒绝、过期及排队断开均有明确状态；运行中 Chat 断开后 Report 仍保持排队。真实回环流在静默期多次收到保活，模拟客户端空闲切断后续读同一报告。60 秒在线配置停在 422，中文显示实际 100 秒预留 |
| T11–T12 | 注入报告及计划渲染故障后从原报告和游标恢复，Trace 无重复。确定性协议故障手动恢复，瞬时故障最多自动重试三次。最终答复失败前收到已登记证据与 Main 阶段诊断 |
| DHUB-001 与历史回放 | 桌面核对离线和模拟网关中英文、正式评估有调查缺口、中文失败回退、仅取证和证据跳转。Python 回归覆盖旧 V0/V1、时间预算、报告降级、动态 Checklist 和原写作 Prompt 加载 |

### 9.3 仍需内网确认

1. 用原故障的 Chat 请求 ID、最后一个帧、代理和模型日志以及首个浏览器错误定位真实原因。报告无响应依次核对 POST、422、202 后 queued、Trace 和终态的展示。
2. 核对目标部署进程、Git SHA、`asset_build`、代理路由与浏览器资源版本，从原标签页验证保留站点数据的刷新。
3. 通过真实代理验证两条流的保活逐条到达，核对代理空闲和总连接时限、网关限流和 I/O 停止行为。以真实负载确认 8 个等待位、120 秒排队上限及 12 秒保活。
4. 核实 SQLite 与 WAL 的写权限、可用容量和重启恢复，以及原浏览器的 origin、profile、存储权限和配额。确认内网对问题、答复及受限摘要的留存许可。
5. 使用真实 Confluence、固定 Git 与 CodeGraph、真实网关和原始业务问题复测双语评估、降级、证据和 BA/Dev/QA 核查，记录阶段耗时与配置。

关闭条件为原真实故障路径已定位或有足够证据排除，且 A 在目标部署、真实代理和 provider 上完成验收。B 的可恢复 Chat 与 C 的并发评估继续沿用本事项跟踪。

## 10. 2026-12-08 17:09 内网新增复现：排队超时与页面切换

- 子事项：DHUB-004 阶段 B/C（关联 D6、D13、T05、T08、T13、T16、T17）。
- 状态：Deferred（用户要求先记录，暂不修复）；建议 P0 评估，若确认阻断正常交付则按本事项优先级规则升级。保留阶段 A 的既有本地验收记录，不将其视为 B/C 已通过。
- 本地源码核对基线：`9e3a917`（DHUB-005 已提交）；截图对应内网实际部署 SHA、配置及日志尚未核实。

### 10.1 复现与实际表现

| 场景 | 操作 | 截图/用户观察 |
| --- | --- | --- |
| S1 同一标签页切换 | 提交 Chat 问题（BOE 是什么、DHub 整体流程、修改 business rule 的影响），切换到影响分析页，再回到 Chat | 原轮次显示“聊天已中断，后台结果未知。”及“重新使用这个问题”；重提同一问题后显示“正在队列中等待执行…” |
| S2 两个页面并行 | 两个浏览器页面分别启动 Impact Analysis（跨渠道客户级频控）及 Chat，任务存在时间重叠 | Report 显示“失败”“任务排队超时，尚未开始执行。”，排队耗时 120.06 s，0 次工具调用、无调查步骤、无报告；历史还有一条运行中的报告 |

用户没有要求取消任务；切换页面及并行使用属于正常操作。截图不能证明 Chat 重提最终也超时，也不能确认 Report 超时前具体哪个任务占有 worker，或认定历史中的运行任务是幽灵任务。两张截图中的运行时序仅为观察，不以其替代服务端日志。

### 10.2 当前代码核实与原因边界

| 位置（按符号定位） | 已确认行为 |
| --- | --- |
| `dhub/agents/dispatch.py` — `SerialTaskQueue.__init__ / _run / _retire` | 共享 asyncio.Lock 与 ThreadPoolExecutor(max_workers=1)，任务串行；等待锁有单独 deadline，超过后执行 expire，不进入 executor；正常执行路径 finally 释放锁，退休回调归还接受容量 |
| `dhub/app.py` — 应用初始化、submit_chat、create_run | Chat 和 Report 共用 state.queue；Report 超时落库 failed/QUEUE_TIMEOUT；Chat 超时发 queue 类 chat.error（503/QUEUE_TIMEOUT） |
| `dhub/config/settings.yaml`、`settings.py` | queue_wait_seconds 默认 120，可由 DHUB_QUEUE_WAIT_SECONDS 覆盖；实际内网生效值需核对 |
| `dhub/app.py` — stream_chat/events finally | 订阅断开时仅尝试 cancel_queued；已进入运行的 Chat 不因此停止，断开后 publish 不再向该订阅投递；后端没有可重新订阅的 Chat 事件存储 |
| `dhub/static/chat-history.js` — ChatHistory constructor | 新页面加载历史时，将没有当前订阅的 live turn 标记 interrupted/OUTCOME_UNKNOWN；另一页面或后台仍可能正在执行。并非已证实的 Agent 失败 |

高可信解释：当第一个任务长于第二个任务的 120 秒等待窗口，后者会按现有设计排队超时，尚未开始 Agent 调查。Chat 返回页面时标记未知符合 A 阶段的已知限制；原任务若已运行，重提可能进一步占用队列，且无法恢复原终态。是否真实发生断线、资源泄漏、底层超时调用继续存活或异常占用锁，须凭日志/复现确定；不能仅凭截图断言死锁或 Token/模型错误。Queue Timeout 与 DHUB-005 的单次模型输出截断不同。

### 10.3 后续拟修复范围（待用户批准，不在本次实施）

- 阶段 B：执行与订阅生命周期解耦，按已有身份/所有权和留存前置条件设计 Chat 后端持久化及 request/turn ID 状态查询、事件游标重连、终态回放。断线仅是订阅状态，用户主动取消才进入明确取消流程；重连不应创建新任务；重试需区分原任务状态与新任务。
- 阶段 C：评估 Chat/Report 独立执行容量或共享公平调度，确保长分析不饿死交互 Chat；评估两个分析任务的并行或可解释的有界排队。先确认网关 quota、provider/CodeGraph 线程安全、独立 Run State 与 Context、固定快照、SQLite 写并发、数据隔离与资源回收。保留全局 LLM 请求限流及 backpressure；不在持有父任务槽位时阻塞等待同池子任务而造成死锁。
- 区分 Queue Time Budget、Execution Time Budget、Report Generation Reserve；排队不侵占调查/收尾预算。排队限制可配置且应结合真实任务耗时；不把 120 改成 600 秒或盲目增加 worker 当成完整修复，不在此记录锁定并发值。
- 观察队列深度、任务类型、等待/执行耗时、占用任务 ID（仅授权诊断可见）、提交/开始/取消/超时/终态及实际资源释放；排队过期不得迟到执行。并发下保持 Agent 实现与工具复用，但上下文、Findings/Evidence、时间预算及终态按 run 隔离。

### 10.4 后续验收补充

| ID | 测试 | 通过条件 |
| --- | --- | --- |
| T18 | Chat 正在排队或运行时切到分析页再返回；刷新/断网重连 | 原 turn 状态、已持久化事件与终态在授权范围内恢复；不重复提交，不把断线当取消 |
| T19 | 双标签页分别启动 Chat 和长 Report，双向交换启动顺序 | 在批准的容量和网关约束内两者可交互执行；若受限则真实展示队列及等待原因，不因正常并发使用造成无解释的失败 |
| T20 | 两个长 Report 并发及多 Chat 压力，包含队列满/超时 | 按明确的容量及公平调度契约执行或有界等待；过期任务从未进入 Agent；不串上下文、不重复执行 |
| T21 | 任务异常、主动取消、断线、底层调用迟到及后续任务 | 区分逻辑终态与实际资源释放，无槽位泄漏、重复终态或无限存活调用；后续任务按可用容量进入 |
| T22 | 人工控制排队时长与执行预算，原 DHUB-001/005 回归 | 排队不减少执行/报告预留；英文评估、中文降级、Partial、Findings/Evidence 与 Trace 无回归 |

复测优先采集脱敏的 Chat request_id/Report run_id、Technical Details、Network 最后有效事件、实际部署 SHA/asset_build、生效队列配置、后端 queued/running/expired/disconnected 日志及前序任务终态/实际耗时；对照代理和网关超时。不得记录凭证或内部原文。

### 10.5 处理记录

2026-12-08：依据用户两张截图及复现说明，与本地 9e3a917 的调度和历史逻辑对照；只更新 Markdown 台账和总体状态。本轮未运行新增复现测试、未修改代码或配置、未验证内网根因。待用户决定实施时再开展 B/C 设计和回归，不改变 DHUB-005 提交。
