# Agents

Main 决定查什么、何时补查、如何交付。Domain 和 Code 负责取证。三者共用 `AgentRuntime`，它保存本次请求的资料快照、证据、限制、调用预算和 Trace。分析与聊天从 [analyzer.py](../analyzer.py) 创建运行时。

| 文件 | 职责 |
| --- | --- |
| [main.py](main.py) | `MainProcessImpactAnalyser` 管理在线调查循环。`analyze()` 负责英文需求、英文评估和终稿，`reply()` 负责聊天回复。两者有各自的离线入口 |
| [domain.py](domain.py) | 核对文档中的业务规则、例外、版本差异和代码线索 |
| [code.py](code.py) | 核对指定提交的实现、配置、调用依赖和现有测试 |
| [planning.py](planning.py) | 校验计划目标、范围、任务 ID、状态和公开备注 |
| [runtime.py](runtime.py) | 加载提示词、执行模型和工具调用、控制时限，记录 Token、搜索历史、工具错误和证据 |
| [dispatch.py](dispatch.py) | 为 Chat 和 Report 限制排队容量和等待时间，跟踪活跃任务，用单 worker 执行并提供请求日志关联 |

## 共享调查循环

在线 `_run_online()` 在 `main` 和 `delegate` 两个节点间往返。`main` 读取已有 findings，决定派单、发布计划或结束。`delegate` 执行 `update_plan`、`investigate_domain` 或 `investigate_code`，再把结果放回 Main 的消息。LangGraph 的 `MainTurn` 保存消息、修复状态和输出。当前计划与两侧 findings 由同次调查的 `State` 保存。

简单请求可以直接答复或做一次隐式调查。发布计划后，派单必须带对应 Investigator 的 `task_id`，读取原文时登记的证据会挂回该任务。Main 可根据新证据修订计划。结束时仍开放的任务标为 `blocked`，公开原因进入缺口说明。 [计划、派单与事件契约](../../docs/contracts/api-ui-trace.md#调查计划事件)

英文规划、派单、检索与 findings 适用于 Report 和 Chat。报告保留原始需求用于元数据与引用校验，调查使用英文标准化结果。Chat 继续按对话语言组织回复（明确指定语言优先，无法判断时默认英文）。Main 的 Chat、英文评估及中文本地化加载共用写作规则和各自模式规则；英文收尾和格式修复复用评估 Prompt，不新增润色模型调用。中文本地化只改善冻结评估的获准字段，不补写分析。中文问题交给调查员时，由 Main 提供可独立理解的英文任务。Main 加载 BOE/PROD 背景，用实际证据核对配置、审批、Promotion、模拟和生产执行范围。 [提示词加载顺序](../prompts/README.md#v1-加载顺序)

影响分析将 21 条英文调查指南作为规划输入。Main 按实际发现提交具体 Checklist 和 Domain 覆盖，证据校验在终稿本地化前完成。 [动态 Checklist 规格](../../docs/specs/v1/dynamic-checklist.md)

## 预算与结束状态

一次请求最多执行 50 次实际资料工具调用。在线 Main 的调查派单与计划更新分别计数，各最多 50 次尝试。在线 Investigator 每次派单最多尝试 8 次资料工具。`RunBudget` 从快照准备开始以 monotonic clock 计时，默认总时限 600 秒。在线分析为英文评估预留 60 秒，中文请求再预留 40 秒。Chat 和离线 Demo 使用总时限。 [配置](../config/README.md)

`AgentRuntime.chat()` 在当前发送的 system 消息副本附上阶段、总剩余时间和实际剩余计数。准备、标准化、Main 和 Investigator 共享调查截止时间。临近截止时停止新派单、资料工具和模型计划更新。工作线程只执行外部调用，Runtime 在调用线程接收及时返回的结果并登记证据和 Trace。适配器可继续执行已超时的操作，迟到结果会被丢弃。

Main 保留提前返回的有效评估。调查到期时闭合开放任务，将现有计划、findings、证据和缺口交给同一 Main 的无工具英文收尾调用，格式修复使用英文预算。中文本地化只处理已校验评估。`llm.finished` 记录单次往返和预算，`phase.issue` 记录阶段诊断。 [报告证据与本地化](../reports/README.md) · [API 状态字典](../../docs/contracts/api-ui-trace.md)

Report 进入英文收尾或校验已有草稿时记录一次 `run.finalizing`。Chat 在运行终结时先发送已登记证据，最终回复失败时同时保留 Main 的阶段诊断和未完成任务的计划状态。Chat 独立收尾预留与可恢复终态属于 DHUB-004 阶段 B。 [状态与证据契约](../../docs/contracts/api-ui-trace.md)

调整计划或派单时，一起检查 [update_plan.py](../tools/update_plan.py)、[delegation.py](../tools/utils/delegation.py) 和前端 [investigation.js](../static/investigation.js)。修改失败处理时，核对 `run.finished` 与聊天终点事件。 [相关测试](../../tests/README.md)
