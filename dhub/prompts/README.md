# Prompts

[load_system_prompt()](../agents/model_io.py) 先读 [common.md](common.md) 和 [glossary.md](glossary.md)，提供证据规则、Decision Process Baseline 和术语。在线 Main 还读取 [BOE/PROD 背景](boe-prod-context.md)，用当次证据核对配置、Promotion、模拟与生产执行。

## V1 加载顺序

| 调用 | 公共前缀之后的文件 | 用途 |
| --- | --- | --- |
| Main Chat | [BOE/PROD](boe-prod-context.md) → [规划](main-plan.md) → [共用写作](main-writing-common.md) → [Chat 写作](main-writing-chat.md) → [Chat 交付](main-chat.md) | 英文调查，可按对话语言回复 |
| 需求标准化 | [BOE/PROD](boe-prod-context.md) → [标准化](main-normalize-requirement.md) | 在线将含中文等非拉丁文字的需求转换为英文。调用无工具，原文供引用与回看 |
| Main 分析调查 | [BOE/PROD](boe-prod-context.md) → [规划](main-plan.md) → [调查交接](main-investigate.md) | 按英文指南派单、补查，提交 Findings、缺口和待复核证据窗口 |
| 英文 Canonical Assessment | [BOE/PROD](boe-prod-context.md) → [共用写作](main-writing-common.md) → [Report 写作](main-writing-report.md) → [英文风格](report-style-en.md) → [评估](main-report.md) | 使用独立消息和 Report Schema，按已保存的调查生成核查项与覆盖 |
| Domain | [业务调查](domain.md) | 用英文术语找 Confluence 原文，返回规则、例外、证据和代码线索 |
| Code | [代码调查](code.md) | 核对固定提交下的实现、调用、配置和测试 |
| 英文终稿 | 直接使用已校验评估 | 保留英文 Checklist 与解释 |
| 中文终稿 | [共用写作](main-writing-common.md) → [Report 写作](main-writing-report.md) → [中文风格](report-style-zh.md) → [字段映射](main-report-localize.md) | 无工具调用，只接收可翻译的说明字段。模型按提示词保留原义，程序按允许的路径合并可用文本 |

Main 调查用 21 条指南规划和补查，输出结构化 Findings、缺口及可选证据窗口。英文评估接收调查指南、快照、最终计划、Findings、证据索引和选读窗口。Main 在 `checklist_assessment.modules[].checks` 提交独立问题，并在 `coverage` 记录实际覆盖与缺口。终稿按提交语言呈现已校验结果。离线中文样例匹配内置需求，报告说明由样例代码提供。 [动态 Checklist 规格](../../docs/specs/v1/dynamic-checklist.md) · [离线样例](../reports/demo.py)

Runtime Budget 随每次模型请求刷新。Main 和调查员根据阶段时间及实际剩余调用优先核对高影响和跨组件问题。英文评估及格式修复使用同一交接数据。长度停止后的精简请求保留 Schema、七领域、关键核查和缺口，缩短说明并省去英文风格示例。 [阶段预算](../agents/README.md#预算与结束状态)

## 终稿表达规则

Communication & Writing V2.1 是 V1 的表达升级，与七领域 Agent 架构 V2 无关。[共用写作规范](main-writing-common.md) 融合 Humanizer 的自然表达与 [Clear Explain](https://github.com/poulvinay/clear-explain) 的读者导向解释原则，采用项目内独立编写的规则，而非安装第三方运行时或直接拼接 Skill。只由 Main 的 Chat、英文评估（含收尾与修复）和中文本地化加载；不注入 Domain、Code 或需求标准化。

Chat 跟随当前对话语言（明确指定优先，无法判断时默认英文），说明结论、机制和实际影响，纠正不成立的前提，用户没理解时换角度解释。保留并扩展为 10 组中英文示例，补充核心原理、类比映射与边界、具体输入和结果推演，以及按知识结构选择文字、表格和已支持的 Mermaid/Flowchart.js 图示。Report 在英文评估阶段写清因果链、适用范围、证据缺口和 BA、Dev、QA 核查动作，使报告与单项 Checklist 可独立阅读；按现有字段分层表达摘要、影响机制、核查动作和证据覆盖，必要时对比相同输入下的变更前后行为，明确可证实或排除影响的观察结果。两种语言风格各提供 11 组配对示例。Report 不新增图示字段或 HTML，中文本地化不添加英文评估中没有的推演。中文本地化只调整允许字段的语序和表达，不补充英文原文缺失的机制、事实、例子或任务。证据、Schema、状态、覆盖与时间预算优先，不新增润色调用。实际业务判断来自本次读到的原文。旧版 [main-writing.md](main-writing.md) 保留作对照。 [Humanizer 4.0.0](https://github.com/blader/humanizer/blob/a32f24407364c74c812b43c15926d638bee1e072/SKILL.md) · [MIT 许可，Siqi Chen](https://github.com/blader/humanizer/blob/a32f24407364c74c812b43c15926d638bee1e072/LICENSE)

V2.1 还参考了 [Explain Clearly](https://github.com/FuDesign2008/open-skills/tree/main/skills/explain-clearly) 和 [Explain Code](https://github.com/Fedgutcor/explain-code-skill) 的解释方法，规则及 DHub 示例为项目内独立编写。

修改角色指令时，用模拟网关核对实际加载顺序、工具权限和字段。修改写作规则时，用同一份英文评估对照中英文报告的条件、例外和覆盖。 [V1 验收](../../docs/validation/v1-acceptance.md)

## 七领域 Specialist（提示词草案，尚未接入运行时）

以下提示词来自 2026-12-03 的 Checklist 草案，有 51 个待核对的项目。技术锚点用于查找后续证据，核查 ID 需要与内网原始 Checklist 对照。

| 草案文件 | 核查范围 | 数量 |
| --- | --- | --- |
| [specialist-common.md](specialist-common.md) | 专家共享的调查、证据及中间输出 | — |
| [specialist-01-shared-config.md](specialist-01-shared-config.md) | 公共配置与资产引用 | 9 |
| [specialist-02-lifecycle-sync.md](specialist-02-lifecycle-sync.md) | 活动生命周期、版本及跨环境同步 | 8 |
| [specialist-03-batch-events.md](specialist-03-batch-events.md) | 批处理及实时事件 | 8 |
| [specialist-04-boe-simulation.md](specialist-04-boe-simulation.md) | BOE 模拟、客群洞察及 SQL 导出 | 9 |
| [specialist-05-decision-kernel.md](specialist-05-decision-kernel.md) | 决策引擎核心流水线 | 8 |
| [specialist-06-audit-contracts.md](specialist-06-audit-contracts.md) | 审计历史与数据契约 | 5 |
| [specialist-07-release-operations.md](specialist-07-release-operations.md) | 环境、SLA、降级及上线 | 4 |

V2 候选设计让每个 Specialist 读取公共指令、自己的领域文件和所需的 BOE/PROD 背景。领域数量、调度和 Chat 的调用方式待核对真实组件、配置和案例后确定。中间结果按 V2 契约校验，再映射到评审材料。V1 当前使用独立的 [报告模板](../reports/checklist_template.json)。 [V2 调查编排](../../docs/specs/v2/orchestration.md) · [V2 契约](../../docs/specs/v2/contracts.md) · [V2 验收](../../docs/validation/v2-acceptance.md)
