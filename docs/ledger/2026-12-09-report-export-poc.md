# DHUB-007 — PoC 报告下载（HTML / JSON）

- 日期：2026-12-09
- 优先级：P1
- 状态：Local verified（待内网复测浏览器下载策略和分享规则）

## 1. 背景与目标

DHub Impact Analyser 已能生成带 Evidence 的 Impact Checklist，但分析页没有下载按钮。报告保存在 SQLite 的 runs.report（默认 .local/runs.sqlite3，由 DHUB_DB_PATH 配置），现有 GET /api/runs/{run_id} 返回包括 report 在内的运行快照。用户目前只能在页面查看或手工提取 JSON，无法方便地带走报告、离线阅读或在获准的内网范围内分享。

目标是以最小代码量、零新增依赖完成 PoC 的报告交付闭环，不重新设计报告或 Agent。

## 2. 本轮范围

- 必做：HTML（主要交付格式，浏览器直接打开，保留合理的排版和可读性）；JSON（原始 report 对象，便于开发调试）。
- Markdown：可选后续增强，本轮不作为验收要求，不为三种格式重复实现整套报告结构。
- 暂不做 Word、Excel、PDF、批量导出、服务端文件管理、独立导出 API 或复杂模板系统。需要 PDF 时用户可自行通过浏览器打印 HTML。
- 仅 Analyser 的 Impact Report / Investigation Result；不扩展 Chat 导出。
- 不新增 Python/JS 依赖，不修改 Agent、Prompt、LLM、数据库 Schema、报告 Schema 或现有 API；不重新调查或生成报告，不消耗 Token。

## 3. 最小实现建议

在 Impact Report / Investigation Result 标题右侧新增 Download Report / 下载报告 按钮，菜单只有 HTML (.html) 与 JSON (.json)。沿用现有桌面 UI 样式和 i18n。仅当当前选中运行已进入终态且存在可用 report 时启用；切换历史运行、刷新及提交新运行时，按钮状态和导出目标必须与当前显示报告一致。无 report 时禁用或隐藏，不生成空文件。

复用现有运行快照（report、requirement、source_snapshot、run_id、locale、status 等实际字段），无需请求新的导出接口。建议新增 dhub/static/report-export.js，封装文件下载与 HTML/JSON 序列化；使用原生 Blob、URL.createObjectURL、下载链接和及时 revokeObjectURL。文件名使用安全的 run_id，例如 dhub-impact-<run_id>.html / .json，UTF-8 编码。

HTML 优先复用 report-view.js 的 createReportView 生成独立 DOM 或安全克隆当前已渲染的报告；复用必要的现有 CSS，内嵌在文件中，不依赖服务器、外部 CSS、字体、脚本或网络。必要时少量调整 renderer 以支持离线展示，但不要复制整套渲染逻辑。默认展开报告内的 Checklist、Evidence 等折叠内容；保留可阅读的证据 ID、来源、定位和原有说明。证据可用页内锚点或静态引用；移除 View Tool Call 等依赖运行时的控件，不能留下看似可点击但无效的按钮。不要将整个应用页面、Trace、隐藏的调试数据或完整运行快照打包进 HTML。

HTML 保留需求、结论、Domain 覆盖、BA/Dev/QA Checklist、证据和回归建议等当前报告实际存在的内容，以及报告状态、语言、降级警告和调查缺口。不要因导出重新翻译或推断结论。V1 英文 Checklist 与原说明语言保持一致；中文回退沿用实际已保存的英文结果及提示。旧版报告尽量复用现有兼容渲染路径，不做额外迁移。Evidence-only 或其他有可用报告的降级终态可下载，但标题及警告必须明确是调查结果/不完整交付，不伪装成正式完整评估。

JSON 直接序列化已保存的 report 对象（JSON.stringify(report, null, 2)），保留原始字段，不混入全量 Trace 或其他运行数据。

安全边界：复用安全 DOM 渲染和文本转义，不拼接未转义的模型输出；不导出可执行脚本、事件属性、危险 URL 或凭证，不引入外部资源请求。遵守现有内网数据分类和分享权限；导出不改变现有访问权限，不额外获取资料原文。

## 4. 代码定位

- dhub/static/index.html：报告标题和下载入口。
- dhub/static/app.js：当前运行快照、报告渲染、历史切换和按钮状态。
- dhub/static/report-view.js：已有报告渲染、证据、V0/V1 兼容逻辑。
- dhub/static/report-export.js：建议新增独立导出模块（具体函数命名由实施者决定）。
- dhub/static/styles.css、i18n.js：必要样式和中英文按钮文案。
- dhub/config/assets.py：核对新增静态资源是否被现有构建路径包含。
- dhub/app.py、dhub/store/runs.py：现有数据来源，仅用于理解，不计划修改。

## 5. PoC 验收（最小集合）

- 本地离线生成一份报告，下载 HTML 和 JSON；在断开服务后直接打开 HTML，排版清楚、中文正常、Checklist 和引用可阅读，没有依赖服务器的按钮或资源请求。JSON 解析后与原 report 深度相等。
- 使用现有样例或测试 fixture 验证英文、中文（含英文回退）、partial 和 evidence-only 的状态、语言与警告；不要求为导出重新运行真实 LLM。
- 切换或刷新历史报告后，导出的内容与当前运行一致；旧版有报告时可导出；运行中或无报告时不可导出。
- 用含 HTML/脚本标记的测试文本检查转义与无脚本执行；确认导出不触发新的分析、LLM、数据库写入或新增网络请求。
- 执行现有相关前端/报告测试，并做桌面浏览器下载检查；不需要单独引入测试框架。

## 6. 处理记录

2026-12-09：本地代码检查确认报告持久化与现有读取 API 已存在，尚无下载入口或专用导出接口。本次仅记录需求，未修改业务代码。HTML + JSON 是为控制 PoC 复杂度选定的最小范围；Markdown 暂缓。尚未验证内网浏览器下载策略或数据分享规则。

实施者完成后在此回填实际改动、测试结果、环境、commit（如有）及内网验收状态；同步 Ledger 索引、Current Status 与相关稳定契约/模块 README，不另建重复任务文档。

### 2026-12-09 本地实施

基线 `9afac0d`，提交为 `047e772`。只改前端和测试。后端、API、SQLite Schema、报告 Schema、Agent、Prompt、LLM 和依赖均未改动。`config/assets.py` 用 `rglob` 收录 `static/` 下的文件，已核对会包含新脚本，未修改。

| 文件 | 改动 |
| --- | --- |
| `dhub/static/report-export.js`（新增） | `reportHTML()` 用 `createReportView()` 对当前运行重新渲染，再做静态化：展开全部 `<details>`；证据按钮改为页内锚点 `#evidence-N`；耦合雷达和相关影响的跳转按钮改为纯文本；移除 View Tool Call 等需要运行中应用的按钮；删除事件属性和 `data-*`；链接只保留 `#` 锚点和通过 `evidenceUrl()` 校验的 http(s) 原文。样式取自页面已加载的 `styles.css`（读 CSSOM，不发请求，跳过含 `url()` 或 `@import` 的规则），另加少量导出和打印样式。文件头声明 `default-src 'none'; style-src 'unsafe-inline'` 的 CSP。`reportJSON()` 为 `JSON.stringify(report, null, 2)`。`saveReportFile()` 用 Blob、临时下载链接，10 秒后 `revokeObjectURL` |
| `dhub/static/index.html` | 报告标题右侧新增 Download Report 和 HTML (.html)、JSON (.json) 两个选项，加载 `report-export.js` |
| `dhub/static/app.js` | `exportable()` 要求当前运行未失效、快照为终态且有 `report`。打开运行、接收快照和 404 时刷新按钮状态。HTML 取当前页头的标题、状态、资料模式、运行 ID、报告语言，以及渲染时实际使用的报告语言。点击外部或按 Esc 关闭菜单。导出异常时提示“无法下载报告” |
| `dhub/static/investigation.js` | 证据按钮加 `data-evidence-id`，导出时据此改成锚点 |
| `dhub/static/i18n.js`、`styles.css` | 按钮与失败提示的中文文案，菜单样式 |
| `tests/browser/test_desktop_reliability.py` | 新增 2 个导出用例，并在排队用例和模拟网关用例中加入导出断言 |

文件名为 `dhub-impact-<run_id>.html` / `.json`，`run_id` 中 `[A-Za-z0-9_-]` 以外的字符替换为 `_`。降级结果的文件名相同，靠标题 Investigation Result 和警告区分。

#### 验收结果

环境：Windows 11，本地 `.venv`（Python 3.14），Playwright 1.65.3 驱动本机 Chrome 158.0.8127.108 headless，1440 × 900，临时 SQLite，离线合成资料和模拟网关，未调用真实 LLM。

| 验收项 | 结果 | 依据 |
| --- | --- | --- |
| 离线生成报告，下载 HTML 和 JSON；服务停止后从磁盘打开 HTML | 通过 | `test_report_export_follows_the_shown_run_and_opens_offline`。打开文件只产生自身的 `file://` 请求，无控制台错误；没有 `script`、`button`、`img`、`link`、`iframe`；全部 `<details>` 展开；每个页内锚点都指向证据条目；内嵌样式生效；无横向溢出；中文正文含 `lang=zh-CN`，`报告语言 · 简体中文` 正常显示 |
| JSON 与原 report 深度相等 | 通过 | 每次下载的 JSON 解析后与 `GET /api/runs/{run_id}` 的 `report` 相等 |
| 英文、中文、中文回退、partial、evidence-only 的状态、语言与警告 | 通过 | `test_simulated_gateway_english_chinese_fallback_and_evidence_only` 的 5 个子用例。导出的标题、报告语言和警告文本与页面一致；中文回退包含“中文报告生成失败”提示；evidence-only 标题为“调查结果” / Investigation Result，含“未完成”警告且无 Checklist |
| 切换或刷新历史后导出与当前运行一致 | 通过 | 同一用例依次在新建中文运行、刷新后、从历史切回英文运行时下载，文件名和 JSON 都对应当前运行 |
| 旧版报告可导出；运行中或无报告不可导出 | 通过 | `test_report_export_escapes_markup_keeps_legacy_reports_and_requires_a_report` 导出无 `report_status` 的 V0 报告；无报告的失败运行按钮禁用。`test_report_queue_remains_single_after_chat_browser_disconnect` 排队中禁用，完成后启用 |
| 含 HTML/脚本标记的文本转义、无脚本执行 | 通过 | 摘要、影响、证据标题和摘录写入 `<script>`、`onerror`、`<svg onload>`、`</pre>`、`javascript:` URL。页面与导出文件都按原文显示，`window.__xss` 未被设置，无对话框；`javascript:` 原文链接被丢弃，https 原文链接保留 |
| 导出不触发分析、LLM、数据库写入或新增网络请求 | 通过 | 下载期间记录到的 HTTP 请求为空；运行列表数量不变 |
| 现有前端与报告测试 | 通过 | 全量 Python 78/78（32.5 秒），`pip check` 通过，Node 6/6，桌面 Chrome 20/20（59.2 秒，含新增 2 项），`git diff --check` 通过 |

桌面浏览器检查：菜单在 1440 × 900 下位于标题右侧，Esc 关闭后焦点回到按钮。导出文件在浏览器中排版与页面报告一致，证据摘录、来源定位和 Checklist 可读。

#### 未验证与限制

- 未做浏览器“打印为 PDF”的人工检查，只加了基本的打印样式。
- 导出文件保留 Confluence 或 Git 原文链接，打开文件不会请求这些链接，点击后需要相应内网权限。
- 页头的状态、资料模式和报告语言标签沿用下载时的界面语言，正文按保存的报告语言规则渲染，与页面一致。
- 内网浏览器的下载策略、导出文件的分享范围和数据分类规则未验证，需内网确认。
