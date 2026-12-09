# Static

[api/pages.py](../api/pages.py) 直接托管桌面分析页和聊天页。两页共用调查计划、Trace、证据定位和语言偏好。

| 要修改 | 入口 |
| --- | --- |
| 提交分析、查看报告历史、断线续读 | [index.html](index.html) · [app.js](app.js)。使用 `run_id` 取快照和事件，按 `after_seq` 续接 |
| 多轮聊天、浏览器会话、证据引用 | [chat.html](chat.html) · [chat.js](chat.js) · [chat-history.js](chat-history.js)。在提交和终态尝试保存，用独立历史副本限制模型上下文 |
| 页面文案和语言偏好 | [i18n.js](i18n.js)。两页使用同一个 `dhub.ui.locale` |
| 英文 Checklist、正文、证据和历史格式 | [report-view.js](report-view.js)。按 Checklist 版本选择动态分组或旧视图，按 `language_policy` 和 `explanation_locale` 显示报告 |
| 下载当前报告（HTML / JSON） | [report-export.js](report-export.js)。HTML 用 `createReportView()` 重新渲染当前运行，内嵌已加载的 `styles.css`，展开折叠内容，证据改为页内锚点，移除 View Tool Call 等运行时控件。JSON 原样序列化 `report`。[app.js](app.js) 只在当前运行进入终态且有 report 时启用按钮 |
| NDJSON、诊断、计划与 Trace 组件 | [reliability.js](reliability.js) 读取流并区分协议与传输故障，[investigation.js](investigation.js) 显示计划与 Trace |
| Chat Markdown 与流程图 | [markdown.js](chat-render/markdown.js) 渲染文本，[diagrams.js](chat-render/diagrams.js) 把 Mermaid 或 Flowchart 交给隔离的 [frame.html](chat-render/frame.html) 渲染。依赖位于 [vendor/](vendor/) |
| 页面样式 | [styles.css](styles.css) |

## 需求示例

分析页的 `Use Example (Online)` / `使用示例（在线）` 填入跨渠道客户级频控需求，随界面语言提供中英文输入，用于真实资料和在线模型的 V1 验收。只填业务需求，不附带预设影响或 Checklist 答案。`Offline Demo Example` 保留原 Mandatory Campaign 频控豁免变更，与固定合成资料及离线报告匹配。离线模式不能完整分析新的跨渠道需求。

## 语言和历史

切换语言会立即更新应用控件。新分析采用提交时的语言。V1 报告的标题、模块、核查问题和状态保持英文，解释使用运行所保存的语言。根据 `report_status` 显示正式评估或调查结果，并提示调查缺口或中文生成失败。调查结果保留证据、来源快照和失败摘要。缺少交付状态的旧记录按保存的格式回放。 [语言与兼容规则](../../docs/specs/v1/language.md)

动态 Checklist 按 Domain、BA/Dev/QA、具体核查项分组。每个 Domain 始终显示调查覆盖和缺口。角色没有条目时显示 No checklist items，计数依据实际条目数和已核查数。 [动态 Checklist 规格](../../docs/specs/v1/dynamic-checklist.md)

分析历史来自 SQLite。Chat 保存完整的用户问题和成功答复，以及受限计划、证据、Trace 和终态。每个标签页记住当前会话。刷新后遗留进行中的轮次会显示后台结果未知，已到达且保存的内容仍可查看。已保存的答案可在页面渲染故障后重新显示。 [聊天历史与诊断契约](../../docs/contracts/api-ui-trace.md#聊天长度与浏览器历史)

Trace 用 `span_id` / `parent_span_id` 把子项放进父 `<details>` 下。调查中展开活跃分支，成功子任务结束后默认收起，手动展开或折叠优先。子项可以先于父项到达，缺父时展示在根层。证据跳转展开整条路径，定位并聚焦原工具。模型往返按父跨度放在默认折叠的详情内，显示输出额度、可用用量、网关原因和阶段剩余时间。两页共用同一个组件与本地化文案。 [Trace 事件](../../docs/contracts/api-ui-trace.md#trace-事件)

每个进程通过 [assets.py](../config/assets.py) 固定同一份 HTML 和静态资源，脚本相对导入与外部资源共用构建路径。页面资源缺失时显示刷新提示。修改后需要重启本地服务，测试需覆盖桌面下的提交、入队等待、保活、证据跳转、断线重放及历史迁移。 [部署核对](../../docs/deployment/intranet-poc-handoff.md#部署版本与流式复测) · [桌面验收](../../docs/validation/v1-acceptance.md#dhub-004-运行可靠性)
