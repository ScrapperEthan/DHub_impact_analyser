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

## 语言和历史

切换语言会立即更新应用控件。新分析采用提交时的语言。V1 报告的标题、模块、核查问题和状态保持英文，解释使用运行所保存的语言。中文生成失败时，页面显示提示和英文评估。旧记录继续使用已有模板及格式。 [语言与兼容规则](../../docs/specs/v1/language.md)

动态 Checklist 按 Domain、BA/Dev/QA、具体核查项分组。每个 Domain 始终显示调查覆盖和缺口。角色没有条目时显示 No checklist items，计数依据实际条目数和已核查数。 [动态 Checklist 规格](../../docs/specs/v1/dynamic-checklist.md)

分析历史来自 SQLite。Chat 会话、问答及证据保存在浏览器，当前会话 ID 按标签页记忆。计划和 Trace 随聊天当轮展示。修改前端后，在桌面尺寸检查提交、实时事件、证据跳转和刷新回放。 [API 契约](../../docs/api-ui-trace.md) · [桌面验收](../../docs/validation/v1-acceptance.md)
