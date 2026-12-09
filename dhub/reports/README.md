# Reports

报告模块把 Main 的英文草稿变成可评审的 Canonical Assessment，再按提交语言生成说明。两种语言共用同一套结论、核查项、回归场景和证据。

## 从草稿到可回放报告

1. [impact.py](impact.py) 的 `Report` 定义当前支持度、影响、回归场景和 Checklist 草稿。Main 在调查结束后用独立消息生成英文评估。输入含 Findings、证据索引和选读窗口。格式或语言错误可修复一次，输出长度停止可在英文阶段余量充足时精简重试一次。
2. `ground_report()` 用本次运行的证据表过滤无效引用，移除找不到的关联，并降低缺证结论的确定性。[checklist.py](checklist.py) 保留具体核查，补齐七个 Domain 的调查覆盖。后端按实际条目和有效依据计算状态、计数、四类雷达及待签字状态。
3. [localization.py](localization.py) 的 `render_assessment()` 复制已校验结果。英文直接呈现。中文按获准路径采用非空译文。缺失、空白或类型不符的字段沿用英文，额外字段跳过。缩写、数字、标点和语言的差异均可交付，译文保真由写作指引和人工评审负责。
4. `RunStore` 把英文评估、终稿及证据存入同一条运行。中文调用失败或该次调用未返回任何可用说明时，报告提供已校验的英文内容并标记 `localization_status: failed`，Trace 记录阶段和错误类型。 [运行存储](../store/README.md)

[assessment.py](../agents/assessment.py) 发起在线中文说明的无工具调用。[demo.py](demo.py) 生成离线 Frequency Cap 评估及对应中文说明，[locale.py](locale.py) 管理支持的语言和系统缺口文案。英文 Checklist、原始需求引文和来源定位可用于两版对照。 [语言与字段规则](../../docs/specs/v1/language.md)

`report_status: completed` 表示已校验的正式评估，可有零条影响项。`evidence_only` 表示评估未完成且已有证据可回看，`failed` 表示缺少正式评估和可用证据。后两者使用 `render_unassessed()` 和降级文案，并可带 `report_issue`。在线调查可在外层保存 `investigation_findings`、`investigation_plan`。证据、精简交接和失败原因可随运行 JSON 读取。 [状态契约](../../docs/contracts/api-ui-trace.md#影响报告约定)

## 动态 Checklist 与覆盖

Main 读取 [21 条英文调查指南](checklist_template.json)。每个 Domain 的 BA、Dev、QA 可以有任意数量的具体核查。每项有独立 `check_id`、问题、状态、范围、结论和同次运行引用。`coverage` 记录已查范围、结论、缺口、证据、调查跨度和未有调查记录的角色。未调查的 Domain 显示 Not checked，有调查记录但证据不足的范围显示 Unverified。 [动态 Checklist 规格](../../docs/specs/v1/dynamic-checklist.md)

新版 `checklist_assessment` 使用 `schema_version: 2`、`template_version: v1-dynamic-1`。`language_policy: english-checklist-v1` 继续表示英文结构。中文终稿仅本地化核查和覆盖中的解释文字，结构及关联从交付前的英文评估复制。

## 常改的入口

| 改动 | 同时核对 |
| --- | --- |
| 修改领域、调查指南或状态展示 | 英文调查指南、`ground_checklist()`、[报告渲染](../static/report-view.js) |
| 新增报告正文或回归字段 | `Report`、[报告提示词](../prompts/main-report.md)、本地化允许字段、离线样例 |
| 调整证据关联 | `ground_report()`、`ground_checklist()`、实际工具跨度和 [API 约定](../../docs/contracts/api-ui-trace.md#影响报告约定) |
| 处理历史或中文失败 | `language_policy`、`explanation_locale`、`localization_status` 和前端判定 |

报告正文读取外层字段。`report.canonical_assessment` 保存英文评估，外层 `report.evidence` 供两个版本共用。历史报告继续按已保存的模板和语言打开。引用校验证明原文可定位，评审仍须核对原文是否支持具体条件和结论。 [V1 验收](../../docs/validation/v1-acceptance.md)
