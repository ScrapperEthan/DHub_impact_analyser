# DHub V2 领域专家架构

2026-12-04 · 候选架构

V2 的候选方案是在 V1 调查流程中加入领域专家。专家按领域目录初筛，再补读可能改变结论的证据。Main 负责派单、处理冲突和交付。评估时，用同一批需求和资料比较跨系统影响的召回与开销。 [当前 V1 架构](../../../dhub/README.md#当前-v1-架构) · [V1 报告规格](../v1/README.md)

候选目录有七份领域提示词与 51 项核查。需求方已确认全系统评估范围和 Checklist 交付。领域边界与核查粒度要回到内网原文和案例，专家数量与职责据此确定。 [理解报告差异](chatgpt-conversation://6b113b04-bd58-83ec-be12-11238fb27540) · [领域提示词草案](chatgpt-conversation://6b114453-67a8-83ec-8c25-c5faf5b6edf5)

## 交付对象

1. 保存需求原文，提取 Jira、标题、变更类型、参与人、日期和适用范围。调查可判定的部分，并写明缺失信息会影响哪条结论。
2. 按领域目录梳理耦合、状态和 BA、Dev、QA 核查。共用配置、状态和数据按依赖追查。候选规则将决策、打分或过滤变更列为 BOE 路径的核查条件。
3. 汇总子系统、PROD、BOE、异步回调、存储和配置影响。重要影响写清因果、条件、证据、拟议行为及回归断言。待澄清问题列明领域、缺失来源和跟进方。
4. 在桌面端从核查跳到原文和工具调用，查看尚未核实的范围。BA、Dev、QA 审阅材料并签字。

## 从 V1 升级

| V1 基线 | V2 候选设计 |
| --- | --- |
| 聊天和分析沿用 `MainProcessImpactAnalyser` 的 LangGraph 循环。Main 直接派 Domain 和 Code | 沿用一个 Main 和两位共享 Investigator，增加按领域派发的 Specialist。Main 负责运行状态、跨域安排和 Writer 职责 |
| 报告用已登记的来源证据填充 Checklist，计划按原有任务 ID 关联证据 | 把领域核查目录用于规划，并将检查项关联到任务、结构化 findings、证据和报告影响项。服务端检查覆盖、引用和状态 |
| 英文 Canonical Assessment 生成英文 Checklist，解释可选中英文。历史按保存的报告回放 | 沿用 V1 的评估与语言契约，补充领域调查覆盖和依赖 |
| 项目联调基线为 `decision-engine-instant-decision-svc` 的 `dev` 与已导出的 Confluence 原文，现有配置支持仓库列表 | 按组件及环境记录实际资料覆盖。从已授权并验证过的来源扩展，报告将单服务源码的结论限定在指定提交和适用范围 |
| 搜索、原文回读及 CodeGraph fallback 沿用 V0 | 先验证领域编排的收益。Topic Wiki、Hybrid RAG 与图谱扩展另按真实案例的漏检原因评估 |

当前流程见 [Agent 规格](../../architecture/agent-spec.md) 和 [运行流程](../../architecture/expected-workflow.md#6-workflow-与当前实现的边界)。下图是 V2 候选架构。

```mermaid
flowchart LR
    A["Change Request"] --> M["Main Agent · LangGraph"]
    C["Chat"] --> M
    M <-->|"核查任务与结论"| S["Domain Specialists · 领域待确认"]
    M <-->|"调查委派与 findings"| D["Domain Knowledge Investigator"]
    M <-->|"调查委派与 findings"| K["Code Investigator"]
    D --> W["Confluence 原文快照"]
    K --> G["固定 Git 提交与匹配的 CodeGraph"]
    M --> R["影响报告 · Checklist · 人工评审"]
    M --> Q["对话回复"]
    M --> T["两页实时 Plan 与 Trace"]
```

## 实现边界

| 模块 | 计划职责 |
| --- | --- |
| [`dhub/agents/`](../../../dhub/agents/README.md) | Main 保持唯一调度权。共用 Specialist 执行入口加载领域角色并运行核查，按计划派给现有 Investigator。运行时统一管理预算、证据及事件 |
| [`dhub/prompts/`](../../../dhub/prompts/README.md) | Main、Specialist、Domain、Code 的角色指令可独立维护。Checklist ID、评审角色与覆盖数由有版本的目录驱动，提示词中的核查定义与目录同步 |
| [`dhub/sources/`](../../../dhub/sources/README.md) · [`dhub/tools/`](../../../dhub/tools/README.md) | 沿用单次运行的快照和只读工具边界，补充组件来源映射与调查覆盖。新增模型工具沿用单工具单文件与现有注册入口 |
| [`dhub/reports/`](../../../dhub/reports/README.md) | 校验领域产物、结论与证据关系，汇总可定位的 Checklist 和报告投影 |
| [`dhub/static/`](../../../dhub/static/README.md) · [`dhub/store/`](../../../dhub/store/README.md) | 桌面端展示核查和评审材料，沿用运行、计划与 Trace 回放。旧记录按原有格式读取 |

V2 范围是开发前的只读影响分析。业务系统的发布和实际数据改动由人执行。首期沿用单进程部署，面向受控内网使用。正式使用的资料、组件范围和网关能力以联调门槛为准。 [实施顺序与验收](../../validation/v2-acceptance.md)

## 配套规格

| 文档 | 内容 |
| --- | --- |
| [调查编排](orchestration.md) | 候选领域和触发条件、共享调查、知识和预算 |
| [数据与交付契约](contracts.md) | 任务与 findings、状态规则、报告和评审字段、事件兼容 |
| [V2 验收](../../validation/v2-acceptance.md) | 实施阶段、真实资料清单、测试用例和评估标准 |
