# DHub 源码导读

从 [app.py](app.py) 和 [api/](api/README.md) 跟一条网页请求，从 [analyzer.py](analyzer.py) 跟一次调查。Chat 和 Report 经同一个有界队列进入单工作线程。`analyzer.py` 从准备资料快照起计时，创建 `AgentRuntime`，再交给 Main。

## 当前 V1 架构

![DHub 模块依赖图。FastAPI 分别连接调查入口和 SQLite。调查入口组装当前请求的资料快照，Main 通过按角色分配的工具读取来源，并调用模型、提示词和报告模块。](../docs/diagrams/architecture.svg)

[查看架构 SVG](../docs/diagrams/architecture.svg) · [查看运行流程](../docs/architecture/expected-workflow.md#6-workflow-与当前实现的边界) · [本地与内网进度](../docs/current-status.md)

## 一条请求如何交付

| 路径 | 入口 | 交付 |
| --- | --- | --- |
| 影响分析 | `POST /api/runs` → `analyzer.analyze()` → `Main.analyze()` | 应用保留原始需求和提交语言，从准备快照起计时。Main 用英文调查指南组织动态核查，在预留时间内完成英文评估及所选语言的说明。SQLite 保存各阶段状态、可用报告、证据和 Trace |
| Agent Chat | `POST /api/chat/stream` → `analyzer.answer_chat()` → `Main.reply()` | Main 接收当前问题和近期对话，按需派发英文调查任务。流按请求 ID 交付进度、证据和终态。浏览器从提交开始保存问题、答复和受限的调查摘要 |

在线模式共用 Main 的 `main → delegate → main` 循环。Main 按问题选择 Domain、Code 和补查顺序，复杂调查可以发布并修订计划。Domain 查 Confluence，Code 查固定 Git 提交和匹配的 CodeGraph。交接包含结构化 Findings 和证据定位，三个 Agent 都可以按 ID 读取已保存的窗口。调查关闭后，Main 用独立请求生成并校验英文评估。离线模式使用合成资料和固定脚本，仍经由同一套资料工具和报告校验。 [Agent 职责](agents/README.md) · [V1 报告语言](../docs/specs/v1/language.md)

## 按改动找模块

| 要改的行为 | 从这里开始 |
| --- | --- |
| 接口路径、请求校验、诊断响应头和 NDJSON 流 | [api/](api/README.md) |
| Main 怎样规划、派单、补查或处理失败 | [agents/](agents/README.md) |
| 模型看到的背景、角色指令和中英文写作要求 | [prompts/](prompts/README.md) |
| 资料怎样导入、绑定页版本、Git SHA 和代码图 | [sources/](sources/README.md) |
| 模型工具的参数、查询规则、Trace 与证据入口 | [tools/](tools/README.md) |
| Checklist、影响判断、引用校验和双语报告 | [reports/](reports/README.md) |
| 网关地址、请求协议、工具消息与模型错误 | [llm/](llm/README.md) |
| 本机默认配置、站点 YAML、环境变量 | [config/](config/README.md) |
| 入队、排队时限与单 worker 调度 | [agents/dispatch.py](agents/dispatch.py) · [配置](config/README.md) |
| 运行状态、SQLite、事件游标与历史回放 | [store/](store/README.md) |
| 分析页、聊天页、语言切换、证据跳转与报告下载 | [static/](static/README.md) |

## 从报告追到原文

在报告中点击 `Evidence E1` 等链接，检查页版本与章节，或仓库 SHA 与行号。再打开 **View Tool Call**，核对实际的读取参数和返回。如果该工具调用带有 `task_id`，可回到计划查看它在核查什么。缺少证据时，打开调查覆盖与待澄清问题，再从 Trace 区分零命中、截断和来源不可用。 [API 与 Trace](../docs/contracts/api-ui-trace.md) · [本地验证](../tests/README.md)
