# DHUB-001 — V1 Time Budget 与报告生成降级修复

- 状态：Local verified（P0、P1 已本地验证，待内网复测）
- 优先级：P0；附带 P1 改善项
- 记录日期：2026-12-07；发生日期：2026-12-04
- 适用：V1 Main + Domain Investigator + Code Investigator；共享 Runtime 的 Chat 兼容
- 来源：用户提供的内网运行截图与 12-07 OpenCode 只读排查截图、本地代码检查；未直接读取内网原始日志、数据库或部署 commit。
- 关联：[V1 Checklist](../specs/v1/dynamic-checklist.md)、[语言规则](../specs/v1/language.md)、[当前状态](../current-status.md)、[验收](../validation/v1-acceptance.md)

## 1. 给 Codex 的任务

在现有 V1 基础上修复调查耗尽全局时限、没有机会生成正式评估和中文报告的问题。实现动态 Time Budget 注入、程序级阶段 deadline、可恢复的调查收尾、错误诊断及状态区分。不要重做业务架构、报告模板、Confluence/Git/CodeGraph 接入或 provider，不引入 V2 七专家并行调度。保留用户已有改动。

先读根 AGENTS.md、[源码导读](../../dhub/README.md)、[Agent](../../dhub/agents/README.md)、[配置](../../dhub/config/README.md)、[报告](../../dhub/reports/README.md)、[测试](../../tests/README.md)；以当前 checkout 为准，若已有修复则核对测试，不重复实现。

V1 现有规则：评估整个 Decision Hub 系统生态；21 条默认英文 Question 是调查指南而非固定输出；七个 Domain 的 BA/Dev/QA 各可零至多条动态核查。调查用英文，Main 生成英文 Canonical Assessment，程序校验后按语言生成说明。中文本地化不重新调查、不改变评估结构、结论状态或证据。

## 2. 真实测试复盘

需求：Cross-channel Customer Frequency Limit。截图可见核心要求为可配置客户级跨渠道频控：任意滚动 7 天最多 3 次 outbound marketing communication，SMS、Email、Push Notification 共同计数。截图未显示完整需求，复测使用项目已有跨渠道在线示例或内网原始请求，不自行补造其他例外。

Run ID：`9a173e6d1b1643868b7d9c275a657736`，总耗时 300.671s，状态 partial，调查计划 v6 显示完成 0/2。

| 阶段 | 耗时 |
| --- | ---: |
| 资料快照准备至 Main 启动 | 约 13.5s |
| 第一轮业务调查 | 68.2s |
| 第一轮代码调查 | 93.2s |
| 业务补查 | 75.9s |
| 再次代码补查 | 约 3.1s 后超时 |
| 其余规划、派单、阶段切换等 | 约 46.8s（差额，非独立测量） |
| 总计 | 300.671s |

- 24 次资料工具调用合计约 11.7s，未达到 50 次全局资料调用上限；资料快照、仓库、CodeGraph 当时均为 available。主要耗时在多轮模型往返与串行调查，现有 Trace 无法精确分解模型推理、网络和网关排队。
- 第 296.9s 仍启动 Code follow-up，仅剩约 3.1s。最后一次派单要求 “use remaining ~12 source calls”，反映模型只关注工具次数、缺乏实时剩余时间（该数字是模型原话，不代表精确全局计数）。
- E4、E15 读取同页同版本完全相同的正文窗口且仍截断；未补足缺失部分，浪费一次往返。
- 一次 read_file(max_chars=23000) 超过当时 10000 上限，随后改为 10000 成功；是额外开销而非主因。当前本地已有动态 code_read_max_chars 配置及工具 Schema，回归核对即可。
- 保存 15 条证据（10 条文档、5 条代码），正式影响项 0、回归场景 0、current_support=unknown。英文报告回退为 _fallback()，中文本地化在总时限耗尽后才开始，也失败。UI 显示 “This run gathered partial evidence. See the sources and trace for details.” 及“中文报告生成失败。此处显示已校验的英文评估结果。”
- 这次 partial 只表示证据保存，不是完整或可用的正式影响评估。OpenCode 未发现证据证明此次由 JSON 格式或认证错误导致；不能把这些潜在问题当成本次根因。

## 3. 代码定位

| 文件 / 符号 | 问题 |
| --- | --- |
| dhub/config/settings.py：MAX_RUN_TIMEOUT、Settings.from_env() | 默认且硬上限 300s；run_timeout=min(run_timeout, MAX_RUN_TIMEOUT) 静默截断 |
| dhub/analyzer.py：_start_runtime() | 自资料准备起计时，全流程共用 deadline |
| dhub/agents/runtime.py：remaining()、has_tool_budget()、chat()、run_before_deadline()、Investigator 循环 | 缺乏阶段 deadline，模型调用前未持续注入实际时间及工具剩余预算 |
| dhub/agents/main.py：_run_online()、can_delegate()、can_plan()、ask_main()、delegate() | 只要剩余时间大于零且工具预算可用就可能继续派单，调查与报告输出混在一起 |
| dhub/agents/main.py：_assess_online()、analyze()、_fallback()、_translate_explanations() | 超时直接回退，中文使用已耗尽的 deadline；中文异常被通用提示掩盖 |
| dhub/reports/localization.py | 完整字段路径、中文及受保护字面值校验严格，单字段失败可能全量回退 |
| dhub/store/、dhub/app.py、dhub/static/ | partial 未区分正式评估成功和仅保留证据 |

结论：必须同时实现软约束（每轮模型感知时间）与硬约束（Runtime 强制阶段时间）；只增加总超时或修改 prompt 不够。

## 4. P0 必须修复

### 4.1 配置化时间预算

PoC 建议测试初始值（并非实测最优，全部可配置）：

| 配置 | 建议值 |
| --- | ---: |
| DHUB_RUN_TIMEOUT / run_timeout | 600s |
| DHUB_REPORT_RESERVED_SECONDS / report_reserved_seconds | 60s |
| DHUB_LOCALIZATION_RESERVED_SECONDS / localization_reserved_seconds | 40s |
| LLM_TIMEOUT（沿用 DHUB_LLM_* / LLM_* 优先级） | 60s |

中文请求：资料准备、标准化、规划与调查共 500s；英文报告及校验最迟第 560s 完成，中文及最终收尾最迟第 600s。英文请求不扣中文预留，调查窗口 540s。若真实报告经常超过 40/60s，可调大相应预留或总时限；预留不是模型一定成功的保证。

- 移除 300s 静默截断，保留合理安全上限（例如当前校验允许的 3600s）。非法值报错，不静默改写。
- 更新 YAML、环境变量示例、配置读取与 README；沿用现有优先级，校验有限正数及适用阶段预留总和小于总时限。短时限测试显式配置短预留；Chat/离线短时限测试不应被无关报告预算阻断。
- 使用 monotonic clock；全局自准备资料起计时，任何阶段切换不重置总时限。预留包含报告校验、持久化与终态所需少量收尾余量。
- 提前调查完就立即生成英文报告；英文提前完立即本地化，不空等。

### 4.2 Soft Constraint：每次 LLM 请求前刷新 Runtime Budget

统一在 AgentRuntime 注入，覆盖 Main、Domain、Code、补查、重试、Schema repair、Plan review、报告、本地化，以及未来复用 Runtime 的 Specialist。不要每个工具自行算时间，也不要只在首轮 prompt 写固定预算。一次模型调用自身可能消耗几十秒，必须在下一次调用前重新算。

示例（实际数字实时计算，非默认值）：

```text
[Runtime Budget — authoritative, refreshed for this model call]
Phase: investigation
Remaining total time: 110s
Remaining phase time: 20s
Reserved English report time: 60s
Reserved Chinese localization time: 30s
Remaining global source tool calls: 18
Remaining investigator source tool calls: 3
Remaining delegations / plan updates: <actual values, when applicable>
Prioritize unresolved high-impact questions.
Avoid duplicate reads; retrieve missing ranges only.
Finish with collected findings when the phase budget is low.
```

只在当前发送的消息副本刷新预算块，不在历史 transcript 累积过期信息；兼容现有 provider 和 tool message 顺序。角色不适用字段省略，不虚构计数。更新 main-plan.md、domain.md、code.md 等相关指令：优先跨组件及高影响问题；临近截止不扩大范围、减少重复补查，先提交 findings 和 gaps。未查证不编造，工具预算充足不代表时间充足。

### 4.3 Hard Constraint：阶段 deadline 向下传递

```python
global_deadline = started_at + run_timeout
english_deadline = global_deadline - localization_reserve_if_zh
investigation_deadline = english_deadline - report_reserve
effective_timeout = min(llm_timeout, remaining_phase, remaining_total)
```

阶段名称由 Codex 按现有实现确定。准备、标准化、调查共享 investigation_deadline；英文报告和校验不能侵占中文窗口。

- Main 的 can_delegate、can_plan、ask_main、delegate、同一批多个 tool calls 逐个执行前，以及 Investigator 内部每轮 LLM、source tools、重试、资料准备、网络/Git/CodeGraph 调用均需检查适用 deadline。非 LLM 工具使用对应 timeout 上限。剩余时间不大于零不调用。
- Investigator 继承调查截止时间，不能获得新的全局时限。临近截止可设 10–15s 软收尾阈值（按实际可用预算约束），停止新派单/宽泛补查，尝试返回已有 findings；不能替代硬 deadline。
- 调查阶段耗尽应是可恢复的 phase-budget exhaustion，不等同于 global TIME_LIMIT 或不可恢复网关故障。未完成任务标 blocked/skipped（按现有契约），保留实际状态、任务证据关系及缺口原因。
- 检查 run_before_deadline 的线程及网络取消行为。Python timeout 不保证底层线程停止；迟到工具/调查结果不能污染后续 report 的 evidence、plan、限额、Trace。优先传递原生超时/取消信号；必要时通过阶段 token/状态检查隔离迟到结果、冻结证据快照。不得阻塞等待不合作子任务侵占报告预留。无法保证底层硬实时终止时如实记录限制。

### 4.4 必须能从调查切换至正式报告

- 保留 Main 自主提前返回有效 Report 的能力；已完成合法报告不需要重复调用 Writer。
- 若到调查边界仍未生成有效 Report，终止调查循环并进入无资料工具、无派单、无计划更新的 finalization/report 阶段；把已有 requirement、plan、domain/code findings、evidence、limitations/gaps 交给 Main 生成正式 Report JSON。不能因为阶段超时异常直接丢弃状态并调用 _fallback()。必要时重构 _run_online() 状态输出或保留最近有效 checkpoint。
- 保留 Report Schema、ground_report()、动态 Checklist 和证据校验。未查范围标 Not checked/覆盖缺口，有具体影响线索但尚未证实可标 Potential；不能将缺证视为 No impact 或机械生成固定 21 项。不得伪造引用。
- 英文 Schema repair 仅使用英文阶段预算；仍无合法评估才降级 evidence-only，保留已登记可用证据和原因。合法报告可能有 0 条影响项，不可用数量判定失败。
- 中文仅翻译 canonical 的允许说明字段，不重新调查，不改变结构、ID、状态或证据；无本地化剩余时间不调用模型，记录原因。英文有效、中文失败则显示英文；英文已经 evidence-only 时 UI 应明确“未完成正式评估”，不得称为已完成的英文评估。固定兜底文案可用现有字典，无需再调用模型。
- 调查缺口不自动等于报告失败；各阶段独立记录原因。

### 4.5 Chat 与离线 Demo 兼容

Chat 共用 Runtime 和动态预算，但不扣正式报告及本地化预留。简单问题可直接答复，复杂问题继续按需调查；可用小的可配置 Chat 收尾窗口或阶段阈值保证自然语言答复。不要让 Chat 输出 Report Schema，不创建独立调查架构。离线固定 Demo、语言切换、证据链与历史回放不得退化。

### 4.6 记录真实错误原因

中文 except (LLMError, ValueError) 捕获具体异常，记录阶段、异常类型/错误码、安全简短原因、剩余预算。localization.py 说明失败字段路径或有限的缺失/多余路径；区分 JSON/Schema、非中文、受保护字面值修改、非法 tool calls、单次 timeout、phase/global timeout、网关错误、token 截断（有 provider 元数据时）。英文报告失败/repair 也要可定位。UI 显示简明原因，Trace/后端日志提供脱敏诊断。禁止记录凭证、完整 prompt、内部原文、模型私有推理；保留现有回放与脱敏。

## 5. P1 建议本轮实现

### 5.1 LLM 可观测性

复用 runtime.chat() 已有日志、usage 汇总与事件流，补逐次调用元数据：run/span/task、agent、phase、序号、elapsed_ms、调用前后预算、实际 timeout、状态及错误码、token usage、工具调用数。覆盖标准化、Main、Investigator、Schema repair、本地化。usage 不可用时明确标记，不虚构；round-trip 不能称为纯模型推理时间。Trace 可回放，UI 默认不必铺开所有细节。

### 5.2 区分调查与报告状态

保持顶层 API succeeded / partial / failed 兼容，建议增加独立字段（实际命名按当前契约选择）：

```json
{
  "investigation_status": "partial",
  "report_status": "completed",
  "localization_status": "complete"
}
```

investigation_status 至少 complete/partial/not_started；report_status 至少 completed/evidence_only/failed；localization_status 沿用 complete/failed，英文可标 not_applicable 或结合 locale 区分。正式报告有效但调查/中文有缺口则 partial；只收集到证据则 report_status=evidence_only，顶层可沿用既有 partial/failed 分类；无可用结果 failed。不要直接新增破坏旧客户端/SQLite 的顶层枚举。历史缺字段时兼容回放，不能默认推定旧评估成功。

### 5.3 避免重复读取

- 同次 run 识别成功的完全相同读请求：来源身份、页版本/仓库 SHA、section、行区间/窗口、max_chars 等有效参数。可复用结果/证据或明确已读提示，不虚增覆盖/证据；Trace 标 cache hit/duplicate skipped。
- 截断时提示查未覆盖区间或更窄章节；不同窗口/版本正常读取，失败不永久缓存为成功。
- 不破坏跨任务证据复用与 Plan–Task–Evidence 关联；如现有结构仅有单 task，使用兼容引用或先实现重复提示，完整去重明确列待办。
- 回归核对 read_file 的 max_chars 来自动态配置且 Schema/校验一致，不扩大默认上限掩盖问题。其他涉及动态参数的工具同理。

## 6. 本轮不做

不引入七专家、并行 Investigator、动态 P95 预算预测、跨 run 缓存、复杂异步队列、模型路由、逐字段复杂中文重试。局部翻译重试/英文回退可后续增强；本轮优先完整校验、保留 canonical 及透明诊断。不能通过缩减领域或放宽证据/语言规则换速度。

## 7. 实施与验收

建议顺序：配置/预算对象及测试 → Runtime 注入和 gate → Main 调查到报告阶段切换与证据保留 → Investigator 继承时限与迟到防护 → 诊断及状态 → 去重 → 文档与回归。具体类名由 Codex 依现有代码选择，避免无关重构。

| 编号 | 测试场景 | 验收 |
| --- | --- | --- |
| A01 | 配置 600/900s，非法负数/过大/预留冲突 | 不截断 300；非法值明确报错，配置优先级正确 |
| A02 | 中英文分析 | 中文预留两个阶段；英文无中文预留；准备和标准化计入调查 |
| A03 | 模型多轮调用 + fake clock | 三个 Agent 每轮获得真实递减时间与计数，历史不堆积旧预算 |
| A04 | 调查临近截止仍有工具预算、多派单 | 不越界启动新任务/工具/计划，直接收尾 |
| A05 | Investigator 越过调查截止、结果迟到 | 继承 deadline，已登记证据保留，迟到结果不污染报告 |
| A06 | 调查耗尽但已获得证据 | 强制进入无工具英文 finalization，不直接 fallback；有效报告含证据与缺口 |
| A07 | 提前完成调查或已返回合法 Report | 立即进入后续阶段，不空等或重复生成 |
| A08 | 英文 Schema 首次失败 | 英文预算内 repair，不能借用中文时间；最终失败明确 evidence_only/failed |
| A09 | 英文有效、中文 timeout/缺路径/数字变化/JSON 非法 | canonical 完整保留，原因可查，结构引用不变；无预算不调用 |
| A10 | 合法零影响项报告 vs evidence-only | UI/状态准确区分，不把未调查当无影响 |
| A11 | 重复窗口与不同区间补查 | 重复处理可见、不虚增覆盖，跨任务关系不丢失 |
| A12 | Chat 简单/复杂、离线 Demo、历史 V0/V1 | 正常收尾与回放，语言/证据/计划不退化 |
| A13 | 各阶段 LLM 成功/失败/超时 | Trace 可关联耗时、预算及 usage（如有），无敏感数据泄露 |
| A14 | 资料准备慢或全局时限耗尽 | 无预算不调用；终态一致，迟到结果无污染 |

用 fake clock、模拟网关或短可控预算测试，不真实等待 600s；未经授权不调用内网网关。运行：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m pip check
```

现有文档记录 46 项通过，新增用例后数量会变。按 tests/README.md 补测试；更新配置示例、相关模块 README、API/Trace 契约、V1 验收、current-status.md，区分本地实现/本地验证/内网待验证。若修改 UI，检查桌面端中英文、正式 partial/evidence-only、历史记录及证据跳转。

内网复测使用同一 Cross-channel Customer Frequency Limit 请求及相同资料快照/仓库 SHA/索引（可行时），分别测试英文和中文。记录 commit、provider/model、实际配置、阶段耗时、调用次数、状态。确认生效 600s 及预留、调查截止后没有新派单、可正常进入报告；再做故意缩短预算的测试。比较原 300.671s 记录，不把延长总时限后成功等同于效率提升。BA/Dev/QA 核查实际领域、证据、缺口、回归覆盖，不能仅以报告成功判定业务验收。

## 8. 处理记录与关闭条件

- 2026-12-07：记录内网故障及修复方案，状态 Open；未改业务代码、未重跑测试。
- 2026-12-07：在 `0b932eb` 基线上实施并验证 P0、P1。默认总时限 600 秒，英文报告预留 60 秒，中文再预留 40 秒，单次模型时限 60 秒。临近截止的收尾阈值为调查窗口的 10%，最多 12 秒。
- Main 保留提前交付的有效评估。调查耗尽时闭合开放任务，用现有发现与证据无工具生成英文评估。阶段状态、失败摘要和单次模型往返可回放。相同原文窗口复用证据 ID，后续任务保留各自关联。
- Python 无法强制停止不合作的外部调用。Runtime 到期停止等待，隔离迟到结果。Git、绑定版 CodeGraph 和 HTTP 传递相应超时。报告校验和终态写入使用预留中的本地收尾余量，实际耗时仍取决于运行环境。

| 验收 | 本地结果 |
| --- | --- |
| A01、A02 | 600/900 秒及上限、非法值、适用预留冲突、配置优先级通过。可控时钟核对中英文窗口与准备、标准化计时 |
| A03、A04 | Main、Domain、Code 的预算按轮刷新。多工具批次在阈值后停止后续派单和计划更新，历史消息未累积预算块 |
| A05、A06、A07 | 模拟阻塞调用和迟到资料返回，正式报告仍引用先前证据和缺口。提前生成有效评估时直接进入后续阶段 |
| A08、A09、A10 | 英文修复限于英文阶段。中文超时、路径、语言、受保护值、非法工具调用、无合法 JSON 或 Token 截断均保留英文评估。有效零影响项与仅保留证据的交付可区分 |
| A11 | 重复 Markdown 和源码窗口复用证据，后续区间正常取证。多任务链接保留，`read_file` 的动态上限与 Schema 及校验一致 |
| A12、A13、A14 | 简单与复杂 Chat、离线双语 Demo、旧报告及流回放通过。SQLite 记录脱敏的逐次时间、预算、用量及终态。模拟准备到期和全局耗尽，未发布迟到快照 |

- Windows PowerShell 项目虚拟环境运行 `python -m unittest discover -s tests -v`，56/56 通过。`python -m pip check`、修改的 JavaScript 文件语法检查与 `git diff --check` 通过。461 个本地 Markdown 链接及锚点通过检查。
- Chrome 1440 × 900 用合成资料、模拟网关和 SQLite 样本核对英文成功报告、调查到期后的正式 partial、中文回退、evidence-only 及中文离线 Demo。通过证据到 Trace 跳转、刷新、切换语言和 V0/V1 历史回放，未发现页面脚本错误或横向溢出。
- 本地自动化通过可标 Local verified；内网复测通过后才标 Closed。未完成内网验证不得宣称已修复所有真实案例。
