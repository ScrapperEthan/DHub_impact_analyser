# Agents

Main 决定查什么、何时补查、如何交付。Domain 和 Code 负责取证。三者共用 `AgentRuntime`，它保存本次请求的资料快照、证据、限制、调用预算和 Trace。分析与聊天从 [analyzer.py](../analyzer.py) 创建运行时。

| 文件 | 职责 |
| --- | --- |
| [main.py](main.py) | `MainProcessImpactAnalyser` 管理在线调查循环。`analyze()` 负责英文需求、英文评估和终稿，`reply()` 负责聊天回复。两者有各自的离线入口 |
| [domain.py](domain.py) | 核对文档中的业务规则、例外、版本差异和代码线索 |
| [code.py](code.py) | 核对指定提交的实现、配置、调用依赖和现有测试 |
| [planning.py](planning.py) | 校验计划目标、范围、任务 ID、状态和公开备注 |
| [runtime.py](runtime.py) | 加载提示词、执行模型和工具调用、控制时限，记录 Token、搜索历史、工具错误和证据 |

## 共享调查循环

在线 `_run_online()` 在 `main` 和 `delegate` 两个节点间往返。`main` 读取已有 findings，决定派单、发布计划或结束。`delegate` 执行 `update_plan`、`investigate_domain` 或 `investigate_code`，再把结果放回 Main 的消息。LangGraph 的 `MainTurn` 保存消息、修复状态和输出。当前计划与两侧 findings 由同次调查的 `State` 保存。

简单请求可以直接答复或做一次隐式调查。发布计划后，派单必须带对应 Investigator 的 `task_id`，读取原文时登记的证据会挂回该任务。Main 可根据新证据修订计划。结束时仍开放的任务标为 `blocked`，公开原因进入缺口说明。 [计划、派单与事件契约](../../docs/contracts/api-ui-trace.md#调查计划事件)

英文规划、派单、检索与 findings 适用于 Report 和 Chat。报告保留原始需求用于元数据与引用校验，调查使用英文标准化结果。Chat 继续按对话语言组织回复。中文问题交给调查员时，由 Main 提供可独立理解的英文任务。Main 加载 BOE/PROD 背景，用实际证据核对配置、审批、Promotion、模拟和生产执行范围。 [提示词加载顺序](../prompts/README.md#v1-加载顺序)

影响分析将 21 条英文调查指南作为规划输入。Main 按实际发现提交具体 Checklist 和 Domain 覆盖，证据校验在终稿本地化前完成。 [动态 Checklist 规格](../../docs/specs/v1/dynamic-checklist.md)

## 预算与结束状态

一次请求最多执行 50 次资料工具调用。在线 Main 的调查派单与计划更新分别计数，各最多 50 次尝试。在线 Investigator 每次派单最多执行 8 次资料工具调用。运行时限从准备快照起算，默认且最高 300 秒。

运行有可用结果但仍有覆盖限制时，分析状态为 `partial`。英文评估遇到网关故障或修复后仍无有效结果时，`runtime.failure` 记录原因，已读证据可随降级报告返回。中文终稿生成失败时，保留已校验的英文报告并标记 `partial`。 [报告证据与本地化](../reports/README.md) · [API 状态字典](../../docs/contracts/api-ui-trace.md)

调整计划或派单时，一起检查 [update_plan.py](../tools/update_plan.py)、[delegation.py](../tools/utils/delegation.py) 和前端 [investigation.js](../static/investigation.js)。修改失败处理时，核对 `run.finished` 与聊天终点事件。 [相关测试](../../tests/README.md)
