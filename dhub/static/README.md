# Static

[app.py](../app.py) 直接托管桌面分析页和聊天页。两页共用调查计划、Trace、证据定位和语言偏好。

| 要修改 | 入口 |
| --- | --- |
| 提交分析、查看报告历史、断线续读 | [index.html](index.html) · [app.js](app.js)。使用 `run_id` 取快照和事件，按 `after_seq` 续接 |
| 多轮聊天、浏览器会话、证据引用 | [chat.html](chat.html) · [chat.js](chat.js)。发送近期问答，消费当轮计划、Trace、证据和回复 |
| 页面文案和语言偏好 | [i18n.js](i18n.js)。两页使用同一个 `dhub.ui.locale` |
| 英文 Checklist、正文、证据和历史格式 | [report-view.js](report-view.js)。按 Checklist 版本选择动态分组或旧视图，按 `language_policy` 和 `explanation_locale` 显示报告 |
| NDJSON、计划与 Trace 组件 | [investigation.js](investigation.js)。共用事件读取、计划版本、证据定位和 Trace 展开 |
| Chat Markdown 与流程图 | [markdown.js](chat-render/markdown.js) 渲染文本，[diagrams.js](chat-render/diagrams.js) 把 Mermaid 或 Flowchart 交给隔离的 [frame.html](chat-render/frame.html) 渲染。依赖位于 [vendor/](vendor/) |
| 页面样式 | [styles.css](styles.css) |

## 需求示例

分析页的 `Use Example (Online)` / `使用示例（在线）` 填入跨渠道客户级频控需求，随界面语言提供中英文输入，用于真实资料和在线模型的 V1 验收。只填业务需求，不附带预设影响或 Checklist 答案。`Offline Demo Example` 保留原 Mandatory Campaign 频控豁免变更，与固定合成资料及离线报告匹配。离线模式不能完整分析新的跨渠道需求。

## 语言和历史

切换语言会立即更新应用控件。新分析采用提交时的语言。V1 报告的标题、模块、核查问题和状态保持英文，解释使用运行所保存的语言。根据 `report_status` 显示正式评估或调查结果，并提示调查缺口或中文生成失败。调查结果保留证据、来源快照和失败摘要。缺少交付状态的旧记录按保存的格式回放。 [语言与兼容规则](../../docs/specs/v1/language.md)

动态 Checklist 按 Domain、BA/Dev/QA、具体核查项分组。每个 Domain 始终显示调查覆盖和缺口。角色没有条目时显示 No checklist items，计数依据实际条目数和已核查数。 [动态 Checklist 规格](../../docs/specs/v1/dynamic-checklist.md)

分析历史来自 SQLite。Chat 会话、问答及证据保存在浏览器，当前会话 ID 按标签页记忆。调查中默认展开计划和聊天工具调用。报告或聊天回复就绪后，相关详情自动收起，正在操作的区域保持展开。点击标题可再次展开，聊天中的「查看工具调用」会打开对应 Trace。修改前端后，在桌面尺寸检查提交、实时事件、证据跳转和刷新回放。 [API 契约](../../docs/contracts/api-ui-trace.md) · [桌面验收](../../docs/validation/v1-acceptance.md)
