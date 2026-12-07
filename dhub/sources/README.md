# Sources

每轮聊天或分析创建一个 `Sources`。它加载版本化的 Confluence Markdown、固定 Git 提交，并尝试绑定与提交匹配的 CodeGraph 索引。两位 Investigator 使用同一份快照。

准备和读取沿用当次调查的截止时间。Git 和支持 deadline 的 CodeGraph 适配器接收原生限制，Markdown 在页之间检查预算。外部操作若在截止后完成，其返回值无法进入运行快照或证据表。 [阶段预算](../agents/README.md#预算与结束状态)

| 要修改 | 入口 |
| --- | --- |
| Demo 和项目模式选用哪些来源 | [manager.py](manager.py)。这里创建来源及工具实例，输出供页面和 Agent 核对的 `source_snapshot` |
| 导出页、正文和 manifest 格式 | [confluence.py](confluence.py)。导出命令通过 provider 获取页面，写入 Markdown 和清单 |
| 文档载入与章节定位 | [documents.py](documents.py)。用 `page_id` 和 `version` 标识原文，为标题树和段落生成 `section_id` |
| Git 调查范围与源文件读取 | [repositories.py](repositories.py)。把 ref 解析为 commit SHA，在该提交中列出、搜索和读取文件 |
| CodeGraph 适配或结果续读 | [codegraph.py](codegraph.py)。核对索引身份和 SHA，按结果句柄续读。合成演示也在这里提供图适配器 |
| 共用的读取和匹配 | [utils.py](utils.py)。处理相对路径、读取边界、匹配片段与可读的来源错误 |

## 如何定位来源缺口

- 文档页缺失或清单有坏行时，读 `knowledge.skipped_pages[].reason`。命中同名小节时，用检索返回的页版本与 `section_id` 回读。
- 源码路径或 ref 有误时，读仓库条目的 `error` 与 Git 错误。用快照中的 `commit_sha` 核对代码证据。
- 图索引缺失、加载失败或提交不匹配时，读 `codegraph_reason`，再用 Git 搜索和原文读取核实可以到达的调用路径。

`manager.py` 是组合入口。后端模块负责资料访问，模型参数、查询限制和结果包装由 [tools/](../tools/README.md) 负责。增加来源时，先定义可回溯的页版本、提交或索引身份，再把读取工具接到已有注册入口。内网 provider 和样本验证步骤见 [内网交接](../../docs/deployment/intranet-poc-handoff.md)。
