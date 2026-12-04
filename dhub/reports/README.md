# Reports

[impact.py](impact.py) 定义影响报告、当前支持程度、影响项和回归场景。[`checklist.py`](checklist.py) 校验核查、影响、回归场景和实际工具跨度的关联，按 [模板](checklist_template.json) 生成未核查项、雷达和人工签字栏。报告校验使用同次运行的登记证据。

[Main Agent](../agents/main.py) 按运行语言生成报告，[AgentRuntime](../agents/runtime.py) 登记实际读取的证据。[demo.py](demo.py) 生成两种语言的离线样例，[locale.py](locale.py) 定义报告语言和系统提示。报告字段有改动时检查模型输出 Schema、API、回放和报告界面。 [报告规格](../../docs/specs/v1/README.md)
