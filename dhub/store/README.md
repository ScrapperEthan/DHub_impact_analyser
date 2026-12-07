# Store

`RunStore` 把每次分析的原始需求、提交语言、来源快照、报告和事件保存在 SQLite。数据库位置由 `DHUB_DB_PATH` 指定，默认为 `.local/runs.sqlite3`。Chat 会话由浏览器保存，聊天实时事件走当轮请求。

| 入口 | 职责 |
| --- | --- |
| [runs.py](runs.py) | 初始化数据库，推进运行状态，读写报告、历史列表和事件批次 |
| [events.py](events.py) | 给 Trace 分配连续的 `seq` 和时间，保存可展示字段，运行结束时闭合打开的 span |
| [app.py](../app.py) | 提供运行和历史接口，将事件按 `after_seq` 发给分析页 |

## 交付与回放

`finish_run()` 在同一事务写入报告、终态和 `run.finished`。服务重启时，仍排队或执行中的旧运行会标记为中断。刷新页面后，浏览器按 `run_id` 取报告，并用事件游标重放计划和 Trace。

V1 在同一个报告 JSON 保存英文 `canonical_assessment`、展示字段和共用的 `evidence`。旧库缺少 `locale` 列时自动添加，原报告仍按保存内容读取。前端通过 `language_policy` 区分新版语言规则与旧报告。调整存储或事件字段时，核对旧库升级、分页和流式回放。 [API 与 Trace](../../docs/contracts/api-ui-trace.md) · [报告字段](../reports/README.md)
