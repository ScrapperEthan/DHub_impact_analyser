# BOE 与 PROD：业务环境背景

更新日期：2026-12-04

本文记录 DecisionHub 的业务环境定义，供后续 Agent 架构讨论、领域划分和提示词设计参考。本文不定义 Agent 数量、调度方式或现有实现行为。

## 1. 已知业务定义

BOE 可理解为业务配置工作区（business configuration workspace）：业务人员在 BOE 创建、修改和审批业务配置，并准备向 PROD 发布。PROD 是生产环境，使用按相应流程发布并生效的配置。

- Campaign 在 BOE 创建，初始状态为 Draft；提交审批、批准或拒绝也在 BOE 进行。
- BOE 被描述为 offline, production-like 环境。此描述不代表 BOE 和 PROD 的配置、数据、实现或运行状态完全一致。
- 配置在 BOE 修改不等于 PROD 已生效；需核查适用的审批与发布流程。已有文档示例说明规则修改经审批和发布后，生产 Campaign 才使用新版本。
- Campaign Promotion 的来源环境是 BOE，目标环境是 PROD。

BOE 是环境维度，Simulation、Configuration、Approval、Promotion 是功能或流程维度。BOE Simulation 仅表示其中相关的模拟分析功能范围，不等同于 BOE 本身。BOE 也不应直接等同于软件开发的 DEV、SIT 或 UAT 环境。

**BOE 的英文全称尚未确认。** business configuration workspace 是用途描述，不是缩写展开。

## 2. 文档依据与证据边界

来源为 2026-12-04 用户提供的内网 OpenCode 查询结果截图；OpenCode 在读取内部 Confluence 后给出下列定位。本地未直接读取这些 Confluence 原页，页 ID、版本及当前生产部署行为尚未独立核实。

| Confluence 文档 / 位置 | 截图所示依据 |
| --- | --- |
| Manage Campaign - Campaign Lifecycle，第 7–35 行 | Campaign 在 BOE 创建，初始为 Draft；提交审批、批准或拒绝也在 BOE 进行 |
| Rule grouping for reuse (Eligibility Criteria Setup)，第 120–124 行 | BOE 是 offline, production-like 环境；规则修改经审批和发布后，生产 Campaign 才使用新版本 |
| Campaign Portal - Promote to Production Processing State，Assumptions and Scope | 发布来源为 BOE，目标为 PROD |

上述内容属于业务定义的间接文档依据和调查导航，不是某次分析的已登记证据。正式报告应从授权快照回读原文，记录页版本和位置；实现行为由对应仓库固定提交的代码、配置和测试核对。生产部署状态如无运行证据则保留未知。

## 3. 对影响分析的意义

对于业务配置或决策逻辑变更，应根据需求和依赖判断以下路径的适用性，并分别记录 BOE 与 PROD 的证据及缺口。以下为核查方向，不是已核实的系统依赖或必然影响。

| 核查方向 | 需要确认的问题 |
| --- | --- |
| BOE 配置 | 是否影响配置创建、编辑、校验、引用、作用域或版本？ |
| 生命周期与审批 | 是否影响状态转换、审批条件或版本管理？ |
| Simulation / Insight / SQL Export | 适用的模拟、解释与离线导出路径是否受影响？不同版本、输入、数据时效和执行模式能否解释差异？ |
| Promotion | 是否影响发布条件、传输契约、版本对应、失败处理或生效边界？ |
| PROD 执行 | 发布后的配置是否影响实际决策、批处理或事件路径？ |
| 跨环境同步 | 是否存在配置、版本、状态、缓存或数据时效差异？实际同步方向及机制是什么？ |
| 审计与运维 | 是否影响适用的审计记录、兼容性、发布依赖或回归范围？ |

例如，新增 Campaign eligibility criterion 时，不能只检查 PROD 决策代码或 BOE Simulation；还需初筛 BOE 配置能力、审批与发布，以及其他适用的跨环境路径。若仅具备 Instant Decision 源码，可交付该服务已证实的部分，不能据此排除 BOE 或其他组件的影响。

现有 Checklist 草案中，决策规则、打分或过滤变更触发 M04 模拟相关核查；保留这一候选要求，但不得将其理解为 BOE 的全部核查范围。触发核查不等于确认受影响，也不意味着所有 BOE 功能均需修改。

## 4. 对下一轮架构讨论的约束

- 将 BOE/PROD 作为共享业务背景和跨领域分析维度，不预设独立 BOE Agent，也不预设必须维持七个 Specialist。
- 区分业务功能领域、环境、生命周期和运行模式；领域职责与报告栏目如何映射仍待设计。
- BOE 配置、审批、发布、模拟、同步与生产执行之间的具体依赖及所有权须以原文和实现确认。
- V1 在线 Main 通过独立提示词在报告与聊天中使用这份背景。后续设计 Specialist 时，可按其职责复用这份提示词。 [BOE/PROD 提示词](../../dhub/prompts/boe-prod-context.md)
