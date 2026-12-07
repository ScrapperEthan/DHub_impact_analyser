# Tests

在项目根目录使用虚拟环境。测试使用合成资料、临时 Git 仓库和模拟网关。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## 按改动选测试

| 改动 | 测试入口 | 核对内容 |
| --- | --- | --- |
| Agent、提示词、规划、网关和报告 | [test_poc.py](test_poc.py) | 共享英文调查、查询重试、规范化与终稿的调用隔离、预算、证据、跨语言结构一致性、中文失败回退与旧记录 |
| 动态 Checklist、领域覆盖与引用校验 | [test_checklist.py](test_checklist.py) | 零至多条核查、六种状态、独立 ID、证据与跨度校验、已尝试的空领域、部分覆盖和雷达计数 |
| Confluence 或 Git 搜索、原文窗口 | [test_search.py](test_search.py) | Manifest、章节定位、英文查询限制、搜索排序、Git 范围、长行和失败原因 |
| CodeGraph 适配器、索引和图窗口 | [test_codegraph.py](test_codegraph.py) | 提交绑定、身份变化、查询验证、分页、超时、覆盖与 Trace |

只跑某个文件可加 `-p`，例如 `-p test_search.py`。修改共用运行入口后，跑全套测试，再从离线样例比较一次计划、证据、终稿和刷新回放。

## 桌面端与真实内网

桌面端用中英文提交同一类请求，核对英文问题、角色分组、空领域、报告计数、证据及 Trace 跳转，并回放旧报告。内网验收使用真实 Confluence、固定 Git 提交、匹配索引与网关，复核核查粒度、漏项、结论和中文语义。 [V1 验收](../docs/validation/v1-acceptance.md) · [内网交接](../docs/deployment/intranet-poc-handoff.md) · [验证记录](../docs/current-status.md)
