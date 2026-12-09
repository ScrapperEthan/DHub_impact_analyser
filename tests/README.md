# Tests

在项目根目录使用虚拟环境。测试使用合成资料、临时 Git 仓库和模拟网关。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## 按改动选测试

| 改动 | 测试入口 | 核对内容 |
| --- | --- | --- |
| Report 运行、Main 编排和回放 | [test_report_runs.py](test_report_runs.py) | 离线样例的证据、Trace 和计划版本，模拟 Chat Completions 网关下各 Prompt 的加载顺序、规范化与终稿的调用隔离、无效终稿重试和引用校验，刷新后回放，旧 SQLite 记录和固定 Checklist |
| 中文报告与本地化 | [test_localization.py](test_localization.py) | locale 校验、中文需求标准化为英文、中英文结构一致、无法标准化的离线输入，本地化调用无工具且不能改状态或证据，译文变体与英文沿用 |
| Chat | [test_chat.py](test_chat.py) | 离线页面和上下文、流式事件与证据、多轮历史、Chat Prompt 加载顺序、调用原有 Investigator、中文派单和 Confluence 查询改用英文重试 |
| 自适应计划 | [test_planning.py](test_planning.py) | Chat 和 Report 在隐式调查后建立并修订计划，`task_id` 校验，证据绑定任务，未完成任务转为 blocked |
| 模型失败与用量 | [test_model_failures.py](test_model_failures.py) | 网关拒绝时脱敏原因、连接错误和无效 JSON 判为 failed、Token 用量跨调用累计 |
| 模型配置与 Responses | [test_local_responses.py](test_local_responses.py) | 站点 YAML 与环境变量的优先级、`DHUB_` 覆盖、Responses 端点和非回环限制、Responses 工具调用往返与证据复读 |
| 项目模式 Git 仓库 | [test_project_repository.py](test_project_repository.py) | 固定 dev 分支提交、脚本搜索和读取、缺少匹配的 CodeGraph 索引时判为 partial |
| 阶段时限、报告收尾与诊断 | [test_run_budget.py](test_run_budget.py) | 配置优先级、可控时钟、默认 600 秒时限、三 Agent 动态预算、50 次资料工具上限、批调用停止、超时保留已读证据、迟到结果隔离、英文修复、中文失败诊断、证据窗口复用 |
| 输出额度与 Provider | [test_output_limits.py](test_output_limits.py) | 两协议有效额度、覆盖和空值、错误分类、结束原因、推理用量和敏感字段过滤 |
| Findings 和证据交接 | [test_findings_handoff.py](test_findings_handoff.py) | 多轮网关请求、证据按需复读、阶段预算、SQLite 和运行 JSON 回放、输入字符对比 |
| 任务生命周期与传输 | [test_failure_diagnostics.py](test_failure_diagnostics.py) | Chat 关联 ID、Unicode 限额、失败后的证据、单 worker 排队、真实 HTTP 保活与重放、终态保存失败和资源版本 |
| 动态 Checklist、领域覆盖与引用校验 | [test_checklist.py](test_checklist.py) | 零至多条核查、六种状态、独立 ID、证据与跨度校验、已尝试的空领域、部分覆盖和雷达计数 |
| Confluence 或 Git 搜索、原文窗口 | [test_search.py](test_search.py) | Manifest、章节定位、英文查询限制、搜索排序、Git 范围、长行和失败原因 |
| CodeGraph 适配器、索引和图窗口 | [test_codegraph.py](test_codegraph.py) | 提交绑定、身份变化、查询验证、分页、超时、覆盖与 Trace |

只跑某个文件可加 `-p`，例如 `-p test_search.py`。修改共用运行入口后，跑全套测试，再从离线样例比较一次计划、证据、终稿和刷新回放。

共用夹具不以 `test_` 开头，不会被单独收集：

- [gateway_fixture.py](gateway_fixture.py) 提供模拟 Chat Completions 网关和 `tool_request`。网关按内置频控样例回复，逐次核对 Prompt 加载顺序、工具集和证据交接，并记录调用顺序。Findings 交接和桌面 Chrome 测试也用它。
- [run_fixture.py](run_fixture.py) 经 HTTP 提交 Report、等待终态，并核对 Trace 的父子跨度能支撑报告证据。
- [http_fixture.py](http_fixture.py) 在本机回环地址启动应用，并提供合成模型。

新测试需要模拟网关时从 `tests.gateway_fixture` 导入，不要从另一个测试文件导入。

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
