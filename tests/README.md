# Tests

在项目根目录使用虚拟环境。测试使用合成资料、临时 Git 仓库和模拟网关。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## 按改动选测试

| 改动 | 测试入口 | 核对内容 |
| --- | --- | --- |
| Agent、提示词、规划、网关和报告 | [test_poc.py](test_poc.py) | 共享英文调查、写作 Prompt 的三个加载路径及顺序、查询重试、规范化与终稿的调用隔离、预算、证据、跨语言结构一致性、中文失败回退与旧记录 |
| 阶段时限、报告收尾与诊断 | [test_run_budget.py](test_run_budget.py) | 配置优先级、可控时钟、三 Agent 动态预算、批调用停止、迟到结果隔离、英文修复、中文失败诊断、证据窗口复用 |
| 输出额度与 Provider | [test_output_limits.py](test_output_limits.py) | 两协议有效额度、覆盖和空值、错误分类、结束原因、推理用量和敏感字段过滤 |
| Findings 和证据交接 | [test_findings_handoff.py](test_findings_handoff.py) | 多轮网关请求、证据按需复读、阶段预算、SQLite 和运行 JSON 回放、输入字符对比 |
| 任务生命周期与传输 | [test_failure_diagnostics.py](test_failure_diagnostics.py) | Chat 关联 ID、Unicode 限额、失败后的证据、单 worker 排队、真实 HTTP 保活与重放、终态保存失败和资源版本 |
| 动态 Checklist、领域覆盖与引用校验 | [test_checklist.py](test_checklist.py) | 零至多条核查、六种状态、独立 ID、证据与跨度校验、已尝试的空领域、部分覆盖和雷达计数 |
| Confluence 或 Git 搜索、原文窗口 | [test_search.py](test_search.py) | Manifest、章节定位、英文查询限制、搜索排序、Git 范围、长行和失败原因 |
| CodeGraph 适配器、索引和图窗口 | [test_codegraph.py](test_codegraph.py) | 提交绑定、身份变化、查询验证、分页、超时、覆盖与 Trace |

只跑某个文件可加 `-p`，例如 `-p test_search.py`。修改共用运行入口后，跑全套测试，再从离线样例比较一次计划、证据、终稿和刷新回放。

## 运行可靠性验收

在项目根目录运行。浏览器测试使用本机 Chrome、Playwright、1440 × 900 桌面视口、临时 SQLite 和合成资料。模型层包含离线与模拟在线，应用 HTTP 走本机回环地址。JS 单元测试使用 Node 22.7 或更新版本自带的测试运行器。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m pip check
node --test tests/js/chat-history.test.mjs
.\.venv\Scripts\python.exe -m pip install -r tests/browser/requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests/browser -v
git diff --check
```

可设置 `DHUB_BROWSER_OUTPUT` 保存桌面验收截图，例如 `.local/dhub-004-desktop`。浏览器断言见 [test_desktop_reliability.py](browser/test_desktop_reliability.py)。按 [DHUB-004 验收矩阵](../docs/ledger/2026-12-08-chat-report-failure-diagnostics.md#8-验收矩阵) 核对运行结果。

DHUB-007 报告下载可先运行 `.\.venv\Scripts\python.exe -m unittest discover -s tests/browser -k export -k simulated_gateway -k queue_remains -v`。用例下载 HTML 和 JSON，覆盖历史切换、刷新、旧版报告、转义、运行中或无报告时禁用，并在服务停止后从磁盘打开 HTML，确认没有脚本和网络请求。模拟网关用例对照页面核对中文回退、partial 和 evidence-only 导出的标题、语言和警告。 [验收记录](../docs/ledger/2026-12-09-report-export-poc.md#6-处理记录)

DHUB-005 可从根目录先运行 `.\.venv\Scripts\python.exe -m unittest tests.test_output_limits tests.test_findings_handoff tests.test_run_budget -v`，再跑上面的全量 Python、JavaScript 和桌面 Chrome。浏览器验收包含业务任务的真实父子折叠、证据焦点、乱序事件、本地化和 Chat 诊断回放。 [验收标准](../docs/validation/v1-acceptance.md#dhub-005-输出额度证据交接与-trace)

## 写作质量

模拟网关只验证 Prompt 加载和交付契约。真实模型对照固定问题、证据、模型参数及上下文，比较旧版与新版 Chat/Report 的清晰度、因果解释、行动建议、语义保真、Token 和阶段耗时；中文使用同一冻结评估。盲评读者能否解释核心规则、预测变更前后结果、指出验证条件和执行核查，记录正确性、遗漏与阅读成本。见 [写作质量验收](../docs/validation/v1-acceptance.md#communication--writing-v21-验收)。

## 桌面端与真实内网

桌面端用中英文提交同一类请求，核对英文问题、角色分组、空领域、报告计数、证据及 Trace 跳转，并回放旧报告。内网验收使用真实 Confluence、固定 Git 提交、匹配索引与网关，复核核查粒度、漏项、结论和中文语义。 [V1 验收](../docs/validation/v1-acceptance.md) · [内网交接](../docs/deployment/intranet-poc-handoff.md) · [验证记录](../docs/current-status.md)
