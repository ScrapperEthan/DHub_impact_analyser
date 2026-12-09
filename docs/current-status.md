# DHub Process Impact Analyser — Current Status

- 更新日期：2026-12-09
- 当前阶段：DHUB-005 A1–A8 完成本地实施与全量回归，A9 待内网复测。DHUB-006 中文报告已逐字段合并并通过本地回归，待内网复测。DHUB-004 阶段 A 的原故障路径及代理联调仍待内网复测。DHUB-007 报告下载（HTML / JSON）本地验证通过，待内网确认下载策略和分享规则。 [DHUB-005](ledger/2026-12-08-output-token-limit-evidence-handoff.md) · [DHUB-006](ledger/2026-12-08-chinese-localization-literals.md) · [DHUB-004](ledger/2026-12-08-chat-report-failure-diagnostics.md) · [DHUB-007](ledger/2026-12-09-report-export-poc.md)
- 本地验证基线：Agents 与 Web 接口拆分（`eae209d` 拆 Runtime，`8a20ea2` 拆 Main，`8d9e675` 拆 `app.py`，`446f3b4` 按主题拆分 `tests/test_poc.py`）。2026-12-09 每步拆分后跑全量 Python、JS 和桌面 Chrome。代码拆分还与拆分前的代码比对运行输出，测试拆分核对测试名单。DHUB-007 的验收基线为 `047e772`。DHUB-005、DHUB-006 的专项复验基线为 `9e3a917` 加 DHUB-006 改动。 [DHUB-007 验收](ledger/2026-12-09-report-export-poc.md#2026-12-09-本地实施) · [DHUB-005 验收](ledger/2026-12-08-output-token-limit-evidence-handoff.md#6-验收实施者回填实际结果) · [DHUB-006 验证](ledger/2026-12-08-chinese-localization-literals.md#验证结果)
- V0 内网交接文档基线：`b21bf19`，包含 V0 验收范围、桌面端约定和内网交接说明。

本文是项目动态进度的统一入口。区分本地已实现、自动化测试通过、内网已验证和待确认。需求范围、接口契约和未来路线图分别见 [PoC Requirements](specs/v0/poc-requirements.md)、[Expected Tools](contracts/expected-tools.md) 和 [Roadmap](README.md#版本路线图)。

## 1. 当前实现（本地代码）

| 能力 | 状态与说明 |
| --- | --- |
| Main Agent / Adaptive Planning | 已实现。在线 Chat 与 Analyser 共用 LangGraph 调查循环和运行时；支持直接答复、隐式调查、显式计划及 Replan |
| Agents 代码结构 | 2026-12-09 按职责拆分，行为不变。`runtime.py` 从 875 行降到 624 行，时限、模型输入输出和工具 Trace 摘要分别移到 `budget.py`、`model_io.py`、`tool_output.py`。`main.py` 从 639 行降到 166 行，在线循环、英文评估和离线 Demo 分别移到 `main_loop.py`、`assessment.py`、`offline.py`，计划发布并入 `planning.py`。测试的可控时钟改为 patch `dhub.agents.budget.monotonic`。 [Agent 模块](../dhub/agents/README.md) |
| Web 接口结构 | 2026-12-09 按功能拆分，行为不变。`app.py` 从 497 行降到 72 行，只建立服务并挂载路由。接口移到 `dhub/api/`，页面、Chat、Runs 各一个模块，共用类型化依赖、诊断错误和 NDJSON 流。接口日志的 logger 从 `dhub.app` 改为 `dhub.api.*`。 [API 模块](../dhub/api/README.md) |
| Domain Knowledge Investigator | 已实现。版本化 Markdown、目录及章节关键词检索、原文读取和证据定位；4 个资料工具 |
| Code Investigator | 已实现。固定 Git 提交、搜索、文件读取与 CodeGraph 适配契约；6 个资料工具 |
| Plan、Findings 与 Evidence | 同次运行保存计划、稳定 ID 的结构化 Findings 和原始证据窗口。Main、Domain 与 Code 默认交换相关发现和证据定位，按需读取原文。 [共享工具](contracts/expected-tools.md#13-共享-findings-与-evidence) |
| CodeGraph | 本地适配器契约、索引身份与 SHA 校验、分页和 Git fallback 已实现；演示使用合成图 |
| 业务背景 | 共享 Decision Process Baseline、系统概览及独立 Glossary 已实现。V1 在线 Main 在报告和聊天中额外加载 BOE/PROD 背景，重点核查业务配置、审批、Promotion、模拟和生产执行。 [独立提示词](../dhub/prompts/boe-prod-context.md) |
| Trace 与模型诊断 | Report 和 Chat 共用父子嵌套、原证据跨度跳转和模型诊断。记录阶段、操作、实际输出额度、可用 Token、网关结束原因和耗时。 [API 契约](contracts/api-ui-trace.md#trace-事件) |
| V1 阶段时限与报告收尾 | 在线分析默认 600 秒，预留 60 秒英文评估和适用的 40 秒中文说明。Main 调查阶段交付 Findings、计划状态和缺口，随后按需读证并独立生成评估。长度停止且余量充足时可精简重试一次。 [V1 规格](specs/v1/README.md#阶段时限与交付状态) |
| V1 Checklist 报告 | Main 将 21 条英文问题用作调查指南。应用保存独立核查和七个 Domain 的覆盖，支持同角色零至多条及六种状态，并校验同次运行的证据和调查跨度。前端按 Domain 与 BA/Dev/QA 分组，显示实际条数、已核查数和缺口。新版为 `schema_version: 2`、`template_version: v1-dynamic-1`。 [动态 Checklist](specs/v1/dynamic-checklist.md) |
| V1 调查语言 | 中文需求在分析前标准化为英文，原文单独保存。报告和 Chat 共用英文调查规则，Confluence 检索入口拒绝含中文的关键词并提供英文重试提示。代码与图查询允许真实标识符。离线中文样例映射到同一英文需求，无法标准化的离线输入交付说明和缺口。 [语言规则](specs/v1/language.md) |
| V1 界面与报告语言 | Main 先生成并校验英文 Canonical Assessment 及证据引用。中文终稿采用可显示的译文，缺失字段沿用英文。两种报告共用结构、状态、证据和回归覆盖。中文调用失败或未返回可用译文时显示英文评估并标记运行 `partial`。SQLite 保存统一评估、终稿及同次证据，兼容历史 V0、V1。 [语言规格](specs/v1/language.md) |
| 聊天与报告的表达 | Communication & Writing V2.1 已本地接入。Chat、英文评估及中文本地化采用各自的表达规则。模拟网关已验证加载入口，真实模型可读性、语义保真与耗时 A/B 待验收。 [提示词](../dhub/prompts/README.md#终稿表达规则) |
| Web UI 与存储 | 桌面端分析和聊天经有界队列使用一个 worker。Report 从 SQLite 按 ID 与游标回放，Chat 浏览器保存问题、终态和受限调查摘要。两条流有静默保活和关联诊断。 [API 契约](contracts/api-ui-trace.md) |
| 报告下载 | 已实现（本地）。分析页对已进入终态且有报告的当前运行提供 HTML 和 JSON 下载，在浏览器内完成，不新增接口或依赖。HTML 为内嵌样式、无脚本的单文件，JSON 为原始 `report`。 [页面要求](contracts/api-ui-trace.md#页面要求) · [DHUB-007](ledger/2026-12-09-report-export-poc.md) |
| 模型适配 | offline、Responses、Chat Completions。两种在线适配器的单次输出上限默认 32768，站点和环境变量可显式覆盖。 [模型设置](../dhub/config/README.md#模型设置) |
| 自动化测试 | 2026-12-09 全量 Python 78/78，JS 6/6。依赖检查通过。Agents 和 Web 接口拆分后复跑结果相同。`tests/test_poc.py`（1328 行）按主题拆成 7 个测试文件，模拟网关和 Report 运行辅助移到 `tests/gateway_fixture.py`、`tests/run_fixture.py`，预算用例并入 `test_run_budget.py`。拆分后 78 个测试名称与拆分前一致，全部通过。离线中英文、非样例需求、离线 Chat、在线 Chat 和四种模拟网关报告共 9 个场景，与拆分前比对报告、Trace 事件和网关调用，除随机请求 ID 外逐项一致。接口拆分另比对 31 个 HTTP 用例，包括 OpenAPI、页面与静态资源、校验和版本冲突错误、诊断头、事件分页与流式回放，结果完全一致。 [测试记录](ledger/2026-12-09-report-export-poc.md#验收结果) |
| 桌面端验收 | 2026-12-09 Chrome 1440 × 900 跑 20/20，Agents 两步拆分、Web 接口拆分和测试拆分后各复跑一次，均为 20/20。验证树形折叠、证据焦点、模型诊断、历史回放、中文展示、英文回退，以及报告下载与离线打开。 [测试入口](../tests/README.md#运行可靠性验收) |

2026-12-07 Communication & Writing V2：以 `0b932eb` 为基线，在已有未提交改动上更新 Prompt、三个加载入口、测试及文档。本地虚拟环境执行 `unittest discover -s tests -v`，56/56 通过（52.552 秒）；模拟网关验证加载顺序、无额外 Writer、英文收尾、中文回退及原有契约。尚未执行真实模型 A/B、内网案例和 BA/Dev/QA 阅读验收；不将自动化通过视为表达质量已提升。 [写作质量验收](validation/v1-acceptance.md#communication--writing-v21-验收)

2026-12-07 Communication & Writing V2.1：以 `6f4241a` 为当前 Git 基线，在已接入的三个 Main 写作路径上继续完善五个 Prompt 文件和正式文档，加载顺序、调查工具、Schema、时间预算及本地化字段映射均未改变。全套 `unittest discover -s tests -v` 56/56 通过（64.090 秒），Git diff 格式检查通过。新增盲评阅读任务，真实模型 A/B、实际图示质量、语义保真和 Token/阶段耗时仍待验收。

分析页新增跨渠道客户级频控在线需求示例（中英文），保留原固定离线示例的独立入口。新的在线示例用于 V1 真实资料验收，不改变离线固定报告。

2026-12-07 在 Chrome 1440 × 900 上以模拟网关核对中英文、调查到期后的正式 partial、中文回退和 evidence-only 的界面，验证证据到 Trace、刷新及旧版 V0/V1 回放。12-04 内网跨渠道频控源案例仍待复测。 [DHUB-001](ledger/2026-12-07-v1-time-budget-report-recovery.md)

2026-12-06 桌面 Demo 样式微调。分析页与聊天页共用紧凑的浅色页头，分析报告获得更多宽度并突出结论，聊天空白页居中呈现示例。用本地 Chrome 在 1440 × 900 和 1280 × 800 验证中英文离线分析、证据到 Trace 的跳转、报告与会话回放。当前工作区的 46 项测试通过。 [桌面端优化计划](#桌面端优化计划)

2026-12-06 复查桌面 Demo。报告就绪后默认收起分析计划，聊天回复就绪后默认收起当轮计划和工具调用。调查中仍实时展开，已有焦点的区域保持展开。用本地浏览器和延迟发送的离线示例验证运行中状态、版本切换、中英文报告、证据到工具调用的键盘跳转及刷新回放。JavaScript 语法检查和 46 项测试通过。

2026-12-06 沿用共享 CSS 的配色变量，以浅蓝录入区、蓝色结论块和浅灰调查区区分信息层级。使用 1280 × 720 桌面浏览器对照同一份中文离线报告，并验证证据定位与聊天刷新回放。页面无横向溢出，控制台无应用错误。

## 2. 内网联调状态

以下内网已完成项来自项目开发者的进度确认；本地检查未直接访问内网环境，也未核实内网运行 ID 或部署 commit。

| 事项 | 状态 | 说明 |
| --- | --- | --- |
| Confluence 导出及接入 | 已接通 | 沿用已有 Markdown/HTML 和 manifest；完整页版本、章节覆盖仍需核对 |
| 内网 LLM 网关 | 已接通 | 沿用已可用的 provider、配置及凭证注入，不重复实现 |
| Impact Report 生成 | 已跑通 | 较早提交已在内网成功生成报告；尚不代表真实文档、代码及图证据链全部验收通过 |
| V1 动态 Checklist 和双语报告 | DHUB-001 本地验证通过，待内网复测 | 12-04 跨渠道频控案例耗尽原时限。内网用简单及跨渠道需求复验中英文报告，并以短预算核对收尾和降级。由 BA、Dev、QA 复核核查粒度、覆盖和证据。 [DHUB-001](ledger/2026-12-07-v1-time-budget-report-recovery.md) |
| Chat 历史、Report 排队及流式交付 | DHUB-004 A 本地验证通过，待内网复测；B/C 新增复现，仅记录、暂缓修复 | 12-08 17:09 用户切页后 Chat 显示后台结果未知；双页面并行 Chat/Report 时 Report 排队 120.06 秒超时，未执行调查。本地 9e3a917 核实共享单 worker 与 120 秒默认排队限制；真实内网占用任务和资源回收待确认。 [新增复现](ledger/2026-12-08-chat-report-failure-diagnostics.md#10-2026-12-08-1709-内网新增复现排队超时与页面切换) · [内网待确认项](ledger/2026-12-08-chat-report-failure-diagnostics.md#93-仍需内网确认) |
| 12-08 跨渠道频控报告输出截断 | DHUB-005 A1–A8 本地验证通过，A9 待内网 | 查实际生效的 6000 覆盖、模型输出与上下文额度。对比同一需求在 6000 和 32768 下的阶段耗时、实际用量及中英文报告。 [部署复测](deployment/intranet-poc-handoff.md#模型输出额度) |
| 12-08 中文报告因字面值校验回退 | DHUB-006 本地验证通过，待内网复测 | 重跑原需求，核对中文展示、历史回放及同一次运行的两种报告版本。 [DHUB-006](ledger/2026-12-08-chinese-localization-literals.md) |
| 报告下载（HTML / JSON） | DHUB-007 本地验证通过，待内网确认 | 在内网桌面浏览器下载一份真实报告，确认下载策略允许 Blob 下载，导出文件可离线打开，并按内网数据分类规则确定分享范围。 [DHUB-007](ledger/2026-12-09-report-export-poc.md) |
| 最新本地代码同步内网 | 待确认 | 核对本地目录重构、工具契约、内网扩展的合并及目标环境测试。2026-12-09 的拆分移动了 `runtime.py`、`main.py` 和 `app.py` 中的函数。内网若改过这三个文件，需要按 [Agent 模块](../dhub/agents/README.md) 和 [API 模块](../dhub/api/README.md) 的新位置合并。按 logger 名过滤日志的规则要改用 `dhub.api.*`。`tests/test_poc.py` 已拆分，内网新增或改过的测试按 [测试入口](../tests/README.md#按改动选测试) 放入对应文件，模拟网关从 `tests.gateway_fixture` 导入 |
| 真实 Git 仓库绑定 | 待确认 / 验证 | 核对 `decision-engine-instant-decision-svc` 的 `dev`（或 `origin/dev`）、实际路径、固定 SHA 和原文读取 |
| 真实 CodeGraph 复用 | 待确认 / 验证 | 复用 MDC Assistant 的 CodeGraph 相关 Tools 和底层查询、索引读取实现，由 DHub 自己调用；不接入或依赖 MDC Assistant 应用本身 |
| 完整证据链及真实需求质量 | 待验收 | 核对文档页版本、源码行号、图索引身份、影响结论和可回放 Trace |

## 3. 下一步（内网联调）

按 DHUB-005 A9 重跑原跨渠道频控案例，并复验 DHUB-004 的原故障路径。DHUB-004 阶段 B 先确认认证、所有权和留存，再处理 Chat SQLite、授权回放、Chat 收尾和协作取消。并发评估属于阶段 C。 [DHUB-005 内网复测](ledger/2026-12-08-output-token-limit-evidence-handoff.md#内网复测) · [DHUB-004 内网待确认项](ledger/2026-12-08-chat-report-failure-diagnostics.md#93-仍需内网确认)

1. 同步最新本地提交与内网已有扩展，保留已经可用的 Confluence 和 LLM 接入；运行依赖检查及测试。
2. 核实真实 Git checkout、固定 SHA、搜索与原文读取；如已接好，仅核对而不重复实现。
3. 复用 MDC Assistant 的 CodeGraph Tools 及必要底层模块，按 DHub 的适配契约绑定真实索引；验证调用关系、SHA、分页及图不可用时的 Git fallback。
4. 选取至少一条已有人工评审的真实需求，核对实际英文关键词、Confluence 命中、CodeGraph 复用和证据链。用同一英文 Canonical Assessment 核查两种报告的条件、例外、证据、回归建议及回放，记录模板候选领域的缺项与实际覆盖。

操作步骤见 [内网交接](deployment/intranet-poc-handoff.md)，验收标准见 [V1 报告与双语验收](validation/v1-acceptance.md)。

## 4. 已知限制与后续候选

- 报告下载只支持 HTML 和 JSON。Markdown、Word、PDF、批量导出和 Chat 导出暂缓，需要 PDF 时用浏览器打印 HTML。打印效果尚未人工检查。 [PoC 报告下载](ledger/2026-12-09-report-export-poc.md)
- 当前是只读、单仓库、桌面端 PoC，不自动修改代码，不执行生产决策；无账号隔离，分析使用单工作线程。
- 当前知识检索为目录和章节关键词检索；`data/knowledge/wiki/` 是预留目录，代码尚不读取 Topic Wiki。
- CodeGraph 的实际语言、索引和依赖覆盖取决于内网复用实现；源码只能证明指定提交的行为，不能证明生产部署状态。
- 报告校验主要保证证据引用可定位，不能自动保证证据语义完全支持结论。
- 中文终稿可以混合展示译文和英文原文。真实需求标准化、英文术语召回和中文说明语义保真仍需用内网数据与模型复核。
- 七个 Domain 和 21 条调查指南是当前评审基线。正式领域划分、动态核查粒度和真实跨组件影响仍须依据内网资料和评审复核。 [动态 Checklist 规格](specs/v1/dynamic-checklist.md)
- V2 记录领域专家架构候选。领域边界、数量和调度机制等待内网资料与案例验证。BOE/PROD 与功能领域的映射将在下一轮架构讨论中评估，相关 Specialist 可按职责复用 V1 的独立背景提示词。 [BOE 与 PROD 背景](domain/boe-prod-context.md) · [V2 领域专家架构](specs/v2/README.md)

### 桌面端优化计划

| 顺序 | 当前在 Demo 中看到的问题 | 后续设计与验收 |
| --- | --- | --- |
| 1 | 阅读较长的报告时，需要滚动经过多个 Domain 才能找到核查项和回归建议 | 先为结论、领域核查和回归建议提供页内导航，再评估核查详情的分组折叠。用中英文报告和 V0/V1 历史报告核对定位及证据链接 |
| 2 | 展开长计划后，Trace 仍会被推到下方。查看证据和原始调用时需要在两栏之间跳转 | 为计划、Trace 和证据试做同一侧栏内可切换的视图。核对实时事件、计划版本切换、证据定位和历史回放中的键盘焦点 |
| 3 | 聊天历史现可回放已保存的答复、状态和受限计划/Trace/证据。进行中的轮次由标签页订阅 | 阶段 B 接入授权后的任务与事件持久化，使刷新和断线能继续回放服务端记录。 [DHUB-004 B](ledger/2026-12-08-chat-report-failure-diagnostics.md#51-实施顺序与迁移方案) |

## 5. 维护约定

每次功能实现、测试结果或内网联调状态变化后更新本文；记录日期、实际验证的 commit、环境和结果。没有直接验证的事项保留为待确认，避免把本地测试通过或报告生成成功等同于内网完整验收。其他文档描述稳定职责、契约、操作步骤和目标范围，动态进度链接到本文。不要在此存放凭证、内部原文或敏感运行数据。
