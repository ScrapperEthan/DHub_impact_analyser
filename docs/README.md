# DHub Process Impact Analyser — Documentation

DHub（DecisionHub）在开发前分析 Business 或 Developer 提出的变更，定位相关流程步骤、规则、源码、配置和测试，并给出有来源的影响判断与回归场景。目标资料来自 Confluence FD1–FD5、Core Component Documentation 和一个 Git 仓库，仓库语言构成为 94% Python、4% Shell、2% PowerShell。代码调查使用 DHub 自身的 Git 工具；V0 内网联调目标是复用 MDC Assistant 的 CodeGraph 相关 Tools 及底层实现，不依赖 MDC Assistant 应用本身。内置演示使用合成资料。

## 当前运行与交接

| Document | Scope |
| --- | --- |
| [Current Status](current-status.md) | 本地实现、测试、内网联调进度与下一步；动态状态的统一入口 |
| [Project README](../README.md) | 本地启动、模型配置、导入 Confluence、接入 Git 与 CodeGraph |
| [内网 PoC 交接](intranet-poc-handoff.md) | 现有 Markdown/HTML 导出、站点 YAML、复用 CodeGraph、端到端验收 |
| [DHub 源码导读](../dhub/README.md) | 核心模块职责、源码入口和依赖关系 |

## V1 规格与验收

| Document | Scope |
| --- | --- |
| [V1 报告规格](specs/v1/README.md) | 沿用三 Agent 调查，交付全链路 Checklist、证据和三方评审材料 |
| [V1 界面与报告语言](specs/v1/language.md) | English 默认、简体中文切换、运行语言和历史回放 |
| [V1 报告与双语验收](validation/v1-acceptance.md) | 报告覆盖和引用、中英文界面与正文、历史兼容 |

## V2 架构候选

| Document | Scope |
| --- | --- |
| [V2 领域专家架构](specs/v2/README.md) | Specialist、共享调查和 Main 的职责与升级边界 |
| [V2 调查编排](specs/v2/orchestration.md) | 候选领域、BOE 触发条件、跨域补查和预算 |
| [V2 数据与交付契约](specs/v2/contracts.md) | 领域调查约定、任务证据链、V1 报告覆盖扩展 |
| [V2 实施顺序与验收](validation/v2-acceptance.md) | 内网领域核对、验证次序、案例与 V1/V2 对比 |

## V0 PoC 规格与参考

| Document | Scope |
| --- | --- |
| [PoC Requirements](poc-requirements.md) | V0 产品需求、Decision Process Baseline、交付范围 |
| [Agent Spec](agent-spec.md) | 当前 V0 流程、与目标的交接差异、Agent 职责及工具 |
| [Expected Workflow](expected-workflow.md) | 三个 Agent 的目标流程、Decision Process Baseline、Frequency Cap 示例、当前 LangGraph 与目标的差距 |
| [Expected Tools](expected-tools.md) | Main Agent 规划和派单、十个资料工具、数据快照、V0 搜索与 CodeGraph、Hybrid RAG 候选 |
| [API, UI and Trace](api-ui-trace.md) | API、网页、报告与流式计划和 Trace 契约 |
| [PoC Acceptance](poc-acceptance.md) | 合成案例、异常场景、真实项目评估 |

## 版本路线图

V0 的验收范围以 [PoC Requirements](poc-requirements.md) 为准，当前完成情况见 [Current Status](current-status.md)。V1 先交付 Checklist 报告和中英文界面，V2 在同一报告基线上评估领域专家架构。需求方确认的产品范围是整个 Decision Hub 系统生态，领域划分按内网资料与评审结果确认。 [V1 报告规格](specs/v1/README.md) · [V2 领域专家架构](specs/v2/README.md)

| 能力 | V0 PoC 当前实现与待验证项 | V1 报告与双语 | V2 架构候选 |
| --- | --- | --- | --- |
| 调查 | Main 按需调用 Domain 和 Code，发布或修订计划，登记本次运行证据 | 沿用现有三 Agent 调查、工具和预算，Main 根据已经取得的证据组织终稿 | 依据确认的领域目录加入 Specialist，统一共享调查、跨域补查和核查覆盖 |
| 资料和证据 | 版本化 Confluence 原文、固定 Git 提交和匹配的 CodeGraph。项目仓库基线是 `decision-engine-instant-decision-svc` 的 `dev` | 沿用现有快照与原文引用，在报告中标清已查范围和缺口 | 按组件、环境和执行模式验证并扩展来源。Topic Wiki、Hybrid RAG 和图覆盖按实际漏检评估 |
| 报告和页面 | 结构化影响报告、桌面端实时调查和计划、SQLite 回放 | 新增耦合雷达、分模块核查、BA/Dev/QA 评审材料和中英文选项 | 沿用 V1 报告，关联领域核查、任务、findings 和证据，测量跨模块影响召回和开销 |

### 知识库分期

V0 从 `data/confluence/` 载入带清单的版本化 Markdown，验收原文导入、章节检索、精确读取和证据溯源。主题 Wiki 在 `data/knowledge/wiki/` 预留目录，按主题目录与 `topics/` 下的业务页组织。`data/` 不纳入 Git，需要时在内网创建该目录。

后续可用 **OKF Generate Skill** 辅助 OpenCode 整理主题页，并依据实际查询场景评估专用检索。Wiki 是导航与归纳用的知识增强层，每条业务规则须能追溯到原始 Confluence 的页 ID、版本和章节。内容生成与专用检索可随真实案例验证逐步推进。 [目录设计](intranet-poc-handoff.md#主题-wiki-目录设计)

### 联调与评估顺序

1. **验证真实 V0。** 复用内网的 Confluence 导出和模型网关，在 `project` 模式绑定真实仓库与 CodeGraph。核对 FD、章节、源码和图索引覆盖，用真实需求验证工具调用和证据链。 [内网步骤](intranet-poc-handoff.md)
2. **建立 Golden Set。** 选择 BA 与 Developer 已核对的历史变更，标注规则、例外、Step、源码、依赖和回归场景，记录文档和代码版本，优先采用开发前的快照。
3. **测量 V0 基线。** 统计规则与例外召回、代码影响准确率与召回率、引用正确性、冲突检出、缺少支持的确认项、工具次数和耗时。按检索、工具覆盖和 Main 综合定位漏检或误判。
4. **验收 V1 报告和语言。** 用同一需求复核 Checklist、证据和回归建议，核对中英文切换、旧报告和回放。 [V1 验收](validation/v1-acceptance.md)
5. **评估 V2 领域编排。** 先在内网梳理系统范围与评估领域，再用同一批需求比较 V1 和候选领域专家架构的覆盖、准确率和开销。 [V2 验收](validation/v2-acceptance.md)
6. **按实际缺口评估资料与检索。** 根据已识别的漏检和重复调查，评估 Topic Wiki、混合检索及已核实关联的复用。CodeGraph 继续用于代码静态依赖。 [工具候选](expected-tools.md#25-后续候选--hybrid-rag)

V0 真实需求验收应能在代表性变更上找到正确的规则和实现，列清直接修改与仅需验证的范围，并用原文说明理由。当前单工作线程且无账号隔离，适合受控 PoC。进入更广泛的部署前需验证授权、数据隔离、审计和容量。 [项目资料评估](poc-acceptance.md#项目资料上的评估)

## 源码导读

| 顺序 | 入口 | 看什么 |
| --- | --- | --- |
| 1 | [analyzer.py](../dhub/analyzer.py) | 聊天、影响分析、快照和截止时间入口 |
| 2 | [main.py](../dhub/agents/main.py) · [planning.py](../dhub/agents/planning.py) · [domain.py](../dhub/agents/domain.py) · [code.py](../dhub/agents/code.py) | 主 Agent 的 LangGraph 循环、计划校验、调查交接和离线示例 |
| 3 | [runtime.py](../dhub/agents/runtime.py) · [prompts/](../dhub/prompts/README.md) | 原生工具调用、预算、Trace、角色提示词和六阶段基线 |
| 4 | [sources/](../dhub/sources/README.md) · [tools/](../dhub/tools/README.md) | 如何绑定资料版本、查规则和代码、生成原文证据 |
| 5 | [reports/](../dhub/reports/README.md) · [app.py](../dhub/app.py) · [store/](../dhub/store/README.md) · [static/](../dhub/static/README.md) | 报告校验、API、存储与页面回放 |
| 6 | [llm/](../dhub/llm/README.md) · [config/](../dhub/config/README.md) · [demo](../demo/) · [tests/](../tests/README.md) | 模型适配和设置、合成资料、离线与模拟网关用例 |

依照项目 README 启动或运行测试后，在本地网页填入示例。从 Trace 跟到代码补查，再从报告里的证据跳回实际工具调用。 [快速启动](../README.md#快速启动) · [本地烟测](../README.md#内网验证与排查)
