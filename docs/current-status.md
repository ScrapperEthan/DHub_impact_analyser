# DHub Process Impact Analyser — Current Status

- 更新日期：2026-12-04
- 当前阶段：V1 动态 Checklist、英文调查和双语报告已在本地实现及验证，真实内网案例待验收
- 本地验证范围：以 `37464c3` 为开发基线的 V1 更新，包含动态 Checklist（`v1-dynamic-1`）、语言规则和 BOE/PROD 背景提示词
- V0 内网交接文档基线：`b21bf19`，包含 V0 验收范围、桌面端约定和内网交接说明。

本文是项目动态进度的统一入口。区分本地已实现、自动化测试通过、内网已验证和待确认。需求范围、接口契约和未来路线图分别见 [PoC Requirements](poc-requirements.md)、[Expected Tools](expected-tools.md) 和 [Roadmap](README.md#版本路线图)。

## 1. 当前实现（本地代码）

| 能力 | 状态与说明 |
| --- | --- |
| Main Agent / Adaptive Planning | 已实现。在线 Chat 与 Analyser 共用 LangGraph 调查循环和运行时；支持直接答复、隐式调查、显式计划及 Replan |
| Domain Knowledge Investigator | 已实现。版本化 Markdown、目录及章节关键词检索、原文读取和证据定位；4 个资料工具 |
| Code Investigator | 已实现。固定 Git 提交、搜索、文件读取与 CodeGraph 适配契约；6 个资料工具 |
| Plan–Task–Evidence | 已实现最小关联：任务 ID、证据 ID、计划版本及 Trace；尚未完整校验 findings 与结论的语义一致性 |
| CodeGraph | 本地适配器契约、索引身份与 SHA 校验、分页和 Git fallback 已实现；演示使用合成图 |
| 业务背景 | 共享 Decision Process Baseline、系统概览及独立 Glossary 已实现。V1 在线 Main 在报告和聊天中额外加载 BOE/PROD 背景，重点核查业务配置、审批、Promotion、模拟和生产执行。 [独立提示词](../dhub/prompts/boe-prod-context.md) |
| 报告与可观测性 | 结构校验、证据引用校验、覆盖限制、工具失败原因、Trace、耗时和可用的 Token usage |
| V1 Checklist 报告 | Main 将 21 条英文问题用作调查指南。应用保存独立核查和七个 Domain 的覆盖，支持同角色零至多条及六种状态，并校验同次运行的证据和调查跨度。前端按 Domain 与 BA/Dev/QA 分组，显示实际条数、已核查数和缺口。新版为 `schema_version: 2`、`template_version: v1-dynamic-1`。 [动态 Checklist](specs/v1/dynamic-checklist.md) |
| V1 调查语言 | 中文需求在分析前标准化为英文，原文单独保存。报告和 Chat 共用英文调查规则，Confluence 检索入口拒绝含中文的关键词并提供英文重试提示。代码与图查询允许真实标识符。离线中文样例映射到同一英文需求，无法标准化的离线输入交付说明和缺口。 [语言规则](specs/v1/language.md) |
| V1 界面与报告语言 | Main 先生成并校验英文 Canonical Assessment 及证据引用。英文报告复用评估，中文终稿只翻译允许的说明字段。两种报告共用英文结构、状态、证据和回归覆盖。中文生成失败时显示已校验的英文评估并标记运行 `partial`。SQLite 保存统一评估、终稿及同次证据，按报告策略标记兼容历史 V0、V1。 [修订规格](specs/v1/language.md) |
| 聊天与报告的表达 | 在线运行已加载共享 Report 写作原则和各含 7 组对应 Few-shot 的中英文表达规范。Chat 保持独立写作提示词与对话回复语言，BOE/PROD 背景继续由 Main 加载。 [提示词](../dhub/prompts/README.md#v1-加载顺序) |
| Web UI 与存储 | 桌面端分析和聊天、流式调查与计划、SQLite 报告及 Trace 回放、浏览器本地聊天会话 |
| 模型适配 | offline、Responses、Chat Completions 适配器；内网 provider 以实际环境为准 |
| 自动化测试 | 2026-12-04 本地 `unittest discover -s tests` 46/46 通过，`pip check` 通过。用例覆盖六种状态、同角色多项、超过 21 项、空领域及覆盖缺口、ID 校验、同一评估的双语结构一致性、旧版回放和中文生成失败回退。模拟网关确认 Main 接收 21 条英文调查指南 |
| 桌面端验收 | 2026-12-04 使用 Playwright 驱动本机 Chrome，在 1440 × 1080 下核对中英文角色分组、六种状态、空 Domain、覆盖说明和计数，并验证证据、Trace、回归场景、界面切换、刷新与历史回放。频控样例生成 9 条核查，Decision Kernel 在 BA、Dev、QA 下各有 2 条。使用离线演示和合成历史、覆盖及失败样本，浏览器日志无应用错误 |

## 2. 内网联调状态

以下内网已完成项来自项目开发者的进度确认；本地检查未直接访问内网环境，也未核实内网运行 ID 或部署 commit。

| 事项 | 状态 | 说明 |
| --- | --- | --- |
| Confluence 导出及接入 | 已接通 | 沿用已有 Markdown/HTML 和 manifest；完整页版本、章节覆盖仍需核对 |
| 内网 LLM 网关 | 已接通 | 沿用已可用的 provider、配置及凭证注入，不重复实现 |
| Impact Report 生成 | 已跑通 | 较早提交已在内网成功生成报告；尚不代表真实文档、代码及图证据链全部验收通过 |
| V1 动态 Checklist 和双语报告 | 待实测 | 用简单及跨渠道真实需求生成英文 Canonical Assessment，从同一评估呈现两种报告。请 BA、Dev、QA 复核核查粒度、漏项、适用范围、例外、证据、结论、覆盖和回归可执行性，记录实际模型及耗时 |
| 最新本地代码同步内网 | 待确认 | 核对本地目录重构、工具契约、内网扩展的合并及目标环境测试 |
| 真实 Git 仓库绑定 | 待确认 / 验证 | 核对 `decision-engine-instant-decision-svc` 的 `dev`（或 `origin/dev`）、实际路径、固定 SHA 和原文读取 |
| 真实 CodeGraph 复用 | 待确认 / 验证 | 复用 MDC Assistant 的 CodeGraph 相关 Tools 和底层查询、索引读取实现，由 DHub 自己调用；不接入或依赖 MDC Assistant 应用本身 |
| 完整证据链及真实需求质量 | 待验收 | 核对文档页版本、源码行号、图索引身份、影响结论和可回放 Trace |

## 3. 下一步（内网联调）

1. 同步最新本地提交与内网已有扩展，保留已经可用的 Confluence 和 LLM 接入；运行依赖检查及测试。
2. 核实真实 Git checkout、固定 SHA、搜索与原文读取；如已接好，仅核对而不重复实现。
3. 复用 MDC Assistant 的 CodeGraph Tools 及必要底层模块，按 DHub 的适配契约绑定真实索引；验证调用关系、SHA、分页及图不可用时的 Git fallback。
4. 选取至少一条已有人工评审的真实需求，核对实际英文关键词、Confluence 命中、CodeGraph 复用和证据链。用同一英文 Canonical Assessment 核查两种报告的条件、例外、证据、回归建议及回放，记录模板候选领域的缺项与实际覆盖。

操作步骤见 [内网交接](intranet-poc-handoff.md)，验收标准见 [V1 报告与双语验收](validation/v1-acceptance.md)。

## 4. 已知限制与后续候选

- 当前是只读、单仓库、桌面端 PoC，不自动修改代码，不执行生产决策；无账号隔离，分析使用单工作线程。
- 当前知识检索为目录和章节关键词检索；`data/knowledge/wiki/` 是预留目录，代码尚不读取 Topic Wiki。
- CodeGraph 的实际语言、索引和依赖覆盖取决于内网复用实现；源码只能证明指定提交的行为，不能证明生产部署状态。
- 报告校验主要保证证据引用可定位，不能自动保证证据语义完全支持结论。
- 本地化校验保护结构、证据引用和说明中的受保护字面值。真实需求标准化、英文术语召回和中文说明语义保真仍需用内网数据与模型复核。
- 七个 Domain 和 21 条调查指南是当前评审基线。正式领域划分、动态核查粒度和真实跨组件影响仍须依据内网资料和评审复核。 [动态 Checklist 规格](specs/v1/dynamic-checklist.md)
- V2 记录领域专家架构候选。领域边界、数量和调度机制等待内网资料与案例验证。BOE/PROD 与功能领域的映射将在下一轮架构讨论中评估，相关 Specialist 可按职责复用 V1 的独立背景提示词。 [BOE 与 PROD 背景](boe-prod-context.md) · [V2 领域专家架构](specs/v2/README.md)

## 5. 维护约定

每次功能实现、测试结果或内网联调状态变化后更新本文；记录日期、实际验证的 commit、环境和结果。没有直接验证的事项保留为待确认，避免把本地测试通过或报告生成成功等同于内网完整验收。其他文档描述稳定职责、契约、操作步骤和目标范围，动态进度链接到本文。不要在此存放凭证、内部原文或敏感运行数据。
