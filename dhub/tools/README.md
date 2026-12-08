# Tools

运行时在调查阶段内执行资料工具。同次运行重复读取完全相同的文档或源码窗口时复用证据 ID，Trace 记下原调用和命中，后续任务仍可关联该证据。 [工具与 Trace 契约](../../docs/contracts/expected-tools.md#5-evidence-errors-and-trace)

目录下的同名 Python 文件定义模型可调用的工具。[registry.py](registry.py) 把函数及可选的 `args_schema`、Trace 字段和证据构造函数绑定成 `ToolDefinition`。

| 调用方 | 入口 | 可以做什么 |
| --- | --- | --- |
| Main | [investigate_domain.py](investigate_domain.py) · [investigate_code.py](investigate_code.py) · [update_plan.py](update_plan.py) | 派单、补查和更新计划 |
| Main、Domain、Code | [list_findings.py](list_findings.py) · [list_evidence.py](list_evidence.py) · [read_evidence.py](read_evidence.py) | 查询同次运行的 Findings、证据定位和已保存窗口 |
| Domain | [DomainTools](domain.py) | [浏览目录](list_documents.py)、[检索章节](search_documents.py)、[读原文](read_document.py)、[核对页元数据](get_document_metadata.py) |
| Code | [CodeTools](code.py) | [核对仓库版本](get_repository_metadata.py)、[找文件](list_files.py)、[搜源码](search_code.py)、[读文件](read_file.py)、[查代码图](codegraph_explore.py)和[续读图结果](codegraph_read_result.py) |

## 从查询到证据

Confluence 工具用英文关键词检索。收到 `english_query_required` 时，以英文术语重试。报告、Chat 和离线调查调用同一工具入口。代码与 CodeGraph 查询保留真实标识符，读原文继续使用来源给出的页、版本、章节或路径。语言检查见 [language.py](utils/language.py)。

搜索和图查询提供调查线索。要引用内容，先用 `read_document` 或 `read_file` 打开原文。`evidence_factory` 提供来源字段，[AgentRuntime](../agents/runtime.py) 生成 `evidence_id`，记录对应 `tool_span_id`，并在显式任务下关联 `task_id`。各工具的 `TRACE_FIELDS` 决定哪些调用参数进入 Trace。

`list_evidence` 按任务、首次取证 Agent、来源或定位关键词分页，返回元数据。`read_evidence` 从原证据 ID 读取已脱敏窗口，每次最多 2400 字符，同时给出窗口分页和可用的来源续读参数。访问 Trace 关联原 `tool_span_id`，后续任务可关联同一证据。`list_findings` 通过 `finding_id`、任务、角色或关键词发现默认交接之外的结论。 [工具参数与预算](../../docs/contracts/expected-tools.md#13-共享-findings-与-evidence)

`read_file` 的 `max_chars` 上限由 `Settings.code_read_max_chars` 提供，默认 10000。每次运行创建 `CodeTools` 时，用该值动态生成参数 Schema（`minimum=1`、`maximum=配置值`、默认值为配置值）和工具描述；实际读取也使用同一上限。修改配置后需重启服务，新运行会按新配置注册工具。超限返回 `invalid_read_size`，错误提示带实际上限，供 Investigator 调整窗口后重试。 [配置说明](../config/README.md) · [结果与引用契约](../../docs/contracts/expected-tools.md)

## 添加或修改工具

在同名文件调整参数、查询逻辑与 docstring，再更新对应 Investigator 的注册入口。通用资料访问放在 [sources/](../sources/README.md)，分页、查询验证、图窗口和派单逻辑放在 [utils/](utils/)。修改原文工具时，从一次真实的读取结果核对引用范围和 Trace。修改搜索时也验证零命中、截断和来源不可用的区别。 [工具测试](../../tests/README.md)
