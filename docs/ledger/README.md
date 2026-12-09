# DHub Issue Ledger

本目录是开发问题、故障复盘、测试发现及待实施修复的统一台账。每个事项一个 Markdown 文件，贯穿发现、实施、本地验证与内网验收；不要为同一事项另建多个版本的任务书。

## 索引

| ID | 事项 | 优先级 | 状态 | 记录日期 |
| --- | --- | --- | --- | --- |
| DHUB-001 | [V1 Time Budget 与报告生成降级修复](2026-12-07-v1-time-budget-report-recovery.md) | P0 | Local verified（待内网复测） | 2026-12-07 |
| DHUB-004 | [Chat 失败、历史缺失与报告无响应](2026-12-08-chat-report-failure-diagnostics.md) | P1 | Local verified（A，待内网复测；B 待实施，C 暂缓；新增排队/切页复现见第 10 节，仅记录） | 2026-12-08 |
| DHUB-005 | [Output Token Limit、Evidence 按需交接与 Trace Tree](2026-12-08-output-token-limit-evidence-handoff.md) | P0 | Local verified（A1–A8，A9 待内网复测） | 2026-12-08 |
| DHUB-006 | [中文报告因字面值校验回退到英文](2026-12-08-chinese-localization-literals.md) | P1 | Local verified（待内网复测） | 2026-12-08 |
| DHUB-007 | [PoC 报告下载（HTML / JSON）](2026-12-09-report-export-poc.md) | P1 | Local verified（待内网复测下载策略和分享规则） | 2026-12-09 |

## 使用约定

- 文件名：`YYYY-MM-DD-short-topic.md`（日期为首次记录日期，主题用英文 kebab-case）；ID 使用 DHUB-001、DHUB-002 等唯一递增编号。
- 状态：Open → In progress → Local verified → Closed；另可用 Blocked / Deferred 并注明原因。需要内网验收的事项不能仅因本地测试通过而关闭。
- 单条记录至少包含：ID、日期、优先级、状态、现象及复现条件、已确认事实与未确认推测、代码位置、修复范围、验收条件、处理记录、验证环境与 commit（如有）。小问题也可用短记录，不必套大型规格。
- 优先级：P0 阻断交付或严重正确性问题；P1 重要但非阻断；P2 后续改善。
- 实施者更新原记录及本索引，不另建 “final”“v2”“review” 副本。长期稳定的行为与接口契约同步进正式规格或模块 README，Ledger 保留问题历史及链接，而不是成为第二套规范。
- [Current Status](../current-status.md) 是项目总体进度入口；只记录进度摘要并链接对应 Ledger，不复制复盘全文。不要提交凭证、内部原文、未经脱敏的完整日志。

## 文档归属

- 本目录：有生命周期的问题、修复任务、测试复盘、待处理缺陷。
- [specs/](../specs/)：版本化产品需求、架构或长期行为规范。
- [validation/](../validation/)：可重复使用的验收标准和测试方法，不放单次故障任务。
- [文档导航](../README.md)：现有共享契约、业务背景、交接、版本路线图的统一入口。
