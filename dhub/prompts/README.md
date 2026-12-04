# Prompts

[load_system_prompt](../agents/runtime.py) 先加载 `common.md` 和 `glossary.md`，再按调用场景拼接角色提示词。

| 文件 | 用途 |
| --- | --- |
| [common.md](common.md) · [glossary.md](glossary.md) | 共享证据规则、Decision Process Baseline、系统概览和术语导航 |
| [main-plan.md](main-plan.md) | 聊天与报告共用的自适应规划、派单和来源核对 |
| [main-writing.md](main-writing.md) | 在线聊天和报告共用的终稿表达规则，由 Main 随模式提示词加载 |
| [main-chat.md](main-chat.md) | 对话回复的格式和调查要求 |
| [main-report.md](main-report.md) | 报告的 Checklist、证据和状态要求。Main 附加 JSON Schema、报告语言与当前模板 |
| [domain.md](domain.md) · [code.md](code.md) | 两位调查员的搜索策略、原文证据及发现格式 |

事实结论需要回到对应页版本或固定提交核对。文档描述与实现存在差异时，Main 按当前源码、配置和实际调用条件判断实现，并引用两侧来源。工具参数或输出变更时，检查使用该工具的角色提示词。 [Agent 职责](../agents/README.md)

## 终稿表达规则

`main-writing.md` 参考 Humanizer 4.0.0，为 DHub 编写。本地 Markdown 随项目部署，由现有模型网关接收。规则集中在结论先行、适用条件和影响、具体证据缺口，以及删去套话和重复。上游的标题大小写、英文标点和文件改稿流程只作为参考。聊天按需组织 Markdown，报告在 JSON Schema 内改善描述字段。 [Humanizer 4.0.0 源文](https://github.com/blader/humanizer/blob/a32f24407364c74c812b43c15926d638bee1e072/SKILL.md) · [MIT 许可，Siqi Chen](https://github.com/blader/humanizer/blob/a32f24407364c74c812b43c15926d638bee1e072/LICENSE)
