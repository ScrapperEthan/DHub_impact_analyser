# Store

`RunStore` 把每次分析的原始需求、提交语言、来源快照、报告和事件保存在 SQLite。数据库位置由 `DHUB_DB_PATH` 指定，默认为 `.local/runs.sqlite3`。Chat 的本地会话、状态和摘要由浏览器保存。 [Chat 保存范围](../../docs/contracts/api-ui-trace.md#聊天长度与浏览器历史)

| 入口 | 职责 |
| --- | --- |
| [runs.py](runs.py) | 初始化数据库，推进运行状态，读写报告、历史列表和事件批次 |
| [events.py](events.py) | 给 Trace 分配连续的 `seq` 和时间，保存可展示字段，运行结束时闭合打开的 span |
| [api/runs.py](../api/runs.py) | 提供运行和历史接口，将事件按 `after_seq` 发给分析页 |

## 交付与回放

`finish_run()` 在同一事务写入报告、终态和 `run.finished`。排队超时可在未开始执行时结束运行。快照用持久化时间计算可用的排队与执行时长，流按 `run_id` 和最后处理的事件序号续读。存储暂时无法写入终态时重试同一结果，耗尽重试且任务已结束时，由快照或订阅在可写后补记存储失败。已有 Trace 保留。服务重启时，仍排队或执行中的旧运行会标记为中断。保活及流存储故障帧在订阅层发送，只有业务事件取得 SQLite 序号。

V1 在同一个报告 JSON 保存调查、评估和本地化状态、展示字段与共用的 `evidence`。在线分析同时保存调查产生的 `investigation_findings` 和最新 `investigation_plan`。正式评估保存英文 `canonical_assessment`，降级记录保存已有材料和阶段失败原因。`llm.finished` 与 `phase.issue` 随分析事件持久化，可按 `seq` 续读。旧库缺少 `locale` 列时自动添加，原报告和事件按保存内容读取。调整存储或事件字段时，核对旧库升级、分页和流式回放。 [API 与 Trace](../../docs/contracts/api-ui-trace.md) · [报告字段](../reports/README.md)
