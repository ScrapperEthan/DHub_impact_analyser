# DHub 文档

DHub 调查拟议变更对规则、决策流程、实现和测试的影响。当前 V1 用英文调查，交付带证据的英文 Checklist，说明可选中英文。目标来源是 Confluence FD1–FD5、Core Component Documentation 和已配置的 Git 仓库。

## 文档归属与维护规则

| 目录或文档 | 职责 |
| --- | --- |
| [ledger/](ledger/README.md) | 测试问题、缺陷、故障复盘、待实施修复；一个事项一份记录，跟踪至验收关闭 |
| [specs/v1/](specs/v1/README.md) · [specs/v2/](specs/v2/README.md) | 版本化产品规格与架构，明确已实施和候选方案 |
| [validation/](validation/) | 可重复使用的版本验收标准，不放单次测试复盘 |
| [diagrams/](diagrams/) | 架构及流程图，随正式规格维护 |
| [current-status.md](current-status.md) | 唯一总体进度入口，记录本地实现、本地测试、内网验收；链接 Ledger，不复制事项全文 |
| [architecture/](architecture/) | 跨版本 Agent 架构、调查编排和工作流 |
| [contracts/](contracts/) | 工具、API、页面与 Trace 契约 |
| [domain/](domain/) | 业务领域背景，不替代原始 Confluence 证据 |
| [deployment/](deployment/) | 内网交接、部署和数据接入 |
| [specs/v0/](specs/v0/) | V0 原始 PoC 需求，作为历史基线 |
| [dhub/](../dhub/README.md) 各模块 README | 当前代码职责、实现入口和局部使用方法 |

根目录仅保留导航与总体进度；旧路径迁移指引为临时兼容文件，确认无引用后删除。

发现问题先写 Ledger；实施期间更新原记录；修复后将稳定行为同步正式规格、接口契约及模块 README，并更新 Current Status。不要为同一个问题不断生成 v2、final、review 副本。

## 启动、架构与交接

| 文档 | 什么时候读 |
| --- | --- |
| [Project README](../README.md) | 启动演示、配置网关、接入 Confluence、Git 和 CodeGraph |
| [DHub 源码导读](../dhub/README.md) | 从架构图找到请求入口、模块职责和代码位置 |
| [在线请求流程](architecture/expected-workflow.md#6-workflow-与当前实现的边界) | 追踪 Chat 或分析如何调查并交付 |
| [Current Status](current-status.md) | 核对本地实现、测试结果与内网进度 |
| [内网 PoC 交接](deployment/intranet-poc-handoff.md) | 接入现有 Markdown、站点 YAML、真实仓库和图索引 |
| [BOE 与 PROD 背景](domain/boe-prod-context.md) | 核对配置、审批、Promotion、模拟与生产执行的关系 |

## 规格与验收

| 文档 | 内容 |
| --- | --- |
| [V1 报告规格](specs/v1/README.md) | 评审章节、核查状态和报告结构 |
| [V1 调查与报告语言](specs/v1/language.md) | 英文调查、Canonical Assessment、中文说明与历史兼容 |
| [API、页面与 Trace](contracts/api-ui-trace.md) | 运行、事件、证据、报告和回放契约 |
| [Agent Spec](architecture/agent-spec.md) | Main、Domain、Code 的职责、交接和调用预算 |
| [Expected Tools](contracts/expected-tools.md) | 规划、派单、资料工具、来源快照和返回字段 |
| [Expected Workflow](architecture/expected-workflow.md) | 调查规格、Frequency Cap 示例和当前运行流程 |
| [V1 报告与双语验收](validation/v1-acceptance.md) | 报告覆盖、证据、中英文界面及历史回放 |
| [V0 PoC 需求](specs/v0/poc-requirements.md) · [V0 验收](validation/v0-acceptance.md) | 原始交付范围、Decision Process Baseline 和项目资料验证 |
| [V2 领域专家候选](specs/v2/README.md) | Specialist 的规划、领域边界和 V1 升级条件 |
| [V2 调查编排](specs/v2/orchestration.md) · [数据与交付](specs/v2/contracts.md) · [验收](validation/v2-acceptance.md) | 候选领域、BOE 触发、任务证据链、评估顺序 |

## 版本路线图

需求方确认评估范围覆盖整个 Decision Hub 系统。领域划分和核查粒度需要用真实资料和案例确认。

| 版本 | 调查与交付 |
| --- | --- |
| V0 PoC | Main 按需派 Domain 和 Code，发布计划并登记原文证据。桌面端提供影响报告、实时调查和 SQLite 回放 |
| V1 | 沿用三 Agent、来源快照与预算，统一英文调查和评估。交付耦合雷达、BA/Dev/QA Checklist 与中英文说明 |
| V2 候选 | 按核实后的领域目录组织 Specialist 调查，关联核查项、任务、findings 与证据，比较覆盖、准确率和开销 |

### 知识库分期

运行资料从 `data/confluence/` 的版本化 Markdown 与清单读取。`data/knowledge/wiki/` 预留主题目录，按已确认的漏检与重复调查评估 Topic Wiki、Hybrid RAG 和图覆盖。主题页用于导航，规则仍需指向原始 Confluence 页 ID、版本和章节。后续可由内网 OpenCode 使用 OKF Generate Skill 整理主题页。 [目录设计](deployment/intranet-poc-handoff.md#主题-wiki-目录设计) · [混合检索候选](contracts/expected-tools.md#25-后续候选--hybrid-rag)

### 联调与评估顺序

1. 在 `project` 模式接上已有 Confluence 和网关，绑定真实仓库及同一提交的 CodeGraph，核对原文、图和证据链。 [内网验收准备](deployment/intranet-poc-handoff.md)
2. 选择 BA、Dev 已确认的历史需求，用开发前快照建立 Golden Set，标注规则、例外、决策步骤、调用依赖和回归场景。
3. 统计基线召回、代码影响准确率、引用正确性、冲突检出、缺证确认项、工具次数和耗时。
4. 从同一英文评估核对 V1 两种报告的术语、条件、证据、回归覆盖与回放。 [V1 验收](validation/v1-acceptance.md)
5. 先用内网资料核对领域划分，再用同一批需求评估 V2 领域编排是否减少漏查及其开销。 [V2 验收](validation/v2-acceptance.md)

## 源码导读

先从 [DHub 源码导读](../dhub/README.md) 选择入口。跑完离线样例后，可从报告证据跳到 Trace，再按工具名定位实现。 [快速启动](../README.md#快速启动) · [本地测试](../tests/README.md)
