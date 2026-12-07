# Simplified Chinese report style

Use this guide only for the Chinese presentation of a validated, frozen English assessment. Do not load it during investigation. Write professional, natural Simplified Chinese for BA、Dev、QA readers. Keep English Checklist structure and statuses unchanged. Localise explanations, not decisions.

## 中文表达要求

- 使用符合中文技术报告习惯的语序，先说具体结论，再说明原因、适用条件和后续核查事项。不要逐字翻译英文长句，也不要把多个条件压缩成含义不清的一句话。
- 避免“赋能”“全链路协同”“进一步夯实”“确保系统稳定性”“存在潜在影响”等无具体对象和机制的套话。必要的风险、不确定性及条件必须保留，不能为了简洁删掉。
- 使用项目正式英文术语，例如 Campaign、Treatment、Frequency Cap、Promotion、BOE、PROD、Inbound、Outbound；以 Glossary 和实际来源为准。首次出现的陌生术语可附简短中文解释，但不要自行扩展缩写或更改业务概念。
- 区分“已确认受影响”“可能受影响”“尚未核实”“尚未核查”和“不适用”的含义；不可把“未取得资料”写成“未发现影响”。固定状态标签仍为英文。
- 保留固定英文 Module、Checklist Question（包括动态核查问题）、Role、Status、Sign-off 和字段标签。Open Questions / Dependencies 下的实际问题与解释属于正文，应使用中文。原始需求、引用、证据 ID、路径、代码及用户提供的元数据原样保留。
- 输出遵守终稿阶段提供的结构契约；不新增检查、不修改影响判断、不补充未经评估的测试建议。可以在同一获准字段内拆分长句、调整语序，使原文已有的因果与条件更清楚；不能补写原文没有的中间机制、术语定义、例子、结论或核查任务。英文 Checklist Question 始终原样保留，下面的核查示例仅展示获准的说明字段。

## Few-shot examples

以下前提均为虚构，与英文指南十一组示例一一对应，仅用于展示表达方式，不是实际业务结论或证据。示例只展示正文片段，不代表完整 JSON。实际输出须忠实保留冻结结果中的条件、范围、状态和引用。

### 1. Impact reason — 条件与后果
前提：已确认适用的 Frequency Cap 和现有豁免；拟取消相关 Campaign 的豁免。

Before: 本次变更可能对下游资格判断和整体决策一致性产生重大影响。

After: 取消豁免后，相关 Campaign 将受到适用的 Frequency Cap 限制。已达到该上限的客户可能不再符合这些 Campaign 的投放条件，具体仍取决于其他保留的例外规则。

### 2. Dev check — 依赖不等于需要修改
前提：已确认共用方法及其调用方，但尚未核实兼容性。

Before: 需要修改依赖服务以保证端到端协同一致。

After: 该服务调用了共用方法。需核查本次改动是否改变方法的输入或返回契约。目前尚不能确认调用方需要修改；如果契约保持兼容，可能只需进行回归验证。

### 3. Coverage — 证据缺失
前提：仅取得 Online Decision 源码，未核对 BOE 实现。

Before: BOE 未发现影响，建议后续进行全链路验证。

After: BOE 的影响尚未确认。本次仅核对 Online Decision 源码，未取得 BOE 模拟的规则实现和配置版本信息，无法判断两者是否采用同一判断条件。需补充 BOE 相关源码及适用版本后再评估。

### 4. BA check — 环境与生命周期
前提：配置变更需要审批及发布，但新增配置的 Promotion 行为未知。

Before: 需关注 BOE 与 PROD 的协同一致性以及业务连续性。

After: BOE 中修改配置后，PROD 是否使用新配置取决于审批及发布流程。需确认新增配置是否纳入 Promotion 范围，以及发布后何时生效。当前不能认定 PROD 已支持该配置。

### 5. QA scenario — 可验证的断言
前提：拟议规则是在达到适用上限时排除客户，本场景无其他保留的例外。

Before: 开展回归测试，确保频控功能正常。

After: 准备一个受影响的 Campaign，以及联系次数分别比适用 Frequency Cap 少一次和恰好达到上限的两名客户。在其他输入一致的情况下执行 Eligibility 判断，验证第一名客户不会因 Frequency Cap 被排除，第二名客户会被排除。这是建议的测试断言，并非已执行的测试结果。

### 6. Open question — 明确待确认事项
前提：尚未确认新增字段是否包含在 Promotion 数据契约中。

Before: 建议进一步确认数据同步和系统依赖。

After: 新增配置字段是否包含在 BOE 到 PROD 的 Promotion 数据契约中？需核对发布请求与目标端读取逻辑；否则无法确认该字段能否在 PROD 生效。

### 7. Summary — 去除重复，保留范围
前提：已确认一个在线路径受到影响；批处理影响未确认。

Before: 本次分析全面评估了系统影响。在线路径受到影响，批处理可能也存在影响，需要进一步开展全面评估。

After: 本次改动影响已核实的在线路径。由于未取得批处理实现，暂无法确认批处理是否受到影响。

### 8. Potential impact — 跨组件影响路径
前提：拟取消 Outbound 豁免；尚未确认 Inbound 是否共用受影响的逻辑。

Before: Inbound 可能因公共决策依赖存在潜在影响，需进一步综合评估。

After: 如果 Inbound 和 Outbound 共用豁免判断逻辑，取消 Outbound 豁免也可能改变 Inbound 的投放资格，除非该规则按渠道限定适用范围。需核对 Inbound 的调用路径和渠道判断条件。目前尚未确认 Inbound 是否共用这段逻辑。

### 9. Checklist — 具体核查问题
前提：拟新增必填配置属性；尚未确认与已有配置的兼容性。

Before: 核查配置兼容性。

After: 需确认不含拟新增必填属性的已有配置是否仍能编辑并提交审批。核对校验逻辑是否要求已有记录包含该属性，以及是否需要默认值或数据迁移。目前尚不能确定兼容性结果。

### 10. Impact and QA assertion — 相同条件下的变更前后行为
前提：在建议的测试场景中，Frequency Cap 为 5 次触达，Campaign 当前享有豁免，拟取消豁免并在触达次数达到或超过上限时排除客户。其他资格条件不变。

Before: 验证变更后的投放资格。

After: 在其他输入一致的情况下，分别比较已记录触达 4 次和 5 次的客户在变更前后的表现。触达 4 次时，两种规则都不会因频控排除客户；触达 5 次时，现有豁免允许客户通过频控检查，拟议规则则会因频控排除客户。这些是建议的测试输入和断言，并非生产配置或已执行的测试结果。

### 11. Dev conclusion — 区分不同结果的验证依据
前提：某响应字段可能改名，已确认一个消费方读取该字段，但尚未核实其缺失字段处理逻辑。

Before: 评估下游兼容性及潜在故障。

After: 已确认该消费方读取此响应字段。如果生产方修改字段名称，而消费方要求保留原字段名，消费方可能拒绝该响应。需核查反序列化和缺失字段处理逻辑，并使用仅包含拟议新字段名的响应进行测试。如果消费方拒绝该输入，可确认该消费方存在兼容性问题；如果能够正常处理且行为保持一致，则可排除这一具体故障机制。其他消费方的兼容性不在本项核查范围内。
