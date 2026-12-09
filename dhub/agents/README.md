# Agents

Main 决定查什么、何时补查、如何交付。Domain 和 Code 负责取证。三者共用 `AgentRuntime`，它保存本次请求的资料快照、证据、限制、调用预算和 Trace。分析与聊天从 [analyzer.py](../analyzer.py) 创建运行时。

| 文件 | 职责 |
| --- | --- |
| [main.py](main.py) | `MainProcessImpactAnalyser` 是 Main 的入口。`analyze()` 标准化英文需求、调查、校验评估并按语言交付，`reply()` 负责聊天回复 |
| [main_loop.py](main_loop.py) | `MainLoop` 运行在线 `main` ⇄ `delegate` 循环，管理派单、计划更新和共享查询的计数，结束时闭合开放任务 |
| [assessment.py](assessment.py) | 解析调查交接，复读指定证据后生成英文评估，负责格式修复、精简重试和中文说明 |
| [offline.py](offline.py) | 离线 Demo 的固定调查和 Frequency Cap 聊天回答，调用与在线相同的资料工具 |
| [domain.py](domain.py) | 核对文档中的业务规则、例外、版本差异和代码线索 |
| [code.py](code.py) | 核对指定提交的实现、配置、调用依赖和现有测试 |
| [planning.py](planning.py) | 校验计划目标、范围、任务 ID、状态和公开备注，发布计划版本并在调查结束时把开放任务记为缺口 |
| [runtime.py](runtime.py) | `AgentRuntime` 执行模型和工具调用，登记证据、共享查询和 Trace，每次模型调用前附上剩余预算 |
| [budget.py](budget.py) | `RunBudget` 计算各阶段截止时间，`run_before_deadline()` 限制外部调用时长，`phase_issue()` 记录阶段诊断 |
| [model_io.py](model_io.py) | 加载提示词，编码和解析 JSON，归一 Token 用量，把长度截断映射为错误码 |
| [tool_output.py](tool_output.py) | 生成工具调用的 Trace 摘要、失败分类、恢复提示、检索历史和覆盖记录 |
| [findings.py](findings.py) | 保留结构化发现和证据定位，挑选与派单相关的已知结论 |
| [dispatch.py](dispatch.py) | 为 Chat 和 Report 限制排队容量和等待时间，跟踪活跃任务，用单 worker 执行并提供请求日志关联 |

## 共享调查循环

在线 `MainLoop.run()` 在 `main` 和 `delegate` 两个节点间往返。`main` 读取已有 Findings，决定派单、发布计划或结束。`delegate` 执行计划、派单或共享查询工具，把结果放回 Main 的消息。LangGraph 的 `MainTurn` 保存本轮模型消息和输出，同次调查的 `State` 保存最新计划和带稳定 `finding_id` 的结构化 Findings。

简单请求可以直接答复或做一次隐式调查。发布计划后，派单必须带对应 Investigator 的 `task_id`，读取原文时登记的证据会挂回该任务。Main 可根据新证据修订计划。结束时仍开放的任务标为 `blocked`，公开原因进入缺口说明。 [计划、派单与事件契约](../../docs/contracts/api-ui-trace.md#调查计划事件)

英文规划、派单、检索与 Findings 适用于 Report 和 Chat。分析用英文标准化结果调查，原始需求用于报告元数据与引用校验。每次调查员派单创建独立消息，优先收到同任务或问题相关的 Findings 及定位。派单返回新结论和证据索引。三个角色可用 `list_findings`、`list_evidence` 和 `read_evidence` 找到此前工作。原文保存在 Runtime 的单次运行证据表中。 [共享工具](../tools/README.md) · [提示词加载顺序](../prompts/README.md#v1-加载顺序)

分析只在英文评估请求中加载完整 Report Schema 和报告写作规范。调查使用 21 条英文指南，交付精简发现、缺口和需要复读的证据窗口，计划工具保存任务状态。英文评估用新消息生成具体 Checklist 和 Domain 覆盖，随后校验并冻结。中文阶段从 JSON 读取获准说明字段的译文。Chat 用同一调查循环按对话语言交付回复。 [报告合并规则](../reports/README.md) · [动态 Checklist 规格](../../docs/specs/v1/dynamic-checklist.md)

## 预算与结束状态

一次请求最多执行 50 次实际资料工具调用。在线 Main 的调查派单与计划更新分别计数，各最多 50 次尝试。在线 Investigator 每次派单最多尝试 8 次资料工具。共享查询另计，每次派单最多 4 次、同次运行最多 24 次，含英文评估前的证据复读。`RunBudget` 从快照准备起计时，默认总时限 600 秒。在线分析为英文评估预留 60 秒，中文请求再预留 40 秒。Chat 和离线 Demo 使用总时限。 [配置](../config/README.md)

`AgentRuntime.chat()` 在当前发送的 system 消息副本附上阶段、总剩余时间和实际剩余计数。准备、标准化、Main 和 Investigator 共享调查截止时间。临近截止时停止新派单、资料工具和模型计划更新。工作线程只执行外部调用，Runtime 在调用线程接收及时返回的结果并登记证据和 Trace。适配器可继续执行已超时的操作，迟到结果会被丢弃。Agent 代码都经 `budget.now()` 读时间，测试 patch `dhub.agents.budget.monotonic` 即可用同一个可控时钟驱动整次运行。

调查到期时闭合开放任务，将已取得的计划、Findings、证据索引和缺口交给英文评估。Main 在无工具生成前按需读取最多六个指定证据窗口。英文阶段内可做一次格式修复，遇到输出长度停止且余量充足时可做一次精简重试。中文阶段保留预留时间和已校验的英文评估。`llm.finished` 记录单次往返、输出上限和可用 Token，`phase.issue` 记录阶段诊断。 [报告证据与本地化](../reports/README.md) · [API 状态字典](../../docs/contracts/api-ui-trace.md)

Report 进入英文收尾或校验已有草稿时记录一次 `run.finalizing`。Chat 在运行终结时先发送已登记证据，最终回复失败时同时保留 Main 的阶段诊断和未完成任务的计划状态。Chat 独立收尾预留与可恢复终态属于 DHUB-004 阶段 B。 [状态与证据契约](../../docs/contracts/api-ui-trace.md)

调整计划或派单时，一起检查 [main_loop.py](main_loop.py)、[planning.py](planning.py)、[update_plan.py](../tools/update_plan.py)、[delegation.py](../tools/utils/delegation.py) 和前端 [investigation.js](../static/investigation.js)。修改失败处理时，核对 `run.finished` 与聊天终点事件。 [相关测试](../../tests/README.md)
